"""Read-only adapter for the active Hermes Desktop browser webview.

This adapter deliberately accepts a callback supplied by an authenticated,
active Desktop session.  It has no Browserbase, Playwright, CDP, or other
fallback because those browsers would not share the operator's Douyin login
state.  The public surface contains only navigation and live-watch reads.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping


DesktopBrowserCallback = Callable[[str, dict[str, Any]], object]


class DesktopBrowserUnavailable(RuntimeError):
    """Raised when no active Hermes Desktop browser callback is attached."""


class DesktopBrowserReadError(RuntimeError):
    """Raised when the Desktop browser returns a failed or malformed read."""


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
            raise DesktopBrowserReadError(
                f"Hermes Desktop browser read failed: {exc}"
            ) from exc
        if not isinstance(raw, Mapping):
            raise DesktopBrowserReadError(
                "Hermes Desktop browser returned a malformed response"
            )
        if raw.get("success") is not True or raw.get("desktop_browser") is not True:
            message = _bounded_text(raw.get("error"), limit=500)
            raise DesktopBrowserReadError(
                message or "Hermes Desktop browser read was not successful"
            )
        return raw

    def navigate(self, room_url: str) -> str:
        result = self._read("browser_navigate", {"url": room_url})
        return _bounded_text(result.get("url"), limit=8_000)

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
        if not isinstance(watch, Mapping) or watch.get("ok") is not True:
            raise DesktopBrowserReadError(
                "Hermes Desktop live watcher returned a malformed response"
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
