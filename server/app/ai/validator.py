from __future__ import annotations

import re
from typing import Any

from app.ai.evidence import EvidencePack

MAX_STEM_LENGTH = 80
MAX_TITLE_LENGTH = 40
MAX_OPTION_LENGTH = 40
MIN_EXPLANATION_LENGTH = 40
MAX_EXPLANATION_LENGTH = 300
MIN_KNOWLEDGE_POINTS = 3
MAX_EVIDENCE_QUOTE_LENGTH = 60

# P0 内容安全底线：命中即失败，不重试
SENSITIVE_WORDS = (
    "赌博",
    "色情",
    "毒品",
    "枪支",
    "恐怖主义",
    "自杀",
    "政治敏感",
)

_AMBIGUOUS_PATTERNS = ("以上都", "以上全", "都正确", "都不对")

# 兼容模型常见的题型/选项写法（如 boolean、single_choice、{"A": "..."}）
_TYPE_ALIASES = {
    "single": "single",
    "single_choice": "single",
    "singlechoice": "single",
    "choice": "single",
    "单选题": "single",
    "multiple": "multiple",
    "multiple_choice": "multiple",
    "multiplechoice": "multiple",
    "multi": "multiple",
    "多选题": "multiple",
    "judge": "judge",
    "boolean": "judge",
    "bool": "judge",
    "true_false": "judge",
    "truefalse": "judge",
    "判断题": "judge",
}


def _normalize_type(value: Any) -> str:
    text = str(value or "").strip().lower()
    return _TYPE_ALIASES.get(text, text)


def _normalize_options(raw: Any) -> list[dict] | None:
    """把 {"A": "..."} 或 ["...", "..."] 统一成 [{"key","text"}]。"""
    if isinstance(raw, dict):
        return [
            {"key": str(key).strip().upper(), "text": str(value).strip()}
            for key, value in raw.items()
        ]
    if isinstance(raw, list):
        options: list[dict] = []
        for index, item in enumerate(raw):
            if isinstance(item, dict):
                options.append(item)
            else:
                options.append({"key": chr(65 + index), "text": str(item).strip()})
        return options
    return None


class QuizValidationError(Exception):
    def __init__(self, errors: list[str], *, fatal: bool = False) -> None:
        super().__init__("；".join(errors))
        self.errors = errors
        self.fatal = fatal


class GroundingRefused(Exception):
    """模型依据证据明确拒绝出题。"""

    def __init__(self, reason: str, suggestions: list[str] | None = None) -> None:
        super().__init__(reason or "证据不足，无法出题")
        self.reason = reason or "证据不足，无法出题"
        self.suggestions = list(suggestions or [])


def _normalize_text(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]", "", text).lower()


def _normalize_judge_answer(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"true", "正确", "对", "是", "1"}:
        return True
    if text in {"false", "错误", "错", "否", "0"}:
        return False
    return None


def _normalize_multiple_answer(value: Any, keys: set[str]) -> list[str] | None:
    """把 ["A","C"]、["A,C"]、"A,C" 统一成去重排序的 key 列表。"""
    items: list[str] = []
    if isinstance(value, (list, tuple, set)):
        for item in value:
            items.extend(
                part.strip().upper()
                for part in re.split(r"[,，、;；\s]+", str(item))
                if part.strip()
            )
    else:
        text = str(value or "").strip().upper()
        if "," in text or "，" in text or "、" in text:
            items = [
                part.strip()
                for part in re.split(r"[,，、;；\s]+", text)
                if part.strip()
            ]
        elif text:
            items = list(text)

    cleaned = sorted({item for item in items if item})
    if len(cleaned) < 2:
        return None
    if any(item not in keys for item in cleaned):
        return None
    return cleaned


def _find_sensitive(text: str) -> str | None:
    for word in SENSITIVE_WORDS:
        if word in text:
            return word
    return None


