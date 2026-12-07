from __future__ import annotations

import copy

import pytest

from app.ai.evidence import build_evidence_pack
from app.ai.search import SearchResult
from app.ai.validator import (
    GroundingRefused,
    QuizValidationError,
    validate_generation,
    validate_grounded_generation,
)

EXPLANATION = (
    "第一次握手客户端发送 SYN 报文并携带初始序列号，表示请求建立连接。"
    "常见误区是把 ACK 提前到第一次握手，实际上 ACK 出现在第二次握手中。"
)

KNOWLEDGE_POINTS = ["三次握手流程", "标志位", "序列号与确认号"]


def make_quiz(count: int = 8) -> dict:
    questions = []
    for i in range(count):
        kp = KNOWLEDGE_POINTS[i % len(KNOWLEDGE_POINTS)]
        if i % 3 == 2:
            questions.append(
                {
                    "type": "judge",
                    "stem": f"判断陈述第{i}条",
                    "options": [
                        {"key": "A", "text": "正确"},
                        {"key": "B", "text": "错误"},
                    ],
                    "answer": i % 2 == 0,
                    "explanation": EXPLANATION,
                    "knowledge_point": kp,
                }
            )
        else:
            questions.append(
                {
                    "type": "single",
                    "stem": f"单选问题第{i}条",
                    "options": [
                        {"key": "A", "text": "选项甲"},
                        {"key": "B", "text": "选项乙"},
                        {"key": "C", "text": "选项丙"},
                        {"key": "D", "text": "选项丁"},
                    ],
                    "answer": "A",
                    "explanation": EXPLANATION,
                    "knowledge_point": kp,
                }
            )
    return {
        "title": "TCP 三次握手闯关",
        "knowledge_points": [{"name": k} for k in KNOWLEDGE_POINTS],
        "questions": questions,
    }


def _grounded_payload(quote: str, count: int = 8) -> dict:
    payload = make_quiz(count)
    for question in payload["questions"]:
        question["source_refs"] = ["S1"]
        question["evidence_quote"] = quote
        question["confidence"] = "high"
    return payload


def _extract_pack() -> object:
    return build_evidence_pack(
        [
            SearchResult(
                title="网页全文",
                url="https://example.com/page",
                content=(
                    "第一段介绍背景。\n\n"
                    "第二段给出关键事实：数据库索引可以显著加速查询，但会增加写入成本。\n\n"
                    "第三段总结实践建议。"
                ),
                source_type="extract",
            )
        ]
    )


def test_grounded_quote_can_come_from_extract_full_text() -> None:
    pack = _extract_pack()
    payload = _grounded_payload("数据库索引可以显著加速查询")

    quiz = validate_grounded_generation(payload, expected_count=8, evidence=pack)

    assert quiz["questions"][0]["evidence_quote"] == "数据库索引可以显著加速查询"


def test_grounded_quote_missing_from_full_text_is_rejected() -> None:
    pack = _extract_pack()
    payload = _grounded_payload("证据中不存在的一句话")

    with pytest.raises(QuizValidationError) as exc_info:
        validate_grounded_generation(payload, expected_count=8, evidence=pack)

    assert any("evidence_quote" in error for error in exc_info.value.errors)


def test_valid_payload_is_normalized() -> None:
    quiz = validate_generation(make_quiz(), expected_count=8)

    assert quiz["title"] == "TCP 三次握手闯关"
    assert quiz["knowledge_points"] == KNOWLEDGE_POINTS
    assert len(quiz["questions"]) == 8
    judge = quiz["questions"][2]
    assert judge["type"] == "judge"
    assert judge["answer"] is True
    assert judge["options"] == [
        {"key": "A", "text": "正确"},
        {"key": "B", "text": "错误"},
    ]


def test_multiple_choice_answer_is_normalized_to_sorted_keys() -> None:
    quiz = make_quiz()
    quiz["questions"][0] = {
        "type": "multiple",
        "stem": "下列哪些属于传输层协议？",
        "options": [
            {"key": "A", "text": "TCP"},
            {"key": "B", "text": "HTTP"},
            {"key": "C", "text": "UDP"},
            {"key": "D", "text": "DNS"},
        ],
        "answer": ["C", "A"],
        "explanation": EXPLANATION,
        "knowledge_point": KNOWLEDGE_POINTS[0],
    }

    result = validate_generation(quiz, expected_count=8)

    assert result["questions"][0]["type"] == "multiple"
    assert result["questions"][0]["answer"] == ["A", "C"]


