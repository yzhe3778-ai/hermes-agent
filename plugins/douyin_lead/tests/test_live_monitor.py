from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from plugins.douyin_lead.adapters.desktop_browser import (
    DesktopBrowserLiveAdapter,
    DesktopBrowserUnavailable,
)
from plugins.douyin_lead.domain.live_monitor import (
    LiveMonitorError,
    LiveMonitorService,
)
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.dashboard import plugin_api


ROOM_URL = "https://live.douyin.com/123456"


def _watch_result(
    *,
    events: list[dict[str, Any]] | None = None,
    url: str = ROOM_URL,
    status: str = "watching",
    dropped: int = 0,
) -> dict[str, Any]:
    return {
        "success": True,
        "desktop_browser": True,
        "url": url,
        "live_watch": {
            "adapterVersion": "douyin-live-v1",
            "dropped": dropped,
            "ok": True,
            "roomId": "123456",
            "status": status,
            "url": url,
        },
        "live_events": events or [],
    }


class FakeDesktopCallback:
    def __init__(self, batches: list[dict[str, Any]] | None = None) -> None:
        self.batches = deque(batches or [])
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, dict(args)))
        if name == "browser_navigate":
            return {
                "success": True,
                "desktop_browser": True,
                "url": args["url"],
            }
        if name == "browser_snapshot" and args.get("live") in {
            "start",
            "poll",
            "stop",
        }:
            if self.batches:
                return self.batches.popleft()
            return _watch_result(
                status="stopped" if args.get("live") == "stop" else "watching"
            )
        raise AssertionError(f"unexpected desktop operation: {name} {args}")


def _comment_event() -> dict[str, Any]:
    return {
        "authorId": "viewer-1",
        "eventId": "room:123456:comment:event-1",
        "kind": "comment",
        "observedAt": 1_721_280_000_000,
        "replyable": True,
        "sequence": 1,
        "sourceId": "event-1",
        "text": "木门怎么报价？",
        "userName": "准备装修的小林",
    }


def _gift_event() -> dict[str, Any]:
    return {
        "authorId": "viewer-2",
        "eventId": "room:123456:gift:event-2",
        "kind": "gift",
        "observedAt": 1_721_280_001_000,
        # Domain policy must override a malformed renderer flag.
        "replyable": True,
        "sequence": 2,
        "sourceId": "event-2",
        "text": "送出礼物",
        "userName": "观众乙",
    }


def test_adapter_requires_an_attached_desktop_callback() -> None:
    with pytest.raises(DesktopBrowserUnavailable, match="active Hermes Desktop"):
        DesktopBrowserLiveAdapter(None)


def test_adapter_exposes_only_navigation_snapshot_and_live_watch() -> None:
    callback = FakeDesktopCallback([_watch_result(), _watch_result()])
    adapter = DesktopBrowserLiveAdapter(callback)

    adapter.navigate(ROOM_URL)
    adapter.start(max_events=25)
    adapter.poll(max_events=25)

    assert callback.calls == [
        ("browser_navigate", {"url": ROOM_URL}),
        ("browser_snapshot", {"live": "start", "max_events": 25}),
        ("browser_snapshot", {"live": "poll", "max_events": 25}),
    ]
    assert not hasattr(adapter, "act")
    assert not hasattr(adapter, "click")
    assert not hasattr(adapter, "type")


