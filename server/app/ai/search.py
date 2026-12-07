from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlparse

import httpx

from app.core.config import settings


class SearchError(Exception):
    """检索失败；调用方按可重试失败处理，不得静默改用模型记忆。"""


class SearchConfigError(SearchError):
    """检索配置错误（如缺少 API Key），属于不可静默降级的配置问题。"""


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str = ""
    summary: str = ""
    site_name: str = ""
    date_published: str | None = None
    # 网页全文（仅 Tavily extract / deep 搜索提供），为空表示只有摘要
    content: str = ""
    # search：搜索摘要；extract：网页全文
    source_type: str = "search"


class WebSearchProvider(Protocol):
    async def search(
        self, query: str, *, count: int, freshness: str
    ) -> list[SearchResult]: ...


def _cache_key(query: str, count: int, freshness: str) -> str:
    normalized = "".join(query.lower().split())
    return f"{normalized}|{int(count)}|{freshness}"


class BochaSearchProvider:
    """博查 Web Search API（https://docs.bocha.cn/api/web-search）。"""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
        client: object | None = None,
        cache_ttl_seconds: float | None = None,
        clock=time.time,
        max_cache_entries: int = 200,
    ) -> None:
        self._api_key = api_key if api_key is not None else settings.bocha_api_key
        self._base_url = (base_url or settings.bocha_base_url).rstrip("/")
        self._timeout = (
            timeout if timeout is not None else settings.search_timeout_seconds
        )
        self._client = client
        self._cache_ttl = (
            cache_ttl_seconds
            if cache_ttl_seconds is not None
            else settings.search_cache_ttl_seconds
        )
        self._clock = clock
        self._max_cache_entries = max_cache_entries
        # key -> (expires_at, results)
        self._cache: dict[str, tuple[float, list[SearchResult]]] = {}

    async def search(
        self, query: str, *, count: int, freshness: str
    ) -> list[SearchResult]:
        key = _cache_key(query, count, freshness)
        cached = self._cache_get(key)
        if cached is not None:
            return list(cached)

        results = await self._search_remote(query, count=count, freshness=freshness)
        self._cache_put(key, results)
        return results

    async def _search_remote(
        self, query: str, *, count: int, freshness: str
    ) -> list[SearchResult]:
        payload = {
            "query": query,
            "count": int(count),
            "freshness": freshness,
            "summary": True,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self._base_url}/v1/web-search"

        try:
            response = await self._post(url, payload, headers)
        except httpx.TimeoutException as exc:
            raise SearchError("检索超时，请稍后重试") from exc
        except httpx.HTTPError as exc:
            raise SearchError(f"检索请求失败：{exc}") from exc

        if response.status_code >= 400:
            raise SearchError(f"检索接口返回 HTTP {response.status_code}")

        try:
            body = response.json()
        except ValueError as exc:
            raise SearchError("检索接口返回的不是合法 JSON") from exc

        if not isinstance(body, dict):
            raise SearchError("检索接口返回格式异常")

        code = body.get("code")
        if str(code) != "200":
            message = body.get("msg") or body.get("message") or "未知错误"
            raise SearchError(f"检索接口返回错误码 {code}：{message}")

        data = body.get("data")
        if not isinstance(data, dict):
            return []
        web_pages = data.get("webPages")
        if not isinstance(web_pages, dict):
            return []
        items = web_pages.get("value")
        if not isinstance(items, list) or not items:
            return []

        results: list[SearchResult] = []
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            link = str(item.get("url") or "").strip()
            if not link or link in seen:
                continue
            parsed = urlparse(link)
            if parsed.scheme not in {"http", "https"}:
                continue
            seen.add(link)
            results.append(
                SearchResult(
                    title=str(item.get("name") or "").strip() or link,
                    url=link,
                    snippet=str(item.get("snippet") or "").strip(),
                    summary=str(item.get("summary") or "").strip(),
                    site_name=str(item.get("siteName") or "").strip(),
                    date_published=str(item.get("datePublished") or "").strip()
                    or None,
                )
            )
        return results

    async def _post(self, url: str, payload: dict, headers: dict):
        if self._client is not None:
            return await self._client.post(
                url, json=payload, headers=headers, timeout=self._timeout
            )
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await client.post(url, json=payload, headers=headers)

    def _cache_get(self, key: str) -> list[SearchResult] | None:
        entry = self._cache.get(key)
        if entry is None:
            return None
        expires_at, results = entry
        if expires_at <= self._clock():
            self._cache.pop(key, None)
            return None
        return results

    def _cache_put(self, key: str, results: list[SearchResult]) -> None:
        if self._cache_ttl <= 0:
            return
        now = self._clock()
        self._cache = {
            k: v for k, v in self._cache.items() if v[0] > now
        }
        while len(self._cache) >= self._max_cache_entries:
            oldest = min(self._cache, key=lambda k: self._cache[k][0])
            self._cache.pop(oldest, None)
        self._cache[key] = (now + self._cache_ttl, list(results))


