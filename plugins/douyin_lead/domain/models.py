"""Typed records returned by Douyin lead repositories."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CollectionJobRecord:
    id: str
    workspace_id: str
    kind: str
    query: dict[str, Any]
    status: str
    cursor: str | None
    external_run_id: str | None
    counts: dict[str, int]
    error_code: str | None
    error_message: str | None
    heartbeat_at: str | None
    lease_owner: str | None
    lease_expires_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class CollectionEventRecord:
    id: str
    workspace_id: str
    collection_job_id: str
    sequence: int
    event_type: str
    event_key: str
    payload: dict[str, Any]
    created_at: str


@dataclass(frozen=True)
class ContentItemRecord:
    id: str
    workspace_id: str
    platform: str
    platform_item_id: str | None
    url: str
    author_id: str | None
    author_label: str | None
    title: str | None
    published_at: str | None
    raw_ref: str | None
    created_at: str


@dataclass(frozen=True)
class CommentRecord:
    id: str
    workspace_id: str
    content_item_id: str
    platform: str
    platform_comment_id: str | None
    author_id: str | None
    author_label: str | None
    text: str
    published_at: str | None
    canonical_hash: str
    raw_ref: str | None
    created_at: str
    author_id_kind: str | None = None
    author_visible_id: str | None = None
    author_profile_url: str | None = None
    like_count: int | None = None


@dataclass(frozen=True)
class LeadRecord:
    id: str
    workspace_id: str
    source_kind: str
    source_id: str
    intent_score: int
    intent_labels: list[str]
    risk_labels: list[str]
    status: str
    rationale: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ReplyDraftRecord:
    id: str
    workspace_id: str
    lead_id: str
    knowledge_refs: list[dict[str, Any]]
    text: str
    text_sha256: str
    model_ref: str
    status: str
    policy_findings: list[str]
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class LiveSessionRecord:
    id: str
    workspace_id: str
    room_url: str
    browser_partition: str
    status: str
    keywords: list[str]
    matched_keywords: list[str]
    duplicate_events_dropped: int
    events_accepted: int
    last_event_at: str | None
    stop_reason: str | None
    started_at: str | None
    ended_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class LiveEventRecord:
    id: str
    workspace_id: str
    live_session_id: str
    event_type: str
    event_key: str
    payload: dict[str, Any]
    observed_at: str


@dataclass(frozen=True)
class MessageRuleRecord:
    id: str
    workspace_id: str
    name: str
    keywords: list[str]
    normalized_keywords: list[str]
    reply_template: str
    version: int
    enabled: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class LeadRuleMatchRecord:
    lead_id: str
    workspace_id: str
    live_event_id: str
    message_rule_id: str
    message_rule_version: int
    rule_snapshot: dict[str, Any]
    matched_keywords: list[str]
    source_text_sha256: str
    created_at: str


@dataclass(frozen=True)
class PublicProfileLookupRecord:
    id: str
    workspace_id: str
    lead_id: str | None
    live_event_id: str | None
    nickname: str
    room_url: str
    source: str
    status: str
    profile_url: str | None
    douyin_id: str | None
    attempt_count: int
    failure_code: str | None
    failure_message: str | None
    claimed_at: str | None
    resolved_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class DirectMessageActionRecord:
    id: str
    workspace_id: str
    lead_id: str
    lookup_id: str
    draft_id: str
    message_rule_id: str
    message_rule_version: int
    local_date: str
    idempotency_key: str
    target_profile_url: str
    target_douyin_id: str
    target_nickname: str
    target_fingerprint: str
    message_sha256: str
    authorization_kind: str
    status: str
    approval_id: str | None
    approval_expires_at: str | None
    dispatch_owner: str | None
    dispatch_token_sha256: str | None
    dispatched_at: str | None
    verification: dict[str, Any] | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class DirectMessageAutomationPolicyRecord:
    workspace_id: str
    mode: str
    daily_cap: int
    enabled_rule_ids: list[str]
    circuit_breaker_open: bool
    circuit_breaker_reason: str | None
    explicitly_enabled_at: str | None
    updated_at: str


@dataclass(frozen=True)
class ReplyActionRecord:
    id: str
    workspace_id: str
    draft_id: str
    action_id: str
    task_id: str
    run_id: str
    approval_id: str | None
    approval_expires_at: str | None
    idempotency_key: str
    target_url: str
    target_comment_id: str | None
    target_author_id: str | None
    target_text_sha256: str
    reply_sha256: str
    target_fingerprint: str
    status: str
    dispatch_owner: str | None
    snapshot_version: str | None
    verification: dict[str, Any] | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class AuditEventRecord:
    id: str
    workspace_id: str
    actor: str
    action: str
    target: str
    result: str
    payload: dict[str, Any]
    created_at: str


@dataclass(frozen=True)
class AnalysisRunRecord:
    id: str
    workspace_id: str
    collection_job_id: str
    status: str
    model_ref: str
    taxonomy_version: str
    prompt_version: str
    trigger_kind: str
    comparison_key: str
    eligible_for_trend: bool
    input_count: int
    analyzed_count: int
    failed_count: int
    error_code: str | None
    error_message: str | None
    started_at: str | None
    completed_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class CommentInsightRecord:
    id: str
    workspace_id: str
    analysis_run_id: str
    comment_id: str
    demand_type: str
    intent_score: int
    is_real_demand: bool
    confidence: float
    evidence_spans: list[str]
    rationale: str
    intent_labels: list[str]
    risk_labels: list[str]
    model_ref: str
    created_at: str


@dataclass(frozen=True)
class InsightReviewRecord:
    id: str
    workspace_id: str
    comment_insight_id: str
    reviewer: str
    previous: dict[str, Any]
    next: dict[str, Any]
    note: str
    created_at: str


@dataclass(frozen=True)
class ReportExportTemplateRecord:
    id: str
    workspace_id: str
    name: str
    sheet_names: list[str]
    field_keys: list[str]
    privacy: dict[str, Any]
    is_default: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ReportExportRecord:
    id: str
    workspace_id: str
    status: str
    collection_job_ids: list[str]
    analysis_run_ids: list[str]
    sheet_names: list[str]
    field_keys: list[str]
    counts: dict[str, Any]
    include_partial_analysis: bool
    filename: str
    relative_path: str | None
    byte_size: int | None
    sha256: str | None
    error_code: str | None
    error_message: str | None
    created_at: str
    updated_at: str
    completed_at: str | None


@dataclass(frozen=True)
class BenchmarkAccountRecord:
    id: str
    workspace_id: str
    platform: str
    platform_account_id: str | None
    profile_url: str
    display_name: str | None
    research_status: str
    last_error_code: str | None
    last_error_message: str | None
    created_at: str
    updated_at: str
    archived_at: str | None = None


@dataclass(frozen=True)
class BenchmarkSnapshotRecord:
    id: str
    workspace_id: str
    benchmark_account_id: str
    status: str
    source: str
    capability_code: str | None
    follower_count: int | None
    following_count: int | None
    total_favorited: int | None
    aweme_count: int | None
    works_collected: int
    comments_collected: int
    coverage: dict[str, Any]
    summary: dict[str, Any]
    data_as_of: str | None
    error_code: str | None
    error_message: str | None
    started_at: str | None
    completed_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class BenchmarkItemSnapshotRecord:
    id: str
    workspace_id: str
    benchmark_snapshot_id: str
    content_item_id: str | None
    platform_item_id: str | None
    title: str | None
    url: str | None
    digg_count: int | None
    comment_count: int | None
    share_count: int | None
    collect_count: int | None
    play_count: int | None
    cover_url: str | None
    download_url: str | None
    is_viral: bool
    viral_reason: str | None
    source: str | None
    data_as_of: str | None
    published_at: str | None
    raw_ref: str | None
    created_at: str


@dataclass(frozen=True)
class DemandClusterRecord:
    id: str
    workspace_id: str
    analysis_run_id: str
    cluster_key: str
    name: str
    summary: str
    support_count: int
    support_rate: float
    average_confidence: float
    risk_distribution: dict[str, int]
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class DemandClusterMemberRecord:
    workspace_id: str
    demand_cluster_id: str
    comment_insight_id: str
    member_weight: float
    created_at: str


@dataclass(frozen=True)
class ResearchProjectRecord:
    id: str
    workspace_id: str
    name: str
    industry: str
    target_audience: str
    keywords: list[str]
    excluded_keywords: list[str]
    source_kinds: list[str]
    works_limit: int
    comments_per_work: int
    created_at: str
    updated_at: str
    archived_at: str | None = None


@dataclass(frozen=True)
class DemandAiBriefRecord:
    id: str
    workspace_id: str
    analysis_run_id: str
    status: str
    model_ref: str | None
    prompt_version: str
    payload: dict[str, Any]
    error_message: str | None
    stale: bool
    created_at: str
    updated_at: str
