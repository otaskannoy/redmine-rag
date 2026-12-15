"""Application configuration loaded strictly from process environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from redmine_rag.embedding import DEFAULT_MAX_TEXT_LENGTH, MODEL_NAME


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

    return AppConfig(
        db_path=db_path,
        max_text_length=max_text_length,
        host=host,
        port=port,
    )
