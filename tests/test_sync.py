"""Unit tests for redmine_rag.sync and WinSW XML template."""

from __future__ import annotations

import contextlib
import json
import logging
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import numpy.typing as npt
import pytest

from redmine_rag.db import (
    IssueRecord,
    count_issues,
    get_sync_state,
    init_db,
    list_issue_ids,
    load_all_issues,
    open_connection,
    upsert_issues,
)
from redmine_rag.embedding import EMBEDDING_DIM
from redmine_rag.redmine import RedmineAPIError, RedmineClient
from redmine_rag.sync import (
    SYNC_STATE_LAST_SUCCESS_KEY,
    ReloadError,
    SyncLockError,
    _acquire_sync_lock,
    sync_issues,
    trigger_reload,
)


class _FakeSyncEncoder:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def encode_documents(
        self,
        texts: Sequence[str],
        *,
        batch_size: int = 32,
    ) -> npt.NDArray[np.float32]:
        assert batch_size > 0
        self.calls.append(list(texts))
        vecs = np.zeros((len(texts), EMBEDDING_DIM), dtype=np.float32)
        for idx, text in enumerate(texts):
            vecs[idx, 0 if "VPN" in text else 1] = 1.0
        return vecs

    def encode_query(self, text: str) -> npt.NDArray[np.float32]:
        return self.encode_documents([text], batch_size=1)[0]


def test_full_sync_chunks_and_triggers_reload(tmp_path: Path) -> None:
    db_path = tmp_path / "sync.db"
    encoder = _FakeSyncEncoder()
    reload_requests: list[httpx.Request] = []
    progress_calls: list[tuple[int, int]] = []

    def redmine_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["project_id"] == "support-project"
        offset = int(request.url.params["offset"])
        if offset == 0:
            return httpx.Response(
                200,
                json={
                    "issues": [
                        {
                            "id": 1,
                            "subject": "VPN接続エラー",
                            "description": "詳細1",
                            "updated_on": "2026-12-01T00:00:00Z",
                            "category": {"id": 1, "name": "ユーザーA"},
                            "custom_fields": [
                                {"id": 10, "name": "対応", "value": "証明書再発行"},
                                {"id": 11, "name": "現象", "value": "接続失敗"},
                                {"id": 12, "name": "原因", "value": "期限切れ"},
                                {"id": 13, "name": "その他", "value": "対象外"},
                            ],
                        },
                        {
                            "id": 2,
                            "subject": "共有フォルダ",
                            "description": "詳細2",
                            "updated_on": "2026-12-02T00:00:00Z",
                        },
                    ],
                    "total_count": 3,
                },
            )
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 3,
                        "subject": "VPN証明書",
                        "description": None,
                        "updated_on": "2026-12-03T00:00:00Z",
                    }
                ],
                "total_count": 3,
            },
        )

    def reload_handler(request: httpx.Request) -> httpx.Response:
        reload_requests.append(request)
        return httpx.Response(200, json={"status": "ok", "issues": 3})

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(redmine_handler),
    ) as client:
        summary = sync_issues(
            client,
            db_path,
            encoder=encoder,
            mode="full",
            page_size=2,
            commit_chunk_size=2,
            project_id="support-project",
            reload_url="http://127.0.0.1:8000/admin/reload",
            reload_transport=httpx.MockTransport(reload_handler),
            now_fn=lambda: datetime(2026, 12, 15, 0, 0, 0, tzinfo=UTC),
            on_progress=lambda f, u: progress_calls.append((f, u)),
        )

    assert summary.mode == "full"
    assert summary.fetched == 3
    assert summary.upserted == 3
    assert progress_calls == [(2, 2), (3, 3)]
    assert summary.deleted == 0
    assert summary.total_in_db == 3
    assert summary.reloaded_issues == 3
    assert len(encoder.calls) == 2
    assert encoder.calls[0][0] == (
        "検索文書: VPN接続エラー\n現象: 接続失敗\n原因: 期限切れ\n対応: 証明書再発行\n詳細1"
    )
    assert len(reload_requests) == 1
    assert reload_requests[0].method == "POST"

    with contextlib.closing(open_connection(db_path)) as conn:
        records, matrix = load_all_issues(conn)
        assert [r.id for r in records] == [1, 2, 3]
        assert records[0].category == "ユーザーA"
        assert records[0].custom_fields_text is not None
        assert json.loads(records[0].custom_fields_text) == [
            {"name": "現象", "value": "接続失敗"},
            {"name": "原因", "value": "期限切れ"},
            {"name": "対応", "value": "証明書再発行"},
        ]
        assert records[1].category is None
        assert matrix.shape == (3, EMBEDDING_DIM)


