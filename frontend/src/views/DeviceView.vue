<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
// 我的设备：绑定小米手环 → 同步数据 → 手机网页直接看
// 三个数据来源，最终都落到后端同一张表，页面上不区分入口差别：
//  1) 浏览器蓝牙直连（手机 Chrome）：实时读步数/心率/电量
//  2) 导入手环 App 导出的文件（CSV/JSON/Apple Health XML）
//  3) 演示数据（source=demo，页头会标「演示」，不会冒充真实采集）
import { computed, onActivated, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Iphone, Refresh, Upload, VideoPlay } from '@element-plus/icons-vue'
import * as deviceApi from '@/api/device'
import type { DeviceItem, DeviceListResult, DeviceMetric } from '@/api/device'
import { useMiBand } from '@/composables/useMiBand'
import { isMobile } from '@/composables/useIsMobile'
import TrendChart from '@/components/TrendChart.vue'

const band = useMiBand()

const data = ref<DeviceListResult | null>(null)
const summary = ref<deviceApi.DeviceListResult | any>(null)
const rings = ref<deviceApi.RingsResult | null>(null)
const loading = ref(false)
const chartOption = ref({})

const today = computed(() => data.value?.today || summary.value?.today || {})
const stepGoal = computed(() => data.value?.step_goal || summary.value?.step_goal || 8000)

async function load() {
  loading.value = true
  try {
    const [d, s, r] = await Promise.all([
      deviceApi.listDevices(),
      deviceApi.deviceSummary(7),
      deviceApi.deviceRings().catch(() => null),   // 三环拿不到也不挡页面其它数据
    ])
    data.value = d
    summary.value = s
    rings.value = r
    renderChart()
    loadSyncStatus()
  } finally {
    loading.value = false
  }
}

function renderChart() {
  const series: any[] = summary.value?.series || []
  chartOption.value = {
    tooltip: { trigger: 'axis', valueFormatter: (v: number) => `${v} 步` },
    grid: { left: 8, right: 8, top: 22, bottom: 4, containLabel: true },
    xAxis: {
      type: 'category',
      data: series.map((s) => s.date.slice(5)),
      axisLabel: { fontSize: 10, color: '#8a937e', interval: isMobile.value ? 1 : 0 },
    },
    yAxis: { type: 'value', axisLabel: { fontSize: 10, color: '#8a937e' }, splitLine: { lineStyle: { color: '#f0f4e6' } } },
    series: [{
      type: 'bar',
      data: series.map((s) => s.steps || 0),
      barMaxWidth: 18,
      itemStyle: { color: '#97c459', borderRadius: [4, 4, 0, 0] },
      markLine: {
        symbol: 'none', silent: true,
        lineStyle: { color: '#c9973a', type: 'dashed' },
        // 标签放轴内侧，避免贴右边被容器裁掉
        data: [{ yAxis: stepGoal.value, label: { formatter: '目标', fontSize: 10, position: 'insideStartTop' } }],
      },
    }],
  }
}

// ---------------------------------------------------------------- 实时数据
// 后台每 60 秒采一条样本，这里 15 秒轮询一次：数字会自己往上走，心率会跳
const live = ref<deviceApi.LiveResult | null>(null)
const autoSync = ref(true)
const switching = ref(false)
const tick = ref(Date.now())          // 只用来刷新「x 秒前」这类相对时间
let liveTimer: number | undefined
let tickTimer: number | undefined

async function loadLive() {
  try {
    const r = await deviceApi.deviceLive()
    live.value = r
    autoSync.value = r.auto_sync ?? true
    tick.value = Date.now()
  } catch {
    // 实时是增强功能，拿不到就退回普通汇总，不弹错打扰用户
  }
}

function startTimers() {
  stopTimers()
  liveTimer = window.setInterval(() => {
    if (document.visibilityState === 'visible') loadLive()
    else tick.value = Date.now()
  }, 5000)
  tickTimer = window.setInterval(() => { tick.value = Date.now() }, 5000)
  // 同步状态变化慢，15 秒查一次即可（手机上报后页面会自动显示最新状态）
  syncTimer = window.setInterval(() => {
    if (document.visibilityState === 'visible') loadSyncStatus()
  }, 15000)
}

function stopTimers() {
  if (liveTimer) { clearInterval(liveTimer); liveTimer = undefined }
  if (tickTimer) { clearInterval(tickTimer); tickTimer = undefined }
  if (syncTimer) { clearInterval(syncTimer); syncTimer = undefined }
}

function onVisible() {
  if (document.visibilityState === 'visible') loadLive()
}

function onSwitchChange(v: string | number | boolean) {
  toggleAutoSync(Boolean(v))
}

async function toggleAutoSync(v: boolean) {
  switching.value = true
  try {
    const r = await deviceApi.setAutoSync(v)
    autoSync.value = r.auto_sync
    ElMessage.success(v ? '已开启自动同步（后台每分钟更新一次）' : '已暂停自动同步')
    await loadLive()
  } catch {
    autoSync.value = !v            // 失败回滚开关，别让用户以为生效了
  } finally {
    switching.value = false
  }
}

// 展示值：有实时就优先用实时，没有就退回今日汇总
const liveSteps = computed(() => live.value?.today?.steps ?? today.value.steps ?? 0)
const liveHr = computed(() => live.value?.today?.hr ?? today.value.hr_avg ?? null)
const liveCal = computed(() => live.value?.today?.calories ?? today.value.calories ?? 0)
const anchorIsDemo = computed(() => live.value?.today?.is_demo ?? (today.value as any)?.source === 'demo')

const updatedText = computed(() => {
  if (!live.value?.updated_at) return '尚未同步'
  const at = new Date(live.value.updated_at.replace(' ', 'T')).getTime()
  if (!at) return '尚未同步'
  const sec = Math.max(0, Math.round((tick.value - at) / 1000))
  if (sec < 20) return '刚刚更新'
  if (sec < 60) return `${sec} 秒前更新`
  const min = Math.round(sec / 60)
  return min < 60 ? `${min} 分钟前更新` : `${Math.round(min / 60)} 小时前更新`
})

// 心率迷你走势：取最近 40 个样本，映射成 0~100 的 y 坐标
const hrSpark = computed(() => {
  const pts = (live.value?.samples || []).slice(-40).filter((s) => s.hr != null)
  if (pts.length < 2) return ''
  const hs = pts.map((s) => s.hr as number)
  const lo = Math.min(...hs) - 3
  const hi = Math.max(...hs) + 3
  return pts.map((s, i) => {
    const x = (i / (pts.length - 1)) * 100
    const y = 34 - ((s.hr as number) - lo) / (hi - lo) * 28
    return `${x.toFixed(1)},${y.toFixed(1)}`
  }).join(' ')
})

// ---------------------------------------------------------------- 蓝牙直连
const bleNotice = ref('')
// 环境自检：把「为什么点不动」摊开给用户看，而不是静默失败
const diag = ref(band.diagnose())
const diagVisible = ref(false)
const helpVisible = ref(false)
const scanHelpVisible = ref(false)

function refreshDiag() {
  diag.value = band.diagnose()
}

