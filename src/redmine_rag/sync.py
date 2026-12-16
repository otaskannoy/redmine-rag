"""Redmine full/incremental/prune synchronization batch."""

from __future__ import annotations

import argparse
import contextlib
import logging
import os
import sqlite3
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

import httpx

from redmine_rag.config import load_sync_config
from redmine_rag.db import (
    IssueRecord,
    count_issues,
    delete_issues,
    delete_sync_state,
    get_sync_state,
    init_db,
    list_issue_ids,
    list_issue_updated_on,
    open_connection,
    set_sync_state,
    upsert_issues,
)
from redmine_rag.embedding import (
    DEFAULT_CUSTOM_FIELDS,
    DEFAULT_MAX_TEXT_LENGTH,
    RuriEncoder,
    TextEncoder,
    build_document_text,
    select_custom_fields,
    serialize_custom_fields,
)
from redmine_rag.redmine import RedmineAPIError, RedmineClient, RedmineIssue, parse_iso_datetime

SyncMode = Literal["incremental", "full", "prune"]
SYNC_STATE_LAST_SUCCESS_KEY = "last_successful_sync_at"
logger = logging.getLogger(__name__)


class ReloadError(RuntimeError):
    """Raised when triggering POST /admin/reload fails."""


class SyncLockError(RuntimeError):
    """Raised when another synchronization process holds the sync lock."""


