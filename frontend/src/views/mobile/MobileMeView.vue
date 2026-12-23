<script setup lang="ts">
// 移动端「我的」：数据总览 + 功能入口 + 能量天平（含身体推演入口）+ AI 教练
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as statsApi from '@/api/stats'
import * as wellnessApi from '@/api/wellness'
import type { DaySummary } from '@/api/wellness'
import type { Overview } from '@/api/stats'
import { useAuthStore } from '@/stores/auth'
// 融合：能量天平（三环下方）+ AI 教练（同页悬浮）
import EnergyBalance from '@/components/EnergyBalance.vue'
import CoachChat from '@/components/CoachChat.vue'

const router = useRouter()
const auth = useAuthStore()

const ov = ref<Overview | null>(null)
const day = ref<DaySummary | null>(null)
const loading = ref(true)

const shortcuts = [
  { title: '健康档案', icon: '👤', path: '/profile' },
  { title: '数据追踪', icon: '📈', path: '/stats' },
  { title: '身体推演', icon: '🔮', path: '/m/whatif' },
  { title: '积分商城', icon: '🛍', path: '/mall' },
  { title: '成就徽章', icon: '🎖', path: '/achievements' },
  { title: '排行榜', icon: '🏆', path: '/leaderboard' },
  { title: '饮食记录', icon: '🍽', path: '/recognition' },
  { title: '手环数据', icon: '⌚', path: '/m/band' },
]

const calPct = computed(() => {
  const max = day.value?.targets.calorie_max
  if (!max) return 0
  return Math.min(100, Math.round(((day.value?.intake.calories || 0) / max) * 100))
})

// 实际 / 推荐区间，区间来自后端 metric_bands，和日程页同源
const bands = computed(() => day.value?.bands || [])
const bandText = (key: string) => {
  const b = bands.value.find((x) => x.key === key)
  return b ? b.range_text : ''
}

async function load() {
  loading.value = true
  try {
    const [overview, summary] = await Promise.all([
      statsApi.getOverview(),
      wellnessApi.getDaySummary(),
    ])
    ov.value = overview
    day.value = summary
  } catch {
    // 拦截器已提示
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  auth.fetchMe().catch(() => {})
  load()
})
</script>

<template>
  <div class="m-page">
    <!-- 用户卡 -->
    <div class="profile">
      <div class="avatar">{{ (auth.user?.nickname || 'U').slice(0, 1) }}</div>
      <div class="profile-main">
        <div class="nickname">{{ auth.user?.nickname || auth.user?.username }}</div>
        <div class="meta">
          💰 {{ auth.user?.points_total ?? 0 }} 积分
          <span v-if="ov"> · 排名 No.{{ ov.rank }}</span>
        </div>
      </div>
    </div>

    <!-- 今日数据 -->
    <section class="block">
      <h3 class="block-title">今日数据</h3>
      <div v-if="loading" class="card skeleton">加载中…</div>
      <div v-else-if="ov" class="card">
        <div class="stat-grid">
          <div class="stat">
            <div class="stat-value">{{ Math.round(day?.intake.calories || 0) }}</div>
            <div class="stat-label">摄入 kcal</div>
            <div class="stat-sub">
              目标 {{ bandText('calorie') || `${day?.targets.calorie_min || '—'}~${day?.targets.calorie_max || '—'}` }}
            </div>
          </div>
          <div class="stat">
            <div class="stat-value">{{ Math.round(day?.burn.exercise_kcal || 0) }}</div>
            <div class="stat-label">运动消耗 kcal</div>
            <div class="stat-sub">推荐 {{ bandText('exercise') || `≥${day?.targets.exercise_burn_min || '—'}` }}</div>
          </div>
          <div class="stat">
            <div class="stat-value">{{ day?.water.total_ml || 0 }}</div>
            <div class="stat-label">饮水 ml</div>
            <div class="stat-sub">推荐 {{ bandText('water') || `${day?.water.target_ml || 2000} ml` }}</div>
          </div>
          <div class="stat">
            <div class="stat-value">{{ day?.sleep?.duration_h ? day.sleep.duration_h.toFixed(1) : '—' }}</div>
            <div class="stat-label">睡眠 小时</div>
            <div class="stat-sub">推荐 {{ bandText('sleep') || `≥${day?.targets.sleep_min_h || 7} h` }}</div>
          </div>
        </div>
        <el-progress :percentage="calPct" :stroke-width="8" :show-text="false" color="#67c23a" style="margin-top: 12px" />
        <div class="stat-foot">
          <span>今日任务 {{ day?.tasks.done || 0 }}/{{ day?.tasks.total || 0 }}</span>
          <span>连续打卡 {{ ov.streak_days }} 天</span>
        </div>
      </div>
    </section>

    <!-- 快捷入口 -->
    <section class="block">
      <h3 class="block-title">功能入口</h3>
      <div class="grid">
        <div v-for="s in shortcuts" :key="s.path" class="grid-item" @click="router.push(s.path)">
          <span class="grid-icon">{{ s.icon }}</span>
          <span class="grid-title">{{ s.title }}</span>
        </div>
      </div>
    </section>

    <!-- 融合：能量天平；摄入与主分支同源，消耗含「手动打卡 + 手环记录」
         （今日三环四环模块已按需求移除，能量天平与身体推演入口保留） -->
    <EnergyBalance />

    <!-- 融合：AI 教练只在这一页悬浮（FAB 抬到 tabBar 上方，不遮挡内容） -->
    <CoachChat />
  </div>
