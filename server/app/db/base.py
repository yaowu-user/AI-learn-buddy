from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Iterator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings


class Base(DeclarativeBase):
    pass


_engine = None
_session_factory: sessionmaker[Session] | None = None
_database_url: str | None = None


def utcnow() -> datetime:
    """统一按 UTC 存库，展示时由前端转本地时区。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _build_engine(url: str):
    kwargs: dict = {"pool_pre_ping": True, "future": True, "echo": settings.db_echo}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    return create_engine(url, **kwargs)


def configure_engine(url: str | None = None) -> None:
    """按需初始化 / 切换引擎。测试可通过 TEST_DATABASE_URL 指到独立库。"""
    global _engine, _session_factory, _database_url
    target = url or settings.database_url
    _database_url = target
    _engine = _build_engine(target)
    _session_factory = sessionmaker(
        bind=_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        future=True,
    )


def get_engine():
    if _engine is None:
        configure_engine()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _session_factory is None:
        configure_engine()
    assert _session_factory is not None
    return _session_factory


def session_scope() -> Session:
    """同步业务代码使用的会话（调用方负责 commit/rollback/close）。"""
    return get_session_factory()()


def get_db() -> Iterator[Session]:
    db = session_scope()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app.db import models  # noqa: F401  确保模型注册到 metadata

    ensure_database(_database_url)
    Base.metadata.create_all(bind=get_engine())
    _ensure_signin_columns()


def _ensure_signin_columns() -> None:
    """为已存在的 MySQL / SQLite 表补签到与金币字段（create_all 不会改旧表）。"""
    engine = get_engine()
    inspector = inspect(engine)
    if not inspector.has_table("app_user"):
        return
    existing = {column["name"] for column in inspector.get_columns("app_user")}
    additions = {
        "coins": "ALTER TABLE app_user ADD COLUMN coins INTEGER NOT NULL DEFAULT 0",
        "sign_streak": (
            "ALTER TABLE app_user ADD COLUMN sign_streak INTEGER NOT NULL DEFAULT 0"
        ),
        "last_sign_date": (
            "ALTER TABLE app_user ADD COLUMN last_sign_date DATE NULL"
        ),
    }
    statements = [sql for name, sql in additions.items() if name not in existing]
    if not statements:
        return
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))


def ensure_database(url: str | None = None) -> None:
    """MySQL：库不存在时自动创建（utf8mb4）；其他方言直接跳过。"""
    target = url or _database_url or settings.database_url
    parsed = make_url(target)
    if not parsed.drivername.startswith("mysql") or not parsed.database:
        return
    dbname = parsed.database
    if not re.fullmatch(r"[A-Za-z0-9_]+", dbname):
        return

    import pymysql

    connection = pymysql.connect(
        host=parsed.host or "127.0.0.1",
        port=parsed.port or 3306,
        user=parsed.username or "root",
        password=parsed.password or "",
        charset="utf8mb4",
        connect_timeout=5,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{dbname}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        connection.commit()
    finally:
        connection.close()


def drop_db() -> None:
    from app.db import models  # noqa: F401

    Base.metadata.drop_all(bind=get_engine())
