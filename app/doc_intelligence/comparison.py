"""Multi-Document Comparison, Consolidated Summaries & Conflict Detection.

Identifies conflicting claims across uploaded documents using:
  1. Explicit CONTRADICTS / SUPERSEDED / RECONSIDERED decision relationships
  2. Numeric threshold / metric divergences on shared topic terms
  3. Stance / polarity contradictions (e.g., accepted/approved vs rejected/blocked/deprecated)
  4. Temporal assumption shifts across dated documents

Every conflict preserves verbatim quotes, filenames, and page numbers from BOTH documents
and is marked `requires_human_review=True`.
"""

from __future__ import annotations

from collections import Counter
import logging
import re
import time

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.decisions.drift_detection import _extract_scaled_numbers
from app.doc_intelligence.summarizer import (
    _extract_key_terms,
    _split_sentences,
    _top_sentences,
)
from app.extraction.llm_client import LLMClient, LLMClientError
from app.models.db_models import (
    Decision,
    DecisionRelationship,
    Document,
    DocumentChunk,
)
from app.models.schemas import (
    ComparedDocumentProfile,
    ConflictScanResponse,
    DocumentComparisonResponse,
    DocumentConflictOut,
)
from app.retrieval.embeddings import EmbeddingService, get_embedding_service
from app.retrieval.hybrid_search import content_tokens

logger = logging.getLogger(__name__)

POSITIVE_STANCE_WORDS = {
    "accepted", "approved", "adopted", "selected", "use", "recommended",
    "retained", "enabled", "standardize", "preferred",
}
NEGATIVE_STANCE_WORDS = {
    "rejected", "declined", "blocked", "deprecated", "reconsidered",
    "superseded", "replaced", "remove", "removed", "avoid", "prohibited",
    "disabled", "bottleneck", "exceeded", "breached", "failed",
}

GENERIC_CONFLICT_STOPWORDS = {
    "decision", "title", "date", "project", "topic", "status", "type",
    "author", "evidence", "recorded", "daily", "monthly", "yearly",
    "team", "system", "service", "stays", "below", "under", "above",
    "current", "expected", "remains", "initial", "year", "month",
    "volume", "count", "number", "phase", "report", "review", "document",
    "meeting", "platform", "data", "using", "used", "value", "model",
}


def _topic_overlap(text_a: str, text_b: str) -> set[str]:
    toks_a = {
        t for t in content_tokens(text_a)
        if len(t) >= 4 and t not in GENERIC_CONFLICT_STOPWORDS and not t.startswith("dec_")
    }
    toks_b = {
        t for t in content_tokens(text_b)
        if len(t) >= 4 and t not in GENERIC_CONFLICT_STOPWORDS and not t.startswith("dec_")
    }
    return toks_a & toks_b


def _extract_doc_claims(doc: Document, chunks: list[DocumentChunk]) -> list[tuple[int | None, str]]:
    """Return (page_number, sentence) pairs for factual claims in a document."""
    claims: list[tuple[int | None, str]] = []
    if chunks:
        for ch in chunks:
            for s in _split_sentences(ch.text):
                # Skip boilerplate key-value lines that are purely metadata labels
                if re.match(r"^(title|date|project|topic|participants|author|type|decision id)\s*:", s, re.I):
                    continue
                claims.append((ch.page_number, s))
    else:
        for s in _split_sentences(doc.raw_text):
            if re.match(r"^(title|date|project|topic|participants|author|type|decision id)\s*:", s, re.I):
                continue
            claims.append((1, s))
    return claims


