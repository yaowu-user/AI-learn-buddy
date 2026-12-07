from __future__ import annotations

import base64
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_anon_token
from app.db.base import session_scope
from app.db.models import AppUser, MistakeItem, QuizRecord, UserDevice
from app.services import user_service
from tests.utils import (
    auth_headers,
    create_quiz,
    submit_answers,
    wait_report,
    wait_session,
)


def complete_quiz(
    client: TestClient,
    headers: dict[str, str],
    *,
    topic: str = "TCP 三次握手",
    wrong_seqs: tuple[int, ...] = (),
) -> str:
    session_id = create_quiz(client, headers, topic=topic).json()["data"]["session_id"]
    view = wait_session(client, headers, session_id)
    submit_answers(client, headers, session_id, view["questions"], wrong_seqs=wrong_seqs)
    client.post(f"/api/v1/sessions/{session_id}/submit", headers=headers)
    wait_report(client, headers, session_id)
    return session_id


def test_anonymous_returns_user(client: TestClient) -> None:
    resp = client.post("/api/v1/auth/anonymous", json={"client_id": "client-user-1"})

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["anon_token"]
    assert data["user"]["id"]
    assert data["user"]["nickname"] == "闯关同学"
    assert data["user"]["openid_bound"] is False


def test_me_requires_auth(client: TestClient) -> None:
    resp = client.get("/api/v1/me")
    assert resp.status_code == 401
    assert resp.json()["code"] == 40101


