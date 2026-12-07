from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from tests.utils import auth_headers

TEXT = (
    "客服知识库：退款申请提交后，财务需要在两个工作日内完成审核。\n\n"
    "客服必须在三十秒内响应客户，并记录问题分类和订单号。\n\n"
    "禁止把客户的手机号、地址等敏感信息发送到外部群聊。"
)


def _upload(
    client: TestClient,
    headers: dict[str, str],
    *,
    filename: str = "客服手册.txt",
    content: bytes = TEXT.encode("utf-8"),
):
    return client.post(
        "/api/v1/knowledge/documents",
        files={"file": (filename, content, "text/plain")},
        headers=headers,
    )


def _wait_document(
    client: TestClient,
    headers: dict[str, str],
    doc_id: str,
    *,
    timeout: float = 8.0,
) -> dict:
    deadline = time.time() + timeout
    last: dict | None = None
    while time.time() < deadline:
        resp = client.get(f"/api/v1/knowledge/documents/{doc_id}", headers=headers)
        assert resp.status_code == 200, resp.text
        last = resp.json()["data"]
        if last["status"] in {"ready", "failed"}:
            return last
        time.sleep(0.02)
    raise AssertionError(f"文档未在 {timeout}s 内处理完成：{last}")


def test_list_is_empty_for_new_user(client: TestClient) -> None:
    headers = auth_headers(client, "client-kb-empty")

    resp = client.get("/api/v1/knowledge", headers=headers)

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["items"] == []
    assert data["total"] == 0
    assert data["quota"]["limit"] == settings.knowledge_max_documents
    assert data["embedding"]["mode"] == "hash"


def test_upload_text_document_and_ingest(client: TestClient) -> None:
    headers = auth_headers(client, "client-kb-upload")

    resp = _upload(client, headers)

    assert resp.status_code == 202, resp.text
    created = resp.json()["data"]
    assert created["status"] == "processing"
    doc = _wait_document(client, headers, created["id"])
    assert doc["status"] == "ready"
    assert doc["chunk_count"] >= 1
    assert doc["embedding_mode"] == "hash"
    assert doc["error_message"] == ""

    listing = client.get("/api/v1/knowledge", headers=headers).json()["data"]
    assert listing["total"] == 1
    assert listing["items"][0]["filename"] == "客服手册.txt"
    assert listing["quota"]["used"] == 1


def test_reject_unsupported_extension(client: TestClient) -> None:
    headers = auth_headers(client, "client-kb-ext")

    resp = _upload(client, headers, filename="木马.exe", content=b"MZ")

    assert resp.status_code == 400
    assert "PDF" in resp.json()["message"]


def test_reject_empty_file(client: TestClient) -> None:
    headers = auth_headers(client, "client-kb-empty-file")

    resp = _upload(client, headers, content=b"")

    assert resp.status_code == 400


def test_reject_oversized_file(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "knowledge_max_file_mb", 0)
    headers = auth_headers(client, "client-kb-big")

    resp = _upload(client, headers)

    assert resp.status_code == 400
    assert "MB" in resp.json()["message"]


def test_document_quota(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "knowledge_max_documents", 1)
    headers = auth_headers(client, "client-kb-quota")

    assert _upload(client, headers).status_code == 202
    resp = _upload(client, headers, filename="第二篇.txt")

    assert resp.status_code == 400
    assert "最多上传" in resp.json()["message"]


def test_delete_document(client: TestClient) -> None:
    headers = auth_headers(client, "client-kb-delete")
    doc = _upload(client, headers).json()["data"]
    _wait_document(client, headers, doc["id"])

    resp = client.delete(
        f"/api/v1/knowledge/documents/{doc['id']}", headers=headers
    )

    assert resp.status_code == 200
    assert client.get(
        f"/api/v1/knowledge/documents/{doc['id']}", headers=headers
    ).status_code == 404
    assert client.get("/api/v1/knowledge", headers=headers).json()["data"][
        "items"
    ] == []


def test_other_user_cannot_access_document(client: TestClient) -> None:
    owner = auth_headers(client, "client-kb-owner")
    other = auth_headers(client, "client-kb-other")
    doc = _upload(client, owner).json()["data"]
    _wait_document(client, owner, doc["id"])

    assert client.get(
        f"/api/v1/knowledge/documents/{doc['id']}", headers=other
    ).status_code == 404
    assert client.delete(
        f"/api/v1/knowledge/documents/{doc['id']}", headers=other
    ).status_code == 404


def test_retry_failed_document(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.jobs.knowledge_job as knowledge_job
    from app.ai.knowledge_ingest import KnowledgeParseError, load_and_split

    headers = auth_headers(client, "client-kb-retry")
    monkeypatch.setattr(
        knowledge_job,
        "load_and_split",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            KnowledgeParseError("模拟解析失败")
        ),
    )
    doc = _upload(client, headers).json()["data"]
    failed = _wait_document(client, headers, doc["id"])
    assert failed["status"] == "failed"
    assert "模拟解析失败" in failed["error_message"]

    monkeypatch.setattr(knowledge_job, "load_and_split", load_and_split)
    resp = client.post(
        f"/api/v1/knowledge/documents/{doc['id']}/retry", headers=headers
    )
    assert resp.status_code == 202, resp.text
    ready = _wait_document(client, headers, doc["id"])
    assert ready["status"] == "ready"
    assert ready["chunk_count"] >= 1


def test_create_kb_session_requires_ready_document(client: TestClient) -> None:
    headers = auth_headers(client, "client-kb-session-empty")

    resp = client.post(
        "/api/v1/sessions?mock=true",
        json={"topic": "客服退款流程", "question_count": 5, "source": "kb"},
        headers=headers,
    )

    assert resp.status_code == 400
    assert "知识库" in resp.json()["message"]
