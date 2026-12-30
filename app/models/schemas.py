"""Pydantic v2 validation schemas and API DTOs."""

from __future__ import annotations

from datetime import date as dt_date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DecisionStatus = Literal["proposed", "accepted", "rejected", "reconsidered", "superseded"]
RelationshipType = Literal[
    "INFLUENCED", "SUPERSEDED", "CONTRADICTS", "DEPENDS_ON", "RECONSIDERED"
]
DriftStatus = Literal["open", "reviewed", "dismissed", "confirmed"]
DriftSeverity = Literal["low", "medium", "high"]


class RejectedAlternativeInput(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    reason: str = Field(default="unavailable")
    is_inferred: bool = False

    @field_validator("reason", mode="before")
    @classmethod
    def _normalize_reason(cls, value: Any) -> str:
        if value is None or not str(value).strip():
            return "unavailable"
        return str(value).strip()


class ExtractedDecisionSchema(BaseModel):
    """Strict schema validated against every LLM or rule-based extraction output."""

    decision_id: str | None = None
    title: str = Field(min_length=2, max_length=400)
    decision: str = Field(min_length=2)
    date: dt_date | None = None
    project: str | None = None
    topic_key: str | None = None
    rationale: list[str] = Field(default_factory=list)
    alternatives: list[str] = Field(default_factory=list)
    rejected_alternatives: list[RejectedAlternativeInput] = Field(default_factory=list)
    participants: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    status: DecisionStatus = "accepted"
    supporting_evidence: str = Field(default="")
    source_document: str | None = None
    source_page: int | None = None
    source_section: str | None = None
    explicit_fields: list[str] = Field(default_factory=list)
    inferred_fields: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    references_decision_codes: list[str] = Field(default_factory=list)
    relationship_hints: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("rationale", "alternatives", "participants", "constraints", "assumptions", mode="before")
    @classmethod
    def _clean_string_list(cls, value: Any) -> list[str]:
        if not value:
            return []
        if isinstance(value, str):
            return [v.strip() for v in value.split(";") if v.strip()]
        return [str(v).strip() for v in value if str(v).strip()]


class AlternativeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    is_selected: bool
    is_rejected: bool
    rejection_reason: str | None = None
    reason_available: bool
    is_inferred: bool


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    document_filename: str | None = None
    quote: str
    page_number: int | None = None
    section: str | None = None
    evidence_type: str
    is_explicit: bool
    confidence: float


class RelationshipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_decision_id: int
    source_decision_code: str | None = None
    source_decision_title: str | None = None
    target_decision_id: int
    target_decision_code: str | None = None
    target_decision_title: str | None = None
    relationship_type: RelationshipType
    evidence_text: str | None = None
    source_document_id: int | None = None
    source_document_filename: str | None = None
    confidence: float
    requires_verification: bool
    verified_by_user: bool


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    decision_code: str
    title: str
    statement: str
    topic_key: str | None = None
    decision_date: dt_date | None = None
    status: DecisionStatus
    project_id: int | None = None
    project_name: str | None = None
    source_document_id: int | None = None
    source_document_name: str | None = None
    source_page: int | None = None
    source_section: str | None = None
    rationale: list[str]
    rationale_available: bool
    participants: list[str]
    constraints: list[str]
    assumptions: list[str]
    provenance: dict[str, Any]
    extraction_method: str
    confidence: float
    manually_edited: bool
    alternatives: list[AlternativeOut] = Field(default_factory=list)
    evidence: list[EvidenceOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DecisionUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=400)
    statement: str | None = Field(default=None, min_length=2)
    status: DecisionStatus | None = None
    decision_date: dt_date | None = None
    rationale: list[str] | None = None
    participants: list[str] | None = None
    constraints: list[str] | None = None
    assumptions: list[str] | None = None
    rejected_alternatives: list[RejectedAlternativeInput] | None = None
    comment: str | None = None


class RelationshipCreateIn(BaseModel):
    source_decision_id: int
    target_decision_id: int
    relationship_type: RelationshipType
    evidence_text: str | None = None
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)
    requires_verification: bool = True


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int | None = None
    project_name: str | None = None
    filename: str
    title: str | None = None
    file_format: str
    doc_type: str | None = None
    content_hash: str
    file_size_bytes: int
    page_count: int
    char_count: int
    doc_date: dt_date | None = None
    author: str | None = None
    extraction_status: str
    extraction_error: str | None = None
    metadata_json: dict[str, Any]
    decision_count: int = 0
    chunk_count: int = 0
    uploaded_at: datetime


class IngestionResult(BaseModel):
    document: DocumentOut
    is_duplicate: bool
    message: str


class DriftAlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    decision_id: int
    decision_code: str | None = None
    decision_title: str | None = None
    project_name: str | None = None
    trigger_document_id: int | None = None
    trigger_document_name: str | None = None
    original_assumption: str
    new_information: str
    reason: str
    supporting_quote: str | None = None
    supporting_page: int | None = None
    severity: DriftSeverity
    confidence: float
    status: DriftStatus
    created_at: datetime
    reviewed_at: datetime | None = None


class DriftReviewIn(BaseModel):
    status: DriftStatus
    comment: str | None = None


class Citation(BaseModel):
    document_id: int
    filename: str
    page_number: int | None = None
    section: str | None = None
    quote: str
    decision_code: str | None = None
    score: float = 0.0
    source_type: Literal["document_chunk", "decision_record", "evidence"] = "document_chunk"


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    project: str | None = None
    date_from: dt_date | None = None
    date_to: dt_date | None = None
    top_k: int = Field(default=6, ge=1, le=20)


class ChatResponse(BaseModel):
    question: str
    answer: str
    sufficient_evidence: bool
    confidence: float
    citations: list[Citation] = Field(default_factory=list)
    related_decisions: list[dict[str, Any]] = Field(default_factory=list)
    relationships_used: list[dict[str, Any]] = Field(default_factory=list)
    retrieval_breakdown: dict[str, int] = Field(default_factory=dict)
    llm_provider: str
    latency_ms: float


class CounterfactualRequest(BaseModel):
    decision_id: int
    hypothetical_alternative: str = Field(min_length=1, max_length=300)
    scenario_note: str | None = None


class FeedbackCreateIn(BaseModel):
    entity_type: str
    entity_id: int
    feedback_type: str
    comment: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