def test_incremental_sync_uses_latest_updated_on_minus_margin_and_skips_empty_encode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "inc.db"
    encoder = _FakeSyncEncoder()

    def initial_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["updated_on"] == ">=2021-12-16T00:00:00Z"
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 10,
                        "subject": "初期件名",
                        "description": "初期本文",
                        "updated_on": "2026-12-10T10:00:00Z",
                    }
                ],
                "total_count": 1,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(initial_handler),
    ) as client:
        sync_issues(
            client,
            db_path,
            encoder=encoder,
            mode="incremental",
            now_fn=lambda: datetime(2026, 12, 15, 0, 0, 0, tzinfo=UTC),
        )

    # Incremental update: cursor uses persisted sync_started_at (00:00:00Z) - 5min = 23:55:00Z
    seen_filters: list[str] = []

    def delta_handler(request: httpx.Request) -> httpx.Response:
        seen_filters.append(request.url.params["updated_on"])
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 10,
                        "subject": "更新後件名",
                        "description": "更新後本文",
                        "updated_on": "2026-12-11T08:00:00Z",
                    }
                ],
                "total_count": 1,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(delta_handler),
    ) as client:
        summary = sync_issues(
            client,
            db_path,
            encoder=encoder,
            mode="incremental",
            margin_minutes=5,
            now_fn=lambda: datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC),
        )

    assert seen_filters == [">=2026-12-14T23:55:00Z"]
    assert summary.upserted == 1
    assert summary.total_in_db == 1
    with contextlib.closing(open_connection(db_path)) as conn:
        records, _ = load_all_issues(conn)
        assert records[0].subject == "更新後件名"
        assert get_sync_state(conn, SYNC_STATE_LAST_SUCCESS_KEY) == "2026-12-15T12:00:00Z"

    # Zero-diff incremental run must NOT instantiate RuriEncoder when encoder=None
    def fail_encoder_init(*args: object, **kwargs: object) -> object:
        raise AssertionError("RuriEncoder should not be initialized when 0 issues fetched")

    monkeypatch.setattr("redmine_rag.sync.RuriEncoder", fail_encoder_init)

    def empty_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"issues": [], "total_count": 0})

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(empty_handler),
    ) as client:
        empty_summary = sync_issues(client, db_path, mode="incremental")

    assert empty_summary.fetched == 0
    assert empty_summary.upserted == 0
    assert empty_summary.total_in_db == 1


