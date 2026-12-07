from __future__ import annotations

from dataclasses import dataclass, field

from app.ai.evidence import EvidencePack
from app.ai.prompts.fact_check_v1 import build_fact_check_prompt
from app.ai.provider import LLMProvider


class FactCheckError(Exception):
    """事实核查输出非法，无法确认题目可靠性。"""


@dataclass
class FactCheckResult:
    supported: dict[int, bool] = field(default_factory=dict)
    reasons: dict[int, str] = field(default_factory=dict)
    overall_confidence: str = "unknown"


def parse_fact_check(payload: dict, *, expected_count: int) -> FactCheckResult:
    if not isinstance(payload, dict):
        raise FactCheckError("事实核查结果不是 JSON 对象")
    items = payload.get("items")
    if not isinstance(items, list):
        raise FactCheckError("事实核查结果缺少 items 列表")

    supported: dict[int, bool] = {}
    reasons: dict[int, str] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            seq = int(item.get("seq"))
        except (TypeError, ValueError):
            continue
        if not (1 <= seq <= expected_count):
            continue
        supported[seq] = bool(item.get("supported"))
        reasons[seq] = str(item.get("reason") or "").strip()

    missing = [seq for seq in range(1, expected_count + 1) if seq not in supported]
    if missing:
        raise FactCheckError(f"事实核查遗漏题号：{missing}")

    confidence = str(payload.get("overall_confidence") or "").strip().lower()
    if confidence not in {"high", "medium", "low"}:
        confidence = "unknown"
    return FactCheckResult(
        supported=supported,
        reasons=reasons,
        overall_confidence=confidence,
    )


async def run_fact_check(
    provider: LLMProvider,
    *,
    topic: str,
    questions: list[dict],
    evidence: EvidencePack,
) -> FactCheckResult:
    system, user = build_fact_check_prompt(
        topic=topic,
        questions=questions,
        evidence_text=evidence.to_text(),
    )
    result = await provider.complete_json(
        task="fact_check",
        system=system,
        user=user,
        temperature=0.1,
        max_tokens=1500,
    )
    return parse_fact_check(result.data, expected_count=len(questions))
