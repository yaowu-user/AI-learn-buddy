from __future__ import annotations

import secrets
import string
import time

from app.ai.provider import get_provider
from app.ai.report_ai import generate_report_copy
from app.core.logging import log_event
from app.services import persistence
from app.services.grading import grade_session
from app.services.report_service import build_local_report, merge_ai_copy
from app.store.session_store import SessionStore, get_store

_SHARE_ALPHABET = string.ascii_lowercase + string.digits


def _new_share_id(store: SessionStore) -> str:
    for _ in range(10):
        share_id = "".join(secrets.choice(_SHARE_ALPHABET) for _ in range(8))
        if store.get_by_share(share_id) is None:
            return share_id
    return secrets.token_hex(6)


async def run_report_job(session_id: str) -> None:
    store = get_store()
    session = store.get(session_id)
    if session is None:
        return

    with store.lock:
        session.status = "reporting"
        session.report_status = "generating"
        session.reporting_started_at = time.time()
        session.updated_at = time.time()

    stats = grade_session(session)
    with store.lock:
        session.local_stats = stats

    provider = get_provider(force_mock=session.force_mock)
    ai_copy = await generate_report_copy(session, stats, provider)

    if ai_copy is None:
        # 降级：保留本地统计版报告，前端仍可展示完整分数与错题诊断
        with store.lock:
            session.status = "report_failed"
            session.report_status = "failed"
            session.reporting_started_at = None
            session.updated_at = time.time()
        persistence.sync_record(session)
        log_event(
            "report_degraded",
            session_id=session.id,
            client_id=session.client_id,
            score=stats["score"],
        )
        return

    report = merge_ai_copy(build_local_report(session, stats), ai_copy)
    share_id = _new_share_id(store)

    with store.lock:
        session.report = report
        session.report_status = "ready"
        session.status = "done"
        session.reporting_started_at = None
        session.updated_at = time.time()
    store.bind_share(session, share_id)
    persistence.sync_record(session)
    persistence.sync_mistakes(session, stats)

    if session.practice and session.practice_points:
        perfect = [
            point["name"]
            for point in stats.get("knowledge_points", [])
            if point.get("mastery") == 1 and point["name"] in session.practice_points
        ]
        if perfect:
            persistence.mark_practice_mastery(session, perfect)

    log_event(
        "report_generated",
        session_id=session.id,
        client_id=session.client_id,
        score=stats["score"],
        share_id=share_id,
    )
