"""Unit tests for redmine_rag.slack_adapter, manifest, and WinSW Slack template."""

from __future__ import annotations

import contextlib
import json
import logging
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from redmine_rag.slack_adapter import (
    SlackAdapterConfig,
    SlackAdapterService,
    SlackSearchError,
    _UserRateLimiter,
    create_bolt_app,
    load_slack_config,
    search_tickets,
)
from redmine_rag.slack_blocks import (
    ACTION_CATEGORY_CLEAR,
    ACTION_CATEGORY_SELECT,
    ACTION_HELPFUL_PREFIX,
    ACTION_MISSING,
    BLOCK_CATEGORY_SELECT_PREFIX,
    MODAL_MISSING_CALLBACK_ID,
)
from redmine_rag.slack_store import compute_stats, get_search, open_slack_connection


def _make_config(
    tmp_path: Path,
    *,
    allowed_channels: frozenset[str] = frozenset({"C_ALLOWED"}),
    rate_limit_requests: int = 20,
) -> SlackAdapterConfig:
    return SlackAdapterConfig(
        bot_token="xoxb-test-token",
        app_token="xapp-test-token",
        allowed_channel_ids=allowed_channels,
        search_url="http://127.0.0.1:8000/search",
        db_path=tmp_path / "slack.db",
        rate_limit_requests=rate_limit_requests,
        rate_limit_window_seconds=60,
    )


def test_load_slack_config_validation_and_defaults(tmp_path: Path) -> None:
    cfg = load_slack_config(
        {
            "SLACK_BOT_TOKEN": "xoxb-123",
            "SLACK_APP_TOKEN": "xapp-456",
            "SLACK_ALLOWED_CHANNEL_IDS": " C111 , C222 ",
            "PORT": "8080",
            "SLACK_DB_PATH": str(tmp_path / "custom.db"),
        }
    )
    assert cfg.bot_token == "xoxb-123"
    assert cfg.app_token == "xapp-456"
    assert cfg.allowed_channel_ids == frozenset({"C111", "C222"})
    assert cfg.search_url == "http://127.0.0.1:8080/search"
    assert cfg.db_path == tmp_path / "custom.db"

    with pytest.raises(ValueError, match="SLACK_BOT_TOKEN"):
        load_slack_config({"SLACK_BOT_TOKEN": "invalid", "SLACK_APP_TOKEN": "xapp-1"})

    with pytest.raises(ValueError, match="SLACK_APP_TOKEN"):
        load_slack_config({"SLACK_BOT_TOKEN": "xoxb-1", "SLACK_APP_TOKEN": "invalid"})

    with pytest.raises(ValueError, match="loopback"):
        load_slack_config(
            {
                "SLACK_BOT_TOKEN": "xoxb-1",
                "SLACK_APP_TOKEN": "xapp-1",
                "SLACK_SEARCH_URL": "https://example.com/search",
            }
        )

    for local_url in ("http://localhost:8000/search", "http://[::1]:8000/search"):
        local_cfg = load_slack_config(
            {
                "SLACK_BOT_TOKEN": "xoxb-1",
                "SLACK_APP_TOKEN": "xapp-1",
                "SLACK_SEARCH_URL": local_url,
            }
        )
        assert local_cfg.search_url == local_url


def test_search_tickets_ignores_proxy_env_and_strips_custom_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/search"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "issue_id": 10,
                        "title": "VPN接続障害",
                        "url": "https://redmine.example.com/issues/10",
                        "score": 0.91,
                        "updated_on": "2026-12-17T00:00:00Z",
                        "category": "株式会社アルファ",
                        "custom_fields": [{"name": "現象", "value": "非公開にしたい本文"}],
                        "snippet": "本文スニペット",
                    }
                ]
            },
        )

    hits = search_tickets(
        "http://127.0.0.1:8000/search",
        "VPN",
        transport=httpx.MockTransport(handler),
    )
    assert len(hits) == 1
    assert hits[0].issue_id == 10
    assert hits[0].category == "株式会社アルファ"


