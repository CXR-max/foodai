"""社区：帖子 / 点赞 / 两级评论 / 好友申请 / 会话消息

设计取舍（对应 docs/社区-移动端方案.md）：
- 帖子媒体统一放 JSON 数组，一条帖子内部不混排「多图 + 视频」：
  纯图最多 9 张，视频帖 1 段（可与文字共存），前端渲染少一半分支。
- 评论只做两层（评论 + 回复），不做无限层级；回复上挂 reply_to_user_id
  只在 UI 里显示「回复 @某人」，不参与树形结构，避免 N+1 递归查询。
- 点赞靠唯一索引兜底：并发重复点赞插入失败即视为已赞，不需要先查后插。
- 好友是申请制，同意后往 user_friends 双向写两条，领地跑的「好友」筛选直接复用。
- 会话表存 user_low/user_high（小 id 在前），唯一索引保证一对好友只有一个会话。
"""
from datetime import datetime

from sqlalchemy import (JSON, Column, DateTime, ForeignKey, Integer, String, Text,
                        UniqueConstraint, Index)

from app.db.session import Base


class Post(Base):
    """社区帖子：文字 / 图文 / 纯图 / 视频 / 视频+文字"""
    __tablename__ = "posts"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    body = Column(Text, nullable=False, default="")
    # 媒体类型：none=纯文字 image=图文/纯图 video=视频（可带文字）
    media_type = Column(String(10), nullable=False, default="none")
    # [{"type":"image","url":"/uploads/community/x.jpg","w":1080,"h":1440},
    #  {"type":"video","url":"/api/community/media/x.mp4","w":720,"h":1280,"duration":12.5}]
    media = Column(JSON, nullable=True)
    # public=所有人可见 friends=仅好友可见
    visibility = Column(String(10), nullable=False, default="public")
    like_count = Column(Integer, nullable=False, default=0)
    comment_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=True, default=datetime.now, index=True)
    deleted_at = Column(DateTime, nullable=True)


class PostLike(Base):
    """帖子点赞（唯一索引保证幂等）"""
    __tablename__ = "post_likes"
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_post_like"),)

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=True, default=datetime.now)


class Comment(Base):
    """评论：parent_id 为空是一级评论，有值是回复（只有两层）"""
    __tablename__ = "comments"

    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    parent_id = Column(Integer, ForeignKey("comments.id"), nullable=True, index=True)
    # 回复的「那一楼」作者：仅在 UI 显示「回复 @某人」，层级仍然是两层
    reply_to_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    body = Column(Text, nullable=False, default="")
    like_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=True, default=datetime.now, index=True)
    deleted_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_comments_post_parent_created", "post_id", "parent_id", "created_at"),
    )


class CommentLike(Base):
    """评论点赞（唯一索引保证幂等）"""
    __tablename__ = "comment_likes"
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_comment_like"),)

    id = Column(Integer, primary_key=True)
    comment_id = Column(Integer, ForeignKey("comments.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime, nullable=True, default=datetime.now)


class FriendRequest(Base):
    """好友申请：pending / accepted / rejected / canceled"""
    __tablename__ = "friend_requests"
    __table_args__ = (
        # 同一对用户同一时刻只允许一条 pending，靠业务层「先查再插」维护
        Index("ix_friend_requests_status_to", "to_id", "status"),
    )

    id = Column(Integer, primary_key=True)
    from_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    to_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    message = Column(String(120), nullable=False, default="")
    status = Column(String(10), nullable=False, default="pending", index=True)
    created_at = Column(DateTime, nullable=True, default=datetime.now, index=True)
    handled_at = Column(DateTime, nullable=True)


class Conversation(Base):
    """一对一会话：user_low（小 id）/ user_high（大 id）唯一"""
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("user_low", "user_high", name="uq_conversation_pair"),)

    id = Column(Integer, primary_key=True)
    user_low = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    user_high = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    last_message = Column(String(200), nullable=False, default="")
    last_message_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, nullable=True, default=datetime.now)


class Message(Base):
    """聊天消息（轮询拉取，暂不上 WebSocket）"""
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False, index=True)
    sender_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    body = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=True, default=datetime.now, index=True)
    read_at = Column(DateTime, nullable=True)