onMounted(() => {
  load()
  loadLive()
  startTimers()
  document.addEventListener('visibilitychange', onVisible)
  refreshDiag()
  if (diag.value.reason === 'INSECURE')
    bleNotice.value = '当前是 HTTP 地址，浏览器禁用了蓝牙接口（安全限制）。安卓手机测蓝牙请切回 https 入口；iPhone 本就不支持蓝牙，手环数据请用「手环自动同步」或「导入手环数据」，不受影响。'
  else if (!diag.value.canTry)
    bleNotice.value = diag.value.title
})

onActivated(() => {
  load()
  loadLive()
  refreshDiag()
})

onBeforeUnmount(() => {
  stopTimers()
  stopLivePush()
  void band.stopLive()
  document.removeEventListener('visibilitychange', onVisible)
})

async function connectBand() {
  refreshDiag()
  if (!diag.value.canTry) {
    diagVisible.value = true
    return
  }
  try {
    // 持续实时模式：连接后保持 GATT 不断开，心率通知持续推送、电量每分钟刷新
    const snap = await band.startLive({
      onHr: (hr) => { if (hr != null) latestLiveHr.value = hr },
      onBattery: (b) => { if (b != null) latestLiveBattery.value = b },
      onLost: () => {
        stopLivePush()
        ElMessage.warning({ message: '手环蓝牙连接已断开（自动重连失败）', duration: 6000 })
      },
    })
    if (!snap)
      return

    const name = /band|手环/i.test(snap.ble_name) ? snap.ble_name : `小米手环（${snap.ble_name}）`
    const bound = await deviceApi.bindDevice({
      name, model: snap.firmware ? `固件 ${snap.firmware}` : undefined,
      platform: 'xiaomi', ble_name: snap.ble_name, battery: snap.battery ?? undefined,
      bind_source: 'ble',
    })
    liveDeviceId.value = bound.device.id
    const metric: Partial<DeviceMetric> = {
      steps: snap.steps ?? undefined,
      hr_avg: snap.heart_rate ?? undefined,
      source: 'ble',
    }
    await deviceApi.syncMetrics(bound.device.id, { metrics: [metric], battery: snap.battery ?? undefined })

    const got: string[] = []
    if (snap.steps != null) got.push(`步数 ${snap.steps}`)
    if (snap.battery != null) got.push(`电量 ${snap.battery}%`)
    got.push('心率实时订阅中')
    ElMessage.success({ message: `已连接：${got.join('，')}`, duration: 5000 })
    if (snap.unsupported.length)
      ElMessage.warning({ message: `部分数据没读到：${snap.unsupported.join('；')}，可用「导入手环数据」补齐`, duration: 8000 })

    // 持续实时期间，每 60 秒把最新心率/电量推给后端，
    // 让「实时」插值和三环锚定在真实读数上（静默失败，不打断演示）
    stopLivePush()
    liveDeviceId.value = bound.device.id
    if (snap.heart_rate != null) latestLiveHr.value = snap.heart_rate
    latestLiveBattery.value = snap.battery ?? null
    livePushTimer = window.setInterval(pushLiveMetrics, 60000)
    await load()
  } catch (e: any) {
    const msg: string = e?.message || String(e)
    if (msg.includes('CANCELLED')) {
      // 用户手动取消 或 选择器里一台设备都没有（手环被占用 / 附近设备权限未开）
      // 直接给排查清单入口，比只弹一句提示有用
      scanHelpVisible.value = true
      return
    }
    refreshDiag()
    if (msg.includes('INSECURE') || msg.includes('安全上下文')) {
      ElMessage.warning({ message: '手机上蓝牙需要 https 入口，点「自检详情」看具体原因', duration: 6000 })
    } else {
      ElMessage.error({ message: `蓝牙同步失败：${msg}`, duration: 8000 })
    }
    diagVisible.value = true
  }
}

// ---- 持续实时的前端状态与后端推送 ----
const latestLiveHr = ref<number | null>(null)
const latestLiveBattery = ref<number | null>(null)
const liveDeviceId = ref<number | null>(null)
let livePushTimer: number | undefined

/** 把蓝牙持续读到的最新心率/电量推给后端（每分钟一次，静默失败） */
async function pushLiveMetrics() {
  if (!liveDeviceId.value || !band.liveOn.value) return
  const hr = latestLiveHr.value
  try {
    await deviceApi.syncMetrics(liveDeviceId.value, {
      metrics: [{ hr_avg: hr ?? undefined, source: 'ble' }],
      battery: latestLiveBattery.value ?? undefined,
    })
  } catch { /* 网络抖动不影响持续连接 */ }
}

function stopLivePush() {
  if (livePushTimer) { clearInterval(livePushTimer); livePushTimer = undefined }
  latestLiveHr.value = null
  latestLiveBattery.value = null
  liveDeviceId.value = null
}

/** 主动断开手环蓝牙 */
async function disconnectBand() {
  stopLivePush()
  await band.stopLive()
  ElMessage.info('已断开手环蓝牙连接')
}

// ---------------------------------------------------------------- 文件导入
const fileInput = ref<HTMLInputElement | null>(null)
const importVisible = ref(false)
const importPreviewData = ref<any>(null)
const importingFile = ref<File | null>(null)
const importing = ref(false)

function pickFile() {
  fileInput.value?.click()
}

async function onFileChange(ev: Event) {
  const file = (ev.target as HTMLInputElement).files?.[0]
  ;(ev.target as HTMLInputElement).value = ''
  if (!file) return
  try {
    importingFile.value = file
    importPreviewData.value = await deviceApi.importPreview(file)
    importVisible.value = true
  } catch {
    // 错误已由 http 拦截器弹过，这里只重置状态
    importingFile.value = null
  }
}

function closeImport() {
  importVisible.value = false
  importPreviewData.value = null
  importingFile.value = null
}

async function confirmImport() {
  if (!importingFile.value) return
  importing.value = true
  try {
    const r = await deviceApi.importFile(importingFile.value)
    ElMessage.success(`已导入 ${r.imported} 天数据到「${r.device.name}」`)
    closeImport()
    await load()
  } finally {
    importing.value = false
  }
}

// ---------------------------------------------------------------- 演示 / 打卡
async function simulate() {
  await ElMessageBox.confirm(
    '生成 14 天仿真手环数据（会标注为「演示数据」），用于没有手环时演示页面效果。继续？',
    '生成演示数据', { confirmButtonText: '生成', cancelButtonText: '取消', type: 'info' })
  const r = await deviceApi.simulateData(14)
  ElMessage.success(`已生成 ${r.generated} 天演示数据（${r.device.name}）`)
  await load()
}

async function stepsToCheckin(d: DeviceItem) {
  try {
    const r = await deviceApi.stepsToCheckin(d.id)
    ElMessage.success(`已按手环 ${r.steps} 步生成运动打卡：约 ${r.duration_min} 分钟，消耗 ${r.calories_burned} kcal（+${r.points_awarded} 分）`)
  } catch (e: any) {
    if (e?.response?.status !== 409 && e?.response?.status !== 400) throw e
  }
}

