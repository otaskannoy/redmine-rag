"""SQLite storage and CLI statistics for Slack adapter audit logs and feedback."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sqlite3
import sys
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from redmine_rag.slack_masking import JST

DEFAULT_SLACK_DB_PATH = Path("./data/redmine_rag_slack.db")
FeedbackKind = Literal["helpful", "missing"]

_CREATE_SEARCHES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS searches (
    search_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    query TEXT NOT NULL,
    category TEXT,
    user_id TEXT NOT NULL,
    channel_id TEXT,
    allowed INTEGER NOT NULL DEFAULT 1,
    results_json TEXT NOT NULL
);
"""

_CREATE_FEEDBACK_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS feedback (
    search_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    issue_id INTEGER NOT NULL DEFAULT 0,
    rank INTEGER,
    comment TEXT,
    PRIMARY KEY (search_id, user_id, kind, issue_id)
);
"""


@dataclass(frozen=True)
class StoredSearch:
    """Stored search execution log row."""

    search_id: str
    created_at: str
    query: str
    category: str | None
    user_id: str
    channel_id: str | None
    allowed: bool
    results_json: str


@dataclass(frozen=True)
class SlackStats:
    """Aggregated Slack search audit and feedback statistics."""

    total_searches: int
    allowed_searches: int
    denied_searches: int
    helpful_count: int
    missing_count: int
    helpful_rate: float
    helpful_by_rank: dict[int, int]


def open_slack_connection(db_path: Path) -> sqlite3.Connection:
    """Open a SQLite connection for Slack audit/feedback logs with WAL mode."""
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def init_slack_db(db_path: Path) -> None:
    """Create the Slack searches and feedback tables if they do not exist."""
    with contextlib.closing(open_slack_connection(db_path)) as conn, conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(_CREATE_SEARCHES_TABLE_SQL)
        conn.execute(_CREATE_FEEDBACK_TABLE_SQL)


def record_search(
    conn: sqlite3.Connection,
    *,
    query: str,
    user_id: str,
    channel_id: str | None,
    results: Sequence[Mapping[str, Any]],
    category: str | None = None,
    allowed: bool = True,
    search_id: str | None = None,
    created_at: str | None = None,
) -> str:
    """Persist a Slack search execution or denial audit entry and return its search_id."""
    resolved_id = search_id or str(uuid.uuid4())
    resolved_ts = created_at or datetime.now(JST).isoformat(timespec="seconds")
    serialized_results = json.dumps(list(results), ensure_ascii=False)
    with conn:
        conn.execute(
            """
            INSERT INTO searches (
                search_id, created_at, query, category, user_id, channel_id, allowed, results_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                resolved_id,
                resolved_ts,
                query,
                category,
                user_id,
                channel_id,
                1 if allowed else 0,
                serialized_results,
            ),
        )
    return resolved_id


def get_search(conn: sqlite3.Connection, search_id: str) -> StoredSearch | None:
    """Fetch a stored search log entry by search_id, or None if not found."""
    row = conn.execute(
        """
        SELECT search_id, created_at, query, category, user_id, channel_id, allowed, results_json
        FROM searches
        WHERE search_id = ?
        """,
        (search_id,),
    ).fetchone()
    if row is None:
        return None
    return StoredSearch(
        search_id=str(row["search_id"]),
        created_at=str(row["created_at"]),
        query=str(row["query"]),
        category=str(row["category"]) if row["category"] is not None else None,
        user_id=str(row["user_id"]),
        channel_id=str(row["channel_id"]) if row["channel_id"] is not None else None,
        allowed=bool(row["allowed"]),
        results_json=str(row["results_json"]),
    )


def record_feedback(
    conn: sqlite3.Connection,
    *,
    search_id: str,
    user_id: str,
    kind: FeedbackKind,
    issue_id: int = 0,
    rank: int | None = None,
    comment: str | None = None,
    created_at: str | None = None,
) -> bool:
    """Insert a feedback record idempotently; return True if newly inserted, False on duplicate."""
    resolved_ts = created_at or datetime.now(JST).isoformat(timespec="seconds")
    cleaned_comment = comment.strip() if comment and comment.strip() else None
    with conn:
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO feedback (
                search_id, created_at, user_id, kind, issue_id, rank, comment
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                search_id,
                resolved_ts,
                user_id,
                kind,
                int(issue_id),
                rank,
                cleaned_comment,
            ),
        )
    return cursor.rowcount > 0


def compute_stats(conn: sqlite3.Connection) -> SlackStats:
    """Compute aggregated search and feedback metrics from the Slack SQLite store."""
    search_row = conn.execute(
        """
        SELECT
            COUNT(*) AS total,
            COALESCE(SUM(CASE WHEN allowed = 1 THEN 1 ELSE 0 END), 0) AS allowed_cnt,
            COALESCE(SUM(CASE WHEN allowed = 0 THEN 1 ELSE 0 END), 0) AS denied_cnt
        FROM searches
        """
    ).fetchone()
    total_searches = int(search_row["total"])
    allowed_searches = int(search_row["allowed_cnt"])
    denied_searches = int(search_row["denied_cnt"])

    helpful_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM feedback WHERE kind = 'helpful'"
    ).fetchone()
    missing_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM feedback WHERE kind = 'missing'"
    ).fetchone()
    helpful_count = int(helpful_row["cnt"])
    missing_count = int(missing_row["cnt"])

    helpful_searches_row = conn.execute(
        "SELECT COUNT(DISTINCT search_id) AS cnt FROM feedback WHERE kind = 'helpful'"
    ).fetchone()
    helpful_searches = int(helpful_searches_row["cnt"])
    helpful_rate = (helpful_searches / allowed_searches) if allowed_searches > 0 else 0.0

    rank_rows = conn.execute(
        """
        SELECT rank, COUNT(*) AS cnt
        FROM feedback
        WHERE kind = 'helpful' AND rank IS NOT NULL
        GROUP BY rank
        ORDER BY rank ASC
        """
    ).fetchall()
    helpful_by_rank = {int(row["rank"]): int(row["cnt"]) for row in rank_rows}

    return SlackStats(
        total_searches=total_searches,
        allowed_searches=allowed_searches,
        denied_searches=denied_searches,
        helpful_count=helpful_count,
        missing_count=missing_count,
        helpful_rate=helpful_rate,
        helpful_by_rank=helpful_by_rank,
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the Slack stats summary command."""
    default_db = os.environ.get("SLACK_DB_PATH") or str(DEFAULT_SLACK_DB_PATH)
    parser = argparse.ArgumentParser(
        description="Slack アダプタの監査ログ・フィードバック集計を表示します。",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=Path(default_db),
        help="Slack 監査・フィードバック用 SQLite ファイルパス",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint to display Slack audit and feedback summary."""
    args = parse_args(argv)
    init_slack_db(args.db_path)
    with contextlib.closing(open_slack_connection(args.db_path)) as conn:
        stats = compute_stats(conn)

    print("=== Slack アダプタ集計 ===")
    print(
        "総検索数（許可 / 拒否）: "
        f"{stats.total_searches} ({stats.allowed_searches} / {stats.denied_searches})"
    )
    print(f"役に立った件数 / 率    : {stats.helpful_count} ({stats.helpful_rate:.1%})")
    print(f"欲しいチケットなし     : {stats.missing_count}")
    if stats.helpful_by_rank:
        rank_str = ", ".join(
            f"{rank}位={count}" for rank, count in sorted(stats.helpful_by_rank.items())
        )
        print(f"役に立った順位分布     : {rank_str}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