def test_channel_allowlist_denies_when_empty_or_unlisted(tmp_path: Path) -> None:
    for channels in (frozenset(), frozenset({"C_OTHER"})):
        db_file = tmp_path / f"{len(channels)}.db"
        cfg = SlackAdapterConfig(
            bot_token="xoxb-test",
            app_token="xapp-test",
            allowed_channel_ids=channels,
            db_path=db_file,
        )
        service = SlackAdapterService(cfg)
        acked: list[bool] = []
        responses: list[dict[str, Any]] = []

        def _ack(target: list[bool] = acked) -> None:
            target.append(True)

        def _respond(target: list[dict[str, Any]] = responses, **kw: Any) -> None:
            target.append(kw)

        service.handle_command(
            _ack,
            _respond,
            {"user_id": "U001", "channel_id": "C_ALLOWED", "text": "VPN"},
        )
        assert acked == [True]
        assert len(responses) == 1
        assert responses[0]["response_type"] == "ephemeral"
        assert "利用できません" in responses[0]["text"]

        with contextlib.closing(open_slack_connection(db_file)) as conn:
            stats = compute_stats(conn)
            assert stats.total_searches == 1
            assert stats.allowed_searches == 0
            assert stats.denied_searches == 1


def test_command_category_filter_and_feedback_end_to_end(tmp_path: Path) -> None:
    calls: list[dict[str, Any]] = []
    category_fetches: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/categories":
            category_fetches.append(str(request.url))
            return httpx.Response(
                200,
                json={"categories": ["株式会社ベータ", "株式会社アルファ", "共通システム"]},
            )
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        if body.get("category") == "株式会社アルファ":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "issue_id": 101,
                            "title": "アルファ社向けVPN手順",
                            "url": "https://redmine.example.com/issues/101",
                            "score": 0.92,
                            "updated_on": "2026-12-17T00:00:00Z",
                            "category": "株式会社アルファ",
                            "custom_fields": [{"name": "現象", "value": "非送信項目"}],
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "issue_id": 101,
                        "title": "山田様 アルファ社向けVPN手順",
                        "url": "https://redmine.example.com/issues/101",
                        "score": 0.92,
                        "updated_on": "2026-12-17T00:00:00Z",
                        "category": "株式会社アルファ",
                    },
                    {
                        "issue_id": 102,
                        "title": "ベータ社向けVPN手順",
                        "url": "https://redmine.example.com/issues/102",
                        "score": 0.85,
                        "updated_on": "2026-12-16T00:00:00Z",
                        "category": "株式会社ベータ",
                    },
                ]
            },
        )

    cfg = _make_config(tmp_path)
    service = SlackAdapterService(cfg, transport=httpx.MockTransport(handler))

    # Empty and overlong queries do not hit the search API
    empty_resp: list[dict[str, Any]] = []
    service.handle_command(
        lambda: None,
        lambda **kw: empty_resp.append(kw),
        {"user_id": "U001", "channel_id": "C_ALLOWED", "text": "   "},
    )
    assert "使い方" in empty_resp[0]["text"]
    assert calls == []

    overlong_resp: list[dict[str, Any]] = []
    service.handle_command(
        lambda: None,
        lambda **kw: overlong_resp.append(kw),
        {"user_id": "U001", "channel_id": "C_ALLOWED", "text": "あ" * 4001},
    )
    assert "4000 文字以内" in overlong_resp[0]["text"]
    assert calls == []

    # Valid /redmine command
    cmd_resp: list[dict[str, Any]] = []
    service.handle_command(
        lambda: None,
        lambda **kw: cmd_resp.append(kw),
        {"user_id": "U001", "channel_id": "C_ALLOWED", "text": "VPN接続できない"},
    )
    assert len(calls) == 1
    assert cmd_resp[0]["response_type"] == "ephemeral"
    blocks = cmd_resp[0]["blocks"]
    serialized = json.dumps(blocks, ensure_ascii=False)
    assert "山田" not in serialized
    assert "非送信項目" not in serialized

    # Extract category select block_id, helpful button, and missing button
    cat_block_id = ""
    helpful_action: dict[str, Any] | None = None
    missing_action: dict[str, Any] | None = None
    for block in blocks:
        bid = str(block.get("block_id", ""))
        if bid.startswith(BLOCK_CATEGORY_SELECT_PREFIX):
            cat_block_id = bid
        for elem in block.get("elements", []):
            aid = elem.get("action_id", "")
            if aid.startswith(ACTION_HELPFUL_PREFIX) and helpful_action is None:
                helpful_action = elem
            elif aid == ACTION_MISSING:
                missing_action = elem

    assert cat_block_id.startswith(BLOCK_CATEGORY_SELECT_PREFIX)
    assert helpful_action is not None
    assert missing_action is not None
    first_search_id = cat_block_id.removeprefix(BLOCK_CATEGORY_SELECT_PREFIX)

    # Options request in disallowed channel returns empty options without fetching /categories
    denied_opts: list[dict[str, Any]] = []
    service.handle_category_options(
        lambda **kw: denied_opts.append(kw),
        {"value": "アルファ"},
        {"user": {"id": "U001"}, "channel": {"id": "C_OTHER"}},
    )
    assert denied_opts == [{"options": []}]
    assert category_fetches == []

    # Options requests in allowed channel fetch once (cached within TTL) and filter
    opts_resp1: list[dict[str, Any]] = []
    opts_resp2: list[dict[str, Any]] = []
    service.handle_category_options(
        lambda **kw: opts_resp1.append(kw),
        {"value": "アルファ"},
        {"user": {"id": "U001"}, "channel": {"id": "C_ALLOWED"}},
    )
    service.handle_category_options(
        lambda **kw: opts_resp2.append(kw),
        {"value": ""},
        {"user": {"id": "U001"}, "channel": {"id": "C_ALLOWED"}},
    )
    assert len(category_fetches) == 1
    assert [opt["value"] for opt in opts_resp1[0]["options"]] == ["株式会社アルファ"]
    assert len(opts_resp2[0]["options"]) == 3

    # Select category in external_select -> replace_original=True and creates new search_id
    filter_resp: list[dict[str, Any]] = []
    service.handle_category_action(
        lambda: None,
        lambda **kw: filter_resp.append(kw),
        {"user": {"id": "U001"}, "channel": {"id": "C_ALLOWED"}},
        {
            "action_id": ACTION_CATEGORY_SELECT,
            "block_id": cat_block_id,
            "selected_option": {"value": "株式会社アルファ"},
        },
    )
    assert filter_resp[0]["replace_original"] is True
    assert calls[1] == {"query": "VPN接続できない", "top_k": 5, "category": "株式会社アルファ"}

    # Find clear button and verify its search_id is different, then clear filter
    clear_action = next(
        elem
        for block in filter_resp[0]["blocks"]
        for elem in block.get("elements", [])
        if elem.get("action_id") == ACTION_CATEGORY_CLEAR
    )
    filtered_search_id = json.loads(clear_action["value"])["s"]
    assert filtered_search_id != first_search_id
    with contextlib.closing(open_slack_connection(cfg.db_path)) as conn:
        stored_filtered = get_search(conn, filtered_search_id)
        assert stored_filtered is not None
        assert stored_filtered.category == "株式会社アルファ"

    clear_resp: list[dict[str, Any]] = []
    service.handle_category_action(
        lambda: None,
        lambda **kw: clear_resp.append(kw),
        {"user": {"id": "U001"}, "channel": {"id": "C_ALLOWED"}},
        clear_action,
    )
    assert clear_resp[0]["replace_original"] is True
    assert calls[2] == {"query": "VPN接続できない", "top_k": 5}

    # Click helpful twice -> deduplicated, replace_original=False
    helpful_resp: list[dict[str, Any]] = []
    body = {"user": {"id": "U001"}, "channel": {"id": "C_ALLOWED"}}
    service.handle_helpful_action(
        lambda: None, lambda **kw: helpful_resp.append(kw), body, helpful_action
    )
    service.handle_helpful_action(
        lambda: None, lambda **kw: helpful_resp.append(kw), body, helpful_action
    )
    assert helpful_resp[0]["replace_original"] is False
    assert "記録しました" in helpful_resp[0]["text"]
    assert "既に記録済み" in helpful_resp[1]["text"]

    # Click missing -> immediate views_open, then modal submission
    opened_views: list[dict[str, Any]] = []

    class _FakeClient:
        def views_open(self, **kwargs: Any) -> None:
            opened_views.append(kwargs)

    service.handle_missing_action(
        lambda: None,
        {"trigger_id": "trig-1", "user": {"id": "U001"}, "channel": {"id": "C_ALLOWED"}},
        missing_action,
        _FakeClient(),
    )
    assert len(opened_views) == 1
    assert opened_views[0]["trigger_id"] == "trig-1"
    assert opened_views[0]["view"]["callback_id"] == MODAL_MISSING_CALLBACK_ID

    service.handle_missing_submission(
        lambda: None,
        {"user": {"id": "U001"}},
        {
            "private_metadata": first_search_id,
            "state": {
                "values": {
                    "missing_issue_block": {"missing_issue_input": {"value": "#555"}},
                    "missing_comment_block": {"missing_comment_input": {"value": "語彙違い"}},
                }
            },
        },
    )
    with contextlib.closing(open_slack_connection(cfg.db_path)) as conn:
        stats = compute_stats(conn)
        assert stats.allowed_searches == 3
        assert stats.helpful_count == 1
        assert stats.missing_count == 1


