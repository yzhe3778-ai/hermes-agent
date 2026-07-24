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

MIGRATION_2 = """
CREATE TABLE evidence_refs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    source TEXT NOT NULL CHECK(source IN ('douyin_life', 'public_peer_source', 'derived_metric', 'operator_input')),
    label TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX evidence_refs_entity_idx
ON evidence_refs(workspace_id, entity_type, entity_id, captured_at DESC);

CREATE TABLE diagnosis_runs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id, product_id) REFERENCES products(workspace_id, id) ON DELETE RESTRICT
);
CREATE INDEX diagnosis_runs_product_idx
ON diagnosis_runs(workspace_id, product_id, created_at DESC);

CREATE TABLE product_diagnoses (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    run_id TEXT NOT NULL REFERENCES diagnosis_runs(id) ON DELETE RESTRICT,
    product_id TEXT NOT NULL,
    dimension TEXT NOT NULL CHECK(dimension IN ('cover', 'title', 'description', 'tags', 'price', 'benefits', 'funnel')),
    severity TEXT NOT NULL CHECK(severity IN ('info', 'opportunity', 'warning', 'critical')),
    opportunity_score INTEGER NOT NULL CHECK(opportunity_score BETWEEN 0 AND 100),
    rationale TEXT NOT NULL,
    recommendation TEXT NOT NULL,
    evidence_ids_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id, product_id) REFERENCES products(workspace_id, id) ON DELETE RESTRICT
);
CREATE INDEX product_diagnoses_product_idx
ON product_diagnoses(workspace_id, product_id, opportunity_score DESC, created_at DESC);
"""

MIGRATION_3 = """
CREATE TABLE peer_samples (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    source_label TEXT NOT NULL,
    source_url TEXT NOT NULL,
    store_name TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    price_fen INTEGER,
    city TEXT,
    distance_meters INTEGER,
    tags_json TEXT NOT NULL,
    quality_score INTEGER NOT NULL CHECK(quality_score BETWEEN 0 AND 100),
    captured_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(workspace_id, product_id, source_url),
    FOREIGN KEY(workspace_id, product_id) REFERENCES products(workspace_id, id) ON DELETE RESTRICT
);
CREATE INDEX peer_samples_product_idx
ON peer_samples(workspace_id, product_id, quality_score DESC, captured_at DESC);

CREATE TABLE peer_groups (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    name TEXT NOT NULL,
    sample_ids_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id, product_id) REFERENCES products(workspace_id, id) ON DELETE RESTRICT
);
CREATE INDEX peer_groups_product_idx
ON peer_groups(workspace_id, product_id, updated_at DESC);

CREATE TABLE peer_comparisons (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    peer_group_id TEXT NOT NULL REFERENCES peer_groups(id) ON DELETE RESTRICT,
    product_id TEXT NOT NULL,
    sample_count INTEGER NOT NULL,
    median_peer_price_fen INTEGER,
    common_tags_json TEXT NOT NULL,
    gap_summary_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id, product_id) REFERENCES products(workspace_id, id) ON DELETE RESTRICT
);
"""

MIGRATION_4 = """
CREATE TABLE optimization_plans (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    peer_group_id TEXT,
    status TEXT NOT NULL CHECK(status IN (
        'draft', 'validating', 'needs_revision', 'ready_for_approval',
        'pending_approval', 'approved', 'executing', 'executed',
        'partially_failed', 'rejected', 'superseded'
    )),
    baseline_fingerprint TEXT NOT NULL,
    baseline_captured_at TEXT NOT NULL,
    baseline_content_json TEXT NOT NULL,
    changes_json TEXT NOT NULL,
    validation_json TEXT NOT NULL,
    cost_fen INTEGER,
    min_margin_rate REAL NOT NULL DEFAULT 0.3,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(workspace_id, product_id) REFERENCES products(workspace_id, id) ON DELETE RESTRICT
);
CREATE INDEX optimization_plans_product_idx
ON optimization_plans(workspace_id, product_id, updated_at DESC);

CREATE TABLE generated_asset_tasks (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    plan_id TEXT NOT NULL REFERENCES optimization_plans(id) ON DELETE RESTRICT,
    provider TEXT NOT NULL CHECK(provider = 'dreamina_cli'),
    model_ref TEXT NOT NULL,
    prompt TEXT NOT NULL,
    aspect_ratio TEXT NOT NULL,
    generate_count INTEGER NOT NULL CHECK(generate_count BETWEEN 1 AND 10),
    status TEXT NOT NULL CHECK(status IN ('queued', 'submitted', 'running', 'succeeded', 'failed', 'cancelled')),
    submit_id TEXT,
    output_asset_ids_json TEXT NOT NULL,
    cost_fen INTEGER,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    UNIQUE(workspace_id, submit_id)
);
CREATE INDEX generated_asset_tasks_plan_idx
ON generated_asset_tasks(workspace_id, plan_id, created_at DESC);
"""

