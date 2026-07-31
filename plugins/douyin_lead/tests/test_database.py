import sqlite3
from pathlib import Path

from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.migrations import MIGRATION_1
from plugins.douyin_lead.storage.repositories import CollectionJobRepository


EXPECTED_TABLES = {
    "analysis_runs",
    "benchmark_accounts",
    "benchmark_item_snapshots",
    "benchmark_snapshots",
    "audit_events",
    "collection_events",
    "collection_job_comments",
    "collection_job_content_items",
    "collection_jobs",
    "comment_insights",
    "comments",
    "content_items",
    "demand_cluster_members",
    "demand_clusters",
    "demand_ai_briefs",
    "insight_reviews",
    "leads",
    "lead_rule_matches",
    "live_events",
    "live_sessions",
    "message_rules",
    "native_profile_lookups",
    "direct_message_actions",
    "direct_message_automation_policies",
    "reply_actions",
    "reply_drafts",
    "research_projects",
    "report_export_templates",
    "report_exports",
    "schema_migrations",
}

COMMENTS_TABLE_V3 = """
CREATE TABLE comments (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    content_item_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    platform_comment_id TEXT,
    author_id TEXT,
    author_label TEXT,
    text TEXT NOT NULL,
    published_at TEXT,
    canonical_hash TEXT NOT NULL,
    raw_ref TEXT,
    created_at TEXT NOT NULL
);
"""


def test_fresh_database_enables_safety_pragmas_and_schema(tmp_path: Path) -> None:
    database = DouyinLeadDatabase(tmp_path / "douyin-lead" / "douyin_lead.db")

    database.initialize()

    with database.connection() as conn:
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
            if not row[0].startswith("sqlite_")
        }
        versions = [
            row[0]
            for row in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            )
        ]
        content_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(content_items)")
        }
        comment_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(comments)")
        }
        live_session_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(live_sessions)")
        }
        reply_action_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(reply_actions)")
        }

    assert journal_mode.lower() == "wal"
    assert foreign_keys == 1
    assert tables == EXPECTED_TABLES
    assert versions == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]
    assert "author_label" in content_columns
    assert "author_label" in comment_columns
    assert {
        "author_id_kind",
        "author_profile_url",
        "author_visible_id",
        "like_count",
    } <= comment_columns
    assert {
        "duplicate_events_dropped",
        "events_accepted",
        "keywords_json",
        "last_event_at",
        "matched_keywords_json",
        "stop_reason",
    } <= live_session_columns
    assert {
        "dispatch_owner",
        "reply_sha256",
        "run_id",
        "snapshot_version",
        "target_author_id",
        "target_comment_id",
        "target_text_sha256",
        "task_id",
    } <= reply_action_columns


def test_database_initialization_is_idempotent(tmp_path: Path) -> None:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")

    database.initialize()
    database.initialize()

    with database.connection() as conn:
        migration_count = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations"
        ).fetchone()[0]

    assert migration_count == 18


def test_migration_15_records_preexisting_benchmark_columns(tmp_path: Path) -> None:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()

    with database.connection() as conn:
        conn.execute("DELETE FROM schema_migrations WHERE version = 15")
        conn.commit()

    database.initialize()

    with database.connection() as conn:
        applied = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = 15"
        ).fetchone()[0]

    assert applied == 1


def test_existing_version_one_database_is_upgraded_without_data_loss(
    tmp_path: Path,
) -> None:
    path = tmp_path / "douyin_lead.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);"
        + MIGRATION_1
        + "INSERT INTO schema_migrations VALUES (1, '2026-07-18T00:00:00Z');"
    )
    conn.execute(
        """
        INSERT INTO collection_jobs(
            id, workspace_id, kind, query_json, status, cursor,
            external_run_id, counts_json, error_code, error_message,
            created_at, updated_at
        ) VALUES ('job_existing', 'local-default', 'keyword_search', '{}', 'draft',
                  NULL, NULL, '{}', NULL, NULL, 'now', 'now')
        """
    )
    conn.execute(
        """
        INSERT INTO content_items(
            id, workspace_id, platform, platform_item_id, url, author_id,
            title, published_at, raw_ref, created_at
        ) VALUES (
            'content_existing', 'local-default', 'douyin', 'work-existing',
            'https://www.douyin.com/video/work-existing', 'creator-existing',
            '历史作品', NULL, 'job_existing/records.jsonl@0:1:hash', 'now'
        )
        """
    )
    conn.execute(
        """
        INSERT INTO comments(
            id, workspace_id, content_item_id, platform, platform_comment_id,
            author_id, text, published_at, canonical_hash, raw_ref, created_at
        ) VALUES (
            'comment_existing', 'local-default', 'content_existing', 'douyin',
            'comment-platform-existing', 'viewer-existing', '历史评论', NULL,
            'comment-hash-existing', 'job_existing/records.jsonl@1:1:hash', 'now'
        )
        """
    )
    conn.commit()
    conn.close()

    DouyinLeadDatabase(path).initialize()

    conn = sqlite3.connect(path)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(collection_jobs)")}
    content_columns = {
        row[1] for row in conn.execute("PRAGMA table_info(content_items)")
    }
    comment_columns = {row[1] for row in conn.execute("PRAGMA table_info(comments)")}
    existing = conn.execute("SELECT id FROM collection_jobs").fetchone()[0]
    content_links = conn.execute(
        "SELECT COUNT(*) FROM collection_job_content_items WHERE collection_job_id = 'job_existing'"
    ).fetchone()[0]
    comment_links = conn.execute(
        "SELECT COUNT(*) FROM collection_job_comments WHERE collection_job_id = 'job_existing'"
    ).fetchone()[0]
    versions = [
        row[0]
        for row in conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        )
    ]
    conn.close()
    assert {"heartbeat_at", "lease_owner", "lease_expires_at"} <= columns
    assert "author_label" in content_columns
    assert "author_label" in comment_columns
    assert existing == "job_existing"
    assert content_links == 1
    assert comment_links == 1
    assert versions == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]


