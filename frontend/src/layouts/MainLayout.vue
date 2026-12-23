<script setup lang="ts">
import AppIcon from '@/components/AppIcon.vue'
// 主布局：桌面=左侧菜单 + 顶栏；手机=无顶栏，底部悬浮 tabBar（页面自带标题）
// 两种形态共用同一份菜单数据，桌面端行为与改造前完全一致
import { onBeforeUnmount, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Coin, Dish, DataLine, House, Medal, SwitchButton, User, Calendar, MagicStick, Trophy } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import { hasPendingCheckin, refreshTodayCheckin } from '@/stores/todayCheckin'
import { isMobile } from '@/composables/useIsMobile'
import MobileTabBar from '@/components/MobileTabBar.vue'

const auth = useAuthStore()
const route = useRoute()

const menus = [
  { path: '/dashboard', title: '仪表盘', icon: House },
  { path: '/profile', title: '健康档案', icon: User },
  { path: '/recognition', title: '食物识别', icon: Dish },
  { path: '/plans', title: '养生方案', icon: MagicStick },
  { path: '/checkin', title: '健康打卡', icon: Calendar },
  { path: '/workout', title: '运动', icon: DataLine },
  { path: '/stats', title: '数据追踪', icon: DataLine },
  { path: '/mall', title: '积分商城', icon: Coin },
  { path: '/achievements', title: '成就徽章', icon: Trophy },
  { path: '/leaderboard', title: '排行榜', icon: Medal },
]

// 红点：仅"健康打卡"菜单 + 今日还有未完成项时显示
function showDot(path: string) {
  return (path === '/checkin' || path === '/m/schedule') && hasPendingCheckin()
}

function refreshDot() {
  if (auth.isLoggedIn) refreshTodayCheckin()
}

onMounted(() => {
  // 刷新后拉取用户信息（保持顶栏昵称/积分最新）
  if (auth.isLoggedIn) {
    auth.fetchMe().catch(() => {})
    refreshDot()
  }
  // 切页面 / 切回窗口时都同步一次，打卡完成后红点立刻消失
  window.addEventListener('focus', refreshDot)
})

watch(() => route.path, refreshDot)

onBeforeUnmount(() => window.removeEventListener('focus', refreshDot))
</script>

<template>
  <el-container class="layout">
    <!-- 桌面：左侧固定菜单（手机上整块不渲染） -->
    <el-aside v-if="!isMobile" width="200px" class="aside">
      <div class="logo"><AppIcon name="plate" :size="18" /> 识膳智行</div>
      <el-menu :default-active="route.path" router background-color="#1d2530" text-color="#a3adb8" active-text-color="#67c23a">
        <el-menu-item v-for="m in menus" :key="m.path" :index="m.path">
          <el-badge is-dot :hidden="!showDot(m.path)" class="menu-badge">
            <el-icon><component :is="m.icon" /></el-icon>
          </el-badge>
          <span>{{ m.title }}</span>
        </el-menu-item>
      </el-menu>
    </el-aside>

    <el-container>
      <!-- 手机端不渲染 App 顶栏：底部 tabBar 已覆盖五大模块，退出登录在「我的」页 -->
      <el-header v-if="!isMobile" class="header">
        <span class="title">{{ route.meta.title }}</span>
        <div class="right">
          <el-tag type="warning" effect="dark" round>积分 {{ auth.user?.points_total ?? 0 }}</el-tag>
          <span class="nickname">{{ auth.user?.nickname }}</span>
          <el-button :icon="SwitchButton" circle size="small" @click="auth.logout()" title="退出登录" />
        </div>
      </el-header>
      <el-main class="main" :class="{ 'main-mobile': isMobile, 'main-full': isMobile && route.meta.immersive }">
        <router-view />
      </el-main>
    </el-container>

    <!-- 手机：底部 tabBar（沉浸页如聊天/详情页自带返回，不显示） -->
    <MobileTabBar v-if="isMobile && !route.meta.immersive" />
  </el-container>
</template>

<style scoped>
.layout { height: 100%; }
.aside { background: #1d2530; }
.logo {
  color: #fff; font-size: 18px; font-weight: 700;
  padding: 20px 16px; letter-spacing: 1px;
}
.aside :deep(.el-menu) { border-right: none; }
.menu-badge :deep(.el-badge__content.is-dot) { top: 50%; right: -6px; transform: translateY(-50%); }
.header {
  background: #fff; display: flex; align-items: center; justify-content: space-between;
  box-shadow: 0 1px 4px rgba(0, 21, 41, 0.08);
}
.header .title { font-size: 16px; font-weight: 600; }
.header .right { display: flex; align-items: center; gap: 12px; }
.main { padding: 16px; }

/* ---- 手机端 ---- */
.main-mobile {
  padding: 10px;
  padding-top: calc(10px + env(safe-area-inset-top, 0px));
  /* 给底部悬浮 tabBar 留出位置，否则页面最后一行内容会被盖住 */
  padding-bottom: calc(88px + env(safe-area-inset-bottom, 0));
  /* 统一纸绿底色：子页面卡片浮在其上 */
  background: #f0f7de;
}

/* 沉浸页：App 顶栏与 tabBar 都不渲染，页面自己控制上下留白 */
.main-full {
  padding: 0;
  padding-bottom: 0;
}

.drawer-logo {
  color: #1d2530;
  font-size: 17px;
  font-weight: 700;
  padding: 16px 16px 12px;
  letter-spacing: 1px;
  border-bottom: 1px solid #ebeef5;
  margin-bottom: 8px;
}
</style>
