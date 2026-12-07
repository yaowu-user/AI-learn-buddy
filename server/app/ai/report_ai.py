from __future__ import annotations

from pydantic import BaseModel, Field

from app.ai.prompts.report_v1 import PROMPT_VERSION, build_report_prompt
from app.ai.provider import LLMProvider
from app.core.logging import log_event
from app.store.session_store import Session


class WeakPointCopy(BaseModel):
    name: str = ""
    reason: str = ""


class MistakeCopy(BaseModel):
    seq: int
    why_wrong: str = ""
    tip: str = ""


class ReportCopy(BaseModel):
    summary: str = ""
    weak_points: list[WeakPointCopy] = Field(default_factory=list)
    mistake_diagnosis: list[MistakeCopy] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)


async def generate_report_copy(
    session: Session,
    stats: dict,
    provider: LLMProvider,
) -> dict | None:
    """AI 只写文案；任何失败都返回 None，由调用方降级为本地统计版报告。"""
    system, user = build_report_prompt(session, stats)
    try:
        result = await provider.complete_json(
            task="report",
            system=system,
            user=user,
            temperature=0.5,
            max_tokens=1500,
        )
        copy = ReportCopy.model_validate(result.data)
        return copy.model_dump()
    except Exception as exc:  # noqa: BLE001 - 报告文案失败必须降级，不阻断闭环
        log_event(
            "report_copy_failed",
            session_id=session.id,
            prompt_version=PROMPT_VERSION,
            error=str(exc)[:200],
        )
        return None