MIGRATION_5 = """
CREATE TABLE approvals (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    plan_id TEXT NOT NULL REFERENCES optimization_plans(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected', 'expired', 'consumed')),
    expected_plan_fingerprint TEXT NOT NULL,
    reviewer_note TEXT,
    expires_at TEXT NOT NULL,
    token_digest TEXT,
    token_expires_at TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX approvals_workspace_status_idx
ON approvals(workspace_id, status, created_at DESC);
CREATE UNIQUE INDEX approvals_one_active_plan_idx
ON approvals(workspace_id, plan_id)
WHERE status IN ('pending', 'approved');

CREATE TABLE plan_executions (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    plan_id TEXT NOT NULL REFERENCES optimization_plans(id) ON DELETE RESTRICT,
    approval_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE RESTRICT,
    idempotency_key TEXT NOT NULL,
    baseline_fingerprint TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'verification_unknown')),
    field_results_json TEXT NOT NULL,
    rollback_snapshot_json TEXT NOT NULL,
    post_write_content_json TEXT,
    rollback_of_execution_id TEXT REFERENCES plan_executions(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    UNIQUE(workspace_id, idempotency_key),
    UNIQUE(workspace_id, approval_id)
);
CREATE INDEX plan_executions_workspace_created_idx
ON plan_executions(workspace_id, created_at DESC);
"""

MIGRATION_6 = """
CREATE TABLE patrol_schedules (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    cron_job_id TEXT,
    cron_expression TEXT NOT NULL,
    timezone TEXT NOT NULL,
    enabled INTEGER NOT NULL CHECK(enabled IN (0, 1)),
    last_run_at TEXT,
    next_run_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(workspace_id, store_id),
    FOREIGN KEY(workspace_id, store_id) REFERENCES stores(workspace_id, id) ON DELETE RESTRICT
);

CREATE TABLE patrol_runs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    schedule_id TEXT NOT NULL REFERENCES patrol_schedules(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK(status IN ('queued', 'running', 'succeeded', 'partial', 'failed')),
    diagnoses_created INTEGER NOT NULL DEFAULT 0,
    error_code TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX patrol_runs_schedule_created_idx
ON patrol_runs(workspace_id, schedule_id, created_at DESC);

CREATE TABLE store_experiments (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    plan_id TEXT NOT NULL REFERENCES optimization_plans(id) ON DELETE RESTRICT,
    product_id TEXT NOT NULL,
    metric TEXT NOT NULL CHECK(metric IN ('gmv', 'orders', 'conversion_rate', 'unit_price')),
    status TEXT NOT NULL CHECK(status IN ('draft', 'running', 'completed', 'cancelled')),
    baseline_json TEXT NOT NULL,
    result_json TEXT,
    starts_at TEXT NOT NULL,
    ends_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(workspace_id, plan_id),
    FOREIGN KEY(workspace_id, product_id) REFERENCES products(workspace_id, id) ON DELETE RESTRICT
);
CREATE INDEX store_experiments_product_idx
ON store_experiments(workspace_id, product_id, created_at DESC);
"""