@contextlib.contextmanager
def _acquire_sync_lock(db_path: Path) -> Iterator[None]:
    """Acquire an advisory non-blocking OS file lock to prevent concurrent sync runs."""
    if str(db_path) == ":memory:":
        yield
        return

    lock_path = db_path.with_name(f"{db_path.name}.sync.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as lock_file:
        fd = lock_file.fileno()
        if os.fstat(fd).st_size == 0:
            lock_file.write(b"0")
            lock_file.flush()

        locked = False
        if sys.platform == "win32":
            import msvcrt

            lock_file.seek(0)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                locked = True
            except OSError as exc:
                raise SyncLockError(
                    f"Another sync process is already running (lock: {lock_path})"
                ) from exc
            try:
                yield
            finally:
                if locked:
                    lock_file.seek(0)
                    with contextlib.suppress(OSError):
                        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except OSError as exc:
                raise SyncLockError(
                    f"Another sync process is already running (lock: {lock_path})"
                ) from exc
            try:
                yield
            finally:
                if locked:
                    with contextlib.suppress(OSError):
                        fcntl.flock(fd, fcntl.LOCK_UN)


@dataclass(frozen=True)
class SyncSummary:
    """Summary counts produced by a synchronization run."""

    mode: str
    fetched: int
    upserted: int
    deleted: int
    total_in_db: int
    reloaded_issues: int | None
    skipped_private: int = 0
    skipped_unchanged: int = 0


def trigger_reload(
    reload_url: str,
    *,
    timeout: float = 30.0,
    transport: httpx.BaseTransport | None = None,
) -> int:
    """Send POST /admin/reload to refresh the search server's memory snapshot.

    ``trust_env=False`` keeps HTTP(S)_PROXY / ALL_PROXY from routing the loopback
    request through a proxy, which would otherwise fail with ReloadError.
    """
    try:
        with httpx.Client(timeout=timeout, transport=transport, trust_env=False) as http_client:
            response = http_client.post(reload_url)
    except httpx.TransportError as exc:
        raise ReloadError(f"Failed to connect to reload endpoint {reload_url}: {exc}") from exc

    if response.status_code != 200:
        raise ReloadError(f"Reload endpoint {reload_url} returned HTTP {response.status_code}")

    try:
        payload = response.json()
    except ValueError as exc:
        raise ReloadError(f"Invalid JSON from reload endpoint {reload_url}") from exc

    if not isinstance(payload, dict):
        raise ReloadError("Unexpected JSON payload from reload endpoint")
    issues_val = payload.get("issues")
    if not isinstance(issues_val, int) or isinstance(issues_val, bool):
        raise ReloadError("Missing or invalid 'issues' count in reload response")
    return issues_val


def sync_issues(
    client: RedmineClient,
    db_path: Path,
    *,
    encoder: TextEncoder | None = None,
    mode: SyncMode = "incremental",
    prune: bool = False,
    max_text_length: int = DEFAULT_MAX_TEXT_LENGTH,
    lookback_days: int = 5 * 365,
    margin_minutes: int = 5,
    page_size: int = 100,
    embed_batch_size: int = 16,
    commit_chunk_size: int = 100,
    project_id: str | int | None = None,
    custom_field_names: Sequence[str] = DEFAULT_CUSTOM_FIELDS,
    reload_url: str | None = None,
    allow_empty_prune: bool = False,
    max_prune_ratio: float = 0.5,
    force_prune: bool = False,
    force_reembed: bool = False,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    reload_transport: httpx.BaseTransport | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> SyncSummary:
    """Synchronize Redmine issues into SQLite and optionally reload the API cache."""
    if max_text_length <= 0:
        raise ValueError(f"max_text_length must be positive, got {max_text_length}")
    if lookback_days < 0:
        raise ValueError(f"lookback_days must be non-negative, got {lookback_days}")
    if margin_minutes < 0:
        raise ValueError(f"margin_minutes must be non-negative, got {margin_minutes}")
    if embed_batch_size <= 0:
        raise ValueError(f"embed_batch_size must be positive, got {embed_batch_size}")
    if commit_chunk_size <= 0:
        raise ValueError(f"commit_chunk_size must be positive, got {commit_chunk_size}")
    if not (0.0 <= max_prune_ratio <= 1.0):
        raise ValueError(f"max_prune_ratio must be between 0.0 and 1.0, got {max_prune_ratio}")

    with _acquire_sync_lock(db_path):
        init_db(db_path)
        sync_started_at = now_fn().astimezone(UTC)
        lookback_cutoff = (
            sync_started_at - timedelta(days=lookback_days) if lookback_days > 0 else None
        )

        fetched = 0
        upserted = 0
        deleted = 0
        skipped_private = 0
        skipped_unchanged = 0
        last_reported_fetched = 0
        active_encoder = encoder

        def _flush_chunk(
            conn_obj: sqlite3.Connection,
            chunk: list[RedmineIssue],
        ) -> int:
            nonlocal active_encoder
            if not chunk:
                return 0
            if active_encoder is None:
                active_encoder = RuriEncoder()
            selected_list = [
                select_custom_fields(issue.custom_fields, custom_field_names) for issue in chunk
            ]
            texts = [
                build_document_text(
                    issue.subject,
                    issue.description,
                    max_text_length,
                    custom_fields=selected_cfs,
                )
                for issue, selected_cfs in zip(chunk, selected_list, strict=True)
            ]
            vectors = active_encoder.encode_documents(texts, batch_size=embed_batch_size)
            items = [
                (
                    IssueRecord(
                        id=issue.id,
                        subject=issue.subject,
                        description=issue.description,
                        url=issue.url,
                        updated_on=issue.updated_on,
                        category=issue.category,
                        custom_fields_text=serialize_custom_fields(selected_cfs),
                    ),
                    vectors[idx],
                )
                for idx, (issue, selected_cfs) in enumerate(zip(chunk, selected_list, strict=True))
            ]
            return upsert_issues(conn_obj, items)

        try:
            with contextlib.closing(open_connection(db_path)) as conn:
                if mode in ("incremental", "full"):
                    existing_updated_on: dict[int, str] | None = None
                    saved_cursor = (
                        get_sync_state(conn, SYNC_STATE_LAST_SUCCESS_KEY)
                        if mode == "incremental"
                        else None
                    )
                    if saved_cursor is not None:
                        updated_since: datetime | None = parse_iso_datetime(
                            saved_cursor
                        ) - timedelta(minutes=margin_minutes)
                    else:
                        # No cursor means no full scan has completed since the last
                        # `full` started (or ever). Scan the whole lookback window and
                        # skip unchanged issues, so an `incremental` run after an
                        # interrupted `full` resumes it instead of leaving gaps (#5).
                        if mode == "full":
                            # Cleared up front (and committed) so that an interrupted
                            # `full` leaves no cursor behind for `incremental` to trust.
                            delete_sync_state(conn, SYNC_STATE_LAST_SUCCESS_KEY)
                        else:
                            logger.info(
                                "No sync cursor recorded; scanning the full lookback window "
                                "and skipping unchanged issues."
                            )
                        updated_since = lookback_cutoff
                        if not force_reembed:
                            existing_updated_on = list_issue_updated_on(conn)

                    chunk: list[RedmineIssue] = []
                    for issue in client.iter_issues(
                        updated_since=updated_since,
                        page_size=page_size,
                        project_id=project_id,
                    ):
                        fetched += 1
                        if issue.is_private:
                            skipped_private += 1
                            deleted += delete_issues(conn, (issue.id,))
                            continue
                        if (
                            existing_updated_on is not None
                            and existing_updated_on.get(issue.id) == issue.updated_on
                        ):
                            skipped_unchanged += 1
                            if on_progress is not None and fetched % commit_chunk_size == 0:
                                on_progress(fetched, upserted)
                                last_reported_fetched = fetched
                            continue
                        chunk.append(issue)
                        if len(chunk) >= commit_chunk_size:
                            upserted += _flush_chunk(conn, chunk)
                            chunk.clear()
                            if on_progress is not None:
                                on_progress(fetched, upserted)
                                last_reported_fetched = fetched
                    if chunk:
                        upserted += _flush_chunk(conn, chunk)
                        if on_progress is not None:
                            on_progress(fetched, upserted)
                            last_reported_fetched = fetched
                    elif on_progress is not None and fetched > last_reported_fetched:
                        on_progress(fetched, upserted)

                    set_sync_state(
                        conn,
                        SYNC_STATE_LAST_SUCCESS_KEY,
                        sync_started_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    )

                if mode == "prune" or prune:
                    remote_ids = client.fetch_all_issue_ids(
                        updated_since=lookback_cutoff,
                        page_size=page_size,
                        project_id=project_id,
                        exclude_private=True,
                    )
                    local_ids = list_issue_ids(conn)
                    if not remote_ids and local_ids and not allow_empty_prune:
                        raise RedmineAPIError(
                            "Refusing to prune all local issues because Redmine returned 0 issues "
                            "(pass --allow-empty-prune to override)"
                        )
                    stale_ids = local_ids - remote_ids
                    if (
                        local_ids
                        and stale_ids
                        and not force_prune
                        and not (allow_empty_prune and not remote_ids)
                    ):
                        delete_ratio = len(stale_ids) / len(local_ids)
                        if delete_ratio > max_prune_ratio:
                            raise RedmineAPIError(
                                f"Refusing to prune {len(stale_ids)}/{len(local_ids)} local issues "
                                f"({delete_ratio:.1%} > max_prune_ratio={max_prune_ratio:.1%}); "
                                "pass --force-prune to override"
                            )
                    deleted += delete_issues(conn, stale_ids)

                total_in_db = count_issues(conn)
        except Exception:
            if deleted > 0 and reload_url is not None:
                try:
                    trigger_reload(reload_url, transport=reload_transport)
                except Exception as reload_exc:
                    logger.warning(
                        "Best-effort reload after partial failure with %d deletion(s) failed: %s",
                        deleted,
                        reload_exc,
                    )
            raise

        reloaded_issues: int | None = None
        if reload_url is not None:
            reloaded_issues = trigger_reload(reload_url, transport=reload_transport)

        return SyncSummary(
            mode=mode,
            fetched=fetched,
            upserted=upserted,
            deleted=deleted,
            total_in_db=total_in_db,
            reloaded_issues=reloaded_issues,
            skipped_private=skipped_private,
            skipped_unchanged=skipped_unchanged,
        )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the Redmine sync command."""
    parser = argparse.ArgumentParser(
        description="Redmine REST API からチケットを同期し、SQLite と検索キャッシュを更新します。",
    )
    parser.add_argument(
        "--mode",
        choices=("incremental", "full", "prune"),
        default="incremental",
        help="同期モード（incremental: 差分更新 / full: 全件更新 / prune: 削除・権限変更分の除外）",
    )
    parser.add_argument(
        "--prune",
        action="store_true",
        help="incremental/full 実行後に削除済み・権限変更済みチケットの除外も行う",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=5 * 365,
        help="取得対象とする更新日の遡り日数（既定: 1825日=5年、0で無制限）",
    )
    parser.add_argument(
        "--margin-minutes",
        type=int,
        default=5,
        help="差分更新時に前回同期の開始時刻（カーソル）から引くマージン分数（既定: 5分）",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=100,
        help="Redmine API 1ページあたりの取得件数（1〜100、既定: 100）",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=16,
        help="埋め込みモデル推論時のバッチサイズ（既定: 16）",
    )
    parser.add_argument(
        "--commit-chunk-size",
        type=int,
        default=100,
        help="SQLite へ一括 UPSERT する単位件数（既定: 100）",
    )
    parser.add_argument(
        "--project-id",
        type=str,
        default=None,
        help="対象プロジェクト（識別子またはID、未指定時は REDMINE_PROJECT_ID）",
    )
    parser.add_argument(
        "--custom-fields",
        type=str,
        default=None,
        help="埋め込むカスタムフィールド名のカンマ区切り（既定: REDMINE_CUSTOM_FIELDS）",
    )
    parser.add_argument(
        "--request-interval",
        type=float,
        default=0.0,
        help="ページネーション間の待機秒数（既定: 0.0）",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="HTTP 429/5xx・通信エラー時の最大リトライ回数（既定: 3）",
    )
    parser.add_argument(
        "--reload-url",
        type=str,
        default=None,
        help="同期後に叩くリロードURL（未指定時は http://127.0.0.1:<PORT>/admin/reload）",
    )
    parser.add_argument(
        "--no-reload",
        action="store_true",
        help="同期後の POST /admin/reload を実行しない",
    )
    parser.add_argument(
        "--allow-empty-prune",
        action="store_true",
        help="Redmine側の該当件数が0件でもローカル全削除を許可する",
    )
    parser.add_argument(
        "--max-prune-ratio",
        type=float,
        default=0.5,
        help="prune時に一括削除を許可するローカル件数比率の上限（0.0〜1.0、既定: 0.5）",
    )
    parser.add_argument(
        "--force-prune",
        action="store_true",
        help="--max-prune-ratio を超える大量削除を許可する",
    )
    parser.add_argument(
        "--force-reembed",
        action="store_true",
        help=(
            "updated_on が一致する既存チケットも再エンベディングする"
            "（full、およびカーソルがないときの incremental で有効）"
        ),
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for Redmine synchronization."""
    args = parse_args(argv)
    cfg = load_sync_config()
    reload_url = None if args.no_reload else (args.reload_url or cfg.reload_url)
    project_id = args.project_id if args.project_id is not None else cfg.project_id
    if args.custom_fields is not None:
        parsed_cf = tuple(part.strip() for part in args.custom_fields.split(",") if part.strip())
        custom_field_names = parsed_cf if parsed_cf else cfg.custom_fields
    else:
        custom_field_names = cfg.custom_fields

    def _print_progress(fetched_count: int, upserted_count: int) -> None:
        print(f"Progress: upserted={upserted_count} (fetched={fetched_count})", flush=True)

    with RedmineClient(
        cfg.redmine_url,
        cfg.redmine_api_key,
        request_interval=args.request_interval,
        max_retries=args.max_retries,
    ) as client:
        summary = sync_issues(
            client,
            cfg.db_path,
            mode=args.mode,
            prune=args.prune,
            max_text_length=cfg.max_text_length,
            lookback_days=args.lookback_days,
            margin_minutes=args.margin_minutes,
            page_size=args.page_size,
            embed_batch_size=args.batch_size,
            commit_chunk_size=args.commit_chunk_size,
            project_id=project_id,
            custom_field_names=custom_field_names,
            reload_url=reload_url,
            allow_empty_prune=args.allow_empty_prune,
            max_prune_ratio=args.max_prune_ratio,
            force_prune=args.force_prune,
            force_reembed=args.force_reembed,
            on_progress=_print_progress,
        )

    print(
        f"Sync completed (mode={summary.mode}): fetched={summary.fetched}, "
        f"upserted={summary.upserted}, skipped_private={summary.skipped_private}, "
        f"skipped_unchanged={summary.skipped_unchanged}, deleted={summary.deleted}, "
        f"total_in_db={summary.total_in_db}, reloaded_issues={summary.reloaded_issues}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
