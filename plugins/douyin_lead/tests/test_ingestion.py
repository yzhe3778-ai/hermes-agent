from __future__ import annotations

import json
import stat
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Iterator

import pytest

from plugins.douyin_lead.adapters.collector import (
    RawComment,
    RawContentItem,
    RawRecord,
    raw_record_from_mapping,
)
from plugins.douyin_lead.domain.ingestion import IngestionService
from plugins.douyin_lead.domain.normalization import (
    canonical_comment_hash,
    normalize_comment,
    normalize_text,
)
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.raw_evidence import RawEvidenceStore
from plugins.douyin_lead.storage.repositories import CollectionJobRepository


FIXTURE = Path(__file__).parent / "fixtures" / "mediacrawler" / "douyin-search.jsonl"
WORKSPACE_ID = "local-default"


def _fixture_records() -> list[RawRecord]:
    records: list[RawRecord] = []
    with FIXTURE.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                records.append(raw_record_from_mapping(json.loads(line)))
    return records


@pytest.fixture
def database(tmp_path: Path) -> DouyinLeadDatabase:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()
    return database


def _running_job(database: DouyinLeadDatabase) -> str:
    jobs = CollectionJobRepository(database)
    job = jobs.create(
        workspace_id=WORKSPACE_ID,
        kind="keyword_search",
        query={"keywords": ["木门 装修"], "poc": True},
    )
    jobs.transition(job.id, expected="draft", target="queued")
    jobs.transition(job.id, expected="queued", target="running")
    return job.id


def test_chinese_text_normalization_changes_only_spacing() -> None:
    text = "  想了解\t环保等级。\r\n\r\n  可以吗？  "

    assert normalize_text(text) == "想了解 环保等级。\n可以吗？"


def test_comment_identity_prefers_platform_id_and_has_safe_fallback() -> None:
    with_id = RawComment(
        platform_comment_id=" comment-1 ",
        platform_item_id="work-1",
        author_id="viewer-1",
        author_label="用***户",
        text="原始文字",
        published_at=1752796810,
        parent_comment_id=None,
    )
    changed_text = replace(with_id, text="上游更新后的文字")
    no_id = replace(with_id, platform_comment_id="")
    same_fallback = replace(no_id)
    other_author = replace(no_id, author_id="viewer-2")

    normalized = normalize_comment(with_id)

    assert normalized.platform_comment_id == "comment-1"
    assert canonical_comment_hash(with_id) == canonical_comment_hash(changed_text)
    assert canonical_comment_hash(no_id) == canonical_comment_hash(same_fallback)
    assert canonical_comment_hash(no_id) != canonical_comment_hash(other_author)


