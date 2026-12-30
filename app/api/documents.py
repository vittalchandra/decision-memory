"""FastAPI endpoints for document upload, listing, deletion, and reprocessing."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.decisions.drift_detection import detect_decision_drift
from app.extraction.decision_extractor import extract_decisions_for_document
from app.ingestion.processor import (
    FileTooLargeError,
    UnsupportedFileTypeError,
    ingest_bytes,
)
from app.models.db_models import Decision, Document, DocumentChunk
from app.models.schemas import DocumentOut, IngestionResult
from app.retrieval.vector_store import get_vector_store

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _serialize_document(db: Session, doc: Document) -> DocumentOut:
    dec_count = db.execute(
        select(func.count(Decision.id)).where(Decision.source_document_id == doc.id)
    ).scalar_one()
    chunk_count = db.execute(
        select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc.id)
    ).scalar_one()
    return DocumentOut(
        id=doc.id,
        project_id=doc.project_id,
        project_name=doc.project.name if doc.project else None,
        filename=doc.filename,
        title=doc.title,
        file_format=doc.file_format,
        doc_type=doc.doc_type,
        content_hash=doc.content_hash,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        char_count=doc.char_count,
        doc_date=doc.doc_date,
        author=doc.author,
        extraction_status=doc.extraction_status,
        extraction_error=doc.extraction_error,
        metadata_json=dict(doc.metadata_json or {}),
        decision_count=int(dec_count),
        chunk_count=int(chunk_count),
        uploaded_at=doc.uploaded_at,
    )


@router.get("", response_model=list[DocumentOut])
def list_documents(db: Session = Depends(get_db)) -> list[DocumentOut]:
    docs = db.execute(
        select(Document).order_by(Document.doc_date.desc().nulls_last(), Document.id.desc())
    ).scalars().all()
    return [_serialize_document(db, d) for d in docs]


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: int, db: Session = Depends(get_db)) -> DocumentOut:
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {doc_id} not found.")
    return _serialize_document(db, doc)


@router.post("/upload", response_model=IngestionResult)
async def upload_document(
    file: UploadFile = File(...),
    project: str | None = Form(default=None),
    auto_extract: bool = Form(default=True),
    db: Session = Depends(get_db),
) -> IngestionResult:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")
    content = await file.read()
    try:
        doc, is_duplicate = ingest_bytes(
            db, content, file.filename, project_name=project or None
        )
    except UnsupportedFileTypeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc

    if is_duplicate:
        return IngestionResult(
            document=_serialize_document(db, doc),
            is_duplicate=True,
            message=f"Duplicate document detected (matches '{doc.filename}', id={doc.id}). Skipped.",
        )

    warnings: list[str] = []
    if auto_extract:
        decisions, warnings = extract_decisions_for_document(db, doc.id)
        vs = get_vector_store()
        vs.index_document_chunks(db, doc.id)
        drift_alerts = detect_decision_drift(db)
        msg = (
            f"Ingested '{doc.filename}', extracted {len(decisions)} decision(s), "
            f"indexed chunks in Qdrant, detected {len(drift_alerts)} new drift alert(s)."
        )
    else:
        msg = f"Ingested '{doc.filename}' without decision extraction."

    if warnings:
        msg += f" Warnings: {len(warnings)}."
    db.refresh(doc)
    return IngestionResult(
        document=_serialize_document(db, doc),
        is_duplicate=False,
        message=msg,
    )


@router.post("/{doc_id}/reprocess", response_model=dict)
def reprocess_document(doc_id: int, db: Session = Depends(get_db)) -> dict:
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {doc_id} not found.")
    created, warnings = extract_decisions_for_document(db, doc_id, reprocess=True)
    vs = get_vector_store()
    vs.delete_document_vectors(doc_id)
    indexed = vs.index_document_chunks(db, doc_id)
    drifts = detect_decision_drift(db)
    return {
        "document_id": doc_id,
        "filename": doc.filename,
        "extracted_decisions": len(created),
        "indexed_chunks": indexed,
        "new_drift_alerts": len(drifts),
        "warnings": warnings,
    }


@router.delete("/{doc_id}", response_model=dict)
def delete_document(doc_id: int, db: Session = Depends(get_db)) -> dict:
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {doc_id} not found.")
    try:
        vs = get_vector_store()
        vs.delete_document_vectors(doc_id)
    except Exception:
        pass
    db.delete(doc)
    db.commit()
    return {"deleted": True, "document_id": doc_id}
