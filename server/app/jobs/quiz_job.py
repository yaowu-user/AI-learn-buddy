from __future__ import annotations

import asyncio
import time
import uuid

from app.ai.provider import MockProvider, ProviderError, get_provider
from app.ai.quiz_ai import (
    QuizGenResult,
    TopicUnverifiable,
    generate_grounded_quiz,
    generate_quiz,
)
from app.ai.retrieval.agent import run_research
from app.ai.retrieval.input import resolve_locale
from app.ai.retrieval.knowledge import (
    KnowledgeEmptyError,
    KnowledgeSearchError,
)
from app.ai.retrieval.tavily_tools import RetrievalConfigError, RetrievalError
from app.ai.topic_resolver import TopicResolveError, resolve_topic
from app.ai.validator import GroundingRefused, QuizValidationError
from app.core.config import settings
from app.core.logging import log_event
from app.services import persistence
from app.store.session_store import Session, SessionStore, get_store


_TITLE_SEPARATORS = (" - ", " | ", " — ", " – ", " · ", "｜")


def _clean_page_title(title: str, fallback: str) -> str:
    """去掉网页标题里的站点后缀，避免把站点名带进出题主题。"""
    text = (title or "").strip()
    for separator in _TITLE_SEPARATORS:
        if separator in text:
            text = text.split(separator)[0].strip()
            break
    if len(text) > 60:
        text = text[:60].rstrip()
    return text or fallback


async def run_quiz_job(session_id: str) -> None:
    store = get_store()
    session = store.get(session_id)
    if session is None:
        return

    grounded = settings.grounding_enabled and (
        settings.search_enabled or (session.source_mode or "auto") == "kb"
    )
    started = time.time()
    with store.lock:
        session.status = "resolving" if grounded else "generating"
        session.stage = "resolving" if grounded else "generating"
        session.active_started_at = started
        session.generating_started_at = started
        session.error = None
        session.error_message = None
        session.updated_at = started

    provider = get_provider(force_mock=session.force_mock)

    if not grounded:
        # 显式降级：允许在关闭检索时出题，但必须标记为「未联网核实」
        await _run_legacy(session, provider, store)
        return

    await _run_grounded(session, provider, store)


