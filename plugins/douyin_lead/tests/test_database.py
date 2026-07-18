import sqlite3
from pathlib import Path

from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.migrations import MIGRATION_1


EXPECTED_TABLES = {
    "audit_events",
    "collection_events",
    "collection_jobs",
    "comments",
    "content_items",
    "leads",
    "live_events",
    "live_sessions",
    "reply_actions",
    "reply_drafts",
    "schema_migrations",
}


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
    assert versions == [1, 2, 3, 4, 5]
    assert "author_label" in content_columns
    assert "author_label" in comment_columns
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

    assert migration_count == 5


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
    assert versions == [1, 2, 3, 4, 5]
