"""Embedding utilities for cl-nagoya/ruri-v3-310m."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt

MODEL_NAME = "cl-nagoya/ruri-v3-310m"
EMBEDDING_DIM = 768
DOCUMENT_PREFIX = "検索文書: "
QUERY_PREFIX = "検索クエリ: "
DEFAULT_MAX_TEXT_LENGTH = 4000


def _validate_max_text_length(max_text_length: int) -> None:
    if max_text_length <= 0:
        raise ValueError(f"max_text_length must be positive, got {max_text_length}")


def build_document_text(
    subject: str,
    description: str | None,
    max_text_length: int = DEFAULT_MAX_TEXT_LENGTH,
) -> str:
    """Format and truncate a Redmine ticket for document embedding."""
    _validate_max_text_length(max_text_length)
    parts = [part for part in (subject.strip(), (description or "").strip()) if part]
    combined = "\n".join(parts)
    return f"{DOCUMENT_PREFIX}{combined[:max_text_length]}"


def build_query_text(
    query: str,
    max_text_length: int = DEFAULT_MAX_TEXT_LENGTH,
) -> str:
    """Format and truncate an inquiry string for query embedding."""
    _validate_max_text_length(max_text_length)
    return f"{QUERY_PREFIX}{query.strip()[:max_text_length]}"


class TextEncoder(Protocol):
    """Protocol for text embedding encoders producing L2-normalized float32 vectors."""

    def encode_documents(
        self,
        texts: Sequence[str],
        *,
        batch_size: int = 32,
    ) -> npt.NDArray[np.float32]:
        """Encode formatted document strings into a (N, 768) float32 array."""
        ...

    def encode_query(self, text: str) -> npt.NDArray[np.float32]:
        """Encode a single formatted query string into a (768,) float32 vector."""
        ...


class RuriEncoder:
    """SentenceTransformer wrapper for cl-nagoya/ruri-v3-310m."""

    def __init__(
        self,
        model_name: str = MODEL_NAME,
        *,
        device: str = "cpu",
        threads: int | None = None,
    ) -> None:
        import torch
        from sentence_transformers import SentenceTransformer

        if threads is not None:
            if threads <= 0:
                raise ValueError(f"threads must be positive, got {threads}")
            torch.set_num_threads(threads)

        self.model_name = model_name
        self.device = device
        self._model: Any = SentenceTransformer(model_name, device=device)

    def encode_documents(
        self,
        texts: Sequence[str],
        *,
        batch_size: int = 32,
    ) -> npt.NDArray[np.float32]:
        """Encode formatted document texts into L2-normalized float32 embeddings."""
        import numpy as np

        if batch_size <= 0:
            raise ValueError(f"batch_size must be positive, got {batch_size}")
        if not texts:
            return np.empty((0, EMBEDDING_DIM), dtype=np.float32)

        raw = self._model.encode(
            list(texts),
            batch_size=batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        vectors = np.asarray(raw, dtype=np.float32)
        expected_shape = (len(texts), EMBEDDING_DIM)
        if vectors.shape != expected_shape:
            raise ValueError(
                f"Unexpected embedding shape {vectors.shape}; expected {expected_shape}"
            )
        return vectors

    def encode_query(self, text: str) -> npt.NDArray[np.float32]:
        """Encode a single formatted query text into an L2-normalized float32 vector."""
        return self.encode_documents([text], batch_size=1)[0]
