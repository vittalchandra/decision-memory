"""Document Summarization service: short, detailed, and section-wise summaries.

Reuses existing Document / DocumentChunk tables and configurable LLMClient,
with a grounded extractive fallback in offline `rule_based` mode.
"""

from __future__ import annotations

from collections import Counter, OrderedDict
import logging
import math
import re
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extraction.llm_client import LLMClient, LLMClientError
from app.models.db_models import Decision, Document, DocumentChunk
from app.models.schemas import (
    DocumentSummaryResponse,
    SectionSummaryOut,
    SummaryMode,
)
from app.retrieval.hybrid_search import content_tokens

logger = logging.getLogger(__name__)

SUMMARY_SYSTEM_PROMPT = """You are an evidence-based Document Intelligence summarizer.
Strictly summarize ONLY facts explicitly stated in the provided document text.
Do not fabricate dates, metrics, or rationale. Include page references like (p.X) where available."""


def _split_sentences(text: str) -> list[str]:
    """Split text into clean, informative sentences."""
    cleaned = re.sub(r"\r\n", "\n", text or "")
    raw_lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    sentences: list[str] = []
    for ln in raw_lines:
        # Skip YAML frontmatter delimiters and markdown heading hashes
        if ln == "---" or re.match(r"^#{1,6}\s+", ln):
            continue
        # Remove leading bullets
        ln = re.sub(r"^[-*•]\s+", "", ln).strip()
        parts = re.split(r"(?<=[.!?])\s+", ln)
        for p in parts:
            s = p.strip()
            if len(s) >= 20:
                sentences.append(s)
    return sentences


def _score_sentences(sentences: list[str], doc_title: str = "") -> list[tuple[int, float, str]]:
    """Extractive TF-IDF-style importance scoring with position and structure bonuses."""
    if not sentences:
        return []
    tf_counts: Counter[str] = Counter()
    sent_toks: list[list[str]] = []
    for s in sentences:
        toks = content_tokens(s)
        sent_toks.append(toks)
        tf_counts.update(set(toks))

    total_sents = max(len(sentences), 1)
    title_toks = set(content_tokens(doc_title))
    cue_words = {
        "decision", "selected", "adopted", "approved", "rejected", "reconsidered",
        "superseded", "rationale", "constraint", "assumption", "exceeded",
        "grew", "bottleneck", "summary", "conclusion", "result", "latency",
        "cost", "security", "performance", "volume", "risk",
    }

    scored: list[tuple[int, float, str]] = []
    for idx, (s, toks) in enumerate(zip(sentences, sent_toks)):
        if not toks:
            continue
        # Mild IDF reward for distinctive informative words
        base = sum(1.0 / math.log2(2.0 + tf_counts[t]) for t in set(toks))
        norm_base = base / math.sqrt(len(set(toks)) + 1.0)
        title_bonus = 0.25 * len(set(toks) & title_toks)
        cue_bonus = 0.12 * min(3, len(set(toks) & cue_words))
        pos_bonus = 0.18 if idx == 0 else (0.08 if idx == 1 else 0.0)
        # Prefer headline Decision/Outcome lines over auxiliary metadata
        if re.match(r"^(decision|statement)\s*:", s, re.I):
            cue_bonus += 0.65
        elif re.match(r"^(rationale|rejected alternatives|assumptions|constraints|status)\s*:", s, re.I):
            cue_bonus += 0.25
        scored.append((idx, norm_base + title_bonus + cue_bonus + pos_bonus, s))
    return scored


def _top_sentences(sentences: list[str], k: int, doc_title: str = "") -> list[str]:
    scored = _score_sentences(sentences, doc_title=doc_title)
    if not scored:
        return []
    top = sorted(scored, key=lambda x: x[1], reverse=True)[:k]
    # Restore original document reading order
    top.sort(key=lambda x: x[0])
    return [item[2] for item in top]


def _extract_key_terms(text: str, limit: int = 10) -> list[str]:
    ignore = {
        "decision", "title", "date", "project", "topic", "status", "type",
        "author", "evidence", "recorded", "participants", "alternatives",
        "considered", "rejected", "rationale", "constraints", "assumptions",
        "document", "page", "section", "team", "use", "using", "based", "dec",
    }
    toks = [
        t for t in content_tokens(text)
        if len(t) >= 3 and t not in ignore and not t.isdigit() and not t.startswith("dec_")
    ]
    counts = Counter(toks)
    return [term for term, _ in counts.most_common(limit)]


def _group_chunks_by_section(chunks: list[DocumentChunk]) -> list[tuple[str, int | None, list[DocumentChunk]]]:
    groups: OrderedDict[str, tuple[int | None, list[DocumentChunk]]] = OrderedDict()
    for ch in chunks:
        label = (ch.section or f"Page {ch.page_number or 1}").strip()
        if label not in groups:
            groups[label] = (ch.page_number, [])
        groups[label][1].append(ch)
    return [(sec, pg, items) for sec, (pg, items) in groups.items()]


