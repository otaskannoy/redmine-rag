"""SQLite storage helpers for Redmine issues and float32 embedding blobs."""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt

from redmine_rag.embedding import EMBEDDING_DIM

VECTOR_BYTES = EMBEDDING_DIM * 4

CREATE_ISSUES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS issues (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    description TEXT,
    url TEXT NOT NULL,
    updated_on TEXT NOT NULL,
    category TEXT,
    custom_fields_text TEXT,
    vector BLOB NOT NULL
);
"""

CREATE_SYNC_STATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sync_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

_UPSERT_ISSUE_SQL = """
INSERT INTO issues (
    id, subject, description, url, updated_on, category, custom_fields_text, vector
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(id) DO UPDATE SET
    subject = excluded.subject,
    description = excluded.description,
    url = excluded.url,
    updated_on = excluded.updated_on,
    category = excluded.category,
    custom_fields_text = excluded.custom_fields_text,
    vector = excluded.vector;
"""


@dataclass(frozen=True)
class IssueRecord:
    """Stored Redmine issue metadata."""

    id: int
    subject: str
    description: str | None
    url: str
    updated_on: str
    category: str | None = None
    custom_fields_text: str | None = None


def open_connection(db_path: Path) -> sqlite3.Connection:
    """Open a SQLite connection configured with WAL mode and busy_timeout."""
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def init_db(db_path: Path) -> None:
    """Create or migrate the issues and sync_state tables if needed."""
    with contextlib.closing(open_connection(db_path)) as conn, conn:
        conn.execute(CREATE_ISSUES_TABLE_SQL)
        conn.execute(CREATE_SYNC_STATE_TABLE_SQL)
        existing_cols = {
            str(row["name"]) for row in conn.execute("PRAGMA table_info(issues);").fetchall()
        }
        if "category" not in existing_cols:
            conn.execute("ALTER TABLE issues ADD COLUMN category TEXT;")
        if "custom_fields_text" not in existing_cols:
            conn.execute("ALTER TABLE issues ADD COLUMN custom_fields_text TEXT;")


def vector_to_blob(vector: npt.NDArray[np.float32]) -> bytes:
    """Convert a 768-dim float32 vector to raw bytes for SQLite BLOB storage."""
    arr = np.asarray(vector, dtype=np.float32)
    if arr.shape != (EMBEDDING_DIM,):
        raise ValueError(f"Expected vector shape ({EMBEDDING_DIM},), got {arr.shape}")
    if not bool(np.all(np.isfinite(arr))):
        raise ValueError("Vector must contain only finite values")
    return arr.tobytes()


def blob_to_vector(blob: bytes) -> npt.NDArray[np.float32]:
    """Decode raw SQLite BLOB bytes back into a writable 768-dim float32 array."""
    if len(blob) != VECTOR_BYTES:
        raise ValueError(f"Expected {VECTOR_BYTES} vector bytes, got {len(blob)}")
    arr = np.frombuffer(blob, dtype=np.float32).copy()
    if not bool(np.all(np.isfinite(arr))):
        raise ValueError("Decoded vector contains non-finite values")
    return arr


def upsert_issues(
    conn: sqlite3.Connection,
    items: Sequence[tuple[IssueRecord, npt.NDArray[np.float32]]],
) -> int:
    """Insert or update issues and their vectors in a single transaction."""
    if not items:
        return 0
    rows = [
        (
            record.id,
            record.subject,
            record.description,
            record.url,
            record.updated_on,
            record.category,
            record.custom_fields_text,
            vector_to_blob(vector),
        )
        for record, vector in items
    ]
    with conn:
        conn.executemany(_UPSERT_ISSUE_SQL, rows)
    return len(rows)


def load_all_issues(
    conn: sqlite3.Connection,
) -> tuple[list[IssueRecord], npt.NDArray[np.float32]]:
    """Load all stored issues and stack their vectors into a (N, 768) float32 matrix."""
    rows = conn.execute(
        "SELECT id, subject, description, url, updated_on, category, custom_fields_text, vector "
        "FROM issues ORDER BY id ASC"
    ).fetchall()
    if not rows:
        return [], np.empty((0, EMBEDDING_DIM), dtype=np.float32)

    records: list[IssueRecord] = []
    vectors: list[npt.NDArray[np.float32]] = []
    for row in rows:
        records.append(
            IssueRecord(
                id=int(row["id"]),
                subject=str(row["subject"]),
                description=str(row["description"]) if row["description"] is not None else None,
                url=str(row["url"]),
                updated_on=str(row["updated_on"]),
                category=str(row["category"]) if row["category"] is not None else None,
                custom_fields_text=(
                    str(row["custom_fields_text"])
                    if row["custom_fields_text"] is not None
                    else None
                ),
            )
        )
        vectors.append(blob_to_vector(bytes(row["vector"])))

    matrix = np.vstack(vectors).astype(np.float32, copy=False)
    return records, matrix


def count_issues(conn: sqlite3.Connection) -> int:
    """Return total stored issue count."""
    row = conn.execute("SELECT COUNT(*) FROM issues").fetchone()
    return int(row[0]) if row is not None else 0


def get_latest_updated_on(conn: sqlite3.Connection) -> str | None:
    """Return the maximum non-empty updated_on timestamp stored in issues, or None if absent."""
    row = conn.execute("SELECT MAX(updated_on) FROM issues WHERE updated_on != ''").fetchone()
    if row is None or row[0] is None:
        return None
    cleaned = str(row[0]).strip()
    return cleaned if cleaned else None


def list_issue_ids(conn: sqlite3.Connection) -> set[int]:
    """Return all stored issue IDs."""
    rows = conn.execute("SELECT id FROM issues").fetchall()
    return {int(row[0]) for row in rows}


def list_issue_updated_on(conn: sqlite3.Connection) -> dict[int, str]:
    """Return a mapping of stored issue ID to its updated_on timestamp."""
    rows = conn.execute("SELECT id, updated_on FROM issues").fetchall()
    return {int(row[0]): str(row[1]) for row in rows}


def get_sync_state(conn: sqlite3.Connection, key: str) -> str | None:
    """Fetch a persisted synchronization state value by key, or None if absent."""
    row = conn.execute("SELECT value FROM sync_state WHERE key = ?", (key,)).fetchone()
    if row is None or row[0] is None:
        return None
    return str(row[0])


def set_sync_state(conn: sqlite3.Connection, key: str, value: str) -> None:
    """Persist or update a synchronization state key/value entry."""
    with conn:
        conn.execute(
            """
            INSERT INTO sync_state (key, value)
            VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value;
            """,
            (key, value),
        )


def delete_sync_state(conn: sqlite3.Connection, key: str) -> None:
    """Remove a persisted synchronization state key (no-op if absent)."""
    with conn:
        conn.execute("DELETE FROM sync_state WHERE key = ?", (key,))


def delete_issues(conn: sqlite3.Connection, issue_ids: Collection[int]) -> int:
    """Delete issues by ID in batches and return the total deleted row count."""
    ids = sorted({int(issue_id) for issue_id in issue_ids})
    if not ids:
        return 0

    deleted = 0
    chunk_size = 500
    with conn:
        for start in range(0, len(ids), chunk_size):
            chunk = ids[start : start + chunk_size]
            placeholders = ", ".join("?" for _ in chunk)
            cursor = conn.execute(
                f"DELETE FROM issues WHERE id IN ({placeholders})",
                chunk,
            )
            if cursor.rowcount > 0:
                deleted += cursor.rowcount
    return deleted
