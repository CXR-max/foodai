<script setup lang="ts">
// 手机底部导航（五大模块）：计划 / 日程 / 运动 / 社区 / 我的
// 悬浮毛玻璃胶囊：半透明底 + 背景模糊，选中项用项目主色浅绿胶囊托起
// 桌面端不渲染这个组件（由 MainLayout 用 v-if="isMobile" 控制）
// 其余功能（档案/数据追踪/商城/成就/排行榜）都从「我的」或「社区」进入
import { useRoute } from 'vue-router'
import { hasPendingCheckin } from '@/stores/todayCheckin'

const route = useRoute()

const tabs = [
  { key: 'plan', path: '/m/plan', title: '计划' },
  { key: 'schedule', path: '/m/schedule', title: '日程' },
  { key: 'sport', path: '/m/sport', title: '运动' },
  { key: 'community', path: '/m/community', title: '社区' },
  { key: 'me', path: '/m/me', title: '我的' },
]

// 打卡未完成时在「日程」上显示红点（复用全局打卡状态，和侧边栏红点同源）
function showDot(path: string) {
  return path === '/m/schedule' && hasPendingCheckin()
}
</script>

<template>
  <nav class="tabbar" aria-label="主导航">
    <router-link
      v-for="t in tabs"
      :key="t.path"
      :to="t.path"
      class="tab"
      :class="{ active: route.path === t.path }"
      :aria-current="route.path === t.path ? 'page' : undefined"
    >
      <span class="icon">
        <!-- 线性图标：统一 24 网格、圆角描边，颜色跟随选中态 -->
        <svg v-if="t.key === 'plan'" viewBox="0 0 24 24" aria-hidden="true">
          <rect x="4.2" y="3.6" width="15.6" height="16.8" rx="4" />
          <path d="M8.2 9h7.6M8.2 13h7.6M8.2 17h4.6" />
        </svg>
        <svg v-else-if="t.key === 'schedule'" viewBox="0 0 24 24" aria-hidden="true">
          <rect x="3.6" y="5.2" width="16.8" height="15.2" rx="4" />
          <path d="M8 3.2v4M16 3.2v4M3.6 10.2h16.8M9 15.2l2.1 2.1 3.9-3.9" />
        </svg>
        <svg v-else-if="t.key === 'sport'" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M3 12.6h4.1l2.2-6.2 4.2 11.2 2.4-5h5.1" />
        </svg>
        <svg v-else-if="t.key === 'community'" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M20.6 11.6a8.4 8.4 0 0 1-12.3 7.4l-4.7 1.4 1.6-4.4a8.4 8.4 0 1 1 15.4-4.4Z" />
          <circle cx="9" cy="11.6" r=".95" fill="currentColor" stroke="none" />
          <circle cx="12.3" cy="11.6" r=".95" fill="currentColor" stroke="none" />
          <circle cx="15.6" cy="11.6" r=".95" fill="currentColor" stroke="none" />
        </svg>
        <svg v-else viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="12" cy="8.1" r="3.8" />
          <path d="M4.6 20.2c.8-3.9 3.8-6.1 7.4-6.1s6.6 2.2 7.4 6.1" />
        </svg>
        <i v-if="showDot(t.path)" class="dot" />
      </span>
      <span class="label">{{ t.title }}</span>
    </router-link>
  </nav>
</template>

<style scoped>
.tabbar {
  position: fixed;
  left: 14px;
  right: 14px;
  /* 悬浮在页面内容之上，底部留一点呼吸感，并避开 iPhone 横条 */
  bottom: calc(10px + env(safe-area-inset-bottom, 0px));
  height: 60px;
  padding: 6px;
  display: flex;
  align-items: center;
  gap: 2px;
  z-index: 1000;
  border-radius: 26px;
  background: rgba(255, 255, 255, 0.72);
  -webkit-backdrop-filter: blur(18px) saturate(160%);
  backdrop-filter: blur(18px) saturate(160%);
  border: 1px solid rgba(255, 255, 255, 0.72);
  box-shadow:
    0 12px 32px rgba(28, 36, 22, 0.16),
    0 2px 6px rgba(28, 36, 22, 0.06),
    inset 0 1px 0 rgba(255, 255, 255, 0.65);
}
/* 不支持背景模糊的老浏览器：退化为高不透明度实底，避免文字看不清 */
@supports not ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) {
  .tabbar { background: rgba(250, 253, 243, 0.95); }
}

.tab {
  flex: 1;
  height: 48px;
  border-radius: 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  text-decoration: none;
  color: #6d7565;
  -webkit-tap-highlight-color: transparent;
  transition: background 0.18s ease, color 0.18s ease, box-shadow 0.18s ease, transform 0.12s ease;
}
.tab:active { transform: scale(0.96); }

.icon {
  position: relative;
  width: 22px;
  height: 22px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.icon svg {
  width: 21px;
  height: 21px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.9;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.label {
  font-size: 10.5px;
  line-height: 1.1;
  font-weight: 600;
  letter-spacing: 0.02em;
}

/* 选中态：项目主色浅绿胶囊（与日程/运动页的 --teal 同源） */
.tab.active {
  color: #171a14;
  font-weight: 800;
  background: linear-gradient(135deg, #d8ed9f 0%, #c2e07c 100%);
  box-shadow:
    0 6px 14px rgba(122, 152, 40, 0.22),
    inset 0 1px 0 rgba(255, 255, 255, 0.55);
}
.tab.active .label { font-weight: 800; }

.dot {
  position: absolute;
  top: -1px;
  right: -5px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #e5534b;
  box-shadow: 0 0 0 2px rgba(255, 255, 255, 0.9);
}
</style>