def test_multiple_choice_requires_two_valid_answers() -> None:
    quiz = make_quiz()
    quiz["questions"][0] = {
        "type": "multiple",
        "stem": "下列哪些属于传输层协议？",
        "options": [
            {"key": "A", "text": "TCP"},
            {"key": "B", "text": "HTTP"},
            {"key": "C", "text": "UDP"},
        ],
        "answer": ["A"],
        "explanation": EXPLANATION,
        "knowledge_point": KNOWLEDGE_POINTS[0],
    }

    with pytest.raises(QuizValidationError) as exc:
        validate_generation(quiz, expected_count=8)

    assert any("多选题答案" in e for e in exc.value.errors)


def test_question_count_mismatch() -> None:
    with pytest.raises(QuizValidationError) as exc:
        validate_generation(make_quiz(7), expected_count=8)

    assert any("题目数量" in e for e in exc.value.errors)


def test_single_answer_must_be_in_options() -> None:
    quiz = make_quiz()
    quiz["questions"][0]["answer"] = "E"

    with pytest.raises(QuizValidationError) as exc:
        validate_generation(quiz, expected_count=8)

    assert any("选项" in e for e in exc.value.errors)


def test_judge_options_must_be_correct_and_wrong() -> None:
    quiz = make_quiz()
    quiz["questions"][2]["options"] = [
        {"key": "A", "text": "对"},
        {"key": "B", "text": "错"},
    ]

    with pytest.raises(QuizValidationError) as exc:
        validate_generation(quiz, expected_count=8)

    assert any("判断题" in e for e in exc.value.errors)


def test_judge_answer_string_is_normalized() -> None:
    quiz = make_quiz()
    quiz["questions"][2]["answer"] = "正确"
    quiz["questions"][5]["answer"] = "false"

    normalized = validate_generation(quiz, expected_count=8)

    assert normalized["questions"][2]["answer"] is True
    assert normalized["questions"][5]["answer"] is False


def test_duplicate_stem_is_rejected() -> None:
    quiz = make_quiz()
    quiz["questions"][1]["stem"] = "  " + quiz["questions"][0]["stem"] + "？"

    with pytest.raises(QuizValidationError) as exc:
        validate_generation(quiz, expected_count=8)

    assert any("重复" in e for e in exc.value.errors)


def test_knowledge_point_must_come_from_list() -> None:
    quiz = make_quiz()
    quiz["questions"][0]["knowledge_point"] = "不存在的知识点"

    with pytest.raises(QuizValidationError) as exc:
        validate_generation(quiz, expected_count=8)

    assert any("知识点" in e for e in exc.value.errors)


def test_at_least_three_knowledge_points() -> None:
    quiz = make_quiz()
    quiz["knowledge_points"] = [{"name": "三次握手流程"}, {"name": "标志位"}]

    with pytest.raises(QuizValidationError) as exc:
        validate_generation(quiz, expected_count=8)

    assert any("3" in e and "知识点" in e for e in exc.value.errors)


def test_explanation_too_short() -> None:
    quiz = make_quiz()
    quiz["questions"][0]["explanation"] = "太短"

    with pytest.raises(QuizValidationError) as exc:
        validate_generation(quiz, expected_count=8)

    assert any("讲解" in e for e in exc.value.errors)


def test_all_of_above_option_is_rejected() -> None:
    quiz = make_quiz()
    quiz["questions"][0]["options"][3]["text"] = "以上都对"

    with pytest.raises(QuizValidationError) as exc:
        validate_generation(quiz, expected_count=8)

    assert any("以上" in e for e in exc.value.errors)


def test_sensitive_word_is_fatal() -> None:
    quiz = copy.deepcopy(make_quiz())
    quiz["questions"][0]["stem"] = "涉及赌博的题干"

    with pytest.raises(QuizValidationError) as exc:
        validate_generation(quiz, expected_count=8)

    assert exc.value.fatal is True
    assert any("敏感" in e for e in exc.value.errors)


def test_duplicate_option_keys_rejected() -> None:
    quiz = make_quiz()
    quiz["questions"][0]["options"][1]["key"] = "A"

    with pytest.raises(QuizValidationError) as exc:
        validate_generation(quiz, expected_count=8)

    assert any("key" in e.lower() or "选项" in e for e in exc.value.errors)


