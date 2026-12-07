from __future__ import annotations

import pytest

from app.ai.retrieval.input import (
    InvalidInputError,
    classify_input,
    plan_retrieval,
    resolve_locale,
    validate_url,
)


def test_http_and_https_urls_are_detected() -> None:
    info = classify_input("https://example.com/article")
    assert info.input_type == "url"
    assert info.source_url == "https://example.com/article"

    http_info = classify_input("http://example.com/a?b=1")
    assert http_info.input_type == "url"


def test_keyword_input_is_not_url() -> None:
    info = classify_input("Harness Engineering")

    assert info.input_type == "keyword"
    assert info.source_url is None
    assert info.topic == "Harness Engineering"


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/file",
        "file:///etc/passwd",
        "javascript:alert(1)",
    ],
)
def test_unsafe_protocols_are_rejected(url: str) -> None:
    with pytest.raises(InvalidInputError):
        classify_input(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/admin",
        "http://127.0.0.1/secret",
        "http://192.168.1.10/",
        "http://10.0.0.8/",
        "http://172.16.3.4/",
        "http://[::1]/",
        "http://service.local/",
    ],
)
def test_private_and_loopback_addresses_are_rejected(url: str) -> None:
    with pytest.raises(InvalidInputError):
        validate_url(url)


def test_url_without_host_is_rejected() -> None:
    with pytest.raises(InvalidInputError):
        validate_url("https://")


def test_resolve_locale_from_accept_language() -> None:
    assert resolve_locale("zh-CN,zh;q=0.9,en;q=0.8").code == "zh-CN"
    assert resolve_locale("en-US,en;q=0.9").code == "en-US"
    assert resolve_locale("en-GB,en;q=0.9").code == "en-GB"
    assert resolve_locale("ja-JP,ja;q=0.9").code == "ja-JP"
    assert resolve_locale(None).code == "global"
    assert resolve_locale("").code == "global"


def test_client_locale_overrides_accept_language() -> None:
    locale = resolve_locale("en-US", "zh-CN")

    assert locale.code == "zh-CN"
    assert locale.language == "zh"
    assert locale.country == "china"


def test_plan_prefers_extract_for_url_input() -> None:
    plan = plan_retrieval(
        input_type="url",
        topic="https://example.com/ai-agent-harness",
        locale=resolve_locale("zh-CN"),
        source_url="https://example.com/ai-agent-harness",
    )

    assert plan.preferred_tools[0] == "tavily_extract"
    assert plan.source_url == "https://example.com/ai-agent-harness"


def test_plan_uses_china_for_chinese_keyword() -> None:
    plan = plan_retrieval(
        input_type="keyword",
        topic="数据库索引",
        locale=resolve_locale("en-US"),
    )

    assert plan.country == "china"
    assert plan.language == "zh"


def test_plan_marks_complex_topic() -> None:
    plan = plan_retrieval(
        input_type="keyword",
        topic="Harness Engineering",
        locale=resolve_locale("zh-CN"),
    )

    assert plan.complex_topic is True
    assert plan.preferred_tools == ["tavily_search_deep"]