async def _run_grounded(
    session: Session,
    provider,
    store: SessionStore,
) -> None:
    total = session.question_count

    # ---------- 1. 主题解析（网页输入直接用链接作为检索目标） ----------
    input_type = session.input_type or "keyword"
    source_url = session.source_url
    canonical = session.confirmed_topic or (session.topic if input_type == "url" else None)
    domain = session.confirmed_domain or ("网页内容" if input_type == "url" else "")
    resolution_dict = session.topic_resolution

    if not canonical:
        try:
            resolution, _ = await resolve_topic(provider, session.topic)
        except (TopicResolveError, ProviderError) as exc:
            _fail(
                store,
                session,
                code="topic_resolve_failed",
                message=str(exc)[:200] or "主题解析失败，请重试",
                suggestions=["重试一次", "换一种更具体的说法"],
                stage="resolving",
            )
            log_event(
                "topic_resolve_failed",
                session_id=session.id,
                client_id=session.client_id,
                topic=session.topic,
                error=str(exc)[:200],
            )
            persistence.sync_record(session)
            return

        resolution_dict = resolution.to_dict()
        canonical = resolution.canonical_topic
        domain = resolution.domain
        with store.lock:
            session.topic_resolution = resolution_dict
            session.updated_at = time.time()

        log_event(
            "topic_resolved",
            session_id=session.id,
            client_id=session.client_id,
            canonical_topic=canonical,
            domain=domain,
            confidence=resolution.confidence,
            needs_confirm=resolution.requires_confirmation(),
        )

        if resolution.requires_confirmation():
            with store.lock:
                session.status = "need_confirm"
                session.stage = "resolving"
                session.active_started_at = None
                session.generating_started_at = None
                session.progress_done = 0
                session.updated_at = time.time()
            persistence.sync_record(session)
            return

    canonical = canonical or session.topic
    domain = domain or "综合知识"
    stage_detail = "正在读取网页" if input_type == "url" else "正在检索资料"
    with store.lock:
        session.stage = "retrieving"
        session.status = "retrieving"
        session.stage_detail = stage_detail
        session.updated_at = time.time()

    # ---------- 2. 检索取证（Agent 或确定性兜底） ----------
    source_mode = session.source_mode or "auto"
    knowledge_user_id: str | None = None
    if source_mode in {"auto", "kb"}:
        knowledge_user_id = persistence.ensure_user_id(session.client_id)
        if knowledge_user_id and source_mode == "auto":
            # 没有可用文档时保持原有联网链路，避免空知识库影响老流程
            from app.db.base import session_scope
            from app.services import knowledge_service

            with session_scope() as db:
                if (
                    knowledge_service.count_ready_documents(
                        db, knowledge_user_id
                    )
                    == 0
                ):
                    knowledge_user_id = None
    if source_mode == "kb" and not knowledge_user_id:
        _fail(
            store,
            session,
            code="knowledge_unavailable",
            message="知识库暂不可用，请稍后再试",
            suggestions=["重新登录后再试", "或切换到智能选择"],
            stage="retrieving",
        )
        persistence.sync_record(session)
        return

    search_started = time.time()
    try:
        outcome = await run_research(
            topic=session.topic if input_type == "url" else canonical,
            domain=domain,
            input_type=input_type,
            source_url=source_url,
            locale=resolve_locale(client_locale=session.locale),
            force_mock=session.force_mock,
            session_id=session.id,
            client_id=session.client_id,
            knowledge_user_id=knowledge_user_id,
            source_mode=source_mode,
        )
    except KnowledgeEmptyError as exc:
        _fail(
            store,
            session,
            code="knowledge_empty",
            message=str(exc)[:200],
            suggestions=exc.suggestions,
            stage="retrieving",
        )
        log_event(
            "knowledge_search_failed",
            session_id=session.id,
            client_id=session.client_id,
            source_mode=source_mode,
            error=str(exc)[:200],
        )
        persistence.sync_record(session)
        return
    except KnowledgeSearchError as exc:
        _fail(
            store,
            session,
            code="knowledge_failed",
            message=str(exc)[:200] or "知识库检索失败，请重试",
            suggestions=["检查知识库配置后重试", "换一种说法再试"],
            stage="retrieving",
        )
        log_event(
            "knowledge_search_failed",
            session_id=session.id,
            client_id=session.client_id,
            source_mode=source_mode,
            error=str(exc)[:200],
        )
        persistence.sync_record(session)
        return
    except RetrievalConfigError as exc:
        _fail(
            store,
            session,
            code="search_config_error",
            message=str(exc),
            suggestions=[
                "配置 TAVILY_API_KEY 或 BOCHA_API_KEY 后重试",
                "或在开发环境使用 Mock 模式",
            ],
            stage="retrieving",
        )
        log_event(
            "search_failed",
            session_id=session.id,
            client_id=session.client_id,
            canonical_topic=canonical,
            error=str(exc)[:200],
        )
        persistence.sync_record(session)
        return
    except RetrievalError as exc:
        _fail(
            store,
            session,
            code="search_failed",
            message=str(exc),
            suggestions=["稍后重试", "换一种说法再试"],
            stage="retrieving",
        )
        log_event(
            "search_failed",
            session_id=session.id,
            client_id=session.client_id,
            canonical_topic=canonical,
            error=str(exc)[:200],
            search_latency_ms=int((time.time() - search_started) * 1000),
        )
        persistence.sync_record(session)
        return
    except Exception as exc:  # noqa: BLE001 - 检索异常必须有明确出口
        _fail(
            store,
            session,
            code="search_failed",
            message=str(exc)[:200] or "检索失败，请重试",
            suggestions=["稍后重试", "换一种说法再试"],
            stage="retrieving",
        )
        log_event(
            "search_failed",
            session_id=session.id,
            client_id=session.client_id,
            canonical_topic=canonical,
            error=str(exc)[:200],
        )
        persistence.sync_record(session)
        return

    evidence = outcome.evidence
    if input_type == "url":
        extracted = next(
            (item for item in evidence.items if item.source_type == "extract"), None
        )
        if extracted and extracted.title:
            canonical = _clean_page_title(extracted.title, canonical)
    search_latency_ms = int((time.time() - search_started) * 1000)
    with store.lock:
        session.evidence = evidence.to_dicts()
        session.as_of = evidence.as_of
        session.freshness = evidence.freshness
        session.retrieval_plan = outcome.plan
        session.tool_trace = outcome.tool_trace
        session.knowledge_used = outcome.knowledge_used
        session.updated_at = time.time()

    log_event(
        "search_completed",
        session_id=session.id,
        client_id=session.client_id,
        canonical_topic=canonical,
        domain=domain,
        input_type=input_type,
        source_mode=source_mode,
        knowledge_used=outcome.knowledge_used,
        search_provider=outcome.provider,
        tool_calls=outcome.tool_calls,
        fallback_used=outcome.fallback_used,
        source_count=len(evidence.items),
        extract_count=sum(
            1 for item in evidence.items if item.source_type == "extract"
        ),
        as_of=evidence.as_of,
        freshness=evidence.freshness,
        search_latency_ms=search_latency_ms,
    )

    if not evidence.items:
        _reject(
            store,
            session,
            message="没有检索到与该主题相关的可靠资料",
            suggestions=[
                "换一种更常见的说法",
                "补充更具体的背景信息",
                "稍后再试",
            ],
        )
        log_event(
            "topic_rejected",
            session_id=session.id,
            client_id=session.client_id,
            canonical_topic=canonical,
            domain=domain,
            source_count=0,
        )
        persistence.sync_record(session)
        return

    # ---------- 3. 证据约束出题 + 事实核对 ----------
    with store.lock:
        session.stage = "generating"
        session.status = "generating"
        session.stage_detail = "正在基于资料命题"
        session.updated_at = time.time()

    generated = await _generate_with_progress(
        session=session,
        store=store,
        provider=provider,
        canonical=canonical,
        domain=domain,
        evidence=evidence,
        resolution_dict=resolution_dict,
    )
    if generated is None:
        return

    # ---------- 4. 落库 ----------
    questions = []
    for seq, question in enumerate(generated.questions, start=1):
        item = dict(question)
        item["id"] = uuid.uuid4().hex
        item["seq"] = seq
        questions.append(item)

    with store.lock:
        session.questions = questions
        session.title = generated.title
        session.knowledge_points = generated.knowledge_points
        session.progress_done = len(questions)
        session.progress_total = len(questions)
        session.status = "ready"
        session.stage = "done"
        session.stage_detail = "出题完成"
        session.as_of = generated.as_of or evidence.as_of
        session.freshness = generated.freshness or evidence.freshness
        session.dropped_count = generated.dropped_count
        session.error = None
        session.error_message = None
        session.active_started_at = None
        session.generating_started_at = None
        session.updated_at = time.time()

    persistence.sync_record(session)

    log_event(
        "grounded_generate",
        session_id=session.id,
        client_id=session.client_id,
        canonical_topic=canonical,
        domain=domain,
        question_count=len(questions),
        source_count=len(evidence.items),
        as_of=session.as_of,
        attempts=generated.attempts,
        model=generated.model,
        prompt_version=generated.prompt_version,
        input_tokens=generated.input_tokens,
        output_tokens=generated.output_tokens,
    )
    log_event(
        "fact_check",
        session_id=session.id,
        client_id=session.client_id,
        canonical_topic=canonical,
        domain=domain,
        dropped_count=generated.dropped_count,
        source_count=len(evidence.items),
        as_of=session.as_of,
    )
    if generated.dropped_count:
        log_event(
            "question_dropped",
            session_id=session.id,
            client_id=session.client_id,
            canonical_topic=canonical,
            dropped_count=generated.dropped_count,
        )


