"""In-memory cosine similarity search engine with atomic SQLite reload."""

from __future__ import annotations

import contextlib
import json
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
    format_custom_fields_text,
)


@dataclass(frozen=True)
class IndexSnapshot:
    """Immutable snapshot of issues, normalized vectors, and unique categories."""

    issues: tuple[IssueRecord, ...]
    vectors: npt.NDArray[np.float32]
    categories: tuple[str, ...] = ()


@dataclass(frozen=True)
class SearchHit:
    """Single ranked search hit returned by SearchEngine."""

    issue_id: int
    title: str
    url: str
    score: float
    updated_on: str
    snippet: str
    category: str | None = None
    custom_fields: tuple[tuple[str, str], ...] = ()


def parse_custom_fields_text(text: str | None) -> tuple[tuple[str, str], ...]:
    """Parse JSON-serialized custom fields or legacy 'name: value' lines into pairs."""
    if text is None or not text.strip():
        return ()

    stripped = text.strip()
    if stripped.startswith("["):
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, list) and all(
            isinstance(item, dict) and "name" in item and "value" in item for item in payload
        ):
            json_parsed: list[tuple[str, str]] = []
            for item in payload:
                raw_name = item["name"]
                raw_val = item["value"]
                name = str(raw_name).strip() if raw_name is not None else ""
                val = str(raw_val).strip() if raw_val is not None else ""
                if name and val:
                    json_parsed.append((name, val))
            return tuple(json_parsed)

    entries: list[tuple[str, list[str]]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if ": " in line:
            prefix, rest = line.split(": ", 1)
            candidate_name = prefix.strip()
            if (
                candidate_name
                and len(candidate_name) <= 40
                and not any(ch.isspace() for ch in candidate_name)
            ):
                entries.append((candidate_name, [rest.strip()] if rest.strip() else []))
                continue
        if entries:
            entries[-1][1].append(line)

    parsed: list[tuple[str, str]] = []
    for name, parts in entries:
        joined = " ".join(parts).strip()
        if joined:
            parsed.append((name, joined))
    return tuple(parsed)


def make_snippet(
    description: str | None,
    max_length: int = 200,
    *,
    custom_fields_text: str | None = None,
) -> str:
    """Collapse whitespace and truncate custom fields + description for snippet display."""
    if max_length <= 0:
        raise ValueError(f"max_length must be positive, got {max_length}")
    formatted_cf = custom_fields_text or ""
    if formatted_cf.lstrip().startswith("["):
        formatted_cf = format_custom_fields_text(parse_custom_fields_text(formatted_cf))
    parts = [
        " ".join(part.split())
        for part in (formatted_cf, description or "")
        if part.strip()
    ]
    cleaned = " ".join(parts)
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
        max_concurrent_encodes: int = 1,
    ) -> None:
        if max_text_length <= 0:
            raise ValueError(f"max_text_length must be positive, got {max_text_length}")
        if snippet_length <= 0:
            raise ValueError(f"snippet_length must be positive, got {snippet_length}")
        if max_concurrent_encodes <= 0:
            raise ValueError(
                f"max_concurrent_encodes must be positive, got {max_concurrent_encodes}"
            )

        self._db_path = db_path
        self._encoder = encoder
        self._max_text_length = max_text_length
        self._snippet_length = snippet_length
        self._reload_lock = threading.Lock()
        self._encode_semaphore = threading.Semaphore(max_concurrent_encodes)
        self._snapshot = IndexSnapshot(
            issues=(),
            vectors=np.empty((0, EMBEDDING_DIM), dtype=np.float32),
            categories=(),
        )

    @property
    def issue_count(self) -> int:
        """Return number of issues currently loaded in memory."""
        return len(self._snapshot.issues)

    @property
    def categories(self) -> tuple[str, ...]:
        """Return sorted unique non-empty categories currently in memory."""
        return self._snapshot.categories

    def reload(self) -> int:
        """Reload all issues from SQLite and swap the in-memory snapshot atomically."""
        with self._reload_lock:
            init_db(self._db_path)
            with contextlib.closing(open_connection(self._db_path)) as conn:
                issues, vectors = load_all_issues(conn)
            categories = tuple(
                sorted(
                    {
                        issue.category.strip()
                        for issue in issues
                        if issue.category and issue.category.strip()
                    }
                )
            )
            self._snapshot = IndexSnapshot(
                issues=tuple(issues),
                vectors=vectors,
                categories=categories,
            )
            return len(issues)

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        category: str | None = None,
    ) -> list[SearchHit]:
        """Return up to top_k issues sorted by descending cosine similarity."""
        if top_k <= 0:
            raise ValueError(f"top_k must be positive, got {top_k}")

        snapshot = self._snapshot
        if not query.strip() or not snapshot.issues:
            return []

        cat_needle = category.strip().casefold() if category and category.strip() else None
        if cat_needle is not None:
            candidate_indices = [
                idx
                for idx, issue in enumerate(snapshot.issues)
                if issue.category is not None and cat_needle in issue.category.casefold()
            ]
            if not candidate_indices:
                return []
            target_vectors = snapshot.vectors[candidate_indices]
        else:
            candidate_indices = list(range(len(snapshot.issues)))
            target_vectors = snapshot.vectors

        formatted_query = build_query_text(query, self._max_text_length)
        with self._encode_semaphore:
            query_vec = self._encoder.encode_query(formatted_query)
        scores = target_vectors @ query_vec

        total = len(candidate_indices)
        k = min(top_k, total)
        # snapshot.issues is ordered by id ASC (preserved by candidate_indices),
        # so a stable sort on -scores breaks equal-score ties by ascending issue_id.
        ranked_local = np.argsort(-scores, kind="stable")[:k]

        hits: list[SearchHit] = []
        for raw_local_idx in ranked_local:
            local_idx = int(raw_local_idx)
            orig_idx = candidate_indices[local_idx]
            issue = snapshot.issues[orig_idx]
            raw_cfs = parse_custom_fields_text(issue.custom_fields_text)
            parsed_cfs = tuple(
                (name, make_snippet(val, self._snippet_length))
                for name, val in raw_cfs
            )
            hits.append(
                SearchHit(
                    issue_id=issue.id,
                    title=issue.subject,
                    url=issue.url,
                    score=round(float(scores[local_idx]), 4),
                    updated_on=issue.updated_on,
                    category=issue.category,
                    custom_fields=parsed_cfs,
                    snippet=make_snippet(
                        issue.description,
                        self._snippet_length,
                        custom_fields_text=format_custom_fields_text(raw_cfs) or None,
                    ),
                )
            )
        return hits
