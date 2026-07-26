import sqlite3
from pathlib import Path

import pytest

from plugins.douyin_lead.domain.state_machine import InvalidStateTransition
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    AuditEventRepository,
    CollectionEventRepository,
    CollectionJobRepository,
    DirectMessageActionRepository,
    DirectMessageAutomationPolicyRepository,
    DuplicateDirectMessageAction,
    DuplicateIdempotencyKey,
    EvidenceRepository,
    LeadRuleMatchRepository,
    LiveEventRepository,
    MessageRuleRepository,
    ProfileLookupRepository,
    ReplyActionRepository,
)


@pytest.fixture
def database(tmp_path: Path) -> DouyinLeadDatabase:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()
    return database


def test_collection_job_transition_is_compare_and_set(
    database: DouyinLeadDatabase,
) -> None:
    jobs = CollectionJobRepository(database)
    job = jobs.create(
        workspace_id="local-default",
        kind="keyword_search",
        query={"keywords": ["测试关键词"], "poc": True},
    )

    queued = jobs.transition(job.id, expected="draft", target="queued")

    assert queued.status == "queued"
    with pytest.raises(InvalidStateTransition) as error:
        jobs.transition(job.id, expected="draft", target="queued")
    assert error.value.code == "INVALID_STATE_TRANSITION"
    assert jobs.get(job.id).status == "queued"


def test_reply_draft_review_is_compare_and_set_without_creating_an_action(
    database: DouyinLeadDatabase,
) -> None:
    evidence = EvidenceRepository(database)
    content, _ = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id="work-review",
        url="https://www.douyin.com/video/work-review",
        author_id="creator-review",
        title="审核测试",
    )
    comment, _ = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-review",
        author_id="viewer-review",
        text="想了解报价。",
        canonical_hash="hash-review",
    )
    lead = evidence.create_lead(
        workspace_id="local-default",
        source_kind="comment",
        source_id=comment.id,
        intent_score=80,
        intent_labels=["explicit_need"],
        risk_labels=[],
        rationale="明确询价。",
    )
    draft = evidence.create_reply_draft(
        workspace_id="local-default",
        lead_id=lead.id,
        knowledge_refs=[],
        text="请问您更关注材质还是预算？",
        text_sha256="sha256-review",
        model_ref="fake/model",
    )

    approved = evidence.transition_reply_draft(
        "local-default",
        draft.id,
        expected="needs_review",
        target="approved",
    )

    assert approved.status == "approved"
    with pytest.raises(InvalidStateTransition):
        evidence.transition_reply_draft(
            "local-default",
            draft.id,
            expected="needs_review",
            target="approved",
        )
    with database.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM reply_actions").fetchone()[0] == 0


def test_comment_platform_id_and_fallback_hash_are_idempotent(
    database: DouyinLeadDatabase,
) -> None:
    evidence = EvidenceRepository(database)
    content, created = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id="work-1",
        url="https://www.douyin.com/video/work-1",
        author_id="creator-1",
        title="测试作品",
    )
    assert created is True

    first, first_created = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-1",
        author_id="viewer-1",
        text="请问怎么了解？",
        canonical_hash="hash-platform-1",
    )
    duplicate_by_id, duplicate_by_id_created = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-1",
        author_id="viewer-1",
        text="上游重复返回但文本有变化",
        canonical_hash="hash-platform-1-changed",
    )
    fallback, fallback_created = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id=None,
        author_id="viewer-2",
        text="想要报价",
        canonical_hash="hash-fallback-1",
    )
    duplicate_by_hash, duplicate_by_hash_created = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id=None,
        author_id="viewer-2",
        text="想要报价",
        canonical_hash="hash-fallback-1",
    )

    assert first_created is True
    assert duplicate_by_id_created is False
    assert duplicate_by_id.id == first.id
    assert fallback_created is True
    assert duplicate_by_hash_created is False
    assert duplicate_by_hash.id == fallback.id
    assert evidence.comment_count("local-default") == 2


