from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from plugins.douyin_lead.domain.direct_message_actions import (
    DirectMessageActionError,
    DirectMessageActionService,
)
from plugins.douyin_lead.domain.live_lead_qualification import (
    LiveLeadQualificationService,
    MessageRuleService,
)
from plugins.douyin_lead.domain.native_chrome_handoff import (
    claim_lookup,
    submit_lookup_result,
)
from plugins.douyin_lead.domain.service import DouyinLeadService
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    AuditEventRepository,
    EvidenceRepository,
    LiveEventRepository,
)


def _seed_approved_action(tmp_path: Path):
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()
    MessageRuleService(database).create(
        workspace_id="local-default",
        name="方案咨询",
        keywords=["方案"],
        reply_template="你好，可以给你介绍方案。",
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
        event_key="room:123:event:dm-action",
        payload={"author_label": "小林", "text": "想了解方案"},
    )
    qualified = LiveLeadQualificationService(database).qualify(
        workspace_id="local-default",
        room_url=session.room_url,
        event=event,
    )
    assert qualified is not None
    assert qualified.lookup is not None
    claim_lookup(database, "local-default", qualified.lookup.id)
    submit_lookup_result(
        database,
        "local-default",
        qualified.lookup.id,
        status="verified",
        profile_url="https://www.douyin.com/user/example",
        douyin_id="public-id",
    )
    service = DirectMessageActionService(database)
    action = service.prepare(
        workspace_id="local-default",
        lead_id=qualified.lead.id,
        local_date="2026-07-26",
    )
    approved = service.request_approval(
        workspace_id="local-default",
        action_id=action.id,
        expires_in_seconds=300,
    )
    return database, service, qualified, approved


def test_approved_action_grants_one_dispatch_and_verifies_read_back(
    tmp_path: Path,
) -> None:
    database, service, _qualified, action = _seed_approved_action(tmp_path)
    target_verified = service.confirm_target(
        workspace_id="local-default",
        action_id=action.id,
        observed_profile_url="https://www.douyin.com/user/example",
        observed_douyin_id="public-id",
        dispatch_owner="skill-run-1",
    )
    assert target_verified.status == "target_verified"

    permit = service.claim_dispatch(
        workspace_id="local-default",
        action_id=action.id,
        dispatch_owner="skill-run-1",
    )
    verified = service.submit_result(
        workspace_id="local-default",
        action_id=action.id,
        status="verified",
        verification={
            "message_sha256": action.message_sha256,
            "read_back": True,
        },
        actor="skill-run-1",
    )

    assert permit.action.status == "dispatched"
    assert permit.dispatch_token.startswith("dm_dispatch_")
    assert permit.message_text == "你好，可以给你介绍方案。"
    assert verified.status == "verified"
    audits = AuditEventRepository(database).list_for_target(
        "local-default", action.id
    )
    assert "direct_message_dispatch_claimed" in {
        event.action for event in audits
    }


def test_target_mismatch_never_reaches_dispatch(tmp_path: Path) -> None:
    _database, service, _qualified, action = _seed_approved_action(tmp_path)

    with pytest.raises(DirectMessageActionError) as error:
        service.confirm_target(
            workspace_id="local-default",
            action_id=action.id,
            observed_profile_url="https://www.douyin.com/user/other",
            observed_douyin_id="different-id",
            dispatch_owner="skill-run-1",
        )

    assert error.value.code == "TARGET_MISMATCH"
    assert service.get("local-default", action.id).status == "approved"


def test_expired_approval_is_rejected(tmp_path: Path) -> None:
    database, service, _qualified, action = _seed_approved_action(tmp_path)
    with database.transaction() as conn:
        conn.execute(
            """
            UPDATE direct_message_actions
            SET approval_expires_at = '2000-01-01T00:00:00+00:00'
            WHERE id = ?
            """,
            (action.id,),
        )

    with pytest.raises(DirectMessageActionError) as error:
        service.confirm_target(
            workspace_id="local-default",
            action_id=action.id,
            observed_profile_url=action.target_profile_url,
            observed_douyin_id=action.target_douyin_id,
            dispatch_owner="skill-run-1",
        )

    assert error.value.code == "APPROVAL_EXPIRED"


def test_expired_approval_can_be_renewed_before_target_verification(
    tmp_path: Path,
) -> None:
    database, service, _qualified, action = _seed_approved_action(tmp_path)
    with database.transaction() as conn:
        conn.execute(
            """
            UPDATE direct_message_actions
            SET approval_expires_at = '2000-01-01T00:00:00+00:00'
            WHERE id = ?
            """,
            (action.id,),
        )

    renewed = service.request_approval(
        workspace_id="local-default",
        action_id=action.id,
        expires_in_seconds=300,
    )

    assert renewed.status == "approved"
    assert renewed.approval_id != action.approval_id
    assert renewed.approval_expires_at != action.approval_expires_at


