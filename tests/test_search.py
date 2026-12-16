"""Unit tests for redmine_rag.search."""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest

from redmine_rag.db import IssueRecord, init_db, open_connection, upsert_issues
from redmine_rag.embedding import EMBEDDING_DIM, serialize_custom_fields
from redmine_rag.search import SearchEngine, make_snippet, parse_custom_fields_text


class _KeywordEncoder:
    """Maps specific keywords to orthogonal basis directions for deterministic ranking tests."""

    def encode_documents(
        self,
        texts: Sequence[str],
        *,
        batch_size: int = 32,
    ) -> npt.NDArray[np.float32]:
        assert batch_size > 0
        rows = [self._encode(t) for t in texts]
        return np.vstack(rows).astype(np.float32, copy=False)

    def encode_query(self, text: str) -> npt.NDArray[np.float32]:
        return self._encode(text)

    def _encode(self, text: str) -> npt.NDArray[np.float32]:
        vec = np.zeros(EMBEDDING_DIM, dtype=np.float32)
        if "VPN" in text:
            vec[0] = 1.0
        elif "共有フォルダ" in text:
            vec[1] = 1.0
        else:
            vec[2] = 1.0
        return vec


def test_make_snippet_normalizes_whitespace_and_truncates() -> None:
    assert make_snippet(None) == ""
    assert make_snippet("   \n\t ") == ""
    assert make_snippet("  行1\n\t  行2  ") == "行1 行2"
    assert (
        make_snippet("補足説明", custom_fields_text="現象: エラー\n対応: 再起動")
        == "現象: エラー 対応: 再起動 補足説明"
    )
    assert make_snippet("あいうえおかきくけこ", max_length=6) == "あいうえお…"
    assert make_snippet("あいう", max_length=1) == "…"

    with pytest.raises(ValueError, match="max_length"):
        make_snippet("text", max_length=0)


def test_parse_custom_fields_text_handles_multiline_and_blank() -> None:
    assert parse_custom_fields_text(None) == ()
    assert parse_custom_fields_text("   \n  ") == ()
    parsed = parse_custom_fields_text(
        "現象: エラーが発生\n2行目の補足\n原因: 設定ミス\n対応: 修正した"
    )
    assert parsed == (
        ("現象", "エラーが発生 2行目の補足"),
        ("原因", "設定ミス"),
        ("対応", "修正した"),
    )


def test_json_custom_fields_roundtrip_preserves_colons_and_spaced_names(tmp_path: Path) -> None:
    fields = [
        ("現象", "接続失敗\nERROR: connection refused"),
        ("対応 内容", "サービスを再起動"),
    ]
    serialized = serialize_custom_fields(fields)
    assert serialized is not None
    assert parse_custom_fields_text(serialized) == (
        ("現象", "接続失敗\nERROR: connection refused"),
        ("対応 内容", "サービスを再起動"),
    )

    snippet = make_snippet("補足説明", custom_fields_text=serialized)
    assert (
        snippet == "現象: 接続失敗 ERROR: connection refused 対応 内容: サービスを再起動 補足説明"
    )

    db_path = tmp_path / "json_cf.db"
    encoder = _KeywordEncoder()
    engine = SearchEngine(db_path, encoder, snippet_length=200)
    init_db(db_path)
    with contextlib.closing(open_connection(db_path)) as conn:
        upsert_issues(
            conn,
            [
                (
                    IssueRecord(
                        id=10,
                        subject="VPN障害",
                        description="詳細メモ",
                        url="https://redmine.example.com/issues/10",
                        updated_on="2026-12-10T00:00:00Z",
                        custom_fields_text=serialized,
                    ),
                    encoder.encode_query("VPN"),
                )
            ],
        )

    assert engine.reload() == 1
    hits = engine.search("VPN", top_k=1)
    assert len(hits) == 1
    assert hits[0].custom_fields == (
        ("現象", "接続失敗 ERROR: connection refused"),
        ("対応 内容", "サービスを再起動"),
    )
    assert (
        hits[0].snippet
        == "現象: 接続失敗 ERROR: connection refused 対応 内容: サービスを再起動 詳細メモ"
    )


