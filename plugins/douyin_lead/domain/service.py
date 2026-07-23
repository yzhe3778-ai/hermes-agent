"""Application service used by the dashboard API and bounded local plugin tools."""

from __future__ import annotations

import re
import hashlib
from typing import Any

from hermes_constants import get_hermes_home

from plugins.douyin_lead.config import (
    DouyinLeadConfig,
    load_douyin_lead_config,
    resolve_douyin_lead_paths,
    save_douyin_lead_config,
)
from plugins.douyin_lead.domain.drafts import (
    DraftCandidate,
    DraftGenerationAdapter,
    DraftValidationError,
    GroundedDraftService,
    runtime_draft_adapter,
)
from plugins.douyin_lead.domain.knowledge import KnowledgeError, KnowledgeStore
from plugins.douyin_lead.domain.models import (
    CollectionJobRecord,
    CommentRecord,
    ContentItemRecord,
    LeadRecord,
    ReplyDraftRecord,
)
from plugins.douyin_lead.domain.scoring import (
    DeterministicLeadIntelligenceAdapter,
    LeadAnalysis,
    LeadAnalysisInput,
    runtime_analysis_adapter,
)
from plugins.douyin_lead.domain.state_machine import (
    InvalidStateTransition,
    require_collection_job_transition,
)
from plugins.douyin_lead.domain.xlsx_export import build_collection_results_xlsx
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.repositories import (
    AuditEventRepository,
    CollectionEventRepository,
    CollectionJobRepository,
    EvidenceRepository,
)


_CAMEL_BOUNDARY = re.compile(r"_([a-z])")
_DEFAULT_PROHIBITED_PHRASES = (
    "加微信",
    "百分百",
    "保证有效",
    "绝对治愈",
)


def _camel(key: str) -> str:
    return _CAMEL_BOUNDARY.sub(lambda match: match.group(1).upper(), key)


def _camelize(value: Any) -> Any:
    if isinstance(value, dict):
        return {_camel(str(key)): _camelize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_camelize(item) for item in value]
    return value


