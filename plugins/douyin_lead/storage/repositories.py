"""Small repositories with explicit idempotency and compare-and-set writes."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, List

from plugins.douyin_lead.domain.models import (
    AnalysisRunRecord,
    AuditEventRecord,
    BenchmarkAccountRecord,
    BenchmarkItemSnapshotRecord,
    BenchmarkSnapshotRecord,
    CollectionEventRecord,
    CollectionJobRecord,
    CommentInsightRecord,
    CommentRecord,
    ContentItemRecord,
    DemandClusterMemberRecord,
    DemandClusterRecord,
    DemandAiBriefRecord,
    DirectMessageActionRecord,
    DirectMessageAutomationPolicyRecord,
    InsightReviewRecord,
    LeadRecord,
    LeadRuleMatchRecord,
    LiveEventRecord,
    LiveSessionRecord,
    MessageRuleRecord,
    PublicProfileLookupRecord,
    ReplyActionRecord,
    ReplyDraftRecord,
    ResearchProjectRecord,
    ReportExportRecord,
    ReportExportTemplateRecord,
)
from plugins.douyin_lead.domain.state_machine import (
    InvalidStateTransition,
    require_collection_job_transition,
    require_direct_message_action_transition,
    require_reply_action_transition,
    require_reply_draft_transition,
)

from .database import DouyinLeadDatabase


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _collection_job(row: sqlite3.Row) -> CollectionJobRecord:
    counts = json.loads(row["counts_json"])
    counts.setdefault("works_duplicate", 0)
    return CollectionJobRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        kind=row["kind"],
        query=json.loads(row["query_json"]),
        status=row["status"],
        cursor=row["cursor"],
        external_run_id=row["external_run_id"],
        counts=counts,
        error_code=row["error_code"],
        error_message=row["error_message"],
        heartbeat_at=row["heartbeat_at"],
        lease_owner=row["lease_owner"],
        lease_expires_at=row["lease_expires_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _content_item(row: sqlite3.Row) -> ContentItemRecord:
    return ContentItemRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        platform=row["platform"],
        platform_item_id=row["platform_item_id"],
        url=row["url"],
        author_id=row["author_id"],
        author_label=row["author_label"],
        title=row["title"],
        published_at=row["published_at"],
        raw_ref=row["raw_ref"],
        created_at=row["created_at"],
    )


def _collection_event(row: sqlite3.Row) -> CollectionEventRecord:
    return CollectionEventRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        collection_job_id=row["collection_job_id"],
        sequence=row["sequence"],
        event_type=row["event_type"],
        event_key=row["event_key"],
        payload=json.loads(row["payload_json"]),
        created_at=row["created_at"],
    )


def _comment(row: sqlite3.Row) -> CommentRecord:
    return CommentRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        content_item_id=row["content_item_id"],
        platform=row["platform"],
        platform_comment_id=row["platform_comment_id"],
        author_id=row["author_id"],
        author_label=row["author_label"],
        author_id_kind=row["author_id_kind"],
        author_visible_id=row["author_visible_id"],
        author_profile_url=row["author_profile_url"],
        like_count=row["like_count"],
        text=row["text"],
        published_at=row["published_at"],
        canonical_hash=row["canonical_hash"],
        raw_ref=row["raw_ref"],
        created_at=row["created_at"],
    )


def _lead(row: sqlite3.Row) -> LeadRecord:
    return LeadRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        source_kind=row["source_kind"],
        source_id=row["source_id"],
        intent_score=row["intent_score"],
        intent_labels=json.loads(row["intent_labels_json"]),
        risk_labels=json.loads(row["risk_labels_json"]),
        status=row["status"],
        rationale=row["rationale"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _joined_content_item(row: sqlite3.Row) -> ContentItemRecord:
    return ContentItemRecord(
        id=row["evidence_content_id"],
        workspace_id=row["evidence_content_workspace_id"],
        platform=row["evidence_content_platform"],
        platform_item_id=row["evidence_content_platform_item_id"],
        url=row["evidence_content_url"],
        author_id=row["evidence_content_author_id"],
        author_label=row["evidence_content_author_label"],
        title=row["evidence_content_title"],
        published_at=row["evidence_content_published_at"],
        raw_ref=row["evidence_content_raw_ref"],
        created_at=row["evidence_content_created_at"],
    )


def _joined_comment(row: sqlite3.Row) -> CommentRecord:
    return CommentRecord(
        id=row["evidence_comment_id"],
        workspace_id=row["evidence_comment_workspace_id"],
        content_item_id=row["evidence_comment_content_item_id"],
        platform=row["evidence_comment_platform"],
        platform_comment_id=row["evidence_comment_platform_comment_id"],
        author_id=row["evidence_comment_author_id"],
        author_label=row["evidence_comment_author_label"],
        author_id_kind=row["evidence_comment_author_id_kind"],
        author_visible_id=row["evidence_comment_author_visible_id"],
        author_profile_url=row["evidence_comment_author_profile_url"],
        like_count=row["evidence_comment_like_count"],
        text=row["evidence_comment_text"],
        published_at=row["evidence_comment_published_at"],
        canonical_hash=row["evidence_comment_canonical_hash"],
        raw_ref=row["evidence_comment_raw_ref"],
        created_at=row["evidence_comment_created_at"],
    )


def _reply_draft(row: sqlite3.Row) -> ReplyDraftRecord:
    return ReplyDraftRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        lead_id=row["lead_id"],
        knowledge_refs=json.loads(row["knowledge_refs_json"]),
        text=row["text"],
        text_sha256=row["text_sha256"],
        model_ref=row["model_ref"],
        status=row["status"],
        policy_findings=json.loads(row["policy_findings_json"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _live_session(row: sqlite3.Row) -> LiveSessionRecord:
    return LiveSessionRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        room_url=row["room_url"],
        browser_partition=row["browser_partition"],
        status=row["status"],
        keywords=json.loads(row["keywords_json"]),
        matched_keywords=json.loads(row["matched_keywords_json"]),
        duplicate_events_dropped=row["duplicate_events_dropped"],
        events_accepted=row["events_accepted"],
        last_event_at=row["last_event_at"],
        stop_reason=row["stop_reason"],
        started_at=row["started_at"],
        ended_at=row["ended_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _live_event(row: sqlite3.Row) -> LiveEventRecord:
    return LiveEventRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        live_session_id=row["live_session_id"],
        event_type=row["event_type"],
        event_key=row["event_key"],
        payload=json.loads(row["payload_json"]),
        observed_at=row["observed_at"],
    )


def _message_rule(row: sqlite3.Row) -> MessageRuleRecord:
    return MessageRuleRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        name=row["name"],
        keywords=json.loads(row["keywords_json"]),
        normalized_keywords=json.loads(row["normalized_keywords_json"]),
        reply_template=row["reply_template"],
        version=int(row["version"]),
        enabled=bool(row["enabled"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _lead_rule_match(row: sqlite3.Row) -> LeadRuleMatchRecord:
    return LeadRuleMatchRecord(
        lead_id=row["lead_id"],
        workspace_id=row["workspace_id"],
        live_event_id=row["live_event_id"],
        message_rule_id=row["message_rule_id"],
        message_rule_version=int(row["message_rule_version"]),
        rule_snapshot=json.loads(row["rule_snapshot_json"]),
        matched_keywords=json.loads(row["matched_keywords_json"]),
        source_text_sha256=row["source_text_sha256"],
        created_at=row["created_at"],
    )


def _profile_lookup(row: sqlite3.Row) -> PublicProfileLookupRecord:
    return PublicProfileLookupRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        lead_id=row["lead_id"],
        live_event_id=row["live_event_id"],
        nickname=row["nickname"],
        room_url=row["room_url"],
        source=row["source"],
        status=row["status"],
        profile_url=row["profile_url"],
        douyin_id=row["douyin_id"],
        attempt_count=int(row["attempt_count"]),
        failure_code=row["failure_code"],
        failure_message=row["failure_message"],
        claimed_at=row["claimed_at"],
        resolved_at=row["resolved_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _direct_message_action(row: sqlite3.Row) -> DirectMessageActionRecord:
    return DirectMessageActionRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        lead_id=row["lead_id"],
        lookup_id=row["lookup_id"],
        draft_id=row["draft_id"],
        message_rule_id=row["message_rule_id"],
        message_rule_version=int(row["message_rule_version"]),
        local_date=row["local_date"],
        idempotency_key=row["idempotency_key"],
        target_profile_url=row["target_profile_url"],
        target_douyin_id=row["target_douyin_id"],
        target_nickname=row["target_nickname"],
        target_fingerprint=row["target_fingerprint"],
        message_sha256=row["message_sha256"],
        authorization_kind=row["authorization_kind"],
        status=row["status"],
        approval_id=row["approval_id"],
        approval_expires_at=row["approval_expires_at"],
        dispatch_owner=row["dispatch_owner"],
        dispatch_token_sha256=row["dispatch_token_sha256"],
        dispatched_at=row["dispatched_at"],
        verification=json.loads(row["verification_json"])
        if row["verification_json"]
        else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _direct_message_policy(
    row: sqlite3.Row,
) -> DirectMessageAutomationPolicyRecord:
    return DirectMessageAutomationPolicyRecord(
        workspace_id=row["workspace_id"],
        mode=row["mode"],
        daily_cap=int(row["daily_cap"]),
        enabled_rule_ids=json.loads(row["enabled_rule_ids_json"]),
        circuit_breaker_open=bool(row["circuit_breaker_open"]),
        circuit_breaker_reason=row["circuit_breaker_reason"],
        explicitly_enabled_at=row["explicitly_enabled_at"],
        updated_at=row["updated_at"],
    )


def _reply_action(row: sqlite3.Row) -> ReplyActionRecord:
    return ReplyActionRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        draft_id=row["draft_id"],
        action_id=row["action_id"],
        task_id=row["task_id"],
        run_id=row["run_id"],
        approval_id=row["approval_id"],
        approval_expires_at=row["approval_expires_at"],
        idempotency_key=row["idempotency_key"],
        target_url=row["target_url"],
        target_comment_id=row["target_comment_id"],
        target_author_id=row["target_author_id"],
        target_text_sha256=row["target_text_sha256"],
        reply_sha256=row["reply_sha256"],
        target_fingerprint=row["target_fingerprint"],
        status=row["status"],
        dispatch_owner=row["dispatch_owner"],
        snapshot_version=row["snapshot_version"],
        verification=json.loads(row["verification_json"])
        if row["verification_json"]
        else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )





def _benchmark_account(row: sqlite3.Row) -> BenchmarkAccountRecord:
    return BenchmarkAccountRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        platform=row["platform"],
        platform_account_id=row["platform_account_id"],
        profile_url=row["profile_url"],
        display_name=row["display_name"],
        research_status=row["research_status"],
        last_error_code=row["last_error_code"],
        last_error_message=row["last_error_message"],
        archived_at=row["archived_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _benchmark_snapshot(row: sqlite3.Row) -> BenchmarkSnapshotRecord:
    return BenchmarkSnapshotRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        benchmark_account_id=row["benchmark_account_id"],
        status=row["status"],
        source=row["source"],
        capability_code=row["capability_code"],
        follower_count=row["follower_count"],
        following_count=row["following_count"],
        total_favorited=row["total_favorited"],
        aweme_count=row["aweme_count"],
        works_collected=int(row["works_collected"] or 0),
        comments_collected=int(row["comments_collected"] or 0),
        coverage=json.loads(row["coverage_json"] or "{}"),
        summary=json.loads(row["summary_json"] or "{}"),
        data_as_of=row["data_as_of"],
        error_code=row["error_code"],
        error_message=row["error_message"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _benchmark_item_snapshot(row: sqlite3.Row) -> BenchmarkItemSnapshotRecord:
    return BenchmarkItemSnapshotRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        benchmark_snapshot_id=row["benchmark_snapshot_id"],
        content_item_id=row["content_item_id"],
        platform_item_id=row["platform_item_id"],
        title=row["title"],
        url=row["url"],
        digg_count=row["digg_count"],
        comment_count=row["comment_count"],
        share_count=row["share_count"],
        collect_count=row["collect_count"],
        play_count=row["play_count"],
        cover_url=row["cover_url"],
        download_url=row["download_url"],
        is_viral=bool(row["is_viral"]),
        viral_reason=row["viral_reason"],
        source=row["source"],
        data_as_of=row["data_as_of"],
        published_at=row["published_at"],
        raw_ref=row["raw_ref"],
        created_at=row["created_at"],
    )


def _report_export_template(row: sqlite3.Row) -> ReportExportTemplateRecord:
    return ReportExportTemplateRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        name=row["name"],
        sheet_names=json.loads(row["sheet_names_json"]),
        field_keys=json.loads(row["field_keys_json"]),
        privacy=json.loads(row["privacy_json"]),
        is_default=bool(row["is_default"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _report_export(row: sqlite3.Row) -> ReportExportRecord:
    return ReportExportRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        status=row["status"],
        collection_job_ids=json.loads(row["collection_job_ids_json"]),
        analysis_run_ids=json.loads(row["analysis_run_ids_json"]),
        sheet_names=json.loads(row["sheet_names_json"]),
        field_keys=json.loads(row["field_keys_json"]),
        counts=json.loads(row["counts_json"]),
        include_partial_analysis=bool(row["include_partial_analysis"]),
        filename=row["filename"],
        relative_path=row["relative_path"],
        byte_size=row["byte_size"],
        sha256=row["sha256"],
        error_code=row["error_code"],
        error_message=row["error_message"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        completed_at=row["completed_at"],
    )


def _analysis_run(row: sqlite3.Row) -> AnalysisRunRecord:
    return AnalysisRunRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        collection_job_id=row["collection_job_id"],
        status=row["status"],
        model_ref=row["model_ref"],
        taxonomy_version=row["taxonomy_version"],
        prompt_version=row["prompt_version"],
        trigger_kind=row["trigger_kind"],
        comparison_key=row["comparison_key"],
        eligible_for_trend=bool(row["eligible_for_trend"]),
        input_count=int(row["input_count"]),
        analyzed_count=int(row["analyzed_count"]),
        failed_count=int(row["failed_count"]),
        error_code=row["error_code"],
        error_message=row["error_message"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _comment_insight(row: sqlite3.Row) -> CommentInsightRecord:
    return CommentInsightRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        analysis_run_id=row["analysis_run_id"],
        comment_id=row["comment_id"],
        demand_type=row["demand_type"],
        intent_score=int(row["intent_score"]),
        is_real_demand=bool(row["is_real_demand"]),
        confidence=float(row["confidence"]),
        evidence_spans=json.loads(row["evidence_spans_json"]),
        rationale=row["rationale"],
        intent_labels=json.loads(row["intent_labels_json"]),
        risk_labels=json.loads(row["risk_labels_json"]),
        model_ref=row["model_ref"],
        created_at=row["created_at"],
    )


def _research_project(row: sqlite3.Row) -> ResearchProjectRecord:
    return ResearchProjectRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        name=row["name"],
        industry=row["industry"],
        target_audience=row["target_audience"],
        keywords=json.loads(row["keywords_json"]),
        excluded_keywords=json.loads(row["excluded_keywords_json"]),
        source_kinds=json.loads(row["source_kinds_json"]),
        works_limit=int(row["works_limit"]),
        comments_per_work=int(row["comments_per_work"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        archived_at=row["archived_at"],
    )


def _demand_ai_brief(row: sqlite3.Row) -> DemandAiBriefRecord:
    return DemandAiBriefRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        analysis_run_id=row["analysis_run_id"],
        status=row["status"],
        model_ref=row["model_ref"],
        prompt_version=row["prompt_version"],
        payload=json.loads(row["payload_json"]),
        error_message=row["error_message"],
        stale=bool(row["stale"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _demand_cluster(row: sqlite3.Row) -> DemandClusterRecord:
    return DemandClusterRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        analysis_run_id=row["analysis_run_id"],
        cluster_key=row["cluster_key"],
        name=row["name"],
        summary=row["summary"],
        support_count=int(row["support_count"]),
        support_rate=float(row["support_rate"]),
        average_confidence=float(row["average_confidence"]),
        risk_distribution=json.loads(row["risk_distribution_json"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _demand_cluster_member(row: sqlite3.Row) -> DemandClusterMemberRecord:
    return DemandClusterMemberRecord(
        workspace_id=row["workspace_id"],
        demand_cluster_id=row["demand_cluster_id"],
        comment_insight_id=row["comment_insight_id"],
        member_weight=float(row["member_weight"]),
        created_at=row["created_at"],
    )


def _insight_review(row: sqlite3.Row) -> InsightReviewRecord:
    return InsightReviewRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        comment_insight_id=row["comment_insight_id"],
        reviewer=row["reviewer"],
        previous=json.loads(row["previous_json"]),
        next=json.loads(row["next_json"]),
        note=row["note"] or "",
        created_at=row["created_at"],
    )


def _audit_event(row: sqlite3.Row) -> AuditEventRecord:
    return AuditEventRecord(
        id=row["id"],
        workspace_id=row["workspace_id"],
        actor=row["actor"],
        action=row["action"],
        target=row["target"],
        result=row["result"],
        payload=json.loads(row["payload_json"]),
        created_at=row["created_at"],
    )


class CollectionJobRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create(
        self, *, workspace_id: str, kind: str, query: dict[str, Any]
    ) -> CollectionJobRecord:
        job_id = _id("job")
        now = _now()
        counts = {
            "comments_accepted": 0,
            "comments_duplicate": 0,
            "comments_rejected": 0,
            "leads_created": 0,
            "records_seen": 0,
            "works_accepted": 0,
            "works_duplicate": 0,
        }
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO collection_jobs(
                    id, workspace_id, kind, query_json, status, cursor,
                    external_run_id, counts_json, error_code, error_message,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'draft', NULL, NULL, ?, NULL, NULL, ?, ?)
                """,
                (job_id, workspace_id, kind, _json(query), _json(counts), now, now),
            )
            row = conn.execute(
                "SELECT * FROM collection_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return _collection_job(row)

    def get(self, job_id: str) -> CollectionJobRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM collection_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        if row is None:
            raise KeyError(job_id)
        return _collection_job(row)

    def list(self, workspace_id: str, *, limit: int = 100) -> List[CollectionJobRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM collection_jobs WHERE workspace_id = ? ORDER BY updated_at DESC LIMIT ?",
                (workspace_id, limit),
            ).fetchall()
        return [_collection_job(row) for row in rows]

    def list_by_status(
        self, status: str, *, limit: int = 100
    ) -> List[CollectionJobRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM collection_jobs WHERE status = ? ORDER BY updated_at LIMIT ?",
                (status, limit),
            ).fetchall()
        return [_collection_job(row) for row in rows]

    def transition(
        self, job_id: str, *, expected: str, target: str
    ) -> CollectionJobRecord:
        require_collection_job_transition(expected, target)
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE collection_jobs
                SET status = ?,
                    lease_owner = CASE WHEN ? = 'running' THEN lease_owner ELSE NULL END,
                    lease_expires_at = CASE WHEN ? = 'running' THEN lease_expires_at ELSE NULL END,
                    updated_at = ?
                WHERE id = ? AND status = ?
                """,
                (target, target, target, now, job_id, expected),
            )
            if result.rowcount != 1:
                row = conn.execute(
                    "SELECT status FROM collection_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None:
                    raise KeyError(job_id)
                raise InvalidStateTransition("collection job", row["status"], target)
            row = conn.execute(
                "SELECT * FROM collection_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return _collection_job(row)

    def claim_queued(
        self,
        job_id: str,
        *,
        workspace_id: str,
        lease_owner: str,
        lease_seconds: int,
    ) -> CollectionJobRecord:
        now = datetime.now(timezone.utc)
        heartbeat = now.isoformat()
        expires = (now + timedelta(seconds=lease_seconds)).isoformat()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE collection_jobs
                SET status = 'running', heartbeat_at = ?, lease_owner = ?,
                    lease_expires_at = ?, error_code = NULL, error_message = NULL,
                    updated_at = ?
                WHERE id = ? AND workspace_id = ? AND status = 'queued'
                """,
                (heartbeat, lease_owner, expires, heartbeat, job_id, workspace_id),
            )
            if result.rowcount != 1:
                row = conn.execute(
                    "SELECT status FROM collection_jobs WHERE id = ? AND workspace_id = ?",
                    (job_id, workspace_id),
                ).fetchone()
                if row is None:
                    raise KeyError(job_id)
                raise InvalidStateTransition("collection job", row["status"], "running")
            row = conn.execute(
                "SELECT * FROM collection_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return _collection_job(row)

    def acquire_expired_lease(
        self,
        job_id: str,
        *,
        workspace_id: str,
        lease_owner: str,
        lease_seconds: int,
    ) -> CollectionJobRecord | None:
        now = datetime.now(timezone.utc)
        heartbeat = now.isoformat()
        expires = (now + timedelta(seconds=lease_seconds)).isoformat()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE collection_jobs
                SET heartbeat_at = ?, lease_owner = ?, lease_expires_at = ?, updated_at = ?
                WHERE id = ? AND workspace_id = ? AND status = 'running'
                  AND (
                    lease_owner = ? OR lease_owner IS NULL OR lease_expires_at IS NULL
                    OR lease_expires_at <= ?
                  )
                """,
                (
                    heartbeat,
                    lease_owner,
                    expires,
                    heartbeat,
                    job_id,
                    workspace_id,
                    lease_owner,
                    heartbeat,
                ),
            )
            if result.rowcount != 1:
                return None
            row = conn.execute(
                "SELECT * FROM collection_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return _collection_job(row)

    def attach_external_run(
        self,
        job_id: str,
        *,
        lease_owner: str,
        external_run_id: str,
    ) -> CollectionJobRecord:
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE collection_jobs
                SET external_run_id = ?, updated_at = ?
                WHERE id = ? AND status = 'running' AND lease_owner = ?
                  AND (external_run_id IS NULL OR external_run_id = ?)
                """,
                (external_run_id, now, job_id, lease_owner, external_run_id),
            )
            if result.rowcount != 1:
                raise InvalidStateTransition(
                    "collection job", "running", "attach_external_run"
                )
            row = conn.execute(
                "SELECT * FROM collection_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return _collection_job(row)

    def heartbeat(
        self,
        job_id: str,
        *,
        lease_owner: str,
        lease_seconds: int,
        cursor: str | None = None,
    ) -> CollectionJobRecord:
        now = datetime.now(timezone.utc)
        heartbeat = now.isoformat()
        expires = (now + timedelta(seconds=lease_seconds)).isoformat()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE collection_jobs
                SET heartbeat_at = ?, lease_expires_at = ?,
                    cursor = COALESCE(?, cursor), updated_at = ?
                WHERE id = ? AND status = 'running' AND lease_owner = ?
                """,
                (heartbeat, expires, cursor, heartbeat, job_id, lease_owner),
            )
            if result.rowcount != 1:
                raise InvalidStateTransition("collection job", "unknown", "heartbeat")
            row = conn.execute(
                "SELECT * FROM collection_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return _collection_job(row)

    def finish(
        self,
        job_id: str,
        *,
        lease_owner: str,
        status: str,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> CollectionJobRecord:
        if status not in {"completed", "failed"}:
            raise ValueError("runner finish status must be completed or failed")
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE collection_jobs
                SET status = ?, error_code = ?, error_message = ?,
                    heartbeat_at = ?, lease_owner = NULL, lease_expires_at = NULL,
                    updated_at = ?
                WHERE id = ? AND status = 'running' AND lease_owner = ?
                """,
                (status, error_code, error_message, now, now, job_id, lease_owner),
            )
            if result.rowcount != 1:
                row = conn.execute(
                    "SELECT status FROM collection_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None:
                    raise KeyError(job_id)
                raise InvalidStateTransition("collection job", row["status"], status)
            row = conn.execute(
                "SELECT * FROM collection_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return _collection_job(row)

    def update_counts(
        self, job_id: str, *, counts: dict[str, int]
    ) -> CollectionJobRecord:
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                "UPDATE collection_jobs SET counts_json = ?, updated_at = ? WHERE id = ?",
                (_json(counts), now, job_id),
            )
            if result.rowcount != 1:
                raise KeyError(job_id)
            row = conn.execute(
                "SELECT * FROM collection_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return _collection_job(row)


class CollectionEventRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def append(
        self,
        *,
        workspace_id: str,
        collection_job_id: str,
        event_type: str,
        event_key: str,
        payload: dict[str, Any],
    ) -> tuple[CollectionEventRecord, bool]:
        with self.database.transaction() as conn:
            existing = conn.execute(
                """
                SELECT * FROM collection_events
                WHERE workspace_id = ? AND collection_job_id = ? AND event_key = ?
                """,
                (workspace_id, collection_job_id, event_key),
            ).fetchone()
            if existing is not None:
                return _collection_event(existing), False
            sequence_row = conn.execute(
                "SELECT COALESCE(MAX(sequence), 0) + 1 AS next FROM collection_events WHERE collection_job_id = ?",
                (collection_job_id,),
            ).fetchone()
            record_id = _id("collection_event")
            conn.execute(
                """
                INSERT INTO collection_events(
                    id, workspace_id, collection_job_id, sequence,
                    event_type, event_key, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    collection_job_id,
                    int(sequence_row["next"]),
                    event_type,
                    event_key,
                    _json(payload),
                    _now(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM collection_events WHERE id = ?", (record_id,)
            ).fetchone()
        return _collection_event(row), True

    def list_after(
        self,
        workspace_id: str,
        collection_job_id: str,
        *,
        cursor: int | str | None,
        limit: int,
    ) -> list[CollectionEventRecord]:
        try:
            after = int(cursor) if cursor is not None else 0
        except (TypeError, ValueError) as exc:
            raise ValueError("collection event cursor is invalid") from exc
        if after < 0:
            raise ValueError("collection event cursor is invalid")
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM collection_events
                WHERE workspace_id = ? AND collection_job_id = ? AND sequence > ?
                ORDER BY sequence LIMIT ?
                """,
                (workspace_id, collection_job_id, after, limit),
            ).fetchall()
        return [_collection_event(row) for row in rows]


class EvidenceRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def put_content_item(
        self,
        *,
        workspace_id: str,
        platform: str,
        platform_item_id: str | None,
        url: str,
        author_id: str | None,
        author_label: str | None = None,
        title: str | None,
        published_at: str | None = None,
        raw_ref: str | None = None,
    ) -> tuple[ContentItemRecord, bool]:
        record_id = _id("content")
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                INSERT OR IGNORE INTO content_items(
                    id, workspace_id, platform, platform_item_id, url, author_id,
                    author_label, title, published_at, raw_ref, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    platform,
                    platform_item_id,
                    url,
                    author_id,
                    author_label,
                    title,
                    published_at,
                    raw_ref,
                    _now(),
                ),
            )
            if platform_item_id:
                row = conn.execute(
                    """
                    SELECT * FROM content_items
                    WHERE workspace_id = ? AND platform = ? AND platform_item_id = ?
                    """,
                    (workspace_id, platform, platform_item_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM content_items WHERE workspace_id = ? AND url = ?",
                    (workspace_id, url),
                ).fetchone()
        return _content_item(row), result.rowcount == 1

    def put_comment(
        self,
        *,
        workspace_id: str,
        content_item_id: str,
        platform: str,
        platform_comment_id: str | None,
        author_id: str | None,
        author_label: str | None = None,
        author_id_kind: str | None = None,
        author_visible_id: str | None = None,
        author_profile_url: str | None = None,
        like_count: int | None = None,
        text: str,
        canonical_hash: str,
        published_at: str | None = None,
        raw_ref: str | None = None,
    ) -> tuple[CommentRecord, bool]:
        record_id = _id("comment")
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                INSERT OR IGNORE INTO comments(
                    id, workspace_id, content_item_id, platform,
                    platform_comment_id, author_id, author_label, author_id_kind,
                    author_visible_id, author_profile_url, like_count, text,
                    published_at, canonical_hash, raw_ref, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    content_item_id,
                    platform,
                    platform_comment_id,
                    author_id,
                    author_label,
                    author_id_kind,
                    author_visible_id,
                    author_profile_url,
                    like_count,
                    text,
                    published_at,
                    canonical_hash,
                    raw_ref,
                    _now(),
                ),
            )
            if platform_comment_id:
                row = conn.execute(
                    """
                    SELECT * FROM comments
                    WHERE workspace_id = ? AND platform = ? AND platform_comment_id = ?
                    """,
                    (workspace_id, platform, platform_comment_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM comments WHERE workspace_id = ? AND canonical_hash = ?",
                    (workspace_id, canonical_hash),
                ).fetchone()
        return _comment(row), result.rowcount == 1

    def comment_count(self, workspace_id: str) -> int:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS count FROM comments WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
        return int(row["count"])

    def get_content_item(
        self, workspace_id: str, content_item_id: str
    ) -> ContentItemRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM content_items WHERE workspace_id = ? AND id = ?",
                (workspace_id, content_item_id),
            ).fetchone()
        if row is None:
            raise KeyError(content_item_id)
        return _content_item(row)

    def get_comment(self, workspace_id: str, comment_id: str) -> CommentRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM comments WHERE workspace_id = ? AND id = ?",
                (workspace_id, comment_id),
            ).fetchone()
        if row is None:
            raise KeyError(comment_id)
        return _comment(row)

    def list_job_content_items(
        self,
        workspace_id: str,
        collection_job_id: str,
        *,
        limit: int,
        offset: int = 0,
    ) -> tuple[list[ContentItemRecord], int | None]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT content_items.*
                FROM collection_job_content_items
                JOIN content_items
                  ON content_items.workspace_id = collection_job_content_items.workspace_id
                 AND content_items.id = collection_job_content_items.content_item_id
                WHERE collection_job_content_items.workspace_id = ?
                  AND collection_job_content_items.collection_job_id = ?
                ORDER BY collection_job_content_items.created_at, content_items.id
                LIMIT ? OFFSET ?
                """,
                (workspace_id, collection_job_id, limit + 1, offset),
            ).fetchall()
        has_more = len(rows) > limit
        items = [_content_item(row) for row in rows[:limit]]
        return items, offset + limit if has_more else None

    def list_job_comments(
        self,
        workspace_id: str,
        collection_job_id: str,
        *,
        limit: int,
        offset: int = 0,
    ) -> tuple[list[tuple[CommentRecord, ContentItemRecord]], int | None]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT
                  comments.*,
                  content_items.id AS evidence_content_id,
                  content_items.workspace_id AS evidence_content_workspace_id,
                  content_items.platform AS evidence_content_platform,
                  content_items.platform_item_id AS evidence_content_platform_item_id,
                  content_items.url AS evidence_content_url,
                  content_items.author_id AS evidence_content_author_id,
                  content_items.author_label AS evidence_content_author_label,
                  content_items.title AS evidence_content_title,
                  content_items.published_at AS evidence_content_published_at,
                  content_items.raw_ref AS evidence_content_raw_ref,
                  content_items.created_at AS evidence_content_created_at
                FROM collection_job_comments
                JOIN comments ON comments.id = collection_job_comments.comment_id
                JOIN content_items
                  ON content_items.workspace_id = comments.workspace_id
                 AND content_items.id = comments.content_item_id
                WHERE collection_job_comments.workspace_id = ?
                  AND collection_job_comments.collection_job_id = ?
                ORDER BY collection_job_comments.created_at, comments.id
                LIMIT ? OFFSET ?
                """,
                (workspace_id, collection_job_id, limit + 1, offset),
            ).fetchall()
        has_more = len(rows) > limit
        items = [(_comment(row), _joined_content_item(row)) for row in rows[:limit]]
        return items, offset + limit if has_more else None

    def list_job_leads(
        self,
        workspace_id: str,
        collection_job_id: str,
        *,
        limit: int,
        offset: int = 0,
    ) -> tuple[
        list[tuple[LeadRecord, CommentRecord, ContentItemRecord, str | None]],
        int | None,
    ]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT
                  leads.*,
                  (
                    SELECT comment_insights.model_ref
                    FROM comment_insights
                    WHERE comment_insights.workspace_id = leads.workspace_id
                      AND comment_insights.comment_id = leads.source_id
                    ORDER BY comment_insights.created_at DESC, comment_insights.id DESC
                    LIMIT 1
                  ) AS evidence_analysis_model_ref,
                  comments.id AS evidence_comment_id,
                  comments.workspace_id AS evidence_comment_workspace_id,
                  comments.content_item_id AS evidence_comment_content_item_id,
                  comments.platform AS evidence_comment_platform,
                  comments.platform_comment_id AS evidence_comment_platform_comment_id,
                  comments.author_id AS evidence_comment_author_id,
                  comments.author_label AS evidence_comment_author_label,
                  comments.author_id_kind AS evidence_comment_author_id_kind,
                  comments.author_visible_id AS evidence_comment_author_visible_id,
                  comments.author_profile_url AS evidence_comment_author_profile_url,
                  comments.like_count AS evidence_comment_like_count,
                  comments.text AS evidence_comment_text,
                  comments.published_at AS evidence_comment_published_at,
                  comments.canonical_hash AS evidence_comment_canonical_hash,
                  comments.raw_ref AS evidence_comment_raw_ref,
                  comments.created_at AS evidence_comment_created_at,
                  content_items.id AS evidence_content_id,
                  content_items.workspace_id AS evidence_content_workspace_id,
                  content_items.platform AS evidence_content_platform,
                  content_items.platform_item_id AS evidence_content_platform_item_id,
                  content_items.url AS evidence_content_url,
                  content_items.author_id AS evidence_content_author_id,
                  content_items.author_label AS evidence_content_author_label,
                  content_items.title AS evidence_content_title,
                  content_items.published_at AS evidence_content_published_at,
                  content_items.raw_ref AS evidence_content_raw_ref,
                  content_items.created_at AS evidence_content_created_at
                FROM collection_job_comments
                JOIN leads
                  ON leads.workspace_id = collection_job_comments.workspace_id
                 AND leads.source_kind = 'comment'
                 AND leads.source_id = collection_job_comments.comment_id
                JOIN comments
                  ON comments.workspace_id = collection_job_comments.workspace_id
                 AND comments.id = collection_job_comments.comment_id
                JOIN content_items
                  ON content_items.workspace_id = comments.workspace_id
                 AND content_items.id = comments.content_item_id
                WHERE collection_job_comments.workspace_id = ?
                  AND collection_job_comments.collection_job_id = ?
                ORDER BY leads.intent_score DESC, leads.created_at DESC, leads.id
                LIMIT ? OFFSET ?
                """,
                (workspace_id, collection_job_id, limit + 1, offset),
            ).fetchall()
        has_more = len(rows) > limit
        items = [
            (
                _lead(row),
                _joined_comment(row),
                _joined_content_item(row),
                row["evidence_analysis_model_ref"],
            )
            for row in rows[:limit]
        ]
        return items, offset + limit if has_more else None

    def count_job_leads(self, workspace_id: str, collection_job_id: str) -> int:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS count
                FROM collection_job_comments
                JOIN leads
                  ON leads.workspace_id = collection_job_comments.workspace_id
                 AND leads.source_kind = 'comment'
                 AND leads.source_id = collection_job_comments.comment_id
                WHERE collection_job_comments.workspace_id = ?
                  AND collection_job_comments.collection_job_id = ?
                """,
                (workspace_id, collection_job_id),
            ).fetchone()
        return int(row["count"])

    def list_unscored_comments(
        self, workspace_id: str, *, limit: int
    ) -> list[CommentRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT comments.* FROM comments
                LEFT JOIN leads
                  ON leads.workspace_id = comments.workspace_id
                 AND leads.source_kind = 'comment'
                 AND leads.source_id = comments.id
                WHERE comments.workspace_id = ? AND leads.id IS NULL
                ORDER BY comments.created_at, comments.id
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall()
        return [_comment(row) for row in rows]

    def get_lead(self, workspace_id: str, lead_id: str) -> LeadRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM leads WHERE workspace_id = ? AND id = ?",
                (workspace_id, lead_id),
            ).fetchone()
        if row is None:
            raise KeyError(lead_id)
        return _lead(row)

    def get_lead_for_source(
        self, workspace_id: str, *, source_kind: str, source_id: str
    ) -> LeadRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM leads WHERE workspace_id = ? AND source_kind = ? AND source_id = ?",
                (workspace_id, source_kind, source_id),
            ).fetchone()
        return _lead(row) if row is not None else None

    def update_lead_status(
        self, workspace_id: str, *, lead_id: str, status: str
    ) -> LeadRecord:
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                "UPDATE leads SET status = ?, updated_at = ? WHERE workspace_id = ? AND id = ?",
                (status, now, workspace_id, lead_id),
            )
            if result.rowcount != 1:
                raise KeyError(lead_id)
            row = conn.execute(
                "SELECT * FROM leads WHERE workspace_id = ? AND id = ?",
                (workspace_id, lead_id),
            ).fetchone()
        return _lead(row)

    def list_leads(
        self,
        workspace_id: str,
        *,
        limit: int,
        offset: int = 0,
        min_intent_score: int | None = None,
        risk_label: str | None = None,
        status: str | None = None,
    ) -> tuple[list[LeadRecord], int | None]:
        clauses = ["workspace_id = ?"]
        params: list[Any] = [workspace_id]
        if min_intent_score is not None:
            clauses.append("intent_score >= ?")
            params.append(min_intent_score)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM leads
                WHERE {" AND ".join(clauses)}
                ORDER BY intent_score DESC, created_at DESC, id
                """,
                params,
            ).fetchall()
        records = [_lead(row) for row in rows]
        if risk_label is not None:
            records = [record for record in records if risk_label in record.risk_labels]
        page = records[offset : offset + limit]
        next_offset = offset + limit if offset + limit < len(records) else None
        return page, next_offset

    def upsert_lead(
        self,
        *,
        workspace_id: str,
        source_kind: str,
        source_id: str,
        intent_score: int,
        intent_labels: list[str],
        risk_labels: list[str],
        rationale: str,
        status: str = "candidate",
    ) -> LeadRecord:
        record_id = _id("lead")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO leads(
                    id, workspace_id, source_kind, source_id, intent_score,
                    intent_labels_json, risk_labels_json, status, rationale,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, source_kind, source_id) DO UPDATE SET
                    intent_score = excluded.intent_score,
                    intent_labels_json = excluded.intent_labels_json,
                    risk_labels_json = excluded.risk_labels_json,
                    status = excluded.status,
                    rationale = excluded.rationale,
                    updated_at = excluded.updated_at
                """,
                (
                    record_id,
                    workspace_id,
                    source_kind,
                    source_id,
                    intent_score,
                    _json(intent_labels),
                    _json(risk_labels),
                    status,
                    rationale,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                """
                SELECT * FROM leads
                WHERE workspace_id = ? AND source_kind = ? AND source_id = ?
                """,
                (workspace_id, source_kind, source_id),
            ).fetchone()
        return _lead(row)

    def create_lead(
        self,
        *,
        workspace_id: str,
        source_kind: str,
        source_id: str,
        intent_score: int,
        intent_labels: list[str],
        risk_labels: list[str],
        rationale: str,
        status: str = "candidate",
    ) -> LeadRecord:
        record_id = _id("lead")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO leads(
                    id, workspace_id, source_kind, source_id, intent_score,
                    intent_labels_json, risk_labels_json, status, rationale,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    source_kind,
                    source_id,
                    intent_score,
                    _json(intent_labels),
                    _json(risk_labels),
                    status,
                    rationale,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM leads WHERE id = ?", (record_id,)
            ).fetchone()
        return _lead(row)

    def create_reply_draft(
        self,
        *,
        workspace_id: str,
        lead_id: str,
        knowledge_refs: list[dict[str, Any]],
        text: str,
        text_sha256: str,
        model_ref: str,
        status: str = "needs_review",
        policy_findings: list[str] | None = None,
    ) -> ReplyDraftRecord:
        record_id = _id("draft")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO reply_drafts(
                    id, workspace_id, lead_id, knowledge_refs_json, text,
                    text_sha256, model_ref, status, policy_findings_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    lead_id,
                    _json(knowledge_refs),
                    text,
                    text_sha256,
                    model_ref,
                    status,
                    _json(policy_findings or []),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM reply_drafts WHERE id = ?", (record_id,)
            ).fetchone()
        return _reply_draft(row)

    def list_reply_drafts(
        self, workspace_id: str, lead_id: str
    ) -> list[ReplyDraftRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM reply_drafts
                WHERE workspace_id = ? AND lead_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (workspace_id, lead_id),
            ).fetchall()
        return [_reply_draft(row) for row in rows]

    def get_reply_draft(self, workspace_id: str, draft_id: str) -> ReplyDraftRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM reply_drafts WHERE workspace_id = ? AND id = ?",
                (workspace_id, draft_id),
            ).fetchone()
        if row is None:
            raise KeyError(draft_id)
        return _reply_draft(row)

    def transition_reply_draft(
        self,
        workspace_id: str,
        draft_id: str,
        *,
        expected: str,
        target: str,
    ) -> ReplyDraftRecord:
        require_reply_draft_transition(expected, target)
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE reply_drafts
                SET status = ?, updated_at = ?
                WHERE workspace_id = ? AND id = ? AND status = ?
                """,
                (target, now, workspace_id, draft_id, expected),
            )
            if result.rowcount != 1:
                row = conn.execute(
                    "SELECT status FROM reply_drafts WHERE workspace_id = ? AND id = ?",
                    (workspace_id, draft_id),
                ).fetchone()
                if row is None:
                    raise KeyError(draft_id)
                raise InvalidStateTransition("reply draft", row["status"], target)
            row = conn.execute(
                "SELECT * FROM reply_drafts WHERE workspace_id = ? AND id = ?",
                (workspace_id, draft_id),
            ).fetchone()
        return _reply_draft(row)

    def create_reply_draft_revision(
        self,
        workspace_id: str,
        draft_id: str,
        *,
        text: str,
        text_sha256: str,
        model_ref: str,
        policy_finding: str,
    ) -> ReplyDraftRecord:
        record_id = _id("draft")
        now = _now()
        with self.database.transaction() as conn:
            source = conn.execute(
                "SELECT * FROM reply_drafts WHERE workspace_id = ? AND id = ?",
                (workspace_id, draft_id),
            ).fetchone()
            if source is None:
                raise KeyError(draft_id)
            require_reply_draft_transition(source["status"], "superseded")
            if source["text_sha256"] == text_sha256:
                raise ValueError("reply draft revision must change the text")
            updated = conn.execute(
                """
                UPDATE reply_drafts
                SET status = 'superseded', updated_at = ?
                WHERE workspace_id = ? AND id = ? AND status = ?
                """,
                (now, workspace_id, draft_id, source["status"]),
            )
            if updated.rowcount != 1:
                current = conn.execute(
                    "SELECT status FROM reply_drafts WHERE workspace_id = ? AND id = ?",
                    (workspace_id, draft_id),
                ).fetchone()
                raise InvalidStateTransition(
                    "reply draft",
                    current["status"] if current else "missing",
                    "superseded",
                )
            findings = json.loads(source["policy_findings_json"])
            if policy_finding not in findings:
                findings.append(policy_finding)
            conn.execute(
                """
                INSERT INTO reply_drafts(
                    id, workspace_id, lead_id, knowledge_refs_json, text,
                    text_sha256, model_ref, status, policy_findings_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'needs_review', ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    source["lead_id"],
                    source["knowledge_refs_json"],
                    text,
                    text_sha256,
                    model_ref,
                    _json(findings),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM reply_drafts WHERE id = ?", (record_id,)
            ).fetchone()
        return _reply_draft(row)


class LiveEventRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create_session(
        self,
        *,
        workspace_id: str,
        room_url: str,
        browser_partition: str,
        keywords: tuple[str, ...] = (),
    ) -> LiveSessionRecord:
        record_id = _id("live")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO live_sessions(
                    id, workspace_id, room_url, browser_partition, status,
                    started_at, ended_at, created_at, updated_at, keywords_json,
                    matched_keywords_json, duplicate_events_dropped,
                    events_accepted, last_event_at, stop_reason
                ) VALUES (?, ?, ?, ?, 'created', NULL, NULL, ?, ?, ?, '[]', 0, 0, NULL, NULL)
                """,
                (
                    record_id,
                    workspace_id,
                    room_url,
                    browser_partition,
                    now,
                    now,
                    _json(list(keywords)),
                ),
            )
            row = conn.execute(
                "SELECT * FROM live_sessions WHERE id = ?", (record_id,)
            ).fetchone()
        return _live_session(row)

    def get_session(self, workspace_id: str, live_session_id: str) -> LiveSessionRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM live_sessions WHERE workspace_id = ? AND id = ?",
                (workspace_id, live_session_id),
            ).fetchone()
        if row is None:
            raise KeyError(live_session_id)
        return _live_session(row)

    def list_sessions(
        self, workspace_id: str, *, limit: int = 20
    ) -> list[LiveSessionRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM live_sessions
                WHERE workspace_id = ?
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall()
        return [_live_session(row) for row in rows]

    def set_status(
        self,
        *,
        workspace_id: str,
        live_session_id: str,
        status: str,
        stop_reason: str | None = None,
    ) -> LiveSessionRecord:
        if status not in {"created", "watching", "stopped", "failed"}:
            raise ValueError("invalid live session status")
        now = _now()
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM live_sessions WHERE workspace_id = ? AND id = ?",
                (workspace_id, live_session_id),
            ).fetchone()
            if row is None:
                raise KeyError(live_session_id)
            started_at = row["started_at"] or (now if status == "watching" else None)
            ended_at = now if status in {"stopped", "failed"} else None
            conn.execute(
                """
                UPDATE live_sessions
                SET status = ?, started_at = ?, ended_at = ?, stop_reason = ?, updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    status,
                    started_at,
                    ended_at,
                    stop_reason,
                    now,
                    workspace_id,
                    live_session_id,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM live_sessions WHERE workspace_id = ? AND id = ?",
                (workspace_id, live_session_id),
            ).fetchone()
        return _live_session(updated)

    def record_batch(
        self,
        *,
        workspace_id: str,
        live_session_id: str,
        accepted: int,
        duplicates: int,
        last_event_at: str | None,
        matched_keywords: tuple[str, ...],
    ) -> LiveSessionRecord:
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM live_sessions WHERE workspace_id = ? AND id = ?",
                (workspace_id, live_session_id),
            ).fetchone()
            if row is None:
                raise KeyError(live_session_id)
            existing_matches = json.loads(row["matched_keywords_json"])
            merged_matches = list(dict.fromkeys([*existing_matches, *matched_keywords]))
            conn.execute(
                """
                UPDATE live_sessions
                SET events_accepted = events_accepted + ?,
                    duplicate_events_dropped = duplicate_events_dropped + ?,
                    last_event_at = COALESCE(?, last_event_at),
                    matched_keywords_json = ?,
                    updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    max(0, accepted),
                    max(0, duplicates),
                    last_event_at,
                    _json(merged_matches),
                    _now(),
                    workspace_id,
                    live_session_id,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM live_sessions WHERE workspace_id = ? AND id = ?",
                (workspace_id, live_session_id),
            ).fetchone()
        return _live_session(updated)

    def append(
        self,
        *,
        workspace_id: str,
        live_session_id: str,
        event_type: str,
        event_key: str,
        payload: dict[str, Any],
        observed_at: str | None = None,
    ) -> tuple[LiveEventRecord, bool]:
        record_id = _id("event")
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                INSERT OR IGNORE INTO live_events(
                    id, workspace_id, live_session_id, event_type,
                    event_key, payload_json, observed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    live_session_id,
                    event_type,
                    event_key,
                    _json(payload),
                    observed_at or _now(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM live_events WHERE workspace_id = ? AND event_key = ?",
                (workspace_id, event_key),
            ).fetchone()
        return _live_event(row), result.rowcount == 1

    def list_events(
        self,
        *,
        workspace_id: str,
        live_session_id: str,
        cursor: str | None,
        limit: int,
        event_type: str | None = None,
    ) -> tuple[list[LiveEventRecord], str | None]:
        try:
            cursor_value = int(cursor or "0")
        except ValueError as exc:
            raise ValueError("live event cursor must be an integer") from exc
        if cursor_value < 0:
            raise ValueError("live event cursor must not be negative")
        where = [
            "workspace_id = ?",
            "live_session_id = ?",
            "rowid > ?",
        ]
        params: list[Any] = [workspace_id, live_session_id, cursor_value]
        if event_type:
            where.append("event_type = ?")
            params.append(event_type)
        params.append(limit)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT rowid AS event_cursor, * FROM live_events
                WHERE {" AND ".join(where)}
                ORDER BY rowid ASC
                LIMIT ?
                """,
                params,
            ).fetchall()
        next_cursor = str(rows[-1]["event_cursor"]) if rows else cursor
        return [_live_event(row) for row in rows], next_cursor


