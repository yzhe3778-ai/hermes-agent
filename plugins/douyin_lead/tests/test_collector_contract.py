from pathlib import Path

import pytest

from plugins.douyin_lead.adapters.collector import (
    CollectionSpec,
    RawComment,
    RawContentItem,
    RawCreator,
    raw_record_from_mapping,
)
from plugins.douyin_lead.adapters.fake_collector import FakeCollectorAdapter


FIXTURE = Path(__file__).parent / "fixtures" / "mediacrawler" / "douyin-search.jsonl"


def test_fake_collector_implements_complete_read_only_contract() -> None:
    collector = FakeCollectorAdapter(FIXTURE)
    spec = CollectionSpec(
        keywords=("木门 装修",),
        works_limit=3,
        comments_per_work=20,
        poc=True,
    )

    assert collector.health().ready is True
    run = collector.start(spec)
    status = collector.status(run.id)
    records = list(collector.iter_records(run.id))
    logs = collector.logs(run.id, cursor=None)

    assert status.state == "completed"
    assert [type(record) for record in records] == [RawContentItem, RawComment, RawComment]
    assert records[0].platform_item_id == "work-100"
    assert records[1].platform_comment_id == "comment-100"
    assert records[1].text == "请问可以做全屋木门方案吗？"
    assert logs.entries
    assert logs.next_cursor == str(logs.entries[-1].id)


def test_log_cursor_is_monotonic() -> None:
    collector = FakeCollectorAdapter(FIXTURE)
    run = collector.start(
        CollectionSpec(keywords=("测试",), works_limit=1, comments_per_work=1, poc=True)
    )

    first = collector.logs(run.id, cursor=None)
    second = collector.logs(run.id, cursor=first.next_cursor)

    assert [entry.id for entry in first.entries] == sorted(entry.id for entry in first.entries)
    assert second.entries == ()
    assert second.next_cursor == first.next_cursor


def test_stopped_run_cannot_emit_records() -> None:
    collector = FakeCollectorAdapter(FIXTURE, complete_immediately=False)
    run = collector.start(
        CollectionSpec(keywords=("测试",), works_limit=1, comments_per_work=1, poc=True)
    )

    collector.stop(run.id)

    assert collector.status(run.id).state == "stopped"
    with pytest.raises(RuntimeError, match="stopped run"):
        list(collector.iter_records(run.id))


def test_unknown_run_is_rejected() -> None:
    collector = FakeCollectorAdapter(FIXTURE)

    with pytest.raises(KeyError):
        collector.status("missing-run")


def test_creator_contract_keeps_only_public_aggregates() -> None:
    record = raw_record_from_mapping(
        {
            "record_type": "creator",
            "creator_hash": "anonymous-hash",
            "nickname": "木***厂",
            "follower_count": "12000",
            "following_count": 50,
            "total_favorited": "9999",
            "aweme_count": 42,
            "gender": 1,
            "avatar": "https://example.invalid/avatar.jpg",
            "signature": "private",
            "ip_location": "private",
            "uid": "raw-uid",
            "sec_uid": "raw-sec-uid",
            "phone": "13800000000",
        }
    )

    assert isinstance(record, RawCreator)
    assert record.author_id == "anonymous-hash"
    assert record.display_name == "木***厂"
    assert record.follower_count == 12000
    assert record.following_count == 50
    assert record.total_favorited == 9999
    assert record.aweme_count == 42
    serialized = repr(record).lower()
    for forbidden in (
        "gender",
        "avatar",
        "signature",
        "ip_location",
        "raw-uid",
        "raw-sec-uid",
        "13800000000",
    ):
        assert forbidden not in serialized


def test_comment_contract_accepts_only_explicit_source_identity_fields() -> None:
    record = raw_record_from_mapping(
        {
            "record_type": "comment",
            "comment_id": "comment-identity-1",
            "aweme_id": "work-identity-1",
            "creator_hash": "anonymous-hash",
            "platform_user_id": "official-comment-user-id",
            "platform_user_id_kind": "comment_user_id",
            "visible_douyin_id": "public_douyin_123",
            "profile_url": "https://www.douyin.com/user/public-profile-123",
            "nickname": "公***户",
            "content": "预算两万元，想了解报价。",
            "create_time": 1752796810,
            "like_count": "23",
            "uid": "unreviewed-raw-uid",
            "sec_uid": "unreviewed-raw-sec-uid",
            "short_user_id": "unreviewed-short-user-id",
            "unique_id": "unreviewed-unique-id",
            "phone": "13800000000",
        }
    )

    assert isinstance(record, RawComment)
    assert record.author_id == "official-comment-user-id"
    assert record.author_id_kind == "comment_user_id"
    assert record.author_visible_id == "public_douyin_123"
    assert record.author_profile_url == "https://www.douyin.com/user/public-profile-123"
    assert record.like_count == 23
    serialized = repr(record)
    assert "unreviewed-raw-uid" not in serialized
    assert "unreviewed-raw-sec-uid" not in serialized
    assert "unreviewed-short-user-id" not in serialized
    assert "unreviewed-unique-id" not in serialized
    assert "13800000000" not in serialized
