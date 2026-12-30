"""Decision relationship management with strict evidence-verification semantics."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.db_models import (
    Decision,
    DecisionRelationship,
    Document,
    UserFeedback,
)
from app.models.schemas import RelationshipCreateIn, RelationshipOut


def serialize_relationship(db: Session, rel: DecisionRelationship) -> RelationshipOut:
    src = db.get(Decision, rel.source_decision_id)
    tgt = db.get(Decision, rel.target_decision_id)
    doc = db.get(Document, rel.source_document_id) if rel.source_document_id else None
    return RelationshipOut(
        id=rel.id,
        source_decision_id=rel.source_decision_id,
        source_decision_code=src.decision_code if src else None,
        source_decision_title=src.title if src else None,
        target_decision_id=rel.target_decision_id,
        target_decision_code=tgt.decision_code if tgt else None,
        target_decision_title=tgt.title if tgt else None,
        relationship_type=rel.relationship_type,  # type: ignore[arg-type]
        evidence_text=rel.evidence_text,
        source_document_id=rel.source_document_id,
        source_document_filename=doc.filename if doc else None,
        confidence=float(rel.confidence),
        requires_verification=bool(rel.requires_verification),
        verified_by_user=bool(rel.verified_by_user),
    )


def list_relationships(db: Session, decision_id: int | None = None) -> list[RelationshipOut]:
    stmt = select(DecisionRelationship)
    if decision_id is not None:
        stmt = stmt.where(
            (DecisionRelationship.source_decision_id == decision_id)
            | (DecisionRelationship.target_decision_id == decision_id)
        )
    stmt = stmt.order_by(DecisionRelationship.confidence.desc(), DecisionRelationship.id)
    rels = db.execute(stmt).scalars().all()
    return [serialize_relationship(db, r) for r in rels]


def create_relationship(db: Session, payload: RelationshipCreateIn) -> RelationshipOut:
    if payload.source_decision_id == payload.target_decision_id:
        raise ValueError("A decision cannot have a relationship with itself.")
    src = db.get(Decision, payload.source_decision_id)
    tgt = db.get(Decision, payload.target_decision_id)
    if not src or not tgt:
        raise ValueError("Both source and target decisions must exist.")

    existing = db.execute(
        select(DecisionRelationship).where(
            DecisionRelationship.source_decision_id == src.id,
            DecisionRelationship.target_decision_id == tgt.id,
            DecisionRelationship.relationship_type == payload.relationship_type,
        )
    ).scalar_one_or_none()
    if existing:
        return serialize_relationship(db, existing)

    rel = DecisionRelationship(
        source_decision_id=src.id,
        target_decision_id=tgt.id,
        relationship_type=payload.relationship_type,
        evidence_text=payload.evidence_text,
        source_document_id=src.source_document_id,
        confidence=payload.confidence,
        requires_verification=payload.requires_verification,
        verified_by_user=not payload.requires_verification,
    )
    db.add(rel)
    db.commit()
    db.refresh(rel)
    return serialize_relationship(db, rel)


def verify_relationship(
    db: Session, relationship_id: int, *, verified: bool = True, comment: str | None = None
) -> RelationshipOut:
    rel = db.get(DecisionRelationship, relationship_id)
    if not rel:
        raise ValueError(f"Relationship {relationship_id} not found.")
    rel.verified_by_user = verified
    rel.requires_verification = not verified
    if verified:
        rel.confidence = max(rel.confidence, 0.92)
    db.add(
        UserFeedback(
            entity_type="relationship",
            entity_id=rel.id,
            feedback_type="verification",
            comment=comment or ("Verified relationship" if verified else "Flagged for verification"),
            payload_json={"verified": verified},
        )
    )
    db.commit()
    db.refresh(rel)
    return serialize_relationship(db, rel)


def discover_unverified_topic_links(db: Session) -> list[RelationshipOut]:
    """Identify same-project, same-topic chronological pairs requiring human verification.

    Strictly marks every discovered edge as requires_verification=True so semantic/topic
    similarity is NEVER misrepresented as proven causality.
    """
    decisions = (
        db.execute(
            select(Decision)
            .where(Decision.topic_key.is_not(None))
            .order_by(Decision.decision_date.asc().nulls_last(), Decision.id.asc())
        )
        .scalars()
        .all()
    )
    groups: dict[tuple[int | None, str], list[Decision]] = {}
    for d in decisions:
        key = (d.project_id, (d.topic_key or "").lower())
        groups.setdefault(key, []).append(d)

    created: list[RelationshipOut] = []
    for (_proj_id, topic), items in groups.items():
        if len(items) < 2:
            continue
        for earlier, later in zip(items, items[1:]):
            # Skip if any edge already exists between this pair
            exists = db.execute(
                select(DecisionRelationship).where(
                    (
                        (DecisionRelationship.source_decision_id == later.id)
                        & (DecisionRelationship.target_decision_id == earlier.id)
                    )
                    | (
                        (DecisionRelationship.source_decision_id == earlier.id)
                        & (DecisionRelationship.target_decision_id == later.id)
                    )
                )
            ).scalar_one_or_none()
            if exists:
                continue
            rel_type = (
                "SUPERSEDED"
                if later.status == "superseded"
                else "RECONSIDERED"
                if later.status == "reconsidered"
                else "INFLUENCED"
            )
            rel = DecisionRelationship(
                source_decision_id=later.id,
                target_decision_id=earlier.id,
                relationship_type=rel_type,
                evidence_text=f"Same project & topic '{topic}' chronological match (unverified).",
                source_document_id=later.source_document_id,
                confidence=0.52,
                requires_verification=True,
                verified_by_user=False,
            )
            db.add(rel)
            db.flush()
            created.append(serialize_relationship(db, rel))
    db.commit()
    return created


def build_decision_graph(db: Session, project: str | None = None) -> dict[str, Any]:
    """Export nodes and edges for interactive graph rendering."""
    stmt = select(Decision)
    decisions = db.execute(stmt).scalars().all()
    if project:
        decisions = [d for d in decisions if d.project and d.project.name == project]
    node_ids = {d.id for d in decisions}

    edges = db.execute(select(DecisionRelationship)).scalars().all()
    filtered_edges = [
        e for e in edges if e.source_decision_id in node_ids and e.target_decision_id in node_ids
    ]

    return {
        "nodes": [
            {
                "id": d.id,
                "code": d.decision_code,
                "title": d.title,
                "status": d.status,
                "date": d.decision_date.isoformat() if d.decision_date else None,
                "project": d.project.name if d.project else None,
            }
            for d in decisions
        ],
        "edges": [
            {
                "id": e.id,
                "source": e.source_decision_id,
                "target": e.target_decision_id,
                "type": e.relationship_type,
                "confidence": e.confidence,
                "requires_verification": e.requires_verification,
                "evidence_text": e.evidence_text,
            }
            for e in filtered_edges
        ],
    }
