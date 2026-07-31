"""SQLite schema migrations for the isolated Douyin lead business store."""

from __future__ import annotations

import sqlite3


MIGRATION_1 = """
CREATE TABLE collection_jobs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('keyword_search', 'video_comments', 'live_room')),
    query_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('draft', 'queued', 'running', 'paused', 'completed', 'failed', 'cancelled')
    ),
    cursor TEXT,
    external_run_id TEXT,
    counts_json TEXT NOT NULL,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX collection_jobs_workspace_updated_idx
    ON collection_jobs(workspace_id, updated_at DESC);

CREATE TABLE content_items (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    platform_item_id TEXT,
    url TEXT NOT NULL,
    author_id TEXT,
    title TEXT,
    published_at TEXT,
    raw_ref TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(workspace_id, platform, platform_item_id),
    UNIQUE(workspace_id, url)
);

CREATE TABLE comments (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    content_item_id TEXT NOT NULL REFERENCES content_items(id) ON DELETE RESTRICT,
    platform TEXT NOT NULL,
    platform_comment_id TEXT,
    author_id TEXT,
    text TEXT NOT NULL,
    published_at TEXT,
    canonical_hash TEXT NOT NULL,
    raw_ref TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(workspace_id, platform, platform_comment_id),
    UNIQUE(workspace_id, canonical_hash)
);
CREATE INDEX comments_content_published_idx
    ON comments(content_item_id, published_at DESC);

CREATE TABLE live_sessions (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    room_url TEXT NOT NULL,
    browser_partition TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('created', 'watching', 'stopped', 'failed')),
    started_at TEXT,
    ended_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE live_events (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    live_session_id TEXT NOT NULL REFERENCES live_sessions(id) ON DELETE RESTRICT,
    event_type TEXT NOT NULL,
    event_key TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    UNIQUE(workspace_id, event_key)
);
CREATE INDEX live_events_session_observed_idx
    ON live_events(live_session_id, observed_at);

CREATE TABLE leads (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    source_kind TEXT NOT NULL CHECK (source_kind IN ('comment', 'live_event')),
    source_id TEXT NOT NULL,
    intent_score INTEGER NOT NULL CHECK (intent_score BETWEEN 0 AND 100),
    intent_labels_json TEXT NOT NULL,
    risk_labels_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('candidate', 'qualified', 'dismissed')),
    rationale TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(workspace_id, source_kind, source_id)
);

CREATE TABLE reply_drafts (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    lead_id TEXT NOT NULL REFERENCES leads(id) ON DELETE RESTRICT,
    knowledge_refs_json TEXT NOT NULL,
    text TEXT NOT NULL,
    text_sha256 TEXT NOT NULL,
    model_ref TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('generated', 'needs_review', 'approved', 'rejected', 'superseded')
    ),
    policy_findings_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE reply_actions (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    draft_id TEXT NOT NULL REFERENCES reply_drafts(id) ON DELETE RESTRICT,
    action_id TEXT NOT NULL,
    approval_id TEXT,
    approval_expires_at TEXT,
    idempotency_key TEXT NOT NULL,
    target_url TEXT NOT NULL,
    target_fingerprint TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN (
            'pending_approval', 'approved', 'target_verified', 'dispatched',
            'verified', 'verification_failed', 'unknown'
        )
    ),
    verification_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(workspace_id, action_id),
    UNIQUE(workspace_id, idempotency_key)
);

CREATE TABLE audit_events (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    result TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX audit_events_target_created_idx
    ON audit_events(workspace_id, target, created_at);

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
ALTER TABLE collection_jobs ADD COLUMN heartbeat_at TEXT;
ALTER TABLE collection_jobs ADD COLUMN lease_owner TEXT;
ALTER TABLE collection_jobs ADD COLUMN lease_expires_at TEXT;
CREATE INDEX collection_jobs_status_lease_idx
    ON collection_jobs(status, lease_expires_at);
CREATE UNIQUE INDEX collection_jobs_external_run_idx
    ON collection_jobs(external_run_id)
    WHERE external_run_id IS NOT NULL;

CREATE TABLE collection_events (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    collection_job_id TEXT NOT NULL REFERENCES collection_jobs(id) ON DELETE RESTRICT,
    sequence INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    event_key TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(workspace_id, collection_job_id, event_key),
    UNIQUE(collection_job_id, sequence)
);
CREATE INDEX collection_events_job_sequence_idx
    ON collection_events(collection_job_id, sequence);

CREATE TRIGGER collection_events_no_update
BEFORE UPDATE ON collection_events
BEGIN
    SELECT RAISE(ABORT, 'collection_events are append-only');
END;

CREATE TRIGGER collection_events_no_delete
BEFORE DELETE ON collection_events
BEGIN
    SELECT RAISE(ABORT, 'collection_events are append-only');
END;
"""


