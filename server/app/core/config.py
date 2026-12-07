from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# server/ 目录（config.py 位于 server/app/core/）
SERVER_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """P0 全部配置，通过环境变量 / .env 注入，禁止硬编码密钥。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"

    # 留空自动判断：无 Key 走 Mock，有 Key 走真实模型
    mock_ai: bool | None = None

    jwt_secret: str = "dev-secret-change-me-please-32bytes"
    jwt_expire_days: int = 30

    # ===== 用户系统 / 持久化（P1） =====
    database_url: str = (
        "mysql+pymysql://root:root@127.0.0.1:3306/ai_quiz?charset=utf8mb4"
    )
    db_echo: bool = False
    # 连续学习天数等统计口径固定使用该时区
    user_timezone: str = "Asia/Shanghai"
    # 微信小程序登录；留空时走开发态模拟登录（仅本地/演示）
    wx_appid: str = ""
    wx_secret: str = ""
    allow_dev_login: bool = True

    daily_quota_generate: int = 10
    daily_quota_report: int = 30
    ip_rate_limit_per_minute: int = 20

    session_ttl_hours: float = 24
    session_max_count: int = 1000
    ai_timeout_seconds: float = 45
    mock_step_delay_seconds: float = 0.12

    # ===== 检索 Agent（Tavily 主 + 博查兜底） =====
    tavily_api_key: str = ""
    # auto：Tavily 优先，中文关键词失败回退博查；tavily：只用 Tavily；bocha：只用博查
    search_provider: str = "auto"
    tavily_default_country: str = "china"
    tavily_default_language: str = "zh"
    retrieval_max_tool_calls: int = 4
    retrieval_timeout_seconds: float = 45
    extract_max_chars: int = 8000

    # ===== Grounded 出题（主题解析 + 联网检索 + 事实核对） =====
    bocha_api_key: str = ""
    bocha_base_url: str = "https://api.bocha.cn"
    search_enabled: bool = True
    search_count: int = 6
    search_freshness: str = "noLimit"
    search_timeout_seconds: float = 8
    search_cache_ttl_seconds: float = 3600
    topic_confirm_threshold: float = 0.6
    grounding_enabled: bool = True
    fact_check_enabled: bool = True
    fact_check_min_questions: int = 5

    # ===== 私有知识库（RAG） =====
    # 百炼 text-embedding-v4：有 Key 走云端向量，无 Key 自动使用本地确定性 hash 向量
    dashscope_api_key: str = ""
    dashscope_base_url: str = (
        "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )
    embedding_model: str = "text-embedding-v4"
    embedding_dim: int = 1024
    # 相对路径基于 server/ 目录解析
    chroma_dir: str = "data/chroma"
    knowledge_dir: str = "data/knowledge"
    knowledge_max_file_mb: int = 10
    knowledge_max_documents: int = 20
    knowledge_chunk_size: int = 700
    knowledge_chunk_overlap: int = 120
    knowledge_top_k: int = 6

    log_level: str = "INFO"
    quiz_prompt_version: str = "quiz-v2"

    @property
    def use_mock(self) -> bool:
        if self.mock_ai is not None:
            return self.mock_ai
        return not self.deepseek_api_key.strip()

    @property
    def chroma_path(self) -> Path:
        path = Path(self.chroma_dir)
        return path if path.is_absolute() else SERVER_ROOT / path

    @property
    def knowledge_path(self) -> Path:
        path = Path(self.knowledge_dir)
        return path if path.is_absolute() else SERVER_ROOT / path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
