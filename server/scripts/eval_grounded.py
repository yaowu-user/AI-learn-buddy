"""离线评测：验证 grounded 出题链路在固定主题集上的行为。

用法（在 server 目录下）：
    .\\venv\\Scripts\\python.exe scripts/eval_grounded.py

脚本默认使用 MockProvider + MockSearchProvider，不会访问网络或消耗额度。
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai.evidence import build_evidence_pack  # noqa: E402
from app.ai.provider import MockProvider  # noqa: E402
from app.ai.quiz_ai import generate_grounded_quiz  # noqa: E402
from app.ai.search import MockSearchProvider  # noqa: E402
from app.ai.topic_resolver import resolve_topic  # noqa: E402

TOPICS = [
    "Harness Engineering",
    "TCP 三次握手",
    "光合作用",
    "MCP 协议",
    "RAG 检索增强生成",
    "数据库索引",
    "费曼学习法",
    "唐朝为什么灭亡",
    "量子纠缠",
    "区块链共识机制",
    "HTTP/3 QUIC",
    "Transformer 注意力机制",
    "Docker 容器隔离",
    "Kubernetes 调度",
    "函数式编程",
    "复利效应",
    "免疫系统",
    "博弈论纳什均衡",
    "操作系统虚拟内存",
    "大语言模型微调",
]

QUESTION_COUNT = 5


def _check_harness(topic: str, resolution) -> tuple[str, str, list[str]]:
    problems: list[str] = []
    if "AI" not in resolution.domain and "Agent" not in resolution.domain:
        problems.append(f"领域判定未覆盖 AI：{resolution.domain}")
    candidate_domains = " ".join(item.domain for item in resolution.candidates)
    if "Agent" not in candidate_domains:
        problems.append("候选方向缺少 AI Agent")
    return "Harness Engineering", "AI Agent 工程", problems


async def evaluate() -> int:
    provider = MockProvider()
    search = MockSearchProvider()
    problems: list[str] = []

    for topic in TOPICS:
        resolution, _ = await resolve_topic(provider, topic)
        canonical = resolution.canonical_topic
        domain = resolution.domain
        if not domain.strip():
            problems.append(f"{topic}: 领域为空")

        if topic == "Harness Engineering":
            canonical, domain, harness_problems = _check_harness(topic, resolution)
            problems.extend(f"{topic}: {item}" for item in harness_problems)

        results = await search.search(
            canonical, count=6, freshness="noLimit"
        )
        pack = build_evidence_pack(results, query=canonical)
        if not pack.items:
            problems.append(f"{topic}: 未检索到证据")
            continue

        result = await generate_grounded_quiz(
            topic=canonical,
            domain=domain,
            count=QUESTION_COUNT,
            difficulty="normal",
            question_types=["single", "judge"],
            provider=provider,
            evidence=pack,
        )

        if not result.questions:
            problems.append(f"{topic}: 没有生成题目")
            continue
        for question in result.questions:
            seq = question.get("seq", "?")
            sources = question.get("sources") or []
            if not sources:
                problems.append(f"{topic} 第 {seq} 题缺少来源")
            for source in sources:
                url = str(source.get("url") or "")
                if not url.startswith(("http://", "https://")):
                    problems.append(f"{topic} 第 {seq} 题来源不可回溯：{url}")
            refs = set(question.get("source_refs") or [])
            if not refs <= pack.refs:
                problems.append(f"{topic} 第 {seq} 题引用了证据包外的编号")
            if not question.get("evidence_quote"):
                problems.append(f"{topic} 第 {seq} 题缺少证据原文")
            if "url" in question:
                problems.append(f"{topic} 第 {seq} 题包含模型自造 URL")

    if problems:
        print("FAILED")
        for item in problems:
            print(f"- {item}")
        return 1

    print(f"PASSED：{len(TOPICS)} 个主题全部通过 grounded 出题检查")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(evaluate()))
