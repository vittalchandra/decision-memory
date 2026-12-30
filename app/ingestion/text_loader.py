"""TXT and Markdown loader preserving YAML frontmatter and heading structure."""

from __future__ import annotations

from pathlib import Path
import re

from app.ingestion.base import (
    ParsedDocument,
    ParsedSection,
    infer_doc_type,
    parse_date_string,
)


def _parse_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    """Parse lightweight YAML-style frontmatter (`--- ... ---`) without extra deps."""
    if not raw.startswith("---"):
        return {}, raw
    parts = raw.split("---", 2)
    if len(parts) < 3:
        return {}, raw
    meta_block, body = parts[1], parts[2].lstrip("\r\n")
    metadata: dict[str, str] = {}
    for line in meta_block.splitlines():
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        metadata[key.strip().lower()] = val.strip().strip('"').strip("'")
    return metadata, body


def load_text(file_path: Path) -> ParsedDocument:
    """Load TXT or Markdown files with frontmatter, heading, and date extraction."""
    raw = file_path.read_text(encoding="utf-8", errors="replace")
    fmt = "md" if file_path.suffix.lower() in {".md", ".markdown"} else "txt"
    frontmatter, body = _parse_frontmatter(raw)

    sections: list[ParsedSection] = []
    current_heading: str | None = frontmatter.get("title")
    buffer: list[str] = []
    page_num = 1

    def _flush() -> None:
        nonlocal buffer
        text = "\n".join(buffer).strip()
        if text:
            sections.append(
                ParsedSection(text=text, page_number=page_num, section=current_heading)
            )
            buffer = []

    for line in body.splitlines():
        # Support explicit form-feed page breaks if present
        if "\f" in line:
            parts = line.split("\f")
            buffer.append(parts[0])
            _flush()
            page_num += 1
            if len(parts) > 1 and parts[1].strip():
                buffer.append(parts[1])
            continue

        heading_match = re.match(r"^(#{1,4})\s+(.+?)\s*$", line)
        if heading_match:
            _flush()
            current_heading = heading_match.group(2).strip()
            buffer.append(line)
        else:
            buffer.append(line)

    _flush()

    full_text = "\n\n".join(s.text for s in sections)
    doc_date = (
        parse_date_string(frontmatter.get("date"))
        or parse_date_string(file_path.stem)
    )
    if not doc_date:
        m = re.search(r"(?im)^date\s*:\s*(.+)$", full_text[:1000])
        if m:
            doc_date = parse_date_string(m.group(1))

    project = frontmatter.get("project")
    if not project:
        mp = re.search(r"(?im)^project\s*:\s*(.+)$", full_text[:1000])
        if mp:
            project = mp.group(1).strip()

    title = frontmatter.get("title")
    if not title and sections:
        first_line = re.sub(r"^#+\s*", "", sections[0].text.splitlines()[0]).strip()
        if first_line and len(first_line) <= 140:
            title = first_line

    doc_type = frontmatter.get("type") or infer_doc_type(file_path.name, full_text)

    return ParsedDocument(
        filename=file_path.name,
        file_format=fmt,
        title=title,
        author=frontmatter.get("author"),
        doc_date=doc_date,
        doc_type=doc_type,
        project=project,
        page_count=max(page_num, 1),
        sections=sections,
        metadata=frontmatter,
    )