def test_comment_source_identity_is_normalized_and_persisted(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _running_job(database)
    ingestion = IngestionService(database, RawEvidenceStore(tmp_path / "raw"))
    content = RawContentItem(
        platform_item_id="work-identity-1",
        url="https://www.douyin.com/video/work-identity-1",
        author_id="creator-1",
        author_label="创***者",
        title="木门方案",
        published_at=1752796800,
        source_keyword="木门",
    )
    comment = RawComment(
        platform_comment_id="comment-identity-1",
        platform_item_id="work-identity-1",
        author_id="official-comment-user-id",
        author_label="公***户",
        text="预算两万元，想了解报价。",
        published_at=1752796810,
        parent_comment_id=None,
        author_id_kind="comment_user_id",
        author_visible_id="public_douyin_123",
        author_profile_url="https://www.douyin.com/user/public-profile-123",
        like_count=23,
    )

    result = ingestion.ingest(
        job_id=job_id,
        workspace_id=WORKSPACE_ID,
        records=[content, comment],
        cursor="records:2",
    )

    with database.connection() as conn:
        stored = conn.execute(
            """
            SELECT author_id, author_id_kind, author_visible_id,
                   author_profile_url, like_count
            FROM comments WHERE platform_comment_id = ?
            """,
            ("comment-identity-1",),
        ).fetchone()

    assert result.comments_accepted == 1
    assert tuple(stored) == (
        "official-comment-user-id",
        "comment_user_id",
        "public_douyin_123",
        "https://www.douyin.com/user/public-profile-123",
        23,
    )


def test_fixture_ingestion_is_idempotent_and_updates_progress_atomically(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _running_job(database)
    evidence = RawEvidenceStore(tmp_path / "raw")
    ingestion = IngestionService(database, evidence)
    records = _fixture_records()

    first = ingestion.ingest(
        job_id=job_id,
        workspace_id=WORKSPACE_ID,
        records=records,
        cursor="records:3",
    )
    second = ingestion.ingest(
        job_id=job_id,
        workspace_id=WORKSPACE_ID,
        records=records,
        cursor="records:6",
    )
    duplicate_job_id = _running_job(database)
    duplicate_job = ingestion.ingest(
        job_id=duplicate_job_id,
        workspace_id=WORKSPACE_ID,
        records=records,
        cursor="records:3",
    )

    assert first.works_accepted == 1
    assert first.comments_accepted == 2
    assert first.comments_duplicate == 0
    assert second.works_accepted == 0
    assert second.works_duplicate == 1
    assert second.comments_accepted == 0
    assert second.comments_duplicate == 2
    assert duplicate_job.works_accepted == 0
    assert duplicate_job.works_duplicate == 1
    assert duplicate_job.comments_accepted == 0
    assert duplicate_job.comments_duplicate == 2

    with database.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM content_items").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 2
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM collection_job_content_items WHERE collection_job_id = ?",
                (job_id,),
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM collection_job_comments WHERE collection_job_id = ?",
                (job_id,),
            ).fetchone()[0]
            == 2
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM collection_job_content_items WHERE collection_job_id = ?",
                (duplicate_job_id,),
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM collection_job_comments WHERE collection_job_id = ?",
                (duplicate_job_id,),
            ).fetchone()[0]
            == 2
        )
        raw_refs = [row[0] for row in conn.execute("SELECT raw_ref FROM comments ORDER BY id")]

    job = CollectionJobRepository(database).get(job_id)
    assert job.cursor == "records:6"
    assert job.counts == {
        "comments_accepted": 2,
        "comments_duplicate": 2,
        "comments_rejected": 0,
        "leads_created": 0,
        "records_seen": 6,
        "works_accepted": 1,
        "works_duplicate": 1,
    }
    assert CollectionJobRepository(database).get(duplicate_job_id).counts["works_duplicate"] == 1
    assert all(ref and ref.startswith(f"{job_id}/records.jsonl@") for ref in raw_refs)

    raw_file = tmp_path / "raw" / job_id / "records.jsonl"
    assert len(raw_file.read_text(encoding="utf-8").splitlines()) == 6
    assert stat.S_IMODE(raw_file.stat().st_mode) == 0o600


def test_missing_text_unknown_content_and_same_text_other_author(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _running_job(database)
    ingestion = IngestionService(database, RawEvidenceStore(tmp_path / "raw"))
    content = RawContentItem(
        platform_item_id="work-1",
        url="https://www.douyin.com/video/work-1",
        author_id="creator-1",
        author_label="创***者",
        title="木门方案",
        published_at=1752796800,
        source_keyword="木门",
    )
    comment = RawComment(
        platform_comment_id="",
        platform_item_id="work-1",
        author_id="viewer-1",
        author_label="用***户",
        text="想了解报价",
        published_at=1752796810,
        parent_comment_id=None,
    )
    duplicate_comment = replace(comment)
    other_author = replace(comment, author_id="viewer-2")
    missing_text = replace(comment, text=" \r\n ")
    unknown_content = replace(comment, platform_item_id="work-missing")

    result = ingestion.ingest(
        job_id=job_id,
        workspace_id=WORKSPACE_ID,
        records=[
            content,
            comment,
            duplicate_comment,
            other_author,
            missing_text,
            unknown_content,
        ],
        cursor="records:6",
    )

    assert result.comments_accepted == 2
    assert result.comments_duplicate == 1
    assert result.comments_rejected == 2
    with database.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 2


def test_raw_evidence_survives_database_failure_and_cancel(
    database: DouyinLeadDatabase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = _running_job(database)
    evidence = RawEvidenceStore(tmp_path / "raw")
    ingestion = IngestionService(database, evidence)
    records = _fixture_records()
    original_transaction = database.transaction

    @contextmanager
    def fail_transaction() -> Iterator[object]:
        raise RuntimeError("simulated crash before database commit")
        yield  # pragma: no cover

    monkeypatch.setattr(database, "transaction", fail_transaction)
    with pytest.raises(RuntimeError, match="simulated crash"):
        ingestion.ingest(
            job_id=job_id,
            workspace_id=WORKSPACE_ID,
            records=records,
            cursor="records:3",
        )

    raw_file = tmp_path / "raw" / job_id / "records.jsonl"
    assert len(raw_file.read_text(encoding="utf-8").splitlines()) == 3
    with database.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 0

    monkeypatch.setattr(database, "transaction", original_transaction)
    replay = ingestion.ingest(
        job_id=job_id,
        workspace_id=WORKSPACE_ID,
        records=records,
        cursor="records:3",
    )
    CollectionJobRepository(database).transition(job_id, expected="running", target="cancelled")

    assert replay.comments_accepted == 2
    assert len(raw_file.read_text(encoding="utf-8").splitlines()) == 6
    assert raw_file.exists()