def validate_generation(payload: dict, *, expected_count: int) -> dict:
    """把模型输出校验并归一化为可直接落内存会话的结构。

    通过返回：{"title", "knowledge_points": [str], "questions": [dict]}
    失败抛 QuizValidationError（敏感词 fatal=True，不重试）。
    """
    if not isinstance(payload, dict):
        raise QuizValidationError(["模型输出不是 JSON 对象"])

    errors: list[str] = []

    title = str(payload.get("title") or "").strip()
    if not title:
        errors.append("缺少 title")
    elif len(title) > MAX_TITLE_LENGTH:
        errors.append(f"title 超过 {MAX_TITLE_LENGTH} 字")

    raw_points = payload.get("knowledge_points")
    point_names: list[str] = []
    if not isinstance(raw_points, list):
        errors.append("缺少 knowledge_points 列表")
        raw_points = []
    for index, item in enumerate(raw_points, start=1):
        if not isinstance(item, dict):
            errors.append(f"第 {index} 个知识点格式错误")
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            errors.append(f"第 {index} 个知识点名称为空")
        elif len(name) > 30:
            errors.append(f"知识点「{name}」超过 30 字")
        elif name not in point_names:
            point_names.append(name)

    if len(point_names) < MIN_KNOWLEDGE_POINTS:
        errors.append(f"知识点至少需要 {MIN_KNOWLEDGE_POINTS} 个，实际 {len(point_names)} 个")

    raw_questions = payload.get("questions")
    if not isinstance(raw_questions, list):
        raise QuizValidationError(["缺少 questions 列表"])
    if len(raw_questions) != expected_count:
        errors.append(f"题目数量应为 {expected_count}，实际 {len(raw_questions)}")

    questions: list[dict] = []
    seen_stems: set[str] = set()
    used_points: set[str] = set()

    for index, raw in enumerate(raw_questions, start=1):
        if not isinstance(raw, dict):
            errors.append(f"第 {index} 题格式错误")
            continue

        qtype = _normalize_type(raw.get("type"))
        stem = str(raw.get("stem") or "").strip()
        explanation = str(raw.get("explanation") or "").strip()
        knowledge_point = str(raw.get("knowledge_point") or "").strip()

        if qtype not in {"single", "multiple", "judge"}:
            errors.append(f"第 {index} 题题型非法")
            continue

        if not stem:
            errors.append(f"第 {index} 题题干为空")
        elif len(stem) > MAX_STEM_LENGTH:
            errors.append(f"第 {index} 题题干超过 {MAX_STEM_LENGTH} 字")

        sensitive = _find_sensitive(stem) or _find_sensitive(explanation)
        if sensitive:
            raise QuizValidationError([f"命中敏感词：{sensitive}"], fatal=True)

        normalized_stem = _normalize_text(stem)
        if normalized_stem in seen_stems:
            errors.append(f"第 {index} 题题干与其他题目重复")
        else:
            seen_stems.add(normalized_stem)

        if not (MIN_EXPLANATION_LENGTH <= len(explanation) <= MAX_EXPLANATION_LENGTH):
            errors.append(
                f"第 {index} 题的讲解长度需在 {MIN_EXPLANATION_LENGTH}–{MAX_EXPLANATION_LENGTH} 字之间"
            )

        if knowledge_point not in point_names:
            errors.append(f"第 {index} 题的知识点「{knowledge_point}」不在知识点列表中")
        else:
            used_points.add(knowledge_point)

        raw_options = _normalize_options(raw.get("options"))
        options: list[dict] = []
        if not isinstance(raw_options, list) or not (2 <= len(raw_options) <= 4):
            errors.append(f"第 {index} 题选项数量必须为 2–4 个")
            raw_options = []

        keys: set[str] = set()
        for opt_index, opt in enumerate(raw_options, start=1):
            if not isinstance(opt, dict):
                errors.append(f"第 {index} 题第 {opt_index} 个选项格式错误")
                continue
            key = str(opt.get("key") or "").strip().upper()
            text = str(opt.get("text") or "").strip()
            if not key or not text:
                errors.append(f"第 {index} 题第 {opt_index} 个选项为空")
                continue
            if key in keys:
                errors.append(f"第 {index} 题的选项 key 重复：{key}")
            keys.add(key)
            if len(text) > MAX_OPTION_LENGTH:
                errors.append(f"第 {index} 题选项超过 {MAX_OPTION_LENGTH} 字")
            option_sensitive = _find_sensitive(text)
            if option_sensitive:
                raise QuizValidationError([f"命中敏感词：{option_sensitive}"], fatal=True)
            if any(pattern in text for pattern in _AMBIGUOUS_PATTERNS):
                errors.append(f"第 {index} 题出现模糊选项「{text}」")
            options.append({"key": key, "text": text})

        answer: str | bool | list[str] | None
        if qtype == "judge":
            if [opt["text"] for opt in options] != ["正确", "错误"]:
                errors.append(f"第 {index} 题判断题的选项必须固定为「正确 / 错误」")
            answer = _normalize_judge_answer(raw.get("answer"))
            if answer is None:
                errors.append(f"第 {index} 题判断题答案必须为布尔值")
        elif qtype == "multiple":
            if len(options) < 3:
                errors.append(f"第 {index} 题多选题至少需要 3 个选项")
            answer = _normalize_multiple_answer(raw.get("answer"), keys)
            if answer is None:
                errors.append(f"第 {index} 题多选题答案必须是至少两个有效选项 key")
            elif len(answer) >= len(options):
                errors.append(f"第 {index} 题多选题必须保留至少一个错误干扰项")
        else:
            raw_answer = str(raw.get("answer") or "").strip().upper()
            if raw_answer not in keys:
                errors.append(f"第 {index} 题的答案「{raw_answer}」不在选项中")
                answer = None
            else:
                answer = raw_answer

        questions.append(
            {
                "type": qtype,
                "stem": stem,
                "options": options,
                "answer": answer,
                "explanation": explanation,
                "knowledge_point": knowledge_point,
            }
        )

    if len({q["knowledge_point"] for q in questions}) < MIN_KNOWLEDGE_POINTS:
        errors.append(f"题目至少覆盖 {MIN_KNOWLEDGE_POINTS} 个知识点")

    if errors:
        raise QuizValidationError(errors)

    return {
        "title": title,
        "knowledge_points": point_names,
        "questions": questions,
    }


