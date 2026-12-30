"""Phases 6-8 tests: Archaeology, Drift Detection, and Counterfactual Explorer."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.decisions.archaeology import reconstruct_decision_history
from app.decisions.counterfactual import explore_hypothetical
from app.decisions.drift_detection import detect_decision_drift, review_drift_alert
from app.decisions.relationship_service import verify_relationship
from app.extraction.decision_extractor import extract_decisions_for_document
from app.ingestion.processor import ingest_file
from app.models.db_models import Decision, DecisionRelationship


@pytest.fixture()
def intel_env(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'intel.db'}", future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = SessionLocal()

    d1 = tmp_path / "2026-01-12_db_choice.md"
    d1.write_text(
        """---
title: Initial Database Selection
date: 2026-01-12
project: Payment Gateway
---

# Selection
Decision ID: DEC_001
Title: Database Selection
Decision: Use PostgreSQL single-node instance.
Status: accepted
Topic: database_selection
Rationale: Transactional consistency; Relational schema integrity
Rejected Alternatives: MongoDB (Relational data model was preferred)
Constraints: ACID compliance; P99 latency under 100 ms
Assumptions: Daily payment database write volume stays below 150k transactions.
""",
        encoding="utf-8",
    )
    d2 = tmp_path / "2026-02-10_indexing.md"
    d2.write_text(
        """---
title: Indexing Strategy
date: 2026-02-10
project: Payment Gateway
---

# Indexing
Decision ID: DEC_002
Title: Composite Indexing Strategy
Decision: Add composite B-tree indexes on ledger transactions.
Status: accepted
Depends On: DEC_001
Rationale: Faster settlement queries
""",
        encoding="utf-8",
    )
    d3 = tmp_path / "2026-03-20_growth_report.md"
    d3.write_text(
        """---
title: Q1 Growth and Load Report
date: 2026-03-20
project: Payment Gateway
---

# Database Load Observations
Daily payment database write volume exceeded forecast and grew to 480k transactions per day.
Significant write amplification bottleneck observed during peak evening traffic.
""",
        encoding="utf-8",
    )
    d4 = tmp_path / "2026-04-08_reconsider.md"
    d4.write_text(
        """---
title: April Architecture Review
date: 2026-04-08
project: Payment Gateway
---

# Review
Decision ID: DEC_003
Title: Reconsider Single-Node PostgreSQL
Decision: Reconsider PostgreSQL single-node deployment and benchmark Citus sharding.
Status: reconsidered
Reconsiders: DEC_001
Rationale: Write amplification exceeded Q1 forecast
""",
        encoding="utf-8",
    )

    for p in (d1, d2, d3, d4):
        doc, _ = ingest_file(session, p, copy_to_uploads=False)
        extract_decisions_for_document(session, doc.id)

    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_decision_drift_flags_assumption_growth_without_reversing(intel_env) -> None:
    session = intel_env
    alerts = detect_decision_drift(session)
    assert len(alerts) >= 1
    top = alerts[0]
    assert top.decision_code == "DEC_001"
    assert top.severity == "high"
    assert top.status == "open"
    assert "150k" in top.original_assumption
    assert "480k" in top.new_information

    # Original decision MUST NOT be auto-reversed!
    dec1 = session.query(Decision).filter_by(decision_code="DEC_001").one()
    assert dec1.status == "accepted"

    # Human review workflow
    reviewed = review_drift_alert(session, top.id, status="confirmed", comment="Needs sharding RFC")
    assert reviewed.status == "confirmed"
    assert reviewed.reviewed_at is not None


def test_archaeology_distinguishes_reconsideration_from_reversal(intel_env) -> None:
    session = intel_env
    detect_decision_drift(session)
    hist = reconstruct_decision_history(session, "DEC_001")
    assert hist["lifecycle_verdict"] == "discussed_again_not_reversed"
    kinds = [e["event_kind"] for e in hist["timeline"]]
    assert "original_decision" in kinds
    assert "discussed_again_not_reversed" in kinds
    assert "reversed_or_superseded" not in kinds
    assert "drift_alert" in kinds
    assert len(hist["supporting_documents"]) >= 3


def test_counterfactual_separates_facts_from_hypothetical(intel_env) -> None:
    session = intel_env
    dec1 = session.query(Decision).filter_by(decision_code="DEC_001").one()
    cf = explore_hypothetical(
        session, dec1.id, "MongoDB", scenario_note="Suppose data became schema-less"
    )
    assert cf["historical_facts"]["is_hypothetical"] is False
    assert cf["hypothetical_analysis"]["is_hypothetical"] is True
    assert "DID NOT HAPPEN" in cf["hypothetical_analysis"]["label"]
    assert cf["hypothetical_analysis"]["was_previously_rejected"] is True
    assert any("DEC_002" in s for s in cf["hypothetical_analysis"]["potentially_impacted_downstream_decisions"])
    assert any("ACID compliance" in c for c in cf["hypothetical_analysis"]["constraints_requiring_revalidation"])


def test_relationship_verification(intel_env) -> None:
    session = intel_env
    rel = session.query(DecisionRelationship).first()
    assert rel is not None
    updated = verify_relationship(session, rel.id, verified=True, comment="Confirmed in review")
    assert updated.verified_by_user is True
    assert updated.requires_verification is False