def test_live_events_are_persisted_deduped_across_reconnect_and_stop_on_page_change(
    tmp_path: Path,
) -> None:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    start_callback = FakeDesktopCallback([_watch_result()])
    service = LiveMonitorService(database)
    session = service.start(
        workspace_id="local-default",
        room_url=ROOM_URL,
        keywords=("报价", "预算"),
        browser_partition="douyin-operator",
        adapter=DesktopBrowserLiveAdapter(start_callback),
    )

    batch = _watch_result(events=[_comment_event(), _gift_event()])
    first = service.poll(
        workspace_id="local-default",
        live_session_id=session.id,
        adapter=DesktopBrowserLiveAdapter(FakeDesktopCallback([batch])),
    )
    replay = service.poll(
        workspace_id="local-default",
        live_session_id=session.id,
        adapter=DesktopBrowserLiveAdapter(FakeDesktopCallback([batch])),
    )

    # Simulate a backend/UI reconnect: a new service and a new callback reuse
    # the same persisted session and replay the same renderer batch.
    reconnected = LiveMonitorService(database).poll(
        workspace_id="local-default",
        live_session_id=session.id,
        adapter=DesktopBrowserLiveAdapter(FakeDesktopCallback([batch])),
    )
    events, next_cursor = service.list_events(
        workspace_id="local-default",
        live_session_id=session.id,
        cursor=None,
        limit=20,
    )

    assert first.accepted == 2
    assert first.duplicates == 0
    assert replay.accepted == 0
    assert replay.duplicates == 2
    assert reconnected.accepted == 0
    assert reconnected.duplicates == 2
    assert len(events) == 2
    assert next_cursor is not None
    comment = next(event for event in events if event.event_type == "comment")
    gift = next(event for event in events if event.event_type == "gift")
    assert comment.payload["matched_keywords"] == ["报价"]
    assert comment.payload["replyable"] is True
    assert gift.payload["replyable"] is False

    moved = LiveMonitorService(database).poll(
        workspace_id="local-default",
        live_session_id=session.id,
        adapter=DesktopBrowserLiveAdapter(
            FakeDesktopCallback([
                _watch_result(
                    url="https://live.douyin.com/999999",
                    status="url-changed",
                )
            ])
        ),
    )

    assert moved.session.status == "stopped"
    assert moved.session.stop_reason == "page_changed"
    assert moved.session.duplicate_events_dropped == 4
    assert moved.session.events_accepted == 2


@pytest.mark.parametrize(
    "url",
    [
        "http://live.douyin.com/123456",
        "https://www.douyin.com/123456",
        "https://live.douyin.com/",
        "https://user:pass@live.douyin.com/123456",
        "https://live.douyin.com/123456?token=secret",
        "https://live.douyin.com:not-a-port/123456",
    ],
)
def test_live_monitor_rejects_noncanonical_room_urls(tmp_path: Path, url: str) -> None:
    service = LiveMonitorService(DouyinLeadDatabase(tmp_path / "douyin_lead.db"))

    with pytest.raises(LiveMonitorError) as exc_info:
        service.start(
            workspace_id="local-default",
            room_url=url,
            keywords=(),
            browser_partition="douyin-operator",
            adapter=DesktopBrowserLiveAdapter(FakeDesktopCallback()),
        )

    assert exc_info.value.code == "INVALID_REQUEST"


def test_live_api_requires_attached_desktop_session_and_streams_persisted_events(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    app = FastAPI()
    app.include_router(plugin_api.router, prefix="/api/plugins/douyin-lead")
    client = TestClient(app)
    body = {
        "keywords": ["报价", "预算"],
        "operatorSessionId": "desktop-session-1",
        "roomUrl": ROOM_URL,
    }

    monkeypatch.setattr(
        plugin_api,
        "_resolve_desktop_browser_callback",
        lambda _session_id, **_kwargs: None,
    )
    unavailable = client.post("/api/plugins/douyin-lead/live-sessions", json=body)

    assert unavailable.status_code == 409
    assert unavailable.json()["code"] == "OPERATOR_BROWSER_UNAVAILABLE"

    callback = FakeDesktopCallback([
        _watch_result(),
        _watch_result(events=[_comment_event()]),
        _watch_result(status="stopped"),
    ])
    monkeypatch.setattr(
        plugin_api,
        "_resolve_desktop_browser_callback",
        lambda session_id, **_kwargs: callback if session_id == "desktop-session-1" else None,
    )

    created = client.post("/api/plugins/douyin-lead/live-sessions", json=body)
    assert created.status_code == 201
    session = created.json()
    assert session["status"] == "watching"
    assert session["keywords"] == ["报价", "预算"]

    page = client.get(
        f"/api/plugins/douyin-lead/live-sessions/{session['id']}/events",
        params={"limit": 100, "operatorSessionId": "desktop-session-1"},
    )
    assert page.status_code == 200
    payload = page.json()
    assert payload["items"][0]["text"] == "木门怎么报价？"
    assert payload["items"][0]["matchedKeywords"] == ["报价"]
    assert payload["session"]["eventsAccepted"] == 1
    assert "desktop-session-1" not in page.text

    stopped = client.post(
        f"/api/plugins/douyin-lead/live-sessions/{session['id']}/stop",
        params={"operatorSessionId": "desktop-session-1"},
    )
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "stopped"
    assert stopped.json()["stopReason"] == "operator_stop"
