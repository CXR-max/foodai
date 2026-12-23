"""
FastAPI 应用入口
启动：cd backend && python -m uvicorn app.main:app --reload --port 8000
接口文档：http://localhost:8000/docs
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.reward import Reward
from app.routers import (
    achievements, auth, checkins, checkups, coach, community, daily, devices, face, food_records,
    foods, friends, plans, points, profile, recognitions, rewards, stats, territory, wellness,
    workouts,
)
from app.services.achievement_seed import seed_achievements
from app.services.food_seed import seed_foods_if_empty

logger = logging.getLogger("app")
from app.services.llm.provider import get_llm_provider

# 预置的积分商城奖励（首次启动自动写入，想加奖励改这个列表）
# 注意：虚拟荣誉（头衔/徽章）已改为「成就解锁制」，不再用积分购买，故此处不包含 honor 类
SEED_REWARDS = [
    # 产品权益类
    ("补签卡", "privilege", "漏打卡的日子可以补签一次", 30, -1, "📅", "makeup"),
    ("方案定制券", "privilege", "生成方案时附加精细化定制要求", 80, -1, "⚡", "custom_plan"),
    ("专属头像框", "privilege", "解锁专属头像装饰框", 120, -1, "🎨", "avatar_frame"),
    # 实物/合作券类（虚拟库存 + 核销码，比赛演示用）
    ("健康零食礼包券", "goods", "低卡零食大礼包兑换券（线下核销）", 300, 20, "🥗", "physical"),
    ("运动周边盲盒券", "goods", "运动装备盲盒兑换券（线下核销）", 500, 10, "⚽", "physical"),
    ("健身房周体验卡", "goods", "合作健身房一周体验券（线下核销）", 800, 5, "💪", "physical"),
]


def seed_rewards():
    """首次启动时把奖励商品写进库（已有时跳过）"""
    db = SessionLocal()
    try:
        if db.query(Reward).count() == 0:
            for name, category, desc, cost, stock, icon, kind in SEED_REWARDS:
                db.add(Reward(name=name, category=category, description=desc,
                              points_cost=cost, stock=stock, icon=icon, kind=kind))
            db.commit()
            print(f"[种子] 已写入 {len(SEED_REWARDS)} 个商城奖励")
    finally:
        db.close()


def ensure_face_workout_tables():
    """启动时自建人脸底库表与运动记录表（结构直接取自模型定义，避免手写 SQL 对不上）"""
    from app.db.session import Base, engine
    from app.models.territory import (TerritoryCell, TerritoryChallenge, TerritoryEvent,
                                      TerritoryPref, TerritoryRun, UserFriend)
    from app.models.user_face import UserFace  # noqa: F401
    from app.models.workout import Workout  # noqa: F401
    try:
        Base.metadata.create_all(bind=engine, tables=[
            UserFace.__table__, Workout.__table__,
            TerritoryCell.__table__, TerritoryRun.__table__,
            TerritoryPref.__table__, TerritoryEvent.__table__, UserFriend.__table__,
            TerritoryChallenge.__table__,
        ])
        # 老库补列：create_all 不会给已存在的表加字段
        from sqlalchemy import text
        with engine.begin() as conn:
            cols = [r[1] for r in conn.execute(text("PRAGMA table_info(territory_prefs)"))]
            if cols and "color" not in cols:
                conn.execute(text("ALTER TABLE territory_prefs ADD COLUMN color VARCHAR(16)"))
            run_cols = [r[1] for r in conn.execute(text("PRAGMA table_info(territory_runs)"))]
            if run_cols and "cells_cut" not in run_cols:
                conn.execute(text("ALTER TABLE territory_runs ADD COLUMN cells_cut INTEGER DEFAULT 0"))
    except Exception as e:  # noqa: BLE001
        logger.warning("人脸/运动/领地表初始化跳过：%s", e)


def ensure_community_tables():
    """启动时自建社区表（帖子/评论/好友申请/会话消息），并给老库的 users 补社区字段。

    项目历史原因没有强制跑 alembic，新表统一在这里 create_all；
    create_all 不会给已存在的表加列，所以 users 的 uid/avatar_url/bio 单独 ALTER。
    """
    from sqlalchemy import text

    import app.models.community as cm
    from app.db.session import Base, engine
    try:
        Base.metadata.create_all(bind=engine, tables=[
            cm.Post.__table__, cm.PostLike.__table__, cm.Comment.__table__,
            cm.CommentLike.__table__, cm.FriendRequest.__table__,
            cm.Conversation.__table__, cm.Message.__table__,
        ])
        with engine.begin() as conn:
            cols = [r[1] for r in conn.execute(text("PRAGMA table_info(users)"))]
            if cols and "uid" not in cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN uid INTEGER"))
            if cols and "avatar_url" not in cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN avatar_url VARCHAR(200)"))
            if cols and "bio" not in cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN bio VARCHAR(120)"))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_uid ON users(uid)"))
            # 老用户回填号码（100000 + id），新用户注册时直接分配
            conn.execute(text("UPDATE users SET uid = 100000 + id WHERE uid IS NULL"))
    except Exception as e:  # noqa: BLE001
        logger.warning("社区表初始化跳过：%s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动/关闭钩子"""
    if settings.JWT_SECRET == "dev-secret-please-change" or len(settings.JWT_SECRET) < 24:
        logger.warning(
            "JWT_SECRET 仍是默认值或过短，任何人可伪造登录凭证；"
            "请在 backend/.env 里换成随机字符串（>=32 位）后重启"
        )
    ensure_face_workout_tables()
    ensure_community_tables()
    seed_rewards()
    seed_achievements(SessionLocal())
    seed_foods_if_empty()
    # 手环「实时」后台采样（融合）：每 BAND_SYNC_SECONDS 秒一条分钟级样本，
    # 页面轮询即可看到步数/心率在走；导出包投递目录也会被自动扫描导入。
    from app.services import band_live
    band_live.start_loop()
    try:
        yield
    finally:
        await band_live.stop_loop()


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)


