"""Seed the Decision Memory database and Qdrant vector store with sample documents."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.database import init_db, session_scope
from app.decisions.drift_detection import detect_decision_drift
from app.extraction.decision_extractor import extract_decisions_for_document
from app.ingestion.processor import SUPPORTED_EXTENSIONS, ingest_file
from app.models.db_models import Decision, DecisionRelationship, Document, DriftAlert, Project
from app.retrieval.embeddings import get_embedding_service
from app.retrieval.vector_store import get_vector_store
from sqlalchemy import func, select


def seed_all() -> None:
    settings = get_settings()
    settings.ensure_runtime_dirs()
    init_db()

    sample_dir = ROOT / "data" / "sample_documents"
    files = sorted(
        p for p in sample_dir.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    if not files:
        print(f"No sample documents found in {sample_dir}. Run generate_sample_data.py first.")
        return

    emb = get_embedding_service()
    vs = get_vector_store()
    print(f"Embedding backend: {emb.backend_name}")
    print(f"Qdrant mode: {vs.mode} (collection={vs.collection_name})")

    new_docs = 0
    dup_docs = 0
    new_decs = 0
    indexed_chunks = 0

    with session_scope() as db:
        for path in files:
            doc, is_dup = ingest_file(db, path, copy_to_uploads=False)
            if is_dup:
                dup_docs += 1
                continue
            new_docs += 1
            created, _warnings = extract_decisions_for_document(db, doc.id)
            new_decs += len(created)
            indexed_chunks += vs.index_document_chunks(db, doc.id)

        drifts = detect_decision_drift(db)

        total_projects = db.execute(select(func.count(Project.id))).scalar_one()
        total_docs = db.execute(select(func.count(Document.id))).scalar_one()
        total_decs = db.execute(select(func.count(Decision.id))).scalar_one()
        total_rels = db.execute(select(func.count(DecisionRelationship.id))).scalar_one()
        total_drifts = db.execute(select(func.count(DriftAlert.id))).scalar_one()

    print(
        f"Seed complete: +{new_docs} docs ({dup_docs} skipped duplicates), "
        f"+{new_decs} decisions, +{indexed_chunks} Qdrant chunks, +{len(drifts)} new drift alerts."
    )
    print(
        f"Totals in DB: {total_projects} projects | {total_docs} documents | "
        f"{total_decs} decisions | {total_rels} relationships | {total_drifts} drift alerts"
    )


if __name__ == "__main__":
    seed_all()
