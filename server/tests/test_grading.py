from __future__ import annotations

from app.services.grading import grade_session, is_correct, normalize_selected
from app.store.session_store import Session


def question(seq: int, qtype: str, answer, kp: str = "知识点A") -> dict:
    return {
        "id": f"q{seq}",
        "seq": seq,
        "type": qtype,
        "stem": f"第 {seq} 题",
        "options": [
            {"key": "A", "text": "选项一"},
            {"key": "B", "text": "选项二"},
        ],
        "answer": answer,
        "explanation": "讲解内容",
        "knowledge_point": kp,
    }


def make_session() -> Session:
    return Session(
        id="s1",
        client_id="c1",
        topic="TCP 三次握手",
        question_count=4,
        questions=[
            question(1, "single", "A", "流程"),
            question(2, "single", "B", "流程"),
            question(3, "judge", True, "标志位"),
            question(4, "judge", False, "序列号"),
        ],
        answers={
            "q1": {"selected": "A", "is_correct": True, "time_spent_ms": 3000},
            "q2": {"selected": "A", "is_correct": False, "time_spent_ms": 5000},
            "q3": {"selected": True, "is_correct": True, "time_spent_ms": 2000},
            "q4": {"selected": True, "is_correct": False, "time_spent_ms": 4000},
        },
    )


def test_normalize_selected_judge_variants() -> None:
    assert normalize_selected("judge", "正确") is True
    assert normalize_selected("judge", "错误") is False
    assert normalize_selected("judge", "true") is True
    assert normalize_selected("judge", "false") is False
    assert normalize_selected("judge", 1) is True
    assert normalize_selected("judge", "maybe") is None


def test_normalize_selected_single() -> None:
    assert normalize_selected("single", " b ") == "B"
    assert normalize_selected("single", None) is None


def test_normalize_selected_multiple() -> None:
    assert normalize_selected("multiple", ["C", "A"]) == ["A", "C"]
    assert normalize_selected("multiple", "A,C") == ["A", "C"]
    assert normalize_selected("multiple", "AC") == ["A", "C"]
    assert normalize_selected("multiple", "A") == ["A"]


def test_is_correct_multiple() -> None:
    multiple = question(3, "multiple", ["A", "C"])
    multiple["options"] = [
        {"key": "A", "text": "甲"},
        {"key": "B", "text": "乙"},
        {"key": "C", "text": "丙"},
        {"key": "D", "text": "丁"},
    ]

    assert is_correct(multiple, ["C", "A"]) is True
    assert is_correct(multiple, "A,C") is True
    assert is_correct(multiple, ["A"]) is False
    assert is_correct(multiple, ["A", "B"]) is False


def test_is_correct() -> None:
    single = question(1, "single", "A")
    judge = question(2, "judge", True)

    assert is_correct(single, "a") is True
    assert is_correct(single, "B") is False
    assert is_correct(judge, "正确") is True
    assert is_correct(judge, False) is False


def test_grade_session_core_numbers() -> None:
    stats = grade_session(make_session())

    assert stats["correct"] == 2
    assert stats["total"] == 4
    assert stats["answered"] == 4
    assert stats["score"] == 50
    assert stats["accuracy"] == 0.5
    assert stats["level"] == "待加强"
    assert stats["total_time_ms"] == 14000
    assert stats["avg_time_ms"] == 3500


def test_grade_session_knowledge_points() -> None:
    stats = grade_session(make_session())
    by_name = {item["name"]: item for item in stats["knowledge_points"]}

    assert by_name["流程"] == {"name": "流程", "total": 2, "correct": 1, "mastery": 0.5}
    assert by_name["标志位"]["mastery"] == 1.0
    assert by_name["序列号"]["mastery"] == 0.0


def test_grade_session_mistakes() -> None:
    stats = grade_session(make_session())
    seqs = [item["seq"] for item in stats["mistakes"]]

    assert seqs == [2, 4]
    assert stats["mistakes"][0]["your_answer"] == "A"
    assert stats["mistakes"][0]["correct_answer"] == "B"
    assert stats["mistakes"][1]["your_answer"] == "正确"
    assert stats["mistakes"][1]["correct_answer"] == "错误"


def test_score_100_level() -> None:
    session = make_session()
    session.answers["q2"] = {"selected": "B", "is_correct": True, "time_spent_ms": 1000}
    session.answers["q4"] = {"selected": False, "is_correct": True, "time_spent_ms": 1000}

    stats = grade_session(session)

    assert stats["score"] == 100
    assert stats["level"] == "优秀"
    assert stats["mistakes"] == []


def test_unanswered_counts_as_wrong() -> None:
    session = make_session()
    session.answers.pop("q4")

    stats = grade_session(session)

    assert stats["correct"] == 2
    assert stats["answered"] == 3
    assert stats["score"] == 50
    assert [m["seq"] for m in stats["mistakes"]] == [2, 4]
