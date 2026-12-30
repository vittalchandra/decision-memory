"""Decision CRUD, filtering, manual editing, and serialization service."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.db_models import (
    Alternative,
    Decision,
    Document,
    Evidence,
    Project,
    UserFeedback,
)
from app.models.schemas import (
    AlternativeOut,
    DecisionOut,
    DecisionUpdateIn,
    EvidenceOut,
)


def serialize_decision(dec: Decision) -> DecisionOut:
    return DecisionOut(
        id=dec.id,
        decision_code=dec.decision_code,
        title=dec.title,
        statement=dec.statement,
        topic_key=dec.topic_key,
        decision_date=dec.decision_date,
        status=dec.status,  # type: ignore[arg-type]
        project_id=dec.project_id,
        project_name=dec.project.name if dec.project else None,
        source_document_id=dec.source_document_id,
        source_document_name=dec.source_document.filename if dec.source_document else None,
        source_page=dec.source_page,
        source_section=dec.source_section,
        rationale=list(dec.rationale_json or []),
        rationale_available=bool(dec.rationale_available),
        participants=list(dec.participants_json or []),
        constraints=list(dec.constraints_json or []),
        assumptions=list(dec.assumptions_json or []),
        provenance=dict(dec.provenance_json or {}),
        extraction_method=dec.extraction_method,
        confidence=float(dec.confidence),
        manually_edited=bool(dec.manually_edited),
        alternatives=[AlternativeOut.model_validate(a) for a in dec.alternatives],
        evidence=[
            EvidenceOut(
                id=ev.id,
                document_id=ev.document_id,
                document_filename=ev.document.filename if ev.document else None,
                quote=ev.quote,
                page_number=ev.page_number,
                section=ev.section,
                evidence_type=ev.evidence_type,
                is_explicit=ev.is_explicit,
                confidence=ev.confidence,
            )
            for ev in dec.evidence_items
        ],
        created_at=dec.created_at,
        updated_at=dec.updated_at,
    )


def _base_decision_query():
    return select(Decision).options(
        selectinload(Decision.project),
        selectinload(Decision.source_document),
        selectinload(Decision.alternatives),
        selectinload(Decision.evidence_items).selectinload(Evidence.document),
    )


def list_decisions(
    db: Session,
    *,
    query: str | None = None,
    project: str | None = None,
    status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[Decision]:
    stmt = _base_decision_query().outerjoin(Project, Decision.project_id == Project.id)
    if project:
        stmt = stmt.where(Project.name == project)
    if status:
        stmt = stmt.where(Decision.status == status)
    if date_from:
        stmt = stmt.where(Decision.decision_date >= date_from)
    if date_to:
        stmt = stmt.where(Decision.decision_date <= date_to)
    if query and query.strip():
        pattern = f"%{query.strip()}%"
        stmt = stmt.where(
            or_(
                Decision.decision_code.ilike(pattern),
                Decision.title.ilike(pattern),
                Decision.statement.ilike(pattern),
                Decision.topic_key.ilike(pattern),
            )
        )
    stmt = stmt.order_by(Decision.decision_date.desc().nulls_last(), Decision.id.desc())
    stmt = stmt.limit(limit).offset(offset)
    return list(db.execute(stmt).scalars().unique().all())


def get_decision_by_id_or_code(db: Session, identifier: int | str) -> Decision | None:
    stmt = _base_decision_query()
    if isinstance(identifier, int) or str(identifier).isdigit():
        stmt = stmt.where(Decision.id == int(identifier))
    else:
        stmt = stmt.where(Decision.decision_code == str(identifier).upper().replace("-", "_"))
    return db.execute(stmt).scalars().unique().first()


def update_decision(
    db: Session,
    decision_id: int,
    payload: DecisionUpdateIn,
) -> Decision:
    """Apply manual user corrections and record audit feedback."""
    dec = get_decision_by_id_or_code(db, decision_id)
    if not dec:
        raise ValueError(f"Decision {decision_id} not found.")

    changes: dict[str, Any] = {}
    if payload.title is not None:
        changes["title"] = {"old": dec.title, "new": payload.title}
        dec.title = payload.title
    if payload.statement is not None:
        changes["statement"] = {"old": dec.statement, "new": payload.statement}
        dec.statement = payload.statement
    if payload.status is not None:
        changes["status"] = {"old": dec.status, "new": payload.status}
        dec.status = payload.status
    if payload.decision_date is not None:
        changes["decision_date"] = {
            "old": dec.decision_date.isoformat() if dec.decision_date else None,
            "new": payload.decision_date.isoformat(),
        }
        dec.decision_date = payload.decision_date
    if payload.rationale is not None:
        changes["rationale"] = {"old": dec.rationale_json, "new": payload.rationale}
        dec.rationale_json = payload.rationale
        dec.rationale_available = bool(payload.rationale)
    if payload.participants is not None:
        dec.participants_json = payload.participants
        changes["participants"] = payload.participants
    if payload.constraints is not None:
        dec.constraints_json = payload.constraints
        changes["constraints"] = payload.constraints
    if payload.assumptions is not None:
        dec.assumptions_json = payload.assumptions
        changes["assumptions"] = payload.assumptions

    if payload.rejected_alternatives is not None:
        for alt in list(dec.alternatives):
            if alt.is_rejected:
                db.delete(alt)
        db.flush()
        for r in payload.rejected_alternatives:
            reason_clean = r.reason.strip() if r.reason else "unavailable"
            reason_avail = reason_clean.lower() != "unavailable"
            db.add(
                Alternative(
                    decision_id=dec.id,
                    name=r.name.strip(),
                    is_selected=False,
                    is_rejected=True,
                    rejection_reason=reason_clean if reason_avail else "unavailable",
                    reason_available=reason_avail,
                    is_inferred=r.is_inferred,
                )
            )
        changes["rejected_alternatives"] = [r.model_dump() for r in payload.rejected_alternatives]

    dec.manually_edited = True
    prov = dict(dec.provenance_json or {})
    prov["manually_verified"] = True
    dec.provenance_json = prov

    db.add(
        UserFeedback(
            entity_type="decision",
            entity_id=dec.id,
            feedback_type="correction",
            comment=payload.comment or "Manual decision update",
            payload_json=changes,
        )
    )
    db.commit()
    return get_decision_by_id_or_code(db, dec.id)  # type: ignore[return-value]


def get_projects(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(select(Project).order_by(Project.name)).scalars().all()
    out: list[dict[str, Any]] = []
    for p in rows:
        doc_count = db.execute(
            select(func.count(Document.id)).where(Document.project_id == p.id)
        ).scalar_one()
        dec_count = db.execute(
            select(func.count(Decision.id)).where(Decision.project_id == p.id)
        ).scalar_one()
        out.append(
            {
                "id": p.id,
                "name": p.name,
                "slug": p.slug,
                "description": p.description,
                "document_count": int(doc_count),
                "decision_count": int(dec_count),
            }
        )
    return out
