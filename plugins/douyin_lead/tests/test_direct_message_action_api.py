import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from plugins.douyin_lead.dashboard.plugin_api import router
from plugins.douyin_lead.domain.direct_message_actions import (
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
    CollectionJobRepository,
    EvidenceRepository,
    LiveEventRepository,
)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    app = FastAPI()
    app.include_router(router, prefix="/api/plugins/douyin-lead")
    return TestClient(app)


def _seed_verified_live_lead() -> tuple[DouyinLeadDatabase, str]:
    database = DouyinLeadDatabase(
        Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "douyin_lead.db"
    )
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
        event_key="room:123:event:dm-api",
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
    return database, qualified.lead.id


def _seed_collected_comment_lead(
    suffix: str = "",
) -> tuple[DouyinLeadDatabase, str]:
    database = DouyinLeadDatabase(
        Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "douyin_lead.db"
    )
    database.initialize()
    evidence = EvidenceRepository(database)
    content, _ = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id=f"video-comment-dm{suffix}",
        url=f"https://www.douyin.com/video/456{suffix}",
        author_id="creator-2",
        title="木门报价",
    )
    comment, _ = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id=f"comment-dm-api{suffix}",
        author_id=f"comment-user-2{suffix}",
        author_label=f"装修用户{suffix}",
        author_id_kind="comment_user_id",
        author_visible_id=f"public-comment-user{suffix}",
        author_profile_url=f"https://www.douyin.com/user/public-comment-user{suffix}",
        text="预算一万，想看看具体方案。",
        canonical_hash=f"comment-dm-api-hash{suffix}",
    )
    lead = evidence.create_lead(
        workspace_id="local-default",
        source_kind="comment",
        source_id=comment.id,
        intent_score=90,
        intent_labels=["budget_mentioned", "explicit_need"],
        risk_labels=[],
        rationale="有明确预算和方案需求。",
        status="qualified",
    )
    return database, lead.id


def test_page_prepare_and_approve_are_persisted_before_agent_launch(
    client: TestClient,
) -> None:
    _database, lead_id = _seed_verified_live_lead()

    prepared = client.post(
        f"/api/plugins/douyin-lead/live-leads/{lead_id}/direct-message-actions"
    )
    replay = client.post(
        f"/api/plugins/douyin-lead/live-leads/{lead_id}/direct-message-actions"
    )
    approved = client.post(
        f"/api/plugins/douyin-lead/direct-message-actions/{prepared.json()['id']}/approve",
        json={"expiresInSeconds": 300},
    )
    detail = client.get(
        f"/api/plugins/douyin-lead/direct-message-actions/{prepared.json()['id']}"
    )

    assert prepared.status_code == 201
    assert prepared.json()["status"] == "pending_approval"
    assert replay.json()["id"] == prepared.json()["id"]
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["messageText"] == "你好，可以给你介绍方案。"
    assert detail.status_code == 200
    assert {
        event["action"] for event in detail.json()["auditEvents"]
    } == {
        "direct_message_action.approved",
        "direct_message_action.prepared",
    }


def test_comment_route_materializes_collected_identity_and_exact_message(
    client: TestClient,
) -> None:
    _database, lead_id = _seed_collected_comment_lead()

    prepared = client.post(
        f"/api/plugins/douyin-lead/leads/{lead_id}/direct-message-actions",
        json={"messageText": "你好，可以按你的预算介绍几个方案。"},
    )
    approved = client.post(
        f"/api/plugins/douyin-lead/direct-message-actions/{prepared.json()['id']}/approve",
        json={"expiresInSeconds": 300},
    )

    assert prepared.status_code == 201
    assert prepared.json()["status"] == "pending_approval"
    assert prepared.json()["targetProfileUrl"] == (
        "https://www.douyin.com/user/public-comment-user"
    )
    assert prepared.json()["targetDouyinId"] == "public-comment-user"
    assert prepared.json()["messageText"] == "你好，可以按你的预算介绍几个方案。"
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


def test_batch_route_uses_all_checked_job_leads_and_one_exact_template(
    client: TestClient,
) -> None:
    database, lead_id = _seed_collected_comment_lead()
    lead = EvidenceRepository(database).get_lead("local-default", lead_id)
    job = CollectionJobRepository(database).create(
        workspace_id="local-default",
        kind="video_comments",
        query={
            "video_url": "https://www.douyin.com/video/456",
            "research_mode": "collect_and_analyze",
        },
    )
    with database.transaction() as conn:
        conn.execute(
            """
            INSERT INTO collection_job_comments(
                collection_job_id, workspace_id, comment_id, created_at
            ) VALUES (?, ?, ?, ?)
            """,
            (job.id, "local-default", lead.source_id, "2026-07-26T08:00:00Z"),
        )

    response = client.post(
        f"/api/plugins/douyin-lead/jobs/{job.id}/direct-message-batches",
        json={
            "expiresInSeconds": 300,
            "messageText": "您好，可以给您介绍牙膏价格和购买方式。",
        },
    )

    assert response.status_code == 201
    assert response.json()["selectedCount"] == 1
    assert response.json()["alreadyProcessed"] == []
    assert len(response.json()["actions"]) == 1
    assert response.json()["actions"][0]["leadId"] == lead_id
    assert response.json()["actions"][0]["status"] == "approved"
    assert response.json()["actions"][0]["messageText"] == (
        "您好，可以给您介绍牙膏价格和购买方式。"
    )


