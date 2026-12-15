"""Dummy ticket seeding utilities for Phase 2 local verification."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import numpy.typing as npt

from redmine_rag.db import IssueRecord, init_db, open_connection, upsert_issues
from redmine_rag.embedding import (
    DEFAULT_MAX_TEXT_LENGTH,
    EMBEDDING_DIM,
    RuriEncoder,
    TextEncoder,
    build_document_text,
)

_DUMMY_TICKET_TEMPLATES: tuple[tuple[str, str], ...] = (
    (
        "VPN接続時にクライアント証明書エラーが発生する",
        "社外からVPNへ接続しようとするとクライアント証明書の検証エラーで接続できない。"
        "Windows資格情報ストアの古い証明書を削除し、新しい証明書を再インポートして解消した。",
    ),
    (
        "共有フォルダへのアクセス権が異動後に反映されない",
        "部署異動後にファイルサーバーの共有フォルダを開くとアクセス拒否エラーが表示される。"
        "セキュリティグループ変更後、PCを一度サインアウトしてから再サインインすることで反映された。",
    ),
    (
        "大容量ファイルを添付するとメール送信がタイムアウトする",
        "10MB以上のPDFを添付してメール送信するとSMTPサーバーとの接続がタイムアウトする。"
        "ファイル共有リンクでの送付手順を案内し、メールクライアントのタイムアウト設定も見直した。",
    ),
    (
        "業務Webアプリで入力中にセッション切れが起きる",
        "申請フォームの入力を数分中断するとセッションタイムアウトでログイン画面に戻される。"
        "ブラウザのCookieブロック設定を解除し、社内ドメインを例外登録して改善した。",
    ),
    (
        "複合機のスキャンデータ保存がSMBエラーで失敗する",
        "複合機からスキャンPDFを共有フォルダへ送信すると通信エラーになる。"
        "スキャン専用アカウントのパスワード期限切れを更新し、宛先ホスト名の指定を修正した。",
    ),
    (
        "社内Wi-Fiに接続しても社内ポータルだけ開けない",
        "無線LANには接続できているがブラウザで社内サイトへアクセスすると名前解決に失敗する。"
        "IPv4のDNSサーバー設定が手動値のままになっていたため自動取得へ戻して復旧した。",
    ),
    (
        "印刷ジョブがスプール状態で止まり出力されない",
        "プリンターへ印刷を実行してもキューに滞留したまま印刷が始まらない。"
        "Print Spoolerサービスを再起動し、滞留していた破損ジョブを削除して再開した。",
    ),
    (
        "二要素認証アプリを機種変更後に再登録したい",
        "スマートフォン変更によりワンタイムパスワードが表示できなくなった。"
        "本人確認のうえ認証情報をリセットし、新しい端末でQRコードを再スキャンしてもらった。",
    ),
    (
        "Excelファイルを共有ドライブから開くと読み取り専用になる",
        "誰も開いていないはずのExcelブックが常に読み取り専用で開いてしまう。"
        "エクスプローラーのプレビューウィンドウがファイルをロックしていたため無効化して解消。",
    ),
    (
        "新入社員向けアカウントの作成と初期パスワード通知",
        "来週入社予定の社員向けにRedmineおよび社内メールアカウントを新規発行したい。"
        "申請書の承認を確認後、アカウントを作成し別経路で初期パスワードを通知した。",
    ),
)


class _DeterministicFakeEncoder:
    """Fast deterministic L2-normalized encoder for offline/CI seeding."""

    def __init__(self, *, seed: int = 42) -> None:
        self._seed = seed

    def encode_documents(
        self,
        texts: Sequence[str],
        *,
        batch_size: int = 32,
    ) -> npt.NDArray[np.float32]:
        if batch_size <= 0:
            raise ValueError(f"batch_size must be positive, got {batch_size}")
        if not texts:
            return np.empty((0, EMBEDDING_DIM), dtype=np.float32)

        rows: list[npt.NDArray[np.float32]] = []
        for text in texts:
            digest = hashlib.sha256(f"{self._seed}:{text}".encode()).digest()
            local_seed = int.from_bytes(digest[:8], "little")
            rng = np.random.default_rng(local_seed)
            vec = rng.standard_normal(EMBEDDING_DIM, dtype=np.float32)
            norm = float(np.linalg.norm(vec))
            if norm > 0.0:
                vec /= norm
            rows.append(vec)
        return np.vstack(rows).astype(np.float32, copy=False)

    def encode_query(self, text: str) -> npt.NDArray[np.float32]:
        return self.encode_documents([text], batch_size=1)[0]


def generate_dummy_records(
    count: int,
    *,
    base_url: str = "https://redmine.example.com",
) -> list[IssueRecord]:
    """Generate deterministic synthetic IssueRecord instances."""
    if count <= 0:
        raise ValueError(f"count must be positive, got {count}")

    cleaned_base = base_url.rstrip("/")
    start_dt = datetime(2026, 11, 1, 9, 0, 0, tzinfo=UTC)
    records: list[IssueRecord] = []
    for idx in range(count):
        base_subject, base_desc = _DUMMY_TICKET_TEMPLATES[idx % len(_DUMMY_TICKET_TEMPLATES)]
        issue_id = 10001 + idx
        suffix = f"（事例{idx + 1}）" if idx >= len(_DUMMY_TICKET_TEMPLATES) else ""
        updated_on = (start_dt + timedelta(days=idx)).strftime("%Y-%m-%dT%H:%M:%SZ")
        records.append(
            IssueRecord(
                id=issue_id,
                subject=f"{base_subject}{suffix}",
                description=base_desc,
                url=f"{cleaned_base}/issues/{issue_id}",
                updated_on=updated_on,
            )
        )
    return records


def seed_dummy_data(
    db_path: Path,
    *,
    count: int = 30,
    encoder: TextEncoder | None = None,
    max_text_length: int = DEFAULT_MAX_TEXT_LENGTH,
    base_url: str = "https://redmine.example.com",
    batch_size: int = 16,
    use_fake_vectors: bool = False,
    seed: int = 42,
) -> int:
    """Populate SQLite with dummy Redmine issues and normalized float32 vectors."""
    if max_text_length <= 0:
        raise ValueError(f"max_text_length must be positive, got {max_text_length}")
    if batch_size <= 0:
        raise ValueError(f"batch_size must be positive, got {batch_size}")

    records = generate_dummy_records(count, base_url=base_url)
    texts = [
        build_document_text(record.subject, record.description, max_text_length)
        for record in records
    ]

    active_encoder: TextEncoder
    if use_fake_vectors:
        active_encoder = _DeterministicFakeEncoder(seed=seed)
    elif encoder is not None:
        active_encoder = encoder
    else:
        active_encoder = RuriEncoder()

    vectors = active_encoder.encode_documents(texts, batch_size=batch_size)
    items = [(record, vectors[idx]) for idx, record in enumerate(records)]

    init_db(db_path)
    with contextlib.closing(open_connection(db_path)) as conn:
        return upsert_issues(conn, items)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the dummy data seeding command."""
    default_db = os.environ.get("DB_PATH") or "./data/redmine_rag.db"
    parser = argparse.ArgumentParser(
        description="SQLite にフェーズ2検証用のダミーチケットとベクトルを投入します。",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=Path(default_db),
        help="投入先の SQLite ファイルパス（既定: DB_PATH 環境変数または ./data/redmine_rag.db）",
    )
    parser.add_argument("--count", type=int, default=30, help="投入するダミーチケット件数")
    parser.add_argument(
        "--base-url",
        type=str,
        default="https://redmine.example.com",
        help="チケットURL生成用のベースURL",
    )
    parser.add_argument("--batch-size", type=int, default=16, help="埋め込み時のバッチサイズ")
    parser.add_argument(
        "--max-text-length",
        type=int,
        default=DEFAULT_MAX_TEXT_LENGTH,
        help="埋め込み前テキストの最大文字数",
    )
    parser.add_argument(
        "--fake-vectors",
        action="store_true",
        help="ruri-v3-310m を使わず決定的ダミーベクトルで高速投入する",
    )
    parser.add_argument("--seed", type=int, default=42, help="ダミーベクトル生成用シード")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for seeding dummy Redmine tickets."""
    args = parse_args(argv)
    inserted = seed_dummy_data(
        args.db_path,
        count=args.count,
        max_text_length=args.max_text_length,
        base_url=args.base_url,
        batch_size=args.batch_size,
        use_fake_vectors=args.fake_vectors,
        seed=args.seed,
    )
    print(f"Seeded {inserted} issues into {args.db_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
