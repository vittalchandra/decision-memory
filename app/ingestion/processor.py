"""Unified document ingestion pipeline with SHA-256 deduplication."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
import shutil

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingestion.base import ParsedDocument, slugify
from app.ingestion.chunker import chunk_document
from app.ingestion.docx_loader import load_docx
from app.ingestion.pdf_loader import load_pdf
from app.ingestion.text_loader import load_text
from app.models.db_models import Document, DocumentChunk, Project

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown"}


class UnsupportedFileTypeError(ValueError):
    """Raised when an uploaded document format is not supported."""


class FileTooLargeError(ValueError):
    """Raised when an uploaded document exceeds MAX_UPLOAD_MB."""


def compute_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def parse_file(file_path: Path) -> ParsedDocument:
    """Dispatch parsing based on file extension."""
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        return load_pdf(file_path)
    if suffix == ".docx":
        return load_docx(file_path)
    if suffix in {".txt", ".md", ".markdown"}:
        return load_text(file_path)
    raise UnsupportedFileTypeError(
        f"Unsupported file format '{suffix}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
    )


def get_or_create_project(db: Session, project_name: str | None) -> Project | None:
    if not project_name or not project_name.strip():
        return None
    name = project_name.strip()
    slug = slugify(name)
    existing = db.execute(select(Project).where(Project.slug == slug)).scalar_one_or_none()
    if existing:
        return existing
    project = Project(name=name, slug=slug)
    db.add(project)
    db.flush()
    return project


def ingest_file(
    db: Session,
    file_path: Path,
    *,
    original_filename: str | None = None,
    project_name: str | None = None,
    copy_to_uploads: bool = True,
) -> tuple[Document, bool]:
    """Ingest a file from disk into the database, preventing duplicates.

    Returns:
        (document, is_duplicate)
    """
    settings = get_settings()
    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFileTypeError(
            f"Unsupported file format '{suffix}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
        )

    raw_bytes = file_path.read_bytes()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise FileTooLargeError(
            f"File exceeds maximum allowed size of {settings.max_upload_mb} MB."
        )

    content_hash = compute_sha256(raw_bytes)
    existing = db.execute(
        select(Document).where(Document.content_hash == content_hash)
    ).scalar_one_or_none()
    if existing:
        logger.info("Duplicate document skipped: %s (matches id=%s)", file_path.name, existing.id)
        return existing, True

    parsed = parse_file(file_path)
    display_name = original_filename or file_path.name
    effective_project = project_name or parsed.project
    project = get_or_create_project(db, effective_project)

    stored_path = str(file_path.resolve())
    if copy_to_uploads:
        uploads_dir = Path(settings.upload_dir)
        uploads_dir.mkdir(parents=True, exist_ok=True)
        dest = uploads_dir / f"{content_hash[:12]}_{Path(display_name).name}"
        if file_path.resolve() != dest.resolve():
            shutil.copy2(file_path, dest)
        stored_path = str(dest.resolve())

    raw_text = parsed.raw_text
    doc_record = Document(
        project_id=project.id if project else None,
        filename=display_name,
        title=parsed.title or Path(display_name).stem,
        file_format=parsed.file_format,
        doc_type=parsed.doc_type,
        content_hash=content_hash,
        file_path=stored_path,
        file_size_bytes=len(raw_bytes),
        page_count=parsed.page_count,
        char_count=len(raw_text),
        doc_date=parsed.doc_date,
        author=parsed.author,
        extraction_status="ingested",
        metadata_json=parsed.metadata,
        raw_text=raw_text,
    )
    db.add(doc_record)
    db.flush()

    chunks = chunk_document(
        parsed,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    for c in chunks:
        db.add(
            DocumentChunk(
                document_id=doc_record.id,
                chunk_index=c.chunk_index,
                text=c.text,
                page_number=c.page_number,
                section=c.section,
                token_estimate=c.token_estimate,
                metadata_json={
                    "filename": display_name,
                    "doc_date": parsed.doc_date.isoformat() if parsed.doc_date else None,
                    "project": project.name if project else None,
                    "doc_type": parsed.doc_type,
                },
            )
        )

    db.commit()
    db.refresh(doc_record)
    logger.info(
        "Ingested document id=%s '%s' (%s, %d pages, %d chunks)",
        doc_record.id,
        display_name,
        parsed.file_format,
        parsed.page_count,
        len(chunks),
    )
    return doc_record, False


def ingest_bytes(
    db: Session,
    content: bytes,
    filename: str,
    *,
    project_name: str | None = None,
) -> tuple[Document, bool]:
    """Ingest uploaded bytes by saving to a content-addressed file in UPLOAD_DIR."""
    settings = get_settings()
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFileTypeError(
            f"Unsupported file format '{suffix}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
        )

    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise FileTooLargeError(
            f"File exceeds maximum allowed size of {settings.max_upload_mb} MB."
        )

    content_hash = compute_sha256(content)
    existing = db.execute(
        select(Document).where(Document.content_hash == content_hash)
    ).scalar_one_or_none()
    if existing:
        return existing, True

    uploads_dir = Path(settings.upload_dir)
    uploads_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name
    dest = uploads_dir / f"{content_hash[:12]}_{safe_name}"
    dest.write_bytes(content)

    return ingest_file(
        db,
        dest,
        original_filename=safe_name,
        project_name=project_name,
        copy_to_uploads=False,
    )
