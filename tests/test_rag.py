"""Phase 5 tests: RAG question-answering, citations, and insufficient-evidence honesty."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.extraction.decision_extractor import extract_decisions_for_document
from app.ingestion.processor import ingest_file
from app.retrieval.embeddings import EmbeddingService
from app.retrieval.hybrid_search import HybridRetriever
from app.retrieval.rag_pipeline import INSUFFICIENT_MESSAGE, RAGPipeline
from app.retrieval.vector_store import VectorStore


@pytest.fixture()
def rag_env(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'rag.db'}", future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = SessionLocal()

    emb = EmbeddingService(use_hashing_fallback=True)
    vs = VectorStore(mode="memory", collection_name="test_rag", embedding_service=emb)
    pipeline = RAGPipeline(retriever=HybridRetriever(vector_store=vs))

    d1 = tmp_path / "2026-01-12_pg.md"
    d1.write_text(
        """---
title: Meeting 12 January
date: 2026-01-12
project: Payment Gateway
---

# Database Selection
Decision ID: DEC_001
Title: Database Selection
Decision: Use PostgreSQL for the Payment Gateway.
Status: accepted
Rationale: Transactional consistency; Relational data structure
Rejected Alternatives: MongoDB (Relational data model was preferred)
Evidence: "PostgreSQL was selected instead of MongoDB because of relational data requirements."
""",
        encoding="utf-8",
    )
    d2 = tmp_path / "2026-04-08_reconsider.md"
    d2.write_text(
        """---
title: April Review
date: 2026-04-08
project: Payment Gateway
---

# Database Reconsideration
Decision ID: DEC_002
Title: Reconsider PostgreSQL Capacity
Decision: Reconsider PostgreSQL single-instance sizing after peak load spikes.
Status: reconsidered
Reconsiders: DEC_001
Rationale: P99 write latency rose above SLA during flash sales
Evidence: "The team decided to reconsider DEC_001 due to P99 write latency spikes."
""",
        encoding="utf-8",
    )
    for p in (d1, d2):
        doc, _ = ingest_file(session, p, copy_to_uploads=False)
        extract_decisions_for_document(session, doc.id)
        vs.index_document_chunks(session, doc.id)

    try:
        yield session, pipeline
    finally:
        session.close()
        engine.dispose()


def test_rag_answers_with_citations_and_relationship_nuance(rag_env) -> None:
    session, pipeline = rag_env
    res = pipeline.answer(session, "Why was PostgreSQL selected and why was MongoDB rejected?")
    assert res.sufficient_evidence is True
    assert "PostgreSQL" in res.answer
    assert "MongoDB" in res.answer
    assert "Transactional consistency" in res.answer
    assert "RECONSIDERED" in res.answer
    assert "not yet reversed" in res.answer
    assert len(res.citations) >= 1
    assert res.latency_ms >= 0.0


def test_rag_refuses_unsupported_question(rag_env) -> None:
    session, pipeline = rag_env
    res = pipeline.answer(session, "What Kubernetes GPU autoscaler did we pick for satellite telemetry?")
    assert res.sufficient_evidence is False
    assert res.answer == INSUFFICIENT_MESSAGE
    assert res.citations == []
