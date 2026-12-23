# 识膳智行 · AI 健康管理平台

[![CI](https://github.com/CXR-max/foodai/actions/workflows/ci.yml/badge.svg)](https://github.com/CXR-max/foodai/actions/workflows/ci.yml)

拍照识别食物 + AI 定制养生方案 + 打卡积分 + 运动/领地跑 + 轻社区。  
后端 **FastAPI + SQLite**，前端 **Vue 3 + Vite + Element Plus + ECharts**；  
大模型支持**云端 / 本地一键切换**，默认零费用（Mock）也能跑通全部功能。

## 界面预览（手机端）

| 仪表盘 | 我的 | 食物识别 | 计划定制 |
|---|---|---|---|
| ![仪表盘](docs/screenshots/mobile-dashboard.png) | ![我的](docs/screenshots/mobile-me.png) | ![食物识别](docs/screenshots/mobile-recognition.png) | ![计划定制](docs/screenshots/mobile-plan.png) |
| **数据追踪** | **运动** | **社区** | **积分商城** |
| ![数据追踪](docs/screenshots/mobile-stats.png) | ![运动](docs/screenshots/mobile-workout.png) | ![社区](docs/screenshots/mobile-community.png) | ![积分商城](docs/screenshots/mobile-mall.png) |

> 全站采用统一的「纸绿底 + 白卡 + 青柠」视觉体系；手机端（≤768px）自动切换为移动端布局与底部 Tab，桌面端保持侧边栏布局。

## 功能模块

| 模块 | 说明 |
|---|---|
| 📷 食物识别 | 图片真解码校验 → 视觉模型逐道认菜估重 → 本地营养库算营养 → 多菜保存为多条记录；匹配方式可解释（精确/同义/别名/相似），低置信度弹候选确认；支持份量快捷、识别历史、逐道校准 |
| ✨ 养生方案 | 偏好勾选 + 持久化对话 → 本地 Qwen 抽取约束 → 约束求解器逐天流式生成（带进度） → 可视化编辑改菜 → 导入日程；支持历史方案、评分、沿用与重新启用 |
| ✅ 健康打卡 | 日历任务（餐食 / 运动 / 饮水 / 睡眠）+ 完成度积分 + 当日全清奖励 |
| 🏃 运动记录 | 跑步/徒步等运动 GPS 轨迹、实时配速、暂停恢复、运动报告；室内运动手动记录 |
| 🗺 领地跑 | 闭环跑步自动上传：网格栅格 → 平滑领地轮廓 → 活力衰减，好友切地与夺回倒计时（见[玩法方案](docs/运动板块-领地跑玩法与实现方案.md)） |
| 📊 数据追踪 | 热量趋势 / 体重轨迹 / 营养结构（ECharts）+ 周报 |
| ⌚ 手环数据 | 小米手环导出 ZIP / 目录导入、步数 / 睡眠 / 心率 / 电量同步与诊断（含自动扫描 `backend/band_inbox/`） |
| 🧮 身体推演 | 基于当前档案与饮食记录的能量/体重变化预测 |
| 👤 健康档案 | 身高体重 / BMI / 热量目标 / 口味偏好 / 饮食禁忌 / 体重记录；支持人脸登录 |
| 🏆 排行榜 · 成就 | 积分实时排名（Redis ZSet，不可用时降级 SQLite）+ 头衔徽章；成就徽章墙 |
| 🛍 积分商城 | 权益 / 实物券，积分兑换，核销码，库存扣减 |
| 💬 社区 | 动态发布（图文/视频）、点赞评论回复、好友关系、私信聊天、用户主页；手机端为独立沉浸式社区页面 |

## 技术栈

- **后端**：FastAPI · SQLAlchemy 2 · Alembic · SQLite · PyJWT · openai SDK · Pillow · openpyxl
- **前端**：Vue 3 · Vite · TypeScript · Element Plus · ECharts · Pinia · Vue Router · Leaflet · axios
- **大模型**：OpenAI 兼容协议；文字可走本地 Ollama（`qwen2.5:7b-instruct`）或云端，视觉走云端；真模型失败自动降级 Mock

## 系统架构

![系统架构](docs/architecture/system-architecture.png)

```
Vue 3 前端 (5173)
   │  /api、/uploads 代理
   ▼
FastAPI 后端 (8000) ── SQLite (backend/foodai.db) + backend/uploads/ 图片
   │
   ▼  LLM 抽象层（provider.py 工厂，业务代码零感知）
   ├── OpenAICompatProvider ── 文字：本地 Ollama / 云端智谱
   │                        └─ 视觉：云端 glm-4v-flash（429 时切备用模型）
   └── MockProvider（零依赖模拟；真模型失败自动降级，provider 字段如实标注 mock）
```

关键设计：**视觉模型只负责「认菜 + 判份量档位」，克重由本地标准份量校准、营养值由本地营养库计算**。  
口径统一，免费小模型也够用；识别错了可在识别页手动校准（只改菜名 + 克数，营养仍由本地库重算）。

## 快速开始

### 1. 后端

```powershell
cd backend
# 首次：创建虚拟环境并安装依赖（已有 .venv 可跳过）
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 首次：迁移 + 种子数据 + 200 道菜谱 + 激活默认菜系（幂等，可重复执行）
./.venv/Scripts/python.exe seed_all.py

# 启动（热重载；0.0.0.0 让同一 Wi-Fi 下的手机 / App 也能访问）
./.venv/Scripts/python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- 接口文档：<http://localhost:8000/docs>
- 数据库固定在 `backend/foodai.db`（已 gitignore，可由 `seed_all.py` 重建）
- 演示造数（排行榜/社区演示用户）：`./.venv/Scripts/python.exe seed_demo.py`

### 2. 前端

```powershell
cd frontend
npm install
npm run dev
```

打开 <http://127.0.0.1:5173>（`/api`、`/uploads` 已代理到 8000，免跨域）。  
局域网手机访问可用 `npm run dev:lan`，手机与电脑连同一 Wi-Fi 后访问 `http://<电脑IP>:5173`。

### 3. 本地文字模型（可选，推荐）

```powershell
# 模型放在仓库根目录 models/（已 gitignore），脚本会自动指向
.\scripts\start-ollama.ps1
```

Ollama 没启动时，文字请求会自动切云端（需配置 `CLOUD_API_KEY`），不会直接挂掉。  
也可以直接用 Ollama 官方方式启动：`ollama serve`，再 `ollama pull qwen2.5:7b-instruct`。

### 4. VSCode 任务

`.vscode/tasks.json` 已预置任务：`Ctrl+Shift+P` → **Tasks: Run Task** → 选择「后端: 启动 FastAPI」「前端: 启动 Vite」「环境: 初始化（首次）」「测试: 端到端 e2e」等。

### 5. Android App（可选，Capacitor 混合应用）

用 Capacitor 把 `frontend/dist` 打进 Android WebView 壳，生成可发给别人安装的 APK；App 内可设置后端地址，适合手机演示。

```powershell
cd frontend
$env:VITE_DEFAULT_SERVER = "http://<电脑局域网IP>:8000"   # 别人装上默认连这里
npm run build
npx cap sync android
cd android
.\gradlew.bat assembleRelease   # 需 JDK 21 + Android SDK 36
```

APK 产物在 `frontend/android/app/build/outputs/apk/release/app-release.apk`。服务器地址、签名、防火墙与分发注意事项见 [docs/android-app.md](docs/android-app.md)。

## 模型配置（`backend/.env`，不提交）

**切换统一用项目自带脚本，不要手改 `.env`**（首次可从 `.env.example` 复制）：

```powershell
cd backend
.\.venv\Scripts\python.exe switch_llm.py status    # 看当前配置
.\.venv\Scripts\python.exe switch_llm.py local     # 文字本地千问 + 视觉云端（推荐）
.\.venv\Scripts\python.exe switch_llm.py zhipu     # 全云端（智谱免费档）
.\.venv\Scripts\python.exe switch_llm.py mock      # 纯模拟，零费用
```

| 配置 | 作用 |
|---|---|
| `TEXT_PROVIDER=local/glm/qwen` | **决定文字走哪家**（只改 `LLM_MODE` 不生效） |
| `LLM_MODE=local` | 本地模式标记；文字走 Ollama，视觉仍走云端 |
| `CLOUD_VISION_MODEL` / `CLOUD_VISION_FALLBACK_MODEL` | 视觉主模型 + 限流备用模型 |
| `LLM_VISION_MAX_TOKENS` | 视觉输出上限，`glm-4v-flash` 硬上限 1024 |
| `TEXT_FALLBACK_TO_CLOUD` | 本地模型连不上时自动切云端 |
| `VISION_DAILY_QUOTA` / `VISION_DEDUPE_HOURS` | 每人每日识别上限、同图去重窗口 |

> 改 `.env` 后必须重启 uvicorn；配置只在进程启动时读取。

## 机密信息（不要提交）

- `backend/.env`（含 `CLOUD_API_KEY` / `ZHIPU_API_KEY` / `QWEN_API_KEY` / `JWT_SECRET`）**已在 `.gitignore`**，只放本地；
- 证书、`*.key`、`*.pem`、`auth.json`、`credentials*.json` 同样被忽略；
- 仓库自带提交前扫描，命中疑似 key 会**阻止提交**：

```powershell
# 每个克隆只需执行一次（启用版本库里的钩子）
git config core.hooksPath scripts/git-hooks

# 手动全量检查
python scripts/check_secrets.py
```

**万一误提交了 key**：`git rm --cached <文件>` → 立刻去平台**作废并重新生成**该 key（历史里的 key 已经泄露，改代码不够）→ 再提交。

## 营养库

| 口径 | 数量 |
|---|---|
| 活跃池（识别可命中） | **1,847** |
| staging（未激活，含四个外部源） | 11,576 |
| 总条目 | 13,423 |
| 同义/易混淆关系 | 34 组 / 58 条 |
| 别名 | 5,276 条 |

- 数据来源与许可、导入命令、扩容流程：[backend/app/data/SOURCES.md](backend/app/data/SOURCES.md)
- 200 道菜谱的营养预览：[docs/recipes-preview-200.md](docs/recipes-preview-200.md)

![营养库分层结构与关系](docs/figures/nutrition-library-architecture.png)

![13,423 条数据的审查流程](docs/figures/data-review-pipeline.png)

两张图由 `scripts/make_nutrition_figures.py` 生成（改数据后重跑即可刷新），版式自检用 `scripts/check_figure_layout.py`。

## 目录结构

```
foodai/
├── backend/
│   ├── app/
│   │   ├── main.py          # 入口：挂路由 / 种子 / LLM 状态
│   │   ├── core/            # 配置 / JWT / 限流 / 依赖
│   │   ├── models/          # 数据表定义（业务 + 营养库 + 手环 + 社区 + 领地）
│   │   ├── routers/         # auth / recipes / plans / workouts / territory /
│   │   │                    # community / friends / rewards / achievements …
│   │   ├── services/        # 营养计算 / 识别匹配 / 积分 / LLM 抽象层 / 领地算法 …
│   │   ├── schemas/         # 请求/响应模型
│   │   └── data/            # 种子 JSON / 菜谱 / 关系表 / SOURCES.md
│   ├── scripts/nutrition_import/   # 外部营养数据导入与治理工具
│   ├── alembic/             # 数据库迁移
│   ├── tests/               # pytest 测试（266 个用例）
│   └── seed_all.py          # 一键建库
├── frontend/
│   ├── src/
│   │   ├── views/           # 桌面端页面
│   │   ├── views/mobile/    # 手机端页面（社区 / 计划 / 运动 / 消息 / 我的 …）
│   │   ├── components/      # 通用组件（AppIcon / EnergyBalance / PostCard …）
│   │   ├── styles/          # 全局样式、社区样式、移动端统一皮肤
│   │   ├── api/ stores/ router/ utils/ composables/
│   │   └── main.ts
│   ├── android/             # Capacitor Android 原生工程（Manifest / 图标 / 签名配置）
│   ├── capacitor.config.ts  # 混合 App 打包配置
│   └── public/              # favicon、MediaPipe 人脸模型资源
├── scripts/                 # 数据图生成、密钥扫描、校验与模拟工具
├── docs/                    # 部署、设计文档、架构图与截图
└── data_sources/            # 外部原始数据（gitignore）
```

## 验证

```powershell
# 后端测试
cd backend
./.venv/Scripts/python.exe -m pytest tests -q      # 266 passed

# 前端类型检查 + 构建
cd ../frontend
npm run type-check
npm run build
```

CI（GitHub Actions）在 push / PR 时自动执行以上检查，见 [.github/workflows/ci.yml](.github/workflows/ci.yml)。

## 文档索引

| 文档 | 内容 |
|---|---|
| [backend/README.md](backend/README.md) | 后端结构、接口与脚本说明、模型配置、积分规则 |
| [frontend/README.md](frontend/README.md) | 前端结构、页面清单、主题与移动端适配约定 |
| [docs/deployment.md](docs/deployment.md) | 本机部署、端口、常见问题、数据重建 |
| [docs/android-app.md](docs/android-app.md) | Android 混合 App 打包、服务器设置、签名与分发说明 |
| [backend/app/data/SOURCES.md](backend/app/data/SOURCES.md) | 营养数据来源、许可、导入与扩容流程 |
| [docs/运动板块-领地跑玩法与实现方案.md](docs/运动板块-领地跑玩法与实现方案.md) | 领地跑规则评审、规则 v1.0、网格/闭环/衰减算法与分期 |
| [docs/运动板块-KYRO对标与改进建议.md](docs/运动板块-KYRO对标与改进建议.md) | 对标韩国 KYRO：规则差异、P0/P1/P2 改进与数值建议 |
| [docs/plan-module-v2.md](docs/plan-module-v2.md) | 计划模块 v2（生成 → 导入日程 → 打卡）说明 |
| [docs/face-login.md](docs/face-login.md) | 人脸登录对接与部署说明 |
| [docs/recipes-preview-200.md](docs/recipes-preview-200.md) | 200 道菜谱营养预览 |

## 已知限制

- 菜谱营养是「食材克重 × 食材营养」的估算（`verified=false`），非实验室检测值；
- 视觉识别依赖云端免费模型，高峰期可能 429，会切备用模型或降级 mock（页面会标注）；
- 外部数据（USDA/CoFID/MEXT）是英文/日文名，主要作食材原料与校准基准，未直接参与中文菜名匹配。
