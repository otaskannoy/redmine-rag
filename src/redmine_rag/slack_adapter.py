"""Slack Socket Mode adapter delegating search queries to the local FastAPI server."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from redmine_rag.api import MAX_QUERY_LENGTH
from redmine_rag.slack_blocks import (
    ACTION_CATEGORY_CLEAR,
    ACTION_CATEGORY_SELECT,
    ACTION_HELPFUL_PREFIX,
    ACTION_MISSING,
    BLOCK_CATEGORY_SELECT_PREFIX,
    MODAL_MISSING_CALLBACK_ID,
    SlackSearchHit,
    build_category_options,
    build_missing_modal,
    build_search_response,
)
from redmine_rag.slack_store import (
    DEFAULT_SLACK_DB_PATH,
    get_search,
    init_slack_db,
    open_slack_connection,
    record_feedback,
    record_search,
)

logger = logging.getLogger(__name__)
LOCAL_SEARCH_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_SLACK_RATE_LIMIT_REQUESTS = 20
DEFAULT_SLACK_RATE_LIMIT_WINDOW_SECONDS = 60


class SlackSearchError(RuntimeError):
    """Raised when querying the local search API fails."""


@dataclass(frozen=True)
class SlackAdapterConfig:
    """Configuration for the Slack Socket Mode adapter."""

    bot_token: str
    app_token: str
    allowed_channel_ids: frozenset[str]
    search_url: str = "http://127.0.0.1:8000/search"
    db_path: Path = DEFAULT_SLACK_DB_PATH
    rate_limit_requests: int = DEFAULT_SLACK_RATE_LIMIT_REQUESTS
    rate_limit_window_seconds: int = DEFAULT_SLACK_RATE_LIMIT_WINDOW_SECONDS


def _parse_int_env(
    raw: str | None,
    *,
    default: int,
    name: str,
    minimum: int,
    maximum: int | None = None,
) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum or (maximum is not None and value > maximum):
        bound = f"{minimum}..{maximum}" if maximum is not None else f">= {minimum}"
        raise ValueError(f"{name} must be {bound}, got {value}")
    return value


def load_slack_config(environ: Mapping[str, str] | None = None) -> SlackAdapterConfig:
    """Load Slack adapter configuration from process environment variables."""
    env = os.environ if environ is None else environ

    bot_token = env.get("SLACK_BOT_TOKEN", "").strip()
    if not bot_token:
        raise ValueError("SLACK_BOT_TOKEN environment variable is required")
    if not bot_token.startswith("xoxb-"):
        raise ValueError("SLACK_BOT_TOKEN must start with 'xoxb-'")

    app_token = env.get("SLACK_APP_TOKEN", "").strip()
    if not app_token:
        raise ValueError("SLACK_APP_TOKEN environment variable is required")
    if not app_token.startswith("xapp-"):
        raise ValueError("SLACK_APP_TOKEN must start with 'xapp-'")

    raw_channels = env.get("SLACK_ALLOWED_CHANNEL_IDS", "")
    allowed_channels = frozenset(part.strip() for part in raw_channels.split(",") if part.strip())
    if not allowed_channels:
        logger.warning(
            "SLACK_ALLOWED_CHANNEL_IDS is empty; all Slack requests will be denied (fail-closed)."
        )

    raw_search_url = env.get("SLACK_SEARCH_URL", "").strip()
    if raw_search_url:
        parsed_url = urlparse(raw_search_url)
        if (
            parsed_url.scheme not in ("http", "https")
            or parsed_url.hostname not in LOCAL_SEARCH_HOSTS
        ):
            raise ValueError(
                "SLACK_SEARCH_URL must use http(s) on a loopback host "
                "(127.0.0.1, localhost, or ::1)"
            )
        search_url = raw_search_url
    else:
        port = _parse_int_env(
            env.get("PORT"),
            default=8000,
            name="PORT",
            minimum=1,
            maximum=65535,
        )
        search_url = f"http://127.0.0.1:{port}/search"

    raw_db = env.get("SLACK_DB_PATH", "").strip()
    db_path = Path(raw_db) if raw_db else DEFAULT_SLACK_DB_PATH

    rate_limit_requests = _parse_int_env(
        env.get("SLACK_RATE_LIMIT_REQUESTS"),
        default=DEFAULT_SLACK_RATE_LIMIT_REQUESTS,
        name="SLACK_RATE_LIMIT_REQUESTS",
        minimum=0,
    )
    rate_limit_window_seconds = _parse_int_env(
        env.get("SLACK_RATE_LIMIT_WINDOW_SECONDS"),
        default=DEFAULT_SLACK_RATE_LIMIT_WINDOW_SECONDS,
        name="SLACK_RATE_LIMIT_WINDOW_SECONDS",
        minimum=1,
    )

    return SlackAdapterConfig(
        bot_token=bot_token,
        app_token=app_token,
        allowed_channel_ids=allowed_channels,
        search_url=search_url,
        db_path=db_path,
        rate_limit_requests=rate_limit_requests,
        rate_limit_window_seconds=rate_limit_window_seconds,
    )


class _UserRateLimiter:
    """Thread-safe sliding-window per-user rate limiter."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: float,
        *,
        cleanup_interval_seconds: float = 60.0,
    ) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._cleanup_interval_seconds = cleanup_interval_seconds
        self._last_cleanup: float = time.monotonic()
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, user_id: str) -> bool:
        if self._max_requests <= 0:
            return True
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            if (
                len(self._buckets) > 1024
                and now - self._last_cleanup >= self._cleanup_interval_seconds
            ):
                self._last_cleanup = now
                stale = [
                    key
                    for key, stamps in self._buckets.items()
                    if not stamps or stamps[-1] <= cutoff
                ]
                for key in stale:
                    del self._buckets[key]
            bucket = self._buckets.setdefault(user_id, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                return False
            bucket.append(now)
            return True


def search_tickets(
    search_url: str,
    query: str,
    *,
    top_k: int = 5,
    category: str | None = None,
    timeout: float = 15.0,
    transport: httpx.BaseTransport | None = None,
    client: httpx.Client | None = None,
) -> list[SlackSearchHit]:
    """Call POST /search on the local FastAPI server bypassing proxy env vars."""
    payload: dict[str, Any] = {"query": query, "top_k": top_k}
    if category is not None and category.strip():
        payload["category"] = category.strip()

    try:
        if client is not None:
            response = client.post(search_url, json=payload)
        else:
            with httpx.Client(timeout=timeout, transport=transport, trust_env=False) as temp_client:
                response = temp_client.post(search_url, json=payload)
    except httpx.RequestError as exc:
        raise SlackSearchError(f"Failed to connect to search API {search_url}: {exc}") from exc

    if response.status_code != 200:
        raise SlackSearchError(f"Search API {search_url} returned HTTP {response.status_code}")

    try:
        body = response.json()
    except ValueError as exc:
        raise SlackSearchError(f"Invalid JSON from search API {search_url}") from exc

    if not isinstance(body, dict) or not isinstance(body.get("results"), list):
        raise SlackSearchError("Unexpected payload from search API")

    hits: list[SlackSearchHit] = []
    for raw in body["results"]:
        if not isinstance(raw, dict):
            continue
        raw_cat = raw.get("category")
        hits.append(
            SlackSearchHit(
                issue_id=int(raw["issue_id"]),
                title=str(raw["title"]),
                url=str(raw["url"]),
                score=float(raw["score"]),
                updated_on=str(raw["updated_on"]),
                category=str(raw_cat) if raw_cat is not None else None,
            )
        )
    return hits


def fetch_categories(
    categories_url: str,
    *,
    timeout: float = 5.0,
    transport: httpx.BaseTransport | None = None,
    client: httpx.Client | None = None,
) -> list[str]:
    """Call GET /categories on the local FastAPI server bypassing proxy env vars."""
    try:
        if client is not None:
            response = client.get(categories_url, timeout=timeout)
        else:
            with httpx.Client(timeout=timeout, transport=transport, trust_env=False) as temp_client:
                response = temp_client.get(categories_url)
    except httpx.RequestError as exc:
        raise SlackSearchError(
            f"Failed to connect to categories API {categories_url}: {exc}"
        ) from exc

    if response.status_code != 200:
        raise SlackSearchError(
            f"Categories API {categories_url} returned HTTP {response.status_code}"
        )

    try:
        body = response.json()
    except ValueError as exc:
        raise SlackSearchError(f"Invalid JSON from categories API {categories_url}") from exc

    if not isinstance(body, dict) or not isinstance(body.get("categories"), list):
        raise SlackSearchError("Unexpected payload from categories API")

    return [str(cat).strip() for cat in body["categories"] if isinstance(cat, str) and cat.strip()]


def _parse_action_value(raw_value: Any) -> dict[str, Any]:
    if not isinstance(raw_value, str) or not raw_value.strip():
        return {}
    try:
        parsed = json.loads(raw_value)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _extract_user_and_channel(body: Mapping[str, Any]) -> tuple[str, str | None]:
    user_obj = body.get("user")
    user_id = str(user_obj.get("id") or "").strip() if isinstance(user_obj, Mapping) else ""
    channel_obj = body.get("channel")
    channel_id = (
        str(channel_obj.get("id") or "").strip() if isinstance(channel_obj, Mapping) else ""
    )
    return user_id, (channel_id or None)


class SlackAdapterService:
    """Testable business logic for Slack slash commands, actions, and modals."""

    def __init__(
        self,
        config: SlackAdapterConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._config = config
        self._categories_url = urljoin(config.search_url, "/categories")
        self._client = httpx.Client(timeout=15.0, transport=transport, trust_env=False)
        self._categories_lock = threading.Lock()
        self._categories_cache: list[str] = []
        self._categories_cached_at: float = 0.0
        self._categories_ttl_seconds: float = 60.0
        self._rate_limiter = _UserRateLimiter(
            config.rate_limit_requests,
            float(config.rate_limit_window_seconds),
        )
        init_slack_db(config.db_path)

    def _get_categories(self) -> list[str]:
        now = time.monotonic()
        with self._categories_lock:
            if (
                self._categories_cache
                and now - self._categories_cached_at < self._categories_ttl_seconds
            ):
                return list(self._categories_cache)
        try:
            categories = fetch_categories(self._categories_url, client=self._client)
        except SlackSearchError as exc:
            logger.warning("Failed to fetch categories: %s", exc)
            with self._categories_lock:
                return list(self._categories_cache)
        with self._categories_lock:
            self._categories_cache = categories
            self._categories_cached_at = time.monotonic()
            return list(self._categories_cache)

    def close(self) -> None:
        """Close the shared HTTP client."""
        self._client.close()

    def is_channel_allowed(self, channel_id: str | None) -> bool:
        """Return True only when allowlist is non-empty and contains channel_id."""
        if not self._config.allowed_channel_ids or not channel_id:
            return False
        return channel_id in self._config.allowed_channel_ids

    def _audit_results_payload(self, hits: list[SlackSearchHit]) -> list[dict[str, Any]]:
        return [
            {"issue_id": hit.issue_id, "rank": rank, "score": hit.score}
            for rank, hit in enumerate(hits, start=1)
        ]

    def handle_command(
        self,
        ack: Callable[[], None],
        respond: Callable[..., Any],
        command: Mapping[str, Any],
    ) -> None:
        """Handle /redmine slash command."""
        ack()
        user_id = str(command.get("user_id") or "").strip()
        channel_id = str(command.get("channel_id") or "").strip() or None
        raw_query = str(command.get("text") or "").strip()

        if not self.is_channel_allowed(channel_id):
            with contextlib.closing(open_slack_connection(self._config.db_path)) as conn:
                record_search(
                    conn,
                    query=raw_query,
                    user_id=user_id,
                    channel_id=channel_id,
                    results=(),
                    allowed=False,
                )
            respond(
                response_type="ephemeral",
                text=(
                    "このチャンネルでは `/redmine` を利用できません。"
                    "許可された専用チャンネルで実行してください。"
                ),
            )
            return

        if not raw_query:
            respond(
                response_type="ephemeral",
                text="使い方: `/redmine <問い合わせ内容>`（例: `/redmine VPNに接続できない`）",
            )
            return

        if len(raw_query) > MAX_QUERY_LENGTH:
            respond(
                response_type="ephemeral",
                text=(
                    f"問い合わせ内容は {MAX_QUERY_LENGTH} 文字以内で入力してください"
                    f"（現在 {len(raw_query)} 文字）。"
                ),
            )
            return

        if not self._rate_limiter.allow(user_id or "unknown"):
            respond(
                response_type="ephemeral",
                text="検索回数の上限に達しました。少し待ってから再度お試しください。",
            )
            return

        try:
            hits = search_tickets(
                self._config.search_url,
                raw_query,
                top_k=5,
                client=self._client,
            )
        except SlackSearchError as exc:
            logger.warning("Search API error in /redmine: %s", exc)
            respond(
                response_type="ephemeral",
                text="検索サーバーに接続できませんでした。しばらく待ってから再度お試しください。",
            )
            return

        with contextlib.closing(open_slack_connection(self._config.db_path)) as conn:
            search_id = record_search(
                conn,
                query=raw_query,
                user_id=user_id,
                channel_id=channel_id,
                results=self._audit_results_payload(hits),
                allowed=True,
            )

        fallback, blocks = build_search_response(search_id, raw_query, hits)
        respond(response_type="ephemeral", text=fallback, blocks=blocks)

    def handle_category_options(
        self,
        ack: Callable[..., Any],
        payload: Mapping[str, Any],
        body: Mapping[str, Any],
    ) -> None:
        """Supply typeahead category options for external_select combobox."""
        _, channel_id = _extract_user_and_channel(body)
        if not self.is_channel_allowed(channel_id):
            ack(options=[])
            return
        keyword = str(payload.get("value") or "").strip()
        ack(options=build_category_options(self._get_categories(), keyword))

    def handle_category_action(
        self,
        ack: Callable[[], None],
        respond: Callable[..., Any],
        body: Mapping[str, Any],
        action: Mapping[str, Any],
    ) -> None:
        """Re-run search with a selected category (or clear filter) and replace ephemeral msg."""
        ack()
        user_id, channel_id = _extract_user_and_channel(body)
        if not self.is_channel_allowed(channel_id):
            with contextlib.closing(open_slack_connection(self._config.db_path)) as conn:
                record_search(
                    conn,
                    query="",
                    user_id=user_id,
                    channel_id=channel_id,
                    results=(),
                    allowed=False,
                )
            respond(
                response_type="ephemeral",
                replace_original=False,
                text="このチャンネルでは操作を実行できません。",
            )
            return

        search_id = ""
        target_category: str | None = None
        if action.get("action_id") == ACTION_CATEGORY_CLEAR:
            payload = _parse_action_value(action.get("value"))
            search_id = str(payload.get("s") or "").strip()
        else:
            block_id = str(action.get("block_id") or "")
            if block_id.startswith(BLOCK_CATEGORY_SELECT_PREFIX):
                search_id = block_id.removeprefix(BLOCK_CATEGORY_SELECT_PREFIX).strip()
            selected = action.get("selected_option")
            if isinstance(selected, Mapping):
                raw_cat = selected.get("value")
                if isinstance(raw_cat, str) and raw_cat.strip():
                    target_category = raw_cat.strip()

        with contextlib.closing(open_slack_connection(self._config.db_path)) as conn:
            stored = get_search(conn, search_id) if search_id else None

        if stored is None:
            respond(
                response_type="ephemeral",
                replace_original=False,
                text="元の検索履歴が見つかりませんでした。もう一度 `/redmine` を実行してください。",
            )
            return

        if not self._rate_limiter.allow(user_id or "unknown"):
            respond(
                response_type="ephemeral",
                replace_original=False,
                text="検索回数の上限に達しました。少し待ってから再度お試しください。",
            )
            return

        try:
            hits = search_tickets(
                self._config.search_url,
                stored.query,
                top_k=5,
                category=target_category,
                client=self._client,
            )
        except SlackSearchError as exc:
            logger.warning("Search API error in category filter: %s", exc)
            respond(
                response_type="ephemeral",
                replace_original=False,
                text="検索サーバーに接続できませんでした。しばらく待ってから再度お試しください。",
            )
            return

        with contextlib.closing(open_slack_connection(self._config.db_path)) as conn:
            new_search_id = record_search(
                conn,
                query=stored.query,
                category=target_category,
                user_id=user_id,
                channel_id=channel_id,
                results=self._audit_results_payload(hits),
                allowed=True,
            )

        fallback, blocks = build_search_response(
            new_search_id,
            stored.query,
            hits,
            active_category=target_category,
        )
        respond(
            response_type="ephemeral",
            replace_original=True,
            text=fallback,
            blocks=blocks,
        )

    def handle_helpful_action(
        self,
        ack: Callable[[], None],
        respond: Callable[..., Any],
        body: Mapping[str, Any],
        action: Mapping[str, Any],
    ) -> None:
        """Record a helpful ticket click idempotently."""
        ack()
        user_id, channel_id = _extract_user_and_channel(body)
        if not self.is_channel_allowed(channel_id):
            respond(
                response_type="ephemeral",
                replace_original=False,
                text="このチャンネルでは操作を実行できません。",
            )
            return
        payload = _parse_action_value(action.get("value"))
        search_id = str(payload.get("s", "")).strip()
        raw_issue = payload.get("i")
        raw_rank = payload.get("r")
        if not search_id or not isinstance(raw_issue, int) or isinstance(raw_issue, bool):
            return
        rank = raw_rank if isinstance(raw_rank, int) and not isinstance(raw_rank, bool) else None

        with contextlib.closing(open_slack_connection(self._config.db_path)) as conn:
            inserted = record_feedback(
                conn,
                search_id=search_id,
                user_id=user_id,
                kind="helpful",
                issue_id=raw_issue,
                rank=rank,
            )

        if inserted:
            respond(
                response_type="ephemeral",
                replace_original=False,
                text=f"チケット #{raw_issue} のフィードバック（役に立った）を記録しました。",
            )
        else:
            respond(
                response_type="ephemeral",
                replace_original=False,
                text=f"チケット #{raw_issue} のフィードバックは既に記録済みです。",
            )

    def handle_missing_action(
        self,
        ack: Callable[[], None],
        body: Mapping[str, Any],
        action: Mapping[str, Any],
        client: Any,
    ) -> None:
        """Open the missing-result modal immediately before trigger_id expires."""
        ack()
        _, channel_id = _extract_user_and_channel(body)
        if not self.is_channel_allowed(channel_id):
            return
        trigger_id = str(body.get("trigger_id", "")).strip()
        if not trigger_id:
            return
        payload = _parse_action_value(action.get("value"))
        search_id = str(payload.get("s", "")).strip()
        try:
            client.views_open(trigger_id=trigger_id, view=build_missing_modal(search_id))
        except Exception as exc:
            logger.error("Failed to open missing-result modal: %s", exc)

    def handle_missing_submission(
        self,
        ack: Callable[[], None],
        body: Mapping[str, Any],
        view: Mapping[str, Any],
    ) -> None:
        """Persist modal feedback when the user reports no matching ticket was found."""
        ack()
        search_id = str(view.get("private_metadata", "")).strip()
        if not search_id:
            return
        user_id, _ = _extract_user_and_channel(body)
        state = view.get("state")
        values = state.get("values", {}) if isinstance(state, Mapping) else {}

        issue_val = (
            values.get("missing_issue_block", {}).get("missing_issue_input", {}).get("value")
            if isinstance(values, Mapping)
            else None
        )
        comment_val = (
            values.get("missing_comment_block", {}).get("missing_comment_input", {}).get("value")
            if isinstance(values, Mapping)
            else None
        )

        parsed_issue_id = 0
        if isinstance(issue_val, str) and issue_val.strip():
            digits = issue_val.strip().lstrip("#")
            if digits.isdigit() and len(digits) <= 10:
                candidate = int(digits)
                if candidate > 0:
                    parsed_issue_id = candidate

        comment_text = str(comment_val).strip() if isinstance(comment_val, str) else None
        with contextlib.closing(open_slack_connection(self._config.db_path)) as conn:
            stored = get_search(conn, search_id)
            if stored is None or not self.is_channel_allowed(stored.channel_id):
                return
            record_feedback(
                conn,
                search_id=search_id,
                user_id=user_id,
                kind="missing",
                issue_id=parsed_issue_id,
                comment=comment_text,
            )


def create_bolt_app(
    config: SlackAdapterConfig,
    *,
    transport: httpx.BaseTransport | None = None,
    token_verification_enabled: bool = True,
    service: SlackAdapterService | None = None,
) -> Any:
    """Create and wire a Slack Bolt App with Socket Mode handlers."""
    try:
        from slack_bolt import App
    except ImportError as exc:
        raise RuntimeError(
            "slack-bolt is not installed. Run 'uv sync --extra slack' to enable Slack adapter."
        ) from exc

    app = App(token=config.bot_token, token_verification_enabled=token_verification_enabled)
    service = service or SlackAdapterService(config, transport=transport)

    @app.command("/redmine")
    def _on_command(
        ack: Callable[[], None],
        respond: Callable[..., Any],
        command: Mapping[str, Any],
    ) -> None:
        service.handle_command(ack, respond, command)

    @app.options(ACTION_CATEGORY_SELECT)
    def _on_category_options(
        ack: Callable[..., Any],
        payload: Mapping[str, Any],
        body: Mapping[str, Any],
    ) -> None:
        service.handle_category_options(ack, payload, body)

    @app.action(ACTION_CATEGORY_SELECT)
    def _on_category_select(
        ack: Callable[[], None],
        respond: Callable[..., Any],
        body: Mapping[str, Any],
        action: Mapping[str, Any],
    ) -> None:
        service.handle_category_action(ack, respond, body, action)

    @app.action(ACTION_CATEGORY_CLEAR)
    def _on_category_clear(
        ack: Callable[[], None],
        respond: Callable[..., Any],
        body: Mapping[str, Any],
        action: Mapping[str, Any],
    ) -> None:
        service.handle_category_action(ack, respond, body, action)

    @app.action(re.compile(rf"^{re.escape(ACTION_HELPFUL_PREFIX)}"))
    def _on_helpful(
        ack: Callable[[], None],
        respond: Callable[..., Any],
        body: Mapping[str, Any],
        action: Mapping[str, Any],
    ) -> None:
        service.handle_helpful_action(ack, respond, body, action)

    @app.action(ACTION_MISSING)
    def _on_missing(
        ack: Callable[[], None],
        body: Mapping[str, Any],
        action: Mapping[str, Any],
        client: Any,
    ) -> None:
        service.handle_missing_action(ack, body, action, client)

    @app.view(MODAL_MISSING_CALLBACK_ID)
    def _on_missing_submit(
        ack: Callable[[], None],
        body: Mapping[str, Any],
        view: Mapping[str, Any],
    ) -> None:
        service.handle_missing_submission(ack, body, view)

    return app


def main() -> None:
    """Start the Slack Socket Mode adapter."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        from slack_bolt.adapter.socket_mode import SocketModeHandler
    except ImportError as exc:
        raise RuntimeError(
            "slack-bolt is not installed. Run 'uv sync --extra slack' to enable Slack adapter."
        ) from exc

    cfg = load_slack_config()
    service = SlackAdapterService(cfg)
    app = create_bolt_app(cfg, service=service)
    try:
        SocketModeHandler(app, cfg.app_token).start()
    finally:
        service.close()
