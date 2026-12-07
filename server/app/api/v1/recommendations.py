from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_client_id
from app.api.envelope import respond
from app.db.base import get_db
from app.services import recommendation_service, user_service

router = APIRouter()


@router.get("/recommendations/topics")
def get_topic_recommendations(
    request: Request,
    source: str = Query(default="auto"),
    limit: int = Query(default=4, ge=1, le=6),
    exclude: str = Query(default="", max_length=500),
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = user_service.get_or_create_by_client(db, client_id)
    excluded = [
        item.strip() for item in exclude.split(",") if item.strip()
    ][:20]
    data = recommendation_service.build_topic_recommendations(
        db,
        user.id,
        source=source,
        limit=limit,
        exclude=excluded,
    )
    return respond(request, data)
