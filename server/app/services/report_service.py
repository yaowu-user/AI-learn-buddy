from __future__ import annotations

from typing import Any

from app.store.session_store import Session

DISCLAIMER = "本报告由 AI 生成，仅供参考，请以权威教材为准。"


def build_local_report(session: Session, stats: dict) -> dict:
    """本地统计版报告：所有数字由服务端计算，AI 只负责文案。"""
    weak_points: list[dict] = []
    for point in stats["knowledge_points"]:
        if point["mastery"] >= 1:
            continue
        related = [
            m["seq"]
            for m in stats["mistakes"]
            if m["knowledge_point"] == point["name"]
        ]
        weak_points.append(
            {
                "name": point["name"],
                "reason": f"该知识点正确率 {int(round(point['mastery'] * 100))}%，建议重点复习。",
                "question_seqs": related,
            }
        )

    mistake_diagnosis = [
        {
            "seq": item["seq"],
            "stem": item["stem"],
            "knowledge_point": item["knowledge_point"],
            "your_answer": item["your_answer"],
            "correct_answer": item["correct_answer"],
            "why_wrong": f"正确答案是 {item['correct_answer']}，你选择了 {item['your_answer']}。",
            "tip": item["explanation"],
        }
        for item in stats["mistakes"]
    ]

    weak_names = [item["name"] for item in weak_points]
    if weak_names:
        summary = (
            f"本次共 {stats['total']} 题，答对 {stats['correct']} 题，掌握度 {stats['score']} 分。"
            f"薄弱点集中在：{'、'.join(weak_names)}。"
        )
        next_steps = [
            f"复习薄弱知识点：{'、'.join(weak_names)}",
            f"隔天再做一组「{session.topic}」的题巩固",
            "把错题讲解用自己的话复述一遍，确认真正理解",
        ]
    else:
        summary = (
            f"本次共 {stats['total']} 题，全部答对，掌握度 {stats['score']} 分，表现稳定。"
        )
        next_steps = [
            f"隔天再测一次「{session.topic}」，巩固长期记忆",
            "尝试把核心概念讲给别人听，检验是否真正掌握",
        ]

    return {
        "score": stats["score"],
        "accuracy": stats["accuracy"],
        "level": stats["level"],
        "summary": summary,
        "knowledge_points": stats["knowledge_points"],
        "weak_points": weak_points,
        "mistake_diagnosis": mistake_diagnosis,
        "next_steps": next_steps,
        "disclaimer": DISCLAIMER,
        "total_time_ms": stats["total_time_ms"],
    }


def merge_ai_copy(report: dict, ai_copy: Any) -> dict:
    """只合并文案字段，分数 / 正确率 / 掌握度 / 错题清单保持服务端计算结果。"""
    if not isinstance(ai_copy, dict):
        return report

    merged = _copy_report(report)

    summary = str(ai_copy.get("summary") or "").strip()
    if summary:
        merged["summary"] = summary

    reasons = {
        str(item.get("name") or "").strip(): str(item.get("reason") or "").strip()
        for item in ai_copy.get("weak_points") or []
        if isinstance(item, dict)
    }
    for point in merged["weak_points"]:
        reason = reasons.get(point["name"])
        if reason:
            point["reason"] = reason

    diagnosis = {
        item.get("seq"): item
        for item in ai_copy.get("mistake_diagnosis") or []
        if isinstance(item, dict)
    }
    for item in merged["mistake_diagnosis"]:
        patch = diagnosis.get(item["seq"])
        if not patch:
            continue
        why_wrong = str(patch.get("why_wrong") or "").strip()
        tip = str(patch.get("tip") or "").strip()
        if why_wrong:
            item["why_wrong"] = why_wrong
        if tip:
            item["tip"] = tip

    next_steps = [
        str(step).strip()
        for step in ai_copy.get("next_steps") or []
        if str(step).strip()
    ]
    if 1 <= len(next_steps) <= 5:
        merged["next_steps"] = next_steps

    return merged


def _copy_report(report: dict) -> dict:
    return {
        **report,
        "knowledge_points": [dict(item) for item in report["knowledge_points"]],
        "weak_points": [dict(item) for item in report["weak_points"]],
        "mistake_diagnosis": [dict(item) for item in report["mistake_diagnosis"]],
        "next_steps": list(report["next_steps"]),
    }