MIGRATION_3 = """
ALTER TABLE content_items ADD COLUMN author_label TEXT;
ALTER TABLE comments ADD COLUMN author_label TEXT;
"""


MIGRATION_4 = """
ALTER TABLE live_sessions ADD COLUMN keywords_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE live_sessions ADD COLUMN matched_keywords_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE live_sessions ADD COLUMN duplicate_events_dropped INTEGER NOT NULL DEFAULT 0;
ALTER TABLE live_sessions ADD COLUMN events_accepted INTEGER NOT NULL DEFAULT 0;
ALTER TABLE live_sessions ADD COLUMN last_event_at TEXT;
ALTER TABLE live_sessions ADD COLUMN stop_reason TEXT;
"""


MIGRATION_5 = """
ALTER TABLE reply_actions ADD COLUMN task_id TEXT NOT NULL DEFAULT '';
ALTER TABLE reply_actions ADD COLUMN run_id TEXT NOT NULL DEFAULT '';
ALTER TABLE reply_actions ADD COLUMN target_comment_id TEXT;
ALTER TABLE reply_actions ADD COLUMN target_author_id TEXT;
ALTER TABLE reply_actions ADD COLUMN target_text_sha256 TEXT NOT NULL DEFAULT '';
ALTER TABLE reply_actions ADD COLUMN reply_sha256 TEXT NOT NULL DEFAULT '';
ALTER TABLE reply_actions ADD COLUMN dispatch_owner TEXT;
ALTER TABLE reply_actions ADD COLUMN snapshot_version TEXT;
CREATE UNIQUE INDEX reply_actions_draft_idx
    ON reply_actions(workspace_id, draft_id);
CREATE INDEX reply_actions_status_updated_idx
    ON reply_actions(workspace_id, status, updated_at DESC);
"""


MIGRATION_6 = """
CREATE TABLE collection_job_content_items (
    collection_job_id TEXT NOT NULL REFERENCES collection_jobs(id) ON DELETE RESTRICT,
    workspace_id TEXT NOT NULL,
    content_item_id TEXT NOT NULL REFERENCES content_items(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL,
    PRIMARY KEY(collection_job_id, content_item_id)
);
CREATE INDEX collection_job_content_items_workspace_idx
    ON collection_job_content_items(workspace_id, collection_job_id, created_at);

CREATE TABLE collection_job_comments (
    collection_job_id TEXT NOT NULL REFERENCES collection_jobs(id) ON DELETE RESTRICT,
    workspace_id TEXT NOT NULL,
    comment_id TEXT NOT NULL REFERENCES comments(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL,
    PRIMARY KEY(collection_job_id, comment_id)
);
CREATE INDEX collection_job_comments_workspace_idx
    ON collection_job_comments(workspace_id, collection_job_id, created_at);

INSERT OR IGNORE INTO collection_job_content_items(
    collection_job_id, workspace_id, content_item_id, created_at
)
SELECT collection_jobs.id, content_items.workspace_id, content_items.id, content_items.created_at
FROM content_items
JOIN collection_jobs
  ON collection_jobs.workspace_id = content_items.workspace_id
 AND collection_jobs.id = substr(content_items.raw_ref, 1, instr(content_items.raw_ref, '/') - 1)
WHERE content_items.raw_ref IS NOT NULL AND instr(content_items.raw_ref, '/') > 1;

INSERT OR IGNORE INTO collection_job_comments(
    collection_job_id, workspace_id, comment_id, created_at
)
SELECT collection_jobs.id, comments.workspace_id, comments.id, comments.created_at
FROM comments
JOIN collection_jobs
  ON collection_jobs.workspace_id = comments.workspace_id
 AND collection_jobs.id = substr(comments.raw_ref, 1, instr(comments.raw_ref, '/') - 1)
WHERE comments.raw_ref IS NOT NULL AND instr(comments.raw_ref, '/') > 1;
"""


