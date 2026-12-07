from __future__ import annotations

import asyncio
import inspect
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from app.ai.search import SearchError, SearchResult
from app.core.config import settings

TOOL_SEARCH_QUICK = "tavily_search_quick"
TOOL_SEARCH_DEEP = "tavily_search_deep"
TOOL_SEARCH_LOCAL = "tavily_search_local"
TOOL_EXTRACT = "tavily_extract"
TOOL_KNOWLEDGE_SEARCH = "knowledge_search"


class RetrievalError(Exception):
    """检索工具调用失败；可重试或进入兜底。"""


class RetrievalConfigError(RetrievalError):
    """检索配置缺失（如未配置 Tavily Key），属于不可静默降级的问题。"""


class RetrievalBudgetExceeded(RetrievalError):
    """超过工具调用次数或总耗时预算。"""


@dataclass
class ToolTrace:
    tool: str
    arguments: dict
    elapsed_ms: int
    result_count: int
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "tool": self.tool,
            "arguments": self.arguments,
            "elapsed_ms": self.elapsed_ms,
            "result_count": self.result_count,
            "error": self.error,
        }


@dataclass
class ToolBudget:
    max_calls: int = 4
    timeout_seconds: float = 45
    started_at: float = field(default_factory=time.monotonic)
    calls: int = 0

    def remaining_seconds(self) -> float:
        return self.timeout_seconds - (time.monotonic() - self.started_at)

    def can_call(self) -> bool:
        return self.calls < self.max_calls and self.remaining_seconds() > 0

    def begin(self) -> None:
        self.calls += 1


class _SearchQuickInput(BaseModel):
    query: str = Field(description="检索关键词，尽量具体")
    time_range: str | None = Field(default=None, description="day/week/month/year")
    include_domains: list[str] | None = Field(default=None, description="限定站点域名")
    exclude_domains: list[str] | None = Field(default=None, description="排除站点域名")
    topic: str | None = Field(default=None, description="general/news/finance")


class _SearchDeepInput(_SearchQuickInput):
    pass


class _SearchLocalInput(BaseModel):
    query: str = Field(description="检索关键词，尽量具体")
    max_results: int = Field(default=6, ge=1, le=10, description="返回结果条数")
    country: str | None = Field(default=None, description="国家，如 china/united_states")
    language: str | None = Field(default=None, description="语言代码，如 zh/en/ja")
    search_depth: str = Field(default="basic", description="basic 或 advanced")
    time_range: str | None = Field(default=None, description="day/week/month/year")


class _ExtractInput(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=3, description="需要读取全文的网页链接")
    extract_depth: str = Field(default="advanced", description="basic 或 advanced")
    query: str | None = Field(default=None, description="用于提取的可选关键词")


class _KnowledgeSearchInput(BaseModel):
    query: str = Field(description="在用户私有知识库中检索的关键词或问题")
    top_k: int = Field(default=6, ge=1, le=12, description="返回的知识片段数量")


def _site_of(url: str) -> str:
    try:
        return urlparse(url).netloc
    except ValueError:
        return ""


def _guess_title(content: str, url: str) -> str:
    for line in (content or "").splitlines():
        text = line.strip().lstrip("#").strip()
        if text:
            return text[:80]
    return _site_of(url) or url


