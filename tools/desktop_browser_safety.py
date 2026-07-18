"""Safety policy for approved writes through the Hermes Desktop browser.

The guard is intentionally independent from the gateway.  Call ``check`` after
user approval and immediately before a Desktop browser action, then call either
``record_success`` or ``record_failure`` with the same action and session key.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from hermes_constants import get_hermes_home
from tools.desktop_browser_tool import desktop_browser_approval_reason


class DesktopBrowserSafetyError(RuntimeError):
    """A Desktop browser write was blocked by the local safety policy."""


class DesktopBrowserRateLimitError(DesktopBrowserSafetyError):
    """A Desktop browser write exceeded a local conservative rate limit."""


class DesktopBrowserCircuitOpenError(DesktopBrowserSafetyError):
    """A Desktop browser write was blocked by the consecutive-failure circuit."""


class DesktopBrowserAlreadyDispatchedError(DesktopBrowserSafetyError):
    """A write action ID was already dispatched and must not be replayed."""


class DesktopBrowserWriteGuard:
    """Apply write-only safety controls for one Hermes process."""

    def __init__(
        self,
        *,
        audit_path: str | Path | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.audit_path = Path(audit_path) if audit_path is not None else (
            get_hermes_home() / "audit" / "desktop-browser-writes.jsonl"
        )
        self._clock = clock
        self._attempts: dict[tuple[str, str], list[float]] = {}
        self._consecutive_failures: dict[tuple[str, str], int] = {}
        self._circuit_until: dict[tuple[str, str], float] = {}
        self._dispatched_actions: set[tuple[str, str]] = set()

    def check(
        self,
        action: dict,
        session_key: str,
        now: float | None = None,
    ) -> None:
        """Fail closed when an approved write is unsafe; ignore read actions."""
        if desktop_browser_approval_reason(action) is None:
            return
        timestamp = self._clock() if now is None else float(now)
        if self.is_dispatched(action, session_key):
            self._append_audit(
                action,
                session_key,
                "blocked",
                error="already_dispatched",
                now=timestamp,
            )
            raise DesktopBrowserAlreadyDispatchedError(
                "Desktop browser write action was already dispatched; take a new browser_snapshot to verify it instead of retrying"
            )
        key = self._scope(action, session_key)
        if timestamp < self._circuit_until.get(key, 0):
            self._append_audit(
                action,
                session_key,
                "blocked",
                error="circuit_open",
                now=timestamp,
            )
            raise DesktopBrowserCircuitOpenError(
                "Desktop browser writes are paused for 10 minutes after 3 consecutive failures"
            )
        attempts = self._attempts.setdefault(key, [])
        if attempts and timestamp - attempts[-1] < 15:
            self._append_audit(
                action,
                session_key,
                "blocked",
                error="minimum_interval",
                now=timestamp,
            )
            raise DesktopBrowserRateLimitError(
                "Desktop browser writes require a minimum interval of 15 seconds"
            )
        if sum(timestamp - attempt < 3600 for attempt in attempts) >= 20:
            self._append_audit(
                action,
                session_key,
                "blocked",
                error="hourly_limit",
                now=timestamp,
            )
            raise DesktopBrowserRateLimitError(
                "Desktop browser writes are limited to 20 writes per hour"
            )
        if sum(timestamp - attempt < 86400 for attempt in attempts) >= 100:
            self._append_audit(
                action,
                session_key,
                "blocked",
                error="daily_limit",
                now=timestamp,
            )
            raise DesktopBrowserRateLimitError(
                "Desktop browser writes are limited to 100 writes per day"
            )
        self._append_audit(action, session_key, "allowed", now=timestamp)
        attempts.append(timestamp)
        attempts[:] = [attempt for attempt in attempts if timestamp - attempt < 86400]

    def is_dispatched(self, action: dict, session_key: str) -> bool:
        """Return whether this exact write action ID was already sent."""
        action_id = str(action.get("actionId") or "").strip()
        return bool(action_id) and (str(session_key), action_id) in self._dispatched_actions

    def mark_dispatched(
        self,
        action: dict,
        session_key: str,
        now: float | None = None,
    ) -> None:
        """Persist process-local at-most-once evidence before verification."""
        if desktop_browser_approval_reason(action) is None:
            return
        action_id = str(action.get("actionId") or "").strip()
        if not action_id:
            raise DesktopBrowserSafetyError(
                "Desktop browser write is missing its idempotency action ID"
            )
        self._dispatched_actions.add((str(session_key), action_id))
        self._append_audit(action, session_key, "dispatched", now=now)

    def record_success(
        self,
        action: dict,
        session_key: str,
        now: float | None = None,
    ) -> None:
        """Audit a successful write and reset its failure streak."""
        if desktop_browser_approval_reason(action) is None:
            return
        self._append_audit(action, session_key, "success", now=now)
        key = self._scope(action, session_key)
        self._consecutive_failures[key] = 0
        self._circuit_until.pop(key, None)

    def record_failure(
        self,
        action: dict,
        session_key: str,
        error: object,
        now: float | None = None,
    ) -> None:
        """Audit a failed write and open the circuit after three in a row."""
        if desktop_browser_approval_reason(action) is None:
            return
        timestamp = self._clock() if now is None else float(now)
        error_summary = type(error).__name__ if isinstance(error, BaseException) else "operation_failed"
        self._append_audit(
            action,
            session_key,
            "failure",
            error=error_summary,
            now=timestamp,
        )
        key = self._scope(action, session_key)
        failures = self._consecutive_failures.get(key, 0) + 1
        self._consecutive_failures[key] = failures
        if failures >= 3:
            self._circuit_until[key] = timestamp + 600

    def _scope(self, action: dict, session_key: str) -> tuple[str, str]:
        host = (urlsplit(str(action.get("expectedUrl") or "")).hostname or "").lower()
        return str(session_key), host

    def _append_audit(
        self,
        action: dict,
        session_key: str,
        outcome: str,
        *,
        error: str | None = None,
        now: float | None = None,
    ) -> None:
        timestamp = self._clock() if now is None else float(now)
        target = action.get("target") if isinstance(action.get("target"), dict) else {}
        label = target.get("text") or target.get("ariaLabel")
        if not label and action.get("kind") == "press":
            label = action.get("key")
        event = {
            "timestamp": datetime.fromtimestamp(timestamp, timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
            "session": str(session_key)[:200],
            "host": (urlsplit(str(action.get("expectedUrl") or "")).hostname or "")[:253],
            "kind": str(action.get("kind") or "unknown")[:50],
            "action_id": str(action.get("actionId") or "")[:200],
            "target_label": str(label or "")[:200],
            "outcome": outcome,
            "error": error,
        }
        try:
            self.audit_path.parent.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open("a", encoding="utf-8") as audit_file:
                audit_file.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
                audit_file.flush()
        except OSError as exc:
            raise DesktopBrowserSafetyError(
                "Desktop browser write blocked because the local safety audit could not be written"
            ) from exc

    def reset_for_tests(self) -> None:
        """Reset in-memory policy state without deleting the audit file."""
        self._attempts.clear()
        self._consecutive_failures.clear()
        self._circuit_until.clear()
        self._dispatched_actions.clear()