MIGRATION_7 = """
ALTER TABLE optimization_plans
ADD COLUMN target_metric TEXT NOT NULL DEFAULT 'conversion_rate';
ALTER TABLE optimization_plans
ADD COLUMN expected_direction TEXT NOT NULL DEFAULT 'increase';
ALTER TABLE optimization_plans
ADD COLUMN suggested_experiment_days INTEGER NOT NULL DEFAULT 7;
ALTER TABLE optimization_plans
ADD COLUMN stop_condition TEXT NOT NULL DEFAULT '转化或订单连续两天下降且毛利恶化时停止';
ALTER TABLE optimization_plans
ADD COLUMN rollback_point TEXT NOT NULL DEFAULT '恢复执行前已验证线上快照';
ALTER TABLE optimization_plans
ADD COLUMN risk_note TEXT NOT NULL DEFAULT '先验证单一变量，异常时进入回滚审批';
ALTER TABLE optimization_plans
ADD COLUMN source_execution_id TEXT;
ALTER TABLE optimization_plans
ADD COLUMN source_kind TEXT;
CREATE UNIQUE INDEX optimization_plans_source_execution_idx
ON optimization_plans(workspace_id, source_execution_id, source_kind)
WHERE source_execution_id IS NOT NULL;

ALTER TABLE store_experiments
ADD COLUMN variables_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE store_experiments
ADD COLUMN baseline_range_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE store_experiments
ADD COLUMN duration_days INTEGER NOT NULL DEFAULT 7;
ALTER TABLE store_experiments
ADD COLUMN stop_condition TEXT NOT NULL DEFAULT '转化或订单连续两天下降且毛利恶化时停止';
ALTER TABLE store_experiments
ADD COLUMN profit_guard_rate REAL NOT NULL DEFAULT 0.3;
ALTER TABLE store_experiments
ADD COLUMN target_direction TEXT NOT NULL DEFAULT 'increase';
"""

MIGRATION_8 = """
CREATE TABLE owned_assets (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    original_name TEXT NOT NULL,
    mime_type TEXT NOT NULL CHECK(mime_type IN ('image/jpeg', 'image/png', 'image/webp')),
    byte_size INTEGER NOT NULL CHECK(byte_size > 0),
    relative_path TEXT NOT NULL,
    review_status TEXT NOT NULL CHECK(review_status IN ('pending', 'approved', 'rejected')),
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    UNIQUE(workspace_id, sha256)
);
CREATE INDEX owned_assets_workspace_created_idx
ON owned_assets(workspace_id, created_at DESC);

ALTER TABLE generated_asset_tasks
ADD COLUMN reference_asset_ids_json TEXT NOT NULL DEFAULT '[]';
"""

MIGRATION_9 = """
CREATE TABLE scheduled_executions (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    approval_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE RESTRICT,
    plan_id TEXT NOT NULL REFERENCES optimization_plans(id) ON DELETE RESTRICT,
    execute_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'executing', 'succeeded', 'failed', 'cancelled')),
    lease_expires_at TEXT,
    execution_id TEXT REFERENCES plan_executions(id) ON DELETE RESTRICT,
    error_code TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    UNIQUE(workspace_id, approval_id)
);
CREATE INDEX scheduled_executions_due_idx
ON scheduled_executions(workspace_id, status, execute_at);
"""

MIGRATION_10 = """
CREATE TABLE store_metrics (
    workspace_id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    range_from TEXT NOT NULL,
    range_to TEXT NOT NULL,
    timezone TEXT NOT NULL,
    source_range_label TEXT NOT NULL CHECK(source_range_label IN (
        'today', 'yesterday', 'last_7_days', 'last_30_days', 'this_month'
    )),
    gmv_fen INTEGER,
    gmv_change_rate REAL,
    orders INTEGER,
    orders_change_rate REAL,
    verified_amount_fen INTEGER,
    verified_amount_change_rate REAL,
    verified_orders INTEGER,
    verified_orders_change_rate REAL,
    refund_amount_fen INTEGER,
    refund_amount_change_rate REAL,
    visitors INTEGER,
    platform_updated_label TEXT,
    freshness_at TEXT NOT NULL,
    PRIMARY KEY(workspace_id, store_id, range_from, range_to),
    FOREIGN KEY(workspace_id, store_id) REFERENCES stores(workspace_id, id) ON DELETE RESTRICT
);
CREATE INDEX store_metrics_store_range_idx
ON store_metrics(workspace_id, store_id, range_to DESC, freshness_at DESC);
"""

MIGRATION_11 = """
ALTER TABLE peer_samples
ADD COLUMN price_kind TEXT NOT NULL DEFAULT 'unknown'
CHECK(price_kind IN ('exact', 'starting_from', 'range', 'unknown'));
ALTER TABLE peer_samples
ADD COLUMN price_min_fen INTEGER CHECK(price_min_fen IS NULL OR price_min_fen >= 0);
ALTER TABLE peer_samples
ADD COLUMN price_max_fen INTEGER CHECK(price_max_fen IS NULL OR price_max_fen >= 0);

UPDATE peer_samples
SET price_kind = CASE WHEN price_fen IS NULL THEN 'unknown' ELSE 'exact' END;
"""

