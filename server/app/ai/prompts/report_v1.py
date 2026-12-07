from __future__ import annotations

import json

from app.store.session_store import Session

PROMPT_VERSION = "report-v1"

SYSTEM = """你是一名学习复盘助手，负责把服务端已经算好的答题统计写成简短、具体、可执行的中文复盘文案。

硬性要求：
1. 只输出一个 JSON 对象，不要输出 markdown 代码块或解释。
2. 禁止修改服务端给出的分数、正确率、知识点掌握度与错题清单，这些数字已经确定。
3. 输出字段：summary（一句话总结，60 字以内）、weak_points（数组，元素含 name 与 reason）、mistake_diagnosis（数组，元素含 seq、why_wrong、tip）、next_steps（1–5 条字符串）。
4. weak_points 只能引用统计中掌握度小于 1 的知识点，name 必须与统计中的名称完全一致。
5. mistake_diagnosis 的 seq 必须来自错题清单，不得编造题号。
6. 文案不要指责用户；用“盲区”“建议复习”等中性表达，基于错题讲解给出具体建议。"""


def build_report_prompt(session: Session, stats: dict) -> tuple[str, str]:
    payload = {
        "题目总数": stats["total"],
        "答对题数": stats["correct"],
        "分数": stats["score"],
        "正确率": stats["accuracy"],
        "知识点": stats["knowledge_points"],
        "错题": [
            {
                "seq": item["seq"],
                "题干": item["stem"],
                "你的答案": item["your_answer"],
                "正确答案": item["correct_answer"],
                "讲解": item["explanation"],
                "知识点": item["knowledge_point"],
            }
            for item in stats["mistakes"]
        ],
    }
    user = (
        f"学习主题：{session.topic}\n"
        "以下是服务端计算好的答题统计（数字不可修改）：\n"
        f"{json.dumps(payload, ensure_ascii=False)}\n"
        "请输出复盘文案 JSON。"
    )
    return SYSTEM, user
