"""Evidence-grounded RAG question-answering pipeline with inline citations."""

from __future__ import annotations

from datetime import date
import logging
import time
from typing import Any

from sqlalchemy.orm import Session

from app.extraction.llm_client import LLMClient, LLMClientError
from app.extraction.prompts import RAG_SYSTEM_PROMPT, build_rag_user_prompt
from app.models.db_models import Decision
from app.models.schemas import ChatResponse, Citation
from app.retrieval.hybrid_search import HybridRetrievalResult, HybridRetriever, content_tokens, tokenize

logger = logging.getLogger(__name__)

INSUFFICIENT_MESSAGE = (
    "The uploaded documents do not contain sufficient evidence to answer this question."
)


def _format_decision_summary(dec: Decision) -> str:
    doc_name = dec.source_document.filename if dec.source_document else "unknown"
    page = f", p.{dec.source_page}" if dec.source_page else ""
    date_str = dec.decision_date.isoformat() if dec.decision_date else "undated"
    proj = dec.project.name if dec.project else "unspecified project"
    rationale = "; ".join(dec.rationale_json) if dec.rationale_json else "unavailable"
    rejected_lines = []
    for alt in dec.alternatives:
        if alt.is_rejected:
            reason = alt.rejection_reason if alt.reason_available else "unavailable"
            tag = " [inferred]" if alt.is_inferred else ""
            rejected_lines.append(f"{alt.name} (reason: {reason}){tag}")
    rej_str = "; ".join(rejected_lines) if rejected_lines else "none documented"
    parts = [
        f"[{dec.decision_code}] {dec.title} | Status: {dec.status} | Date: {date_str} | Project: {proj}",
        f"  Statement: {dec.statement}",
        f"  Rationale: {rationale}",
        f"  Rejected Alternatives: {rej_str}",
        f"  Source: {doc_name}{page}",
    ]
    if dec.constraints_json:
        parts.append(f"  Constraints: {'; '.join(dec.constraints_json)}")
    if dec.assumptions_json:
        parts.append(f"  Assumptions: {'; '.join(dec.assumptions_json)}")
    if dec.participants_json:
        parts.append(f"  Participants: {', '.join(dec.participants_json)}")
    return "\n".join(parts)


def _build_context_block(result: HybridRetrievalResult) -> str:
    blocks: list[str] = []
    if result.decisions:
        blocks.append("=== STRUCTURED DECISIONS ===")
        for d in result.decisions[:8]:
            blocks.append(_format_decision_summary(d))

    if result.relationships:
        blocks.append("\n=== DECISION RELATIONSHIPS ===")
        for r in result.relationships[:12]:
            vflag = " (requires human verification)" if r["requires_verification"] else ""
            blocks.append(
                f"- {r['source_code']} --[{r['relationship_type']}]--> {r['target_code']}: "
                f"{r.get('evidence_text') or 'no quote'} [conf={r['confidence']:.2f}]{vflag}"
            )

    if result.chunks:
        blocks.append("\n=== RETRIEVED DOCUMENT CHUNKS ===")
        for c in result.chunks[:6]:
            loc = f"{c['filename']}" + (f", p.{c['page_number']}" if c.get("page_number") else "")
            sec = f" | Section: {c['section']}" if c.get("section") else ""
            blocks.append(f"[Source: {loc}{sec}]\n{c['text'][:1000]}")

    return "\n\n".join(blocks)


