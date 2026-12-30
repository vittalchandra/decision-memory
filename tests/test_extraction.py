"""Phase 3 tests: structured decision extraction, validation, and provenance rules."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.extraction.decision_extractor import extract_decisions_for_document
from app.extraction.validators import validate_extracted_decisions
from app.ingestion.processor import ingest_file
from app.models.db_models import Alternative, Decision, DecisionRelationship


@pytest.fixture()
def db_session(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'extract.db'}", future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_structured_extraction_with_relationships_and_missing_reason(
    db_session, tmp_path: Path
) -> None:
    doc1 = tmp_path / "2026-01-12_pg_meeting.md"
    doc1.write_text(
        """---
title: Payment Gateway Database Selection
date: 2026-01-12
project: Payment Gateway
---

# Architecture Decision

Decision ID: DEC_001
Title: Database Selection
Decision: Use PostgreSQL for the Payment Gateway transactional ledger.
Status: accepted
Topic: database_selection
Rationale: Transactional consistency; Relational data structure
Alternatives Considered: PostgreSQL; MongoDB; CockroachDB
Rejected Alternatives: MongoDB (Relational data model was preferred); CockroachDB
Participants: Asha Rao, Vikram Nair
Constraints: ACID compliance; PCI-DSS auditability
Assumptions: Daily write volume stays below 150k transactions during Year 1.
Evidence: "The team approved PostgreSQL for transactional consistency and rejected MongoDB because a relational data model was preferred."
""",
        encoding="utf-8",
    )
    d1, _ = ingest_file(db_session, doc1, copy_to_uploads=False)
    decisions1, warnings1 = extract_decisions_for_document(db_session, d1.id)
    assert len(decisions1) == 1
    assert d1.extraction_status == "extracted"
    dec = decisions1[0]
    assert dec.decision_code == "DEC_001"
    assert dec.status == "accepted"
    assert dec.rationale_available is True
    assert "Transactional consistency" in dec.rationale_json
    assert "Daily write volume stays below 150k transactions during Year 1." in dec.assumptions_json

    alts = {
        a.name: a
        for a in db_session.execute(
            select(Alternative).where(Alternative.decision_id == dec.id)
        ).scalars()
    }
    assert alts["MongoDB"].is_rejected is True
    assert alts["MongoDB"].reason_available is True
    assert "Relational" in (alts["MongoDB"].rejection_reason or "")
    # CockroachDB had no reason documented -> MUST be marked unavailable, never fabricated!
    assert alts["CockroachDB"].is_rejected is True
    assert alts["CockroachDB"].reason_available is False
    assert alts["CockroachDB"].rejection_reason == "unavailable"

    # Follow-up change record referencing DEC_001
    doc2 = tmp_path / "2026-04-15_db_reconsideration.md"
    doc2.write_text(
        """---
title: Database Reconsideration
date: 2026-04-15
project: Payment Gateway
---

# Reconsideration

Decision ID: DEC_002
Title: Reconsider Single-Node PostgreSQL
Decision: Reconsider PostgreSQL single-node deployment and evaluate Citus sharding.
Status: reconsidered
Topic: database_selection
Rationale: Write amplification exceeded Q1 forecast
Reconsiders: DEC_001
Evidence: "Due to write amplification, the team formally reconsidered DEC_001."
""",
        encoding="utf-8",
    )
    d2, _ = ingest_file(db_session, doc2, copy_to_uploads=False)
    decisions2, _ = extract_decisions_for_document(db_session, d2.id)
    assert len(decisions2) == 1
    assert decisions2[0].status == "reconsidered"

    rels = db_session.execute(select(DecisionRelationship)).scalars().all()
    assert len(rels) == 1
    assert rels[0].relationship_type == "RECONSIDERED"
    assert rels[0].source_decision_id == decisions2[0].id
    assert rels[0].target_decision_id == dec.id
    assert rels[0].requires_verification is False


def test_validator_flags_unverified_quote_and_normalizes_missing_reason() -> None:
    payload = {
        "decisions": [
            {
                "title": "Cache Choice",
                "decision": "Use Redis for session caching",
                "rejected_alternatives": [{"name": "Memcached", "reason": ""}],
                "supporting_evidence": "Completely fabricated sentence not in source document.",
                "confidence": 0.95,
            }
        ]
    }
    validated, warnings = validate_extracted_decisions(
        payload, source_text="We decided to use Redis for session caching."
    )
    assert len(validated) == 1
    assert validated[0].confidence <= 0.55
    assert validated[0].rejected_alternatives[0].reason == "unavailable"
    assert any("could not be verified" in w for w in warnings)


def test_prose_extraction_from_unstructured_meeting_notes(db_session, tmp_path: Path) -> None:
    notes = tmp_path / "2026-02-20_standup.txt"
    notes.write_text(
        "Project: Analytics\nDate: 2026-02-20\n"
        "We decided to use ClickHouse instead of Elasticsearch because of faster analytical aggregations.",
        encoding="utf-8",
    )
    doc, _ = ingest_file(db_session, notes, copy_to_uploads=False)
    created, _ = extract_decisions_for_document(db_session, doc.id)
    assert len(created) == 1
    assert "ClickHouse" in created[0].statement
    assert "faster analytical aggregations" in " ".join(created[0].rationale_json)
