"""DOCX document loader built on python-docx."""

from __future__ import annotations

from pathlib import Path
import re

from docx import Document as DocxDocument

from app.ingestion.base import (
    ParsedDocument,
    ParsedSection,
    infer_doc_type,
    parse_date_string,
)


def load_docx(file_path: Path) -> ParsedDocument:
    """Extract headings, paragraphs, tables, and core properties from a DOCX file."""
    doc = DocxDocument(str(file_path))
    props = doc.core_properties

    sections: list[ParsedSection] = []
    current_section: str | None = None
    buffer: list[str] = []
    approx_page = 1
    chars_on_page = 0

    def _flush() -> None:
        nonlocal buffer
        if buffer:
            sections.append(
                ParsedSection(
                    text="\n".join(buffer).strip(),
                    page_number=approx_page,
                    section=current_section,
                )
            )
            buffer = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style_name = (para.style.name if para.style else "") or ""
        is_heading = style_name.lower().startswith("heading") or style_name.lower() == "title"
        if is_heading:
            _flush()
            current_section = text
        buffer.append(text)
        chars_on_page += len(text)
        if chars_on_page >= 2800:
            _flush()
            approx_page += 1
            chars_on_page = 0

    _flush()

    # Extract table rows in markdown-like format so decision matrices are preserved
    for idx, table in enumerate(doc.tables, start=1):
        rows: list[str] = []
        for row in table.rows:
            cells = [c.text.replace("\n", " ").strip() for c in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            sections.append(
                ParsedSection(
                    text="\n".join(rows),
                    page_number=approx_page,
                    section=current_section or f"Table {idx}",
                )
            )

    full_text = "\n\n".join(s.text for s in sections)
    doc_date = None
    # Prefer explicit document text Date: header over file creation timestamp
    m_date = re.search(r"(?im)^date\s*:\s*(.+)$", full_text[:1000])
    if m_date:
        doc_date = parse_date_string(m_date.group(1))
    if not doc_date:
        doc_date = parse_date_string(file_path.stem)
    if not doc_date and props.created:
        doc_date = props.created.date()

    project = None
    mp = re.search(r"(?im)^project\s*:\s*(.+)$", full_text[:1000])
    if mp:
        project = mp.group(1).strip()

    title = (props.title or "").strip() or None
    if not title and sections:
        first_line = sections[0].text.splitlines()[0].strip()
        if len(first_line) <= 140:
            title = first_line

    metadata = {
        "author": props.author or "",
        "subject": props.subject or "",
        "keywords": props.keywords or "",
        "created": props.created.isoformat() if props.created else "",
    }
    metadata = {k: v for k, v in metadata.items() if v}

    return ParsedDocument(
        filename=file_path.name,
        file_format="docx",
        title=title,
        author=(props.author or "").strip() or None,
        doc_date=doc_date,
        doc_type=infer_doc_type(file_path.name, full_text),
        project=project,
        page_count=max(approx_page, 1),
        sections=sections,
        metadata=metadata,
    )