def test_prune_mode_and_empty_guard(tmp_path: Path) -> None:
    db_path = tmp_path / "prune.db"
    encoder = _FakeSyncEncoder()

    def seed_handler(request: httpx.Request) -> httpx.Response:
        ts = "2026-12-01T00:00:00Z"
        return httpx.Response(
            200,
            json={
                "issues": [
                    {"id": 1, "subject": "A", "description": "A", "updated_on": ts},
                    {"id": 2, "subject": "B", "description": "B", "updated_on": ts},
                    {"id": 3, "subject": "C", "description": "C", "updated_on": ts},
                ],
                "total_count": 3,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(seed_handler),
    ) as client:
        sync_issues(client, db_path, encoder=encoder, mode="full")

    # Prune where 2 of 3 remain visible (33.3% <= default 50% ratio guard)
    def prune_handler(request: httpx.Request) -> httpx.Response:
        ts = "2026-12-01T00:00:00Z"
        return httpx.Response(
            200,
            json={
                "issues": [
                    {"id": 2, "subject": "B", "description": "B", "updated_on": ts},
                    {"id": 3, "subject": "C", "description": "C", "updated_on": ts},
                ],
                "total_count": 2,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(prune_handler),
    ) as client:
        summary = sync_issues(client, db_path, mode="prune")

    assert summary.deleted == 1
    assert summary.total_in_db == 2
    with contextlib.closing(open_connection(db_path)) as conn:
        assert list_issue_ids(conn) == {2, 3}

    # Prune exceeding max_prune_ratio (removing 2 of 2 = 100%, wait: test 1 of 3 visible -> 66.7%)
    # Reseed id=1 so DB has 3 issues again, then return only id=2 (2/3 = 66.7% > 50%).
    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(seed_handler),
    ) as client:
        sync_issues(client, db_path, encoder=encoder, mode="full")

    def excessive_prune_handler(request: httpx.Request) -> httpx.Response:
        ts = "2026-12-01T00:00:00Z"
        return httpx.Response(
            200,
            json={
                "issues": [{"id": 2, "subject": "B", "description": "B", "updated_on": ts}],
                "total_count": 1,
            },
        )

    with (
        RedmineClient(
            "https://redmine.example.com",
            "key",
            transport=httpx.MockTransport(excessive_prune_handler),
        ) as client,
        pytest.raises(RedmineAPIError, match="max_prune_ratio"),
    ):
        sync_issues(client, db_path, mode="prune")

    with contextlib.closing(open_connection(db_path)) as conn:
        assert list_issue_ids(conn) == {1, 2, 3}

    # force_prune=True overrides max_prune_ratio
    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(excessive_prune_handler),
    ) as client:
        forced_ratio = sync_issues(client, db_path, mode="prune", force_prune=True)

    assert forced_ratio.deleted == 2
    assert forced_ratio.total_in_db == 1

    # Empty remote response raises unless allow_empty_prune=True
    def empty_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"issues": [], "total_count": 0})

    with (
        RedmineClient(
            "https://redmine.example.com",
            "key",
            transport=httpx.MockTransport(empty_handler),
        ) as client,
        pytest.raises(RedmineAPIError, match="Refusing to prune"),
    ):
        sync_issues(client, db_path, mode="prune")

    with contextlib.closing(open_connection(db_path)) as conn:
        assert count_issues(conn) == 1

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(empty_handler),
    ) as client:
        forced = sync_issues(client, db_path, mode="prune", allow_empty_prune=True)

    assert forced.deleted == 1
    assert forced.total_in_db == 0


def test_reload_error_on_non_200(tmp_path: Path) -> None:
    db_path = tmp_path / "reload_err.db"

    def empty_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"issues": [], "total_count": 0})

    def bad_reload(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"detail": "Forbidden"})

    with (
        RedmineClient(
            "https://redmine.example.com",
            "key",
            transport=httpx.MockTransport(empty_handler),
        ) as client,
        pytest.raises(ReloadError, match="HTTP 403"),
    ):
        sync_issues(
            client,
            db_path,
            mode="incremental",
            reload_url="http://127.0.0.1:8000/admin/reload",
            reload_transport=httpx.MockTransport(bad_reload),
        )


def test_winsw_xml_template_is_valid_and_has_expected_config() -> None:
    xml_path = Path(__file__).resolve().parent.parent / "deploy" / "winsw" / "redmine-rag.xml"
    tree = ET.parse(xml_path)
    root = tree.getroot()
    assert root.tag == "service"

    executable_text = root.findtext("executable") or ""
    assert executable_text.endswith("redmine-rag-server.exe")

    env_map = {elem.attrib["name"]: elem.attrib["value"] for elem in root.findall("env")}
    assert set(env_map.keys()) == {"DB_PATH", "MAX_TEXT_LENGTH", "HOST", "PORT", "HF_HOME"}
    assert env_map["HF_HOME"] == "%BASE%\\cache\\huggingface"
    assert "REDMINE_API_KEY" not in env_map