async function unbind(d: DeviceItem) {
  await ElMessageBox.confirm(
    `解绑「${d.name}」？它的历史手环数据会一并删除。`, '解绑设备',
    { confirmButtonText: '解绑', cancelButtonText: '取消', type: 'warning' })
  await deviceApi.removeDevice(d.id)
  ElMessage.success('已解绑')
  await load()
}

// ---------------------------------------------------------------- 手机侧自动同步（C 方案 / Apple 健康）
const syncInfo = ref<deviceApi.SyncStatus | null>(null)
const syncConfigVisible = ref(false)
const syncToken = ref('')
const syncTokenVisible = ref(false)
const syncBusy = ref(false)
let syncTimer: number | undefined

// 手机浏览器当前地址就是后端入口（Vite 已把 /api 代理到 8000），换 Wi-Fi 也不用改配置
const syncEndpoint = computed(() => `${window.location.origin}/api/devices/ingest`)
const syncPayloadJson = computed(() => JSON.stringify({
  sync_token: syncToken.value || '<点「生成 / 查看令牌」>',
  source: 'apple_health',
  steps: 8600,
  sleep_minutes: 438,
  hr_avg: 72,
  hr_resting: 61,
  calories: 210,
}, null, 2))
const syncConfigText = computed(() =>
  `上报地址（POST）：${syncEndpoint.value}\n` +
  `Header：Content-Type: application/json\n` +
  `Body：\n${syncPayloadJson.value}`)

async function loadSyncStatus() {
  try {
    syncInfo.value = await deviceApi.syncStatus()
  } catch {
    // 状态卡是增强项，取不到不打扰用户、也不影响手环主数据
  }
}

async function ensureSyncToken() {
  syncBusy.value = true
  try {
    const r = await deviceApi.issueSyncToken()
    syncToken.value = r.token
    await loadSyncStatus()
    return r
  } finally {
    syncBusy.value = false
  }
}

async function openSyncConfig() {
  syncConfigVisible.value = true
  if (!syncToken.value) await ensureSyncToken()
}

async function rotateToken() {
  await ElMessageBox.confirm(
    '轮换后旧令牌立刻失效，需要把 iPhone 快捷指令里的令牌一起换成新的。继续？',
    '轮换同步令牌', { confirmButtonText: '轮换', cancelButtonText: '取消', type: 'warning' })
  syncBusy.value = true
  try {
    const r = await deviceApi.rotateSyncToken()
    syncToken.value = r.token
    ElMessage.success('已生成新令牌，请同步更新手机上的快捷指令')
    await loadSyncStatus()
  } finally {
    syncBusy.value = false
  }
}

async function revokeToken() {
  await ElMessageBox.confirm(
    '停用后手机将不能再上报（已入库的历史数据保留），需要时重新生成令牌即可。继续？',
    '停用自动同步', { confirmButtonText: '停用', cancelButtonText: '取消', type: 'warning' })
  syncBusy.value = true
  try {
    await deviceApi.revokeSyncToken()
    syncToken.value = ''
    ElMessage.success('已停用自动同步')
    await loadSyncStatus()
  } finally {
    syncBusy.value = false
  }
}

async function runSyncDemo() {
  syncBusy.value = true
  try {
    const r = await deviceApi.runSyncDemo()
    ElMessage.success(r.refreshed
      ? '演示完成：令牌临期 → 自动刷新 → 重试上报成功，今日数据已更新'
      : '演示完成：模拟手机上报成功，今日数据已更新')
    await Promise.all([load(), loadLive(), loadSyncStatus()])
  } finally {
    syncBusy.value = false
  }
}

// 复制：HTTP 局域网地址下 navigator.clipboard 不可用，需要 textarea 兜底
async function copyText(text: string, what: string) {
  if (!text) return
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
    } else {
      const ta = document.createElement('textarea')
      ta.value = text
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(ta)
      if (!ok) throw new Error('copy failed')
    }
    ElMessage.success(`已复制${what}`)
  } catch {
    ElMessage.warning('复制失败，请长按文本手动复制')
  }
}

const fmtDate = (s?: string | null) => (s ? s.replace('T', ' ').slice(5, 16) : '从未同步')
const fmtSleep = (min?: number | null) =>
  min == null ? '--' : `${Math.floor(min / 60)} 小时 ${min % 60} 分`
const SOURCE_LABEL: Record<string, string> = {
  ble: '蓝牙直连', import: '文件导入', api: '第三方推送', manual: '手动', demo: '演示数据',
}
const percent = computed(() =>
  Math.min(100, Math.round(((liveSteps.value || 0) / stepGoal.value) * 100)))
const heroDash = computed(() => `${2 * Math.PI * 54 * percent.value / 100} ${2 * Math.PI * 54}`)

// 睡眠目标（分钟）：睡眠卡上的「目标 7 小时 30 分」用它
const sleepGoalMinutes = computed(() => rings.value?.sleep?.target || 450)

// ---------------------------------------------------------------- 睡眠结构卡
const sleepDetail = computed(() => rings.value?.sleep_detail || null)
const sleepDateText = computed(() => {
  const d = sleepDetail.value?.date
  if (!d) return ''
  return `${Number(d.slice(5, 7))} 月 ${Number(d.slice(8, 10))} 日晚`
})
const SLEEP_SEGMENTS = [
  { key: 'deep', label: '深睡', color: '#4f7f6a' },
  { key: 'light', label: '浅睡', color: '#8fae45' },
  { key: 'rem', label: '快速眼动', color: '#c9973a' },
  { key: 'awake', label: '清醒', color: '#d9e2c8' },
] as const
const sleepSegs = computed(() => {
  const d = sleepDetail.value
  if (!d || !d.total) return []
  return SLEEP_SEGMENTS.map((s) => {
    const min = (d as any)[s.key] || 0
    return { ...s, min, pct: Math.round((min / d.total) * 1000) / 10 }
  }).filter((s) => s.min > 0 || s.key !== 'awake')
})

// 自检项的状态 → 标签颜色
function stateType(s: string): 'success' | 'warning' | 'danger' {
  if (s === 'ok') return 'success'
  if (s === 'warn') return 'warning'
  return 'danger'
}
</script>

