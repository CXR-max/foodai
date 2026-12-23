<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
// 养生方案页：偏好面板 + 纯文字对话 → 合并生成 → 调整(重生成/可视化编辑) → 导入日程
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import * as planApi from '@/api/plan'
import type { Plan, PlanDay, PlanMeal } from '@/api/plan'
import * as checkinApi from '@/api/checkin'
import { isMobile } from '@/composables/useIsMobile'

// generationOnly：移动端「计划 → 生成」tab 只借用生成向导，
// 历史列表和方案详情由移动端自己的页面（可沿用/导入日程）承担，避免两套重复。
const props = defineProps<{ generationOnly?: boolean }>()
const emit = defineEmits<{ (e: 'generated', planId: number): void }>()

const plans = ref<Plan[]>([])
const current = ref<Plan | null>(null)          // 当前展示的方案（含 days）
const activeDay = ref('1')                      // 当前 tab（第几天）
const generating = ref(false)
const MEAL_LABELS: Record<string, string> = { breakfast: '早餐', lunch: '午餐', dinner: '晚餐', snack: '加餐' }
const importedDays = ref<Set<number>>(new Set()) // 已导入日程的 plan_day id

// ---- 定制向导①：偏好面板（引导回忆，可当场改，可跳过）----
const TASTES = ['清淡', '咸鲜', '香辣', '微辣', '麻辣', '酸辣', '偏甜', '偏酸', '偏咸', '蒜香', '孜然', '酱香', '烧烤', '鲜香']
const RESTRICTIONS = ['素食', '蛋奶素', '忌辣', '少油', '低糖', '低盐', '海鲜过敏', '花生过敏', '坚果过敏', '乳糖不耐', '麸质过敏', '大豆过敏', '不吃猪肉', '清真', '不吃牛肉']
const EXERCISES = ['跑步', '快走', '散步', '骑行', '游泳', '瑜伽', '普拉提', '力量训练', '健身操', '跳绳', '羽毛球', '篮球', '足球', '乒乓球', '网球', '登山', '徒步', '舞蹈', '广场舞', '太极拳', '八段锦', 'HIIT']
const prefs = ref({
  taste_preferences: [] as string[],
  dietary_restrictions: [] as string[],
  exercise_preferences: [] as string[],
})
const note = ref('')

// ---- 定制向导②：纯文字对话（支持多轮会话 + 历史存档）----
const chatMsgs = ref<planApi.ChatMsg[]>([])
const chatInput = ref('')
const chatting = ref(false)
const chatDrawer = ref(false)                    // 历史对话抽屉
const CHAT_HISTORY_KEY = 'plan_chat_history'
const CHAT_CURRENT_KEY = 'plan_chat_current'
interface ChatSession { time: string; msgs: planApi.ChatMsg[] }
const chatSessions = ref<ChatSession[]>(loadChatHistory())

