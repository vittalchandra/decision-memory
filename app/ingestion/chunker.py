"""Section- and page-aware text chunker with sliding overlap."""

from __future__ import annotations

from dataclasses import dataclass

from app.ingestion.base import ParsedDocument


@dataclass
class TextChunk:
    chunk_index: int
    text: str
    page_number: int | None
    section: str | None
    token_estimate: int


def chunk_document(
    parsed: ParsedDocument,
    chunk_size: int = 900,
    chunk_overlap: int = 150,
) -> list[TextChunk]:
    """Split parsed document sections into overlapping chunks preserving citations."""
    chunks: list[TextChunk] = []
    idx = 0
    step = max(chunk_size - chunk_overlap, 100)

    for sec in parsed.sections:
        text = sec.text.strip()
        if not text:
            continue
        if len(text) <= chunk_size:
            chunks.append(
                TextChunk(
                    chunk_index=idx,
                    text=text,
                    page_number=sec.page_number,
                    section=sec.section,
                    token_estimate=max(len(text) // 4, 1),
                )
            )
            idx += 1
            continue

        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            # Snap to natural paragraph or sentence boundary when possible
            if end < len(text):
                boundary = max(
                    text.rfind("\n\n", start, end),
                    text.rfind(". ", start + chunk_size // 2, end),
                    text.rfind("\n", start + chunk_size // 2, end),
                )
                if boundary > start:
                    end = boundary + 1

            piece = text[start:end].strip()
            if piece:
                chunks.append(
                    TextChunk(
                        chunk_index=idx,
                        text=piece,
                        page_number=sec.page_number,
                        section=sec.section,
                        token_estimate=max(len(piece) // 4, 1),
                    )
                )
                idx += 1

            if end >= len(text):
                break
            start = max(end - chunk_overlap, start + step // 2)

    return chunks