def test_me_profile_and_update(client: TestClient) -> None:
    headers = auth_headers(client, "client-profile")

    me = client.get("/api/v1/me", headers=headers)
    assert me.status_code == 200
    body = me.json()["data"]
    assert body["user"]["id"]
    assert body["stats"]["quiz_count"] == 0

    updated = client.patch(
        "/api/v1/me",
        json={"nickname": "学习达人", "avatar_url": "https://example.com/a.png"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["user"]["nickname"] == "学习达人"
    assert updated.json()["data"]["user"]["avatar_url"] == "https://example.com/a.png"


PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def test_upload_avatar_and_serve_static(client: TestClient) -> None:
    headers = auth_headers(client, "client-avatar")
    resp = client.post(
        "/api/v1/me/avatar",
        files={"file": ("avatar.png", PNG_1PX, "image/png")},
        headers=headers,
    )
    assert resp.status_code == 200
    url = resp.json()["data"]["user"]["avatar_url"]
    assert url and "/static/avatars/" in url

    served = client.get(url)
    assert served.status_code == 200
    assert served.content == PNG_1PX

    me = client.get("/api/v1/me", headers=headers).json()["data"]
    assert me["user"]["avatar_url"] == url


def test_upload_avatar_rejects_invalid_files(client: TestClient) -> None:
    headers = auth_headers(client, "client-avatar-bad")
    for name, content in (("a.txt", b"not-an-image"), ("empty.png", b"")):
        resp = client.post(
            "/api/v1/me/avatar",
            files={"file": (name, content, "application/octet-stream")},
            headers=headers,
        )
        assert resp.status_code == 400, name
        assert resp.json()["code"] == 40001


def test_wechat_login_saves_profile_and_preserves_custom_nickname(
    client: TestClient,
) -> None:
    resp = client.post(
        "/api/v1/auth/wechat",
        json={
            "client_id": "client-wx-profile",
            "code": "code-a",
            "nickname": "小明",
            "avatar_url": "https://example.com/avatar-a.png",
        },
    )
    assert resp.status_code == 200
    user = resp.json()["data"]["user"]
    assert user["nickname"] == "小明"
    assert user["avatar_url"] == "https://example.com/avatar-a.png"
    token = resp.json()["data"]["anon_token"]
    headers = {"Authorization": f"Bearer {token}"}

    updated = client.patch(
        "/api/v1/me", json={"nickname": "自定义昵称"}, headers=headers
    )
    assert updated.status_code == 200

    again = client.post(
        "/api/v1/auth/wechat",
        json={
            "client_id": "client-wx-profile",
            "code": "code-b",
            "nickname": "微信昵称",
            "avatar_url": "https://example.com/avatar-b.png",
        },
    )
    assert again.status_code == 200
    refreshed = again.json()["data"]["user"]
    assert refreshed["nickname"] == "自定义昵称"
    assert refreshed["avatar_url"] == "https://example.com/avatar-b.png"


def test_wechat_dev_login_binds_openid(client: TestClient) -> None:
    headers = auth_headers(client, "client-wx-1")
    client.get("/api/v1/me", headers=headers)

    resp = client.post(
        "/api/v1/auth/wechat",
        json={"client_id": "client-wx-1", "code": "fake-code"},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["user"]["openid_bound"] is True

    me = client.get("/api/v1/me", headers=headers)
    assert me.json()["data"]["user"]["openid_bound"] is True


def test_wechat_merge_moves_history(client: TestClient) -> None:
    from app.db.base import session_scope
    from app.services import user_service

    first = auth_headers(client, "client-merge-a")
    complete_quiz(client, first, topic="光合作用")

    # 把 A 变成已绑定 openid 的用户
    with session_scope() as db:
        user_a = user_service.get_or_create_by_client(db, "client-merge-a")
        user_a.openid = "openid-shared"
        db.commit()
        user_a_id = user_a.id

    # B 是新设备，登录同一 openid → 合并到 A，并把主 client_id 切到 B
    second = auth_headers(client, "client-merge-b")
    with session_scope() as db:
        user_service.get_or_create_by_client(db, "client-merge-b")
        merged = user_service.get_or_create_by_openid(
            db, "openid-shared", client_id="client-merge-b"
        )
        assert merged.id == user_a_id

    history_b = client.get("/api/v1/me/history", headers=second).json()["data"]
    assert history_b["total"] >= 1
    assert history_b["items"][0]["topic"] == "光合作用"


def test_history_and_detail(client: TestClient) -> None:
    headers = auth_headers(client, "client-history")
    session_id = complete_quiz(client, headers, topic="唐朝历史", wrong_seqs=(1,))

    history = client.get("/api/v1/me/history", headers=headers)
    assert history.status_code == 200
    data = history.json()["data"]
    assert data["total"] == 1
    item = data["items"][0]
    assert item["id"] == session_id
    assert item["topic"] == "唐朝历史"
    assert item["score"] == 88
    assert item["level"] == "良好"

    detail = client.get(f"/api/v1/me/history/{session_id}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()["data"]
    assert body["report"]["score"] == 88
    assert body["questions"]

    other = auth_headers(client, "client-other-history")
    hidden = client.get(f"/api/v1/me/history/{session_id}", headers=other)
    assert hidden.status_code == 404


def test_history_pagination(client: TestClient) -> None:
    headers = auth_headers(client, "client-page")
    for index in range(3):
        complete_quiz(client, headers, topic=f"分页主题{index}")

    first = client.get("/api/v1/me/history?page=1&size=2", headers=headers).json()["data"]
    second = client.get("/api/v1/me/history?page=2&size=2", headers=headers).json()["data"]
    assert first["total"] == 3
    assert len(first["items"]) == 2
    assert len(second["items"]) == 1


def test_rename_history(client: TestClient) -> None:
    headers = auth_headers(client, "client-rename")
    session_id = complete_quiz(client, headers, topic="重命名主题")

    resp = client.patch(
        f"/api/v1/me/history/{session_id}",
        json={"title": "  我的三次握手复习  "},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["title"] == "我的三次握手复习"
    assert resp.json()["data"]["topic"] == "重命名主题"

    history = client.get("/api/v1/me/history", headers=headers).json()["data"]
    assert history["items"][0]["title"] == "我的三次握手复习"

    detail = client.get(f"/api/v1/me/history/{session_id}", headers=headers)
    assert detail.json()["data"]["title"] == "我的三次握手复习"

    for bad in ("", "   ", "x" * 121, "a\x00b"):
        invalid = client.patch(
            f"/api/v1/me/history/{session_id}",
            json={"title": bad},
            headers=headers,
        )
        assert invalid.status_code == 400, bad
        assert invalid.json()["code"] == 40001

    other = auth_headers(client, "client-rename-other")
    hidden = client.patch(
        f"/api/v1/me/history/{session_id}",
        json={"title": "别人的记录"},
        headers=other,
    )
    assert hidden.status_code == 404


def test_delete_single_history_cascades_mistakes(client: TestClient) -> None:
    headers = auth_headers(client, "client-delete-one")
    first = complete_quiz(client, headers, topic="待删除主题", wrong_seqs=(1,))
    second = complete_quiz(client, headers, topic="保留主题")

    before = client.get("/api/v1/me/stats", headers=headers).json()["data"]
    assert before["quiz_count"] == 2
    assert before["mistake_total"] >= 1

    resp = client.delete(f"/api/v1/me/history/{first}", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["data"]["deleted"] is True

    history = client.get("/api/v1/me/history", headers=headers).json()["data"]
    assert history["total"] == 1
    assert history["items"][0]["id"] == second

    missing = client.get(f"/api/v1/me/history/{first}", headers=headers)
    assert missing.status_code == 404

    stats = client.get("/api/v1/me/stats", headers=headers).json()["data"]
    assert stats["quiz_count"] == 1
    assert stats["mistake_total"] == 0

    again = client.delete(f"/api/v1/me/history/{first}", headers=headers)
    assert again.status_code == 404


def test_delete_history_requires_owner(client: TestClient) -> None:
    owner = auth_headers(client, "client-delete-owner")
    session_id = complete_quiz(client, owner, topic="归属主题")

    other = auth_headers(client, "client-delete-intruder")
    resp = client.delete(f"/api/v1/me/history/{session_id}", headers=other)
    assert resp.status_code == 404

    untouched = client.get(f"/api/v1/me/history/{session_id}", headers=owner)
    assert untouched.status_code == 200


def test_clear_history_removes_records_and_mistakes(client: TestClient) -> None:
    headers = auth_headers(client, "client-clear")
    complete_quiz(client, headers, topic="清空主题一", wrong_seqs=(1,))
    complete_quiz(client, headers, topic="清空主题二", wrong_seqs=(2,))

    resp = client.delete("/api/v1/me/history", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["data"]["deleted"] == 2

    history = client.get("/api/v1/me/history", headers=headers).json()["data"]
    assert history["total"] == 0
    assert history["items"] == []

    stats = client.get("/api/v1/me/stats", headers=headers).json()["data"]
    assert stats["quiz_count"] == 0
    assert stats["xp"] == 0
    assert stats["mistake_total"] == 0

    empty = client.delete("/api/v1/me/history", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["data"]["deleted"] == 0


def test_history_manage_requires_auth(client: TestClient) -> None:
    assert client.delete("/api/v1/me/history").status_code == 401
    assert client.delete("/api/v1/me/history/any-id").status_code == 401
    assert (
        client.patch("/api/v1/me/history/any-id", json={"title": "x"}).status_code
        == 401
    )


@pytest.mark.parametrize(
    ("streak", "coins"),
    [
        (1, 10),
        (2, 10),
        (3, 10),
        (4, 30),
        (5, 10),
        (6, 10),
        (7, 30),
        (8, 50),
        (9, 10),
        (29, 10),
        (30, 50),
        (31, 100),
        (60, 100),
    ],
)
def test_signin_reward_schedule(streak: int, coins: int) -> None:
    assert user_service.signin_reward(streak) == coins


def test_signin_first_time_and_idempotent(client: TestClient) -> None:
    headers = auth_headers(client, "client-signin")

    status = client.get("/api/v1/me/signin", headers=headers).json()["data"]
    assert status["signed_today"] is False
    assert status["streak"] == 0
    assert status["today_reward"] == 10
    assert status["coins"] == 0
    assert [item["day"] for item in status["rewards"]] == [1, 2, 3, 4, 5, 6, 7]

    first = client.post("/api/v1/me/signin", headers=headers).json()["data"]
    assert first["already_signed"] is False
    assert first["reward"] == 10
    assert first["streak"] == 1
    assert first["coins"] == 10
    assert first["signed_today"] is True
    assert first["next_reward"] == 10

    second = client.post("/api/v1/me/signin", headers=headers).json()["data"]
    assert second["already_signed"] is True
    assert second["reward"] == 0
    assert second["coins"] == 10
    assert second["streak"] == 1

    me = client.get("/api/v1/me", headers=headers).json()["data"]
    assert me["user"]["coins"] == 10
    assert me["user"]["sign_streak"] == 1
    assert me["user"]["last_sign_date"] == user_service._local_now().date().isoformat()


@pytest.mark.parametrize(
    ("previous_streak", "expected_streak", "expected_reward"),
    [(3, 4, 30), (6, 7, 30), (7, 8, 50), (29, 30, 50), (30, 31, 100)],
)
def test_signin_streak_rewards(
    client: TestClient,
    previous_streak: int,
    expected_streak: int,
    expected_reward: int,
) -> None:
    client_id = f"client-signin-{previous_streak}"
    headers = auth_headers(client, client_id)
    today = user_service._local_now().date()

    with session_scope() as db:
        user = db.scalar(select(AppUser).where(AppUser.client_id == client_id))
        assert user is not None
        user.sign_streak = previous_streak
        user.last_sign_date = today - timedelta(days=1)
        user.coins = 100
        db.commit()

    status = client.get("/api/v1/me/signin", headers=headers).json()["data"]
    assert status["signed_today"] is False
    assert status["streak"] == previous_streak
    assert status["next_day"] == expected_streak
    assert status["today_reward"] == expected_reward

    data = client.post("/api/v1/me/signin", headers=headers).json()["data"]
    assert data["streak"] == expected_streak
    assert data["reward"] == expected_reward
    assert data["coins"] == 100 + expected_reward
    assert data["next_reward"] == user_service.signin_reward(expected_streak + 1)


def test_signin_resets_after_gap(client: TestClient) -> None:
    client_id = "client-signin-gap"
    headers = auth_headers(client, client_id)
    today = user_service._local_now().date()

    with session_scope() as db:
        user = db.scalar(select(AppUser).where(AppUser.client_id == client_id))
        assert user is not None
        user.sign_streak = 12
        user.last_sign_date = today - timedelta(days=3)
        user.coins = 50
        db.commit()

    status = client.get("/api/v1/me/signin", headers=headers).json()["data"]
    assert status["streak"] == 0
    assert status["today_reward"] == 10

    data = client.post("/api/v1/me/signin", headers=headers).json()["data"]
    assert data["streak"] == 1
    assert data["reward"] == 10
    assert data["coins"] == 60


def test_signin_requires_auth(client: TestClient) -> None:
    assert client.get("/api/v1/me/signin").status_code == 401
    assert client.post("/api/v1/me/signin").status_code == 401


def test_mistakes_created_filtered_and_mastered(client: TestClient) -> None:
    headers = auth_headers(client, "client-mistake")
    complete_quiz(client, headers, topic="错题主题", wrong_seqs=(1, 2))

    listing = client.get("/api/v1/me/mistakes", headers=headers)
    assert listing.status_code == 200
    data = listing.json()["data"]
    assert data["total"] == 2
    assert data["knowledge_points"]
    assert data["items"][0]["stem"]
    assert data["items"][0]["your_answer"]

    point = data["items"][0]["knowledge_point"]
    filtered = client.get(
        f"/api/v1/me/mistakes?knowledge_point={point}", headers=headers
    ).json()["data"]
    assert filtered["total"] >= 1
    assert all(item["knowledge_point"] == point for item in filtered["items"])

    target = data["items"][0]["id"]
    mastered = client.post(
        f"/api/v1/me/mistakes/{target}/master",
        json={"mastered": True},
        headers=headers,
    )
    assert mastered.status_code == 200
    assert mastered.json()["data"]["item"]["mastered"] is True

    only_mastered = client.get("/api/v1/me/mistakes?mastered=true", headers=headers).json()["data"]
    assert only_mastered["total"] == 1


def test_stats_after_quiz(client: TestClient) -> None:
    headers = auth_headers(client, "client-stats")
    complete_quiz(client, headers, topic="统计主题", wrong_seqs=(1,))

    stats = client.get("/api/v1/me/stats", headers=headers).json()["data"]
    assert stats["quiz_count"] == 1
    assert stats["avg_score"] == 88
    assert stats["total_questions"] == 8
    assert stats["total_correct"] == 7
    assert stats["xp"] == 70
    assert stats["level"] == 1
    assert stats["streak_days"] == 1
    assert stats["mistake_total"] == 1
    assert stats["weak_points"]


def test_practice_creates_practice_session(client: TestClient) -> None:
    headers = auth_headers(client, "client-practice")
    complete_quiz(client, headers, topic="重练主题", wrong_seqs=(1, 2))

    resp = client.post(
        "/api/v1/me/mistakes/practice",
        json={"limit": 5},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["session_id"]
    assert data["topic"].startswith("错题重练：")

    view = wait_session(client, headers, data["session_id"])
    assert view["status"] == "ready"
    assert len(view["questions"]) == 5


def test_practice_without_mistakes_is_bad_request(client: TestClient) -> None:
    headers = auth_headers(client, "client-no-mistake")
    resp = client.post("/api/v1/me/mistakes/practice", json={}, headers=headers)
    assert resp.status_code == 400
    assert resp.json()["code"] == 40001


def test_wechat_login_requires_config(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "wx_appid", "")
    monkeypatch.setattr(settings, "wx_secret", "")
    monkeypatch.setattr(settings, "allow_dev_login", False)
    headers = auth_headers(client, "client-no-wx")

    resp = client.post(
        "/api/v1/auth/wechat",
        json={"client_id": "client-no-wx", "code": "x"},
        headers=headers,
    )
    assert resp.status_code == 401
    assert resp.json()["code"] == 40101


def test_anonymous_creates_and_reuses_device_mapping(client: TestClient) -> None:
    first = client.post(
        "/api/v1/auth/anonymous", json={"client_id": "client-device-1"}
    ).json()["data"]
    second = client.post(
        "/api/v1/auth/anonymous", json={"client_id": "client-device-1"}
    ).json()["data"]

    assert first["user"]["id"] == second["user"]["id"]
    assert first["token"] == first["anon_token"]

    with session_scope() as db:
        device = db.get(UserDevice, "client-device-1")
        assert device is not None
        assert device.user_id == first["user"]["id"]


def test_legacy_anon_token_still_resolves(client: TestClient) -> None:
    headers = {"Authorization": f"Bearer {create_anon_token('client-legacy-token')}"}
    resp = client.get("/api/v1/me", headers=headers)

    assert resp.status_code == 200
    assert resp.json()["data"]["user"]["id"]


def test_wechat_login_is_idempotent(client: TestClient) -> None:
    first = client.post(
        "/api/v1/auth/wechat",
        json={"client_id": "client-wx-idem", "code": "code-a"},
    ).json()["data"]["user"]["id"]
    second = client.post(
        "/api/v1/auth/wechat",
        json={"client_id": "client-wx-idem", "code": "code-b"},
    ).json()["data"]["user"]["id"]

    assert first == second
    with session_scope() as db:
        assert db.query(AppUser).count() == 1


def test_nickname_validation(client: TestClient) -> None:
    headers = auth_headers(client, "client-nickname")

    for bad in ("   ", "<script>", "a\x00b"):
        resp = client.patch("/api/v1/me", json={"nickname": bad}, headers=headers)
        assert resp.status_code == 400, bad
        assert resp.json()["code"] == 40001

    ok = client.patch(
        "/api/v1/me", json={"nickname": "  学习达人  "}, headers=headers
    )
    assert ok.status_code == 200
    assert ok.json()["data"]["user"]["nickname"] == "学习达人"


def test_logout_returns_ok(client: TestClient) -> None:
    headers = auth_headers(client, "client-logout")
    resp = client.post("/api/v1/auth/logout", headers=headers)

    assert resp.status_code == 200
    assert resp.json()["data"]["ok"] is True


def test_delete_account_cascades_and_resets(client: TestClient) -> None:
    headers = auth_headers(client, "client-delete")
    complete_quiz(client, headers, topic="注销前闯关", wrong_seqs=(1,))
    before = client.get("/api/v1/me", headers=headers).json()["data"]
    old_user_id = before["user"]["id"]
    assert before["stats"]["mistake_total"] >= 1

    resp = client.delete("/api/v1/me", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["data"]["deleted"] is True

    with session_scope() as db:
        assert db.query(AppUser).filter(AppUser.id == old_user_id).count() == 0
        assert db.query(UserDevice).filter(UserDevice.user_id == old_user_id).count() == 0
        assert db.query(QuizRecord).filter(QuizRecord.user_id == old_user_id).count() == 0
        assert db.query(MistakeItem).filter(MistakeItem.user_id == old_user_id).count() == 0

    after = client.get("/api/v1/me", headers=headers).json()["data"]
    assert after["user"]["id"] != old_user_id
    assert after["stats"]["quiz_count"] == 0


def test_stats_excludes_report_failed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_copy(*args, **kwargs):
        return None

    monkeypatch.setattr("app.jobs.report_job.generate_report_copy", fake_copy)
    headers = auth_headers(client, "client-report-failed")
    session_id = create_quiz(client, headers, topic="报告失败主题").json()["data"]["session_id"]
    view = wait_session(client, headers, session_id)
    submit_answers(client, headers, session_id, view["questions"])
    client.post(f"/api/v1/sessions/{session_id}/submit", headers=headers)

    report = wait_report(client, headers, session_id)
    assert report["status"] == "failed"
    assert report["local_stats"]["score"] == 100

    history = client.get("/api/v1/me/history", headers=headers).json()["data"]
    assert history["total"] == 1

    detail = client.get(f"/api/v1/me/history/{session_id}", headers=headers).json()["data"]
    assert detail["local_stats"]["score"] == 100
    assert detail["report"] is None

    stats = client.get("/api/v1/me/stats", headers=headers).json()["data"]
    assert stats["quiz_count"] == 0
    assert stats["avg_score"] == 0
    assert stats["xp"] == 0


def test_streak_uses_shanghai_timezone(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = auth_headers(client, "client-streak")
    user_id = client.get("/api/v1/me", headers=headers).json()["data"]["user"]["id"]

    fixed_now = datetime(2026, 12, 3, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
    monkeypatch.setattr(user_service, "_local_now", lambda: fixed_now)

    # 两条记录在 UTC 都属于 12-02，但在北京时间分别属于 12-03 与 12-02
    with session_scope() as db:
        for created_at in (
            datetime(2026, 12, 2, 18, 0),
            datetime(2026, 12, 2, 15, 0),
        ):
            db.add(
                QuizRecord(
                    id=uuid.uuid4().hex,
                    user_id=user_id,
                    topic="时区主题",
                    title="时区主题",
                    difficulty="normal",
                    question_count=8,
                    correct_count=7,
                    status="done",
                    score=88,
                    accuracy=0.875,
                    level="良好",
                    created_at=created_at,
                    updated_at=created_at,
                )
            )
        db.commit()

    stats = client.get("/api/v1/me/stats", headers=headers).json()["data"]
    assert stats["quiz_count"] == 2
    assert stats["streak_days"] == 2


def test_practice_updates_review_count(client: TestClient) -> None:
    headers = auth_headers(client, "client-review")
    complete_quiz(client, headers, topic="重练统计", wrong_seqs=(1,))
    mistakes = client.get("/api/v1/me/mistakes", headers=headers).json()["data"]
    point = mistakes["items"][0]["knowledge_point"]

    resp = client.post(
        "/api/v1/me/mistakes/practice",
        json={"knowledge_points": [point], "limit": 5},
        headers=headers,
    )
    assert resp.status_code == 201
    wait_session(client, headers, resp.json()["data"]["session_id"])

    refreshed = client.get(
        f"/api/v1/me/mistakes?knowledge_point={point}", headers=headers
    ).json()["data"]
    assert refreshed["items"][0]["review_count"] >= 1


def test_practice_auto_masters_knowledge_point(client: TestClient) -> None:
    headers = auth_headers(client, "client-auto-master")
    complete_quiz(client, headers, topic="自动掌握", wrong_seqs=(1,))
    mistakes = client.get("/api/v1/me/mistakes", headers=headers).json()["data"]
    point = mistakes["items"][0]["knowledge_point"]

    created = client.post(
        "/api/v1/me/mistakes/practice",
        json={"knowledge_points": [point], "limit": 5},
        headers=headers,
    ).json()["data"]
    session_id = created["session_id"]
    view = wait_session(client, headers, session_id)
    submit_answers(client, headers, session_id, view["questions"])
    client.post(f"/api/v1/sessions/{session_id}/submit", headers=headers)
    assert wait_report(client, headers, session_id)["status"] == "ready"

    refreshed = client.get(
        f"/api/v1/me/mistakes?knowledge_point={point}&mastered=true",
        headers=headers,
    ).json()["data"]
    assert refreshed["total"] >= 1


def test_multi_device_merge_keeps_all_devices(client: TestClient) -> None:
    auth_headers(client, "client-dev-a")
    with session_scope() as db:
        user_a = user_service.get_or_create_by_client(db, "client-dev-a")
        user_a.openid = "openid-dev-shared"
        db.commit()
        user_a_id = user_a.id

    auth_headers(client, "client-dev-b")
    with session_scope() as db:
        merged = user_service.get_or_create_by_openid(
            db, "openid-dev-shared", client_id="client-dev-b"
        )
        assert merged.id == user_a_id

    with session_scope() as db:
        for client_id in ("client-dev-a", "client-dev-b"):
            device = db.get(UserDevice, client_id)
            assert device is not None
            assert device.user_id == user_a_id


def test_merge_deduplicates_mistakes_and_keeps_mastered(client: TestClient) -> None:
    with session_scope() as db:
        target = user_service.get_or_create_by_client(db, "client-merge-target")
        target.openid = "openid-merge-dup"
        source = user_service.get_or_create_by_client(db, "client-merge-source")
        target_record = QuizRecord(
            id=uuid.uuid4().hex, user_id=target.id, topic="目标记录"
        )
        source_record = QuizRecord(
            id=uuid.uuid4().hex, user_id=source.id, topic="来源记录"
        )
        db.add_all([target_record, source_record])
        db.flush()
        db.add(
            MistakeItem(
                id=uuid.uuid4().hex,
                user_id=target.id,
                record_id=target_record.id,
                question_id="q-dup",
                stem="重复题目",
                mastered=True,
                mastered_at=datetime(2026, 12, 1, 0, 0),
            )
        )
        db.add(
            MistakeItem(
                id=uuid.uuid4().hex,
                user_id=source.id,
                record_id=source_record.id,
                question_id="q-dup",
                stem="重复题目",
                mastered=False,
            )
        )
        db.commit()
        target_id = target.id

    with session_scope() as db:
        merged = user_service.get_or_create_by_openid(
            db, "openid-merge-dup", client_id="client-merge-source"
        )
        assert merged.id == target_id
        rows = db.query(MistakeItem).filter(
            MistakeItem.user_id == target_id,
            MistakeItem.question_id == "q-dup",
        ).all()
        assert len(rows) == 1
        assert rows[0].mastered is True
