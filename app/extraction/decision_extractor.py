"""Structured decision extraction pipeline (LLM-backed with deterministic offline fallback)."""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.extraction.llm_client import LLMClient, LLMClientError
from app.extraction.prompts import EXTRACTION_SYSTEM_PROMPT, build_extraction_user_prompt
from app.extraction.validators import extract_json_object, validate_extracted_decisions
from app.ingestion.base import parse_date_string
from app.ingestion.processor import get_or_create_project
from app.models.db_models import (
    Alternative,
    Decision,
    DecisionRelationship,
    Document,
    DocumentChunk,
    Evidence,
)
from app.models.schemas import ExtractedDecisionSchema

logger = logging.getLogger(__name__)

VALID_STATUSES = {"proposed", "accepted", "rejected", "reconsidered", "superseded"}
VALID_REL_TYPES = {"INFLUENCED", "SUPERSEDED", "CONTRADICTS", "DEPENDS_ON", "RECONSIDERED"}

FIELD_PATTERN = re.compile(
    r"^(?:[-*]\s*)?\*{0,2}"
    r"(Decision ID|ID|Title|Decision|Statement|Date|Project|Topic|Status|"
    r"Rationale|Reasons?|Alternatives?(?:\s+Considered)?|Rejected(?:\s+Alternatives?)?|"
    r"Participants?|Constraints?|Assumptions?|Evidence|Supporting Evidence|"
    r"Supersedes|Reconsiders|Depends On|Influenced By|Contradicts)"
    r"\*{0,2}\s*:\s*(.*)$",
    re.IGNORECASE,
)


def _split_list(value: str) -> list[str]:
    if not value or value.strip().lower() in {"none", "n/a", "unavailable", "-"}:
        return []
    parts = re.split(r"\s*;\s*|\s*\|\s*", value.strip())
    if len(parts) == 1 and "," in value and len(value) < 220:
        parts = [p.strip() for p in value.split(",")]
    return [p.strip() for p in parts if p.strip() and p.strip().lower() not in {"none", "n/a"}]


def _parse_rejected_entry(raw: str) -> tuple[str, str]:
    """Parse entries like 'MongoDB (Relational data model was preferred)' or 'MongoDB - reason'."""
    text = raw.strip().lstrip("-* ").strip()
    m = re.match(r"^([^()\-—:]+?)\s*\((.+)\)\s*$", text)
    if m:
        reason = m.group(2).strip()
        return m.group(1).strip(), (reason if reason else "unavailable")
    for sep in (" — ", " - ", ": "):
        if sep in text:
            name, reason = text.split(sep, 1)
            return name.strip(), (reason.strip() if reason.strip() else "unavailable")
    return text, "unavailable"


def _normalize_status(raw: str) -> str:
    lower = raw.strip().lower()
    if "supersed" in lower or "revers" in lower or "replac" in lower:
        return "superseded"
    if "reconsider" in lower or "revisit" in lower or "under review" in lower:
        return "reconsidered"
    if "reject" in lower or "declin" in lower or "not approved" in lower:
        return "rejected"
    if "propos" in lower or "draft" in lower or "pending" in lower:
        return "proposed"
    return "accepted"


def _extract_rel_hints(key: str, val: str, raw_line: str) -> list[dict[str, Any]]:
    mapping = {
        "supersedes": "SUPERSEDED",
        "reconsiders": "RECONSIDERED",
        "depends on": "DEPENDS_ON",
        "influenced by": "INFLUENCED",
        "contradicts": "CONTRADICTS",
    }
    rel_type = mapping.get(key)
    if not rel_type:
        return []
    codes = re.findall(r"\bDEC[_-]\d+\b", val.upper())
    return [
        {"target_code": c.replace("-", "_"), "type": rel_type, "evidence": raw_line.strip()}
        for c in codes
    ]