def test_private_issues_are_excluded_and_deleted_when_made_private(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "private.db"
    encoder = _FakeSyncEncoder()

    def full_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 1,
                        "subject": "公開チケット",
                        "description": "公開内容",
                        "updated_on": "2026-12-01T00:00:00Z",
                        "is_private": False,
                    },
                    {
                        "id": 2,
                        "subject": "最初からプライベート",
                        "description": "非公開内容",
                        "updated_on": "2026-12-02T00:00:00Z",
                        "is_private": True,
                    },
                ],
                "total_count": 2,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(full_handler),
    ) as client:
        full_summary = sync_issues(client, db_path, encoder=encoder, mode="full")

    assert full_summary.fetched == 2
    assert full_summary.upserted == 1
    assert full_summary.skipped_private == 1
    assert full_summary.total_in_db == 1
    assert encoder.calls == [["検索文書: 公開チケット\n公開内容"]]
    with contextlib.closing(open_connection(db_path)) as conn:
        assert list_issue_ids(conn) == {1}

    # Incremental update where ticket #1 becomes private -> deleted immediately without encoder
    def fail_encoder_init(*args: object, **kwargs: object) -> object:
        raise AssertionError("RuriEncoder should not be initialized when all issues are private")

    monkeypatch.setattr("redmine_rag.sync.RuriEncoder", fail_encoder_init)

    def privatized_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 1,
                        "subject": "公開チケット",
                        "description": "非公開化",
                        "updated_on": "2026-12-03T00:00:00Z",
                        "is_private": True,
                    }
                ],
                "total_count": 1,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(privatized_handler),
    ) as client:
        inc_summary = sync_issues(client, db_path, mode="incremental")

    assert inc_summary.fetched == 1
    assert inc_summary.upserted == 0
    assert inc_summary.skipped_private == 1
    assert inc_summary.deleted == 1
    assert inc_summary.total_in_db == 0


def test_prune_removes_issues_marked_private(tmp_path: Path) -> None:
    db_path = tmp_path / "prune_priv.db"
    encoder = _FakeSyncEncoder()

    def seed_handler(request: httpx.Request) -> httpx.Response:
        ts = "2026-12-01T00:00:00Z"
        return httpx.Response(
            200,
            json={
                "issues": [
                    {"id": 10, "subject": "P10", "description": "OK", "updated_on": ts},
                    {"id": 20, "subject": "P20", "description": "OK", "updated_on": ts},
                ],
                "total_count": 2,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(seed_handler),
    ) as client:
        sync_issues(client, db_path, encoder=encoder, mode="full")

    def prune_handler(request: httpx.Request) -> httpx.Response:
        ts = "2026-12-01T00:00:00Z"
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 10,
                        "subject": "P10",
                        "description": "OK",
                        "updated_on": ts,
                        "is_private": False,
                    },
                    {
                        "id": 20,
                        "subject": "P20",
                        "description": "OK",
                        "updated_on": ts,
                        "is_private": True,
                    },
                ],
                "total_count": 2,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(prune_handler),
    ) as client:
        summary = sync_issues(client, db_path, mode="prune")

    assert summary.deleted == 1
    assert summary.total_in_db == 1
    with contextlib.closing(open_connection(db_path)) as conn:
        assert list_issue_ids(conn) == {10}