async def _generate_with_progress(
    *,
    session: Session,
    store: SessionStore,
    provider,
    canonical: str,
    domain: str,
    evidence,
    resolution_dict: dict | None,
) -> QuizGenResult | None:
    try:
        generated = await generate_grounded_quiz(
            topic=canonical,
            domain=domain,
            count=session.question_count,
            difficulty=session.difficulty,
            question_types=session.question_types,
            provider=provider,
            evidence=evidence,
            topic_brief=resolution_dict,
        )
        return generated
    except TopicUnverifiable as exc:
        _reject(
            store,
            session,
            message=exc.reason,
            suggestions=exc.suggestions,
            code=exc.code,
        )
        log_event(
            "topic_rejected",
            session_id=session.id,
            client_id=session.client_id,
            canonical_topic=canonical,
            domain=domain,
            source_count=len(evidence.items),
            dropped_count=session.dropped_count,
            reason=exc.reason[:200],
        )
    except GroundingRefused as exc:
        _reject(
            store,
            session,
            message=exc.reason,
            suggestions=exc.suggestions or ["换一种说法再试", "补充资料后再试"],
        )
        log_event(
            "topic_rejected",
            session_id=session.id,
            client_id=session.client_id,
            canonical_topic=canonical,
            domain=domain,
            source_count=len(evidence.items),
            reason=exc.reason[:200],
        )
    except QuizValidationError as exc:
        _fail(
            store,
            session,
            code="generation_invalid",
            message="；".join(exc.errors)[:200] or "题目校验未通过",
            suggestions=["重试一次", "减少题目数量后再试"],
            stage="generating",
        )
        log_event(
            "question_generation_failed",
            session_id=session.id,
            client_id=session.client_id,
            canonical_topic=canonical,
            error="；".join(exc.errors)[:200],
        )
    except ProviderError as exc:
        _fail(
            store,
            session,
            code="ai_failed",
            message=str(exc)[:200] or "AI 生成失败，请重试",
            suggestions=["重试一次"],
            stage="verifying",
        )
        log_event(
            "question_generation_failed",
            session_id=session.id,
            client_id=session.client_id,
            canonical_topic=canonical,
            error=str(exc)[:200],
        )
    persistence.sync_record(session)
    return None


