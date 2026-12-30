"""Shared data structures and metadata helpers for document ingestion."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

MONTH_MAP = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}


@dataclass
class ParsedSection:
    text: str
    page_number: int | None = None
    section: str | None = None


@dataclass
class ParsedDocument:
    filename: str
    file_format: str
    title: str | None = None
    author: str | None = None
    doc_date: date | None = None
    doc_type: str | None = None
    project: str | None = None
    page_count: int = 1
    sections: list[ParsedSection] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def raw_text(self) -> str:
        return "\n\n".join(s.text.strip() for s in self.sections if s.text.strip())


def parse_date_string(value: str | None) -> date | None:
    """Parse common ISO and natural-language organizational document dates."""
    if not value:
        return None
    text = value.strip()

    # ISO: YYYY-MM-DD or YYYY_MM_DD (also works when surrounded by underscores in filenames)
    m = re.search(r"(?<!\d)(20\d{2})[-_/](\d{1,2})[-_/](\d{1,2})(?!\d)", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    # PDF metadata format: D:YYYYMMDD...
    m = re.search(r"D:(20\d{2})(\d{2})(\d{2})", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    # DD Month YYYY (e.g., 12 January 2026)
    m = re.search(r"\b(\d{1,2})\s+([A-Za-z]+),?\s+(20\d{2})\b", text)
    if m and m.group(2).lower() in MONTH_MAP:
        try:
            return date(int(m.group(3)), MONTH_MAP[m.group(2).lower()], int(m.group(1)))
        except ValueError:
            pass

    # Month DD, YYYY (e.g., January 12, 2026)
    m = re.search(r"\b([A-Za-z]+)\s+(\d{1,2}),?\s+(20\d{2})\b", text)
    if m and m.group(1).lower() in MONTH_MAP:
        try:
            return date(int(m.group(3)), MONTH_MAP[m.group(1).lower()], int(m.group(2)))
        except ValueError:
            pass

    return None


def infer_doc_type(filename: str, text: str) -> str:
    """Infer document category from filename or opening lines."""
    lower = f"{filename} {text[:400]}".lower()
    if any(k in lower for k in ("meeting", "minutes", "standup", "sync")):
        return "meeting_minutes"
    if any(k in lower for k in ("adr", "architecture decision", "change record", "dcr")):
        return "decision_record"
    if any(k in lower for k in ("rfc", "design", "technical spec", "tdd")):
        return "technical_design"
    if any(k in lower for k in ("review", "retrospective", "postmortem", "report", "audit")):
        return "review_report"
    if any(k in lower for k in ("email", "thread", "memo")):
        return "email_memo"
    return "general"


def slugify(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    return cleaned or "default-project"
