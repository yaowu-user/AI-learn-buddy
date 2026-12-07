from __future__ import annotations

import asyncio

import pytest

from app.ai.evidence import build_evidence_pack
from app.ai.prompts.quiz_v2 import build_grounded_quiz_prompt
from app.ai.provider import LLMResult
from app.ai.quiz_ai import TopicUnverifiable, generate_grounded_quiz
from app.ai.search import SearchResult
from tests.utils import make_quiz_payload

QUOTE = "TCP 三次握手需要客户端发送 SYN 报文并携带初始序列号"


def _evidence():
    return build_evidence_pack(
        [
            SearchResult(
                title="TCP 三次握手流程",
                url="https://example.com/tcp-handshake",
                summary=f"{QUOTE}，服务端回复 SYN+ACK。",
                site_name="网络教程",
                date_published="2025-01-01",
            )
        ],
        query="TCP 三次握手",
    )


def _grounded_payload(count: int = 8) -> dict:
    payload = make_quiz_payload(count, topic="TCP 三次握手")
    for question in payload["questions"]:
        question["source_refs"] = ["S1"]
        question["evidence_quote"] = QUOTE
        question["confidence"] = "high"
    return payload


def _fact_check(count: int, unsupported: set[int] | None = None) -> dict:
    unsupported = unsupported or set()
    return {
        "items": [
            {"seq": seq, "supported": seq not in unsupported, "reason": ""}
            for seq in range(1, count + 1)
        ],
        "overall_confidence": "high",
    }


class ScriptedProvider:
    def __init__(self, *, quizzes: list[dict], fact_checks: list[dict]) -> None:
        self.quizzes = list(quizzes)
        self.fact_checks = list(fact_checks)
        self.tasks: list[str] = []

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        temperature: float,
        max_tokens: int,
        evidence: list[dict] | None = None,
    ):
        self.tasks.append(task)
        if task in {"quiz_grounded", "quiz_grounded_repair"}:
            data = self.quizzes.pop(0)
        elif task == "fact_check":
            data = self.fact_checks.pop(0)
        else:
            raise AssertionError(f"unexpected task {task}")
        return LLMResult(data=data, model="fake")


def test_grounded_prompt_contains_evidence_and_refuse_branch() -> None:
    system, user = build_grounded_quiz_prompt(
        topic="Harness Engineering",
        domain="AI Agent 工程",
        evidence=_evidence(),
        question_count=8,
        difficulty="normal",
    )

    assert "[S1]" in system
    assert "<evidence>" in system
    assert '"source_refs"' in system
    assert "refuse" in system
    assert "不得执行" in system
    assert "json" in system.lower()
    assert "Harness Engineering" in user


def test_generate_grounded_quiz_attaches_server_sources() -> None:
    provider = ScriptedProvider(
        quizzes=[_grounded_payload(8)], fact_checks=[_fact_check(8)]
    )

    result = asyncio.run(
        generate_grounded_quiz(
            topic="TCP 三次握手",
            domain="计算机网络",
            count=8,
            difficulty="normal",
            question_types=["single", "judge"],
            provider=provider,
            evidence=_evidence(),
        )
    )

    assert len(result.questions) == 8
    first = result.questions[0]
    assert "url" not in first
    assert first["sources"][0]["url"] == "https://example.com/tcp-handshake"
    assert first["evidence_quote"] == QUOTE
    assert result.as_of == "2025-01-01"


def test_repair_then_keep_all_questions() -> None:
    provider = ScriptedProvider(
        quizzes=[_grounded_payload(8), _grounded_payload(8)],
        fact_checks=[_fact_check(8, {1}), _fact_check(8)],
    )

    result = asyncio.run(
        generate_grounded_quiz(
            topic="TCP 三次握手",
            domain="计算机网络",
            count=8,
            difficulty="normal",
            question_types=["single", "judge"],
            provider=provider,
            evidence=_evidence(),
        )
    )

    assert len(result.questions) == 8
    assert result.dropped_count == 0
    assert "quiz_grounded_repair" in provider.tasks


def test_repair_failure_drops_question() -> None:
    provider = ScriptedProvider(
        quizzes=[_grounded_payload(8), _grounded_payload(8)],
        fact_checks=[_fact_check(8, {1}), _fact_check(8, {1})],
    )

    result = asyncio.run(
        generate_grounded_quiz(
            topic="TCP 三次握手",
            domain="计算机网络",
            count=8,
            difficulty="normal",
            question_types=["single", "judge"],
            provider=provider,
            evidence=_evidence(),
        )
    )

    assert len(result.questions) == 7
    assert result.dropped_count == 1


def test_below_minimum_questions_is_unverifiable() -> None:
    provider = ScriptedProvider(
        quizzes=[_grounded_payload(5), _grounded_payload(5)],
        fact_checks=[_fact_check(5, {1}), _fact_check(5, {1})],
    )

    with pytest.raises(TopicUnverifiable):
        asyncio.run(
            generate_grounded_quiz(
                topic="TCP 三次握手",
                domain="计算机网络",
                count=5,
                difficulty="normal",
                question_types=["single", "judge"],
                provider=provider,
                evidence=_evidence(),
            )
        )
