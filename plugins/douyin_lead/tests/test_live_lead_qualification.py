from pathlib import Path

from plugins.douyin_lead.domain.live_lead_qualification import (
    LiveLeadQualificationService,
    MessageRuleService,
    normalize_match_text,
)
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import LiveEventRepository


def _database(tmp_path: Path) -> DouyinLeadDatabase:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()
    return database


def test_match_normalization_uses_nfkc_casefold_and_collapsed_whitespace() -> None:
    assert normalize_match_text("  ＡI   报价\n") == "ai 报价"


def test_enabled_rule_qualifies_once_and_enqueues_one_lookup(
    tmp_path: Path,
) -> None:
    database = _database(tmp_path)
    rule = MessageRuleService(database).create(
        workspace_id="local-default",
        name="AI 报价",
        keywords=["ＡＩ   报价"],
        reply_template="您好，可以给您介绍方案。",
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
        event_key="room:123:event:qualified",
        payload={
            "author_label": "测试用户",
            "text": "想了解 ai    报价",
        },
    )
    service = LiveLeadQualificationService(database)

    first = service.qualify(
        workspace_id="local-default",
        room_url=session.room_url,
        event=event,
    )
    replay = service.qualify(
        workspace_id="local-default",
        room_url=session.room_url,
        event=event,
    )

    assert first is not None
    assert first.created is True
    assert first.lead.status == "qualified"
    assert first.match.message_rule_id == rule.id
    assert first.match.matched_keywords == ["ai 报价"]
    assert first.lookup is not None
    assert first.lookup.status == "queued"
    assert replay is not None
    assert replay.created is False
    assert replay.lead.id == first.lead.id
    assert replay.lookup is not None
    assert replay.lookup.id == first.lookup.id
    with database.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 1
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM native_profile_lookups"
            ).fetchone()[0]
            == 1
        )
        assert conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0] == 1


def test_qualified_live_comment_preserves_collected_public_profile_link(
    tmp_path: Path,
) -> None:
    database = _database(tmp_path)
    MessageRuleService(database).create(
        workspace_id="local-default",
        name="报价",
        keywords=["报价"],
        reply_template="您好。",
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
        event_key="room:123:event:profile-link",
        payload={
            "author_label": "公开主页用户",
            "author_profile_url": "https://www.douyin.com/user/MS4wLjABAAAA_profile-link?from=chat",
            "text": "请问报价",
        },
    )

    result = LiveLeadQualificationService(database).qualify(
        workspace_id="local-default",
        room_url=session.room_url,
        event=event,
    )

    assert result is not None
    assert result.lookup is not None
    assert result.lookup.status == "queued"
    assert result.lookup.source == "live-comment-profile-link"
    assert (
        result.lookup.profile_url
        == "https://www.douyin.com/user/MS4wLjABAAAA_profile-link"
    )


def test_disabled_rule_does_not_qualify(tmp_path: Path) -> None:
    database = _database(tmp_path)
    MessageRuleService(database).create(
        workspace_id="local-default",
        name="停用规则",
        keywords=["报价"],
        reply_template="您好。",
        enabled=False,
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
        event_key="room:123:event:disabled",
        payload={"author_label": "测试用户", "text": "请问报价"},
    )

    result = LiveLeadQualificationService(database).qualify(
        workspace_id="local-default",
        room_url=session.room_url,
        event=event,
    )

    assert result is None


def test_rule_snapshot_does_not_change_after_rule_edit(tmp_path: Path) -> None:
    database = _database(tmp_path)
    rules = MessageRuleService(database)
    rule = rules.create(
        workspace_id="local-default",
        name="价格",
        keywords=["价格"],
        reply_template="第一版",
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
        event_key="room:123:event:snapshot",
        payload={"author_label": "测试用户", "text": "价格"},
    )
    qualified = LiveLeadQualificationService(database).qualify(
        workspace_id="local-default",
        room_url=session.room_url,
        event=event,
    )
    assert qualified is not None

    rules.update(
        workspace_id="local-default",
        rule_id=rule.id,
        name=rule.name,
        keywords=["价格"],
        reply_template="第二版",
        enabled=True,
    )

    assert qualified.match.rule_snapshot["reply_template"] == "第一版"


def test_all_matching_rules_and_keywords_are_snapshotted(tmp_path: Path) -> None:
    database = _database(tmp_path)
    rules = MessageRuleService(database)
    first = rules.create(
        workspace_id="local-default",
        name="价格",
        keywords=["价格", "报价"],
        reply_template="价格模板",
    )
    second = rules.create(
        workspace_id="local-default",
        name="方案",
        keywords=["方案", "报价"],
        reply_template="方案模板",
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
        event_key="room:123:event:multi-rule",
        payload={"author_label": "测试用户", "text": "想看价格方案和报价"},
    )

    qualified = LiveLeadQualificationService(database).qualify(
        workspace_id="local-default",
        room_url=session.room_url,
        event=event,
    )

    assert qualified is not None
    assert qualified.match.message_rule_id == first.id
    assert qualified.match.matched_keywords == ["价格", "报价", "方案"]
    assert qualified.match.rule_snapshot["all_matches"] == [
        {
            "id": first.id,
            "matched_keywords": ["价格", "报价"],
            "name": "价格",
            "version": 1,
        },
        {
            "id": second.id,
            "matched_keywords": ["方案", "报价"],
            "name": "方案",
            "version": 1,
        },
    ]
