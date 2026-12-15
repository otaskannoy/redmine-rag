"""CPU inference benchmark for cl-nagoya/ruri-v3-310m."""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from redmine_rag.embedding import (
    DEFAULT_MAX_TEXT_LENGTH,
    EMBEDDING_DIM,
    MODEL_NAME,
    RuriEncoder,
    TextEncoder,
    build_document_text,
    build_query_text,
)

_SAMPLE_TOPICS: tuple[tuple[str, str], ...] = (
    (
        "VPN接続時に証明書エラーが発生する",
        "社内ネットワークへVPN接続を試みるとクライアント証明書が無効というエラーで切断される。"
        "Windows資格情報と証明書の有効期限を再確認し、再発行手順を案内した。",
    ),
    (
        "共有フォルダへのアクセス権限が反映されない",
        "異動後の部署フォルダへアクセスするとアクセス拒否になる。"
        "セキュリティグループの反映にはサインアウト後の再サインインが必要だった。",
    ),
    (
        "メールクライアントの送受信がタイムアウトする",
        "添付ファイルが大きい場合にSMTP送信がタイムアウトする事象を確認。"
        "プロキシ設定の例外リストと送信サイズ上限の案内を行った。",
    ),
    (
        "業務用Webシステムでセッション切れが頻発する",
        "入力画面で数分放置するとログイン画面へ戻されるとの問い合わせ。"
        "ブラウザのCookie設定とシングルサインオンの有効時間を確認した。",
    ),
    (
        "複合機からスキャンデータを共有フォルダへ保存できない",
        "SMBプロトコルのバージョン不一致により複合機からの転送に失敗していた。"
        "専用サービスアカウントのパスワード再設定と宛先パス修正で復旧した。",
    ),
)

_SAMPLE_QUERIES: tuple[str, ...] = (
    "VPNにつながらず証明書のエラーが出る",
    "共有フォルダを開くとアクセスが拒否される",
    "大きな添付ファイルを送るとメールがタイムアウトする",
    "画面を少し放置するとすぐログアウトされてしまう",
    "スキャンしたPDFがファイルサーバーに届かない",
)


@dataclass(frozen=True)
class SampleIssue:
    """Synthetic Redmine ticket used for benchmarking."""

    subject: str
    description: str


@dataclass(frozen=True)
class LatencyStats:
    """Summary latency statistics in milliseconds."""

    mean_ms: float
    p50_ms: float
    p95_ms: float
    min_ms: float
    max_ms: float


@dataclass(frozen=True)
class BenchmarkConfig:
    """Configuration parameters for a benchmark run."""

    model_name: str = MODEL_NAME
    device: str = "cpu"
    num_docs: int = 100
    num_queries: int = 20
    total_issues: int = 11000
    batch_size: int = 16
    max_text_length: int = DEFAULT_MAX_TEXT_LENGTH
    top_k: int = 5
    threads: int | None = None
    seed: int = 42


@dataclass(frozen=True)
class BenchmarkResult:
    """Measured benchmark metrics and environment metadata."""

    os_info: str
    python_version: str
    cpu_count: int | None
    torch_threads: int | None
    config: BenchmarkConfig
    model_load_sec: float
    warmup_sec: float
    docs_total_sec: float
    docs_per_sec: float
    ms_per_doc: float
    estimated_full_index_sec: float
    vector_shape: tuple[int, int]
    vector_dtype: str
    mean_l2_norm: float
    query_encode_latency: LatencyStats
    matrix_search_latency: LatencyStats


def generate_sample_issues(count: int, *, seed: int = 42) -> list[SampleIssue]:
    """Generate deterministic synthetic tickets including long log-heavy examples."""
    if count <= 0:
        raise ValueError(f"count must be positive, got {count}")

    rng = random.Random(seed)
    issues: list[SampleIssue] = []
    for idx in range(count):
        base_subject, base_desc = _SAMPLE_TOPICS[idx % len(_SAMPLE_TOPICS)]
        variant = idx % 3
        subject = f"[{idx + 1:04d}] {base_subject}"
        if variant == 0:
            description = base_desc
        elif variant == 1:
            extra = "再現手順: 1. アプリを起動 2. 設定画面を開く 3. 接続テストを実行。"
            description = f"{base_desc}\n{extra} (発生時刻: 09:{rng.randint(10, 59):02d})"
        else:
            log_line = (
                "2026-12-01T10:00:00Z WARN connection retry attempt failed: "
                "code=TIMEOUT detail=upstream handshake exceeded 3000ms\n"
            )
            repeated_log = log_line * 60
            description = f"{base_desc}\n--- 診断ログ抜粋 ---\n{repeated_log}"
        issues.append(SampleIssue(subject=subject, description=description))
    return issues


