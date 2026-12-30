"""Phase 2 tests: normalized DB schema, migrations, multi-format ingestion & dedup."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from docx import Document as DocxDocument
import pymupdf
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.ingestion.processor import UnsupportedFileTypeError, ingest_file
from app.models.db_models import Decision, Document, DocumentChunk, Project


@pytest.fixture()
def db_session(tmp_path: Path):
    db_file = tmp_path / "test_dm.db"
    engine = create_engine(f"sqlite:///{db_file}", future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_markdown_ingestion_and_deduplication(db_session, tmp_path: Path) -> None:
    md_file = tmp_path / "2026-01-12_payment_db_meeting.md"
    md_file.write_text(
        """---
title: Payment Gateway Database Meeting
date: 2026-01-12
project: Payment Gateway
author: Architecture Team
---

# Database Selection

Decision: Use PostgreSQL instead of MongoDB for the Payment Gateway ledger.
Rationale: Transactional consistency and relational data requirements.
""",
        encoding="utf-8",
    )

    doc1, is_dup1 = ingest_file(db_session, md_file, copy_to_uploads=False)
    assert is_dup1 is False
    assert doc1.file_format == "md"
    assert doc1.doc_date == date(2026, 1, 12)
    assert doc1.doc_type == "meeting_minutes"
    assert doc1.project_id is not None
    chunks = db_session.execute(
        select(DocumentChunk).where(DocumentChunk.document_id == doc1.id)
    ).scalars().all()
    assert len(chunks) >= 1
    assert chunks[0].section == "Database Selection"

    # Re-ingest exact same file -> duplicate detected
    doc2, is_dup2 = ingest_file(db_session, md_file, copy_to_uploads=False)
    assert is_dup2 is True
    assert doc2.id == doc1.id


def test_pdf_ingestion_preserves_pages(db_session, tmp_path: Path) -> None:
    pdf_path = tmp_path / "design_2026-02-05.pdf"
    pdf = pymupdf.open()
    page1 = pdf.new_page()
    page1.insert_text((72, 72), "Indexing Strategy", fontsize=18)
    page1.insert_text((72, 110), "Decision: Add composite B-tree index on (account_id, created_at).", fontsize=11)
    page2 = pdf.new_page()
    page2.insert_text((72, 72), "Performance Risks", fontsize=18)
    page2.insert_text((72, 110), "Assumption: Daily transaction volume remains under 100k writes.", fontsize=11)
    pdf.set_metadata({"title": "Indexing Technical Design", "author": "DB Guild"})
    pdf.save(str(pdf_path))
    pdf.close()

    doc, is_dup = ingest_file(db_session, pdf_path, copy_to_uploads=False)
    assert is_dup is False
    assert doc.file_format == "pdf"
    assert doc.page_count == 2
    assert doc.doc_date == date(2026, 2, 5)
    assert doc.author == "DB Guild"
    pages = {
        c.page_number
        for c in db_session.execute(
            select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
        ).scalars()
    }
    assert pages == {1, 2}


def test_docx_ingestion_extracts_headings_and_tables(db_session, tmp_path: Path) -> None:
    docx_path = tmp_path / "review_2026-03-18.docx"
    word = DocxDocument()
    word.add_heading("Q1 Performance Review", level=1)
    word.add_paragraph("Project: Payment Gateway")
    word.add_paragraph("Date: 2026-03-18")
    word.add_paragraph("Performance concerns raised due to write amplification.")
    table = word.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "P99 Latency"
    table.cell(1, 1).text = "420 ms"
    word.save(str(docx_path))

    doc, is_dup = ingest_file(db_session, docx_path, copy_to_uploads=False)
    assert is_dup is False
    assert doc.file_format == "docx"
    assert doc.doc_date == date(2026, 3, 18)
    assert "P99 Latency | 420 ms" in doc.raw_text


def test_txt_ingestion_and_unsupported_extension(db_session, tmp_path: Path) -> None:
    txt_path = tmp_path / "notes_2026-04-02.txt"
    txt_path.write_text("Project: Analytics\nDate: April 2, 2026\nDecision: Move dashboards to DuckDB.", encoding="utf-8")
    doc, _ = ingest_file(db_session, txt_path, copy_to_uploads=False)
    assert doc.file_format == "txt"
    assert doc.doc_date == date(2026, 4, 2)

    bad_path = tmp_path / "file.exe"
    bad_path.write_bytes(b"binary")
    with pytest.raises(UnsupportedFileTypeError):
        ingest_file(db_session, bad_path, copy_to_uploads=False)


def test_decision_constraints_enforced(db_session) -> None:
    proj = Project(name="Core", slug="core")
    db_session.add(proj)
    db_session.flush()
    bad_dec = Decision(
        decision_code="DEC_BAD",
        project_id=proj.id,
        title="Bad Status",
        statement="Should fail check constraint",
        status="invalid_status",
    )
    db_session.add(bad_dec)
    with pytest.raises(Exception):
        db_session.commit()
    db_session.rollback()