@app.middleware("http")
async def log_rejected_writes(request, call_next):
    """诊断用：识别校准类写请求被 4xx 拒绝时，把请求体打到日志。

    只记录 /api/recognitions 的 PATCH，避免把登录密码等敏感字段写进日志。
    """
    if request.method == "PATCH" and request.url.path.startswith("/api/recognitions"):
        body = await request.body()
        response = await call_next(request)
        if response.status_code >= 400:
            logger.warning("REJECT %s %s -> %s body=%s", request.method, request.url.path,
                           response.status_code, body[:600])
        return response
    return await call_next(request)

# CORS 兜底（开发时前端走 vite proxy，一般用不到；演示直连 8000 时需要）
# 白名单在 .env 的 CORS_ORIGINS 配置，逗号分隔；部署到域名/手机 App 时改配置即可
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 上传图片静态目录（/uploads/xxx.jpg）
app.mount("/uploads", StaticFiles(directory=str(settings.UPLOAD_DIR)), name="uploads")

# 业务路由，统一挂 /api 前缀
for r in (auth, profile, recognitions, food_records, foods, plans, checkins, daily,
          wellness, face, workouts, territory, friends, stats, points, rewards, achievements,
          devices, coach, checkups, community):
    app.include_router(r.router, prefix="/api")


@app.get("/api/health")
def health():
    """健康检查"""
    return {"status": "ok", "app": settings.APP_NAME}


@app.get("/api/llm/status")
def llm_status(probe: bool = False):
    """查看当前模式与实际使用的模型。

    LLM_MODE=cloud → 文字+视觉都走云端智谱
    LLM_MODE=local → 文字走本地 Ollama，视觉仍走云端
    active_provider=mock 表示当前模式没配到可用 key（退回本地模拟）
    加 ?probe=1 会真的调用一次文字模型做连通性自检。
    """
    provider = get_llm_provider()
    info = {
        "LLM_MODE": settings.LLM_MODE,
        "is_local": settings.is_local,
        "active_provider": provider.name,            # mock / openai_compat
        "key_configured": bool(settings.text_api_key),
        "text_base_url": settings.text_base_url,
        "text_model": settings.text_model,
        "vision_base_url": settings.vision_base_url,
        "vision_model": settings.vision_model,
        "vision_key_configured": bool(settings.vision_api_key),
        "fallback_to_mock": settings.LLM_FALLBACK_TO_MOCK,
    }
    if probe:
        # 绕过 mock 兜底，直接测"真模型"本身：key 错/服务没起/网络不通会直接报错
        target = getattr(provider, "real", provider)
        try:
            reply = target.chat([{"role": "user", "content": "只回复两个字：正常"}])
            info["probe_ok"] = True
            info["probe_reply"] = (reply or "")[:50]
        except Exception as e:  # noqa: BLE001
            info["probe_ok"] = False
            info["probe_error"] = str(e)[:200]
    return info