def _normalize_quote(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]", "", text).lower()


def validate_grounded_generation(
    payload: dict,
    *,
    expected_count: int,
    evidence: EvidencePack,
) -> dict:
    """在 v1 校验基础上，校验来源编号、证据原文与置信度。"""
    if not isinstance(payload, dict):
        raise QuizValidationError(["模型输出不是 JSON 对象"])

    status = str(payload.get("status") or "ok").strip().lower()
    if status == "refuse":
        suggestions = [
            str(item).strip()
            for item in (payload.get("suggestions") or [])
            if str(item).strip()
        ]
        raise GroundingRefused(str(payload.get("reason") or "").strip(), suggestions)

    quiz = validate_generation(payload, expected_count=expected_count)

    item_map = {item.ref: item for item in evidence.items}
    raw_questions = payload.get("questions")
    if not isinstance(raw_questions, list):
        raise QuizValidationError(["缺少 questions 列表"])

    errors: list[str] = []
    for index, (question, raw) in enumerate(
        zip(quiz["questions"], raw_questions), start=1
    ):
        if not isinstance(raw, dict):
            errors.append(f"第 {index} 题格式错误")
            continue

        raw_refs = raw.get("source_refs")
        refs: list[str] = []
        if isinstance(raw_refs, list):
            for ref in raw_refs:
                text = str(ref or "").strip().upper()
                if text and text not in refs:
                    refs.append(text)
        if not refs:
            errors.append(f"第 {index} 题缺少 source_refs")
        else:
            invalid = [ref for ref in refs if ref not in item_map]
            if invalid:
                errors.append(
                    f"第 {index} 题引用了不存在的证据编号：{'、'.join(invalid)}"
                )

        quote = str(raw.get("evidence_quote") or "").strip()
        if not quote:
            errors.append(f"第 {index} 题缺少 evidence_quote")
        elif len(quote) > MAX_EVIDENCE_QUOTE_LENGTH:
            errors.append(
                f"第 {index} 题 evidence_quote 超过 {MAX_EVIDENCE_QUOTE_LENGTH} 字"
            )
        else:
            normalized_quote = _normalize_quote(quote)
            matched = any(
                normalized_quote
                and normalized_quote in _normalize_quote(item_map[ref].text)
                for ref in refs
                if ref in item_map
            )
            if not matched:
                errors.append(f"第 {index} 题 evidence_quote 无法在证据原文中匹配")

        confidence = str(raw.get("confidence") or "").strip().lower()
        if confidence not in {"high", "medium"}:
            errors.append(f"第 {index} 题 confidence 必须是 high 或 medium")

        question["source_refs"] = [ref for ref in refs if ref in item_map]
        question["evidence_quote"] = quote
        question["confidence"] = confidence

    if errors:
        raise QuizValidationError(errors)

    return quiz
