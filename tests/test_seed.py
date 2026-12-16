"""Unit tests for redmine_rag.seed."""

from __future__ import annotations

import contextlib
import json
from pathlib import Path

import numpy as np
import pytest

from redmine_rag.db import count_issues, load_all_issues, open_connection
from redmine_rag.embedding import EMBEDDING_DIM
from redmine_rag.search import parse_custom_fields_text
from redmine_rag.seed import (
    DEFAULT_SEED_DB_PATH,
    generate_dummy_records,
    main,
    parse_args,
    seed_dummy_data,
)


def test_generate_dummy_records_creates_expected_count_and_urls() -> None:
    generated = generate_dummy_records(12, base_url="https://redmine.example.com/")
    assert len(generated) == 12
    first_rec, first_cfs = generated[0]
    assert first_rec.id == 10001
    assert first_rec.url == "https://redmine.example.com/issues/10001"
    assert first_rec.category == "ユーザーA"
    assert first_rec.custom_fields_text is not None
    parsed_json = json.loads(first_rec.custom_fields_text)
    assert isinstance(parsed_json, list)
    assert dict(parse_custom_fields_text(first_rec.custom_fields_text))["現象"]
    assert len(first_cfs) == 3
    assert generated[10][0].subject.endswith("（事例11）")

    with pytest.raises(ValueError, match="count"):
        generate_dummy_records(0)


def test_seed_dummy_data_with_fake_vectors_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "dummy.db"
    first = seed_dummy_data(db_path, count=8, use_fake_vectors=True)
    second = seed_dummy_data(db_path, count=8, use_fake_vectors=True)
    assert first == 8
    assert second == 8

    with contextlib.closing(open_connection(db_path)) as conn:
        assert count_issues(conn) == 8
        records, matrix = load_all_issues(conn)
        assert len(records) == 8
        assert all(r.category for r in records)
        assert all(r.custom_fields_text for r in records)
        assert matrix.shape == (8, EMBEDDING_DIM)
        assert matrix.dtype == np.float32
        norms = np.linalg.norm(matrix, axis=1)
        assert np.allclose(norms, 1.0, atol=1e-5)


def test_seed_cli_fake_vectors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_path = tmp_path / "cli_seed.db"
    exit_code = main(["--db-path", str(db_path), "--count", "5", "--fake-vectors"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Seeded 5 issues" in captured.out


def test_seed_default_db_path_ignores_db_path_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_PATH", "/srv/production/redmine_rag.db")
    args = parse_args([])
    assert args.db_path == DEFAULT_SEED_DB_PATH
    assert args.db_path != Path("./data/redmine_rag.db")
