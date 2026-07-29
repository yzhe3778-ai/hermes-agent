"""Public-profile lookup state machine for the isolated native Chrome worker."""

from __future__ import annotations

from plugins.douyin_lead.domain.models import PublicProfileLookupRecord
from plugins.douyin_lead.domain.state_machine import InvalidStateTransition
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import ProfileLookupRepository


PublicProfileLookup = PublicProfileLookupRecord


def _validate_text(value: str, *, name: str, max_length: int) -> str:
    text = " ".join(str(value or "").split())
    if not text or len(text) > max_length:
        raise ValueError(f"{name} is invalid")
    return text


def _validate_room_url(value: str) -> str:
    url = _validate_text(value, name="room_url", max_length=500)
    if not url.startswith("https://live.douyin.com/"):
        raise ValueError("room_url must be a public Douyin live-room URL")
    return url


def _repository(database: DouyinLeadDatabase) -> ProfileLookupRepository:
    database.initialize()
    return ProfileLookupRepository(database)


def initialize_handoff_schema(database: DouyinLeadDatabase) -> None:
    """Compatibility shim; the canonical schema now belongs to migrations."""

    database.initialize()


def enqueue_lookup(
    database: DouyinLeadDatabase,
    workspace_id: str,
    *,
    nickname: str,
    room_url: str,
    profile_url: str | None = None,
    source: str = "embedded-live-comment",
    lead_id: str | None = None,
    live_event_id: str | None = None,
) -> PublicProfileLookup:
    return _repository(database).enqueue(
        workspace_id=_validate_text(
            workspace_id, name="workspace_id", max_length=120
        ),
        nickname=_validate_text(nickname, name="nickname", max_length=240),
        room_url=_validate_room_url(room_url),
        source=_validate_text(source, name="source", max_length=80),
        profile_url=(
            _validate_text(profile_url, name="profile_url", max_length=600)
            if profile_url
            else None
        ),
        lead_id=lead_id,
        live_event_id=live_event_id,
    )


def get_lookup(
    database: DouyinLeadDatabase,
    workspace_id: str,
    lookup_id: str,
) -> PublicProfileLookup:
    return _repository(database).get(
        workspace_id,
        _validate_text(lookup_id, name="lookup_id", max_length=180),
    )


def claim_lookup(
    database: DouyinLeadDatabase,
    workspace_id: str,
    lookup_id: str,
) -> PublicProfileLookup:
    return _repository(database).claim(
        workspace_id=workspace_id,
        lookup_id=_validate_text(lookup_id, name="lookup_id", max_length=180),
    )


def submit_lookup_result(
    database: DouyinLeadDatabase,
    workspace_id: str,
    lookup_id: str,
    *,
    status: str,
    profile_url: str | None = None,
    douyin_id: str | None = None,
    failure_code: str | None = None,
    failure_message: str | None = None,
) -> PublicProfileLookup:
    result_status = _validate_text(status, name="status", max_length=40)
    profile = None
    public_id = None
    if result_status == "verified":
        profile = _validate_text(
            profile_url or "", name="profile_url", max_length=600
        )
        if not profile.startswith("https://www.douyin.com/user/"):
            raise ValueError("profile_url must be a public Douyin profile URL")
        public_id = _validate_text(
            douyin_id or "", name="douyin_id", max_length=80
        )
    resolved = _repository(database).resolve(
        workspace_id=workspace_id,
        lookup_id=_validate_text(lookup_id, name="lookup_id", max_length=180),
        status=result_status,
        profile_url=profile,
        douyin_id=public_id,
        failure_code=(
            _validate_text(failure_code, name="failure_code", max_length=80)
            if failure_code
            else None
        ),
        failure_message=(
            _validate_text(
                failure_message, name="failure_message", max_length=500
            )
            if failure_message
            else None
        ),
    )
    if resolved.status == "verified" and resolved.lead_id:
        from plugins.douyin_lead.domain.live_lead_drafts import (
            LiveLeadDraftError,
            LiveLeadDraftService,
        )
        from plugins.douyin_lead.storage.repositories import AuditEventRepository

        try:
            LiveLeadDraftService(database).ensure_for_lookup(
                workspace_id=workspace_id,
                lookup_id=resolved.id,
            )
        except LiveLeadDraftError as exc:
            AuditEventRepository(database).append(
                workspace_id=workspace_id,
                actor="system",
                action="direct_message_draft.failed",
                target=resolved.lead_id,
                result=exc.code,
                payload={"lookup_id": resolved.id},
            )
    return resolved


def save_verified_lookup(
    database: DouyinLeadDatabase,
    workspace_id: str,
    lookup_id: str,
    *,
    nickname: str,
    profile_url: str,
    douyin_id: str,
) -> PublicProfileLookup:
    """Compatibility success helper used by the original profile Skill."""

    current = get_lookup(database, workspace_id, lookup_id)
    expected_nickname = _validate_text(
        nickname, name="nickname", max_length=240
    )
    if expected_nickname != current.nickname:
        raise ValueError("nickname does not match the persisted lookup target")
    if current.status == "queued":
        current = claim_lookup(database, workspace_id, lookup_id)
    if current.status != "resolving":
        raise InvalidStateTransition(
            "profile lookup", current.status, "verified"
        )
    return submit_lookup_result(
        database,
        workspace_id,
        lookup_id,
        status="verified",
        profile_url=profile_url,
        douyin_id=douyin_id,
    )


def retry_lookup(
    database: DouyinLeadDatabase,
    workspace_id: str,
    lookup_id: str,
) -> PublicProfileLookup:
    return _repository(database).retry(
        workspace_id=workspace_id,
        lookup_id=_validate_text(lookup_id, name="lookup_id", max_length=180),
    )


def list_lookups(
    database: DouyinLeadDatabase,
    workspace_id: str,
    *,
    limit: int = 50,
) -> list[PublicProfileLookup]:
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    return _repository(database).list(workspace_id, limit=limit)