def summarize_document(
    db: Session,
    document_id: int,
    *,
    mode: SummaryMode = "all",
    llm_client: LLMClient | None = None,
) -> DocumentSummaryResponse:
    """Generate short, detailed, and/or section-wise summaries for a stored document."""
    t0 = time.perf_counter()
    doc = db.get(Document, document_id)
    if not doc:
        raise ValueError(f"Document {document_id} not found.")

    chunks = (
        db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc.id)
            .order_by(DocumentChunk.page_number.asc().nulls_last(), DocumentChunk.chunk_index.asc())
        )
        .scalars()
        .all()
    )
    linked_codes = list(
        db.execute(
            select(Decision.decision_code).where(Decision.source_document_id == doc.id)
        )
        .scalars()
        .all()
    )

    full_text = doc.raw_text or "\n\n".join(c.text for c in chunks)
    all_sentences = _split_sentences(full_text)
    key_terms = _extract_key_terms(full_text, limit=10)
    client = llm_client or LLMClient()
    gen_mode = "extractive_rule_based"

    short_summary: str | None = None
    detailed_summary: str | None = None
    section_summaries: list[SectionSummaryOut] = []

    want_short = mode in {"all", "short"}
    want_detailed = mode in {"all", "detailed"}
    want_sections = mode in {"all", "sections"}

    # Try LLM generation for short/detailed when configured
    if client.is_llm_configured and (want_short or want_detailed):
        try:
            prompt = (
                f"Document: {doc.filename} (pages: {doc.page_count}, date: {doc.doc_date})\n"
                f"Sections:\n{full_text[:14000]}\n\n"
                "Provide:\n"
                "SHORT: 1-2 crisp sentences capturing the core purpose and outcome.\n"
                "DETAILED: 4-6 factual bullet points with key rationale, alternatives, numbers, and page refs."
            )
            raw = client.complete(SUMMARY_SYSTEM_PROMPT, prompt)
            gen_mode = f"llm:{client.active_provider_label}"
            m_short = re.search(r"SHORT:\s*(.+?)(?:\nDETAILED:|\Z)", raw, re.S | re.I)
            m_det = re.search(r"DETAILED:\s*(.+)", raw, re.S | re.I)
            if want_short:
                short_summary = (m_short.group(1).strip() if m_short else raw.splitlines()[0].strip())
            if want_detailed:
                detailed_summary = (m_det.group(1).strip() if m_det else raw.strip())
        except LLMClientError as exc:
            logger.warning("LLM summarization failed (%s); using extractive fallback.", exc)
            gen_mode = "extractive_fallback"

    # Grounded extractive fallback (always available offline)
    if want_short and not short_summary:
        picked = _top_sentences(all_sentences, k=2, doc_title=doc.title or doc.filename)
        short_summary = (
            " ".join(picked)
            if picked
            else (full_text.strip()[:300] or "No extractable text in document.")
        )
        short_summary = f"{short_summary} [Source: {doc.filename}]"

    if want_detailed and not detailed_summary:
        picked = _top_sentences(all_sentences, k=6, doc_title=doc.title or doc.filename)
        if picked:
            detailed_lines = [f"- {s}" for s in picked]
            if linked_codes:
                detailed_lines.append(f"- Linked extracted decisions: {', '.join(linked_codes)}")
            detailed_summary = "\n".join(detailed_lines) + f"\n\n[Source: {doc.filename}, {doc.page_count} page(s)]"
        else:
            detailed_summary = full_text.strip()[:800] or "No extractable text in document."

    if want_sections:
        groups = _group_chunks_by_section(chunks)
        for sec_label, first_page, sec_chunks in groups:
            sec_text = "\n\n".join(c.text for c in sec_chunks)
            sec_sents = _split_sentences(sec_text)
            top_pts = _top_sentences(sec_sents, k=3, doc_title=sec_label)
            sec_sum = " ".join(top_pts[:2]) if top_pts else sec_text.strip()[:280]
            section_summaries.append(
                SectionSummaryOut(
                    section=sec_label,
                    page_number=first_page,
                    summary=sec_sum,
                    key_points=top_pts,
                    chunk_count=len(sec_chunks),
                )
            )

    elapsed = (time.perf_counter() - t0) * 1000.0
    return DocumentSummaryResponse(
        document_id=doc.id,
        filename=doc.filename,
        title=doc.title,
        project_name=doc.project.name if doc.project else None,
        doc_date=doc.doc_date,
        doc_type=doc.doc_type,
        page_count=doc.page_count,
        char_count=doc.char_count,
        short_summary=short_summary,
        detailed_summary=detailed_summary,
        section_summaries=section_summaries,
        key_terms=key_terms,
        linked_decision_codes=linked_codes,
        generation_mode=gen_mode,
        latency_ms=round(elapsed, 2),
    )
