"""社区路由：帖子 / 评论 / 好友 / 私聊 / 媒体

只服务移动端（/m/community 系列页面），桌面端不接入口。
分页约定：
- 信息流用游标（cursor = 上一页最后一条的 id），避免翻页时新帖挤掉旧帖；
- 评论用页码（单个帖子的评论量小，页码足够且实现简单）；
- 聊天用 before_id 向上翻历史，首屏取最新一屏。
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from fastapi import (APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.community import (Comment, CommentLike, Conversation, FriendRequest,
                                  Message, Post, PostLike)
from app.models.territory import UserFriend
from app.models.user import User
from app.services import community as svc

router = APIRouter(prefix="/community", tags=["社区"])


# ================================================================ 请求体
class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=500)
    parent_id: int | None = None
    reply_to_user_id: int | None = None


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=1000)


class ProfileIn(BaseModel):
    nickname: str | None = Field(default=None, max_length=20)
    bio: str | None = Field(default=None, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=200)


class RequestIn(BaseModel):
    message: str = Field(default="", max_length=120)


# ================================================================ 媒体
_SAFE_NAME = re.compile(r"^[0-9a-f]{32}\.(jpg|png|webp|mp4|mov|webm|m4v)$")
_CHUNK = 1024 * 256


@router.get("/media/{name}")
def stream_media(name: str, request: Request):
    """帖子图片/视频直出，带 Range 支持。

    不经 /uploads 静态目录，是因为 Starlette 的 StaticFiles 不支持 Range，
    iOS Safari 播视频拿不到 206 会直接白屏；这里手写 206 只多 30 行。
    """
    if not _SAFE_NAME.match(name):
        raise HTTPException(status_code=404, detail="文件不存在")
    path: Path = svc.MEDIA_DIR / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="文件不存在")

    size = path.stat().st_size
    ext = path.suffix.lower()
    content_type = {
        ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
        ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
        ".webm": "video/webm",
    }.get(ext, "application/octet-stream")
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "public, max-age=86400"}

    rng = request.headers.get("range")
    if not rng:
        headers["Content-Length"] = str(size)

        def _whole():
            with path.open("rb") as fh:
                while True:
                    chunk = fh.read(_CHUNK)
                    if not chunk:
                        break
                    yield chunk

        return StreamingResponse(_whole(), media_type=content_type, headers=headers)

    m = re.match(r"bytes=(\d*)-(\d*)", rng)
    if not m:
        raise HTTPException(status_code=416, detail="Range 不合法")
    start = int(m.group(1)) if m.group(1) else 0
    end = int(m.group(2)) if m.group(2) else size - 1
    end = min(end, size - 1)
    if start > end or start >= size:
        raise HTTPException(status_code=416, detail="Range 超出文件大小",
                            headers={"Content-Range": f"bytes */{size}"})
    length = end - start + 1

    def _iter():
        with path.open("rb") as fh:
            fh.seek(start)
            left = length
            while left > 0:
                chunk = fh.read(min(_CHUNK, left))
                if not chunk:
                    break
                left -= len(chunk)
                yield chunk

    headers.update({
        "Content-Range": f"bytes {start}-{end}/{size}",
        "Content-Length": str(length),
    })
    return StreamingResponse(_iter(), status_code=206, media_type=content_type, headers=headers)


# ================================================================ 信息流
def _visible_clause(me: int, fids: set[int]):
    """public 全员可见；friends 只有作者本人和好友可见。"""
    return or_(
        Post.visibility == "public",
        Post.user_id == me,
        Post.user_id.in_(fids or {-1}),
    )


def _post_page(db: Session, me: int, items: list[Post]) -> list[dict]:
    ids = [p.id for p in items]
    authors = svc.authors_map(db, {p.user_id for p in items})
    liked = svc.liked_post_ids(db, me, ids)
    return [svc.post_dict(p, authors.get(p.user_id), me, p.id in liked) for p in items]


@router.get("/posts")
def list_posts(
    tab: str = Query(default="latest", pattern="^(latest|friends)$"),
    cursor: int | None = Query(default=None, description="上一页最后一条的 id"),
    limit: int = Query(default=10, ge=1, le=30),
    author_uid: int | None = Query(default=None, description="只看某个人的帖子"),
    keyword: str | None = Query(default=None, alias="q", max_length=50, description="按正文关键词搜帖子"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    fids = svc.friend_ids(db, user.id)
    q = db.query(Post).filter(Post.deleted_at.is_(None))

    if author_uid is not None:
        author = db.query(User).filter(User.uid == author_uid).first()
        if not author:
            raise HTTPException(status_code=404, detail="用户不存在")
        q = q.filter(Post.user_id == author.id)
        if author.id != user.id and not svc.are_friends(db, user.id, author.id):
            q = q.filter(Post.visibility == "public")
    else:
        q = q.filter(_visible_clause(user.id, fids))
        if tab == "friends":
            q = q.filter(Post.user_id.in_(fids | {user.id}))

    key = (keyword or "").strip()
    if key:
        q = q.filter(Post.body.isnot(None), Post.body.contains(key, autoescape=True))
    if cursor:
        q = q.filter(Post.id < cursor)
    rows = q.order_by(Post.id.desc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    rows = rows[:limit]

    return {
        "items": _post_page(db, user.id, rows),
        "next_cursor": rows[-1].id if (rows and has_more) else None,
        "has_more": has_more,
    }


def _get_post(db: Session, post_id: int, me: int) -> Post:
    p = db.query(Post).filter(Post.id == post_id, Post.deleted_at.is_(None)).first()
    if not p:
        raise HTTPException(status_code=404, detail="帖子不存在或已删除")
    if p.visibility == "friends" and p.user_id != me and not svc.are_friends(db, me, p.user_id):
        raise HTTPException(status_code=403, detail="这条动态仅作者好友可见")
    return p


@router.get("/posts/{post_id}")
def post_detail(post_id: int, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    p = _get_post(db, post_id, user.id)
    author = db.get(User, p.user_id)
    liked = p.id in svc.liked_post_ids(db, user.id, [p.id])
    return svc.post_dict(p, author, user.id, liked)


@router.delete("/posts/{post_id}")
def delete_post(post_id: int, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    p = _get_post(db, post_id, user.id)
    if p.user_id != user.id:
        raise HTTPException(status_code=403, detail="只能删除自己的帖子")
    p.deleted_at = datetime.now()
    db.commit()
    return {"ok": True}


@router.post("/posts")
async def create_post(
    body: str = Form(default=""),
    visibility: str = Form(default="public"),
    images: list[UploadFile] = File(default=[]),
    video: UploadFile | None = File(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """发帖：文字 / 图文 / 纯图 / 视频 / 视频+文字

    一条帖子内部不混排图片和视频——视频帖只带 1 段视频，图片帖最多 9 张，
    前端渲染和播放器管理都简单一半。
    """
    text = (body or "").strip()
    if len(text) > 2000:
        raise HTTPException(status_code=400, detail="正文不能超过 2000 字")
    if visibility not in ("public", "friends"):
        raise HTTPException(status_code=400, detail="可见范围不合法")

    real_images = [f for f in images if f is not None and (f.filename or "").strip()]
    has_video = video is not None and (video.filename or "").strip()

    if real_images and has_video:
        raise HTTPException(status_code=400, detail="视频帖不能同时发图片")
    if len(real_images) > svc.MAX_IMAGES:
        raise HTTPException(status_code=400, detail=f"最多发 {svc.MAX_IMAGES} 张图片")
    if not real_images and not has_video and not text:
        raise HTTPException(status_code=400, detail="说点什么，或者配张图/发段视频")

    media: list[dict] = []
    for f in real_images:
        if (f.content_type or "") not in svc.IMAGE_TYPES:
            raise HTTPException(status_code=400, detail="图片仅支持 jpg/png/webp")
        data = await svc.read_limited(f, svc.MAX_IMAGE_BYTES, "单张图片")
        media.append(svc.save_image(data, f.content_type or "image/jpeg"))
    if has_video:
        media.append(await svc.save_video(video))  # type: ignore[arg-type]

    media_type = "video" if has_video else ("image" if media else "none")
    post = Post(user_id=user.id, body=text, media_type=media_type, media=media,
                visibility=visibility, like_count=0, comment_count=0,
                created_at=datetime.now())
    db.add(post)
    db.commit()
    db.refresh(post)
    return svc.post_dict(post, user, user.id, False)


# ================================================================ 点赞
@router.post("/posts/{post_id}/like")
def toggle_post_like(post_id: int, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    p = _get_post(db, post_id, user.id)
    existed = (db.query(PostLike)
               .filter(PostLike.post_id == p.id, PostLike.user_id == user.id).first())
    if existed:
        db.delete(existed)
        db.commit()
        liked = False
    else:
        liked = svc.add_like(db, PostLike, post_id=p.id, user_id=user.id,
                             created_at=datetime.now())
    p.like_count = int(db.query(func.count(PostLike.id))
                       .filter(PostLike.post_id == p.id).scalar() or 0)
    db.commit()
    return {"liked": liked, "like_count": p.like_count}


# ================================================================ 评论
def _comment_items(db: Session, me: int, rows: list[Comment],
                   with_replies: int = 0) -> list[dict]:
    """批量组装评论：作者、点赞态、回复预览一次查完，避免逐条 N+1。"""
    if not rows:
        return []
    cids = [c.id for c in rows]
    authors = svc.authors_map(db, {c.user_id for c in rows} | {c.reply_to_user_id for c in rows})
    liked = svc.liked_comment_ids(db, me, cids)

    counts = (db.query(Comment.parent_id, func.count(Comment.id))
              .filter(Comment.parent_id.in_(cids), Comment.deleted_at.is_(None))
              .group_by(Comment.parent_id).all())
    reply_counts: dict[int, int] = {int(pid): int(n) for pid, n in counts}

    replies_map: dict[int, list[Comment]] = {}
    reply_authors: dict[int, User] = {}
    reply_liked: set[int] = set()
    if with_replies > 0:
        # 每条一级评论带最前 N 条回复做预览；更多走 /comments/{id}/replies
        for cid in cids:
            replies_map[cid] = (db.query(Comment)
                                .filter(Comment.parent_id == cid,
                                        Comment.deleted_at.is_(None))
                                .order_by(Comment.id.asc()).limit(with_replies).all())
        flat = [r for lst in replies_map.values() for r in lst]
        reply_authors = svc.authors_map(db, {r.user_id for r in flat})
        reply_liked = svc.liked_comment_ids(db, me, [r.id for r in flat])

    out = []
    for c in rows:
        preview = []
        for r in replies_map.get(c.id, []):
            preview.append({
                "id": r.id,
                "body": r.body,
                "like_count": r.like_count or 0,
                "liked": r.id in reply_liked,
                "is_mine": r.user_id == me,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "author": svc.user_brief(reply_authors.get(r.user_id)),
                "reply_to": svc.user_brief(authors.get(r.reply_to_user_id))
                            if r.reply_to_user_id else None,
            })
        out.append(svc.comment_dict(
            c, authors.get(c.user_id), me, c.id in liked,
            reply_to=authors.get(c.reply_to_user_id),
            replies=preview, reply_count=reply_counts.get(c.id, 0),
        ))
    return out


@router.get("/posts/{post_id}/comments")
def list_comments(
    post_id: int,
    mode: str = Query(default="preview", pattern="^(preview|latest|hot)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """评论列表

    - preview（折叠态）：只给「赞数 ≥ 3」的高赞，最多 3 条；高赞不够 3 条
      就用最新的补齐——新帖没人点赞时也不会看到空评论区。
    - latest / hot：展开后切换「最新」/「点赞」两种全量排序。
    """
    _get_post(db, post_id, user.id)
    base = db.query(Comment).filter(Comment.post_id == post_id, Comment.deleted_at.is_(None))
    top_total = int(base.filter(Comment.parent_id.is_(None)).count())
    total_all = int(base.count())

    if mode == "preview":
        hot = (base.filter(Comment.parent_id.is_(None),
                           Comment.like_count >= svc.COMMENT_LIKE_HOT)
               .order_by(Comment.like_count.desc(), Comment.id.desc())
               .limit(svc.COMMENT_PREVIEW_LIMIT).all())
        picked = {c.id for c in hot}
        if len(hot) < svc.COMMENT_PREVIEW_LIMIT:
            fill = (base.filter(Comment.parent_id.is_(None), ~Comment.id.in_(picked or {-1}))
                    .order_by(Comment.id.desc())
                    .limit(svc.COMMENT_PREVIEW_LIMIT - len(hot)).all())
            hot = hot + fill
        return {
            "mode": mode,
            "items": _comment_items(db, user.id, hot, with_replies=2),
            "total": top_total,
            "total_all": total_all,
            "page": 1,
            "has_more": top_total > len(hot),
        }

    order = ((Comment.like_count.desc(), Comment.id.desc()) if mode == "hot"
             else (Comment.id.desc(),))
    rows = (base.filter(Comment.parent_id.is_(None))
            .order_by(*order)
            .offset((page - 1) * page_size).limit(page_size).all())
    return {
        "mode": mode,
        "items": _comment_items(db, user.id, rows, with_replies=2),
        "total": top_total,
        "total_all": total_all,
        "page": page,
        "has_more": page * page_size < top_total,
    }


@router.post("/posts/{post_id}/comments")
def create_comment(post_id: int, data: CommentIn, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    p = _get_post(db, post_id, user.id)
    parent = None
    if data.parent_id:
        parent = db.query(Comment).filter(Comment.id == data.parent_id,
                                          Comment.post_id == p.id,
                                          Comment.deleted_at.is_(None)).first()
        if not parent:
            raise HTTPException(status_code=404, detail="要回复的评论不存在")
        # 只有两层：回复一条回复时，挂到它所属的一级评论下
        if parent.parent_id:
            parent = db.get(Comment, parent.parent_id) or parent

    reply_to = data.reply_to_user_id
    if parent is not None and not reply_to:
        reply_to = parent.user_id
    if reply_to:
        target = db.get(User, reply_to)
        if not target:
            reply_to = None

    c = Comment(post_id=p.id, user_id=user.id, body=data.body.strip(),
                parent_id=parent.id if parent else None,
                reply_to_user_id=reply_to if parent else None,
                like_count=0, created_at=datetime.now())
    db.add(c)
    # 帖子上的「N 条评论」只算一级评论，回复算在所属评论下面，和详情页标题口径一致
    if parent is None:
        p.comment_count = int((p.comment_count or 0)) + 1
    db.commit()
    db.refresh(c)
    return svc.comment_dict(c, user, user.id, False,
                            reply_to=db.get(User, reply_to) if reply_to else None)


@router.delete("/comments/{comment_id}")
def delete_comment(comment_id: int, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    c = db.query(Comment).filter(Comment.id == comment_id,
                                 Comment.deleted_at.is_(None)).first()
    if not c:
        raise HTTPException(status_code=404, detail="评论不存在")
    post = db.get(Post, c.post_id)
    if c.user_id != user.id and (post is None or post.user_id != user.id):
        raise HTTPException(status_code=403, detail="只能删除自己的评论")
    c.deleted_at = datetime.now()
    if post and c.parent_id is None:
        post.comment_count = max(0, int(post.comment_count or 0) - 1)
    db.commit()
    return {"ok": True}


@router.post("/comments/{comment_id}/like")
def toggle_comment_like(comment_id: int, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    c = db.query(Comment).filter(Comment.id == comment_id,
                                 Comment.deleted_at.is_(None)).first()
    if not c:
        raise HTTPException(status_code=404, detail="评论不存在")
    existed = (db.query(CommentLike)
               .filter(CommentLike.comment_id == c.id, CommentLike.user_id == user.id).first())
    if existed:
        db.delete(existed)
        db.commit()
        liked = False
    else:
        liked = svc.add_like(db, CommentLike, comment_id=c.id, user_id=user.id,
                             created_at=datetime.now())
    c.like_count = int(db.query(func.count(CommentLike.id))
                       .filter(CommentLike.comment_id == c.id).scalar() or 0)
    db.commit()
    return {"liked": liked, "like_count": c.like_count}


@router.get("/comments/{comment_id}/replies")
def list_replies(comment_id: int, page: int = Query(default=1, ge=1),
                 page_size: int = Query(default=20, ge=1, le=50),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    root = db.query(Comment).filter(Comment.id == comment_id).first()
    if not root:
        raise HTTPException(status_code=404, detail="评论不存在")
    root_id = root.parent_id or root.id
    base = db.query(Comment).filter(Comment.parent_id == root_id,
                                    Comment.deleted_at.is_(None))
    total = int(base.count())
    rows = (base.order_by(Comment.id.asc())
            .offset((page - 1) * page_size).limit(page_size).all())
    authors = svc.authors_map(db, {c.user_id for c in rows} | {c.reply_to_user_id for c in rows})
    liked = svc.liked_comment_ids(db, user.id, [c.id for c in rows])
    return {
        "total": total,
        "has_more": page * page_size < total,
        "items": [{
            "id": c.id,
            "body": c.body,
            "like_count": c.like_count or 0,
            "liked": c.id in liked,
            "is_mine": c.user_id == user.id,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "author": svc.user_brief(authors.get(c.user_id)),
            "reply_to": svc.user_brief(authors.get(c.reply_to_user_id))
                        if c.reply_to_user_id else None,
        } for c in rows],
    }


# ================================================================ 用户
@router.get("/users/search")
def search_users(q: str = Query(default="", max_length=50),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """按昵称 / 用户名 / 号码找人。号码精确匹配优先。"""
    key = (q or "").strip()
    if not key:
        return {"items": []}
    conds = [User.nickname.like(f"%{key}%"), User.username.like(f"%{key}%")]
    rows: list[User] = []
    if key.isdigit():
        exact = db.query(User).filter(User.uid == int(key)).first()
        if exact:
            rows.append(exact)
    more = (db.query(User).filter(or_(*conds), User.id != user.id)
            .order_by(User.id.desc()).limit(20).all())
    seen = {u.id for u in rows}
    rows.extend([u for u in more if u.id not in seen])
    fids = svc.friend_ids(db, user.id)
    return {"items": [{
        **svc.user_brief(u),
        "bio": u.bio,
        "is_friend": u.id in fids,
        "relation": svc.relation_of(db, user.id, u.id),
    } for u in rows]}


@router.get("/users/{uid}")
def user_profile(uid: int, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    target = db.query(User).filter(User.uid == uid).first()
    if not target:
        raise HTTPException(status_code=404, detail="用户不存在")
    # 陌生人主页只统计公开动态：仅好友可见的帖子不该被算进「动态 / 获赞」数字里
    visible = [Post.user_id == target.id, Post.deleted_at.is_(None)]
    if target.id != user.id and not svc.are_friends(db, user.id, target.id):
        visible.append(Post.visibility == "public")
    post_count = db.query(func.count(Post.id)).filter(*visible).scalar() or 0
    received_likes = int(db.query(func.sum(Post.like_count)).filter(*visible).scalar() or 0)
    friends = len(svc.friend_ids(db, target.id))
    return {
        **svc.user_brief(target),
        "bio": target.bio,
        "relation": svc.relation_of(db, user.id, target.id),
        "post_count": int(post_count),
        "like_count": received_likes,
        "friend_count": friends,
        "is_me": target.id == user.id,
    }


@router.post("/me/avatar")
async def upload_avatar(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """更换头像：jpg/png/webp，居中裁成 256px 正方形后保存并回写用户资料。"""
    if (file.content_type or "").lower() not in svc.IMAGE_TYPES:
        raise HTTPException(status_code=400, detail="头像仅支持 jpg / png / webp 图片")
    data = await svc.read_limited(file, svc.MAX_IMAGE_BYTES, "头像")
    user.avatar_url = svc.save_avatar(data, file.content_type or "image/jpeg")
    svc.ensure_uid(db, user)
    db.commit()
    db.refresh(user)
    return svc.user_brief(user)


@router.patch("/me")
def update_me(data: ProfileIn, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    if data.nickname is not None and data.nickname.strip():
        user.nickname = data.nickname.strip()
    if data.bio is not None:
        user.bio = data.bio.strip()
    if data.avatar_url is not None:
        user.avatar_url = data.avatar_url.strip() or None
    svc.ensure_uid(db, user)
    db.commit()
    db.refresh(user)
    return svc.user_brief(user)


# ================================================================ 好友
@router.post("/friends/requests/{uid}")
def send_friend_request(uid: int, data: RequestIn | None = None,
                        user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    target = db.query(User).filter(User.uid == uid).first()
    if not target:
        raise HTTPException(status_code=404, detail="用户不存在")
    if target.id == user.id:
        raise HTTPException(status_code=400, detail="不能加自己")
    if svc.are_friends(db, user.id, target.id):
        return {"ok": True, "status": "friend"}

    # 对方已经在申请你 → 直接互加，省一次来回
    incoming = (db.query(FriendRequest)
                .filter(FriendRequest.from_id == target.id,
                        FriendRequest.to_id == user.id,
                        FriendRequest.status == "pending").first())
    if incoming:
        incoming.status = "accepted"
        incoming.handled_at = datetime.now()
        svc.link_friends(db, user.id, target.id)
        db.commit()
        return {"ok": True, "status": "friend"}

    pending = (db.query(FriendRequest)
               .filter(FriendRequest.from_id == user.id,
                       FriendRequest.to_id == target.id,
                       FriendRequest.status == "pending").first())
    if pending:
        return {"ok": True, "status": "pending"}
    req = FriendRequest(from_id=user.id, to_id=target.id,
                        message=(data.message if data else "") or "",
                        status="pending", created_at=datetime.now())
    db.add(req)
    db.commit()
    return {"ok": True, "status": "pending"}


@router.get("/friends/requests")
def list_friend_requests(user: User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    rows = (db.query(FriendRequest)
            .filter(FriendRequest.to_id == user.id, FriendRequest.status == "pending")
            .order_by(FriendRequest.id.desc()).all())
    users = svc.authors_map(db, {r.from_id for r in rows})
    return {"items": [{
        "id": r.id,
        "message": r.message,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "user": svc.user_brief(users.get(r.from_id)),
    } for r in rows]}


def _handle_request(req_id: int, me: int, accept: bool, db: Session) -> dict:
    req = db.get(FriendRequest, req_id)
    if not req or req.to_id != me:
        raise HTTPException(status_code=404, detail="申请不存在")
    if req.status != "pending":
        return {"ok": True, "status": req.status}
    req.status = "accepted" if accept else "rejected"
    req.handled_at = datetime.now()
    if accept:
        svc.link_friends(db, req.from_id, req.to_id)
    db.commit()
    return {"ok": True, "status": req.status}


@router.post("/friends/requests/{req_id}/accept")
def accept_request(req_id: int, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    return _handle_request(req_id, user.id, True, db)


@router.post("/friends/requests/{req_id}/reject")
def reject_request(req_id: int, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    return _handle_request(req_id, user.id, False, db)


@router.get("/friends")
def list_friends(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """好友列表：带未读数与最近一条消息，直接当「消息」首页用。"""
    ids = svc.friend_ids(db, user.id)
    if not ids:
        return {"items": []}
    users = {u.id: u for u in db.query(User).filter(User.id.in_(ids)).all()}
    convs = {c.user_high if c.user_low == user.id else c.user_low: c
             for c in db.query(Conversation)
             .filter(or_(Conversation.user_low == user.id,
                         Conversation.user_high == user.id)).all()}
    unread_map: dict[int, int] = {}
    if convs:
        rows = (db.query(Message.conversation_id, func.count(Message.id))
                .filter(Message.conversation_id.in_([c.id for c in convs.values()]),
                        Message.sender_id != user.id, Message.read_at.is_(None))
                .group_by(Message.conversation_id).all())
        unread_map = {int(cid): int(n) for cid, n in rows}
    items = []
    for fid, u in users.items():
        conv = convs.get(fid)
        items.append({
            **svc.user_brief(u),
            "bio": u.bio,
            "conversation_id": conv.id if conv else None,
            "last_message": conv.last_message if conv else "",
            "last_message_at": conv.last_message_at.isoformat()
                               if conv and conv.last_message_at else None,
            "unread": unread_map.get(conv.id, 0) if conv else 0,
        })
    items.sort(key=lambda x: (x["last_message_at"] or ""), reverse=True)
    return {"items": items}


@router.delete("/friends/{uid}")
def unfriend(uid: int, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    target = db.query(User).filter(User.uid == uid).first()
    if not target:
        raise HTTPException(status_code=404, detail="用户不存在")
    db.query(UserFriend).filter(
        or_(and_(UserFriend.user_id == user.id, UserFriend.friend_id == target.id),
            and_(UserFriend.user_id == target.id, UserFriend.friend_id == user.id))
    ).delete(synchronize_session=False)
    db.commit()
    return {"ok": True}


# ================================================================ 私聊
def _conversation(db: Session, cid: int, me: int) -> Conversation:
    c = db.get(Conversation, cid)
    if not c or me not in (c.user_low, c.user_high):
        raise HTTPException(status_code=404, detail="会话不存在")
    return c


def _conv_peer(c: Conversation, me: int) -> int:
    return c.user_high if c.user_low == me else c.user_low


@router.post("/conversations/with/{uid}")
def open_conversation(uid: int, user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    target = db.query(User).filter(User.uid == uid).first()
    if not target:
        raise HTTPException(status_code=404, detail="用户不存在")
    if target.id == user.id:
        raise HTTPException(status_code=400, detail="不能和自己聊天")
    if not svc.are_friends(db, user.id, target.id):
        raise HTTPException(status_code=403, detail="先加好友才能发消息")
    low, high = sorted((user.id, target.id))
    conv = (db.query(Conversation)
            .filter(Conversation.user_low == low, Conversation.user_high == high).first())
    if not conv:
        conv = Conversation(user_low=low, user_high=high, last_message="",
                            created_at=datetime.now())
        db.add(conv)
        db.commit()
        db.refresh(conv)
    return {"conversation_id": conv.id, "peer": svc.user_brief(target)}


@router.get("/conversations")
def list_conversations(user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    convs = (db.query(Conversation)
             .filter(or_(Conversation.user_low == user.id,
                         Conversation.user_high == user.id))
             .order_by(Conversation.last_message_at.desc().nullslast(),
                       Conversation.id.desc()).all())
    peers = svc.authors_map(db, {_conv_peer(c, user.id) for c in convs})
    unread_map: dict[int, int] = {}
    if convs:
        rows = (db.query(Message.conversation_id, func.count(Message.id))
                .filter(Message.conversation_id.in_([c.id for c in convs]),
                        Message.sender_id != user.id, Message.read_at.is_(None))
                .group_by(Message.conversation_id).all())
        unread_map = {int(cid): int(n) for cid, n in rows}
    return {"items": [{
        "id": c.id,
        "peer": svc.user_brief(peers.get(_conv_peer(c, user.id))),
        "last_message": c.last_message,
        "last_message_at": c.last_message_at.isoformat() if c.last_message_at else None,
        "unread": unread_map.get(c.id, 0),
    } for c in convs]}


@router.get("/conversations/{cid}/messages")
def list_messages(cid: int, before_id: int | None = Query(default=None),
                  limit: int = Query(default=30, ge=1, le=100),
                  user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    c = _conversation(db, cid, user.id)
    q = db.query(Message).filter(Message.conversation_id == c.id)
    if before_id:
        q = q.filter(Message.id < before_id)
    rows = q.order_by(Message.id.desc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    rows = list(reversed(rows[:limit]))
    return {
        "items": [{
            "id": m.id,
            "body": m.body,
            "is_mine": m.sender_id == user.id,
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "read_at": m.read_at.isoformat() if m.read_at else None,
        } for m in rows],
        "has_more": has_more,
        "peer": svc.user_brief(db.get(User, _conv_peer(c, user.id))),
    }


@router.post("/conversations/{cid}/messages")
def send_message(cid: int, data: MessageIn, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    c = _conversation(db, cid, user.id)
    peer_id = _conv_peer(c, user.id)
    if not svc.are_friends(db, user.id, peer_id):
        raise HTTPException(status_code=403, detail="已不是好友，无法发送")
    m = Message(conversation_id=c.id, sender_id=user.id, body=data.body.strip(),
                created_at=datetime.now())
    db.add(m)
    c.last_message = data.body.strip()[:200]
    c.last_message_at = m.created_at
    db.commit()
    db.refresh(m)
    return {
        "id": m.id, "body": m.body, "is_mine": True,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


@router.post("/conversations/{cid}/read")
def mark_read(cid: int, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    c = _conversation(db, cid, user.id)
    n = (db.query(Message)
         .filter(Message.conversation_id == c.id,
                 Message.sender_id != user.id,
                 Message.read_at.is_(None))
         .update({"read_at": datetime.now()}, synchronize_session=False))
    db.commit()
    return {"ok": True, "read": int(n or 0)}


@router.get("/unread")
def unread(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.unread_counts(db, user.id)
