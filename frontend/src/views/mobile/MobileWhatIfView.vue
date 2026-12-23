<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
// 身体推演模拟器（what-if）：把项目已有的 BMR / TDEE / 7700 kcal·kg⁻¹ 模型
// 从「后台算完给个数字」变成「前台可交互的前瞻推演」。
// 纯前端：档案、BMR、TDEE、每日目标全部复用 GET /profile 的现成结果，
// 不新增后端接口、不改任何 service、不建表、不写用户真实目标（只是「试试看」）。
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getProfile } from '@/api/profile'
import type { Profile } from '@/api/profile'

const router = useRouter()
const profile = ref<Profile | null>(null)
const loading = ref(true)
const fallback = ref(false)

// ---------- 滑块（假设变量） ----------
/** 每天少吃(+)/多吃(-) kcal */
const intakeDelta = ref(0)
/** 每天多走的步数 */
const steps = ref(0)
/** 每周中强度有氧次数（每次按 30 分钟估） */
const workouts = ref(0)
/** 推演时长（月） */
const months = ref(3)

// 与后端 nutrition.py / plan_targets.py 同源的常量
const ACTIVITY_FACTORS: Record<string, number> = {
  sedentary: 1.2, light: 1.375, moderate: 1.55, active: 1.725, athlete: 1.9,
}
const KCAL_PER_KG = 7700 // 1 kg 脂肪组织约 7700 kcal，与 recalc.py / plan_targets.py 同源
const WEEKS_PER_MONTH = 52 / 12

function calcBmr(weight: number, height: number, age: number, gender: string): number {
  // Mifflin-St Jeor：男 10W+6.25H-5A+5 / 女 -161
  return Math.round(10 * weight + 6.25 * height - 5 * age + (gender === 'male' ? 5 : -161))
}

/** 档案基线：优先用后端算好的值，缺字段才本地兜底 */
const base = computed(() => {
  const p = profile.value
  const weight = Number(p?.weight_kg) || 70
  const height = Number(p?.height_cm) || 175
  const age = Number(p?.age) || 22
  const gender = p?.gender || 'male'
  const activity = p?.activity_level || 'moderate'

  const bmr = Number(p?.bmr) || calcBmr(weight, height, age, gender)
  const tdee = Number(p?.prescription?.tdee) || Math.round(bmr * (ACTIVITY_FACTORS[activity] ?? 1.55))
  const target = Number(p?.prescription?.target) || Number(p?.daily_calorie_target) || 2000
  const deficit = tdee - target // 正 = 热量缺口（减重）
  const rate = -deficit * 7 / KCAL_PER_KG // 每周体重变化 kg（负 = 减）
  const bmi = height > 0 ? weight / (height / 100) ** 2 : 0
  const targetWeight = p?.target_weight_kg ? Number(p.target_weight_kg) : null

  return { weight, height, age, gender, activity, bmr, tdee, target, deficit, rate, bmi, targetWeight }
})

// ---------- 假设带来的额外能量差（均为估算，页面明确标注） ----------
/** 走路：约 0.7 m/步、1 kcal/(kg·km) → 0.0007 × 步数 × 体重 */
const stepKcal = computed(() => steps.value * 0.0007 * base.value.weight)
/** 中强度有氧：约 6 MET × 体重kg × 0.5h = 3 × 体重 kcal/次，摊到每天 */
const workoutDailyKcal = computed(() => workouts.value * 3 * base.value.weight / 7)

/** 假设下的每日净缺口 = 基线缺口 + 少吃 + 多走 + 有氧 */
const netDeficit = computed(() =>
  base.value.deficit + intakeDelta.value + stepKcal.value + workoutDailyKcal.value,
)
/** 假设下的每周体重变化（负 = 减） */
const weeklyKg = computed(() => -netDeficit.value * 7 / KCAL_PER_KG)
const totalWeeks = computed(() => months.value * WEEKS_PER_MONTH)

