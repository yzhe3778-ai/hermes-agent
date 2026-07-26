"""Evidence-first, idempotent ingestion of normalized Douyin records."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from plugins.douyin_lead.adapters.collector import RawComment, RawContentItem, RawRecord
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.raw_evidence import RawEvidenceStore

from .normalization import (
    NormalizationError,
    NormalizedComment,
    NormalizedContentItem,
    normalize_comment,
    normalize_content_item,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


@dataclass(frozen=True)
class IngestionResult:
    records_seen: int = 0
    works_accepted: int = 0
    works_duplicate: int = 0
    works_rejected: int = 0
    comments_accepted: int = 0
    comments_duplicate: int = 0
    comments_rejected: int = 0
    cursor: str | None = None


@dataclass(frozen=True)
class _PreparedContent:
    record: NormalizedContentItem
    raw_ref: str


@dataclass(frozen=True)
class _PreparedComment:
    record: NormalizedComment
    raw_ref: str


class IngestionError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class IngestionService:
    def __init__(
        self, database: DouyinLeadDatabase, evidence: RawEvidenceStore
    ) -> None:
        self.database = database
        self.evidence = evidence

    def ingest(
        self,
        *,
        job_id: str,
        workspace_id: str,
        records: Iterable[RawRecord],
        cursor: str | None,
    ) -> IngestionResult:
        self._require_running_job(job_id, workspace_id)
        contents: list[_PreparedContent] = []
        comments: list[_PreparedComment] = []
        records_seen = 0
        works_rejected = 0
        comments_rejected = 0

        for raw in records:
            records_seen += 1
            raw_ref = self.evidence.append(job_id, raw)
            try:
                if isinstance(raw, RawContentItem):
                    contents.append(
                        _PreparedContent(normalize_content_item(raw), raw_ref)
                    )
                elif isinstance(raw, RawComment):
                    comments.append(_PreparedComment(normalize_comment(raw), raw_ref))
                else:
                    raise NormalizationError("unknown collector record type")
            except NormalizationError:
                if isinstance(raw, RawComment):
                    comments_rejected += 1
                else:
                    works_rejected += 1

        with self.database.transaction() as conn:
            job_row = conn.execute(
                "SELECT status, counts_json, cursor FROM collection_jobs WHERE id = ? AND workspace_id = ?",
                (job_id, workspace_id),
            ).fetchone()
            if job_row is None:
                raise IngestionError("NOT_FOUND", "collection job does not exist")
            if job_row["status"] != "running":
                raise IngestionError(
                    "INVALID_STATE_TRANSITION",
                    "collection job must be running during ingestion",
                )

            content_ids: dict[str, str] = {}
            linked_content_ids: set[str] = set()
            works_accepted = 0
            works_duplicate = 0
            for prepared in contents:
                content_id, created = self._put_content(
                    conn, workspace_id=workspace_id, prepared=prepared
                )
                if content_id not in linked_content_ids:
                    self._link_content(
                        conn,
                        job_id=job_id,
                        workspace_id=workspace_id,
                        content_item_id=content_id,
                    )
                    linked_content_ids.add(content_id)
                content_ids[prepared.record.platform_item_id] = content_id
                if created:
                    works_accepted += 1
                else:
                    works_duplicate += 1

            comments_accepted = 0
            comments_duplicate = 0
            for prepared in comments:
                content_id = content_ids.get(prepared.record.platform_item_id)
                if content_id is None:
                    content_id = self._find_content_id(
                        conn,
                        workspace_id=workspace_id,
                        platform_item_id=prepared.record.platform_item_id,
                    )
                if content_id is None:
                    comments_rejected += 1
                    continue
                if content_id not in linked_content_ids:
                    self._link_content(
                        conn,
                        job_id=job_id,
                        workspace_id=workspace_id,
                        content_item_id=content_id,
                    )
                    linked_content_ids.add(content_id)
                comment_id, created = self._put_comment(
                    conn,
                    workspace_id=workspace_id,
                    content_item_id=content_id,
                    prepared=prepared,
                )
                self._link_comment(
                    conn,
                    job_id=job_id,
                    workspace_id=workspace_id,
                    comment_id=comment_id,
                )
                if created:
                    comments_accepted += 1
                else:
                    comments_duplicate += 1

            counts = self._updated_counts(
                job_row["counts_json"],
                records_seen=records_seen,
                works_accepted=works_accepted,
                works_duplicate=works_duplicate,
                comments_accepted=comments_accepted,
                comments_duplicate=comments_duplicate,
                comments_rejected=comments_rejected,
            )
            next_cursor = cursor if cursor is not None else job_row["cursor"]
            result = conn.execute(
                """
                UPDATE collection_jobs
                SET counts_json = ?, cursor = ?, updated_at = ?
                WHERE id = ? AND workspace_id = ? AND status = 'running'
                """,
                (
                    json.dumps(
                        counts,
                        ensure_ascii=False,
                        separators=(",", ":"),
                        sort_keys=True,
                    ),
                    next_cursor,
                    _now(),
                    job_id,
                    workspace_id,
                ),
            )
            if result.rowcount != 1:
                raise IngestionError(
                    "INVALID_STATE_TRANSITION",
                    "collection job changed during ingestion",
                )

        return IngestionResult(
            records_seen=records_seen,
            works_accepted=works_accepted,
            works_duplicate=works_duplicate,
            works_rejected=works_rejected,
            comments_accepted=comments_accepted,
            comments_duplicate=comments_duplicate,
            comments_rejected=comments_rejected,
            cursor=next_cursor,
        )

    def _require_running_job(self, job_id: str, workspace_id: str) -> None:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT status FROM collection_jobs WHERE id = ? AND workspace_id = ?",
                (job_id, workspace_id),
            ).fetchone()
        if row is None:
            raise IngestionError("NOT_FOUND", "collection job does not exist")
        if row["status"] != "running":
            raise IngestionError(
                "INVALID_STATE_TRANSITION",
                "collection job must be running during ingestion",
            )

    @staticmethod
    def _put_content(
        conn: sqlite3.Connection,
        *,
        workspace_id: str,
        prepared: _PreparedContent,
    ) -> tuple[str, bool]:
        value = prepared.record
        record_id = _id("content")
        result = conn.execute(
            """
            INSERT OR IGNORE INTO content_items(
                id, workspace_id, platform, platform_item_id, url, author_id,
                author_label, title, published_at, raw_ref, created_at
            ) VALUES (?, ?, 'douyin', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                workspace_id,
                value.platform_item_id,
                value.url,
                value.author_id,
                value.author_label,
                value.title,
                value.published_at,
                prepared.raw_ref,
                _now(),
            ),
        )
        row = conn.execute(
            """
            SELECT id FROM content_items
            WHERE workspace_id = ? AND platform = 'douyin' AND platform_item_id = ?
            """,
            (workspace_id, value.platform_item_id),
        ).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT id FROM content_items WHERE workspace_id = ? AND url = ?",
                (workspace_id, value.url),
            ).fetchone()
        if row is None:
            raise IngestionError(
                "DATABASE_UNAVAILABLE", "content item could not be resolved"
            )
        return str(row["id"]), result.rowcount == 1

    @staticmethod
    def _find_content_id(
        conn: sqlite3.Connection, *, workspace_id: str, platform_item_id: str
    ) -> str | None:
        row = conn.execute(
            """
            SELECT id FROM content_items
            WHERE workspace_id = ? AND platform = 'douyin' AND platform_item_id = ?
            """,
            (workspace_id, platform_item_id),
        ).fetchone()
        return str(row["id"]) if row is not None else None

    @staticmethod
    def _put_comment(
        conn: sqlite3.Connection,
        *,
        workspace_id: str,
        content_item_id: str,
        prepared: _PreparedComment,
    ) -> tuple[str, bool]:
        value = prepared.record
        record_id = _id("comment")
        result = conn.execute(
            """
            INSERT OR IGNORE INTO comments(
                id, workspace_id, content_item_id, platform,
                platform_comment_id, author_id, author_label, author_id_kind,
                author_visible_id, author_profile_url, like_count, text,
                published_at, canonical_hash, raw_ref, created_at
            ) VALUES (?, ?, ?, 'douyin', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                workspace_id,
                content_item_id,
                value.platform_comment_id,
                value.author_id,
                value.author_label,
                value.author_id_kind,
                value.author_visible_id,
                value.author_profile_url,
                value.like_count,
                value.text,
                value.published_at,
                value.canonical_hash,
                prepared.raw_ref,
                _now(),
            ),
        )
        if value.platform_comment_id:
            row = conn.execute(
                """
                SELECT id FROM comments
                WHERE workspace_id = ? AND platform = 'douyin' AND platform_comment_id = ?
                """,
                (workspace_id, value.platform_comment_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id FROM comments WHERE workspace_id = ? AND canonical_hash = ?",
                (workspace_id, value.canonical_hash),
            ).fetchone()
        if row is None:
            raise IngestionError(
                "DATABASE_UNAVAILABLE", "comment could not be resolved"
            )
        return str(row["id"]), result.rowcount == 1

    @staticmethod
    def _link_content(
        conn: sqlite3.Connection,
        *,
        job_id: str,
        workspace_id: str,
        content_item_id: str,
    ) -> None:
        conn.execute(
            """
            INSERT OR IGNORE INTO collection_job_content_items(
                collection_job_id, workspace_id, content_item_id, created_at
            ) VALUES (?, ?, ?, ?)
            """,
            (job_id, workspace_id, content_item_id, _now()),
        )

    @staticmethod
    def _link_comment(
        conn: sqlite3.Connection,
        *,
        job_id: str,
        workspace_id: str,
        comment_id: str,
    ) -> None:
        conn.execute(
            """
            INSERT OR IGNORE INTO collection_job_comments(
                collection_job_id, workspace_id, comment_id, created_at
            ) VALUES (?, ?, ?, ?)
            """,
            (job_id, workspace_id, comment_id, _now()),
        )

    @staticmethod
    def _updated_counts(
        raw_counts: str,
        *,
        records_seen: int,
        works_accepted: int,
        works_duplicate: int,
        comments_accepted: int,
        comments_duplicate: int,
        comments_rejected: int,
    ) -> dict[str, int]:
        try:
            decoded = json.loads(raw_counts)
        except (TypeError, ValueError) as exc:
            raise IngestionError(
                "DATABASE_UNAVAILABLE", "collection counters are invalid"
            ) from exc
        if not isinstance(decoded, dict):
            raise IngestionError(
                "DATABASE_UNAVAILABLE", "collection counters are invalid"
            )
        counts = {
            "comments_accepted": int(decoded.get("comments_accepted", 0)),
            "comments_duplicate": int(decoded.get("comments_duplicate", 0)),
            "comments_rejected": int(decoded.get("comments_rejected", 0)),
            "leads_created": int(decoded.get("leads_created", 0)),
            "records_seen": int(decoded.get("records_seen", 0)),
            "works_accepted": int(decoded.get("works_accepted", 0)),
            "works_duplicate": int(decoded.get("works_duplicate", 0)),
        }
        counts["records_seen"] += records_seen
        counts["works_accepted"] += works_accepted
        counts["works_duplicate"] += works_duplicate
        counts["comments_accepted"] += comments_accepted
        counts["comments_duplicate"] += comments_duplicate
        counts["comments_rejected"] += comments_rejected
        return counts
