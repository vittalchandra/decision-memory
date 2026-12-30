"""FastAPI endpoints for decisions, relationships, archaeology, graph, and counterfactuals."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.decisions.archaeology import reconstruct_decision_history
from app.decisions.counterfactual import explore_hypothetical, get_counterfactual_overview
from app.decisions.decision_service import (
    get_decision_by_id_or_code,
    get_projects,
    list_decisions,
    serialize_decision,
    update_decision,
)
from app.decisions.relationship_service import (
    build_decision_graph,
    create_relationship,
    discover_unverified_topic_links,
    list_relationships,
    verify_relationship,
)
from app.models.schemas import (
    CounterfactualRequest,
    DecisionOut,
    DecisionUpdateIn,
    RelationshipCreateIn,
    RelationshipOut,
)

router = APIRouter(prefix="/api", tags=["decisions"])


@router.get("/projects", response_model=list[dict])
def api_list_projects(db: Session = Depends(get_db)) -> list[dict]:
    return get_projects(db)


@router.get("/decisions", response_model=list[DecisionOut])
def api_list_decisions(
    query: str | None = Query(default=None),
    project: str | None = Query(default=None),
    status: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[DecisionOut]:
    rows = list_decisions(
        db,
        query=query,
        project=project,
        status=status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return [serialize_decision(d) for d in rows]


@router.get("/decisions/{identifier}", response_model=DecisionOut)
def api_get_decision(identifier: str, db: Session = Depends(get_db)) -> DecisionOut:
    dec = get_decision_by_id_or_code(db, identifier)
    if not dec:
        raise HTTPException(status_code=404, detail=f"Decision '{identifier}' not found.")
    return serialize_decision(dec)


@router.patch("/decisions/{decision_id}", response_model=DecisionOut)
def api_update_decision(
    decision_id: int, payload: DecisionUpdateIn, db: Session = Depends(get_db)
) -> DecisionOut:
    try:
        dec = update_decision(db, decision_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return serialize_decision(dec)


@router.get("/decisions/{identifier}/archaeology", response_model=dict)
def api_decision_archaeology(identifier: str, db: Session = Depends(get_db)) -> dict:
    try:
        return reconstruct_decision_history(db, identifier)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/decisions/{identifier}/counterfactual", response_model=dict)
def api_counterfactual_overview(identifier: str, db: Session = Depends(get_db)) -> dict:
    try:
        return get_counterfactual_overview(db, identifier)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/counterfactual/explore", response_model=dict)
def api_explore_counterfactual(
    payload: CounterfactualRequest, db: Session = Depends(get_db)
) -> dict:
    try:
        return explore_hypothetical(
            db,
            payload.decision_id,
            payload.hypothetical_alternative,
            payload.scenario_note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/relationships", response_model=list[RelationshipOut])
def api_list_relationships(
    decision_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[RelationshipOut]:
    return list_relationships(db, decision_id=decision_id)


@router.post("/relationships", response_model=RelationshipOut)
def api_create_relationship(
    payload: RelationshipCreateIn, db: Session = Depends(get_db)
) -> RelationshipOut:
    try:
        return create_relationship(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/relationships/{relationship_id}/verify", response_model=RelationshipOut)
def api_verify_relationship(
    relationship_id: int,
    verified: bool = Query(default=True),
    comment: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> RelationshipOut:
    try:
        return verify_relationship(db, relationship_id, verified=verified, comment=comment)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/relationships/discover-unverified", response_model=list[RelationshipOut])
def api_discover_unverified_links(db: Session = Depends(get_db)) -> list[RelationshipOut]:
    return discover_unverified_topic_links(db)


@router.get("/graph", response_model=dict)
def api_decision_graph(
    project: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    return build_decision_graph(db, project=project)
