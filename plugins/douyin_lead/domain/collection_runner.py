"""Lease-based local runner for bounded MediaCrawler collection jobs."""

from __future__ import annotations

import re
from typing import Callable, Literal

from plugins.douyin_lead.adapters.collector import CollectionSpec, CollectorAdapter
from plugins.douyin_lead.domain.ingestion import IngestionService
from plugins.douyin_lead.domain.models import CollectionJobRecord
from plugins.douyin_lead.domain.state_machine import InvalidStateTransition
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.raw_evidence import RawEvidenceStore
from plugins.douyin_lead.storage.repositories import (
    CollectionEventRepository,
    CollectionJobRepository,
    EvidenceRepository,
)


class CollectionRunner:
    def __init__(
        self,
        *,
        database: DouyinLeadDatabase,
        collector: CollectorAdapter,
        evidence: RawEvidenceStore,
        owner_id: str,
        lease_seconds: int = 60,
        on_collection_completed: Callable[[], None] | None = None,
        ensure_collector_ready: Callable[[], object] | None = None,
        analyze_completed_job: Callable[..., int] | None = None,
    ) -> None:
        if not owner_id.strip():
            raise ValueError("runner owner_id must not be empty")
        if lease_seconds < 10:
            raise ValueError("runner lease must be at least 10 seconds")
        self.database = database
        self.collector = collector
        self.owner_id = owner_id
        self.lease_seconds = lease_seconds
        self.on_collection_completed = on_collection_completed
        self.ensure_collector_ready = ensure_collector_ready
        self.analyze_completed_job = analyze_completed_job
        self.jobs = CollectionJobRepository(database)
        self.events = CollectionEventRepository(database)
        self.evidence_repository = EvidenceRepository(database)
        self.ingestion = IngestionService(database, evidence)

    def run_once(self, *, job_id: str, workspace_id: str) -> CollectionJobRecord:
        current = self.jobs.get(job_id)
        if current.workspace_id != workspace_id:
            raise KeyError(job_id)
        started_from_queue = current.status == "queued"
        if started_from_queue:
            current = self.jobs.claim_queued(
                job_id,
                workspace_id=workspace_id,
                lease_owner=self.owner_id,
                lease_seconds=self.lease_seconds,
            )
            self._event(
                current,
                "runner.claimed",
                f"runner-claimed:{self.owner_id}:{current.heartbeat_at}",
                {"recovered": False},
            )
        elif current.status == "running":
            leased = self.jobs.acquire_expired_lease(
                job_id,
                workspace_id=workspace_id,
                lease_owner=self.owner_id,
                lease_seconds=self.lease_seconds,
            )
            if leased is None:
                return current
            current = leased
            if current.lease_owner == self.owner_id and current.external_run_id:
                self._event(
                    current,
                    "runner.recovered",
                    f"runner-recovered:{self.owner_id}:{current.heartbeat_at}",
                    {"externalRunAttached": True},
                )
        else:
            return current

        try:
            if current.external_run_id is None:
                if not started_from_queue:
                    return self._fail(
                        current,
                        "COLLECTOR_RECOVERY_REQUIRED",
                        "采集进程状态不完整，已停止恢复以避免重复启动。",
                    )
                if self.ensure_collector_ready is not None:
                    self.ensure_collector_ready()
                health = self.collector.health()
                if not health.ready:
                    return self._fail(
                        current,
                        "COLLECTOR_UNAVAILABLE",
                        "MediaCrawler 当前不可用。",
                    )
                external = self.collector.start(self._spec(current))
                current = self.jobs.attach_external_run(
                    current.id,
                    lease_owner=self.owner_id,
                    external_run_id=external.id,
                )
                self._event(
                    current,
                    "collector.started",
                    f"collector-started:{external.id}",
                    {"externalRunId": external.id, "state": external.state},
                )

            external_run_id = current.external_run_id
            assert external_run_id is not None
            try:
                page = self.collector.logs(external_run_id, current.cursor)
                for entry in page.entries:
                    self._event(
                        current,
                        "collector.log",
                        f"collector-log:{external_run_id}:{entry.id}",
                        {
                            "level": entry.level,
                            "message": entry.message,
                            "timestamp": entry.timestamp,
                        },
                    )
                current = self.jobs.heartbeat(
                    current.id,
                    lease_owner=self.owner_id,
                    lease_seconds=self.lease_seconds,
                    cursor=page.next_cursor,
                )
                external_status = self.collector.status(external_run_id)
            except KeyError:
                return self._fail(
                    current,
                    "COLLECTOR_RECOVERY_REQUIRED",
                    "无法确认原采集进程，已禁止自动重启以避免重复采集。",
                )

            if external_status.state == "completed":
                ingestion = self.ingestion.ingest(
                    job_id=current.id,
                    workspace_id=workspace_id,
                    records=self.collector.iter_records(external_run_id),
                    cursor=page.next_cursor,
                )
                if ingestion.records_seen == 0:
                    return self._fail(
                        current,
                        "COLLECTOR_EMPTY_RESULT",
                        "未采集到公开内容，请检查关键词或采集账号状态后重试。",
                    )
                completed = self.jobs.finish(
                    current.id,
                    lease_owner=self.owner_id,
                    status="completed",
                )
                self._event(
                    completed,
                    "collection.completed",
                    f"collection-completed:{external_run_id}",
                    {"counts": completed.counts},
                )
                if self.analyze_completed_job is not None:
                    try:
                        leads_created = self.analyze_completed_job(completed)
                        counts = dict(completed.counts)
                        counts["leads_created"] = leads_created
                        completed = self.jobs.update_counts(completed.id, counts=counts)
                        self._event(
                            completed,
                            "analysis.completed",
                            f"analysis-completed:{completed.updated_at}",
                            {"leadsCreated": leads_created},
                        )
                    except Exception:
                        self._event(
                            completed,
                            "analysis.failed",
                            f"analysis-failed:{completed.updated_at}",
                            {"message": "线索分析未完成，请稍后重试。"},
                        )
                if self.on_collection_completed is not None:
                    try:
                        self.on_collection_completed()
                    except Exception:
                        pass
                return completed
            if external_status.state == "failed":
                return self._fail(
                    current,
                    "COLLECTOR_UNAVAILABLE",
                    self._safe_collector_failure_message(external_status.error_message),
                )
            if external_status.state == "stopped":
                return self._fail(
                    current,
                    "COLLECTOR_UNAVAILABLE",
                    "MediaCrawler 已停止，但本地任务未收到暂停或取消请求。",
                )
            return self.jobs.heartbeat(
                current.id,
                lease_owner=self.owner_id,
                lease_seconds=self.lease_seconds,
                cursor=page.next_cursor,
            )
        except InvalidStateTransition:
            return self.jobs.get(job_id)
        except Exception as exc:
            code = getattr(exc, "code", "COLLECTOR_UNAVAILABLE")
            allowed = {
                "COLLECTOR_EMPTY_RESULT",
                "COLLECTOR_BROWSER_BUSY",
                "COLLECTOR_BROWSER_UNAVAILABLE",
                "COLLECTOR_MALFORMED_RESPONSE",
                "COLLECTOR_PROFILE_NOT_ISOLATED",
                "COLLECTOR_RECOVERY_REQUIRED",
                "COLLECTOR_TIMEOUT",
                "COLLECTOR_UNAVAILABLE",
                "COLLECTOR_VERSION_MISMATCH",
                "LICENSE_NOT_AUTHORIZED",
            }
            stable_code = code if isinstance(code, str) and code in allowed else "COLLECTOR_UNAVAILABLE"
            return self._fail(current, stable_code, "采集任务失败，原始错误已隐藏。")

    def stop(
        self,
        *,
        job_id: str,
        workspace_id: str,
        target: Literal["paused", "cancelled"],
    ) -> CollectionJobRecord:
        current = self.jobs.get(job_id)
        if current.workspace_id != workspace_id:
            raise KeyError(job_id)
        if current.status == "running" and current.external_run_id:
            self.collector.stop(current.external_run_id)
        updated = self.jobs.transition(current.id, expected=current.status, target=target)
        self._event(
            updated,
            f"collection.{target}",
            f"collection-{target}:{updated.updated_at}",
            {"externalRunStopped": bool(current.external_run_id)},
        )
        return updated

    def stop_external(self, *, job_id: str, workspace_id: str) -> None:
        """Stop an already persisted external run after a fast API state change."""
        current = self.jobs.get(job_id)
        if current.workspace_id != workspace_id:
            raise KeyError(job_id)
        if not current.external_run_id:
            return
        try:
            self.collector.stop(current.external_run_id)
        except Exception:
            self._event(
                current,
                "collector.stop_failed",
                f"collector-stop-failed:{current.updated_at}",
                {"message": "外部采集进程未能确认停止，请人工检查 MediaCrawler。"},
            )
            return
        self._event(
            current,
            "collector.stopped",
            f"collector-stopped:{current.external_run_id}",
            {"externalRunId": current.external_run_id},
        )

    def _fail(self, job: CollectionJobRecord, code: str, message: str) -> CollectionJobRecord:
        try:
            failed = self.jobs.finish(
                job.id,
                lease_owner=self.owner_id,
                status="failed",
                error_code=code,
                error_message=message,
            )
        except InvalidStateTransition:
            return self.jobs.get(job.id)
        self._event(
            failed,
            "collection.failed",
            f"collection-failed:{failed.updated_at}",
            {"code": code, "message": message},
        )
        return failed

    @staticmethod
    def _safe_collector_failure_message(message: str | None) -> str:
        if message and re.fullmatch(
            r"MediaCrawler 采集进程异常退出（代码 -?\d+）。", message
        ):
            return message
        return "MediaCrawler 报告采集失败。"

    def _event(
        self,
        job: CollectionJobRecord,
        event_type: str,
        event_key: str,
        payload: dict[str, object],
    ) -> None:
        self.events.append(
            workspace_id=job.workspace_id,
            collection_job_id=job.id,
            event_type=event_type,
            event_key=event_key,
            payload=payload,
        )

    @staticmethod
    def _spec(job: CollectionJobRecord) -> CollectionSpec:
        query = job.query
        detail_mode = job.kind == "video_comments"
        return CollectionSpec(
            keywords=(
                ()
                if detail_mode
                else tuple(str(keyword) for keyword in query.get("keywords", []))
            ),
            works_limit=int(query.get("works_limit", 0)),
            comments_per_work=int(query.get("comments_per_work", 0)),
            poc=bool(query.get("poc")),
            mode="detail" if detail_mode else "search",
            specified_ids=(str(query.get("video_url", "")),) if detail_mode else (),
        )
