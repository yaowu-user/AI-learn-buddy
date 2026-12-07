from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

from app.ai.evidence import EvidencePack, build_evidence_pack
from app.ai.prompts.research_v1 import build_research_prompt
from app.ai.retrieval.input import (
    LocaleInfo,
    RetrievalPlan,
    plan_retrieval,
)
from app.ai.retrieval.knowledge import (
    KnowledgeEmptyError,
    KnowledgeSearchError,
    search_knowledge,
)
from app.ai.retrieval.mock_tools import MockTavilyToolkit
from app.ai.retrieval.tavily_tools import (
    TOOL_EXTRACT,
    TOOL_SEARCH_DEEP,
    TOOL_SEARCH_LOCAL,
    TOOL_SEARCH_QUICK,
    RetrievalConfigError,
    RetrievalError,
    TavilyToolkit,
    _word_query,
)
from app.ai.search import SearchResult, get_search_provider
from app.core.config import settings
from app.core.logging import log_event

_CJK = re.compile(r"[\u4e00-\u9fff]")


@dataclass
class ResearchOutcome:
    evidence: EvidencePack
    plan: dict
    tool_trace: list[dict] = field(default_factory=list)
    provider: str = "tavily"
    fallback_used: bool = False
    tool_calls: int = 0
    knowledge_used: bool = False


def resolve_search_provider(*, force_mock: bool = False) -> str:
    """解析实际使用的检索供应商：mock / tavily / bocha。"""
    if force_mock or settings.use_mock:
        return "mock"
    mode = (settings.search_provider or "auto").strip().lower()
    if mode not in {"auto", "tavily", "bocha"}:
        mode = "auto"
    if mode == "bocha":
        return "bocha"
    if not settings.tavily_api_key.strip():
        if mode == "tavily":
            raise RetrievalConfigError(
                "未配置 TAVILY_API_KEY，无法执行联网检索"
            )
        return "bocha"
    return "tavily"


def build_chat_model():
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=settings.deepseek_model,
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        temperature=0,
        timeout=settings.retrieval_timeout_seconds,
        max_retries=1,
    )


def build_research_agent(
    model,
    toolkit: TavilyToolkit,
    *,
    topic: str = "",
    domain: str = "",
    input_type: str = "keyword",
    locale: str = "",
    plan: dict | None = None,
    knowledge_available: bool = False,
):
    from langchain.agents import create_agent

    system, _user = build_research_prompt(
        topic=topic,
        domain=domain,
        input_type=input_type,
        locale=locale,
        plan=plan or {},
        knowledge_available=knowledge_available,
    )
    return create_agent(
        model=model,
        tools=toolkit.langchain_tools,
        system_prompt=system,
    )


def _has_cjk(text: str) -> bool:
    return bool(_CJK.search(text))


def _url_key(url: str) -> str:
    parsed = urlparse((url or "").strip())
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/")
    return f"{host}{path}"


def _host_of(url: str) -> str:
    host = urlparse((url or "").strip()).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _focus_url_results(
    results: list[SearchResult], source_url: str | None
) -> list[SearchResult]:
    """网页输入优先只用该页全文，避免补充搜索的噪声干扰出题。"""
    if not source_url:
        return results
    key = _url_key(source_url)
    host = _host_of(source_url)
    extracts = [
        result
        for result in results
        if result.source_type == "extract"
        and len((result.content or "").strip()) >= 300
    ]
    primary = [result for result in extracts if _url_key(result.url) == key]
    if not primary:
        # 允许重定向导致 scheme/www/路径变化，仍以同站全文为准
        primary = [result for result in extracts if _host_of(result.url) == host]
    if not primary:
        return results
    primary.sort(key=lambda result: len(result.content or ""), reverse=True)
    return primary[:1]


def _new_toolkit(mode: str, knowledge_search=None) -> TavilyToolkit:
    if mode == "mock":
        return MockTavilyToolkit()
    return TavilyToolkit(knowledge_search=knowledge_search)


async def _safe_execute(
    toolkit: TavilyToolkit, name: str, args: dict
) -> list[SearchResult]:
    try:
        return await toolkit.execute(name, args)
    except RetrievalError:
        return []


