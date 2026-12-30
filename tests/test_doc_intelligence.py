"""Tests for Document Intelligence expansion modules (no DB schema changes)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

import app.api.documents as docs_api
import app.doc_intelligence.comparison as comp_mod
import app.doc_intelligence.semantic_search as ss_mod
import app.retrieval.hybrid_search as hs_mod
from app.database import Base, configure_database, get_db
from app.doc_intelligence.comparison import compare_documents, scan_document_conflicts
from app.doc_intelligence.conversational_qa import ConversationalDocQA, resolve_follow_up_query
from app.doc_intelligence.semantic_search import search_documents
from app.doc_intelligence.summarizer import summarize_document
from app.extraction.decision_extractor import extract_decisions_for_document
from app.ingestion.processor import ingest_file
from app.main import app
from app.models.schemas import ChatTurn
from app.retrieval.embeddings import EmbeddingService
from app.retrieval.hybrid_search import HybridRetriever
from app.retrieval.vector_store import VectorStore, reset_vector_store


@pytest.fixture()
def doc_intel_env(tmp_path: Path, monkeypatch):
    engine = configure_database(f"sqlite:///{tmp_path / 'docintel.db'}")
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = SessionLocal()

    emb = EmbeddingService(use_hashing_fallback=True)
    vs = VectorStore(mode="memory", collection_name="test_docintel", embedding_service=emb)
    monkeypatch.setattr(docs_api, "get_vector_store", lambda: vs)
    monkeypatch.setattr(hs_mod, "get_vector_store", lambda: vs)
    monkeypatch.setattr(ss_mod, "get_vector_store", lambda: vs)
    monkeypatch.setattr(comp_mod, "get_embedding_service", lambda: emb)

    d1_path = tmp_path / "2026-01-12_pg_arch.md"
    d1_path.write_text(
        """---
title: Payment Gateway Database Architecture
date: 2026-01-12
project: Payment Gateway
---

# Architecture Overview
The Payment Gateway stores financial ledger records requiring ACID guarantees.
Daily payment database write volume stays below 150k transactions during Year 1.

# Decision Summary
Decision ID: DEC_001
Title: Database Selection
Decision: Use PostgreSQL for the Payment Gateway transactional ledger.
Status: accepted
Rationale: Transactional consistency; Relational data structure
Rejected Alternatives: MongoDB (Relational data model was preferred)
Assumptions: Daily payment database write volume stays below 150k transactions during Year 1.
""",
        encoding="utf-8",
    )
    d2_path = tmp_path / "2026-03-28_pg_load_report.md"
    d2_path.write_text(
        """---
title: Q1 Payment Load Report
date: 2026-03-28
project: Payment Gateway
type: review_report
---

# Write Load Observations
Daily payment database write volume exceeded forecast and grew to 480k transactions per day.
Significant write amplification bottleneck observed on the single-node PostgreSQL ledger.
""",
        encoding="utf-8",
    )
    d3_path = tmp_path / "2026-04-10_pg_reconsider.md"
    d3_path.write_text(
        """---
title: Database Reconsideration Review
date: 2026-04-10
project: Payment Gateway
---