MIGRATION_7 = """
PRAGMA writable_schema = ON;
UPDATE sqlite_schema
SET sql = replace(
    sql,
    'kind IN (''keyword_search'', ''live_room'')',
    'kind IN (''keyword_search'', ''video_comments'', ''live_room'')'
)
WHERE type = 'table' AND name = 'collection_jobs';
PRAGMA writable_schema = OFF;
"""



MIGRATION_8 = """
CREATE TABLE analysis_runs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    collection_job_id TEXT NOT NULL REFERENCES collection_jobs(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (
        status IN ('queued', 'running', 'completed', 'partial', 'failed', 'cancelled')
    ),
    model_ref TEXT NOT NULL,
    taxonomy_version TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    trigger_kind TEXT NOT NULL CHECK (
        trigger_kind IN ('after_collection', 'manual', 'reanalysis')
    ),
    comparison_key TEXT NOT NULL,
    eligible_for_trend INTEGER NOT NULL DEFAULT 0,
    input_count INTEGER NOT NULL DEFAULT 0,
    analyzed_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    error_code TEXT,
    error_message TEXT,
    started_at TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX analysis_runs_workspace_job_idx
    ON analysis_runs(workspace_id, collection_job_id, created_at DESC);
CREATE INDEX analysis_runs_workspace_status_idx
    ON analysis_runs(workspace_id, status, updated_at DESC);

CREATE TABLE comment_insights (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    analysis_run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE RESTRICT,
    comment_id TEXT NOT NULL REFERENCES comments(id) ON DELETE RESTRICT,
    demand_type TEXT NOT NULL,
    intent_score INTEGER NOT NULL CHECK (intent_score BETWEEN 0 AND 100),
    is_real_demand INTEGER NOT NULL CHECK (is_real_demand IN (0, 1)),
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    evidence_spans_json TEXT NOT NULL,
    rationale TEXT NOT NULL,
    intent_labels_json TEXT NOT NULL,
    risk_labels_json TEXT NOT NULL,
    model_ref TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(analysis_run_id, comment_id)
);
CREATE INDEX comment_insights_workspace_run_idx
    ON comment_insights(workspace_id, analysis_run_id, created_at DESC);
CREATE INDEX comment_insights_workspace_comment_idx
    ON comment_insights(workspace_id, comment_id, created_at DESC);

CREATE TABLE insight_reviews (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    comment_insight_id TEXT NOT NULL REFERENCES comment_insights(id) ON DELETE RESTRICT,
    reviewer TEXT NOT NULL,
    previous_json TEXT NOT NULL,
    next_json TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX insight_reviews_insight_created_idx
    ON insight_reviews(comment_insight_id, created_at DESC);

CREATE TRIGGER insight_reviews_no_update
BEFORE UPDATE ON insight_reviews
BEGIN
    SELECT RAISE(ABORT, 'insight_reviews are append-only');
END;

CREATE TRIGGER insight_reviews_no_delete
BEFORE DELETE ON insight_reviews
BEGIN
    SELECT RAISE(ABORT, 'insight_reviews are append-only');
END;
"""



