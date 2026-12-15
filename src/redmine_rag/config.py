"""Application configuration loaded strictly from process environment."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from redmine_rag.embedding import DEFAULT_CUSTOM_FIELDS, DEFAULT_MAX_TEXT_LENGTH, MODEL_NAME

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AppConfig:
    """Runtime settings for the search server and indexing helpers."""

    db_path: Path = Path("./data/redmine_rag.db")
    max_text_length: int = DEFAULT_MAX_TEXT_LENGTH
    host: str = "0.0.0.0"
    port: int = 8000
    model_name: str = MODEL_NAME
    device: str = "cpu"
    snippet_length: int = 200
    max_concurrent_encodes: int = 1
    search_rate_limit_requests: int = 60
    search_rate_limit_window_seconds: int = 60
    enable_docs: bool = False


@dataclass(frozen=True)
class SyncConfig:
    """Runtime settings for the Redmine synchronization batch."""

    redmine_url: str
    redmine_api_key: str
    db_path: Path
    max_text_length: int
    reload_url: str
    project_id: str | None = None
    custom_fields: tuple[str, ...] = DEFAULT_CUSTOM_FIELDS
    model_name: str = MODEL_NAME
    device: str = "cpu"


def _parse_positive_int(raw: str | None, name: str, default: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {name} environment value: {raw!r}") from exc
    if value <= 0:
        raise ValueError(f"{name} must be positive, got {value}")
    return value


def _parse_non_negative_int(raw: str | None, name: str, default: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {name} environment value: {raw!r}") from exc
    if value < 0:
        raise ValueError(f"{name} must be non-negative, got {value}")
    return value


def parse_bool_env(raw: str | None, default: bool = False, *, name: str = "boolean") -> bool:
    """Parse an environment variable string into a boolean with explicit validation."""
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid {name} boolean value: {raw!r}")


def _require_non_empty_env(name: str) -> str:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        raise ValueError(f"{name} environment variable is required")
    return raw.strip()


def load_app_config() -> AppConfig:
    """Load application configuration from os.environ (never reads .env files)."""
    raw_db_path = os.environ.get("DB_PATH")
    db_path = Path(raw_db_path.strip()) if raw_db_path and raw_db_path.strip() else Path(
        "./data/redmine_rag.db"
    )

    max_text_length = _parse_positive_int(
        os.environ.get("MAX_TEXT_LENGTH"),
        "MAX_TEXT_LENGTH",
        DEFAULT_MAX_TEXT_LENGTH,
    )

    raw_host = os.environ.get("HOST")
    host = raw_host.strip() if raw_host and raw_host.strip() else "0.0.0.0"

    port = _parse_positive_int(os.environ.get("PORT"), "PORT", 8000)
    if port > 65535:
        raise ValueError(f"PORT must be <= 65535, got {port}")

    max_concurrent_encodes = _parse_positive_int(
        os.environ.get("MAX_CONCURRENT_ENCODES"),
        "MAX_CONCURRENT_ENCODES",
        1,
    )
    search_rate_limit_requests = _parse_non_negative_int(
        os.environ.get("SEARCH_RATE_LIMIT_REQUESTS"),
        "SEARCH_RATE_LIMIT_REQUESTS",
        60,
    )
    search_rate_limit_window_seconds = _parse_positive_int(
        os.environ.get("SEARCH_RATE_LIMIT_WINDOW_SECONDS"),
        "SEARCH_RATE_LIMIT_WINDOW_SECONDS",
        60,
    )
    enable_docs = parse_bool_env(
        os.environ.get("ENABLE_DOCS"),
        default=False,
        name="ENABLE_DOCS",
    )

    return AppConfig(
        db_path=db_path,
        max_text_length=max_text_length,
        host=host,
        port=port,
        max_concurrent_encodes=max_concurrent_encodes,
        search_rate_limit_requests=search_rate_limit_requests,
        search_rate_limit_window_seconds=search_rate_limit_window_seconds,
        enable_docs=enable_docs,
    )


def load_sync_config() -> SyncConfig:
    """Load Redmine sync configuration from os.environ (never reads .env files)."""
    app_cfg = load_app_config()
    redmine_url = _require_non_empty_env("REDMINE_URL").rstrip("/")
    if not (redmine_url.startswith("http://") or redmine_url.startswith("https://")):
        raise ValueError("REDMINE_URL must start with http:// or https://")
    if redmine_url.startswith("http://"):
        logger.warning(
            "REDMINE_URL uses plain HTTP (%s); X-Redmine-API-Key will be transmitted "
            "unencrypted. Use https:// when available.",
            redmine_url,
        )

    redmine_api_key = _require_non_empty_env("REDMINE_API_KEY")
    raw_project_id = os.environ.get("REDMINE_PROJECT_ID")
    project_id = raw_project_id.strip() if raw_project_id and raw_project_id.strip() else None

    raw_custom_fields = os.environ.get("REDMINE_CUSTOM_FIELDS")
    if raw_custom_fields and raw_custom_fields.strip():
        parsed_fields = tuple(
            part.strip() for part in raw_custom_fields.split(",") if part.strip()
        )
        custom_fields = parsed_fields if parsed_fields else DEFAULT_CUSTOM_FIELDS
    else:
        custom_fields = DEFAULT_CUSTOM_FIELDS

    reload_url = f"http://127.0.0.1:{app_cfg.port}/admin/reload"

    return SyncConfig(
        redmine_url=redmine_url,
        redmine_api_key=redmine_api_key,
        db_path=app_cfg.db_path,
        max_text_length=app_cfg.max_text_length,
        reload_url=reload_url,
        project_id=project_id,
        custom_fields=custom_fields,
        model_name=app_cfg.model_name,
        device=app_cfg.device,
    )
