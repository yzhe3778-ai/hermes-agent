from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from plugins.douyin_lead.adapters.collector import (
    CollectionSpec,
    RawComment,
    RawContentItem,
    RawCreator,
)
from plugins.douyin_lead.adapters.mediacrawler import (
    CheckoutVerification,
    MediaCrawlerAdapter,
    MediaCrawlerAdapterError,
    inspect_mediacrawler_checkout,
)


TESTED_COMMIT = "0625e01a6bc717a3fc9c96d3dac7fb8957043838"


def _verified_checkout() -> CheckoutVerification:
    return CheckoutVerification(
        ready=True,
        commit=TESTED_COMMIT,
        message="isolated profile verified",
        profile_dir="browser_data/cdp_dy_user_data_dir",
        poc_cap_enforced=True,
        public_creator_metrics_supported=True,
        public_comment_identity_supported=True,
    )


class FakeMediaCrawlerServer:
    def __init__(self) -> None:
        self.status = "idle"
        self.error_message: str | None = None
        self.exit_code: int | None = None
        self.start_payload: dict[str, Any] | None = None
        self.stop_calls = 0
        self.data_list_calls = 0
        self.data_prefix = "search"
        self.reported_aweme_ids: list[str] = []
        self.baseline_has_all_records = False
        self.content_records: list[dict[str, Any]] = [
            {"aweme_id": "old-work", "aweme_url": "https://www.douyin.com/video/old-work"},
            {
                "aweme_id": "work-1",
                "aweme_url": "https://www.douyin.com/video/work-1",
                "title": "木门怎么选",
                "creator_hash": "creator-hash",
                "nickname": "创***者",
                "create_time": 1752796800,
            },
        ]
        self.comment_records: list[dict[str, Any]] = [
            {"comment_id": "old-comment", "aweme_id": "old-work", "content": "old"},
            {
                "comment_id": "comment-1",
                "aweme_id": "work-1",
                "content": "想了解环保等级",
                "creator_hash": "viewer-hash-1",
                "nickname": "用***户",
                "create_time": 1752796810,
                "visible_douyin_id": "public-user-1",
                "profile_url": "https://www.douyin.com/user/public-profile-1",
            },
            {
                "comment_id": "comment-2",
                "aweme_id": "work-1",
                "content": "可以做全屋方案吗",
                "creator_hash": "viewer-hash-2",
                "nickname": "另***人",
                "create_time": 1752796820,
            },
        ]
        self.creator_records: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/health":
            return httpx.Response(200, json={"status": "ok"})
        if path == "/api/crawler/status":
            return httpx.Response(
                200,
                json={
                    "status": self.status,
                    "platform": "dy" if self.status != "idle" else None,
                    "crawler_type": "search" if self.status != "idle" else None,
                    "started_at": "2026-07-18T10:00:00",
                    "error_message": self.error_message,
                },
            )
        if path == "/api/crawler/start":
            self.start_payload = json.loads(request.content)
            self.status = "running"
            return httpx.Response(200, json={"status": "ok", "message": "Crawler started successfully"})
        if path == "/api/crawler/stop":
            self.stop_calls += 1
            self.status = "idle"
            return httpx.Response(200, json={"status": "ok", "message": "Crawler stopped successfully"})
        if path == "/api/crawler/logs":
            terminal_log = (
                {
                    "id": 3,
                    "timestamp": "10:01:01",
                    "level": "warning",
                    "message": f"Crawler exited with code: {self.exit_code}",
                }
                if self.exit_code is not None
                else None
            )
            return httpx.Response(
                200,
                json={
                    "logs": [
                        {"id": 1, "timestamp": "10:00:00", "level": "info", "message": "started"},
                        {"id": 2, "timestamp": "10:01:00", "level": "success", "message": "completed"},
                        *[
                            {
                                "id": 10 + index,
                                "timestamp": "10:00:30",
                                "level": "info",
                                "message": f"douyin aweme id: {aweme_id}",
                            }
                            for index, aweme_id in enumerate(self.reported_aweme_ids)
                        ],
                        *([terminal_log] if terminal_log is not None else []),
                    ]
                },
            )
        if path == "/api/data/files":
            self.data_list_calls += 1
            after_run = self.baseline_has_all_records or self.data_list_calls > 1
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "name": f"{self.data_prefix}_contents_2026-07-18.json",
                            "path": f"douyin/json/{self.data_prefix}_contents_2026-07-18.json",
                            "size": 100,
                            "modified_at": 1,
                            "record_count": len(self.content_records) if after_run else 1,
                        },
                        {
                            "name": f"{self.data_prefix}_comments_2026-07-18.json",
                            "path": f"douyin/json/{self.data_prefix}_comments_2026-07-18.json",
                            "size": 200,
                            "modified_at": 1,
                            "record_count": len(self.comment_records) if after_run else 1,
                        },
                        {
                            "name": f"{self.data_prefix}_creators_2026-07-18.json",
                            "path": f"douyin/json/{self.data_prefix}_creators_2026-07-18.json",
                            "size": 100,
                            "modified_at": 1,
                            "record_count": len(self.creator_records),
                        },
                    ]
                },
            )
        if path.endswith("_contents_2026-07-18.json"):
            return httpx.Response(
                200,
                json={
                    "data": self.content_records,
                    "total": len(self.content_records),
                },
            )
        if path.endswith("_comments_2026-07-18.json"):
            return httpx.Response(
                200,
                json={
                    "data": self.comment_records,
                    "total": len(self.comment_records),
                },
            )
        if path.endswith("_creators_2026-07-18.json"):
            return httpx.Response(
                200,
                json={
                    "data": self.creator_records,
                    "total": len(self.creator_records),
                },
            )
        return httpx.Response(404, json={"detail": "missing"})