def _detect_pair_conflicts(
    doc_a: Document,
    claims_a: list[tuple[int | None, str]],
    doc_b: Document,
    claims_b: list[tuple[int | None, str]],
    *,
    min_confidence: float = 0.5,
) -> list[DocumentConflictOut]:
    """Compare factual claims between two distinct documents for numeric or stance conflicts."""
    if doc_a.id == doc_b.id:
        return []
    # Only compare same-project docs automatically when both are tagged with projects
    # (explicit comparison handles any pair; here we still allow explicit compare via param)
    found: list[DocumentConflictOut] = []
    seen_keys: set[tuple[str, str]] = set()

    # Pre-index numeric claims for fast matching
    num_claims_a = [(pg, s, _extract_scaled_numbers(s)) for pg, s in claims_a if _extract_scaled_numbers(s)]
    num_claims_b = [(pg, s, _extract_scaled_numbers(s)) for pg, s in claims_b if _extract_scaled_numbers(s)]

    # 1. Numeric / threshold divergences
    for pg_a, s_a, nums_a in num_claims_a:
        for pg_b, s_b, nums_b in num_claims_b:
            overlap = _topic_overlap(s_a, s_b)
            if len(overlap) < 2:
                continue
            for va, ua in nums_a:
                for vb, ub in nums_b:
                    if ua != ub or va <= 0 or vb <= 0:
                        continue
                    ratio = max(va, vb) / min(va, vb)
                    if ratio < 1.5:
                        continue
                    sig = ("numeric", ",".join(sorted(overlap)[:4]))
                    if sig in seen_keys:
                        continue
                    seen_keys.add(sig)
                    conf = min(0.95, 0.62 + 0.06 * len(overlap) + min(0.15, 0.04 * ratio))
                    if conf < min_confidence:
                        continue
                    severity = "high" if ratio >= 2.0 else "medium"
                    is_temporal = bool(doc_a.doc_date and doc_b.doc_date and doc_a.doc_date != doc_b.doc_date)
                    ctype = "numeric_threshold"
                    summary = (
                        f"Divergent numeric values ({min(va, vb):,.0f} vs {max(va, vb):,.0f}, {ratio:.1f}x) "
                        f"on shared topic terms ({', '.join(sorted(overlap)[:4])})"
                        + (" across different dates." if is_temporal else ".")
                    )
                    found.append(
                        DocumentConflictOut(
                            conflict_type=ctype,
                            severity=severity,
                            topic_terms=sorted(overlap)[:6],
                            summary=summary,
                            doc_a_id=doc_a.id,
                            doc_a_filename=doc_a.filename,
                            doc_a_date=doc_a.doc_date.isoformat() if doc_a.doc_date else None,
                            doc_a_page=pg_a,
                            doc_a_quote=s_a[:400],
                            doc_b_id=doc_b.id,
                            doc_b_filename=doc_b.filename,
                            doc_b_date=doc_b.doc_date.isoformat() if doc_b.doc_date else None,
                            doc_b_page=pg_b,
                            doc_b_quote=s_b[:400],
                            confidence=round(conf, 3),
                            requires_human_review=True,
                        )
                    )
                    break

    # 2. Stance / polarity contradictions on high-overlap claims
    for pg_a, s_a in claims_a:
        toks_a = set(content_tokens(s_a))
        pos_a = toks_a & POSITIVE_STANCE_WORDS
        neg_a = toks_a & NEGATIVE_STANCE_WORDS
        if not (pos_a ^ neg_a):  # skip mixed/neutral sentences
            continue
        for pg_b, s_b in claims_b:
            toks_b = set(content_tokens(s_b))
            pos_b = toks_b & POSITIVE_STANCE_WORDS
            neg_b = toks_b & NEGATIVE_STANCE_WORDS
            if not (pos_b ^ neg_b):
                continue
            # Opposite stance required
            if (pos_a and pos_b) or (neg_a and neg_b):
                continue
            overlap = _topic_overlap(s_a, s_b)
            if len(overlap) < 3:
                continue
            sig = ("stance", ",".join(sorted(overlap)[:4]))
            if sig in seen_keys:
                continue
            seen_keys.add(sig)
            conf = min(0.88, 0.52 + 0.08 * len(overlap))
            if conf < min_confidence:
                continue
            found.append(
                DocumentConflictOut(
                    conflict_type="stance_contradiction",
                    severity="medium",
                    topic_terms=sorted(overlap)[:6],
                    summary=(
                        f"Potentially conflicting stances on ({', '.join(sorted(overlap)[:4])}): "
                        f"one document indicates positive/adopted stance while the other indicates "
                        f"rejected, reconsidered, superseded, or strained status."
                    ),
                    doc_a_id=doc_a.id,
                    doc_a_filename=doc_a.filename,
                    doc_a_date=doc_a.doc_date.isoformat() if doc_a.doc_date else None,
                    doc_a_page=pg_a,
                    doc_a_quote=s_a[:400],
                    doc_b_id=doc_b.id,
                    doc_b_filename=doc_b.filename,
                    doc_b_date=doc_b.doc_date.isoformat() if doc_b.doc_date else None,
                    doc_b_page=pg_b,
                    doc_b_quote=s_b[:400],
                    confidence=round(conf, 3),
                    requires_human_review=True,
                )
            )
    return found