def test_live_event_key_is_unique(database: DouyinLeadDatabase) -> None:
    events = LiveEventRepository(database)
    session = events.create_session(
        workspace_id="local-default",
        room_url="https://live.douyin.com/123",
        browser_partition="persist:hermes-browser-douyin-operator",
    )

    first, first_created = events.append(
        workspace_id="local-default",
        live_session_id=session.id,
        event_type="comment",
        event_key="room:123:event:1",
        payload={"text": "你好"},
    )
    duplicate, duplicate_created = events.append(
        workspace_id="local-default",
        live_session_id=session.id,
        event_type="comment",
        event_key="room:123:event:1",
        payload={"text": "重复 mutation"},
    )

    assert first_created is True
    assert duplicate_created is False
    assert duplicate.id == first.id


def test_live_sessions_restore_latest_first(
    database: DouyinLeadDatabase,
) -> None:
    events = LiveEventRepository(database)
    first = events.create_session(
        workspace_id="local-default",
        room_url="https://live.douyin.com/123",
        browser_partition="persist:hermes-browser-douyin-operator",
    )
    second = events.create_session(
        workspace_id="local-default",
        room_url="https://live.douyin.com/456",
        browser_partition="persist:hermes-browser-douyin-operator",
    )
    restored = events.list_sessions("local-default")

    assert [item.id for item in restored] == [second.id, first.id]


def test_reply_action_idempotency_key_is_unique(database: DouyinLeadDatabase) -> None:
    evidence = EvidenceRepository(database)
    content, _ = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id="work-2",
        url="https://www.douyin.com/video/work-2",
        author_id="creator-2",
        title="另一个作品",
    )
    comment, _ = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-2",
        author_id="viewer-2",
        text="需要方案",
        canonical_hash="comment-hash-2",
    )
    lead = evidence.create_lead(
        workspace_id="local-default",
        source_kind="comment",
        source_id=comment.id,
        intent_score=80,
        intent_labels=["needs_solution"],
        risk_labels=[],
        rationale="用户明确表达方案需求",
    )
    draft = evidence.create_reply_draft(
        workspace_id="local-default",
        lead_id=lead.id,
        knowledge_refs=[],
        text="可以先说说你更关注哪一部分。",
        text_sha256="draft-sha",
        model_ref="fake/test",
    )
    actions = ReplyActionRepository(database)

    actions.create(
        workspace_id="local-default",
        draft_id=draft.id,
        action_id="action-1",
        idempotency_key="idem-1",
        target_url="https://www.douyin.com/video/work-2",
        target_fingerprint="target-hash",
    )

    with pytest.raises(DuplicateIdempotencyKey):
        actions.create(
            workspace_id="local-default",
            draft_id=draft.id,
            action_id="action-2",
            idempotency_key="idem-1",
            target_url="https://www.douyin.com/video/work-2",
            target_fingerprint="target-hash",
        )


def test_audit_repository_is_append_only(database: DouyinLeadDatabase) -> None:
    audits = AuditEventRepository(database)

    event = audits.append(
        workspace_id="local-default",
        actor="system",
        action="job.created",
        target="job-1",
        result="accepted",
        payload={"safe": True},
    )

    assert audits.list_for_target("local-default", "job-1") == [event]
    assert not hasattr(audits, "update")
    assert not hasattr(audits, "delete")

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with database.transaction() as conn:
            conn.execute(
                "UPDATE audit_events SET result = 'rewritten' WHERE id = ?", (event.id,)
            )

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with database.transaction() as conn:
            conn.execute("DELETE FROM audit_events WHERE id = ?", (event.id,))


def test_collection_events_are_idempotent_and_append_only(
    database: DouyinLeadDatabase,
) -> None:
    jobs = CollectionJobRepository(database)
    job = jobs.create(
        workspace_id="local-default",
        kind="keyword_search",
        query={"keywords": ["测试"], "poc": True},
    )
    events = CollectionEventRepository(database)

    first, created = events.append(
        workspace_id="local-default",
        collection_job_id=job.id,
        event_type="runner.claimed",
        event_key="runner:test",
        payload={"safe": True},
    )
    duplicate, duplicate_created = events.append(
        workspace_id="local-default",
        collection_job_id=job.id,
        event_type="runner.claimed",
        event_key="runner:test",
        payload={"safe": False},
    )

    assert created is True
    assert duplicate_created is False
    assert duplicate.id == first.id
    assert duplicate.payload == {"safe": True}
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with database.transaction() as conn:
            conn.execute(
                "UPDATE collection_events SET event_type = 'rewritten' WHERE id = ?",
                (first.id,),
            )