def test_incremental_sync_mid_run_failure_preserves_cursor(tmp_path: Path) -> None:
    db_path = tmp_path / "cursor_fail.db"
    encoder = _FakeSyncEncoder()

    def ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 1,
                        "subject": "初期",
                        "description": "A",
                        "updated_on": "2026-12-01T00:00:00Z",
                    }
                ],
                "total_count": 1,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(ok_handler),
    ) as client:
        sync_issues(
            client,
            db_path,
            encoder=encoder,
            mode="incremental",
            now_fn=lambda: datetime(2026, 12, 10, 0, 0, 0, tzinfo=UTC),
        )

    def failing_page2_handler(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params["offset"])
        if offset == 0:
            return httpx.Response(
                200,
                json={
                    "issues": [
                        {
                            "id": 2,
                            "subject": "途中成功",
                            "description": "B",
                            "updated_on": "2026-12-12T00:00:00Z",
                        }
                    ],
                    "total_count": 2,
                },
            )
        return httpx.Response(500, json={"error": "boom"})

    with (
        RedmineClient(
            "https://redmine.example.com",
            "key",
            max_retries=0,
            transport=httpx.MockTransport(failing_page2_handler),
        ) as client,
        pytest.raises(RedmineAPIError, match="HTTP 500"),
    ):
        sync_issues(
            client,
            db_path,
            encoder=encoder,
            mode="incremental",
            page_size=1,
            commit_chunk_size=1,
            now_fn=lambda: datetime(2026, 12, 15, 0, 0, 0, tzinfo=UTC),
        )

    # Cursor must remain at 2026-12-10T00:00:00Z despite chunk #2 committing
    seen_filters: list[str] = []

    def check_cursor_handler(request: httpx.Request) -> httpx.Response:
        seen_filters.append(request.url.params["updated_on"])
        return httpx.Response(200, json={"issues": [], "total_count": 0})

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(check_cursor_handler),
    ) as client:
        sync_issues(
            client,
            db_path,
            mode="incremental",
            margin_minutes=5,
            now_fn=lambda: datetime(2026, 12, 15, 6, 0, 0, tzinfo=UTC),
        )

    assert seen_filters == [">=2026-12-09T23:55:00Z"]
    with contextlib.closing(open_connection(db_path)) as conn:
        assert get_sync_state(conn, SYNC_STATE_LAST_SUCCESS_KEY) == "2026-12-15T06:00:00Z"


def test_incremental_without_cursor_scans_lookback_window_and_skips_unchanged(
    tmp_path: Path,
) -> None:
    """A DB with issues but no cursor (e.g. after an interrupted `full`) is rescanned."""
    db_path = tmp_path / "no_cursor.db"
    init_db(db_path)
    vec = np.zeros(EMBEDDING_DIM, dtype=np.float32)
    vec[0] = 1.0
    with contextlib.closing(open_connection(db_path)) as conn:
        upsert_issues(
            conn,
            [
                (
                    IssueRecord(
                        id=1,
                        subject="取得済み",
                        description="test",
                        url="https://redmine.example.com/issues/1",
                        updated_on="2099-01-01T00:00:00Z",
                    ),
                    vec,
                ),
                (
                    IssueRecord(
                        id=2,
                        subject="日時欠落",
                        description="test",
                        url="https://redmine.example.com/issues/2",
                        updated_on="",
                    ),
                    vec,
                ),
            ],
        )
        assert get_sync_state(conn, SYNC_STATE_LAST_SUCCESS_KEY) is None

    seen_filters: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_filters.append(request.url.params["updated_on"])
        return httpx.Response(
            200,
            json={
                "issues": [
                    {"id": 1, "subject": "取得済み", "updated_on": "2099-01-01T00:00:00Z"},
                    {"id": 2, "subject": "日時あり", "updated_on": "2023-05-01T00:00:00Z"},
                    {"id": 3, "subject": "未取得", "updated_on": "2023-06-01T00:00:00Z"},
                ],
                "total_count": 3,
            },
        )

    encoder = _FakeSyncEncoder()
    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(handler),
    ) as client:
        summary = sync_issues(
            client,
            db_path,
            encoder=encoder,
            mode="incremental",
            lookback_days=10,
            now_fn=lambda: datetime(2026, 12, 15, 1, 0, 0, tzinfo=UTC),
        )

    # lookback_cutoff, not MAX(updated_on): issues older than the newest stored one
    # are still fetched.
    assert seen_filters == [">=2026-12-05T01:00:00Z"]
    assert summary.skipped_unchanged == 1
    assert summary.upserted == 2
    assert [len(call) for call in encoder.calls] == [2]
    with contextlib.closing(open_connection(db_path)) as conn:
        assert list_issue_ids(conn) == {1, 2, 3}
        assert get_sync_state(conn, SYNC_STATE_LAST_SUCCESS_KEY) == "2026-12-15T01:00:00Z"