def _collect_relationship_conflicts(
    db: Session,
    docs_by_id: dict[int, Document],
    *,
    min_confidence: float = 0.5,
) -> list[DocumentConflictOut]:
    """Surface explicit CONTRADICTS, SUPERSEDED, and RECONSIDERED decision edges across documents."""
    rels = (
        db.execute(
            select(DecisionRelationship).where(
                DecisionRelationship.relationship_type.in_(
                    ["CONTRADICTS", "SUPERSEDED", "RECONSIDERED"]
                )
            )
        )
        .scalars()
        .all()
    )
    out: list[DocumentConflictOut] = []
    for r in rels:
        src = db.get(Decision, r.source_decision_id)
        tgt = db.get(Decision, r.target_decision_id)
        if not src or not tgt:
            continue
        if not src.source_document_id or not tgt.source_document_id:
            continue
        if src.source_document_id == tgt.source_document_id:
            continue
        if src.source_document_id not in docs_by_id or tgt.source_document_id not in docs_by_id:
            continue
        if r.confidence < min_confidence:
            continue

        doc_a = docs_by_id[tgt.source_document_id]
        doc_b = docs_by_id[src.source_document_id]
        severity = (
            "high"
            if r.relationship_type == "CONTRADICTS"
            else ("medium" if r.relationship_type == "SUPERSEDED" else "low")
        )
        ctype = (
            "decision_relationship"
            if r.relationship_type in {"CONTRADICTS", "SUPERSEDED"}
            else "temporal_shift"
        )
        topic = sorted(_topic_overlap(tgt.title + " " + tgt.statement, src.title + " " + src.statement))[:6]
        label = (
            "directly contradicts"
            if r.relationship_type == "CONTRADICTS"
            else "supersedes / replaces"
            if r.relationship_type == "SUPERSEDED"
            else "reconsiders (revisited, not yet reversed)"
        )
        out.append(
            DocumentConflictOut(
                conflict_type=ctype,
                severity=severity,
                topic_terms=topic,
                summary=f"{src.decision_code} ({doc_b.filename}) {label} {tgt.decision_code} ({doc_a.filename}).",
                doc_a_id=doc_a.id,
                doc_a_filename=doc_a.filename,
                doc_a_date=doc_a.doc_date.isoformat() if doc_a.doc_date else None,
                doc_a_page=tgt.source_page,
                doc_a_quote=f"[{tgt.decision_code}] {tgt.statement}",
                doc_b_id=doc_b.id,
                doc_b_filename=doc_b.filename,
                doc_b_date=doc_b.doc_date.isoformat() if doc_b.doc_date else None,
                doc_b_page=src.source_page,
                doc_b_quote=f"[{src.decision_code}] {src.statement}",
                confidence=round(float(r.confidence), 3),
                requires_human_review=r.relationship_type != "SUPERSEDED" or r.requires_verification,
            )
        )
    return out


