from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from app.ai.knowledge_ingest import (
    KnowledgeParseError,
    load_and_split,
    normalize_extension,
)
from app.core.config import settings


def test_normalize_extension_accepts_supported_formats() -> None:
    assert normalize_extension("员工手册.PDF") == ".pdf"
    assert normalize_extension("资料.docx") == ".docx"
    assert normalize_extension("笔记.md") == ".md"
    assert normalize_extension("说明.txt") == ".txt"


def test_normalize_extension_rejects_unknown() -> None:
    with pytest.raises(KnowledgeParseError):
        normalize_extension("木马.exe")


def test_txt_is_split_into_bounded_chunks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "knowledge_chunk_size", 60)
    monkeypatch.setattr(settings, "knowledge_chunk_overlap", 10)
    path = tmp_path / "guide.txt"
    path.write_text(
        "第一部分：客服响应规范。\n\n"
        "客服必须在三十秒内响应客户，并记录问题分类。\n\n"
        "第二部分：退款流程。\n\n"
        "用户提交退款申请后，财务在两个工作日内完成审核。\n\n"
        "第三部分：隐私要求。\n\n"
        "禁止把客户手机号、订单号等敏感信息发送到外部群聊。",
        encoding="utf-8",
    )

    chunks = load_and_split(path, "guide.txt")

    assert len(chunks) >= 3
    assert all(chunk.strip() for chunk in chunks)
    assert all(len(chunk) <= 80 for chunk in chunks)
    assert any("退款" in chunk for chunk in chunks)
    assert len(set(chunks)) == len(chunks)


def test_markdown_keeps_text_content(tmp_path: Path) -> None:
    path = tmp_path / "doc.md"
    path.write_text(
        "# 产品知识\n\n## 价格\n\n标准版每月 99 元，专业版每月 199 元。",
        encoding="utf-8",
    )

    chunks = load_and_split(path, "doc.md")

    joined = "\n".join(chunks)
    assert "产品知识" in joined
    assert "199" in joined


def test_empty_text_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "empty.txt"
    path.write_text("   \n\n  ", encoding="utf-8")

    with pytest.raises(KnowledgeParseError):
        load_and_split(path, "empty.txt")


def test_docx_is_loaded_via_docx2txt(tmp_path: Path) -> None:
    path = tmp_path / "manual.docx"
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>内部培训：新员工第一周任务</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>完成安全培训并通过考试。</w:t></w:r></w:p></w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", document_xml)

    chunks = load_and_split(path, "manual.docx")

    joined = "\n".join(chunks)
    assert "新员工第一周任务" in joined
    assert "安全培训" in joined


def test_pdf_is_loaded_via_langchain_loader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "policy.pdf"
    path.write_bytes(b"%PDF-1.4 fake")

    class _FakeDocument:
        page_content = "考试题库：单选题必须只有一个正确答案。"

    class _FakeLoader:
        def __init__(self, file_path: str) -> None:
            self.file_path = file_path

        def load(self):
            assert self.file_path == str(path)
            return [_FakeDocument()]

    import langchain_community.document_loaders as loaders

    monkeypatch.setattr(loaders, "PyPDFLoader", _FakeLoader)

    chunks = load_and_split(path, "policy.pdf")

    assert any("考试题库" in chunk for chunk in chunks)
