from __future__ import annotations

import asyncio

import pytest

from app.ai.evidence import build_evidence_pack
from app.ai.fact_check import FactCheckError, parse_fact_check, run_fact_check
from app.ai.provider import LLMResult
from app.ai.search import SearchResult
from tests.utils import make_quiz_payload


def test_parse_all_supported() -> None:
    result = parse_fact_check(
        {
            "items": [
                {"seq": 1, "supported": True, "reason": "ok"},
                {"seq": 2, "supported": True, "reason": "ok"},
            ],
            "overall_confidence": "high",
        },
        expected_count=2,
    )

    assert result.supported == {1: True, 2: True}
    assert result.overall_confidence == "high"


def test_parse_partial_support() -> None:
    result = parse_fact_check(
        {
            "items": [
                {"seq": 1, "supported": True},
                {"seq": 2, "supported": False, "reason": "证据未覆盖"},
            ]
        },
        expected_count=2,
    )

    assert result.supported[2] is False
    assert result.reasons[2] == "证据未覆盖"


def test_parse_invalid_output_raises() -> None:
    with pytest.raises(FactCheckError):
        parse_fact_check({"items": "nope"}, expected_count=2)
    with pytest.raises(FactCheckError):
        parse_fact_check({"items": [{"seq": 1, "supported": True}]}, expected_count=2)
    with pytest.raises(FactCheckError):
        parse_fact_check("not-a-dict", expected_count=1)  # type: ignore[arg-type]


class FakeProvider:
    async def complete_json(self, **kwargs):
        return LLMResult(
            data={
                "items": [{"seq": 1, "supported": True}],
                "overall_confidence": "medium",
            },
            model="fake",
        )


def test_run_fact_check_builds_prompt() -> None:
    pack = build_evidence_pack(
        [SearchResult(title="t", url="https://example.com/a", summary="证据")]
    )
    questions = make_quiz_payload(1)["questions"]

    result = asyncio.run(
        run_fact_check(FakeProvider(), topic="主题", questions=questions, evidence=pack)
    )

    assert result.supported == {1: True}
