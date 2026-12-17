"""Unit tests for redmine_rag.embedding."""

from __future__ import annotations

import json

import pytest

from redmine_rag.embedding import (
    DOCUMENT_PREFIX,
    MODEL_NAME,
    MODEL_REVISION,
    QUERY_PREFIX,
    RuriEncoder,
    build_document_text,
    build_query_text,
    format_custom_fields_text,
    select_custom_fields,
    serialize_custom_fields,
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


def test_select_and_format_custom_fields_preserves_target_order() -> None:
    raw = [
        ("対応", "再起動した"),
        ("対象外項目", "無視される"),
        ("現象", "エラーが出る"),
        ("原因", "   "),
    ]
    selected = select_custom_fields(raw, ("現象", "原因", "対応"))
    assert selected == [("現象", "エラーが出る"), ("対応", "再起動した")]
    assert format_custom_fields_text(selected) == "現象: エラーが出る\n対応: 再起動した"


def test_build_document_text_orders_custom_fields_before_long_description() -> None:
    custom_fields = [("現象", "画面が固まる"), ("原因", "メモリ不足"), ("対応", "再起動")]
    long_desc = "詳細ログ" * 200
    result = build_document_text(
        "アプリ停止",
        long_desc,
        max_text_length=60,
        custom_fields=custom_fields,
    )
    body = result.removeprefix(DOCUMENT_PREFIX)
    assert len(body) == 60
    expected_prefix = "アプリ停止\n現象: 画面が固まる\n原因: メモリ不足\n対応: 再起動\n詳細ログ"
    assert body.startswith(expected_prefix)


def test_serialize_custom_fields_handles_empty_and_special_values() -> None:
    assert serialize_custom_fields([]) is None
    assert serialize_custom_fields([(" ", "値"), ("現象", "   ")]) is None

    serialized = serialize_custom_fields(
        [
            ("現象", "接続エラー\nERROR: connection refused"),
            ("対応 内容", " 再起動を実施 "),
        ]
    )
    assert serialized is not None
    assert json.loads(serialized) == [
        {"name": "現象", "value": "接続エラー\nERROR: connection refused"},
        {"name": "対応 内容", "value": "再起動を実施"},
    ]


def test_ruri_encoder_pins_default_revision_and_allows_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str, str | None]] = []

    class _FakeSentenceTransformer:
        def __init__(
            self,
            model_name: str,
            *,
            device: str = "cpu",
            revision: str | None = None,
        ) -> None:
            calls.append((model_name, device, revision))

    monkeypatch.setattr("sentence_transformers.SentenceTransformer", _FakeSentenceTransformer)

    default_encoder = RuriEncoder()
    assert default_encoder.revision == MODEL_REVISION

    override_encoder = RuriEncoder(revision="custom-rev")
    assert override_encoder.revision == "custom-rev"

    other_encoder = RuriEncoder(model_name="other/model")
    assert other_encoder.revision is None

    assert calls == [
        (MODEL_NAME, "cpu", MODEL_REVISION),
        (MODEL_NAME, "cpu", "custom-rev"),
        ("other/model", "cpu", None),
    ]
