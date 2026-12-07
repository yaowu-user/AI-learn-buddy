from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.db.base import session_scope
from app.db.models import KnowledgeDocument, MistakeItem, QuizRecord
from app.services import persistence, recommendation_service
from tests.utils import auth_headers


def _user(client_id: str = "rec-user") -> str:
    user_id = persistence.ensure_user_id(client_id)
    assert user_id
    return user_id


def _seed_doc(
    user_id: str, filename: str = "客服手册.pdf", status: str = "ready"
) -> None:
    with session_scope() as db:
        db.add(
            KnowledgeDocument(
                id=uuid.uuid4().hex,
                user_id=user_id,
                filename=filename,
                status=status,
            )
        )
        db.commit()


def _seed_record(
    user_id: str, topic: str, days_ago: int = 1
) -> str:
    record_id = uuid.uuid4().hex
    with session_scope() as db:
        db.add(
            QuizRecord(
                id=record_id,
                user_id=user_id,
                topic=topic,
                created_at=datetime.utcnow() - timedelta(days=days_ago),
            )
        )
        db.commit()
    return record_id


def _seed_mistake(
    user_id: str, point: str, *, mastered: bool = False
) -> None:
    record_id = _seed_record(user_id, "错题来源")
    with session_scope() as db:
        db.add(
            MistakeItem(
                id=uuid.uuid4().hex,
                user_id=user_id,
                record_id=record_id,
                question_id=uuid.uuid4().hex,
                knowledge_point=point,
                mastered=mastered,
            )
        )
        db.commit()


def _build(user_id: str, **kwargs) -> dict:
    with session_scope() as db:
        return recommendation_service.build_topic_recommendations(
            db, user_id, **kwargs
        )


def test_kb_source_returns_only_knowledge_topics() -> None:
    user_id = _user("rec-kb")
    _seed_doc(user_id, "客服手册.pdf")
    _seed_mistake(user_id, "退款流程")

    data = _build(user_id, source="kb", limit=4, day=date(2026, 12, 6))

    assert data["notice"] is None
    assert data["items"]
    assert all(item["kind"] == "knowledge" for item in data["items"])
    assert data["items"][0]["topic"] == "客服手册"


def test_kb_source_without_documents_returns_notice() -> None:
    data = _build(_user("rec-kb-empty"), source="kb")

    assert data["items"] == []
    assert data["notice"] == "no_knowledge_documents"


def test_web_source_excludes_knowledge_but_keeps_weak_and_daily() -> None:
    user_id = _user("rec-web")
    _seed_doc(user_id, "客服手册.pdf")
    _seed_mistake(user_id, "三次握手")

    data = _build(user_id, source="web", limit=4, day=date(2026, 12, 6))

    kinds = {item["kind"] for item in data["items"]}
    assert "knowledge" not in kinds
    assert "weak_point" in kinds
    assert "daily" in kinds


def test_auto_prioritizes_knowledge_then_weak_then_daily() -> None:
    user_id = _user("rec-auto")
    _seed_doc(user_id, "员工手册.pdf")
    _seed_mistake(user_id, "数据分级")

    data = _build(user_id, source="auto", limit=4, day=date(2026, 12, 6))

    items = data["items"]
    assert len(items) == 4
    assert items[0]["kind"] == "knowledge"
    assert items[1]["kind"] == "weak_point"
    assert items[-1]["kind"] == "daily"
    topics = [item["topic"] for item in items]
    assert len(topics) == len(set(topics))


def test_daily_topics_are_stable_within_a_day_and_change_next_day() -> None:
    user_id = _user("rec-daily")
    first = _build(
        user_id, source="web", limit=4, day=date(2026, 12, 6)
    )
    second = _build(
        user_id, source="web", limit=4, day=date(2026, 12, 6)
    )
    next_day = _build(
        user_id, source="web", limit=4, day=date(2026, 12, 7)
    )

    assert [item["topic"] for item in first["items"]] == [
        item["topic"] for item in second["items"]
    ]
    assert first["items"][0]["topic"] != next_day["items"][0]["topic"]


def test_recent_topics_are_excluded() -> None:
    user_id = _user("rec-recent")
    baseline = _build(
        user_id, source="web", limit=4, day=date(2026, 12, 6)
    )
    repeated = baseline["items"][0]["topic"]
    _seed_record(user_id, repeated, days_ago=1)

    data = _build(user_id, source="web", limit=4, day=date(2026, 12, 6))

    assert repeated not in [item["topic"] for item in data["items"]]


def test_mastered_mistakes_are_not_recommended() -> None:
    user_id = _user("rec-mastered")
    _seed_mistake(user_id, "已掌握知识点", mastered=True)

    data = _build(user_id, source="web", limit=4, day=date(2026, 12, 6))

    topics = [item["topic"] for item in data["items"]]
    assert "已掌握知识点" not in topics


def test_exclude_returns_a_fresh_batch() -> None:
    user_id = _user("rec-refresh")
    baseline = _build(
        user_id, source="web", limit=4, day=date(2026, 12, 6)
    )
    current = [item["topic"] for item in baseline["items"]]

    data = _build(
        user_id,
        source="web",
        limit=4,
        day=date(2026, 12, 6),
        exclude=current,
    )

    assert set(current).isdisjoint({item["topic"] for item in data["items"]})


def test_limit_is_respected() -> None:
    data = _build(
        _user("rec-limit"), source="web", limit=2, day=date(2026, 12, 6)
    )

    assert len(data["items"]) == 2


def test_document_topic_strips_version_and_date_noise() -> None:
    user_id = _user("rec-doc-name")
    _seed_doc(user_id, "2024年员工手册_v2（副本）.pdf")

    data = _build(user_id, source="kb", limit=4, day=date(2026, 12, 6))

    assert data["items"][0]["topic"] == "员工手册"


def test_recommendations_api_returns_items(client: TestClient) -> None:
    headers = auth_headers(client, "rec-api")

    resp = client.get(
        "/api/v1/recommendations/topics?source=auto&limit=3",
        headers=headers,
    )

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert len(data["items"]) <= 3
    for item in data["items"]:
        assert item["topic"]
        assert item["reason"]
        assert item["kind"] in {"knowledge", "weak_point", "daily"}
        assert item["source"] in {"kb", "web"}


def test_recommendations_api_requires_auth(client: TestClient) -> None:
    resp = client.get("/api/v1/recommendations/topics")

    assert resp.status_code == 401


def test_recommendations_api_supports_exclude(client: TestClient) -> None:
    headers = auth_headers(client, "rec-api-refresh")
    first = client.get(
        "/api/v1/recommendations/topics?source=web&limit=4", headers=headers
    ).json()["data"]["items"]
    current = [item["topic"] for item in first]

    resp = client.get(
        "/api/v1/recommendations/topics",
        params={
            "source": "web",
            "limit": 4,
            "exclude": ",".join(current),
        },
        headers=headers,
    )

    assert resp.status_code == 200
    topics = [item["topic"] for item in resp.json()["data"]["items"]]
    assert set(current).isdisjoint(set(topics))


def test_recommendations_api_kb_without_documents(
    client: TestClient,
) -> None:
    headers = auth_headers(client, "rec-api-kb-empty")

    resp = client.get(
        "/api/v1/recommendations/topics?source=kb", headers=headers
    )

    data = resp.json()["data"]
    assert data["items"] == []
    assert data["notice"] == "no_knowledge_documents"
