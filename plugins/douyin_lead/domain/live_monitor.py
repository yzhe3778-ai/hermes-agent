"""Read-only Douyin live-room monitoring and durable event ingestion."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from time import sleep
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from plugins.douyin_lead.adapters.desktop_browser import (
    DesktopBrowserLiveAdapter,
    DesktopBrowserLiveWatchError,
    DesktopBrowserNavigationError,
    DesktopBrowserReadError,
    DesktopLiveBatch,
)
from plugins.douyin_lead.domain.benchmarks import (
    BenchmarkValidationError,
    canonical_public_douyin_profile_url,
)
from plugins.douyin_lead.domain.models import LiveEventRecord, LiveSessionRecord
from plugins.douyin_lead.domain.live_lead_qualification import (
    LiveLeadQualificationService,
)
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import LiveEventRepository


_ROOM_PATH = re.compile(r"^/[0-9]{1,32}/?$")
_EVENT_TYPES = {"comment", "enter", "follow", "gift", "system", "unknown"}
_LIVE_START_RETRY_DELAYS_SECONDS = (0.35, 0.65, 1.1, 1.8, 2.6, 3.5, 4.5)


class LiveMonitorError(RuntimeError):
    def __init__(
        self, code: str, message: str, *, status: int, retryable: bool = False
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.retryable = retryable


@dataclass(frozen=True)
class LivePollResult:
    accepted: int
    duplicates: int
    renderer_dropped: int
    session: LiveSessionRecord


def canonical_live_room_url(value: str) -> str:
    raw = str(value or "").strip()
    try:
        parsed = urlsplit(raw)
        parsed_port = parsed.port
    except ValueError as exc:
        raise LiveMonitorError(
            "INVALID_REQUEST", "直播间地址无效。", status=422
        ) from exc
    if (
        parsed.scheme != "https"
        or (parsed.hostname or "").lower() != "live.douyin.com"
        or parsed_port not in {None, 443}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not _ROOM_PATH.fullmatch(parsed.path)
    ):
        raise LiveMonitorError(
            "INVALID_REQUEST",
            "只接受 https://live.douyin.com/<直播间ID> 格式的地址。",
            status=422,
        )
    room_id = parsed.path.strip("/")
    return urlunsplit(("https", "live.douyin.com", f"/{room_id}", "", ""))


def _normalize_keywords(values: tuple[str, ...]) -> tuple[str, ...]:
    cleaned = [" ".join(str(value).split())[:80] for value in values]
    cleaned = [value for value in cleaned if value]
    if len(cleaned) > 20:
        raise LiveMonitorError(
            "INVALID_REQUEST", "直播监听关键词最多 20 个。", status=422
        )
    unique: dict[str, str] = {}
    for value in cleaned:
        unique.setdefault(value.casefold(), value)
    return tuple(unique.values())


def _observed_at(value: object) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        try:
            return datetime.fromtimestamp(value / 1_000, timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            pass
    return datetime.now(timezone.utc).isoformat()


def _clean(value: object, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _public_profile_url(value: object) -> str | None:
    raw = _clean(value, 2_000)
    if not raw:
        return None
    try:
        target = canonical_public_douyin_profile_url(raw)
    except BenchmarkValidationError:
        return None
    return (
        target.profile_url
        if target.profile_url.startswith("https://www.douyin.com/user/")
        else None
    )


class LiveMonitorService:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database
        self.events = LiveEventRepository(database)
        self.qualifier = LiveLeadQualificationService(database)

    def list_sessions(
        self, *, workspace_id: str, limit: int = 20
    ) -> list[LiveSessionRecord]:
        self.database.initialize()
        return self.events.list_sessions(workspace_id, limit=limit)

    def start(
        self,
        *,
        workspace_id: str,
        room_url: str,
        keywords: tuple[str, ...],
        browser_partition: str,
        adapter: DesktopBrowserLiveAdapter,
        max_events: int = 50,
    ) -> LiveSessionRecord:
        canonical_url = canonical_live_room_url(room_url)
        normalized_keywords = _normalize_keywords(keywords)
        self.database.initialize()
        session = self.events.create_session(
            workspace_id=workspace_id,
            room_url=canonical_url,
            browser_partition=browser_partition,
            keywords=normalized_keywords,
        )
        try:
            adapter.navigate(canonical_url)
            batch = self._start_when_page_ready(adapter, max_events=max_events)
            self._require_same_room(session, batch)
            self.events.set_status(
                workspace_id=workspace_id,
                live_session_id=session.id,
                status="watching",
            )
            result = self._persist_batch(session.id, workspace_id, batch)
            return result.session
        except DesktopBrowserLiveWatchError as exc:
            if exc.status == "no-container":
                self.events.set_status(
                    workspace_id=workspace_id,
                    live_session_id=session.id,
                    status="failed",
                    stop_reason="page_not_ready",
                )
                raise LiveMonitorError(
                    "LIVE_ROOM_NOT_READY",
                    "已打开直播间，但还没有找到可监听的评论区。请确认直播正在进行、页面已完整加载且公屏评论可见，然后重新检测。",
                    status=409,
                    retryable=True,
                ) from exc
            self.events.set_status(
                workspace_id=workspace_id,
                live_session_id=session.id,
                status="failed",
                stop_reason="browser_unavailable",
            )
            raise LiveMonitorError(
                "OPERATOR_BROWSER_UNAVAILABLE",
                "内置浏览器仍连接，但直播监听器没有响应。请返回操作浏览器确认页面状态后重试。",
                status=409,
                retryable=True,
            ) from exc
        except LiveMonitorError:
            self.events.set_status(
                workspace_id=workspace_id,
                live_session_id=session.id,
                status="failed",
                stop_reason="page_changed",
            )
            raise
        except DesktopBrowserNavigationError as exc:
            self.events.set_status(
                workspace_id=workspace_id,
                live_session_id=session.id,
                status="failed",
                stop_reason="page_not_ready",
            )
            raise LiveMonitorError(
                "LIVE_ROOM_NOT_READY",
                "直播间尚未加载到指定房间。请保持操作浏览器打开，等待页面进入该直播间并显示公屏评论后重新检测。",
                status=409,
                retryable=True,
            ) from exc
        except DesktopBrowserReadError as exc:
            self.events.set_status(
                workspace_id=workspace_id,
                live_session_id=session.id,
                status="failed",
                stop_reason="browser_unavailable",
            )
            raise LiveMonitorError(
                "OPERATOR_BROWSER_UNAVAILABLE",
                "无法连接当前 Hermes 内置浏览器，请保持对应 Agent 会话处于活动状态。",
                status=409,
                retryable=True,
            ) from exc

    @staticmethod
    def _start_when_page_ready(
        adapter: DesktopBrowserLiveAdapter, *, max_events: int
    ) -> DesktopLiveBatch:
        for delay_seconds in (*_LIVE_START_RETRY_DELAYS_SECONDS, None):
            try:
                return adapter.start(max_events=max_events)
            except DesktopBrowserLiveWatchError as exc:
                if exc.status != "no-container" or delay_seconds is None:
                    raise
                sleep(delay_seconds)
        raise AssertionError("unreachable live watcher retry state")

    def poll(
        self,
        *,
        workspace_id: str,
        live_session_id: str,
        adapter: DesktopBrowserLiveAdapter,
        max_events: int = 50,
    ) -> LivePollResult:
        self.database.initialize()
        try:
            session = self.events.get_session(workspace_id, live_session_id)
        except KeyError as exc:
            raise LiveMonitorError(
                "NOT_FOUND", "直播监听会话不存在。", status=404
            ) from exc
        if session.status != "watching":
            return LivePollResult(
                accepted=0,
                duplicates=0,
                renderer_dropped=0,
                session=session,
            )
        try:
            batch = adapter.poll(max_events=max_events)
        except DesktopBrowserReadError as exc:
            # Keep the durable session resumable. A new active Desktop callback
            # can reconnect and continue polling the same event keys.
            raise LiveMonitorError(
                "OPERATOR_BROWSER_UNAVAILABLE",
                "内置浏览器暂时未响应；监听会话已保留，可在重新附加后继续。",
                status=503,
                retryable=True,
            ) from exc
        if self._page_changed(session, batch):
            stopped = self.events.set_status(
                workspace_id=workspace_id,
                live_session_id=live_session_id,
                status="stopped",
                stop_reason="page_changed",
            )
            return LivePollResult(
                accepted=0,
                duplicates=0,
                renderer_dropped=batch.dropped,
                session=stopped,
            )
        return self._persist_batch(live_session_id, workspace_id, batch)

    def stop(
        self,
        *,
        workspace_id: str,
        live_session_id: str,
        adapter: DesktopBrowserLiveAdapter | None,
    ) -> LiveSessionRecord:
        self.database.initialize()
        try:
            session = self.events.get_session(workspace_id, live_session_id)
        except KeyError as exc:
            raise LiveMonitorError(
                "NOT_FOUND", "直播监听会话不存在。", status=404
            ) from exc
        if session.status in {"stopped", "failed"}:
            return session
        if adapter is not None:
            try:
                adapter.stop(max_events=50)
            except DesktopBrowserReadError:
                # Local stop remains authoritative even if the renderer has
                # already gone away or navigated elsewhere.
                pass
        return self.events.set_status(
            workspace_id=workspace_id,
            live_session_id=live_session_id,
            status="stopped",
            stop_reason="operator_stop",
        )

    def get_session(
        self, *, workspace_id: str, live_session_id: str
    ) -> LiveSessionRecord:
        self.database.initialize()
        try:
            return self.events.get_session(workspace_id, live_session_id)
        except KeyError as exc:
            raise LiveMonitorError(
                "NOT_FOUND", "直播监听会话不存在。", status=404
            ) from exc

    def list_events(
        self,
        *,
        workspace_id: str,
        live_session_id: str,
        cursor: str | None,
        limit: int,
        event_type: str | None = None,
    ) -> tuple[list[LiveEventRecord], str | None]:
        self.get_session(workspace_id=workspace_id, live_session_id=live_session_id)
        try:
            return self.events.list_events(
                workspace_id=workspace_id,
                live_session_id=live_session_id,
                cursor=cursor,
                limit=limit,
                event_type=event_type,
            )
        except ValueError as exc:
            raise LiveMonitorError("INVALID_REQUEST", str(exc), status=422) from exc

    def _require_same_room(
        self, session: LiveSessionRecord, batch: DesktopLiveBatch
    ) -> None:
        if self._page_changed(session, batch):
            raise LiveMonitorError(
                "TARGET_CHANGED",
                "内置浏览器没有停留在指定抖音直播间，监听未启动。",
                status=409,
            )

    @staticmethod
    def _page_changed(session: LiveSessionRecord, batch: DesktopLiveBatch) -> bool:
        if batch.status in {"stopped", "url-changed", "page-changed"}:
            return True
        try:
            return canonical_live_room_url(batch.url) != session.room_url
        except LiveMonitorError:
            return True

    def _persist_batch(
        self,
        live_session_id: str,
        workspace_id: str,
        batch: DesktopLiveBatch,
    ) -> LivePollResult:
        session = self.events.get_session(workspace_id, live_session_id)
        accepted = 0
        duplicates = 0
        latest: str | None = None
        matched_in_batch: list[str] = []
        for raw in batch.events:
            event_type = _clean(raw.get("kind"), 100).lower()
            if event_type not in _EVENT_TYPES:
                event_type = "unknown"
            author_id = _clean(raw.get("authorId"), 500) or None
            author_label = _clean(raw.get("userName"), 200) or None
            author_profile_url = _public_profile_url(raw.get("authorProfileUrl"))
            source_id = _clean(raw.get("sourceId"), 500) or None
            text = _clean(raw.get("text"), 2_000) or None
            observed_at = _observed_at(raw.get("observedAt"))
            event_key = _clean(raw.get("eventId"), 500)
            if not event_key:
                fallback = "\x1f".join([
                    session.room_url,
                    event_type,
                    author_id or author_label or "anonymous",
                    text or "",
                    observed_at[:16],
                ])
                event_key = (
                    "fallback:" + hashlib.sha256(fallback.encode("utf-8")).hexdigest()
                )
            normalized_text = (text or "").casefold()
            matched = [
                keyword
                for keyword in session.keywords
                if keyword.casefold() in normalized_text
            ]
            matched_in_batch.extend(matched)
            replyable = bool(raw.get("replyable")) and event_type == "comment"
            event, created = self.events.append(
                workspace_id=workspace_id,
                live_session_id=live_session_id,
                event_type=event_type,
                event_key=event_key,
                payload={
                    "adapter_version": batch.adapter_version,
                    "author_id": author_id,
                    "author_label": author_label,
                    "author_profile_url": author_profile_url,
                    "matched_keywords": matched,
                    "replyable": replyable,
                    "sequence": raw.get("sequence")
                    if isinstance(raw.get("sequence"), int)
                    and not isinstance(raw.get("sequence"), bool)
                    else 0,
                    "source_id": source_id,
                    "text": text,
                },
                observed_at=observed_at,
            )
            self.qualifier.qualify(
                workspace_id=workspace_id,
                room_url=session.room_url,
                event=event,
            )
            if created:
                accepted += 1
                latest = max(latest or observed_at, observed_at)
            else:
                duplicates += 1
        updated = self.events.record_batch(
            workspace_id=workspace_id,
            live_session_id=live_session_id,
            accepted=accepted,
            duplicates=duplicates,
            last_event_at=latest,
            matched_keywords=tuple(dict.fromkeys(matched_in_batch)),
        )
        return LivePollResult(
            accepted=accepted,
            duplicates=duplicates,
            renderer_dropped=batch.dropped,
            session=updated,
        )


def live_session_to_dict(session: LiveSessionRecord) -> dict[str, Any]:
    return {
        "createdAt": session.created_at,
        "duplicateEventsDropped": session.duplicate_events_dropped,
        "endedAt": session.ended_at,
        "eventsAccepted": session.events_accepted,
        "id": session.id,
        "keywords": session.keywords,
        "lastEventAt": session.last_event_at,
        "matchedKeywords": session.matched_keywords,
        "roomUrl": session.room_url,
        "startedAt": session.started_at,
        "status": session.status,
        "stopReason": session.stop_reason,
        "workspaceId": session.workspace_id,
    }


def live_event_to_dict(event: LiveEventRecord) -> dict[str, Any]:
    payload = event.payload
    return {
        "authorId": payload.get("author_id"),
        "authorLabel": payload.get("author_label"),
        "authorProfileUrl": payload.get("author_profile_url"),
        "eventKey": event.event_key,
        "eventType": event.event_type,
        "id": event.id,
        "liveSessionId": event.live_session_id,
        "matchedKeywords": payload.get("matched_keywords") or [],
        "observedAt": event.observed_at,
        "replyable": payload.get("replyable") is True,
        "text": payload.get("text"),
    }
