"""社区服务层：媒体落盘、序列化、好友关系、未读统计

路由层只负责参数校验与鉴权，凡是「两个接口都要用」的逻辑都放这里，
避免 posts / comments / users 三个路由各写一份，日后口径不一致。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.community import (Comment, CommentLike, Conversation, FriendRequest,
                                  Message, Post, PostLike)
from app.models.territory import UserFriend
from app.models.user import User
from app.services.images import compress_for_vision, validate_image

# ---- 图片 / 视频限制 ----
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
VIDEO_TYPES = {
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "video/webm": ".webm",
    "video/x-m4v": ".m4v",
}
MAX_IMAGES = 9
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 200 * 1024 * 1024
MEDIA_DIR = settings.UPLOAD_DIR / "community"

# 评论折叠：赞数达到这个值才算「高赞」，折叠态最多展示几条
COMMENT_LIKE_HOT = 3
COMMENT_PREVIEW_LIMIT = 3

MEDIA_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------- 用户号码
def ensure_uid(db: Session, user: User) -> User:
    """给还没有 uid 的用户分配 6 位号码（100000 + id）。"""
    if not user.uid:
        user.uid = 100000 + user.id
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def user_brief(u: User | None) -> dict:
    if u is None:
        return {"id": 0, "uid": 0, "nickname": "已注销用户", "avatar_url": None}
    return {
        "id": u.id,
        "uid": u.uid or (100000 + u.id),
        "nickname": u.nickname or u.username,
        "avatar_url": u.avatar_url,
    }


# ---------------------------------------------------------------- 好友关系
def friend_ids(db: Session, user_id: int) -> set[int]:
    rows = db.query(UserFriend.friend_id).filter(UserFriend.user_id == user_id).all()
    return {r[0] for r in rows}


def are_friends(db: Session, a: int, b: int) -> bool:
    if a == b:
        return False
    return db.query(UserFriend.id).filter(
        UserFriend.user_id == a, UserFriend.friend_id == b).first() is not None


def link_friends(db: Session, a: int, b: int) -> None:
    """双向写入 user_friends：领地跑的「好友筛选」直接复用这张表。"""
    for x, y in ((a, b), (b, a)):
        exists = db.query(UserFriend.id).filter(
            UserFriend.user_id == x, UserFriend.friend_id == y).first()
        if not exists:
            db.add(UserFriend(user_id=x, friend_id=y, created_at=datetime.now()))


def relation_of(db: Session, me: int, other: int) -> str:
    """me 与 other 的关系：self / friend / outgoing / incoming / none"""
    if me == other:
        return "self"
    if are_friends(db, me, other):
        return "friend"
    pending = (db.query(FriendRequest)
               .filter(FriendRequest.status == "pending",
                       or_(FriendRequest.from_id == me, FriendRequest.to_id == me))
               .filter(or_(FriendRequest.from_id == other, FriendRequest.to_id == other))
               .first())
    if pending:
        return "outgoing" if pending.from_id == me else "incoming"
    return "none"


# ---------------------------------------------------------------- 媒体落盘
def _public_url(path: Path) -> str:
    return f"/api/community/media/{path.name}"


async def read_limited(file: UploadFile, limit: int, label: str) -> bytes:
    data = await file.read()
    if len(data) > limit:
        raise HTTPException(status_code=400, detail=f"{label}不能超过 {limit // 1024 // 1024}MB")
    return data


def save_image(data: bytes, content_type: str) -> dict:
    """图片：真解码校验 → 长边 ≤1600 压成 JPEG → 存 uploads/community/"""
    try:
        validate_image(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    packed, _ = compress_for_vision(data, content_type, max_edge=1600, quality=85)
    name = f"{uuid.uuid4().hex}.jpg"
    path = MEDIA_DIR / name
    path.write_bytes(packed)
    try:
        from PIL import Image
        import io
        with Image.open(io.BytesIO(packed)) as img:
            w, h = img.size
    except Exception:  # noqa: BLE001
        w = h = 0
    return {"type": "image", "url": _public_url(path), "w": w, "h": h}


def save_avatar(data: bytes, content_type: str) -> str:
    """头像：校验 → 居中裁成正方形 → 256px JPEG 落盘，返回可公开访问的地址。"""
    try:
        validate_image(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        import io

        from PIL import Image

        with Image.open(io.BytesIO(data)) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            side = min(w, h)
            left, top = (w - side) // 2, (h - side) // 2
            rgb = rgb.crop((left, top, left + side, top + side)).resize(
                (256, 256), Image.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=86)
            packed = buf.getvalue()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="图片解析失败，请换一张") from exc
    name = f"{uuid.uuid4().hex}.jpg"
    path = MEDIA_DIR / name
    path.write_bytes(packed)
    return _public_url(path)


async def save_video(file: UploadFile) -> dict:
    """视频：分块写盘（不整段读进内存），返回可直接播放的地址。"""
    ext = VIDEO_TYPES.get((file.content_type or "").lower())
    if not ext:
        raise HTTPException(status_code=400, detail="仅支持 mp4 / mov / webm 视频")
    name = f"{uuid.uuid4().hex}{ext}"
    path = MEDIA_DIR / name
    size = 0
    try:
        with path.open("wb") as fh:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_VIDEO_BYTES:
                    raise HTTPException(
                        status_code=400,
                        detail=f"视频不能超过 {MAX_VIDEO_BYTES // 1024 // 1024}MB，"
                               "建议先压缩或剪辑短一点")
                fh.write(chunk)
    except HTTPException:
        path.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"视频保存失败：{exc}") from exc
    if size == 0:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="视频是空文件")
    return {"type": "video", "url": _public_url(path), "size": size,
            "w": 0, "h": 0, "duration": 0}


# ---------------------------------------------------------------- 序列化
def post_dict(p: Post, author: User | None, me_id: int, liked: bool = False) -> dict:
    return {
        "id": p.id,
        "body": p.body or "",
        "media_type": p.media_type,
        "media": p.media or [],
        "visibility": p.visibility,
        "like_count": p.like_count or 0,
        "comment_count": p.comment_count or 0,
        "liked": liked,
        "is_mine": p.user_id == me_id,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "author": user_brief(author),
    }


def comment_dict(c: Comment, author: User | None, me_id: int, liked: bool = False,
                 reply_to: User | None = None, replies: list[dict] | None = None,
                 reply_count: int = 0) -> dict:
    return {
        "id": c.id,
        "post_id": c.post_id,
        "body": c.body or "",
        "like_count": c.like_count or 0,
        "liked": liked,
        "is_mine": c.user_id == me_id,
        "parent_id": c.parent_id,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "author": user_brief(author),
        "reply_to": user_brief(reply_to) if reply_to else None,
        "replies": replies or [],
        "reply_count": reply_count,
    }


def liked_post_ids(db: Session, me_id: int, post_ids: list[int]) -> set[int]:
    if not post_ids:
        return set()
    rows = (db.query(PostLike.post_id)
            .filter(PostLike.user_id == me_id, PostLike.post_id.in_(post_ids)).all())
    return {r[0] for r in rows}


def liked_comment_ids(db: Session, me_id: int, comment_ids: list[int]) -> set[int]:
    if not comment_ids:
        return set()
    rows = (db.query(CommentLike.comment_id)
            .filter(CommentLike.user_id == me_id,
                    CommentLike.comment_id.in_(comment_ids)).all())
    return {r[0] for r in rows}


def authors_map(db: Session, user_ids: set[int]) -> dict[int, User]:
    ids = {i for i in user_ids if i}
    if not ids:
        return {}
    return {u.id: u for u in db.query(User).filter(User.id.in_(ids)).all()}


# ---------------------------------------------------------------- 未读
def unread_counts(db: Session, me: int) -> dict:
    """底部 tab 红点用：未读消息 + 待处理好友申请。"""
    conv_ids = [r[0] for r in db.query(Conversation.id)
                .filter(or_(Conversation.user_low == me, Conversation.user_high == me)).all()]
    msg = 0
    if conv_ids:
        msg = (db.query(func.count(Message.id))
               .filter(Message.conversation_id.in_(conv_ids),
                       Message.sender_id != me,
                       Message.read_at.is_(None)).scalar() or 0)
    req = (db.query(func.count(FriendRequest.id))
           .filter(FriendRequest.to_id == me, FriendRequest.status == "pending").scalar() or 0)
    return {"messages": int(msg), "friend_requests": int(req),
            "total": int(msg) + int(req)}


def add_like(db: Session, model, **keys) -> bool:
    """点赞幂等：先插，撞唯一索引说明已赞过，返回 False。"""
    db.add(model(**keys))
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False
