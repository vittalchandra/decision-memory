"""Phase 4 tests: embeddings, Qdrant vector store, and hybrid retrieval."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.extraction.decision_extractor import extract_decisions_for_document
from app.ingestion.processor import ingest_file
from app.retrieval.embeddings import EmbeddingService
from app.retrieval.hybrid_search import HybridRetriever
from app.retrieval.vector_store import VectorStore


@pytest.fixture()
def retrieval_env(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'ret.db'}", future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = SessionLocal()

    emb = EmbeddingService(use_hashing_fallback=True)
    vs = VectorStore(mode="memory", collection_name="test_chunks", embedding_service=emb)
    retriever = HybridRetriever(vector_store=vs)

    d1_path = tmp_path / "2026-01-12_pg_select.md"
    d1_path.write_text(
        """---
title: Payment DB Selection
date: 2026-01-12
project: Payment Gateway
---

# Database Selection
Decision ID: DEC_001
Title: Database Selection
Decision: Use PostgreSQL for the transactional ledger.
Status: accepted
Rationale: Transactional consistency; Relational data requirements
Rejected Alternatives: MongoDB (Relational data model was preferred)
Evidence: "Use PostgreSQL for the transactional ledger."
""",
        encoding="utf-8",
    )
    d2_path = tmp_path / "2026-04-10_pg_reconsider.md"
    d2_path.write_text(
        """---
title: Payment DB Reconsideration
date: 2026-04-10
project: Payment Gateway
---

# Reconsideration
Decision ID: DEC_002
Title: Reconsider Single-Node PostgreSQL
Decision: Reconsider PostgreSQL single-node setup due to write scaling concerns.
Status: reconsidered
Reconsiders: DEC_001
Rationale: Write scaling bottleneck at peak hours
Evidence: "Reconsider PostgreSQL single-node setup due to write scaling concerns."
""",
        encoding="utf-8",
    )
    d3_path = tmp_path / "2026-02-01_search_choice.md"
    d3_path.write_text(
        """---
title: Search Engine Choice
date: 2026-02-01
project: Analytics Platform
---

# Search Backend
Decision ID: DEC_003
Title: Search Engine Selection
Decision: Use OpenSearch for log analytics indexing.
Status: accepted
Rationale: Lower licensing cost
Rejected Alternatives: Splunk (Licensing cost too high)
""",
        encoding="utf-8",
    )

    for p in (d1_path, d2_path, d3_path):
        doc, _ = ingest_file(session, p, copy_to_uploads=False)
        extract_decisions_for_document(session, doc.id)
        vs.index_document_chunks(session, doc.id)

    try:
        yield session, vs, retriever
    finally:
        session.close()
        engine.dispose()


def test_vector_store_filters_by_project_and_date(retrieval_env) -> None:
    _session, vs, _retriever = retrieval_env
    assert vs.count() >= 3

    pg_only = vs.search("database", project="Payment Gateway", top_k=5)
    assert pg_only
    assert all(r["project"] == "Payment Gateway" for r in pg_only)

    march_onwards = vs.search("database", date_from=date(2026, 3, 1), top_k=5)
    assert march_onwards
    assert all(r["doc_date"] >= "2026-03-01" for r in march_onwards)


def test_hybrid_retrieval_fuses_chunks_decisions_and_relationships(retrieval_env) -> None:
    session, _vs, retriever = retrieval_env
    res = retriever.retrieve(session, "Why was PostgreSQL selected and MongoDB rejected?")
    assert res.breakdown["vector_hits"] >= 1
    assert res.breakdown["bm25_hits"] >= 1
    codes = {d.decision_code for d in res.decisions}
    assert "DEC_001" in codes
    # Relationship graph expansion MUST bring in DEC_002!
    assert "DEC_002" in codes
    assert any(r["relationship_type"] == "RECONSIDERED" for r in res.relationships)
    assert res.evidence
