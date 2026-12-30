"""Sentence Transformers embedding service with device auto-detection."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import Sequence

import numpy as np

from app.config import get_settings

logger = logging.getLogger(__name__)


def _resolve_device(requested: str) -> str:
    if requested != "auto":
        return requested
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"


def _hash_embed(texts: Sequence[str], dim: int = 384) -> np.ndarray:
    """Deterministic bag-of-n-grams hashing vector (used ONLY when explicitly requested)."""
    matrix = np.zeros((len(texts), dim), dtype=np.float32)
    for row_idx, text in enumerate(texts):
        tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
        bigrams = [f"{tokens[i]}_{tokens[i+1]}" for i in range(len(tokens) - 1)]
        for tok in tokens + bigrams:
            h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).hexdigest(), 16)
            bucket = h % dim
            sign = 1.0 if ((h >> 16) & 1) == 0 else -1.0
            matrix[row_idx, bucket] += sign
        norm = math.sqrt(float(np.dot(matrix[row_idx], matrix[row_idx])))
        if norm > 0:
            matrix[row_idx] /= norm
    return matrix


class EmbeddingService:
    """Lazy-loading wrapper around Sentence Transformers."""

    def __init__(
        self,
        model_name: str | None = None,
        device: str | None = None,
        *,
        use_hashing_fallback: bool = False,
    ) -> None:
        settings = get_settings()
        self.model_name = model_name or settings.embedding_model
        self.requested_device = device or settings.embedding_device
        self.use_hashing_fallback = use_hashing_fallback
        self._model = None
        self._dim: int = 384
        self._backend_name: str = "uninitialized"

    @property
    def dimension(self) -> int:
        if not self.use_hashing_fallback and self._model is None:
            self._load_model()
        return self._dim

    @property
    def backend_name(self) -> str:
        if self.use_hashing_fallback:
            return "hashing_test_fallback"
        if self._model is None:
            self._load_model()
        return self._backend_name

    def _load_model(self) -> None:
        if self._model is not None or self.use_hashing_fallback:
            return
        try:
            from sentence_transformers import SentenceTransformer

            device = _resolve_device(self.requested_device)
            logger.info("Loading embedding model '%s' on device '%s'", self.model_name, device)
            try:
                self._model = SentenceTransformer(
                    self.model_name, device=device, local_files_only=True
                )
            except Exception:
                self._model = SentenceTransformer(self.model_name, device=device)
            dim_fn = getattr(self._model, "get_embedding_dimension", None) or getattr(
                self._model, "get_sentence_embedding_dimension"
            )
            dim = dim_fn()
            self._dim = int(dim) if dim else 384
            self._backend_name = f"sentence-transformers:{self.model_name} ({device})"
        except Exception as exc:
            logger.warning(
                "Could not load SentenceTransformer '%s' (%s); switching to hashing fallback.",
                self.model_name,
                exc,
            )
            self.use_hashing_fallback = True
            self._dim = 384
            self._backend_name = "hashing_offline_fallback"

    def embed_texts(self, texts: Sequence[str], batch_size: int = 32) -> np.ndarray:
        """Return L2-normalized float32 embeddings with shape (N, dim)."""
        if not texts:
            return np.zeros((0, self._dim), dtype=np.float32)
        if not self.use_hashing_fallback:
            self._load_model()
        if self.use_hashing_fallback:
            return _hash_embed(texts, dim=self._dim)
        vectors = self._model.encode(
            list(texts),
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return np.asarray(vectors, dtype=np.float32)

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0].tolist()


_default_service: EmbeddingService | None = None


def get_embedding_service() -> EmbeddingService:
    global _default_service
    if _default_service is None:
        _default_service = EmbeddingService()
    return _default_service