MIGRATION_9 = """
CREATE TABLE report_export_templates (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    name TEXT NOT NULL,
    sheet_names_json TEXT NOT NULL,
    field_keys_json TEXT NOT NULL,
    privacy_json TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(workspace_id, name)
);
CREATE INDEX report_export_templates_workspace_idx
    ON report_export_templates(workspace_id, updated_at DESC);

CREATE TABLE report_exports (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('previewed', 'queued', 'running', 'completed', 'failed', 'cancelled')
    ),
    collection_job_ids_json TEXT NOT NULL,
    analysis_run_ids_json TEXT NOT NULL,
    sheet_names_json TEXT NOT NULL,
    field_keys_json TEXT NOT NULL,
    counts_json TEXT NOT NULL,
    include_partial_analysis INTEGER NOT NULL DEFAULT 0,
    filename TEXT NOT NULL,
    relative_path TEXT,
    byte_size INTEGER,
    sha256 TEXT,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX report_exports_workspace_created_idx
    ON report_exports(workspace_id, created_at DESC);
"""



MIGRATION_10 = """
CREATE TABLE benchmark_accounts (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    platform_account_id TEXT,
    profile_url TEXT NOT NULL,
    display_name TEXT,
    research_status TEXT NOT NULL CHECK (
        research_status IN (
            'ready', 'queued', 'running', 'completed', 'partial', 'failed', 'unsupported'
        )
    ),
    last_error_code TEXT,
    last_error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(workspace_id, profile_url)
);
CREATE INDEX benchmark_accounts_workspace_updated_idx
    ON benchmark_accounts(workspace_id, updated_at DESC);

CREATE TABLE benchmark_snapshots (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    benchmark_account_id TEXT NOT NULL REFERENCES benchmark_accounts(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (
        status IN ('queued', 'running', 'completed', 'partial', 'failed', 'unsupported')
    ),
    source TEXT NOT NULL,
    capability_code TEXT,
    follower_count INTEGER,
    following_count INTEGER,
    total_favorited INTEGER,
    aweme_count INTEGER,
    works_collected INTEGER NOT NULL DEFAULT 0,
    comments_collected INTEGER NOT NULL DEFAULT 0,
    coverage_json TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    data_as_of TEXT,
    error_code TEXT,
    error_message TEXT,
    started_at TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX benchmark_snapshots_account_created_idx
    ON benchmark_snapshots(benchmark_account_id, created_at DESC);

CREATE TABLE benchmark_item_snapshots (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    benchmark_snapshot_id TEXT NOT NULL REFERENCES benchmark_snapshots(id) ON DELETE RESTRICT,
    content_item_id TEXT REFERENCES content_items(id) ON DELETE RESTRICT,
    platform_item_id TEXT,
    title TEXT,
    url TEXT,
    digg_count INTEGER,
    comment_count INTEGER,
    share_count INTEGER,
    collect_count INTEGER,
    published_at TEXT,
    raw_ref TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX benchmark_item_snapshots_snapshot_idx
    ON benchmark_item_snapshots(benchmark_snapshot_id, created_at DESC);
"""


MIGRATION_11 = """
CREATE TABLE demand_clusters (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    analysis_run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE RESTRICT,
    cluster_key TEXT NOT NULL,
    name TEXT NOT NULL,
    summary TEXT NOT NULL,
    support_count INTEGER NOT NULL CHECK (support_count >= 0),
    support_rate REAL NOT NULL CHECK (support_rate >= 0 AND support_rate <= 1),
    average_confidence REAL NOT NULL CHECK (
        average_confidence >= 0 AND average_confidence <= 1
    ),
    risk_distribution_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(analysis_run_id, cluster_key)
);
CREATE INDEX demand_clusters_workspace_run_idx
    ON demand_clusters(workspace_id, analysis_run_id, support_count DESC);

CREATE TABLE demand_cluster_members (
    workspace_id TEXT NOT NULL,
    demand_cluster_id TEXT NOT NULL REFERENCES demand_clusters(id) ON DELETE RESTRICT,
    comment_insight_id TEXT NOT NULL REFERENCES comment_insights(id) ON DELETE RESTRICT,
    member_weight REAL NOT NULL CHECK (member_weight >= 0 AND member_weight <= 1),
    created_at TEXT NOT NULL,
    PRIMARY KEY(demand_cluster_id, comment_insight_id)
);
CREATE INDEX demand_cluster_members_insight_idx
    ON demand_cluster_members(workspace_id, comment_insight_id);
"""


