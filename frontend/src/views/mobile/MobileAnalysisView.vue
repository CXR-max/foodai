<script setup lang="ts">
// 个人分析：体检报告 + 综合结论（现状/归因/预测/动作）+ 基线对比
// 数据全部来自后端 /api/checkups/analysis，阈值由个人身高体重体脂推，不用通用常量
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import * as checkupApi from '@/api/checkup'
import type { CheckupAnalysis, CatalogField, PlanImpact, TrendSeries } from '@/api/checkup'
import { assetUrl } from '@/api/http'

const route = useRoute()
const router = useRouter()

// 直接打开 /m/analysis 时没有可回退的历史，兜底回日程页
function closeSheet() {
  if (window.history.state?.back) router.back()
  else router.push('/m/schedule')
}

const data = ref<CheckupAnalysis | null>(null)
const loading = ref(true)

// 弹层内部按 5 个 tab 分（导入 / 指标 / 分析 / 前后对比 / 调整），不再一页铺开
type TabKey = 'import' | 'metrics' | 'analysis' | 'compare' | 'adjust'
const TABS: { key: TabKey; label: string }[] = [
  { key: 'import', label: '导入体检' },
  { key: 'metrics', label: '指标' },
  { key: 'analysis', label: '分析' },
  { key: 'compare', label: '前后对比' },
  { key: 'adjust', label: '调整' },
]
const TAB_KEYS = TABS.map((t) => t.key)

// 日程页的「查看分析 / 导入体检」按钮带 ?tab= 进来，直接落到对应 tab
function queryTab(): TabKey | null {
  const q = String(route.query.tab || '')
  return (TAB_KEYS as string[]).includes(q) ? (q as TabKey) : null
}

const tab = ref<TabKey>(queryTab() || 'import')
const firstLoadDone = ref(false)

async function load() {
  loading.value = true
  try {
    data.value = await checkupApi.getAnalysis()
    if (data.value?.trend?.series?.length && !trendKey.value) {
      trendKey.value = data.value.trend.series[0].key
    }
    // 有报告就直接落在「分析」，没有报告落在「导入」；带 ?tab= 时以参数为准
    if (!firstLoadDone.value) {
      tab.value = queryTab() || (data.value?.has_report ? 'analysis' : 'import')
      firstLoadDone.value = true
    }
  } finally {
    loading.value = false
  }
}

// ---------------- 体检 → 方案，改了什么 ----------------
const impact = ref<PlanImpact | null>(null)
const impactOpen = ref(false)
const impactBusy = ref(false)

async function loadImpact() {
  try {
    impact.value = await checkupApi.getPlanImpact()
  } catch {
    // 方案联动是增值信息，取不到不影响主流程
  }
}

async function applyImpact() {
  impactBusy.value = true
  try {
    const r = await checkupApi.applyPlanImpact()
    if (r.ok) {
      ElMessage.success(r.summary || '已按体检结果替换菜品')
      await Promise.all([loadImpact(), load()])
    } else {
      ElMessage.warning(r.message || '这次没有需要替换的菜')
    }
  } finally {
    impactBusy.value = false
  }
}

