"""Redmine REST API client using httpx."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

logger = logging.getLogger(__name__)
MAX_RETRY_AFTER_SECONDS = 60.0
DEFAULT_PAGE_OVERLAP = 5


class RedmineAPIError(RuntimeError):
    """Raised when a Redmine REST API request fails or returns invalid data."""


@dataclass(frozen=True)
class RedmineIssue:
    """Issue payload normalized from Redmine /issues.json."""

    id: int
    subject: str
    description: str | None
    updated_on: str
    url: str
    project_id: int | None = None
    category: str | None = None
    custom_fields: tuple[tuple[str, str], ...] = ()
    is_private: bool = False


def _parse_category(raw_category: Any) -> str | None:
    if isinstance(raw_category, dict):
        name = raw_category.get("name")
        if name is not None and str(name).strip():
            return str(name).strip()
    return None


def _stringify_custom_field_value(raw_value: Any) -> str:
    if raw_value is None:
        return ""
    if isinstance(raw_value, list):
        parts = [str(item).strip() for item in raw_value if item is not None and str(item).strip()]
        return ", ".join(parts)
    return str(raw_value).strip()


def _parse_custom_fields(raw_fields: Any) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw_fields, list):
        return ()
    parsed: list[tuple[str, str]] = []
    for entry in raw_fields:
        if not isinstance(entry, dict):
            continue
        raw_name = entry.get("name")
        if raw_name is None:
            continue
        name = str(raw_name).strip()
        value = _stringify_custom_field_value(entry.get("value"))
        if name and value:
            parsed.append((name, value))
    return tuple(parsed)


def parse_iso_datetime(value: str) -> datetime:
    """Parse an ISO-8601 timestamp (including trailing 'Z') into UTC datetime."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Timestamp string must not be empty")
    if cleaned.endswith("Z"):
        cleaned = f"{cleaned[:-1]}+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def format_redmine_since(dt: datetime) -> str:
    """Format a datetime as a Redmine '>=' updated_on query filter in UTC."""
    aware = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return f">={aware.strftime('%Y-%m-%dT%H:%M:%SZ')}"


def _parse_retry_after(
    header_value: str | None,
    fallback: float,
    *,
    max_delay: float = MAX_RETRY_AFTER_SECONDS,
) -> float:
    if header_value is None or not header_value.strip():
        return fallback
    try:
        delay = float(header_value.strip())
    except ValueError:
        return fallback
    if not math.isfinite(delay):
        return fallback
    return min(max(0.0, delay), max_delay)