def generate_sample_queries(count: int, *, seed: int = 42) -> list[str]:
    """Generate deterministic synthetic inquiry queries."""
    if count <= 0:
        raise ValueError(f"count must be positive, got {count}")

    rng = random.Random(seed)
    queries: list[str] = []
    for idx in range(count):
        base = _SAMPLE_QUERIES[idx % len(_SAMPLE_QUERIES)]
        if idx < len(_SAMPLE_QUERIES):
            queries.append(base)
        else:
            suffix_num = rng.randint(1, 99)
            queries.append(f"{base}（確認番号{suffix_num}）")
    return queries


def _percentile(sorted_values: Sequence[float], pct: float) -> float:
    """Compute linear-interpolated percentile from a non-empty sorted sequence."""
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = (len(sorted_values) - 1) * (pct / 100.0)
    lower = int(pos)
    upper = min(lower + 1, len(sorted_values) - 1)
    fraction = pos - lower
    return sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * fraction


def compute_latency_stats(samples_ms: Sequence[float]) -> LatencyStats:
    """Compute mean, p50, p95, min, and max latency in milliseconds."""
    if not samples_ms:
        raise ValueError("samples_ms must not be empty")
    ordered = sorted(float(value) for value in samples_ms)
    return LatencyStats(
        mean_ms=sum(ordered) / len(ordered),
        p50_ms=_percentile(ordered, 50.0),
        p95_ms=_percentile(ordered, 95.0),
        min_ms=ordered[0],
        max_ms=ordered[-1],
    )


def estimate_full_index_seconds(
    sample_docs: int,
    elapsed_sec: float,
    total_issues: int,
) -> float:
    """Extrapolate full indexing duration from measured sample throughput."""
    if sample_docs <= 0:
        raise ValueError(f"sample_docs must be positive, got {sample_docs}")
    if elapsed_sec < 0:
        raise ValueError(f"elapsed_sec must be non-negative, got {elapsed_sec}")
    if total_issues < 0:
        raise ValueError(f"total_issues must be non-negative, got {total_issues}")
    return (elapsed_sec / sample_docs) * total_issues


def resolve_max_text_length(cli_value: int | None) -> int:
    """Resolve MAX_TEXT_LENGTH from CLI argument, process env, or default."""
    if cli_value is not None:
        if cli_value <= 0:
            raise ValueError(f"max_text_length must be positive, got {cli_value}")
        return cli_value

    raw_env = os.environ.get("MAX_TEXT_LENGTH")
    if raw_env is None or not raw_env.strip():
        return DEFAULT_MAX_TEXT_LENGTH

    try:
        parsed = int(raw_env)
    except ValueError as exc:
        raise ValueError(f"Invalid MAX_TEXT_LENGTH environment value: {raw_env!r}") from exc
    if parsed <= 0:
        raise ValueError(f"MAX_TEXT_LENGTH must be positive, got {parsed}")
    return parsed


def _validate_config(config: BenchmarkConfig) -> None:
    for field_name, value in (
        ("num_docs", config.num_docs),
        ("num_queries", config.num_queries),
        ("total_issues", config.total_issues),
        ("batch_size", config.batch_size),
        ("max_text_length", config.max_text_length),
        ("top_k", config.top_k),
    ):
        if value <= 0:
            raise ValueError(f"{field_name} must be positive, got {value}")
    if config.threads is not None and config.threads <= 0:
        raise ValueError(f"threads must be positive, got {config.threads}")


def _get_torch_threads() -> int | None:
    try:
        import torch
    except ImportError:
        return None
    return int(torch.get_num_threads())