MIGRATION_12 = """
ALTER TABLE peer_samples
ADD COLUMN price_unit TEXT NOT NULL DEFAULT 'unknown'
CHECK(price_unit IN ('package', 'per_person', 'per_hour', 'unknown'));
ALTER TABLE peer_samples
ADD COLUMN source_published_at TEXT;

UPDATE peer_samples
SET price_unit = CASE WHEN price_kind = 'exact' THEN 'package' ELSE 'unknown' END;
"""

MIGRATION_13 = """
ALTER TABLE generated_asset_tasks
ADD COLUMN output_assets_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE generated_asset_tasks
ADD COLUMN credit_balance_before INTEGER;
ALTER TABLE generated_asset_tasks
ADD COLUMN credit_balance_after INTEGER;
ALTER TABLE generated_asset_tasks
ADD COLUMN credits_consumed INTEGER;
"""

MIGRATION_14 = """
ALTER TABLE patrol_runs ADD COLUMN trace_id TEXT;
ALTER TABLE patrol_runs ADD COLUMN steps_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE patrol_runs ADD COLUMN duration_ms INTEGER;
ALTER TABLE patrol_runs ADD COLUMN model_ref TEXT;
ALTER TABLE patrol_runs ADD COLUMN cost_fen INTEGER NOT NULL DEFAULT 0;
ALTER TABLE patrol_runs ADD COLUMN error_message TEXT;
"""

MIGRATION_15 = """
ALTER TABLE generated_asset_tasks RENAME TO generated_asset_tasks_v14;
DROP INDEX generated_asset_tasks_plan_idx;

CREATE TABLE generated_asset_tasks (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    plan_id TEXT NOT NULL REFERENCES optimization_plans(id) ON DELETE RESTRICT,
    provider TEXT NOT NULL CHECK(provider IN ('dreamina_cli', 'yunwu')),
    model_ref TEXT NOT NULL,
    prompt TEXT NOT NULL,
    aspect_ratio TEXT NOT NULL,
    generate_count INTEGER NOT NULL CHECK(generate_count BETWEEN 1 AND 10),
    status TEXT NOT NULL CHECK(status IN ('queued', 'submitted', 'running', 'succeeded', 'failed', 'cancelled')),
    submit_id TEXT,
    output_asset_ids_json TEXT NOT NULL,
    cost_fen INTEGER,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    reference_asset_ids_json TEXT NOT NULL DEFAULT '[]',
    output_assets_json TEXT NOT NULL DEFAULT '[]',
    credit_balance_before INTEGER,
    credit_balance_after INTEGER,
    credits_consumed INTEGER,
    UNIQUE(workspace_id, submit_id)
);

INSERT INTO generated_asset_tasks(
    id, workspace_id, plan_id, provider, model_ref, prompt, aspect_ratio,
    generate_count, status, submit_id, output_asset_ids_json, cost_fen,
    error_code, error_message, created_at, completed_at,
    reference_asset_ids_json, output_assets_json, credit_balance_before,
    credit_balance_after, credits_consumed
)
SELECT
    id, workspace_id, plan_id, provider, model_ref, prompt, aspect_ratio,
    generate_count, status, submit_id, output_asset_ids_json, cost_fen,
    error_code, error_message, created_at, completed_at,
    reference_asset_ids_json, output_assets_json, credit_balance_before,
    credit_balance_after, credits_consumed
FROM generated_asset_tasks_v14;

DROP TABLE generated_asset_tasks_v14;
CREATE INDEX generated_asset_tasks_plan_idx
ON generated_asset_tasks(workspace_id, plan_id, created_at DESC);
"""

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (1, MIGRATION_1),
    (2, MIGRATION_2),
    (3, MIGRATION_3),
    (4, MIGRATION_4),
    (5, MIGRATION_5),
    (6, MIGRATION_6),
    (7, MIGRATION_7),
    (8, MIGRATION_8),
    (9, MIGRATION_9),
    (10, MIGRATION_10),
    (11, MIGRATION_11),
    (12, MIGRATION_12),
    (13, MIGRATION_13),
    (14, MIGRATION_14),
    (15, MIGRATION_15),
)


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