def test_options_as_map_are_normalized() -> None:
    quiz = make_quiz()
    quiz["questions"][0]["options"] = {
        "A": "选项甲",
        "B": "选项乙",
        "C": "选项丙",
        "D": "选项丁",
    }

    normalized = validate_generation(quiz, expected_count=8)

    assert normalized["questions"][0]["options"] == [
        {"key": "A", "text": "选项甲"},
        {"key": "B", "text": "选项乙"},
        {"key": "C", "text": "选项丙"},
        {"key": "D", "text": "选项丁"},
    ]
    assert normalized["questions"][0]["answer"] == "A"


def test_boolean_type_and_string_options_are_normalized() -> None:
    quiz = make_quiz()
    question = quiz["questions"][2]
    question["type"] = "boolean"
    question["options"] = ["正确", "错误"]

    normalized = validate_generation(quiz, expected_count=8)

    judge = normalized["questions"][2]
    assert judge["type"] == "judge"
    assert judge["options"] == [
        {"key": "A", "text": "正确"},
        {"key": "B", "text": "错误"},
    ]
    assert judge["answer"] is True


def test_single_type_alias_and_string_options() -> None:
    quiz = make_quiz()
    question = quiz["questions"][0]
    question["type"] = "single_choice"
    question["options"] = ["选项甲", "选项乙", "选项丙", "选项丁"]
    question["answer"] = "C"

    normalized = validate_generation(quiz, expected_count=8)

    single = normalized["questions"][0]
    assert single["type"] == "single"
    assert [opt["key"] for opt in single["options"]] == ["A", "B", "C", "D"]
    assert single["answer"] == "C"


# ===== grounded 校验 =====

QUOTE = "TCP 三次握手需要客户端发送 SYN 报文"


def _evidence():
    return build_evidence_pack(
        [
            SearchResult(
                title="TCP 三次握手",
                url="https://example.com/tcp",
                summary=f"{QUOTE}并携带初始序列号。",
            )
        ],
        query="TCP",
    )


def _grounded_quiz(count: int = 8) -> dict:
    quiz = make_quiz(count)
    for question in quiz["questions"]:
        question["source_refs"] = ["S1"]
        question["evidence_quote"] = QUOTE
        question["confidence"] = "high"
    return quiz


def test_grounded_valid_payload_keeps_source_fields() -> None:
    quiz = validate_grounded_generation(
        _grounded_quiz(), expected_count=8, evidence=_evidence()
    )

    assert quiz["questions"][0]["source_refs"] == ["S1"]
    assert quiz["questions"][0]["evidence_quote"] == QUOTE
    assert quiz["questions"][0]["confidence"] == "high"


def test_grounded_forged_ref_is_rejected() -> None:
    quiz = _grounded_quiz()
    quiz["questions"][0]["source_refs"] = ["S9"]

    with pytest.raises(QuizValidationError) as exc:
        validate_grounded_generation(quiz, expected_count=8, evidence=_evidence())

    assert any("不存在的证据编号" in error for error in exc.value.errors)


def test_grounded_quote_must_match_evidence() -> None:
    quiz = _grounded_quiz()
    quiz["questions"][0]["evidence_quote"] = "完全不在证据中的一句话"

    with pytest.raises(QuizValidationError) as exc:
        validate_grounded_generation(quiz, expected_count=8, evidence=_evidence())

    assert any("无法在证据原文中匹配" in error for error in exc.value.errors)


def test_grounded_missing_source_is_rejected() -> None:
    quiz = _grounded_quiz()
    quiz["questions"][0]["source_refs"] = []

    with pytest.raises(QuizValidationError) as exc:
        validate_grounded_generation(quiz, expected_count=8, evidence=_evidence())

    assert any("source_refs" in error for error in exc.value.errors)


def test_grounded_refuse_branch() -> None:
    with pytest.raises(GroundingRefused) as exc:
        validate_grounded_generation(
            {
                "status": "refuse",
                "reason": "证据不足",
                "suggestions": ["换个说法"],
            },
            expected_count=8,
            evidence=_evidence(),
        )

    assert exc.value.reason == "证据不足"
    assert exc.value.suggestions == ["换个说法"]
