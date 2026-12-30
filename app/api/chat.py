"""FastAPI endpoints for conversational Hybrid RAG Q&A and user feedback."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.db_models import UserFeedback
from app.models.schemas import ChatRequest, ChatResponse, FeedbackCreateIn
from app.retrieval.rag_pipeline import RAGPipeline

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def api_chat(payload: ChatRequest, db: Session = Depends(get_db)) -> ChatResponse:
    pipeline = RAGPipeline()
    return pipeline.answer(
        db,
        payload.question,
        project=payload.project or None,
        date_from=payload.date_from,
        date_to=payload.date_to,
        top_k=payload.top_k,
    )


@router.post("/feedback", response_model=dict)
def api_submit_feedback(payload: FeedbackCreateIn, db: Session = Depends(get_db)) -> dict:
    fb = UserFeedback(
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        feedback_type=payload.feedback_type,
        comment=payload.comment,
        payload_json=payload.payload,
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return {"id": fb.id, "saved": True}
