from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.ai.provider import (
    DeepSeekProvider,
    LLMResult,
    MockProvider,
    ProviderError,
    parse_json_object,
)
from app.ai.validator import validate_generation
from tests.utils import make_quiz_payload


def test_parse_json_object_plain() -> None:
    assert parse_json_object('{"a": 1}') == {"a": 1}


def test_parse_json_object_with_code_fence_and_text() -> None:
    content = '下面是结果：\n```json\n{"title": "x", "questions": []}\n```\n谢谢'
    assert parse_json_object(content) == {"title": "x", "questions": []}


def test_parse_json_object_invalid() -> None:
    with pytest.raises(ProviderError):
        parse_json_object("不是 JSON")


def test_mock_provider_quiz_passes_validation() -> None:
    provider = MockProvider()
    for count in (5, 8, 10):
        result = asyncio.run(
            provider.complete_json(
                task="quiz",
                system="只输出 JSON",
                user=f"学习主题：TCP 三次握手\n请生成 {count} 道题。",
                temperature=0.7,
                max_tokens=3000,
            )
        )
        quiz = validate_generation(result.data, expected_count=count)
        assert len(quiz["questions"]) == count


def test_mock_provider_report_copy() -> None:
    provider = MockProvider()
    result = asyncio.run(
        provider.complete_json(
            task="report",
            system="只输出 JSON",
            user="学习主题：TCP 三次握手\n请生成学习报告文案",
            temperature=0.5,
            max_tokens=1500,
        )
    )
    assert result.data["summary"]
    assert isinstance(result.data["next_steps"], list)


class FakeCompletions:
    def __init__(self, content: str) -> None:
        self.content = content
        self.kwargs: dict | None = None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        message = SimpleNamespace(content=self.content)
        usage = SimpleNamespace(prompt_tokens=12, completion_tokens=34)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def make_fake_client(content: str):
    completions = FakeCompletions(content)
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return client


def test_deepseek_provider_uses_json_mode() -> None:
    client = make_fake_client('{"ok": true}')
    provider = DeepSeekProvider(client=client, model="deepseek-chat")

    result = asyncio.run(
        provider.complete_json(
            task="quiz",
            system="system",
            user="user",
            temperature=0.7,
            max_tokens=3000,
        )
    )

    assert isinstance(result, LLMResult)
    assert result.data == {"ok": True}
    assert result.input_tokens == 12
    assert result.output_tokens == 34
    kwargs = client.chat.completions.kwargs
    assert kwargs["response_format"] == {"type": "json_object"}
    assert kwargs["model"] == "deepseek-chat"
    assert kwargs["messages"][0] == {"role": "system", "content": "system"}
    assert kwargs["messages"][1] == {"role": "user", "content": "user"}


def test_deepseek_provider_invalid_json_raises() -> None:
    client = make_fake_client("not json")
    provider = DeepSeekProvider(client=client, model="deepseek-chat")

    with pytest.raises(ProviderError):
        asyncio.run(
            provider.complete_json(
                task="quiz",
                system="system",
                user="user",
                temperature=0.7,
                max_tokens=3000,
            )
        )


def test_mock_provider_returns_valid_count_for_generic_topic() -> None:
    provider = MockProvider()
    result = asyncio.run(
        provider.complete_json(
            task="quiz",
            system="system",
            user="学习主题：量子纠缠\n请生成 5 道题。",
            temperature=0.7,
            max_tokens=3000,
        )
    )
    quiz = validate_generation(result.data, expected_count=5)
    assert all("量子纠缠" in q["stem"] for q in quiz["questions"])


class SequenceCompletions:
    def __init__(self, contents: list[str]) -> None:
        self.contents = list(contents)
        self.calls = 0

    async def create(self, **kwargs):
        self.calls += 1
        content = self.contents.pop(0)
        message = SimpleNamespace(content=content)
        usage = SimpleNamespace(prompt_tokens=1, completion_tokens=1)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def _provider_with(contents: list[str]) -> DeepSeekProvider:
    completions = SequenceCompletions(contents)
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return DeepSeekProvider(client=client, model="deepseek-chat")


def test_deepseek_retries_once_on_empty_content() -> None:
    provider = _provider_with(["", '{"ok": true}'])

    result = asyncio.run(
        provider.complete_json(
            task="quiz",
            system="system",
            user="user",
            temperature=0.5,
            max_tokens=4000,
        )
    )

    assert result.data == {"ok": True}
    assert provider._client.chat.completions.calls == 2


def test_deepseek_raises_when_content_empty_twice() -> None:
    provider = _provider_with(["", "   "])

    with pytest.raises(ProviderError):
        asyncio.run(
            provider.complete_json(
                task="quiz",
                system="system",
                user="user",
                temperature=0.5,
                max_tokens=4000,
            )
        )
    assert provider._client.chat.completions.calls == 2