</template>

<style scoped>
/* ============ 设计 token（仅本页作用域，不动全局样式） ============ */
.m-page {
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
  --r-xl: 26px;
  --r-lg: 22px;
  --r-md: 16px;
  --shadow: 0 10px 28px rgba(28, 36, 22, 0.07);
  --shadow-lime: 0 18px 38px rgba(122, 152, 40, 0.2);

  display: flex; flex-direction: column; gap: 12px;
  margin: -10px 0 calc(-70px - env(safe-area-inset-bottom, 0px));
  padding: 10px 0 calc(72px + env(safe-area-inset-bottom, 0px));
  min-height: calc(100vh - 52px);
  background: var(--paper);
  box-shadow: 0 0 0 10px var(--paper);
  color: var(--ink);
  font-family: 'Manrope', -apple-system, BlinkMacSystemFont, 'PingFang SC', 'HarmonyOS Sans SC',
    'Microsoft YaHei', sans-serif;
  font-size: 14px;
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}

/* ---------- 身份卡 ---------- */
.profile {
  display: flex;
  align-items: center;
  gap: 12px;
  background: var(--teal);
  border-radius: var(--r-xl);
  padding: 18px 20px;
  color: var(--ink);
  box-shadow: var(--shadow-lime);
}
.avatar {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  font-weight: 800;
  color: var(--ink);
}
.nickname { font-size: 17px; font-weight: 800; letter-spacing: -0.2px; }
.meta { font-size: 12px; color: var(--ink-2); margin-top: 3px; }

/* ---------- 区块标题 / 卡片 ---------- */
.block-title {
  font-size: 14.5px; font-weight: 800; color: var(--ink);
  margin: 8px 4px 8px; display: flex; align-items: center; gap: 6px;
}
.card {
  background: #fff;
  border-radius: var(--r-lg);
  padding: 16px;
  box-shadow: var(--shadow);
}
.card.muted { background: var(--mint); }

/* ---------- 今日数据 ---------- */
.stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 8px; }
.stat { text-align: center; }
.stat-value {
  font-size: 20px; font-weight: 800; color: var(--ink);
  font-variant-numeric: tabular-nums; letter-spacing: -0.3px;
}
.stat-label { font-size: 12px; color: var(--muted); margin-top: 2px; }
.stat-sub { font-size: 11px; color: #8b937f; margin-top: 2px; }
.stat-foot {
  display: flex; justify-content: space-between;
  font-size: 12px; color: var(--muted); margin-top: 8px;
  padding-top: 10px; border-top: 1px dashed var(--line);
}
.m-page :deep(.el-progress-bar__outer) { background: var(--mint); }
.m-page :deep(.el-progress-bar__inner) { background: #97c459; }

/* ---------- 功能入口 ---------- */
.grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.grid-item {
  background: #fff;
  border-radius: var(--r-md);
  padding: 15px 8px;
  text-align: center;
  box-shadow: var(--shadow);
  transition: transform 0.15s;
}
.grid-item:active { transform: scale(0.97); background: var(--mint); }
.grid-icon { font-size: 20px; display: block; }
.grid-title { font-size: 12px; color: var(--ink-2); display: block; margin-top: 6px; font-weight: 600; }
.skeleton { font-size: 13px; color: var(--muted); text-align: center; padding: 16px; }
</style>
