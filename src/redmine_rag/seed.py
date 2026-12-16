"""Dummy ticket seeding utilities for Phase 2 local verification."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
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
    serialize_custom_fields,
)

_DUMMY_CATEGORIES: tuple[str, ...] = ("ユーザーA", "ユーザーB", "ユーザーC", "ユーザーD")

_DUMMY_TICKET_TEMPLATES: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "VPN接続時にクライアント証明書エラーが発生する",
        "社外からのVPN接続時に証明書検証エラーで切断される",
        "端末側の旧クライアント証明書が期限切れだった",
        "旧証明書を削除し新規証明書を再インポートして復旧",
        "Windows資格情報ストアの確認手順を案内した。",
    ),
    (
        "共有フォルダへのアクセス権が異動後に反映されない",
        "異動後の部署共有フォルダを開くとアクセス拒否になる",
        "セキュリティグループ変更後のトークン未更新",
        "PCを一度サインアウト後に再サインインして反映",
        "権限反映までの確認手順を共有した。",
    ),
    (
        "大容量ファイルを添付するとメール送信がタイムアウトする",
        "10MB以上のPDF添付メールが送信時にタイムアウトする",
        "SMTPゲートウェイの送信サイズ上限と接続タイムアウト",
        "共有リンクでのファイル送付手順を案内",
        "メールクライアントのタイムアウト設定も見直した。",
    ),
    (
        "業務Webアプリで入力中にセッション切れが起きる",
        "申請フォームの入力中にログイン画面へ戻される",
        "ブラウザのサードパーティCookieブロック設定",
        "社内ドメインをCookie例外登録して改善",
        "発生ブラウザのバージョン確認を行った。",
    ),
    (
        "複合機のスキャンデータ保存がSMBエラーで失敗する",
        "複合機からスキャンPDFの共有フォルダ転送に失敗する",
        "専用サービスアカウントのパスワード期限切れ",
        "パスワード更新と宛先ホスト名指定を修正して復旧",
        "テストスキャンで保存成功を確認した。",
    ),
    (
        "社内Wi-Fiに接続しても社内ポータルだけ開けない",
        "無線LAN接続後に社内サイトのみ名前解決に失敗する",
        "IPv4のDNSサーバー設定が手動固定値のままだった",
        "DNSサーバー設定を自動取得へ戻して復旧",
        "疎通確認とキャッシュクリアを実施した。",
    ),
    (
        "印刷ジョブがスプール状態で止まり出力されない",
        "印刷実行後もキューに滞留したまま印刷が始まらない",
        "スプーラー内の破損ジョブによる処理停止",
        "Print Spooler再起動と破損ジョブ削除で再開",
        "複数台での再現がないことを確認した。",
    ),
    (
        "二要素認証アプリを機種変更後に再登録したい",
        "機種変更後にワンタイムパスワードが表示できなくなった",
        "旧端末にのみ認証シードが紐付いていたため",
        "本人確認後に認証情報をリセットしQRを再登録",
        "新しい端末でのログイン成功を確認した。",
    ),
    (
        "Excelファイルを共有ドライブから開くと読み取り専用になる",
        "他ユーザーが未編集でもExcelが常に読み取り専用で開く",
        "エクスプローラーのプレビューウィンドウによるロック",
        "プレビューウィンドウを無効化して解消",
        "対象フォルダでの同時編集テストを実施した。",
    ),
    (
        "新入社員向けアカウントの作成と初期パスワード通知",
        "新入社員向けの各種アカウント新規発行依頼",
        "入社前申請に基づく初期セットアップ作業",
        "アカウント作成後に別経路で初期パスワードを通知",
        "初回ログイン時のパスワード変更を依頼した。",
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
) -> list[tuple[IssueRecord, tuple[tuple[str, str], ...]]]:
    """Generate deterministic synthetic IssueRecord and custom field tuples."""
    if count <= 0:
        raise ValueError(f"count must be positive, got {count}")

    cleaned_base = base_url.rstrip("/")
    start_dt = datetime(2026, 11, 1, 9, 0, 0, tzinfo=UTC)
    generated: list[tuple[IssueRecord, tuple[tuple[str, str], ...]]] = []
    for idx in range(count):
        base_subject, phenomenon, cause, action, base_desc = _DUMMY_TICKET_TEMPLATES[
            idx % len(_DUMMY_TICKET_TEMPLATES)
        ]
        custom_fields = (("現象", phenomenon), ("原因", cause), ("対応", action))
        issue_id = 10001 + idx
        suffix = f"（事例{idx + 1}）" if idx >= len(_DUMMY_TICKET_TEMPLATES) else ""
        updated_on = (start_dt + timedelta(days=idx)).strftime("%Y-%m-%dT%H:%M:%SZ")
        category = _DUMMY_CATEGORIES[idx % len(_DUMMY_CATEGORIES)]
        record = IssueRecord(
            id=issue_id,
            subject=f"{base_subject}{suffix}",
            description=base_desc,
            url=f"{cleaned_base}/issues/{issue_id}",
            updated_on=updated_on,
            category=category,
            custom_fields_text=serialize_custom_fields(custom_fields),
        )
        generated.append((record, custom_fields))
    return generated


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

    generated = generate_dummy_records(count, base_url=base_url)
    texts = [
        build_document_text(
            record.subject,
            record.description,
            max_text_length,
            custom_fields=custom_fields,
        )
        for record, custom_fields in generated
    ]

    active_encoder: TextEncoder
    if use_fake_vectors:
        active_encoder = _DeterministicFakeEncoder(seed=seed)
    elif encoder is not None:
        active_encoder = encoder
    else:
        active_encoder = RuriEncoder()

    vectors = active_encoder.encode_documents(texts, batch_size=batch_size)
    items = [(record, vectors[idx]) for idx, (record, _) in enumerate(generated)]

    init_db(db_path)
    with contextlib.closing(open_connection(db_path)) as conn:
        return upsert_issues(conn, items)


# Deliberately separate from the production default (./data/redmine_rag.db) and
# independent of DB_PATH: dummy IDs start at 10001 and would overwrite real tickets.
DEFAULT_SEED_DB_PATH = Path("./data/redmine_rag_seed.db")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the dummy data seeding command."""
    parser = argparse.ArgumentParser(
        description="SQLite にフェーズ2検証用のダミーチケットとベクトルを投入します。",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=DEFAULT_SEED_DB_PATH,
        help=(
            "投入先の SQLite ファイルパス（既定: ./data/redmine_rag_seed.db）。"
            "本番 DB への混入を防ぐため DB_PATH 環境変数は参照しない"
        ),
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
