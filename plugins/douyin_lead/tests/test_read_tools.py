import json
from pathlib import Path

import pytest

from plugins.douyin_lead.domain.service import DouyinLeadService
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
from plugins.douyin_lead.storage.repositories import (
    EvidenceRepository,
    LiveEventRepository,
)
from plugins.douyin_lead.tools.read_tools import (
    TOOL_SPECS,
    handle_get_lead,
    handle_list_evidence,
    handle_list_leads,
    handle_submit_analysis,
    handle_enqueue_profile_lookup,
    handle_claim_profile_lookup,
    handle_claim_direct_message_dispatch,
    handle_confirm_direct_message_target,
    handle_get_direct_message_action,
    handle_get_profile_lookup,
    handle_list_profile_lookups,
    handle_submit_profile_lookup,
    handle_submit_profile_lookup_result,
    handle_submit_direct_message_result,
)


@pytest.fixture
def seeded_comment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> str:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    service = DouyinLeadService()
    service.initialize()
    evidence = EvidenceRepository(service.database)
    content, _ = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id="7420001",
        url="https://www.douyin.com/video/7420001",
        author_id="creator-hash",
        author_label="木门工厂老周",
        title="全屋木门怎么选",
        raw_ref="raw/private/content",
    )
    comment, _ = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-1",
        author_id="viewer-hash",
        author_label="准备装修的小林",
        text="最近在装修，想了解木门报价。",
        canonical_hash="comment-hash-1",
        raw_ref="raw/private/comment",
    )
    return comment.id


def test_tool_surface_has_no_external_browser_action_names() -> None:
    names = {spec.name for spec in TOOL_SPECS}

    assert "douyin_lead_list_evidence" in names
    assert "douyin_lead_submit_analysis" in names
    assert "douyin_lead_submit_draft" in names
    assert all(
        fragment not in name
        for name in names
        for fragment in ("click", "press", "reply", "send")
    )


def test_agent_can_read_evidence_and_submit_typed_analysis_without_raw_paths(
    seeded_comment: str,
) -> None:
    evidence_result = json.loads(handle_list_evidence({"limit": 10}))

    assert evidence_result["ok"] is True
    assert evidence_result["items"][0]["id"] == seeded_comment
    serialized = json.dumps(evidence_result, ensure_ascii=False)
    assert "raw/private" not in serialized
    assert "raw_ref" not in serialized

    submitted = json.loads(
        handle_submit_analysis({
            "source_id": seeded_comment,
            "source_kind": "comment",
            "intent_score": 84,
            "intent_labels": ["explicit_need", "budget_mentioned"],
            "risk_labels": [],
            "rationale": "用户明确表达装修需求并询问报价。",
        })
    )

    assert submitted["ok"] is True
    lead_id = submitted["lead"]["id"]
    listed = json.loads(handle_list_leads({"limit": 10}))
    detail = json.loads(handle_get_lead({"lead_id": lead_id}))
    assert listed["items"][0]["intentScore"] == 84
    assert detail["lead"]["rationale"] == "用户明确表达装修需求并询问报价。"


def test_invalid_analysis_returns_a_stable_local_error(seeded_comment: str) -> None:
    result = json.loads(
        handle_submit_analysis({
            "source_id": seeded_comment,
            "source_kind": "comment",
            "intent_score": 130,
            "intent_labels": [],
            "risk_labels": [],
            "rationale": "越界分数",
        })
    )

    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_REQUEST"


def test_profile_lookup_handoff_is_public_and_read_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from plugins.douyin_lead.domain.native_chrome_handoff import list_lookups
    from plugins.douyin_lead.storage.database import DouyinLeadDatabase

    database = DouyinLeadDatabase(tmp_path / "lead.db")
    database.initialize()
    monkeypatch.setattr(
        "plugins.douyin_lead.tools.read_tools._service",
        lambda: type("Service", (), {"database": database})(),
    )

    queued = json.loads(handle_enqueue_profile_lookup({
        "nickname": "爱马仕",
        "room_url": "https://live.douyin.com/20764739274",
    }))
    assert queued["ok"] is True
    assert queued["lookup"]["status"] == "queued"
    assert queued["lookup"]["profile_url"] is None
    assert queued["lookup"]["douyin_id"] is None

    listed = json.loads(handle_list_profile_lookups({"limit": 10}))
    assert listed["ok"] is True
    assert listed["items"][0]["nickname"] == "爱马仕"
    assert "cookies" not in json.dumps(listed, ensure_ascii=False).lower()
    assert len(list_lookups(database, "local-default")) == 1

    verified = json.loads(handle_submit_profile_lookup({
        "lookup_id": queued["lookup"]["id"],
        "nickname": "爱马仕",
        "profile_url": "https://www.douyin.com/user/public-profile-token",
        "douyin_id": "37304029145",
    }))
    assert verified["ok"] is True
    assert verified["lookup"]["status"] == "verified"
    assert verified["lookup"]["douyin_id"] == "37304029145"


