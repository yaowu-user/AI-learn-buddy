from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_client_id
from app.api.envelope import respond
from app.core.errors import not_found
from app.core.logging import log_event
from app.schemas.api import FeedbackRequest
from app.store.session_store import get_store

router = APIRouter()


@router.post("/questions/{question_id}/feedback")
def create_feedback(
    question_id: str,
    payload: FeedbackRequest,
    request: Request,
    client_id: str = Depends(get_client_id),
):
    found = get_store().find_question(question_id)
    if found is None or found[0].client_id != client_id:
        raise not_found("题目不存在或已过期")
    session, question = found
    log_event(
        "feedback_created",
        session_id=session.id,
        client_id=client_id,
        question_id=question_id,
        knowledge_point=question.get("knowledge_point"),
        feedback_type=payload.type,
        comment=payload.comment,
    )
    return respond(request, {"received": True})