def test_unknown_result_allows_read_only_verification_but_no_redispatch(
    tmp_path: Path,
) -> None:
    _database, service, _qualified, action = _seed_approved_action(tmp_path)
    service.confirm_target(
        workspace_id="local-default",
        action_id=action.id,
        observed_profile_url=action.target_profile_url,
        observed_douyin_id=action.target_douyin_id,
        dispatch_owner="skill-run-1",
    )
    service.claim_dispatch(
        workspace_id="local-default",
        action_id=action.id,
        dispatch_owner="skill-run-1",
    )
    unknown = service.submit_result(
        workspace_id="local-default",
        action_id=action.id,
        status="unknown",
        verification={"code": "READ_BACK_TIMEOUT", "read_back": False},
        actor="skill-run-1",
    )

    assert unknown.status == "unknown"
    with pytest.raises(DirectMessageActionError):
        service.claim_dispatch(
            workspace_id="local-default",
            action_id=action.id,
            dispatch_owner="skill-run-1",
        )
    verified = service.submit_result(
        workspace_id="local-default",
        action_id=action.id,
        status="verified",
        verification={"read_back": True},
        actor="skill-run-verify",
    )
    assert verified.status == "verified"


def test_daily_idempotency_returns_the_same_action(tmp_path: Path) -> None:
    _database, service, qualified, action = _seed_approved_action(tmp_path)

    replay = service.prepare(
        workspace_id="local-default",
        lead_id=qualified.lead.id,
        local_date="2026-07-26",
    )

    assert replay.id == action.id


def test_qualified_comment_uses_collected_profile_and_exact_operator_message(
    tmp_path: Path,
) -> None:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()
    evidence = EvidenceRepository(database)
    content, _ = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id="video-1",
        url="https://www.douyin.com/video/123",
        author_id="creator-1",
        title="装修方案",
    )
    comment, _ = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-1",
        author_id="comment-user-1",
        author_label="准备装修的小林",
        author_id_kind="comment_user_id",
        author_visible_id="public_douyin_123",
        author_profile_url="https://www.douyin.com/user/public-profile-123",
        text="最近在装修，想了解报价。",
        canonical_hash="comment-hash-1",
    )
    lead = evidence.create_lead(
        workspace_id="local-default",
        source_kind="comment",
        source_id=comment.id,
        intent_score=92,
        intent_labels=["explicit_need", "product_question"],
        risk_labels=[],
        rationale="明确装修需求并询问报价。",
        status="qualified",
    )
    lookup = DouyinLeadService(database=database).enqueue_comment_profile_lookup(
        "local-default", lead.id
    )
    assert lookup.status == "verified"
    assert lookup.profile_url == comment.author_profile_url
    assert lookup.douyin_id == comment.author_visible_id

    service = DirectMessageActionService(database)
    action = service.prepare(
        workspace_id="local-default",
        lead_id=lead.id,
        local_date="2026-07-26",
        message_text="  你好，看到你在了解装修报价。  ",
    )
    approved = service.request_approval(
        workspace_id="local-default",
        action_id=action.id,
        expires_in_seconds=300,
    )
    service.confirm_target(
        workspace_id="local-default",
        action_id=approved.id,
        observed_profile_url=comment.author_profile_url or "",
        observed_douyin_id=comment.author_visible_id or "",
        dispatch_owner="skill-run-comment-1",
    )
    permit = service.claim_dispatch(
        workspace_id="local-default",
        action_id=approved.id,
        dispatch_owner="skill-run-comment-1",
    )

    assert permit.message_text == "你好，看到你在了解装修报价。"
    assert permit.action.target_profile_url == comment.author_profile_url
    assert permit.action.target_douyin_id == comment.author_visible_id

    with pytest.raises(DirectMessageActionError) as changed:
        service.prepare(
            workspace_id="local-default",
            lead_id=lead.id,
            local_date="2026-07-26",
            message_text="换一条不同的私信",
        )
    assert changed.value.code == "DIRECT_MESSAGE_ALREADY_EXISTS"


def test_concurrent_dispatch_claim_has_one_winner(tmp_path: Path) -> None:
    database, service, _qualified, action = _seed_approved_action(tmp_path)
    service.confirm_target(
        workspace_id="local-default",
        action_id=action.id,
        observed_profile_url=action.target_profile_url,
        observed_douyin_id=action.target_douyin_id,
        dispatch_owner="shared-worker",
    )

    def claim() -> str:
        try:
            DirectMessageActionService(database).claim_dispatch(
                workspace_id="local-default",
                action_id=action.id,
                dispatch_owner="shared-worker",
            )
            return "won"
        except DirectMessageActionError:
            return "lost"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _index: claim(), range(2)))

    assert sorted(results) == ["lost", "won"]


