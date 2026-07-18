import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tools.desktop_browser_safety import (
    DesktopBrowserAlreadyDispatchedError,
    DesktopBrowserCircuitOpenError,
    DesktopBrowserRateLimitError,
    DesktopBrowserSafetyError,
    DesktopBrowserWriteGuard,
)


BASE_TIME = datetime(2026, 7, 12, 3, 0, tzinfo=timezone.utc).timestamp()


def _write_action(host: str = "live.douyin.com", label: str = "发布评论") -> dict:
    return {
        "actionId": "browser-action-123",
        "expectedUrl": f"https://{host}/123456",
        "kind": "click",
        "target": {"tag": "button", "text": label, "ariaLabel": label},
    }


def _guard(tmp_path: Path) -> DesktopBrowserWriteGuard:
    return DesktopBrowserWriteGuard(
        audit_path=tmp_path / "audit" / "desktop-browser-writes.jsonl",
        clock=lambda: BASE_TIME,
    )


def _events(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_non_write_action_is_not_limited_or_audited(tmp_path: Path):
    guard = _guard(tmp_path)
    action = {
        "expectedUrl": "https://live.douyin.com/123456",
        "kind": "scroll",
        "direction": "down",
    }

    for _ in range(200):
        guard.check(action, "session-a")

    assert _events(guard.audit_path) == []


def test_allowed_write_and_success_have_only_minimal_audit_fields(tmp_path: Path):
    guard = _guard(tmp_path)
    action = _write_action()
    action["text"] = "never-log-this-input"
    action["cookie"] = "never-log-this-cookie"

    guard.check(action, "session-a")
    guard.record_success(action, "session-a")

    events = _events(guard.audit_path)
    assert events == [
        {
            "timestamp": "2026-07-12T03:00:00Z",
            "session": "session-a",
            "host": "live.douyin.com",
            "kind": "click",
            "action_id": "browser-action-123",
            "target_label": "发布评论",
            "outcome": "allowed",
            "error": None,
        },
        {
            "timestamp": "2026-07-12T03:00:00Z",
            "session": "session-a",
            "host": "live.douyin.com",
            "kind": "click",
            "action_id": "browser-action-123",
            "target_label": "发布评论",
            "outcome": "success",
            "error": None,
        },
    ]
    assert "never-log-this" not in guard.audit_path.read_text(encoding="utf-8")


def test_minimum_interval_is_15_seconds_with_exact_boundary_allowed(tmp_path: Path):
    guard = _guard(tmp_path)
    action = _write_action()

    guard.check(action, "session-a", now=BASE_TIME)
    with pytest.raises(DesktopBrowserRateLimitError, match="15 seconds"):
        guard.check(action, "session-a", now=BASE_TIME + 14.999)
    guard.check(action, "session-a", now=BASE_TIME + 15)

    events = _events(guard.audit_path)
    assert [event["outcome"] for event in events] == ["allowed", "blocked", "allowed"]
    assert events[1]["error"] == "minimum_interval"


def test_hourly_limit_allows_20_and_blocks_21st_in_rolling_hour(tmp_path: Path):
    guard = _guard(tmp_path)
    action = _write_action()

    for index in range(20):
        guard.check(action, "session-a", now=BASE_TIME + index * 15)

    with pytest.raises(DesktopBrowserRateLimitError, match="20 writes per hour"):
        guard.check(action, "session-a", now=BASE_TIME + 20 * 15)

    assert _events(guard.audit_path)[-1]["error"] == "hourly_limit"
    guard.check(action, "session-a", now=BASE_TIME + 3600)


def test_daily_limit_allows_100_and_blocks_101st_in_rolling_day(tmp_path: Path):
    guard = _guard(tmp_path)
    action = _write_action()

    for index in range(100):
        guard.check(action, "session-a", now=BASE_TIME + index * 860)

    with pytest.raises(DesktopBrowserRateLimitError, match="100 writes per day"):
        guard.check(action, "session-a", now=BASE_TIME + 100 * 860)

    assert _events(guard.audit_path)[-1]["error"] == "daily_limit"
    guard.check(action, "session-a", now=BASE_TIME + 86400)


def test_three_consecutive_failures_open_circuit_for_ten_minutes(tmp_path: Path):
    guard = _guard(tmp_path)
    action = _write_action()

    for index in range(3):
        timestamp = BASE_TIME + index * 15
        guard.check(action, "session-a", now=timestamp)
        guard.record_failure(
            action,
            "session-a",
            RuntimeError("sk-live-secret-must-not-be-audited"),
            now=timestamp,
        )

    with pytest.raises(DesktopBrowserCircuitOpenError, match="10 minutes"):
        guard.check(action, "session-a", now=BASE_TIME + 629)
    guard.check(action, "session-a", now=BASE_TIME + 630)

    events = _events(guard.audit_path)
    failures = [event for event in events if event["outcome"] == "failure"]
    assert [event["error"] for event in failures] == ["RuntimeError"] * 3
    assert "sk-live-secret" not in guard.audit_path.read_text(encoding="utf-8")
    assert events[-2]["error"] == "circuit_open"


def test_reset_for_tests_clears_rate_and_circuit_state(tmp_path: Path):
    guard = _guard(tmp_path)
    action = _write_action()
    guard.check(action, "session-a", now=BASE_TIME)

    guard.reset_for_tests()

    guard.check(action, "session-a", now=BASE_TIME)


def test_dispatched_action_id_cannot_reserve_or_execute_a_second_write(tmp_path: Path):
    guard = _guard(tmp_path)
    action = _write_action()

    guard.check(action, "session-a", now=BASE_TIME)
    guard.mark_dispatched(action, "session-a", now=BASE_TIME)

    assert guard.is_dispatched(action, "session-a") is True
    with pytest.raises(DesktopBrowserAlreadyDispatchedError, match="already dispatched"):
        guard.check(action, "session-a", now=BASE_TIME + 15)

    guard.reset_for_tests()
    assert guard.is_dispatched(action, "session-a") is False
    guard.check(action, "session-a", now=BASE_TIME + 15)

    events = _events(guard.audit_path)
    assert [event["outcome"] for event in events] == [
        "allowed",
        "dispatched",
        "blocked",
        "allowed",
    ]
    assert events[2]["error"] == "already_dispatched"


def test_audit_write_failure_blocks_write_without_reserving_rate_slot(tmp_path: Path):
    guard = DesktopBrowserWriteGuard(audit_path=tmp_path, clock=lambda: BASE_TIME)
    action = _write_action()

    with pytest.raises(DesktopBrowserSafetyError, match="audit could not be written"):
        guard.check(action, "session-a")

    guard.audit_path = tmp_path / "working.jsonl"
    guard.check(action, "session-a")
    assert _events(guard.audit_path)[0]["outcome"] == "allowed"


def test_default_audit_path_uses_active_profile_hermes_home(tmp_path: Path, monkeypatch):
    profile_home = tmp_path / "profiles" / "browser-controller"
    monkeypatch.setenv("HERMES_HOME", str(profile_home))

    guard = DesktopBrowserWriteGuard(clock=lambda: BASE_TIME)

    assert guard.audit_path == profile_home / "audit" / "desktop-browser-writes.jsonl"
    guard.check(_write_action(), "session-a")
    assert guard.audit_path.is_file()