class DouyinLeadServiceError(RuntimeError):
    def __init__(
        self, code: str, message: str, *, status: int, retryable: bool = False
    ) -> None:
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
        draft_adapter: DraftGenerationAdapter | None = None,
        knowledge_store: KnowledgeStore | None = None,
    ) -> None:
        paths = resolve_douyin_lead_paths()
        self.database = database or DouyinLeadDatabase(paths.database)
        self.config = config or load_douyin_lead_config()
        self.jobs = CollectionJobRepository(self.database)
        self.collection_events = CollectionEventRepository(self.database)
        self.evidence = EvidenceRepository(self.database)
        self.audit = AuditEventRepository(self.database)
        self.draft_adapter = draft_adapter
        self.knowledge = knowledge_store or KnowledgeStore.default()

    def initialize(self) -> None:
        self.database.initialize()

    def health(
        self, *, operator_browser_check: dict[str, str] | None = None
    ) -> dict[str, Any]:
        try:
            self.initialize()
            database_check = self._check(
                "DATABASE_READY", "业务数据库可读写。", "ready"
            )
        except Exception:
            database_check = self._check(
                "DATABASE_UNAVAILABLE", "业务数据库初始化失败。", "blocked"
            )

        collector_status = self._collector_status()
        collector_check = self._collector_check(collector_status)
        agent_ready = self._profile_exists(self.config.agent_profile_id)
        agent_check = self._check(
            "AGENT_PROFILE_READY" if agent_ready else "AGENT_PROFILE_MISSING",
            "抖音获客 Agent profile 已就绪。"
            if agent_ready
            else "抖音获客 Agent profile 将在桌面端首次启动时创建。",
            "ready" if agent_ready else "degraded",
        )
        try:
            knowledge_ready = bool(self.knowledge.list_items())
        except Exception:
            knowledge_ready = False
        knowledge_check = self._check(
            "KNOWLEDGE_READY" if knowledge_ready else "KNOWLEDGE_NOT_READY",
            "知识库中已有可引用内容。"
            if knowledge_ready
            else "尚未选择抖音回复知识库。",
            "ready" if knowledge_ready else "degraded",
        )
        license_check = self._check(
            "COMMERCIAL_AUTHORIZED"
            if self.config.commercial_use_authorized
            else "POC_ONLY",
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
            "operatorBrowser": operator_browser_check
            or self._check(
                "OPERATOR_BROWSER_UNAVAILABLE",
                "等待 Hermes 内置浏览器附加 douyin-operator 登录态。",
                "degraded",
            ),
            "runner": self._check(
                "RUNNER_READY", "本地 Hermes backend 正在运行。", "ready"
            ),
        }
        overall = (
            "blocked"
            if database_check["state"] == "blocked"
            else (
                "ready"
                if all(check["state"] == "ready" for check in checks.values())
                else "degraded"
            )
        )
        return {
            "checks": checks,
            "collectorService": collector_status,
            "overall": overall,
            "version": "0.1.0",
        }

    def _collector_status(self) -> dict[str, Any]:
        try:
            from plugins.douyin_lead.domain.sidecar_runtime import get_sidecar_runtime

            return get_sidecar_runtime().status().to_dict()
        except Exception:
            return {
                "crawlerState": "unknown",
                "loginBrowserOpen": False,
                "loginExpiresAt": None,
                "loginMessage": "无法检查采集登录档案。",
                "loginState": "error",
                "message": "无法检查 MediaCrawler Sidecar 状态。",
                "origin": self.config.collector_base_url,
                "ownership": "none",
                "pid": None,
                "serviceState": "error",
            }

    def _collector_check(self, status: dict[str, Any]) -> dict[str, str]:
        if not self.config.collector_base_url:
            return self._check(
                "COLLECTOR_UNAVAILABLE", "尚未配置 MediaCrawler sidecar。", "degraded"
            )

        service_state = str(status["serviceState"])
        message = str(status["message"])
        if service_state in {"ready", "running"}:
            return self._check(
                "COLLECTOR_RUNNING" if service_state == "running" else "COLLECTOR_READY",
                message,
                "ready",
            )
        if service_state == "error":
            return self._check("COLLECTOR_UNAVAILABLE", message, "blocked")
        if service_state == "starting":
            return self._check("COLLECTOR_STARTING", message, "degraded")
        return self._check("COLLECTOR_STOPPED", message, "degraded")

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

    def public_config(self) -> dict[str, Any]:
        return _camelize(self.config.public_dict())

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        merged = self.config.storage_dict()
        merged.update(updates)
        next_config = DouyinLeadConfig.from_mapping(merged)
        save_douyin_lead_config(next_config)
        self.config = next_config
        return self.public_config()

    def create_job(
        self, workspace_id: str, *, kind: str, query: dict[str, Any]
    ) -> CollectionJobRecord:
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
        if (
            not query.get("poc")
            or query.get("works_limit", 0) > 3
            or query.get("comments_per_work", 0) > 20
        ):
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
            raise DouyinLeadServiceError(
                "NOT_FOUND", "采集任务不存在。", status=404
            ) from exc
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
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", str(exc), status=422
            ) from exc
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

    def list_job_results(
        self,
        workspace_id: str,
        job_id: str,
        *,
        kind: str,
        cursor: str | None,
        limit: int,
    ) -> tuple[list[dict[str, Any]], str | None]:
        self.get_job(workspace_id, job_id)
        if kind not in {"works", "comments", "leads"}:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", "采集结果类型无效。", status=422
            )
        try:
            offset = int(cursor) if cursor is not None else 0
        except (TypeError, ValueError) as exc:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", "采集结果游标无效。", status=422
            ) from exc
        if offset < 0:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", "采集结果游标无效。", status=422
            )

        if kind == "works":
            records, next_offset = self.evidence.list_job_content_items(
                workspace_id, job_id, limit=limit, offset=offset
            )
            items = [content_item_to_dict(record) for record in records]
        elif kind == "comments":
            records, next_offset = self.evidence.list_job_comments(
                workspace_id, job_id, limit=limit, offset=offset
            )
            items = [
                comment_evidence_to_dict(comment, content)
                for comment, content in records
            ]
        else:
            records, next_offset = self.evidence.list_job_leads(
                workspace_id, job_id, limit=limit, offset=offset
            )
            items = [
                {
                    "evidence": comment_evidence_to_dict(comment, content),
                    "lead": lead_to_dict(lead),
                }
                for lead, comment, content in records
            ]
        return items, str(next_offset) if next_offset is not None else None

    def export_job_results_xlsx(
        self, workspace_id: str, job_id: str
    ) -> tuple[str, bytes]:
        job = self.get_job(workspace_id, job_id)
        if job.status != "completed":
            raise DouyinLeadServiceError(
                "INVALID_STATE_TRANSITION",
                "采集任务完成后才能导出 Excel。",
                status=409,
            )
        works = self._all_job_results(workspace_id, job_id, "works")
        comments = self._all_job_results(workspace_id, job_id, "comments")
        leads = self._all_job_results(workspace_id, job_id, "leads")
        workbook = build_collection_results_xlsx(
            (
                (
                    "作品",
                    ("作品ID", "平台作品ID", "标题", "作者", "发布时间", "链接"),
                    (
                        (
                            item["id"],
                            item["platformItemId"],
                            item["title"],
                            item["authorLabel"],
                            item["publishedAt"],
                            item["url"],
                        )
                        for item in works
                    ),
                ),
                (
                    "评论",
                    (
                        "评论ID",
                        "平台评论ID",
                        "评论作者",
                        "评论内容",
                        "发布时间",
                        "作品标题",
                        "作品链接",
                    ),
                    (
                        (
                            item["id"],
                            item["platformCommentId"],
                            item["authorLabel"],
                            item["text"],
                            item["publishedAt"],
                            item["contentItem"]["title"],
                            item["contentItem"]["url"],
                        )
                        for item in comments
                    ),
                ),
                (
                    "需求线索",
                    (
                        "线索ID",
                        "状态",
                        "意向分",
                        "意向标签",
                        "风险标签",
                        "评分理由",
                        "评论作者",
                        "评论内容",
                        "作品标题",
                        "作品链接",
                    ),
                    (
                        (
                            item["lead"]["id"],
                            item["lead"]["status"],
                            item["lead"]["intentScore"],
                            "、".join(item["lead"]["intentLabels"]),
                            "、".join(item["lead"]["riskLabels"]),
                            item["lead"]["rationale"],
                            item["evidence"]["authorLabel"],
                            item["evidence"]["text"],
                            item["evidence"]["contentItem"]["title"],
                            item["evidence"]["contentItem"]["url"],
                        )
                        for item in leads
                    ),
                ),
            )
        )
        if job.kind == "video_comments":
            video_url = str(job.query.get("video_url", ""))
            video_id = video_url.rstrip("/").rsplit("/", 1)[-1]
            keyword = f"指定视频-{video_id}"
        else:
            keyword = "-".join(
                str(value) for value in job.query.get("keywords", [])[:2]
            )
        safe_keyword = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", keyword).strip("-") or job.id
        filename = f"抖音采集-{safe_keyword}-{job.updated_at[:10]}.xlsx"
        self.audit.append(
            workspace_id=workspace_id,
            actor="current-user",
            action="collection_job.exported",
            target=job.id,
            result="accepted",
            payload={
                "comments": len(comments),
                "format": "xlsx",
                "leads": len(leads),
                "works": len(works),
            },
        )
        return filename, workbook

    def _all_job_results(
        self, workspace_id: str, job_id: str, kind: str
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            page, cursor = self.list_job_results(
                workspace_id,
                job_id,
                kind=kind,
                cursor=cursor,
                limit=500,
            )
            items.extend(page)
            if cursor is None:
                return items

    def start_job(self, workspace_id: str, job_id: str) -> CollectionJobRecord:
        job = self.get_job(workspace_id, job_id)
        return self._transition(workspace_id, job, "queued", "collection_job.queued")

    def preflight_start_job(self, workspace_id: str, job_id: str) -> CollectionJobRecord:
        job = self.get_job(workspace_id, job_id)
        try:
            require_collection_job_transition(job.status, "queued")
        except InvalidStateTransition as exc:
            raise DouyinLeadServiceError(exc.code, str(exc), status=409) from exc
        return job

    def pause_job(self, workspace_id: str, job_id: str) -> CollectionJobRecord:
        job = self.get_job(workspace_id, job_id)
        return self._transition(workspace_id, job, "paused", "collection_job.paused")

    def cancel_job(self, workspace_id: str, job_id: str) -> CollectionJobRecord:
        job = self.get_job(workspace_id, job_id)
        return self._transition(
            workspace_id, job, "cancelled", "collection_job.cancelled"
        )

    def list_unscored_evidence(
        self, workspace_id: str, *, limit: int
    ) -> list[dict[str, Any]]:
        self.initialize()
        comments = self.evidence.list_unscored_comments(workspace_id, limit=limit)
        return [
            comment_evidence_to_dict(
                comment,
                self.evidence.get_content_item(workspace_id, comment.content_item_id),
            )
            for comment in comments
        ]

    def submit_analysis(
        self,
        workspace_id: str,
        *,
        source_id: str,
        source_kind: str,
        analysis: LeadAnalysis,
    ) -> LeadRecord:
        self.initialize()
        if source_kind != "comment":
            raise DouyinLeadServiceError(
                "INVALID_REQUEST",
                "当前评分提交只接受已标准化的公开评论证据。",
                status=422,
            )
        try:
            self.evidence.get_comment(workspace_id, source_id)
        except KeyError as exc:
            raise DouyinLeadServiceError(
                "NOT_FOUND", "评论证据不存在。", status=404
            ) from exc
        status = "candidate"
        lead = self.evidence.upsert_lead(
            workspace_id=workspace_id,
            source_kind=source_kind,
            source_id=source_id,
            intent_score=analysis.intent_score,
            intent_labels=list(analysis.intent_labels),
            risk_labels=list(analysis.risk_labels),
            rationale=analysis.rationale,
            status=status,
        )
        self.audit.append(
            workspace_id=workspace_id,
            actor="douyin-lead-agent",
            action="lead.analysis_submitted",
            target=lead.id,
            result="accepted",
            payload={
                "intent_score": analysis.intent_score,
                "model_ref": analysis.model_ref,
                "source_id": source_id,
                "source_kind": source_kind,
            },
        )
        return lead

    def analyze_collection_job(
        self, job: CollectionJobRecord, *, refresh_candidates: bool = False
    ) -> int:
        """Analyze newly collected comments; never grants outreach approval."""
        adapter = runtime_analysis_adapter() or DeterministicLeadIntelligenceAdapter()
        fallback = DeterministicLeadIntelligenceAdapter()
        target_keywords = tuple(
            str(value) for value in job.query.get("keywords", []) if str(value).strip()
        )
        created = 0
        offset = 0
        while True:
            comments, next_offset = self.evidence.list_job_comments(
                job.workspace_id, job.id, limit=200, offset=offset
            )
            for comment, content in comments:
                existing = self.evidence.get_lead_for_source(
                    job.workspace_id, source_kind="comment", source_id=comment.id
                )
                if existing is not None and not (
                    refresh_candidates and existing.status == "candidate"
                ):
                    continue
                evidence = LeadAnalysisInput(
                    source_id=comment.id,
                    source_kind="comment",
                    source_text=comment.text,
                    author_label=comment.author_label,
                    content_title=content.title,
                    content_url=content.url,
                    target_keywords=target_keywords,
                )
                try:
                    analysis = adapter.analyze(evidence)
                except Exception:
                    analysis = fallback.analyze(evidence)
                self.submit_analysis(
                    job.workspace_id,
                    source_id=comment.id,
                    source_kind="comment",
                    analysis=analysis,
                )
                created += 1
            if next_offset is None:
                return created
            offset = next_offset

    def preflight_analyze_collection_job(
        self, workspace_id: str, job_id: str
    ) -> CollectionJobRecord:
        job = self.get_job(workspace_id, job_id)
        if job.status != "completed":
            raise DouyinLeadServiceError(
                "INVALID_STATE_TRANSITION",
                "采集任务完成后才能分析已有评论。",
                status=409,
            )
        return job

    def update_lead_status(
        self, workspace_id: str, lead_id: str, *, status: str
    ) -> LeadRecord:
        if status not in {"qualified", "dismissed", "candidate"}:
            raise DouyinLeadServiceError("INVALID_REQUEST", "线索状态无效。", status=422)
        self.initialize()
        try:
            lead = self.evidence.get_lead(workspace_id, lead_id)
        except KeyError as exc:
            raise DouyinLeadServiceError("NOT_FOUND", "线索不存在。", status=404) from exc
        updated = self.evidence.update_lead_status(
            workspace_id, lead_id=lead.id, status=status
        )
        self.audit.append(
            workspace_id=workspace_id,
            actor="current-user",
            action="lead.status_updated",
            target=lead.id,
            result="accepted",
            payload={"from": lead.status, "to": status},
        )
        return updated

    def list_leads(
        self,
        workspace_id: str,
        *,
        cursor: str | None,
        limit: int,
        min_intent_score: int | None = None,
        risk_label: str | None = None,
        status: str | None = None,
    ) -> tuple[list[LeadRecord], str | None]:
        self.initialize()
        try:
            offset = int(cursor) if cursor is not None else 0
        except (TypeError, ValueError) as exc:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", "线索游标无效。", status=422
            ) from exc
        if offset < 0:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", "线索游标无效。", status=422
            )
        records, next_offset = self.evidence.list_leads(
            workspace_id,
            limit=limit,
            offset=offset,
            min_intent_score=min_intent_score,
            risk_label=risk_label,
            status=status,
        )
        return records, str(next_offset) if next_offset is not None else None

    def get_lead_detail(self, workspace_id: str, lead_id: str) -> dict[str, Any]:
        self.initialize()
        try:
            lead = self.evidence.get_lead(workspace_id, lead_id)
        except KeyError as exc:
            raise DouyinLeadServiceError(
                "NOT_FOUND", "线索不存在。", status=404
            ) from exc
        if lead.source_kind != "comment":
            raise DouyinLeadServiceError(
                "NOT_FOUND", "直播线索证据尚未接入。", status=404
            )
        try:
            comment = self.evidence.get_comment(workspace_id, lead.source_id)
            content = self.evidence.get_content_item(
                workspace_id, comment.content_item_id
            )
        except KeyError as exc:
            raise DouyinLeadServiceError(
                "NOT_FOUND", "线索证据不存在。", status=404
            ) from exc
        drafts = self.evidence.list_reply_drafts(workspace_id, lead.id)
        return {
            "drafts": [reply_draft_to_dict(draft) for draft in drafts],
            "evidence": comment_evidence_to_dict(comment, content),
            "lead": lead_to_dict(lead),
        }

    def generate_draft(
        self,
        workspace_id: str,
        lead_id: str,
        *,
        knowledge_ids: tuple[str, ...],
        language: str,
        tone: str,
    ) -> ReplyDraftRecord:
        self.initialize()
        adapter = self.draft_adapter or runtime_draft_adapter()
        if adapter is None:
            raise DouyinLeadServiceError(
                "AGENT_UNAVAILABLE",
                "抖音获客 Agent 尚未连接，无法生成知识库草稿。",
                status=503,
                retryable=True,
            )
        try:
            lead = self.evidence.get_lead(workspace_id, lead_id)
            if lead.source_kind != "comment":
                raise DouyinLeadServiceError(
                    "INVALID_REQUEST", "直播线索草稿尚未接入。", status=422
                )
            comment = self.evidence.get_comment(workspace_id, lead.source_id)
            content = self.evidence.get_content_item(
                workspace_id, comment.content_item_id
            )
        except KeyError as exc:
            raise DouyinLeadServiceError(
                "NOT_FOUND", "线索或评论证据不存在。", status=404
            ) from exc
        generator = GroundedDraftService(
            adapter=adapter,
            evidence=self.evidence,
            knowledge=self.knowledge,
            prohibited_phrases=_DEFAULT_PROHIBITED_PHRASES,
        )
        try:
            draft = generator.generate(
                workspace_id=workspace_id,
                lead=lead,
                source_text=comment.text,
                author_label=comment.author_label,
                content_title=content.title,
                content_url=content.url,
                knowledge_ids=knowledge_ids,
                language=language,
                tone=tone,
            )
        except KnowledgeError as exc:
            raise DouyinLeadServiceError(
                "KNOWLEDGE_NOT_READY", str(exc), status=409
            ) from exc
        except DraftValidationError as exc:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", str(exc), status=422
            ) from exc
        except Exception as exc:
            raise DouyinLeadServiceError(
                "AGENT_UNAVAILABLE",
                "抖音获客 Agent 生成草稿失败，请稍后重试。",
                status=503,
                retryable=True,
            ) from exc
        self.audit.append(
            workspace_id=workspace_id,
            actor="douyin-lead-agent",
            action="reply_draft.created",
            target=draft.id,
            result="needs_review",
            payload={"lead_id": lead.id, "text_sha256": draft.text_sha256},
        )
        return draft

    def save_submitted_draft(
        self,
        workspace_id: str,
        lead_id: str,
        *,
        candidate: DraftCandidate,
        knowledge_ids: tuple[str, ...],
        model_ref: str = "hermes-agent/typed-submission",
    ) -> ReplyDraftRecord:
        self.initialize()
        try:
            lead = self.evidence.get_lead(workspace_id, lead_id)
        except KeyError as exc:
            raise DouyinLeadServiceError(
                "NOT_FOUND", "线索不存在。", status=404
            ) from exc
        try:
            snapshots = self.knowledge.snapshot(knowledge_ids)
            service = GroundedDraftService(
                adapter=self.draft_adapter or runtime_draft_adapter(),
                evidence=self.evidence,
                knowledge=self.knowledge,
                prohibited_phrases=_DEFAULT_PROHIBITED_PHRASES,
            )
            draft = service.save_candidate(
                workspace_id=workspace_id,
                lead=lead,
                candidate=candidate,
                model_ref=model_ref,
                snapshots=snapshots,
            )
        except KnowledgeError as exc:
            raise DouyinLeadServiceError(
                "KNOWLEDGE_NOT_READY", str(exc), status=409
            ) from exc
        except DraftValidationError as exc:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", str(exc), status=422
            ) from exc
        self.audit.append(
            workspace_id=workspace_id,
            actor="douyin-lead-agent",
            action="reply_draft.submitted",
            target=draft.id,
            result="needs_review",
            payload={"lead_id": lead.id, "text_sha256": draft.text_sha256},
        )
        return draft

    def list_knowledge(self, *, include_text: bool = False) -> list[dict[str, Any]]:
        items = self.knowledge.list_items()
        return [
            {
                **item.reference(),
                **({"text": item.text} if include_text else {}),
            }
            for item in items
        ]

    def review_draft(
        self,
        workspace_id: str,
        draft_id: str,
        *,
        decision: str,
    ) -> ReplyDraftRecord:
        self.initialize()
        if decision not in {"approved", "rejected"}:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", "草稿审核决定无效。", status=422
            )
        try:
            current = self.evidence.get_reply_draft(workspace_id, draft_id)
            draft = self.evidence.transition_reply_draft(
                workspace_id,
                draft_id,
                expected=current.status,
                target=decision,
            )
        except KeyError as exc:
            raise DouyinLeadServiceError(
                "NOT_FOUND", "回复草稿不存在。", status=404
            ) from exc
        except InvalidStateTransition as exc:
            raise DouyinLeadServiceError(exc.code, str(exc), status=409) from exc
        self.audit.append(
            workspace_id=workspace_id,
            actor="current-user",
            action=f"reply_draft.content_{decision}",
            target=draft.id,
            result=decision,
            payload={"lead_id": draft.lead_id, "text_sha256": draft.text_sha256},
        )
        return draft

    def revise_draft(
        self,
        workspace_id: str,
        draft_id: str,
        *,
        text: str,
    ) -> ReplyDraftRecord:
        self.initialize()
        try:
            current = self.evidence.get_reply_draft(workspace_id, draft_id)
        except KeyError as exc:
            raise DouyinLeadServiceError(
                "NOT_FOUND", "回复草稿不存在。", status=404
            ) from exc
        try:
            candidate = DraftCandidate.from_mapping({
                "text": text,
                "knowledgeRefIds": [item["id"] for item in current.knowledge_refs],
                "factualClaims": [],
                "policyFindings": [],
            }).validate(
                available_knowledge_ids={item["id"] for item in current.knowledge_refs},
                prohibited_phrases=_DEFAULT_PROHIBITED_PHRASES,
            )
            digest = hashlib.sha256(candidate.text.encode("utf-8")).hexdigest()
            revision = self.evidence.create_reply_draft_revision(
                workspace_id,
                draft_id,
                text=candidate.text,
                text_sha256=digest,
                model_ref="operator/revision",
                policy_finding="operator_edited_requires_grounding_review",
            )
        except DraftValidationError as exc:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", str(exc), status=422
            ) from exc
        except ValueError as exc:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST", str(exc), status=422
            ) from exc
        except InvalidStateTransition as exc:
            raise DouyinLeadServiceError(exc.code, str(exc), status=409) from exc
        self.audit.append(
            workspace_id=workspace_id,
            actor="current-user",
            action="reply_draft.revised",
            target=revision.id,
            result="needs_review",
            payload={
                "lead_id": revision.lead_id,
                "source_draft_id": draft_id,
                "text_sha256": revision.text_sha256,
            },
        )
        return revision

    def _transition(
        self,
        workspace_id: str,
        job: CollectionJobRecord,
        target: str,
        audit_action: str,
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


def lead_to_dict(lead: LeadRecord) -> dict[str, Any]:
    return {
        "createdAt": lead.created_at,
        "id": lead.id,
        "intentLabels": lead.intent_labels,
        "intentScore": lead.intent_score,
        "rationale": lead.rationale,
        "riskLabels": lead.risk_labels,
        "sourceId": lead.source_id,
        "sourceKind": lead.source_kind,
        "status": lead.status,
        "updatedAt": lead.updated_at,
        "workspaceId": lead.workspace_id,
    }


def reply_draft_to_dict(draft: ReplyDraftRecord) -> dict[str, Any]:
    return {
        "createdAt": draft.created_at,
        "id": draft.id,
        "knowledgeRefs": draft.knowledge_refs,
        "leadId": draft.lead_id,
        "modelRef": draft.model_ref,
        "policyFindings": draft.policy_findings,
        "status": draft.status,
        "text": draft.text,
        "textSha256": draft.text_sha256,
        "updatedAt": draft.updated_at,
    }


def content_item_to_dict(content: ContentItemRecord) -> dict[str, Any]:
    return {
        "authorId": content.author_id,
        "authorLabel": content.author_label,
        "id": content.id,
        "platformItemId": content.platform_item_id,
        "publishedAt": content.published_at,
        "title": content.title,
        "url": content.url,
    }


def comment_evidence_to_dict(
    comment: CommentRecord, content: ContentItemRecord
) -> dict[str, Any]:
    return {
        "authorId": comment.author_id,
        "authorLabel": comment.author_label,
        "contentItem": content_item_to_dict(content),
        "id": comment.id,
        "platformCommentId": comment.platform_comment_id,
        "publishedAt": comment.published_at,
        "text": comment.text,
    }