def test_collection_jobs_accept_video_comment_kind(tmp_path: Path) -> None:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()

    created = CollectionJobRepository(database).create(
        workspace_id="local-default",
        kind="video_comments",
        query={"video_url": "https://www.douyin.com/video/7646665973897973043"},
    )

    assert created.kind == "video_comments"


def test_existing_version_six_database_expands_collection_job_kind_check(
    tmp_path: Path,
) -> None:
    path = tmp_path / "douyin_lead.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE schema_migrations(
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        );
        CREATE TABLE collection_jobs (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('keyword_search', 'live_room')),
            query_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK (
                status IN (
                    'draft', 'queued', 'running', 'paused',
                    'completed', 'failed', 'cancelled'
                )
            ),
            cursor TEXT,
            external_run_id TEXT,
            counts_json TEXT NOT NULL,
            error_code TEXT,
            error_message TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            heartbeat_at TEXT,
            lease_owner TEXT,
            lease_expires_at TEXT
        );
        INSERT INTO schema_migrations(version, applied_at)
        VALUES
            (1, '2026-07-18T00:00:00Z'),
            (2, '2026-07-18T00:00:00Z'),
            (3, '2026-07-18T00:00:00Z'),
            (4, '2026-07-18T00:00:00Z'),
            (5, '2026-07-18T00:00:00Z'),
            (6, '2026-07-18T00:00:00Z');
        INSERT INTO collection_jobs(
            id, workspace_id, kind, query_json, status, counts_json,
            created_at, updated_at
        ) VALUES (
            'job_existing', 'local-default', 'keyword_search', '{}', 'completed',
            '{}', '2026-07-18T00:00:00Z', '2026-07-18T00:00:00Z'
        );
        """
        + COMMENTS_TABLE_V3
    )
    conn.commit()
    conn.close()

    database = DouyinLeadDatabase(path)
    database.initialize()

    created = CollectionJobRepository(database).create(
        workspace_id="local-default",
        kind="video_comments",
        query={"video_url": "https://www.douyin.com/video/7646665973897973043"},
    )

    with database.connection() as conn:
        existing = conn.execute(
            "SELECT kind FROM collection_jobs WHERE id = 'job_existing'"
        ).fetchone()[0]
        versions = [
            row[0]
            for row in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            )
        ]

    assert existing == "keyword_search"
    assert created.kind == "video_comments"
    assert versions == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]


def test_version_twelve_migrates_existing_profile_lookups_without_data_loss(
    tmp_path: Path,
) -> None:
    path = tmp_path / "douyin_lead.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE schema_migrations(
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        );
        INSERT INTO schema_migrations(version, applied_at)
        VALUES
            (1, '2026-07-18T00:00:00Z'),
            (2, '2026-07-18T00:00:00Z'),
            (3, '2026-07-18T00:00:00Z'),
            (4, '2026-07-18T00:00:00Z'),
            (5, '2026-07-18T00:00:00Z'),
            (6, '2026-07-18T00:00:00Z'),
            (7, '2026-07-18T00:00:00Z'),
            (8, '2026-07-18T00:00:00Z'),
            (9, '2026-07-18T00:00:00Z'),
            (10, '2026-07-18T00:00:00Z'),
            (11, '2026-07-18T00:00:00Z');
        CREATE TABLE native_profile_lookups (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            nickname TEXT NOT NULL,
            room_url TEXT NOT NULL,
            source TEXT NOT NULL,
            status TEXT NOT NULL CHECK (
                status IN ('queued', 'verified', 'ambiguous', 'not_found', 'blocked')
            ),
            profile_url TEXT,
            douyin_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX native_profile_lookups_workspace_created_idx
            ON native_profile_lookups(workspace_id, created_at DESC);
        INSERT INTO native_profile_lookups(
            id, workspace_id, nickname, room_url, source, status,
            profile_url, douyin_id, created_at, updated_at
        ) VALUES (
            'profile_lookup_existing', 'local-default', '测试用户',
            'https://live.douyin.com/123', 'embedded-live-comment', 'verified',
            'https://www.douyin.com/user/example', 'public-id',
            '2026-07-25T00:00:00Z', '2026-07-25T00:01:00Z'
        );
        """
        + COMMENTS_TABLE_V3
    )
    conn.commit()
    conn.close()

    DouyinLeadDatabase(path).initialize()

    with sqlite3.connect(path) as upgraded:
        upgraded.row_factory = sqlite3.Row
        row = upgraded.execute(
            "SELECT * FROM native_profile_lookups WHERE id = ?",
            ("profile_lookup_existing",),
        ).fetchone()
        columns = {
            info[1]
            for info in upgraded.execute("PRAGMA table_info(native_profile_lookups)")
        }

    assert row is not None
    assert row["status"] == "verified"
    assert row["douyin_id"] == "public-id"
    assert row["attempt_count"] == 0
    assert row["lead_id"] is None
    assert {
        "attempt_count",
        "claimed_at",
        "failure_code",
        "failure_message",
        "lead_id",
        "live_event_id",
        "resolved_at",
    } <= columns
