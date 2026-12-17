"""Slack Block Kit payload builders for minimal-disclosure search results and modals."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from redmine_rag.slack_masking import (
    escape_mrkdwn,
    format_jst_datetime,
    mask_title,
    truncate_text,
)

ACTION_HELPFUL_PREFIX = "feedback_helpful:"
ACTION_CATEGORY_PREFIX = "filter_category:"
ACTION_CATEGORY_CLEAR = "filter_category_clear"
ACTION_MISSING = "feedback_missing"
MODAL_MISSING_CALLBACK_ID = "feedback_missing_modal"

MAX_BUTTON_LABEL_LENGTH = 75
MAX_CATEGORY_BUTTONS = 5
MAX_CATEGORY_VALUE_LENGTH = 200
MAX_TITLE_DISPLAY_LENGTH = 200


@dataclass(frozen=True)
class SlackSearchHit:
    """Minimal search hit fields allowed to be sent to Slack."""

    issue_id: int
    title: str
    url: str
    score: float
    updated_on: str
    category: str | None = None


def _encode_value(payload: dict[str, Any]) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def _extract_unique_categories(hits: Sequence[SlackSearchHit]) -> list[str]:
    seen: set[str] = set()
    categories: list[str] = []
    for hit in hits:
        if hit.category is None:
            continue
        cleaned = hit.category.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            categories.append(cleaned)
            if len(categories) >= MAX_CATEGORY_BUTTONS:
                break
    return categories


def build_search_response(
    search_id: str,
    query: str,
    hits: Sequence[SlackSearchHit],
    *,
    active_category: str | None = None,
    available_categories: Sequence[str] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Build plain fallback text and Block Kit blocks for Slack ephemeral search results."""
    preview_query = escape_mrkdwn(truncate_text(" ".join(query.split()), 120))
    cat_note = f" / カテゴリ絞り込み: `{escape_mrkdwn(active_category)}`" if active_category else ""

    if not hits:
        fallback = f"類似チケットが見つかりませんでした（問い合わせ: {preview_query}）"
        blocks: list[dict[str, Any]] = [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        f"類似チケットが見つかりませんでした。\n"
                        f"問い合わせ: {preview_query}{cat_note}"
                    ),
                },
            }
        ]
        footer_elements: list[dict[str, Any]] = []
        if active_category:
            footer_elements.append(
                {
                    "type": "button",
                    "action_id": ACTION_CATEGORY_CLEAR,
                    "text": {"type": "plain_text", "text": "絞り込み解除"},
                    "value": _encode_value({"s": search_id}),
                }
            )
        footer_elements.append(
            {
                "type": "button",
                "action_id": ACTION_MISSING,
                "text": {"type": "plain_text", "text": "欲しいチケットがなかった"},
                "value": _encode_value({"s": search_id}),
            }
        )
        blocks.append({"type": "actions", "elements": footer_elements})
        return fallback, blocks

    header_text = f"*類似チケット上位{len(hits)}件*（問い合わせ: {preview_query}{cat_note}）"
    fallback = f"類似チケット上位{len(hits)}件（問い合わせ: {preview_query}）"
    blocks = [
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": truncate_text(header_text, 2900)},
        }
    ]

    for rank, hit in enumerate(hits, start=1):
        masked_title = truncate_text(mask_title(hit.title), MAX_TITLE_DISPLAY_LENGTH)
        safe_title = escape_mrkdwn(masked_title, for_link_label=True)
        safe_url = escape_mrkdwn(hit.url)
        jst_updated = format_jst_datetime(hit.updated_on)
        meta_parts: list[str] = []
        if hit.category and hit.category.strip():
            meta_parts.append(f"カテゴリ: {escape_mrkdwn(hit.category.strip())}")
        meta_parts.append(f"類似度 {hit.score:.2f}")
        meta_parts.append(f"更新 {jst_updated}")
        line_text = f"*{rank}. <{safe_url}|#{hit.issue_id} {safe_title}>*\n{' / '.join(meta_parts)}"

        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": truncate_text(line_text, 2900)},
            }
        )
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "action_id": f"{ACTION_HELPFUL_PREFIX}{hit.issue_id}",
                        "text": {"type": "plain_text", "text": "役に立った"},
                        "value": _encode_value({"s": search_id, "i": hit.issue_id, "r": rank}),
                    }
                ],
            }
        )

    categories = (
        [c.strip() for c in available_categories if c.strip()][:MAX_CATEGORY_BUTTONS]
        if available_categories is not None
        else _extract_unique_categories(hits)
    )
    if categories or active_category:
        cat_elements: list[dict[str, Any]] = []
        for idx, cat in enumerate(categories):
            cat_elements.append(
                {
                    "type": "button",
                    "action_id": f"{ACTION_CATEGORY_PREFIX}{idx}",
                    "text": {
                        "type": "plain_text",
                        "text": truncate_text(cat, MAX_BUTTON_LABEL_LENGTH),
                    },
                    "value": _encode_value({"s": search_id, "c": cat[:MAX_CATEGORY_VALUE_LENGTH]}),
                }
            )
        if active_category:
            cat_elements.append(
                {
                    "type": "button",
                    "action_id": ACTION_CATEGORY_CLEAR,
                    "text": {"type": "plain_text", "text": "絞り込み解除"},
                    "value": _encode_value({"s": search_id}),
                }
            )
        blocks.append(
            {
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": "カテゴリで絞り込み:"}],
            }
        )
        blocks.append({"type": "actions", "elements": cat_elements})

    blocks.append({"type": "divider"})
    blocks.append(
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "action_id": ACTION_MISSING,
                    "text": {"type": "plain_text", "text": "欲しいチケットがなかった"},
                    "value": _encode_value({"s": search_id}),
                }
            ],
        }
    )
    return fallback, blocks


def build_missing_modal(search_id: str) -> dict[str, Any]:
    """Build a Slack modal view for reporting missing search results."""
    return {
        "type": "modal",
        "callback_id": MODAL_MISSING_CALLBACK_ID,
        "private_metadata": search_id,
        "title": {"type": "plain_text", "text": "フィードバック送信"},
        "submit": {"type": "plain_text", "text": "送信"},
        "close": {"type": "plain_text", "text": "キャンセル"},
        "blocks": [
            {
                "type": "input",
                "block_id": "missing_issue_block",
                "optional": True,
                "label": {"type": "plain_text", "text": "本当はどのチケットが欲しかったですか？"},
                "element": {
                    "type": "plain_text_input",
                    "action_id": "missing_issue_input",
                    "placeholder": {"type": "plain_text", "text": "例: 12345（番号のみ・任意）"},
                },
            },
            {
                "type": "input",
                "block_id": "missing_comment_block",
                "optional": True,
                "label": {"type": "plain_text", "text": "補足メモ（任意）"},
                "element": {
                    "type": "plain_text_input",
                    "action_id": "missing_comment_input",
                    "multiline": True,
                    "placeholder": {
                        "type": "plain_text",
                        "text": "検索しづらかった点やキーワードがあればご記入ください",
                    },
                },
            },
        ],
    }
