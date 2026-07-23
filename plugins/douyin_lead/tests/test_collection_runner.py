from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

import pytest

from plugins.douyin_lead.adapters.collector import (
    CollectionSpec,
    ExternalRun,
    ExternalRunStatus,
    RawRecord,
)
from plugins.douyin_lead.adapters.fake_collector import FakeCollectorAdapter
from plugins.douyin_lead.domain.collection_runner import CollectionRunner
from plugins.douyin_lead.domain.runner_runtime import CollectionRunnerCoordinator
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.raw_evidence import RawEvidenceStore
from plugins.douyin_lead.storage.repositories import (
    CollectionEventRepository,
    CollectionJobRepository,
)


FIXTURE = Path(__file__).parent / "fixtures" / "mediacrawler" / "douyin-search.jsonl"
WORKSPACE_ID = "local-default"


class CountingCollector(FakeCollectorAdapter):
    def __init__(self, *, complete_immediately: bool) -> None:
        super().__init__(FIXTURE, complete_immediately=complete_immediately)
        self.start_calls = 0
        self.stop_calls = 0

    def start(self, spec: CollectionSpec) -> ExternalRun:
        self.start_calls += 1
        return super().start(spec)

    def stop(self, external_run_id: str) -> None:
        self.stop_calls += 1
        super().stop(external_run_id)


class ExplodingCollector(CountingCollector):
    def __init__(self) -> None:
        super().__init__(complete_immediately=True)

    def iter_records(self, external_run_id: str) -> Iterable[RawRecord]:
        records = super().iter_records(external_run_id)
        yield next(iter(records))
        raise RuntimeError("Bearer should-never-escape")


class FailedCollector(CountingCollector):
    def __init__(self) -> None:
        super().__init__(complete_immediately=False)

    def status(self, external_run_id: str) -> ExternalRunStatus:
        run = self._runs[external_run_id]
        return ExternalRunStatus(
            id=run.id,
            state="failed",
            started_at=run.started_at,
            ended_at=run.ended_at,
            error_message="MediaCrawler 采集进程异常退出（代码 1）。",
        )


class EmptyCollector(CountingCollector):
    def __init__(self) -> None:
        super().__init__(complete_immediately=True)

    def iter_records(self, external_run_id: str) -> Iterable[RawRecord]:
        del external_run_id
        return ()


@pytest.fixture
def database(tmp_path: Path) -> DouyinLeadDatabase:
    database = DouyinLeadDatabase(tmp_path / "douyin_lead.db")
    database.initialize()
    return database


def _queued_job(database: DouyinLeadDatabase) -> str:
    jobs = CollectionJobRepository(database)
    job = jobs.create(
        workspace_id=WORKSPACE_ID,
        kind="keyword_search",
        query={
            "comments_per_work": 20,
            "keywords": ["木门 装修"],
            "poc": True,
            "works_limit": 3,
        },
    )
    return jobs.transition(job.id, expected="draft", target="queued").id


def test_video_comment_job_builds_a_detail_collection_spec(
    database: DouyinLeadDatabase,
) -> None:
    job = CollectionJobRepository(database).create(
        workspace_id=WORKSPACE_ID,
        kind="video_comments",
        query={
            "comments_per_work": 20,
            "poc": True,
            "video_url": "https://www.douyin.com/video/7646665973897973043",
            "works_limit": 1,
        },
    )

    spec = CollectionRunner._spec(job)

    assert spec.mode == "detail"
    assert spec.keywords == ()
    assert spec.specified_ids == (
        "https://www.douyin.com/video/7646665973897973043",
    )
    assert spec.works_limit == 1


def _runner(
    database: DouyinLeadDatabase,
    collector: FakeCollectorAdapter,
    tmp_path: Path,
    *,
    owner: str,
) -> CollectionRunner:
    return CollectionRunner(
        database=database,
        collector=collector,
        evidence=RawEvidenceStore(tmp_path / "raw"),
        owner_id=owner,
        lease_seconds=60,
    )


