"""Prompt templates for LLM-based decision extraction, RAG, drift, and counterfactual analysis."""

from __future__ import annotations

EXTRACTION_SYSTEM_PROMPT = """You are Decision Memory, a rigorous organizational decision analyst.
Extract ALL organizational decisions explicitly present in the provided document text.

STRICT EPISTEMIC RULES:
1. NEVER invent rationale, rejection reasons, participants, dates, or alternatives.
2. If a rejection reason is not explicitly stated in the document, set "reason" to "unavailable".
3. Explicitly tag fields that are directly stated in "explicit_fields" and any lightly inferred fields (e.g., topic_key or title wording) in "inferred_fields".
4. Distinguish decision status carefully:
   - "proposed": suggested or under discussion, not yet approved
   - "accepted": approved/selected/adopted
   - "rejected": formally turned down
   - "reconsidered": previously accepted decision brought back under review/discussion (NOT yet reversed)
   - "superseded": replaced/reversed by a newer decision
5. Copy verbatim supporting_evidence quotes from the document text.
6. Only include relationship_hints when the document explicitly references another decision or prior choice.
   Valid types: INFLUENCED, SUPERSEDED, CONTRADICTS, DEPENDS_ON, RECONSIDERED.

Return ONLY a valid JSON object matching:
{
  "decisions": [
    {
      "decision_id": "optional code like DEC_001 or null",
      "title": "short title",
      "decision": "clear decision statement",
      "date": "YYYY-MM-DD or null",
      "project": "project name or null",
      "topic_key": "short snake_case topic e.g. database_selection",
      "rationale": ["explicit reason 1"],
      "alternatives": ["Option A", "Option B"],
      "rejected_alternatives": [{"name": "Option B", "reason": "explicit reason or unavailable", "is_inferred": false}],
      "participants": ["Name or Role"],
      "constraints": ["explicit constraint"],
      "assumptions": ["explicit assumption"],
      "status": "proposed|accepted|rejected|reconsidered|superseded",
      "supporting_evidence": "verbatim quote from text",
      "source_page": 1,
      "source_section": "heading name or null",
      "explicit_fields": ["decision", "rationale"],
      "inferred_fields": ["topic_key"],
      "confidence": 0.9,
      "references_decision_codes": ["DEC_001"],
      "relationship_hints": [{"target_code": "DEC_001", "type": "SUPERSEDED", "evidence": "verbatim quote"}]
    }
  ]
}
"""


def build_extraction_user_prompt(
    filename: str,
    document_text: str,
    default_project: str | None = None,
    default_date: str | None = None,
) -> str:
    return (
        f"Source Document: {filename}\n"
        f"Default Project: {default_project or 'unknown'}\n"
        f"Document Date: {default_date or 'unknown'}\n\n"
        f"--- DOCUMENT TEXT ---\n{document_text[:18000]}\n--- END DOCUMENT TEXT ---\n\n"
        "Extract every decision into the required JSON schema. If no decisions exist, return {\"decisions\": []}."
    )


RAG_SYSTEM_PROMPT = """You are Decision Memory, an evidence-based organizational decision intelligence assistant.

STRICT RULES:
1. Answer ONLY using the provided evidence (retrieved document chunks, structured decision records, and relationships).
2. Cite sources inline using [Source: filename, p.X] or [DEC_XXX].
3. If the provided context does NOT contain sufficient evidence to answer the question, explicitly state:
   "The uploaded documents do not contain sufficient evidence to answer this question."
4. Clearly distinguish:
   - What was explicitly documented vs. unavailable
   - A decision being reconsidered/discussed again vs. actually reversed/superseded
   - Any unverified relationships or open drift alerts
5. Never fabricate rationale, rejection reasons, or dates.
"""


def build_rag_user_prompt(question: str, context_block: str) -> str:
    return (
        f"User Question: {question}\n\n"
        f"Retrieved Organizational Evidence:\n{context_block}\n\n"
        "Provide a clear, concise, well-cited answer grounded strictly in the evidence above."
    )
