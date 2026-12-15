"""Unit tests for redmine_rag.sync and WinSW XML template."""

from __future__ import annotations

import contextlib
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx
import numpy as np
import numpy.typing as npt
import pytest

from redmine_rag.db import count_issues, list_issue_ids, load_all_issues, open_connection
from redmine_rag.embedding import EMBEDDING_DIM
from redmine_rag.redmine import RedmineAPIError, RedmineClient
from redmine_rag.sync import ReloadError, sync_issues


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
        "検索文書: VPN接続エラー\n"
        "現象: 接続失敗\n"
        "原因: 期限切れ\n"
        "対応: 証明書再発行\n"
        "詳細1"
    )
    assert len(reload_requests) == 1
    assert reload_requests[0].method == "POST"

    with contextlib.closing(open_connection(db_path)) as conn:
        records, matrix = load_all_issues(conn)
        assert [r.id for r in records] == [1, 2, 3]
        assert records[0].category == "ユーザーA"
        assert records[0].custom_fields_text == "現象: 接続失敗\n原因: 期限切れ\n対応: 証明書再発行"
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

    # Incremental update: cursor should be 2026-12-10T10:00:00Z - 5min = 09:55:00Z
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
        )

    assert seen_filters == [">=2026-12-10T09:55:00Z"]
    assert summary.upserted == 1
    assert summary.total_in_db == 1
    with contextlib.closing(open_connection(db_path)) as conn:
        records, _ = load_all_issues(conn)
        assert records[0].subject == "更新後件名"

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

    # Prune where only id=2 remains visible
    def prune_handler(request: httpx.Request) -> httpx.Response:
        ts = "2026-12-01T00:00:00Z"
        return httpx.Response(
            200,
            json={
                "issues": [
                    {"id": 2, "subject": "B", "description": "B", "updated_on": ts},
                ],
                "total_count": 1,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(prune_handler),
    ) as client:
        summary = sync_issues(client, db_path, mode="prune")

    assert summary.deleted == 2
    assert summary.total_in_db == 1
    with contextlib.closing(open_connection(db_path)) as conn:
        assert list_issue_ids(conn) == {2}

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

    env_names = {elem.attrib["name"] for elem in root.findall("env")}
    assert env_names == {"DB_PATH", "MAX_TEXT_LENGTH", "HOST", "PORT"}
    assert "REDMINE_API_KEY" not in env_names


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