MIGRATION_12 = """
CREATE TABLE message_rules (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    name TEXT NOT NULL,
    keywords_json TEXT NOT NULL,
    normalized_keywords_json TEXT NOT NULL,
    reply_template TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(workspace_id, name)
);
CREATE INDEX message_rules_workspace_enabled_idx
    ON message_rules(workspace_id, enabled, updated_at DESC);

CREATE TABLE lead_rule_matches (
    lead_id TEXT PRIMARY KEY REFERENCES leads(id) ON DELETE RESTRICT,
    workspace_id TEXT NOT NULL,
    live_event_id TEXT NOT NULL REFERENCES live_events(id) ON DELETE RESTRICT,
    message_rule_id TEXT NOT NULL REFERENCES message_rules(id) ON DELETE RESTRICT,
    message_rule_version INTEGER NOT NULL CHECK (message_rule_version >= 1),
    rule_snapshot_json TEXT NOT NULL,
    matched_keywords_json TEXT NOT NULL,
    source_text_sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(workspace_id, live_event_id)
);
CREATE INDEX lead_rule_matches_workspace_rule_idx
    ON lead_rule_matches(workspace_id, message_rule_id, created_at DESC);

CREATE TABLE IF NOT EXISTS native_profile_lookups (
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
DROP INDEX IF EXISTS native_profile_lookups_workspace_created_idx;
ALTER TABLE native_profile_lookups RENAME TO native_profile_lookups_legacy;

CREATE TABLE native_profile_lookups (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    lead_id TEXT,
    live_event_id TEXT,
    nickname TEXT NOT NULL,
    room_url TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN (
            'queued', 'resolving', 'verified', 'ambiguous',
            'not_found', 'blocked', 'failed'
        )
    ),
    profile_url TEXT,
    douyin_id TEXT,
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    failure_code TEXT,
    failure_message TEXT,
    claimed_at TEXT,
    resolved_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (
        status != 'verified'
        OR (profile_url IS NOT NULL AND douyin_id IS NOT NULL)
    )
);
INSERT INTO native_profile_lookups(
    id, workspace_id, nickname, room_url, source, status,
    profile_url, douyin_id, attempt_count, resolved_at, created_at, updated_at
)
SELECT
    id, workspace_id, nickname, room_url, source, status,
    profile_url, douyin_id, 0,
    CASE WHEN status = 'verified' THEN updated_at ELSE NULL END,
    created_at, updated_at
FROM native_profile_lookups_legacy;
DROP TABLE native_profile_lookups_legacy;
CREATE INDEX native_profile_lookups_workspace_created_idx
    ON native_profile_lookups(workspace_id, created_at DESC);
CREATE INDEX native_profile_lookups_workspace_status_idx
    ON native_profile_lookups(workspace_id, status, updated_at);
CREATE UNIQUE INDEX native_profile_lookups_lead_idx
    ON native_profile_lookups(workspace_id, lead_id)
    WHERE lead_id IS NOT NULL;

CREATE TABLE direct_message_actions (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    lead_id TEXT NOT NULL REFERENCES leads(id) ON DELETE RESTRICT,
    lookup_id TEXT NOT NULL REFERENCES native_profile_lookups(id) ON DELETE RESTRICT,
    draft_id TEXT NOT NULL REFERENCES reply_drafts(id) ON DELETE RESTRICT,
    message_rule_id TEXT NOT NULL REFERENCES message_rules(id) ON DELETE RESTRICT,
    message_rule_version INTEGER NOT NULL CHECK (message_rule_version >= 1),
    local_date TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    target_profile_url TEXT NOT NULL,
    target_douyin_id TEXT NOT NULL,
    target_nickname TEXT NOT NULL,
    target_fingerprint TEXT NOT NULL,
    message_sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN (
            'pending_approval', 'approved', 'target_verified', 'dispatched',
            'verified', 'verification_failed', 'unknown', 'blocked'
        )
    ),
    approval_id TEXT,
    approval_expires_at TEXT,
    dispatch_owner TEXT,
    dispatch_token_sha256 TEXT,
    dispatched_at TEXT,
    verification_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(workspace_id, idempotency_key)
);
CREATE INDEX direct_message_actions_workspace_status_idx
    ON direct_message_actions(workspace_id, status, updated_at DESC);
CREATE INDEX direct_message_actions_lead_idx
    ON direct_message_actions(workspace_id, lead_id, created_at DESC);

CREATE TABLE direct_message_automation_policies (
    workspace_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL DEFAULT 'manual' CHECK (mode IN ('manual', 'automatic')),
    daily_cap INTEGER NOT NULL DEFAULT 10 CHECK (daily_cap BETWEEN 1 AND 200),
    enabled_rule_ids_json TEXT NOT NULL DEFAULT '[]',
    circuit_breaker_open INTEGER NOT NULL DEFAULT 0 CHECK (
        circuit_breaker_open IN (0, 1)
    ),
    circuit_breaker_reason TEXT,
    explicitly_enabled_at TEXT,
    updated_at TEXT NOT NULL
);
"""