def _extract_rule_based(document: Document, chunks: list[DocumentChunk]) -> list[dict[str, Any]]:
    """Deterministic parser for structured decision blocks and explicit decision prose."""
    results: list[dict[str, Any]] = []
    default_date = document.doc_date.isoformat() if document.doc_date else None
    default_project = document.project.name if document.project else None

    for chunk in chunks:
        lines = chunk.text.splitlines()
        block: dict[str, Any] = {}
        active_list_key: str | None = None
        block_lines: list[str] = []

        def _flush_block() -> None:
            nonlocal block, active_list_key, block_lines
            if not block.get("decision") and not block.get("statement"):
                block = {}
                active_list_key = None
                block_lines = []
                return
            statement = (block.get("decision") or block.get("statement") or "").strip()
            title = (block.get("title") or chunk.section or statement[:80]).strip()
            rej_items = []
            for raw_r in block.get("rejected", []):
                name, reason = _parse_rejected_entry(raw_r)
                if name:
                    rej_items.append({"name": name, "reason": reason, "is_inferred": False})
            alts = list(block.get("alternatives", []))
            for r in rej_items:
                if r["name"] not in alts:
                    alts.append(r["name"])

            evidence_quote = block.get("evidence") or "\n".join(block_lines[:4]).strip()
            explicit_fields = ["decision"]
            inferred_fields = []
            if block.get("rationale"):
                explicit_fields.append("rationale")
            if block.get("rejected"):
                explicit_fields.append("rejected_alternatives")
            if block.get("constraints"):
                explicit_fields.append("constraints")
            if block.get("assumptions"):
                explicit_fields.append("assumptions")
            if block.get("participants"):
                explicit_fields.append("participants")
            if not block.get("title"):
                inferred_fields.append("title")
            if not block.get("topic"):
                inferred_fields.append("topic_key")

            dec_date = parse_date_string(block.get("date")) if block.get("date") else document.doc_date
            rel_hints = block.get("relationship_hints", [])
            ref_codes = list({h["target_code"] for h in rel_hints})

            results.append(
                {
                    "decision_id": block.get("decision_id"),
                    "title": title[:390],
                    "decision": statement,
                    "date": dec_date.isoformat() if dec_date else default_date,
                    "project": block.get("project") or default_project,
                    "topic_key": block.get("topic"),
                    "rationale": block.get("rationale", []),
                    "alternatives": alts,
                    "rejected_alternatives": rej_items,
                    "participants": block.get("participants", []),
                    "constraints": block.get("constraints", []),
                    "assumptions": block.get("assumptions", []),
                    "status": _normalize_status(block.get("status", "accepted")),
                    "supporting_evidence": evidence_quote[:600],
                    "source_document": document.filename,
                    "source_page": chunk.page_number,
                    "source_section": chunk.section,
                    "explicit_fields": explicit_fields,
                    "inferred_fields": inferred_fields,
                    "confidence": 0.9 if block.get("decision_id") else 0.78,
                    "references_decision_codes": ref_codes,
                    "relationship_hints": rel_hints,
                }
            )
            block = {}
            active_list_key = None
            block_lines = []

        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            m = FIELD_PATTERN.match(stripped)
            if m:
                raw_key = m.group(1).lower().strip()
                val = m.group(2).strip()
                # Normalize keys
                if raw_key in {"decision id", "id"}:
                    if block.get("decision"):
                        _flush_block()
                    block["decision_id"] = val.upper().replace("-", "_") if val else None
                    active_list_key = None
                elif raw_key == "title":
                    if block.get("decision"):
                        _flush_block()
                    block["title"] = val
                    active_list_key = None
                elif raw_key in {"decision", "statement"}:
                    if block.get("decision"):
                        _flush_block()
                    block["decision"] = val
                    active_list_key = None
                elif raw_key == "date":
                    block["date"] = val
                    active_list_key = None
                elif raw_key == "project":
                    block["project"] = val
                    active_list_key = None
                elif raw_key == "topic":
                    block["topic"] = re.sub(r"[^a-zA-Z0-9]+", "_", val.lower()).strip("_")
                    active_list_key = None
                elif raw_key == "status":
                    block["status"] = val
                    active_list_key = None
                elif raw_key in {"rationale", "reason", "reasons"}:
                    items = _split_list(val)
                    block.setdefault("rationale", []).extend(items)
                    active_list_key = "rationale"
                elif raw_key.startswith("alternative"):
                    items = _split_list(val)
                    block.setdefault("alternatives", []).extend(items)
                    active_list_key = "alternatives"
                elif raw_key.startswith("rejected"):
                    items = _split_list(val)
                    block.setdefault("rejected", []).extend(items)
                    active_list_key = "rejected"
                elif raw_key.startswith("participant"):
                    items = _split_list(val)
                    block.setdefault("participants", []).extend(items)
                    active_list_key = "participants"
                elif raw_key.startswith("constraint"):
                    items = _split_list(val)
                    block.setdefault("constraints", []).extend(items)
                    active_list_key = "constraints"
                elif raw_key.startswith("assumption"):
                    items = _split_list(val)
                    block.setdefault("assumptions", []).extend(items)
                    active_list_key = "assumptions"
                elif raw_key in {"evidence", "supporting evidence"}:
                    block["evidence"] = val.strip('"')
                    active_list_key = None
                elif raw_key in {
                    "supersedes",
                    "reconsiders",
                    "depends on",
                    "influenced by",
                    "contradicts",
                }:
                    hints = _extract_rel_hints(raw_key, val, stripped)
                    block.setdefault("relationship_hints", []).extend(hints)
                    active_list_key = None
                block_lines.append(stripped)
            elif active_list_key and re.match(r"^[-*•]\s+", stripped):
                bullet_text = re.sub(r"^[-*•]\s+", "", stripped).strip()
                if bullet_text:
                    block.setdefault(active_list_key, []).append(bullet_text)
                    block_lines.append(stripped)
            elif block:
                block_lines.append(stripped)

        _flush_block()

    # Only run the unstructured prose fallback when no structured decision blocks
    # were extracted anywhere in the document (avoids turning duplicate Evidence lines
    # from multi-chunk PDFs/DOCX into spurious extra decision records).
    if not results:
        for chunk in chunks:
            results.extend(_extract_from_prose(document, chunk, default_date, default_project))

    # Deduplicate overlapping decisions extracted across adjacent chunk boundaries
    deduped: list[dict[str, Any]] = []
    seen_sigs: set[str] = set()
    for item in results:
        sig = (
            (item.get("decision_id") or "").lower()
            or re.sub(r"\s+", " ", item["decision"].lower())[:120]
        )
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        deduped.append(item)
    return deduped


