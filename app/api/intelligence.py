"""FastAPI endpoints for Drift Detection and Decision Analytics."""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.decisions.drift_detection import (
    detect_decision_drift,
    list_drift_alerts,
    review_drift_alert,
)
from app.models.db_models import (
    Alternative,
    Decision,
    DecisionRelationship,
    Document,
    DriftAlert,
    Project,
)
from app.models.schemas import DriftAlertOut, DriftReviewIn

router = APIRouter(prefix="/api", tags=["intelligence"])


@router.get("/drift", response_model=list[DriftAlertOut])
def api_list_drift_alerts(
    status: str | None = Query(default=None),
    project: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[DriftAlertOut]:
    return list_drift_alerts(db, status=status, project=project)


@router.post("/drift/scan", response_model=dict)
def api_run_drift_scan(db: Session = Depends(get_db)) -> dict:
    created = detect_decision_drift(db)
    return {"new_alerts": len(created), "alerts": [a.model_dump(mode="json") for a in created]}


@router.post("/drift/{alert_id}/review", response_model=DriftAlertOut)
def api_review_drift_alert(
    alert_id: int, payload: DriftReviewIn, db: Session = Depends(get_db)
) -> DriftAlertOut:
    try:
        return review_drift_alert(db, alert_id, status=payload.status, comment=payload.comment)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/analytics", response_model=dict)
def api_analytics(db: Session = Depends(get_db)) -> dict:
    total_docs = int(db.execute(select(func.count(Document.id))).scalar_one())
    total_decisions = int(db.execute(select(func.count(Decision.id))).scalar_one())
    total_projects = int(db.execute(select(func.count(Project.id))).scalar_one())
    total_rels = int(db.execute(select(func.count(DecisionRelationship.id))).scalar_one())
    open_drifts = int(
        db.execute(select(func.count(DriftAlert.id)).where(DriftAlert.status == "open")).scalar_one()
    )
    total_drifts = int(db.execute(select(func.count(DriftAlert.id))).scalar_one())

    decisions = db.execute(select(Decision)).scalars().all()
    status_counts = Counter(d.status for d in decisions)
    project_counts = Counter(d.project.name if d.project else "Unassigned" for d in decisions)
    month_counts = Counter(
        d.decision_date.strftime("%Y-%m") for d in decisions if d.decision_date
    )
    missing_rationale = sum(1 for d in decisions if not d.rationale_available)
    manually_edited = sum(1 for d in decisions if d.manually_edited)

    rels = db.execute(select(DecisionRelationship)).scalars().all()
    rel_type_counts = Counter(r.relationship_type for r in rels)
    unverified_rels = sum(1 for r in rels if r.requires_verification)

    alts = db.execute(select(Alternative).where(Alternative.is_rejected.is_(True))).scalars().all()
    rejected_alt_counts = Counter(a.name for a in alts)
    missing_rej_reasons = sum(1 for a in alts if not a.reason_available)

    drifts = db.execute(select(DriftAlert)).scalars().all()
    drift_severity_counts = Counter(dr.severity for dr in drifts)
    drift_status_counts = Counter(dr.status for dr in drifts)

    recent_decisions = [
        {
            "id": d.id,
            "decision_code": d.decision_code,
            "title": d.title,
            "status": d.status,
            "decision_date": d.decision_date.isoformat() if d.decision_date else None,
            "project": d.project.name if d.project else "Unassigned",
            "source_document": d.source_document.filename if d.source_document else None,
        }
        for d in sorted(
            decisions,
            key=lambda x: (x.decision_date.isoformat() if x.decision_date else "", x.id),
            reverse=True,
        )[:8]
    ]

    return {
        "kpis": {
            "total_documents": total_docs,
            "total_decisions": total_decisions,
            "total_projects": total_projects,
            "linked_relationships": total_rels,
            "open_drift_alerts": open_drifts,
            "total_drift_alerts": total_drifts,
            "unverified_relationships": unverified_rels,
            "missing_rationale_count": missing_rationale,
            "rejected_alternatives_count": len(alts),
            "missing_rejection_reason_count": missing_rej_reasons,
            "manually_edited_count": manually_edited,
        },
        "status_distribution": dict(status_counts),
        "decisions_by_project": dict(project_counts),
        "decisions_by_month": dict(sorted(month_counts.items())),
        "relationship_types": dict(rel_type_counts),
        "top_rejected_alternatives": dict(rejected_alt_counts.most_common(12)),
        "drift_by_severity": dict(drift_severity_counts),
        "drift_by_status": dict(drift_status_counts),
        "recent_decisions": recent_decisions,
    }
