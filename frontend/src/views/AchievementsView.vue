<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
import { iconName } from '@/utils/icons'
// 成就徽章页：展示全部成就（自动解锁）+ 装备/卸下头衔
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import * as achApi from '@/api/achievements'
import type { Achievement } from '@/api/achievements'

const items = ref<Achievement[]>([])
const unlockedCount = ref(0)
const equippedId = ref<number | null>(null)
const loading = ref(false)

const COND_LABELS: Record<string, string> = {
  recognize_count: '累计识别',
  save_record_count: '累计保存饮食',
  streak_days: '连续打卡',
  manual_exercise_count: '累计运动',
  points_total: '累计积分',
  plan_count: '生成方案',
}
const COND_UNITS: Record<string, string> = {
  recognize_count: '次', save_record_count: '次', streak_days: '天',
  manual_exercise_count: '次', points_total: '分', plan_count: '份',
}

function condText(a: Achievement) {
  return `${COND_LABELS[a.condition_type] || a.condition_type} ${a.threshold} ${COND_UNITS[a.condition_type] || ''}`
}

async function load() {
  loading.value = true
  try {
    const r = await achApi.getAchievements()
    items.value = r.items
    unlockedCount.value = r.unlocked_count
    equippedId.value = r.equipped_achievement_id
    if (r.newly_unlocked?.length) {
      ElMessage.success(`解锁新成就：${r.newly_unlocked.join('、')}`)
    }
  } finally {
    loading.value = false
  }
}

async function toggleEquip(a: Achievement) {
  if (!a.unlocked) return
  if (a.equipped) {
    const r = await achApi.equipAchievement(null)
    ElMessage.success(r.message)
  } else {
    const r = await achApi.equipAchievement(a.id)
    ElMessage.success(r.message)
  }
  await load()
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-card">
      <div class="head">
        <div>
          <h3 class="page-title"><AppIcon name="medal" :size="18" /> 成就徽章</h3>
          <span class="sub">自动解锁 · 头衔可装备，排行榜会展示你装备的头衔</span>
        </div>
        <el-tag type="warning" effect="dark" size="large" round>已解锁 {{ unlockedCount }} / {{ items.length }}</el-tag>
      </div>

      <el-alert
        title="徽章/头衔不再用积分购买，改为「达成条件自动解锁」：连续打卡、累计识别、累计积分等达到门槛即自动点亮。头衔可自由装备/卸下。"
        type="info" :closable="false" style="margin-bottom:14px"
      />

      <el-row :gutter="14" v-loading="loading">
        <el-col v-for="a in items" :key="a.id" :span="6" :xs="12">
          <el-card shadow="hover" class="ach" :class="{ locked: !a.unlocked }">
            <div class="icon"><AppIcon :name="iconName(a.icon, 'medal')" :size="34" :stroke="1.7" /></div>
            <div class="name">{{ a.name }}</div>
            <div class="cat">
              <el-tag size="small" :type="a.category === 'title' ? 'danger' : 'primary'" effect="plain">
                {{ a.category === 'title' ? '头衔' : '徽章' }}
              </el-tag>
            </div>
            <div class="desc">{{ a.description }}</div>
            <div class="cond">{{ condText(a) }}</div>
            <div class="foot">
              <el-tag v-if="a.unlocked" type="success" size="small">已解锁</el-tag>
              <el-tag v-else type="info" size="small">未解锁</el-tag>
              <el-button
                v-if="a.unlocked"
                size="small"
                :type="a.equipped ? 'danger' : 'success'"
                plain
                @click="toggleEquip(a)"
              >
                {{ a.equipped ? '卸下' : '装备' }}
              </el-button>
            </div>
          </el-card>
        </el-col>
      </el-row>
    </div>
  </div>
</template>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: flex-start; }
.sub { color: #909399; font-size: 13px; }
.ach { text-align: center; margin-bottom: 14px; height: 100%; }
.ach.locked { opacity: 0.55; }
.ach .icon { display: flex; justify-content: center; color: var(--el-color-primary); margin: 6px 0; }
.ach .name { font-weight: 700; margin-bottom: 6px; }
.ach .cat { margin-bottom: 6px; }
.ach .desc { color: #606266; font-size: 13px; min-height: 36px; }
.ach .cond { color: #c0c4cc; font-size: 12px; margin: 6px 0; }
.ach .foot { display: flex; justify-content: space-between; align-items: center; margin-top: 8px; }

/* ============ 手机端：纸绿主题 ============ */
@media (max-width: 768px) {
  .head { flex-direction: column; align-items: stretch; gap: 10px; margin-bottom: 12px; }
  .head .el-tag { align-self: flex-start; height: 28px; padding: 0 12px; font-size: 12px; }
  .sub { color: var(--muted); font-size: 11.5px; line-height: 1.5; display: block; margin-top: 2px; }
  .page-card :deep(.el-row) { row-gap: 10px; }
  .ach.el-card {
    border: 1px solid var(--line);
    border-radius: 18px;
    background: #f7faee;
    box-shadow: none;
    margin-bottom: 0;
  }
  .ach:not(.locked).el-card { background: #f3f9e5; border-color: #d3e79f; }
  .ach:not(.locked) :deep(.el-card__body) { background: transparent; }
  .ach :deep(.el-card__body) { padding: 12px 10px; }
  .ach { text-align: center; margin-bottom: 0; height: 100%; }
  .ach.locked { opacity: 0.55; }
  .ach .icon { color: #6f9226; margin: 2px 0 4px; }
  .ach.locked .icon { color: #9aa38f; }
  .ach .name { font-size: 13.5px; font-weight: 800; color: var(--ink); margin-bottom: 5px; }
  .ach .cat { margin-bottom: 5px; }
  .ach .desc { color: var(--ink-2); font-size: 11px; line-height: 1.5; min-height: 32px; }
  .ach .cond { color: var(--muted); font-size: 10.5px; margin: 5px 0; }
  .ach .foot { margin-top: 6px; }
  .ach .foot :deep(.el-button) { height: 26px; min-height: 26px; padding: 0 10px; font-size: 11px; box-shadow: none; }
}
</style>
