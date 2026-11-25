"""同步凭据的加密与令牌工具（不碰登录态 JWT）

安全约定
- 令牌明文 **只在签发/查看时经登录态接口返回**，库里存的是 AES-GCM 密文
  + SHA-256 哈希（哈希只用于查找，不能还原令牌）。
- 主密钥是一个 32 字节随机文件，位于 backend/.sync_key（D 盘），
  由本模块首次使用时自动生成；不写入数据库、不写日志、已加入 .gitignore。
- 错误摘要一律脱敏，令牌全程不进日志、不进运行记录。

依赖 cryptography（AES-GCM），只装在 backend/.venv 里，没有全局安装。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings

_AAD = b"foodai.device.sync.credential.v1"
_KEY_CACHE: bytes | None = None


def _key() -> bytes:
    """读取（或首次生成）主密钥；进程内缓存，避免每次请求都读磁盘"""
    global _KEY_CACHE
    if _KEY_CACHE is not None:
        return _KEY_CACHE

    p = Path(settings.SYNC_CREDENTIAL_KEY_FILE)
    key: bytes | None = None
    if p.exists():
        try:
            key = base64.urlsafe_b64decode(p.read_text(encoding="utf-8").strip())
            if len(key) != 32:
                key = None
        except Exception:  # noqa: BLE001 —— 密钥文件损坏就重新生成，不让服务起不来
            key = None
    if key is None:
        key = AESGCM.generate_key(bit_length=256)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(base64.urlsafe_b64encode(key).decode("ascii"), encoding="utf-8")
    _KEY_CACHE = key
    return key


def encrypt_secret(payload: dict) -> str:
    """把一个字典（令牌 / OAuth access+refresh token）加密成 base64 字符串"""
    nonce = secrets.token_bytes(12)
    plain = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    blob = AESGCM(_key()).encrypt(nonce, plain, _AAD)
    return base64.urlsafe_b64encode(nonce + blob).decode("ascii")


def decrypt_secret(cipher: str) -> dict:
    raw = base64.urlsafe_b64decode(cipher)
    plain = AESGCM(_key()).decrypt(raw[:12], raw[12:], _AAD)
    return json.loads(plain.decode("utf-8"))


def make_token() -> str:
    """43 字符左右的高熵随机令牌"""
    return "sync_" + secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_mask(token: str) -> str:
    """页面展示用掩码，不泄露完整令牌"""
    return f"{token[:9]}••••{token[-4:]}"


def safe_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


def redact(text: str | None, limit: int = 180) -> str:
    """错误摘要脱敏：截断 + 抹掉任何疑似令牌的片段，避免凭据进运行记录"""
    if not text:
        return ""
    s = str(text)
    # 万一异常信息里带上了令牌，直接替换掉
    import re
    s = re.sub(r"sync_[A-Za-z0-9_\-]{10,}", "sync_***", s)
    s = re.sub(r"(Bearer\s+)[A-Za-z0-9._\-]{10,}", r"\1***", s)
    return s[:limit]
