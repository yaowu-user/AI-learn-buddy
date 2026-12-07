from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_client_id
from app.api.envelope import respond
from app.core.logging import log_event
from app.schemas.api import EventsRequest

router = APIRouter()


@router.post("/events")
def report_events(
    payload: EventsRequest,
    request: Request,
    client_id: str = Depends(get_client_id),
):
    log_event(
        "client_events",
        client_id=client_id,
        count=len(payload.events),
        events=[str(item.get("event", "")) for item in payload.events][:50],
    )
    return respond(request, {"received": len(payload.events)})
