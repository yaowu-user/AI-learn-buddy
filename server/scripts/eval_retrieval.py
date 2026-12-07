"""离线评测：验证检索 Agent 在固定输入集上的工具选择与证据可回溯性。

用法（在 server 目录下）：
    .\\venv\\Scripts\\python.exe scripts/eval_retrieval.py

脚本默认使用 Mock 检索工具与 MockProvider，不访问网络、不消耗额度。
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai.provider import MockProvider  # noqa: E402
from app.ai.quiz_ai import generate_grounded_quiz  # noqa: E402
from app.ai.retrieval.agent import run_research  # noqa: E402
from app.ai.retrieval.input import resolve_locale  # noqa: E402

QUESTION_COUNT = 5

CASES = [
    {
        "name": "新术语（Harness Engineering）",
        "topic": "Harness Engineering",
        "domain": "AI Agent",
        "input_type": "keyword",
        "source_url": None,
        "expect_first_tool": "tavily_search_deep",
    },
    {
        "name": "中文常见主题",
        "topic": "TCP 三次握手",
        "domain": "计算机网络",
        "input_type": "keyword",
        "source_url": None,
        "expect_first_tool": "tavily_search_quick",
    },
    {
        "name": "英文常见主题",
        "topic": "Photosynthesis",
        "domain": "生物学",
        "input_type": "keyword",
        "source_url": None,
        "expect_first_tool": "tavily_search_deep",
    },
    {
        "name": "网页链接",
        "topic": "https://example.com/ai-agent-harness",
        "domain": "网页内容",
        "input_type": "url",
        "source_url": "https://example.com/ai-agent-harness",
        "expect_first_tool": "tavily_extract",
    },
    {
        "name": "网页提取失败回退",
        "topic": "https://example.com/broken-page",
        "domain": "网页内容",
        "input_type": "url",
        "source_url": "https://example.com/broken-page",
        "expect_first_tool": "tavily_extract",
    },
]


async def evaluate() -> int:
    provider = MockProvider()
    locale = resolve_locale("zh-CN")
    problems: list[str] = []

    for case in CASES:
        name = case["name"]
        outcome = await run_research(
            topic=case["topic"],
            domain=case["domain"],
            input_type=case["input_type"],
            source_url=case["source_url"],
            locale=locale,
            force_mock=True,
        )

        if not outcome.evidence.items:
            problems.append(f"{name}: 没有检索到证据")
            continue
        if not outcome.tool_trace:
            problems.append(f"{name}: 没有工具轨迹")
            continue

        first_tool = outcome.tool_trace[0]["tool"]
        if first_tool != case["expect_first_tool"]:
            problems.append(
                f"{name}: 首选工具应为 {case['expect_first_tool']}，实际 {first_tool}"
            )

        for item in outcome.evidence.items:
            if not item.url.startswith(("http://", "https://")):
                problems.append(f"{name}: 证据来源不可回溯：{item.url}")
            if item.source_type not in {"search", "extract"}:
                problems.append(f"{name}: 证据来源类型非法：{item.source_type}")

        result = await generate_grounded_quiz(
            topic=outcome.evidence.items[0].title,
            domain=case["domain"],
            count=QUESTION_COUNT,
            difficulty="normal",
            question_types=["single", "judge"],
            provider=provider,
            evidence=outcome.evidence,
        )

        if not result.questions:
            problems.append(f"{name}: 没有生成题目")
            continue
        for question in result.questions:
            seq = question.get("seq", "?")
            sources = question.get("sources") or []
            if not sources:
                problems.append(f"{name} 第 {seq} 题缺少来源")
            refs = set(question.get("source_refs") or [])
            if not refs <= outcome.evidence.refs:
                problems.append(f"{name} 第 {seq} 题引用了证据包外的编号")
            if "url" in question:
                problems.append(f"{name} 第 {seq} 题包含模型自造 URL")

    if problems:
        print("FAILED")
        for item in problems:
            print(f"- {item}")
        return 1

    print(
        f"PASSED：{len(CASES)} 个检索用例全部通过（工具选择、来源可回溯、无来源题目为 0）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(evaluate()))
