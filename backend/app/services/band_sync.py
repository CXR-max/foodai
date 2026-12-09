"""手机侧自动同步服务（C 方案的后端部分）

职责边界（重要，汇报口径以此为准）
------------------------------------------------
小米没有面向个人开发者的云端只读 API，做不到「后端定时直连小米云拉取」。
这里实现的是 C 方案的后端半边：
  手机侧（iPhone 快捷指令读 Apple 健康）授权一次 → 定时上报到 /devices/ingest
  后端：校验令牌 → 幂等入库 → 记录同步状态 → 令牌滑动续期 → 后台定时对账/补状态

所以后台定时任务做的是「对账 / 凭据刷新 / 失败重试标记 / 状态刷新」，
不是去小米云拉数据。ZIP 上传与 band_inbox 目录扫描完全不受影响，仍是兜底。

老师要求逐条对应：
- 授权一次            → issue() 签发长期令牌 + 滑动续期，手机配一次即可
- 定时脚本            → tick() 挂到 band_live 后台循环，每 60s 跑一次
- 同步状态可查        → status() + DeviceSyncRun 运行记录
- 来源标记            → source=apple_health，与 import/ble/api/demo 区分
- 凭据加密存储        → sync_crypto.py 的 AES-GCM，密文 + 哈希，密钥不入库
- 令牌过期自动刷新    → renew() / refresh_if_needed()
- 失败重试不中断服务  → 逐条 try/except + record() 记失败 + 后台异常隔离
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.device import Device
from app.models.device_sync import DeviceSyncCredential, DeviceSyncRun
from app.models.user import User
from app.services import sync_crypto

logger = logging.getLogger("app.sync")

APPLE_SOURCE = "apple_health"          # iPhone 快捷指令 / Apple 健康上报
# 只有这几个来源算「自动同步」；ZIP 导入 / 蓝牙 / 演示不参与同步状态判断
# gadgetbridge = 安卓 Gadgetbridge 直连手环后由 Termux 同步器定时上报（本地方案）
AUTO_SOURCES = (APPLE_SOURCE, "health_connect", "xiaomi_healthkit", "gadgetbridge")
SOURCE_LABELS = {
    "apple_health": "Apple 健康自动同步",
    "health_connect": "Health Connect 上报",
    "xiaomi_healthkit": "小米运动健康云服务",
    "gadgetbridge": "Gadgetbridge 手环直连上报",
    "import": "ZIP 文件导入",
    "ble": "蓝牙直连",
    "api": "第三方推送",
    "demo": "演示数据",
    "mock": "演示上报",
}


class SyncTokenError(Exception):
    """令牌相关错误，带稳定的 code 便于快捷指令/前端判断"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------- 令牌生命周期
def _active_credential(db: Session, user_id: int) -> DeviceSyncCredential | None:
    return (db.query(DeviceSyncCredential)
            .filter(DeviceSyncCredential.user_id == user_id,
                    DeviceSyncCredential.enabled.is_(True),
                    DeviceSyncCredential.revoked_at.is_(None))
            .order_by(DeviceSyncCredential.id.desc()).first())


def _ttl() -> timedelta:
    return timedelta(days=max(1, settings.SYNC_TOKEN_TTL_DAYS))


def issue(db: Session, user: User, device_id: int | None = None,
          provider: str = "apple_health", rotate: bool = False) -> dict:
    """签发（或查看）同步令牌。

    明文只在登录态接口里返回一次用于配置手机；库里存的是 AES-GCM 密文 + 哈希。
    rotate=True 会作废旧令牌，旧令牌立刻不能再用。
    """
    current = _active_credential(db, user.id)
    if current is not None and not rotate:
        secret = sync_crypto.decrypt_secret(current.secret_enc)
        return {
            "token": secret["sync_token"],
            "masked": current.token_mask,
            "provider": current.provider,
            "expires_at": current.expires_at.isoformat() if current.expires_at else None,
            "renew_count": current.renew_count,
            "rotated": False,
        }

    if current is not None:
        current.enabled = False
        current.revoked_at = datetime.now()

    token = sync_crypto.make_token()
    secret = {
        "sync_token": token,
        "provider": provider,
        # 官方 Health Kit / OAuth 接入时把 access_token / refresh_token 放在这里，
        # 同样加密存储；现在 iPhone 快捷指令路径用不到，留空占位。
        "access_token": "",
        "refresh_token": "",
        "issued_at": datetime.now().isoformat(),
    }
    cred = DeviceSyncCredential(
        user_id=user.id, device_id=device_id, provider=provider,
        token_hash=sync_crypto.token_hash(token),
        token_mask=sync_crypto.token_mask(token),
        secret_enc=sync_crypto.encrypt_secret(secret),
        expires_at=datetime.now() + _ttl(),
        renew_count=0, enabled=True,
        created_at=datetime.now(), updated_at=datetime.now(),
    )
    db.add(cred)
    db.commit()
    db.refresh(cred)
    return {
        "token": token,
        "masked": cred.token_mask,
        "provider": cred.provider,
        "expires_at": cred.expires_at.isoformat() if cred.expires_at else None,
        "renew_count": 0,
        "rotated": True,
    }


