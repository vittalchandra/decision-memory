"""FastAPI router for Document Intelligence capabilities (additive, preserves existing APIs)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.doc_intelligence.comparison import compare_documents, scan_document_conflicts
from app.doc_intelligence.conversational_qa import ConversationalDocQA
from app.doc_intelligence.semantic_search import search_documents
from app.doc_intelligence.summarizer import summarize_document
from app.models.schemas import (
    ConflictScanRequest,
    ConflictScanResponse,
    ConversationalQARequest,
    ConversationalQAResponse,
    DocumentComparisonRequest,
    DocumentComparisonResponse,
    DocumentSummaryResponse,
    SemanticSearchRequest,
    SemanticSearchResponse,
    SummaryMode,
)

router = APIRouter(prefix="/api/intelligence", tags=["document-intelligence"])


@router.get("/summarize/{document_id}", response_model=DocumentSummaryResponse)
def api_summarize_document(
    document_id: int,
    mode: SummaryMode = Query(default="all"),
    db: Session = Depends(get_db),
) -> DocumentSummaryResponse:
    try:
        return summarize_document(db, document_id, mode=mode)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/search", response_model=SemanticSearchResponse)
def api_semantic_search(
    payload: SemanticSearchRequest,
    db: Session = Depends(get_db),
) -> SemanticSearchResponse:
    return search_documents(
        db,
        payload.query,
        mode=payload.mode,
        project=payload.project or None,
        doc_type=payload.doc_type or None,
        file_format=payload.file_format or None,
        document_ids=payload.document_ids or None,
        date_from=payload.date_from,
        date_to=payload.date_to,
        top_k=payload.top_k,
        min_score=payload.min_score,
    )


@router.post("/compare", response_model=DocumentComparisonResponse)
def api_compare_documents(
    payload: DocumentComparisonRequest,
    db: Session = Depends(get_db),
) -> DocumentComparisonResponse:
    try:
        return compare_documents(
            db,
            payload.document_ids,
            focus_query=payload.focus_query or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/conflicts", response_model=ConflictScanResponse)
def api_scan_conflicts(
    payload: ConflictScanRequest,
    db: Session = Depends(get_db),
) -> ConflictScanResponse:
    return scan_document_conflicts(
        db,
        project=payload.project or None,
        document_ids=payload.document_ids or None,
        min_confidence=payload.min_confidence,
    )


@router.post("/qa", response_model=ConversationalQAResponse)
def api_conversational_qa(
    payload: ConversationalQARequest,
    db: Session = Depends(get_db),
) -> ConversationalQAResponse:
    qa = ConversationalDocQA()
    return qa.ask(
        db,
        payload.question,
        history=payload.history,
        project=payload.project or None,
        document_ids=payload.document_ids or None,
        date_from=payload.date_from,
        date_to=payload.date_to,
        top_k=payload.top_k,
    )
