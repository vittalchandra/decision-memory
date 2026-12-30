"""Hybrid retrieval combining Qdrant semantic search, BM25 lexical search,
structured PostgreSQL/SQLite decision queries, project/date filtering, and
decision relationship graph expansion.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import re
from typing import Any

from rank_bm25 import BM25Okapi
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.models.db_models import (
    Alternative,
    Decision,
    DecisionRelationship,
    Document,
    DocumentChunk,
    Evidence,
    Project,
)
from app.retrieval.vector_store import VectorStore, get_vector_store

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "did", "do", "does", "for",
    "from", "had", "has", "have", "how", "in", "is", "it", "later", "of", "on",
    "or", "our", "that", "the", "this", "to", "was", "we", "were", "what",
    "when", "where", "which", "who", "why", "with", "any", "about", "there",
    "after", "before", "original", "originally", "decision", "decisions",
}


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9_]+", (text or "").lower()) if len(t) > 1]


def content_tokens(text: str) -> list[str]:
    return [t for t in tokenize(text) if t not in STOPWORDS]


@dataclass
class HybridRetrievalResult:
    chunks: list[dict[str, Any]] = field(default_factory=list)
    decisions: list[Decision] = field(default_factory=list)
    relationships: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    breakdown: dict[str, int] = field(default_factory=dict)


class HybridRetriever:
    """Fuses vector similarity, BM25 lexical matching, SQL structured search, and graph edges."""

    def __init__(self, vector_store: VectorStore | None = None) -> None:
        self.vector_store = vector_store or get_vector_store()

    def _bm25_chunk_search(
        self,
        db: Session,
        query: str,
        *,
        top_k: int,
        project: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[dict[str, Any]]:
        stmt = (
            select(DocumentChunk, Document, Project)
            .join(Document, DocumentChunk.document_id == Document.id)
            .outerjoin(Project, Document.project_id == Project.id)
        )
        if project:
            stmt = stmt.where(Project.name == project)
        if date_from:
            stmt = stmt.where(Document.doc_date >= date_from)
        if date_to:
            stmt = stmt.where(Document.doc_date <= date_to)

        rows = db.execute(stmt).all()
        if not rows:
            return []

        corpus = [tokenize(f"{r[1].filename} {r[0].section or ''} {r[0].text}") for r in rows]
        bm25 = BM25Okapi(corpus)
        q_tokens = content_tokens(query) or tokenize(query)
        if not q_tokens:
            return []
        scores = bm25.get_scores(q_tokens)

        ranked_idx = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        results: list[dict[str, Any]] = []
        for i in ranked_idx[:top_k]:
            if scores[i] <= 0:
                continue
            chunk, doc, proj = rows[i]
            results.append(
                {
                    "chunk_id": chunk.id,
                    "document_id": doc.id,
                    "filename": doc.filename,
                    "title": doc.title or doc.filename,
                    "project": proj.name if proj else None,
                    "doc_type": doc.doc_type,
                    "doc_date": doc.doc_date.isoformat() if doc.doc_date else None,
                    "page_number": chunk.page_number,
                    "section": chunk.section,
                    "text": chunk.text,
                    "score": float(scores[i]),
                }
            )
        return results

    def _structured_decision_search(
        self,
        db: Session,
        query: str,
        *,
        limit: int = 8,
        project: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[Decision]:
        stmt = (
            select(Decision)
            .options(
                selectinload(Decision.project),
                selectinload(Decision.source_document),
                selectinload(Decision.alternatives),
                selectinload(Decision.evidence_items),
            )
            .outerjoin(Project, Decision.project_id == Project.id)
        )
        if project:
            stmt = stmt.where(Project.name == project)
        if date_from:
            stmt = stmt.where(Decision.decision_date >= date_from)
        if date_to:
            stmt = stmt.where(Decision.decision_date <= date_to)

        all_decisions = db.execute(stmt).scalars().unique().all()
        if not all_decisions:
            return []

        q_lower = query.lower()
        q_codes = {c.replace("-", "_") for c in re.findall(r"\bDEC[_-]\d+\b", query.upper())}
        q_toks = set(content_tokens(query))
        if not q_toks and not q_codes:
            return []

        scored: list[tuple[float, Decision]] = []
        for dec in all_decisions:
            score = 0.0
            if dec.decision_code in q_codes:
                score += 10.0

            alt_text = " ".join(
                f"{a.name} {a.rejection_reason or ''}" for a in dec.alternatives
            )
            blob = " ".join(
                [
                    dec.decision_code,
                    dec.title,
                    dec.statement,
                    dec.topic_key or "",
                    " ".join(dec.rationale_json or []),
                    " ".join(dec.constraints_json or []),
                    " ".join(dec.assumptions_json or []),
                    alt_text,
                    dec.project.name if dec.project else "",
                ]
            ).lower()

            blob_toks = set(tokenize(blob))
            overlap = q_toks & blob_toks
            score += float(len(overlap)) * 1.5
            # Substring bonus for exact technology/entity names
            for tok in q_toks:
                if len(tok) >= 4 and tok in blob:
                    score += 0.5
            # Bonus if query asks about rejected/alternative/reconsider/history
            if "reject" in q_lower and any(a.is_rejected for a in dec.alternatives):
                score += 0.6 if overlap else 0.0
            if any(w in q_lower for w in ("reconsider", "revis", "supersed", "chang", "evolv")):
                if dec.status in {"reconsidered", "superseded"}:
                    score += 1.0 if overlap else 0.0

            if score >= 1.5:
                scored.append((score, dec))

        scored.sort(key=lambda pair: (pair[0], dec_sort_date(pair[1])), reverse=True)
        return [dec for _, dec in scored[:limit]]

    def _expand_relationships(
        self, db: Session, seed_decisions: list[Decision]
    ) -> tuple[list[Decision], list[dict[str, Any]]]:
        if not seed_decisions:
            return [], []

        seed_ids = {d.id for d in seed_decisions}
        edges = db.execute(
            select(DecisionRelationship).where(
                or_(
                    DecisionRelationship.source_decision_id.in_(seed_ids),
                    DecisionRelationship.target_decision_id.in_(seed_ids),
                )
            )
        ).scalars().all()

        if not edges:
            return [], []

        neighbor_ids = set()
        for e in edges:
            if e.source_decision_id not in seed_ids:
                neighbor_ids.add(e.source_decision_id)
            if e.target_decision_id not in seed_ids:
                neighbor_ids.add(e.target_decision_id)

        neighbors: list[Decision] = []
        id_to_dec: dict[int, Decision] = {d.id: d for d in seed_decisions}
        if neighbor_ids:
            neighbors = (
                db.execute(
                    select(Decision)
                    .options(
                        selectinload(Decision.project),
                        selectinload(Decision.source_document),
                        selectinload(Decision.alternatives),
                        selectinload(Decision.evidence_items),
                    )
                    .where(Decision.id.in_(neighbor_ids))
                )
                .scalars()
                .unique()
                .all()
            )
            for n in neighbors:
                id_to_dec[n.id] = n

        rel_dicts: list[dict[str, Any]] = []
        for e in edges:
            src = id_to_dec.get(e.source_decision_id)
            tgt = id_to_dec.get(e.target_decision_id)
            src_doc = db.get(Document, e.source_document_id) if e.source_document_id else None
            rel_dicts.append(
                {
                    "id": e.id,
                    "source_code": src.decision_code if src else str(e.source_decision_id),
                    "source_title": src.title if src else "",
                    "target_code": tgt.decision_code if tgt else str(e.target_decision_id),
                    "target_title": tgt.title if tgt else "",
                    "relationship_type": e.relationship_type,
                    "evidence_text": e.evidence_text,
                    "source_document": src_doc.filename if src_doc else None,
                    "confidence": e.confidence,
                    "requires_verification": e.requires_verification,
                    "verified_by_user": e.verified_by_user,
                }
            )

        return neighbors, rel_dicts

    def retrieve(
        self,
        db: Session,
        query: str,
        *,
        top_k: int | None = None,
        project: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> HybridRetrievalResult:
        settings = get_settings()
        final_k = top_k or settings.top_k_final
        vec_k = max(settings.top_k_vector, final_k)

        # 1. Semantic similarity search (Qdrant)
        vector_hits = self.vector_store.search(
            query, top_k=vec_k, project=project, date_from=date_from, date_to=date_to
        )
        # 2. Lexical BM25 search
        bm25_hits = self._bm25_chunk_search(
            db, query, top_k=vec_k, project=project, date_from=date_from, date_to=date_to
        )

        # Reciprocal Rank Fusion (RRF) over vector + BM25 chunks
        rrf_k = 60.0
        fused: dict[int, dict[str, Any]] = {}
        for rank, item in enumerate(vector_hits, start=1):
            cid = item.get("chunk_id")
            if cid is None:
                continue
            entry = fused.setdefault(cid, {**item, "rrf_score": 0.0, "vector_score": 0.0, "bm25_score": 0.0})
            entry["vector_score"] = item["score"]
            entry["rrf_score"] += 1.0 / (rrf_k + rank)

        for rank, item in enumerate(bm25_hits, start=1):
            cid = item.get("chunk_id")
            if cid is None:
                continue
            entry = fused.setdefault(cid, {**item, "rrf_score": 0.0, "vector_score": 0.0, "bm25_score": 0.0})
            entry["bm25_score"] = item["score"]
            entry["rrf_score"] += 1.0 / (rrf_k + rank)

        ranked_chunks = sorted(fused.values(), key=lambda x: x["rrf_score"], reverse=True)[:final_k]

        # 3. Structured SQL decision search
        structured_decisions = self._structured_decision_search(
            db, query, limit=max(final_k, 6), project=project, date_from=date_from, date_to=date_to
        )

        # Fuse structured SQL decision matches with decisions from top RRF chunks
        # so high-confidence dense/BM25 hits always rank at the top.
        top_doc_rank: dict[int, int] = {}
        for rank, c in enumerate(ranked_chunks[:final_k], start=1):
            did = c.get("document_id")
            if did is not None and did not in top_doc_rank:
                top_doc_rank[did] = rank

        dec_by_id: dict[int, Decision] = {d.id: d for d in structured_decisions}
        sql_rank_by_id: dict[int, int] = {d.id: r for r, d in enumerate(structured_decisions, start=1)}
        if top_doc_rank:
            linked_q = (
                select(Decision)
                .options(
                    selectinload(Decision.project),
                    selectinload(Decision.source_document),
                    selectinload(Decision.alternatives),
                    selectinload(Decision.evidence_items),
                )
                .where(Decision.source_document_id.in_(set(top_doc_rank.keys())))
            )
            for dec in db.execute(linked_q).scalars().unique().all():
                dec_by_id[dec.id] = dec

        dec_rrf: list[tuple[float, Decision]] = []
        for did, dec in dec_by_id.items():
            score = 0.0
            if did in sql_rank_by_id:
                score += 1.0 / (rrf_k + sql_rank_by_id[did])
            if dec.source_document_id in top_doc_rank:
                score += 1.15 / (rrf_k + top_doc_rank[dec.source_document_id])
            dec_rrf.append((score, dec))
        dec_rrf.sort(key=lambda pair: pair[0], reverse=True)
        structured_decisions = [dec for _, dec in dec_rrf[: max(final_k, 6)]]
        existing_dec_ids = {d.id for d in structured_decisions}

        # 4. Relationship graph expansion
        neighbor_decisions, rel_dicts = self._expand_relationships(db, structured_decisions)
        all_decisions = list(structured_decisions)
        for nd in neighbor_decisions:
            if nd.id not in existing_dec_ids:
                all_decisions.append(nd)
                existing_dec_ids.add(nd.id)

        # 5. Source evidence retrieval
        evidence_dicts: list[dict[str, Any]] = []
        if existing_dec_ids:
            ev_rows = (
                db.execute(
                    select(Evidence, Document, Decision)
                    .join(Document, Evidence.document_id == Document.id)
                    .outerjoin(Decision, Evidence.decision_id == Decision.id)
                    .where(Evidence.decision_id.in_(existing_dec_ids))
                )
                .all()
            )
            for ev, doc, dec in ev_rows:
                evidence_dicts.append(
                    {
                        "evidence_id": ev.id,
                        "document_id": doc.id,
                        "filename": doc.filename,
                        "page_number": ev.page_number,
                        "section": ev.section,
                        "quote": ev.quote,
                        "decision_code": dec.decision_code if dec else None,
                        "is_explicit": ev.is_explicit,
                        "confidence": ev.confidence,
                    }
                )

        return HybridRetrievalResult(
            chunks=ranked_chunks,
            decisions=all_decisions,
            relationships=rel_dicts,
            evidence=evidence_dicts,
            breakdown={
                "vector_hits": len(vector_hits),
                "bm25_hits": len(bm25_hits),
                "fused_chunks": len(ranked_chunks),
                "structured_decisions": len(structured_decisions),
                "expanded_decisions": len(neighbor_decisions),
                "relationships": len(rel_dicts),
                "evidence_items": len(evidence_dicts),
            },
        )


def dec_sort_date(dec: Decision) -> str:
    return dec.decision_date.isoformat() if dec.decision_date else "0000-00-00"
