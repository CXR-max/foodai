# 识膳智行 前端（Vue 3 + Vite + TS + Element Plus + ECharts）

## 启动

```bash
# 首次
npm install

# 之后每天开发（需后端 8000 已启动）
npm run dev

# 局域网手机访问（监听 0.0.0.0）
npm run dev:lan

# 类型检查 / 生产构建
npm run type-check
npm run build
```

打开 <http://127.0.0.1:5173>（已配置 `/api`、`/uploads` 代理到后端，免跨域）。

## 目录结构

```
frontend/src/
├── main.ts                 # 入口：Pinia + Router + Element Plus(中文) + 全局样式
├── App.vue                 # 只渲染 <router-view>
├── router/index.ts         # 路由表（桌面页面 + /m/* 手机页面）
├── api/                    # 每个后端模块一个类型化 API 文件（http.ts 统一封装）
├── stores/                 # auth（登录态）、todayCheckin（当日打卡状态）
├── layouts/MainLayout.vue  # 桌面端侧边栏 + 手机端底部 TabBar
├── views/                  # 桌面端页面
│   ├── DashboardView / ProfileView / RecognitionView / PlansView
│   ├── CheckInView / StatsView / MallView / AchievementsView / LeaderboardView
│   ├── WorkoutView / WorkoutDetailView / RunTrackView
│   ├── TerritoryView / TerritoryDetailView / TerritorySettleView
│   ├── DeviceView / LoginView / RegisterView / WelcomeView
├── views/mobile/           # 手机端页面（/m/* 路由）
│   ├── MobileMeView / MobilePlanView / MobilePlanDetail / MobileScheduleView
│   ├── MobileSportView / MobileCommunityView / MobilePostDetailView
│   ├── MobileFriendsView / MobileMessagesView / MobileChatView / MobileUserView
│   └── MobileAnalysisView / MobileWhatIfView
├── components/             # 通用组件
│   ├── AppIcon.vue         # 全站线性 SVG 图标（替代 emoji）
│   ├── EnergyBalance.vue   # 能量天平
│   ├── community/          # PostCard、ComposeSheet
│   ├── CoachChat / FaceCaptureDialog / SharePosterDialog
│   ├── StatTile / TrendChart / TrackMap / BasisPopover / MobileTabBar
├── styles/
│   ├── community.css       # 社区模块统一样式（.mc-* 设计系统）
│   └── mobile-skin.css     # 手机端统一皮肤（≤768px 生效，不污染桌面端）
├── composables/            # useIsMobile、useMiBand（蓝牙手环）
├── platform/location.ts    # 定位封装
└── utils/                  # date / icons / community / workout / territoryShape / planFeedback
```

## 主题与响应式约定

- **主题 token**：纸绿底 `#f0f7de`、白卡 `#fff`、青柠主色 `#c2e07c`、墨色文字 `#171a14`、薄荷浅底 `#e9f3cc`、琥珀 `#b8791a`、警示红 `#be4a3c`；定义在 `style.css`，手机端由 `mobile-skin.css` 统一注入到 `.main-mobile` 与 Element Plus 变量。
- **移动端适配**：`useIsMobile`（≤768px）判断；手机端由 `MainLayout.vue` 隐藏侧边栏/顶栏，改用底部 TabBar，`mobile-skin.css` 仅在媒体查询内覆写 Element Plus 组件样式，桌面端完全不受影响。
- **图标**：统一使用 `components/AppIcon.vue`（`utils/icons.ts` 中维护 `ICON_PATHS`），不再写 emoji。
- **社区设计系统**：`styles/community.css` 的 `.mc-*` 类（顶栏、卡片、按钮、分段控件、空状态、骨架屏、弹层、聊天输入条等），社区所有手机页共用。

## 常见修改速查

| 你想… | 去哪改 |
|---|---|
| **加新页面** | `views/XxxView.vue` 建文件 → `router/index.ts` 加一行（桌面菜单在 `MainLayout.vue` 的 `menus`；手机 Tab 在 `MobileTabBar.vue`） |
| **加/改图标** | `utils/icons.ts` 的 `ICON_PATHS` 加 path → 模板用 `<AppIcon name="xxx" />` |
| **改全局主题色** | `src/style.css` 的 CSS 变量（`--paper / --teal / --ink` 等） |
| **改手机端组件外观** | `src/styles/mobile-skin.css`（只影响 ≤768px） |
| **改社区样式** | `src/styles/community.css`（`.mc-*`） |
| **调接口超时** | `api/http.ts`（默认 30s；识别/生成方案在各自 api 文件里单独配置更长超时） |
| **改图表样式** | 各页面里的 ECharts `option` 配置，配色统一用项目色（青柠 `#97c459`、琥珀 `#c9973a`、墨绿 `#4f8f7b`、红 `#be4a3c`） |

## 演示账号

`backend/seed_demo.py` 会预置 5 个排行榜演示用户（`demo_xiaoming` / `demo_xiaohong` / `demo_fitness` / `demo_yoga` / `demo_newbie`），密码均为 `demo123456`。