def _as_payload(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        text = value.strip()
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                return {}
    return {}


def _search_results_from_payload(payload: dict) -> list[SearchResult]:
    items = payload.get("results")
    if not isinstance(items, list):
        return []
    results: list[SearchResult] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        raw = str(item.get("raw_content") or "").strip()
        content = str(item.get("content") or "").strip()
        results.append(
            SearchResult(
                title=str(item.get("title") or "").strip() or _guess_title(raw or content, url),
                url=url,
                summary=content,
                snippet=content[:200],
                site_name=_site_of(url),
                date_published=str(item.get("published_date") or "").strip() or None,
                content=raw,
                source_type="extract" if raw else "search",
            )
        )
    return results


def _extract_results_from_payload(payload: dict) -> list[SearchResult]:
    items = payload.get("results")
    if not isinstance(items, list):
        return []
    results: list[SearchResult] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        content = str(item.get("raw_content") or "").strip()
        if not url.startswith(("http://", "https://")) or not content:
            continue
        results.append(
            SearchResult(
                title=str(item.get("title") or "").strip() or _guess_title(content, url),
                url=url,
                summary=content[:400],
                snippet=content[:200],
                site_name=_site_of(url),
                date_published=str(item.get("published_date") or "").strip() or None,
                content=content,
                source_type="extract",
            )
        )
    return results


def _summarize_for_model(sources: list[SearchResult]) -> str:
    if not sources:
        return "没有检索到可用结果。"
    payload = []
    for source in sources:
        payload.append(
            {
                "title": source.title,
                "url": source.url,
                "summary": (source.content or source.summary or "")[:600],
                "source_type": source.source_type,
                "published_date": source.date_published,
            }
        )
    return json.dumps({"results": payload}, ensure_ascii=False)


class TavilyToolkit:
    """LangChain Tavily 工具封装：预算、缓存、工具轨迹与原始结果收集。"""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        max_calls: int | None = None,
        timeout_seconds: float | None = None,
        cache_ttl_seconds: float | None = None,
        clock=time.monotonic,
        search_quick=None,
        search_deep=None,
        extract_tool=None,
        search_client=None,
        knowledge_search: Callable[[str, int], Any] | None = None,
    ) -> None:
        self._api_key = (
            api_key if api_key is not None else settings.tavily_api_key or ""
        )
        if not self._api_key.strip():
            raise RetrievalConfigError(
                "未配置 TAVILY_API_KEY，无法执行联网检索"
            )
        self._cache_ttl = (
            cache_ttl_seconds
            if cache_ttl_seconds is not None
            else settings.search_cache_ttl_seconds
        )
        self._clock = clock
        self._cache: dict[str, tuple[float, list[SearchResult]]] = {}
        self.budget = ToolBudget(
            max_calls=(
                max_calls if max_calls is not None else settings.retrieval_max_tool_calls
            ),
            timeout_seconds=(
                timeout_seconds
                if timeout_seconds is not None
                else settings.retrieval_timeout_seconds
            ),
        )
        self.traces: list[ToolTrace] = []
        self.sources: list[SearchResult] = []
        self.successful_calls = 0

        self._search_quick = search_quick or self._build_quick()
        self._search_deep = search_deep or self._build_deep()
        self._extract_tool = extract_tool or self._build_extract()
        self._search_client = search_client
        self._knowledge_search = knowledge_search
        self._dispatch: dict[str, Callable[[dict], Any]] = {
            TOOL_SEARCH_QUICK: self._run_quick,
            TOOL_SEARCH_DEEP: self._run_deep,
            TOOL_SEARCH_LOCAL: self._run_local,
            TOOL_EXTRACT: self._run_extract,
        }
        if knowledge_search is not None:
            self._dispatch[TOOL_KNOWLEDGE_SEARCH] = self._run_knowledge
        self._tools = self._build_langchain_tools()

    # ---------- 工具实例化（参数固定项） ----------

    def _build_quick(self):
        from langchain_tavily import TavilySearch
        from langchain_tavily._utilities import TavilySearchAPIWrapper

        return TavilySearch(
            max_results=4,
            search_depth="basic",
            include_answer=False,
            include_raw_content=False,
            api_wrapper=TavilySearchAPIWrapper(tavily_api_key=self._api_key),
        )

    def _build_deep(self):
        from langchain_tavily import TavilySearch
        from langchain_tavily._utilities import TavilySearchAPIWrapper

        return TavilySearch(
            max_results=8,
            search_depth="advanced",
            include_answer=False,
            include_raw_content="markdown",
            chunks_per_source=2,
            api_wrapper=TavilySearchAPIWrapper(tavily_api_key=self._api_key),
        )

    def _build_extract(self):
        from langchain_tavily import TavilyExtract
        from langchain_tavily._utilities import TavilyExtractAPIWrapper

        return TavilyExtract(
            include_images=False,
            apiwrapper=TavilyExtractAPIWrapper(tavily_api_key=self._api_key),
        )

    # ---------- LangChain 工具 ----------

    @property
    def langchain_tools(self) -> list:
        return list(self._tools)

    def _build_langchain_tools(self) -> list:
        from langchain_core.tools import StructuredTool

        specs = [
            (
                TOOL_SEARCH_QUICK,
                "轻量搜索：适合常见、含义明确的概念，返回少量摘要结果。",
                _SearchQuickInput,
                TOOL_SEARCH_QUICK,
            ),
            (
                TOOL_SEARCH_DEEP,
                "深度搜索：适合新术语、缩写、版本号或复杂知识，返回较多结果并包含网页全文。",
                _SearchDeepInput,
                TOOL_SEARCH_DEEP,
            ),
            (
                TOOL_SEARCH_LOCAL,
                "按国家与语言搜索：适合需要指定地区或语言来源的主题。",
                _SearchLocalInput,
                TOOL_SEARCH_LOCAL,
            ),
            (
                TOOL_EXTRACT,
                "读取网页全文：输入一个或多个 URL，返回整个页面的正文。",
                _ExtractInput,
                TOOL_EXTRACT,
            ),
        ]
        if self._knowledge_search is not None:
            specs.append(
                (
                    TOOL_KNOWLEDGE_SEARCH,
                    "检索用户上传的私有知识库：适合企业内部资料、客服知识库、内部考试题库等。",
                    _KnowledgeSearchInput,
                    TOOL_KNOWLEDGE_SEARCH,
                )
            )
        tools = []
        for name, description, schema, dispatch_name in specs:
            async def _call(_name=dispatch_name, **kwargs):
                try:
                    sources = await self.execute(_name, kwargs)
                except RetrievalError as exc:
                    return f"工具调用失败：{exc}"
                return _summarize_for_model(sources)

            tools.append(
                StructuredTool(
                    name=name,
                    description=description,
                    args_schema=schema,
                    coroutine=_call,
                )
            )
        return tools

    # ---------- 执行入口 ----------

    async def execute(self, name: str, args: dict | None = None) -> list[SearchResult]:
        if name not in self._dispatch:
            raise RetrievalError(f"未知检索工具：{name}")
        if not self.budget.can_call():
            raise RetrievalBudgetExceeded(
                "检索预算已用完（最多 "
                f"{self.budget.max_calls} 次或 {self.budget.timeout_seconds:.0f} 秒）"
            )

        normalized = dict(args or {})
        cache_key = self._cache_key(name, normalized)
        cached = self._cache_get(cache_key)
        if cached is not None:
            self.traces.append(
                ToolTrace(
                    tool=name,
                    arguments=_brief_args(normalized),
                    elapsed_ms=0,
                    result_count=len(cached),
                )
            )
            self.sources.extend(cached)
            return list(cached)

        self.budget.begin()
        started = time.monotonic()
        sources: list[SearchResult] = []
        error: str | None = None
        try:
            timeout = max(0.1, self.budget.remaining_seconds())
            sources = await asyncio.wait_for(
                self._dispatch[name](normalized), timeout=timeout
            )
        except asyncio.TimeoutError as exc:
            error = "检索超时"
            raise RetrievalError(error) from exc
        except (RetrievalError, SearchError) as exc:
            error = str(exc)[:200]
            raise
        except Exception as exc:  # noqa: BLE001 - 外部接口异常统一转业务错误
            error = str(exc)[:200] or "检索工具异常"
            raise RetrievalError(error) from exc
        finally:
            self.traces.append(
                ToolTrace(
                    tool=name,
                    arguments=_brief_args(normalized),
                    elapsed_ms=int((time.monotonic() - started) * 1000),
                    result_count=len(sources),
                    error=error,
                )
            )
            if sources:
                self.sources.extend(sources)
                self.successful_calls += 1

        self._cache_put(cache_key, sources)
        return sources

    # ---------- 各工具实现 ----------

    async def _run_quick(self, args: dict) -> list[SearchResult]:
        payload = {k: v for k, v in args.items() if v is not None}
        result = await self._search_quick.ainvoke(payload)
        return _search_results_from_payload(_as_payload(result))

    async def _run_deep(self, args: dict) -> list[SearchResult]:
        payload = {k: v for k, v in args.items() if v is not None}
        result = await self._search_deep.ainvoke(payload)
        return _search_results_from_payload(_as_payload(result))

    async def _run_local(self, args: dict) -> list[SearchResult]:
        client = self._search_client or self._client()
        payload = {
            "query": args.get("query") or "",
            "max_results": int(args.get("max_results") or 6),
            "search_depth": args.get("search_depth") or "basic",
            "include_answer": False,
            "include_raw_content": False,
        }
        for key in ("country", "language", "time_range"):
            if args.get(key):
                payload[key] = args[key]
        if inspect.iscoroutinefunction(client.search):
            result = await client.search(**payload)
        else:
            result = await asyncio.to_thread(client.search, **payload)
        return _search_results_from_payload(_as_payload(result))

    async def _run_extract(self, args: dict) -> list[SearchResult]:
        urls = [str(url) for url in (args.get("urls") or []) if str(url).strip()]
        if not urls:
            raise RetrievalError("缺少需要提取的网页链接")
        payload: dict[str, Any] = {"urls": urls, "extract_depth": args.get("extract_depth") or "advanced"}
        if args.get("query"):
            payload["query"] = args["query"]
        result = await self._extract_tool.ainvoke(payload)
        sources = _extract_results_from_payload(_as_payload(result))
        if not sources:
            raise RetrievalError("网页内容为空或提取失败")
        return sources

    async def _run_knowledge(self, args: dict) -> list[SearchResult]:
        if self._knowledge_search is None:
            raise RetrievalError("当前没有可用的私有知识库")
        query = str(args.get("query") or "").strip()
        if not query:
            raise RetrievalError("缺少知识库检索关键词")
        top_k = int(args.get("top_k") or settings.knowledge_top_k)
        return await self._knowledge_search(query, top_k)

    def _client(self):
        if self._search_client is None:
            from tavily import TavilyClient

            self._search_client = TavilyClient(api_key=self._api_key)
        return self._search_client

    # ---------- 缓存 ----------

    @staticmethod
    def _cache_key(name: str, args: dict) -> str:
        used = {
            key: value
            for key, value in args.items()
            if value not in (None, "", [], {})
        }
        return f"{name}|{json.dumps(used, ensure_ascii=False, sort_keys=True)}"

    def _cache_get(self, key: str) -> list[SearchResult] | None:
        entry = self._cache.get(key)
        if entry is None:
            return None
        expires_at, sources = entry
        if expires_at <= self._clock():
            self._cache.pop(key, None)
            return None
        return sources

    def _cache_put(self, key: str, sources: list[SearchResult]) -> None:
        if self._cache_ttl <= 0 or not sources:
            return
        now = self._clock()
        self._cache[key] = (now + self._cache_ttl, list(sources))


def _brief_args(args: dict) -> dict:
    brief: dict = {}
    for key, value in args.items():
        if isinstance(value, str):
            brief[key] = value[:120]
        elif isinstance(value, list):
            brief[key] = [str(item)[:120] for item in value[:3]]
        else:
            brief[key] = value
    return brief


def _word_query(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.strip("/").replace("/", " ").replace("-", " ").replace("_", " ")
    parts = [parsed.netloc, path]
    text = " ".join(part for part in parts if part).strip()
    return re.sub(r"\s+", " ", text)[:120] or url
