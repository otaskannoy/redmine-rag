"""Embedding utilities for cl-nagoya/ruri-v3-310m."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt

MODEL_NAME = "cl-nagoya/ruri-v3-310m"
MODEL_REVISION = "18b60fb8c2b9df296fb4212bb7d23ef94e579cd3"
EMBEDDING_DIM = 768
DOCUMENT_PREFIX = "検索文書: "
QUERY_PREFIX = "検索クエリ: "
DEFAULT_MAX_TEXT_LENGTH = 4000
DEFAULT_CUSTOM_FIELDS: tuple[str, ...] = ("現象", "原因", "対応")


def _validate_max_text_length(max_text_length: int) -> None:
    if max_text_length <= 0:
        raise ValueError(f"max_text_length must be positive, got {max_text_length}")


def select_custom_fields(
    raw_fields: Sequence[tuple[str, str]],
    target_names: Sequence[str] = DEFAULT_CUSTOM_FIELDS,
) -> list[tuple[str, str]]:
    """Select non-empty custom fields ordered by target_names."""
    normalized_targets = [name.strip() for name in target_names if name.strip()]
    if not normalized_targets:
        return []

    selected: list[tuple[str, str]] = []
    for target in normalized_targets:
        for field_name, field_value in raw_fields:
            if field_name.strip() == target and field_value.strip():
                selected.append((target, field_value.strip()))
    return selected


def format_custom_fields_text(fields: Sequence[tuple[str, str]]) -> str:
    """Format (name, value) pairs into 'name: value' lines."""
    lines = [
        f"{name.strip()}: {value.strip()}"
        for name, value in fields
        if name.strip() and value.strip()
    ]
    return "\n".join(lines)


def serialize_custom_fields(fields: Sequence[tuple[str, str]]) -> str | None:
    """Serialize non-empty (name, value) pairs to a JSON array string, or None if empty."""
    entries = [
        {"name": name.strip(), "value": value.strip()}
        for name, value in fields
        if name.strip() and value.strip()
    ]
    if not entries:
        return None
    return json.dumps(entries, ensure_ascii=False)


def build_document_text(
    subject: str,
    description: str | None,
    max_text_length: int = DEFAULT_MAX_TEXT_LENGTH,
    *,
    custom_fields: Sequence[tuple[str, str]] = (),
) -> str:
    """Format and truncate a Redmine ticket (subject, custom fields, description)."""
    _validate_max_text_length(max_text_length)
    cf_text = format_custom_fields_text(custom_fields)
    parts = [part for part in (subject.strip(), cf_text, (description or "").strip()) if part]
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
        revision: str | None = None,
    ) -> None:
        import torch
        from sentence_transformers import SentenceTransformer

        if threads is not None:
            if threads <= 0:
                raise ValueError(f"threads must be positive, got {threads}")
            torch.set_num_threads(threads)

        effective_revision = (
            revision
            if revision is not None
            else (MODEL_REVISION if model_name == MODEL_NAME else None)
        )
        self.model_name = model_name
        self.device = device
        self.revision = effective_revision
        self._model: Any = SentenceTransformer(
            model_name,
            device=device,
            revision=effective_revision,
        )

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
