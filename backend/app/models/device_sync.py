"""手环数据自动同步（C 方案：手机侧授权上报，后端对账/续期/状态刷新）

两张表，和现有 `devices` / `device_metrics` 完全解耦：
- `DeviceSyncCredential`：一个用户一条同步凭据。令牌明文用 AES-GCM 加密后存
  `secret_enc`，库里另存 `token_hash` 只用于查找校验；密钥文件在 backend 下、
  不入库不进日志不进仓库。撤消 / 轮换都只动这一行，不影响历史数据。
- `DeviceSyncRun`：每次上报或后台对账写一条运行记录，供「同步状态可查」使用。
  错误摘要做脱敏，不记令牌、不记原始报文。
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text

from app.db.session import Base


class DeviceSyncCredential(Base):
    """手机侧上报用的同步凭据（iPhone 快捷指令 / 后续官方 Health Kit 适配器共用）"""

    __tablename__ = "device_sync_credentials"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # 允许先签发再绑定设备；为空时上报落到该用户第一台设备
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=True, index=True)

    # apple_health=iPhone 快捷指令上报 | xiaomi_healthkit=官方云接口(预留) | mock=演示
    provider = Column(String(30), nullable=False, default="apple_health")
    token_hash = Column(String(64), nullable=False, unique=True, index=True)  # sha256(hex)
    token_mask = Column(String(40), nullable=False)          # 页面展示用，如 sync_••••3f2a
    # AES-GCM 密文(base64)，解出来是 {"sync_token": ..., "access_token": ..., ...}
    secret_enc = Column(Text, nullable=False)

    expires_at = Column(DateTime, nullable=True)            # 滑动续期后的到期时间
    renew_count = Column(Integer, nullable=False, default=0)
    last_used_at = Column(DateTime, nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)
    revoked_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class DeviceSyncRun(Base):
    """一次同步/对账的运行记录（成功或失败都记，状态卡据此判断）"""

    __tablename__ = "device_sync_runs"
    __table_args__ = (
        Index("ix_sync_run_user_created", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=True)
    credential_id = Column(Integer, ForeignKey("device_sync_credentials.id"), nullable=True)

    source = Column(String(30), nullable=False, default="apple_health")
    # success=正常写入 | partial=部分字段失败 | failed=请求级失败 | watchdog=后台对账
    status = Column(String(16), nullable=False, default="success")
    items = Column(Integer, nullable=False, default=0)     # 成功写入的天数
    message = Column(Text, nullable=True)                  # 脱敏后的摘要
    duration_ms = Column(Integer, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.now, index=True)