def test_user_rate_limiting_and_bolt_app_wiring(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": []})

    cfg = _make_config(tmp_path, rate_limit_requests=1)
    service = SlackAdapterService(cfg, transport=httpx.MockTransport(handler))

    resp1: list[dict[str, Any]] = []
    resp2: list[dict[str, Any]] = []
    service.handle_command(
        lambda: None,
        lambda **kw: resp1.append(kw),
        {"user_id": "U001", "channel_id": "C_ALLOWED", "text": "検索1"},
    )
    service.handle_command(
        lambda: None,
        lambda **kw: resp2.append(kw),
        {"user_id": "U001", "channel_id": "C_ALLOWED", "text": "検索2"},
    )
    assert "上限に達しました" in resp2[0]["text"]

    # Verify create_bolt_app registers handlers without connecting to Slack
    app = create_bolt_app(
        cfg,
        transport=httpx.MockTransport(handler),
        token_verification_enabled=False,
    )
    assert app is not None


def test_slack_manifest_and_winsw_template_are_valid() -> None:
    root_dir = Path(__file__).resolve().parent.parent
    manifest_path = root_dir / "deploy" / "slack" / "manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    assert manifest["settings"]["socket_mode_enabled"] is True
    assert manifest["settings"]["interactivity"]["is_enabled"] is True
    assert manifest["features"]["slash_commands"][0]["command"] == "/redmine"

    xml_path = root_dir / "deploy" / "winsw" / "redmine-rag-slack.xml"
    tree = ET.parse(xml_path)
    root = tree.getroot()
    assert root.findtext("id") == "redmine-rag-slack"
    assert (root.findtext("executable") or "").endswith("redmine-rag-slack.exe")
    env_map = {elem.attrib["name"]: elem.attrib["value"] for elem in root.findall("env")}
    assert env_map["SLACK_DB_PATH"] == "%BASE%\\data\\redmine_rag_slack.db"
    assert env_map["SLACK_BOT_TOKEN"].startswith("xoxb-your-")
    assert env_map["SLACK_APP_TOKEN"].startswith("xapp-your-")


def test_feedback_actions_enforce_channel_allowlist_and_handle_modal_errors(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "issue_id": 10,
                        "title": "テスト",
                        "url": "https://redmine.example.com/issues/10",
                        "score": 0.9,
                        "updated_on": "2026-12-17T00:00:00Z",
                    }
                ]
            },
        )

    cfg = _make_config(tmp_path)
    service = SlackAdapterService(cfg, transport=httpx.MockTransport(handler))

    cmd_resp: list[dict[str, Any]] = []
    service.handle_command(
        lambda: None,
        lambda **kw: cmd_resp.append(kw),
        {"user_id": "U001", "channel_id": "C_ALLOWED", "text": "テスト"},
    )
    helpful_action = next(
        elem
        for block in cmd_resp[0]["blocks"]
        for elem in block.get("elements", [])
        if str(elem.get("action_id", "")).startswith(ACTION_HELPFUL_PREFIX)
    )
    search_id = json.loads(helpful_action["value"])["s"]

    # Unlisted channel cannot record helpful feedback or open modal
    denied_helpful: list[dict[str, Any]] = []
    service.handle_helpful_action(
        lambda: None,
        lambda **kw: denied_helpful.append(kw),
        {"user": {"id": "U001"}, "channel": {"id": "C_OTHER"}},
        helpful_action,
    )
    assert "実行できません" in denied_helpful[0]["text"]

    opened_views: list[dict[str, Any]] = []

    class _RecordingClient:
        def views_open(self, **kwargs: Any) -> None:
            opened_views.append(kwargs)

    service.handle_missing_action(
        lambda: None,
        {"trigger_id": "trig-2", "user": {"id": "U001"}, "channel": {"id": "C_OTHER"}},
        {"action_id": ACTION_MISSING, "value": json.dumps({"s": search_id})},
        _RecordingClient(),
    )
    assert opened_views == []

    # views_open exception in allowed channel is logged without raising
    class _FailingClient:
        def views_open(self, **kwargs: Any) -> None:
            raise RuntimeError("expired trigger_id")

    with caplog.at_level(logging.ERROR, logger="redmine_rag.slack_adapter"):
        service.handle_missing_action(
            lambda: None,
            {"trigger_id": "trig-3", "user": {"id": "U001"}, "channel": {"id": "C_ALLOWED"}},
            {"action_id": ACTION_MISSING, "value": json.dumps({"s": search_id})},
            _FailingClient(),
        )
    assert any("Failed to open missing-result modal" in rec.message for rec in caplog.records)

    # Modal submission for a search from an unallowed channel is ignored
    restricted_service = SlackAdapterService(
        _make_config(tmp_path, allowed_channels=frozenset({"C_DIFFERENT"})),
        transport=httpx.MockTransport(handler),
    )
    restricted_service.handle_missing_submission(
        lambda: None,
        {"user": {"id": "U001"}},
        {"private_metadata": search_id, "state": {"values": {}}},
    )
    with contextlib.closing(open_slack_connection(cfg.db_path)) as conn:
        stats = compute_stats(conn)
        assert stats.helpful_count == 0
        assert stats.missing_count == 0


