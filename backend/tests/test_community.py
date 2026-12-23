"""社区主链路：发帖（文字/图片/视频）→ 点赞 → 评论折叠与排序 → 好友申请 → 私聊

用独立 in-memory SQLite，不碰 backend/foodai.db，也不触发 lifespan 种子。
"""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  确保所有表注册到 Base.metadata
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture(scope="module")
def client():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _register(client, name: str) -> dict:
    """注册并返回 {headers, uid, id}"""
    resp = client.post("/api/auth/register", json={
        "username": name, "password": "comm123456", "nickname": name,
    })
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return {
        "headers": {"Authorization": f"Bearer {data['token']}"},
        "uid": data["user"]["uid"],
        "id": data["user"]["id"],
    }


@pytest.fixture(scope="module")
def users(client):
    # 4 个账号：作者 / 好友 / 路人 / 点赞用；注册有 IP 限流（5 次/5 分钟），控制在 4 个
    return {name: _register(client, name)
            for name in ("alice", "bob", "carol", "dave")}


def _png(size=(120, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (180, 220, 120)).save(buf, format="PNG")
    return buf.getvalue()


def _create_post(client, headers, body="", images=0, video=False, visibility="public"):
    files = []
    data = {"body": body, "visibility": visibility}
    for _ in range(images):
        files.append(("images", ("a.png", _png(), "image/png")))
    if video:
        files.append(("video", ("v.mp4", b"\x00\x00\x00\x18ftypmp42" + b"0" * 2048, "video/mp4")))
    resp = client.post("/api/community/posts", data=data, files=files, headers=headers)
    return resp


# ---------------------------------------------------------------- 发帖
def test_register_allocates_six_digit_uid(client, users):
    uid = users["alice"]["uid"]
    assert isinstance(uid, int) and 100000 <= uid <= 999999


def test_create_text_post(client, users):
    resp = _create_post(client, users["alice"]["headers"], body="今天早餐吃得不错")
    assert resp.status_code == 200, resp.text
    p = resp.json()
    assert p["media_type"] == "none"
    assert p["body"] == "今天早餐吃得不错"
    assert p["author"]["uid"] == users["alice"]["uid"]
    assert p["like_count"] == 0 and p["comment_count"] == 0


def test_create_image_post_and_media_served(client, users):
    resp = _create_post(client, users["alice"]["headers"], body="三张图", images=3)
    assert resp.status_code == 200, resp.text
    p = resp.json()
    assert p["media_type"] == "image"
    assert len(p["media"]) == 3
    url = p["media"][0]["url"]
    assert url.startswith("/api/community/media/")
    r = client.get(url)
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/jpeg"


def test_create_video_post_with_text(client, users):
    resp = _create_post(client, users["alice"]["headers"], body="练完腿的一分钟", video=True)
    assert resp.status_code == 200, resp.text
    p = resp.json()
    assert p["media_type"] == "video"
    assert p["body"] == "练完腿的一分钟"
    assert len(p["media"]) == 1
    vurl = p["media"][0]["url"]

    r = client.get(vurl)
    assert r.status_code == 200
    assert r.headers["content-type"] == "video/mp4"

    # Range 请求要拿到 206，否则 iOS Safari 播不了
    r2 = client.get(vurl, headers={"Range": "bytes=0-99"})
    assert r2.status_code == 206
    assert r2.headers["content-range"].startswith("bytes 0-99/")
    assert len(r2.content) == 100


def test_mixed_media_rejected(client, users):
    resp = _create_post(client, users["alice"]["headers"], body="都发", images=1, video=True)
    assert resp.status_code == 400


def test_empty_post_rejected(client, users):
    resp = _create_post(client, users["alice"]["headers"])
    assert resp.status_code == 400


# ---------------------------------------------------------------- 信息流与点赞
def test_feed_and_like_toggle(client, users):
    a = users["alice"]["headers"]
    b = users["bob"]["headers"]

    post = _create_post(client, a, body="等一个赞").json()
    feed = client.get("/api/community/posts", headers=b).json()
    ids = [i["id"] for i in feed["items"]]
    assert post["id"] in ids
    assert feed["items"][0]["liked"] is False

    r1 = client.post(f"/api/community/posts/{post['id']}/like", headers=b).json()
    assert r1 == {"liked": True, "like_count": 1}
    r2 = client.post(f"/api/community/posts/{post['id']}/like", headers=b).json()
    assert r2 == {"liked": False, "like_count": 0}

    client.post(f"/api/community/posts/{post['id']}/like", headers=b)
    detail = client.get(f"/api/community/posts/{post['id']}", headers=b).json()
    assert detail["liked"] is True and detail["like_count"] == 1


def test_feed_cursor_pagination(client, users):
    a = users["alice"]["headers"]
    for i in range(3):
        _create_post(client, a, body=f"分页 {i}")
    first = client.get("/api/community/posts", params={"limit": 2}, headers=a).json()
    assert len(first["items"]) == 2 and first["next_cursor"]
    second = client.get("/api/community/posts",
                        params={"limit": 2, "cursor": first["next_cursor"]},
                        headers=a).json()
    assert second["items"]
    assert second["items"][0]["id"] < first["items"][-1]["id"]


def test_friends_only_post_hidden_from_stranger(client, users):
    a, c = users["alice"]["headers"], users["carol"]["headers"]
    p = _create_post(client, a, body="只给好友看", visibility="friends").json()
    assert client.get(f"/api/community/posts/{p['id']}", headers=c).status_code == 403
    assert client.get(f"/api/community/posts/{p['id']}", headers=a).status_code == 200
    feed = client.get("/api/community/posts", headers=c).json()
    assert p["id"] not in [i["id"] for i in feed["items"]]


# ---------------------------------------------------------------- 评论
def test_comment_fold_preview_and_sort(client, users):
    a = users["alice"]["headers"]
    post = _create_post(client, a, body="评论区见").json()
    pid = post["id"]

    # 5 条一级评论，最早的 3 条被不同人点赞凑到 3 赞
    made = []
    for i in range(5):
        r = client.post(f"/api/community/posts/{pid}/comments",
                        json={"body": f"第 {i} 条"}, headers=users["bob"]["headers"])
        assert r.status_code == 200, r.text
        made.append(r.json()["id"])

    for cid in made[:3]:
        for who in ("bob", "carol", "dave"):
            client.post(f"/api/community/comments/{cid}/like", headers=users[who]["headers"])

    preview = client.get(f"/api/community/posts/{pid}/comments",
                         params={"mode": "preview"}, headers=a).json()
    assert preview["total"] == 5
    assert len(preview["items"]) == 3
    assert all(i["like_count"] == 3 for i in preview["items"])
    assert preview["has_more"] is True

    hot = client.get(f"/api/community/posts/{pid}/comments",
                     params={"mode": "hot"}, headers=a).json()
    assert [i["like_count"] for i in hot["items"]] == [3, 3, 3, 0, 0]

    latest = client.get(f"/api/community/posts/{pid}/comments",
                        params={"mode": "latest"}, headers=a).json()
    assert latest["items"][0]["id"] == made[-1]


def test_preview_falls_back_to_latest_when_no_likes(client, users):
    a = users["alice"]["headers"]
    pid = _create_post(client, a, body="没人赞").json()["id"]
    for i in range(4):
        client.post(f"/api/community/posts/{pid}/comments",
                    json={"body": f"新评论 {i}"}, headers=users["bob"]["headers"])
    preview = client.get(f"/api/community/posts/{pid}/comments",
                         params={"mode": "preview"}, headers=a).json()
    assert len(preview["items"]) == 3
    # 无高赞时用最新的补齐：第一条应是最新那条
    assert preview["items"][0]["body"] == "新评论 3"


def test_reply_is_two_levels_and_flattens(client, users):
    a, b = users["alice"]["headers"], users["bob"]["headers"]
    pid = _create_post(client, a, body="聊聊").json()["id"]
    root = client.post(f"/api/community/posts/{pid}/comments",
                       json={"body": "一楼"}, headers=b).json()
    reply = client.post(f"/api/community/posts/{pid}/comments",
                        json={"body": "回复一楼", "parent_id": root["id"]}, headers=a).json()
    assert reply["parent_id"] == root["id"]
    assert reply["reply_to"]["uid"] == users["bob"]["uid"]

    # 回复一条回复：挂回一级评论，层级不加深
    nested = client.post(f"/api/community/posts/{pid}/comments",
                         json={"body": "回复回复", "parent_id": reply["id"]}, headers=b).json()
    assert nested["parent_id"] == root["id"]

    replies = client.get(f"/api/community/comments/{root['id']}/replies", headers=a).json()
    assert replies["total"] == 2
    assert replies["items"][0]["reply_to"]["uid"] == users["bob"]["uid"]

    preview = client.get(f"/api/community/posts/{pid}/comments",
                         params={"mode": "preview"}, headers=a).json()
    assert preview["items"][0]["reply_count"] == 2
    assert len(preview["items"][0]["replies"]) == 2


# ---------------------------------------------------------------- 好友
def test_friend_request_then_chat(client, users):
    a, b, c = users["alice"]["headers"], users["bob"]["headers"], users["carol"]["headers"]
    bob_uid = users["bob"]["uid"]

    assert client.post(f"/api/community/friends/requests/{bob_uid}",
                       json={"message": "一起打卡"}, headers=a).json()["status"] == "pending"

    incoming = client.get("/api/community/friends/requests", headers=b).json()["items"]
    assert incoming and incoming[0]["user"]["uid"] == users["alice"]["uid"]

    req_id = incoming[0]["id"]
    assert client.post(f"/api/community/friends/requests/{req_id}/accept",
                       headers=b).json()["status"] == "accepted"

    friends = client.get("/api/community/friends", headers=b).json()["items"]
    assert users["alice"]["uid"] in [f["uid"] for f in friends]

    # 好友帖子对好友可见
    p = _create_post(client, a, body="好友可见的动态", visibility="friends").json()
    assert client.get(f"/api/community/posts/{p['id']}", headers=b).status_code == 200

    # 非好友不能开会话
    assert client.post(f"/api/community/conversations/with/{bob_uid}",
                       headers=c).status_code == 403

    conv = client.post(f"/api/community/conversations/with/{bob_uid}", headers=a).json()
    cid = conv["conversation_id"]
    sent = client.post(f"/api/community/conversations/{cid}/messages",
                       json={"body": "晚上跑步吗"}, headers=a).json()
    assert sent["is_mine"] is True

    unread = client.get("/api/community/unread", headers=b).json()
    assert unread["messages"] == 1

    msgs = client.get(f"/api/community/conversations/{cid}/messages", headers=b).json()
    assert msgs["items"][-1]["body"] == "晚上跑步吗"
    assert msgs["items"][-1]["is_mine"] is False

    client.post(f"/api/community/conversations/{cid}/read", headers=b)
    assert client.get("/api/community/unread", headers=b).json()["messages"] == 0


def test_user_search_and_profile(client, users):
    a = users["alice"]["headers"]
    res = client.get("/api/community/users/search",
                     params={"q": str(users["carol"]["uid"])}, headers=a).json()["items"]
    assert res and res[0]["uid"] == users["carol"]["uid"]

    res2 = client.get("/api/community/users/search", params={"q": "car"}, headers=a).json()["items"]
    assert users["carol"]["uid"] in [r["uid"] for r in res2]

    prof = client.get(f"/api/community/users/{users['bob']['uid']}", headers=a).json()
    assert prof["relation"] == "friend"
    assert prof["post_count"] >= 0


def test_unfriend_blocks_messaging(client, users):
    a, b = users["alice"]["headers"], users["bob"]["headers"]
    client.delete(f"/api/community/friends/{users['bob']['uid']}", headers=a)
    assert client.post(f"/api/community/conversations/with/{users['bob']['uid']}",
                       headers=a).status_code == 403