def test_private_issue_deleted_immediately_and_reloaded_on_partial_failure(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    db_path = tmp_path / "private_fail.db"
    encoder = _FakeSyncEncoder()

    def seed_handler(request: httpx.Request) -> httpx.Response:
        ts = "2026-12-01T00:00:00Z"
        return httpx.Response(
            200,
            json={
                "issues": [
                    {"id": 1, "subject": "A", "description": "A", "updated_on": ts},
                    {"id": 2, "subject": "B", "description": "B", "updated_on": ts},
                ],
                "total_count": 2,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(seed_handler),
    ) as client:
        sync_issues(client, db_path, encoder=encoder, mode="full")

    def fail_after_private(target_id: int) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            offset = int(request.url.params["offset"])
            if offset == 0:
                return httpx.Response(
                    200,
                    json={
                        "issues": [
                            {
                                "id": target_id,
                                "subject": "非公開",
                                "description": "秘密",
                                "updated_on": "2026-12-05T00:00:00Z",
                                "is_private": True,
                            }
                        ],
                        "total_count": 2,
                    },
                )
            return httpx.Response(500, json={"error": "redmine down"})

        return httpx.MockTransport(handler)

    reload_calls: list[httpx.Request] = []

    def reload_ok(request: httpx.Request) -> httpx.Response:
        reload_calls.append(request)
        return httpx.Response(200, json={"status": "ok", "issues": 1})

    with (
        RedmineClient(
            "https://redmine.example.com",
            "key",
            max_retries=0,
            transport=fail_after_private(1),
        ) as client,
        pytest.raises(RedmineAPIError, match="HTTP 500"),
    ):
        sync_issues(
            client,
            db_path,
            mode="incremental",
            page_size=1,
            reload_url="http://127.0.0.1:8000/admin/reload",
            reload_transport=httpx.MockTransport(reload_ok),
        )

    assert len(reload_calls) == 1
    with contextlib.closing(open_connection(db_path)) as conn:
        assert list_issue_ids(conn) == {2}

    # Reload failure must NOT mask the original RedmineAPIError
    def reload_fail(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"detail": "unavailable"})

    with (
        caplog.at_level(logging.WARNING, logger="redmine_rag.sync"),
        RedmineClient(
            "https://redmine.example.com",
            "key",
            max_retries=0,
            transport=fail_after_private(2),
        ) as client,
        pytest.raises(RedmineAPIError, match="HTTP 500"),
    ):
        sync_issues(
            client,
            db_path,
            mode="incremental",
            page_size=1,
            reload_url="http://127.0.0.1:8000/admin/reload",
            reload_transport=httpx.MockTransport(reload_fail),
        )

    with contextlib.closing(open_connection(db_path)) as conn:
        assert list_issue_ids(conn) == set()
    assert any("Best-effort reload" in rec.message for rec in caplog.records)


def test_full_sync_skips_unchanged_and_supports_force_reembed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = tmp_path / "full_skip.db"
    encoder = _FakeSyncEncoder()
    updated_on_2 = "2026-12-02T00:00:00Z"

    def full_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 1,
                        "subject": "VPN",
                        "description": "1",
                        "updated_on": "2026-12-01T00:00:00Z",
                    },
                    {
                        "id": 2,
                        "subject": "メール",
                        "description": "2",
                        "updated_on": updated_on_2,
                    },
                ],
                "total_count": 2,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(full_handler),
    ) as client:
        first = sync_issues(client, db_path, encoder=encoder, mode="full")
    assert first.upserted == 2
    assert first.skipped_unchanged == 0

    def fail_encoder_init(*args: object, **kwargs: object) -> object:
        raise AssertionError("RuriEncoder should not be initialized when all issues are unchanged")

    monkeypatch.setattr("redmine_rag.sync.RuriEncoder", fail_encoder_init)
    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(full_handler),
    ) as client:
        second = sync_issues(client, db_path, mode="full")
    assert second.fetched == 2
    assert second.upserted == 0
    assert second.skipped_unchanged == 2

    # Updating ticket #2 re-embeds only #2
    updated_on_2 = "2026-12-03T00:00:00Z"
    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(full_handler),
    ) as client:
        third = sync_issues(client, db_path, encoder=encoder, mode="full")
    assert third.upserted == 1
    assert third.skipped_unchanged == 1

    # force_reembed=True re-embeds all even with unchanged timestamps
    encoder.calls.clear()
    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(full_handler),
    ) as client:
        fourth = sync_issues(client, db_path, encoder=encoder, mode="full", force_reembed=True)
    assert fourth.upserted == 2
    assert fourth.skipped_unchanged == 0
    assert len(encoder.calls) == 1
    assert len(encoder.calls[0]) == 2


