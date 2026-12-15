"""In-memory cosine similarity search engine with atomic SQLite reload."""

from __future__ import annotations

import contextlib
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt

from redmine_rag.db import IssueRecord, init_db, load_all_issues, open_connection
from redmine_rag.embedding import (
    DEFAULT_MAX_TEXT_LENGTH,
    EMBEDDING_DIM,
    TextEncoder,
    build_query_text,
)


@dataclass(frozen=True)
class IndexSnapshot:
    """Immutable snapshot of issues and their L2-normalized embedding matrix."""

    issues: tuple[IssueRecord, ...]
    vectors: npt.NDArray[np.float32]


@dataclass(frozen=True)
class SearchHit:
    """Single ranked search hit returned by SearchEngine."""

    issue_id: int
    title: str
    url: str
    score: float
    updated_on: str
    snippet: str


def make_snippet(description: str | None, max_length: int = 200) -> str:
    """Collapse whitespace and truncate issue description for snippet display."""
    if max_length <= 0:
        raise ValueError(f"max_length must be positive, got {max_length}")
    cleaned = " ".join((description or "").split())
    if not cleaned or len(cleaned) <= max_length:
        return cleaned
    if max_length == 1:
        return "…"
    return f"{cleaned[: max_length - 1]}…"


class SearchEngine:
    """Thread-safe brute-force cosine similarity search over an atomic snapshot."""

    def __init__(
        self,
        db_path: Path,
        encoder: TextEncoder,
        *,
        max_text_length: int = DEFAULT_MAX_TEXT_LENGTH,
        snippet_length: int = 200,
    ) -> None:
        if max_text_length <= 0:
            raise ValueError(f"max_text_length must be positive, got {max_text_length}")
        if snippet_length <= 0:
            raise ValueError(f"snippet_length must be positive, got {snippet_length}")

        self._db_path = db_path
        self._encoder = encoder
        self._max_text_length = max_text_length
        self._snippet_length = snippet_length
        self._reload_lock = threading.Lock()
        self._snapshot = IndexSnapshot(
            issues=(),
            vectors=np.empty((0, EMBEDDING_DIM), dtype=np.float32),
        )

    @property
    def issue_count(self) -> int:
        """Return number of issues currently loaded in memory."""
        return len(self._snapshot.issues)

    def reload(self) -> int:
        """Reload all issues from SQLite and swap the in-memory snapshot atomically."""
        with self._reload_lock:
            init_db(self._db_path)
            with contextlib.closing(open_connection(self._db_path)) as conn:
                issues, vectors = load_all_issues(conn)
            self._snapshot = IndexSnapshot(issues=tuple(issues), vectors=vectors)
            return len(issues)

    def search(self, query: str, *, top_k: int = 5) -> list[SearchHit]:
        """Return up to top_k issues sorted by descending cosine similarity."""
        if top_k <= 0:
            raise ValueError(f"top_k must be positive, got {top_k}")

        snapshot = self._snapshot
        if not query.strip() or not snapshot.issues:
            return []

        formatted_query = build_query_text(query, self._max_text_length)
        query_vec = self._encoder.encode_query(formatted_query)
        scores = snapshot.vectors @ query_vec

        total = len(snapshot.issues)
        k = min(top_k, total)
        if k == total:
            top_indices = np.argsort(scores)[::-1]
        else:
            candidates = np.argpartition(scores, -k)[-k:]
            top_indices = candidates[np.argsort(scores[candidates])[::-1]]

        hits: list[SearchHit] = []
        for raw_idx in top_indices:
            idx = int(raw_idx)
            issue = snapshot.issues[idx]
            hits.append(
                SearchHit(
                    issue_id=issue.id,
                    title=issue.subject,
                    url=issue.url,
                    score=round(float(scores[idx]), 4),
                    updated_on=issue.updated_on,
                    snippet=make_snippet(issue.description, self._snippet_length),
                )
            )
        return hits
