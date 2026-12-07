from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from app.core.config import settings
from app.core.ratelimit import limiter
from app.db.base import configure_engine, drop_db, init_db
from app.store.session_store import store


def _test_database_url() -> str:
    """测试库必须是独立的 MySQL 8.0 库，禁止回退 SQLite。"""
    override = os.environ.get("TEST_DATABASE_URL", "").strip()
    if override:
        return override

    parsed = make_url(settings.database_url)
    if not parsed.drivername.startswith("mysql"):
        raise RuntimeError(
            "自动化测试必须使用 MySQL 8.0：请在 TEST_DATABASE_URL 或 DATABASE_URL 中配置 MySQL"
        )
    # URL.__str__ 会把密码替换成 ***，这里必须显式保留密码
    return parsed.set(database="ai_quiz_test").render_as_string(hide_password=False)


TEST_DATABASE_URL = _test_database_url()
configure_engine(TEST_DATABASE_URL)
init_db()

from app.main import app  # noqa: E402  必须在配置测试引擎之后导入


@pytest.fixture(autouse=True)
def _isolated_knowledge_dirs(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """知识库测试必须使用临时目录，避免污染真实向量库与上传文件。"""
    from app.ai import vector_store

    monkeypatch.setattr(settings, "chroma_dir", str(tmp_path / "chroma"))
    monkeypatch.setattr(settings, "knowledge_dir", str(tmp_path / "knowledge"))
    monkeypatch.setattr(settings, "dashscope_api_key", "")
    vector_store.reset_client()
    yield
    vector_store.reset_client()


@pytest.fixture(autouse=True)
def reset_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "mock_ai", True)
    monkeypatch.setattr(settings, "mock_step_delay_seconds", 0.0)
    monkeypatch.setattr(settings, "daily_quota_generate", 100)
    monkeypatch.setattr(settings, "daily_quota_report", 100)
    monkeypatch.setattr(settings, "ip_rate_limit_per_minute", 1000)
    # 测试环境不访问真实微信接口，统一走开发态模拟登录
    monkeypatch.setattr(settings, "wx_appid", "")
    monkeypatch.setattr(settings, "wx_secret", "")
    monkeypatch.setattr(settings, "allow_dev_login", True)
    store.clear()
    limiter.reset()
    drop_db()
    init_db()
    yield
    store.clear()
    limiter.reset()


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client
