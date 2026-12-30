"""Counterfactual Decision Explorer.

Strictly separates documented HISTORICAL FACTS from HYPOTHETICAL ANALYSIS.
Hypothetical reasoning is never presented as something that actually occurred.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.decisions.decision_service import get_decision_by_id_or_code
from app.models.db_models import Decision, DecisionRelationship


def get_counterfactual_overview(db: Session, identifier: int | str) -> dict[str, Any]:
    """Return documented selected choice, rejected alternatives, constraints, and dependents."""
    dec = get_decision_by_id_or_code(db, identifier)
    if not dec:
        raise ValueError(f"Decision '{identifier}' not found.")

    dependent_edges = db.execute(
        select(DecisionRelationship).where(
            DecisionRelationship.target_decision_id == dec.id,
            DecisionRelationship.relationship_type.in_(["DEPENDS_ON", "INFLUENCED"]),
        )
    ).scalars().all()

    downstream: list[dict[str, Any]] = []
    for e in dependent_edges:
        src = db.get(Decision, e.source_decision_id)
        if src:
            downstream.append(
                {
                    "decision_id": src.id,
                    "decision_code": src.decision_code,
                    "title": src.title,
                    "relationship_type": e.relationship_type,
                    "status": src.status,
                }
            )

    rejected = [
        {
            "name": a.name,
            "rejection_reason": a.rejection_reason if a.reason_available else "unavailable",
            "reason_available": a.reason_available,
            "is_inferred": a.is_inferred,
        }
        for a in dec.alternatives
        if a.is_rejected
    ]
    other_options = [
        {"name": a.name, "is_inferred": a.is_inferred}
        for a in dec.alternatives
        if not a.is_rejected
    ]

    return {
        "historical_facts": {
            "is_hypothetical": False,
            "decision_id": dec.id,
            "decision_code": dec.decision_code,
            "title": dec.title,
            "selected_decision": dec.statement,
            "decision_date": dec.decision_date.isoformat() if dec.decision_date else None,
            "status": dec.status,
            "rationale": list(dec.rationale_json or []),
            "rationale_available": dec.rationale_available,
            "rejected_alternatives": rejected,
            "other_considered_alternatives": other_options,
            "constraints": list(dec.constraints_json or []),
            "assumptions": list(dec.assumptions_json or []),
            "source_document": dec.source_document.filename if dec.source_document else None,
            "source_page": dec.source_page,
            "downstream_decisions": downstream,
        }
    }


def explore_hypothetical(
    db: Session,
    decision_id: int,
    hypothetical_alternative: str,
    scenario_note: str | None = None,
) -> dict[str, Any]:
    """Build a clearly labeled hypothetical what-if assessment alongside historical facts."""
    overview = get_counterfactual_overview(db, decision_id)
    facts = overview["historical_facts"]

    target_name = hypothetical_alternative.strip()
    matched_rejected = next(
        (r for r in facts["rejected_alternatives"] if r["name"].lower() == target_name.lower()),
        None,
    )

    known_barriers: list[str] = []
    if matched_rejected:
        if matched_rejected["reason_available"]:
            known_barriers.append(
                f"Previously documented rejection reason: {matched_rejected['rejection_reason']}"
            )
        else:
            known_barriers.append(
                "Previously rejected, but the original rejection reason is unavailable in source documents."
            )
    else:
        known_barriers.append(
            f"'{target_name}' does not appear as a documented rejected alternative for this decision."
        )

    constraints_to_check = [
        f"Verify whether '{target_name}' satisfies constraint: {c}"
        for c in facts["constraints"]
    ] or ["No explicit constraints were documented; confirm requirements before evaluating."]

    impacted = [
        f"{d['decision_code']} ({d['title']}) — linked via {d['relationship_type']}"
        for d in facts["downstream_decisions"]
    ]

    tradeoff_notes = [
        f"Choosing '{target_name}' instead of '{facts['selected_decision']}' would require re-evaluating "
        f"{len(facts['rationale'])} documented rationale point(s)."
        if facts["rationale"]
        else f"Original rationale is unavailable, so trade-off comparison against '{target_name}' is limited."
    ]
    if scenario_note:
        tradeoff_notes.append(f"Scenario assumption supplied by user (hypothetical): {scenario_note}")

    return {
        "historical_facts": facts,
        "hypothetical_analysis": {
            "is_hypothetical": True,
            "label": "HYPOTHETICAL ANALYSIS — DID NOT HAPPEN HISTORICALLY",
            "alternative_explored": target_name,
            "was_previously_rejected": matched_rejected is not None,
            "documented_barriers": known_barriers,
            "constraints_requiring_revalidation": constraints_to_check,
            "potentially_impacted_downstream_decisions": impacted,
            "analytical_notes": tradeoff_notes,
            "disclaimer": (
                "This section is strictly a hypothetical counterfactual exploration for decision "
                "support. It must not be treated as historical fact or organizational record."
            ),
        },
    }
