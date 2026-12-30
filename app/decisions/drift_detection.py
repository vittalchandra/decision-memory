"""Decision Drift Detection: flags potential changes in assumptions for human review.

IMPORTANT: Never auto-reverses decisions. Drift alerts are strictly advisory.
"""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.db_models import (
    Decision,
    Document,
    DocumentChunk,
    DriftAlert,
    UserFeedback,
)
from app.models.schemas import DriftAlertOut
from app.retrieval.hybrid_search import content_tokens

DRIFT_SIGNAL_TERMS = {
    "exceed", "exceeded", "exceeding", "grew", "grown", "growth", "surged",
    "spike", "spiked", "doubled", "tripled", "10x", "5x", "bottleneck",
    "outgrown", "deprecated", "deprecating", "eol", "breach", "breached",
    "violation", "degraded", "amplification", "increased", "saturation",
    "exhausted", "overwhelmed", "no longer", "changed", "shift", "reconsider",
}

MULTIPLIERS = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000, "gb": 1, "tb": 1000}


def _extract_scaled_numbers(text: str) -> list[tuple[float, str]]:
    """Extract numeric quantities with unit/scale suffixes (e.g., 150k, 2.5M, 420 ms)."""
    out: list[tuple[float, str]] = []
    for m in re.finditer(r"\b(\d+(?:,\d{3})*(?:\.\d+)?)\s*([kKmMbB]|GB|TB|ms|qps|rps|x)?\b", text):
        raw_num = m.group(1).replace(",", "")
        unit = (m.group(2) or "").lower()
        try:
            val = float(raw_num)
        except ValueError:
            continue
        if unit in {"k", "m", "b"}:
            val *= MULTIPLIERS[unit]
            norm_unit = "count"
        elif unit in {"gb", "tb"}:
            val *= MULTIPLIERS[unit]
            norm_unit = "storage_gb"
        elif unit == "ms":
            norm_unit = "latency_ms"
        elif unit in {"qps", "rps"}:
            norm_unit = "throughput"
        else:
            if val < 10 or (2020 <= val <= 2035):  # skip years & tiny indices
                continue
            norm_unit = "count"
        out.append((val, norm_unit))
    return out


def _shared_topic_terms(text_a: str, text_b: str) -> set[str]:
    generic = {
        "daily", "monthly", "yearly", "system", "service", "stays", "below",
        "under", "above", "team", "data", "volume", "level", "limit", "within",
        "current", "expected", "remains", "project", "phase", "year",
    }
    toks_a = {t for t in content_tokens(text_a) if t not in generic and len(t) >= 4}
    toks_b = {t for t in content_tokens(text_b) if t not in generic and len(t) >= 4}
    return toks_a & toks_b


