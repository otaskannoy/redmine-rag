"""Unit tests for redmine_rag.db."""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path

import numpy as np
import pytest

from redmine_rag.db import (
    VECTOR_BYTES,
    IssueRecord,
    blob_to_vector,
    count_issues,
    delete_issues,
    delete_sync_state,
    get_latest_updated_on,
    get_sync_state,
    init_db,
    list_issue_ids,
    list_issue_updated_on,
    load_all_issues,
    open_connection,
    set_sync_state,
    upsert_issues,
    vector_to_blob,
)
from redmine_rag.embedding import EMBEDDING_DIM


def _unit_vec(index: int) -> np.ndarray:
    vec = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    vec[index] = 1.0
    return vec


def test_init_db_enables_wal_and_creates_table(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "issues.db"
    init_db(db_path)

    with contextlib.closing(open_connection(db_path)) as conn:
        mode_row = conn.execute("PRAGMA journal_mode;").fetchone()
        assert mode_row is not None
        assert str(mode_row[0]).lower() == "wal"

        table_row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='issues';"
        ).fetchone()
        assert table_row is not None
        sync_state_row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='sync_state';"
        ).fetchone()
        assert sync_state_row is not None


def test_vector_blob_roundtrip_and_validation() -> None:
    vec = _unit_vec(5)
    blob = vector_to_blob(vec)
    assert len(blob) == VECTOR_BYTES

    restored = blob_to_vector(blob)
    assert restored.dtype == np.float32
    assert restored.shape == (EMBEDDING_DIM,)
    assert np.allclose(restored, vec)

    with pytest.raises(ValueError, match="shape"):
        vector_to_blob(np.zeros((10,), dtype=np.float32))
    with pytest.raises(ValueError, match="bytes"):
        blob_to_vector(b"short")

    for bad_val in (np.nan, np.inf, -np.inf):
        bad_vec = _unit_vec(0)
        bad_vec[3] = bad_val
        with pytest.raises(ValueError, match="finite"):
            vector_to_blob(bad_vec)
        with pytest.raises(ValueError, match="non-finite"):
            blob_to_vector(bad_vec.tobytes())


def test_upsert_and_load_all_issues(tmp_path: Path) -> None:
    db_path = tmp_path / "issues.db"
    init_db(db_path)

    with contextlib.closing(open_connection(db_path)) as conn:
        empty_records, empty_vecs = load_all_issues(conn)
        assert empty_records == []
        assert empty_vecs.shape == (0, EMBEDDING_DIM)
        assert count_issues(conn) == 0

        rec2 = IssueRecord(
            id=20,
            subject="件名20",
            description=None,
            url="https://redmine.example.com/issues/20",
            updated_on="2026-12-02T00:00:00Z",
        )
        rec1 = IssueRecord(
            id=10,
            subject="件名10",
            description="本文10",
            url="https://redmine.example.com/issues/10",
            updated_on="2026-12-01T00:00:00Z",
            category="ユーザーA",
            custom_fields_text="現象: 接続不可",
        )
        inserted = upsert_issues(conn, [(rec2, _unit_vec(2)), (rec1, _unit_vec(1))])
        assert inserted == 2
        assert count_issues(conn) == 2

        updated_rec1 = IssueRecord(
            id=10,
            subject="更新後10",
            description="更新後本文",
            url="https://redmine.example.com/issues/10",
            updated_on="2026-12-03T00:00:00Z",
            category="ユーザーB",
            custom_fields_text="現象: 復旧済み",
        )
        upsert_issues(conn, [(updated_rec1, _unit_vec(3))])
        assert count_issues(conn) == 2

        records, matrix = load_all_issues(conn)
        assert [r.id for r in records] == [10, 20]
        assert records[0].subject == "更新後10"
        assert records[0].category == "ユーザーB"
        assert records[0].custom_fields_text == "現象: 復旧済み"
        assert records[1].description is None
        assert records[1].category is None
        assert records[1].custom_fields_text is None
        assert matrix.shape == (2, EMBEDDING_DIM)
        assert matrix.dtype == np.float32
        assert matrix[0, 3] == pytest.approx(1.0)
        assert matrix[1, 2] == pytest.approx(1.0)