def _assess_sufficiency(question: str, result: HybridRetrievalResult) -> tuple[bool, float]:
    """Determine if retrieved evidence meaningfully covers the question terms."""
    if not result.chunks and not result.decisions:
        return False, 0.0

    q_toks = set(content_tokens(question))
    if not q_toks:
        return bool(result.decisions or result.chunks), 0.5

    corpus_parts: list[str] = []
    for d in result.decisions:
        corpus_parts.append(
            f"{d.decision_code} {d.title} {d.statement} {' '.join(d.rationale_json or [])} "
            f"{' '.join(a.name + ' ' + (a.rejection_reason or '') for a in d.alternatives)}"
        )
    for c in result.chunks:
        corpus_parts.append(c.get("text", ""))
    corpus_tokens = set(tokenize(" ".join(corpus_parts)))
    # Also include simple singular forms so "tokens" <-> "token" matches cleanly
    corpus_normalized = set(corpus_tokens)
    for w in corpus_tokens:
        if len(w) > 4 and w.endswith("s"):
            corpus_normalized.add(w[:-1])

    # Ignore generic meta-question words when checking topical grounding
    meta_words = {
        "select", "selected", "choose", "chosen", "reject", "rejected",
        "alternative", "alternatives", "reconsider", "reconsidered", "reverse",
        "reversed", "supersede", "superseded", "change", "changed", "history",
        "rationale", "reason", "reasons", "document", "documents", "support",
        "evidence", "conclusion", "conclusions", "influence", "influenced",
        "related", "relationship", "happened", "made", "still", "used",
        "approve", "approved", "launch", "vendor", "protocol", "system",
        "proposed", "proposal", "conflicting", "decision", "decisions",
    }
    topic_toks = {t for t in q_toks if t not in meta_words}
    check_toks = topic_toks or q_toks

    hits = 0
    for t in check_toks:
        singular = t[:-1] if len(t) > 4 and t.endswith("s") else t
        if t in corpus_normalized or singular in corpus_normalized:
            hits += 1

    coverage = hits / max(len(check_toks), 1)
    top_vec = max((c.get("vector_score", 0.0) for c in result.chunks), default=0.0)
    top_bm25 = max((c.get("bm25_score", 0.0) for c in result.chunks), default=0.0)

    sufficient = (
        (coverage >= 0.55 and (bool(result.decisions) or top_bm25 > 0.0 or top_vec >= 0.25))
        or (coverage >= 0.45 and top_vec >= 0.42 and bool(result.decisions))
    )
    confidence = min(0.95, max(0.05, 0.55 * coverage + 0.3 * min(top_vec, 1.0) + (0.15 if result.decisions else 0.0)))
    return sufficient, round(confidence, 3)


def _synthesize_grounded_answer(question: str, result: HybridRetrievalResult) -> str:
    """Deterministic, strictly grounded extractive answer builder (used in rule_based mode)."""
    ql = question.lower()
    lines: list[str] = []

    if result.decisions:
        primary = result.decisions[0]
        doc_name = primary.source_document.filename if primary.source_document else "unknown"
        page_part = f", p.{primary.source_page}" if primary.source_page else ""
        date_str = primary.decision_date.isoformat() if primary.decision_date else "undated"

        lines.append(
            f"**{primary.decision_code} — {primary.title}** ({date_str}, status: `{primary.status}`): "
            f"{primary.statement} [Source: {doc_name}{page_part}]"
        )

        # Rationale
        if any(k in ql for k in ("why", "reason", "rationale", "select", "choose", "adopt")) or primary.rationale_json:
            if primary.rationale_json:
                lines.append("\n**Documented rationale:**")
                for r in primary.rationale_json:
                    lines.append(f"- {r}")
            else:
                lines.append("\n**Documented rationale:** unavailable in source documents.")

        # Alternatives & rejected options
        rejected = [a for a in primary.alternatives if a.is_rejected]
        other_alts = [a for a in primary.alternatives if not a.is_rejected]
        if any(k in ql for k in ("alternative", "reject", "instead", "option", "consider")) or rejected:
            if rejected:
                lines.append("\n**Rejected alternatives:**")
                for a in rejected:
                    reason = a.rejection_reason if a.reason_available else "unavailable (not documented)"
                    inferred = " *(inferred)*" if a.is_inferred else ""
                    lines.append(f"- **{a.name}**: {reason}{inferred}")
            if other_alts:
                lines.append(
                    "\n**Other alternatives considered:** " + ", ".join(a.name for a in other_alts)
                )

        # Evolution / reconsideration vs reversal
        if result.relationships:
            lines.append("\n**Related decisions & evolution:**")
            for r in result.relationships[:8]:
                vtag = " *(requires verification)*" if r["requires_verification"] else ""
                src_doc = f" [Source: {r['source_document']}]" if r.get("source_document") else ""
                nuance = ""
                if r["relationship_type"] == "RECONSIDERED":
                    nuance = " (revisited/under review — not yet reversed)"
                elif r["relationship_type"] == "SUPERSEDED":
                    nuance = " (explicitly reversed/replaced)"
                lines.append(
                    f"- `{r['source_code']}` **{r['relationship_type']}** `{r['target_code']}`{nuance}: "
                    f"{r.get('evidence_text') or 'evidence unavailable'}{src_doc}{vtag}"
                )

        # Additional relevant decisions
        extras = [d for d in result.decisions[1:4]]
        if extras:
            lines.append("\n**Other relevant decision records:**")
            for d in extras:
                dn = d.source_document.filename if d.source_document else "unknown"
                dd = d.decision_date.isoformat() if d.decision_date else "undated"
                lines.append(f"- `{d.decision_code}` ({dd}, `{d.status}`): {d.statement} [Source: {dn}]")

    elif result.chunks:
        lines.append("Based on the retrieved document excerpts:")
        for c in result.chunks[:3]:
            loc = c["filename"] + (f", p.{c['page_number']}" if c.get("page_number") else "")
            snippet = c["text"].strip().replace("\n", " ")[:320]
            lines.append(f'- "{snippet}" [Source: {loc}]')

    return "\n".join(lines).strip()