def _extract_from_prose(
    document: Document,
    chunk: DocumentChunk,
    default_date: str | None,
    default_project: str | None,
) -> list[dict[str, Any]]:
    """Extract explicit decision sentences from unstructured meeting notes."""
    out: list[dict[str, Any]] = []
    sentences = re.split(r"(?<=[.!?])\s+|\n+", chunk.text)
    decision_cue = re.compile(
        r"\b(we decided to|team decided to|decided to|selected|adopted|approved|"
        r"reconsidered|superseded|replaced|rejected)\b",
        re.IGNORECASE,
    )
    for sent in sentences:
        s = sent.strip()
        if len(s) < 25 or not decision_cue.search(s):
            continue
        # Skip questions and pure headers
        if s.endswith("?") or s.startswith("#"):
            continue
        rationale: list[str] = []
        m_because = re.search(r"\b(?:because of|because|due to)\s+([^.;]+)", s, re.IGNORECASE)
        if m_because:
            rationale.append(m_because.group(1).strip())
        rejected: list[dict[str, Any]] = []
        m_instead = re.search(
            r"\b(?:instead of|over|rather than)\s+([A-Z][A-Za-z0-9._\-\s]{1,40}?)(?:\s+(?:because|due|since|as|for)\b|[.,;]|$)",
            s,
        )
        alts: list[str] = []
        if m_instead:
            alt_name = m_instead.group(1).strip()
            alts.append(alt_name)
            rejected.append(
                {
                    "name": alt_name,
                    "reason": rationale[0] if rationale else "unavailable",
                    "is_inferred": bool(rationale),
                }
            )
        status = _normalize_status(s) if re.search(r"\b(reconsider|supersed|reject|propos)", s, re.I) else "accepted"
        codes = [c.replace("-", "_") for c in re.findall(r"\bDEC[_-]\d+\b", s.upper())]
        rel_hints = []
        if codes:
            rtype = "SUPERSEDED" if status == "superseded" else "RECONSIDERED" if status == "reconsidered" else "INFLUENCED"
            rel_hints = [{"target_code": c, "type": rtype, "evidence": s} for c in codes]

        out.append(
            {
                "decision_id": None,
                "title": (chunk.section or s[:70]).strip(),
                "decision": s,
                "date": default_date,
                "project": default_project,
                "topic_key": None,
                "rationale": rationale,
                "alternatives": alts,
                "rejected_alternatives": rejected,
                "participants": [],
                "constraints": [],
                "assumptions": [],
                "status": status,
                "supporting_evidence": s,
                "source_document": document.filename,
                "source_page": chunk.page_number,
                "source_section": chunk.section,
                "explicit_fields": ["decision"] + (["rationale"] if rationale else []),
                "inferred_fields": ["title", "topic_key"],
                "confidence": 0.65,
                "references_decision_codes": codes,
                "relationship_hints": rel_hints,
            }
        )
    return out