MIGRATION_13 = """
ALTER TABLE comments ADD COLUMN author_id_kind TEXT;
ALTER TABLE comments ADD COLUMN author_visible_id TEXT;
ALTER TABLE comments ADD COLUMN author_profile_url TEXT;
ALTER TABLE comments ADD COLUMN like_count INTEGER;
CREATE INDEX comments_workspace_visible_author_idx
    ON comments(workspace_id, author_visible_id)
    WHERE author_visible_id IS NOT NULL;
"""


MIGRATION_14 = """
ALTER TABLE direct_message_actions
    ADD COLUMN authorization_kind TEXT NOT NULL DEFAULT 'manual'
    CHECK (authorization_kind IN ('manual', 'automatic'));
CREATE INDEX direct_message_actions_workspace_automation_idx
    ON direct_message_actions(workspace_id, authorization_kind, local_date, status);
"""


MIGRATION_15 = """
ALTER TABLE benchmark_item_snapshots ADD COLUMN play_count INTEGER;
ALTER TABLE benchmark_item_snapshots ADD COLUMN download_url TEXT;
ALTER TABLE benchmark_item_snapshots ADD COLUMN is_viral INTEGER NOT NULL DEFAULT 0;
ALTER TABLE benchmark_item_snapshots ADD COLUMN viral_reason TEXT;
ALTER TABLE benchmark_item_snapshots ADD COLUMN source TEXT;
ALTER TABLE benchmark_item_snapshots ADD COLUMN data_as_of TEXT;
"""


MIGRATION_16 = """
ALTER TABLE benchmark_accounts ADD COLUMN archived_at TEXT;
CREATE INDEX benchmark_accounts_workspace_archived_updated_idx
    ON benchmark_accounts(workspace_id, archived_at, updated_at DESC);
"""


MIGRATION_17 = """
ALTER TABLE benchmark_item_snapshots ADD COLUMN cover_url TEXT;
"""