async def _deterministic_retrieve(
    toolkit: TavilyToolkit,
    *,
    plan: RetrievalPlan,
    topic: str,
    source_url: str | None,
) -> None:
    """模型不可用时的确定性检索：URL 先提取，关键词先 quick/deep，再补本地搜索。"""
    if plan.input_type == "url" and source_url:
        await _safe_execute(
            toolkit,
            TOOL_EXTRACT,
            {"urls": [source_url], "extract_depth": "advanced", "query": topic},
        )
        if not any(source.source_type == "extract" for source in toolkit.sources):
            await _safe_execute(
                toolkit,
                TOOL_SEARCH_QUICK,
                {"query": _word_query(source_url)},
            )
        return

    first = TOOL_SEARCH_DEEP if plan.complex_topic else TOOL_SEARCH_QUICK
    await _safe_execute(toolkit, first, {"query": topic})
    if len(toolkit.sources) < 3 and toolkit.budget.can_call():
        await _safe_execute(
            toolkit,
            TOOL_SEARCH_LOCAL,
            {
                "query": topic,
                "max_results": max(4, settings.search_count),
                "country": plan.country or settings.tavily_default_country,
                "language": plan.language or settings.tavily_default_language,
                "search_depth": "advanced" if plan.complex_topic else "basic",
            },
        )


async def _supplement_extract(
    toolkit: TavilyToolkit, *, topic: str
) -> None:
    urls = [
        source.url
        for source in toolkit.sources
        if source.source_type == "search" and source.url.startswith(("http://", "https://"))
    ][:2]
    if not urls or not toolkit.budget.can_call():
        return
    await _safe_execute(
        toolkit,
        TOOL_EXTRACT,
        {"urls": urls, "extract_depth": "advanced", "query": topic},
    )


async def _run_agent(
    toolkit: TavilyToolkit,
    *,
    plan: RetrievalPlan,
    topic: str,
    domain: str,
    input_type: str,
    source_url: str | None,
    locale: LocaleInfo,
    knowledge_available: bool = False,
) -> bool:
    try:
        model = build_chat_model()
        _system, user = build_research_prompt(
            topic=topic,
            domain=domain,
            input_type=input_type,
            locale=locale.code,
            plan=plan.to_dict(),
            knowledge_available=knowledge_available,
        )
        agent = build_research_agent(
            model,
            toolkit,
            topic=topic,
            domain=domain,
            input_type=input_type,
            locale=locale.code,
            plan=plan.to_dict(),
            knowledge_available=knowledge_available,
        )
        await asyncio.wait_for(
            agent.ainvoke(
                {"messages": [{"role": "user", "content": user}]},
                config={"recursion_limit": 12},
            ),
            timeout=max(1.0, settings.retrieval_timeout_seconds),
        )
    except Exception:  # noqa: BLE001 - 模型/工具异常统一走重试与兜底
        return toolkit.successful_calls > 0
    return toolkit.successful_calls > 0


async def _bocha_search(topic: str) -> list[SearchResult]:
    try:
        provider = get_search_provider(force_mock=False)
        return await provider.search(
            topic,
            count=settings.search_count,
            freshness=settings.search_freshness,
        )
    except Exception:  # noqa: BLE001 - 兜底失败不覆盖上游结果
        return []


def _trace_dicts(toolkit: TavilyToolkit | None) -> list[dict]:
    return [trace.to_dict() for trace in toolkit.traces] if toolkit else []