def test_runner_completes_fixture_and_advances_event_cursor(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)
    collector = CountingCollector(complete_immediately=True)
    runner = _runner(database, collector, tmp_path, owner="runner-a")

    completed = runner.run_once(job_id=job_id, workspace_id=WORKSPACE_ID)

    assert completed.status == "completed"
    assert completed.external_run_id
    assert completed.counts["works_accepted"] == 1
    assert completed.counts["comments_accepted"] == 2
    assert completed.cursor == "2"
    assert collector.start_calls == 1

    events = CollectionEventRepository(database)
    first_page = events.list_after(WORKSPACE_ID, job_id, cursor=None, limit=100)
    second_page = events.list_after(
        WORKSPACE_ID,
        job_id,
        cursor=first_page[-1].sequence if first_page else None,
        limit=100,
    )
    assert [event.event_type for event in first_page] == [
        "runner.claimed",
        "collector.started",
        "collector.log",
        "collector.log",
        "collection.completed",
    ]
    assert second_page == []


def test_completed_collection_automatically_analyzes_comments_and_updates_counts(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)
    collector = CountingCollector(complete_immediately=True)
    analyzed: list[str] = []

    def analyze(job) -> int:
        analyzed.append(job.id)
        return 2

    runner = CollectionRunner(
        database=database,
        collector=collector,
        evidence=RawEvidenceStore(tmp_path / "raw"),
        owner_id="runner-analysis",
        lease_seconds=60,
        analyze_completed_job=analyze,
    )

    completed = runner.run_once(job_id=job_id, workspace_id=WORKSPACE_ID)

    assert completed.status == "completed"
    assert completed.counts["leads_created"] == 2
    assert analyzed == [job_id]
    event_types = [
        event.event_type
        for event in CollectionEventRepository(database).list_after(
            WORKSPACE_ID, job_id, cursor=None, limit=100
        )
    ]
    assert event_types[-1] == "analysis.completed"


def test_analysis_failure_does_not_turn_successful_collection_into_failure(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)

    def fail_analysis(_job) -> int:
        raise RuntimeError("model credential should not escape")

    runner = CollectionRunner(
        database=database,
        collector=CountingCollector(complete_immediately=True),
        evidence=RawEvidenceStore(tmp_path / "raw"),
        owner_id="runner-analysis-failure",
        lease_seconds=60,
        analyze_completed_job=fail_analysis,
    )

    completed = runner.run_once(job_id=job_id, workspace_id=WORKSPACE_ID)

    assert completed.status == "completed"
    assert completed.counts["leads_created"] == 0
    events = CollectionEventRepository(database).list_after(
        WORKSPACE_ID, job_id, cursor=None, limit=100
    )
    assert events[-1].event_type == "analysis.failed"
    assert "credential" not in str(events[-1].payload).lower()


def test_queued_job_ensures_the_managed_sidecar_before_health_check(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)
    collector = CountingCollector(complete_immediately=True)
    calls: list[str] = []
    runner = CollectionRunner(
        database=database,
        collector=collector,
        evidence=RawEvidenceStore(tmp_path / "raw"),
        owner_id="runner-sidecar",
        lease_seconds=60,
        ensure_collector_ready=lambda: calls.append("sidecar-ready"),
    )

    completed = runner.run_once(job_id=job_id, workspace_id=WORKSPACE_ID)

    assert completed.status == "completed"
    assert calls == ["sidecar-ready"]


def test_completed_collector_with_no_records_is_reported_as_empty_not_completed(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)
    runner = _runner(database, EmptyCollector(), tmp_path, owner="runner-empty")

    failed = runner.run_once(job_id=job_id, workspace_id=WORKSPACE_ID)

    assert failed.status == "failed"
    assert failed.error_code == "COLLECTOR_EMPTY_RESULT"
    assert failed.error_message == "未采集到公开内容，请检查关键词或采集账号状态后重试。"
    event_types = [
        event.event_type
        for event in CollectionEventRepository(database).list_after(
            WORKSPACE_ID, job_id, cursor=None, limit=100
        )
    ]
    assert "collection.failed" in event_types
    assert "collection.completed" not in event_types


def test_running_job_starts_only_once_and_pause_stops_external_run(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)
    collector = CountingCollector(complete_immediately=False)
    runner = _runner(database, collector, tmp_path, owner="runner-a")

    first = runner.run_once(job_id=job_id, workspace_id=WORKSPACE_ID)
    second = runner.run_once(job_id=job_id, workspace_id=WORKSPACE_ID)
    paused = runner.stop(job_id=job_id, workspace_id=WORKSPACE_ID, target="paused")

    assert first.status == "running"
    assert second.status == "running"
    assert first.external_run_id == second.external_run_id
    assert second.cursor == "2"
    assert collector.start_calls == 1
    assert collector.stop_calls == 1
    assert paused.status == "paused"