def test_sync_lock_blocks_concurrent_sync_and_releases_after(tmp_path: Path) -> None:
    db_path = tmp_path / "locked.db"

    def empty_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"issues": [], "total_count": 0})

    with (
        _acquire_sync_lock(db_path),
        RedmineClient(
            "https://redmine.example.com",
            "key",
            transport=httpx.MockTransport(empty_handler),
        ) as client,
        pytest.raises(SyncLockError, match="already running"),
    ):
        sync_issues(client, db_path, mode="incremental")

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(empty_handler),
    ) as client:
        summary = sync_issues(client, db_path, mode="incremental")
    assert summary.total_in_db == 0


def _paged_issue_handler(
    issues: list[dict[str, object]],
    *,
    fail_from_offset: int | None = None,
    requests: list[tuple[str, int]] | None = None,
) -> httpx.MockTransport:
    """Fake /issues.json honouring updated_on>=, sort=id:asc, offset and limit."""

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        offset = int(params["offset"])
        limit = int(params["limit"])
        since = params["updated_on"].removeprefix(">=")
        if requests is not None:
            requests.append((since, offset))
        if fail_from_offset is not None and offset >= fail_from_offset:
            return httpx.Response(500, json={"error": "boom"})
        matched = sorted(
            (issue for issue in issues if str(issue["updated_on"]) >= since),
            key=lambda issue: int(str(issue["id"])),
        )
        return httpx.Response(
            200,
            json={"issues": matched[offset : offset + limit], "total_count": len(matched)},
        )

    return httpx.MockTransport(handler)


@pytest.mark.parametrize("with_smoke_cursor", [False, True])
def test_incremental_after_interrupted_full_fills_missing_issues(
    tmp_path: Path, with_smoke_cursor: bool
) -> None:
    """Regression for #5: `incremental` after an interrupted `full` must not leave gaps."""
    db_path = tmp_path / "interrupted_full.db"
    # 30 issues in id order; most were last updated long ago, a few recently.
    issues: list[dict[str, object]] = [
        {
            "id": issue_id,
            "subject": f"件名{issue_id}",
            "updated_on": (
                "2026-12-14T00:00:00Z"
                if issue_id % 10 == 0
                else f"2023-01-{issue_id:02d}T00:00:00Z"
            ),
        }
        for issue_id in range(1, 31)
    ]
    encoder = _FakeSyncEncoder()

    if with_smoke_cursor:
        # 7-day smoke run first: records a cursor and stores only the recent issues.
        with RedmineClient(
            "https://redmine.example.com",
            "key",
            transport=_paged_issue_handler(issues),
        ) as client:
            smoke = sync_issues(
                client,
                db_path,
                encoder=encoder,
                mode="full",
                lookback_days=7,
                page_size=10,
                now_fn=lambda: datetime(2026, 12, 15, 0, 0, 0, tzinfo=UTC),
            )
        assert smoke.total_in_db == 3
        with contextlib.closing(open_connection(db_path)) as conn:
            assert get_sync_state(conn, SYNC_STATE_LAST_SUCCESS_KEY) == "2026-12-15T00:00:00Z"

    # Full run fails on the 4th page (offset 15, page_size 10, overlap 5).
    with (
        RedmineClient(
            "https://redmine.example.com",
            "key",
            max_retries=0,
            transport=_paged_issue_handler(issues, fail_from_offset=15),
        ) as client,
        pytest.raises(RedmineAPIError, match="HTTP 500"),
    ):
        sync_issues(
            client,
            db_path,
            encoder=encoder,
            mode="full",
            page_size=10,
            commit_chunk_size=5,
            now_fn=lambda: datetime(2026, 12, 15, 6, 0, 0, tzinfo=UTC),
        )

    with contextlib.closing(open_connection(db_path)) as conn:
        stored_before = list_issue_ids(conn)
        # The interrupted full must leave no cursor behind, even the smoke run's one.
        assert get_sync_state(conn, SYNC_STATE_LAST_SUCCESS_KEY) is None
    # Chunks of 5 committed before the failure; ids beyond the 3rd page were never seen.
    assert stored_before >= set(range(1, 16))
    assert not stored_before >= set(range(21, 31))

    requests: list[tuple[str, int]] = []
    encoder.calls.clear()
    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=_paged_issue_handler(issues, requests=requests),
    ) as client:
        summary = sync_issues(
            client,
            db_path,
            encoder=encoder,
            mode="incremental",
            page_size=10,
            now_fn=lambda: datetime(2026, 12, 16, 0, 0, 0, tzinfo=UTC),
        )

    with contextlib.closing(open_connection(db_path)) as conn:
        assert list_issue_ids(conn) == set(range(1, 31))
        assert get_sync_state(conn, SYNC_STATE_LAST_SUCCESS_KEY) == "2026-12-16T00:00:00Z"
    # Scanned from lookback_cutoff (5 years) and only embedded the missing issues.
    assert {since for since, _ in requests} == {"2021-12-17T00:00:00Z"}
    missing = set(range(1, 31)) - stored_before
    assert summary.upserted == len(missing)
    assert summary.skipped_unchanged == 30 - len(missing)
    assert sum(len(call) for call in encoder.calls) == len(missing)

    # Back to normal: the next incremental run starts from the new cursor.
    requests.clear()
    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=_paged_issue_handler(issues, requests=requests),
    ) as client:
        sync_issues(
            client,
            db_path,
            encoder=encoder,
            mode="incremental",
            page_size=10,
            margin_minutes=5,
            now_fn=lambda: datetime(2026, 12, 17, 0, 0, 0, tzinfo=UTC),
        )
    assert {since for since, _ in requests} == {"2026-12-15T23:55:00Z"}


