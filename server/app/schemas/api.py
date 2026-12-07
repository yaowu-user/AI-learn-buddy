from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

_NICKNAME_FORBIDDEN = re.compile(r"[\x00-\x1f\x7f<>]")
_TITLE_FORBIDDEN = re.compile(r"[\x00-\x1f\x7f]")


def _clean_nickname(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        raise ValueError("昵称不能为空")
    if len(value) > 32:
        raise ValueError("昵称最多 32 个字符")
    if _NICKNAME_FORBIDDEN.search(value):
        raise ValueError("昵称包含非法字符")
    return value


class AnonymousRequest(BaseModel):
    client_id: str = Field(min_length=6, max_length=64)


class WechatLoginRequest(BaseModel):
    code: str = Field(default="", max_length=200)
    client_id: str | None = Field(default=None, min_length=6, max_length=64)
    nickname: str | None = Field(default=None, max_length=32)
    avatar_url: str | None = Field(default=None, max_length=500)

    @field_validator("nickname")
    @classmethod
    def _validate_nickname(cls, value: str | None) -> str | None:
        return _clean_nickname(value)


class ProfileUpdateRequest(BaseModel):
    nickname: str | None = Field(default=None, min_length=1, max_length=32)
    avatar_url: str | None = Field(default=None, max_length=500)

    @field_validator("nickname")
    @classmethod
    def _validate_nickname(cls, value: str | None) -> str | None:
        return _clean_nickname(value)


class RecordRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("记录名称不能为空")
        if _TITLE_FORBIDDEN.search(value):
            raise ValueError("记录名称包含非法字符")
        return value


class MistakeMasterRequest(BaseModel):
    mastered: bool = True


class PracticeRequest(BaseModel):
    knowledge_points: list[str] = Field(default_factory=list, max_length=10)
    limit: int = Field(default=8, ge=5, le=10)


class CreateSessionRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=500)
    question_count: int = Field(default=8, ge=5, le=10)
    difficulty: Literal["easy", "normal", "hard"] = "normal"
    question_types: list[Literal["single", "multiple", "judge"]] = Field(
        default_factory=lambda: ["single", "judge"],
        min_length=1,
        max_length=3,
    )
    # 客户端可显式传 locale（如 zh-CN、en-US）；缺省时读取 Accept-Language
    locale: str | None = Field(default=None, max_length=20)
    # 数据源：auto=智能选择，web=仅联网，kb=仅私有知识库
    source: Literal["auto", "web", "kb"] = "auto"

    @field_validator("topic")
    @classmethod
    def _strip_topic(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("主题至少 2 个字符")
        return value

    @field_validator("question_types")
    @classmethod
    def _clean_question_types(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            if item not in cleaned:
                cleaned.append(item)
        if not cleaned:
            raise ValueError("至少选择一种题型")
        return cleaned


class ConfirmSessionRequest(BaseModel):
    choice: Literal["confirm", "custom"]
    topic: str | None = Field(default=None, max_length=500)
    domain: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _validate_choice(self) -> "ConfirmSessionRequest":
        if self.choice == "custom":
            topic = (self.topic or "").strip()
            if len(topic) < 2:
                raise ValueError("自定义主题至少 2 个字符")
            self.topic = topic
        elif self.topic is not None:
            self.topic = self.topic.strip() or None
        if self.domain is not None:
            self.domain = self.domain.strip() or None
        return self


class AnswerItem(BaseModel):
    question_id: str = Field(min_length=1, max_length=64)
    selected: str | bool | int | float | list[str] | None = None
    time_spent_ms: int = Field(default=0, ge=0, le=600_000)


class AnswersRequest(BaseModel):
    answers: list[AnswerItem] = Field(min_length=1, max_length=20)


class FeedbackRequest(BaseModel):
    type: Literal["wrong_answer", "bad_explanation", "ambiguous", "other"]
    comment: str = Field(default="", max_length=500)


class EventsRequest(BaseModel):
    events: list[dict[str, Any]] = Field(min_length=1, max_length=50)
