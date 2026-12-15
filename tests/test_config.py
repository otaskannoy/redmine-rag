"""Unit tests for redmine_rag.config."""

from __future__ import annotations

from pathlib import Path

import pytest

from redmine_rag.config import load_app_config, load_sync_config
from redmine_rag.embedding import DEFAULT_MAX_TEXT_LENGTH


def test_load_app_config_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DB_PATH", "MAX_TEXT_LENGTH", "HOST", "PORT"):
        monkeypatch.delenv(name, raising=False)

    cfg = load_app_config()
    assert cfg.db_path == Path("./data/redmine_rag.db")
    assert cfg.max_text_length == DEFAULT_MAX_TEXT_LENGTH
    assert cfg.host == "0.0.0.0"
    assert cfg.port == 8000


def test_load_app_config_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_PATH", "/tmp/custom_issues.db")
    monkeypatch.setenv("MAX_TEXT_LENGTH", "2500")
    monkeypatch.setenv("HOST", "127.0.0.1")
    monkeypatch.setenv("PORT", "9090")

    cfg = load_app_config()
    assert cfg.db_path == Path("/tmp/custom_issues.db")
    assert cfg.max_text_length == 2500
    assert cfg.host == "127.0.0.1"
    assert cfg.port == 9090


@pytest.mark.parametrize("bad_port", ["0", "-1", "70000", "abc"])
def test_load_app_config_rejects_invalid_port(
    monkeypatch: pytest.MonkeyPatch,
    bad_port: str,
) -> None:
    monkeypatch.setenv("PORT", bad_port)
    with pytest.raises(ValueError, match="PORT"):
        load_app_config()


@pytest.mark.parametrize("bad_len", ["0", "-10", "xyz"])
def test_load_app_config_rejects_invalid_max_text_length(
    monkeypatch: pytest.MonkeyPatch,
    bad_len: str,
) -> None:
    monkeypatch.setenv("MAX_TEXT_LENGTH", bad_len)
    with pytest.raises(ValueError, match="MAX_TEXT_LENGTH"):
        load_app_config()


def test_load_sync_config_valid_and_trimmed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDMINE_URL", "https://redmine.example.com/")
    monkeypatch.setenv("REDMINE_API_KEY", "dummy-api-key")
    monkeypatch.setenv("REDMINE_PROJECT_ID", " support-project ")
    monkeypatch.setenv("REDMINE_CUSTOM_FIELDS", "現象, 原因, 対応, ")
    monkeypatch.setenv("PORT", "8080")
    monkeypatch.setenv("DB_PATH", "/tmp/sync.db")

    cfg = load_sync_config()
    assert cfg.redmine_url == "https://redmine.example.com"
    assert cfg.redmine_api_key == "dummy-api-key"
    assert cfg.project_id == "support-project"
    assert cfg.custom_fields == ("現象", "原因", "対応")
    assert cfg.reload_url == "http://127.0.0.1:8080/admin/reload"
    assert cfg.db_path == Path("/tmp/sync.db")


def test_load_sync_config_optional_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDMINE_URL", "https://redmine.example.com")
    monkeypatch.setenv("REDMINE_API_KEY", "dummy-api-key")
    monkeypatch.delenv("REDMINE_PROJECT_ID", raising=False)
    monkeypatch.delenv("REDMINE_CUSTOM_FIELDS", raising=False)

    cfg = load_sync_config()
    assert cfg.project_id is None
    assert cfg.custom_fields == ("現象", "原因", "対応")

    monkeypatch.setenv("REDMINE_CUSTOM_FIELDS", "現象,原因")
    cfg_custom = load_sync_config()
    assert cfg_custom.custom_fields == ("現象", "原因")


def test_load_sync_config_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDMINE_URL", raising=False)
    monkeypatch.delenv("REDMINE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="REDMINE_URL"):
        load_sync_config()

    monkeypatch.setenv("REDMINE_URL", "ftp://redmine.example.com")
    monkeypatch.setenv("REDMINE_API_KEY", "dummy-api-key")
    with pytest.raises(ValueError, match="http:// or https://"):
        load_sync_config()

    monkeypatch.setenv("REDMINE_URL", "https://redmine.example.com")
    monkeypatch.setenv("REDMINE_API_KEY", "   ")
    with pytest.raises(ValueError, match="REDMINE_API_KEY"):
        load_sync_config()
