"""Unit tests for redmine_rag.slack_blocks."""

from __future__ import annotations

import json

from redmine_rag.slack_blocks import (
    ACTION_CATEGORY_CLEAR,
    ACTION_CATEGORY_PREFIX,
    ACTION_HELPFUL_PREFIX,
    ACTION_MISSING,
    MAX_BUTTON_LABEL_LENGTH,
    MAX_CATEGORY_VALUE_LENGTH,
    MAX_TITLE_DISPLAY_LENGTH,
    MODAL_MISSING_CALLBACK_ID,
    SlackSearchHit,
    build_missing_modal,
    build_search_response,
)


def _collect_action_ids(blocks: list[dict[str, object]]) -> list[str]:
    ids: list[str] = []
    for block in blocks:
        elements = block.get("elements")
        if not isinstance(elements, list):
            continue
        for elem in elements:
            if isinstance(elem, dict) and isinstance(elem.get("action_id"), str):
                ids.append(elem["action_id"])
    return ids


def test_build_search_response_enforces_minimal_disclosure_and_unique_action_ids() -> None:
    long_category = "株式会社" + ("あ" * 80)
    hits = [
        SlackSearchHit(
            issue_id=101,
            title="山田様 VPN <A&B> | 接続不可 090-1111-2222",
            url="https://redmine.example.com/issues/101",
            score=0.9123,
            updated_on="2026-12-17T01:05:00Z",
            category=long_category,
        ),
        SlackSearchHit(
            issue_id=102,
            title="株式会社サンプル 証明書更新",
            url="https://redmine.example.com/issues/102",
            score=0.81,
            updated_on="2026-12-16T00:00:00Z",
            category="別カテゴリ",
        ),
    ]

    fallback, blocks = build_search_response("search-uuid-1", "VPN 接続できない", hits)
    assert "類似チケット上位2件" in fallback
    assert len(blocks) <= 50

    serialized = json.dumps(blocks, ensure_ascii=False)
    # Minimal disclosure: no custom fields / description labels
    assert "現象:" not in serialized
    assert "原因:" not in serialized
    assert "対応:" not in serialized
    # Title masking + mrkdwn escaping + JST conversion
    assert "山田" not in serialized
    assert "[NAME]" in serialized
    assert "[TEL]" in serialized
    assert "&lt;A&amp;B&gt; ｜ 接続不可" in serialized
    assert "2026/12/17 10:05 (JST)" in serialized
    assert "株式会社サンプル" in serialized

    # All action_ids must be unique
    action_ids = _collect_action_ids(blocks)
    assert len(action_ids) == len(set(action_ids))
    assert f"{ACTION_HELPFUL_PREFIX}101" in action_ids
    assert f"{ACTION_HELPFUL_PREFIX}102" in action_ids
    assert f"{ACTION_CATEGORY_PREFIX}0" in action_ids
    assert f"{ACTION_CATEGORY_PREFIX}1" in action_ids
    assert ACTION_MISSING in action_ids

    # Category button label must be <= 75 chars
    for block in blocks:
        if block.get("type") == "actions":
            for elem in block["elements"]:
                if str(elem.get("action_id", "")).startswith(ACTION_CATEGORY_PREFIX):
                    assert len(elem["text"]["text"]) <= MAX_BUTTON_LABEL_LENGTH


def test_build_search_response_active_category_and_empty_hits() -> None:
    _, empty_blocks = build_search_response(
        "search-uuid-2",
        "存在しない件",
        [],
        active_category="株式会社アルファ",
    )
    action_ids = _collect_action_ids(empty_blocks)
    assert ACTION_CATEGORY_CLEAR in action_ids
    assert ACTION_MISSING in action_ids


def test_build_missing_modal_structure() -> None:
    modal = build_missing_modal("search-uuid-3")
    assert modal["type"] == "modal"
    assert modal["callback_id"] == MODAL_MISSING_CALLBACK_ID
    assert modal["private_metadata"] == "search-uuid-3"
    assert len(modal["blocks"]) == 2


def test_build_search_response_truncates_extremely_long_category_value() -> None:
    huge_category = "あ" * 2500
    hits = [
        SlackSearchHit(
            issue_id=201,
            title="長大カテゴリテスト",
            url="https://redmine.example.com/issues/201",
            score=0.9,
            updated_on="2026-12-17T00:00:00Z",
            category=huge_category,
        )
    ]
    _, blocks = build_search_response("search-uuid-4", "テスト", hits)
    for block in blocks:
        if block.get("type") == "actions":
            for elem in block["elements"]:
                if str(elem.get("action_id", "")).startswith(ACTION_CATEGORY_PREFIX):
                    assert len(elem["text"]["text"]) <= MAX_BUTTON_LABEL_LENGTH
                    assert len(elem["value"]) <= 2000
                    assert len(json.loads(elem["value"])["c"]) == MAX_CATEGORY_VALUE_LENGTH


def test_build_search_response_truncates_long_title_without_breaking_link() -> None:
    huge_title = "あ" * 3500
    hits = [
        SlackSearchHit(
            issue_id=202,
            title=huge_title,
            url="https://redmine.example.com/issues/202",
            score=0.88,
            updated_on="2026-12-17T00:00:00Z",
            category="カテゴリA",
        )
    ]
    _, blocks = build_search_response("search-uuid-5", "テスト", hits)
    result_text = str(blocks[1]["text"]["text"])
    first_line, meta_line = result_text.split("\n", 1)
    assert first_line.startswith("*1. <https://redmine.example.com/issues/202|#202 ")
    assert first_line.endswith("…>*")
    label = first_line.split("|#202 ", 1)[1][:-2]
    assert len(label) == MAX_TITLE_DISPLAY_LENGTH
    assert "類似度 0.88" in meta_line