def test_message_rule_update_versions_without_changing_match_snapshot(
    database: DouyinLeadDatabase,
) -> None:
    rules = MessageRuleRepository(database)
    rule = rules.create(
        workspace_id="local-default",
        name="价格咨询",
        keywords=["  报价  "],
        normalized_keywords=["报价"],
        reply_template="您好，这是第一版。",
    )
    events = LiveEventRepository(database)
    session = events.create_session(
        workspace_id="local-default",
        room_url="https://live.douyin.com/123",
        browser_partition="persist:hermes-browser-douyin-operator",
    )
    event, _ = events.append(
        workspace_id="local-default",
        live_session_id=session.id,
        event_type="comment",
        event_key="room:123:event:rule",
        payload={"nickname": "测试用户", "text": "可以报价吗"},
    )
    lead = EvidenceRepository(database).create_lead(
        workspace_id="local-default",
        source_kind="live_event",
        source_id=event.id,
        intent_score=100,
        intent_labels=["keyword_match"],
        risk_labels=[],
        rationale="命中规则：价格咨询",
        status="qualified",
    )
    match = LeadRuleMatchRepository(database).create(
        workspace_id="local-default",
        lead_id=lead.id,
        live_event_id=event.id,
        rule=rule,
        matched_keywords=["报价"],
        source_text_sha256="source-sha",
    )

    updated = rules.update(
        workspace_id="local-default",
        rule_id=rule.id,
        name=rule.name,
        keywords=["报价", "价格"],
        normalized_keywords=["报价", "价格"],
        reply_template="您好，这是第二版。",
        enabled=True,
    )

    assert updated.version == 2
    assert match.message_rule_version == 1
    assert match.rule_snapshot["reply_template"] == "您好，这是第一版。"


def test_profile_lookup_claim_resolve_and_explicit_retry(
    database: DouyinLeadDatabase,
) -> None:
    lookups = ProfileLookupRepository(database)
    queued = lookups.enqueue(
        workspace_id="local-default",
        nickname="测试用户",
        room_url="https://live.douyin.com/123",
        source="embedded-live-comment",
    )

    resolving = lookups.claim(
        workspace_id="local-default",
        lookup_id=queued.id,
    )
    assert resolving.status == "resolving"
    assert resolving.attempt_count == 1

    failed = lookups.resolve(
        workspace_id="local-default",
        lookup_id=queued.id,
        status="blocked",
        failure_code="RISK_CONTROL",
        failure_message="页面出现风险提示",
    )
    assert failed.status == "blocked"
    with pytest.raises(InvalidStateTransition):
        lookups.claim(workspace_id="local-default", lookup_id=queued.id)

    retried = lookups.retry(
        workspace_id="local-default",
        lookup_id=queued.id,
    )
    assert retried.status == "queued"
    assert retried.attempt_count == 1


def test_profile_lookup_batch_reads_by_lead(
    database: DouyinLeadDatabase,
) -> None:
    lookups = ProfileLookupRepository(database)
    first = lookups.enqueue(
        workspace_id="local-default",
        lead_id="lead-comment-1",
        nickname="测试用户甲",
        room_url="https://www.douyin.com/video/123",
        source="task-center-comment",
    )
    lookups.enqueue(
        workspace_id="local-default",
        lead_id="lead-comment-2",
        nickname="测试用户乙",
        room_url="https://www.douyin.com/video/456",
        source="task-center-comment",
    )

    records = lookups.list_for_leads(
        "local-default",
        ["lead-comment-1", "lead-missing"],
    )

    assert records == {"lead-comment-1": first}


