from __future__ import annotations

import time

from app.store.session_store import Session, SessionStore


def _create(store: SessionStore, client_id: str = "c1", topic: str = "TCP 三次握手") -> Session:
    return store.create(
        client_id=client_id,
        topic=topic,
        difficulty="normal",
        question_count=8,
    )


def test_create_and_get() -> None:
    store = SessionStore(ttl_hours=24, max_count=10)
    session = _create(store)

    assert store.get(session.id) is session
    assert session.status == "queued"
    assert session.progress_total == 8
    assert session.expires_at > time.time()


def test_expired_session_is_removed() -> None:
    store = SessionStore(ttl_hours=24, max_count=10)
    session = _create(store)
    session.expires_at = time.time() - 1

    assert store.get(session.id) is None
    assert store.count() == 0


def test_capacity_evicts_oldest() -> None:
    store = SessionStore(ttl_hours=24, max_count=2)
    first = _create(store, topic="主题一")
    first.created_at = time.time() - 30
    second = _create(store, topic="主题二")
    third = _create(store, topic="主题三")

    assert store.get(first.id) is None
    assert store.get(second.id) is not None
    assert store.get(third.id) is not None
    assert store.count() == 2


def test_stuck_generating_turns_failed() -> None:
    store = SessionStore(ttl_hours=24, max_count=10)
    session = _create(store)
    session.status = "generating"
    session.generating_started_at = time.time() - 121

    got = store.get(session.id)

    assert got is not None
    assert got.status == "failed"
    assert got.error_message


def test_find_recent_by_client_and_topic() -> None:
    store = SessionStore(ttl_hours=24, max_count=10)
    session = _create(store, client_id="c1", topic="TCP 三次握手")

    assert store.find_recent("c1", "tcp三次握手", within_seconds=60) is session
    assert store.find_recent("c2", "tcp三次握手", within_seconds=60) is None
    assert store.find_recent("c1", "光合作用", within_seconds=60) is None


def test_share_id_mapping() -> None:
    store = SessionStore(ttl_hours=24, max_count=10)
    session = _create(store)

    store.bind_share(session, "abcd1234")

    assert session.share_id == "abcd1234"
    assert store.get_by_share("abcd1234") is session
    assert store.get_by_share("not-exist") is None


def test_clear() -> None:
    store = SessionStore(ttl_hours=24, max_count=10)
    _create(store)
    store.clear()

    assert store.count() == 0


def test_grounded_fields_have_defaults() -> None:
    store = SessionStore(ttl_hours=24, max_count=10)
    session = _create(store)

    assert session.stage == ""
    assert session.topic_resolution is None
    assert session.evidence == []
    assert session.as_of is None
    assert session.dropped_count == 0
    assert session.error is None
    assert session.ungrounded is False
    assert session.input_type == "keyword"
    assert session.source_url is None
    assert session.locale == "global"
    assert session.retrieval_plan is None
    assert session.tool_trace == []


def test_stuck_grounded_states_turn_failed() -> None:
    for status in ("resolving", "retrieving", "searching", "verifying"):
        store = SessionStore(ttl_hours=24, max_count=10)
        session = _create(store)
        session.status = status
        session.stage = status
        session.active_started_at = time.time() - 121

        got = store.get(session.id)

        assert got is not None
        assert got.status == "failed"
        assert got.error["code"] == "generation_timeout"


def test_find_recent_excludes_unverifiable() -> None:
    store = SessionStore(ttl_hours=24, max_count=10)
    session = _create(store)
    session.status = "unverifiable"

    assert store.find_recent("c1", "tcp三次握手", within_seconds=60) is None
