"""API and static UI tests for redmine_rag.api."""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest
from fastapi.testclient import TestClient

from redmine_rag.api import MAX_CATEGORY_LENGTH, MAX_QUERY_LENGTH, create_app
from redmine_rag.config import AppConfig
from redmine_rag.db import IssueRecord, init_db, open_connection, upsert_issues
from redmine_rag.embedding import EMBEDDING_DIM


class _FakeApiEncoder:
    """Deterministic keyword-based encoder for fast API tests."""

    def encode_documents(
        self,
        texts: Sequence[str],
        *,
        batch_size: int = 32,
    ) -> npt.NDArray[np.float32]:
        assert batch_size > 0
        return np.vstack([self._vec(t) for t in texts]).astype(np.float32, copy=False)

    def encode_query(self, text: str) -> npt.NDArray[np.float32]:
        return self._vec(text)

    def _vec(self, text: str) -> npt.NDArray[np.float32]:
        vec = np.zeros(EMBEDDING_DIM, dtype=np.float32)
        if "VPN" in text:
            vec[0] = 0.9
            vec[1] = 0.4358899
        elif "メール" in text:
            vec[2] = 1.0
        else:
            vec[3] = 1.0
        norm = float(np.linalg.norm(vec))
        return (vec / norm).astype(np.float32, copy=False)


def _seed_sample_db(db_path: Path, encoder: _FakeApiEncoder) -> None:
    init_db(db_path)
    items = [
        (
            IssueRecord(
                id=12345,
                subject="VPN証明書エラー",
                description="VPN接続時にクライアント証明書エラーが発生する件の対応。",
                url="https://redmine.example.com/issues/12345",
                updated_on="2026-12-01T00:00:00Z",
                category="ユーザーA株式会社",
                custom_fields_text="現象: VPN接続エラー",
            ),
            encoder.encode_query("VPN"),
        ),
        (
            IssueRecord(
                id=12346,
                subject="メール送信タイムアウト",
                description="大きなファイルを添付するとSMTPがタイムアウトする。",
                url="https://redmine.example.com/issues/12346",
                updated_on="2026-12-02T00:00:00Z",
                category="ユーザーB",
            ),
            encoder.encode_query("メール"),
        ),
    ]
    with contextlib.closing(open_connection(db_path)) as conn:
        upsert_issues(conn, items)


def test_health_search_and_static_ui(tmp_path: Path) -> None:
    db_path = tmp_path / "api.db"
    encoder = _FakeApiEncoder()
    _seed_sample_db(db_path, encoder)

    app = create_app(AppConfig(db_path=db_path), encoder=encoder)
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok", "issues": 2}

        cats = client.get("/categories")
        assert cats.status_code == 200
        assert cats.json() == {"categories": ["ユーザーA株式会社", "ユーザーB"]}

        search_res = client.post("/search", json={"query": "VPN接続エラー", "top_k": 1})
        assert search_res.status_code == 200
        body = search_res.json()
        assert len(body["results"]) == 1
        top_hit = body["results"][0]
        assert set(top_hit.keys()) == {
            "issue_id",
            "title",
            "url",
            "score",
            "updated_on",
            "category",
            "custom_fields",
            "snippet",
        }
        assert top_hit["issue_id"] == 12345
        assert top_hit["title"] == "VPN証明書エラー"
        assert top_hit["url"] == "https://redmine.example.com/issues/12345"
        assert top_hit["score"] == pytest.approx(1.0, abs=1e-3)
        assert top_hit["updated_on"] == "2026-12-01T00:00:00Z"
        assert top_hit["category"] == "ユーザーA株式会社"
        assert top_hit["custom_fields"] == [{"name": "現象", "value": "VPN接続エラー"}]
        assert "現象: VPN接続エラー" in top_hit["snippet"]

        filtered_res = client.post(
            "/search",
            json={"query": "VPN接続エラー", "top_k": 5, "category": "ユーザーB"},
        )
        assert filtered_res.status_code == 200
        assert [r["issue_id"] for r in filtered_res.json()["results"]] == [12346]

        partial_res = client.post(
            "/search",
            json={"query": "VPN接続エラー", "top_k": 5, "category": "ユーザーA"},
        )
        assert partial_res.status_code == 200
        assert [r["issue_id"] for r in partial_res.json()["results"]] == [12345]

        blank_res = client.post("/search", json={"query": "   ", "top_k": 5})
        assert blank_res.status_code == 422

        ui_res = client.get("/")
        assert ui_res.status_code == 200
        assert "text/html" in ui_res.headers["content-type"]
        assert "Redmine 類似チケット検索" in ui_res.text
        assert "category-input" in ui_res.text
        assert "category-options" in ui_res.text
        assert "cf-phenomenon" in ui_res.text
        assert "cf-cause" in ui_res.text
        assert "cf-action" in ui_res.text
        # The UI's character limit must match the API's query max_length.
        assert f'data-max-length="{MAX_QUERY_LENGTH}"' in ui_res.text
        assert f'data-max-length="{MAX_CATEGORY_LENGTH}"' in ui_res.text
        assert 'timeZone: "Asia/Tokyo"' in ui_res.text