<template>
  <div class="page" v-loading="loading">
    <!-- 蓝牙环境提示 -->
    <el-alert v-if="bleNotice" type="warning" :closable="false" class="page-card env-tip"
              :title="bleNotice" />

    <!-- 今日手环数据（手机上的主角，接实时后数字会自己走） -->
    <div class="page-card hero">
      <div class="hero-head">
        <h3 class="page-title" style="margin:0"><AppIcon name="watch" :size="18" /> 今日手环数据</h3>
        <div class="hero-tags">
          <span class="live-tag" :class="{ off: !autoSync }">
            <i class="pulse" />{{ autoSync ? '实时同步中' : '已暂停' }}
          </span>
          <el-tag v-if="anchorIsDemo" type="info" size="small">模拟基线</el-tag>
          <el-switch v-model="autoSync" size="small" :loading="switching"
                     inline-prompt active-text="自动" inactive-text="手动"
                     @change="onSwitchChange" />
        </div>
      </div>

      <div class="hero-body">
        <div class="ring-wrap">
          <svg viewBox="0 0 120 120" class="ring">
            <circle cx="60" cy="60" r="54" fill="none" stroke="#eef4df" stroke-width="9" />
            <circle cx="60" cy="60" r="54" fill="none" stroke="#97c459" stroke-width="9"
                    stroke-linecap="round" :stroke-dasharray="heroDash"
                    transform="rotate(-90 60 60)" />
          </svg>
          <div class="ring-text">
            <b class="ring-num">{{ liveSteps.toLocaleString() }}</b>
            <span class="ring-label">步 / 目标 {{ stepGoal.toLocaleString() }}</span>
          </div>
        </div>

        <div class="metric-grid">
          <div class="metric"><span class="k">距离</span><b>{{ (today.distance_km || 0).toFixed(2) }}</b><span class="u">km</span></div>
          <div class="metric"><span class="k">活动消耗</span><b>{{ Math.round(liveCal) }}</b><span class="u">kcal</span></div>
          <div class="metric"><span class="k">活动时长</span><b>{{ today.active_minutes || 0 }}</b><span class="u">分钟</span></div>
          <div class="metric"><span class="k">实时心率</span><b>{{ liveHr ?? '--' }}</b><span class="u">次/分</span></div>
          <div class="metric"><span class="k">睡眠</span><b class="sleep">{{ fmtSleep(today.sleep_minutes) }}</b></div>
          <div class="metric"><span class="k">静息心率</span><b>{{ live?.today?.hr_resting ?? '--' }}</b><span class="u">次/分</span></div>
        </div>
      </div>

      <!-- 心率迷你走势 + 数据来源说明 -->
      <div class="live-foot">
        <svg viewBox="0 0 100 40" preserveAspectRatio="none" class="spark">
          <polyline v-if="hrSpark" :points="hrSpark" fill="none" stroke="#c96a5b"
                    stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round" />
        </svg>
        <span class="live-note">
          {{ updatedText }} · 每 {{ live?.interval || 60 }} 秒自动刷新 ·
          <template v-if="anchorIsDemo">还没有真实数据，按你的档案生成模拟基线</template>
          <template v-else>锚定今日真实总量 {{ (live?.today?.anchor_steps || 0).toLocaleString() }} 步</template>
        </span>
      </div>
    </div>

    <!-- 手机侧自动同步（C 方案：iPhone 快捷指令读 Apple 健康后定时上报） -->
    <div class="page-card sync-card">
      <div class="sync-head">
        <h3 class="page-title" style="margin:0"><AppIcon name="phone" :size="18" /> 手环自动同步</h3>
        <el-tag v-if="syncInfo?.configured" :type="syncInfo.is_stale ? 'warning' : (syncInfo.last_run?.status === 'failed' ? 'danger' : 'success')"
                size="small" effect="dark">
          {{ syncInfo.is_stale ? '待手机上报' : (syncInfo.last_run?.status === 'failed' ? '上次失败' : '同步正常') }}
        </el-tag>
        <el-tag v-else type="info" size="small" effect="plain">未配置</el-tag>
      </div>

      <div class="sync-stats">
        <div class="sync-stat">
          <span class="k">上次同步</span>
          <b>{{ syncInfo?.last_run?.at ? fmtDate(syncInfo.last_run.at) : '暂无记录' }}</b>
        </div>
        <div class="sync-stat">
          <span class="k">本次结果</span>
          <b :class="{ 'ok-text': syncInfo?.last_run?.status === 'success', 'err-text': syncInfo?.last_run?.status === 'failed' }">
            {{ syncInfo?.last_run ? (syncInfo.last_run.status === 'success' ? '成功' : syncInfo.last_run.status === 'partial' ? '部分成功' : '失败') : '--' }}
          </b>
        </div>
        <div class="sync-stat">
          <span class="k">数据来源</span>
          <b>{{ syncInfo?.source_label || '手机侧同步' }}</b>
        </div>
        <div class="sync-stat">
          <span class="k">近 7 天</span>
          <b>成功 {{ syncInfo?.ok_7d ?? 0 }} · 失败 {{ syncInfo?.failed_7d ?? 0 }}</b>
        </div>
      </div>

      <p class="sync-hint" :class="{ 'warn-text': syncInfo?.is_stale || syncInfo?.last_run?.status === 'failed' }">
        {{ syncInfo?.hint || '正在读取同步状态…' }}
      </p>

      <div v-if="syncInfo?.credential" class="sync-cred">
        <span>令牌 {{ syncInfo.credential.masked }}</span>
        <span>· 剩余 {{ syncInfo.credential.days_left }} 天</span>
        <span v-if="syncInfo.credential.auto_renew">· 上报后自动续期</span>
      </div>

      <div class="sync-actions">
        <el-button type="primary" size="small" @click="openSyncConfig">配置同步令牌</el-button>
        <el-button size="small" :loading="syncBusy" @click="runSyncDemo">演示一次同步</el-button>
        <el-button size="small" plain :icon="Refresh" @click="loadSyncStatus" />
      </div>
      <p class="sync-note">
        {{ syncInfo?.note || '手机侧授权后上报，后端定时对账；ZIP 导入仍保留为兜底。' }}
      </p>
    </div>

    <!-- 近 7 天步数 -->
    <div class="page-card">
      <h3 class="page-title"><AppIcon name="chart" :size="18" /> 近 7 天步数</h3>
      <TrendChart :option="chartOption" height="200px" />
      <p class="sum-line">
        均值 <b>{{ summary?.avg_steps?.toLocaleString() || 0 }}</b> 步/天 ·
        累计 <b>{{ summary?.total_steps?.toLocaleString() || 0 }}</b> 步 ·
        平均心率 <b>{{ summary?.avg_hr || '--' }}</b> 次/分 ·
        平均睡眠 <b>{{ summary?.avg_sleep_minutes ? fmtSleep(summary.avg_sleep_minutes) : '--' }}</b>
      </p>
    </div>

    <!-- 睡眠记录卡（最近一晚的结构） -->
    <div class="page-card">
      <div class="sleep-head">
        <h3 class="page-title" style="margin:0"><AppIcon name="moon" :size="18" /> 睡眠记录</h3>
        <span v-if="sleepDateText" class="sleep-date">{{ sleepDateText }}</span>
      </div>

      <template v-if="sleepDetail">
        <div class="sleep-body">
          <div class="sleep-total">
            <b>{{ fmtSleep(sleepDetail.total) }}</b>
            <span>目标 {{ fmtSleep(sleepGoalMinutes) }}</span>
          </div>
          <div class="sleep-chart">
            <div class="sleep-bar">
              <i v-for="s in sleepSegs" :key="s.key"
                 :style="{ width: `${s.pct}%`, background: s.color }" />
            </div>
            <div class="sleep-legend">
              <span v-for="s in sleepSegs" :key="s.key" class="lg-item">
                <i :style="{ background: s.color }" />
                {{ s.label }} <b>{{ s.min }}</b> 分 · {{ s.pct }}%
              </span>
            </div>
          </div>
        </div>
        <p class="sleep-comment">{{ sleepDetail.comment }}</p>
      </template>
      <p v-else class="empty-tip">
        还没有睡眠数据。用「导入手环数据」上传小米运动健康导出包，或开启自动同步后这里会显示最近一晚的睡眠结构。
      </p>
    </div>

    <!-- 操作区 -->
    <div class="page-card">
      <h3 class="page-title"><AppIcon name="link" :size="18" /> 连接手环</h3>
      <div class="action-row">
        <el-button
          v-if="!band.liveOn.value"
          type="primary" size="large" :loading="band.connecting.value" @click="connectBand">
          {{ band.connecting.value ? '蓝牙连接中…' : '蓝牙连接手环（实时）' }}
        </el-button>
        <el-button v-else size="large" type="warning" plain @click="disconnectBand">
          <AppIcon name="power" :size="18" /> 断开手环连接
        </el-button>
        <el-button size="large" :icon="Upload" @click="pickFile">导入手环数据</el-button>
        <el-button size="large" :icon="VideoPlay" @click="simulate">生成演示数据</el-button>
      </div>
      <div v-if="band.liveOn.value" class="live-bar">
        <el-tag type="success" size="small" effect="dark">
          {{ band.reconnecting.value ? '重连中…' : '蓝牙实时中' }}
        </el-tag>
        <span class="live-item"><AppIcon name="heart" :size="18" /> {{ band.liveHr.value ?? '—' }} 次/分</span>
        <span class="live-item"><AppIcon name="battery" :size="18" /> {{ band.liveBattery.value != null ? `${band.liveBattery.value}%` : '—' }}</span>
        <span class="live-name">{{ band.liveName.value }}</span>
      </div>
      <p class="action-tip">
        连接后会保持蓝牙不断开：心率实时跳动、电量每分钟刷新，最新读数每分钟同步到后端；
        小米手环 4 以后步数加密，读不到属于正常，完整数据请用「导入手环数据」或「手环自动同步」。
      </p>

      <!-- 蓝牙环境状态：不可用时就地说清原因，绝不静默 -->
      <div class="ble-status">
        <el-tag :type="diag.canTry ? 'success' : 'danger'" size="small" effect="plain">
          {{ diag.canTry ? '蓝牙环境可用' : '蓝牙不可用' }}
        </el-tag>
        <span class="ble-status-text">{{ diag.title }}</span>
        <el-button link type="primary" size="small" @click="diagVisible = true">自检详情</el-button>
        <el-button link type="warning" size="small" @click="scanHelpVisible = true">选择器里找不到手环？</el-button>
        <el-button link type="primary" size="small" @click="helpVisible = true">手环数据怎么上传</el-button>
      </div>

      <input ref="fileInput" type="file" accept=".csv,.json,.xml,.txt,.zip" style="display:none" @change="onFileChange">
    </div>

    <!-- 已绑定设备 -->
    <div v-for="d in data?.items || []" :key="d.id" class="page-card device-card">
      <div class="device-head">
        <div>
          <b class="device-name">{{ d.name }}</b>
          <el-tag v-if="d.status === 'bound'" type="success" size="small" effect="plain">已绑定</el-tag>
          <el-tag v-else type="info" size="small" effect="plain">未连接</el-tag>
        </div>
        <div class="device-meta">
          <span v-if="d.battery != null" class="battery" :class="{ low: d.battery <= 20 }"><AppIcon name="battery" :size="18" /> {{ d.battery }}%</span>
          <span class="sync-time">{{ fmtDate(d.last_sync_at) }}（{{ SOURCE_LABEL[d.last_sync_source || ''] || '未同步' }}）</span>
        </div>
      </div>

      <div v-if="d.today" class="device-today">
        <span>今日 <b>{{ (d.today.steps || 0).toLocaleString() }}</b> 步</span>
        <span>心率 <b>{{ d.today.hr_avg ?? '--' }}</b></span>
        <span>消耗 <b>{{ Math.round(d.today.calories || 0) }}</b> kcal</span>
        <span>来源 <b>{{ SOURCE_LABEL[d.today.source] || d.today.source }}</b></span>
      </div>

      <div class="device-actions">
        <el-button size="small" type="primary" plain :icon="Refresh" :loading="band.connecting.value" @click="connectBand">蓝牙同步</el-button>
        <el-button size="small" type="success" plain :icon="Iphone" @click="stepsToCheckin(d)">步数转运动打卡</el-button>
        <el-button size="small" type="danger" plain :icon="Delete" @click="unbind(d)">解绑</el-button>
      </div>
    </div>

    <div v-if="data && !data.items.length" class="page-card empty-card">
      <p class="empty-tip">还没有绑定设备。戴上小米手环点上面「蓝牙连接手环」，或先用「生成演示数据」看看页面效果。</p>
    </div>

    <!-- 导入预览确认 -->
    <el-dialog v-model="importVisible" title="确认导入" width="420px">
      <template v-if="importPreviewData">
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="文件">{{ importingFile?.name }}</el-descriptions-item>
          <el-descriptions-item label="解析到">{{ importPreviewData.days }} 天数据</el-descriptions-item>
          <el-descriptions-item label="日期范围">{{ importPreviewData.start }} ~ {{ importPreviewData.end }}</el-descriptions-item>
          <el-descriptions-item label="包含字段">{{ (importPreviewData.fields || []).join('、') || '无' }}</el-descriptions-item>
        </el-descriptions>
        <el-table :data="importPreviewData.preview" size="small" style="margin-top:10px">
          <el-table-column v-for="f in (['metric_date', ...(importPreviewData.fields || [])]).slice(0, 6)"
                           :key="f" :prop="f" :label="f === 'metric_date' ? '日期' : f" min-width="70" />
        </el-table>
      </template>
      <template #footer>
        <el-button @click="closeImport">取消</el-button>
        <el-button type="primary" :loading="importing" @click="confirmImport">确认导入</el-button>
      </template>
    </el-dialog>

    <!-- 蓝牙环境自检 -->
    <el-dialog v-model="diagVisible" title="蓝牙环境自检" width="92%" style="max-width:460px">
      <div class="diag-list">
        <div v-for="it in diag.items" :key="it.label" class="diag-item">
          <div class="diag-row">
            <span class="diag-label">{{ it.label }}</span>
            <el-tag :type="stateType(it.state)" size="small" effect="plain">
              {{ it.state === 'ok' ? '通过' : it.state === 'warn' ? '注意' : '不满足' }}
            </el-tag>
          </div>
          <p class="diag-value">{{ it.value }}</p>
          <p v-if="it.hint" class="diag-hint">{{ it.hint }}</p>
        </div>
      </div>

      <div class="diag-advice">
        <b>怎么让手环数据进到网页：</b>
        <p v-if="diag.reason === 'WECHAT'">点右上角「…」→「在浏览器打开」，用 Chrome 打开同一个 https 地址再点蓝牙。</p>
        <p v-else-if="diag.reason === 'IOS'">iPhone 上浏览器都不支持，请用电脑 Chrome 连，或在手机上用「导入手环数据」。</p>
        <p v-else-if="diag.reason === 'INSECURE'">把地址栏的 http 换成 https（手机用启动脚本打印的 <code>https://192.168.x.x:5173</code>），首次访问点「高级 → 继续前往」。</p>
        <p v-else-if="diag.reason === 'NO_BLUETOOTH'">换 Chrome / Edge 打开；小米自带浏览器、UC、夸克里可能没有这个接口。</p>
        <p>即使环境通过，小米手环 4 以后（含手环 10）的步数通道加密，浏览器只能读到电量和心率。
          <b>要看步数/睡眠，用下面的「导入手环数据」。</b></p>
      </div>

      <template #footer>
        <el-button @click="refreshDiag">重新自检</el-button>
        <el-button type="primary" @click="helpVisible = true; diagVisible = false">手环数据怎么上传</el-button>
      </template>
    </el-dialog>

    <!-- 蓝牙选择器里找不到手环：按概率排序的排查清单 -->
    <el-dialog v-model="scanHelpVisible" title="选择器里找不到小米手环 10？" width="92%" style="max-width:520px">
      <el-alert type="warning" :closable="false" show-icon class="scan-lead"
                title="最常见原因是手环正被「小米运动健康」App 占用：BLE 设备一旦被某个 App 连上就会停止广播，浏览器就扫不到它。" />
      <ol class="help-steps">
        <li>
          <b>① 先让手环「空出来」（命中率最高）</b>
          <p>打开「小米运动健康 / Zepp Life」→ 设置里<b>解绑手环</b>，或到系统蓝牙设置把已配对的「Xiaomi Band / 小米手环」<b>取消配对 / 忽略</b>；
            再清掉 App 后台（或临时开一下飞行模式再关蓝牙重开）。手环屏幕点亮、贴近手机（1 米内），然后回到本页重新点连接。</p>
        </li>
        <li>
          <b>② 给 Edge 授权「附近的设备」，不只是位置</b>
          <p>安卓 12+ 把蓝牙扫描归到「附近的设备」权限：设置 → 应用 → Edge → 权限 → <b>附近的设备 = 允许</b>；
            同时确认「位置信息」已允许、系统的定位服务开关是开的。部分国产 ROM 默认是拒绝，不会主动弹授权。</p>
        </li>
        <li>
          <b>③ 确认手环真的在广播</b>
          <p>装一个 <b>nRF Connect</b>（或任意 BLE 扫描器）看能否扫到手环：能扫到 → 是第 ①②步（被占用/权限）；
            nRF 也扫不到 → 手环处于已连接态或省电，先解绑/重启手环。</p>
        </li>
        <li>
          <b>④ 用 Chrome 交叉验证</b>
          <p>Edge 安卓版对 Web Bluetooth 的实现偶有差异；同一 https 地址换 <b>Chrome</b> 打开再试一次。
            （微信/QQ/夸克/UC/厂商自带浏览器一律不行，它们没有系统蓝牙选择器。）</p>
        </li>
        <li>
          <b>⑤ 仍然不行时</b>
          <p>把选择器里能看到的其他 BLE 设备截个图发我：如果连耳机/手表都看不到，多半是系统扫描权限；
            只有手环看不到，就基本确定是「被 App 占用/未解绑」。</p>
        </li>
      </ol>
      <p class="scan-note">提示：即使连上，小米手环 4 以后（含手环 10）步数通道加密，网页只能读到心率 / 电量 / 固件；
        步数、睡眠、消耗请用「导入手环数据」或「手环自动同步」。</p>
      <template #footer>
        <el-button @click="scanHelpVisible = false">知道了</el-button>
        <el-button type="primary" @click="scanHelpVisible = false; connectBand()">按上面调好，重新连接</el-button>
      </template>
    </el-dialog>

    <!-- 手环 10 真实数据上传指引 -->
    <el-dialog v-model="helpVisible" title="把小米手环 10 的数据放到网页上" width="92%" style="max-width:520px">
      <ol class="help-steps">
        <li>
          <b>在「小米运动健康」App 里导出数据</b>
          <p>我的 → 设置 → 找「数据导出 / 个人信息副本 / 导出数据」（版本不同位置略有差异，也可在设置里搜「导出」）。
            App 会把数据包发到你的小米账号邮箱，或在手机文件里生成一个 <code>.zip</code>。</p>
        </li>
        <li>
          <b>把 zip 直接传上来</b>
          <p>点下面的「导入手环数据」，选这个 zip。系统会自动解开、找到里面的 CSV/JSON，按天合并成步数/心率/睡眠。</p>
        </li>
        <li>
          <b>确认预览再入库</b>
          <p>预览会显示「解析到几天、日期范围、包含哪些字段」，确认无误后入库。
            导入后仪表盘、数据追踪、运动打卡都会用这份真实数据。</p>
        </li>
      </ol>
      <el-alert type="info" :closable="false" show-icon
                title="没带手环 / 还没导出也能先看效果：点「生成演示数据」，页面会标注「演示数据」。" />
      <template #footer>
        <el-button @click="helpVisible = false">知道了</el-button>
        <el-button type="primary" @click="helpVisible = false; pickFile()">去选文件</el-button>
      </template>
    </el-dialog>

    <!-- 手机自动同步配置：令牌 + 上报地址 + 快捷指令 JSON，一键复制 -->
    <el-dialog v-model="syncConfigVisible" title="配置 iPhone 快捷指令（授权一次，之后自动同步）"
               width="92%" style="max-width:560px">
      <el-alert type="info" :closable="false" show-icon class="sync-setup-tip"
                title="iPhone 用「快捷指令」读取 Apple 健康，定时把步数/睡眠/心率 POST 到本项目；不用再手动导出 ZIP。" />
      <el-alert type="success" :closable="false" show-icon class="sync-setup-tip"
                title="安卓 Gadgetbridge 用户：用下面同样的「上报地址 + 同步令牌」填进 Termux 同步器配置即可，来源会自动显示为 Gadgetbridge 手环直连上报。" />

      <div class="setup-row">
        <span class="setup-label">① 上报地址（POST）</span>
        <div class="setup-line">
          <code class="setup-code">{{ syncEndpoint }}</code>
          <el-button size="small" @click="copyText(syncEndpoint, '上报地址')">复制</el-button>
        </div>
        <p class="setup-sub">手机与电脑须连同一 Wi-Fi；换网络后回来点「复制」取最新地址。</p>
      </div>

      <div class="setup-row">
        <span class="setup-label">② 同步令牌（长期有效，已加密存于后端）</span>
        <div class="setup-line">
          <code class="setup-code token">{{ syncTokenVisible ? (syncToken || '正在生成…') : (syncInfo?.credential?.masked || '点右侧「显示」') }}</code>
          <el-button size="small" @click="syncTokenVisible = !syncTokenVisible">{{ syncTokenVisible ? '隐藏' : '显示' }}</el-button>
          <el-button size="small" type="primary" plain :disabled="!syncToken" @click="copyText(syncToken, '令牌')">复制令牌</el-button>
        </div>
        <p class="setup-sub">令牌只在这里经登录态展示；撤回或轮换后旧令牌立刻失效。</p>
      </div>

      <div class="setup-row">
        <span class="setup-label">③ 快捷指令「获取 URL 内容」的请求体（JSON）</span>
        <pre class="setup-json">{{ syncPayloadJson }}</pre>
        <div class="setup-line">
          <el-button size="small" @click="copyText(syncPayloadJson, 'JSON 请求体')">复制 JSON</el-button>
          <el-button size="small" @click="copyText(syncConfigText, '完整配置')">复制完整配置</el-button>
        </div>
        <p class="setup-sub">把快捷指令里查到的健康样本数值填进对应字段，不传 metric_date 就按当天入库；同一天重复推送覆盖更新，不会产生重复行。</p>
      </div>

      <div class="setup-row">
        <span class="setup-label">④ 管理</span>
        <div class="setup-line">
          <el-button size="small" :loading="syncBusy" @click="rotateToken">轮换令牌</el-button>
          <el-button size="small" type="danger" plain :loading="syncBusy" @click="revokeToken">停用自动同步</el-button>
        </div>
      </div>

      <p class="setup-foot">逐动作配置步骤见项目里的《iPhone 快捷指令配置清单》；ZIP 导入与蓝牙直连不受影响，仍是兜底。</p>
      <template #footer>
        <el-button type="primary" @click="syncConfigVisible = false">完成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.env-tip { padding: 10px 14px; }

