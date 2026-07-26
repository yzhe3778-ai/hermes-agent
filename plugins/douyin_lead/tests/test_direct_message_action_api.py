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
from plugins.douyin_lead.storage.repositories import LiveEventRepository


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


def test_automation_policy_is_read_only_and_starts_in_manual_mode(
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
        "eligibleForAutomatic": False,
        "enabledRuleIds": [],
        "minimumVerifiedManualSends": 10,
        "mode": "manual",
        "updatedAt": response.json()["updatedAt"],
        "verifiedManualSends": 0,
    }