class RedmineClient:
    """Synchronous Redmine REST API client with pagination and retry handling."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float = 30.0,
        request_interval: float = 0.0,
        max_retries: int = 3,
        retry_backoff: float = 1.0,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        cleaned_base = base_url.strip().rstrip("/")
        if not (cleaned_base.startswith("http://") or cleaned_base.startswith("https://")):
            raise ValueError("base_url must start with http:// or https://")
        if not api_key.strip():
            raise ValueError("api_key must not be empty")
        if timeout <= 0:
            raise ValueError(f"timeout must be positive, got {timeout}")
        if request_interval < 0:
            raise ValueError(f"request_interval must be non-negative, got {request_interval}")
        if max_retries < 0:
            raise ValueError(f"max_retries must be non-negative, got {max_retries}")
        if retry_backoff < 0:
            raise ValueError(f"retry_backoff must be non-negative, got {retry_backoff}")

        self.base_url = cleaned_base
        self._request_interval = request_interval
        self._max_retries = max_retries
        self._retry_backoff = retry_backoff
        self._sleep_fn = sleep_fn
        self._client = httpx.Client(
            base_url=cleaned_base,
            headers={
                "X-Redmine-API-Key": api_key.strip(),
                "Accept": "application/json",
            },
            timeout=timeout,
            transport=transport,
        )

    def __enter__(self) -> RedmineClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying httpx client."""
        self._client.close()

    def _get_json(self, path: str, params: dict[str, str | int]) -> dict[str, Any]:
        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.get(path, params=params)
            except httpx.TransportError as exc:
                if attempt < self._max_retries:
                    self._sleep_fn(self._retry_backoff * (2**attempt))
                    continue
                raise RedmineAPIError(f"Redmine request failed: {exc}") from exc

            status = response.status_code
            if status == 429 or 500 <= status < 600:
                if attempt < self._max_retries:
                    delay = _parse_retry_after(
                        response.headers.get("Retry-After"),
                        self._retry_backoff * (2**attempt),
                    )
                    self._sleep_fn(delay)
                    continue
                raise RedmineAPIError(f"Redmine API returned HTTP {status} for {path}")

            if status < 200 or status >= 300:
                raise RedmineAPIError(f"Redmine API returned HTTP {status} for {path}")

            try:
                payload = response.json()
            except ValueError as exc:
                raise RedmineAPIError(f"Invalid JSON response from Redmine for {path}") from exc

            if not isinstance(payload, dict):
                raise RedmineAPIError(f"Unexpected JSON root type from Redmine for {path}")
            return payload

        raise RedmineAPIError(f"Redmine request exhausted retries for {path}")

    def iter_issues(
        self,
        *,
        updated_since: datetime | None = None,
        page_size: int = 100,
        project_id: str | int | None = None,
        page_overlap: int = DEFAULT_PAGE_OVERLAP,
    ) -> Iterator[RedmineIssue]:
        """Iterate over Redmine issues sorted by id:asc with overlap to avoid skipping."""
        if page_size <= 0 or page_size > 100:
            raise ValueError(f"page_size must be between 1 and 100, got {page_size}")
        if page_overlap < 0:
            raise ValueError(f"page_overlap must be non-negative, got {page_overlap}")

        cleaned_project = str(project_id).strip() if project_id is not None else ""
        effective_overlap = min(page_overlap, page_size - 1)
        seen_ids: set[int] = set()

        offset = 0
        page_index = 0
        missing_is_private = 0
        try:
            while True:
                if page_index > 0 and self._request_interval > 0:
                    self._sleep_fn(self._request_interval)

                params: dict[str, str | int] = {
                    "status_id": "*",
                    "limit": page_size,
                    "sort": "id:asc",
                    "offset": offset,
                }
                if updated_since is not None:
                    params["updated_on"] = format_redmine_since(updated_since)
                if cleaned_project:
                    params["project_id"] = cleaned_project

                payload = self._get_json("/issues.json", params)
                raw_issues = payload.get("issues")
                if raw_issues is None:
                    raise RedmineAPIError("Missing 'issues' field in Redmine response")
                if not isinstance(raw_issues, list):
                    raise RedmineAPIError("Invalid 'issues' field type in Redmine response")
                if not raw_issues:
                    break

                for raw_item in raw_issues:
                    if not isinstance(raw_item, dict) or "id" not in raw_item:
                        raise RedmineAPIError("Malformed issue entry in Redmine response")
                    issue_id = int(raw_item["id"])
                    if issue_id in seen_ids:
                        continue
                    seen_ids.add(issue_id)
                    raw_desc = raw_item.get("description")
                    raw_updated_on = raw_item.get("updated_on")
                    project_obj = raw_item.get("project")
                    parsed_project_id = (
                        int(project_obj["id"])
                        if isinstance(project_obj, dict) and "id" in project_obj
                        else None
                    )
                    if "is_private" not in raw_item:
                        missing_is_private += 1
                    yield RedmineIssue(
                        id=issue_id,
                        subject=str(raw_item.get("subject", "")),
                        description=str(raw_desc) if raw_desc is not None else None,
                        updated_on=(
                            str(raw_updated_on).strip() if raw_updated_on is not None else ""
                        ),
                        url=f"{self.base_url}/issues/{issue_id}",
                        project_id=parsed_project_id,
                        category=_parse_category(raw_item.get("category")),
                        custom_fields=_parse_custom_fields(raw_item.get("custom_fields")),
                        is_private=bool(raw_item.get("is_private", False)),
                    )

                raw_count = len(raw_issues)
                end_offset = offset + raw_count
                total_count = payload.get("total_count")
                if isinstance(total_count, int) and end_offset >= total_count:
                    break
                if raw_count < page_size:
                    break
                offset += max(1, raw_count - effective_overlap)
                page_index += 1
        finally:
            if missing_is_private > 0:
                logger.warning(
                    "Redmine /issues.json response omitted 'is_private' on %d issue(s); "
                    "treated as public. Verify API key permissions.",
                    missing_is_private,
                )

    def fetch_all_issue_ids(
        self,
        *,
        updated_since: datetime | None = None,
        page_size: int = 100,
        project_id: str | int | None = None,
        exclude_private: bool = True,
    ) -> set[int]:
        """Collect issue IDs visible to the configured API key."""
        return {
            issue.id
            for issue in self.iter_issues(
                updated_since=updated_since,
                page_size=page_size,
                project_id=project_id,
            )
            if not (exclude_private and issue.is_private)
        }