def _build_citations(result: HybridRetrievalResult) -> list[Citation]:
    citations: list[Citation] = []
    seen: set[tuple[int, int | None, str | None]] = set()

    for ev in result.evidence[:6]:
        key = (ev["document_id"], ev.get("page_number"), ev.get("decision_code"))
        if key in seen:
            continue
        seen.add(key)
        citations.append(
            Citation(
                document_id=ev["document_id"],
                filename=ev["filename"],
                page_number=ev.get("page_number"),
                section=ev.get("section"),
                quote=ev["quote"][:400],
                decision_code=ev.get("decision_code"),
                score=float(ev.get("confidence", 0.8)),
                source_type="evidence",
            )
        )

    for c in result.chunks[:6]:
        key = (c["document_id"], c.get("page_number"), None)
        if key in seen:
            continue
        seen.add(key)
        citations.append(
            Citation(
                document_id=c["document_id"],
                filename=c["filename"],
                page_number=c.get("page_number"),
                section=c.get("section"),
                quote=c["text"][:400],
                decision_code=None,
                score=round(float(c.get("rrf_score", 0.0)), 4),
                source_type="document_chunk",
            )
        )

    return citations


def _serialize_decision_brief(dec: Decision) -> dict[str, Any]:
    return {
        "id": dec.id,
        "decision_code": dec.decision_code,
        "title": dec.title,
        "statement": dec.statement,
        "status": dec.status,
        "decision_date": dec.decision_date.isoformat() if dec.decision_date else None,
        "project": dec.project.name if dec.project else None,
        "source_document": dec.source_document.filename if dec.source_document else None,
    }


class RAGPipeline:
    """Hybrid evidence-based RAG pipeline returning cited answers."""

    def __init__(
        self,
        retriever: HybridRetriever | None = None,
        llm_client: LLMClient | None = None,
    ) -> None:
        self.retriever = retriever or HybridRetriever()
        self.llm_client = llm_client or LLMClient()

    def answer(
        self,
        db: Session,
        question: str,
        *,
        project: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        top_k: int = 6,
    ) -> ChatResponse:
        t0 = time.perf_counter()
        result = self.retriever.retrieve(
            db,
            question,
            top_k=top_k,
            project=project,
            date_from=date_from,
            date_to=date_to,
        )

        sufficient, confidence = _assess_sufficiency(question, result)
        provider_label = self.llm_client.active_provider_label

        if not sufficient:
            elapsed = (time.perf_counter() - t0) * 1000.0
            return ChatResponse(
                question=question,
                answer=INSUFFICIENT_MESSAGE,
                sufficient_evidence=False,
                confidence=confidence,
                citations=[],
                related_decisions=[],
                relationships_used=[],
                retrieval_breakdown=result.breakdown,
                llm_provider=provider_label,
                latency_ms=round(elapsed, 2),
            )

        answer_text = ""
        if self.llm_client.is_llm_configured:
            try:
                ctx = _build_context_block(result)
                prompt = build_rag_user_prompt(question, ctx)
                answer_text = self.llm_client.complete(RAG_SYSTEM_PROMPT, prompt)
            except LLMClientError as exc:
                logger.warning("LLM RAG generation failed (%s); using grounded fallback.", exc)
                provider_label = "rule_based_fallback"

        if not answer_text:
            answer_text = _synthesize_grounded_answer(question, result)

        elapsed = (time.perf_counter() - t0) * 1000.0
        return ChatResponse(
            question=question,
            answer=answer_text,
            sufficient_evidence=True,
            confidence=confidence,
            citations=_build_citations(result),
            related_decisions=[_serialize_decision_brief(d) for d in result.decisions[:8]],
            relationships_used=result.relationships[:12],
            retrieval_breakdown=result.breakdown,
            llm_provider=provider_label,
            latency_ms=round(elapsed, 2),
        )
