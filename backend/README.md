# 识膳智行 后端（FastAPI + SQLite）

AI 健康管理平台后端。**默认 mock 模式，无需任何 API key 即可跑通全部功能**。

## 启动

完整的安装/启动/模型切换见根目录 [README.md](../README.md) 和 [部署说明](../docs/deployment.md)。最短路径：

```bash
cd backend
# 首次可从 .env.example 复制一份 .env（mock 模式无需填 key）
cp .env.example .env

./.venv/Scripts/python.exe seed_all.py                    # 首次：迁移 + 种子 + 200 道菜谱
./.venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
```

> `seed_all.py` 幂等，可重复执行；只建表不灌数据用 `python -m alembic upgrade head`。
> 它会导入 200 道菜谱，并把「家常菜 / 川 / 粤 / 鲁 / 苏」121 道设为 active。

- 接口文档：<http://localhost:8000/docs>
- 演示造数（排行榜/社区演示用户）：`./.venv/Scripts/python.exe seed_demo.py`
- 端到端自测（需先启动）：`./.venv/Scripts/python.exe e2e_test.py`
- 测试套件：`./.venv/Scripts/python.exe -m pytest tests -q`

## 模块一览

| 路由前缀 | 文件 | 说明 |
|---|---|---|
| `/api/auth` | `routers/auth.py` | 注册 / 登录 / JWT / 当前用户 |
| `/api/face` | `routers/face.py` | 人脸注册、核验登录（mock / 百度） |
| `/api/profile` | `routers/profile.py` | 健康档案、体重记录 |
| `/api/recognitions`、`/api/foods` | `routers/recognitions.py`、`foods.py` | 食物识别、营养库查询/统计 |
| `/api/food-records` | `routers/food_records.py` | 饮食记录 |
| `/api/plans` | `routers/plans.py` | 养生方案：对话抽取约束、生成、编辑、评分、导入日程 |
| `/api/checkins`、`/api/wellness` | `routers/checkins.py`、`wellness.py` | 打卡日历、饮水/睡眠/体检等 |
| `/api/workouts`、`/api/territory` | `routers/workouts.py`、`territory.py` | 运动记录/轨迹、领地跑（网格占领/衰减/夺回） |
| `/api/devices` | `routers/devices.py` | 手环数据导入、实时模拟与同步 |
| `/api/stats` | `routers/stats.py` | 热量/体重/营养趋势、周报 |
| `/api/points`、`/api/rewards`、`/api/achievements` | `points.py`、`rewards.py`、`achievements.py` | 积分、商城兑换、成就徽章 |
| `/api/community`、`/api/friends` | `community.py`、`friends.py` | 动态/评论/点赞/私信、好友关系 |
| 其它 | `daily.py`、`checkups.py`、`coach.py` | 每日汇总、体检、AI 教练 |

## 模型配置（`.env`，不提交）

| 用途 | 推荐配置 | 说明 |
|---|---|---|
| 文字 | `TEXT_PROVIDER=local` + `LLM_MODE=local` + `LOCAL_TEXT_MODEL=qwen2.5:7b` | 本地 Ollama，免费/离线；Ollama 没起时自动切云端 `CLOUD_TEXT_MODEL` |
| 视觉 | `CLOUD_VISION_MODEL=glm-4v-flash` | 本地没有视觉模型，必须走云端；`CLOUD_VISION_FALLBACK_MODEL` 作 429 限流兜底 |
| 输出上限 | `LLM_VISION_MAX_TOKENS=1024` | `glm-4v-flash` 的硬上限，设大会报 `max_tokens 非法` |
| 方案引擎 | `PLAN_ENGINE=solver` | CP-SAT 约束求解器逐天构造（当前 `.env` 使用）；改回 `llm` 可沿用大模型/Mock 生成 |

本地模型启动：

```powershell
# 模型放仓库根目录 models/（已 gitignore），脚本会自动指向
.\scripts\start-ollama.ps1
```

> 换模型/改 `.env` 后必须重启 uvicorn，配置只在进程启动时读取。
> 也可用 `.\.venv\Scripts\python.exe switch_llm.py local|zhipu|qwen|mock` 一键切换。

## 营养库表

- 表：`foods`、`food_aliases`、`food_relations`、`food_ingredients`、`food_recipes`、`food_recipe_items`、`import_batches`
- 内置种子：八大菜系 + 家常菜 + 轻食 + 单个食物/饮品，启动时 `foods` 为空会自动导入；也可手动：
  `./.venv/Scripts/python.exe seed_foods.py`（`--force` 覆盖）
- 外部数据导入（先安装导入依赖，再 dry-run，确认后加 `--commit`）：
  `./.venv/Scripts/python.exe -m pip install -r requirements-import.txt`
  `./.venv/Scripts/python.exe -m scripts.nutrition_import.importer 文件.csv --source tfda --version 2026 --license OGDL-1.0`
- 已内置的适配器：`tfda.py`、`cofid.py`、`usda.py`（FNDDS 2021-2023）、`mext.py`（日本 2023）、`recipes.py`（食材克重→菜品）、`activate.py`（staging 启停）
- 易混淆候选生成：`./.venv/Scripts/python.exe -m scripts.nutrition_import.relations`
- 自建菜谱（食材克重 → 菜品营养）：`./.venv/Scripts/python.exe -m scripts.nutrition_import.recipes recipe.json --commit`
- 启用/停用 staging 条目：`./.venv/Scripts/python.exe -m scripts.nutrition_import.activate --source tfda --food-type single_food --commit`
- 数据源、许可、字段映射、K-FIND 申请步骤和手动下载步骤见 [app/data/SOURCES.md](app/data/SOURCES.md)
- 手工整理 CSV 可复制 [app/data/import_template.csv](app/data/import_template.csv)
- 查看全部（含 staging）：`GET /api/foods?include_inactive=true`；规模统计：`GET /api/foods/stats`
- 当前已接入 TFDA 与 CoFID 适配器，默认 `active=false` 进入 staging，避免干扰识别活跃池

