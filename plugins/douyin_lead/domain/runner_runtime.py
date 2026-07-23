"""Single-worker background coordinator for the local Desktop process."""

from __future__ import annotations

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from plugins.douyin_lead.adapters.mediacrawler import MediaCrawlerAdapter
from plugins.douyin_lead.config import load_douyin_lead_config, resolve_douyin_lead_paths
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.raw_evidence import RawEvidenceStore

from .collection_runner import CollectionRunner
from .service import DouyinLeadService
from .sidecar_runtime import get_sidecar_runtime


class CollectionRunnerCoordinator:
    def __init__(self, runner: CollectionRunner, *, poll_interval_seconds: float = 2.0) -> None:
        self.runner = runner
        self.poll_interval_seconds = poll_interval_seconds
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="douyin-lead-runner")
        self._lock = threading.Lock()
        self._scheduled: set[tuple[str, str]] = set()
        self._closed = False

    def enqueue(self, *, job_id: str, workspace_id: str) -> None:
        key = (workspace_id, job_id)
        with self._lock:
            if self._closed or key in self._scheduled:
                return
            self._scheduled.add(key)
        self._executor.submit(self._tick, key)

    def request_stop(self, *, job_id: str, workspace_id: str) -> None:
        with self._lock:
            if self._closed:
                return
        self._executor.submit(
            self.runner.stop_external,
            job_id=job_id,
            workspace_id=workspace_id,
        )

    def enqueue_analysis(self, *, job_id: str, workspace_id: str) -> None:
        key = (workspace_id, f"analysis:{job_id}")
        with self._lock:
            if self._closed or key in self._scheduled:
                return
            self._scheduled.add(key)
        self._executor.submit(self._analyze, key, job_id)

    def recover(self) -> None:
        for job in self.runner.jobs.list_by_status("running", limit=100):
            self.enqueue(job_id=job.id, workspace_id=job.workspace_id)

    def shutdown(self, *, wait: bool = True) -> None:
        with self._lock:
            self._closed = True
        self._executor.shutdown(wait=wait, cancel_futures=True)

    def _tick(self, key: tuple[str, str]) -> None:
        workspace_id, job_id = key
        should_poll = False
        try:
            job = self.runner.run_once(job_id=job_id, workspace_id=workspace_id)
            should_poll = job.status == "running"
        finally:
            with self._lock:
                self._scheduled.discard(key)
        if should_poll:
            timer = threading.Timer(
                self.poll_interval_seconds,
                self.enqueue,
                kwargs={"job_id": job_id, "workspace_id": workspace_id},
            )
            timer.daemon = True
            timer.start()

    def _analyze(self, key: tuple[str, str], job_id: str) -> None:
        workspace_id, _analysis_key = key
        try:
            job = self.runner.jobs.get(job_id)
            if job.workspace_id != workspace_id or job.status != "completed":
                return
            _processed = (
                self.runner.analyze_completed_job(job, refresh_candidates=True)
                if self.runner.analyze_completed_job
                else 0
            )
            refreshed = self.runner.jobs.get(job.id)
            counts = dict(refreshed.counts)
            counts["leads_created"] = self.runner.evidence_repository.count_job_leads(
                workspace_id, job.id
            )
            refreshed = self.runner.jobs.update_counts(refreshed.id, counts=counts)
            self.runner._event(
                refreshed,
                "analysis.completed",
                f"analysis-manual-completed:{refreshed.updated_at}",
                {"leadsCreated": counts["leads_created"]},
            )
        except Exception:
            try:
                job = self.runner.jobs.get(job_id)
                self.runner._event(
                    job,
                    "analysis.failed",
                    f"analysis-manual-failed:{job.updated_at}",
                    {"message": "线索分析未完成，请稍后重试。"},
                )
            except Exception:
                pass
        finally:
            with self._lock:
                self._scheduled.discard(key)


_COORDINATORS: dict[tuple[str, str, str, bool], CollectionRunnerCoordinator] = {}
_COORDINATORS_LOCK = threading.Lock()


def get_collection_runner_coordinator() -> CollectionRunnerCoordinator | None:
    config = load_douyin_lead_config()
    if not config.collector_base_url:
        return None
    paths = resolve_douyin_lead_paths()
    key = (
        str(paths.root),
        config.collector_base_url,
        str(config.collector_checkout or ""),
        config.commercial_use_authorized,
    )
    with _COORDINATORS_LOCK:
        existing = _COORDINATORS.get(key)
        if existing is not None:
            return existing
        database = DouyinLeadDatabase(paths.database)
        database.initialize()
        sidecar = get_sidecar_runtime()
        adapter = MediaCrawlerAdapter(
            config.collector_base_url,
            checkout=config.collector_checkout,
            commercial_use_authorized=config.commercial_use_authorized,
        )
        runner = CollectionRunner(
            database=database,
            collector=adapter,
            evidence=RawEvidenceStore(paths.raw_root),
            owner_id=f"desktop-{os.getpid()}-{uuid.uuid4().hex}",
            on_collection_completed=sidecar.mark_login_verified,
            ensure_collector_ready=sidecar.ensure_collection_ready,
            analyze_completed_job=DouyinLeadService(
                database=database,
            ).analyze_collection_job,
        )
        coordinator = CollectionRunnerCoordinator(runner)
        _COORDINATORS[key] = coordinator
        coordinator.recover()
        return coordinator
