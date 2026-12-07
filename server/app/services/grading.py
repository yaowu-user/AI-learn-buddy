from __future__ import annotations

from typing import Any

from app.store.session_store import Session


def normalize_selected(q_type: str, value: Any) -> str | bool | list[str] | None:
    if value is None:
        return None
    if q_type == "multiple":
        if isinstance(value, (list, tuple, set)):
            items = [str(item).strip().upper() for item in value if str(item).strip()]
        else:
            text = str(value).strip().upper()
            if text.isalpha() and len(text) > 1:
                items = list(text)
            else:
                items = [
                    part.strip()
                    for part in text.replace("，", ",").replace("、", ",").split(",")
                    if part.strip()
                ]
        cleaned = sorted({item for item in items if item})
        return cleaned or None
    if q_type == "judge":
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
    text = str(value).strip().upper()
    return text or None


def format_answer(q_type: str, value: Any) -> str:
    normalized = normalize_selected(q_type, value)
    if normalized is None:
        return "未作答"
    if q_type == "judge":
        return "正确" if normalized else "错误"
    if q_type == "multiple" and isinstance(normalized, list):
        return "、".join(normalized)
    return str(normalized)


def is_correct(question: dict, selected: Any) -> bool:
    q_type = question.get("type", "single")
    normalized = normalize_selected(q_type, selected)
    if normalized is None:
        return False
    correct = normalize_selected(q_type, question.get("answer"))
    if q_type == "multiple":
        return isinstance(normalized, list) and isinstance(correct, list) and normalized == correct
    return normalized == correct


def _level(score: int) -> str:
    if score >= 90:
        return "优秀"
    if score >= 70:
        return "良好"
    if score >= 60:
        return "及格"
    return "待加强"


def grade_session(session: Session) -> dict:
    """服务端唯一判分入口：以内存中的 question.answer 为准重算，客户端结果只用于展示。"""
    questions = sorted(session.questions, key=lambda q: q.get("seq", 0))
    total = len(questions)
    correct_count = 0
    answered = 0
    total_time = 0

    point_order: list[str] = []
    point_agg: dict[str, dict] = {}
    mistakes: list[dict] = []

    for question in questions:
        question_id = question["id"]
        answer_record = session.answers.get(question_id)
        selected = answer_record.get("selected") if answer_record else None
        correct = bool(answer_record) and is_correct(question, selected)
        if answer_record:
            answered += 1
            total_time += int(answer_record.get("time_spent_ms") or 0)
        if correct:
            correct_count += 1

        point = question.get("knowledge_point") or "未分类"
        if point not in point_agg:
            point_order.append(point)
            point_agg[point] = {"name": point, "total": 0, "correct": 0}
        point_agg[point]["total"] += 1
        if correct:
            point_agg[point]["correct"] += 1

        if not correct:
            mistakes.append(
                {
                    "seq": question.get("seq"),
                    "question_id": question_id,
                    "stem": question.get("stem", ""),
                    "your_answer": format_answer(question.get("type", "single"), selected),
                    "correct_answer": format_answer(
                        question.get("type", "single"), question.get("answer")
                    ),
                    "explanation": question.get("explanation", ""),
                    "knowledge_point": point,
                    "time_spent_ms": int((answer_record or {}).get("time_spent_ms") or 0),
                }
            )

    score = round(correct_count / total * 100) if total else 0
    accuracy = round(correct_count / total, 3) if total else 0.0
    knowledge_points = [
        {
            "name": item["name"],
            "total": item["total"],
            "correct": item["correct"],
            "mastery": round(item["correct"] / item["total"], 3) if item["total"] else 0.0,
        }
        for item in (point_agg[name] for name in point_order)
    ]

    return {
        "score": score,
        "accuracy": accuracy,
        "level": _level(score),
        "correct": correct_count,
        "total": total,
        "answered": answered,
        "knowledge_points": knowledge_points,
        "mistakes": mistakes,
        "total_time_ms": total_time,
        "avg_time_ms": round(total_time / answered) if answered else 0,
    }
