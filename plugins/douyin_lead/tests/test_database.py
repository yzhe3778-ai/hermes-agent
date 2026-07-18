from pathlib import Path

from plugins.douyin_lead.storage.database import DouyinLeadDatabase


EXPECTED_TABLES = {
    "audit_events",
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
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            if not row[0].startswith("sqlite_")
        }
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]

    assert journal_mode.lower() == "wal"
    assert foreign_keys == 1
    assert tables == EXPECTED_TABLES
    assert versions == [1]


def test_database_initialization_is_idempotent(tmp_path: Path) -> None:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")

    database.initialize()
    database.initialize()

    with database.connection() as conn:
        migration_count = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]

    assert migration_count == 1