def test_profile_lookup_claim_and_structured_failure_are_persisted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from plugins.douyin_lead.storage.database import DouyinLeadDatabase

    database = DouyinLeadDatabase(tmp_path / "lead.db")
    database.initialize()
    monkeypatch.setattr(
        "plugins.douyin_lead.tools.read_tools._service",
        lambda: type("Service", (), {"database": database})(),
    )
    queued = json.loads(
        handle_enqueue_profile_lookup(
            {
                "nickname": "测试用户",
                "room_url": "https://live.douyin.com/123",
            }
        )
    )["lookup"]

    claimed = json.loads(
        handle_claim_profile_lookup({"lookup_id": queued["id"]})
    )
    failed = json.loads(
        handle_submit_profile_lookup_result(
            {
                "lookup_id": queued["id"],
                "status": "blocked",
                "failure_code": "RISK_CONTROL",
                "failure_message": "页面出现风险提示",
            }
        )
    )
    fetched = json.loads(
        handle_get_profile_lookup({"lookup_id": queued["id"]})
    )

    assert claimed["ok"] is True
    assert claimed["lookup"]["status"] == "resolving"
    assert claimed["lookup"]["attempt_count"] == 1
    assert failed["ok"] is True
    assert failed["lookup"]["status"] == "blocked"
    assert fetched["lookup"]["failure_code"] == "RISK_CONTROL"


def test_profile_lookup_second_claim_returns_stable_transition_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from plugins.douyin_lead.storage.database import DouyinLeadDatabase

    database = DouyinLeadDatabase(tmp_path / "lead.db")
    database.initialize()
    monkeypatch.setattr(
        "plugins.douyin_lead.tools.read_tools._service",
        lambda: type("Service", (), {"database": database})(),
    )
    queued = json.loads(
        handle_enqueue_profile_lookup(
            {
                "nickname": "测试用户",
                "room_url": "https://live.douyin.com/123",
            }
        )
    )["lookup"]

    handle_claim_profile_lookup({"lookup_id": queued["id"]})
    duplicate = json.loads(
        handle_claim_profile_lookup({"lookup_id": queued["id"]})
    )

    assert duplicate["ok"] is False
    assert duplicate["error"]["code"] == "INVALID_STATE_TRANSITION"


def test_direct_message_tools_enforce_approved_single_dispatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from plugins.douyin_lead.storage.database import DouyinLeadDatabase

    database = DouyinLeadDatabase(tmp_path / "lead.db")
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
        event_key="room:123:event:tool-dm",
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
    action = service.request_approval(
        workspace_id="local-default",
        action_id=action.id,
    )
    monkeypatch.setattr(
        "plugins.douyin_lead.tools.read_tools._service",
        lambda: type("Service", (), {"database": database})(),
    )

    fetched = json.loads(
        handle_get_direct_message_action({"action_id": action.id})
    )
    confirmed = json.loads(
        handle_confirm_direct_message_target(
            {
                "action_id": action.id,
                "dispatch_owner": "skill-run-1",
                "observed_douyin_id": action.target_douyin_id,
                "observed_profile_url": action.target_profile_url,
            }
        )
    )
    permit = json.loads(
        handle_claim_direct_message_dispatch(
            {
                "action_id": action.id,
                "dispatch_owner": "skill-run-1",
            }
        )
    )
    duplicate = json.loads(
        handle_claim_direct_message_dispatch(
            {
                "action_id": action.id,
                "dispatch_owner": "skill-run-1",
            }
        )
    )
    result = json.loads(
        handle_submit_direct_message_result(
            {
                "action_id": action.id,
                "actor": "skill-run-1",
                "status": "verified",
                "verification": {
                    "message_sha256": action.message_sha256,
                    "read_back": True,
                },
            }
        )
    )

    assert fetched["action"]["status"] == "approved"
    assert confirmed["action"]["status"] == "target_verified"
    assert permit["ok"] is True
    assert permit["message_text"] == "你好，可以给你介绍方案。"
    assert permit["dispatch_token"].startswith("dm_dispatch_")
    assert duplicate["ok"] is False
    assert duplicate["error"]["code"] == "INVALID_STATE_TRANSITION"
    assert result["action"]["status"] == "verified"
