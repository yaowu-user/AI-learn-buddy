from __future__ import annotations

import json

SYSTEM_TEMPLATE = """你是一名事实核查员。请逐题判断题目答案是否能被给定证据明确支持，并只输出一个 json 对象。

核查规则：
1. 只能依据 <evidence> 中的证据判断，不得使用你自己的记忆。
2. 如果证据没有覆盖题目考查的事实，或答案与证据冲突，则该题 supported=false。
3. 每道题都必须返回一条结果，seq 与输入题号一致。
4. overall_confidence 只能是 high、medium 或 low。
5. 只输出 json，不要输出 markdown 代码块、解释或多余文字。

<evidence>
{evidence}
</evidence>

输出 json 结构：
{{
  "items": [
    {{"seq": 1, "supported": true, "reason": "证据中明确说明……"}}
  ],
  "overall_confidence": "high"
}}"""

USER_TEMPLATE = """题目与标准答案（共 {count} 题）：
{payload}

请逐题核对并输出 json。"""


def build_fact_check_prompt(
    *,
    topic: str,
    questions: list[dict],
    evidence_text: str,
) -> tuple[str, str]:
    items = []
    for index, question in enumerate(questions, start=1):
        items.append(
            {
                "seq": index,
                "type": question.get("type"),
                "stem": question.get("stem"),
                "options": question.get("options"),
                "answer": question.get("answer"),
                "explanation": question.get("explanation"),
            }
        )
    payload = json.dumps({"topic": topic, "items": items}, ensure_ascii=False)
    system = SYSTEM_TEMPLATE.format(evidence=evidence_text)
    user = USER_TEMPLATE.format(count=len(items), payload=payload)
    return system, user