@pytest.mark.parametrize("remote_host", ["192.168.1.50", "testclient"])
def test_admin_reload_rejects_non_local_clients(tmp_path: Path, remote_host: str) -> None:
    db_path = tmp_path / "reload_deny.db"
    encoder = _FakeApiEncoder()
    _seed_sample_db(db_path, encoder)

    app = create_app(AppConfig(db_path=db_path), encoder=encoder)
    with TestClient(app, client=(remote_host, 50000)) as client:
        res = client.post("/admin/reload")
        assert res.status_code == 403


@pytest.mark.parametrize("local_host", ["127.0.0.1", "::1"])
def test_admin_reload_allows_ipv4_and_ipv6_loopback(tmp_path: Path, local_host: str) -> None:
    db_path = tmp_path / "reload_allow.db"
    encoder = _FakeApiEncoder()
    _seed_sample_db(db_path, encoder)

    app = create_app(AppConfig(db_path=db_path), encoder=encoder)
    with TestClient(app, client=(local_host, 50000)) as client:
        assert client.get("/health").json() == {"status": "ok", "issues": 2}

        new_issue = IssueRecord(
            id=99999,
            subject="新規VPN障害",
            description="後から同期されたVPNチケット。",
            url="https://redmine.example.com/issues/99999",
            updated_on="2026-12-10T00:00:00Z",
        )
        with contextlib.closing(open_connection(db_path)) as conn:
            upsert_issues(conn, [(new_issue, encoder.encode_query("VPN"))])

        reload_res = client.post("/admin/reload")
        assert reload_res.status_code == 200
        assert reload_res.json() == {"status": "ok", "issues": 3}
        assert client.get("/health").json() == {"status": "ok", "issues": 3}


def test_search_rejects_overlong_query(tmp_path: Path) -> None:
    db_path = tmp_path / "maxlen.db"
    encoder = _FakeApiEncoder()
    _seed_sample_db(db_path, encoder)

    app = create_app(AppConfig(db_path=db_path), encoder=encoder)
    with TestClient(app) as client:
        too_long = client.post("/search", json={"query": "a" * 4001})
        assert too_long.status_code == 422

        boundary_ok = client.post("/search", json={"query": "a" * 4000})
        assert boundary_ok.status_code == 200


def test_search_rate_limiting(tmp_path: Path) -> None:
    db_path = tmp_path / "ratelimit.db"
    encoder = _FakeApiEncoder()
    _seed_sample_db(db_path, encoder)

    limited_app = create_app(
        AppConfig(
            db_path=db_path,
            search_rate_limit_requests=2,
            search_rate_limit_window_seconds=60,
        ),
        encoder=encoder,
    )
    with TestClient(limited_app) as client:
        assert client.post("/search", json={"query": "VPN"}).status_code == 200
        assert client.post("/search", json={"query": "VPN"}).status_code == 200
        third = client.post("/search", json={"query": "VPN"})
        assert third.status_code == 429

    for local_host in ("127.0.0.1", "::1"):
        with TestClient(limited_app, client=(local_host, 50000)) as local_client:
            for _ in range(5):
                assert local_client.post("/search", json={"query": "VPN"}).status_code == 200

    unlimited_app = create_app(
        AppConfig(db_path=db_path, search_rate_limit_requests=0),
        encoder=encoder,
    )
    with TestClient(unlimited_app) as client:
        for _ in range(5):
            assert client.post("/search", json={"query": "VPN"}).status_code == 200


def test_openapi_docs_disabled_by_default_and_configurable(tmp_path: Path) -> None:
    db_path = tmp_path / "docs.db"
    encoder = _FakeApiEncoder()
    _seed_sample_db(db_path, encoder)

    default_app = create_app(AppConfig(db_path=db_path), encoder=encoder)
    with TestClient(default_app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/openapi.json").status_code == 404

    docs_app = create_app(AppConfig(db_path=db_path, enable_docs=True), encoder=encoder)
    with TestClient(docs_app) as client:
        assert client.get("/docs").status_code == 200
        assert client.get("/redoc").status_code == 200
        assert client.get("/openapi.json").status_code == 200