def _next_decision_code(db: Session) -> str:
    """Generate the next sequential unique DEC_XXX code."""
    existing_codes = db.execute(select(Decision.decision_code)).scalars().all()
    max_num = 0
    for code in existing_codes:
        m = re.match(r"^DEC_(\d+)$", code)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"DEC_{max_num + 1:03d}"


def persist_extracted_decisions(
    db: Session,
    document: Document,
    validated: list[ExtractedDecisionSchema],
    *,
    extraction_method: str,
) -> list[Decision]:
    """Persist validated decisions, alternatives, evidence, and explicit relationships."""
    created: list[Decision] = []
    pending_rels: list[tuple[Decision, list[dict[str, Any]]]] = []

    for item in validated:
        code = item.decision_id
        if code:
            code = code.upper().replace("-", "_")
            exists = db.execute(
                select(Decision).where(Decision.decision_code == code)
            ).scalar_one_or_none()
            if exists:
                if exists.manually_edited:
                    continue
                code = _next_decision_code(db)
        else:
            code = _next_decision_code(db)

        project = (
            get_or_create_project(db, item.project)
            if item.project
            else document.project
        )

        provenance = {
            "explicit_fields": sorted(set(item.explicit_fields)),
            "inferred_fields": sorted(set(item.inferred_fields)),
            "rationale_status": "explicit" if item.rationale else "unavailable",
        }

        decision = Decision(
            decision_code=code,
            project_id=project.id if project else None,
            source_document_id=document.id,
            title=item.title,
            statement=item.decision,
            topic_key=item.topic_key,
            decision_date=item.date or document.doc_date,
            status=item.status if item.status in VALID_STATUSES else "accepted",
            rationale_json=item.rationale,
            rationale_available=bool(item.rationale),
            participants_json=item.participants,
            constraints_json=item.constraints,
            assumptions_json=item.assumptions,
            provenance_json=provenance,
            source_page=item.source_page,
            source_section=item.source_section,
            extraction_method=extraction_method,
            confidence=item.confidence,
            manually_edited=False,
        )
        db.add(decision)
        db.flush()

        # Store alternatives (rejected vs selected/other)
        rejected_map = {r.name.strip().lower(): r for r in item.rejected_alternatives}
        for alt_name in item.alternatives:
            key = alt_name.strip().lower()
            rej = rejected_map.get(key)
            if rej:
                reason_avail = rej.reason.strip().lower() != "unavailable"
                db.add(
                    Alternative(
                        decision_id=decision.id,
                        name=rej.name.strip(),
                        is_selected=False,
                        is_rejected=True,
                        rejection_reason=rej.reason if reason_avail else "unavailable",
                        reason_available=reason_avail,
                        is_inferred=rej.is_inferred,
                    )
                )
            else:
                db.add(
                    Alternative(
                        decision_id=decision.id,
                        name=alt_name.strip(),
                        is_selected=False,
                        is_rejected=False,
                        rejection_reason=None,
                        reason_available=False,
                        is_inferred=False,
                    )
                )

        if item.supporting_evidence:
            db.add(
                Evidence(
                    decision_id=decision.id,
                    document_id=document.id,
                    quote=item.supporting_evidence,
                    page_number=item.source_page,
                    section=item.source_section,
                    evidence_type="supporting",
                    is_explicit=True,
                    confidence=item.confidence,
                )
            )

        if item.relationship_hints:
            pending_rels.append((decision, item.relationship_hints))
        created.append(decision)

    db.flush()

    # Resolve explicit evidence-backed relationships (targets can be created earlier or in same doc)
    for source_dec, hints in pending_rels:
        for hint in hints:
            target_code = str(hint.get("target_code", "")).upper().replace("-", "_")
            rel_type = str(hint.get("type", "")).upper()
            if not target_code or rel_type not in VALID_REL_TYPES:
                continue
            target_dec = db.execute(
                select(Decision).where(Decision.decision_code == target_code)
            ).scalar_one_or_none()
            if not target_dec or target_dec.id == source_dec.id:
                continue
            dup = db.execute(
                select(DecisionRelationship).where(
                    DecisionRelationship.source_decision_id == source_dec.id,
                    DecisionRelationship.target_decision_id == target_dec.id,
                    DecisionRelationship.relationship_type == rel_type,
                )
            ).scalar_one_or_none()
            if dup:
                continue
            ev_text = str(hint.get("evidence", "")).strip() or f"Referenced in {document.filename}"
            db.add(
                DecisionRelationship(
                    source_decision_id=source_dec.id,
                    target_decision_id=target_dec.id,
                    relationship_type=rel_type,
                    evidence_text=ev_text,
                    source_document_id=document.id,
                    confidence=0.88 if hint.get("evidence") else 0.65,
                    requires_verification=not bool(hint.get("evidence")),
                    verified_by_user=False,
                )
            )

    return created


