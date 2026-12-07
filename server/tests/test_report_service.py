from __future__ import annotations

from app.services.grading import grade_session
from app.services.report_service import build_local_report, merge_ai_copy
from app.store.session_store import Session


def make_session() -> Session:
    return Session(
        id="s1",
        client_id="c1",
        topic="TCP 三次握手",
        question_count=3,
        questions=[
            {
                "id": "q1",
                "seq": 1,
                "type": "single",
                "stem": "客户端第一个报文段的标志位是？",
                "options": [
                    {"key": "A", "text": "ACK"},
                    {"key": "B", "text": "SYN"},
                ],
                "answer": "B",
                "explanation": "第一次握手发送 SYN，表示请求建立连接。",
                "knowledge_point": "握手流程",
            },
            {
                "id": "q2",
                "seq": 2,
                "type": "single",
                "stem": "第二次握手的确认号等于？",
                "options": [
                    {"key": "A", "text": "客户端初始序列号"},
                    {"key": "B", "text": "客户端序列号 + 1"},
                ],
                "answer": "B",
                "explanation": "确认号是期望收到的下一个字节序号，因此是客户端 seq + 1。",
                "knowledge_point": "序列号",
            },
            {
                "id": "q3",
                "seq": 3,
                "type": "judge",
                "stem": "第三次握手可以携带数据。",
                "options": [
                    {"key": "A", "text": "正确"},
                    {"key": "B", "text": "错误"},
                ],
                "answer": True,
                "explanation": "第三次握手报文可以携带数据，这是常见考点。",
                "knowledge_point": "握手流程",
            },
        ],
        answers={
            "q1": {"selected": "B", "is_correct": True, "time_spent_ms": 3000},
            "q2": {"selected": "A", "is_correct": False, "time_spent_ms": 5000},
            "q3": {"selected": True, "is_correct": True, "time_spent_ms": 2000},
        },
    )


def test_build_local_report_numbers_and_structure() -> None:
    session = make_session()
    stats = grade_session(session)
    report = build_local_report(session, stats)

    assert report["score"] == 67
    assert report["accuracy"] == 0.667
    assert report["level"] == "及格"
    assert report["knowledge_points"] == stats["knowledge_points"]
    assert report["weak_points"][0]["name"] == "序列号"
    assert report["mistake_diagnosis"][0]["seq"] == 2
    assert report["mistake_diagnosis"][0]["your_answer"] == "A"
    assert report["mistake_diagnosis"][0]["correct_answer"] == "B"
    assert "下一个字节" in report["mistake_diagnosis"][0]["tip"]
    assert len(report["next_steps"]) >= 1
    assert "AI 生成" in report["disclaimer"]
    assert report["total_time_ms"] == 10000
    assert report["summary"]


def test_merge_ai_copy_keeps_numbers() -> None:
    session = make_session()
    report = build_local_report(session, grade_session(session))

    merged = merge_ai_copy(
        report,
        {
            "score": 100,
            "summary": "你对握手主流程掌握不错，但序列号计算仍是盲区。",
            "weak_points": [{"name": "序列号", "reason": "混淆了确认号的含义"}],
            "mistake_diagnosis": [
                {"seq": 2, "why_wrong": "把确认号当成了当前序号", "tip": "确认号 = 期望收到的下一个字节序号"}
            ],
            "next_steps": ["重画一次报文交换图", "隔天再做两道题"],
        },
    )

    assert merged["score"] == 67
    assert merged["accuracy"] == 0.667
    assert merged["summary"] == "你对握手主流程掌握不错，但序列号计算仍是盲区。"
    assert merged["weak_points"][0]["reason"] == "混淆了确认号的含义"
    assert merged["mistake_diagnosis"][0]["why_wrong"] == "把确认号当成了当前序号"
    assert merged["next_steps"] == ["重画一次报文交换图", "隔天再做两道题"]


def test_merge_ai_copy_ignores_empty_values() -> None:
    session = make_session()
    report = build_local_report(session, grade_session(session))
    original_summary = report["summary"]

    merged = merge_ai_copy(report, {"summary": "  ", "next_steps": []})

    assert merged["summary"] == original_summary
    assert merged["next_steps"] == report["next_steps"]
