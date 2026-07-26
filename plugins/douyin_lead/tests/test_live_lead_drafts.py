from pathlib import Path

import pytest

from plugins.douyin_lead.domain.live_lead_drafts import (
    LiveLeadDraftError,
    LiveLeadDraftService,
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
    EvidenceRepository,
    LiveEventRepository,
)


def _seed(tmp_path: Path, *, template: str = "你好 {{nickname}}，可以给你介绍方案。"):
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()
    rule = MessageRuleService(database).create(
        workspace_id="local-default",
        name="方案咨询",
        keywords=["方案"],
        reply_template=template,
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
        event_key="room:123:event:draft",
        payload={"author_label": "小林", "text": "想了解方案"},
    )
    qualified = LiveLeadQualificationService(database).qualify(
        workspace_id="local-default",
        room_url=session.room_url,
        event=event,
    )
    assert qualified is not None
    assert qualified.lookup is not None
    return database, rule, qualified


def test_verified_lookup_automatically_creates_rule_grounded_draft(
    tmp_path: Path,
) -> None:
    database, rule, qualified = _seed(tmp_path)
    lookup = qualified.lookup
    assert lookup is not None
    claim_lookup(database, "local-default", lookup.id)

    verified = submit_lookup_result(
        database,
        "local-default",
        lookup.id,
        status="verified",
        profile_url="https://www.douyin.com/user/example",
        douyin_id="public-id",
    )

    drafts = EvidenceRepository(database).list_reply_drafts(
        "local-default", qualified.lead.id
    )
    assert verified.status == "verified"
    assert len(drafts) == 1
    assert drafts[0].status == "needs_review"
    assert drafts[0].text == "你好 小林，可以给你介绍方案。"
    assert drafts[0].model_ref == "deterministic/message-rule-template"
    assert drafts[0].knowledge_refs[0]["id"] == rule.id
    assert drafts[0].knowledge_refs[0]["version"] == f"message-rule:{rule.id}:v1"


def test_draft_uses_match_snapshot_after_rule_changes(tmp_path: Path) -> None:
    database, rule, qualified = _seed(tmp_path, template="第一版")
    MessageRuleService(database).update(
        workspace_id="local-default",
        rule_id=rule.id,
        name=rule.name,
        keywords=rule.keywords,
        reply_template="第二版",
        enabled=True,
    )
    lookup = qualified.lookup
    assert lookup is not None
    claim_lookup(database, "local-default", lookup.id)
    submit_lookup_result(
        database,
        "local-default",
        lookup.id,
        status="verified",
        profile_url="https://www.douyin.com/user/example",
        douyin_id="public-id",
    )

    draft = EvidenceRepository(database).list_reply_drafts(
        "local-default", qualified.lead.id
    )[0]

    assert draft.text == "第一版"
    assert draft.knowledge_refs[0]["version"] == f"message-rule:{rule.id}:v1"


def test_draft_generation_requires_verified_lookup(tmp_path: Path) -> None:
    database, _rule, qualified = _seed(tmp_path)

    with pytest.raises(LiveLeadDraftError) as error:
        LiveLeadDraftService(database).ensure_for_lead(
            workspace_id="local-default",
            lead_id=qualified.lead.id,
        )

    assert error.value.code == "LOOKUP_NOT_VERIFIED"


def test_ensure_draft_is_idempotent(tmp_path: Path) -> None:
    database, _rule, qualified = _seed(tmp_path)
    lookup = qualified.lookup
    assert lookup is not None
    claim_lookup(database, "local-default", lookup.id)
    submit_lookup_result(
        database,
        "local-default",
        lookup.id,
        status="verified",
        profile_url="https://www.douyin.com/user/example",
        douyin_id="public-id",
    )
    service = LiveLeadDraftService(database)

    first = service.ensure_for_lead(
        workspace_id="local-default",
        lead_id=qualified.lead.id,
    )
    second = service.ensure_for_lead(
        workspace_id="local-default",
        lead_id=qualified.lead.id,
    )

    assert first.id == second.id
