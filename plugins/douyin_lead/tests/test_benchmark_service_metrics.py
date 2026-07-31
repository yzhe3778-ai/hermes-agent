from pathlib import Path
from types import SimpleNamespace

import pytest

from plugins.douyin_lead.adapters.collector import (
    ExternalRun,
    ExternalRunStatus,
    RawComment,
    RawContentItem,
    RawCreator,
)
from plugins.douyin_lead.adapters.tikhub import TikHubBenchmarkData
from plugins.douyin_lead.domain.service import DouyinLeadService
from plugins.douyin_lead.storage.database import DouyinLeadDatabase


class _CompletedCreatorCollector:
    def __init__(self, *, include_creator: bool = True) -> None:
        self.records = [
            RawContentItem(
                platform_item_id="work-1",
                url="https://www.douyin.com/video/work-1",
                author_id="creator-hash",
                author_label="木***厂",
                title="木门怎么选",
                published_at=1752796800,
                source_keyword=None,
                source_metadata={
                    "liked_count": "101",
                    "comment_count": "20",
                    "share_count": "5",
                    "collected_count": "9",
                },
            ),
            RawComment(
                platform_comment_id="comment-1",
                platform_item_id="work-1",
                author_id="viewer-hash",
                author_label="用***户",
                text="想了解环保等级",
                published_at=1752796810,
                parent_comment_id="0",
            ),
        ]
        if include_creator:
            self.records.append(
                RawCreator(
                    author_id="creator-hash",
                    display_name="木***厂",
                    follower_count=12000,
                    following_count=50,
                    total_favorited=9999,
                    aweme_count=42,
                )
            )

    def start(self, _spec) -> ExternalRun:
        return ExternalRun(
            id="creator-run",
            state="running",
            started_at="2026-07-26T00:00:00+00:00",
        )

    def status(self, _run_id) -> ExternalRunStatus:
        return ExternalRunStatus(
            id="creator-run",
            state="completed",
            started_at="2026-07-26T00:00:00+00:00",
            ended_at="2026-07-26T00:00:01+00:00",
        )

    def iter_records(self, _run_id):
        return iter(self.records)


@pytest.mark.parametrize(
    ("include_creator", "expected_status"),
    [(True, "completed"), (False, "partial")],
)
def test_creator_records_flow_through_service_snapshot_with_honest_completeness(
    include_creator: bool,
    expected_status: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    collector = _CompletedCreatorCollector(include_creator=include_creator)
    runner = SimpleNamespace(collector=collector, ensure_collector_ready=None)
    monkeypatch.setattr(
        "plugins.douyin_lead.domain.runner_runtime.get_collection_runner_coordinator",
        lambda: SimpleNamespace(runner=runner),
    )
    service = DouyinLeadService(
        database=DouyinLeadDatabase(tmp_path / "benchmark.db")
    )
    account = service.create_benchmark_account(
        "local-default",
        profile_url="https://www.douyin.com/user/MS4wLjABAAAA_metrics",
    )

    detail = service.start_benchmark_research("local-default", account["id"])

    assert detail["account"]["researchStatus"] == expected_status
    snapshot = detail["latestSnapshot"]
    assert snapshot["status"] == expected_status
    assert snapshot["worksCollected"] == 1
    assert snapshot["commentsCollected"] == 1
    assert snapshot["coverage"]["worksLimit"] == 3
    assert snapshot["coverage"]["commentCapacity"] == 20
    assert snapshot["coverage"]["dataComplete"] is include_creator
    item = detail["items"][0]
    assert item["diggCount"] == 101
    assert item["commentCount"] == 20
    assert item["shareCount"] == 5
    assert item["collectCount"] == 9
    if include_creator:
        assert snapshot["followerCount"] == 12000
        assert snapshot["followingCount"] == 50
        assert snapshot["totalFavorited"] == 9999
        assert snapshot["awemeCount"] == 42
        assert snapshot["coverage"]["missingFieldCount"] == 0
    else:
        assert snapshot["followerCount"] is None
        assert snapshot["coverage"]["missingFieldCount"] == 4


def test_tikhub_benchmark_persists_play_count_download_and_strategy_evidence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    class _TikHub:
        configured = True

        def collect(self, creator_id: str) -> TikHubBenchmarkData:
            assert creator_id == "MS4wLjABAAAA_tikhub"
            return TikHubBenchmarkData(
                account={
                    "displayName": "公开账号",
                    "followerCount": 120,
                    "followingCount": 10,
                    "totalFavorited": 300,
                    "awemeCount": 2,
                },
                works=[
                    {
                        "platformItemId": "work-1", "title": "普通选题", "url": "https://www.douyin.com/video/work-1",
                        "publishedAt": "2026-07-30T00:00:00+00:00", "diggCount": 10, "commentCount": 2,
                        "shareCount": 1, "collectCount": 1, "playCount": 100, "downloadUrl": None,
                    },
                    {
                        "platformItemId": "work-2", "title": "爆款选题", "url": "https://www.douyin.com/video/work-2",
                        "publishedAt": "2026-07-31T00:00:00+00:00", "diggCount": 100, "commentCount": 20,
                        "shareCount": 10, "collectCount": 9, "playCount": 1000, "downloadUrl": "https://download.example/work-2",
                    },
                ],
                comments=[{"platformItemId": "work-2", "text": "想看更多", "authorLabel": "用户", "publishedAt": "2026-07-31T00:00:00+00:00"}],
                viral_work_ids=frozenset({"work-2"}),
            )

    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    monkeypatch.setattr("plugins.douyin_lead.domain.service.TikHubDouyinClient", _TikHub)
    service = DouyinLeadService(database=DouyinLeadDatabase(tmp_path / "benchmark.db"))
    account = service.create_benchmark_account(
        "local-default", profile_url="https://www.douyin.com/user/MS4wLjABAAAA_tikhub"
    )

    detail = service.start_benchmark_research("local-default", account["id"])

    assert detail["latestSnapshot"]["source"] == "tikhub"
    assert detail["latestSnapshot"]["coverage"]["provider"] == "tikhub"
    assert detail["latestSnapshot"]["coverage"]["viralWorksCollected"] == 1
    viral = next(item for item in detail["items"] if item["platformItemId"] == "work-2")
    assert viral["playCount"] == 1000
    assert viral["isViral"] is True
    assert viral["downloadUrl"] == "https://download.example/work-2"
    assert detail["summaryDraft"]["kind"] == "benchmark_strategy_analysis"
    assert detail["comments"] == [
        {
            "platformItemId": "work-2",
            "text": "想看更多",
            "authorLabel": "用户",
            "publishedAt": "2026-07-31T00:00:00+00:00",
        }
    ]
