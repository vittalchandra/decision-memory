"""Validation and anti-hallucination verification for extracted decisions."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from app.models.schemas import ExtractedDecisionSchema


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse JSON from raw LLM output, stripping markdown code fences if present."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise ValueError("No valid JSON object found in LLM response.")
        parsed = json.loads(match.group(0))
    if isinstance(parsed, list):
        return {"decisions": parsed}
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from extraction output.")
    return parsed


def verify_quote_in_source(quote: str, source_text: str) -> bool:
    """Check whether an extracted quote appears substantially verbatim in the source."""
    norm_quote = _normalize_ws(quote)
    if len(norm_quote) < 10:
        return False
    norm_source = _normalize_ws(source_text)
    if norm_quote in norm_source:
        return True
    # Allow ellipsis-trimmed quotes by matching first & last phrases
    parts = [p.strip() for p in re.split(r"\.{3}|…", norm_quote) if len(p.strip()) >= 12]
    if parts and all(p in norm_source for p in parts):
        return True
    return False


def validate_extracted_decisions(
    payload: dict[str, Any],
    source_text: str,
    *,
    default_filename: str | None = None,
) -> tuple[list[ExtractedDecisionSchema], list[str]]:
    """Validate and ground extracted decision dictionaries.

    Returns:
        (validated_decisions, warnings)
    """
    raw_items = payload.get("decisions", [])
    if not isinstance(raw_items, list):
        return [], ["'decisions' field is not a list."]

    validated: list[ExtractedDecisionSchema] = []
    warnings: list[str] = []

    for idx, item in enumerate(raw_items):
        try:
            decision = ExtractedDecisionSchema.model_validate(item)
        except ValidationError as exc:
            warnings.append(f"Decision[{idx}] failed schema validation: {exc.errors()[0]['msg']}")
            continue

        if not decision.source_document and default_filename:
            decision.source_document = default_filename

        # Anti-hallucination check: ensure supporting quote actually exists in source text
        if decision.supporting_evidence:
            quote_verified = verify_quote_in_source(decision.supporting_evidence, source_text)
            if not quote_verified:
                decision.confidence = round(min(decision.confidence, 0.55), 3)
                warnings.append(
                    f"Decision '{decision.title}': supporting quote could not be verified verbatim."
                )
        else:
            decision.confidence = round(min(decision.confidence, 0.6), 3)

        # Deduplicate alternatives while preserving order
        seen_alts: set[str] = set()
        dedup_alts: list[str] = []
        for alt in decision.alternatives:
            key = alt.strip().lower()
            if key and key not in seen_alts:
                seen_alts.add(key)
                dedup_alts.append(alt.strip())
        decision.alternatives = dedup_alts

        # Ensure every rejected alternative has explicit availability semantics
        seen_rej: set[str] = set()
        dedup_rej = []
        for rej in decision.rejected_alternatives:
            key = rej.name.strip().lower()
            if key in seen_rej:
                continue
            seen_rej.add(key)
            if not rej.reason or rej.reason.strip().lower() in {"n/a", "none", "unknown", "-"}:
                rej.reason = "unavailable"
            dedup_rej.append(rej)
            if key not in seen_alts:
                seen_alts.add(key)
                decision.alternatives.append(rej.name.strip())
        decision.rejected_alternatives = dedup_rej

        # Derive clean topic key if absent
        if not decision.topic_key:
            topic = re.sub(r"[^a-zA-Z0-9]+", "_", decision.title.lower()).strip("_")
            decision.topic_key = topic[:120] or "general_decision"
            if "topic_key" not in decision.inferred_fields:
                decision.inferred_fields.append("topic_key")

        validated.append(decision)

    return validated, warnings