def test_latest_updated_on_list_ids_and_delete_issues(tmp_path: Path) -> None:
    db_path = tmp_path / "delete.db"
    init_db(db_path)

    with contextlib.closing(open_connection(db_path)) as conn:
        assert get_latest_updated_on(conn) is None
        assert list_issue_ids(conn) == set()
        assert delete_issues(conn, []) == 0

        items = [
            (
                IssueRecord(
                    id=idx,
                    subject=f"件名{idx}",
                    description=None,
                    url=f"https://redmine.example.com/issues/{idx}",
                    updated_on=f"2026-12-0{idx}T00:00:00Z",
                ),
                _unit_vec(idx),
            )
            for idx in (1, 2, 3)
        ]
        upsert_issues(conn, items)

        assert get_latest_updated_on(conn) == "2026-12-03T00:00:00Z"
        assert list_issue_ids(conn) == {1, 2, 3}

        deleted = delete_issues(conn, [1, 3, 999])
        assert deleted == 2
        assert list_issue_ids(conn) == {2}
        assert count_issues(conn) == 1


def test_init_db_migrates_legacy_schema(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    with contextlib.closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            """
            CREATE TABLE issues (
                id INTEGER PRIMARY KEY,
                subject TEXT NOT NULL,
                description TEXT,
                url TEXT NOT NULL,
                updated_on TEXT NOT NULL,
                vector BLOB NOT NULL
            );
            """
        )

    init_db(db_path)
    with contextlib.closing(open_connection(db_path)) as conn:
        cols = {str(row["name"]) for row in conn.execute("PRAGMA table_info(issues);").fetchall()}
        assert {"category", "custom_fields_text"}.issubset(cols)


def test_sync_state_and_list_issue_updated_on(tmp_path: Path) -> None:
    db_path = tmp_path / "sync_state.db"
    init_db(db_path)

    with contextlib.closing(open_connection(db_path)) as conn:
        assert get_sync_state(conn, "last_successful_sync_at") is None
        set_sync_state(conn, "last_successful_sync_at", "2026-12-10T00:00:00Z")
        assert get_sync_state(conn, "last_successful_sync_at") == "2026-12-10T00:00:00Z"

        set_sync_state(conn, "last_successful_sync_at", "2026-12-11T00:00:00Z")
        assert get_sync_state(conn, "last_successful_sync_at") == "2026-12-11T00:00:00Z"

        delete_sync_state(conn, "last_successful_sync_at")
        assert get_sync_state(conn, "last_successful_sync_at") is None
        delete_sync_state(conn, "last_successful_sync_at")  # absent key is a no-op
        set_sync_state(conn, "last_successful_sync_at", "2026-12-11T00:00:00Z")

        upsert_issues(
            conn,
            [
                (
                    IssueRecord(
                        id=101,
                        subject="A",
                        description=None,
                        url="https://redmine.example.com/issues/101",
                        updated_on="2026-12-01T10:00:00Z",
                    ),
                    _unit_vec(1),
                ),
                (
                    IssueRecord(
                        id=102,
                        subject="B",
                        description=None,
                        url="https://redmine.example.com/issues/102",
                        updated_on="2026-12-02T12:00:00Z",
                    ),
                    _unit_vec(2),
                ),
            ],
        )
        assert list_issue_updated_on(conn) == {
            101: "2026-12-01T10:00:00Z",
            102: "2026-12-02T12:00:00Z",
        }


def test_get_latest_updated_on_ignores_empty_strings(tmp_path: Path) -> None:
    db_path = tmp_path / "empty_ts.db"
    init_db(db_path)

    with contextlib.closing(open_connection(db_path)) as conn:
        upsert_issues(
            conn,
            [
                (
                    IssueRecord(
                        id=1,
                        subject="空日時",
                        description=None,
                        url="https://redmine.example.com/issues/1",
                        updated_on="",
                    ),
                    _unit_vec(1),
                )
            ],
        )
        assert get_latest_updated_on(conn) is None

        upsert_issues(
            conn,
            [
                (
                    IssueRecord(
                        id=2,
                        subject="正常日時",
                        description=None,
                        url="https://redmine.example.com/issues/2",
                        updated_on="2026-12-05T09:00:00Z",
                    ),
                    _unit_vec(2),
                )
            ],
        )
        assert get_latest_updated_on(conn) == "2026-12-05T09:00:00Z"
