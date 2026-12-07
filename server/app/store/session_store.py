from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field

from app.core.config import settings

# 生成/报告卡死判定阈值（秒）
STUCK_TASK_SECONDS = 120
# 纳入卡死兜底的 grounded 中间状态
ACTIVE_STATUSES = {
    "resolving",
    "retrieving",
    "searching",
    "generating",
    "validating",
    "verifying",
}


@dataclass
class Session:
    """P0 的唯一数据存储对象：全部会话状态都在进程内存里，服务重启即失效。"""

    id: str
    client_id: str
    topic: str
    difficulty: str = "normal"
    question_count: int = 8
    question_types: list[str] = field(default_factory=lambda: ["single", "judge"])
    status: str = "queued"
    progress_done: int = 0
    progress_total: int = 8
    title: str = ""
    knowledge_points: list[str] = field(default_factory=list)
    questions: list[dict] = field(default_factory=list)
    answers: dict[str, dict] = field(default_factory=dict)
    report: dict | None = None
    report_status: str | None = None
    local_stats: dict | None = None
    share_id: str | None = None
    error_message: str | None = None
    force_mock: bool = False
    # ===== grounded 出题 =====
    stage: str = ""
    stage_detail: str = ""
    # ===== 检索 Agent =====
    input_type: str = "keyword"
    source_url: str | None = None
    locale: str = "global"
    source_mode: str = "auto"
    knowledge_used: bool = False
    retrieval_plan: dict | None = None
    tool_trace: list[dict] = field(default_factory=list)
    topic_resolution: dict | None = None
    confirmed_topic: str | None = None
    confirmed_domain: str | None = None
    evidence: list[dict] = field(default_factory=list)
    as_of: str | None = None
    freshness: str | None = None
    dropped_count: int = 0
    error: dict | None = None
    ungrounded: bool = False
    # 错题重练标记：用于报告完成后按知识点联动掌握状态
    practice: bool = False
    practice_points: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    expires_at: float = field(default_factory=lambda: time.time() + 86400)
    generating_started_at: float | None = None
    active_started_at: float | None = None
    reporting_started_at: float | None = None


def topic_key(topic: str) -> str:
    """主题幂等键：去掉空白并转小写。"""
    return "".join(topic.lower().split())


class SessionStore:
    def __init__(
        self,
        *,
        ttl_hours: float = 24,
        max_count: int = 1000,
        clock=time.time,
    ) -> None:
        self._sessions: dict[str, Session] = {}
        self._share_index: dict[str, str] = {}
        self._lock = threading.RLock()
        self._ttl_seconds = ttl_hours * 3600
        self._max_count = max_count
        self._clock = clock

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def create(
        self,
        *,
        client_id: str,
        topic: str,
        difficulty: str = "normal",
        question_count: int = 8,
        question_types: list[str] | None = None,
        force_mock: bool = False,
        input_type: str = "keyword",
        source_url: str | None = None,
        locale: str = "global",
        source_mode: str = "auto",
    ) -> Session:
        now = self._clock()
        with self._lock:
            self._purge_locked(now)
            session = Session(
                id=uuid.uuid4().hex,
                client_id=client_id,
                topic=topic.strip(),
                difficulty=difficulty,
                question_count=question_count,
                question_types=list(question_types or ["single", "judge"]),
                progress_total=question_count,
                force_mock=force_mock,
                input_type=input_type,
                source_url=source_url,
                locale=locale,
                source_mode=source_mode,
                created_at=now,
                updated_at=now,
                expires_at=now + self._ttl_seconds,
            )
            self._sessions[session.id] = session
            self._enforce_capacity_locked()
            return session

    def get(self, session_id: str) -> Session | None:
        now = self._clock()
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            if session.expires_at <= now:
                self._delete_locked(session)
                return None
            self._recover_stuck_locked(session, now)
            return session

    def find_recent(self, client_id: str, key: str, *, within_seconds: float = 60) -> Session | None:
        now = self._clock()
        normalized = topic_key(key)
        with self._lock:
            self._purge_locked(now)
            candidates = [
                s
                for s in self._sessions.values()
                if s.client_id == client_id
                and topic_key(s.topic) == normalized
                and now - s.created_at <= within_seconds
                and s.status not in {"failed", "expired", "unverifiable"}
            ]
            if not candidates:
                return None
            return max(candidates, key=lambda s: s.created_at)

    def bind_share(self, session: Session, share_id: str) -> None:
        with self._lock:
            session.share_id = share_id
            session.updated_at = self._clock()
            self._share_index[share_id] = session.id

    def get_by_share(self, share_id: str) -> Session | None:
        with self._lock:
            session_id = self._share_index.get(share_id)
        if not session_id:
            return None
        return self.get(session_id)

    def find_question(self, question_id: str) -> tuple[Session, dict] | None:
        now = self._clock()
        with self._lock:
            for session in self._sessions.values():
                if session.expires_at <= now:
                    continue
                for question in session.questions:
                    if question.get("id") == question_id:
                        return session, question
        return None

    def count(self) -> int:
        with self._lock:
            self._purge_locked(self._clock())
            return len(self._sessions)

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._share_index.clear()

    # ---------- 内部方法（调用方需持有锁） ----------

    def _purge_locked(self, now: float) -> None:
        expired = [s for s in self._sessions.values() if s.expires_at <= now]
        for session in expired:
            self._delete_locked(session)

    def _enforce_capacity_locked(self) -> None:
        while len(self._sessions) > self._max_count:
            oldest = min(self._sessions.values(), key=lambda s: s.created_at)
            self._delete_locked(oldest)

    def _delete_locked(self, session: Session) -> None:
        self._sessions.pop(session.id, None)
        if session.share_id:
            self._share_index.pop(session.share_id, None)

    def _recover_stuck_locked(self, session: Session, now: float) -> None:
        """卡死任务兜底：超过 2 分钟未完成的任务置为失败，避免前端永久 loading。"""
        if session.status in ACTIVE_STATUSES:
            started = session.active_started_at or session.generating_started_at
            if started and now - started > STUCK_TASK_SECONDS:
                session.status = "failed"
                session.error_message = "出题超时，请重试"
                session.error = {
                    "code": "generation_timeout",
                    "message": "出题超时，请重试",
                    "suggestions": ["重试一次", "减少题目数量后再试"],
                }
                session.active_started_at = None
                session.generating_started_at = None
                session.updated_at = now
        elif (
            session.status == "generating"
            and session.generating_started_at
            and now - session.generating_started_at > STUCK_TASK_SECONDS
        ):
            session.status = "failed"
            session.error_message = "出题超时，请重试"
            session.updated_at = now
        elif (
            session.status == "reporting"
            and session.reporting_started_at
            and now - session.reporting_started_at > STUCK_TASK_SECONDS
        ):
            session.status = "report_failed"
            session.report_status = "failed"
            session.error_message = "报告生成超时，请重试"
            session.updated_at = now


store = SessionStore(
    ttl_hours=settings.session_ttl_hours,
    max_count=settings.session_max_count,
)


def get_store() -> SessionStore:
    return store
