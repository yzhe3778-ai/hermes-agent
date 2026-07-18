from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from plugins.douyin_lead.dashboard import plugin_api
from plugins.douyin_lead.domain.reply_actions import (
    BrowserDispatchResult,
    BrowserTargetSnapshot,
    BrowserVerificationResult,
    ReplyActionService,
)
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import EvidenceRepository


class FakeApiReplyBrowser:
    dispatch_count = 0

    def inspect(self, action):
        return BrowserTargetSnapshot(
            risk_code=None,
            snapshot_version="snapshot-api-1",
            target_fingerprint=action.target_fingerprint,
            url=action.target_url,
        )

    def dispatch(self, action, *, reply_text: str, snapshot_version: str):
        del reply_text
        self.dispatch_count += 1
        return BrowserDispatchResult(
            dispatched=True,
            final_url=action.target_url,
            input_verified=True,
            snapshot_version=snapshot_version,
            target_fingerprint=action.target_fingerprint,
            verification=None,
        )

    def verify(self, action, *, reply_text: str):
        del reply_text
        return BrowserVerificationResult(
            final_url=action.target_url,
            outcome="verified",
            target_fingerprint=action.target_fingerprint,
        )


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    app = FastAPI()
    app.include_router(plugin_api.router, prefix="/api/plugins/douyin-lead")
    return TestClient(app)


def _seed_approved_draft() -> tuple[ReplyActionService, str]:
    database = DouyinLeadDatabase(
        Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "douyin_lead.db"
    )
    database.initialize()
    evidence = EvidenceRepository(database)
    content, _ = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id="7420001",
        url="https://www.douyin.com/video/7420001",
        author_id="creator-1",
        title="全屋木门怎么选",
    )
    comment, _ = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-platform-1",
        author_id="viewer-1",
        text="想了解木门报价。",
        canonical_hash="comment-hash-1",
    )
    lead = evidence.create_lead(
        workspace_id="local-default",
        source_kind="comment",
        source_id=comment.id,
        intent_score=80,
        intent_labels=["explicit_need"],
        risk_labels=[],
        rationale="用户询问报价。",
    )
    draft = evidence.create_reply_draft(
        workspace_id="local-default",
        lead_id=lead.id,
        knowledge_refs=[],
        text="可以先说说您更关注材质还是预算。",
        text_sha256="reply-digest-api",
        model_ref="fake/model",
        status="approved",
    )
    service = ReplyActionService(database)
    service.audit.append(
        workspace_id="local-default",
        actor="current-user",
        action="reply_draft.content_approved",
        target=draft.id,
        result="approved",
        payload={"draft_id": draft.id},
    )
    return service, draft.id


def test_reply_action_api_keeps_prepare_approval_dispatch_and_verify_separate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, draft_id = _seed_approved_draft()
    monkeypatch.setattr(plugin_api, "_reply_action_service", lambda: service)
    browser = FakeApiReplyBrowser()
    monkeypatch.setattr(
        plugin_api,
        "_reply_browser_adapter",
        lambda operator_session_id: (
            browser if operator_session_id == "desktop-session-1" else None
        ),
    )

    prepared = client.post(f"/api/plugins/douyin-lead/drafts/{draft_id}/reply-actions")
    assert prepared.status_code == 201
    action = prepared.json()
    assert action["status"] == "pending_approval"
    assert action["approvalId"] is None

    listed = client.get("/api/plugins/douyin-lead/reply-actions")
    assert [item["actionId"] for item in listed.json()["items"]] == [action["actionId"]]

    detail = client.get(f"/api/plugins/douyin-lead/reply-actions/{action['actionId']}")
    assert detail.status_code == 200
    assert detail.json()["action"] == action
    assert [event["action"] for event in detail.json()["auditEvents"]] == [
        "reply_draft.content_approved",
        "reply_action.prepared",
    ]

    approved = client.post(
        f"/api/plugins/douyin-lead/reply-actions/{action['actionId']}/request-approval",
        json={"expiresInSeconds": 300},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["approvalId"].startswith("approval_")

    dispatched = client.post(
        f"/api/plugins/douyin-lead/reply-actions/{action['actionId']}/execute",
        json={"operatorSessionId": "desktop-session-1"},
    )
    assert dispatched.status_code == 200
    assert dispatched.json()["action"]["status"] == "dispatched"
    assert browser.dispatch_count == 1

    repeated = client.post(
        f"/api/plugins/douyin-lead/reply-actions/{action['actionId']}/execute",
        json={"operatorSessionId": "desktop-session-1"},
    )
    assert repeated.status_code == 409
    assert repeated.json()["code"] == "ACTION_ALREADY_DISPATCHED"
    assert browser.dispatch_count == 1

    verified = client.post(
        f"/api/plugins/douyin-lead/reply-actions/{action['actionId']}/verify",
        json={"operatorSessionId": "desktop-session-1"},
    )
    assert verified.status_code == 200
    assert verified.json()["action"]["status"] == "verified"
    assert browser.dispatch_count == 1
    audit_actions = [item["action"] for item in verified.json()["auditEvents"]]
    assert "reply_action.approved" in audit_actions
    assert "reply_action.dispatch_claimed" in audit_actions
    assert "reply_action.verified" in audit_actions


def test_reply_action_api_requires_valid_expiry_and_attached_browser(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, draft_id = _seed_approved_draft()
    monkeypatch.setattr(plugin_api, "_reply_action_service", lambda: service)
    monkeypatch.setattr(plugin_api, "_reply_browser_adapter", lambda _session_id: None)
    action = client.post(
        f"/api/plugins/douyin-lead/drafts/{draft_id}/reply-actions"
    ).json()

    invalid_expiry = client.post(
        f"/api/plugins/douyin-lead/reply-actions/{action['actionId']}/request-approval",
        json={"expiresInSeconds": 1},
    )
    assert invalid_expiry.status_code == 422

    client.post(
        f"/api/plugins/douyin-lead/reply-actions/{action['actionId']}/request-approval",
        json={"expiresInSeconds": 300},
    )
    unavailable = client.post(
        f"/api/plugins/douyin-lead/reply-actions/{action['actionId']}/execute",
        json={"operatorSessionId": "missing-session"},
    )
    assert unavailable.status_code == 409
    assert unavailable.json()["code"] == "OPERATOR_BROWSER_UNAVAILABLE"