class DuplicateIdempotencyKey(RuntimeError):
    code = "ACTION_ALREADY_DISPATCHED"


class DuplicateActionId(RuntimeError):
    code = "ACTION_ALREADY_DISPATCHED"


class DuplicateDraftAction(RuntimeError):
    code = "INVALID_STATE_TRANSITION"


class ReplyActionRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create(
        self,
        *,
        workspace_id: str,
        draft_id: str,
        action_id: str,
        idempotency_key: str,
        target_url: str,
        target_fingerprint: str,
        task_id: str = "",
        run_id: str = "",
        target_comment_id: str | None = None,
        target_author_id: str | None = None,
        target_text_sha256: str = "",
        reply_sha256: str = "",
    ) -> ReplyActionRecord:
        record_id = _id("reply")
        now = _now()
        try:
            with self.database.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO reply_actions(
                        id, workspace_id, draft_id, action_id, approval_id,
                        approval_expires_at, idempotency_key, target_url,
                        target_fingerprint, status, verification_json,
                        created_at, updated_at, task_id, run_id,
                        target_comment_id, target_author_id, target_text_sha256,
                        reply_sha256, dispatch_owner, snapshot_version
                    ) VALUES (
                        ?, ?, ?, ?, NULL, NULL, ?, ?, ?, 'pending_approval', NULL, ?, ?,
                        ?, ?, ?, ?, ?, ?, NULL, NULL
                    )
                    """,
                    (
                        record_id,
                        workspace_id,
                        draft_id,
                        action_id,
                        idempotency_key,
                        target_url,
                        target_fingerprint,
                        now,
                        now,
                        task_id,
                        run_id,
                        target_comment_id,
                        target_author_id,
                        target_text_sha256,
                        reply_sha256,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM reply_actions WHERE id = ?", (record_id,)
                ).fetchone()
        except sqlite3.IntegrityError as exc:
            with self.database.connection() as conn:
                duplicate_action = conn.execute(
                    """
                    SELECT id FROM reply_actions
                    WHERE workspace_id = ? AND action_id = ?
                    """,
                    (workspace_id, action_id),
                ).fetchone()
                duplicate = conn.execute(
                    """
                    SELECT id FROM reply_actions
                    WHERE workspace_id = ? AND idempotency_key = ?
                    """,
                    (workspace_id, idempotency_key),
                ).fetchone()
                duplicate_draft = conn.execute(
                    """
                    SELECT id FROM reply_actions
                    WHERE workspace_id = ? AND draft_id = ?
                    """,
                    (workspace_id, draft_id),
                ).fetchone()
            if duplicate_action is not None:
                raise DuplicateActionId(action_id) from exc
            if duplicate is not None:
                raise DuplicateIdempotencyKey(idempotency_key) from exc
            if duplicate_draft is not None:
                raise DuplicateDraftAction(draft_id) from exc
            raise
        return _reply_action(row)

    def get(self, workspace_id: str, action_id: str) -> ReplyActionRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM reply_actions
                WHERE workspace_id = ? AND action_id = ?
                """,
                (workspace_id, action_id),
            ).fetchone()
        if row is None:
            raise KeyError(action_id)
        return _reply_action(row)

    def get_by_draft(
        self, workspace_id: str, draft_id: str
    ) -> ReplyActionRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM reply_actions
                WHERE workspace_id = ? AND draft_id = ?
                """,
                (workspace_id, draft_id),
            ).fetchone()
        return _reply_action(row) if row is not None else None

    def list(
        self,
        workspace_id: str,
        *,
        cursor: str | None,
        limit: int,
        status: str | None = None,
    ) -> tuple[list[ReplyActionRecord], str | None]:
        try:
            offset = int(cursor or "0")
        except ValueError as exc:
            raise ValueError("reply action cursor must be an integer") from exc
        if offset < 0:
            raise ValueError("reply action cursor must not be negative")
        clauses = ["workspace_id = ?"]
        params: list[Any] = [workspace_id]
        if status:
            clauses.append("status = ?")
            params.append(status)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM reply_actions
                WHERE {" AND ".join(clauses)}
                ORDER BY created_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit + 1, offset],
            ).fetchall()
        page = rows[:limit]
        next_cursor = str(offset + limit) if len(rows) > limit else None
        return [_reply_action(row) for row in page], next_cursor

    def approve(
        self,
        *,
        workspace_id: str,
        action_id: str,
        approval_id: str,
        approval_expires_at: str,
        idempotency_key: str,
    ) -> ReplyActionRecord:
        now = _now()
        with self.database.transaction() as conn:
            current = conn.execute(
                """
                SELECT * FROM reply_actions
                WHERE workspace_id = ? AND action_id = ?
                """,
                (workspace_id, action_id),
            ).fetchone()
            if current is None:
                raise KeyError(action_id)
            if current["status"] == "pending_approval":
                require_reply_action_transition("pending_approval", "approved")
            elif current["status"] != "approved":
                raise InvalidStateTransition(
                    "reply action", current["status"], "approved"
                )
            try:
                conn.execute(
                    """
                    UPDATE reply_actions
                    SET approval_id = ?, approval_expires_at = ?,
                        idempotency_key = ?, status = 'approved', updated_at = ?
                    WHERE workspace_id = ? AND action_id = ?
                    """,
                    (
                        approval_id,
                        approval_expires_at,
                        idempotency_key,
                        now,
                        workspace_id,
                        action_id,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateIdempotencyKey(idempotency_key) from exc
            row = conn.execute(
                """
                SELECT * FROM reply_actions
                WHERE workspace_id = ? AND action_id = ?
                """,
                (workspace_id, action_id),
            ).fetchone()
        return _reply_action(row)

    def claim_target_verified(
        self,
        *,
        workspace_id: str,
        action_id: str,
        approval_id: str,
        dispatch_owner: str,
        snapshot_version: str,
    ) -> ReplyActionRecord:
        require_reply_action_transition("approved", "target_verified")
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE reply_actions
                SET status = 'target_verified', dispatch_owner = ?,
                    snapshot_version = ?, updated_at = ?
                WHERE workspace_id = ? AND action_id = ?
                  AND status = 'approved' AND approval_id = ?
                """,
                (
                    dispatch_owner,
                    snapshot_version,
                    _now(),
                    workspace_id,
                    action_id,
                    approval_id,
                ),
            )
            if result.rowcount != 1:
                row = conn.execute(
                    """
                    SELECT status FROM reply_actions
                    WHERE workspace_id = ? AND action_id = ?
                    """,
                    (workspace_id, action_id),
                ).fetchone()
                if row is None:
                    raise KeyError(action_id)
                raise InvalidStateTransition(
                    "reply action", row["status"], "target_verified"
                )
            row = conn.execute(
                """
                SELECT * FROM reply_actions
                WHERE workspace_id = ? AND action_id = ?
                """,
                (workspace_id, action_id),
            ).fetchone()
        return _reply_action(row)

    def mark_dispatched(
        self,
        *,
        workspace_id: str,
        action_id: str,
        dispatch_owner: str,
    ) -> ReplyActionRecord:
        require_reply_action_transition("target_verified", "dispatched")
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE reply_actions
                SET status = 'dispatched', updated_at = ?
                WHERE workspace_id = ? AND action_id = ?
                  AND status = 'target_verified' AND dispatch_owner = ?
                """,
                (_now(), workspace_id, action_id, dispatch_owner),
            )
            if result.rowcount != 1:
                row = conn.execute(
                    """
                    SELECT status FROM reply_actions
                    WHERE workspace_id = ? AND action_id = ?
                    """,
                    (workspace_id, action_id),
                ).fetchone()
                if row is None:
                    raise KeyError(action_id)
                raise InvalidStateTransition(
                    "reply action", row["status"], "dispatched"
                )
            row = conn.execute(
                """
                SELECT * FROM reply_actions
                WHERE workspace_id = ? AND action_id = ?
                """,
                (workspace_id, action_id),
            ).fetchone()
        return _reply_action(row)

    def finalize(
        self,
        *,
        workspace_id: str,
        action_id: str,
        target: str,
        verification: dict[str, Any],
        allowed_from: tuple[str, ...] = ("dispatched",),
    ) -> ReplyActionRecord:
        with self.database.transaction() as conn:
            current = conn.execute(
                """
                SELECT * FROM reply_actions
                WHERE workspace_id = ? AND action_id = ?
                """,
                (workspace_id, action_id),
            ).fetchone()
            if current is None:
                raise KeyError(action_id)
            if current["status"] == target == "verified":
                return _reply_action(current)
            if current["status"] not in allowed_from:
                raise InvalidStateTransition("reply action", current["status"], target)
            require_reply_action_transition(current["status"], target)
            conn.execute(
                """
                UPDATE reply_actions
                SET status = ?, verification_json = ?, updated_at = ?
                WHERE workspace_id = ? AND action_id = ?
                """,
                (
                    target,
                    _json(verification),
                    _now(),
                    workspace_id,
                    action_id,
                ),
            )
            row = conn.execute(
                """
                SELECT * FROM reply_actions
                WHERE workspace_id = ? AND action_id = ?
                """,
                (workspace_id, action_id),
            ).fetchone()
        return _reply_action(row)


class AuditEventRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def append(
        self,
        *,
        workspace_id: str,
        actor: str,
        action: str,
        target: str,
        result: str,
        payload: dict[str, Any],
    ) -> AuditEventRecord:
        record_id = _id("audit")
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, actor, action, target, result,
                    payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    actor,
                    action,
                    target,
                    result,
                    _json(payload),
                    _now(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM audit_events WHERE id = ?", (record_id,)
            ).fetchone()
        return _audit_event(row)

    def list_for_target(self, workspace_id: str, target: str) -> list[AuditEventRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM audit_events
                WHERE workspace_id = ? AND target = ?
                ORDER BY created_at, id
                """,
                (workspace_id, target),
            ).fetchall()
        return [_audit_event(row) for row in rows]

class AnalysisRunRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create(
        self,
        *,
        workspace_id: str,
        collection_job_id: str,
        model_ref: str,
        taxonomy_version: str,
        prompt_version: str,
        trigger_kind: str,
        comparison_key: str,
        input_count: int = 0,
        status: str = "queued",
    ) -> AnalysisRunRecord:
        record_id = _id("analysis")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO analysis_runs(
                    id, workspace_id, collection_job_id, status, model_ref,
                    taxonomy_version, prompt_version, trigger_kind, comparison_key,
                    eligible_for_trend, input_count, analyzed_count, failed_count,
                    error_code, error_message, started_at, completed_at,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, 0, NULL, NULL, NULL, NULL, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    collection_job_id,
                    status,
                    model_ref,
                    taxonomy_version,
                    prompt_version,
                    trigger_kind,
                    comparison_key,
                    input_count,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM analysis_runs WHERE id = ?", (record_id,)
            ).fetchone()
        return _analysis_run(row)

    def get(self, workspace_id: str, analysis_run_id: str) -> AnalysisRunRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM analysis_runs WHERE workspace_id = ? AND id = ?",
                (workspace_id, analysis_run_id),
            ).fetchone()
        if row is None:
            raise KeyError(analysis_run_id)
        return _analysis_run(row)

    def list(
        self,
        workspace_id: str,
        *,
        collection_job_id: str | None = None,
        limit: int = 50,
    ) -> list[AnalysisRunRecord]:
        clauses = ["workspace_id = ?"]
        params: list[Any] = [workspace_id]
        if collection_job_id is not None:
            clauses.append("collection_job_id = ?")
            params.append(collection_job_id)
        params.append(limit)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM analysis_runs
                WHERE {" AND ".join(clauses)}
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [_analysis_run(row) for row in rows]

    def latest_for_job(
        self, workspace_id: str, collection_job_id: str
    ) -> AnalysisRunRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM analysis_runs
                WHERE workspace_id = ? AND collection_job_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """,
                (workspace_id, collection_job_id),
            ).fetchone()
        return _analysis_run(row) if row is not None else None

    def active_for_job(
        self, workspace_id: str, collection_job_id: str
    ) -> AnalysisRunRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM analysis_runs
                WHERE workspace_id = ? AND collection_job_id = ?
                    AND status IN ('queued', 'running')
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """,
                (workspace_id, collection_job_id),
            ).fetchone()
        return _analysis_run(row) if row is not None else None

    def mark_running(
        self, workspace_id: str, analysis_run_id: str, *, input_count: int
    ) -> AnalysisRunRecord:
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE analysis_runs
                SET status = 'running',
                    input_count = ?,
                    started_at = COALESCE(started_at, ?),
                    updated_at = ?
                WHERE workspace_id = ? AND id = ? AND status IN ('queued', 'running')
                """,
                (input_count, now, now, workspace_id, analysis_run_id),
            )
            if result.rowcount != 1:
                raise KeyError(analysis_run_id)
            row = conn.execute(
                "SELECT * FROM analysis_runs WHERE id = ?", (analysis_run_id,)
            ).fetchone()
        return _analysis_run(row)

    def finish(
        self,
        workspace_id: str,
        analysis_run_id: str,
        *,
        status: str,
        analyzed_count: int,
        failed_count: int,
        eligible_for_trend: bool,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> AnalysisRunRecord:
        if status not in {"completed", "partial", "failed", "cancelled"}:
            raise ValueError("unsupported analysis run finish status")
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE analysis_runs
                SET status = ?,
                    analyzed_count = ?,
                    failed_count = ?,
                    eligible_for_trend = ?,
                    error_code = ?,
                    error_message = ?,
                    completed_at = ?,
                    updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    status,
                    analyzed_count,
                    failed_count,
                    1 if eligible_for_trend else 0,
                    error_code,
                    error_message,
                    now,
                    now,
                    workspace_id,
                    analysis_run_id,
                ),
            )
            if result.rowcount != 1:
                raise KeyError(analysis_run_id)
            row = conn.execute(
                "SELECT * FROM analysis_runs WHERE id = ?", (analysis_run_id,)
            ).fetchone()
        return _analysis_run(row)


class CommentInsightRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create(
        self,
        *,
        workspace_id: str,
        analysis_run_id: str,
        comment_id: str,
        demand_type: str,
        intent_score: int,
        is_real_demand: bool,
        confidence: float,
        evidence_spans: list[str],
        rationale: str,
        intent_labels: list[str],
        risk_labels: list[str],
        model_ref: str,
    ) -> CommentInsightRecord:
        record_id = _id("insight")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO comment_insights(
                    id, workspace_id, analysis_run_id, comment_id, demand_type,
                    intent_score, is_real_demand, confidence, evidence_spans_json,
                    rationale, intent_labels_json, risk_labels_json, model_ref,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    analysis_run_id,
                    comment_id,
                    demand_type,
                    intent_score,
                    1 if is_real_demand else 0,
                    confidence,
                    _json(evidence_spans),
                    rationale,
                    _json(intent_labels),
                    _json(risk_labels),
                    model_ref,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM comment_insights WHERE id = ?", (record_id,)
            ).fetchone()
        return _comment_insight(row)

    def get(self, workspace_id: str, insight_id: str) -> CommentInsightRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM comment_insights WHERE workspace_id = ? AND id = ?",
                (workspace_id, insight_id),
            ).fetchone()
        if row is None:
            raise KeyError(insight_id)
        return _comment_insight(row)

    def get_for_run_comment(
        self, workspace_id: str, analysis_run_id: str, comment_id: str
    ) -> CommentInsightRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM comment_insights
                WHERE workspace_id = ? AND analysis_run_id = ? AND comment_id = ?
                """,
                (workspace_id, analysis_run_id, comment_id),
            ).fetchone()
        return _comment_insight(row) if row is not None else None

    def list(
        self,
        workspace_id: str,
        *,
        analysis_run_id: str | None = None,
        collection_job_id: str | None = None,
        demand_type: str | None = None,
        min_confidence: float | None = None,
        review_status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[CommentInsightRecord], int | None]:
        clauses = ["comment_insights.workspace_id = ?"]
        params: list[Any] = [workspace_id]
        joins = ""
        if analysis_run_id is not None:
            clauses.append("comment_insights.analysis_run_id = ?")
            params.append(analysis_run_id)
        if collection_job_id is not None:
            joins += """
                JOIN analysis_runs
                  ON analysis_runs.id = comment_insights.analysis_run_id
                 AND analysis_runs.workspace_id = comment_insights.workspace_id
            """
            clauses.append("analysis_runs.collection_job_id = ?")
            params.append(collection_job_id)
        if demand_type is not None:
            clauses.append("comment_insights.demand_type = ?")
            params.append(demand_type)
        if min_confidence is not None:
            clauses.append("comment_insights.confidence >= ?")
            params.append(min_confidence)
        if review_status == "reviewed":
            clauses.append(
                """
                EXISTS (
                    SELECT 1 FROM insight_reviews
                    WHERE insight_reviews.comment_insight_id = comment_insights.id
                )
                """
            )
        elif review_status == "unreviewed":
            clauses.append(
                """
                NOT EXISTS (
                    SELECT 1 FROM insight_reviews
                    WHERE insight_reviews.comment_insight_id = comment_insights.id
                )
                """
            )
        params.extend([limit + 1, offset])
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT comment_insights.*
                FROM comment_insights
                {joins}
                WHERE {" AND ".join(clauses)}
                ORDER BY comment_insights.intent_score DESC,
                         comment_insights.created_at DESC,
                         comment_insights.id DESC
                LIMIT ? OFFSET ?
                """,
                params,
            ).fetchall()
        has_more = len(rows) > limit
        items = [_comment_insight(row) for row in rows[:limit]]
        return items, offset + limit if has_more else None

    def list_for_run(
        self, workspace_id: str, analysis_run_id: str
    ) -> list[CommentInsightRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM comment_insights
                WHERE workspace_id = ? AND analysis_run_id = ?
                ORDER BY created_at, id
                """,
                (workspace_id, analysis_run_id),
            ).fetchall()
        return [_comment_insight(row) for row in rows]


class DemandClusterRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def replace_for_run(
        self,
        *,
        workspace_id: str,
        analysis_run_id: str,
        clusters: list[dict[str, Any]],
    ) -> list[DemandClusterRecord]:
        now = _now()
        with self.database.transaction() as conn:
            existing_ids = [
                row["id"]
                for row in conn.execute(
                    """
                    SELECT id FROM demand_clusters
                    WHERE workspace_id = ? AND analysis_run_id = ?
                    """,
                    (workspace_id, analysis_run_id),
                ).fetchall()
            ]
            if existing_ids:
                placeholders = ",".join("?" for _ in existing_ids)
                conn.execute(
                    f"DELETE FROM demand_cluster_members WHERE demand_cluster_id IN ({placeholders})",
                    tuple(existing_ids),
                )
                conn.execute(
                    "DELETE FROM demand_clusters WHERE workspace_id = ? AND analysis_run_id = ?",
                    (workspace_id, analysis_run_id),
                )
            for cluster in clusters:
                cluster_id = _id("cluster")
                conn.execute(
                    """
                    INSERT INTO demand_clusters(
                        id, workspace_id, analysis_run_id, cluster_key, name,
                        summary, support_count, support_rate, average_confidence,
                        risk_distribution_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cluster_id,
                        workspace_id,
                        analysis_run_id,
                        cluster["cluster_key"],
                        cluster["name"],
                        cluster["summary"],
                        cluster["support_count"],
                        cluster["support_rate"],
                        cluster["average_confidence"],
                        _json(cluster["risk_distribution"]),
                        now,
                        now,
                    ),
                )
                for insight_id, weight in cluster["members"]:
                    conn.execute(
                        """
                        INSERT INTO demand_cluster_members(
                            workspace_id, demand_cluster_id, comment_insight_id,
                            member_weight, created_at
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (workspace_id, cluster_id, insight_id, weight, now),
                    )
            rows = conn.execute(
                """
                SELECT * FROM demand_clusters
                WHERE workspace_id = ? AND analysis_run_id = ?
                ORDER BY support_count DESC, support_rate DESC, cluster_key
                """,
                (workspace_id, analysis_run_id),
            ).fetchall()
        return [_demand_cluster(row) for row in rows]

    def list_for_runs(
        self, workspace_id: str, analysis_run_ids: list[str]
    ) -> list[DemandClusterRecord]:
        if not analysis_run_ids:
            return []
        placeholders = ",".join("?" for _ in analysis_run_ids)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM demand_clusters
                WHERE workspace_id = ? AND analysis_run_id IN ({placeholders})
                ORDER BY analysis_run_id, support_count DESC, cluster_key
                """,
                [workspace_id, *analysis_run_ids],
            ).fetchall()
        return [_demand_cluster(row) for row in rows]

    def list_evidence(
        self,
        workspace_id: str,
        demand_cluster_id: str,
        *,
        limit: int = 3,
    ) -> list[tuple[DemandClusterMemberRecord, CommentInsightRecord]]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    demand_cluster_members.workspace_id AS member_workspace_id,
                    demand_cluster_members.demand_cluster_id,
                    demand_cluster_members.comment_insight_id,
                    demand_cluster_members.member_weight,
                    demand_cluster_members.created_at AS member_created_at,
                    comment_insights.*
                FROM demand_cluster_members
                JOIN comment_insights
                  ON comment_insights.id = demand_cluster_members.comment_insight_id
                 AND comment_insights.workspace_id = demand_cluster_members.workspace_id
                WHERE demand_cluster_members.workspace_id = ?
                  AND demand_cluster_members.demand_cluster_id = ?
                ORDER BY demand_cluster_members.member_weight DESC,
                         comment_insights.confidence DESC,
                         comment_insights.id
                LIMIT ?
                """,
                (workspace_id, demand_cluster_id, limit),
            ).fetchall()
        result = []
        for row in rows:
            member = DemandClusterMemberRecord(
                workspace_id=row["member_workspace_id"],
                demand_cluster_id=row["demand_cluster_id"],
                comment_insight_id=row["comment_insight_id"],
                member_weight=float(row["member_weight"]),
                created_at=row["member_created_at"],
            )
            result.append((member, _comment_insight(row)))
        return result


class ResearchProjectRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create(
        self,
        *,
        workspace_id: str,
        name: str,
        industry: str,
        target_audience: str,
        keywords: list[str],
        excluded_keywords: list[str],
        source_kinds: list[str],
        works_limit: int,
        comments_per_work: int,
    ) -> ResearchProjectRecord:
        record_id = _id("research_project")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO research_projects(
                    id, workspace_id, name, industry, target_audience,
                    keywords_json, excluded_keywords_json, source_kinds_json,
                    works_limit, comments_per_work, created_at, updated_at, archived_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    record_id, workspace_id, name, industry, target_audience,
                    _json(keywords), _json(excluded_keywords), _json(source_kinds),
                    works_limit, comments_per_work, now, now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM research_projects WHERE id = ?", (record_id,)
            ).fetchone()
        return _research_project(row)

    def get(self, workspace_id: str, project_id: str) -> ResearchProjectRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM research_projects WHERE workspace_id = ? AND id = ?",
                (workspace_id, project_id),
            ).fetchone()
        if row is None:
            raise KeyError(project_id)
        return _research_project(row)

    def list(
        self, workspace_id: str, *, include_archived: bool = False, limit: int = 100
    ) -> list[ResearchProjectRecord]:
        clauses = ["workspace_id = ?"]
        params: list[Any] = [workspace_id]
        if not include_archived:
            clauses.append("archived_at IS NULL")
        params.append(limit)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM research_projects
                WHERE {' AND '.join(clauses)}
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [_research_project(row) for row in rows]


class DemandAiBriefRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def upsert(
        self,
        *,
        workspace_id: str,
        analysis_run_id: str,
        status: str,
        model_ref: str | None,
        prompt_version: str,
        payload: dict[str, Any],
        error_message: str | None = None,
        stale: bool = False,
    ) -> DemandAiBriefRecord:
        record_id = _id("demand_brief")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO demand_ai_briefs(
                    id, workspace_id, analysis_run_id, status, model_ref,
                    prompt_version, payload_json, error_message, stale, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, analysis_run_id) DO UPDATE SET
                    status = excluded.status,
                    model_ref = excluded.model_ref,
                    prompt_version = excluded.prompt_version,
                    payload_json = excluded.payload_json,
                    error_message = excluded.error_message,
                    stale = excluded.stale,
                    updated_at = excluded.updated_at
                """,
                (
                    record_id, workspace_id, analysis_run_id, status, model_ref,
                    prompt_version, _json(payload), error_message, 1 if stale else 0, now, now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM demand_ai_briefs WHERE workspace_id = ? AND analysis_run_id = ?",
                (workspace_id, analysis_run_id),
            ).fetchone()
        return _demand_ai_brief(row)

    def get_for_run(
        self, workspace_id: str, analysis_run_id: str
    ) -> DemandAiBriefRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM demand_ai_briefs WHERE workspace_id = ? AND analysis_run_id = ?",
                (workspace_id, analysis_run_id),
            ).fetchone()
        return _demand_ai_brief(row) if row is not None else None

    def mark_stale(self, workspace_id: str, analysis_run_id: str) -> None:
        with self.database.transaction() as conn:
            conn.execute(
                """
                UPDATE demand_ai_briefs SET stale = 1, updated_at = ?
                WHERE workspace_id = ? AND analysis_run_id = ?
                """,
                (_now(), workspace_id, analysis_run_id),
            )


class InsightReviewRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def append(
        self,
        *,
        workspace_id: str,
        comment_insight_id: str,
        reviewer: str,
        previous: dict[str, Any],
        next_value: dict[str, Any],
        note: str = "",
    ) -> InsightReviewRecord:
        record_id = _id("review")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO insight_reviews(
                    id, workspace_id, comment_insight_id, reviewer,
                    previous_json, next_json, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    comment_insight_id,
                    reviewer,
                    _json(previous),
                    _json(next_value),
                    note,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM insight_reviews WHERE id = ?", (record_id,)
            ).fetchone()
        return _insight_review(row)

    def list_for_insight(
        self, workspace_id: str, comment_insight_id: str
    ) -> list[InsightReviewRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM insight_reviews
                WHERE workspace_id = ? AND comment_insight_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (workspace_id, comment_insight_id),
            ).fetchall()
        return [_insight_review(row) for row in rows]

    def latest_for_insight(
        self, workspace_id: str, comment_insight_id: str
    ) -> InsightReviewRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM insight_reviews
                WHERE workspace_id = ? AND comment_insight_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """,
                (workspace_id, comment_insight_id),
            ).fetchone()
        return _insight_review(row) if row is not None else None

class ReportExportRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create(
        self,
        *,
        workspace_id: str,
        status: str,
        collection_job_ids: list[str],
        analysis_run_ids: list[str],
        sheet_names: list[str],
        field_keys: list[str],
        counts: dict[str, Any],
        include_partial_analysis: bool,
        filename: str,
        relative_path: str | None = None,
        byte_size: int | None = None,
        sha256: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        completed_at: str | None = None,
    ) -> ReportExportRecord:
        record_id = _id("export")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO report_exports(
                    id, workspace_id, status, collection_job_ids_json,
                    analysis_run_ids_json, sheet_names_json, field_keys_json,
                    counts_json, include_partial_analysis, filename, relative_path,
                    byte_size, sha256, error_code, error_message, created_at,
                    updated_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    status,
                    _json(collection_job_ids),
                    _json(analysis_run_ids),
                    _json(sheet_names),
                    _json(field_keys),
                    _json(counts),
                    1 if include_partial_analysis else 0,
                    filename,
                    relative_path,
                    byte_size,
                    sha256,
                    error_code,
                    error_message,
                    now,
                    now,
                    completed_at,
                ),
            )
            row = conn.execute(
                "SELECT * FROM report_exports WHERE id = ?", (record_id,)
            ).fetchone()
        return _report_export(row)

    def get(self, workspace_id: str, export_id: str) -> ReportExportRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM report_exports WHERE workspace_id = ? AND id = ?",
                (workspace_id, export_id),
            ).fetchone()
        if row is None:
            raise KeyError(export_id)
        return _report_export(row)

    def list(self, workspace_id: str, *, limit: int = 50) -> list[ReportExportRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM report_exports
                WHERE workspace_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall()
        return [_report_export(row) for row in rows]

    def mark_completed(
        self,
        workspace_id: str,
        export_id: str,
        *,
        relative_path: str,
        byte_size: int,
        sha256: str,
        counts: dict[str, Any],
    ) -> ReportExportRecord:
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE report_exports
                SET status = 'completed',
                    relative_path = ?,
                    byte_size = ?,
                    sha256 = ?,
                    counts_json = ?,
                    error_code = NULL,
                    error_message = NULL,
                    completed_at = ?,
                    updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    relative_path,
                    byte_size,
                    sha256,
                    _json(counts),
                    now,
                    now,
                    workspace_id,
                    export_id,
                ),
            )
            if result.rowcount != 1:
                raise KeyError(export_id)
            row = conn.execute(
                "SELECT * FROM report_exports WHERE id = ?", (export_id,)
            ).fetchone()
        return _report_export(row)

    def mark_failed(
        self,
        workspace_id: str,
        export_id: str,
        *,
        error_code: str,
        error_message: str,
    ) -> ReportExportRecord:
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE report_exports
                SET status = 'failed',
                    error_code = ?,
                    error_message = ?,
                    completed_at = ?,
                    updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (error_code, error_message, now, now, workspace_id, export_id),
            )
            if result.rowcount != 1:
                raise KeyError(export_id)
            row = conn.execute(
                "SELECT * FROM report_exports WHERE id = ?", (export_id,)
            ).fetchone()
        return _report_export(row)

class BenchmarkRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create_account(
        self,
        *,
        workspace_id: str,
        profile_url: str,
        platform: str = "douyin",
        platform_account_id: str | None = None,
        display_name: str | None = None,
        research_status: str = "ready",
    ) -> BenchmarkAccountRecord:
        record_id = _id("benchmark")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO benchmark_accounts(
                    id, workspace_id, platform, platform_account_id, profile_url,
                    display_name, research_status, last_error_code, last_error_message,
                    archived_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    platform,
                    platform_account_id,
                    profile_url,
                    display_name,
                    research_status,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM benchmark_accounts WHERE id = ?", (record_id,)
            ).fetchone()
        return _benchmark_account(row)

    def get_account(self, workspace_id: str, account_id: str) -> BenchmarkAccountRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM benchmark_accounts WHERE workspace_id = ? AND id = ?",
                (workspace_id, account_id),
            ).fetchone()
        if row is None:
            raise KeyError(account_id)
        return _benchmark_account(row)

    def get_account_by_url(
        self, workspace_id: str, profile_url: str
    ) -> BenchmarkAccountRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM benchmark_accounts
                WHERE workspace_id = ? AND profile_url = ?
                """,
                (workspace_id, profile_url),
            ).fetchone()
        return _benchmark_account(row) if row is not None else None

    def list_accounts(
        self, workspace_id: str, *, include_archived: bool = False, limit: int = 50
    ) -> list[BenchmarkAccountRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM benchmark_accounts
                WHERE workspace_id = ?
                  AND (? = 1 OR archived_at IS NULL)
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
                """,
                (workspace_id, int(include_archived), limit),
            ).fetchall()
        return [_benchmark_account(row) for row in rows]

    def set_account_archived(
        self, workspace_id: str, account_id: str, *, archived: bool
    ) -> BenchmarkAccountRecord:
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE benchmark_accounts
                SET archived_at = ?, updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (now if archived else None, now, workspace_id, account_id),
            )
            if result.rowcount != 1:
                raise KeyError(account_id)
            row = conn.execute("SELECT * FROM benchmark_accounts WHERE id = ?", (account_id,)).fetchone()
        return _benchmark_account(row)

    def delete_account(self, workspace_id: str, account_id: str) -> None:
        with self.database.transaction() as conn:
            exists = conn.execute(
                "SELECT 1 FROM benchmark_accounts WHERE workspace_id = ? AND id = ?",
                (workspace_id, account_id),
            ).fetchone()
            if exists is None:
                raise KeyError(account_id)
            conn.execute(
                """
                DELETE FROM benchmark_item_snapshots
                WHERE workspace_id = ? AND benchmark_snapshot_id IN (
                    SELECT id FROM benchmark_snapshots
                    WHERE workspace_id = ? AND benchmark_account_id = ?
                )
                """,
                (workspace_id, workspace_id, account_id),
            )
            conn.execute(
                "DELETE FROM benchmark_snapshots WHERE workspace_id = ? AND benchmark_account_id = ?",
                (workspace_id, account_id),
            )
            conn.execute(
                "DELETE FROM benchmark_accounts WHERE workspace_id = ? AND id = ?",
                (workspace_id, account_id),
            )

    def update_account_status(
        self,
        workspace_id: str,
        account_id: str,
        *,
        research_status: str,
        display_name: str | None = None,
        platform_account_id: str | None = None,
        last_error_code: str | None = None,
        last_error_message: str | None = None,
    ) -> BenchmarkAccountRecord:
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE benchmark_accounts
                SET research_status = ?,
                    display_name = COALESCE(?, display_name),
                    platform_account_id = COALESCE(?, platform_account_id),
                    last_error_code = ?,
                    last_error_message = ?,
                    updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    research_status,
                    display_name,
                    platform_account_id,
                    last_error_code,
                    last_error_message,
                    now,
                    workspace_id,
                    account_id,
                ),
            )
            if result.rowcount != 1:
                raise KeyError(account_id)
            row = conn.execute(
                "SELECT * FROM benchmark_accounts WHERE id = ?", (account_id,)
            ).fetchone()
        return _benchmark_account(row)

    def create_snapshot(
        self,
        *,
        workspace_id: str,
        benchmark_account_id: str,
        status: str,
        source: str,
        capability_code: str | None = None,
        coverage: dict[str, Any] | None = None,
        summary: dict[str, Any] | None = None,
    ) -> BenchmarkSnapshotRecord:
        record_id = _id("bsnap")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO benchmark_snapshots(
                    id, workspace_id, benchmark_account_id, status, source,
                    capability_code, follower_count, following_count, total_favorited,
                    aweme_count, works_collected, comments_collected, coverage_json,
                    summary_json, data_as_of, error_code, error_message, started_at,
                    completed_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, NULL, NULL, 0, 0, ?, ?, NULL, NULL, NULL, ?, NULL, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    benchmark_account_id,
                    status,
                    source,
                    capability_code,
                    _json(coverage or {}),
                    _json(summary or {}),
                    now if status in {"running", "queued"} else None,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM benchmark_snapshots WHERE id = ?", (record_id,)
            ).fetchone()
        return _benchmark_snapshot(row)

    def finish_snapshot(
        self,
        workspace_id: str,
        snapshot_id: str,
        *,
        status: str,
        source: str | None = None,
        follower_count: int | None = None,
        following_count: int | None = None,
        total_favorited: int | None = None,
        aweme_count: int | None = None,
        works_collected: int = 0,
        comments_collected: int = 0,
        coverage: dict[str, Any] | None = None,
        summary: dict[str, Any] | None = None,
        data_as_of: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        capability_code: str | None = None,
    ) -> BenchmarkSnapshotRecord:
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE benchmark_snapshots
                SET status = ?,
                    source = COALESCE(?, source),
                    capability_code = COALESCE(?, capability_code),
                    follower_count = ?,
                    following_count = ?,
                    total_favorited = ?,
                    aweme_count = ?,
                    works_collected = ?,
                    comments_collected = ?,
                    coverage_json = ?,
                    summary_json = ?,
                    data_as_of = ?,
                    error_code = ?,
                    error_message = ?,
                    completed_at = ?,
                    updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    status,
                    source,
                    capability_code,
                    follower_count,
                    following_count,
                    total_favorited,
                    aweme_count,
                    works_collected,
                    comments_collected,
                    _json(coverage or {}),
                    _json(summary or {}),
                    data_as_of,
                    error_code,
                    error_message,
                    now,
                    now,
                    workspace_id,
                    snapshot_id,
                ),
            )
            if result.rowcount != 1:
                raise KeyError(snapshot_id)
            row = conn.execute(
                "SELECT * FROM benchmark_snapshots WHERE id = ?", (snapshot_id,)
            ).fetchone()
        return _benchmark_snapshot(row)

    def latest_snapshot(
        self, workspace_id: str, account_id: str
    ) -> BenchmarkSnapshotRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM benchmark_snapshots
                WHERE workspace_id = ? AND benchmark_account_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """,
                (workspace_id, account_id),
            ).fetchone()
        return _benchmark_snapshot(row) if row is not None else None

    def list_item_snapshots(
        self, workspace_id: str, snapshot_id: str
    ) -> list[BenchmarkItemSnapshotRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM benchmark_item_snapshots
                WHERE workspace_id = ? AND benchmark_snapshot_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (workspace_id, snapshot_id),
            ).fetchall()
        return [_benchmark_item_snapshot(row) for row in rows]

    def create_item_snapshot(
        self,
        *,
        workspace_id: str,
        benchmark_snapshot_id: str,
        content_item_id: str | None = None,
        platform_item_id: str | None = None,
        title: str | None = None,
        url: str | None = None,
        digg_count: int | None = None,
        comment_count: int | None = None,
        share_count: int | None = None,
        collect_count: int | None = None,
        play_count: int | None = None,
        cover_url: str | None = None,
        download_url: str | None = None,
        is_viral: bool = False,
        viral_reason: str | None = None,
        source: str | None = None,
        data_as_of: str | None = None,
        published_at: str | None = None,
        raw_ref: str | None = None,
    ) -> BenchmarkItemSnapshotRecord:
        record_id = _id("bitem")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO benchmark_item_snapshots(
                    id, workspace_id, benchmark_snapshot_id, content_item_id,
                    platform_item_id, title, url, digg_count, comment_count,
                    share_count, collect_count, play_count, cover_url, download_url, is_viral,
                    viral_reason, source, data_as_of, published_at, raw_ref, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    benchmark_snapshot_id,
                    content_item_id,
                    platform_item_id,
                    title,
                    url,
                    digg_count,
                    comment_count,
                    share_count,
                    collect_count,
                    play_count,
                    cover_url,
                    download_url,
                    1 if is_viral else 0,
                    viral_reason,
                    source,
                    data_as_of,
                    published_at,
                    raw_ref,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM benchmark_item_snapshots WHERE id = ?", (record_id,)
            ).fetchone()
        return _benchmark_item_snapshot(row)


class MessageRuleRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create(
        self,
        *,
        workspace_id: str,
        name: str,
        keywords: list[str],
        normalized_keywords: list[str],
        reply_template: str,
        enabled: bool = True,
    ) -> MessageRuleRecord:
        record_id = _id("rule")
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT INTO message_rules(
                    id, workspace_id, name, keywords_json,
                    normalized_keywords_json, reply_template, version,
                    enabled, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    name,
                    _json(keywords),
                    _json(normalized_keywords),
                    reply_template,
                    int(enabled),
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM message_rules WHERE id = ?", (record_id,)
            ).fetchone()
        return _message_rule(row)

    def get(self, workspace_id: str, rule_id: str) -> MessageRuleRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM message_rules
                WHERE workspace_id = ? AND id = ?
                """,
                (workspace_id, rule_id),
            ).fetchone()
        if row is None:
            raise KeyError(rule_id)
        return _message_rule(row)

    def get_by_name(
        self, workspace_id: str, name: str
    ) -> MessageRuleRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM message_rules
                WHERE workspace_id = ? AND name = ?
                """,
                (workspace_id, name),
            ).fetchone()
        return _message_rule(row) if row is not None else None

    def list(self, workspace_id: str) -> list[MessageRuleRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM message_rules
                WHERE workspace_id = ?
                ORDER BY created_at, id
                """,
                (workspace_id,),
            ).fetchall()
        return [_message_rule(row) for row in rows]

    def update(
        self,
        *,
        workspace_id: str,
        rule_id: str,
        name: str,
        keywords: list[str],
        normalized_keywords: list[str],
        reply_template: str,
        enabled: bool,
    ) -> MessageRuleRecord:
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE message_rules
                SET name = ?, keywords_json = ?, normalized_keywords_json = ?,
                    reply_template = ?, enabled = ?, version = version + 1,
                    updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    name,
                    _json(keywords),
                    _json(normalized_keywords),
                    reply_template,
                    int(enabled),
                    _now(),
                    workspace_id,
                    rule_id,
                ),
            )
            if result.rowcount != 1:
                raise KeyError(rule_id)
            row = conn.execute(
                "SELECT * FROM message_rules WHERE workspace_id = ? AND id = ?",
                (workspace_id, rule_id),
            ).fetchone()
        return _message_rule(row)


class LeadRuleMatchRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create(
        self,
        *,
        workspace_id: str,
        lead_id: str,
        live_event_id: str,
        rule: MessageRuleRecord,
        matched_keywords: list[str],
        source_text_sha256: str,
    ) -> LeadRuleMatchRecord:
        snapshot = {
            "id": rule.id,
            "name": rule.name,
            "keywords": rule.keywords,
            "normalized_keywords": rule.normalized_keywords,
            "reply_template": rule.reply_template,
            "version": rule.version,
        }
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO lead_rule_matches(
                    lead_id, workspace_id, live_event_id, message_rule_id,
                    message_rule_version, rule_snapshot_json,
                    matched_keywords_json, source_text_sha256, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lead_id,
                    workspace_id,
                    live_event_id,
                    rule.id,
                    rule.version,
                    _json(snapshot),
                    _json(matched_keywords),
                    source_text_sha256,
                    _now(),
                ),
            )
            row = conn.execute(
                """
                SELECT * FROM lead_rule_matches
                WHERE workspace_id = ? AND live_event_id = ?
                """,
                (workspace_id, live_event_id),
            ).fetchone()
        return _lead_rule_match(row)

    def get_for_lead(
        self, workspace_id: str, lead_id: str
    ) -> LeadRuleMatchRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM lead_rule_matches
                WHERE workspace_id = ? AND lead_id = ?
                """,
                (workspace_id, lead_id),
            ).fetchone()
        if row is None:
            raise KeyError(lead_id)
        return _lead_rule_match(row)


class ProfileLookupRepository:
    RETRYABLE_STATUSES = frozenset({"ambiguous", "not_found", "blocked", "failed"})
    RESULT_STATUSES = frozenset(
        {"verified", "ambiguous", "not_found", "blocked", "failed"}
    )

    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def enqueue(
        self,
        *,
        workspace_id: str,
        nickname: str,
        room_url: str,
        source: str,
        profile_url: str | None = None,
        douyin_id: str | None = None,
        lead_id: str | None = None,
        live_event_id: str | None = None,
    ) -> PublicProfileLookupRecord:
        record_id = _id("profile_lookup")
        now = _now()
        status = "verified" if profile_url and douyin_id else "queued"
        resolved_at = now if status == "verified" else None
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO native_profile_lookups(
                    id, workspace_id, lead_id, live_event_id, nickname,
                    room_url, source, status, profile_url, douyin_id,
                    attempt_count, failure_code, failure_message, claimed_at,
                    resolved_at, created_at, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    0, NULL, NULL, NULL, ?, ?, ?
                )
                """,
                (
                    record_id,
                    workspace_id,
                    lead_id,
                    live_event_id,
                    nickname,
                    room_url,
                    source,
                    status,
                    profile_url,
                    douyin_id,
                    resolved_at,
                    now,
                    now,
                ),
            )
            if lead_id is None:
                row = conn.execute(
                    "SELECT * FROM native_profile_lookups WHERE id = ?",
                    (record_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT * FROM native_profile_lookups
                    WHERE workspace_id = ? AND lead_id = ?
                    """,
                    (workspace_id, lead_id),
                ).fetchone()
        return _profile_lookup(row)

    def get(self, workspace_id: str, lookup_id: str) -> PublicProfileLookupRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM native_profile_lookups
                WHERE workspace_id = ? AND id = ?
                """,
                (workspace_id, lookup_id),
            ).fetchone()
        if row is None:
            raise KeyError(lookup_id)
        return _profile_lookup(row)

    def get_for_lead(
        self, workspace_id: str, lead_id: str
    ) -> PublicProfileLookupRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM native_profile_lookups
                WHERE workspace_id = ? AND lead_id = ?
                """,
                (workspace_id, lead_id),
            ).fetchone()
        return _profile_lookup(row) if row is not None else None

    def list_for_leads(
        self, workspace_id: str, lead_ids: list[str]
    ) -> dict[str, PublicProfileLookupRecord]:
        if not lead_ids:
            return {}
        placeholders = ",".join("?" for _ in lead_ids)
        with self.database.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM native_profile_lookups
                WHERE workspace_id = ? AND lead_id IN ({placeholders})
                """,
                (workspace_id, *lead_ids),
            ).fetchall()
        return {
            record.lead_id: record
            for row in rows
            if (record := _profile_lookup(row)).lead_id is not None
        }

    def list(
        self, workspace_id: str, *, limit: int = 50
    ) -> list[PublicProfileLookupRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM native_profile_lookups
                WHERE workspace_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall()
        return [_profile_lookup(row) for row in rows]

    def claim(
        self, *, workspace_id: str, lookup_id: str
    ) -> PublicProfileLookupRecord:
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE native_profile_lookups
                SET status = 'resolving', attempt_count = attempt_count + 1,
                    claimed_at = ?, failure_code = NULL,
                    failure_message = NULL, updated_at = ?
                WHERE workspace_id = ? AND id = ? AND status = 'queued'
                """,
                (now, now, workspace_id, lookup_id),
            )
            if result.rowcount != 1:
                current = conn.execute(
                    """
                    SELECT status FROM native_profile_lookups
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (workspace_id, lookup_id),
                ).fetchone()
                if current is None:
                    raise KeyError(lookup_id)
                raise InvalidStateTransition(
                    "profile lookup", current["status"], "resolving"
                )
            row = conn.execute(
                "SELECT * FROM native_profile_lookups WHERE id = ?",
                (lookup_id,),
            ).fetchone()
        return _profile_lookup(row)

    def resolve(
        self,
        *,
        workspace_id: str,
        lookup_id: str,
        status: str,
        profile_url: str | None = None,
        douyin_id: str | None = None,
        failure_code: str | None = None,
        failure_message: str | None = None,
    ) -> PublicProfileLookupRecord:
        if status not in self.RESULT_STATUSES:
            raise ValueError(f"unsupported lookup result status: {status}")
        if status == "verified" and (not profile_url or not douyin_id):
            raise ValueError("verified lookup requires profile_url and douyin_id")
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE native_profile_lookups
                SET status = ?, profile_url = ?, douyin_id = ?,
                    failure_code = ?, failure_message = ?, resolved_at = ?,
                    updated_at = ?
                WHERE workspace_id = ? AND id = ? AND status = 'resolving'
                """,
                (
                    status,
                    profile_url if status == "verified" else None,
                    douyin_id if status == "verified" else None,
                    failure_code,
                    failure_message,
                    now,
                    now,
                    workspace_id,
                    lookup_id,
                ),
            )
            if result.rowcount != 1:
                current = conn.execute(
                    """
                    SELECT status FROM native_profile_lookups
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (workspace_id, lookup_id),
                ).fetchone()
                if current is None:
                    raise KeyError(lookup_id)
                raise InvalidStateTransition(
                    "profile lookup", current["status"], status
                )
            row = conn.execute(
                "SELECT * FROM native_profile_lookups WHERE id = ?",
                (lookup_id,),
            ).fetchone()
        return _profile_lookup(row)

    def retry(
        self, *, workspace_id: str, lookup_id: str
    ) -> PublicProfileLookupRecord:
        now = _now()
        placeholders = ",".join("?" for _ in self.RETRYABLE_STATUSES)
        with self.database.transaction() as conn:
            result = conn.execute(
                f"""
                UPDATE native_profile_lookups
                SET status = 'queued', profile_url = NULL, douyin_id = NULL,
                    failure_code = NULL, failure_message = NULL,
                    claimed_at = NULL, resolved_at = NULL, updated_at = ?
                WHERE workspace_id = ? AND id = ?
                  AND status IN ({placeholders})
                """,
                (
                    now,
                    workspace_id,
                    lookup_id,
                    *sorted(self.RETRYABLE_STATUSES),
                ),
            )
            if result.rowcount != 1:
                current = conn.execute(
                    """
                    SELECT status FROM native_profile_lookups
                    WHERE workspace_id = ? AND id = ?
                    """,
                    (workspace_id, lookup_id),
                ).fetchone()
                if current is None:
                    raise KeyError(lookup_id)
                raise InvalidStateTransition(
                    "profile lookup", current["status"], "queued"
                )
            row = conn.execute(
                "SELECT * FROM native_profile_lookups WHERE id = ?",
                (lookup_id,),
            ).fetchone()
        return _profile_lookup(row)


