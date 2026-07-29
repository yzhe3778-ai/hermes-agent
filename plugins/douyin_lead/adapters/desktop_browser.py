"""Read-only adapter for the active Hermes Desktop browser webview.

This adapter deliberately accepts a callback supplied by an authenticated,
active Desktop session.  It has no Browserbase, Playwright, CDP, or other
fallback because those browsers would not share the operator's Douyin login
state.  The public surface contains only navigation and live-watch reads.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from time import sleep
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit


DesktopBrowserCallback = Callable[[str, dict[str, Any]], object]
DesktopBrowserActionCallback = Callable[[dict[str, Any]], object]

logger = logging.getLogger(__name__)


class DesktopBrowserUnavailable(RuntimeError):
    """Raised when no active Hermes Desktop browser callback is attached."""


class DesktopBrowserReadError(RuntimeError):
    """Raised when the Desktop browser returns a failed or malformed read."""


class DesktopBrowserNavigationError(DesktopBrowserReadError):
    """Raised when the webview does not settle on the requested live room."""


class DesktopBrowserLiveWatchError(DesktopBrowserReadError):
    """Raised when a well-formed Desktop live watcher reports a failure."""

    def __init__(self, message: str, *, status: str, url: str) -> None:
        super().__init__(message)
        self.status = status
        self.url = url


@dataclass(frozen=True)
class DesktopLiveBatch:
    adapter_version: str | None
    dropped: int
    events: tuple[dict[str, Any], ...]
    room_id: str | None
    status: str
    url: str


def _bounded_text(value: object, *, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _same_browser_location(expected: str, actual: str) -> bool:
    try:
        expected_url = urlsplit(expected)
        actual_url = urlsplit(actual)
        return (
            expected_url.scheme.lower() == actual_url.scheme.lower()
            and (expected_url.hostname or "").lower()
            == (actual_url.hostname or "").lower()
            and expected_url.port == actual_url.port
            and expected_url.path.rstrip("/") == actual_url.path.rstrip("/")
        )
    except ValueError:
        return expected.rstrip("/") == actual.rstrip("/")


class DesktopBrowserLiveAdapter:
    """Narrow callback wrapper that cannot dispatch browser write actions."""

    def __init__(self, callback: DesktopBrowserCallback | None) -> None:
        if not callable(callback):
            raise DesktopBrowserUnavailable(
                "An active Hermes Desktop session with its embedded browser is required"
            )
        self._callback = callback

    def _read(self, name: str, args: dict[str, Any]) -> Mapping[str, Any]:
        try:
            raw = self._callback(name, args)
        except Exception as exc:
            logger.warning("Desktop browser %s callback failed: %s", name, exc)
            raise DesktopBrowserReadError(
                f"Hermes Desktop browser read failed: {exc}"
            ) from exc
        if not isinstance(raw, Mapping):
            raise DesktopBrowserReadError(
                "Hermes Desktop browser returned a malformed response"
            )
        if raw.get("success") is not True or raw.get("desktop_browser") is not True:
            message = _bounded_text(raw.get("error"), limit=500)
            logger.warning(
                "Desktop browser %s returned an unsuccessful read: %s",
                name,
                message or "unknown error",
            )
            raise DesktopBrowserReadError(
                message or "Hermes Desktop browser read was not successful"
            )
        return raw

    def navigate(self, room_url: str) -> str:
        navigation_error: DesktopBrowserReadError | None = None
        try:
            result = self._read("browser_navigate", {"url": room_url})
            current_url = _bounded_text(result.get("url"), limit=8_000)
            if _same_browser_location(room_url, current_url):
                return current_url
        except DesktopBrowserReadError as exc:
            navigation_error = exc

        # Electron can acknowledge navigation before the embedded webview has
        # settled. Do not start a live watcher until a fresh snapshot proves it
        # reached the requested room; a changed URL such as the Douyin landing
        # page is not sufficient.
        for delay_seconds in (0.0, 0.35, 0.65, 1.1, 1.8):
            if delay_seconds:
                sleep(delay_seconds)
            try:
                snapshot = self._read("browser_snapshot", {})
            except DesktopBrowserReadError:
                continue
            current_url = _bounded_text(snapshot.get("url"), limit=8_000)
            if _same_browser_location(room_url, current_url):
                return current_url

        if navigation_error is not None:
            raise navigation_error
        raise DesktopBrowserNavigationError(
            "Hermes Desktop browser did not reach the requested Douyin live room"
        )

    def _watch(self, command: str, *, max_events: int) -> DesktopLiveBatch:
        if command not in {"start", "poll", "stop"}:
            raise ValueError("unsupported live watch command")
        if isinstance(max_events, bool) or not 1 <= max_events <= 100:
            raise ValueError("max_events must be between 1 and 100")
        result = self._read(
            "browser_snapshot",
            {"live": command, "max_events": max_events},
        )
        watch = result.get("live_watch")
        events = result.get("live_events")
        if not isinstance(watch, Mapping):
            raise DesktopBrowserReadError(
                "Hermes Desktop live watcher returned a malformed response"
            )
        if watch.get("ok") is not True:
            message = _bounded_text(watch.get("error"), limit=500)
            status = _bounded_text(watch.get("status"), limit=100) or "error"
            logger.warning(
                "Desktop browser live watcher reported status %s: %s",
                status,
                message or "unknown error",
            )
            raise DesktopBrowserLiveWatchError(
                message or "Hermes Desktop live watcher did not start",
                status=status,
                url=_bounded_text(watch.get("url") or result.get("url"), limit=8_000),
            )
        if not isinstance(events, list):
            raise DesktopBrowserReadError(
                "Hermes Desktop live watcher returned malformed events"
            )
        bounded_events = tuple(
            dict(event) for event in events[:max_events] if isinstance(event, Mapping)
        )
        dropped = watch.get("dropped")
        return DesktopLiveBatch(
            adapter_version=(
                _bounded_text(watch.get("adapterVersion"), limit=100) or None
            ),
            dropped=(
                dropped
                if isinstance(dropped, int)
                and not isinstance(dropped, bool)
                and dropped >= 0
                else 0
            ),
            events=bounded_events,
            room_id=_bounded_text(watch.get("roomId"), limit=500) or None,
            status=_bounded_text(watch.get("status"), limit=100) or "unknown",
            url=_bounded_text(watch.get("url") or result.get("url"), limit=8_000),
        )

    def start(self, *, max_events: int = 50) -> DesktopLiveBatch:
        return self._watch("start", max_events=max_events)

    def poll(self, *, max_events: int = 50) -> DesktopLiveBatch:
        return self._watch("poll", max_events=max_events)

    def stop(self, *, max_events: int = 50) -> DesktopLiveBatch:
        return self._watch("stop", max_events=max_events)


@dataclass(frozen=True)
class _DesktopReplyResult:
    dispatched: bool
    error_code: str | None
    final_url: str
    input_verified: bool
    risk_code: str | None
    snapshot_version: str
    target_fingerprint: str
    target_verified: bool
    verification: Mapping[str, Any] | None


class DesktopBrowserReplyAdapter:
    """Approval-orchestrated atomic reply actions in the operator webview."""

    def __init__(self, callback: DesktopBrowserActionCallback | None) -> None:
        if not callable(callback):
            raise DesktopBrowserUnavailable(
                "An active Hermes Desktop action callback is required"
            )
        self._callback = callback

    @staticmethod
    def _payload(
        action,
        *,
        mode: str,
        reply_text: str | None = None,
        snapshot_version: str | None = None,
    ) -> dict[str, Any]:
        if mode not in {"inspect", "dispatch", "verify"}:
            raise ValueError("unsupported reply operation mode")
        if not action.target_comment_id:
            raise DesktopBrowserReadError("Reply action has no bound comment identity")
        reply = {
            "actionId": action.action_id,
            "expectedUrl": action.target_url,
            "mode": mode,
            "replySha256": action.reply_sha256,
            "targetCommentId": action.target_comment_id,
            "targetFingerprint": action.target_fingerprint,
            "targetTextSha256": action.target_text_sha256,
            **(
                {"targetAuthorId": action.target_author_id}
                if action.target_author_id
                else {}
            ),
            **({"replyText": reply_text} if reply_text is not None else {}),
            **(
                {"snapshotVersion": snapshot_version}
                if snapshot_version is not None
                else {}
            ),
        }
        return {
            "actionId": action.action_id,
            "kind": "douyinReply",
            "reply": reply,
        }

    def _run(
        self,
        action,
        *,
        mode: str,
        reply_text: str | None = None,
        snapshot_version: str | None = None,
    ) -> _DesktopReplyResult:
        payload = self._payload(
            action,
            mode=mode,
            reply_text=reply_text,
            snapshot_version=snapshot_version,
        )
        try:
            raw = self._callback(payload)
        except Exception as exc:
            raise DesktopBrowserReadError(
                "Hermes Desktop reply operation failed"
            ) from exc
        if not isinstance(raw, Mapping) or raw.get("ok") is not True:
            message = _bounded_text(
                raw.get("error") if isinstance(raw, Mapping) else "", limit=500
            )
            raise DesktopBrowserReadError(
                message or "Hermes Desktop reply operation was not acknowledged"
            )
        result = raw.get("action")
        if (
            not isinstance(result, Mapping)
            or result.get("ok") is not True
            or result.get("action") != "douyinReply"
            or result.get("actionId") != action.action_id
        ):
            raise DesktopBrowserReadError(
                "Hermes Desktop returned a malformed reply action result"
            )
        version = _bounded_text(result.get("snapshotVersion"), limit=500)
        final_url = _bounded_text(
            result.get("finalUrl") or result.get("url"), limit=8_000
        )
        if not version or not final_url:
            raise DesktopBrowserReadError(
                "Hermes Desktop reply result is missing its page identity"
            )
        verification = result.get("verification")
        return _DesktopReplyResult(
            dispatched=result.get("dispatched") is True,
            error_code=_bounded_text(result.get("errorCode"), limit=200) or None,
            final_url=final_url,
            input_verified=result.get("inputVerified") is True,
            risk_code=_bounded_text(result.get("riskCode"), limit=200) or None,
            snapshot_version=version,
            target_fingerprint=_bounded_text(
                result.get("targetFingerprint"), limit=500
            ),
            target_verified=result.get("targetVerified") is True,
            verification=verification if isinstance(verification, Mapping) else None,
        )

    def inspect(self, action):
        from plugins.douyin_lead.domain.reply_actions import BrowserTargetSnapshot

        result = self._run(action, mode="inspect")
        return BrowserTargetSnapshot(
            risk_code=result.risk_code,
            snapshot_version=result.snapshot_version,
            target_fingerprint=(
                result.target_fingerprint if result.target_verified else ""
            ),
            url=result.final_url,
        )

    @staticmethod
    def _verification(result: _DesktopReplyResult):
        from plugins.douyin_lead.domain.reply_actions import (
            BrowserVerificationResult,
        )

        raw = result.verification
        if raw is None:
            return None
        outcome = _bounded_text(raw.get("outcome"), limit=100)
        if outcome not in {"unknown", "verification_failed", "verified"}:
            outcome = "unknown"
        fingerprint = _bounded_text(
            raw.get("targetFingerprint") or result.target_fingerprint, limit=500
        )
        return BrowserVerificationResult(
            final_url=result.final_url,
            outcome=outcome,
            target_fingerprint=fingerprint,
        )

    def dispatch(self, action, *, reply_text: str, snapshot_version: str):
        from plugins.douyin_lead.domain.reply_actions import BrowserDispatchResult

        result = self._run(
            action,
            mode="dispatch",
            reply_text=reply_text,
            snapshot_version=snapshot_version,
        )
        return BrowserDispatchResult(
            dispatched=result.dispatched,
            error_code=result.error_code or result.risk_code,
            final_url=result.final_url,
            input_verified=result.input_verified,
            snapshot_version=result.snapshot_version,
            target_fingerprint=result.target_fingerprint,
            verification=self._verification(result),
        )

    def verify(self, action, *, reply_text: str):
        from plugins.douyin_lead.domain.reply_actions import (
            BrowserVerificationResult,
        )

        result = self._run(action, mode="verify", reply_text=reply_text)
        verification = self._verification(result)
        return verification or BrowserVerificationResult(
            final_url=result.final_url,
            outcome="unknown",
            target_fingerprint=result.target_fingerprint,
        )
