from __future__ import annotations

from dataclasses import dataclass, field

from app.ai.prompts.topic_resolve_v1 import (
    PROMPT_VERSION as TOPIC_PROMPT_VERSION,
    build_topic_resolve_prompt,
)
from app.ai.provider import LLMProvider, LLMResult
from app.core.config import settings


class TopicResolveError(Exception):
    """主题解析输出非法，无法继续出题。"""


@dataclass
class TopicCandidate:
    topic: str
    domain: str
    reason: str = ""

    def to_dict(self) -> dict:
        return {"topic": self.topic, "domain": self.domain, "reason": self.reason}


@dataclass
class TopicResolution:
    canonical_topic: str
    domain: str
    aliases: list[str] = field(default_factory=list)
    confidence: float = 0.0
    candidates: list[TopicCandidate] = field(default_factory=list)
    needs_confirm: bool = False
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "canonical_topic": self.canonical_topic,
            "domain": self.domain,
            "aliases": list(self.aliases),
            "confidence": round(self.confidence, 3),
            "candidates": [item.to_dict() for item in self.candidates],
            "needs_confirm": self.needs_confirm,
            "reason": self.reason,
        }

    def requires_confirmation(self, threshold: float | None = None) -> bool:
        limit = settings.topic_confirm_threshold if threshold is None else threshold
        return (
            self.needs_confirm
            or self.confidence < limit
            or len(self.candidates) > 1
        )


def _as_confidence(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, number))


def _as_str_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def parse_topic_resolution(payload: dict) -> TopicResolution:
    if not isinstance(payload, dict):
        raise TopicResolveError("主题解析结果不是 JSON 对象")

    canonical_topic = str(payload.get("canonical_topic") or "").strip()
    if not canonical_topic:
        raise TopicResolveError("主题解析缺少 canonical_topic")
    domain = str(payload.get("domain") or "").strip()
    if not domain:
        raise TopicResolveError("主题解析缺少 domain")

    candidates: list[TopicCandidate] = []
    raw_candidates = payload.get("candidates")
    if isinstance(raw_candidates, list):
        for item in raw_candidates:
            if not isinstance(item, dict):
                continue
            topic = str(item.get("topic") or "").strip()
            candidate_domain = str(item.get("domain") or "").strip()
            if not topic or not candidate_domain:
                continue
            candidates.append(
                TopicCandidate(
                    topic=topic,
                    domain=candidate_domain,
                    reason=str(item.get("reason") or "").strip(),
                )
            )

    return TopicResolution(
        canonical_topic=canonical_topic,
        domain=domain,
        aliases=_as_str_list(payload.get("aliases")),
        confidence=_as_confidence(payload.get("confidence")),
        candidates=candidates,
        needs_confirm=bool(payload.get("needs_confirm")),
        reason=str(payload.get("reason") or "").strip(),
    )


async def resolve_topic(
    provider: LLMProvider, topic: str
) -> tuple[TopicResolution, LLMResult]:
    system, user = build_topic_resolve_prompt(topic)
    result = await provider.complete_json(
        task="topic_resolve",
        system=system,
        user=user,
        temperature=0.2,
        max_tokens=600,
    )
    return parse_topic_resolution(result.data), result


TOPIC_RESOLVE_PROMPT_VERSION = TOPIC_PROMPT_VERSION