def test_one_verified_manual_send_enables_automatic_mode(
    tmp_path: Path,
) -> None:
    database, service, qualified, first = _seed_approved_action(tmp_path)
    with database.transaction() as conn:
        conn.execute(
            "UPDATE direct_message_actions SET status = 'verified' WHERE id = ?",
            (first.id,),
        )
    status = service.automation_status("local-default")

    assert status["verifiedManualSends"] == 1
    assert status["minimumVerifiedManualSends"] == 1
    assert status["eligibleForAutomatic"] is True
    assert status["mode"] == "manual"

    automatic = service.update_automation_policy(
        workspace_id="local-default", mode="automatic"
    )

    assert automatic["mode"] == "automatic"
    assert automatic["enabledRuleIds"]


def test_automatic_action_risk_opens_circuit_and_returns_to_manual(
    tmp_path: Path,
) -> None:
    database, service, qualified, first = _seed_approved_action(tmp_path)
    with database.transaction() as conn:
        conn.execute(
            "UPDATE direct_message_actions SET status = 'verified' WHERE id = ?",
            (first.id,),
        )
    service.update_automation_policy(workspace_id="local-default", mode="automatic")

    task = service.claim_next_automatic_task(workspace_id="local-default")

    assert task["kind"] == "direct_message"
    action = service.get("local-default", task["actionId"])
    assert action.authorization_kind == "automatic"
    service.confirm_target(
        workspace_id="local-default",
        action_id=action.id,
        observed_profile_url=action.target_profile_url,
        observed_douyin_id=action.target_douyin_id,
        dispatch_owner="automatic-worker",
    )
    service.claim_dispatch(
        workspace_id="local-default",
        action_id=action.id,
        dispatch_owner="automatic-worker",
    )
    result = service.submit_result(
        workspace_id="local-default",
        action_id=action.id,
        status="unknown",
        verification={"code": "READ_BACK_TIMEOUT", "read_back": False},
        actor="automatic-worker",
    )

    assert result.status == "unknown"
    status = service.automation_status("local-default")
    assert status["mode"] == "manual"
    assert status["circuitBreakerOpen"] is True
    assert "READ_BACK_TIMEOUT" in (status["circuitBreakerReason"] or "")


def test_switching_to_manual_stops_automatic_action_before_dispatch(
    tmp_path: Path,
) -> None:
    database, service, _qualified, first = _seed_approved_action(tmp_path)
    with database.transaction() as conn:
        conn.execute(
            "UPDATE direct_message_actions SET status = 'verified' WHERE id = ?",
            (first.id,),
        )
    service.update_automation_policy(workspace_id="local-default", mode="automatic")
    task = service.claim_next_automatic_task(workspace_id="local-default")
    action = service.get("local-default", task["actionId"])
    service.confirm_target(
        workspace_id="local-default",
        action_id=action.id,
        observed_profile_url=action.target_profile_url,
        observed_douyin_id=action.target_douyin_id,
        dispatch_owner="automatic-worker",
    )
    service.update_automation_policy(workspace_id="local-default", mode="manual")

    with pytest.raises(DirectMessageActionError) as error:
        service.claim_dispatch(
            workspace_id="local-default",
            action_id=action.id,
            dispatch_owner="automatic-worker",
        )

    assert error.value.code == "AUTOMATION_DISABLED"


def test_automatic_dispatch_stops_at_daily_cap(tmp_path: Path) -> None:
    database, service, _qualified, first = _seed_approved_action(tmp_path)
    with database.transaction() as conn:
        conn.execute(
            "UPDATE direct_message_actions SET status = 'verified' WHERE id = ?",
            (first.id,),
        )
    service.update_automation_policy(workspace_id="local-default", mode="automatic")
    task = service.claim_next_automatic_task(workspace_id="local-default")
    action = service.get("local-default", task["actionId"])
    service.confirm_target(
        workspace_id="local-default",
        action_id=action.id,
        observed_profile_url=action.target_profile_url,
        observed_douyin_id=action.target_douyin_id,
        dispatch_owner="automatic-worker",
    )

    with database.transaction() as conn:
        for index in range(10):
            conn.execute(
                """
                INSERT INTO direct_message_actions(
                    id, workspace_id, lead_id, lookup_id, draft_id,
                    message_rule_id, message_rule_version, local_date,
                    idempotency_key, target_profile_url, target_douyin_id,
                    target_nickname, target_fingerprint, message_sha256,
                    authorization_kind, status, dispatched_at, created_at, updated_at
                )
                SELECT
                    ?, workspace_id, lead_id, lookup_id, draft_id,
                    message_rule_id, message_rule_version, local_date,
                    ?, target_profile_url, target_douyin_id,
                    target_nickname, target_fingerprint, message_sha256,
                    'automatic', 'dispatched', created_at, created_at, updated_at
                FROM direct_message_actions WHERE id = ?
                """,
                (f"cap_{index}", f"cap_key_{index}", action.id),
            )

    with pytest.raises(DirectMessageActionError) as error:
        service.claim_dispatch(
            workspace_id="local-default",
            action_id=action.id,
            dispatch_owner="automatic-worker",
        )

    assert error.value.code == "AUTOMATION_DAILY_CAP_REACHED"
