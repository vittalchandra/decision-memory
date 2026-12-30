"""PDF document loader built on PyMuPDF (pymupdf)."""

from __future__ import annotations

from pathlib import Path
import re

import pymupdf

from app.ingestion.base import (
    ParsedDocument,
    ParsedSection,
    infer_doc_type,
    parse_date_string,
)


def _detect_page_headings(page: pymupdf.Page) -> list[tuple[str, bool]]:
    """Extract ordered text blocks tagged as heading or body via font-size heuristic."""
    data = page.get_text("dict")
    sizes: list[float] = []
    blocks: list[tuple[str, float]] = []

    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        lines_text: list[str] = []
        max_size = 0.0
        for line in block.get("lines", []):
            spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
            if not spans:
                continue
            line_str = "".join(s["text"] for s in spans).strip()
            line_max = max(float(s.get("size", 10.0)) for s in spans)
            lines_text.append(line_str)
            max_size = max(max_size, line_max)
            sizes.append(line_max)
        joined = "\n".join(lines_text).strip()
        if joined:
            blocks.append((joined, max_size))

    if not blocks:
        return []

    sorted_sizes = sorted(sizes)
    median_size = sorted_sizes[len(sorted_sizes) // 2] if sorted_sizes else 10.0

    tagged: list[tuple[str, bool]] = []
    for text, size in blocks:
        is_heading = (
            size >= median_size + 1.5
            and len(text) <= 140
            and "\n" not in text
        )
        tagged.append((text, is_heading))
    return tagged


def load_pdf(file_path: Path) -> ParsedDocument:
    """Extract structured page- and heading-preserving text from a PDF file."""
    doc = pymupdf.open(str(file_path))
    try:
        meta = doc.metadata or {}
        sections: list[ParsedSection] = []
        current_heading: str | None = None

        for page_idx in range(len(doc)):
            page = doc[page_idx]
            page_num = page_idx + 1
            tagged_blocks = _detect_page_headings(page)

            if not tagged_blocks:
                fallback = page.get_text("text").strip()
                if fallback:
                    sections.append(
                        ParsedSection(text=fallback, page_number=page_num, section=current_heading)
                    )
                continue

            buffer: list[str] = []
            for block_text, is_heading in tagged_blocks:
                if is_heading:
                    if buffer:
                        sections.append(
                            ParsedSection(
                                text="\n".join(buffer).strip(),
                                page_number=page_num,
                                section=current_heading,
                            )
                        )
                        buffer = []
                    current_heading = block_text
                    buffer.append(block_text)
                else:
                    buffer.append(block_text)
            if buffer:
                sections.append(
                    ParsedSection(
                        text="\n".join(buffer).strip(),
                        page_number=page_num,
                        section=current_heading,
                    )
                )

        full_text = "\n\n".join(s.text for s in sections)
        doc_date = None
        m = re.search(r"(?im)^date\s*:\s*(.+)$", full_text[:1000])
        if m:
            doc_date = parse_date_string(m.group(1))
        if not doc_date:
            doc_date = parse_date_string(file_path.stem)
        if not doc_date:
            doc_date = parse_date_string(meta.get("creationDate"))

        project = None
        mp = re.search(r"(?im)^project\s*:\s*(.+)$", full_text[:1000])
        if mp:
            project = mp.group(1).strip()

        title = (meta.get("title") or "").strip() or None
        if not title and sections:
            first_line = sections[0].text.splitlines()[0].strip()
            if len(first_line) <= 140:
                title = first_line

        return ParsedDocument(
            filename=file_path.name,
            file_format="pdf",
            title=title,
            author=(meta.get("author") or "").strip() or None,
            doc_date=doc_date,
            doc_type=infer_doc_type(file_path.name, full_text),
            project=project,
            page_count=max(len(doc), 1),
            sections=sections,
            metadata={k: str(v) for k, v in meta.items() if v},
        )
    finally:
        doc.close()
