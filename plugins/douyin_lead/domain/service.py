"""Application service used by dashboard API and read-only plugin tools."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from hermes_constants import get_hermes_home

from plugins.douyin_lead.config import (
    DouyinLeadConfig,
    load_douyin_lead_config,
    resolve_douyin_lead_paths,
    save_douyin_lead_config,
)
from plugins.douyin_lead.domain.models import CollectionJobRecord
from plugins.douyin_lead.domain.state_machine import InvalidStateTransition
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    AuditEventRepository,
    CollectionEventRepository,
    CollectionJobRepository,
)


_CAMEL_BOUNDARY = re.compile(r"_([a-z])")


def _camel(key: str) -> str:
    return _CAMEL_BOUNDARY.sub(lambda match: match.group(1).upper(), key)


def _camelize(value: Any) -> Any:
    if isinstance(value, dict):
        return {_camel(str(key)): _camelize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_camelize(item) for item in value]
    return value


class DouyinLeadServiceError(RuntimeError):
    def __init__(self, code: str, message: str, *, status: int, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.retryable = retryable


class DouyinLeadService:
    def __init__(
        self,
        *,
        database: DouyinLeadDatabase | None = None,
        config: DouyinLeadConfig | None = None,
    ) -> None:
        paths = resolve_douyin_lead_paths()
        self.database = database or DouyinLeadDatabase(paths.database)
        self.config = config or load_douyin_lead_config()
        self.jobs = CollectionJobRepository(self.database)
        self.collection_events = CollectionEventRepository(self.database)
        self.audit = AuditEventRepository(self.database)

    def initialize(self) -> None:
        self.database.initialize()

    def health(self) -> dict[str, Any]:
        try:
            self.initialize()
            database_check = self._check("DATABASE_READY", "业务数据库可读写。", "ready")
        except Exception:
            database_check = self._check("DATABASE_UNAVAILABLE", "业务数据库初始化失败。", "blocked")

        collector_check = (
            self._check("COLLECTOR_CONFIGURED", "MediaCrawler sidecar 已配置。", "ready")
            if self.config.collector_base_url
            else self._check("COLLECTOR_UNAVAILABLE", "尚未配置 MediaCrawler sidecar。", "degraded")
        )
        agent_ready = self._profile_exists(self.config.agent_profile_id)
        agent_check = self._check(
            "AGENT_PROFILE_READY" if agent_ready else "AGENT_PROFILE_MISSING",
            "抖音获客 Agent profile 已就绪。" if agent_ready else "抖音获客 Agent profile 将在桌面端首次启动时创建。",
            "ready" if agent_ready else "degraded",
        )
        knowledge_ready = self._knowledge_exists()
        knowledge_check = self._check(
            "KNOWLEDGE_READY" if knowledge_ready else "KNOWLEDGE_NOT_READY",
            "知识库中已有可引用内容。" if knowledge_ready else "尚未选择抖音回复知识库。",
            "ready" if knowledge_ready else "degraded",
        )
        license_check = self._check(
            "COMMERCIAL_AUTHORIZED" if self.config.commercial_use_authorized else "POC_ONLY",
            "已记录商业授权引用。"
            if self.config.commercial_use_authorized
            else "MediaCrawler 当前仅允许内部 POC 小样本。",
            "ready" if self.config.commercial_use_authorized else "degraded",
        )
        checks = {
            "agentProfile": agent_check,
            "collector": collector_check,
            "database": database_check,
            "knowledgeBase": knowledge_check,
            "license": license_check,
            "operatorBrowser": self._check(
                "OPERATOR_BROWSER_UNAVAILABLE",
                "等待 Hermes 内置浏览器附加 douyin-operator 登录态。",
                "degraded",
            ),
            "runner": self._check("RUNNER_READY", "本地 Hermes backend 正在运行。", "ready"),
        }
        overall = "blocked" if database_check["state"] == "blocked" else (
            "ready" if all(check["state"] == "ready" for check in checks.values()) else "degraded"
        )
        return {"checks": checks, "overall": overall, "version": "0.1.0"}

    @staticmethod
    def _check(code: str, message: str, state: str) -> dict[str, str]:
        return {"code": code, "message": message, "state": state}

    @staticmethod
    def _profile_exists(profile_id: str) -> bool:
        home = get_hermes_home()
        candidates = [home / "profiles" / profile_id]
        if home.parent.name == "profiles":
            candidates.append(home.parent / profile_id)
        if home.name == profile_id:
            return True
        return any(candidate.is_dir() for candidate in candidates)

    @staticmethod
    def _knowledge_exists() -> bool:
        home = get_hermes_home()
        roots = [home / "knowledge", home / "douyin-lead" / "knowledge"]
        return any(root.is_dir() and any(path.is_file() for path in root.iterdir()) for root in roots)

    def public_config(self) -> dict[str, Any]:
        return _camelize(self.config.public_dict())

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        merged = self.config.storage_dict()
        merged.update(updates)
        next_config = DouyinLeadConfig.from_mapping(merged)
        save_douyin_lead_config(next_config)
        self.config = next_config
        return self.public_config()

    def create_job(self, workspace_id: str, *, kind: str, query: dict[str, Any]) -> CollectionJobRecord:
        self.initialize()
        self._validate_license(query)
        job = self.jobs.create(workspace_id=workspace_id, kind=kind, query=query)
        self.audit.append(
            workspace_id=workspace_id,
            actor="current-user",
            action="collection_job.created",
            target=job.id,
            result="accepted",
            payload={"kind": kind, "poc": bool(query.get("poc"))},
        )
        return job

    def _validate_license(self, query: dict[str, Any]) -> None:
        if self.config.commercial_use_authorized:
            return
        if not query.get("poc") or query.get("works_limit", 0) > 3 or query.get("comments_per_work", 0) > 20:
            raise DouyinLeadServiceError(
                "LICENSE_NOT_AUTHORIZED",
                "未记录 MediaCrawler 商业授权；当前仅允许 3 个作品、每个 20 条评论的内部 POC。",
                status=403,
            )

    def list_jobs(self, workspace_id: str, *, limit: int) -> list[CollectionJobRecord]:
        self.initialize()
        return self.jobs.list(workspace_id, limit=limit)

    def get_job(self, workspace_id: str, job_id: str) -> CollectionJobRecord:
        self.initialize()
        try:
            job = self.jobs.get(job_id)
        except KeyError as exc:
            raise DouyinLeadServiceError("NOT_FOUND", "采集任务不存在。", status=404) from exc
        if job.workspace_id != workspace_id:
            raise DouyinLeadServiceError("NOT_FOUND", "采集任务不存在。", status=404)
        return job

    def list_job_events(
        self,
        workspace_id: str,
        job_id: str,
        *,
        cursor: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        self.get_job(workspace_id, job_id)
        try:
            events = self.collection_events.list_after(
                workspace_id,
                job_id,
                cursor=cursor,
                limit=limit,
            )
        except ValueError as exc:
            raise DouyinLeadServiceError("INVALID_REQUEST", str(exc), status=422) from exc
        return [
            {
                "createdAt": event.created_at,
                "eventType": event.event_type,
                "id": event.id,
                "payload": event.payload,
                "sequence": event.sequence,
            }
            for event in events
        ]

    def start_job(self, workspace_id: str, job_id: str) -> CollectionJobRecord:
        job = self.get_job(workspace_id, job_id)
        return self._transition(workspace_id, job, "queued", "collection_job.queued")

    def pause_job(self, workspace_id: str, job_id: str) -> CollectionJobRecord:
        job = self.get_job(workspace_id, job_id)
        return self._transition(workspace_id, job, "paused", "collection_job.paused")

    def cancel_job(self, workspace_id: str, job_id: str) -> CollectionJobRecord:
        job = self.get_job(workspace_id, job_id)
        return self._transition(workspace_id, job, "cancelled", "collection_job.cancelled")

    def _transition(
        self, workspace_id: str, job: CollectionJobRecord, target: str, audit_action: str
    ) -> CollectionJobRecord:
        try:
            updated = self.jobs.transition(job.id, expected=job.status, target=target)
        except InvalidStateTransition as exc:
            raise DouyinLeadServiceError(exc.code, str(exc), status=409) from exc
        self.audit.append(
            workspace_id=workspace_id,
            actor="current-user",
            action=audit_action,
            target=job.id,
            result="accepted",
            payload={"from": job.status, "to": target},
        )
        return updated


def collection_job_to_dict(job: CollectionJobRecord) -> dict[str, Any]:
    return {
        "counts": _camelize(job.counts),
        "createdAt": job.created_at,
        "cursor": job.cursor,
        "errorCode": job.error_code,
        "errorMessage": job.error_message,
        "externalRunId": job.external_run_id,
        "id": job.id,
        "kind": job.kind,
        "query": _camelize(job.query),
        "status": job.status,
        "updatedAt": job.updated_at,
        "workspaceId": job.workspace_id,
    }