def test_failure_keeps_raw_evidence_and_redacts_internal_exception(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)
    runner = _runner(database, ExplodingCollector(), tmp_path, owner="runner-a")

    failed = runner.run_once(job_id=job_id, workspace_id=WORKSPACE_ID)

    assert failed.status == "failed"
    assert failed.error_code == "COLLECTOR_UNAVAILABLE"
    assert "Bearer" not in (failed.error_message or "")
    raw_file = tmp_path / "raw" / job_id / "records.jsonl"
    assert len(raw_file.read_text(encoding="utf-8").splitlines()) == 1
    serialized_events = json.dumps(
        [event.payload for event in CollectionEventRepository(database).list_after(
            WORKSPACE_ID, job_id, cursor=None, limit=100
        )]
    )
    assert "should-never-escape" not in serialized_events


def test_failed_collector_status_preserves_safe_reason_and_never_completes_job(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)
    runner = _runner(database, FailedCollector(), tmp_path, owner="runner-a")

    failed = runner.run_once(job_id=job_id, workspace_id=WORKSPACE_ID)

    assert failed.status == "failed"
    assert failed.error_code == "COLLECTOR_UNAVAILABLE"
    assert failed.error_message == "MediaCrawler 采集进程异常退出（代码 1）。"
    event_types = [
        event.event_type
        for event in CollectionEventRepository(database).list_after(
            WORKSPACE_ID, job_id, cursor=None, limit=100
        )
    ]
    assert "collection.failed" in event_types
    assert "collection.completed" not in event_types


def test_expired_lease_reconciles_existing_run_without_starting_again(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)
    collector = CountingCollector(complete_immediately=False)
    first_runner = _runner(database, collector, tmp_path, owner="runner-a")
    running = first_runner.run_once(job_id=job_id, workspace_id=WORKSPACE_ID)
    assert running.external_run_id

    expired = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    with database.transaction() as conn:
        conn.execute(
            "UPDATE collection_jobs SET lease_expires_at = ? WHERE id = ?",
            (expired, job_id),
        )

    recovered = _runner(database, collector, tmp_path, owner="runner-b").run_once(
        job_id=job_id,
        workspace_id=WORKSPACE_ID,
    )

    assert recovered.status == "running"
    assert recovered.external_run_id == running.external_run_id
    assert recovered.lease_owner == "runner-b"
    assert collector.start_calls == 1


def test_unknown_external_run_fails_closed_instead_of_starting_second_run(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)
    first_collector = CountingCollector(complete_immediately=False)
    first = _runner(database, first_collector, tmp_path, owner="runner-a").run_once(
        job_id=job_id,
        workspace_id=WORKSPACE_ID,
    )
    assert first.external_run_id

    expired = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    with database.transaction() as conn:
        conn.execute(
            "UPDATE collection_jobs SET lease_expires_at = ? WHERE id = ?",
            (expired, job_id),
        )

    fresh_collector = CountingCollector(complete_immediately=False)
    failed = _runner(database, fresh_collector, tmp_path, owner="runner-after-restart").run_once(
        job_id=job_id,
        workspace_id=WORKSPACE_ID,
    )

    assert failed.status == "failed"
    assert failed.error_code == "COLLECTOR_RECOVERY_REQUIRED"
    assert fresh_collector.start_calls == 0


def test_coordinator_runs_queued_job_off_the_calling_thread(
    database: DouyinLeadDatabase, tmp_path: Path
) -> None:
    job_id = _queued_job(database)
    collector = CountingCollector(complete_immediately=True)
    runner = _runner(database, collector, tmp_path, owner="runner-background")
    coordinator = CollectionRunnerCoordinator(runner, poll_interval_seconds=0.01)

    started = time.monotonic()
    coordinator.enqueue(job_id=job_id, workspace_id=WORKSPACE_ID)
    enqueue_elapsed = time.monotonic() - started
    deadline = time.monotonic() + 2
    while CollectionJobRepository(database).get(job_id).status != "completed":
        if time.monotonic() >= deadline:
            pytest.fail("background collection did not complete")
        time.sleep(0.01)
    coordinator.shutdown()

    assert enqueue_elapsed < 0.1
    assert collector.start_calls == 1
