"""Conversational Document Q&A with follow-up resolution and document scoping.

Reuses HybridRetriever, RAGPipeline citation formatting, and LLMClient.
"""

from __future__ import annotations

from datetime import date
import logging
import re
import time

from sqlalchemy.orm import Session

from app.extraction.llm_client import LLMClient, LLMClientError
from app.extraction.prompts import RAG_SYSTEM_PROMPT
from app.models.schemas import (
    ChatTurn,
    ConversationalQAResponse,
)
from app.retrieval.hybrid_search import HybridRetrievalResult, HybridRetriever, content_tokens
from app.retrieval.rag_pipeline import (
    INSUFFICIENT_MESSAGE,
    _assess_sufficiency,
    _build_citations,
    _build_context_block,
    _serialize_decision_brief,
    _synthesize_grounded_answer,
)

logger = logging.getLogger(__name__)

FOLLOW_UP_CUES = re.compile(
    r"\b(it|its|that|this|those|these|they|them|their|same|earlier|previous|"
    r"above|there|also|more about|what about|how about|and why|and when|follow[- ]?up)\b",
    re.IGNORECASE,
)


def resolve_follow_up_query(question: str, history: list[ChatTurn]) -> tuple[str, bool]:
    """Rewrite pronoun/elliptical follow-ups using recent user/assistant conversation context."""
    q_clean = question.strip()
    if not history:
        return q_clean, False

    has_cue = bool(FOLLOW_UP_CUES.search(q_clean))
    short_query = len(content_tokens(q_clean)) <= 3
    if not (has_cue or short_query):
        return q_clean, False

    # Look back through the most recent user/assistant turns for anchor entities/codes
    prior_user = [t.content for t in reversed(history) if t.role == "user"][:2]
    prior_asst = [t.content for t in reversed(history) if t.role == "assistant"][:1]
    context_blob = " ".join(prior_user + prior_asst)

    # Extract explicit DEC_XXX codes and distinctive topic keywords
    codes = re.findall(r"\bDEC[_-]\d+\b", context_blob.upper())
    unique_codes = list(dict.fromkeys(c.replace("-", "_") for c in codes))[:2]

    existing_toks = set(content_tokens(q_clean))
    noise_toks = {
        "tell", "give", "show", "explain", "describe", "please", "more",
        "info", "information", "detail", "details", "context", "mean",
        "selected", "chosen", "decision", "decisions", "happened",
    }
    anchor_toks: list[str] = []
    for src in prior_user:
        for tok in content_tokens(src):
            if (
                tok not in existing_toks
                and tok not in anchor_toks
                and tok not in noise_toks
                and not re.match(r"^dec_\d+$", tok)
                and len(tok) >= 3
            ):
                anchor_toks.append(tok)
            if len(anchor_toks) >= 5:
                break

    if not unique_codes and not anchor_toks:
        return q_clean, False

    additions = " ".join(unique_codes + anchor_toks)
    return f"{q_clean} {additions}".strip(), True


def _filter_result_by_documents(
    result: HybridRetrievalResult, document_ids: list[int] | None
) -> HybridRetrievalResult:
    if not document_ids:
        return result
    allowed = set(document_ids)
    chunks = [c for c in result.chunks if c.get("document_id") in allowed]
    decisions = [d for d in result.decisions if d.source_document_id in allowed]
    evidence = [e for e in result.evidence if e.get("document_id") in allowed]
    allowed_codes = {d.decision_code for d in decisions}
    relationships = [
        r for r in result.relationships
        if r.get("source_code") in allowed_codes or r.get("target_code") in allowed_codes
    ]
    return HybridRetrievalResult(
        chunks=chunks,
        decisions=decisions,
        relationships=relationships,
        evidence=evidence,
        breakdown={
            **result.breakdown,
            "scoped_chunks": len(chunks),
            "scoped_decisions": len(decisions),
        },
    )


class ConversationalDocQA:
    """Multi-turn, evidence-cited Document Q&A reusing the existing Hybrid RAG stack."""

    def __init__(
        self,
        retriever: HybridRetriever | None = None,
        llm_client: LLMClient | None = None,
    ) -> None:
        self.retriever = retriever or HybridRetriever()
        self.llm_client = llm_client or LLMClient()

    def ask(
        self,
        db: Session,
        question: str,
        *,
        history: list[ChatTurn] | None = None,
        project: str | None = None,
        document_ids: list[int] | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        top_k: int = 6,
    ) -> ConversationalQAResponse:
        t0 = time.perf_counter()
        turns = history or []
        resolved_query, is_follow_up = resolve_follow_up_query(question, turns)

        raw_result = self.retriever.retrieve(
            db,
            resolved_query,
            top_k=max(top_k, 10) if document_ids else top_k,
            project=project,
            date_from=date_from,
            date_to=date_to,
        )
        result = _filter_result_by_documents(raw_result, document_ids)
        # Prioritize explicitly referenced decision codes from follow-up resolution
        # (unless the question asks specifically about reconsideration/superseding/history)
        if is_follow_up and result.decisions:
            ref_codes = {c.replace("-", "_") for c in re.findall(r"\bDEC[_-]\d+\b", resolved_query.upper())}
            asks_evolution = bool(
                re.search(r"\b(reconsider|revis|supersed|revers|chang|after|later)\b", question, re.I)
            )
            if ref_codes and not asks_evolution:
                result.decisions.sort(key=lambda d: 0 if d.decision_code in ref_codes else 1)

        sufficient, confidence = _assess_sufficiency(resolved_query, result)
        provider_label = self.llm_client.active_provider_label

        if not sufficient:
            elapsed = (time.perf_counter() - t0) * 1000.0
            return ConversationalQAResponse(
                question=question,
                resolved_query=resolved_query,
                is_follow_up=is_follow_up,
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
                recent_history = "\n".join(
                    f"{t.role.upper()}: {t.content[:500]}" for t in turns[-6:]
                )
                ctx = _build_context_block(result)
                prompt = (
                    (f"Conversation History:\n{recent_history}\n\n" if recent_history else "")
                    + f"Current Question: {question}\n"
                    + (f"Resolved Search Query: {resolved_query}\n" if is_follow_up else "")
                    + f"\nRetrieved Organizational Evidence:\n{ctx}\n\n"
                    "Answer accurately using ONLY the evidence above. Cite [Source: filename, p.X] or [DEC_XXX]."
                )
                answer_text = self.llm_client.complete(RAG_SYSTEM_PROMPT, prompt)
            except LLMClientError as exc:
                logger.warning("LLM conversational QA failed (%s); using grounded fallback.", exc)
                provider_label = "rule_based_fallback"

        if not answer_text:
            base = _synthesize_grounded_answer(resolved_query, result)
            if is_follow_up:
                answer_text = f"*(Follow-up resolved using conversation context)*\n\n{base}"
            else:
                answer_text = base

        elapsed = (time.perf_counter() - t0) * 1000.0
        return ConversationalQAResponse(
            question=question,
            resolved_query=resolved_query,
            is_follow_up=is_follow_up,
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