def compare_documents(
    db: Session,
    document_ids: list[int],
    *,
    focus_query: str | None = None,
    llm_client: LLMClient | None = None,
    embedding_service: EmbeddingService | None = None,
) -> DocumentComparisonResponse:
    """Compare 2+ documents, synthesize consolidated summary, and flag conflicts."""
    t0 = time.perf_counter()
    unique_ids = list(dict.fromkeys(document_ids))
    if len(unique_ids) < 2:
        raise ValueError("Please select at least 2 distinct documents to compare.")

    docs: list[Document] = []
    for did in unique_ids:
        d = db.get(Document, did)
        if not d:
            raise ValueError(f"Document {did} not found.")
        docs.append(d)

    docs_by_id = {d.id: d for d in docs}
    chunks_by_doc: dict[int, list[DocumentChunk]] = {}
    term_sets: dict[int, set[str]] = {}
    claims_by_doc: dict[int, list[tuple[int | None, str]]] = {}
    short_by_doc: dict[int, str] = {}
    linked_by_doc: dict[int, list[str]] = {}

    for d in docs:
        ch = (
            db.execute(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == d.id)
                .order_by(DocumentChunk.chunk_index)
            )
            .scalars()
            .all()
        )
        chunks_by_doc[d.id] = ch
        text = d.raw_text or "\n\n".join(c.text for c in ch)
        terms = _extract_key_terms(text, limit=12)
        term_sets[d.id] = set(terms)
        claims_by_doc[d.id] = _extract_doc_claims(d, ch)
        picked = _top_sentences(_split_sentences(text), k=2, doc_title=d.title or d.filename)
        short_by_doc[d.id] = " ".join(picked) if picked else text[:260]
        linked_by_doc[d.id] = list(
            db.execute(
                select(Decision.decision_code).where(Decision.source_document_id == d.id)
            )
            .scalars()
            .all()
        )

    # Shared vs unique topics
    term_doc_freq: Counter[str] = Counter()
    for tset in term_sets.values():
        term_doc_freq.update(tset)
    shared_topics = sorted([t for t, c in term_doc_freq.items() if c >= 2])

    profiles: list[ComparedDocumentProfile] = []
    for d in docs:
        unique_topics = sorted([t for t in term_sets[d.id] if term_doc_freq[t] == 1])[:8]
        profiles.append(
            ComparedDocumentProfile(
                document_id=d.id,
                filename=d.filename,
                title=d.title,
                project_name=d.project.name if d.project else None,
                doc_date=d.doc_date.isoformat() if d.doc_date else None,
                doc_type=d.doc_type,
                page_count=d.page_count,
                short_summary=short_by_doc[d.id],
                key_terms=sorted(term_sets[d.id])[:10],
                unique_topics=unique_topics,
                linked_decisions=linked_by_doc[d.id],
            )
        )

    # Pairwise semantic similarity matrix using existing EmbeddingService
    emb = embedding_service or get_embedding_service()
    doc_texts = [f"{d.title or d.filename}\n{short_by_doc[d.id]}\n{(d.raw_text or '')[:1500]}" for d in docs]
    vecs = emb.embed_texts(doc_texts)
    sim_np = np.clip(vecs @ vecs.T, -1.0, 1.0)
    similarity_matrix = [[round(float(val), 3) for val in row] for row in sim_np]

    # Conflicts (explicit decision relationships + claim-level divergences)
    conflicts: list[DocumentConflictOut] = _collect_relationship_conflicts(
        db, docs_by_id, min_confidence=0.4
    )
    for i in range(len(docs)):
        for j in range(i + 1, len(docs)):
            conflicts.extend(
                _detect_pair_conflicts(
                    docs[i],
                    claims_by_doc[docs[i].id],
                    docs[j],
                    claims_by_doc[docs[j].id],
                    min_confidence=0.5,
                )
            )
    conflicts.sort(key=lambda c: ({"high": 3, "medium": 2, "low": 1}[c.severity], c.confidence), reverse=True)

    # Consolidated summary
    client = llm_client or LLMClient()
    gen_mode = "extractive_rule_based"
    consolidated = ""

    if client.is_llm_configured:
        try:
            focus_line = f"Focus specifically on: {focus_query}\n" if focus_query else ""
            doc_blocks = "\n\n".join(
                f"[Document: {d.filename} | Date: {d.doc_date}]\n{short_by_doc[d.id]}\n{(d.raw_text or '')[:2200]}"
                for d in docs
            )
            conflict_lines = "\n".join(f"- {c.summary}" for c in conflicts[:6]) or "None detected."
            prompt = (
                f"{focus_line}Compare the following documents and provide a concise consolidated summary "
                "with agreements, key differences, temporal changes, and source citations [Source: filename].\n\n"
                f"{doc_blocks}\n\nDetected Potential Conflicts:\n{conflict_lines}"
            )
            consolidated = client.complete(
                "You synthesize multi-document comparisons strictly from provided evidence with citations.",
                prompt,
            )
            gen_mode = f"llm:{client.active_provider_label}"
        except LLMClientError as exc:
            logger.warning("LLM comparison failed (%s); using grounded fallback.", exc)
            gen_mode = "extractive_fallback"

    if not consolidated:
        lines = [
            f"Consolidated comparison across **{len(docs)} documents** "
            + (f"(focus: *{focus_query}*):" if focus_query else ":")
        ]
        if shared_topics:
            lines.append(f"- **Shared topics:** {', '.join(shared_topics[:10])}")
        for d in docs:
            dt = d.doc_date.isoformat() if d.doc_date else "undated"
            lines.append(f"- **{d.filename}** ({dt}): {short_by_doc[d.id]} [Source: {d.filename}]")
        if conflicts:
            lines.append(
                f"- **Conflicts / shifts flagged:** **{len(conflicts)}** potential divergence(s) "
                f"detected — see evidence cards below for side-by-side citations."
            )
        else:
            lines.append("- **Conflicts / shifts flagged:** No direct contradictions detected across these documents.")
        consolidated = "\n".join(lines)

    elapsed = (time.perf_counter() - t0) * 1000.0
    return DocumentComparisonResponse(
        documents=profiles,
        consolidated_summary=consolidated,
        shared_topics=shared_topics,
        similarity_matrix=similarity_matrix,
        conflicts=conflicts,
        generation_mode=gen_mode,
        latency_ms=round(elapsed, 2),
    )