MIGRATION_18 = """
CREATE TABLE research_projects (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    name TEXT NOT NULL,
    industry TEXT NOT NULL DEFAULT '',
    target_audience TEXT NOT NULL DEFAULT '',
    keywords_json TEXT NOT NULL,
    excluded_keywords_json TEXT NOT NULL,
    source_kinds_json TEXT NOT NULL,
    works_limit INTEGER NOT NULL CHECK (works_limit BETWEEN 1 AND 100),
    comments_per_work INTEGER NOT NULL CHECK (comments_per_work BETWEEN 1 AND 1000),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived_at TEXT,
    UNIQUE(workspace_id, name)
);
CREATE INDEX research_projects_workspace_updated_idx
    ON research_projects(workspace_id, archived_at, updated_at DESC);

CREATE TABLE demand_ai_briefs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    analysis_run_id TEXT NOT NULL REFERENCES analysis_runs(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (status IN ('generated', 'unavailable', 'failed')),
    model_ref TEXT,
    prompt_version TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    error_message TEXT,
    stale INTEGER NOT NULL DEFAULT 0 CHECK (stale IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(workspace_id, analysis_run_id)
);
CREATE INDEX demand_ai_briefs_workspace_run_idx
    ON demand_ai_briefs(workspace_id, analysis_run_id, updated_at DESC);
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
    (16, MIGRATION_16),
    (17, MIGRATION_17),
    (18, MIGRATION_18),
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
        if version == 15:
            # Desktop can start several profile-specific backends together. Read
            # the migration state after taking SQLite's write lock so two
            # processes cannot both try to add the same columns.
            conn.execute("BEGIN IMMEDIATE")
            try:
                already_applied = conn.execute(
                    "SELECT 1 FROM schema_migrations WHERE version = ?", (version,)
                ).fetchone()
                if already_applied is None:
                    table_exists = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'benchmark_item_snapshots'"
                    ).fetchone()
                    if table_exists is not None:
                        columns = {
                            row[1] for row in conn.execute("PRAGMA table_info(benchmark_item_snapshots)")
                        }
                        for statement, column in (
                            ("ALTER TABLE benchmark_item_snapshots ADD COLUMN play_count INTEGER", "play_count"),
                            ("ALTER TABLE benchmark_item_snapshots ADD COLUMN download_url TEXT", "download_url"),
                            ("ALTER TABLE benchmark_item_snapshots ADD COLUMN is_viral INTEGER NOT NULL DEFAULT 0", "is_viral"),
                            ("ALTER TABLE benchmark_item_snapshots ADD COLUMN viral_reason TEXT", "viral_reason"),
                            ("ALTER TABLE benchmark_item_snapshots ADD COLUMN source TEXT", "source"),
                            ("ALTER TABLE benchmark_item_snapshots ADD COLUMN data_as_of TEXT", "data_as_of"),
                        ):
                            if column not in columns:
                                conn.execute(statement)
                    conn.execute(
                        "INSERT INTO schema_migrations(version, applied_at) VALUES (?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))",
                        (version,),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            continue
        if version in {16, 17}:
            table = "benchmark_accounts" if version == 16 else "benchmark_item_snapshots"
            column = "archived_at" if version == 16 else "cover_url"
            statement = (
                "ALTER TABLE benchmark_accounts ADD COLUMN archived_at TEXT"
                if version == 16
                else "ALTER TABLE benchmark_item_snapshots ADD COLUMN cover_url TEXT"
            )
            conn.execute("BEGIN IMMEDIATE")
            try:
                already_applied = conn.execute(
                    "SELECT 1 FROM schema_migrations WHERE version = ?", (version,)
                ).fetchone()
                if already_applied is None:
                    table_exists = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
                    ).fetchone()
                    columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")} if table_exists else set()
                    if table_exists and column not in columns:
                        conn.execute(statement)
                    if version == 16 and table_exists:
                        conn.execute(
                            "CREATE INDEX IF NOT EXISTS benchmark_accounts_workspace_archived_updated_idx "
                            "ON benchmark_accounts(workspace_id, archived_at, updated_at DESC)"
                        )
                    conn.execute(
                        "INSERT INTO schema_migrations(version, applied_at) VALUES (?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))",
                        (version,),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            continue
        try:
            conn.executescript(
                "BEGIN IMMEDIATE;\n"
                + sql
                + f"\nINSERT INTO schema_migrations(version, applied_at) "
                + f"VALUES ({version}, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));\n"
                + "COMMIT;"
            )
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