def revoke(db: Session, user: User) -> bool:
    cred = _active_credential(db, user.id)
    if cred is None:
        return False
    cred.enabled = False
    cred.revoked_at = datetime.now()
    db.commit()
    return True


def resolve(db: Session, token: str) -> tuple[User, Device, DeviceSyncCredential]:
    """校验上报令牌（免登录入口专用），返回用户 / 设备 / 凭据。"""
    if not settings.SYNC_INGEST_ENABLED:
        raise SyncTokenError("DISABLED", "后台自动同步已关闭")
    if not token or not token.startswith("sync_"):
        raise SyncTokenError("INVALID", "同步令牌格式不对")

    cred = (db.query(DeviceSyncCredential)
            .filter(DeviceSyncCredential.token_hash == sync_crypto.token_hash(token),
                    DeviceSyncCredential.enabled.is_(True),
                    DeviceSyncCredential.revoked_at.is_(None)).first())
    if cred is None:
        raise SyncTokenError("INVALID", "同步令牌无效或已撤销，请在网页里重新生成")

    # 二次校验：解密后常数时间比对，避免只靠哈希索引可能出现的误判
    secret = sync_crypto.decrypt_secret(cred.secret_enc)
    if not sync_crypto.safe_equal(secret.get("sync_token", ""), token):
        raise SyncTokenError("INVALID", "同步令牌校验失败")

    if cred.expires_at and cred.expires_at <= datetime.now():
        raise SyncTokenError("EXPIRED", "同步令牌已过期，请重新授权（网页里点轮换令牌）")

    user = db.get(User, cred.user_id)
    if user is None:
        raise SyncTokenError("INVALID", "令牌绑定的账号不存在")

    device = _pick_device(db, user, cred)
    return user, device, cred


def _pick_device(db: Session, user: User, cred: DeviceSyncCredential) -> Device:
    """令牌绑定的设备；没绑定就取第一台，一台都没有就自动建一台承接上报。"""
    device = None
    if cred.device_id:
        device = (db.query(Device)
                  .filter(Device.id == cred.device_id, Device.user_id == user.id).first())
    if device is None:
        device = (db.query(Device).filter(Device.user_id == user.id)
                  .order_by(Device.id.asc()).first())
    if device is None:
        device = Device(user_id=user.id, name="Apple 健康同步", model="iPhone 快捷指令",
                        platform="apple", status="bound", bind_source="apple_health",
                        created_at=datetime.now())
        db.add(device)
        db.flush()
    return device


def renew(db: Session, cred: DeviceSyncCredential) -> None:
    """每次成功上报都滑动续期：只要手机还在按周期上报，就不需要重新授权。"""
    if settings.SYNC_TOKEN_SLIDING:
        cred.expires_at = datetime.now() + _ttl()
    cred.last_used_at = datetime.now()
    cred.updated_at = datetime.now()


def refresh_if_needed(db: Session, cred: DeviceSyncCredential) -> bool:
    """凭据临近到期时自动刷新（官方 OAuth 预留位 + 当前令牌的滑动续期）。

    返回 True 表示这次确实做了刷新。后台 tick 与每次上报都会调用。
    """
    now = datetime.now()
    near_expiry = cred.expires_at is None or (cred.expires_at - now) < timedelta(days=7)
    if not near_expiry:
        return False
    try:
        secret = sync_crypto.decrypt_secret(cred.secret_enc)
        # 官方 Health Kit 接入后：用 secret['refresh_token'] 调小米 passport 换新
        # access_token 并写回；现在 iPhone 快捷指令不需要 OAuth，仅记录刷新时间。
        secret["refreshed_at"] = now.isoformat()
        cred.secret_enc = sync_crypto.encrypt_secret(secret)
        cred.expires_at = now + _ttl()
        cred.renew_count = (cred.renew_count or 0) + 1
        cred.updated_at = now
        return True
    except Exception as e:  # noqa: BLE001 —— 刷新失败不能影响已入库的数据
        logger.warning("同步凭据刷新失败(cred=%s): %s", cred.id, type(e).__name__)
        return False


