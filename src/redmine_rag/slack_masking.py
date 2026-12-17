"""Masking, mrkdwn escaping, truncation, and JST formatting helpers for Slack output."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_SECRET_RE = re.compile(
    r"""(?i)\b(?:password|passwd|pwd|api[_-]?key|access[_-]?token|token|secret)\s*[:=]\s*(?:"[^"]+"|'[^']+'|[^\s,;\"']+)"""
)
_IPV4_RE = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:0\d{1,4}-\d{1,4}-\d{3,4}|0[789]0\d{8})(?!\d)")
_HONORIFIC_NAME_RE = re.compile(
    r"(?<![一-龥々ヶァ-ヶーA-Za-z0-9])"
    r"([おご]?[一-龥々ヶ]{1,5}|[ァ-ヶー]{2,8})"
    r"(様|さん|氏)"
)

_NON_NAME_STEMS: frozenset[str] = frozenset(
    {
        "お客様",
        "お客",
        "御客様",
        "ご担当者",
        "ご担当",
        "担当者",
        "担当",
        "管理者",
        "ご利用者",
        "皆",
        "皆様",
        "各位",
        "貴社",
        "御社",
        "弊社",
        "当社",
        "ユーザー",
        "ユーザ",
        "オペレーター",
        "オペレータ",
        "スタッフ",
        "メンバー",
        "オーナー",
        "クライアント",
        "システム",
        "サーバー",
        "サーバ",
    }
)
_COMPANY_MARKERS: tuple[str, ...] = ("株式会社", "有限会社", "合同会社", "合資会社", "合名会社")


def _replace_honorific_name(match: re.Match[str]) -> str:
    stem = match.group(1)
    full = match.group(0)
    if stem in _NON_NAME_STEMS or full in _NON_NAME_STEMS:
        return full
    if any(marker in stem for marker in _COMPANY_MARKERS):
        return full
    return "[NAME]"


def mask_title(text: str) -> str:
    """Mask personal/sensitive patterns in a ticket title while preserving company names."""
    masked = _EMAIL_RE.sub("[EMAIL]", text)
    masked = _SECRET_RE.sub("[REDACTED]", masked)
    masked = _IPV4_RE.sub("[IP]", masked)
    masked = _PHONE_RE.sub("[TEL]", masked)
    masked = _HONORIFIC_NAME_RE.sub(_replace_honorific_name, masked)
    return masked


def escape_mrkdwn(text: str, *, for_link_label: bool = False) -> str:
    """Escape Slack mrkdwn special characters (&, <, >, and optionally |)."""
    escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if for_link_label:
        escaped = escaped.replace("|", "｜")
    return escaped


def truncate_text(text: str, max_length: int) -> str:
    """Truncate text to at most max_length characters with a trailing ellipsis."""
    if max_length <= 0:
        raise ValueError(f"max_length must be positive, got {max_length}")
    if len(text) <= max_length:
        return text
    if max_length == 1:
        return "…"
    return f"{text[: max_length - 1]}…"


def format_jst_datetime(value: str) -> str:
    """Convert an ISO-8601 timestamp string to 'YYYY/MM/DD HH:MM (JST)'."""
    cleaned = value.strip()
    if not cleaned:
        return value
    iso_value = f"{cleaned[:-1]}+00:00" if cleaned.endswith("Z") else cleaned
    try:
        dt = datetime.fromisoformat(iso_value)
    except ValueError:
        return value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(JST).strftime("%Y/%m/%d %H:%M (JST)")
