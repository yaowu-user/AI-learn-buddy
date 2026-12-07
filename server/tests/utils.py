from __future__ import annotations

import time

from fastapi.testclient import TestClient

EXPLANATION = (
    "第一次握手客户端发送 SYN 报文并携带初始序列号，表示请求建立连接。"
    "常见误区是把 ACK 提前到第一次握手，实际上 ACK 出现在第二次握手中。"
)

KNOWLEDGE_POINTS = ["三次握手流程", "标志位", "序列号与确认号"]


def make_quiz_payload(count: int = 8, topic: str = "TCP 三次握手") -> dict:
    questions = []
    for i in range(count):
        kp = KNOWLEDGE_POINTS[i % len(KNOWLEDGE_POINTS)]
        if i % 3 == 2:
            questions.append(
                {
                    "type": "judge",
                    "stem": f"{topic}判断陈述第{i}条",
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
                    "stem": f"{topic}单选问题第{i}条",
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
        "title": f"{topic}闯关",
        "knowledge_points": [{"name": k} for k in KNOWLEDGE_POINTS],
        "questions": questions,
    }


def auth_headers(client: TestClient, client_id: str = "client-test") -> dict[str, str]:
    resp = client.post("/api/v1/auth/anonymous", json={"client_id": client_id})
    assert resp.status_code == 200, resp.text
    token = resp.json()["data"]["anon_token"]
    return {"Authorization": f"Bearer {token}"}


def create_quiz(
    client: TestClient,
    headers: dict[str, str],
    *,
    topic: str = "TCP 三次握手",
    count: int = 8,
    mock: bool = True,
):
    return client.post(
        f"/api/v1/sessions?mock={'true' if mock else 'false'}",
        json={"topic": topic, "question_count": count, "difficulty": "normal"},
        headers=headers,
    )


def wait_session(
    client: TestClient,
    headers: dict[str, str],
    session_id: str,
    *,
    timeout: float = 5.0,
) -> dict:
    deadline = time.time() + timeout
    last: dict | None = None
    while time.time() < deadline:
        resp = client.get(f"/api/v1/sessions/{session_id}", headers=headers)
        assert resp.status_code == 200, resp.text
        last = resp.json()["data"]
        if last["status"] in {"ready", "failed"}:
            return last
        time.sleep(0.02)
    raise AssertionError(f"session 未在 {timeout}s 内就绪：{last}")


def submit_answers(
    client: TestClient,
    headers: dict[str, str],
    session_id: str,
    questions: list[dict],
    *,
    wrong_seqs: tuple[int, ...] = (),
    limit: int | None = None,
):
    answers = []
    for question in questions[: limit or len(questions)]:
        selected = question["answer"]
        if question["seq"] in wrong_seqs:
            if question["type"] == "single":
                selected = next(
                    opt["key"] for opt in question["options"] if opt["key"] != question["answer"]
                )
            else:
                selected = not question["answer"]
        answers.append(
            {
                "question_id": question["id"],
                "selected": selected,
                "time_spent_ms": 2000,
            }
        )
    return client.post(
        f"/api/v1/sessions/{session_id}/answers",
        json={"answers": answers},
        headers=headers,
    )


def wait_report(
    client: TestClient,
    headers: dict[str, str],
    session_id: str,
    *,
    timeout: float = 5.0,
) -> dict:
    deadline = time.time() + timeout
    last: dict | None = None
    while time.time() < deadline:
        resp = client.get(f"/api/v1/sessions/{session_id}/report", headers=headers)
        assert resp.status_code == 200, resp.text
        last = resp.json()["data"]
        if last["status"] in {"ready", "failed"}:
            return last
        time.sleep(0.02)
    raise AssertionError(f"报告未在 {timeout}s 内完成：{last}")
