"""Unit tests for redmine_rag.slack_store."""

from __future__ import annotations

import contextlib
import json
from pathlib import Path

import pytest

from redmine_rag.slack_store import (
    compute_stats,
    get_search,
    init_slack_db,
    main,
    open_slack_connection,
    record_feedback,
    record_search,
)


def test_init_slack_db_enables_wal_and_records_search_and_denial(tmp_path: Path) -> None:
    db_path = tmp_path / "slack.db"
    init_slack_db(db_path)

    with contextlib.closing(open_slack_connection(db_path)) as conn:
        mode_row = conn.execute("PRAGMA journal_mode;").fetchone()
        assert mode_row is not None
        assert str(mode_row[0]).lower() == "wal"

        sid1 = record_search(
            conn,
            query="VPNエラー",
            user_id="U001",
            channel_id="C001",
            results=[{"issue_id": 101, "rank": 1, "score": 0.91}],
            category="株式会社アルファ",
            allowed=True,
        )
        sid2 = record_search(
            conn,
            query="権限外クエリ",
            user_id="U002",
            channel_id="C999",
            results=(),
            allowed=False,
        )

        stored1 = get_search(conn, sid1)
        assert stored1 is not None
        assert stored1.query == "VPNエラー"
        assert stored1.category == "株式会社アルファ"
        assert stored1.allowed is True
        assert json.loads(stored1.results_json) == [{"issue_id": 101, "rank": 1, "score": 0.91}]

        stored2 = get_search(conn, sid2)
        assert stored2 is not None
        assert stored2.allowed is False
        assert stored2.results_json == "[]"
        assert get_search(conn, "missing-id") is None


def test_record_feedback_deduplicates_helpful_and_missing_with_default_issue_id(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "feedback.db"
    init_slack_db(db_path)

    with contextlib.closing(open_slack_connection(db_path)) as conn:
        sid = record_search(
            conn,
            query="印刷できない",
            user_id="U001",
            channel_id="C001",
            results=[{"issue_id": 201, "rank": 1, "score": 0.88}],
        )
        # Helpful click deduplication
        assert record_feedback(
            conn, search_id=sid, user_id="U001", kind="helpful", issue_id=201, rank=1
        )
        assert not record_feedback(
            conn, search_id=sid, user_id="U001", kind="helpful", issue_id=201, rank=1
        )

        # Missing feedback without issue_id (uses issue_id=0 NOT NULL) must also deduplicate
        assert record_feedback(
            conn,
            search_id=sid,
            user_id="U001",
            kind="missing",
            issue_id=0,
            comment="見つからなかった",
        )
        assert not record_feedback(
            conn,
            search_id=sid,
            user_id="U001",
            kind="missing",
            issue_id=0,
            comment="二重送信",
        )

        stats = compute_stats(conn)
        assert stats.total_searches == 1
        assert stats.allowed_searches == 1
        assert stats.denied_searches == 0
        assert stats.helpful_count == 1
        assert stats.missing_count == 1
        assert stats.helpful_rate == pytest.approx(1.0)
        assert stats.helpful_by_rank == {1: 1}


def test_slack_stats_cli_prints_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_path = tmp_path / "cli.db"
    init_slack_db(db_path)
    with contextlib.closing(open_slack_connection(db_path)) as conn:
        sid = record_search(
            conn,
            query="テスト",
            user_id="U010",
            channel_id="C010",
            results=[{"issue_id": 10, "rank": 2, "score": 0.75}],
        )
        record_feedback(conn, search_id=sid, user_id="U010", kind="helpful", issue_id=10, rank=2)

    exit_code = main(["--db-path", str(db_path)])
    assert exit_code == 0
    out = capsys.readouterr().out
    assert "総検索数（許可 / 拒否）: 1 (1 / 0)" in out
    assert "2位=1" in out
