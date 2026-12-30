"""Decision Archaeology: chronological reconstruction distinguishing revisit vs. reversal."""

from __future__ import annotations

from collections import deque
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.decisions.decision_service import get_decision_by_id_or_code, serialize_decision
from app.models.db_models import (
    Decision,
    DecisionRelationship,
    Document,
    DriftAlert,
)


def reconstruct_decision_history(
    db: Session, identifier: int | str
) -> dict[str, Any]:
    """Reconstruct complete historical lineage and chronological timeline for a decision."""
    focal = get_decision_by_id_or_code(db, identifier)
    if not focal:
        raise ValueError(f"Decision '{identifier}' not found.")

    # BFS over all connected relationship edges (max 25 nodes for clean visualization)
    visited_ids: set[int] = {focal.id}
    queue: deque[int] = deque([focal.id])
    collected_edges: dict[int, DecisionRelationship] = {}

    while queue and len(visited_ids) < 25:
        current_id = queue.popleft()
        edges = db.execute(
            select(DecisionRelationship).where(
                or_(
                    DecisionRelationship.source_decision_id == current_id,
                    DecisionRelationship.target_decision_id == current_id,
                )
            )
        ).scalars().all()
        for e in edges:
            collected_edges[e.id] = e
            for nxt in (e.source_decision_id, e.target_decision_id):
                if nxt not in visited_ids:
                    visited_ids.add(nxt)
                    queue.append(nxt)

    lineage_decisions = (
        db.execute(
            select(Decision)
            .options(
                selectinload(Decision.project),
                selectinload(Decision.source_document),
                selectinload(Decision.alternatives),
                selectinload(Decision.evidence_items),
            )
            .where(Decision.id.in_(visited_ids))
        )
        .scalars()
        .unique()
        .all()
    )
    dec_by_id = {d.id: d for d in lineage_decisions}

    # Gather drift alerts associated with any decision in lineage
    drifts = (
        db.execute(
            select(DriftAlert).where(DriftAlert.decision_id.in_(visited_ids))
        )
        .scalars()
        .all()
    )

    reconsiderations: list[dict[str, Any]] = []
    superseding: list[dict[str, Any]] = []
    contradictions: list[dict[str, Any]] = []
    modifications: list[dict[str, Any]] = []
    supporting_docs: dict[int, dict[str, Any]] = {}

    for d in lineage_decisions:
        if d.source_document:
            supporting_docs[d.source_document.id] = {
                "document_id": d.source_document.id,
                "filename": d.source_document.filename,
                "title": d.source_document.title,
                "doc_date": d.source_document.doc_date.isoformat() if d.source_document.doc_date else None,
                "doc_type": d.source_document.doc_type,
            }

    # Build chronological timeline events
    timeline: list[dict[str, Any]] = []
    # Map decision IDs to outgoing relationship types targeting earlier nodes
    outgoing_by_src: dict[int, list[DecisionRelationship]] = {}
    for e in collected_edges.values():
        outgoing_by_src.setdefault(e.source_decision_id, []).append(e)

    is_reversed = False
    is_reconsidered = False
    has_contradiction = False

    for d in lineage_decisions:
        out_edges = outgoing_by_src.get(d.id, [])
        rel_types = {e.relationship_type for e in out_edges}

        # Distinguish reversal/superseding vs. discussion/reconsideration
        if d.id == focal.id:
            event_kind = "original_decision"
            interpretation = "Focal decision record"
        elif "SUPERSEDED" in rel_types and any(
            e.target_decision_id == focal.id and e.relationship_type == "SUPERSEDED"
            for e in out_edges
        ):
            event_kind = "reversed_or_superseded"
            interpretation = "Explicitly reversed / superseded the focal decision"
            is_reversed = True
            superseding.append(serialize_decision(d).model_dump(mode="json"))
        elif "RECONSIDERED" in rel_types or d.status == "reconsidered":
            event_kind = "discussed_again_not_reversed"
            interpretation = "Revisited / reconsidered — NOT a formal reversal"
            is_reconsidered = True
            reconsiderations.append(serialize_decision(d).model_dump(mode="json"))
        elif "CONTRADICTS" in rel_types:
            event_kind = "contradiction_flagged"
            interpretation = "Conflicts with an earlier decision in this lineage"
            has_contradiction = True
            contradictions.append(serialize_decision(d).model_dump(mode="json"))
        elif "SUPERSEDED" in rel_types or d.status == "superseded":
            event_kind = "reversed_or_superseded"
            interpretation = "Superseding decision in the broader lineage"
            superseding.append(serialize_decision(d).model_dump(mode="json"))
        elif "DEPENDS_ON" in rel_types:
            event_kind = "dependency"
            interpretation = "Depends on another decision in this lineage"
            modifications.append(serialize_decision(d).model_dump(mode="json"))
        else:
            event_kind = "modification_or_followup"
            interpretation = "Related follow-up or influencing decision"
            modifications.append(serialize_decision(d).model_dump(mode="json"))

        timeline.append(
            {
                "date": d.decision_date.isoformat() if d.decision_date else "undated",
                "event_kind": event_kind,
                "interpretation": interpretation,
                "decision_id": d.id,
                "decision_code": d.decision_code,
                "title": d.title,
                "statement": d.statement,
                "status": d.status,
                "source_document": d.source_document.filename if d.source_document else None,
                "source_page": d.source_page,
                "rationale": list(d.rationale_json or []),
                "rejected_alternatives": [
                    {
                        "name": a.name,
                        "reason": a.rejection_reason if a.reason_available else "unavailable",
                    }
                    for a in d.alternatives
                    if a.is_rejected
                ],
                "is_focal": d.id == focal.id,
            }
        )

    for dr in drifts:
        trig_doc = db.get(Document, dr.trigger_document_id) if dr.trigger_document_id else None
        if trig_doc:
            supporting_docs[trig_doc.id] = {
                "document_id": trig_doc.id,
                "filename": trig_doc.filename,
                "title": trig_doc.title,
                "doc_date": trig_doc.doc_date.isoformat() if trig_doc.doc_date else None,
                "doc_type": trig_doc.doc_type,
            }
        timeline.append(
            {
                "date": (
                    trig_doc.doc_date.isoformat()
                    if trig_doc and trig_doc.doc_date
                    else dr.created_at.date().isoformat()
                ),
                "event_kind": "drift_alert",
                "interpretation": f"Possible assumption drift ({dr.severity} severity) — requires human review",
                "decision_id": dr.decision_id,
                "decision_code": dec_by_id[dr.decision_id].decision_code
                if dr.decision_id in dec_by_id
                else None,
                "title": f"Drift Alert: {dr.original_assumption[:70]}",
                "statement": dr.new_information,
                "status": dr.status,
                "source_document": trig_doc.filename if trig_doc else None,
                "source_page": dr.supporting_page,
                "rationale": [dr.reason],
                "rejected_alternatives": [],
                "is_focal": False,
            }
        )

    # Sort chronologically (undated items last)
    timeline.sort(key=lambda e: (e["date"] == "undated", e["date"], 0 if e["is_focal"] else 1))

    # Overall status interpretation
    if focal.status == "superseded" or is_reversed:
        lifecycle_verdict = "superseded_reversed"
        verdict_explanation = "This decision was explicitly superseded/reversed by a later decision."
    elif is_reconsidered or focal.status == "reconsidered":
        lifecycle_verdict = "discussed_again_not_reversed"
        verdict_explanation = (
            "This decision was reconsidered/discussed again, but no formal reversal or superseding "
            "decision has been documented."
        )
    elif has_contradiction:
        lifecycle_verdict = "contradicted"
        verdict_explanation = "A later decision contradicts this decision; human review recommended."
    else:
        lifecycle_verdict = "active_unchanged"
        verdict_explanation = "No superseding or contradicting decisions were found in the corpus."

    serialized_edges: list[dict[str, Any]] = []
    for e in collected_edges.values():
        src = dec_by_id.get(e.source_decision_id)
        tgt = dec_by_id.get(e.target_decision_id)
        edoc = db.get(Document, e.source_document_id) if e.source_document_id else None
        serialized_edges.append(
            {
                "id": e.id,
                "source_code": src.decision_code if src else str(e.source_decision_id),
                "source_title": src.title if src else "",
                "target_code": tgt.decision_code if tgt else str(e.target_decision_id),
                "target_title": tgt.title if tgt else "",
                "relationship_type": e.relationship_type,
                "evidence_text": e.evidence_text,
                "source_document": edoc.filename if edoc else None,
                "confidence": e.confidence,
                "requires_verification": e.requires_verification,
                "verified_by_user": e.verified_by_user,
            }
        )

    return {
        "focal_decision": serialize_decision(focal).model_dump(mode="json"),
        "lifecycle_verdict": lifecycle_verdict,
        "verdict_explanation": verdict_explanation,
        "original_rationale": list(focal.rationale_json or []),
        "alternatives_considered": [
            {
                "name": a.name,
                "is_rejected": a.is_rejected,
                "rejection_reason": a.rejection_reason if a.reason_available else "unavailable",
                "reason_available": a.reason_available,
            }
            for a in focal.alternatives
        ],
        "modifications": modifications,
        "reconsiderations": reconsiderations,
        "superseding_decisions": superseding,
        "contradictions": contradictions,
        "relationships": serialized_edges,
        "supporting_documents": sorted(
            supporting_docs.values(), key=lambda x: x["doc_date"] or "9999-99-99"
        ),
        "drift_alerts_count": len(drifts),
        "timeline": timeline,
    }
