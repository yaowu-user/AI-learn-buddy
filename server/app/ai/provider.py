from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.config import settings


class ProviderError(Exception):
    """AI 调用或 JSON 解析失败；业务层可据此重试或降级。"""


@dataclass
class LLMResult:
    data: dict
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0


class LLMProvider(Protocol):
    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        temperature: float,
        max_tokens: int,
        evidence: list[dict] | None = None,
    ) -> LLMResult: ...


def parse_json_object(content: str) -> dict:
    """模型输出经常带 markdown 代码块或前后解释，这里做容错提取。"""
    if not isinstance(content, str):
        raise ProviderError("模型返回内容为空")

    text = content.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ProviderError("模型返回的不是合法 JSON")

    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ProviderError(f"JSON 解析失败：{exc.msg}") from exc

    if not isinstance(data, dict):
        raise ProviderError("模型返回的 JSON 不是对象")
    return data


class DeepSeekProvider:
    """DeepSeek 官方接口（OpenAI 兼容）。换模型只改 base_url / model。"""

    def __init__(self, *, client=None, model: str | None = None) -> None:
        if client is None:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(
                api_key=settings.deepseek_api_key,
                base_url=settings.deepseek_base_url,
                timeout=settings.ai_timeout_seconds,
            )
        self._client = client
        self.model = model or settings.deepseek_model

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        temperature: float,
        max_tokens: int,
        evidence: list[dict] | None = None,
    ) -> LLMResult:
        started = time.time()
        # 官方文档提示 JSON Mode 偶发空 content，这里重试一次
        for attempt in (1, 2):
            response = await self._request(
                system=system,
                user=user,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            message = response.choices[0].message
            content = message.content if isinstance(message.content, str) else ""
            if content.strip():
                usage = getattr(response, "usage", None)
                return LLMResult(
                    data=parse_json_object(content),
                    model=self.model,
                    input_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
                    output_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
                    latency_ms=int((time.time() - started) * 1000),
                )
        raise ProviderError("AI 返回内容为空")

    async def _request(
        self,
        *,
        system: str,
        user: str,
        temperature: float,
        max_tokens: int,
    ):
        try:
            return await asyncio.wait_for(
                self._client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_format={"type": "json_object"},
                ),
                timeout=settings.ai_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise ProviderError("AI 调用超时") from exc
        except Exception as exc:  # noqa: BLE001 - 统一转换为业务可识别错误
            raise ProviderError(f"AI 调用失败：{exc}") from exc


class MockProvider:
    """无 Key / 内测演示用：确定性题库 + 通用复盘文案 + Mock 检索配套输出。"""

    def __init__(self) -> None:
        self.model = "mock"

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        temperature: float,
        max_tokens: int,
        evidence: list[dict] | None = None,
    ) -> LLMResult:
        from app.ai.mock_bank import build_mock_quiz, build_mock_report_copy

        started = time.time()
        await asyncio.sleep(0)
        topic = _extract_topic(user)
        if task == "report":
            data = build_mock_report_copy(topic)
        elif task == "topic_resolve":
            data = _mock_topic_resolution(topic)
        elif task == "fact_check":
            data = _mock_fact_check(user)
        elif task in {"quiz_grounded", "quiz_grounded_repair"}:
            count = _extract_count(user, default=8)
            data = _attach_mock_evidence(build_mock_quiz(topic, count), evidence or [])
        else:
            count = _extract_count(user, default=8)
            data = build_mock_quiz(topic, count)
        return LLMResult(
            data=data,
            model=self.model,
            input_tokens=max(1, len(system + user) // 2),
            output_tokens=max(1, len(json.dumps(data, ensure_ascii=False)) // 2),
            latency_ms=int((time.time() - started) * 1000),
        )


def _mock_topic_resolution(topic: str) -> dict:
    lowered = topic.lower()
    if "harness" in lowered:
        return {
            "canonical_topic": "Harness Engineering",
            "domain": "AI 工程 / AI Agent",
            "aliases": ["智能体 Harness", "Agent Harness"],
            "confidence": 0.55,
            "candidates": [
                {
                    "topic": "Harness Engineering",
                    "domain": "AI Agent 工程",
                    "reason": "近期 AI Agent 工程语境下常用 harness 指运行与评测框架",
                },
                {
                    "topic": "Harness（CI/CD 平台）",
                    "domain": "DevOps",
                    "reason": "Harness 也是一家持续交付平台的名称",
                },
            ],
            "needs_confirm": True,
            "reason": "术语较新且存在多个同名概念",
        }
    return {
        "canonical_topic": topic,
        "domain": "综合知识",
        "aliases": [],
        "confidence": 0.9,
        "candidates": [],
        "needs_confirm": False,
        "reason": "主题含义明确",
    }


def _mock_fact_check(user: str) -> dict:
    match = re.search(r"共\s*(\d+)\s*题", user)
    count = int(match.group(1)) if match else 0
    return {
        "items": [
            {"seq": index, "supported": True, "reason": "证据支持"}
            for index in range(1, count + 1)
        ],
        "overall_confidence": "high",
    }


def _attach_mock_evidence(payload: dict, evidence: list[dict]) -> dict:
    if not evidence:
        return payload
    for index, question in enumerate(payload.get("questions") or []):
        item = evidence[index % len(evidence)]
        text = str(item.get("text") or "").strip()
        question["source_refs"] = [item.get("ref") or "S1"]
        question["evidence_quote"] = text[:60]
        question["confidence"] = "high"
    return payload


def _extract_topic(user: str) -> str:
    match = re.search(r"学习主题[:：]\s*(.+)", user)
    if match:
        return match.group(1).splitlines()[0].strip()
    return "定制主题"


def _extract_count(user: str, *, default: int = 8) -> int:
    match = re.search(r"生成\s*(\d+)\s*道题", user)
    if not match:
        return default
    return max(5, min(10, int(match.group(1))))


def get_provider(*, force_mock: bool = False) -> LLMProvider:
    if force_mock or settings.use_mock:
        return MockProvider()
    return DeepSeekProvider()
