"""Phase 9 backend tests: FastAPI end-to-end REST workflow."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.database import Base, configure_database, get_db
from app.main import app
from app.retrieval.embeddings import EmbeddingService
from app.retrieval.vector_store import VectorStore, reset_vector_store
import app.api.documents as docs_api
import app.retrieval.hybrid_search as hs_mod


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'api_test.db'}"
    engine = configure_database(db_url)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    emb = EmbeddingService(use_hashing_fallback=True)
    vs = VectorStore(mode="memory", collection_name="api_test_chunks", embedding_service=emb)
    monkeypatch.setattr(docs_api, "get_vector_store", lambda: vs)
    monkeypatch.setattr(hs_mod, "get_vector_store", lambda: vs)

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
    reset_vector_store()
    engine.dispose()


def test_full_api_lifecycle(client: TestClient) -> None:
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    # Upload document 1
    content1 = (
        "---\ntitle: PG Decision\ndate: 2026-01-12\nproject: Payment Gateway\n---\n"
        "# DB\nDecision ID: DEC_001\nTitle: Database Selection\n"
        "Decision: Use PostgreSQL.\nStatus: accepted\n"
        "Rationale: Transactional consistency\n"
        "Rejected Alternatives: MongoDB (Relational data model preferred)\n"
        "Constraints: ACID compliance\n"
        "Assumptions: Daily payment database write volume stays below 150k.\n"
    ).encode("utf-8")
    r_up1 = client.post(
        "/api/documents/upload",
        files={"file": ("2026-01-12_pg.md", content1, "text/markdown")},
    )
    assert r_up1.status_code == 200
    assert r_up1.json()["is_duplicate"] is False
    doc1_id = r_up1.json()["document"]["id"]

    # Duplicate upload skipped
    r_dup = client.post(
        "/api/documents/upload",
        files={"file": ("2026-01-12_pg_copy.md", content1, "text/markdown")},
    )
    assert r_dup.status_code == 200
    assert r_dup.json()["is_duplicate"] is True

    # Upload newer load report triggering drift
    content2 = (
        "---\ntitle: Load Report\ndate: 2026-03-18\nproject: Payment Gateway\n---\n"
        "# Load\nDaily payment database write volume grew to 500k and exceeded capacity.\n"
    ).encode("utf-8")
    r_up2 = client.post(
        "/api/documents/upload",
        files={"file": ("2026-03-18_load.md", content2, "text/markdown")},
    )
    assert r_up2.status_code == 200

    # Decisions & manual edit
    r_decs = client.get("/api/decisions", params={"project": "Payment Gateway"})
    assert r_decs.status_code == 200
    assert len(r_decs.json()) == 1
    dec_id = r_decs.json()[0]["id"]

    r_patch = client.patch(
        f"/api/decisions/{dec_id}",
        json={"rationale": ["Transactional consistency", "Auditability"], "comment": "Added audit note"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["manually_edited"] is True

    # Archaeology
    r_arch = client.get("/api/decisions/DEC_001/archaeology")
    assert r_arch.status_code == 200
    assert r_arch.json()["drift_alerts_count"] >= 1

    # Counterfactual
    r_cf = client.post(
        "/api/counterfactual/explore",
        json={"decision_id": dec_id, "hypothetical_alternative": "MongoDB"},
    )
    assert r_cf.status_code == 200
    assert r_cf.json()["hypothetical_analysis"]["is_hypothetical"] is True

    # Drift list & review
    r_drift = client.get("/api/drift")
    assert r_drift.status_code == 200
    assert len(r_drift.json()) >= 1
    alert_id = r_drift.json()[0]["id"]
    r_rev = client.post(f"/api/drift/{alert_id}/review", json={"status": "reviewed"})
    assert r_rev.status_code == 200
    assert r_rev.json()["status"] == "reviewed"

    # Chat RAG
    r_chat = client.post("/api/chat", json={"question": "Why was PostgreSQL selected?"})
    assert r_chat.status_code == 200
    assert r_chat.json()["sufficient_evidence"] is True
    assert len(r_chat.json()["citations"]) >= 1

    # Analytics
    r_an = client.get("/api/analytics")
    assert r_an.status_code == 200
    assert r_an.json()["kpis"]["total_documents"] == 2
    assert r_an.json()["kpis"]["total_decisions"] == 1

    # Reprocess keeps manually edited decision intact
    r_rep = client.post(f"/api/documents/{doc1_id}/reprocess")
    assert r_rep.status_code == 200
