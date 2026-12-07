from __future__ import annotations

from dataclasses import dataclass

from app.ai.evidence import EvidencePack
from app.ai.fact_check import FactCheckError, run_fact_check
from app.ai.prompts.quiz_v1 import PROMPT_VERSION, build_quiz_prompt, build_repair_suffix
from app.ai.prompts.quiz_v2 import (
    PROMPT_VERSION as GROUNDED_PROMPT_VERSION,
    build_grounded_quiz_prompt,
    build_grounded_repair_suffix,
)
from app.ai.provider import LLMProvider, ProviderError
from app.ai.validator import (
    GroundingRefused,
    QuizValidationError,
    validate_generation,
    validate_grounded_generation,
)
from app.core.config import settings
from app.core.logging import log_event


class TopicUnverifiable(Exception):
    """证据不足以支撑可靠出题，需要明确拒绝。"""

    def __init__(
        self,
        reason: str,
        suggestions: list[str] | None = None,
        *,
        code: str = "topic_unverifiable",
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.suggestions = list(
            suggestions
            or [
                "换一种更具体的说法再试",
                "补充资料或稍后再试",
            ]
        )
        self.code = code


@dataclass
class QuizGenResult:
    title: str
    knowledge_points: list[str]
    questions: list[dict]
    attempts: int
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    prompt_version: str = PROMPT_VERSION
    dropped_count: int = 0
    as_of: str | None = None
    freshness: str | None = None
    topic_brief: dict | None = None


async def generate_quiz(
    *,
    topic: str,
    count: int,
    difficulty: str,
    question_types: list[str] | None = None,
    provider: LLMProvider,
) -> QuizGenResult:
    """旧链路：正常 → 修复重试 → 缩量降级（只保留单选）。"""
    system, user = build_quiz_prompt(
        topic, count, difficulty, question_types=question_types
    )

    for attempt in (1, 2):
        result = await provider.complete_json(
            task="quiz",
            system=system,
            user=user,
            temperature=0.7,
            max_tokens=3000,
        )
        try:
            quiz = validate_generation(result.data, expected_count=count)
            return QuizGenResult(
                title=quiz["title"],
                knowledge_points=quiz["knowledge_points"],
                questions=quiz["questions"],
                attempts=attempt,
                model=result.model,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
            )
        except QuizValidationError as exc:
            if exc.fatal:
                raise
            if attempt == 1:
                user = user + build_repair_suffix(exc.errors)

    shrink_count = max(5, count - 2)
    system, user = build_quiz_prompt(topic, shrink_count, difficulty, singles_only=True)
    result = await provider.complete_json(
        task="quiz",
        system=system,
        user=user,
        temperature=0.7,
        max_tokens=3000,
    )
    quiz = validate_generation(result.data, expected_count=shrink_count)
    return QuizGenResult(
        title=quiz["title"],
        knowledge_points=quiz["knowledge_points"],
        questions=quiz["questions"],
        attempts=3,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )


async def generate_grounded_quiz(
    *,
    topic: str,
    domain: str,
    count: int,
    difficulty: str,
    question_types: list[str] | None,
    provider: LLMProvider,
    evidence: EvidencePack,
    topic_brief: dict | None = None,
) -> QuizGenResult:
    """证据约束出题：生成 → 结构校验 → 事实核对 → 一次定向修复 → 剔除。"""
    min_questions = max(
        1, min(settings.fact_check_min_questions, count)
    )
    prompt_kwargs = dict(
        topic=topic,
        domain=domain,
        evidence=evidence,
        question_count=count,
        difficulty=difficulty,
        question_types=question_types,
    )
    system, user = build_grounded_quiz_prompt(**prompt_kwargs)

    result = None
    quiz: dict | None = None
    for attempt in (1, 2):
        result = await provider.complete_json(
            task="quiz_grounded",
            system=system,
            user=user,
            temperature=0.5,
            max_tokens=4000,
            evidence=evidence.to_dicts(),
        )
        try:
            quiz = validate_grounded_generation(
                result.data, expected_count=count, evidence=evidence
            )
            break
        except QuizValidationError as exc:
            if exc.fatal:
                raise
            if attempt == 1:
                user = user + build_grounded_repair_suffix(exc.errors)
            else:
                log_event("quiz_validation_failed", errors=" | ".join(exc.errors[:6]))
    if quiz is None:
        raise TopicUnverifiable(
            "生成内容无法通过证据校验",
            ["换一种更具体的说法再试", "减少题目数量后再试"],
            code="generation_invalid",
        )
    assert result is not None

    attempts = attempt
    dropped_count = 0

    if settings.fact_check_enabled and quiz["questions"]:
        fact = await run_fact_check(
            provider,
            topic=topic,
            questions=quiz["questions"],
            evidence=evidence,
        )
        unsupported = [
            seq for seq, supported in fact.supported.items() if not supported
        ]
        if unsupported:
            repaired = await _repair_unsupported(
                provider=provider,
                prompt_kwargs=prompt_kwargs,
                questions=quiz["questions"],
                unsupported=unsupported,
                count=count,
                evidence=evidence,
            )
            if repaired is not None:
                quiz = repaired
            try:
                fact = await run_fact_check(
                    provider,
                    topic=topic,
                    questions=quiz["questions"],
                    evidence=evidence,
                )
                keep = [
                    question
                    for seq, question in enumerate(quiz["questions"], start=1)
                    if fact.supported.get(seq, False)
                ]
                dropped_count = len(quiz["questions"]) - len(keep)
                quiz["questions"] = keep
            except (FactCheckError, ProviderError):
                # 二次核对不可用时，退化为按首轮结论剔除，避免返回未核实题目
                keep = [
                    question
                    for seq, question in enumerate(quiz["questions"], start=1)
                    if seq not in unsupported
                ]
                dropped_count = len(quiz["questions"]) - len(keep)
                quiz["questions"] = keep

    _attach_sources(quiz, evidence)

    if len(quiz["questions"]) < min_questions:
        raise TopicUnverifiable(
            "证据只能支撑少量题目，无法组成完整闯关",
            ["换一种更具体的说法", "补充资料或稍后再试", "减少题目数量后再试"],
        )

    return QuizGenResult(
        title=quiz["title"],
        knowledge_points=quiz["knowledge_points"],
        questions=quiz["questions"],
        attempts=attempts,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        prompt_version=GROUNDED_PROMPT_VERSION,
        dropped_count=dropped_count,
        as_of=evidence.as_of,
        freshness=evidence.freshness,
        topic_brief=topic_brief,
    )


async def _repair_unsupported(
    *,
    provider: LLMProvider,
    prompt_kwargs: dict,
    questions: list[dict],
    unsupported: list[int],
    count: int,
    evidence: EvidencePack,
) -> dict | None:
    """对未被证据支持的题目做一次定向重写。"""
    system, user = build_grounded_quiz_prompt(**prompt_kwargs)
    details = "\n".join(
        f"- 第 {seq} 题：{questions[seq - 1].get('stem', '')}"
        for seq in unsupported
        if 1 <= seq <= len(questions)
    )
    repair_note = (
        "\n\n以下题目无法被证据支持，请依据证据重写这些题目，"
        "其余题目保持不变：\n"
        f"{details}\n"
        "仍无法被证据支持的题目请直接删除，并保持输出题目数量不超过 "
        f"{count} 题。"
    )
    try:
        result = await provider.complete_json(
            task="quiz_grounded_repair",
            system=system,
            user=user + repair_note,
            temperature=0.4,
            max_tokens=4000,
            evidence=evidence.to_dicts(),
        )
        return validate_grounded_generation(
            result.data, expected_count=count, evidence=evidence
        )
    except (QuizValidationError, GroundingRefused, ProviderError):
        return None


def _attach_sources(quiz: dict, evidence: EvidencePack) -> None:
    """模型只给证据编号，真实来源由服务端从证据包映射。"""
    item_map = {item.ref: item for item in evidence.items}
    for question in quiz["questions"]:
        refs = [
            str(ref).strip().upper()
            for ref in question.get("source_refs") or []
            if str(ref).strip().upper() in item_map
        ]
        sources: list[dict] = []
        for ref in refs:
            item = item_map[ref]
            if any(source.get("url") == item.url for source in sources):
                continue
            sources.append(
                {
                    "ref": ref,
                    "title": item.title,
                    "site": item.site,
                    "url": item.url,
                    "date": item.date_published,
                    "source_type": item.source_type,
                }
            )
        question["source_refs"] = refs
        question["sources"] = sources