def run_benchmark(
    config: BenchmarkConfig,
    *,
    encoder_factory: Callable[[], TextEncoder] | None = None,
) -> BenchmarkResult:
    """Run the CPU embedding and brute-force matrix search benchmark."""
    import numpy as np

    _validate_config(config)

    factory: Callable[[], TextEncoder]
    if encoder_factory is not None:
        factory = encoder_factory
    else:
        factory = lambda: RuriEncoder(  # noqa: E731
            model_name=config.model_name,
            device=config.device,
            threads=config.threads,
        )

    load_start = time.perf_counter()
    encoder = factory()
    model_load_sec = time.perf_counter() - load_start

    torch_threads = _get_torch_threads() if encoder_factory is None else config.threads

    warmup_start = time.perf_counter()
    _ = encoder.encode_query(build_query_text("ウォームアップ用クエリ", config.max_text_length))
    warmup_sec = time.perf_counter() - warmup_start

    issues = generate_sample_issues(config.num_docs, seed=config.seed)
    doc_texts = [
        build_document_text(issue.subject, issue.description, config.max_text_length)
        for issue in issues
    ]

    docs_start = time.perf_counter()
    doc_vectors = encoder.encode_documents(doc_texts, batch_size=config.batch_size)
    docs_total_sec = time.perf_counter() - docs_start

    docs_per_sec = config.num_docs / docs_total_sec if docs_total_sec > 0 else 0.0
    ms_per_doc = (docs_total_sec / config.num_docs) * 1000.0
    estimated_full_sec = estimate_full_index_seconds(
        config.num_docs,
        docs_total_sec,
        config.total_issues,
    )
    mean_l2_norm = float(np.linalg.norm(doc_vectors, axis=1).mean())

    queries = generate_sample_queries(config.num_queries, seed=config.seed)
    query_texts = [build_query_text(q, config.max_text_length) for q in queries]
    query_latencies_ms: list[float] = []
    encoded_queries: list[np.ndarray] = []

    for query_text in query_texts:
        q_start = time.perf_counter()
        q_vec = encoder.encode_query(query_text)
        query_latencies_ms.append((time.perf_counter() - q_start) * 1000.0)
        encoded_queries.append(q_vec)

    rng = np.random.default_rng(config.seed)
    corpus = rng.standard_normal((config.total_issues, EMBEDDING_DIM), dtype=np.float32)
    corpus_norms = np.linalg.norm(corpus, axis=1, keepdims=True)
    corpus /= np.where(corpus_norms == 0.0, 1.0, corpus_norms)

    top_k = min(config.top_k, config.total_issues)
    search_latencies_ms: list[float] = []
    for q_vec in encoded_queries:
        s_start = time.perf_counter()
        scores = corpus @ q_vec
        if top_k == config.total_issues:
            _ = np.argsort(scores)[::-1]
        else:
            top_idx = np.argpartition(scores, -top_k)[-top_k:]
            _ = top_idx[np.argsort(scores[top_idx])[::-1]]
        search_latencies_ms.append((time.perf_counter() - s_start) * 1000.0)

    shape = (int(doc_vectors.shape[0]), int(doc_vectors.shape[1]))
    return BenchmarkResult(
        os_info=f"{platform.system()} {platform.release()} ({platform.machine()})",
        python_version=platform.python_version(),
        cpu_count=os.cpu_count(),
        torch_threads=torch_threads,
        config=config,
        model_load_sec=model_load_sec,
        warmup_sec=warmup_sec,
        docs_total_sec=docs_total_sec,
        docs_per_sec=docs_per_sec,
        ms_per_doc=ms_per_doc,
        estimated_full_index_sec=estimated_full_sec,
        vector_shape=shape,
        vector_dtype=str(doc_vectors.dtype),
        mean_l2_norm=mean_l2_norm,
        query_encode_latency=compute_latency_stats(query_latencies_ms),
        matrix_search_latency=compute_latency_stats(search_latencies_ms),
    )


