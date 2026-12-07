from __future__ import annotations

import asyncio

import httpx
import pytest

from app.ai.search import (
    BochaSearchProvider,
    MockSearchProvider,
    SearchConfigError,
    SearchError,
    get_search_provider,
)
from app.core.config import settings


class FakeResponse:
    def __init__(self, *, status_code: int = 200, body: dict | None = None) -> None:
        self.status_code = status_code
        self._body = body if body is not None else {}

    def json(self) -> dict:
        return self._body


class FakeClient:
    def __init__(self, responses: list | None = None, error: Exception | None = None) -> None:
        self.responses = list(responses or [])
        self.error = error
        self.calls: list[dict] = []

    async def post(self, url, *, json=None, headers=None, timeout=None):
        self.calls.append(
            {"url": url, "json": json, "headers": headers, "timeout": timeout}
        )
        if self.error is not None:
            raise self.error
        return self.responses.pop(0)


def _body(items: list[dict], *, code: int = 200) -> dict:
    return {"code": code, "data": {"webPages": {"value": items}}}


def _item(url: str, name: str = "标题", **extra) -> dict:
    return {"name": name, "url": url, **extra}


def test_bocha_success_parses_results() -> None:
    client = FakeClient(
        [
            FakeResponse(
                body=_body(
                    [
                        _item(
                            "https://example.com/a",
                            "A",
                            snippet="片段",
                            summary="摘要",
                            siteName="站点",
                            datePublished="2025-01-01",
                        )
                    ]
                )
            )
        ]
    )
    provider = BochaSearchProvider(
        api_key="key", base_url="https://api.bocha.cn", client=client
    )

    results = asyncio.run(
        provider.search("Harness Engineering", count=6, freshness="noLimit")
    )

    assert len(results) == 1
    assert results[0].title == "A"
    assert results[0].summary == "摘要"
    assert results[0].site_name == "站点"
    call = client.calls[0]
    assert call["url"] == "https://api.bocha.cn/v1/web-search"
    assert call["headers"]["Authorization"] == "Bearer key"
    assert call["json"] == {
        "query": "Harness Engineering",
        "count": 6,
        "freshness": "noLimit",
        "summary": True,
    }


def test_bocha_dedupes_and_drops_non_http_links() -> None:
    client = FakeClient(
        [
            FakeResponse(
                body=_body(
                    [
                        _item("https://example.com/a"),
                        _item("https://example.com/a"),
                        _item("ftp://example.com/b"),
                        _item("https://example.com/c"),
                    ]
                )
            )
        ]
    )
    provider = BochaSearchProvider(api_key="key", client=client)

    results = asyncio.run(provider.search("q", count=6, freshness="noLimit"))

    assert [item.url for item in results] == [
        "https://example.com/a",
        "https://example.com/c",
    ]


def test_bocha_empty_result() -> None:
    client = FakeClient([FakeResponse(body=_body([]))])
    provider = BochaSearchProvider(api_key="key", client=client)

    assert asyncio.run(provider.search("q", count=6, freshness="noLimit")) == []


def test_bocha_error_code_raises() -> None:
    client = FakeClient([FakeResponse(body={"code": 401, "msg": "invalid key"})])
    provider = BochaSearchProvider(api_key="key", client=client)

    with pytest.raises(SearchError):
        asyncio.run(provider.search("q", count=6, freshness="noLimit"))


def test_bocha_timeout_raises() -> None:
    client = FakeClient(error=httpx.TimeoutException("timeout"))
    provider = BochaSearchProvider(api_key="key", client=client)

    with pytest.raises(SearchError):
        asyncio.run(provider.search("q", count=6, freshness="noLimit"))


def test_bocha_cache_hits_only_once() -> None:
    client = FakeClient(
        [FakeResponse(body=_body([_item("https://example.com/a")]))]
    )
    provider = BochaSearchProvider(api_key="key", client=client)

    first = asyncio.run(provider.search("Harness", count=6, freshness="noLimit"))
    second = asyncio.run(provider.search("  harness ", count=6, freshness="noLimit"))

    assert len(client.calls) == 1
    assert [item.url for item in first] == [item.url for item in second]


def test_mock_search_contains_harness_ai_and_cicd_examples() -> None:
    results = asyncio.run(
        MockSearchProvider().search("Harness Engineering", count=6, freshness="noLimit")
    )
    text = " ".join(item.summary for item in results)
    assert "AI Agent" in text
    assert "CI/CD" in text or "DevOps" in text


def test_mock_search_empty_for_unverifiable_topic() -> None:
    results = asyncio.run(
        MockSearchProvider().search("无法核实的主题", count=6, freshness="noLimit")
    )
    assert results == []


def test_get_search_provider_uses_mock_in_mock_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "mock_ai", True)
    assert isinstance(get_search_provider(), MockSearchProvider)


def test_get_search_provider_requires_key_outside_mock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "mock_ai", False)
    monkeypatch.setattr(settings, "bocha_api_key", "")
    with pytest.raises(SearchConfigError):
        get_search_provider()

    monkeypatch.setattr(settings, "bocha_api_key", "key")
    provider = get_search_provider()
    assert isinstance(provider, BochaSearchProvider)
