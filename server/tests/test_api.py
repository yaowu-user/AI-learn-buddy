from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.store.session_store import store
from tests.utils import (
    auth_headers,
    create_quiz,
    submit_answers,
    wait_report,
    wait_session,
)


def test_health(client: TestClient) -> None:
    resp = client.get("/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["status"] == "ok"
    assert body["trace_id"]
    assert resp.headers["X-Trace-Id"] == body["trace_id"]


def test_auth_and_unauthorized(client: TestClient) -> None:
    resp = client.post("/api/v1/auth/anonymous", json={"client_id": "client-test"})
    assert resp.status_code == 200
    assert len(resp.json()["data"]["anon_token"]) > 20

    no_token = client.post("/api/v1/sessions", json={"topic": "TCP 三次握手"})
    assert no_token.status_code == 401
    assert no_token.json()["code"] == 40101

    bad_token = client.post(
        "/api/v1/sessions",
        json={"topic": "TCP 三次握手"},
        headers={"Authorization": "Bearer not-a-token"},
    )
    assert bad_token.status_code == 401
    assert bad_token.json()["code"] == 40101


def test_create_session_and_poll_ready(client: TestClient) -> None:
    headers = auth_headers(client)
    resp = create_quiz(client, headers)

    assert resp.status_code == 201
    body = resp.json()["data"]
    assert body["status"] in {"queued", "ready"}
    session_id = body["session_id"]

    view = wait_session(client, headers, session_id)

    assert view["status"] == "ready"
    assert view["progress"] == {"done": 8, "total": 8}
    assert len(view["questions"]) == 8
    first = view["questions"][0]
    assert {"id", "seq", "type", "stem", "options", "answer", "explanation", "knowledge_point"} <= set(first)
    assert first["seq"] == 1
    assert len(first["options"]) >= 2


def test_create_session_validation(client: TestClient) -> None:
    headers = auth_headers(client)

    too_short = client.post("/api/v1/sessions", json={"topic": "a"}, headers=headers)
    assert too_short.status_code == 400
    assert too_short.json()["code"] == 40001

    bad_count = client.post(
        "/api/v1/sessions",
        json={"topic": "TCP 三次握手", "question_count": 4},
        headers=headers,
    )
    assert bad_count.status_code == 400
    assert bad_count.json()["code"] == 40001

    bad_difficulty = client.post(
        "/api/v1/sessions",
        json={"topic": "TCP 三次握手", "difficulty": "insane"},
        headers=headers,
    )
    assert bad_difficulty.status_code == 400
    assert bad_difficulty.json()["code"] == 40001


def test_create_session_is_idempotent_within_60s(client: TestClient) -> None:
    headers = auth_headers(client)

    first = create_quiz(client, headers)
    second = create_quiz(client, headers)

    assert first.json()["data"]["session_id"] == second.json()["data"]["session_id"]
    assert store.count() == 1


def test_answers_submit_and_report(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(client, headers).json()["data"]["session_id"]
    view = wait_session(client, headers, session_id)

    answers = submit_answers(client, headers, session_id, view["questions"])
    assert answers.status_code == 200
    assert answers.json()["data"]["received"] == 8

    answering = client.get(f"/api/v1/sessions/{session_id}", headers=headers).json()["data"]
    assert answering["status"] == "answering"

    submitted = client.post(f"/api/v1/sessions/{session_id}/submit", headers=headers)
    assert submitted.status_code == 202
    assert submitted.json()["data"]["report_status"] in {"generating", "ready"}

    report = wait_report(client, headers, session_id)

    assert report["status"] == "ready"
    assert report["report"]["score"] == 100
    assert report["report"]["level"] == "优秀"
    assert report["share_id"]
    assert len(report["report"]["knowledge_points"]) >= 3
    assert "AI 生成" in report["report"]["disclaimer"]


def test_report_with_wrong_answers(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(client, headers).json()["data"]["session_id"]
    view = wait_session(client, headers, session_id)

    submit_answers(client, headers, session_id, view["questions"], wrong_seqs=(1, 2))
    client.post(f"/api/v1/sessions/{session_id}/submit", headers=headers)
    report = wait_report(client, headers, session_id)

    assert report["status"] == "ready"
    assert report["report"]["score"] == 75
    assert report["report"]["level"] == "良好"
    assert len(report["report"]["mistake_diagnosis"]) == 2
    assert report["report"]["weak_points"]


def test_submit_requires_all_answers(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(client, headers).json()["data"]["session_id"]
    view = wait_session(client, headers, session_id)

    submit_answers(client, headers, session_id, view["questions"], limit=3)
    resp = client.post(f"/api/v1/sessions/{session_id}/submit", headers=headers)

    assert resp.status_code == 409
    assert resp.json()["code"] == 40901


def test_submit_before_ready_is_conflict(client: TestClient) -> None:
    headers = auth_headers(client, "client-test")
    session = store.create(
        client_id="client-test",
        topic="直接构造的会话",
        difficulty="normal",
        question_count=8,
    )
    session.status = "generating"

    resp = client.post(f"/api/v1/sessions/{session.id}/submit", headers=headers)

    assert resp.status_code == 409
    assert resp.json()["code"] == 40901


def test_unknown_question_id_rejected(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(client, headers).json()["data"]["session_id"]
    wait_session(client, headers, session_id)

    resp = client.post(
        f"/api/v1/sessions/{session_id}/answers",
        json={"answers": [{"question_id": "nope", "selected": "A", "time_spent_ms": 1000}]},
        headers=headers,
    )

    assert resp.status_code == 400
    assert resp.json()["code"] == 40001


def test_report_degrades_when_ai_fails(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.ai.provider import ProviderError

    class FailingProvider:
        async def complete_json(self, **kwargs):
            raise ProviderError("报告生成失败")

    monkeypatch.setattr("app.jobs.report_job.get_provider", lambda **kwargs: FailingProvider())

    headers = auth_headers(client)
    session_id = create_quiz(client, headers).json()["data"]["session_id"]
    view = wait_session(client, headers, session_id)
    submit_answers(client, headers, session_id, view["questions"], wrong_seqs=(1,))
    client.post(f"/api/v1/sessions/{session_id}/submit", headers=headers)

    report = wait_report(client, headers, session_id)

    assert report["status"] == "failed"
    assert report["local_stats"]["score"] == 88
    assert report["local_stats"]["total"] == 8


def test_share_endpoint_is_public(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(client, headers).json()["data"]["session_id"]
    view = wait_session(client, headers, session_id)
    submit_answers(client, headers, session_id, view["questions"])
    client.post(f"/api/v1/sessions/{session_id}/submit", headers=headers)
    report = wait_report(client, headers, session_id)
    share_id = report["share_id"]

    shared = client.get(f"/api/v1/reports/share/{share_id}")
    assert shared.status_code == 200
    data = shared.json()["data"]
    assert data["share_id"] == share_id
    assert data["topic"] == "TCP 三次握手"
    assert data["report"]["score"] == 100

    missing = client.get("/api/v1/reports/share/not-exist")
    assert missing.status_code == 404
    assert missing.json()["code"] == 40401


def test_session_ownership_isolation(client: TestClient) -> None:
    owner = auth_headers(client, "client-owner")
    other = auth_headers(client, "client-other")
    session_id = create_quiz(client, owner).json()["data"]["session_id"]

    resp = client.get(f"/api/v1/sessions/{session_id}", headers=other)

    assert resp.status_code == 404
    assert resp.json()["code"] == 40401


def test_session_not_found(client: TestClient) -> None:
    headers = auth_headers(client)
    resp = client.get("/api/v1/sessions/not-exist", headers=headers)

    assert resp.status_code == 404
    assert resp.json()["code"] == 40401


def test_feedback(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(client, headers).json()["data"]["session_id"]
    view = wait_session(client, headers, session_id)
    question_id = view["questions"][0]["id"]

    resp = client.post(
        f"/api/v1/questions/{question_id}/feedback",
        json={"type": "wrong_answer", "comment": "答案似乎不对"},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["received"] is True

    missing = client.post(
        "/api/v1/questions/not-exist/feedback",
        json={"type": "other"},
        headers=headers,
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == 40401


def test_events(client: TestClient) -> None:
    headers = auth_headers(client)
    payload = {
        "events": [
            {"event": "quiz_create", "props": {"topic": "TCP"}},
            {"event": "quiz_start"},
        ]
    }

    resp = client.post("/api/v1/events", json=payload, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["data"]["received"] == 2

    missing_auth = client.post("/api/v1/events", json=payload)
    assert missing_auth.status_code == 401


def test_daily_quota(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "daily_quota_generate", 1)
    headers = auth_headers(client)

    first = create_quiz(client, headers, topic="主题一")
    assert first.status_code == 201

    second = create_quiz(client, headers, topic="主题二")
    assert second.status_code == 429
    assert second.json()["code"] == 42901


def test_ip_rate_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ip_rate_limit_per_minute", 1)
    headers = auth_headers(client)

    first = create_quiz(client, headers, topic="主题一")
    assert first.status_code == 201

    second = create_quiz(client, headers, topic="主题二")
    assert second.status_code == 429
    assert second.json()["code"] == 42901


# ===== grounded 确认与无法核实 =====


def _wait_status(
    client: TestClient,
    headers: dict[str, str],
    session_id: str,
    statuses: set[str],
    *,
    timeout: float = 5.0,
) -> dict:
    import time

    deadline = time.time() + timeout
    last: dict | None = None
    while time.time() < deadline:
        resp = client.get(f"/api/v1/sessions/{session_id}", headers=headers)
        assert resp.status_code == 200, resp.text
        last = resp.json()["data"]
        if last["status"] in statuses:
            return last
        time.sleep(0.02)
    raise AssertionError(f"session 未进入 {statuses}：{last}")


def test_low_confidence_requires_confirmation(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(
        client, headers, topic="Harness Engineering"
    ).json()["data"]["session_id"]

    view = _wait_status(client, headers, session_id, {"need_confirm", "failed"})

    assert view["status"] == "need_confirm"
    assert view["questions"] is None
    assert view["topic_resolution"]["candidates"]
    assert view["stages"][0]["key"] == "resolving"
    assert view["stage"] == "resolving"


def test_confirm_topic_continues_generation(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(
        client, headers, topic="Harness Engineering"
    ).json()["data"]["session_id"]
    _wait_status(client, headers, session_id, {"need_confirm"})

    resp = client.post(
        f"/api/v1/sessions/{session_id}/confirm",
        json={"choice": "confirm"},
        headers=headers,
    )
    assert resp.status_code == 202
    assert resp.json()["data"]["status"] == "retrieving"

    view = _wait_status(client, headers, session_id, {"ready", "failed"})
    assert view["status"] == "ready"
    assert len(view["questions"]) == 8
    assert view["questions"][0]["sources"]


def test_custom_topic_triggers_re_resolution(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(
        client, headers, topic="Harness Engineering"
    ).json()["data"]["session_id"]
    _wait_status(client, headers, session_id, {"need_confirm"})

    resp = client.post(
        f"/api/v1/sessions/{session_id}/confirm",
        json={"choice": "custom", "topic": "TCP 三次握手"},
        headers=headers,
    )
    assert resp.status_code == 202

    view = _wait_status(client, headers, session_id, {"ready", "failed"})
    assert view["status"] == "ready"
    assert view["topic_resolution"]["canonical_topic"] == "TCP 三次握手"


def test_confirm_rejected_when_not_pending(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(client, headers).json()["data"]["session_id"]
    wait_session(client, headers, session_id)

    resp = client.post(
        f"/api/v1/sessions/{session_id}/confirm",
        json={"choice": "confirm"},
        headers=headers,
    )

    assert resp.status_code == 409
    assert resp.json()["code"] == 40901


def test_confirm_enforces_ownership(client: TestClient) -> None:
    owner = auth_headers(client, "client-confirm-owner")
    other = auth_headers(client, "client-confirm-other")
    session_id = create_quiz(
        client, owner, topic="Harness Engineering"
    ).json()["data"]["session_id"]
    _wait_status(client, owner, session_id, {"need_confirm"})

    resp = client.post(
        f"/api/v1/sessions/{session_id}/confirm",
        json={"choice": "confirm"},
        headers=other,
    )

    assert resp.status_code == 404
    assert resp.json()["code"] == 40401


def test_unverifiable_session_returns_reason_and_suggestions(client: TestClient) -> None:
    headers = auth_headers(client)
    session_id = create_quiz(
        client, headers, topic="无法核实的主题"
    ).json()["data"]["session_id"]

    view = _wait_status(client, headers, session_id, {"unverifiable", "failed"})

    assert view["status"] == "unverifiable"
    assert view["questions"] is None
    assert view["error"]["code"] == "topic_unverifiable"
    assert view["error"]["suggestions"]
    assert view["dropped_count"] == 0


def test_unverifiable_is_not_reused(client: TestClient) -> None:
    headers = auth_headers(client)
    first_id = create_quiz(
        client, headers, topic="无法核实的主题"
    ).json()["data"]["session_id"]
    _wait_status(client, headers, first_id, {"unverifiable"})

    second_id = create_quiz(
        client, headers, topic="无法核实的主题"
    ).json()["data"]["session_id"]

    assert second_id != first_id


def test_url_session_returns_input_type_and_stages(client: TestClient) -> None:
    headers = auth_headers(client)
    headers["Accept-Language"] = "zh-CN,zh;q=0.9"
    session_id = create_quiz(
        client,
        headers,
        topic="https://example.com/ai-agent-harness",
    ).json()["data"]["session_id"]

    view = wait_session(client, headers, session_id)

    assert view["status"] == "ready"
    assert view["input_type"] == "url"
    assert view["source_url"] == "https://example.com/ai-agent-harness"
    assert view["locale"] == "zh-CN"
    assert view["stages"][1]["key"] == "retrieving"
    assert view["stages"][1]["label"] == "读取网页"
    assert view["tool_trace"]
    assert view["questions"][0]["sources"][0]["source_type"] == "extract"


def test_keyword_session_uses_retrieval_stage(client: TestClient) -> None:
    headers = auth_headers(client)
    headers["Accept-Language"] = "en-US,en;q=0.9"
    session_id = create_quiz(client, headers).json()["data"]["session_id"]

    view = wait_session(client, headers, session_id)

    assert view["status"] == "ready"
    assert view["input_type"] == "keyword"
    assert view["source_url"] is None
    assert view["locale"] == "en-US"
    assert view["stages"][1]["label"] == "检索资料"


def test_invalid_url_input_is_rejected(client: TestClient) -> None:
    headers = auth_headers(client)

    resp = client.post(
        "/api/v1/sessions?mock=true",
        json={"topic": "https://127.0.0.1/secret"},
        headers=headers,
    )

    assert resp.status_code == 400
    assert resp.json()["code"] == 40001