class MockSearchProvider:
    """Mock 模式下的确定性检索结果，用于回归本次「主题被归错领域」的问题。"""

    async def search(
        self, query: str, *, count: int, freshness: str
    ) -> list[SearchResult]:
        await asyncio.sleep(0)
        key = query.lower()
        if "无法核实" in key or "不存在" in key:
            return []

        if "harness" in key:
            results = _harness_results()
        elif "tcp" in key or "三次握手" in key:
            results = _tcp_results()
        else:
            results = _generic_results(query)
        return results[: max(1, int(count))]


def _harness_results() -> list[SearchResult]:
    return [
        SearchResult(
            title="Harness Engineering：面向 AI Agent 的工程实践",
            url="https://example.com/ai-agent-harness",
            summary=(
                "Harness Engineering 指围绕 AI Agent 构建可观测、可评测、可回放的运行框架，"
                "属于 AI 工程与 AI Agent 领域，强调工具调用、上下文管理与失败恢复。"
            ),
            site_name="AI 工程博客",
            date_published="2025-11-20",
        ),
        SearchResult(
            title="Agent Harness 设计指南",
            url="https://example.com/agent-harness-guide",
            summary=(
                "Agent Harness 负责把大模型、工具与运行时环境连接起来，"
                "提供轨迹记录、评测与安全边界，是 AI Agent 工程的核心基础设施。"
            ),
            site_name="Agent 技术周刊",
            date_published="2025-10-02",
        ),
        SearchResult(
            title="Harness 持续交付平台文档",
            url="https://example.com/harness-cicd",
            summary=(
                "Harness 是一家 CI/CD 与持续交付平台，提供流水线、部署与环境管理，"
                "属于 DevOps 领域，与 AI Agent 工程无关。"
            ),
            site_name="Harness Docs",
            date_published="2024-06-01",
        ),
        SearchResult(
            title="Harness 平台入门",
            url="https://example.com/harness-cicd-intro",
            summary="Harness 平台用于持续集成与持续交付，主要服务于 DevOps 团队。",
            site_name="DevOps 社区",
            date_published="2024-03-12",
        ),
    ]


def _tcp_results() -> list[SearchResult]:
    return [
        SearchResult(
            title="TCP 三次握手流程",
            url="https://example.com/tcp-handshake",
            summary=(
                "TCP 建立连接需要三次握手：客户端发送 SYN，服务端回复 SYN+ACK，"
                "客户端再发送 ACK，双方进入 ESTABLISHED 状态。"
            ),
            site_name="计算机网络教程",
            date_published="2024-09-01",
        ),
        SearchResult(
            title="TCP 标志位与序列号",
            url="https://example.com/tcp-flags",
            summary=(
                "SYN 用于同步序列号并请求建立连接，ACK 用于确认，FIN 用于断开连接；"
                "SYN 和 FIN 都会消耗一个序列号。"
            ),
            site_name="网络协议笔记",
            date_published="2024-05-18",
        ),
    ]


def _generic_results(query: str) -> list[SearchResult]:
    return [
        SearchResult(
            title=f"{query} 入门指南",
            url="https://example.com/generic-guide",
            summary=(
                f"本文介绍「{query}」的核心概念、常见学习路径与实践建议，"
                "帮助读者建立整体认知。"
            ),
            site_name="学习资料站",
            date_published="2025-01-10",
        ),
        SearchResult(
            title=f"{query} 常见误区",
            url="https://example.com/generic-pitfalls",
            summary=f"整理学习「{query}」时容易混淆的概念与常见误区。",
            site_name="知识社区",
            date_published="2024-11-02",
        ),
    ]


def get_search_provider(*, force_mock: bool = False) -> WebSearchProvider:
    """MOCK 下用 Mock 检索；非 Mock 且缺少 API Key 时明确报配置错误。"""
    if force_mock or settings.use_mock:
        return MockSearchProvider()
    if not settings.bocha_api_key.strip():
        raise SearchConfigError(
            "未配置 BOCHA_API_KEY，无法联网检索，因此不能安全出题"
        )
    return BochaSearchProvider()
