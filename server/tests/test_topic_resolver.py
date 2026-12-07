from __future__ import annotations

import asyncio

import pytest

from app.ai.provider import LLMResult, ProviderError
from app.ai.topic_resolver import (
    TopicResolveError,
    parse_topic_resolution,
    resolve_topic,
)


def test_parse_high_confidence_resolution() -> None:
    resolution = parse_topic_resolution(
        {
            "canonical_topic": "TCP 三次握手",
            "domain": "计算机网络",
            "aliases": ["三次握手"],
            "confidence": 0.92,
            "candidates": [],
            "needs_confirm": False,
            "reason": "概念明确",
        }
    )

    assert resolution.canonical_topic == "TCP 三次握手"
    assert resolution.requires_confirmation() is False


def test_parse_low_confidence_with_candidates() -> None:
    resolution = parse_topic_resolution(
        {
            "canonical_topic": "Harness Engineering",
            "domain": "AI 工程",
            "confidence": 0.4,
            "candidates": [
                {"topic": "Harness Engineering", "domain": "AI Agent", "reason": "新术语"},
                {"topic": "Harness", "domain": "DevOps", "reason": "同名平台"},
            ],
        }
    )

    assert resolution.requires_confirmation() is True
    assert len(resolution.candidates) == 2


def test_parse_missing_fields_raises() -> None:
    with pytest.raises(TopicResolveError):
        parse_topic_resolution({"domain": "计算机网络"})
    with pytest.raises(TopicResolveError):
        parse_topic_resolution({"canonical_topic": "TCP"})
    with pytest.raises(TopicResolveError):
        parse_topic_resolution("not-a-dict")  # type: ignore[arg-type]


class FakeProvider:
    def __init__(self, payload: dict | None = None, error: Exception | None = None) -> None:
        self.payload = payload
        self.error = error
        self.calls: list[dict] = []

    async def complete_json(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return LLMResult(data=self.payload or {}, model="fake")


def test_resolve_topic_calls_provider() -> None:
    provider = FakeProvider(
        payload={
            "canonical_topic": "TCP 三次握手",
            "domain": "计算机网络",
            "confidence": 0.9,
        }
    )

    resolution, _result = asyncio.run(resolve_topic(provider, "TCP 三次握手"))

    assert resolution.canonical_topic == "TCP 三次握手"
    assert provider.calls[0]["task"] == "topic_resolve"
    assert "json" in provider.calls[0]["system"]


def test_resolve_topic_propagates_provider_error() -> None:
    provider = FakeProvider(error=ProviderError("boom"))
    with pytest.raises(ProviderError):
        asyncio.run(resolve_topic(provider, "TCP"))
