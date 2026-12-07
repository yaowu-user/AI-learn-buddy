from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import KnowledgeDocument, MistakeItem, QuizRecord

# 内置精选主题池：按“日期 + 用户”确定性轮换，保证每天有变化且零 AI 成本
DAILY_TOPIC_POOL: tuple[str, ...] = (
    # 编程
    "Python 列表与元组",
    "HTTP 与 HTTPS 的区别",
    "数据库索引原理",
    "TCP 三次握手",
    "进程与线程的区别",
    "Git 分支合并",
    "RESTful API 设计",
    "面向对象三大特性",
    "哈希表冲突解决",
    "浏览器输入 URL 后发生了什么",
    # 科学
    "光合作用",
    "牛顿三大定律",
    "相对论基础",
    "细胞的结构",
    "疫苗的作用原理",
    "光的波粒二象性",
    "板块运动与地震",
    "化学反应平衡",
    "基因与遗传",
    "黑洞的形成",
    # 历史
    "唐朝为什么灭亡",
    "丝绸之路的影响",
    "工业革命的影响",
    "秦朝统一的意义",
    "文艺复兴的核心",
    "冷战格局的形成",
    # 职场
    "高效会议方法",
    "向上沟通技巧",
    "项目管理三角",
    "结构化表达",
    "OKR 与 KPI 的区别",
    "时间管理四象限",
    # 语言
    "英语时态体系",
    "常见介词搭配",
    "写作逻辑连接词",
    "词根词缀记忆法",
    # 考试
    "行测资料分析技巧",
    "申论文章结构",
    "考研英语长难句",
    "教师资格证核心考点",
    # 生活
    "膳食营养搭配",
    "睡眠与生物钟",
    "家庭理财基础",
    "常见急救常识",
)

_GENERIC_TOPICS = {"未分类", "综合知识", "未知", "其他"}
_GENERIC_DOC_NAMES = {"未命名文档", "文档", "资料", "新建文档"}
_PUNCTUATION = re.compile(r"[\s，。！？、,.!?;；:：\"'“”‘’()（）\[\]【】]+")
_KB_REASON = "来自知识库"
_WEAK_REASON = "薄弱点"
_DAILY_REASON = "今日精选"


def _norm(text: str) -> str:
    return _PUNCTUATION.sub("", (text or "").lower())


def _valid_topic(text: str) -> bool:
    cleaned = (text or "").strip()
    if not cleaned or _norm(cleaned) in {_norm(item) for item in _GENERIC_TOPICS}:
        return False
    return 2 <= len(cleaned) <= 40


def document_topic(filename: str) -> str:
    """从文档名提取适合出题的主题，去掉日期、版本号、副本等噪声。"""
    stem = Path((filename or "").replace("\\", "/")).stem
    stem = re.sub(r"\((?:副本|\d+)\)|（(?:副本|\d+)）", " ", stem)
    stem = re.sub(r"[_\-]+", " ", stem)
    stem = re.sub(r"[，,]+", " ", stem)
    stem = re.sub(r"(?i)\bv(?:er)?\s*\d+(?:\.\d+)*\b", " ", stem)
    stem = re.sub(
        r"(?:^|\s)20\d{2}\s*[年\-./]?\s*"
        r"(?:\d{1,2}\s*[月\-./]\s*\d{1,2}\s*日?)?",
        " ",
        stem,
    )
    stem = re.sub(r"(?i)\b(final|copy|副本|最终版|修订版)\b", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" -_·")
    if not stem or stem in _GENERIC_DOC_NAMES:
        return ""
    return stem[:24]


