"""Unit tests for redmine_rag.redmine."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx
import pytest

from redmine_rag.redmine import (
    MAX_RETRY_AFTER_SECONDS,
    RedmineAPIError,
    RedmineClient,
    format_redmine_since,
    parse_iso_datetime,
)


def test_iso_datetime_helpers() -> None:
    dt = parse_iso_datetime("2026-12-15T12:30:00Z")
    assert dt == datetime(2026, 12, 15, 12, 30, 0, tzinfo=UTC)
    assert format_redmine_since(dt) == ">=2026-12-15T12:30:00Z"

    with pytest.raises(ValueError, match="empty"):
        parse_iso_datetime("   ")


def test_iter_issues_paginates_with_expected_params_and_interval() -> None:
    requests_seen: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        offset = int(request.url.params["offset"])
        if offset == 0:
            return httpx.Response(
                200,
                json={
                    "issues": [
                        {
                            "id": 10,
                            "subject": "件名10",
                            "description": "本文10",
                            "updated_on": "2026-12-01T00:00:00Z",
                            "project": {"id": 7},
                            "category": {"id": 3, "name": "ユーザーA"},
                            "custom_fields": [
                                {"id": 1, "name": "現象", "value": "エラー表示"},
                                {"id": 2, "name": "タグ", "value": ["A", "B"]},
                                {"id": 3, "name": "原因", "value": None},
                            ],
                        },
                        {
                            "id": 20,
                            "subject": "件名20",
                            "description": None,
                            "updated_on": "2026-12-02T00:00:00Z",
                        },
                    ],
                    "total_count": 3,
                    "offset": 0,
                    "limit": 2,
                },
            )
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 30,
                        "subject": "件名30",
                        "description": "本文30",
                        "updated_on": "2026-12-03T00:00:00Z",
                    }
                ],
                "total_count": 3,
                "offset": 2,
                "limit": 2,
            },
        )

    since = datetime(2026, 12, 1, 0, 0, 0, tzinfo=UTC)
    transport = httpx.MockTransport(handler)
    with RedmineClient(
        "https://redmine.example.com/",
        "secret-key",
        request_interval=0.25,
        transport=transport,
        sleep_fn=sleeps.append,
    ) as client:
        issues = list(
            client.iter_issues(updated_since=since, page_size=2, project_id="support-project")
        )

    assert [issue.id for issue in issues] == [10, 20, 30]
    assert issues[0].url == "https://redmine.example.com/issues/10"
    assert issues[0].project_id == 7
    assert issues[0].category == "ユーザーA"
    assert issues[0].custom_fields == (("現象", "エラー表示"), ("タグ", "A, B"))
    assert issues[1].description is None
    assert issues[1].category is None
    assert sleeps == [0.25]

    assert len(requests_seen) == 2
    for req in requests_seen:
        assert req.headers["X-Redmine-API-Key"] == "secret-key"
        assert req.url.params["status_id"] == "*"
        assert req.url.params["limit"] == "2"
        assert req.url.params["sort"] == "id:asc"
        assert req.url.params["updated_on"] == ">=2026-12-01T00:00:00Z"
        assert req.url.params["project_id"] == "support-project"


def test_client_retries_on_429_and_503() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "1.5"})
        if attempts == 2:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 101,
                        "subject": "復旧後チケット",
                        "description": "OK",
                        "updated_on": "2026-12-10T00:00:00Z",
                    }
                ],
                "total_count": 1,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "secret-key",
        max_retries=3,
        retry_backoff=0.5,
        transport=httpx.MockTransport(handler),
        sleep_fn=sleeps.append,
    ) as client:
        ids = client.fetch_all_issue_ids()

    assert ids == {101}
    assert attempts == 3
    assert sleeps == [1.5, 1.0]


def test_client_http_error_does_not_leak_api_key() -> None:
    secret_key = "super-secret-redmine-token"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "Unauthorized"})

    with (
        RedmineClient(
            "https://redmine.example.com",
            secret_key,
            max_retries=0,
            transport=httpx.MockTransport(handler),
        ) as client,
        pytest.raises(RedmineAPIError, match="HTTP 401") as exc_info,
    ):
        list(client.iter_issues())

    assert secret_key not in str(exc_info.value)


def test_iter_issues_and_fetch_ids_handle_is_private() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 1,
                        "subject": "公開1",
                        "description": "OK",
                        "updated_on": "2026-12-01T00:00:00Z",
                        "is_private": False,
                    },
                    {
                        "id": 2,
                        "subject": "非公開",
                        "description": "秘密",
                        "updated_on": "2026-12-02T00:00:00Z",
                        "is_private": True,
                    },
                    {
                        "id": 3,
                        "subject": "公開2（属性省略）",
                        "description": "OK",
                        "updated_on": "2026-12-03T00:00:00Z",
                    },
                ],
                "total_count": 3,
            },
        )

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(handler),
    ) as client:
        issues = list(client.iter_issues())
        assert [(i.id, i.is_private) for i in issues] == [
            (1, False),
            (2, True),
            (3, False),
        ]
        assert client.fetch_all_issue_ids() == {1, 3}
        assert client.fetch_all_issue_ids(exclude_private=False) == {1, 2, 3}


def test_iter_issues_logs_warning_once_when_is_private_is_omitted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def missing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 1,
                        "subject": "欠落1",
                        "description": "OK",
                        "updated_on": "2026-12-01T00:00:00Z",
                    },
                    {
                        "id": 2,
                        "subject": "欠落2",
                        "description": "OK",
                        "updated_on": "2026-12-02T00:00:00Z",
                    },
                ],
                "total_count": 2,
            },
        )

    with (
        caplog.at_level(logging.WARNING, logger="redmine_rag.redmine"),
        RedmineClient(
            "https://redmine.example.com",
            "key",
            transport=httpx.MockTransport(missing_handler),
        ) as client,
    ):
        issues = list(client.iter_issues())

    assert len(issues) == 2
    warnings = [rec for rec in caplog.records if rec.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "omitted 'is_private' on 2 issue(s)" in warnings[0].message

    caplog.clear()

    def present_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "issues": [
                    {
                        "id": 3,
                        "subject": "明示",
                        "description": "OK",
                        "updated_on": "2026-12-03T00:00:00Z",
                        "is_private": False,
                    }
                ],
                "total_count": 1,
            },
        )

    with (
        caplog.at_level(logging.WARNING, logger="redmine_rag.redmine"),
        RedmineClient(
            "https://redmine.example.com",
            "key",
            transport=httpx.MockTransport(present_handler),
        ) as client,
    ):
        issues = list(client.iter_issues())

    assert len(issues) == 1
    assert not [rec for rec in caplog.records if rec.levelno == logging.WARNING]


def test_retry_after_is_clamped_and_handles_non_finite() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "9999"})
        if attempts == 2:
            return httpx.Response(429, headers={"Retry-After": "inf"})
        return httpx.Response(200, json={"issues": [], "total_count": 0})

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        max_retries=3,
        retry_backoff=1.0,
        transport=httpx.MockTransport(handler),
        sleep_fn=sleeps.append,
    ) as client:
        assert list(client.iter_issues()) == []

    assert sleeps == [MAX_RETRY_AFTER_SECONDS, 2.0]


def test_iter_issues_overlap_prevents_skip_on_concurrent_deletion_and_handles_none_updated_on() -> (
    None
):
    dataset = [
        {"id": 1, "subject": "T1", "updated_on": "2026-12-01T00:00:00Z", "is_private": False},
        {"id": 2, "subject": "T2", "updated_on": "2026-12-02T00:00:00Z", "is_private": False},
        {"id": 3, "subject": "T3", "updated_on": "2026-12-03T00:00:00Z", "is_private": False},
        {"id": 4, "subject": "T4", "updated_on": None, "is_private": False},
        {"id": 5, "subject": "T5", "updated_on": "2026-12-05T00:00:00Z", "is_private": False},
    ]
    requests_seen: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params["offset"])
        limit = int(request.url.params["limit"])
        requests_seen.append(offset)
        page_items = dataset[offset : offset + limit]
        total = len(dataset)
        if len(requests_seen) == 1:
            # Simulate issue #1 being deleted/made private before page 2 request
            dataset.pop(0)
        return httpx.Response(200, json={"issues": page_items, "total_count": total})

    with RedmineClient(
        "https://redmine.example.com",
        "key",
        transport=httpx.MockTransport(handler),
    ) as client:
        issues = list(client.iter_issues(page_size=3, page_overlap=1))

    assert requests_seen == [0, 2]
    assert [issue.id for issue in issues] == [1, 2, 3, 4, 5]
    assert issues[3].updated_on == ""
