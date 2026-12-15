"""Unit tests for redmine_rag.benchmark."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from redmine_rag import benchmark
from redmine_rag.benchmark import (
    BenchmarkConfig,
    compute_latency_stats,
    estimate_full_index_seconds,
    format_report,
    generate_sample_issues,
    generate_sample_queries,
    main,
    parse_args,
    resolve_max_text_length,
    run_benchmark,
)
from redmine_rag.embedding import DEFAULT_MAX_TEXT_LENGTH, EMBEDDING_DIM


def test_generate_sample_issues_is_deterministic_and_includes_long_text() -> None:
    first = generate_sample_issues(12, seed=42)
    second = generate_sample_issues(12, seed=42)
    assert first == second
    assert len(first) == 12
    assert any(len(issue.description) > DEFAULT_MAX_TEXT_LENGTH for issue in first)


@pytest.mark.parametrize("bad_count", [0, -3])
def test_generate_sample_issues_rejects_non_positive_count(bad_count: int) -> None:
    with pytest.raises(ValueError, match="count"):
        generate_sample_issues(bad_count)


def test_generate_sample_queries_is_deterministic_and_non_empty() -> None:
    first = generate_sample_queries(10, seed=7)
    second = generate_sample_queries(10, seed=7)
    assert first == second
    assert len(first) == 10
    assert all(q.strip() for q in first)


@pytest.mark.parametrize("bad_count", [0, -1])
def test_generate_sample_queries_rejects_non_positive_count(bad_count: int) -> None:
    with pytest.raises(ValueError, match="count"):
        generate_sample_queries(bad_count)


def test_compute_latency_stats_calculates_exact_metrics() -> None:
    stats = compute_latency_stats([30.0, 10.0, 20.0])
    assert stats.mean_ms == pytest.approx(20.0)
    assert stats.p50_ms == pytest.approx(20.0)
    assert stats.p95_ms == pytest.approx(29.0)
    assert stats.min_ms == pytest.approx(10.0)
    assert stats.max_ms == pytest.approx(30.0)


def test_compute_latency_stats_rejects_empty_sequence() -> None:
    with pytest.raises(ValueError, match="empty"):
        compute_latency_stats([])


def test_estimate_full_index_seconds_extrapolates_linearly() -> None:
    assert estimate_full_index_seconds(100, 12.5, 11000) == pytest.approx(1375.0)


def test_estimate_full_index_seconds_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="sample_docs"):
        estimate_full_index_seconds(0, 1.0, 100)
    with pytest.raises(ValueError, match="elapsed_sec"):
        estimate_full_index_seconds(10, -0.1, 100)
    with pytest.raises(ValueError, match="total_issues"):
        estimate_full_index_seconds(10, 1.0, -1)


def test_resolve_max_text_length_priority_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MAX_TEXT_LENGTH", raising=False)
    assert resolve_max_text_length(None) == DEFAULT_MAX_TEXT_LENGTH

    monkeypatch.setenv("MAX_TEXT_LENGTH", "2500")
    assert resolve_max_text_length(None) == 2500
    assert resolve_max_text_length(1500) == 1500


def test_resolve_max_text_length_rejects_invalid_values(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="max_text_length"):
        resolve_max_text_length(0)

    monkeypatch.setenv("MAX_TEXT_LENGTH", "abc")
    with pytest.raises(ValueError, match="Invalid MAX_TEXT_LENGTH"):
        resolve_max_text_length(None)

    monkeypatch.setenv("MAX_TEXT_LENGTH", "-10")
    with pytest.raises(ValueError, match="MAX_TEXT_LENGTH"):
        resolve_max_text_length(None)


def test_parse_args_defaults_and_custom_flags() -> None:
    defaults = parse_args([])
    assert defaults.num_docs == 100
    assert defaults.num_queries == 20
    assert defaults.total_issues == 11000
    assert defaults.batch_size == 16
    assert defaults.top_k == 5
    assert defaults.device == "cpu"
    assert defaults.json_out is None

    custom = parse_args(["--num-docs", "50", "--threads", "4", "--json-out", "out.json"])
    assert custom.num_docs == 50
    assert custom.threads == 4
    assert custom.json_out == Path("out.json")


def test_run_benchmark_with_fake_encoder() -> None:
    import numpy as np
    import numpy.typing as npt

    class FakeEncoder:
        def encode_documents(
            self,
            texts: Sequence[str],
            *,
            batch_size: int = 32,
        ) -> npt.NDArray[np.float32]:
            assert batch_size > 0
            rng = np.random.default_rng(123)
            vecs = rng.standard_normal((len(texts), EMBEDDING_DIM), dtype=np.float32)
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            normalized: npt.NDArray[np.float32] = vecs / norms
            return normalized

        def encode_query(self, text: str) -> npt.NDArray[np.float32]:
            return self.encode_documents([text], batch_size=1)[0]

    config = BenchmarkConfig(
        num_docs=15,
        num_queries=5,
        total_issues=200,
        batch_size=8,
        max_text_length=2000,
        top_k=5,
        threads=4,
    )
    result = run_benchmark(config, encoder_factory=FakeEncoder)

    assert result.vector_shape == (15, EMBEDDING_DIM)
    assert result.vector_dtype == "float32"
    assert result.mean_l2_norm == pytest.approx(1.0, abs=1e-4)
    assert result.docs_total_sec >= 0.0
    assert result.estimated_full_index_sec >= 0.0
    assert result.torch_threads == 4

    report = format_report(result)
    assert "ruri-v3-310m CPU ベンチマーク結果" in report
    assert "200 件" in report


def test_main_with_fake_encoder_writes_json_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import numpy as np
    import numpy.typing as npt

    class FakeEncoder:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def encode_documents(
            self,
            texts: Sequence[str],
            *,
            batch_size: int = 32,
        ) -> npt.NDArray[np.float32]:
            vecs = np.ones((len(texts), EMBEDDING_DIM), dtype=np.float32)
            vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
            return vecs

        def encode_query(self, text: str) -> npt.NDArray[np.float32]:
            return self.encode_documents([text], batch_size=1)[0]

    monkeypatch.setattr(benchmark, "RuriEncoder", FakeEncoder)
    json_path = tmp_path / "bench" / "result.json"

    exit_code = main(
        [
            "--num-docs",
            "6",
            "--num-queries",
            "3",
            "--total-issues",
            "50",
            "--json-out",
            str(json_path),
        ]
    )
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "ruri-v3-310m" in captured.out
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["vector_shape"] == [6, EMBEDDING_DIM]
    assert payload["config"]["total_issues"] == 50