def format_report(result: BenchmarkResult) -> str:
    """Format benchmark results into a readable summary."""
    est_min, est_sec = divmod(result.estimated_full_index_sec, 60.0)
    q = result.query_encode_latency
    s = result.matrix_search_latency
    cfg = result.config

    lines = [
        "=== ruri-v3-310m CPU ベンチマーク結果 ===",
        f"OS / CPU       : {result.os_info} / logical_cpus={result.cpu_count}",
        f"Python / Torch : {result.python_version} / threads={result.torch_threads}",
        (
            f"モデル設定     : {cfg.model_name} (device={cfg.device}, "
            f"batch_size={cfg.batch_size}, max_text_length={cfg.max_text_length})"
        ),
        f"モデル読込     : {result.model_load_sec:.2f} s (warmup: {result.warmup_sec:.2f} s)",
        (
            f"文書埋め込み   : {cfg.num_docs} 件 -> {result.docs_total_sec:.2f} s "
            f"({result.docs_per_sec:.2f} docs/s, {result.ms_per_doc:.1f} ms/doc)"
        ),
        (
            f"全件推定時間   : {cfg.total_issues:,} 件 -> "
            f"{result.estimated_full_index_sec:.1f} s ({int(est_min)}分{est_sec:.1f}秒)"
        ),
        (
            f"ベクトル検証   : shape={result.vector_shape}, dtype={result.vector_dtype}, "
            f"mean_l2_norm={result.mean_l2_norm:.6f}"
        ),
        (
            f"クエリ推論({cfg.num_queries}回): mean={q.mean_ms:.1f} ms, p50={q.p50_ms:.1f} ms, "
            f"p95={q.p95_ms:.1f} ms (min={q.min_ms:.1f}, max={q.max_ms:.1f})"
        ),
        (
            f"行列積検索({cfg.total_issues:,}件, top_k={cfg.top_k}): "
            f"mean={s.mean_ms:.2f} ms, p50={s.p50_ms:.2f} ms, "
            f"p95={s.p95_ms:.2f} ms (min={s.min_ms:.2f}, max={s.max_ms:.2f})"
        ),
    ]
    return "\n".join(lines)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the benchmark command."""
    parser = argparse.ArgumentParser(
        description="cl-nagoya/ruri-v3-310m のCPU推論ベンチマークを実行します。",
    )
    parser.add_argument("--num-docs", type=int, default=100, help="計測対象のサンプルチケット件数")
    parser.add_argument("--num-queries", type=int, default=20, help="計測対象の検索クエリ回数")
    parser.add_argument(
        "--total-issues",
        type=int,
        default=11000,
        help="推定時間と行列積検索の対象にする総チケット件数",
    )
    parser.add_argument("--batch-size", type=int, default=16, help="文書埋め込み時のバッチサイズ")
    parser.add_argument(
        "--max-text-length",
        type=int,
        default=None,
        help="埋め込み前テキストの最大文字数（未指定時は MAX_TEXT_LENGTH 環境変数または 4000）",
    )
    parser.add_argument("--top-k", type=int, default=5, help="行列積検索で取得する上位件数")
    parser.add_argument("--device", type=str, default="cpu", help="推論デバイス（既定: cpu）")
    parser.add_argument(
        "--threads",
        type=int,
        default=None,
        help="PyTorch CPUスレッド数（未指定時は既定値）",
    )
    parser.add_argument("--seed", type=int, default=42, help="サンプル生成・擬似コーパス用シード")
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="計測結果をJSONファイルとして保存するパス",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for running the ruri-v3-310m benchmark."""
    args = parse_args(argv)
    max_text_length = resolve_max_text_length(args.max_text_length)
    config = BenchmarkConfig(
        device=args.device,
        num_docs=args.num_docs,
        num_queries=args.num_queries,
        total_issues=args.total_issues,
        batch_size=args.batch_size,
        max_text_length=max_text_length,
        top_k=args.top_k,
        threads=args.threads,
        seed=args.seed,
    )
    result = run_benchmark(config)
    print(format_report(result))

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(result), ensure_ascii=False, indent=2) + "\n"
        args.json_out.write_text(payload, encoding="utf-8")

    return 0


if __name__ == "__main__":
    sys.exit(main())