class DuplicateDirectMessageAction(RuntimeError):
    code = "DIRECT_MESSAGE_ALREADY_EXISTS"


class DirectMessageActionRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def create(
        self,
        *,
        workspace_id: str,
        lead_id: str,
        lookup_id: str,
        draft_id: str,
        message_rule_id: str,
        message_rule_version: int,
        local_date: str,
        idempotency_key: str,
        target_profile_url: str,
        target_douyin_id: str,
        target_nickname: str,
        target_fingerprint: str,
        message_sha256: str,
    ) -> DirectMessageActionRecord:
        record_id = _id("dm_action")
        now = _now()
        try:
            with self.database.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO direct_message_actions(
                        id, workspace_id, lead_id, lookup_id, draft_id,
                        message_rule_id, message_rule_version, local_date,
                        idempotency_key, target_profile_url, target_douyin_id,
                        target_nickname, target_fingerprint, message_sha256,
                        status, created_at, updated_at
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        'pending_approval', ?, ?
                    )
                    """,
                    (
                        record_id,
                        workspace_id,
                        lead_id,
                        lookup_id,
                        draft_id,
                        message_rule_id,
                        message_rule_version,
                        local_date,
                        idempotency_key,
                        target_profile_url,
                        target_douyin_id,
                        target_nickname,
                        target_fingerprint,
                        message_sha256,
                        now,
                        now,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM direct_message_actions WHERE id = ?",
                    (record_id,),
                ).fetchone()
        except sqlite3.IntegrityError as exc:
            raise DuplicateDirectMessageAction(idempotency_key) from exc
        return _direct_message_action(row)

    def mark_automatic_authorization(
        self,
        *,
        workspace_id: str,
        action_id: str,
    ) -> DirectMessageActionRecord:
        """Bind an already-approved action to the persisted automation policy."""
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE direct_message_actions
                SET authorization_kind = 'automatic', updated_at = ?
                WHERE workspace_id = ? AND id = ? AND status = 'approved'
                """,
                (_now(), workspace_id, action_id),
            )
            if result.rowcount != 1:
                self._raise_transition(conn, workspace_id, action_id, "automatic")
            row = conn.execute(
                "SELECT * FROM direct_message_actions WHERE id = ?", (action_id,)
            ).fetchone()
        return _direct_message_action(row)

    def count_dispatched_for_date(self, workspace_id: str, local_date: str) -> int:
        with self.database.connection() as conn:
            return int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM direct_message_actions
                    WHERE workspace_id = ? AND local_date = ?
                      AND dispatched_at IS NOT NULL
                    """,
                    (workspace_id, local_date),
                ).fetchone()[0]
            )

    def get(
        self, workspace_id: str, action_id: str
    ) -> DirectMessageActionRecord:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM direct_message_actions
                WHERE workspace_id = ? AND id = ?
                """,
                (workspace_id, action_id),
            ).fetchone()
        if row is None:
            raise KeyError(action_id)
        return _direct_message_action(row)

    def get_by_idempotency_key(
        self, workspace_id: str, idempotency_key: str
    ) -> DirectMessageActionRecord | None:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM direct_message_actions
                WHERE workspace_id = ? AND idempotency_key = ?
                """,
                (workspace_id, idempotency_key),
            ).fetchone()
        return _direct_message_action(row) if row is not None else None

    def list(
        self, workspace_id: str, *, limit: int = 100
    ) -> list[DirectMessageActionRecord]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM direct_message_actions
                WHERE workspace_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall()
        return [_direct_message_action(row) for row in rows]

    def approve(
        self,
        *,
        workspace_id: str,
        action_id: str,
        approval_id: str,
        approval_expires_at: str,
    ) -> DirectMessageActionRecord:
        require_direct_message_action_transition("pending_approval", "approved")
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE direct_message_actions
                SET status = 'approved', approval_id = ?,
                    approval_expires_at = ?, updated_at = ?
                WHERE workspace_id = ? AND id = ?
                  AND status = 'pending_approval'
                """,
                (
                    approval_id,
                    approval_expires_at,
                    _now(),
                    workspace_id,
                    action_id,
                ),
            )
            if result.rowcount != 1:
                self._raise_transition(conn, workspace_id, action_id, "approved")
            row = conn.execute(
                "SELECT * FROM direct_message_actions WHERE id = ?",
                (action_id,),
            ).fetchone()
        return _direct_message_action(row)

    def claim_target_verified(
        self,
        *,
        workspace_id: str,
        action_id: str,
        approval_id: str,
        dispatch_owner: str,
    ) -> DirectMessageActionRecord:
        require_direct_message_action_transition("approved", "target_verified")
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE direct_message_actions
                SET status = 'target_verified', dispatch_owner = ?,
                    updated_at = ?
                WHERE workspace_id = ? AND id = ? AND status = 'approved'
                  AND approval_id = ?
                """,
                (
                    dispatch_owner,
                    _now(),
                    workspace_id,
                    action_id,
                    approval_id,
                ),
            )
            if result.rowcount != 1:
                self._raise_transition(
                    conn, workspace_id, action_id, "target_verified"
                )
            row = conn.execute(
                "SELECT * FROM direct_message_actions WHERE id = ?",
                (action_id,),
            ).fetchone()
        return _direct_message_action(row)

    def claim_dispatch(
        self,
        *,
        workspace_id: str,
        action_id: str,
        dispatch_owner: str,
        dispatch_token_sha256: str,
        actor: str,
    ) -> DirectMessageActionRecord:
        require_direct_message_action_transition("target_verified", "dispatched")
        now = _now()
        with self.database.transaction() as conn:
            result = conn.execute(
                """
                UPDATE direct_message_actions
                SET status = 'dispatched', dispatch_token_sha256 = ?,
                    dispatched_at = ?, updated_at = ?
                WHERE workspace_id = ? AND id = ?
                  AND status = 'target_verified' AND dispatch_owner = ?
                """,
                (
                    dispatch_token_sha256,
                    now,
                    now,
                    workspace_id,
                    action_id,
                    dispatch_owner,
                ),
            )
            if result.rowcount != 1:
                self._raise_transition(conn, workspace_id, action_id, "dispatched")
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, actor, action, target, result,
                    payload_json, created_at
                ) VALUES (?, ?, ?, 'direct_message_dispatch_claimed', ?,
                          'dispatched', ?, ?)
                """,
                (
                    _id("audit"),
                    workspace_id,
                    actor,
                    action_id,
                    _json({"dispatch_owner": dispatch_owner}),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM direct_message_actions WHERE id = ?",
                (action_id,),
            ).fetchone()
        return _direct_message_action(row)

    def finalize(
        self,
        *,
        workspace_id: str,
        action_id: str,
        status: str,
        verification: dict[str, Any],
        actor: str,
    ) -> DirectMessageActionRecord:
        with self.database.transaction() as conn:
            current = conn.execute(
                """
                SELECT * FROM direct_message_actions
                WHERE workspace_id = ? AND id = ?
                """,
                (workspace_id, action_id),
            ).fetchone()
            if current is None:
                raise KeyError(action_id)
            if current["status"] == status == "verified":
                return _direct_message_action(current)
            require_direct_message_action_transition(current["status"], status)
            now = _now()
            conn.execute(
                """
                UPDATE direct_message_actions
                SET status = ?, verification_json = ?, updated_at = ?
                WHERE workspace_id = ? AND id = ?
                """,
                (
                    status,
                    _json(verification),
                    now,
                    workspace_id,
                    action_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, actor, action, target, result,
                    payload_json, created_at
                ) VALUES (?, ?, ?, 'direct_message_finalized', ?, ?, ?, ?)
                """,
                (
                    _id("audit"),
                    workspace_id,
                    actor,
                    action_id,
                    status,
                    _json(verification),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM direct_message_actions WHERE id = ?",
                (action_id,),
            ).fetchone()
        return _direct_message_action(row)

    @staticmethod
    def _raise_transition(
        conn: sqlite3.Connection,
        workspace_id: str,
        action_id: str,
        target: str,
    ) -> None:
        current = conn.execute(
            """
            SELECT status FROM direct_message_actions
            WHERE workspace_id = ? AND id = ?
            """,
            (workspace_id, action_id),
        ).fetchone()
        if current is None:
            raise KeyError(action_id)
        raise InvalidStateTransition(
            "direct message action", current["status"], target
        )


class DirectMessageAutomationPolicyRepository:
    def __init__(self, database: DouyinLeadDatabase) -> None:
        self.database = database

    def get_or_create(
        self, workspace_id: str
    ) -> DirectMessageAutomationPolicyRecord:
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO direct_message_automation_policies(
                    workspace_id, mode, daily_cap, enabled_rule_ids_json,
                    circuit_breaker_open, updated_at
                ) VALUES (?, 'manual', 10, '[]', 0, ?)
                """,
                (workspace_id, now),
            )
            row = conn.execute(
                """
                SELECT * FROM direct_message_automation_policies
                WHERE workspace_id = ?
                """,
                (workspace_id,),
            ).fetchone()
        return _direct_message_policy(row)

    def update(
        self,
        *,
        workspace_id: str,
        mode: str,
        enabled_rule_ids: list[str],
        circuit_breaker_open: bool,
        circuit_breaker_reason: str | None,
        explicitly_enabled_at: str | None,
    ) -> DirectMessageAutomationPolicyRecord:
        now = _now()
        with self.database.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO direct_message_automation_policies(
                    workspace_id, mode, daily_cap, enabled_rule_ids_json,
                    circuit_breaker_open, updated_at
                ) VALUES (?, 'manual', 10, '[]', 0, ?)
                """,
                (workspace_id, now),
            )
            conn.execute(
                """
                UPDATE direct_message_automation_policies
                SET mode = ?, enabled_rule_ids_json = ?,
                    circuit_breaker_open = ?, circuit_breaker_reason = ?,
                    explicitly_enabled_at = ?, updated_at = ?
                WHERE workspace_id = ?
                """,
                (
                    mode,
                    _json(enabled_rule_ids),
                    int(circuit_breaker_open),
                    circuit_breaker_reason,
                    explicitly_enabled_at,
                    now,
                    workspace_id,
                ),
            )
            row = conn.execute(
                "SELECT * FROM direct_message_automation_policies WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
        return _direct_message_policy(row)
