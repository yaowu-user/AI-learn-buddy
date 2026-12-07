from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, Request, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_client_id
from app.api.envelope import respond
from app.core.config import settings
from app.db.base import get_db
from app.jobs.knowledge_job import run_knowledge_job
from app.services import knowledge_service, user_service

router = APIRouter()


def _current_user(db: Session, client_id: str):
    return user_service.get_or_create_by_client(db, client_id)


@router.get("/knowledge")
def list_knowledge(
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    return respond(request, knowledge_service.list_documents(db, user.id))


@router.post("/knowledge/documents")
async def upload_knowledge_document(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    max_bytes = settings.knowledge_max_file_mb * 1024 * 1024
    raw = await file.read(max_bytes + 1)
    doc = knowledge_service.create_document(
        db, user.id, file.filename or "", raw
    )
    background_tasks.add_task(run_knowledge_job, doc.id)
    return respond(request, knowledge_service.serialize_document(doc), 202)


@router.get("/knowledge/documents/{doc_id}")
def get_knowledge_document(
    doc_id: str,
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    doc = knowledge_service.get_owned_document(db, user.id, doc_id)
    return respond(request, knowledge_service.serialize_document(doc))


@router.post("/knowledge/documents/{doc_id}/retry")
def retry_knowledge_document(
    doc_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    doc = knowledge_service.get_owned_document(db, user.id, doc_id)
    doc = knowledge_service.retry_document(db, doc)
    background_tasks.add_task(run_knowledge_job, doc.id)
    return respond(request, knowledge_service.serialize_document(doc), 202)


@router.delete("/knowledge/documents/{doc_id}")
def delete_knowledge_document(
    doc_id: str,
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = Depends(get_client_id),
):
    user = _current_user(db, client_id)
    doc = knowledge_service.get_owned_document(db, user.id, doc_id)
    knowledge_service.delete_document(db, doc)
    return respond(request, {"deleted": True, "id": doc_id})
