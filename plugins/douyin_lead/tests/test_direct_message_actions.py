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
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    AuditEventRepository,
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


def test_automatic_mode_stays_manual_until_ten_verified_approvals(
    tmp_path: Path,
) -> None:
    database, service, qualified, first = _seed_approved_action(tmp_path)
    with database.transaction() as conn:
        conn.execute(
            "UPDATE direct_message_actions SET status = 'verified' WHERE id = ?",
            (first.id,),
        )
    for day in range(2, 11):
        action = service.prepare(
            workspace_id="local-default",
            lead_id=qualified.lead.id,
            local_date=f"2026-07-{day:02d}",
        )
        approved = service.request_approval(
            workspace_id="local-default",
            action_id=action.id,
            expires_in_seconds=300,
        )
        with database.transaction() as conn:
            conn.execute(
                "UPDATE direct_message_actions SET status = 'verified' WHERE id = ?",
                (approved.id,),
            )

    status = service.automation_status("local-default")

    assert status["verifiedManualSends"] == 10
    assert status["minimumVerifiedManualSends"] == 10
    assert status["eligibleForAutomatic"] is True
    assert status["mode"] == "manual"