def detect_decision_drift(db: Session, *, decision_id: int | None = None) -> list[DriftAlertOut]:
    """Scan newer document chunks against recorded assumptions/constraints of decisions."""
    stmt = select(Decision).options(
        selectinload(Decision.project), selectinload(Decision.source_document)
    )
    if decision_id is not None:
        stmt = stmt.where(Decision.id == decision_id)
    decisions = db.execute(stmt).scalars().unique().all()

    chunks_rows = db.execute(
        select(DocumentChunk, Document)
        .join(Document, DocumentChunk.document_id == Document.id)
    ).all()

    created_alerts: list[DriftAlert] = []

    for dec in decisions:
        assumptions = list(dec.assumptions_json or []) + list(dec.constraints_json or [])
        if not assumptions or not dec.decision_date:
            continue

        dec_context = f"{dec.title} {dec.statement} {dec.topic_key or ''}"

        for assumption in assumptions:
            assumption_nums = _extract_scaled_numbers(assumption)
            for chunk, doc in chunks_rows:
                # Must be from a DIFFERENT, LATER document (and same project when both known)
                if doc.id == dec.source_document_id:
                    continue
                if not doc.doc_date or doc.doc_date <= dec.decision_date:
                    continue
                if dec.project_id and doc.project_id and dec.project_id != doc.project_id:
                    continue

                chunk_text = chunk.text
                chunk_lower = chunk_text.lower()
                # Check signal cues
                matched_cues = [
                    cue for cue in DRIFT_SIGNAL_TERMS if cue in chunk_lower
                ]
                if not matched_cues:
                    continue

                # Require domain overlap between assumption/decision and chunk
                overlap = _shared_topic_terms(f"{assumption} {dec_context}", chunk_text)
                if len(overlap) < 2:
                    continue

                # Strong quantitative check when both assumption and newer text state scaled numbers
                numeric_exceeded = False
                quant_note = ""
                if assumption_nums:
                    chunk_nums = _extract_scaled_numbers(chunk_text)
                    for a_val, a_unit in assumption_nums:
                        for c_val, c_unit in chunk_nums:
                            if a_unit == c_unit and c_val >= a_val * 1.5:
                                numeric_exceeded = True
                                quant_note = (
                                    f"Observed value ({c_val:,.0f}) is {c_val / a_val:.1f}x "
                                    f"the original threshold ({a_val:,.0f})."
                                )
                                break
                        if numeric_exceeded:
                            break

                # Filter out weak matches without numeric exceedance unless >=3 terms + strong cue
                strong_cues = {
                    "exceeded", "grew", "grown", "surged", "outgrown", "deprecated",
                    "breached", "amplification", "no longer", "bottleneck", "doubled", "tripled",
                }
                has_strong_cue = any(c in strong_cues for c in matched_cues)
                if not numeric_exceeded and not (has_strong_cue and len(overlap) >= 2):
                    continue

                # Pick the most informative sentence as supporting quote
                sentences = re.split(r"(?<=[.!?])\s+|\n+", chunk_text)
                best_sent = max(
                    sentences,
                    key=lambda s: (
                        2 * sum(1 for c in matched_cues if c in s.lower())
                        + len(_shared_topic_terms(assumption, s))
                    ),
                    default=chunk_text[:300],
                ).strip()

                # Deduplicate identical decision + trigger document + assumption alerts
                existing = db.execute(
                    select(DriftAlert).where(
                        DriftAlert.decision_id == dec.id,
                        DriftAlert.trigger_document_id == doc.id,
                        DriftAlert.original_assumption == assumption,
                    )
                ).scalar_one_or_none()
                if existing:
                    continue

                severity = "high" if numeric_exceeded else "medium"
                confidence = min(
                    0.95,
                    0.55
                    + (0.25 if numeric_exceeded else 0.0)
                    + min(0.15, 0.04 * len(overlap)),
                )
                reason_parts = [
                    f"Newer document ({doc.filename}, {doc.doc_date.isoformat()}) mentions "
                    f"shift indicators ({', '.join(sorted(set(matched_cues))[:4])}) "
                    f"on overlapping terms ({', '.join(sorted(overlap)[:5])})."
                ]
                if quant_note:
                    reason_parts.append(quant_note)
                reason_parts.append("Recommended for human review; original decision is NOT auto-reversed.")

                alert = DriftAlert(
                    decision_id=dec.id,
                    trigger_document_id=doc.id,
                    original_assumption=assumption,
                    new_information=best_sent[:500],
                    reason=" ".join(reason_parts),
                    supporting_quote=best_sent[:500],
                    supporting_page=chunk.page_number,
                    severity=severity,
                    confidence=round(confidence, 3),
                    status="open",
                )
                db.add(alert)
                created_alerts.append(alert)

    db.commit()
    return [serialize_drift_alert(db, a) for a in created_alerts]


def serialize_drift_alert(db: Session, alert: DriftAlert) -> DriftAlertOut:
    dec = db.get(Decision, alert.decision_id)
    doc = db.get(Document, alert.trigger_document_id) if alert.trigger_document_id else None
    return DriftAlertOut(
        id=alert.id,
        decision_id=alert.decision_id,
        decision_code=dec.decision_code if dec else None,
        decision_title=dec.title if dec else None,
        project_name=dec.project.name if dec and dec.project else None,
        trigger_document_id=alert.trigger_document_id,
        trigger_document_name=doc.filename if doc else None,
        original_assumption=alert.original_assumption,
        new_information=alert.new_information,
        reason=alert.reason,
        supporting_quote=alert.supporting_quote,
        supporting_page=alert.supporting_page,
        severity=alert.severity,  # type: ignore[arg-type]
        confidence=float(alert.confidence),
        status=alert.status,  # type: ignore[arg-type]
        created_at=alert.created_at,
        reviewed_at=alert.reviewed_at,
    )


def list_drift_alerts(
    db: Session, *, status: str | None = None, project: str | None = None
) -> list[DriftAlertOut]:
    stmt = select(DriftAlert).order_by(DriftAlert.created_at.desc(), DriftAlert.id.desc())
    if status:
        stmt = stmt.where(DriftAlert.status == status)
    alerts = db.execute(stmt).scalars().all()
    out = [serialize_drift_alert(db, a) for a in alerts]
    if project:
        out = [a for a in out if a.project_name == project]
    return out


def review_drift_alert(
    db: Session, alert_id: int, *, status: str, comment: str | None = None
) -> DriftAlertOut:
    alert = db.get(DriftAlert, alert_id)
    if not alert:
        raise ValueError(f"Drift alert {alert_id} not found.")
    alert.status = status
    alert.reviewed_at = datetime.now(timezone.utc)
    db.add(
        UserFeedback(
            entity_type="drift_alert",
            entity_id=alert.id,
            feedback_type="review",
            comment=comment or f"Marked drift alert as {status}",
            payload_json={"status": status},
        )
    )
    db.commit()
    db.refresh(alert)
    return serialize_drift_alert(db, alert)
