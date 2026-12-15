"""Unit tests for redmine_rag.embedding."""

from __future__ import annotations

import pytest

from redmine_rag.embedding import (
    DOCUMENT_PREFIX,
    QUERY_PREFIX,
    build_document_text,
    build_query_text,
)


def test_build_document_text_joins_subject_and_description() -> None:
    text = build_document_text("  VPN接続エラー ", "  証明書が無効になる  ")
    assert text == f"{DOCUMENT_PREFIX}VPN接続エラー\n証明書が無効になる"


def test_build_document_text_handles_none_and_whitespace_description() -> None:
    assert build_document_text("件名のみ", None) == f"{DOCUMENT_PREFIX}件名のみ"
    assert build_document_text("件名のみ", "   \n\t  ") == f"{DOCUMENT_PREFIX}件名のみ"


def test_build_document_text_truncates_after_combining_and_keeps_prefix() -> None:
    subject = "件名"
    description = "あ" * 100
    result = build_document_text(subject, description, max_text_length=20)
    assert result.startswith(DOCUMENT_PREFIX)
    body = result.removeprefix(DOCUMENT_PREFIX)
    assert len(body) == 20
    assert body == f"{subject}\n" + ("あ" * 17)


@pytest.mark.parametrize("invalid_len", [0, -1, -100])
def test_build_document_text_rejects_non_positive_max_length(invalid_len: int) -> None:
    with pytest.raises(ValueError, match="max_text_length"):
        build_document_text("件名", "本文", max_text_length=invalid_len)


def test_build_query_text_strips_and_truncates_preserving_prefix() -> None:
    result = build_query_text("  共有フォルダが開けない長い問い合わせ文  ", max_text_length=8)
    assert result == f"{QUERY_PREFIX}共有フォルダが開"


@pytest.mark.parametrize("invalid_len", [0, -5])
def test_build_query_text_rejects_non_positive_max_length(invalid_len: int) -> None:
    with pytest.raises(ValueError, match="max_text_length"):
        build_query_text("問い合わせ", max_text_length=invalid_len)
