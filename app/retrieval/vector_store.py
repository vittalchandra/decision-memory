"""Qdrant vector store supporting remote server, local on-disk, and in-memory modes."""

from __future__ import annotations

from datetime import date
import logging
from pathlib import Path
from typing import Any
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
    Range,
    VectorParams,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.db_models import Document, DocumentChunk
from app.retrieval.embeddings import EmbeddingService, get_embedding_service

logger = logging.getLogger(__name__)


def _date_to_ordinal(value: date | None) -> int | None:
    return value.toordinal() if value else None


class VectorStore:
    """Wrapper over QdrantClient managing document chunk embeddings and filtered search."""

    def __init__(
        self,
        *,
        mode: str | None = None,
        path: str | None = None,
        url: str | None = None,
        api_key: str | None = None,
        collection_name: str | None = None,
        embedding_service: EmbeddingService | None = None,
    ) -> None:
        settings = get_settings()
        self.mode = mode or settings.qdrant_mode
        self.collection_name = collection_name or settings.qdrant_collection
        self.embeddings = embedding_service or get_embedding_service()

        if self.mode == "memory":
            self.client = QdrantClient(location=":memory:")
        elif self.mode == "remote":
            self.client = QdrantClient(
                url=url or settings.qdrant_url,
                api_key=(api_key if api_key is not None else settings.qdrant_api_key) or None,
            )
        else:
            storage_path = Path(path or settings.qdrant_path)
            storage_path.mkdir(parents=True, exist_ok=True)
            self.client = QdrantClient(path=str(storage_path))

        self._ensure_collection()

    def _ensure_collection(self) -> None:
        existing = {c.name for c in self.client.get_collections().collections}
        if self.collection_name in existing:
            return
        self.client.create_collection(
            collection_name=self.collection_name,
            vectors_config=VectorParams(
                size=self.embeddings.dimension,
                distance=Distance.COSINE,
            ),
        )
        logger.info(
            "Created Qdrant collection '%s' (mode=%s, dim=%d)",
            self.collection_name,
            self.mode,
            self.embeddings.dimension,
        )

    def count(self) -> int:
        info = self.client.get_collection(self.collection_name)
        return int(info.points_count or 0)

    def index_document_chunks(self, db: Session, document_id: int) -> int:
        """Embed all chunks for a document and upsert them into Qdrant."""
        document = db.get(Document, document_id)
        if not document:
            raise ValueError(f"Document {document_id} not found.")
        chunks = db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index)
        ).scalars().all()
        if not chunks:
            return 0

        vectors = self.embeddings.embed_texts([c.text for c in chunks])
        project_name = document.project.name if document.project else None
        date_ordinal = _date_to_ordinal(document.doc_date)

        points: list[PointStruct] = []
        for chunk, vec in zip(chunks, vectors):
            point_id = chunk.qdrant_point_id or str(
                uuid.uuid5(uuid.NAMESPACE_DNS, f"dm-chunk-{document.id}-{chunk.chunk_index}")
            )
            chunk.qdrant_point_id = point_id
            payload: dict[str, Any] = {
                "chunk_id": chunk.id,
                "document_id": document.id,
                "filename": document.filename,
                "title": document.title or document.filename,
                "project": project_name,
                "doc_type": document.doc_type,
                "doc_date": document.doc_date.isoformat() if document.doc_date else None,
                "doc_date_ordinal": date_ordinal,
                "page_number": chunk.page_number,
                "section": chunk.section,
                "text": chunk.text,
            }
            points.append(PointStruct(id=point_id, vector=vec.tolist(), payload=payload))

        self.client.upsert(collection_name=self.collection_name, points=points)
        db.commit()
        logger.info("Indexed %d chunks for document id=%s into Qdrant", len(points), document_id)
        return len(points)

    def delete_document_vectors(self, document_id: int) -> None:
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=Filter(
                must=[FieldCondition(key="document_id", match=MatchValue(value=document_id))]
            ),
        )

    def search(
        self,
        query: str,
        *,
        top_k: int = 8,
        project: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[dict[str, Any]]:
        """Run cosine similarity search with optional project and date payload filters."""
        must_conditions: list[FieldCondition] = []
        if project:
            must_conditions.append(
                FieldCondition(key="project", match=MatchValue(value=project))
            )
        if date_from or date_to:
            range_kwargs: dict[str, int] = {}
            if date_from:
                range_kwargs["gte"] = date_from.toordinal()
            if date_to:
                range_kwargs["lte"] = date_to.toordinal()
            must_conditions.append(
                FieldCondition(key="doc_date_ordinal", range=Range(**range_kwargs))
            )

        qdrant_filter = Filter(must=must_conditions) if must_conditions else None
        query_vec = self.embeddings.embed_query(query)

        if hasattr(self.client, "query_points"):
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=query_vec,
                query_filter=qdrant_filter,
                limit=top_k,
                with_payload=True,
            )
            hits = response.points
        else:
            hits = self.client.search(
                collection_name=self.collection_name,
                query_vector=query_vec,
                query_filter=qdrant_filter,
                limit=top_k,
                with_payload=True,
            )

        results: list[dict[str, Any]] = []
        for hit in hits:
            payload = dict(hit.payload or {})
            results.append(
                {
                    "chunk_id": payload.get("chunk_id"),
                    "document_id": payload.get("document_id"),
                    "filename": payload.get("filename"),
                    "title": payload.get("title"),
                    "project": payload.get("project"),
                    "doc_type": payload.get("doc_type"),
                    "doc_date": payload.get("doc_date"),
                    "page_number": payload.get("page_number"),
                    "section": payload.get("section"),
                    "text": payload.get("text", ""),
                    "score": float(hit.score),
                }
            )
        return results

    def rebuild_from_db(self, db: Session) -> int:
        """Index all existing documents in the database into Qdrant."""
        doc_ids = db.execute(select(Document.id)).scalars().all()
        total = 0
        for doc_id in doc_ids:
            total += self.index_document_chunks(db, doc_id)
        return total


_default_store: VectorStore | None = None


def get_vector_store() -> VectorStore:
    global _default_store
    if _default_store is None:
        _default_store = VectorStore()
    return _default_store


def reset_vector_store() -> None:
    global _default_store
    _default_store = None