# Review Findings
Decision ID: DEC_002
Title: Reconsider Single-Node PostgreSQL
Decision: Reconsider PostgreSQL single-node deployment due to write amplification.
Status: reconsidered
Reconsiders: DEC_001
Rationale: Write amplification exceeded Q1 forecast
""",
        encoding="utf-8",
    )

    docs = []
    for p in (d1_path, d2_path, d3_path):
        doc, _ = ingest_file(session, p, copy_to_uploads=False)
        extract_decisions_for_document(session, doc.id)
        vs.index_document_chunks(session, doc.id)
        docs.append(doc)

    def _override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)
    try:
        yield session, vs, emb, docs, client
    finally:
        app.dependency_overrides.clear()
        session.close()
        reset_vector_store()
        engine.dispose()


def test_document_summarization_short_detailed_and_sections(doc_intel_env) -> None:
    session, _vs, _emb, docs, _client = doc_intel_env
    res = summarize_document(session, docs[0].id, mode="all")
    assert res.short_summary and "PostgreSQL" in res.short_summary
    assert res.detailed_summary and "DEC_001" in res.detailed_summary
    assert len(res.section_summaries) >= 2
    assert res.key_terms
    assert res.generation_mode == "extractive_rule_based"


def test_semantic_search_modes_and_filters(doc_intel_env) -> None:
    session, vs, _emb, docs, _client = doc_intel_env
    r_hyb = search_documents(session, "PostgreSQL transactional ledger", mode="hybrid", vector_store=vs)
    assert r_hyb.total_hits >= 1
    assert r_hyb.hits[0].document_id == docs[0].id

    r_sem = search_documents(
        session, "write amplification bottleneck", mode="semantic", doc_type="review_report", vector_store=vs
    )
    assert r_sem.total_hits >= 1
    assert all(h.doc_type == "review_report" for h in r_sem.hits)

    r_lex = search_documents(
        session, "MongoDB", mode="lexical", document_ids=[docs[0].id], vector_store=vs
    )
    assert r_lex.total_hits >= 1
    assert all(h.document_id == docs[0].id for h in r_lex.hits)


def test_multi_document_comparison_and_conflict_detection(doc_intel_env) -> None:
    session, _vs, emb, docs, _client = doc_intel_env
    cmp_res = compare_documents(
        session, [docs[0].id, docs[1].id, docs[2].id], focus_query="PostgreSQL capacity", embedding_service=emb
    )
    assert len(cmp_res.documents) == 3
    assert cmp_res.consolidated_summary
    assert len(cmp_res.similarity_matrix) == 3
    assert len(cmp_res.conflicts) >= 1
    types = {c.conflict_type for c in cmp_res.conflicts}
    assert "numeric_threshold" in types or "temporal_shift" in types

    scan_res = scan_document_conflicts(session, project="Payment Gateway", min_confidence=0.5)
    assert scan_res.documents_scanned == 3
    assert scan_res.total_conflicts >= 1


def test_conversational_follow_up_resolution_and_scoping(doc_intel_env) -> None:
    session, vs, _emb, docs, _client = doc_intel_env
    history = [
        ChatTurn(role="user", content="Why was PostgreSQL selected for DEC_001?"),
        ChatTurn(role="assistant", content="DEC_001 selected PostgreSQL for transactional consistency."),
    ]
    resolved, is_fu = resolve_follow_up_query("What alternatives were rejected for it?", history)
    assert is_fu is True
    assert "DEC_001" in resolved

    qa = ConversationalDocQA(retriever=HybridRetriever(vector_store=vs))
    ans = qa.ask(session, "What alternatives were rejected for it?", history=history)
    assert ans.is_follow_up is True
    assert ans.sufficient_evidence is True
    assert "MongoDB" in ans.answer
    assert len(ans.citations) >= 1

    # Scoped to review report only (which doesn't discuss MongoDB rejection)
    scoped = qa.ask(
        session,
        "Why was MongoDB rejected?",
        document_ids=[docs[1].id],
    )
    assert scoped.sufficient_evidence is False


def test_doc_intelligence_fastapi_endpoints(doc_intel_env) -> None:
    _session, _vs, _emb, docs, client = doc_intel_env

    r_sum = client.get(f"/api/intelligence/summarize/{docs[0].id}", params={"mode": "all"})
    assert r_sum.status_code == 200
    assert r_sum.json()["short_summary"]

    r_search = client.post("/api/intelligence/search", json={"query": "write amplification", "mode": "hybrid"})
    assert r_search.status_code == 200
    assert r_search.json()["total_hits"] >= 1

    r_cmp = client.post("/api/intelligence/compare", json={"document_ids": [docs[0].id, docs[1].id]})
    assert r_cmp.status_code == 200
    assert len(r_cmp.json()["conflicts"]) >= 1

    r_conf = client.post("/api/intelligence/conflicts", json={"project": "Payment Gateway"})
    assert r_conf.status_code == 200
    assert r_conf.json()["total_conflicts"] >= 1

    r_qa = client.post(
        "/api/intelligence/qa",
        json={
            "question": "Why was it reconsidered?",
            "history": [{"role": "user", "content": "Tell me about PostgreSQL DEC_001"}],
        },
    )
    assert r_qa.status_code == 200
    assert r_qa.json()["is_follow_up"] is True
    assert r_qa.json()["sufficient_evidence"] is True
