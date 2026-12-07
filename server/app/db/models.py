from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow


def _uuid() -> str:
    return uuid.uuid4().hex


class AppUser(Base):
    __tablename__ = "app_user"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    openid: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    unionid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    nickname: Mapped[str] = mapped_column(String(32), default="闯关同学")
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    coins: Mapped[int] = mapped_column(Integer, default=0)
    sign_streak: Mapped[int] = mapped_column(Integer, default=0)
    last_sign_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[int] = mapped_column(SmallInteger, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    last_login_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    devices: Mapped[list["UserDevice"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    records: Mapped[list["QuizRecord"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    mistakes: Mapped[list["MistakeItem"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class UserDevice(Base):
    """设备与账号映射：一个设备只属于一个账号，一个账号可绑定多个设备。"""

    __tablename__ = "user_device"
    __table_args__ = (Index("idx_device_user", "user_id"),)

    client_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(16), default="unknown")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped[AppUser] = relationship(back_populates="devices")


class QuizRecord(Base):
    """一次完整闯关的持久化快照，用于历史记录、统计与分享兜底。"""

    __tablename__ = "quiz_record"
    __table_args__ = (
        Index("idx_record_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    client_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    topic: Mapped[str] = mapped_column(String(500), nullable=False)
    title: Mapped[str] = mapped_column(String(120), default="")
    difficulty: Mapped[str] = mapped_column(String(10), default="normal")
    question_count: Mapped[int] = mapped_column(Integer, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    questions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    answers: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    local_stats: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    share_id: Mapped[str | None] = mapped_column(String(16), unique=True, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    accuracy: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    level: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    user: Mapped[AppUser] = relationship(back_populates="records")
    mistakes: Mapped[list["MistakeItem"]] = relationship(
        back_populates="record", cascade="all, delete-orphan"
    )


class MistakeItem(Base):
    """错题本条目：按用户 + 题目去重，支持标记掌握与重练。"""

    __tablename__ = "mistake_item"
    __table_args__ = (
        UniqueConstraint("user_id", "question_id", name="uk_mistake_user_question"),
        Index("idx_mistake_user_kp", "user_id", "knowledge_point"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    record_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("quiz_record.id", ondelete="CASCADE"), nullable=False
    )
    question_id: Mapped[str] = mapped_column(String(64), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    stem: Mapped[str] = mapped_column(Text, default="")
    options: Mapped[list | None] = mapped_column(JSON, nullable=True)
    answer: Mapped[object | None] = mapped_column(JSON, nullable=True)
    explanation: Mapped[str] = mapped_column(Text, default="")
    knowledge_point: Mapped[str] = mapped_column(String(100), default="未分类")
    your_answer: Mapped[str] = mapped_column(String(200), default="")
    mastered: Mapped[bool] = mapped_column(Boolean, default=False)
    mastered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped[AppUser] = relationship(back_populates="mistakes")
    record: Mapped[QuizRecord] = relationship(back_populates="mistakes")


class KnowledgeDocument(Base):
    """用户上传的私有知识文档；向量写入 Chroma，元数据落 MySQL。"""

    __tablename__ = "knowledge_document"
    __table_args__ = (
        Index("idx_kdoc_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    filename: Mapped[str] = mapped_column(String(255), default="")
    stored_path: Mapped[str] = mapped_column(String(500), default="")
    file_type: Mapped[str] = mapped_column(String(10), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    # processing | ready | failed
    status: Mapped[str] = mapped_column(String(20), default="processing")
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    embedding_mode: Mapped[str] = mapped_column(String(20), default="")
    embedding_model: Mapped[str] = mapped_column(String(64), default="")
    error_message: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
