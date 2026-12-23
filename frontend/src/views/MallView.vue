<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
import { iconName } from '@/utils/icons'
// 积分商城：分类浏览 + 兑换（核销码）+ 我的兑换
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import * as rewardsApi from '@/api/rewards'
import type { Reward } from '@/api/rewards'
import { useAuthStore } from '@/stores/auth'
import { isMobile } from '@/composables/useIsMobile'

const auth = useAuthStore()
const rewards = ref<Reward[]>([])
const redemptions = ref<any[]>([])
const tab = ref('all')
const drawer = ref(false)

const CATEGORIES = [
  { key: 'all', label: '全部' },
  { key: 'privilege', label: '产品权益' },
  { key: 'goods', label: '实物好券' },
]

const filtered = computed(() =>
  tab.value === 'all' ? rewards.value : rewards.value.filter((r) => r.category === tab.value),
)

// ---- 使用补签卡 ----
const makeupDialog = ref(false)
const makeupTarget = ref<any>(null)
const makeupDate = ref('')

function todayStr() {
  const d = new Date()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${d.getFullYear()}-${m}-${day}`
}

function openUse(rd: any) {
  if (rd.kind === 'makeup') {
    makeupTarget.value = rd
    makeupDate.value = todayStr()
    makeupDialog.value = true
  } else {
    // 其它券：直接标记使用
    doUse(rd)
  }
}

async function doUse(rd: any, checkDate?: string) {
  const res = await rewardsApi.useRedemption(rd.id, checkDate)
  auth.refreshPoints(res.points_total)
  ElMessage.success(res.message)
  makeupDialog.value = false
  await load()
}

async function confirmMakeup() {
  if (!makeupTarget.value) return
  if (!makeupDate.value) {
    ElMessage.warning('请选择要补签的日期')
    return
  }
  await doUse(makeupTarget.value, makeupDate.value)
}

async function load() {
  rewards.value = await rewardsApi.getRewards()
  redemptions.value = await rewardsApi.getRedemptions()
}

async function doRedeem(r: Reward) {
  await ElMessageBox.confirm(
    `确定用 ${r.points_cost} 积分兑换「${r.name}」吗？`,
    '确认兑换',
    { confirmButtonText: '确认兑换', cancelButtonText: '再想想', type: 'warning' },
  )
  const res = await rewardsApi.redeem(r.id)
  auth.refreshPoints(res.points_total)
  ElMessage.success(res.message)
  await load()
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-card">
      <div class="head">
        <el-tabs v-model="tab">
          <el-tab-pane v-for="c in CATEGORIES" :key="c.key" :name="c.key" :label="c.label" />
        </el-tabs>
        <div class="right">
          <el-tag type="warning" effect="dark" size="large" round><AppIcon name="coin" :size="18" /> 我的积分：{{ auth.user?.points_total ?? 0 }}</el-tag>
          <el-button @click="drawer = true">我的兑换（{{ redemptions.length }}）</el-button>
        </div>
      </div>

      <el-row :gutter="14">
        <el-col v-for="r in filtered" :key="r.id" :span="6" :xs="12">
          <el-card shadow="hover" class="reward">
            <div class="icon"><AppIcon :name="iconName(r.icon, 'gift')" :size="34" :stroke="1.7" /></div>
            <div class="name">{{ r.name }}</div>
            <div class="desc">{{ r.description }}</div>
            <div class="foot">
              <span class="cost">{{ r.points_cost }} 分</span>
              <span v-if="r.stock > 0" class="stock">剩 {{ r.stock }} 件</span>
              <span v-else-if="r.stock === -1" class="stock">充足</span>
            </div>
            <el-button
              type="success" style="width:100%"
              :disabled="!r.can_afford"
              @click="doRedeem(r)"
            >
              {{ r.can_afford ? '立即兑换' : `还差 ${r.points_cost - (auth.user?.points_total ?? 0)} 分` }}
            </el-button>
          </el-card>
        </el-col>
      </el-row>
    </div>

    <!-- 我的兑换抽屉 -->
    <el-drawer v-model="drawer" title="我的兑换（凭核销码领取）" :size="isMobile ? '88%' : '380px'">
      <el-empty v-if="!redemptions.length" description="还没有兑换记录" />
      <div v-for="r in redemptions" :key="r.id" class="redeem-item">
        <div class="row1">
          <span class="redeem-name"><AppIcon :name="iconName(r.icon, 'gift')" :size="16" /> {{ r.name }}</span>
          <el-tag size="small" :type="r.status === 'unused' ? 'success' : 'info'">
            {{ r.status === 'unused' ? '未使用' : '已使用' }}
          </el-tag>
        </div>
        <div class="code">核销码：<b>{{ r.code }}</b></div>
        <div class="time">-{{ r.points_spent }} 积分 · {{ new Date(r.created_at).toLocaleString('zh-CN') }}</div>
        <div v-if="r.status === 'unused'" class="use-row">
          <el-button size="small" type="success" plain @click="openUse(r)">
            {{ r.kind === 'makeup' ? '使用补签' : '使用/核销' }}
          </el-button>
        </div>
      </div>
    </el-drawer>

    <!-- 使用补签卡弹窗 -->
    <el-dialog v-model="makeupDialog" title="使用补签卡" :width="isMobile ? '100%' : '360px'" :fullscreen="isMobile">
      <p style="margin-top:0;color:#909399">选择要补签的日期（补签后该天记为已打卡，并奖励积分）</p>
      <el-date-picker
        v-model="makeupDate"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="选择补签日期"
        :disabled-date="(d: Date) => d.getTime() > Date.now()"
        style="width:100%"
      />
      <template #footer>
        <el-button @click="makeupDialog = false">取消</el-button>
        <el-button type="success" @click="confirmMakeup">确认补签</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.head { display: flex; justify-content: space-between; align-items: center; }
.head :deep(.el-tabs) { flex: 1; }
.head :deep(.el-tabs__header) { margin-bottom: 0; }
.right { display: flex; gap: 10px; align-items: center; padding-bottom: 8px; }
.reward { text-align: center; margin-bottom: 14px; }
.redeem-name { display: inline-flex; align-items: center; gap: 4px; }
.reward .icon { display: flex; justify-content: center; color: var(--el-color-warning); margin: 6px 0; }
.reward .name { font-weight: 700; }
.reward .desc { color: #909399; font-size: 12px; height: 34px; margin: 6px 0; }
.reward .foot { display: flex; justify-content: space-between; margin-bottom: 8px; }
.cost { color: #e6a23c; font-weight: 800; font-size: 17px; }
.stock { color: #c0c4cc; font-size: 12px; }
.redeem-item { border: 1px dashed #ddd; border-radius: 8px; padding: 12px; margin-bottom: 10px; }
.redeem-item .row1 { display: flex; justify-content: space-between; font-weight: 600; }
.redeem-item .code { margin-top: 6px; color: #67c23a; letter-spacing: 1px; }
.redeem-item .time { color: #c0c4cc; font-size: 12px; margin-top: 4px; }
.use-row { margin-top: 8px; display: flex; justify-content: flex-end; }

/* ============ 手机端：纸绿主题 ============ */
@media (max-width: 768px) {
  .head { flex-direction: column; align-items: stretch; gap: 10px; }
  .head :deep(.el-tabs) { flex: none; width: 100%; }
  .head :deep(.el-tabs__header) { margin-bottom: 0; }
  .head :deep(.el-tabs__nav) { display: flex; width: 100%; box-sizing: border-box; }
  .head :deep(.el-tabs__item) { flex: 1; text-align: center; padding: 0 8px !important; }
  .right { flex-wrap: nowrap; padding-bottom: 0; gap: 8px; align-items: center; }
  .right .el-tag { flex: 1; justify-content: center; height: 36px; border-radius: 999px; font-size: 12px; }
  .right .el-button { flex: none; height: 36px; padding: 0 12px; font-size: 12px; }

  .page-card :deep(.el-row) { row-gap: 10px; }
  .reward.el-card {
    border: 1px solid var(--line);
    border-radius: 18px;
    background: #f7faee;
    box-shadow: none;
    margin-bottom: 0;
    height: 100%;
  }
  .reward :deep(.el-card__body) {
    padding: 12px 10px;
    display: flex;
    flex-direction: column;
    height: 100%;
  }
  .reward { text-align: center; margin-bottom: 0; }
  .reward .icon { color: #6f9226; margin: 2px 0 4px; }
  .reward .name { font-size: 13.5px; font-weight: 800; color: var(--ink); }
  .reward .desc {
    font-size: 11px;
    color: var(--muted);
    height: 32px;
    margin: 4px 0 6px;
    line-height: 1.45;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }
  .reward .foot { margin-bottom: 8px; align-items: baseline; }
  .cost { color: var(--amber); font-size: 16px; font-weight: 800; }
  .stock { color: var(--muted); font-size: 10.5px; }
  .reward :deep(.el-button) { width: 100%; height: 32px; min-height: 32px; font-size: 12px; box-shadow: none; }

  .redeem-item {
    border: 1px solid var(--line);
    background: #fff;
    border-radius: 16px;
    padding: 12px;
    margin-bottom: 10px;
  }
  .redeem-item .row1 { color: var(--ink); font-weight: 800; }
  .redeem-item .code { color: var(--ink-2); margin-top: 6px; }
  .redeem-item .code b { color: #6f9226; letter-spacing: 1px; }
  .redeem-item .time { color: var(--muted); }
}
</style>