@pytest.fixture
def fake_server() -> FakeMediaCrawlerServer:
    return FakeMediaCrawlerServer()


@pytest.fixture
def adapter(fake_server: FakeMediaCrawlerServer) -> MediaCrawlerAdapter:
    client = httpx.Client(
        base_url="http://127.0.0.1:8080",
        transport=httpx.MockTransport(fake_server),
    )
    return MediaCrawlerAdapter(
        "http://127.0.0.1:8080",
        client=client,
        checkout_verifier=_verified_checkout,
    )


def _spec() -> CollectionSpec:
    return CollectionSpec(keywords=("木门 装修",), works_limit=3, comments_per_work=20, poc=True)


def _detail_spec() -> CollectionSpec:
    return CollectionSpec(
        keywords=(),
        works_limit=1,
        comments_per_work=20,
        poc=True,
        mode="detail",
        specified_ids=("https://www.douyin.com/video/7646665973897973043",),
    )


def test_health_requires_http_and_isolated_checkout(adapter: MediaCrawlerAdapter) -> None:
    health = adapter.health()

    assert health.ready is True
    assert health.version == TESTED_COMMIT


def test_start_status_logs_and_new_record_slice(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    run = adapter.start(_spec())

    assert run.state == "running"
    assert fake_server.start_payload is not None
    assert fake_server.start_payload == {
        "platform": "dy",
        "login_type": "qrcode",
        "crawler_type": "search",
        "keywords": "木门 装修",
        "start_page": 1,
        "enable_comments": True,
        "enable_sub_comments": False,
        "save_option": "json",
        "headless": False,
        "max_notes_count": 3,
        "max_comments_count": 20,
    }
    assert "cookies" not in fake_server.start_payload
    assert adapter.status(run.id).state == "running"

    first_logs = adapter.logs(run.id, cursor=None)
    next_logs = adapter.logs(run.id, cursor=first_logs.next_cursor)
    assert [entry.id for entry in first_logs.entries] == [1, 2]
    assert next_logs.entries == ()

    fake_server.status = "idle"
    assert adapter.status(run.id).state == "completed"
    records = list(adapter.iter_records(run.id))

    assert [type(record) for record in records] == [RawContentItem, RawComment, RawComment]
    assert [record.platform_item_id for record in records] == ["work-1", "work-1", "work-1"]
    assert isinstance(records[1], RawComment)
    assert records[1].platform_comment_id == "comment-1"
    assert records[1].author_visible_id == "public-user-1"
    assert records[1].author_profile_url == (
        "https://www.douyin.com/user/public-profile-1"
    )


def test_nonzero_exit_is_failed_even_if_legacy_sidecar_reports_idle(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    run = adapter.start(_spec())
    fake_server.exit_code = 1
    fake_server.status = "idle"

    status = adapter.status(run.id)

    assert status.state == "failed"
    assert status.error_message == "MediaCrawler 采集进程异常退出（代码 1）。"


def test_iter_records_skips_empty_text_comments_without_dropping_valid_results(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    fake_server.comment_records.insert(
        1,
        {
            "comment_id": "comment-sticker-only",
            "aweme_id": "work-1",
            "content": "",
            "pictures": "[sticker]",
        },
    )

    run = adapter.start(_spec())
    fake_server.status = "idle"
    records = list(adapter.iter_records(run.id))

    comments = [record for record in records if isinstance(record, RawComment)]
    assert [record.platform_comment_id for record in comments] == [
        "comment-1",
        "comment-2",
    ]


def test_search_mode_reimports_upserted_records_reported_by_the_current_run(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    aweme_id = "7627856885287012746"
    fake_server.baseline_has_all_records = True
    fake_server.reported_aweme_ids = [aweme_id]
    fake_server.content_records = [
        {
            "aweme_id": aweme_id,
            "aweme_url": f"https://www.douyin.com/video/{aweme_id}",
            "title": "本次复采作品",
            "source_keyword": "木门 装修",
        }
    ]
    fake_server.comment_records = [
        {
            "comment_id": "7664026429918888713",
            "aweme_id": aweme_id,
            "content": "复采评论",
        }
    ]

    run = adapter.start(_spec())
    adapter.logs(run.id, cursor=None)
    fake_server.status = "idle"
    records = list(adapter.iter_records(run.id))

    assert [type(record) for record in records] == [RawContentItem, RawComment]
    assert [record.platform_item_id for record in records] == [aweme_id, aweme_id]


def test_new_run_can_recover_from_a_terminal_sidecar_error(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    fake_server.status = "error"
    fake_server.error_message = "Crawler exited with code: 1"

    run = adapter.start(_spec())

    assert run.state == "running"
    assert fake_server.status == "running"


def test_start_detail_mode_sends_the_video_url_without_search_keywords(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    adapter.start(_detail_spec())

    assert fake_server.start_payload == {
        "platform": "dy",
        "login_type": "qrcode",
        "crawler_type": "detail",
        "specified_ids": "https://www.douyin.com/video/7646665973897973043",
        "start_page": 1,
        "enable_comments": True,
        "enable_sub_comments": False,
        "save_option": "json",
        "headless": False,
        "max_notes_count": 1,
        "max_comments_count": 20,
    }


def test_detail_mode_reads_existing_upserted_detail_files_for_the_requested_video(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    video_id = "7646665973897973043"
    fake_server.data_prefix = "detail"
    fake_server.baseline_has_all_records = True
    fake_server.content_records = [
        {
            "aweme_id": video_id,
            "aweme_url": f"https://www.douyin.com/video/{video_id}",
            "title": "指定视频",
        }
    ]
    fake_server.comment_records = [
        {
            "comment_id": "comment-1",
            "aweme_id": video_id,
            "content": "真实评论",
        },
        {
            "comment_id": "comment-1",
            "aweme_id": video_id,
            "content": "真实评论",
            "visible_douyin_id": "public-user-1",
            "profile_url": "https://www.douyin.com/user/public-profile-1",
        },
    ]

    run = adapter.start(_detail_spec())
    fake_server.status = "idle"

    records = list(adapter.iter_records(run.id))

    assert [type(record) for record in records] == [RawContentItem, RawComment]
    assert [record.platform_item_id for record in records] == [video_id, video_id]
    assert isinstance(records[1], RawComment)
    assert records[1].author_visible_id == "public-user-1"
    assert records[1].author_profile_url == (
        "https://www.douyin.com/user/public-profile-1"
    )


def test_start_creator_mode_sends_creator_ids_without_keywords(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    adapter.start(CollectionSpec(
        keywords=(),
        works_limit=3,
        comments_per_work=20,
        poc=True,
        mode="creator",
        creator_ids=("MS4wLjABAAAA_test_sec_user_id",),
    ))

    assert fake_server.start_payload == {
        "platform": "dy",
        "login_type": "qrcode",
        "crawler_type": "creator",
        "creator_ids": "MS4wLjABAAAA_test_sec_user_id",
        "start_page": 1,
        "enable_comments": True,
        "enable_sub_comments": False,
        "save_option": "json",
        "headless": False,
        "max_notes_count": 3,
        "max_comments_count": 20,
    }
    assert "keywords" not in fake_server.start_payload
    assert "specified_ids" not in fake_server.start_payload


def test_creator_mode_allows_missing_public_metrics_patch(
    fake_server: FakeMediaCrawlerServer,
) -> None:
    client = httpx.Client(
        base_url="http://127.0.0.1:8080",
        transport=httpx.MockTransport(fake_server),
    )
    adapter = MediaCrawlerAdapter(
        "http://127.0.0.1:8080",
        client=client,
        checkout_verifier=lambda: CheckoutVerification(
            ready=True,
            commit=TESTED_COMMIT,
            message="creator metrics patch missing",
            profile_dir="browser_data/cdp_dy_user_data_dir",
            poc_cap_enforced=True,
            public_creator_metrics_supported=False,
            public_comment_identity_supported=True,
        ),
    )

    adapter.start(
        CollectionSpec(
            keywords=(),
            works_limit=3,
            comments_per_work=20,
            poc=True,
            mode="creator",
            creator_ids=("MS4wLjABAAAA_test",),
        )
    )

    assert fake_server.start_payload is not None
    assert fake_server.start_payload["crawler_type"] == "creator"
    assert fake_server.start_payload["creator_ids"] == "MS4wLjABAAAA_test"


def test_collection_requires_reviewed_public_comment_identity_patch(
    fake_server: FakeMediaCrawlerServer,
) -> None:
    client = httpx.Client(
        base_url="http://127.0.0.1:8080",
        transport=httpx.MockTransport(fake_server),
    )
    adapter = MediaCrawlerAdapter(
        "http://127.0.0.1:8080",
        client=client,
        checkout_verifier=lambda: CheckoutVerification(
            ready=True,
            commit=TESTED_COMMIT,
            message="comment identity patch missing",
            profile_dir="browser_data/cdp_dy_user_data_dir",
            poc_cap_enforced=True,
            public_creator_metrics_supported=True,
            public_comment_identity_supported=False,
        ),
    )

    assert adapter.health().ready is False
    with pytest.raises(MediaCrawlerAdapterError) as error:
        adapter.start(_spec())

    assert error.value.code == "COLLECTOR_VERSION_MISMATCH"
    assert fake_server.start_payload is None


def test_creator_mode_reads_creator_prefix_files_and_caps_works(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    fake_server.data_prefix = "creator"
    fake_server.baseline_has_all_records = True
    fake_server.content_records = [
        {
            "aweme_id": "creator-work-1",
            "aweme_url": "https://www.douyin.com/video/creator-work-1",
            "title": "创作者作品1",
            "creator_hash": "matching-creator",
            "liked_count": "101",
            "comment_count": "20",
            "share_count": "5",
            "collected_count": "9",
        },
        {
            "aweme_id": "creator-work-2",
            "aweme_url": "https://www.douyin.com/video/creator-work-2",
            "title": "创作者作品2",
        },
        {
            "aweme_id": "creator-work-3",
            "aweme_url": "https://www.douyin.com/video/creator-work-3",
            "title": "创作者作品3",
        },
        {
            "aweme_id": "creator-work-4",
            "aweme_url": "https://www.douyin.com/video/creator-work-4",
            "title": "超出上限",
        },
    ]
    fake_server.comment_records = [
        {"comment_id": "c-comment-1", "aweme_id": "creator-work-1", "content": "真实评论"},
    ]
    fake_server.creator_records = [
        {
            "creator_hash": "other-creator",
            "nickname": "其***他",
            "follower_count": 1,
        },
        {
            "creator_hash": "matching-creator",
            "nickname": "木***厂",
            "follower_count": "12000",
            "following_count": "50",
            "total_favorited": "9999",
            "aweme_count": "42",
            "gender": 1,
            "signature": "should never enter the contract",
            "uid": "raw-uid",
            "sec_uid": "raw-sec-uid",
        },
    ]

    run = adapter.start(CollectionSpec(
        keywords=(),
        works_limit=3,
        comments_per_work=20,
        poc=True,
        mode="creator",
        creator_ids=("MS4wLjABAAAA_test",),
    ))
    fake_server.status = "idle"
    records = list(adapter.iter_records(run.id))

    contents = [r for r in records if isinstance(r, RawContentItem)]
    comments = [r for r in records if isinstance(r, RawComment)]
    creators = [r for r in records if isinstance(r, RawCreator)]
    assert len(contents) == 3
    assert [r.platform_item_id for r in contents] == [
        "creator-work-1", "creator-work-2", "creator-work-3",
    ]
    assert len(comments) == 1
    assert comments[0].platform_item_id == "creator-work-1"
    assert len(creators) == 1
    assert creators[0].author_id == "matching-creator"
    assert creators[0].follower_count == 12000
    assert contents[0].source_metadata == {
        "collected_count": "9",
        "comment_count": "20",
        "liked_count": "101",
        "share_count": "5",
    }


def test_creator_mode_filters_mixed_daily_file_by_run_logs(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    fake_server.data_prefix = "creator"
    fake_server.baseline_has_all_records = True
    fake_server.reported_aweme_ids = ["7243451240598736165", "7211513837458148647"]
    fake_server.content_records = [
        {
            "aweme_id": "7428015286776810761",
            "aweme_url": "https://www.douyin.com/video/7428015286776810761",
            "title": "旧账号作品",
        },
        {
            "aweme_id": "7243451240598736165",
            "aweme_url": "https://www.douyin.com/video/7243451240598736165",
            "title": "本次作品1",
            "creator_hash": "matching-creator",
        },
        {
            "aweme_id": "7211513837458148647",
            "aweme_url": "https://www.douyin.com/video/7211513837458148647",
            "title": "本次作品2",
            "creator_hash": "matching-creator",
        },
    ]
    fake_server.comment_records = [
        {"comment_id": "old-comment", "aweme_id": "7428015286776810761", "content": "旧评论"},
        {"comment_id": "new-comment", "aweme_id": "7243451240598736165", "content": "新评论"},
    ]

    run = adapter.start(CollectionSpec(
        keywords=(),
        works_limit=3,
        comments_per_work=20,
        poc=True,
        mode="creator",
        creator_ids=("MS4wLjABAAAA_test",),
    ))
    fake_server.status = "idle"
    records = list(adapter.iter_records(run.id))

    contents = [r for r in records if isinstance(r, RawContentItem)]
    comments = [r for r in records if isinstance(r, RawComment)]
    assert [r.platform_item_id for r in contents] == [
        "7243451240598736165",
        "7211513837458148647",
    ]
    assert [r.platform_comment_id for r in comments] == ["new-comment"]


def test_creator_mode_requires_creator_ids() -> None:
    with pytest.raises(ValueError, match="creator mode requires"):
        CollectionSpec(
            keywords=(),
            works_limit=3,
            comments_per_work=20,
            poc=True,
            mode="creator",
            creator_ids=(),
        )


def test_detail_mode_rejects_successful_run_without_the_requested_video(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    fake_server.data_prefix = "detail"
    fake_server.baseline_has_all_records = True

    run = adapter.start(_detail_spec())
    fake_server.status = "idle"

    with pytest.raises(MediaCrawlerAdapterError) as error:
        list(adapter.iter_records(run.id))

    assert error.value.code == "COLLECTOR_UNAVAILABLE"


def test_stop_is_bound_to_known_active_run(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    run = adapter.start(_spec())

    adapter.stop(run.id)

    assert fake_server.stop_calls == 1
    assert adapter.status(run.id).state == "stopped"
    with pytest.raises(KeyError):
        adapter.stop("missing-run")


def test_unlicensed_adapter_enforces_poc_cap(adapter: MediaCrawlerAdapter) -> None:
    with pytest.raises(MediaCrawlerAdapterError) as non_poc:
        adapter.start(CollectionSpec(keywords=("测试",), works_limit=1, comments_per_work=1, poc=False))
    assert non_poc.value.code == "LICENSE_NOT_AUTHORIZED"

    with pytest.raises(MediaCrawlerAdapterError) as too_large:
        adapter.start(CollectionSpec(keywords=("测试",), works_limit=4, comments_per_work=20, poc=True))
    assert too_large.value.code == "LICENSE_NOT_AUTHORIZED"


def test_unlicensed_adapter_requires_reviewed_poc_cap_patch(fake_server: FakeMediaCrawlerServer) -> None:
    client = httpx.Client(
        base_url="http://127.0.0.1:8080",
        transport=httpx.MockTransport(fake_server),
    )
    adapter = MediaCrawlerAdapter(
        "http://127.0.0.1:8080",
        client=client,
        checkout_verifier=lambda: CheckoutVerification(
            True,
            TESTED_COMMIT,
            "isolated but unpatched",
            "browser_data/cdp_dy_user_data_dir",
        ),
    )

    assert adapter.health().ready is False
    with pytest.raises(MediaCrawlerAdapterError) as error:
        adapter.start(_spec())

    assert error.value.code == "COLLECTOR_VERSION_MISMATCH"
    assert fake_server.start_payload is None


def test_iter_records_hard_caps_oversized_upstream_output(
    adapter: MediaCrawlerAdapter, fake_server: FakeMediaCrawlerServer
) -> None:
    fake_server.content_records = [
        {"aweme_id": "old-work", "aweme_url": "https://www.douyin.com/video/old-work"},
        *[
            {
                "aweme_id": f"work-{work_index}",
                "aweme_url": f"https://www.douyin.com/video/work-{work_index}",
            }
            for work_index in range(1, 5)
        ],
    ]
    fake_server.comment_records = [
        {"comment_id": "old-comment", "aweme_id": "old-work", "content": "old"},
        *[
            {
                "comment_id": f"comment-{work_index}-{comment_index}",
                "aweme_id": f"work-{work_index}",
                "content": f"comment {comment_index}",
            }
            for work_index in range(1, 5)
            for comment_index in range(1, 26)
        ],
    ]

    run = adapter.start(_spec())
    fake_server.status = "idle"
    records = list(adapter.iter_records(run.id))

    contents = [record for record in records if isinstance(record, RawContentItem)]
    comments = [record for record in records if isinstance(record, RawComment)]
    assert [record.platform_item_id for record in contents] == ["work-1", "work-2", "work-3"]
    assert len(comments) == 60
    assert {record.platform_item_id for record in comments} == {"work-1", "work-2", "work-3"}
    assert all(
        sum(record.platform_item_id == work_id for record in comments) == 20
        for work_id in {"work-1", "work-2", "work-3"}
    )


def test_unverified_checkout_blocks_start(fake_server: FakeMediaCrawlerServer) -> None:
    client = httpx.Client(base_url="http://127.0.0.1:8080", transport=httpx.MockTransport(fake_server))
    adapter = MediaCrawlerAdapter(
        "http://127.0.0.1:8080",
        client=client,
        checkout_verifier=lambda: CheckoutVerification(False, None, "not isolated", None),
    )

    with pytest.raises(MediaCrawlerAdapterError) as error:
        adapter.start(_spec())

    assert error.value.code == "COLLECTOR_PROFILE_NOT_ISOLATED"
    assert fake_server.start_payload is None


@pytest.mark.parametrize(
    "failure", ["timeout", "connection_refused", "malformed", "server_error", "redirect"]
)
def test_http_failures_are_stable_and_redacted(failure: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if failure == "timeout":
            raise httpx.ReadTimeout("request timed out with token=super-secret", request=request)
        if failure == "connection_refused":
            raise httpx.ConnectError("connection refused with token=super-secret", request=request)
        if failure == "malformed":
            return httpx.Response(200, text="not-json token=super-secret")
        if failure == "redirect":
            return httpx.Response(302, headers={"location": "http://evil.example/?token=super-secret"})
        return httpx.Response(500, text='{"detail":"Bearer super-secret"}')

    client = httpx.Client(base_url="http://127.0.0.1:8080", transport=httpx.MockTransport(handler))
    adapter = MediaCrawlerAdapter(
        "http://127.0.0.1:8080",
        client=client,
        checkout_verifier=_verified_checkout,
    )

    with pytest.raises(MediaCrawlerAdapterError) as error:
        adapter.health(raise_on_error=True)

    assert error.value.code in {
        "COLLECTOR_TIMEOUT",
        "COLLECTOR_MALFORMED_RESPONSE",
        "COLLECTOR_UNAVAILABLE",
    }
    assert "super-secret" not in str(error.value)
    assert "Bearer" not in str(error.value)


@pytest.mark.parametrize(
    ("message", "sensitive"),
    [
        (
            "Connecting to browser via CDP: ws://localhost:9222/devtools/browser/private-id",
            "ws://localhost:9222/devtools/browser/private-id",
        ),
        (
            "User data directory: /private/tmp/hermes-poc/browser_data/cdp_profile",
            "/private/tmp/hermes-poc/browser_data/cdp_profile",
        ),
        (
            "Chrome --user-data-dir=/private/tmp/hermes-poc/browser_data/cdp_profile",
            "/private/tmp/hermes-poc/browser_data/cdp_profile",
        ),
    ],
)
def test_collector_logs_redact_browser_control_details(message: str, sensitive: str) -> None:
    redacted = MediaCrawlerAdapter._redact_log(message)

    assert sensitive not in redacted
    assert "[REDACTED_" in redacted


def test_unknown_run_is_rejected(adapter: MediaCrawlerAdapter) -> None:
    with pytest.raises(KeyError):
        adapter.status("missing-run")


@pytest.mark.parametrize(
    "url",
    [
        "http://collector.example.com:8080",
        "http://10.0.0.8:8080",
        "ftp://127.0.0.1:8080",
        "https://user:secret@collector.example.com",
        "https://collector.example.com/api?token=secret",
    ],
)
def test_adapter_rejects_origins_outside_the_allow_list(url: str) -> None:
    with pytest.raises(MediaCrawlerAdapterError) as error:
        MediaCrawlerAdapter(url, checkout_verifier=_verified_checkout)

    assert error.value.code == "INVALID_REQUEST"
    assert "secret" not in str(error.value)


def test_checkout_version_mismatch_has_stable_error_code(
    fake_server: FakeMediaCrawlerServer,
) -> None:
    client = httpx.Client(base_url="http://127.0.0.1:8080", transport=httpx.MockTransport(fake_server))
    adapter = MediaCrawlerAdapter(
        "http://127.0.0.1:8080",
        client=client,
        checkout_verifier=lambda: CheckoutVerification(
            False,
            "0" * 40,
            "MediaCrawler checkout does not match the reviewed commit",
            None,
            "COLLECTOR_VERSION_MISMATCH",
        ),
    )

    with pytest.raises(MediaCrawlerAdapterError) as error:
        adapter.start(_spec())

    assert error.value.code == "COLLECTOR_VERSION_MISMATCH"


def test_checkout_inspection_requires_pinned_commit_and_new_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    checkout = tmp_path / "MediaCrawler"
    config_dir = checkout / "config"
    config_dir.mkdir(parents=True)
    (config_dir / "base_config.py").write_text(
        'CDP_CONNECT_EXISTING = False\nUSER_DATA_DIR = "%s_user_data_dir"\n',
        encoding="utf-8",
    )
    core_path = checkout / "media_platform" / "douyin" / "core.py"
    core_path.parent.mkdir(parents=True)
    core_path.write_text(
        "# HERMES_POC_CAP_PATCH_V1\n"
        "# HERMES_DOUYIN_NAVIGATION_PATCH_V1\n"
        "# HERMES_PERSISTENT_PROFILE_PATCH_V1\n"
        'await page.goto(self.index_url, wait_until="commit")\n'
        'user_data_dir = os.environ.get("HERMES_DOUYIN_PROFILE_DIR")\n'
        "remaining_notes = config.CRAWLER_MAX_NOTES_COUNT\n"
        "while remaining_notes > 0:\n"
        '    for post_item in posts_res.get("data")[:remaining_notes]:\n'
        "        callback=self.fetch_creator_video_detail\n"
        "        limit=config.CRAWLER_MAX_NOTES_COUNT\n"
        "        pass\n",
        encoding="utf-8",
    )
    client_path = checkout / "media_platform" / "douyin" / "client.py"
    client_path.write_text(
        "# HERMES_DOUYIN_SEARCH_STREAM_PATCH_V1\n"
        "# HERMES_DOUYIN_CREATOR_CAP_PATCH_V1\n"
        'SEARCH_STREAM = "/aweme/v1/web/general/search/stream/"\n'
        "expect_response(lambda response: True)\n"
        "def _decode_search_stream(payload):\n"
        "    return payload\n"
        "async def get_all_user_aweme_posts(limit: Optional[int] = None):\n"
        "    aweme_list = aweme_list[:remaining]\n"
        "    if limit is not None and len(result) >= limit:\n"
        "        break\n",
        encoding="utf-8",
    )
    cdp_path = checkout / "tools" / "cdp_browser.py"
    cdp_path.parent.mkdir(parents=True)
    cdp_path.write_text(
        "# HERMES_PERSISTENT_PROFILE_PATCH_V1\n"
        'user_data_dir = os.environ.get("HERMES_DOUYIN_PROFILE_DIR")\n',
        encoding="utf-8",
    )
    store_path = checkout / "store" / "douyin" / "__init__.py"
    store_path.parent.mkdir(parents=True)
    store_path.write_text(
        "# HERMES_PUBLIC_CREATOR_METRICS_PATCH_V1\n"
        "# HERMES_PUBLIC_COMMENT_IDENTITY_PATCH_V1\n"
        'public_creator = {"creator_hash": creator_hash, "follower_count": 1, '
        '"following_count": 2, "total_favorited": 3, "aweme_count": 4}\n'
        'public_identity = {"visible_douyin_id": user_info.get("unique_id") '
        'or user_info.get("short_id"), "profile_url": user_info.get("sec_uid")}\n'
        "await DouyinStoreFactory.create_store().store_creator(creator=public_creator)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "plugins.douyin_lead.adapters.mediacrawler._git_head",
        lambda _checkout: TESTED_COMMIT,
    )

    verified = inspect_mediacrawler_checkout(checkout)
    assert verified.ready is True
    assert verified.profile_dir == "browser_data/cdp_dy_user_data_dir"
    assert verified.poc_cap_enforced is True
    assert verified.persistent_profile_supported is True
    assert verified.public_creator_metrics_supported is True
    assert verified.public_comment_identity_supported is True

    store_path.write_text("# unpatched store\n", encoding="utf-8")
    missing_creator_metrics = inspect_mediacrawler_checkout(checkout)
    assert missing_creator_metrics.ready is True
    assert missing_creator_metrics.public_creator_metrics_supported is False
    store_path.write_text(
        "# HERMES_PUBLIC_CREATOR_METRICS_PATCH_V1\n"
        "# HERMES_PUBLIC_COMMENT_IDENTITY_PATCH_V1\n"
        'public_creator = {"creator_hash": creator_hash, "follower_count": 1, '
        '"following_count": 2, "total_favorited": 3, "aweme_count": 4}\n'
        'public_identity = {"visible_douyin_id": user_info.get("unique_id") '
        'or user_info.get("short_id"), "profile_url": user_info.get("sec_uid")}\n'
        "await DouyinStoreFactory.create_store().store_creator(creator=public_creator)\n",
        encoding="utf-8",
    )

    client_path.write_text("# unpatched client\n", encoding="utf-8")
    missing_search_patch = inspect_mediacrawler_checkout(checkout)
    assert missing_search_patch.ready is True
    assert missing_search_patch.poc_cap_enforced is False

    client_path.write_text(
        "# HERMES_DOUYIN_SEARCH_STREAM_PATCH_V1\n"
        "# HERMES_DOUYIN_CREATOR_CAP_PATCH_V1\n"
        'SEARCH_STREAM = "/aweme/v1/web/general/search/stream/"\n'
        "expect_response(lambda response: True)\n"
        "def _decode_search_stream(payload):\n"
        "    return payload\n"
        "async def get_all_user_aweme_posts(limit: Optional[int] = None):\n"
        "    aweme_list = aweme_list[:remaining]\n"
        "    if limit is not None and len(result) >= limit:\n"
        "        break\n",
        encoding="utf-8",
    )

    (config_dir / "base_config.py").write_text(
        'CDP_CONNECT_EXISTING = True\nUSER_DATA_DIR = "%s_user_data_dir"\n',
        encoding="utf-8",
    )
    unsafe = inspect_mediacrawler_checkout(checkout)
    assert unsafe.ready is False
    assert "existing Chrome" in unsafe.message