async def _run_legacy(session: Session, provider, store: SessionStore) -> None:
    with store.lock:
        session.ungrounded = True
        session.stage = "generating"
        session.updated_at = time.time()

    total = session.question_count
    if isinstance(provider, MockProvider):
        for done in range(1, total + 1):
            await asyncio.sleep(settings.mock_step_delay_seconds)
            with store.lock:
                session.progress_done = done
                session.progress_total = total
                session.updated_at = time.time()

    try:
        generated = await generate_quiz(
            topic=session.topic,
            count=total,
            difficulty=session.difficulty,
            question_types=session.question_types,
            provider=provider,
        )
        questions = []
        for seq, question in enumerate(generated.questions, start=1):
            item = dict(question)
            item["id"] = uuid.uuid4().hex
            item["seq"] = seq
            questions.append(item)

        with store.lock:
            session.questions = questions
            session.title = generated.title
            session.knowledge_points = generated.knowledge_points
            session.progress_done = len(questions)
            session.progress_total = len(questions)
            session.status = "ready"
            session.stage = "done"
            session.generating_started_at = None
            session.active_started_at = None
            session.error_message = None
            session.updated_at = time.time()

        persistence.sync_record(session)

        log_event(
            "question_generated",
            session_id=session.id,
            client_id=session.client_id,
            topic=session.topic,
            question_count=len(questions),
            attempts=generated.attempts,
            model=generated.model,
            prompt_version=generated.prompt_version,
            input_tokens=generated.input_tokens,
            output_tokens=generated.output_tokens,
            ungrounded=True,
        )
    except Exception as exc:  # noqa: BLE001 - 任何失败都要有出口
        _fail(
            store,
            session,
            code="ai_failed",
            message=str(exc)[:200] or "出题失败，请重试",
            suggestions=["重试一次"],
            stage="generating",
        )
        persistence.sync_record(session)
        log_event(
            "question_generation_failed",
            session_id=session.id,
            client_id=session.client_id,
            topic=session.topic,
            error=str(exc)[:200],
        )


def _fail(
    store: SessionStore,
    session: Session,
    *,
    code: str,
    message: str,
    suggestions: list[str],
    stage: str,
) -> None:
    with store.lock:
        session.status = "failed"
        session.stage = stage
        session.error = {
            "code": code,
            "message": message,
            "suggestions": suggestions,
        }
        session.error_message = message
        session.active_started_at = None
        session.generating_started_at = None
        session.updated_at = time.time()


def _reject(
    store: SessionStore,
    session: Session,
    *,
    message: str,
    suggestions: list[str],
    code: str = "topic_unverifiable",
) -> None:
    with store.lock:
        session.status = "unverifiable"
        session.stage = "verifying"
        session.error = {
            "code": code,
            "message": message,
            "suggestions": suggestions,
        }
        session.error_message = message
        session.questions = []
        session.progress_done = 0
        session.active_started_at = None
        session.generating_started_at = None
        session.updated_at = time.time()