def test_batch_route_rejects_more_than_ten_checked_leads_before_approval(
    client: TestClient,
) -> None:
    database, first_lead_id = _seed_collected_comment_lead("-0")
    evidence = EvidenceRepository(database)
    lead_ids = [first_lead_id]
    for index in range(1, 11):
        _database, lead_id = _seed_collected_comment_lead(f"-{index}")
        lead_ids.append(lead_id)

    job = CollectionJobRepository(database).create(
        workspace_id="local-default",
        kind="video_comments",
        query={
            "video_url": "https://www.douyin.com/video/456",
            "research_mode": "collect_and_analyze",
        },
    )
    with database.transaction() as conn:
        for lead_id in lead_ids:
            lead = evidence.get_lead("local-default", lead_id)
            conn.execute(
                """
                INSERT INTO collection_job_comments(
                    collection_job_id, workspace_id, comment_id, created_at
                ) VALUES (?, ?, ?, ?)
                """,
                (
                    job.id,
                    "local-default",
                    lead.source_id,
                    "2026-07-26T08:00:00Z",
                ),
            )

    response = client.post(
        f"/api/plugins/douyin-lead/jobs/{job.id}/direct-message-batches",
        json={
            "expiresInSeconds": 300,
            "messageText": "您好，可以给您介绍牙膏价格和购买方式。",
        },
    )

    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_REQUEST"
    assert "最多处理 10 位" in response.json()["message"]
    with database.connection() as conn:
        action_count = conn.execute(
            "SELECT COUNT(*) FROM direct_message_actions"
        ).fetchone()[0]
    assert action_count == 0


def test_api_reflects_unknown_without_exposing_redispatch_endpoint(
    client: TestClient,
) -> None:
    database, lead_id = _seed_verified_live_lead()
    prepared = client.post(
        f"/api/plugins/douyin-lead/live-leads/{lead_id}/direct-message-actions"
    ).json()
    approved = client.post(
        f"/api/plugins/douyin-lead/direct-message-actions/{prepared['id']}/approve",
        json={"expiresInSeconds": 300},
    ).json()
    service = DirectMessageActionService(database)
    service.confirm_target(
        workspace_id="local-default",
        action_id=approved["id"],
        observed_profile_url=approved["targetProfileUrl"],
        observed_douyin_id=approved["targetDouyinId"],
        dispatch_owner="skill-run-1",
    )
    service.claim_dispatch(
        workspace_id="local-default",
        action_id=approved["id"],
        dispatch_owner="skill-run-1",
    )
    service.submit_result(
        workspace_id="local-default",
        action_id=approved["id"],
        status="unknown",
        verification={"code": "READ_BACK_TIMEOUT", "read_back": False},
        actor="skill-run-1",
    )

    detail = client.get(
        f"/api/plugins/douyin-lead/direct-message-actions/{approved['id']}"
    )
    unsupported_execute = client.post(
        f"/api/plugins/douyin-lead/direct-message-actions/{approved['id']}/execute"
    )

    assert detail.status_code == 200
    assert detail.json()["action"]["status"] == "unknown"
    assert unsupported_execute.status_code == 404


def test_automation_policy_starts_in_manual_mode(
    client: TestClient,
) -> None:
    response = client.get(
        "/api/plugins/douyin-lead/direct-message-automation-policy"
    )

    assert response.status_code == 200
    assert response.json() == {
        "circuitBreakerOpen": False,
        "circuitBreakerReason": None,
        "dailyCap": 10,
        "dailySent": 0,
        "eligibleForAutomatic": False,
        "enabledRuleIds": [],
        "minimumVerifiedManualSends": 1,
        "mode": "manual",
        "remainingDailyCap": 10,
        "updatedAt": response.json()["updatedAt"],
        "verifiedManualSends": 0,
    }


def test_automation_policy_requires_verified_manual_send_and_can_open_circuit(
    client: TestClient,
) -> None:
    database, lead_id = _seed_verified_live_lead()

    blocked = client.patch(
        "/api/plugins/douyin-lead/direct-message-automation-policy",
        json={"mode": "automatic"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "AUTOMATION_NOT_ELIGIBLE"

    prepared = client.post(
        f"/api/plugins/douyin-lead/live-leads/{lead_id}/direct-message-actions"
    ).json()
    approved = client.post(
        f"/api/plugins/douyin-lead/direct-message-actions/{prepared['id']}/approve",
        json={"expiresInSeconds": 300},
    ).json()
    with database.transaction() as conn:
        conn.execute(
            "UPDATE direct_message_actions SET status = 'verified' WHERE id = ?",
            (approved["id"],),
        )

    automatic = client.patch(
        "/api/plugins/douyin-lead/direct-message-automation-policy",
        json={"mode": "automatic"},
    )
    assert automatic.status_code == 200
    assert automatic.json()["mode"] == "automatic"
    assert automatic.json()["enabledRuleIds"]

    circuit = client.post(
        "/api/plugins/douyin-lead/direct-message-automation-policy/circuit-break",
        json={"reason": "test browser disconnected"},
    )
    assert circuit.status_code == 200
    assert circuit.json()["mode"] == "manual"
    assert circuit.json()["circuitBreakerOpen"] is True
