from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.envelope import respond
from app.core.errors import not_found
from app.services import persistence
from app.store.session_store import get_store

router = APIRouter()


@router.get("/reports/share/{share_id}")
def get_shared_report(share_id: str, request: Request):
    session = get_store().get_by_share(share_id)
    if session is not None and session.report is not None and session.report_status == "ready":
        return respond(
            request,
            {
                "share_id": share_id,
                "topic": session.topic,
                "title": session.title,
                "report": session.report,
            },
        )

    record = persistence.get_shared_record(share_id)
    if record is not None and record.report is not None:
        return respond(
            request,
            {
                "share_id": share_id,
                "topic": record.topic,
                "title": record.title,
                "report": record.report,
            },
        )

    raise not_found("分享报告不存在或已过期")