def _user_offset(user_id: str) -> int:
    digest = hashlib.md5(user_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % len(DAILY_TOPIC_POOL)


def daily_topics(
    user_id: str,
    *,
    day: date,
    count: int,
    excluded: set[str],
) -> list[str]:
    if count <= 0:
        return []
    start = (day.toordinal() + _user_offset(user_id)) % len(DAILY_TOPIC_POOL)
    picked: list[str] = []
    picked_norms: set[str] = set()
    for step in range(len(DAILY_TOPIC_POOL)):
        topic = DAILY_TOPIC_POOL[(start + step) % len(DAILY_TOPIC_POOL)]
        key = _norm(topic)
        if key in excluded or key in picked_norms:
            continue
        picked.append(topic)
        picked_norms.add(key)
        if len(picked) >= count:
            break
    return picked


def _recent_topics(db: Session, user_id: str) -> set[str]:
    cutoff = datetime.utcnow() - timedelta(days=7)
    rows = db.scalars(
        select(QuizRecord.topic)
        .where(
            QuizRecord.user_id == user_id,
            QuizRecord.created_at >= cutoff,
        )
        .order_by(QuizRecord.created_at.desc())
        .limit(20)
    ).all()
    return {_norm(topic) for topic in rows if topic}


def _knowledge_topics(
    db: Session, user_id: str, limit: int
) -> tuple[list[str], bool]:
    docs = db.scalars(
        select(KnowledgeDocument)
        .where(
            KnowledgeDocument.user_id == user_id,
            KnowledgeDocument.status == "ready",
        )
        .order_by(KnowledgeDocument.created_at.desc())
        .limit(8)
    ).all()
    topics: list[str] = []
    for doc in docs:
        topic = document_topic(doc.filename)
        if topic:
            topics.append(topic)
        if len(topics) >= limit:
            break
    return topics, bool(docs)


def _weak_topics(db: Session, user_id: str, limit: int) -> list[str]:
    rows = db.execute(
        select(
            MistakeItem.knowledge_point,
            func.count().label("total"),
        )
        .where(
            MistakeItem.user_id == user_id,
            MistakeItem.mastered.is_(False),
        )
        .group_by(MistakeItem.knowledge_point)
        .order_by(func.count().desc(), MistakeItem.knowledge_point.asc())
        .limit(8)
    ).all()
    topics: list[str] = []
    for point, _total in rows:
        if _valid_topic(point):
            topics.append(point.strip())
        if len(topics) >= limit:
            break
    return topics


def build_topic_recommendations(
    db: Session,
    user_id: str,
    *,
    source: str = "auto",
    limit: int = 4,
    exclude: list[str] | None = None,
    day: date | None = None,
) -> dict:
    mode = source if source in {"auto", "web", "kb"} else "auto"
    size = max(1, min(int(limit), 6))
    excluded = {_norm(item) for item in (exclude or []) if _norm(item)}
    excluded |= _recent_topics(db, user_id)

    items: list[dict] = []
    used: set[str] = set()

    def add(topic: str, reason: str, kind: str, item_source: str) -> None:
        cleaned = (topic or "").strip()
        key = _norm(cleaned)
        if not cleaned or not key or key in excluded or key in used:
            return
        used.add(key)
        items.append(
            {
                "topic": cleaned[:40],
                "reason": reason,
                "kind": kind,
                "source": item_source,
            }
        )

    has_docs = False
    if mode in {"auto", "kb"}:
        knowledge, has_docs = _knowledge_topics(db, user_id, 2)
        for topic in knowledge:
            add(topic, _KB_REASON, "knowledge", "kb")

    if mode in {"auto", "web"}:
        for point in _weak_topics(db, user_id, 2):
            add(point, _WEAK_REASON, "weak_point", "web")
        remaining = size - len(items)
        if remaining > 0:
            for topic in daily_topics(
                user_id,
                day=day or date.today(),
                count=remaining,
                excluded=excluded | used,
            ):
                add(topic, _DAILY_REASON, "daily", "web")

    notice: str | None = None
    if mode == "kb":
        if not has_docs:
            notice = "no_knowledge_documents"
        elif not items:
            notice = "no_more_topics"

    return {
        "items": items[:size],
        "notice": notice,
        "generated_at": datetime.utcnow().isoformat() + "Z",
    }