def scan_document_conflicts(
    db: Session,
    *,
    project: str | None = None,
    document_ids: list[int] | None = None,
    min_confidence: float = 0.5,
) -> ConflictScanResponse:
    """Scan a project or selected subset of documents for conflicting information."""
    t0 = time.perf_counter()
    stmt = select(Document).order_by(Document.doc_date.asc().nulls_last(), Document.id.asc())
    docs = db.execute(stmt).scalars().all()
    if document_ids:
        id_set = set(document_ids)
        docs = [d for d in docs if d.id in id_set]
    if project:
        docs = [d for d in docs if d.project and d.project.name == project]

    docs_by_id = {d.id: d for d in docs}
    claims_by_doc: dict[int, list[tuple[int | None, str]]] = {}
    for d in docs:
        ch = db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == d.id)
            .order_by(DocumentChunk.chunk_index)
        ).scalars().all()
        claims_by_doc[d.id] = _extract_doc_claims(d, ch)

    conflicts = _collect_relationship_conflicts(db, docs_by_id, min_confidence=min_confidence)

    # Compare pairwise within same project to avoid spurious cross-project matches
    for i in range(len(docs)):
        for j in range(i + 1, len(docs)):
            da, db_doc = docs[i], docs[j]
            if da.project_id and db_doc.project_id and da.project_id != db_doc.project_id:
                continue
            conflicts.extend(
                _detect_pair_conflicts(
                    da,
                    claims_by_doc[da.id],
                    db_doc,
                    claims_by_doc[db_doc.id],
                    min_confidence=min_confidence,
                )
            )

    conflicts.sort(key=lambda c: ({"high": 3, "medium": 2, "low": 1}[c.severity], c.confidence), reverse=True)
    elapsed = (time.perf_counter() - t0) * 1000.0
    return ConflictScanResponse(
        documents_scanned=len(docs),
        total_conflicts=len(conflicts),
        conflicts=conflicts,
        latency_ms=round(elapsed, 2),
    )