def test_search_tickets_wraps_request_error_and_modal_caps_issue_digits(tmp_path: Path) -> None:
    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.RequestError("broken request", request=request)

    with pytest.raises(SlackSearchError, match="Failed to connect"):
        search_tickets(
            "http://127.0.0.1:8000/search",
            "VPN",
            transport=httpx.MockTransport(failing_handler),
        )

    def ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": []})

    cfg = _make_config(tmp_path)
    service = SlackAdapterService(cfg, transport=httpx.MockTransport(ok_handler))
    cmd_resp: list[dict[str, Any]] = []
    service.handle_command(
        lambda: None,
        lambda **kw: cmd_resp.append(kw),
        {"user_id": "U001", "channel_id": "C_ALLOWED", "text": "テスト"},
    )
    missing_btn = next(
        elem
        for block in cmd_resp[0]["blocks"]
        for elem in block.get("elements", [])
        if elem.get("action_id") == ACTION_MISSING
    )
    search_id = json.loads(missing_btn["value"])["s"]

    service.handle_missing_submission(
        lambda: None,
        {"user": {"id": "U001"}},
        {
            "private_metadata": search_id,
            "state": {
                "values": {
                    "missing_issue_block": {"missing_issue_input": {"value": "99999999999"}},
                    "missing_comment_block": {"missing_comment_input": {"value": "桁数超過"}},
                }
            },
        },
    )
    with contextlib.closing(open_slack_connection(cfg.db_path)) as conn:
        row = conn.execute(
            "SELECT issue_id, comment FROM feedback WHERE search_id = ? AND kind = 'missing'",
            (search_id,),
        ).fetchone()
        assert row is not None
        assert int(row["issue_id"]) == 0
        assert str(row["comment"]) == "桁数超過"