## 目录结构（一个功能 = 一个文件，好找好改）

```
backend/
├── .env.example               # 配置示例（复制为 .env 使用）
├── requirements.txt           # 依赖清单
├── seed_all.py                # 一键建库（迁移 + 种子 + 菜谱 + 激活）
├── seed_demo.py               # 演示造数脚本（排行榜/社区用户）
├── e2e_test.py                # 端到端测试
├── bench_llm.py               # 大模型基准测速（本地/云端对比）
├── switch_llm.py              # 一键切换文字/视觉模型配置
├── foodai.db                  # SQLite 数据库文件（首次迁移后生成，gitignore）
├── uploads/                   # 上传的食物图片（gitignore）
├── band_inbox/                # 手环导出包自动导入目录
├── alembic/                   # 数据库迁移
├── scripts/
│   ├── nutrition_import/      # 外部营养数据导入与治理（tfda/cofid/usda/mext…）
│   └── check_baidu_face.py    # 百度人脸接口联调脚本
├── tests/                     # pytest 测试
└── app/
    ├── main.py                # 入口：创建应用/挂路由/种子/LLM 状态
    ├── core/                  # config 配置 / security 密码与 JWT / deps / ratelimit
    ├── db/session.py          # 数据库连接
    ├── models/                # 数据表（用户/档案/识别/方案/打卡/运动/领地/社区/手环…）
    ├── schemas/               # API 请求参数校验
    ├── routers/               # API 路由，按模块一个文件（见上表）
    ├── services/
    │   ├── nutrition.py       # ★ BMI/BMR 计算 + 营养库匹配换算
    │   ├── points.py          # ★ 积分规则
    │   ├── planner.py         # 方案生成（求解器/大模型）
    │   ├── territory.py       # 领地跑算法（栅格/轮廓/衰减/切地）
    │   ├── community.py       # 社区动态/评论/私信
    │   ├── band_live.py / band_sync.py / device_import.py  # 手环
    │   ├── images.py          # 识别前图片压缩
    │   └── llm/               # ★ 大模型抽象层
    │       ├── provider.py    #   工厂：根据 .env 决定用 mock 还是真模型（含降级）
    │       ├── mock_provider.py
    │       ├── openai_compat.py
    │       ├── prompts.py     #   提示词
    │       └── foods_data.py  #   营养库加载/模糊匹配/换算
    └── data/                  # 种子 JSON / 菜谱 / 别名与关系表 / SOURCES.md
```

## 常见修改"去哪改"速查表

| 你想… | 去哪改 |
|---|---|
| **改积分数值/加积分规则** | `app/services/points.py` 顶部 `RULES` 表 |
| **接真实大模型（免费）** | 用 `switch_llm.py zhipu`，或在 `.env` 填 `CLOUD_API_KEY`（智谱 open.bigmodel.cn 免费申请）；重启即可 |
| **换别的厂商模型** | `.env` 改 `CLOUD_BASE_URL` + `CLOUD_TEXT_MODEL`，业务代码零改动 |
| **调响应速度 / 超时兜底** | `.env`：`LLM_TIMEOUT` / `LLM_MAX_RETRIES` / `LLM_*_MAX_TOKENS`；改完用 `bench_llm.py` 实测 |
| **调教 AI 识别/方案效果** | `app/services/llm/prompts.py` |
| **给营养库加菜** | `app/data/foods_data.json`，或按 `app/data/SOURCES.md` 用导入工具 |
| **给商城加奖励** | `app/main.py` 里 `SEED_REWARDS` 列表，删库重建或手动插一条 rewards |
| **数据库加字段** | `app/models/` 对应表加一列 → `python -m alembic revision --autogenerate -m "xx"` → `python -m alembic upgrade head` |
| **加新 API** | `app/routers/` 建文件，`main.py` 里 include 一行 |

## 大模型两层架构（重要设计）

```
业务代码 → 只认 LLMProvider 统一接口（provider.py 工厂）
              ├── MockProvider        ← 未配置 key 时（零 key 零成本）
              └── OpenAICompatProvider ← 云端智谱 / 本地 Ollama
                    └── 失败自动降级回 Mock（LLM_FALLBACK_TO_MOCK=true，结果如实标注 provider=mock）
```

调用治理：SDK 隐藏重试已关闭 + `LLM_TIMEOUT` + `LLM_MAX_RETRIES`，最坏等待 ≈ 超时 ×(重试+1)，超限立即降级 mock；方案逐天流式生成并推送进度，单天输出有上限防截断。

识别管线：**视觉模型只负责"认菜+估克重"，营养值由本地营养库计算**（口径统一，免费小模型也够用）；图片上传后先压缩（长边≤1024、JPEG）再送视觉模型。

## 积分规则（当前值）

完善档案 +20(一次) · 保存识别 +2 · 生成方案 +10 · 记体重 +2/日 · 方案任务 +3/项 · 当日全清 +10 · 手动打卡 +2/日
