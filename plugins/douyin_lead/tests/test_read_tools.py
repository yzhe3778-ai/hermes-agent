import json
from pathlib import Path

import pytest

from plugins.douyin_lead.domain.service import DouyinLeadService
from plugins.douyin_lead.storage.repositories import EvidenceRepository
from plugins.douyin_lead.tools.read_tools import (
    TOOL_SPECS,
    handle_get_lead,
    handle_list_evidence,
    handle_list_leads,
    handle_submit_analysis,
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