function loadCurrentChat(): planApi.ChatMsg[] {
  try {
    const raw = localStorage.getItem(CHAT_CURRENT_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}
// 当前对话也镜像到 localStorage：刷新时即使后端历史还没写入，也能先恢复
watch(chatMsgs, (msgs) => {
  try {
    localStorage.setItem(CHAT_CURRENT_KEY, JSON.stringify(msgs))
  } catch { /* 隐私模式忽略 */ }
}, { deep: true })

function loadChatHistory(): ChatSession[] {
  try {
    const raw = localStorage.getItem(CHAT_HISTORY_KEY)
    return raw ? (JSON.parse(raw) as ChatSession[]) : []
  } catch {
    return []
  }
}
function saveChatHistory() {
  try {
    localStorage.setItem(CHAT_HISTORY_KEY, JSON.stringify(chatSessions.value))
  } catch { /* 隐私模式等写入失败则忽略 */ }
}
// 生成方案时把最近几轮对话（含 AI 建议）交给后端做意图翻译；
// 只传用户消息会丢掉“可以/就这个”这类上下文。
const chatText = computed(() =>
  chatMsgs.value
    .slice(-8)
    .map((m) => `${m.role === 'user' ? '用户' : 'AI'}：${m.content}`)
    .join('\n'),
)

async function sendChat() {
  const text = chatInput.value.trim()
  if (!text || chatting.value) return
  chatMsgs.value.push({ role: 'user', content: text })
  chatInput.value = ''
  chatting.value = true
  // 先放一个 assistant 占位气泡，逐块追加文字（首字立即出现）
  const aiMsg: planApi.ChatMsg = { role: 'assistant', content: '…' }
  chatMsgs.value.push(aiMsg)
  let started = false
  try {
    await planApi.chatPlanStream(chatMsgs.value.slice(0, -1), {
      onDelta: (t) => {
        if (!started) { aiMsg.content = ''; started = true }
        aiMsg.content += t
        chatMsgs.value = [...chatMsgs.value]
      },
      onDone: () => {},
      onError: (msg) => {
        if (!started) aiMsg.content = `（对话失败：${msg}）`
        chatMsgs.value = [...chatMsgs.value]
      },
    })
  } finally {
    chatting.value = false
  }
}

const days = computed<PlanDay[]>(() => current.value?.days ?? [])

// ---- 购物清单：聚合方案里所有菜的食材（调味料过滤，老方案回退菜名）----
const SEASONING = new Set([
  '生抽', '老抽', '酱油', '蒸鱼豉油', '蚝油', '豆瓣酱', '醋', '料酒',
  '盐', '糖', '白糖', '冰糖', '红糖', '蜂蜜', '食用油', '可乐', '碳酸水',
  '茶叶', '红茶', '蘸料', '昆布', '葱丝', '葱花', '葱段', '葱姜', '蒜末', '干辣椒', '花椒',
])
const shoppingList = computed(() => {
  const map = new Map<string, number>()
  for (const day of days.value) {
    for (const meal of day.meals || []) {
      for (const item of meal.items || []) {
        const ings = (item.ingredients || []).map((s) => (s || '').trim()).filter(Boolean)
        if (ings.length) {
          for (const name of ings) {
            if (SEASONING.has(name)) continue
            map.set(name, (map.get(name) || 0) + (item.portion_g || 0))
          }
        } else {
          // 老方案没有 ingredients：回退成菜名，至少清单不是空的
          const name = (item.name || '').trim()
          if (!name) continue
          map.set(name, (map.get(name) || 0) + (item.portion_g || 0))
        }
      }
    }
  }
  return [...map.entries()]
    .map(([name, amount]) => ({ name, amount: Math.round(amount) }))
    .sort((a, b) => b.amount - a.amount)
})

function formatAmount(g: number): string {
  if (g >= 1000) return `${(g / 1000).toFixed(1).replace(/\.0$/, '')} kg`
  return `${g} g`
}

function exportShoppingList() {
  if (!shoppingList.value.length) {
    ElMessage.warning('当前方案还没有食材清单')
    return
  }
  const header = ['识膳智行 · 购物清单', '==================', '']
  const lines = shoppingList.value.map((s) => `· ${s.name}　${formatAmount(s.amount)}`)
  const text = header.concat(lines).join('\n')
  const blob = new Blob(['\ufeff' + text], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `购物清单-${new Date().toISOString().slice(0, 10)}.txt`
  a.click()
  URL.revokeObjectURL(url)
  ElMessage.success('购物清单已导出')
}

async function loadPlans() {
  plans.value = await planApi.getPlans()
  if (plans.value.length && !current.value) await openPlan(plans.value[0].id)
}

// 从后端恢复持久化对话（刷新/换设备都不丢）；后端没有时才保留当前内存里的
async function loadServerChat() {
  try {
    const rows = await planApi.getChatHistory(60)
    if (rows.length) {
      chatMsgs.value = rows.map((m) => ({ role: m.role, content: m.content }))
    } else if (!chatMsgs.value.length) {
      chatMsgs.value = loadCurrentChat()
    }
  } catch {
    // 历史接口失败时至少恢复本地镜像
    if (!chatMsgs.value.length) chatMsgs.value = loadCurrentChat()
  }
}

async function openPlan(id: number) {
  current.value = await planApi.getPlan(id)
  activeDay.value = '1'
  await refreshImported()
}

// 标记"已导入日程"的按钮
async function refreshImported() {
  importedDays.value = new Set()
  for (const day of days.value) {
    const r = await checkinApi.getDay(day.date)
    if (r.items.some((i) => i.plan_day_id === day.id)) importedDays.value.add(day.id)
  }
}

// 生成：偏好面板 + 聊天文本 + 备注 一起提交；逐天流式显示
const genDays = ref(7)
const genStatus = ref('')                      // 生成进度提示（第几天、已完成多少天）
const genDone = ref(0)                         // 已完成天数
const genCurrent = ref(0)                      // 正在生成第几天
const genTotal = ref(7)                        // 本次目标天数
const progressEl = ref<HTMLElement | null>(null)

// 手机上生成按钮在页面底部，进度条出现在按钮下面，自动滚到视野中间避免被 tabBar 挡住
watch(generating, async (v) => {
  if (!v) return
  await nextTick()
  progressEl.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
})

// 进度百分比：已完成天数 + 当前天占位 45%，保证单调递增且最终 100%
const genPct = computed(() => {
  if (!generating.value) return 0
  const total = genTotal.value || genDays.value || 1
  if (genDone.value >= total) return 100
  const current = genCurrent.value > genDone.value && genCurrent.value <= total ? 0.45 : 0
  return Math.min(99, Math.max(4, Math.round(((genDone.value + current) / total) * 100)))
})

async function generate() {
  generating.value = true
  genDone.value = 0
  genCurrent.value = 0
  genTotal.value = genDays.value
  genStatus.value = `正在准备生成 ${genDays.value} 天方案…`
  const days: PlanDay[] = []
  const temp: Plan = {
    id: 0, title: '生成中…', status: 'active',
    summary: `正在为你逐天生成方案（0/${genDays.value}）…`,
    daily_target_calories: 0, provider: '', days: [],
  }
  current.value = temp
  activeDay.value = '1'
  importedDays.value = new Set()
  try {
    await planApi.generatePlanStream(
      {
        days: genDays.value,
        note: note.value,
        // 勾选框全空则传 undefined（省略该字段），后端回退使用健康档案里的偏好
        taste_preferences: prefs.value.taste_preferences.length ? prefs.value.taste_preferences : undefined,
        dietary_restrictions: prefs.value.dietary_restrictions.length ? prefs.value.dietary_restrictions : undefined,
        exercise_preferences: prefs.value.exercise_preferences.length ? prefs.value.exercise_preferences : undefined,
        chat_text: chatText.value,
      },
      {
        onStage: (p) => {
          genStatus.value = p.text || '正在准备…'
        },
        onProgress: (p) => {
          genCurrent.value = p.day_index
          if (typeof p.done === 'number') genDone.value = p.done
          if (typeof p.total === 'number' && p.total > 0) genTotal.value = p.total
          const total = genTotal.value || genDays.value
          genStatus.value = genDone.value >= total
            ? `已完成 ${genDone.value}/${total} 天，马上收尾…`
            : `正在生成第 ${p.day_index} 天…（已完成 ${genDone.value}/${total} 天）`
          current.value = { ...temp, days: [...days], summary: genStatus.value }
        },
        onDay: (d) => {
          days.push(d)
          genStatus.value = `已完成 ${days.length}/${genDays.value} 天，继续生成下一天…`
          current.value = { ...temp, days: [...days], summary: `正在生成…（${days.length}/${genDays.value} 天）` }
        },
        onDone: async (r) => {
          ElMessage.success('方案生成成功，已自动导入本周日程')
          await loadPlans()
          await openPlan(r.plan_id)
          emit('generated', r.plan_id)
        },
        onError: (msg) => {
          ElMessage.error(msg)
          current.value = null
        },
      },
    )
  } catch {
    ElMessage.error('生成失败，请稍后再试')
    current.value = null
  } finally {
    generating.value = false
  }
}

function confirmGenerate() {
  ElMessageBox.confirm(
    `将根据你的偏好、对话与健康档案生成 ${genDays.value} 天方案，已有方案会保留在历史里。继续？`,
    '生成养生方案',
    { confirmButtonText: '开始生成', cancelButtonText: '再想想', type: 'info' },
  ).then(generate).catch(() => {})
}

// 重新生成：先按当前输入生成新方案，成功后重置面板为"全新一轮"
async function regenerate() {
  await generate()
  resetForNewRound()
}

function confirmRegenerate() {
  ElMessageBox.confirm(
    '将按当前勾选与对话重新生成一份新方案；完成后会清空勾选，对话会保留用于后续约束抽取。继续？',
    '重新生成', { confirmButtonText: '重新生成', cancelButtonText: '取消', type: 'warning' },
  ).then(regenerate).catch(() => {})
}

// 重置本轮面板：只清空勾选/备注，保留对话（对话已持久化，作为长期约束来源）
function resetForNewRound() {
  chatInput.value = ''
  prefs.value = { taste_preferences: [], dietary_restrictions: [], exercise_preferences: [] }
  note.value = ''
}

// 复制某个历史对话为纯文本
async function copySession(s: ChatSession) {
  const text = s.msgs.map((m) => `${m.role === 'user' ? '我' : 'AI'}：${m.content}`).join('\n')
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('对话已复制')
  } catch {
    ElMessage.warning('复制失败，请手动选择文本')
  }
}

function clearChatHistory() {
  ElMessageBox.confirm('确定清空全部历史对话？清空后 AI 将不再记得之前的偏好。', '清空历史对话', {
    confirmButtonText: '清空', cancelButtonText: '取消', type: 'warning',
  }).then(async () => {
    try {
      await planApi.clearChatHistory()
    } catch {
      // 接口失败也清掉本地，避免界面残留
    }
    chatMsgs.value = []
    chatSessions.value = []
    try { localStorage.removeItem(CHAT_CURRENT_KEY) } catch { /* ignore */ }
    saveChatHistory()
  }).catch(() => {})
}

// ---- 可视化编辑某天 ----
const editDialog = ref(false)
const editForm = ref<{ dayIndex: number; meals: PlanMeal[] } | null>(null)

function openEdit(day: PlanDay) {
  editForm.value = { dayIndex: day.day_index, meals: JSON.parse(JSON.stringify(day.meals)) }
  editDialog.value = true
}

function addItem(meal: PlanMeal) {
  meal.items.push({ name: '', portion_g: 100 })
}

/** 运动处方兼容：新数据用 exercises（多条），旧数据只有 exercise（一条） */
function dayExercises(day: PlanDay) {
  if (day.exercises && day.exercises.length) return day.exercises
  return day.exercise ? [day.exercise] : []
}

async function saveEdit() {
  if (!editForm.value || !current.value) return
  const meals = editForm.value.meals
    .map((m) => ({ ...m, items: m.items.filter((i) => i.name.trim()) }))
    .filter((m) => m.items.length > 0)
  await planApi.updatePlanDay(current.value.id, editForm.value.dayIndex, { meals })
  ElMessage.success('方案已更新，热量已按营养库重算，改动会同步到日历')
  editDialog.value = false
  await openPlan(current.value.id)
  activeDay.value = String(editForm.value.dayIndex)
}

// ---- 导入日程 ----
async function importDay(day: PlanDay) {
  const r = await checkinApi.importFromPlan(day.id)
  ElMessage.success(r.message)
  importedDays.value.add(day.id)
}

onMounted(async () => {
  await Promise.all([loadPlans(), loadServerChat()])
})
</script>

<template>
  <div class="page">
    <!-- 定制向导：偏好面板 + 文字对话 -->
    <div class="page-card">
      <div>
        <h3 class="page-title" style="margin-bottom:4px"><AppIcon name="sparkles" :size="18" /> AI 养生方案定制</h3>
        <span class="sub">勾选偏好 + 直接和 AI 聊 → 合并生成 · 生成后可重生成 / 手动编辑</span>
      </div>

      <el-row :gutter="16" style="margin-top:14px">
        <el-col :span="12" :xs="24">
          <div class="wizard-box">
            <div class="wizard-title">① 勾选偏好（帮你回忆，可跳过）</div>
            <div class="pref-label"><AppIcon name="plate" :size="18" /> 口味</div>
            <el-checkbox-group v-model="prefs.taste_preferences">
              <el-checkbox v-for="t in TASTES" :key="t" :value="t">{{ t }}</el-checkbox>
            </el-checkbox-group>
            <div class="pref-label"><AppIcon name="ban" :size="18" /> 饮食禁忌</div>
            <el-checkbox-group v-model="prefs.dietary_restrictions">
              <el-checkbox v-for="t in RESTRICTIONS" :key="t" :value="t">{{ t }}</el-checkbox>
            </el-checkbox-group>
            <div class="pref-label"><AppIcon name="run" :size="18" /> 运动兴趣</div>
            <el-checkbox-group v-model="prefs.exercise_preferences">
              <el-checkbox v-for="t in EXERCISES" :key="t" :value="t">{{ t }}</el-checkbox>
            </el-checkbox-group>
          </div>
        </el-col>

        <el-col :span="12" :xs="24">
          <div class="wizard-box chat-box">
            <div class="wizard-title chat-title">
              <span>② 想说什么，直接和 AI 说（可选）</span>
              <el-button v-if="chatSessions.length" link type="primary" size="small" @click="chatDrawer = true">
                历史对话（{{ chatSessions.length }}）
              </el-button>
            </div>
            <div class="chat-list">
              <div v-if="!chatMsgs.length" class="chat-empty">
                例如：我下周要加班，晚饭想简单点；我爱吃辣但胃不好；不想吃外卖…
              </div>
              <div v-for="(m, i) in chatMsgs" :key="i" class="chat-row" :class="m.role">
                <div class="bubble">{{ m.content }}</div>
              </div>
            </div>
            <div class="chat-input">
              <el-input v-model="chatInput" placeholder="输入你的想法，回车发送" :disabled="chatting" @keyup.enter="sendChat" />
              <el-button :loading="chatting" @click="sendChat">发送</el-button>
            </div>
          </div>
        </el-col>
      </el-row>

      <div class="gen-actions">
        <el-radio-group v-model="genDays" :disabled="generating">
          <el-radio-button :value="3">3 天</el-radio-button>
          <el-radio-button :value="7">7 天</el-radio-button>
        </el-radio-group>
        <el-input v-model="note" placeholder="补充要求，如：下周想清淡一点" style="width:260px" maxlength="200" />
        <el-button type="success" :loading="generating" @click="confirmGenerate">
          {{ generating ? '正在逐天生成…' : `生成 ${genDays} 天方案` }}
        </el-button>
      </div>
      <!-- 生成进度：移动端用主题化进度条（天节点 + 流光），桌面保留原提示条 -->
      <div v-if="generating && (isMobile || props.generationOnly)" ref="progressEl" class="gp-card">
        <div class="gp-top">
          <div class="gp-title">
            <span class="gp-ico"><AppIcon name="sparkles" :size="14" :stroke="2" /></span>
            正在为你生成方案
          </div>
          <span class="gp-pct">{{ genPct }}%</span>
        </div>
        <div class="gp-track" role="progressbar" :aria-valuenow="genPct" aria-valuemin="0" aria-valuemax="100">
          <span class="gp-fill" :style="{ width: genPct + '%' }"><i class="gp-shine" /></span>
        </div>
        <div class="gp-steps">
          <span
            v-for="n in (genTotal || genDays)" :key="n" class="gp-step"
            :class="{ done: n <= genDone, cur: n > genDone && n === genCurrent }"
          >
            <AppIcon v-if="n <= genDone" name="check" :size="11" :stroke="2.8" />
            <template v-else>{{ n }}</template>
          </span>
        </div>
        <div class="gp-foot">
          <span class="gp-status">{{ genStatus || '正在准备…' }}</span>
          <span class="gp-hint">每天约 3~4 秒</span>
        </div>
      </div>
      <el-alert v-else-if="generating" :title="genStatus || '正在逐天生成方案…'" type="info" :closable="false" style="margin-top:10px" />
    </div>

    <!-- 历史方案切换 -->
    <div v-if="plans.length && !props.generationOnly" class="page-card">
      <span style="margin-right:8px;color:#909399">历史方案：</span>
      <el-select :model-value="current?.id" style="width:260px" @change="(v: number) => openPlan(v)">
        <el-option v-for="p in plans" :key="p.id" :value="p.id" :label="p.title" />
      </el-select>
    </div>

    <!-- 方案内容 -->
    <div v-if="current && !props.generationOnly" class="page-card">
      <div class="plan-toolbar">
        <el-alert :title="current.summary" type="success" :closable="false" class="summary-alert" />
        <el-button :disabled="generating" @click="confirmRegenerate"> 重新生成</el-button>
      </div>

      <el-tabs v-model="activeDay">
        <el-tab-pane v-for="day in days" :key="day.day_index" :name="String(day.day_index)" :label="`第${day.day_index}天`">
          <div class="day-head" :class="{ 'day-head-mobile': isMobile }">
            <div class="day-head-info">
              <b style="font-size:16px">{{ day.theme || `第${day.day_index}天` }}</b>
              <el-tag size="small" type="info" style="margin-left:8px">{{ day.date }}</el-tag>
              <el-tag size="small" style="margin-left:8px" effect="plain">全日约 {{ Math.round(day.nutrition?.calories || day.estimated_calories) }} kcal</el-tag>
            </div>
            <div class="day-head-actions">
              <el-button size="small" :disabled="generating" @click="openEdit(day)"><AppIcon name="edit" :size="16" /> 编辑这一天</el-button>
              <el-button size="small" type="success" :disabled="generating || importedDays.has(day.id)" @click="importDay(day)">
                {{ importedDays.has(day.id) ? '已导入日程' : '导入日程' }}
              </el-button>
            </div>
          </div>

          <!-- 手机：餐次卡片 -->
          <div v-if="isMobile" class="meal-cards">
            <div v-for="(row, mi) in day.meals" :key="mi" class="meal-card">
              <div class="mc-head">
                <span class="mc-type">{{ MEAL_LABELS[row.meal_type] || row.meal_type }}</span>
                <span class="mc-kcal">{{ row.calories }} kcal</span>
              </div>
              <div class="mc-items">
                <div v-for="item in row.items" :key="item.name" class="mc-item">
                  <span class="mc-item-name"><AppIcon name="plate" :size="18" /> {{ item.name }}</span>
                  <span class="mc-item-portion">约{{ item.portion_g }}g</span>
                </div>
                <div v-if="!row.items?.length" class="mc-empty">这一餐还没安排</div>
              </div>
            </div>
          </div>

          <!-- 桌面：原表格 -->
          <el-table v-else :data="day.meals" size="default" style="margin-top:10px">
            <el-table-column label="餐次" width="110">
              <template #default="{ row }">{{ MEAL_LABELS[row.meal_type] || row.meal_type }}</template>
            </el-table-column>
            <el-table-column label="内容" min-width="300">
              <template #default="{ row }">
                <div v-for="item in row.items" :key="item.name" class="meal-item">
                  <AppIcon name="plate" :size="18" /> {{ item.name }} <span class="portion">约{{ item.portion_g }}g</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="热量" width="110">
              <template #default="{ row }"><b>{{ row.calories }}</b> kcal</template>
            </el-table-column>
          </el-table>

          <el-card v-if="dayExercises(day).length" shadow="never" class="exercise-card">
            <div v-for="(ex, ei) in dayExercises(day)" :key="ei" class="exercise-row">
              <div class="exercise-icon"><AppIcon :name="ei === 0 ? 'run' : 'yoga'" :size="18" /></div>
              <div style="flex:1">
                <b>{{ ex.type }}</b>
                <span style="color:#909399;margin-left:10px">{{ ex.duration_min }} 分钟 · 消耗约 {{ ex.calories_burned }} kcal</span>
                <div class="tips" v-if="ex.tips"><AppIcon name="bulb" :size="18" /> {{ ex.tips }}</div>
              </div>
            </div>
          </el-card>
          <div v-if="day.sleep || day.water_ml" class="plan-extra">
            <span v-if="day.sleep"><AppIcon name="moon" :size="18" /> {{ day.sleep.bedtime }}–{{ day.sleep.wake_at }} · 目标 {{ day.sleep.target_h }} 小时</span>
            <span v-if="day.water_ml"><AppIcon name="droplet" :size="18" /> 饮水 {{ day.water_ml }} ml</span>
          </div>
        </el-tab-pane>
      </el-tabs>

      <!-- 购物清单：自动聚合方案里的食材（UI 待重做，先保功能可用） -->
      <div v-if="shoppingList.length" class="shopping-block">
        <div class="shopping-head">
          <b><AppIcon name="cart" :size="18" /> 本周采购</b>
          <span class="shopping-sub">{{ shoppingList.length }} 项食材 · 从方案自动聚合</span>
          <el-button size="small" type="success" plain @click="exportShoppingList"><AppIcon name="download" :size="18" /> 导出购物清单</el-button>
        </div>
        <div class="shopping-grid">
          <div v-for="s in shoppingList" :key="s.name" class="shopping-item">
            <span class="shopping-name">{{ s.name }}</span>
            <span class="shopping-amount">{{ formatAmount(s.amount) }}</span>
          </div>
        </div>
      </div>
    </div>
    <el-empty v-else-if="!generating && !props.generationOnly" description="还没有方案，勾选偏好或直接和 AI 聊几句，然后生成" />

    <!-- 可视化编辑弹窗 -->
    <el-dialog v-model="editDialog" title="编辑这一天（热量按营养库自动重算）" :width="isMobile ? '100%' : '640px'" :fullscreen="isMobile">
      <div v-for="(meal, mi) in editForm?.meals || []" :key="mi" class="edit-meal">
        <div class="edit-meal-title">{{ MEAL_LABELS[meal.meal_type] }}</div>
        <div v-for="(item, ii) in meal.items" :key="ii" class="edit-item">
          <el-input v-model="item.name" placeholder="菜名（尽量用常见菜，营养库能匹配）" style="flex:1" />
          <el-input-number v-model="item.portion_g" :min="10" :max="1500" style="width:130px" />
          <span>g</span>
          <el-button text type="danger" @click="meal.items.splice(ii, 1)">删除</el-button>
        </div>
        <el-button text type="primary" @click="addItem(meal)">+ 加一道菜</el-button>
      </div>
      <template #footer>
        <el-button @click="editDialog = false">取消</el-button>
        <el-button type="success" @click="saveEdit">保存修改</el-button>
      </template>
    </el-dialog>

    <!-- 历史对话抽屉：可查看 / 复制 -->
    <el-drawer v-model="chatDrawer" title="历史对话（可查看 / 复制）" :size="isMobile ? '90%' : '460px'">
      <div v-if="!chatSessions.length" class="chat-empty">暂无历史对话</div>
      <div v-for="(s, si) in chatSessions" :key="si" class="session">
        <div class="session-head">
          <span class="session-time">{{ s.time }}</span>
          <el-button link type="primary" size="small" @click="copySession(s)">复制</el-button>
        </div>
        <div v-for="(m, mi) in s.msgs" :key="mi" class="session-msg" :class="m.role">
          <b>{{ m.role === 'user' ? '我' : 'AI' }}：</b>{{ m.content }}
        </div>
      </div>
      <template #footer>
        <el-button v-if="chatSessions.length" type="danger" plain @click="clearChatHistory">清空全部</el-button>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.sub { color: #909399; font-size: 13px; }
.wizard-box { border: 1px solid #ebeef5; border-radius: 8px; padding: 12px 14px; height: 100%; background: #fafcff; }
.wizard-title { font-weight: 600; color: #409eff; margin-bottom: 8px; }
.chat-title { display: flex; justify-content: space-between; align-items: center; }
.pref-label { font-size: 13px; color: #606266; margin: 10px 0 4px; }

.session { border: 1px solid #ebeef5; border-radius: 8px; padding: 10px 12px; margin-bottom: 12px; }
.session-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.session-time { color: #909399; font-size: 12px; }
.session-msg { font-size: 13px; line-height: 1.6; margin: 4px 0; white-space: pre-wrap; }
.session-msg.user b { color: #409eff; }
.session-msg.assistant b { color: #67c23a; }

.chat-box { display: flex; flex-direction: column; }
.chat-list { flex: 1; min-height: 180px; max-height: 260px; overflow-y: auto; padding: 4px 2px; }
.chat-empty { color: #c0c4cc; font-size: 13px; line-height: 1.6; }
.chat-row { display: flex; margin-bottom: 8px; }
.chat-row.user { justify-content: flex-end; }
.chat-row.assistant { justify-content: flex-start; }
.bubble { max-width: 85%; padding: 8px 12px; border-radius: 10px; font-size: 13px; line-height: 1.5; white-space: pre-wrap; }
.chat-row.user .bubble { background: #409eff; color: #fff; }
.chat-row.assistant .bubble { background: #f0f2f5; color: #303133; }
.chat-input { display: flex; gap: 8px; margin-top: 8px; }

.gen-actions { display: flex; gap: 8px; align-items: center; justify-content: flex-end; margin-top: 14px; }

.plan-toolbar { display: flex; align-items: center; gap: 8px; margin-bottom: 14px; }
.summary-alert { flex: 1; }

.day-head { display: flex; justify-content: space-between; align-items: center; }
.meal-item { padding: 2px 0; }
.meal-item .portion { color: #909399; font-size: 12px; margin-left: 6px; }
.exercise-card { margin-top: 12px; background: #f0f9eb; border: 1px solid #e1f3d8; }
.plan-extra {
  display: flex; flex-wrap: wrap; gap: 14px;
  margin-top: 10px; padding: 10px 12px;
  background: #f4f8ff; border: 1px solid #e3edff; border-radius: 8px;
  font-size: 13px; color: #5a6b85;
}
.exercise-row { display: flex; align-items: center; gap: 14px; }
.exercise-icon { font-size: 30px; }
.tips { color: #909399; font-size: 13px; margin-top: 4px; }
.edit-meal { margin-bottom: 18px; }
.edit-meal-title { font-weight: 600; margin-bottom: 8px; }
.edit-item { display: flex; gap: 8px; align-items: center; margin-bottom: 8px; }

/* ============ 生成进度条（纸绿主题） ============ */
.gp-card {
  margin-top: 12px; padding: 12px 13px 11px;
  background: linear-gradient(180deg, #eef6da 0%, #e7f2cc 100%);
  border: 1px solid #d9e6bf; border-radius: 16px;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.7);
  font-family: 'Manrope', -apple-system, BlinkMacSystemFont, 'PingFang SC', 'HarmonyOS Sans SC',
    'Microsoft YaHei', sans-serif;
}
.gp-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.gp-title { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; font-weight: 800; color: #171a14; }
.gp-ico {
  width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center;
  background: #c2e07c; color: #171a14; box-shadow: 0 4px 10px rgba(122, 152, 40, 0.25);
}
.gp-pct {
  font-size: 15px; font-weight: 800; color: #171a14;
  font-variant-numeric: tabular-nums; letter-spacing: -0.02em;
}
.gp-track {
  position: relative; height: 10px; margin-top: 10px;
  border-radius: 999px; overflow: hidden;
  background: #ffffff;
  box-shadow: inset 0 1px 2px rgba(28, 36, 22, 0.08), 0 0 0 1px rgba(180, 212, 106, 0.35);
}
.gp-fill {
  position: relative; display: block; height: 100%; min-width: 10px;
  border-radius: 999px; overflow: hidden;
  background: linear-gradient(90deg, #a8cf58 0%, #c2e07c 55%, #b4d46a 100%);
  transition: width 0.55s cubic-bezier(0.22, 0.8, 0.24, 1);
}
.gp-shine {
  position: absolute; top: 0; left: 0; width: 42%; height: 100%;
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.65), transparent);
  animation: gp-slide 1.15s linear infinite;
}
@keyframes gp-slide {
  from { transform: translateX(-130%); }
  to { transform: translateX(340%); }
}
.gp-steps { display: flex; align-items: center; gap: 6px; margin-top: 10px; }
.gp-step {
  width: 21px; height: 21px; border-radius: 50%;
  display: grid; place-items: center;
  font-size: 10px; font-weight: 800; color: #6d7565;
  background: #fff; border: 1px solid #d9e6bf;
  font-variant-numeric: tabular-nums;
  transition: background 0.2s ease, color 0.2s ease, border-color 0.2s ease, transform 0.2s ease;
}
.gp-step.done { background: #171a14; color: #c2e07c; border-color: #171a14; }
.gp-step.cur {
  background: #c2e07c; color: #171a14; border-color: #a8cf58;
  box-shadow: 0 0 0 3px rgba(194, 224, 124, 0.45);
  transform: scale(1.06);
}
.gp-foot {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  margin-top: 8px;
}
.gp-status { font-size: 11.5px; font-weight: 700; color: #3f4639; line-height: 1.45; }
.gp-hint { font-size: 10.5px; color: #6d7565; flex: none; }

/* ============ 手机端 ============ */
.day-head-mobile {
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}
.day-head-info { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.day-head-actions { display: flex; gap: 8px; width: 100%; }
.day-head-actions .el-button { flex: 1; margin-left: 0; }

/* 餐次卡片 */
.meal-cards { display: flex; flex-direction: column; gap: 10px; margin-top: 10px; }
.meal-card {
  border: 1px solid #ebeef5;
  border-radius: 10px;
  padding: 10px 12px;
  background: #fcfcfd;
}
.mc-head {
  display: flex; align-items: baseline; justify-content: space-between;
  padding-bottom: 7px; border-bottom: 1px solid #f2f3f5;
}
.mc-type { font-size: 14px; font-weight: 600; color: #303133; }
.mc-kcal { font-size: 12px; color: #f56c6c; font-weight: 600; }
.mc-items { display: flex; flex-direction: column; gap: 5px; padding-top: 7px; }
.mc-item { display: flex; justify-content: space-between; gap: 8px; font-size: 13px; }
.mc-item-name { color: #303133; overflow: hidden; text-overflow: ellipsis; }
.mc-item-portion { color: #909399; font-size: 12px; white-space: nowrap; }
.mc-empty { font-size: 12px; color: #c0c4cc; }

/* 购物清单（临时样式，等新 UI 重做时再统一） */
.shopping-block { margin-top: 18px; padding-top: 16px; border-top: 1px dashed #e4e7ed; }
.shopping-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
.shopping-head b { font-size: 15px; color: #303133; }
.shopping-sub { font-size: 12px; color: #909399; flex: 1; min-width: 140px; }
.shopping-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 8px; }
.shopping-item { display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; background: #fafafa; border: 1px solid #ebeef5; border-radius: 8px; font-size: 13px; }
.shopping-name { color: #303133; }
.shopping-amount { color: #909399; font-variant-numeric: tabular-nums; }

@media (max-width: 768px) {
  .plan-toolbar { flex-wrap: wrap; }
  .summary-alert { flex: 1 1 100%; }
  .gen-actions { flex-wrap: wrap; }
  .gen-actions .el-button { flex: 1; margin-left: 0; }
  .edit-item { flex-wrap: wrap; }
  .edit-item .el-input { flex: 1 1 100% !important; }
  .chat-list { max-height: 300px; }

  /* —— 统一纸绿 / 青柠皮肤（仅手机宽度） —— */
  .page-title { color: var(--ink); }
  .sub { color: var(--muted); font-size: 12.5px; line-height: 1.55; }
  .wizard-box {
    border: 1px solid var(--line);
    border-radius: 16px;
    background: var(--soft);
    padding: 12px 12px 14px;
  }
  .wizard-title { color: var(--ink); font-weight: 800; font-size: 13.5px; display: flex; align-items: center; gap: 6px; }
  .wizard-title.chat-title { color: var(--ink); }
  .pref-label { color: var(--ink-2); font-size: 12.5px; font-weight: 700; }
  .chat-list { padding: 6px 2px; }
  .chat-row.user .bubble {
    background: var(--grad);
    color: var(--ink);
    border-radius: 16px 16px 6px 16px;
    box-shadow: 0 6px 14px rgba(122, 152, 40, 0.18);
  }
  .chat-row.assistant .bubble {
    background: #fff;
    color: var(--ink);
    border: 1px solid var(--line);
    border-radius: 16px 16px 16px 6px;
    box-shadow: 0 4px 10px rgba(28, 36, 22, 0.04);
  }
  .chat-empty { color: var(--muted); }
  .session-msg.user b { color: var(--green-tx); }
  .session-msg.assistant b { color: var(--green-tx); }
  .shopping-item {
    background: var(--soft);
    border: 1px solid var(--line);
    border-radius: 12px;
  }
  .shopping-name { color: var(--ink); }
  .shopping-amount { color: var(--muted); }
  .shopping-head b { color: var(--ink); }
  .shopping-sub { color: var(--muted); }
  .tips { color: var(--muted); }
  .session-time { color: var(--muted); }
}
</style>
