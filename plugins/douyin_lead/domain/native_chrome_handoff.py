"""Minimal public profile handoff records for native Chrome lookup.

The handoff queue is intentionally separate from the browser and collector
state. It carries only a selected public nickname and room URL in, then the
verified public profile URL and visible Douyin ID out.
"""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from plugins.douyin_lead.storage.database import DouyinLeadDatabase


@dataclass(frozen=True)
class PublicProfileLookup:
    id: str
    workspace_id: str
    nickname: str
    room_url: str
    source: str
    status: str
    profile_url: str | None
    douyin_id: str | None
    created_at: str
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id() -> str:
    return f"profile_lookup_{uuid.uuid4().hex}"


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


def initialize_handoff_schema(database: DouyinLeadDatabase) -> None:
    database.path.parent.mkdir(parents=True, exist_ok=True)
    with database.transaction() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS native_profile_lookups (
                id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                nickname TEXT NOT NULL,
                room_url TEXT NOT NULL,
                source TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('queued', 'verified', 'ambiguous', 'not_found', 'blocked')),
                profile_url TEXT,
                douyin_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS native_profile_lookups_workspace_created_idx
                ON native_profile_lookups(workspace_id, created_at DESC);
            """
        )


def _from_row(row: sqlite3.Row) -> PublicProfileLookup:
    return PublicProfileLookup(
        id=row["id"], workspace_id=row["workspace_id"], nickname=row["nickname"],
        room_url=row["room_url"], source=row["source"], status=row["status"],
        profile_url=row["profile_url"], douyin_id=row["douyin_id"],
        created_at=row["created_at"], updated_at=row["updated_at"],
    )


def enqueue_lookup(
    database: DouyinLeadDatabase,
    workspace_id: str,
    *,
    nickname: str,
    room_url: str,
    source: str = "embedded-live-comment",
) -> PublicProfileLookup:
    initialize_handoff_schema(database)
    now = _now()
    record = PublicProfileLookup(
        id=_id(), workspace_id=_validate_text(workspace_id, name="workspace_id", max_length=120),
        nickname=_validate_text(nickname, name="nickname", max_length=240),
        room_url=_validate_room_url(room_url), source=_validate_text(source, name="source", max_length=80),
        status="queued", profile_url=None, douyin_id=None, created_at=now, updated_at=now,
    )
    with database.transaction() as conn:
        conn.execute(
            """INSERT INTO native_profile_lookups
            (id, workspace_id, nickname, room_url, source, status, profile_url, douyin_id, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (record.id, record.workspace_id, record.nickname, record.room_url, record.source,
             record.status, None, None, record.created_at, record.updated_at),
        )
    return record


def save_verified_lookup(
    database: DouyinLeadDatabase,
    workspace_id: str,
    lookup_id: str,
    *,
    nickname: str,
    profile_url: str,
    douyin_id: str,
) -> PublicProfileLookup:
    initialize_handoff_schema(database)
    profile = _validate_text(profile_url, name="profile_url", max_length=600)
    if not profile.startswith("https://www.douyin.com/user/"):
        raise ValueError("profile_url must be a public Douyin profile URL")
    public_id = _validate_text(douyin_id, name="douyin_id", max_length=80)
    now = _now()
    with database.transaction() as conn:
        result = conn.execute(
            """UPDATE native_profile_lookups
               SET nickname = ?, status = 'verified', profile_url = ?, douyin_id = ?, updated_at = ?
             WHERE workspace_id = ? AND id = ? AND status = 'queued'""",
            (_validate_text(nickname, name="nickname", max_length=240), profile, public_id,
             now, workspace_id, lookup_id),
        )
        if result.rowcount != 1:
            raise KeyError(lookup_id)
        row = conn.execute(
            "SELECT * FROM native_profile_lookups WHERE workspace_id = ? AND id = ?",
            (workspace_id, lookup_id),
        ).fetchone()
    return _from_row(row)


def list_lookups(database: DouyinLeadDatabase, workspace_id: str, *, limit: int = 50) -> list[PublicProfileLookup]:
    initialize_handoff_schema(database)
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    with database.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM native_profile_lookups WHERE workspace_id = ? ORDER BY created_at DESC LIMIT ?",
            (workspace_id, limit),
        ).fetchall()
    return [_from_row(row) for row in rows]