def extract_decisions_for_document(
    db: Session,
    document_id: int,
    *,
    llm_client: LLMClient | None = None,
    reprocess: bool = False,
) -> tuple[list[Decision], list[str]]:
    """Run decision extraction on an ingested document and save structured outputs."""
    document = db.get(Document, document_id)
    if not document:
        raise ValueError(f"Document {document_id} not found.")

    if reprocess:
        existing_auto = db.execute(
            select(Decision).where(
                Decision.source_document_id == document.id,
                Decision.manually_edited.is_(False),
            )
        ).scalars().all()
        for d in existing_auto:
            db.delete(d)
        db.flush()

    chunks = db.execute(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document.id)
        .order_by(DocumentChunk.chunk_index)
    ).scalars().all()

    client = llm_client or LLMClient()
    warnings: list[str] = []
    extraction_method = "rule_based"
    raw_payload: dict[str, Any] = {"decisions": []}

    if client.is_llm_configured:
        try:
            prompt = build_extraction_user_prompt(
                filename=document.filename,
                document_text=document.raw_text,
                default_project=document.project.name if document.project else None,
                default_date=document.doc_date.isoformat() if document.doc_date else None,
            )
            response_text = client.complete(
                EXTRACTION_SYSTEM_PROMPT,
                prompt,
                json_mode=True,
            )
            raw_payload = extract_json_object(response_text)
            extraction_method = f"llm:{client.active_provider_label}"
        except (LLMClientError, ValueError) as exc:
            logger.warning("LLM extraction failed (%s); falling back to rule_based.", exc)
            warnings.append(f"LLM extraction unavailable ({exc}); used rule-based fallback.")
            raw_payload = {"decisions": _extract_rule_based(document, chunks)}
            extraction_method = "rule_based_fallback"
    else:
        raw_payload = {"decisions": _extract_rule_based(document, chunks)}

    try:
        validated, val_warnings = validate_extracted_decisions(
            raw_payload,
            document.raw_text,
            default_filename=document.filename,
        )
        warnings.extend(val_warnings)
        created = persist_extracted_decisions(
            db, document, validated, extraction_method=extraction_method
        )
        document.extraction_status = "extracted"
        document.extraction_error = None
        db.commit()
        return created, warnings
    except Exception as exc:
        db.rollback()
        doc_reload = db.get(Document, document_id)
        if doc_reload:
            doc_reload.extraction_status = "failed"
            doc_reload.extraction_error = str(exc)
            db.commit()
        raise