/** 体重下限按 BMI 18.5 钳制，避免线性外推到不合理的数字 */
const minWeight = computed(() => 18.5 * (base.value.height / 100) ** 2)
function weightAt(week: number, rate: number): number {
  return Math.max(minWeight.value, base.value.weight + rate * week)
}
const endWeight = computed(() => weightAt(totalWeeks.value, weeklyKg.value))
const baseEndWeight = computed(() => weightAt(totalWeeks.value, base.value.rate))
const endBmi = computed(() =>
  base.value.height > 0 ? endWeight.value / (base.value.height / 100) ** 2 : 0,
)
const deltaText = computed(() => {
  const d = endWeight.value - baseEndWeight.value
  return `${d >= 0 ? '+' : '−'}${Math.abs(d).toFixed(1)} kg`
})

/** 达标时间：仅减重方向、且设了目标体重时有意义 */
const reachText = computed(() => {
  const tw = base.value.targetWeight
  if (!tw || weeklyKg.value >= -0.001 || base.value.weight <= tw) return null
  const need = (base.value.weight - tw) / -weeklyKg.value
  if (need <= totalWeeks.value) return `约第 ${Math.ceil(need)} 周达到目标体重 ${tw} kg`
  return `推演期内未达标，按此速度约需 ${Math.ceil(need)} 周`
})

// ---------- 曲线（纯 SVG，不引入新依赖） ----------
const W = 320, H = 176, PAD_L = 34, PAD_R = 10, PAD_T = 12, PAD_B = 26
const series = computed(() => {
  const n = 40
  const b: { x: number; y: number }[] = []
  const s: { x: number; y: number }[] = []
  const vals: number[] = []
  for (let i = 0; i <= n; i++) {
    const wk = (i / n) * totalWeeks.value
    const wb = weightAt(wk, base.value.rate)
    const ws = weightAt(wk, weeklyKg.value)
    vals.push(wb, ws)
    b.push({ x: wk, y: wb })
    s.push({ x: wk, y: ws })
  }
  let lo = Math.min(...vals), hi = Math.max(...vals)
  const span = Math.max(hi - lo, 2)
  lo -= span * 0.15; hi += span * 0.15
  const px = (wk: number) => PAD_L + (wk / totalWeeks.value) * (W - PAD_L - PAD_R)
  const py = (w: number) => PAD_T + (1 - (w - lo) / (hi - lo)) * (H - PAD_T - PAD_B)
  const path = (arr: { x: number; y: number }[]) =>
    arr.map((p, i) => `${i ? 'L' : 'M'}${px(p.x).toFixed(1)},${py(p.y).toFixed(1)}`).join(' ')
  return {
    basePath: path(b), scenarioPath: path(s), lo, hi,
    endX: px(totalWeeks.value), endY: py(endWeight.value), baseEndY: py(baseEndWeight.value),
  }
})

const gridY = computed(() => {
  const { lo, hi } = series.value
  return [0, 0.5, 1].map((t) => ({
    y: PAD_T + t * (H - PAD_T - PAD_B),
    label: (hi - t * (hi - lo)).toFixed(1),
  }))
})

function applyPreset(kind: 'gentle' | 'keep' | 'push') {
  if (kind === 'gentle') { intakeDelta.value = 150; steps.value = 3000; workouts.value = 2; months.value = 3 }
  else if (kind === 'keep') { intakeDelta.value = 0; steps.value = 0; workouts.value = 0; months.value = 3 }
  else { intakeDelta.value = 300; steps.value = 8000; workouts.value = 5; months.value = 3 }
}

const intakeText = computed(() =>
  intakeDelta.value > 0 ? `少吃 ${intakeDelta.value}`
    : intakeDelta.value < 0 ? `多吃 ${-intakeDelta.value}` : '维持原目标',
)