# ---------------------------------------------------------------- 运行记录
def record(db: Session, *, user_id: int, device_id: int | None = None,
           credential_id: int | None = None, source: str = APPLE_SOURCE,
           status: str = "success", items: int = 0,
           message: str = "", started_at: datetime | None = None,
           commit: bool = True) -> None:
    """写一条同步运行记录。失败也要记，但记录本身失败不能影响主流程。"""
    try:
        run = DeviceSyncRun(
            user_id=user_id, device_id=device_id, credential_id=credential_id,
            source=source, status=status, items=items,
            message=sync_crypto.redact(message),
            duration_ms=int((time.time() - started_at.timestamp()) * 1000) if started_at else None,
            created_at=datetime.now(),
        )
        db.add(run)
        if commit:
            db.commit()
    except Exception as e:  # noqa: BLE001
        logger.warning("同步运行记录写入失败: %s", type(e).__name__)
        try:
            db.rollback()
        except Exception:
            pass


def status(db: Session, user: User) -> dict:
    """给前端状态卡用：凭据、上次同步、成功/失败、来源、数据缺口提示。"""
    cred = _active_credential(db, user.id)
    now = datetime.now()

    runs = (db.query(DeviceSyncRun)
            .filter(DeviceSyncRun.user_id == user.id)
            .order_by(DeviceSyncRun.created_at.desc(), DeviceSyncRun.id.desc())
            .limit(100).all())
    real_runs = [r for r in runs
                 if r.status != "watchdog" and r.source in AUTO_SOURCES]
    last = real_runs[0] if real_runs else None
    last_success = next((r for r in real_runs if r.status in ("success", "partial")), None)

    since7 = now - timedelta(days=7)
    ok7 = sum(1 for r in real_runs if r.created_at >= since7 and r.status in ("success", "partial"))
    fail7 = sum(1 for r in real_runs if r.created_at >= since7 and r.status == "failed")

    consecutive_failures = 0
    for r in real_runs:
        if r.status == "failed":
            consecutive_failures += 1
        elif r.status in ("success", "partial"):
            break

    stale_hours = None
    if last_success:
        stale_hours = round((now - last_success.created_at).total_seconds() / 3600, 1)
    is_stale = (last_success is None) or (stale_hours or 0) > settings.SYNC_STALE_HOURS

    days_left = None
    if cred and cred.expires_at:
        days_left = max(0, (cred.expires_at - now).days)

    if cred is None:
        hint = "还没配置自动同步。点「配置同步令牌」生成令牌，手机侧同步器配一次即可，之后不用再导出 ZIP。"
    elif is_stale:
        hint = f"已超过 {settings.SYNC_STALE_HOURS} 小时没收到手机上报，检查手机与电脑是否同一 Wi-Fi、手机侧同步器是否在运行。"
    elif last and last.status == "failed":
        hint = "上次同步失败，后台已记录；下一次上报会自动重试覆盖，不影响其它功能。"
    else:
        hint = "自动同步正常。手机按设定时间上报后，这里和今日手环数据会自动更新。"

    return {
        "configured": cred is not None,
        "enabled": bool(cred and cred.enabled and settings.SYNC_INGEST_ENABLED),
        "endpoint": "/api/devices/ingest",
        # 显示最近一次真实上报的来源（Gadgetbridge / Health Connect / Apple 健康…），
        # 没有记录时回落默认值，避免状态卡永远写死「Apple 健康」
        "source": (last.source if last else APPLE_SOURCE),
        "source_label": SOURCE_LABELS.get(last.source if last else APPLE_SOURCE, APPLE_SOURCE),
        "credential": ({
            "masked": cred.token_mask,
            "provider": cred.provider,
            "expires_at": cred.expires_at.isoformat() if cred.expires_at else None,
            "days_left": days_left,
            "renew_count": cred.renew_count or 0,
            "auto_renew": settings.SYNC_TOKEN_SLIDING,
            "last_used_at": cred.last_used_at.isoformat() if cred.last_used_at else None,
        } if cred else None),
        "last_run": (_run_dict(last) if last else None),
        "last_success": (_run_dict(last_success) if last_success else None),
        "stale_hours": stale_hours,
        "is_stale": is_stale,
        "ok_7d": ok7,
        "failed_7d": fail7,
        "consecutive_failures": consecutive_failures,
        "hint": hint,
        "watchdog_interval": settings.SYNC_WATCHDOG_SECONDS,
        "note": "后端定时做的是对账/凭据续期/状态刷新；真实采集由手机侧授权后上报，ZIP 导入仍保留为兜底。",
    }


def _run_dict(r: DeviceSyncRun) -> dict:
    return {
        "id": r.id, "status": r.status, "source": r.source,
        "source_label": SOURCE_LABELS.get(r.source, r.source),
        "items": r.items, "message": r.message,
        "duration_ms": r.duration_ms,
        "at": r.created_at.isoformat() if r.created_at else None,
    }