.hero-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.hero-tags { display: flex; align-items: center; gap: 8px; }
.live-tag {
  display: inline-flex; align-items: center; gap: 5px; font-size: 11px;
  color: #67c23a; background: #f0f9eb; border-radius: 10px; padding: 2px 8px;
}
.live-tag.off { color: #909399; background: #f4f4f5; }
.pulse {
  width: 6px; height: 6px; border-radius: 50%; background: #67c23a;
  animation: pulse 1.6s ease-in-out infinite;
}
.live-tag.off .pulse { background: #c0c4cc; animation: none; }
@keyframes pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: .35; transform: scale(.7); }
}
.live-foot {
  margin-top: 12px; display: flex; align-items: center; gap: 10px;
  border-top: 1px dashed #ebeef5; padding-top: 8px;
}
.spark { width: 96px; height: 34px; flex: none; }
.live-note { font-size: 11px; color: #909399; line-height: 1.5; }

.hero-body { display: flex; gap: 18px; align-items: center; flex-wrap: wrap; }
.ring-wrap { position: relative; width: 148px; height: 148px; flex: none; }
.ring { width: 100%; height: 100%; }
.ring-text {
  position: absolute; inset: 0; display: flex; flex-direction: column;
  align-items: center; justify-content: center; gap: 2px;
}
.ring-num { font-size: 22px; font-weight: 700; }
.ring-label { font-size: 10px; color: #909399; text-align: center; }

.metric-grid {
  flex: 1; min-width: 260px;
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px 8px;
}
.metric {
  display: flex; flex-direction: column; background: #f7f9fc;
  border-radius: 10px; padding: 10px 12px; gap: 2px;
}
.metric .k { font-size: 11px; color: #909399; }
.metric b { font-size: 17px; color: #303133; }
.metric .sleep { font-size: 14px; }
.metric .u { font-size: 11px; color: #909399; }

.sum-line { font-size: 12px; color: #909399; margin: 10px 0 0; }
.sum-line b { color: #303133; }

/* ---------------- 睡眠记录卡 ---------------- */
.sleep-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
.sleep-date { font-size: 12px; color: #909399; }
.sleep-body {
  display: flex; gap: 22px; align-items: center; flex-wrap: wrap;
  margin-top: 12px;
}
.sleep-total { display: flex; flex-direction: column; gap: 4px; flex: none; }
.sleep-total b { font-size: 22px; font-weight: 700; color: #303133; }
.sleep-total span { font-size: 11px; color: #909399; }
.sleep-chart { flex: 1 1 280px; min-width: 260px; display: flex; flex-direction: column; gap: 10px; }
.sleep-bar {
  display: flex; height: 16px; border-radius: 8px; overflow: hidden;
  background: #f0f2f5;
}
.sleep-bar i { display: block; height: 100%; }
.sleep-legend { display: flex; flex-wrap: wrap; gap: 8px 16px; }
.lg-item { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: #606266; }
.lg-item i { width: 10px; height: 10px; border-radius: 3px; }
.lg-item b { color: #303133; }
.sleep-comment {
  margin: 12px 0 0; padding: 8px 12px; border-radius: 8px;
  background: #f7f9fc; font-size: 12px; color: #606266; line-height: 1.6;
}

.action-row { display: flex; gap: 10px; flex-wrap: wrap; }
.action-tip { font-size: 12px; color: #909399; margin: 12px 0 0; line-height: 1.6; }

.ble-status {
  display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
  margin-top: 10px; padding: 8px 12px; border-radius: 8px; background: #f7f9fc;
}
.ble-status-text { font-size: 12px; color: #606266; flex: 1 1 200px; }

/* 蓝牙持续实时的状态条 */
.live-bar {
  display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
  margin-top: 10px; padding: 8px 12px; border-radius: 8px;
  background: #eefaf3; border: 0.5px solid #b7e2cd;
}
.live-item { font-size: 14px; color: #1f7a4d; font-weight: 500; font-variant-numeric: tabular-nums; }
.live-name { font-size: 12px; color: #909399; margin-left: auto; }

.diag-list { display: flex; flex-direction: column; gap: 10px; }
.diag-item { border: 1px solid #ebeef5; border-radius: 8px; padding: 10px 12px; }
.diag-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.diag-label { font-size: 13px; font-weight: 600; color: #303133; }
.diag-value { margin: 6px 0 0; font-size: 12px; color: #606266; word-break: break-all; }
.diag-hint { margin: 4px 0 0; font-size: 12px; color: #e6a23c; line-height: 1.5; }
.diag-advice { margin-top: 14px; padding: 10px 12px; background: #f7f9fc; border-radius: 8px; font-size: 12px; color: #606266; line-height: 1.7; }
.diag-advice p { margin: 4px 0 0; }
.diag-advice code { background: #eef2f7; padding: 1px 4px; border-radius: 3px; }

.help-steps { margin: 0; padding-left: 18px; font-size: 13px; color: #303133; line-height: 1.7; }
.help-steps li { margin-bottom: 10px; }
.help-steps p { margin: 2px 0 0; font-size: 12px; color: #909399; line-height: 1.6; }
.help-steps code { background: #eef2f7; padding: 1px 4px; border-radius: 3px; }
.scan-lead { margin-bottom: 12px; }
.scan-note { margin: 12px 0 0; font-size: 12px; color: #909399; line-height: 1.6; }

.device-head { display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; align-items: baseline; }
.device-name { font-size: 15px; margin-right: 8px; }
.device-meta { display: flex; gap: 12px; font-size: 12px; color: #909399; }
.battery.low { color: #f56c6c; }
.device-today {
  display: flex; gap: 16px; flex-wrap: wrap; font-size: 13px; color: #606266;
  background: #f7f9fc; border-radius: 8px; padding: 8px 12px; margin: 10px 0;
}
.device-actions { display: flex; gap: 8px; flex-wrap: wrap; }

.empty-card { text-align: center; padding: 40px 20px; }
.empty-tip { color: #909399; font-size: 13px; margin: 0; }

/* ---------------- 手机侧自动同步状态卡 ---------------- */
.sync-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.sync-stats {
  display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px;
  margin: 12px 0 10px;
}
.sync-stat {
  display: flex; flex-direction: column; gap: 4px;
  background: #f7f9fc; border-radius: 8px; padding: 8px 10px;
}
.sync-stat .k { font-size: 11px; color: #909399; }
.sync-stat b { font-size: 13px; color: #303133; word-break: break-all; }
.ok-text { color: #67c23a; }
.err-text { color: #f56c6c; }
.warn-text { color: #e6a23c; }
.sync-hint {
  margin: 0; padding: 8px 10px; border-radius: 8px; background: #f0f9eb;
  font-size: 12px; line-height: 1.6; color: #606266;
}
.sync-hint.warn-text { background: #fdf6ec; }
.sync-cred { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 10px; font-size: 11px; color: #909399; }
.sync-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
.sync-note { margin: 10px 0 0; font-size: 11px; line-height: 1.6; color: #a8abb2; }

.sync-setup-tip { margin-bottom: 14px; }
.setup-row { margin-bottom: 14px; }
.setup-label { display: block; font-size: 13px; font-weight: 600; color: #303133; margin-bottom: 6px; }
.setup-line { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.setup-code {
  flex: 1 1 220px; min-width: 0; padding: 7px 10px; border-radius: 6px;
  background: #f4f6f9; font-size: 12px; color: #303133; word-break: break-all;
}
.setup-code.token { letter-spacing: .5px; }
.setup-sub { margin: 6px 0 0; font-size: 11px; line-height: 1.6; color: #909399; }
.setup-json {
  margin: 0 0 8px; padding: 10px 12px; border-radius: 8px; background: #f7f9fc;
  font-size: 11px; line-height: 1.6; color: #303133; white-space: pre-wrap;
  word-break: break-all; max-height: 200px; overflow: auto;
}
.setup-foot { margin: 4px 0 0; font-size: 11px; line-height: 1.6; color: #909399; }

/* 手机上：指标网格 2 列、圆环居中 */
@media (max-width: 768px) {
  .hero-body { flex-direction: column; }
  .ring-wrap { width: 132px; height: 132px; }
  .metric-grid { grid-template-columns: repeat(2, 1fr); width: 100%; }
  .action-row :deep(.el-button) { flex: 1 1 100%; margin-left: 0; }
  .device-actions :deep(.el-button) { flex: 1 1 45%; margin-left: 0; }
  .sleep-body { flex-direction: column; align-items: flex-start; gap: 14px; }
  /* 桌面端 flex-basis:280px 是横向基准；竖排后它会变成「高度」把卡片撑高，这里必须重置 */
  .sleep-chart { flex: none; width: 100%; }
  /* 同步状态卡：4 列改 2 列，避免手机端数字被挤断行 */
  .sync-stats { grid-template-columns: repeat(2, 1fr); }
  .sync-actions :deep(.el-button) { flex: 1 1 45%; margin-left: 0; }
}

/* ============ 手机端：纸绿主题 ============ */
@media (max-width: 768px) {
  .hero-head { gap: 8px; }
  .hero-tags { gap: 6px; }
  .live-tag { color: #5d7c1f; background: var(--mint); border-radius: 999px; padding: 3px 9px; font-weight: 700; }
  .live-tag .pulse { background: #6f9226; }
  .live-tag.off { color: var(--muted); background: #f1f5e6; }
  .live-tag.off .pulse { background: #b5bdac; }
  .ring-num { font-size: 22px; color: var(--ink); font-weight: 800; }
  .ring-label { color: var(--muted); }
  .live-foot { border-top: 1px dashed var(--line); }
  .live-note { color: var(--muted); }
  .metric-grid { gap: 8px; }
  .metric { background: var(--mint); border-radius: 14px; padding: 9px 10px; }
  .metric .k { color: var(--muted); }
  .metric b { color: var(--ink); font-weight: 800; }
  .metric .u { color: var(--muted); }
  .sum-line { color: var(--muted); }
  .sum-line b { color: var(--ink); }
  .sleep-date { color: var(--muted); }
  .sleep-total b { color: var(--ink); font-weight: 800; }
  .sleep-total span { color: var(--muted); }
  .sleep-bar { background: #edf3df; }
  .lg-item { color: var(--ink-2); }
  .lg-item b { color: var(--ink); }
  .sleep-comment { background: #f7faee; border-radius: 14px; color: var(--ink-2); }
  .action-tip { color: var(--muted); }
  .ble-status { background: #f7faee; border-radius: 14px; }
  .ble-status-text { color: var(--ink-2); }
  .live-bar { background: var(--mint); border-color: #d3e79f; border-radius: 14px; }
  .live-item { color: #3f4639; font-weight: 700; }
  .live-name { color: var(--muted); }
  .diag-item { border-color: var(--line); border-radius: 14px; background: #fff; }
  .diag-label { color: var(--ink); font-weight: 800; }
  .diag-value { color: var(--ink-2); }
  .diag-hint { color: var(--amber); }
  .diag-advice { background: #f7faee; border-radius: 14px; color: var(--ink-2); }
  .diag-advice code, .help-steps code { background: var(--mint); color: #4d6b12; }
  .help-steps { color: var(--ink); font-size: 12.5px; }
  .help-steps p { color: var(--muted); }
  .scan-note { color: var(--muted); }
  .device-head .device-name { color: var(--ink); font-weight: 800; }
  .device-meta { color: var(--muted); }
  .battery.low { color: var(--red); }
  .device-today { background: #f7faee; border-radius: 14px; color: var(--ink-2); }
  .device-actions { gap: 6px; }
  .device-actions :deep(.el-button) { box-shadow: none; }
  .empty-tip { color: var(--muted); font-size: 12px; }
  .sync-stats { gap: 8px; }
  .sync-stat { background: #f7faee; border-radius: 14px; padding: 9px 10px; }
  .sync-stat .k { color: var(--muted); }
  .sync-stat b { color: var(--ink); }
  .ok-text { color: #6f9226; }
  .err-text { color: var(--red); }
  .warn-text { color: var(--amber); }
  .sync-hint { background: var(--mint); border-radius: 14px; color: var(--ink-2); }
  .sync-hint.warn-text { background: var(--amber-bg); }
  .sync-cred { color: var(--muted); }
  .sync-note { color: #9aa38f; }
  .sync-actions :deep(.el-button), .action-row :deep(.el-button) { box-shadow: none; }
  .setup-label { color: var(--ink); font-weight: 800; }
  .setup-code { background: #f7faee; border-radius: 12px; color: var(--ink); }
  .setup-sub { color: var(--muted); }
  .setup-json { background: #f7faee; border-radius: 14px; color: var(--ink); }
  .setup-foot { color: var(--muted); }
}
</style>