async function revertImpact() {
  try {
    await ElMessageBox.confirm('方案会恢复到替换前的菜品，确定撤销？', '撤销体检联动', {
      confirmButtonText: '撤销',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch {
    return
  }
  const r = await checkupApi.revertPlanImpact()
  ElMessage[r.ok ? 'success' : 'warning'](r.message || '已处理')
  await loadImpact()
}

// ---------------- 多期趋势 ----------------
const trendKey = ref('')
const seriesList = computed(() => data.value?.trend?.series || [])
const activeTrend = computed(
  () => seriesList.value.find((s) => s.key === trendKey.value) || seriesList.value[0] || null,
)
watch(seriesList, (list) => {
  if (list.length && !list.some((s) => s.key === trendKey.value)) trendKey.value = list[0].key
})

function md(d?: string | null) {
  if (!d) return ''
  const dt = new Date(`${d}T00:00:00`)
  return `${dt.getMonth() + 1}/${dt.getDate()}`
}

/** 折线图坐标：把参考区间也纳入 y 轴范围，否则目标线跑出画布 */
const chart = computed(() => {
  const s: TrendSeries | null = activeTrend.value
  if (!s || s.points.length < 2) return null
  const W = 320
  const H = 138
  const L = 8
  const R = 8
  const T = 12
  const B = 24
  const vals = s.points.map((p) => p.value)
  let lo = Math.min(...vals)
  let hi = Math.max(...vals)
  if (s.ref) {
    lo = Math.min(lo, s.ref[0])
    hi = Math.max(hi, s.ref[1])
  }
  const pad = (hi - lo) * 0.16 || Math.max(1, hi * 0.1)
  lo -= pad
  hi += pad
  const x = (i: number) => L + ((W - L - R) * i) / (s.points.length - 1)
  const y = (v: number) => T + (H - T - B) * (1 - (v - lo) / (hi - lo))
  const line = s.points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')
  const band = s.ref
    ? { y: y(Math.min(s.ref[1], hi)), h: Math.max(1, y(Math.max(s.ref[0], lo)) - y(Math.min(s.ref[1], hi))) }
    : null
  return {
    W,
    H,
    line,
    band,
    dots: s.points.map((p, i) => ({ cx: x(i), cy: y(p.value), ...p })),
    labels: s.points.map((p, i) => ({ x: x(i), text: md(p.date), last: i === s.points.length - 1 })),
  }
})

const trendVerdict = computed(() => {
  const s = activeTrend.value
  if (!s) return ''
  const d = Math.abs(s.delta)
  if (d < 1e-9) return `两期都是 ${s.last}${s.unit}，没有变化`
  const arrow = s.delta < 0 ? '下降' : '上升'
  return `从 ${s.first}${s.unit} ${arrow}到 ${s.last}${s.unit}，变化 ${d.toFixed(s.decimals)}${s.unit}`
})

const recheckLeft = computed(() => {
  const r = data.value?.recheck
  if (!r?.has_plan || r.days_left === undefined) return ''
  if (r.days_left < 0) return `已过期 ${-r.days_left} 天`
  if (r.days_left === 0) return '就是今天'
  return `还有 ${r.days_left} 天`
})

// ---------------- 文案 ----------------
const weekday = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
function dateText(d?: string | null) {
  if (!d) return '—'
  const dt = new Date(`${d}T00:00:00`)
  return `${dt.getMonth() + 1}月${dt.getDate()}日 ${weekday[dt.getDay()]}`
}
const SOURCE_LABEL: Record<string, string> = { manual: '手动录入', photo: '拍照导入', pdf: 'PDF 导入' }
const statusText = (s: string) => (s === 'high' ? '偏高' : s === 'low' ? '偏低' : '正常')

const SECTIONS = [
  { key: 'now', title: '现状', icon: 'chart' },
  { key: 'cause', title: '归因', icon: 'search' },
  { key: 'forecast', title: '预测', icon: 'insights' },
  { key: 'actions', title: '建议动作', icon: 'check' },
] as const

const sections = computed(() =>
  SECTIONS.map((s) => ({
    key: s.key,
    title: s.title,
    icon: s.icon,
    text: data.value?.sections?.[s.key]?.text || '',
    chips: data.value?.sections?.[s.key]?.chips || [],
  })).filter((s) => s.text),
)

// ---------------- 导入 ----------------
const sheetOpen = ref(false)
const step = ref<'mode' | 'form'>('mode')
const catalog = ref<{ key: string; name: string; items: CatalogField[] }[]>([])
const form = reactive({
  check_date: new Date().toISOString().slice(0, 10),
  source: 'manual' as 'manual' | 'photo' | 'pdf',
  hospital: '',
  note: '',
  file_path: '' as string,
  fileName: '',
})
const values = reactive<Record<string, string>>({})
const saving = ref(false)
const scanning = ref(false)
// 识别结果摘要：让用户知道「认出了几项 / 哪几项没填进去 / 哪里要核对」
const scanMeta = ref<{
  count: number
  warnings: string[]
  unmatched: { name: string; value: number; unit: string }[]
} | null>(null)
const photoInput = ref<HTMLInputElement | null>(null)
const pdfInput = ref<HTMLInputElement | null>(null)

async function choose(mode: 'photo' | 'pdf' | 'manual') {
  if (!catalog.value.length) {
    const r = await checkupApi.getCatalog()
    catalog.value = r.groups
  }
  if (mode === 'photo') {
    photoInput.value?.click()
    return
  }
  if (mode === 'pdf') {
    pdfInput.value?.click()
    return
  }
  form.source = 'manual'
  form.file_path = ''
  form.fileName = ''
  scanMeta.value = null
  for (const k of Object.keys(values)) delete values[k]
  step.value = 'form'
  sheetOpen.value = true
}

/** 上传后直接识别：结果只做预填，用户核对原件后才保存 */
async function onFile(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (file.size > 10 * 1024 * 1024) {
    ElMessage.warning('文件超过 10 MB，请压缩后再传')
    return
  }
  scanning.value = true
  try {
    const r = await checkupApi.scanCheckup(file)
    if (!r.is_report) {
      ElMessage.warning('这张看起来不是体检报告，换一张再试')
      return
    }
    form.file_path = r.file_path
    form.fileName = r.filename
    form.source = r.source
    if (r.report_date) form.check_date = r.report_date
    if (r.hospital) form.hospital = r.hospital

    // 只覆盖识别出来的项，用户之前手填的其它项保留
    for (const it of r.items) values[it.key] = String(it.value)

    scanMeta.value = { count: r.metric_count, warnings: r.warnings, unmatched: r.unmatched }
    step.value = 'form'
    // 识别完直接弹核对表单，用户不用再点一次
    sheetOpen.value = true
    if (r.metric_count) {
      ElMessage.success(`识别出 ${r.metric_count} 项，请对照原件核对`)
    } else {
      ElMessage.warning('没识别出可用指标，可以手动填写')
    }
  } catch {
    // 错误提示已由 http 拦截器统一弹出，这里停在选方式页让用户重试
  } finally {
    scanning.value = false
  }
}

async function submit() {
  const metrics: Record<string, number> = {}
  for (const [k, v] of Object.entries(values)) {
    const n = Number(v)
    if (v !== '' && Number.isFinite(n)) metrics[k] = n
  }
  if (!Object.keys(metrics).length) {
    ElMessage.warning('至少填一项指标')
    return
  }
  saving.value = true
  try {
    await checkupApi.saveCheckup({
      check_date: form.check_date,
      source: form.source,
      hospital: form.hospital || undefined,
      note: form.note || undefined,
      file_path: form.file_path || undefined,
      metrics,
    })
    ElMessage.success('已保存，分析已更新')
    sheetOpen.value = false
    for (const k of Object.keys(values)) delete values[k]
    await load()
  } finally {
    saving.value = false
  }
}

// ---------------- 删除 ----------------
async function removeReport(id: number) {
  try {
    await ElMessageBox.confirm('删除后分析会按剩下的报告重算，确定删掉这份？', '删除体检报告', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch {
    return
  }
  await checkupApi.deleteCheckup(id)
  ElMessage.success('已删除')
  await load()
}

onMounted(() => {
  load()
  loadImpact()
})
</script>

<template>
  <div class="an">
    <!-- 点空白退出，和原型一致 -->
    <div class="an-mask" @click="closeSheet"></div>

    <section class="an-sheet" role="dialog" aria-modal="true" aria-label="身体分析">
      <div class="sheet-grab"></div>

      <header class="an-head">
        <div class="an-head-l">
          <h3>身体分析</h3>
          <span>结合体检指标与近 30 天打卡，按你的基线算</span>
        </div>
        <button class="sheet-x" aria-label="关闭" @click="closeSheet">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
        </button>
      </header>

      <nav class="an-tabs">
        <button
          v-for="t in TABS"
          :key="t.key"
          class="tab-btn"
          :class="{ on: tab === t.key }"
          @click="tab = t.key"
        >
          {{ t.label }}
        </button>
      </nav>

      <div class="an-body">
        <p v-if="loading" class="loading">正在读取体检与打卡数据…</p>

        <template v-else-if="data">
        <!-- ================= 导入体检 ================= -->
        <template v-if="tab === 'import'">
          <p class="imp-lead">
            开始前或中间做一次体检。导入后会按你的实测体重、体脂、基础代谢重算热量、蛋白和饮水目标。
          </p>

          <div class="imp-opts">
            <button class="imp-opt" :disabled="scanning" @click="choose('photo')">
              <span class="imp-ico">
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M3 9a4 4 0 0 1 4-4h1.4l1.2-2h4.8l1.2 2H17a4 4 0 0 1 4 4v8a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4z" />
                  <circle cx="12" cy="13.5" r="3.2" />
                </svg>
              </span>
              <span class="imp-txt">
                <b>拍照识别报告单</b>
                <span>拍体检单任意一页，自动提取指标</span>
              </span>
              <span class="imp-go">拍摄 ›</span>
            </button>

            <button class="imp-opt" :disabled="scanning" @click="choose('pdf')">
              <span class="imp-ico">
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M13 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9.5z" />
                  <path d="M13 3.5v6h6" />
                  <path d="M12 12.5v5M9.5 15l2.5 2.5 2.5-2.5" />
                </svg>
              </span>
              <span class="imp-txt">
                <b>上传 PDF / 图片</b>
                <span>支持体检机构导出的电子报告</span>
              </span>
              <span class="imp-go">选择 ›</span>
            </button>

            <button class="imp-opt" :disabled="scanning" @click="choose('manual')">
              <span class="imp-ico">
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M4 20h4.5L19 9.5a2.8 2.8 0 0 0-4-4L4.5 16z" />
                  <path d="M14.5 6l3.5 3.5" />
                </svg>
              </span>
              <span class="imp-txt">
                <b>手动录入</b>
                <span>知道几个关键值，直接填也行</span>
              </span>
              <span class="imp-go">填写 ›</span>
            </button>
          </div>

          <p v-if="scanning" class="imp-note scanning-note">
            <i class="spin"></i>
            正在识别报告，单张约 10~20 秒，PDF 两页可能更久，请先别退出
          </p>
          <p v-else class="imp-note">
            识别结果只做预填，保存前请对照原件核对。支持 jpg / png / webp / pdf，单个不超过 10 MB。
          </p>

          <button v-if="data?.has_report" class="imp-jump" @click="tab = 'analysis'">
            已有 {{ data.reports.length }} 份报告，直接看分析 ›
          </button>
        </template>

        <!-- ================= 指标 ================= -->
        <template v-else-if="tab === 'metrics'">
          <section v-if="!data?.has_report" class="card empty">
            <h2>还没有体检报告</h2>
            <p>{{ data?.headline }}</p>
            <button class="btn btn-solid" @click="tab = 'import'">去导入体检报告</button>
          </section>

          <template v-else>
            <section class="card">
              <div class="card-head">
                <h2>{{ data.report ? dateText(data.report.check_date) : '体检报告' }}</h2>
                <span class="head-tag">
                  {{ data.metric_count }} 项 · {{ data.attention_count }} 项需关注
                </span>
              </div>
              <p class="src">
                {{ SOURCE_LABEL[data.report?.source || 'manual'] }}
                <template v-if="data.report?.hospital"> · {{ data.report.hospital }}</template>
                <a v-if="data.report?.file_path" :href="assetUrl(data.report.file_path)" target="_blank">查看原件</a>
              </p>

              <div v-for="g in data.groups" :key="g.key" class="grp">
                <div class="grp-t">{{ g.name }}</div>
                <div v-for="it in g.items" :key="it.key" class="m-row" :class="it.status">
                  <div class="m-name">
                    {{ it.name }}
                    <i>{{ it.ref_text }}</i>
                  </div>
                  <div class="m-val">{{ it.value_text }}<em>{{ it.unit }}</em></div>
                  <span class="m-tag">{{ statusText(it.status) }}</span>
                </div>
              </div>
            </section>

            <section v-if="data.reports.length" class="card">
              <h2>体检记录</h2>
              <div v-for="r in data.reports" :key="r.id" class="rep">
                <b>{{ r.check_date }}</b>
                <span>{{ r.metric_count }} 项 · {{ r.attention_count }} 项需关注</span>
                <em>{{ SOURCE_LABEL[r.source] }}</em>
                <button class="rep-del" aria-label="删除这份报告" @click="removeReport(r.id)">
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M5 7h14M10 7V5h4v2M8 7l1 12h6l1-12" />
                  </svg>
                </button>
              </div>
            </section>
          </template>
        </template>

        <!-- ================= 分析 ================= -->
        <template v-else-if="tab === 'analysis'">
          <section v-if="!data?.has_report" class="card empty">
            <h2>还没有体检报告</h2>
            <p>{{ data?.headline }}</p>
            <p class="tip">
              没有报告也能用：分析会退回按身高体重推的估算值，但它不算你的基线，参考价值有限。
            </p>
            <button class="btn btn-solid" @click="tab = 'import'">去导入体检报告</button>
          </section>

          <template v-else>
            <section class="hero">
              <div class="hero-k">综合结论</div>
              <div class="hero-type">{{ data.type }}</div>
              <p class="hero-line">
                依据：{{ data.report ? dateText(data.report.check_date) : '最近一次' }}体检，
                {{ data.metric_count }} 项指标{{ data.attention_count ? `、${data.attention_count} 项需关注` : '全部正常' }}。
              </p>
              <div v-if="data.chips.length" class="chips">
                <span v-for="c in data.chips" :key="c">{{ c }}</span>
              </div>
            </section>

            <section v-for="s in sections" :key="s.key" class="card sec">
              <div class="sec-k">{{ s.title }}</div>
              <p>{{ s.text }}</p>
              <div v-if="s.chips.length" class="an-tags">
                <span
                  v-for="c in s.chips"
                  :key="c"
                  class="an-tag"
                  :class="{ warn: s.key === 'actions' || s.key === 'now' }"
                >{{ c }}</span>
              </div>
            </section>

            <div class="an-acts">
              <button
                class="btn btn-solid"
                :disabled="impactBusy"
                @click="impact?.can_apply ? applyImpact() : (tab = 'adjust')"
              >
                {{ impact?.can_apply ? (impactBusy ? '替换中…' : '应用到我的方案') : '看方案改了什么' }}
              </button>
              <button class="btn" @click="tab = 'compare'">看前后对比</button>
            </div>
          </template>
        </template>

        <!-- ================= 前后对比 ================= -->
        <template v-else-if="tab === 'compare'">
          <section v-if="!data?.has_report" class="card empty">
            <h2>还没有可对比的数据</h2>
            <p>至少导入一次体检，才有基线和现在的对比。</p>
            <button class="btn btn-solid" @click="tab = 'import'">去导入体检报告</button>
          </section>

          <template v-else>
            <p class="cmp-lead">
              开始前做一次、中间再查一次，价值就在这张对比上：数字变了，才说明方案有用。
            </p>

            <div class="cmp-tl">
              <div class="cmp-node">
                <span class="pt"></span>
                <span class="pt-l">基线体检</span>
                <span class="pt-r">{{ data.baseline_date || '—' }}</span>
              </div>
              <div class="cmp-node now last">
                <span class="pt"></span>
                <span class="pt-l">{{ data.reports.length > 1 ? '最近一次' : '首次导入' }}</span>
                <span class="pt-r">{{ data.report?.check_date || '—' }}</span>
              </div>
            </div>

            <section class="card">
              <div class="cmp-head">
                <span>指标</span><span>基线</span><span>现在</span><span>变化</span>
              </div>
              <div v-for="r in data.compare" :key="r.key" class="cmp-row">
                <span class="cmp-name">{{ r.name }}</span>
                <span>{{ r.baseline ?? '—' }}</span>
                <span class="cmp-now" :class="r.status">{{ r.now ?? '—' }}</span>
                <span class="cmp-delta" :class="{ down: (r.delta_raw ?? 0) < 0, up: (r.delta_raw ?? 0) > 0 }">
                  {{ r.delta ? (r.delta_raw && r.delta_raw > 0 ? `+${r.delta}` : r.delta) : '—' }}
                </span>
              </div>
              <p v-if="!data.compare.length" class="cmp-foot">
                只有一份报告，还比不出变化。中间再查一次，这里就会有基线 → 现在的逐项对比。
              </p>
            </section>
          </template>
        </template>

        <!-- ================= 调整 ================= -->
        <template v-else>
          <section v-if="!data?.has_report" class="card empty">
            <h2>还没有需要调整的内容</h2>
            <p>导入体检后，这里会显示先处理哪一项、方案实际改了什么、还要盯多久。</p>
            <button class="btn btn-solid" @click="tab = 'import'">去导入体检报告</button>
          </section>

          <template v-else>
            <!-- 体检 → 方案：一句话说清因果，再展开改了什么 -->
            <section v-if="impact && impact.status !== 'none'" class="card impact">
              <div class="card-head">
                <h2>体检 → 方案</h2>
                <span class="head-tag" :class="`st-${impact.status}`">
                  {{ impact.status === 'applied' ? '已应用' : impact.status === 'pending' ? '待应用' : '已同步' }}
                </span>
              </div>
              <p class="imp-lead">{{ impact.headline || impact.summary }}</p>

              <div v-for="r in impact.rules" :key="r.key" class="imp-row">
                <span class="imp-dot" :class="r.level"></span>
                <div class="imp-body">
                  <p><b>{{ r.text }}</b><em>{{ r.metric }} {{ r.value }}</em></p>
                  <span v-if="r.reason" class="imp-why">{{ r.reason }}</span>
                </div>
              </div>

              <button v-if="impact.changes.length" class="imp-more" @click="impactOpen = !impactOpen">
                {{ impact.status === 'applied' ? `看改了哪几餐（${impact.change_count} 道）` : `应用后会换这几道（${impact.change_count} 道）` }}
                <svg :class="{ on: impactOpen }" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9.5l6 6 6-6" /></svg>
              </button>

              <div v-show="impactOpen" class="imp-repl">
                <div v-for="(c, i) in impact.changes" :key="i" class="repl-row">
                  <span class="repl-date">{{ md(c.date) }} {{ c.meal_label }}</span>
                  <span class="repl-old">{{ c.old }}</span>
                  <span class="repl-arw">→</span>
                  <span class="repl-new">{{ c.new || '保留原样' }}</span>
                </div>
                <p class="repl-foot">
                  {{ impact.status === 'applied' ? '只动菜品、不重排整周，当天热量偏差控制在 ±5% 内。' : '应用后只换菜，不重排整周方案。' }}
                  <template v-if="impact.unresolved_count">
                    另有 {{ impact.unresolved_count }} 道没找到合适的替代，保留原样。
                  </template>
                </p>
              </div>

              <div v-if="impact.can_apply || impact.can_revert" class="imp-acts">
                <button v-if="impact.can_apply" class="btn btn-solid" :disabled="impactBusy" @click="applyImpact">
                  {{ impactBusy ? '替换中…' : '应用到我的方案' }}
                </button>
                <button v-if="impact.can_revert" class="btn" @click="revertImpact">撤销体检联动</button>
              </div>
            </section>

            <!-- 异常优先级 -->
            <section v-if="data.priority?.items?.length" class="card">
              <div class="card-head">
                <h2>先处理哪一项</h2>
                <span class="head-tag">按对方案的影响排序</span>
              </div>
              <div class="pri">
                <div v-for="p in data.priority.items" :key="p.key" class="pri-row" :class="{ top: p.rank === 1 }">
                  <span class="pri-n">{{ p.rank }}</span>
                  <div class="pri-body">
                    <div class="pri-name">
                      {{ p.name }}
                      <i>{{ p.value_text }}{{ p.unit }}</i>
                      <em class="pri-chip">{{ p.chip }}</em>
                      <span v-if="p.affects_plan" class="pri-flag">会改方案</span>
                    </div>
                    <div class="pri-note">{{ p.note }}</div>
                  </div>
                </div>
              </div>
              <p v-if="data.priority.note" class="pri-why">{{ data.priority.note }}</p>
            </section>

            <!-- 指标趋势 -->
            <section v-if="seriesList.length" class="card">
              <div class="card-head">
                <h2>指标趋势</h2>
                <span class="head-tag">{{ data.trend.report_count }} 期 · 看方向不看单点</span>
              </div>
              <div class="t-tabs">
                <button
                  v-for="s in seriesList"
                  :key="s.key"
                  class="t-tab"
                  :class="{ on: s.key === activeTrend?.key }"
                  @click="trendKey = s.key"
                >
                  {{ s.name }}
                </button>
              </div>

              <div v-if="chart" class="ch">
                <svg :viewBox="`0 0 ${chart.W} ${chart.H}`" class="ch-svg" aria-hidden="true">
                  <rect
                    v-if="chart.band"
                    x="8"
                    :y="chart.band.y"
                    :width="chart.W - 16"
                    :height="chart.band.h"
                    class="ch-band"
                  />
                  <path :d="chart.line" class="ch-line" />
                  <circle v-for="(d, i) in chart.dots" :key="i" :cx="d.cx" :cy="d.cy" r="3.4" class="ch-dot" />
                  <text
                    v-for="(l, i) in chart.labels"
                    :key="`t${i}`"
                    :x="l.x"
                    :y="chart.H - 6"
                    class="ch-lb"
                    :class="{ last: l.last }"
                  >
                    {{ l.text }}
                  </text>
                </svg>
              </div>
              <p v-else class="cmp-foot">只有一期，画不出趋势。中间再查一次就能看方向。</p>

              <p class="ch-verdict">{{ trendVerdict }}</p>
              <div class="ch-lg">
                <span><i></i>你的数值</span>
                <span v-if="activeTrend?.ref_text"><i class="dash"></i>{{ activeTrend.ref_text }}</span>
              </div>
            </section>

            <!-- 下次复查 -->
            <section v-if="data.recheck?.has_plan" class="card">
              <div class="card-head">
                <h2>下次复查</h2>
                <span class="head-tag">按项目周期自动排</span>
              </div>
              <div class="due">
                <div>
                  <div class="due-d">{{ data.recheck.due_date }}</div>
                  <div class="due-t">
                    上次 {{ data.recheck.basis_date }} · {{ data.recheck.cycle_months }} 个月
                  </div>
                </div>
                <div class="due-r">
                  <b :class="{ od: data.recheck.overdue }">{{ recheckLeft }}</b>
                  <span>到期会出现在这里</span>
                </div>
              </div>
              <div class="due-chk">
                <span v-for="it in data.recheck.items" :key="it">{{ it }}</span>
              </div>
              <p class="cmp-foot">{{ data.recheck.note }}</p>
            </section>
          </template>
        </template>
        </template>

        <p v-else class="loading">没读到体检数据，稍后重试</p>
      </div>
    </section>

    <!-- 核对 / 填写抽屉 -->
    <div class="mask" :class="{ on: sheetOpen }" @click="sheetOpen = false"></div>
    <div class="sheet" :class="{ on: sheetOpen }" role="dialog" aria-modal="true" aria-label="录入体检报告">
      <div class="sheet-grab"></div>

      <div v-if="scanning" class="scanning">
        <i class="spin"></i>
        <b>正在识别报告…</b>
        <p>单张图片约 10~20 秒，PDF 两页可能更久，请先别退出</p>
      </div>

      <template v-if="step === 'mode'">
        <h3>导入体检报告</h3>
        <p class="sheet-tip">拍照或上传 PDF 后自动识别指标，你核对原件后再保存。</p>
        <div class="modes">
          <button class="mode" :disabled="scanning" @click="choose('photo')">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 8h3l1.5-2h7L17 8h3v11H4z" /><circle cx="12" cy="13.5" r="3.2" />
            </svg>
            <b>拍照</b><em>纸质化验单</em>
          </button>
          <button class="mode" :disabled="scanning" @click="choose('pdf')">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M7 3h7l4 4v14H7z" /><path d="M14 3v4h4" /><path d="M10 12h5M10 16h5" />
            </svg>
            <b>上传 PDF</b><em>体检机构报告</em>
          </button>
          <button class="mode" :disabled="scanning" @click="choose('manual')">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 20h16" /><path d="M14.5 4.5l4 4L8 19H4v-4z" />
            </svg>
            <b>手动录入</b><em>只填关键项</em>
          </button>
        </div>
        <p class="sheet-foot">支持 jpg / png / webp / pdf，单个不超过 10 MB。</p>
      </template>

      <template v-else>
        <h3>{{ form.source === 'manual' ? '手动录入体检指标' : '核对体检指标' }}</h3>
        <p v-if="form.fileName" class="sheet-tip file-tip">
          已保存：{{ form.fileName }}
          <a v-if="form.file_path" :href="assetUrl(form.file_path)" target="_blank">对照原件</a>
        </p>

        <div v-if="scanMeta" class="scan-note">
          <b>识别出 {{ scanMeta.count }} 项</b>
          <span>请对照原件逐项核对，改完再保存</span>
          <ul v-if="scanMeta.warnings.length">
            <li v-for="w in scanMeta.warnings" :key="w">{{ w }}</li>
          </ul>
          <p v-if="scanMeta.unmatched.length" class="unmatched">
            没填进去：
            <em v-for="u in scanMeta.unmatched" :key="u.name">
              {{ u.name }} {{ u.value }}{{ u.unit }}
            </em>
          </p>
        </div>

        <div class="sheet-body">
          <div class="row2">
            <label class="field">
              <span>体检日期</span>
              <input v-model="form.check_date" type="date" />
            </label>
            <label class="field">
              <span>体检机构（选填）</span>
              <input v-model="form.hospital" type="text" placeholder="例如：市第一医院" />
            </label>
          </div>

          <div v-for="g in catalog" :key="g.key" class="fgrp">
            <div class="fgrp-t">{{ g.name }}</div>
            <div class="fgrp-grid">
              <label v-for="it in g.items" :key="it.key" class="fitem">
                <span>{{ it.name }}<i v-if="it.unit">/ {{ it.unit }}</i></span>
                <input
                  v-model="values[it.key]"
                  type="number"
                  inputmode="decimal"
                  :placeholder="it.ref_text.replace('参考 ', '')"
                  step="any"
                />
              </label>
            </div>
          </div>
          <p class="form-tip">BMI 和基础代谢留空也行，会根据身高体重自动算。</p>
        </div>

        <div class="sheet-acts">
          <button class="btn" @click="step = 'mode'">上一步</button>
          <button class="btn btn-solid" :disabled="saving" @click="submit">
            {{ saving ? '保存中…' : '保存并分析' }}
          </button>
        </div>
      </template>
    </div>

    <input ref="photoInput" type="file" accept="image/*" capture="environment" hidden @change="onFile($event)" />
    <input ref="pdfInput" type="file" accept="application/pdf" hidden @change="onFile($event)" />
  </div>
</template>

<style scoped>
.an {
  --paper: #f0f7de;
  --teal: #c2e07c;
  --teal-dk: #b4d46a;
  --mint: #e9f3cc;
  --mint-2: #d3e79f;
  --ink: #171a14;
  --ink-2: #3f4639;
  --muted: #6d7565;
  --line: #e6edd6;
  --amber: #b8791a;
  --red: #be4a3c;
  --r-xl: 26px;
  --r-lg: 22px;
  --r-md: 16px;
  --shadow: 0 10px 28px rgba(28, 36, 22, 0.07);
  --shadow-lime: 0 18px 38px rgba(122, 152, 40, 0.2);

  position: fixed; inset: 0; z-index: 40;
  display: flex; align-items: flex-end; justify-content: center;
  background: rgba(20, 26, 16, 0.42);
  color: var(--ink);
  font-family: 'Manrope', -apple-system, BlinkMacSystemFont, 'PingFang SC', 'HarmonyOS Sans SC',
    'Microsoft YaHei', sans-serif;
  font-size: 14px;
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}
.an * { box-sizing: border-box; }
.an h2, .an h3, .an p { margin: 0; }
.an svg { width: 100%; height: 100%; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }

/* ---------- 顶栏 ---------- */
.an-top {
  position: sticky; top: 0; z-index: 6;
  display: flex; align-items: center; justify-content: space-between;
  padding: 12px 14px;
  background: rgba(240, 247, 222, 0.9);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border-bottom: 1px solid transparent;
}
.an-top b { font-size: 16px; font-weight: 800; }
.ic-btn {
  width: 34px; height: 34px; padding: 8px;
  border: none; border-radius: 12px;
  background: rgba(255, 255, 255, 0.7);
  color: var(--ink); cursor: pointer;
}
.ic-btn:active { background: var(--mint); }

/* ---------- 通用卡片 ---------- */
.card {
  margin: 0 14px 12px;
  padding: 16px;
  background: #fff;
  border-radius: var(--r-lg);
  box-shadow: var(--shadow);
}
.card-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.card-head h2 { font-size: 15px; font-weight: 800; }
.head-tag { font-size: 11px; color: var(--muted); display: inline-flex; align-items: center; gap: 4px; }
.as-btn { width: 100%; padding: 0; border: none; background: none; text-align: left; cursor: pointer; }
.chev { width: 14px; height: 14px; transition: transform 0.18s; }
.chev.on { transform: rotate(180deg); }
.src { margin-top: 4px; font-size: 11.5px; color: var(--muted); }
.src a { margin-left: 6px; color: #5f7a1f; font-weight: 700; }

/* ---------- 结论卡 ---------- */
.hero {
  margin: 0 14px 12px;
  padding: 20px;
  background: var(--teal);
  border-radius: var(--r-xl);
  box-shadow: var(--shadow-lime);
}
.hero-k { font-size: 11.5px; color: var(--ink-2); }
.hero-type {
  margin-top: 4px;
  font-size: 26px; font-weight: 800; letter-spacing: -0.6px;
}
.hero-line { margin-top: 6px; font-size: 13px; color: var(--ink-2); line-height: 1.6; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
.chips span {
  font-size: 11.5px; font-weight: 700;
  padding: 4px 10px; border-radius: 999px;
  background: rgba(255, 255, 255, 0.62); color: var(--ink);
}
.chips.small span { background: var(--mint); color: var(--ink-2); font-weight: 600; }

/* ---------- 指标卡 ---------- */
.grp { margin-top: 14px; }
.grp-t {
  font-size: 11.5px; font-weight: 800; color: var(--muted);
  letter-spacing: 0.4px; margin-bottom: 4px;
}
.m-row {
  display: flex; align-items: center; gap: 8px;
  padding: 9px 0;
  border-bottom: 1px dashed var(--line);
}
.m-row:last-child { border-bottom: none; }
.m-name { flex: 1; min-width: 0; font-size: 13px; font-weight: 700; }
.m-name i {
  display: block; font-style: normal;
  font-size: 10.5px; font-weight: 400; color: var(--muted);
}
.m-val { font-size: 14px; font-weight: 800; font-variant-numeric: tabular-nums; }
.m-val em { font-style: normal; font-size: 10.5px; font-weight: 500; color: var(--muted); margin-left: 2px; }
.m-tag {
  min-width: 40px; text-align: center;
  font-size: 10.5px; font-weight: 800;
  padding: 3px 8px; border-radius: 999px;
  background: var(--mint); color: var(--ink-2);
}
.m-row.high .m-val { color: var(--amber); }
.m-row.high .m-tag { background: #fbf0d8; color: var(--amber); }
.m-row.low .m-val { color: var(--red); }
.m-row.low .m-tag { background: #f8e4e1; color: var(--red); }

/* ---------- 四段 ---------- */
.sec h2 {
  font-size: 13px; font-weight: 800; color: var(--ink-2);
  letter-spacing: 0.2px; margin-bottom: 6px;
}
.sec p { font-size: 13px; line-height: 1.72; color: var(--ink-2); }

/* ---------- 对比表 ---------- */
.cmp { margin-top: 10px; }
.cmp-head, .cmp-row {
  display: grid; grid-template-columns: 1.3fr 0.8fr 0.8fr 0.8fr;
  gap: 6px; align-items: center;
  font-size: 12px;
  padding: 7px 0;
}
.cmp-head { color: var(--muted); font-size: 11px; border-bottom: 1px solid var(--line); }
.cmp-row { border-bottom: 1px dashed var(--line); font-variant-numeric: tabular-nums; }
.cmp-row:last-child { border-bottom: none; }
.cmp-name { font-weight: 700; }
.cmp-now { font-weight: 800; }
.cmp-now.high { color: var(--amber); }
.cmp-now.low { color: var(--red); }
.cmp-delta { color: var(--muted); }
.cmp-delta.down { color: #4a7a1c; }
.cmp-delta.up { color: var(--amber); }
.cmp-foot { margin-top: 10px; font-size: 11.5px; color: var(--muted); line-height: 1.6; }

/* ---------- 体检记录 ---------- */
.rep {
  display: flex; align-items: baseline; gap: 8px;
  padding: 9px 0; border-bottom: 1px dashed var(--line);
  font-size: 12.5px;
}
.rep:last-child { border-bottom: none; }
.rep b { font-weight: 800; }
.rep span { color: var(--muted); }
.rep em { margin-left: auto; font-style: normal; font-size: 11px; color: var(--muted); }
.rep-del {
  width: 26px; height: 26px; padding: 5px;
  border: none; border-radius: 8px;
  background: transparent; color: var(--muted);
  cursor: pointer;
}
.rep-del:active { background: var(--mint); color: var(--red); }

/* ---------- 体检 → 方案 ---------- */
.impact { background: #fbfef2; box-shadow: inset 0 0 0 1px #e2eec4, var(--shadow); }
.head-tag.st-applied { color: #4a7a1c; font-weight: 800; }
.head-tag.st-pending { color: var(--amber); font-weight: 800; }
.imp-lead {
  margin-top: 8px;
  font-size: 13px; line-height: 1.72; color: var(--ink-2); font-weight: 600;
}
.imp-row { display: flex; gap: 8px; margin-top: 10px; }
.imp-dot {
  flex: none; width: 6px; height: 6px; margin-top: 7px;
  border-radius: 50%; background: #8aa83c;
}
.imp-dot.warn { background: var(--amber); }
.imp-body { flex: 1; min-width: 0; }
.imp-body p { display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap; }
.imp-body b { font-size: 12.5px; font-weight: 800; }
.imp-body em {
  font-style: normal; font-size: 10.5px; color: var(--muted);
  padding: 1px 6px; border-radius: 999px; background: var(--mint);
}
.imp-why {
  display: block; margin-top: 2px;
  font-size: 11px; color: var(--muted); line-height: 1.6;
}
.imp-more {
  display: flex; align-items: center; gap: 4px;
  margin-top: 12px; padding: 0;
  border: none; background: none; cursor: pointer;
  font-size: 11.5px; font-weight: 800; color: #5f7a1f;
}
.imp-more svg { width: 13px; height: 13px; transition: transform 0.18s; }
.imp-more svg.on { transform: rotate(180deg); }
.imp-repl { margin-top: 8px; padding: 10px 12px; border-radius: 14px; background: #fff; }
.repl-row {
  display: grid; grid-template-columns: 88px 1fr 14px 1fr;
  gap: 4px; align-items: center;
  padding: 5px 0; font-size: 11.5px;
  border-bottom: 1px dashed var(--line);
}
.repl-row:last-of-type { border-bottom: none; }
.repl-date { color: var(--muted); font-size: 10.5px; }
.repl-old { color: var(--muted); text-decoration: line-through; }
.repl-arw { text-align: center; color: var(--muted); }
.repl-new { font-weight: 800; }
.repl-foot { margin-top: 8px; font-size: 10.5px; color: var(--muted); line-height: 1.6; }
.imp-acts { display: flex; gap: 8px; margin-top: 12px; }

/* ---------- 异常优先级 ---------- */
.pri { margin-top: 10px; }
.pri-row {
  display: flex; gap: 10px;
  padding: 10px 0;
  border-bottom: 1px dashed var(--line);
}
.pri-row:last-child { border-bottom: none; }
.pri-n {
  flex: none; width: 20px; height: 20px; margin-top: 1px;
  display: grid; place-items: center;
  border-radius: 7px; background: var(--mint); color: var(--ink-2);
  font-size: 11px; font-weight: 800;
}
.pri-row.top .pri-n { background: var(--teal); color: var(--ink); }
.pri-body { flex: 1; min-width: 0; }
.pri-name {
  display: flex; align-items: baseline; flex-wrap: wrap; gap: 5px;
  font-size: 13px; font-weight: 800;
}
.pri-name i { font-style: normal; font-weight: 700; font-size: 12px; color: var(--ink-2); }
.pri-chip {
  font-style: normal; font-size: 10px; font-weight: 700;
  padding: 1px 6px; border-radius: 999px;
  background: #fbf0d8; color: var(--amber);
}
.pri-flag {
  font-size: 9.5px; font-weight: 800;
  padding: 1px 6px; border-radius: 999px;
  background: var(--mint-2); color: #46601a;
}
.pri-note { margin-top: 2px; font-size: 11px; color: var(--muted); line-height: 1.6; }
.pri-why {
  margin-top: 10px; padding: 9px 11px;
  border-radius: 12px; background: var(--mint);
  font-size: 11px; color: var(--ink-2); line-height: 1.65;
}

/* ---------- 趋势 ---------- */
.t-tabs {
  display: flex; gap: 6px; margin-top: 10px;
  overflow-x: auto; scrollbar-width: none;
}
.t-tabs::-webkit-scrollbar { display: none; }
.t-tab {
  flex: none; padding: 5px 11px;
  border: none; border-radius: 999px;
  background: var(--mint); color: var(--ink-2);
  font-size: 11.5px; font-weight: 700; cursor: pointer;
}
.t-tab.on { background: var(--ink); color: #f3f9e4; }
.ch { margin-top: 10px; }
.ch .ch-svg { display: block; width: 100%; height: 138px; overflow: visible; fill: none; }
.ch-band { fill: rgba(180, 212, 106, 0.24); stroke: none; }
.ch-line { fill: none; stroke: var(--ink); stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; }
.ch-dot { fill: #fff; stroke: var(--ink); stroke-width: 2.2; }
.ch-lb { fill: var(--muted); stroke: none; font-size: 9.5px; text-anchor: middle; }
.ch-lb.last { fill: var(--ink); font-weight: 800; }
.ch-verdict { margin-top: 4px; font-size: 12px; font-weight: 700; color: var(--ink-2); }
.ch-lg {
  display: flex; gap: 14px; margin-top: 6px;
  font-size: 10.5px; color: var(--muted);
}
.ch-lg span { display: inline-flex; align-items: center; gap: 5px; }
.ch-lg i { width: 14px; height: 2px; border-radius: 2px; background: var(--ink); }
.ch-lg i.dash {
  height: 8px; border-radius: 3px;
  background: rgba(180, 212, 106, 0.5);
}

/* ---------- 复查 ---------- */
.due {
  display: flex; justify-content: space-between; align-items: flex-start; gap: 10px;
  margin-top: 10px; padding: 12px 14px;
  border-radius: 16px; background: var(--mint);
}
.due-d { font-size: 18px; font-weight: 800; letter-spacing: -0.3px; }
.due-t { margin-top: 2px; font-size: 10.5px; color: var(--muted); }
.due-r { text-align: right; }
.due-r b { display: block; font-size: 13px; font-weight: 800; color: #4a7a1c; }
.due-r b.od { color: var(--red); }
.due-r span { font-size: 10px; color: var(--muted); }
.due-chk { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.due-chk span {
  padding: 4px 10px; border-radius: 999px;
  background: #fff; box-shadow: inset 0 0 0 1px var(--line);
  font-size: 11.5px; font-weight: 700;
}

/* ---------- 空态 ---------- */
.empty { text-align: center; padding: 28px 18px 22px; }
.empty-ico {
  width: 44px; height: 44px; margin: 0 auto 10px; padding: 10px;
  border-radius: 14px; background: var(--mint); color: var(--ink-2);
}
.empty h2 { font-size: 16px; font-weight: 800; }
.empty p { margin-top: 6px; font-size: 12.5px; color: var(--muted); line-height: 1.7; }
.empty .tip { margin-top: 12px; font-size: 11px; color: #8b937f; }

/* ---------- 按钮 ---------- */
.btn {
  flex: 1; height: 44px; padding: 0 14px;
  border: none; border-radius: 14px;
  background: #fff; color: var(--ink);
  font-size: 13.5px; font-weight: 700;
  box-shadow: inset 0 0 0 1px var(--line);
  cursor: pointer;
}
.btn:active { transform: scale(0.98); }
.btn-solid { background: var(--teal); box-shadow: 0 10px 22px rgba(122, 152, 40, 0.22); }
.loading { padding: 40px 0; text-align: center; font-size: 13px; color: var(--muted); }

.import-fab {
  position: fixed; left: 16px; right: 16px;
  bottom: calc(72px + env(safe-area-inset-bottom, 0px));
  height: 48px;
  display: flex; align-items: center; justify-content: center; gap: 8px;
  border: none; border-radius: 16px;
  background: var(--teal); color: var(--ink);
  font-size: 14px; font-weight: 800;
  box-shadow: var(--shadow-lime);
  cursor: pointer; z-index: 7;
}
.import-fab svg { width: 16px; height: 16px; }

/* ---------- 抽屉 ---------- */
.mask {
  position: fixed; inset: 0; z-index: 30;
  background: rgba(20, 26, 16, 0.32);
  opacity: 0; pointer-events: none; transition: opacity 0.2s;
}
.mask.on { opacity: 1; pointer-events: auto; }
.sheet {
  position: fixed; left: 0; right: 0; bottom: 0; z-index: 31;
  max-height: 88vh; overflow-y: auto;
  padding: 10px 16px calc(20px + env(safe-area-inset-bottom, 0px));
  background: var(--paper);
  border-radius: 26px 26px 0 0;
  transform: translateY(102%);
  transition: transform 0.26s cubic-bezier(0.32, 0.72, 0, 1);
  box-shadow: 0 -12px 40px rgba(28, 36, 22, 0.16);
}
.sheet.on { transform: translateY(0); }
.sheet-grab {
  width: 38px; height: 4px; margin: 2px auto 12px;
  border-radius: 999px; background: #cfd8bd;
}

/* ---------- 识别中 ---------- */
.scanning {
  position: absolute; inset: 0; z-index: 5;
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  gap: 8px; padding: 34px;
  background: rgba(240, 247, 222, 0.97);
  border-radius: 26px 26px 0 0;
  text-align: center;
}
.scanning b { font-size: 15px; font-weight: 800; }
.scanning p { font-size: 11.5px; color: var(--muted); line-height: 1.65; }
.spin {
  width: 30px; height: 30px; border-radius: 50%;
  border: 3px solid var(--mint-2);
  border-top-color: #5f7a1f;
  animation: spin 0.9s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }

/* ---------- 识别结果提示 ---------- */
.scan-note {
  margin-top: 10px; padding: 10px 12px;
  border-radius: 14px; background: var(--mint);
  font-size: 11.5px; color: var(--ink-2); line-height: 1.65;
}
.scan-note b { font-size: 12.5px; font-weight: 800; margin-right: 6px; }
.scan-note ul { margin: 6px 0 0; padding-left: 16px; color: #8a5a12; }
.scan-note li { margin-top: 2px; }
.scan-note .unmatched { margin: 6px 0 0; color: var(--muted); }
.scan-note .unmatched em { display: inline-block; margin-right: 8px; font-style: normal; }
.file-tip a { margin-left: 6px; color: #5f7a1f; font-weight: 700; }
.sheet h3 { font-size: 16px; font-weight: 800; }
.sheet-tip { margin-top: 4px; font-size: 12px; color: var(--muted); line-height: 1.6; }
.file-tip { color: #5f7a1f; }
.sheet-body { margin-top: 12px; }

.modes { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 14px; }
.mode {
  display: flex; flex-direction: column; align-items: center; gap: 3px;
  padding: 16px 8px;
  border: none; border-radius: var(--r-md);
  background: #fff; color: var(--ink);
  box-shadow: var(--shadow);
  cursor: pointer;
}
.mode:active { background: var(--mint); }
.mode svg { width: 22px; height: 22px; color: var(--ink-2); }
.mode b { font-size: 12.5px; font-weight: 800; }
.mode em { font-style: normal; font-size: 10px; color: var(--muted); }
.sheet-foot { margin-top: 12px; font-size: 11px; color: #8b937f; text-align: center; }

.row2 { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.field { display: flex; flex-direction: column; gap: 5px; }
.field span { font-size: 11.5px; color: var(--muted); }
.field input, .fitem input {
  height: 40px; padding: 0 10px;
  border: none; border-radius: 12px;
  background: #fff; color: var(--ink);
  font-size: 13px;
  box-shadow: inset 0 0 0 1px var(--line);
  outline: none;
}
.field input:focus, .fitem input:focus { box-shadow: inset 0 0 0 1.5px var(--mint-2); }

.fgrp { margin-top: 14px; }
.fgrp-t {
  font-size: 11.5px; font-weight: 800; color: var(--muted);
  letter-spacing: 0.4px; margin-bottom: 6px;
}
.fgrp-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.fitem { display: flex; flex-direction: column; gap: 4px; }
.fitem span { font-size: 11.5px; color: var(--ink-2); }
.fitem span i { font-style: normal; color: var(--muted); font-size: 10.5px; }
.form-tip { margin-top: 12px; font-size: 11px; color: #8b937f; }

.sheet-acts { display: flex; gap: 8px; margin-top: 16px; }

/* ---------- 身体分析弹层（5 tab） ---------- */
.an-mask { position: absolute; inset: 0; }

.an-sheet {
  position: relative;
  width: 100%;
  max-width: 460px;
  height: 92vh;
  max-height: 92vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--paper);
  border-radius: 26px 26px 0 0;
  box-shadow: 0 -14px 44px rgba(23, 26, 20, 0.22);
  padding-bottom: env(safe-area-inset-bottom, 0px);
  animation: sheetRise 0.3s cubic-bezier(0.22, 0.8, 0.28, 1);
}
@keyframes sheetRise {
  from { transform: translateY(26px); opacity: 0.55; }
  to { transform: none; opacity: 1; }
}

.an-head {
  display: flex; align-items: flex-start; justify-content: space-between; gap: 10px;
  flex: 0 0 auto; padding: 10px 17px 4px;
}
.an-head-l h3 { font-size: 16px; font-weight: 800; letter-spacing: -0.02em; }
.an-head-l span { display: block; margin-top: 2px; font-size: 10.5px; color: var(--muted); }
.sheet-x {
  width: 30px; height: 30px; flex: 0 0 30px; padding: 8px;
  border: none; border-radius: 50%;
  background: #fff; color: var(--muted);
  box-shadow: inset 0 0 0 1px var(--line);
}
.sheet-x:active { background: var(--mint); }

.an-tabs {
  display: flex; gap: 7px; flex: 0 0 auto;
  padding: 6px 14px 10px; overflow-x: auto;
  scrollbar-width: none;
}
.an-tabs::-webkit-scrollbar { display: none; }
.tab-btn {
  flex: 0 0 auto; padding: 7px 13px;
  border: none; border-radius: 999px;
  background: #fff; color: var(--muted);
  box-shadow: inset 0 0 0 1px var(--line);
  font-family: inherit; font-size: 11.5px; font-weight: 700; white-space: nowrap;
  transition: background 0.16s, color 0.16s;
}
.tab-btn.on { background: var(--ink); color: #fff; box-shadow: none; }

.an-body {
  flex: 1 1 auto; min-height: 0;
  overflow-y: auto; -webkit-overflow-scrolling: touch;
  padding: 0 14px 20px;
}
.an-body > * + * { margin-top: 10px; }

/* 导入 tab */
.imp-lead { padding: 10px 4px 2px; font-size: 12.5px; line-height: 1.7; color: var(--ink-2); }
.imp-opts { display: flex; flex-direction: column; gap: 9px; margin-top: 12px; }
.imp-opt {
  display: flex; align-items: center; gap: 11px; width: 100%;
  padding: 13px 14px; border: none; border-radius: var(--r-lg);
  background: #fff; box-shadow: var(--shadow); text-align: left;
}
.imp-opt:active { background: #fbfdf4; }
.imp-opt:disabled { opacity: 0.55; }
.imp-ico {
  width: 38px; height: 38px; flex: 0 0 38px; padding: 9px;
  border-radius: 13px; background: var(--mint); color: var(--ink-2);
}
.imp-txt { flex: 1 1 auto; min-width: 0; }
.imp-txt b { display: block; font-size: 13.5px; font-weight: 700; }
.imp-txt span { display: block; margin-top: 2px; font-size: 11px; color: var(--muted); }
.imp-go { flex: 0 0 auto; font-size: 11.5px; font-weight: 700; color: var(--ink-2); }
.imp-note { margin-top: 12px; padding: 0 4px; font-size: 11px; line-height: 1.7; color: #8b937f; }
.scanning-note { display: flex; align-items: center; gap: 7px; color: var(--ink-2); }
.imp-jump {
  width: 100%; margin-top: 14px; padding: 12px;
  border: none; border-radius: var(--r-md);
  background: var(--mint-2); color: var(--ink);
  font-family: inherit; font-size: 12.5px; font-weight: 700;
}

/* 分析 tab */
.sec-k { font-size: 11px; font-weight: 700; letter-spacing: 0.04em; color: var(--muted); }
.an-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 9px; }
.an-tag {
  padding: 4px 9px; border-radius: 999px;
  background: var(--mint); font-size: 11px; font-weight: 600; color: var(--ink-2);
}
.an-tag.warn { background: #fdeccd; color: var(--amber); }
.an-acts { display: flex; gap: 8px; margin-top: 14px; }
.an-acts .btn { flex: 1 1 0; }
.card.empty .btn { margin-top: 14px; }

/* 前后对比 tab */
.cmp-lead { padding: 10px 4px 0; font-size: 12.5px; line-height: 1.7; color: var(--ink-2); }
.cmp-tl { position: relative; margin: 14px 4px 12px; padding-left: 16px; }
.cmp-tl::before {
  content: ''; position: absolute; left: 3.5px; top: 6px; bottom: 14px;
  width: 1.5px; background: var(--mint-2);
}
.cmp-node { position: relative; display: flex; align-items: center; gap: 8px; padding: 4px 0; }
.cmp-node .pt { position: absolute; left: -16px; width: 9px; height: 9px; border-radius: 50%; background: #cbd6b4; }
.cmp-node.now .pt { background: var(--teal-dk); box-shadow: 0 0 0 3px rgba(194, 224, 124, 0.45); }
.pt-l { font-size: 12px; font-weight: 700; }
.pt-r { margin-left: auto; font-size: 11px; color: var(--muted); }
</style>