# ---------------------------------------------------------------- 后台定时对账
_last_tick = 0.0


def tick() -> None:
    """后台定时任务：凭据临期刷新、数据缺口标记、运行记录清理。

    挂在 band_live 的循环里，每 SYNC_WATCHDOG_SECONDS 秒一次。
    任何异常都只记日志，绝不抛出（不能把后台同步循环带崩）。
    """
    global _last_tick
    now_ts = time.time()
    if now_ts - _last_tick < settings.SYNC_WATCHDOG_SECONDS:
        return
    _last_tick = now_ts

    db = SessionLocal()
    try:
        creds = (db.query(DeviceSyncCredential)
                 .filter(DeviceSyncCredential.enabled.is_(True),
                         DeviceSyncCredential.revoked_at.is_(None)).all())
        now = datetime.now()
        for cred in creds:
            # 1) 令牌临期自动刷新
            refresh_if_needed(db, cred)

            # 2) 数据缺口对账：只在该用户当天还没有缺口记录时写一条，避免刷屏
            last_ok = (db.query(DeviceSyncRun)
                       .filter(DeviceSyncRun.user_id == cred.user_id,
                               DeviceSyncRun.status.in_(("success", "partial")),
                               DeviceSyncRun.source.in_(AUTO_SOURCES))
                       .order_by(DeviceSyncRun.created_at.desc()).first())
            gap = (last_ok is None or
                   (now - last_ok.created_at).total_seconds() / 3600 > settings.SYNC_STALE_HOURS)
            if gap:
                today0 = datetime.combine(now.date(), datetime.min.time())
                already = (db.query(DeviceSyncRun)
                           .filter(DeviceSyncRun.user_id == cred.user_id,
                                   DeviceSyncRun.status == "watchdog",
                                   DeviceSyncRun.created_at >= today0).count())
                if not already:
                    db.add(DeviceSyncRun(
                        user_id=cred.user_id, device_id=cred.device_id,
                        credential_id=cred.id, source=APPLE_SOURCE, status="watchdog",
                        items=0,
                        message=f"数据缺口：超过 {settings.SYNC_STALE_HOURS} 小时未收到手机上报，等待下一次自动化重试",
                        created_at=now,
                    ))

        # 3) 清理过期运行记录
        cutoff = now - timedelta(days=settings.SYNC_RUN_KEEP_DAYS)
        (db.query(DeviceSyncRun)
         .filter(DeviceSyncRun.created_at < cutoff).delete(synchronize_session=False))
        db.commit()
    except Exception as e:  # noqa: BLE001
        logger.warning("同步后台对账异常（不影响服务）: %s", type(e).__name__)
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


def run_mock(db: Session, user: User) -> dict:
    """演示用：模拟一次「令牌临期 → 自动刷新 → 重试成功」的手机上报链路。

    会写入今天的 apple_health 指标，方便本地直接看到页面数字与状态卡变化。
    真实 iPhone 快捷指令上报走 /devices/ingest，和这条链路完全独立。
    """
    started = datetime.now()
    cred = _active_credential(db, user.id)
    if cred is None:
        raise SyncTokenError("NOT_CONFIGURED", "请先生成同步令牌")

    # 制造一次「临期」再自动刷新，把刷新链路演示出来
    cred.expires_at = datetime.now() + timedelta(hours=1)
    refreshed = refresh_if_needed(db, cred)
    record(db, user_id=user.id, device_id=cred.device_id, credential_id=cred.id,
           status="failed", message="模拟：首次请求遇到凭据临期，触发自动刷新后重试",
           started_at=started)

    from app.routers.devices import _upsert_metric, _touch_device, _profile_bundle
    _, band_device, _ = resolve(db, sync_crypto.decrypt_secret(cred.secret_enc)["sync_token"])
    profile, _ = _profile_bundle(db, user.id)
    payload = {
        "metric_date": datetime.now().date().isoformat(),
        "steps": 8600, "hr_avg": 72, "hr_resting": 61,
        "sleep_minutes": 438, "calories": 210.0,
        "raw": {"demo_sync": True, "via": "mock-source"},
    }
    _upsert_metric(db, user, band_device, payload, APPLE_SOURCE, profile)
    _touch_device(db, band_device, APPLE_SOURCE)
    renew(db, cred)
    db.commit()
    record(db, user_id=user.id, device_id=band_device.id, credential_id=cred.id,
           status="success", items=1,
           message="模拟上报成功：凭据自动刷新后重试通过，写入 1 天数据",
           started_at=started)
    return {
        "ok": True, "refreshed": refreshed, "device_id": band_device.id,
        "source": APPLE_SOURCE, "renew_count": cred.renew_count or 0,
        "expires_at": cred.expires_at.isoformat() if cred.expires_at else None,
    }