async def run_research(
    *,
    topic: str,
    domain: str,
    input_type: str,
    source_url: str | None,
    locale: LocaleInfo,
    force_mock: bool = False,
    session_id: str | None = None,
    client_id: str | None = None,
    knowledge_user_id: str | None = None,
    source_mode: str = "auto",
) -> ResearchOutcome:
    plan = plan_retrieval(
        input_type=input_type,
        topic=topic,
        locale=locale,
        source_url=source_url,
    )
    mode = resolve_search_provider(force_mock=force_mock)
    log_event(
        "retrieval_planned",
        session_id=session_id,
        client_id=client_id,
        input_type=input_type,
        locale=locale.code,
        search_provider=mode,
        preferred_tools=",".join(plan.preferred_tools),
        country=plan.country,
        language=plan.language,
    )

    toolkit: TavilyToolkit | None = None
    bocha_sources: list[SearchResult] = []
    knowledge_results: list[SearchResult] = []
    knowledge_traces: list[dict] = []
    fallback_used = False
    normalized_mode = (
        source_mode if source_mode in {"auto", "web", "kb"} else "auto"
    )

    async def _knowledge(
        query: str,
        top_k: int | None = None,
        *,
        strict: bool,
        trace: bool = True,
    ) -> list[SearchResult]:
        started = time.monotonic()
        results: list[SearchResult] = []
        error: str | None = None
        try:
            if not knowledge_user_id:
                raise KnowledgeEmptyError("知识库暂不可用，请重新登录后再试")
            results = await search_knowledge(
                knowledge_user_id, query, top_k=top_k
            )
        except KnowledgeSearchError as exc:
            error = str(exc)[:200]
            if strict:
                raise
        finally:
            if trace:
                knowledge_traces.append(
                    {
                        "tool": "knowledge_search",
                        "arguments": {"query": query[:120]},
                        "elapsed_ms": int((time.monotonic() - started) * 1000),
                        "result_count": len(results),
                        "error": error,
                    }
                )
        return results

    if normalized_mode == "kb":
        knowledge_results = await _knowledge(topic, strict=True)
        if not knowledge_results:
            raise KnowledgeEmptyError(
                "知识库中没有与该主题相关的内容",
                ["上传更相关的资料后再试", "换一种更具体的说法"],
            )
    else:
        if (
            normalized_mode == "auto"
            and knowledge_user_id
            and mode in {"mock", "bocha"}
        ):
            # 没有可用 Agent 时用确定性策略：知识库命中优先，否则联网
            knowledge_results = await _knowledge(topic, strict=False)

        if knowledge_results:
            pass
        elif mode == "bocha":
            bocha_sources = await _bocha_search(topic)
            fallback_used = True
        else:
            knowledge_search_tool = (
                (
                    lambda query, top_k: _knowledge(
                        query, top_k, strict=False, trace=False
                    )
                )
                if normalized_mode == "auto" and knowledge_user_id
                else None
            )
            toolkit = (
                _new_toolkit(mode, knowledge_search=knowledge_search_tool)
                if knowledge_search_tool is not None
                else _new_toolkit(mode)
            )
            knowledge_available = knowledge_search_tool is not None

            if mode == "tavily":
                used_tools = await _run_agent(
                    toolkit,
                    plan=plan,
                    topic=topic,
                    domain=domain,
                    input_type=input_type,
                    source_url=source_url,
                    locale=locale,
                    knowledge_available=knowledge_available,
                )
                if not used_tools and toolkit.budget.can_call():
                    # 模型没有调用工具或调用失败：重试一次
                    used_tools = await _run_agent(
                        toolkit,
                        plan=plan,
                        topic=topic,
                        domain=domain,
                        input_type=input_type,
                        source_url=source_url,
                        locale=locale,
                        knowledge_available=knowledge_available,
                    )
                if knowledge_available and not toolkit.sources:
                    knowledge_results = await _knowledge(topic, strict=False)
                if not toolkit.sources and not knowledge_results:
                    fallback_used = True
                    await _deterministic_retrieve(
                        toolkit,
                        plan=plan,
                        topic=topic,
                        source_url=source_url,
                    )
                if toolkit.sources:
                    await _supplement_extract(toolkit, topic=topic)

                if (
                    not toolkit.sources
                    and not knowledge_results
                    and input_type == "keyword"
                    and _has_cjk(topic)
                    and (settings.search_provider or "auto").lower() == "auto"
                ):
                    bocha_sources = await _bocha_search(topic)
                    fallback_used = True
            else:
                await _deterministic_retrieve(
                    toolkit,
                    plan=plan,
                    topic=topic,
                    source_url=source_url,
                )

    results: list[SearchResult] = []
    results.extend(knowledge_results)
    if toolkit is not None:
        results.extend(toolkit.sources)
    results.extend(bocha_sources)
    if input_type == "url":
        results = _focus_url_results(results, source_url)

    traces = knowledge_traces + _trace_dicts(toolkit)
    tool_calls = toolkit.budget.calls if toolkit else len(knowledge_traces)
    knowledge_used = any(
        item.source_type == "knowledge" for item in results
    )
    for trace in traces:
        event = "tool_failed" if trace.get("error") else "tool_called"
        log_event(
            event,
            session_id=session_id,
            client_id=client_id,
            tool=trace.get("tool"),
            elapsed_ms=trace.get("elapsed_ms"),
            result_count=trace.get("result_count"),
            error=trace.get("error"),
        )

    error_traces = [trace for trace in traces if trace.get("error")]
    if not results and error_traces:
        # 主检索与兜底都失败：返回可重试错误，而不是无来源出题
        raise RetrievalError(error_traces[-1]["error"])

    evidence = build_evidence_pack(
        results,
        query=topic,
        max_items=max(1, settings.search_count),
    )
    log_event(
        "evidence_merged",
        session_id=session_id,
        client_id=client_id,
        input_type=input_type,
        locale=locale.code,
        source_mode=normalized_mode,
        tool_calls=tool_calls,
        source_count=len(evidence.items),
        knowledge_count=sum(
            1 for item in evidence.items if item.source_type == "knowledge"
        ),
        extract_count=sum(
            1 for item in evidence.items if item.source_type == "extract"
        ),
        as_of=evidence.as_of,
        fallback_used=fallback_used,
        knowledge_used=knowledge_used,
    )

    return ResearchOutcome(
        evidence=evidence,
        plan=plan.to_dict(),
        tool_trace=traces,
        provider="knowledge" if normalized_mode == "kb" else mode,
        fallback_used=fallback_used,
        tool_calls=tool_calls,
        knowledge_used=knowledge_used,
    )