def test_search_engine_ranks_and_reloads_atomically(tmp_path: Path) -> None:
    db_path = tmp_path / "search.db"
    encoder = _KeywordEncoder()
    engine = SearchEngine(db_path, encoder, snippet_length=20)

    assert engine.reload() == 0
    assert engine.issue_count == 0
    assert engine.search("VPN接続エラー") == []

    rec_vpn = IssueRecord(
        id=1,
        subject="VPN証明書エラー",
        description="VPNに接続できない場合の対処手順。\n証明書の再発行を行う。",
        url="https://redmine.example.com/issues/1",
        updated_on="2026-12-01T00:00:00Z",
        category="株式会社アルファ",
        custom_fields_text="現象: 接続不可\n対応: 証明書再発行",
    )
    rec_share = IssueRecord(
        id=2,
        subject="共有フォルダ権限エラー",
        description="共有フォルダが開けない。",
        url="https://redmine.example.com/issues/2",
        updated_on="2026-12-02T00:00:00Z",
        category="ベータ株式会社",
    )
    rec_vpn2 = IssueRecord(
        id=4,
        subject="VPN接続断",
        description="VPNが切断される。",
        url="https://redmine.example.com/issues/4",
        updated_on="2026-12-04T00:00:00Z",
        category="アルファ支店",
    )
    vec_vpn = encoder.encode_query("VPN")
    vec_share = encoder.encode_query("共有フォルダ")

    with contextlib.closing(open_connection(db_path)) as conn:
        upsert_issues(conn, [(rec_vpn, vec_vpn), (rec_share, vec_share), (rec_vpn2, vec_vpn)])

    # Before reload, snapshot still has 0 items
    assert engine.issue_count == 0
    assert engine.categories == ()

    assert engine.reload() == 3
    assert engine.issue_count == 3
    assert engine.categories == ("アルファ支店", "ベータ株式会社", "株式会社アルファ")

    hits = engine.search("VPNにつながらない", top_k=3)
    assert len(hits) == 3
    assert hits[0].issue_id in {1, 4}
    assert hits[0].score == pytest.approx(1.0)
    assert hits[0].category in {"株式会社アルファ", "アルファ支店"}
    assert hits[2].issue_id == 2
    assert hits[2].score == pytest.approx(0.0)
    assert engine.search("   ") == []

    # Partial match category filter
    filtered_hits = engine.search("VPNにつながらない", top_k=5, category="アルファ")
    assert {h.issue_id for h in filtered_hits} == {1, 4}
    hit_by_id = {h.issue_id: h for h in filtered_hits}
    assert hit_by_id[1].custom_fields == (("現象", "接続不可"), ("対応", "証明書再発行"))
    assert hit_by_id[4].custom_fields == ()
    assert engine.search("VPN", top_k=5, category="存在しないカテゴリ") == []

    # Insert another record and reload
    rec_other = IssueRecord(
        id=3,
        subject="その他",
        description=None,
        url="https://redmine.example.com/issues/3",
        updated_on="2026-12-03T00:00:00Z",
        category=None,
    )
    init_db(db_path)
    with contextlib.closing(open_connection(db_path)) as conn:
        upsert_issues(conn, [(rec_other, encoder.encode_query("other"))])
    assert engine.reload() == 4
    assert len(engine.search("VPN", top_k=1)) == 1

    with pytest.raises(ValueError, match="top_k"):
        engine.search("VPN", top_k=0)


def test_search_engine_breaks_ties_deterministically_by_ascending_issue_id(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "ties.db"
    encoder = _KeywordEncoder()
    engine = SearchEngine(db_path, encoder)
    vec = encoder.encode_query("VPN")

    init_db(db_path)
    with contextlib.closing(open_connection(db_path)) as conn:
        upsert_issues(
            conn,
            [
                (
                    IssueRecord(
                        id=issue_id,
                        subject=f"VPN {issue_id}",
                        description="同一スコア比較用",
                        url=f"https://redmine.example.com/issues/{issue_id}",
                        updated_on="2026-12-01T00:00:00Z",
                    ),
                    vec,
                )
                for issue_id in (30, 10, 40, 20)
            ],
        )

    assert engine.reload() == 4
    assert [hit.issue_id for hit in engine.search("VPN", top_k=4)] == [10, 20, 30, 40]
    assert [hit.issue_id for hit in engine.search("VPN", top_k=2)] == [10, 20]


def test_search_engine_limits_concurrent_encodes(tmp_path: Path) -> None:
    db_path = tmp_path / "sem.db"
    init_db(db_path)
    seed_encoder = _KeywordEncoder()
    with contextlib.closing(open_connection(db_path)) as conn:
        upsert_issues(
            conn,
            [
                (
                    IssueRecord(
                        id=1,
                        subject="VPN",
                        description="test",
                        url="https://redmine.example.com/issues/1",
                        updated_on="2026-12-01T00:00:00Z",
                    ),
                    seed_encoder.encode_query("VPN"),
                )
            ],
        )

    class _SlowEncoder(_KeywordEncoder):
        def __init__(self) -> None:
            self._lock = threading.Lock()
            self.in_flight = 0
            self.max_in_flight = 0

        def encode_query(self, text: str) -> npt.NDArray[np.float32]:
            with self._lock:
                self.in_flight += 1
                self.max_in_flight = max(self.max_in_flight, self.in_flight)
            try:
                time.sleep(0.05)
                return self._encode(text)
            finally:
                with self._lock:
                    self.in_flight -= 1

    slow_encoder = _SlowEncoder()
    engine = SearchEngine(db_path, slow_encoder, max_concurrent_encodes=1)
    assert engine.reload() == 1

    barrier = threading.Barrier(2)

    def worker() -> None:
        barrier.wait(timeout=2.0)
        hits = engine.search("VPN", top_k=1)
        assert len(hits) == 1

    threads = [threading.Thread(target=worker), threading.Thread(target=worker)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)

    assert slow_encoder.max_in_flight == 1

    with pytest.raises(ValueError, match="max_concurrent_encodes"):
        SearchEngine(db_path, slow_encoder, max_concurrent_encodes=0)