onMounted(async () => {
  try {
    profile.value = await getProfile()
  } catch {
    fallback.value = true
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="m-page">
    <!-- 返回：与 m/analysis / m/band 一样不占底部 tab，手动回「我的」 -->
    <div class="topbar">
      <button class="back" @click="router.push('/m/me')">← 返回我的</button>
      <span class="topbar-title">身体推演</span>
    </div>

    <div class="intro">
      <h2>如果改变一个习惯，未来会怎样？</h2>
      <p>拖动下面的滑块，即时看到未来体重的两条曲线。只是「试试看」，不会改动你的真实目标或已生成的方案。</p>
      <p v-if="fallback" class="warn">档案读取失败，当前用示例档案演示；请到「健康档案」补全身高体重年龄。</p>
    </div>

    <!-- 基线卡：全部来自 /profile，口径与后端一致 -->
    <section class="block">
      <h3 class="block-title">当前基线 <em>来自健康档案</em></h3>
      <div class="card">
        <div v-if="loading" class="skeleton">加载中…</div>
        <template v-else>
          <div class="kv-grid">
            <div class="kv"><b>{{ base.weight.toFixed(1) }}</b><span>体重 kg</span></div>
            <div class="kv"><b>{{ base.bmi.toFixed(1) }}</b><span>BMI</span></div>
            <div class="kv"><b>{{ base.bmr }}</b><span>基础代谢 kcal</span></div>
            <div class="kv"><b>{{ base.tdee }}</b><span>每日消耗 TDEE</span></div>
            <div class="kv"><b>{{ base.target }}</b><span>每日摄入目标</span></div>
            <div class="kv"><b :class="{ good: base.deficit > 0 }">{{ base.deficit > 0 ? '缺口' : '盈余' }} {{ Math.abs(Math.round(base.deficit)) }}</b><span>kcal / 天</span></div>
          </div>
          <p class="foot-line">
            按「(摄入 − 消耗) × 7 ÷ 7700」推算，当前约
            <b>{{ base.rate > 0 ? '+' : '' }}{{ base.rate.toFixed(2) }} kg/周</b>
          </p>
        </template>
      </div>
    </section>

    <!-- 假设滑块 -->
    <section class="block">
      <h3 class="block-title">调整假设 <em>拖一拖，曲线实时变</em></h3>
      <div class="card">
        <div class="presets">
          <button class="preset" @click="applyPreset('gentle')">温和减脂</button>
          <button class="preset" @click="applyPreset('keep')">保持现状</button>
          <button class="preset" @click="applyPreset('push')">加速冲刺</button>
        </div>

        <label class="slider-row">
          <span class="slider-label">每天<em>{{ intakeText }}</em></span>
          <input v-model.number="intakeDelta" type="range" min="-500" max="500" step="50" />
          <span class="slider-val">{{ intakeDelta > 0 ? '+' : '' }}{{ intakeDelta }} kcal</span>
        </label>
        <label class="slider-row">
          <span class="slider-label">每天多走<em>{{ steps.toLocaleString() }} 步</em></span>
          <input v-model.number="steps" type="range" min="0" max="8000" step="500" />
          <span class="slider-val">≈ {{ Math.round(stepKcal) }} kcal</span>
        </label>
        <label class="slider-row">
          <span class="slider-label">每周有氧<em>{{ workouts }} 次</em></span>
          <input v-model.number="workouts" type="range" min="0" max="7" step="1" />
          <span class="slider-val">≈ {{ Math.round(workoutDailyKcal) }} kcal/天</span>
        </label>
        <label class="slider-row">
          <span class="slider-label">推演时长<em>{{ months }} 个月</em></span>
          <input v-model.number="months" type="range" min="1" max="6" step="1" />
          <span class="slider-val">{{ totalWeeks.toFixed(0) }} 周</span>
        </label>
        <p class="foot-line">走路与有氧消耗按体重、MET 简化估算（≈0.0007×步数×体重、≈3×体重 kcal/次），仅供比较不同习惯的差别。</p>
      </div>
    </section>

    <!-- 曲线 -->
    <section class="block">
      <h3 class="block-title">体重曲线 <em>虚线 = 保持现状</em></h3>
      <div class="card">
        <svg :viewBox="`0 0 ${W} ${H}`" class="chart" role="img" aria-label="体重推演曲线">
          <g v-for="g in gridY" :key="g.y">
            <line :x1="PAD_L" :x2="W - PAD_R" :y1="g.y" :y2="g.y" class="grid-line" />
            <text :x="PAD_L - 5" :y="g.y + 3" class="axis-text" text-anchor="end">{{ g.label }}</text>
          </g>
          <line :x1="PAD_L" :x2="W - PAD_R" :y1="H - PAD_B" :y2="H - PAD_B" class="axis-line" />
          <text :x="PAD_L" :y="H - 8" class="axis-text">现在</text>
          <text :x="W - PAD_R" :y="H - 8" class="axis-text" text-anchor="end">{{ months }} 个月后</text>
          <path :d="series.basePath" class="line-base" />
          <path :d="series.scenarioPath" class="line-scn" />
          <circle :cx="series.endX" :cy="series.baseEndY" r="3.5" class="dot-base" />
          <circle :cx="series.endX" :cy="series.endY" r="4.5" class="dot-scn" />
        </svg>
        <div class="legend">
          <span><i class="sw sw-base" />保持现状 {{ baseEndWeight.toFixed(1) }} kg</span>
          <span><i class="sw sw-scn" />当前假设 {{ endWeight.toFixed(1) }} kg</span>
        </div>
      </div>
    </section>

    <!-- 结果 -->
    <section class="block">
      <h3 class="block-title">推演结果</h3>
      <div class="card result">
        <div class="res-grid">
          <div class="kv"><b>{{ endWeight.toFixed(1) }}</b><span>{{ months }} 个月后体重 kg</span></div>
          <div class="kv"><b>{{ endBmi.toFixed(1) }}</b><span>届时 BMI</span></div>
          <div class="kv"><b>{{ weeklyKg > 0 ? '+' : '' }}{{ weeklyKg.toFixed(2) }}</b><span>kg / 周</span></div>
          <div class="kv"><b :class="{ good: endWeight < baseEndWeight }">{{ deltaText }}</b><span>相比保持现状</span></div>
        </div>
        <p v-if="reachText" class="reach"><AppIcon name="target" :size="18" /> {{ reachText }}</p>
        <p class="formula">
          净缺口 {{ Math.round(netDeficit) }} kcal/天 × 7 ÷ 7700 = {{ weeklyKg.toFixed(2) }} kg/周
          → {{ totalWeeks.toFixed(0) }} 周约 {{ (weeklyKg * totalWeeks).toFixed(1) }} kg
        </p>
        <p class="disclaimer">
          按 TDEE 与 7700 kcal/kg 做线性推算，未考虑代谢适应、平台期与水分波动；
          这是行为参考，不是医疗或减重承诺，也不写入你的真实目标。
        </p>
      </div>
    </section>
  </div>
</template>

<style scoped>
/* 沿用「我的」页的设计 token（仅本页作用域，不改全局样式） */
.m-page {
  --paper: #f0f7de;
  --teal: #c2e07c;
  --teal-dk: #b4d46a;
  --mint: #e9f3cc;
  --ink: #171a14;
  --ink-2: #3f4639;
  --muted: #6d7565;
  --line: #e6edd6;
  --r-lg: 22px;
  --r-md: 16px;
  --shadow: 0 10px 28px rgba(28, 36, 22, 0.07);

  display: flex; flex-direction: column; gap: 12px;
  margin: -10px 0 calc(-88px - env(safe-area-inset-bottom, 0px));
  padding: 10px 0 calc(90px + env(safe-area-inset-bottom, 0px));
  min-height: 100vh;
  background: var(--paper);
  box-shadow: 0 0 0 10px var(--paper);
  color: var(--ink);
  font-family: 'Manrope', -apple-system, BlinkMacSystemFont, 'PingFang SC', 'HarmonyOS Sans SC',
    'Microsoft YaHei', sans-serif;
  font-size: 14px; line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}
.topbar { display: flex; align-items: center; gap: 10px; padding: 4px 4px 0; }
.back {
  border: none; background: rgba(255,255,255,.65); color: var(--ink-2);
  font-size: 12.5px; font-weight: 700; padding: 7px 12px; border-radius: 999px;
  cursor: pointer;
}
.back:active { background: var(--teal); }
.topbar-title { font-size: 13px; font-weight: 800; color: var(--muted); }
.intro { padding: 4px 6px 0; }
.intro h2 { font-size: 19px; font-weight: 800; margin: 0 0 6px; letter-spacing: -.3px; }
.intro p { font-size: 12px; color: var(--ink-2); margin: 0; line-height: 1.7; }
.intro .warn { color: #b8791a; margin-top: 6px; }

.block { display: flex; flex-direction: column; }
.block-title {
  font-size: 14.5px; font-weight: 800; color: var(--ink);
  margin: 8px 4px 8px; display: flex; align-items: center; gap: 6px;
}
.block-title em {
  font-style: normal; font-size: 11.5px; font-weight: 500;
  color: var(--muted); margin-left: auto;
}
.card { background: #fff; border-radius: var(--r-lg); padding: 16px; box-shadow: var(--shadow); }
.skeleton { font-size: 13px; color: var(--muted); text-align: center; padding: 16px; }

.kv-grid, .res-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px 6px; }
.res-grid { grid-template-columns: repeat(2, 1fr); }
.kv { text-align: center; }
.kv b { display: block; font-size: 19px; font-weight: 800; font-variant-numeric: tabular-nums; letter-spacing: -.3px; }
.kv b.good { color: #4e8b2b; }
.kv span { display: block; font-size: 10.5px; color: var(--muted); margin-top: 2px; }
.foot-line { font-size: 11px; color: var(--muted); margin: 12px 0 0; line-height: 1.6; }
.foot-line b { color: var(--ink); }

.presets { display: flex; gap: 8px; margin-bottom: 14px; }
.preset {
  flex: 1; border: 1px solid var(--line); background: var(--mint); color: var(--ink-2);
  font-size: 12px; font-weight: 700; padding: 8px 4px; border-radius: 10px; cursor: pointer;
}
.preset:active { background: var(--teal); }
.slider-row { display: block; margin-bottom: 14px; }
.slider-label { display: flex; justify-content: space-between; font-size: 12.5px; color: var(--ink-2); font-weight: 700; }
.slider-label em { font-style: normal; color: #4e8b2b; }
.slider-val { display: block; text-align: right; font-size: 11px; color: var(--muted); margin-top: 2px; }
input[type="range"] {
  -webkit-appearance: none; appearance: none; width: 100%; height: 6px;
  background: var(--mint); border-radius: 999px; margin: 9px 0 0; outline: none;
}
input[type="range"]::-webkit-slider-thumb {
  -webkit-appearance: none; appearance: none; width: 20px; height: 20px;
  border-radius: 50%; background: #7aa828; border: 3px solid #fff;
  box-shadow: 0 2px 6px rgba(0,0,0,.18); cursor: pointer;
}
input[type="range"]::-moz-range-thumb {
  width: 20px; height: 20px; border-radius: 50%; background: #7aa828;
  border: 3px solid #fff; box-shadow: 0 2px 6px rgba(0,0,0,.18); cursor: pointer;
}

.chart { width: 100%; height: auto; display: block; }
.grid-line { stroke: var(--line); stroke-width: 1; stroke-dasharray: 3 4; }
.axis-line { stroke: var(--line); stroke-width: 1; }
.axis-text { fill: var(--muted); font-size: 9px; }
.line-base { fill: none; stroke: #b0b8a2; stroke-width: 2; stroke-dasharray: 5 4; }
.line-scn { fill: none; stroke: #7aa828; stroke-width: 2.8; stroke-linecap: round; }
.dot-base { fill: #b0b8a2; }
.dot-scn { fill: #7aa828; stroke: #fff; stroke-width: 1.5; }
.legend { display: flex; gap: 16px; justify-content: center; margin-top: 6px; font-size: 11px; color: var(--ink-2); }
.legend span { display: flex; align-items: center; gap: 5px; }
.sw { width: 14px; height: 3px; border-radius: 2px; display: inline-block; }
.sw-base { background: #b0b8a2; }
.sw-scn { background: #7aa828; }

.reach {
  margin: 14px 0 0; padding: 10px 12px; border-radius: 12px;
  background: var(--mint); color: var(--ink); font-size: 12.5px; font-weight: 700;
}
.formula {
  margin: 12px 0 0; padding: 10px 12px; border-radius: 10px;
  background: #f7f9fc; font-size: 11.5px; color: var(--ink-2); line-height: 1.7;
}
.disclaimer { font-size: 10.5px; color: var(--muted); margin: 10px 2px 0; line-height: 1.7; }
</style>
