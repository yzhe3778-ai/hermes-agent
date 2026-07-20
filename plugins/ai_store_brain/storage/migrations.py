"""SQLite schema for the isolated AI Store Brain business store."""

from __future__ import annotations

import sqlite3


MIGRATION_1 = """
CREATE TABLE accounts (
    workspace_id TEXT NOT NULL,
    id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    masked_identity TEXT,
    freshness_at TEXT NOT NULL,
    PRIMARY KEY(workspace_id, id)
);

CREATE TABLE stores (
    workspace_id TEXT NOT NULL,
    id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    name TEXT NOT NULL,
    city TEXT,
    status TEXT NOT NULL CHECK(status IN ('active', 'inactive', 'unknown')),
    selected INTEGER NOT NULL DEFAULT 0 CHECK(selected IN (0, 1)),
    freshness_at TEXT NOT NULL,
    PRIMARY KEY(workspace_id, id),
    FOREIGN KEY(workspace_id, account_id) REFERENCES accounts(workspace_id, id) ON DELETE RESTRICT
);
CREATE INDEX stores_workspace_selected_idx ON stores(workspace_id, selected DESC, name);

CREATE TABLE products (
    workspace_id TEXT NOT NULL,
    id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    platform_product_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    cover_image_url TEXT,
    tags_json TEXT NOT NULL,
    benefits_json TEXT NOT NULL,
    price_fen INTEGER NOT NULL CHECK(price_fen >= 0),
    platform_displayed_sales INTEGER,
    status TEXT NOT NULL CHECK(status IN ('active', 'inactive', 'sold_out', 'reviewing', 'unknown')),
    content_fingerprint TEXT NOT NULL,
    freshness_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(workspace_id, id),
    UNIQUE(workspace_id, store_id, platform_product_id),
    FOREIGN KEY(workspace_id, store_id) REFERENCES stores(workspace_id, id) ON DELETE RESTRICT
);
CREATE INDEX products_store_status_idx ON products(workspace_id, store_id, status, updated_at DESC);

CREATE TABLE product_versions (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    content_json TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    UNIQUE(workspace_id, product_id, fingerprint),
    FOREIGN KEY(workspace_id, product_id) REFERENCES products(workspace_id, id) ON DELETE RESTRICT
);

CREATE TABLE product_metrics (
    workspace_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    range_from TEXT NOT NULL,
    range_to TEXT NOT NULL,
    timezone TEXT NOT NULL,
    gmv_fen INTEGER,
    orders INTEGER,
    visitors INTEGER,
    impressions INTEGER,
    refunds INTEGER,
    unit_price_fen INTEGER,
    conversion_rate REAL,
    freshness_at TEXT NOT NULL,
    PRIMARY KEY(workspace_id, product_id, range_from, range_to),
    FOREIGN KEY(workspace_id, product_id) REFERENCES products(workspace_id, id) ON DELETE RESTRICT
);

CREATE TABLE sync_runs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    range_from TEXT NOT NULL,
    range_to TEXT NOT NULL,
    timezone TEXT NOT NULL,
    resources_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')),
    cursor TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT
);
CREATE INDEX sync_runs_workspace_created_idx ON sync_runs(workspace_id, created_at DESC);

CREATE TABLE sync_resource_results (
    sync_run_id TEXT NOT NULL REFERENCES sync_runs(id) ON DELETE RESTRICT,
    resource TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'running', 'succeeded', 'failed', 'skipped')),
    records_read INTEGER NOT NULL DEFAULT 0,
    records_written INTEGER NOT NULL DEFAULT 0,
    error_code TEXT,
    error_message TEXT,
    PRIMARY KEY(sync_run_id, resource)
);

CREATE TABLE audit_events (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('success', 'failure', 'unknown')),
    summary TEXT NOT NULL,
    correlation_id TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX audit_events_workspace_created_idx ON audit_events(workspace_id, created_at DESC);

CREATE TRIGGER audit_events_no_update
BEFORE UPDATE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit_events are append-only');
END;

CREATE TRIGGER audit_events_no_delete
BEFORE DELETE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit_events are append-only');
END;
"""


MIGRATIONS: tuple[tuple[int, str], ...] = ((1, MIGRATION_1),)


def apply_migrations(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    for version, sql in MIGRATIONS:
        if version in applied:
            continue
        try:
            conn.executescript(
                "BEGIN IMMEDIATE;\n"
                + sql
                + "\nINSERT INTO schema_migrations(version, applied_at) "
                + f"VALUES ({version}, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));\n"
                + "COMMIT;"
            )
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
