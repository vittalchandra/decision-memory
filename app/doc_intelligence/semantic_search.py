"""Semantic, lexical, and hybrid search across uploaded documents.

Reuses the existing Qdrant VectorStore, Sentence Transformers EmbeddingService,
and BM25 chunk retrieval logic.
"""

from __future__ import annotations

from datetime import date
import time
from typing import Any

from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.doc_intelligence.summarizer import _split_sentences
from app.models.db_models import Document, DocumentChunk, Project
from app.models.schemas import (
    SearchMode,
    SemanticSearchHit,
    SemanticSearchResponse,
)
from app.retrieval.hybrid_search import content_tokens, tokenize
from app.retrieval.vector_store import VectorStore, get_vector_store


def _make_snippet(text: str, query: str, max_len: int = 360) -> str:
    """Return the most relevant excerpt centered around matched query terms."""
    q_toks = set(content_tokens(query))
    sents = _split_sentences(text)
    if sents and q_toks:
        best = max(
            sents,
            key=lambda s: len(set(tokenize(s)) & q_toks),
        )
        if len(best) <= max_len:
            return best
    compact = " ".join((text or "").split())
    return compact[:max_len] + ("..." if len(compact) > max_len else "")


def search_documents(
    db: Session,
    query: str,
    *,
    mode: SearchMode = "hybrid",
    project: str | None = None,
    doc_type: str | None = None,
    file_format: str | None = None,
    document_ids: list[int] | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    top_k: int = 10,
    min_score: float = 0.0,
    vector_store: VectorStore | None = None,
) -> SemanticSearchResponse:
    """Run semantic (Qdrant), lexical (BM25), or fused hybrid search across documents."""
    t0 = time.perf_counter()
    vs = vector_store or get_vector_store()
    doc_id_set = set(document_ids) if document_ids else None
    fmt_norm = file_format.lower().lstrip(".") if file_format else None

    # Fetch document metadata map for accurate filtering & file_format enrichment
    doc_stmt = select(Document, Project).outerjoin(Project, Document.project_id == Project.id)
    doc_meta: dict[int, tuple[Document, str | None]] = {}
    for d, p in db.execute(doc_stmt).all():
        doc_meta[d.id] = (d, p.name if p else None)

    def _passes_filters(doc_id: int | None) -> bool:
        if doc_id is None or doc_id not in doc_meta:
            return False
        d, p_name = doc_meta[doc_id]
        if doc_id_set is not None and d.id not in doc_id_set:
            return False
        if project and p_name != project:
            return False
        if doc_type and d.doc_type != doc_type:
            return False
        if fmt_norm and (d.file_format or "").lower() != fmt_norm:
            return False
        if date_from and (not d.doc_date or d.doc_date < date_from):
            return False
        if date_to and (not d.doc_date or d.doc_date > date_to):
            return False
        return True

    vec_hits: list[dict[str, Any]] = []
    if mode in {"hybrid", "semantic"}:
        # Over-fetch slightly so post-filtering by doc_type/file_format/document_ids keeps top_k full
        fetch_k = max(top_k * 4, 24)
        raw_vec = vs.search(
            query,
            top_k=fetch_k,
            project=project,
            date_from=date_from,
            date_to=date_to,
        )
        vec_hits = [r for r in raw_vec if _passes_filters(r.get("document_id"))]

    bm25_hits: list[dict[str, Any]] = []
    if mode in {"hybrid", "lexical"}:
        chunk_rows = db.execute(select(DocumentChunk)).scalars().all()
        filtered_rows = [ch for ch in chunk_rows if _passes_filters(ch.document_id)]
        if filtered_rows:
            corpus = [
                tokenize(
                    f"{doc_meta[ch.document_id][0].filename} {ch.section or ''} {ch.text}"
                )
                for ch in filtered_rows
            ]
            bm25 = BM25Okapi(corpus)
            q_toks = content_tokens(query) or tokenize(query)
            if q_toks:
                scores = bm25.get_scores(q_toks)
                q_set = set(q_toks)
                # Guard against BM25Okapi zero-IDF collapse when N <= 2 filtered chunks
                final_scores = []
                for idx, sc in enumerate(scores):
                    val = float(sc)
                    if val <= 0.0:
                        overlap = len(set(corpus[idx]) & q_set)
                        if overlap > 0:
                            val = overlap / max(len(q_set), 1)
                    final_scores.append(val)
                order = sorted(range(len(final_scores)), key=lambda i: final_scores[i], reverse=True)
                for i in order[: max(top_k * 3, 20)]:
                    if final_scores[i] <= 0:
                        continue
                    ch = filtered_rows[i]
                    d, p_name = doc_meta[ch.document_id]
                    bm25_hits.append(
                        {
                            "chunk_id": ch.id,
                            "document_id": d.id,
                            "filename": d.filename,
                            "title": d.title or d.filename,
                            "project": p_name,
                            "doc_type": d.doc_type,
                            "doc_date": d.doc_date.isoformat() if d.doc_date else None,
                            "page_number": ch.page_number,
                            "section": ch.section,
                            "text": ch.text,
                            "score": float(final_scores[i]),
                        }
                    )

    rrf_k = 60.0
    combined: dict[int, dict[str, Any]] = {}

    for rank, item in enumerate(vec_hits, start=1):
        cid = item.get("chunk_id")
        if cid is None:
            continue
        entry = combined.setdefault(
            cid, {**item, "vector_score": 0.0, "bm25_score": 0.0, "fused_score": 0.0}
        )
        entry["vector_score"] = float(item["score"])
        if mode == "semantic":
            entry["fused_score"] = float(item["score"])
        else:
            entry["fused_score"] += 1.0 / (rrf_k + rank)

    for rank, item in enumerate(bm25_hits, start=1):
        cid = item.get("chunk_id")
        if cid is None:
            continue
        entry = combined.setdefault(
            cid, {**item, "vector_score": 0.0, "bm25_score": 0.0, "fused_score": 0.0}
        )
        entry["bm25_score"] = float(item["score"])
        if mode == "lexical":
            entry["fused_score"] = float(item["score"])
        else:
            entry["fused_score"] += 1.0 / (rrf_k + rank)

    ranked = sorted(combined.values(), key=lambda x: x["fused_score"], reverse=True)
    hits: list[SemanticSearchHit] = []
    for item in ranked:
        if mode == "semantic" and item["vector_score"] < min_score:
            continue
        if mode == "hybrid" and item["vector_score"] < min_score and item["bm25_score"] <= 0:
            continue
        d, p_name = doc_meta[item["document_id"]]
        hits.append(
            SemanticSearchHit(
                chunk_id=item.get("chunk_id"),
                document_id=d.id,
                filename=d.filename,
                title=d.title or d.filename,
                project=p_name,
                doc_type=d.doc_type,
                file_format=d.file_format,
                doc_date=d.doc_date.isoformat() if d.doc_date else None,
                page_number=item.get("page_number"),
                section=item.get("section"),
                snippet=_make_snippet(item.get("text", ""), query),
                full_text=item.get("text", ""),
                vector_score=round(float(item["vector_score"]), 4),
                bm25_score=round(float(item["bm25_score"]), 4),
                fused_score=round(float(item["fused_score"]), 4),
            )
        )
        if len(hits) >= top_k:
            break

    elapsed = (time.perf_counter() - t0) * 1000.0
    return SemanticSearchResponse(
        query=query,
        mode=mode,
        total_hits=len(hits),
        embedding_backend=vs.embeddings.backend_name,
        hits=hits,
        latency_ms=round(elapsed, 2),
    )