def test_slack_adapter_service_reuses_http_client_and_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, json={"results": []})

    cfg = _make_config(tmp_path)
    service = SlackAdapterService(cfg, transport=httpx.MockTransport(ok_handler))
    shared_client = service._client

    original_post = shared_client.post
    post_client_ids: list[int] = []

    def wrapped_post(*args: Any, **kwargs: Any) -> httpx.Response:
        post_client_ids.append(id(shared_client))
        return original_post(*args, **kwargs)

    monkeypatch.setattr(shared_client, "post", wrapped_post)

    service.handle_command(
        lambda: None,
        lambda **kw: None,
        {"user_id": "U001", "channel_id": "C_ALLOWED", "text": "1回目"},
    )
    service.handle_command(
        lambda: None,
        lambda **kw: None,
        {"user_id": "U001", "channel_id": "C_ALLOWED", "text": "2回目"},
    )

    assert len(calls) == 2
    assert post_client_ids == [id(shared_client), id(shared_client)]
    assert not service._client.is_closed
    service.close()
    assert service._client.is_closed


def test_user_rate_limiter_throttles_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 100.0
    monkeypatch.setattr("redmine_rag.slack_adapter.time.monotonic", lambda: now)

    limiter = _UserRateLimiter(max_requests=5, window_seconds=10.0, cleanup_interval_seconds=60.0)
    for i in range(1025):
        assert limiter.allow(f"u{i}") is True
    assert len(limiter._buckets) == 1025

    # Initial _last_cleanup=100.0, so at t=100.0 cleanup does not trigger yet.
    assert limiter.allow("u_trigger") is True
    assert len(limiter._buckets) == 1026

    # All prior buckets are stale at t=120.0 (window=10s), but cleanup is throttled (< 60s).
    now = 120.0
    assert limiter.allow("u_throttled") is True
    assert len(limiter._buckets) == 1027

    # Once cleanup_interval_seconds (60s) has elapsed, stale buckets are purged.
    now = 160.0
    assert limiter.allow("u_after") is True
    assert list(limiter._buckets.keys()) == ["u_after"]