def test_full_sync_reports_progress_even_when_all_issues_are_skipped(tmp_path: Path) -> None:
    db_path = tmp_path / "skip_progress.db"
    encoder = _FakeSyncEncoder()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 1,
                        "subject": "A",
                        "description": "1",
                        "updated_on": "2026-12-01T00:00:00Z",
                    },
                    {
                        "id": 2,
                        "subject": "B",
                        "description": "2",
                        "updated_on": "2026-12-02T00:00:00Z",
                    },
                    {
                        "id": 3,
                        "subject": "C",
                        "description": "3",
                        "updated_on": "2026-12-03T00:00:00Z",
                    },
                ],
                "total_count": 3,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(handler),
    ) as client:
        sync_issues(client, db_path, encoder=encoder, mode="full", commit_chunk_size=2)

    progress_calls: list[tuple[int, int]] = []
    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(handler),
    ) as client:
        summary = sync_issues(
            client,
            db_path,
            mode="full",
            commit_chunk_size=2,
            on_progress=lambda f, u: progress_calls.append((f, u)),
        )

    assert summary.skipped_unchanged == 3
    assert summary.upserted == 0
    assert progress_calls == [(2, 0), (3, 0)]


@pytest.mark.parametrize("proxy_var", ["HTTP_PROXY", "http_proxy", "ALL_PROXY"])
def test_trigger_reload_ignores_proxy_env(monkeypatch: pytest.MonkeyPatch, proxy_var: str) -> None:
    for var in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv(proxy_var, "http://proxy.invalid:3128")
    reload_hosts: list[str] = []

    def reload_handler(request: httpx.Request) -> httpx.Response:
        reload_hosts.append(request.url.host)
        return httpx.Response(200, json={"issues": 7})

    class _DirectTransportClient(httpx.Client):
        """Build the client exactly as production does (transport=None, so env
        proxies are honoured unless trust_env=False), then replace only the
        direct transport. A proxy mount, if any, would still take precedence
        and fail to reach proxy.invalid."""

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self._transport = httpx.MockTransport(reload_handler)

    monkeypatch.setattr(httpx, "Client", _DirectTransportClient)

    assert trigger_reload("http://127.0.0.1:8000/admin/reload") == 7
    assert reload_hosts == ["127.0.0.1"]
