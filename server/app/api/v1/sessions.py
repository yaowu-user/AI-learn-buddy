from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Request

from app.ai.retrieval.input import InvalidInputError
from app.api.deps import client_ip, get_client_id
from app.api.envelope import respond
from app.core.config import settings
from app.core.errors import bad_request
from app.core.ratelimit import limiter
from app.jobs.quiz_job import run_quiz_job
from app.jobs.report_job import run_report_job
from app.schemas.api import AnswersRequest, ConfirmSessionRequest, CreateSessionRequest
from app.services import quiz_service

router = APIRouter()


@router.post("/sessions")
def create_session(
    payload: CreateSessionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    mock: bool = False,
    client_id: str = Depends(get_client_id),
):
    limiter.hit_ip(client_ip(request), settings.ip_rate_limit_per_minute)

    reusable = quiz_service.find_reusable(
        client_id,
        payload.topic,
        question_count=payload.question_count,
        difficulty=payload.difficulty,
        question_types=payload.question_types,
        source=payload.source,
    )
    if reusable is not None:
        return respond(
            request,
            {"session_id": reusable.id, "status": reusable.status},
            200,
        )

    limiter.hit_daily(client_id, "generate", settings.daily_quota_generate)
    try:
        session = quiz_service.create_session(
            client_id,
            payload,
            force_mock=mock,
            accept_language=request.headers.get("accept-language"),
            client_locale=payload.locale,
        )
    except InvalidInputError as exc:
        raise bad_request(str(exc)) from exc
    background_tasks.add_task(run_quiz_job, session.id)

    return respond(
        request,
        {"session_id": session.id, "status": session.status},
        201,
    )


@router.get("/sessions/{session_id}")
def get_session(
    session_id: str,
    request: Request,
    client_id: str = Depends(get_client_id),
):
    session = quiz_service.get_owned(session_id, client_id)
    return respond(request, quiz_service.session_view(session))


@router.post("/sessions/{session_id}/confirm")
def confirm_session(
    session_id: str,
    payload: ConfirmSessionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    client_id: str = Depends(get_client_id),
):
    session = quiz_service.get_owned(session_id, client_id)
    try:
        quiz_service.confirm_session(
            session,
            choice=payload.choice,
            topic=payload.topic,
            domain=payload.domain,
        )
    except InvalidInputError as exc:
        raise bad_request(str(exc)) from exc
    background_tasks.add_task(run_quiz_job, session.id)
    return respond(request, {"session_id": session.id, "status": "retrieving"}, 202)


@router.post("/sessions/{session_id}/answers")
def submit_answers(
    session_id: str,
    payload: AnswersRequest,
    request: Request,
    client_id: str = Depends(get_client_id),
):
    session = quiz_service.get_owned(session_id, client_id)
    received = quiz_service.record_answers(
        session, [item.model_dump() for item in payload.answers]
    )
    return respond(request, {"received": received})


@router.post("/sessions/{session_id}/submit")
def submit_session(
    session_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    client_id: str = Depends(get_client_id),
):
    session = quiz_service.get_owned(session_id, client_id)

    if session.report_status in {"generating", "ready"}:
        return respond(request, {"report_status": session.report_status}, 202)

    if session.report_status == "failed":
        limiter.hit_daily(client_id, "report", settings.daily_quota_report)
        quiz_service.mark_submitted(session)
        background_tasks.add_task(run_report_job, session.id)
        return respond(request, {"report_status": "generating"}, 202)

    quiz_service.ensure_submittable(session)
    limiter.hit_daily(client_id, "report", settings.daily_quota_report)
    quiz_service.mark_submitted(session)
    background_tasks.add_task(run_report_job, session.id)

    return respond(request, {"report_status": "generating"}, 202)


@router.get("/sessions/{session_id}/report")
def get_report(
    session_id: str,
    request: Request,
    client_id: str = Depends(get_client_id),
):
    session = quiz_service.get_owned(session_id, client_id)
    return respond(request, quiz_service.report_view(session))