def test_direct_message_dispatch_claim_is_at_most_once_and_audited(
    database: DouyinLeadDatabase,
) -> None:
    evidence = EvidenceRepository(database)
    events = LiveEventRepository(database)
    session = events.create_session(
        workspace_id="local-default",
        room_url="https://live.douyin.com/123",
        browser_partition="persist:hermes-browser-douyin-operator",
    )
    event, _ = events.append(
        workspace_id="local-default",
        live_session_id=session.id,
        event_type="comment",
        event_key="room:123:event:dm",
        payload={"nickname": "测试用户", "text": "想了解价格"},
    )
    lead = evidence.create_lead(
        workspace_id="local-default",
        source_kind="live_event",
        source_id=event.id,
        intent_score=100,
        intent_labels=["keyword_match"],
        risk_labels=[],
        rationale="命中规则",
        status="qualified",
    )
    rule = MessageRuleRepository(database).create(
        workspace_id="local-default",
        name="价格咨询",
        keywords=["价格"],
        normalized_keywords=["价格"],
        reply_template="您好，可以为您介绍。",
    )
    lookup = ProfileLookupRepository(database).enqueue(
        workspace_id="local-default",
        lead_id=lead.id,
        live_event_id=event.id,
        nickname="测试用户",
        room_url=session.room_url,
        source="live-lead-qualification",
    )
    ProfileLookupRepository(database).claim(
        workspace_id="local-default",
        lookup_id=lookup.id,
    )
    lookup = ProfileLookupRepository(database).resolve(
        workspace_id="local-default",
        lookup_id=lookup.id,
        status="verified",
        profile_url="https://www.douyin.com/user/example",
        douyin_id="public-id",
    )
    draft = evidence.create_reply_draft(
        workspace_id="local-default",
        lead_id=lead.id,
        knowledge_refs=[{"rule_id": rule.id, "version": rule.version}],
        text="您好，可以为您介绍。",
        text_sha256="message-sha",
        model_ref="deterministic/rule-template",
    )
    actions = DirectMessageActionRepository(database)
    action = actions.create(
        workspace_id="local-default",
        lead_id=lead.id,
        lookup_id=lookup.id,
        draft_id=draft.id,
        message_rule_id=rule.id,
        message_rule_version=rule.version,
        local_date="2026-07-26",
        idempotency_key="daily-idem",
        target_profile_url=lookup.profile_url or "",
        target_douyin_id=lookup.douyin_id or "",
        target_nickname=lookup.nickname,
        target_fingerprint="target-sha",
        message_sha256=draft.text_sha256,
    )
    approved = actions.approve(
        workspace_id="local-default",
        action_id=action.id,
        approval_id="approval-1",
        approval_expires_at="2099-01-01T00:00:00Z",
    )
    actions.claim_target_verified(
        workspace_id="local-default",
        action_id=approved.id,
        approval_id=approved.approval_id or "",
        dispatch_owner="worker-1",
    )

    dispatched = actions.claim_dispatch(
        workspace_id="local-default",
        action_id=action.id,
        dispatch_owner="worker-1",
        dispatch_token_sha256="token-sha",
        actor="skill",
    )

    assert dispatched.status == "dispatched"
    with pytest.raises(InvalidStateTransition):
        actions.claim_dispatch(
            workspace_id="local-default",
            action_id=action.id,
            dispatch_owner="worker-1",
            dispatch_token_sha256="second-token-sha",
            actor="skill",
        )
    audit = AuditEventRepository(database).list_for_target(
        "local-default", action.id
    )
    assert [event.action for event in audit] == [
        "direct_message_dispatch_claimed"
    ]
    with pytest.raises(DuplicateDirectMessageAction):
        actions.create(
            workspace_id="local-default",
            lead_id=lead.id,
            lookup_id=lookup.id,
            draft_id=draft.id,
            message_rule_id=rule.id,
            message_rule_version=rule.version,
            local_date="2026-07-26",
            idempotency_key="daily-idem",
            target_profile_url=lookup.profile_url or "",
            target_douyin_id=lookup.douyin_id or "",
            target_nickname=lookup.nickname,
            target_fingerprint="target-sha",
            message_sha256=draft.text_sha256,
        )


def test_direct_message_policy_defaults_to_manual(
    database: DouyinLeadDatabase,
) -> None:
    policy = DirectMessageAutomationPolicyRepository(database).get_or_create(
        "local-default"
    )

    assert policy.mode == "manual"
    assert policy.circuit_breaker_open is False
