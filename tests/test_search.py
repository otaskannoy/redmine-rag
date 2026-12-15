"""Unit tests for redmine_rag.search."""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest

from redmine_rag.db import IssueRecord, init_db, open_connection, upsert_issues
from redmine_rag.embedding import EMBEDDING_DIM
from redmine_rag.search import SearchEngine, make_snippet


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
    assert make_snippet("あいうえおかきくけこ", max_length=6) == "あいうえお…"
    assert make_snippet("あいう", max_length=1) == "…"

    with pytest.raises(ValueError, match="max_length"):
        make_snippet("text", max_length=0)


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
    )
    rec_share = IssueRecord(
        id=2,
        subject="共有フォルダ権限エラー",
        description="共有フォルダが開けない。",
        url="https://redmine.example.com/issues/2",
        updated_on="2026-12-02T00:00:00Z",
    )
    vec_vpn = encoder.encode_query("VPN")
    vec_share = encoder.encode_query("共有フォルダ")

    with contextlib.closing(open_connection(db_path)) as conn:
        upsert_issues(conn, [(rec_vpn, vec_vpn), (rec_share, vec_share)])

    # Before reload, snapshot still has 0 items
    assert engine.issue_count == 0

    assert engine.reload() == 2
    assert engine.issue_count == 2

    hits = engine.search("VPNにつながらない", top_k=2)
    assert len(hits) == 2
    assert hits[0].issue_id == 1
    assert hits[0].score == pytest.approx(1.0)
    assert hits[0].snippet == "VPNに接続できない場合の対処手順。 …"
    assert len(hits[0].snippet) == 20
    assert hits[1].issue_id == 2
    assert hits[1].score == pytest.approx(0.0)
    assert engine.search("   ") == []

    # Insert another record and reload
    rec_other = IssueRecord(
        id=3,
        subject="その他",
        description=None,
        url="https://redmine.example.com/issues/3",
        updated_on="2026-12-03T00:00:00Z",
    )
    init_db(db_path)
    with contextlib.closing(open_connection(db_path)) as conn:
        upsert_issues(conn, [(rec_other, encoder.encode_query("other"))])
    assert engine.reload() == 3
    assert len(engine.search("VPN", top_k=1)) == 1

    with pytest.raises(ValueError, match="top_k"):
        engine.search("VPN", top_k=0)
