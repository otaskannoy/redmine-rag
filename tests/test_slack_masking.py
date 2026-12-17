"""Unit tests for redmine_rag.slack_masking."""

from __future__ import annotations

import pytest

from redmine_rag.slack_masking import (
    escape_mrkdwn,
    format_jst_datetime,
    mask_title,
    truncate_text,
)


def test_mask_title_masks_personal_and_secret_patterns() -> None:
    raw = (
        "山田様 端末(192.168.10.25)で test.user@example.com の連絡先 090-1234-5678 / "
        "08012345678 と password=Secret123! api_key: abc_xyz がエラー"
    )
    masked = mask_title(raw)
    assert "山田" not in masked
    assert "[NAME]" in masked
    assert "192.168.10.25" not in masked
    assert "[IP]" in masked
    assert "test.user@example.com" not in masked
    assert "[EMAIL]" in masked
    assert "090-1234-5678" not in masked
    assert "08012345678" not in masked
    assert "[TEL]" in masked
    assert "Secret123!" not in masked
    assert "abc_xyz" not in masked
    assert "[REDACTED]" in masked

    quoted = "エラー password=\"my secret 123\" と api_key='tok_abc_123' を確認"
    masked_quoted = mask_title(quoted)
    assert "my secret 123" not in masked_quoted
    assert "tok_abc_123" not in masked_quoted
    assert masked_quoted == "エラー [REDACTED] と [REDACTED] を確認"


def test_mask_title_preserves_general_terms_and_company_names() -> None:
    raw = "株式会社サンプル お客様のご担当者様向けVPN接続エラー（タナカさん対応分）"
    masked = mask_title(raw)
    assert "株式会社サンプル" in masked
    assert "お客様" in masked
    assert "ご担当者様" in masked
    assert "タナカ" not in masked
    assert "[NAME]" in masked

    corp_honorific = "有限会社ベータ様 申請件"
    assert "有限会社ベータ様" in mask_title(corp_honorific)


def test_escape_mrkdwn_order_and_pipe() -> None:
    text = "A & B <tag> | C"
    assert escape_mrkdwn(text) == "A &amp; B &lt;tag&gt; | C"
    assert escape_mrkdwn(text, for_link_label=True) == "A &amp; B &lt;tag&gt; ｜ C"


def test_truncate_text_and_jst_format() -> None:
    assert truncate_text("あいうえお", 5) == "あいうえお"
    assert truncate_text("あいうえおか", 4) == "あいう…"
    assert truncate_text("あいう", 1) == "…"
    with pytest.raises(ValueError, match="max_length"):
        truncate_text("abc", 0)

    assert format_jst_datetime("2026-12-17T01:05:00Z") == "2026/12/17 10:05 (JST)"
    assert format_jst_datetime("not-a-date") == "not-a-date"
    assert format_jst_datetime("") == ""
