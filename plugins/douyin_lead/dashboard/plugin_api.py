"""Authenticated dashboard API for the Douyin lead workspace.

The dashboard plugin loader mounts this router at
``/api/plugins/douyin-lead`` behind the canonical dashboard auth middleware.
"""

from __future__ import annotations

import base64
import re
import sqlite3
from typing import Any, Literal
from urllib.parse import urlparse, urlunparse

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from plugins.douyin_lead.adapters.desktop_browser import (
    DesktopBrowserLiveAdapter,
    DesktopBrowserReplyAdapter,
)
from plugins.douyin_lead.domain.direct_message_actions import (
    DirectMessageActionError,
    DirectMessageActionService,
)
from plugins.douyin_lead.domain.live_monitor import (
    LiveMonitorError,
    LiveMonitorService,
    canonical_live_room_url,
    live_event_to_dict,
    live_session_to_dict,
)
from plugins.douyin_lead.domain.live_lead_qualification import (
    LiveLeadQualificationService,
    MessageRuleService,
    MessageRuleValidationError,
)
from plugins.douyin_lead.domain.live_lead_drafts import (
    LiveLeadDraftError,
    LiveLeadDraftService,
)
from plugins.douyin_lead.domain.native_chrome_handoff import (
    enqueue_lookup,
    get_lookup,
    list_lookups,
    retry_lookup,
)
from plugins.douyin_lead.domain.reply_actions import (
    ReplyActionError,
    ReplyActionService,
)
from plugins.douyin_lead.domain.service import (
    DouyinLeadService,
    DouyinLeadServiceError,
    analysis_run_to_dict,
    collection_job_to_dict,
    demand_ai_brief_to_dict,
    lead_to_dict,
    profile_lookup_to_dict,
    reply_draft_to_dict,
    report_export_to_dict,
    research_project_to_dict,
)
from plugins.douyin_lead.domain.state_machine import InvalidStateTransition
from plugins.douyin_lead.domain.sidecar_runtime import (
    SidecarRuntimeError,
    get_sidecar_runtime,
)
from plugins.douyin_lead.domain.xlsx_export import XLSX_MIME_TYPE


router = APIRouter()

_OPERATOR_HEALTH_TIMEOUT_SECONDS = 2.0
_OPERATOR_REQUEST_TIMEOUT_SECONDS = 12.0


def _to_camel(value: str) -> str:
    return re.sub(r"_([a-z])", lambda match: match.group(1).upper(), value)


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=_to_camel, populate_by_name=True, extra="forbid"
    )


class KeywordCollectionQuery(ApiModel):
    keywords: list[str] = Field(min_length=1, max_length=10)
    excluded_keywords: list[str] = Field(default_factory=list, max_length=50)
    works_limit: int = Field(ge=1, le=100)
    comments_per_work: int = Field(ge=1, le=1_000)
    target_audience: str = Field(default="", max_length=500)
    language: str = Field(default="zh-CN", min_length=2, max_length=20)
    reply_tone: str = Field(default="helpful", min_length=1, max_length=80)
    poc: bool = False
    research_mode: Literal["collect_and_analyze", "collect_only"] = "collect_and_analyze"
    research_project_id: str | None = Field(default=None, min_length=1, max_length=160)

    @field_validator("keywords", "excluded_keywords")
    @classmethod
    def normalize_keywords(cls, values: list[str]) -> list[str]:
        normalized = [" ".join(value.split()) for value in values if value.strip()]
        if not normalized and values:
            raise ValueError("keywords must contain non-empty text")
        folded = [value.casefold() for value in normalized]
        if len(folded) != len(set(folded)):
            raise ValueError("keywords must be unique after normalization")
        return normalized


def canonical_douyin_video_url(value: str) -> str:
    raw = value.strip()
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or host
        not in {
            "douyin.com",
            "www.douyin.com",
            "v.douyin.com",
            "iesdouyin.com",
            "www.iesdouyin.com",
        }
    ):
        raise ValueError("videoUrl must be an HTTPS Douyin video URL")

    if host == "v.douyin.com":
        if not parsed.path.strip("/"):
            raise ValueError("videoUrl must include a Douyin short-link token")
        return urlunparse(parsed._replace(fragment=""))

    match = re.fullmatch(r"/(?:share/)?video/(\d+)/?", parsed.path)
    if not match:
        raise ValueError("videoUrl must point to a Douyin video")
    return f"https://www.douyin.com/video/{match.group(1)}"


class VideoCommentCollectionQuery(ApiModel):
    video_url: str = Field(min_length=1, max_length=2_000)
    works_limit: Literal[1] = 1
    comments_per_work: int = Field(ge=1, le=1_000)
    target_audience: str = Field(default="", max_length=500)
    language: str = Field(default="zh-CN", min_length=2, max_length=20)
    reply_tone: str = Field(default="helpful", min_length=1, max_length=80)
    poc: bool = False
    research_mode: Literal["collect_and_analyze", "collect_only"] = "collect_and_analyze"
    research_project_id: str | None = Field(default=None, min_length=1, max_length=160)

    @field_validator("video_url")
    @classmethod
    def normalize_video_url(cls, value: str) -> str:
        return canonical_douyin_video_url(value)


class CreateJobRequest(ApiModel):
    kind: Literal["keyword_search", "video_comments"]
    query: KeywordCollectionQuery | VideoCommentCollectionQuery

    @model_validator(mode="after")
    def validate_query_matches_kind(self) -> "CreateJobRequest":
        expected = (
            VideoCommentCollectionQuery
            if self.kind == "video_comments"
            else KeywordCollectionQuery
        )
        if not isinstance(self.query, expected):
            raise ValueError("query does not match collection job kind")
        return self


class ResearchProjectRequest(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    industry: str = Field(default="", max_length=120)
    target_audience: str = Field(default="", max_length=500)
    keywords: list[str] = Field(min_length=1, max_length=10)
    excluded_keywords: list[str] = Field(default_factory=list, max_length=50)
    source_kinds: list[Literal["keyword_search", "benchmark"]] = Field(default_factory=lambda: ["keyword_search"], max_length=2)
    works_limit: int = Field(ge=1, le=100)
    comments_per_work: int = Field(ge=1, le=1_000)


class UpdateConfigRequest(ApiModel):
    collector_base_url: str | None = None
    collector_browser_path: str | None = None
    collector_checkout: str | None = None
    collector_data_dir: str | None = None
    commercial_use_authorized: bool | None = None
    commercial_authorization_ref: str | None = None


class GenerateDraftRequest(ApiModel):
    knowledge_base_ids: list[str] = Field(min_length=1, max_length=8)
    language: str = Field(default="zh-CN", min_length=2, max_length=20)
    tone: str = Field(default="helpful", min_length=1, max_length=80)


class ReviseDraftRequest(ApiModel):
    text: str = Field(min_length=1, max_length=500)


class UpdateLeadStatusRequest(ApiModel):
    status: Literal["candidate", "qualified", "dismissed"]


class CreateAnalysisRunRequest(ApiModel):
    collection_job_id: str = Field(min_length=1, max_length=120)
    trigger_kind: Literal["manual", "reanalysis"] = "manual"
    model_ref: str | None = Field(default=None, max_length=200)
    taxonomy_version: str | None = Field(default=None, max_length=80)
    prompt_version: str | None = Field(default=None, max_length=80)


class InsightReviewRequest(ApiModel):
    demand_type: str | None = Field(default=None, max_length=80)
    is_real_demand: bool | None = None
    note: str = Field(default="", max_length=2_000)


class BatchInsightReviewRequest(ApiModel):
    insight_ids: list[str] = Field(min_length=1, max_length=100)
    demand_type: str | None = Field(default=None, max_length=80)
    is_real_demand: bool | None = None
    note: str = Field(default="", max_length=2_000)


class ReportPreviewRequest(ApiModel):
    collection_job_ids: list[str] = Field(min_length=1, max_length=20)
    include_partial_analysis: bool = False
    field_keys: list[str] | None = Field(default=None, max_length=50)


class CreateReportExportRequest(ApiModel):
    collection_job_ids: list[str] = Field(min_length=1, max_length=20)
    include_partial_analysis: bool = False
    field_keys: list[str] | None = Field(default=None, max_length=50)
    confirm_empty: bool = False


class CreateBenchmarkAccountRequest(ApiModel):
    profile_url: str = Field(min_length=1, max_length=2_000)
    display_name: str | None = Field(default=None, max_length=240)


class CreateLiveSessionRequest(ApiModel):
    room_url: str = Field(min_length=1, max_length=2_000)
    keywords: list[str] = Field(default_factory=list, max_length=20)
    operator_session_id: str = Field(min_length=1, max_length=500)

    @field_validator("keywords")
    @classmethod
    def normalize_live_keywords(cls, values: list[str]) -> list[str]:
        normalized = [" ".join(value.split()) for value in values if value.strip()]
        if len({value.casefold() for value in normalized}) != len(normalized):
            raise ValueError("live keywords must be unique after normalization")
        return normalized


class RequestReplyApprovalRequest(ApiModel):
    expires_in_seconds: int = Field(ge=30, le=900)


class UpdateDirectMessageAutomationPolicyRequest(ApiModel):
    mode: Literal["manual", "automatic"]


class AutomationCircuitRequest(ApiModel):
    reason: str = Field(min_length=1, max_length=500)


class PrepareCommentDirectMessageRequest(ApiModel):
    message_text: str = Field(min_length=1, max_length=500)


class PrepareCommentDirectMessageBatchRequest(ApiModel):
    message_text: str = Field(min_length=1, max_length=500)
    expires_in_seconds: int = Field(default=300, ge=30, le=900)


class EnqueueProfileLookupRequest(ApiModel):
    nickname: str = Field(min_length=1, max_length=240)
    room_url: str = Field(min_length=1, max_length=500)

    @field_validator("room_url")
    @classmethod
    def validate_room_url(cls, value: str) -> str:
        if not value.startswith("https://live.douyin.com/"):
            raise ValueError("room_url must be a public Douyin live-room URL")
        return value


class MessageRuleRequest(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    keywords: list[str] = Field(min_length=1, max_length=20)
    reply_template: str = Field(min_length=1, max_length=2_000)
    enabled: bool = True


class ReplyBrowserRequest(ApiModel):
    operator_session_id: str = Field(min_length=1, max_length=500)


def _service() -> DouyinLeadService:
    return DouyinLeadService()


def _live_monitor() -> LiveMonitorService:
    return LiveMonitorService(_service().database)


def _reply_action_service() -> ReplyActionService:
    return ReplyActionService(_service().database)


def _message_rule_service() -> MessageRuleService:
    return MessageRuleService(_service().database)


def _live_lead_service() -> LiveLeadQualificationService:
    database = _service().database
    database.initialize()
    return LiveLeadQualificationService(database)


def _direct_message_service() -> DirectMessageActionService:
    database = _service().database
    database.initialize()
    return DirectMessageActionService(database)


def _reply_browser_adapter(operator_session_id: str):
    try:
        from tui_gateway.server import desktop_browser_action_callback_for_session

        callback = desktop_browser_action_callback_for_session(operator_session_id)
    except Exception:
        callback = None
    return DesktopBrowserReplyAdapter(callback) if callback is not None else None


def _resolve_desktop_browser_callback(
    operator_session_id: str, *, request_timeout_seconds: float = 45.0
):
    try:
        from tui_gateway.server import desktop_browser_callback_for_session

        return desktop_browser_callback_for_session(
            operator_session_id,
            request_timeout_seconds=request_timeout_seconds,
        )
    except Exception:
        return None


def _operator_browser_check(operator_session_id: str | None) -> dict[str, str]:
    if not operator_session_id:
        return {
            "code": "OPERATOR_BROWSER_UNAVAILABLE",
            "message": "操作浏览器未连接。请点击“打开操作浏览器”，完成登录后回到本页。",
            "state": "degraded",
        }

    callback = _resolve_desktop_browser_callback(
        operator_session_id,
        request_timeout_seconds=_OPERATOR_HEALTH_TIMEOUT_SECONDS,
    )
    if callback is None:
        return {
            "code": "OPERATOR_BROWSER_UNAVAILABLE",
            "message": "操作浏览器未连接。请点击“打开操作浏览器”，完成登录后回到本页。",
            "state": "degraded",
        }

    try:
        snapshot = callback("browser_snapshot", {})
    except Exception:
        snapshot = None

    if not isinstance(snapshot, dict) or snapshot.get("success") is not True:
        return {
            "code": "OPERATOR_BROWSER_UNAVAILABLE",
            "message": "操作浏览器未连接。请点击“打开操作浏览器”，保持抖音页面打开后重试。",
            "state": "degraded",
        }

    url = str(snapshot.get("url") or "")
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
    except ValueError:
        host = ""

    if not (host == "douyin.com" or host.endswith(".douyin.com")):
        return {
            "code": "OPERATOR_BROWSER_NOT_DOUYIN",
            "message": "内置浏览器已连接，但当前页面不是抖音。",
            "state": "degraded",
        }

    snapshot_text = str(snapshot.get("snapshot") or "")
    if re.search(
        r'(?im)(?:^@e\d+\s+[^\n]{0,300}(?:"登录"|text="登录")|扫码登录|登录后(?:才能|可).{0,12}(?:评论|互动|回复))',
        snapshot_text,
    ):
        return {
            "code": "OPERATOR_BROWSER_LOGIN_REQUIRED",
            "message": "抖音已打开，正在等待你手动完成登录。",
            "state": "degraded",
        }

    if not snapshot_text.strip() and not str(snapshot.get("title") or "").strip():
        return {
            "code": "OPERATOR_BROWSER_CHECK_INCOMPLETE",
            "message": "抖音页面已连接，但登录状态尚未加载完成。",
            "state": "degraded",
        }

    return {
        "code": "OPERATOR_BROWSER_READY",
        "message": "Hermes 内置浏览器已连接抖音，且未检测到登录提示。",
        "state": "ready",
    }


def _workspace_id(request: Request) -> str:
    scoped = getattr(request.state, "workspace_id", None)
    return scoped if isinstance(scoped, str) and scoped else "local-default"


def _problem(
    error: DouyinLeadServiceError | LiveMonitorError | ReplyActionError | SidecarRuntimeError,
) -> JSONResponse:
    return JSONResponse(
        status_code=error.status,
        content={
            "code": error.code,
            "message": str(error),
            "retryable": error.retryable,
        },
    )


def _sidecar():
    return get_sidecar_runtime()


def _ensure_collector_ready() -> None:
    _sidecar().ensure_collection_ready()


def _reply_action_to_dict(action) -> dict[str, Any]:
    return {
        "actionId": action.action_id,
        "approvalExpiresAt": action.approval_expires_at,
        "approvalId": action.approval_id,
        "createdAt": action.created_at,
        "draftId": action.draft_id,
        "idempotencyKey": action.idempotency_key,
        "replySha256": action.reply_sha256,
        "runId": action.run_id,
        "snapshotVersion": action.snapshot_version,
        "status": action.status,
        "targetCommentId": action.target_comment_id,
        "targetFingerprint": action.target_fingerprint,
        "targetUrl": action.target_url,
        "taskId": action.task_id,
        "updatedAt": action.updated_at,
        "verification": action.verification,
    }


def _audit_event_to_dict(event) -> dict[str, Any]:
    # Audit payloads intentionally remain server-side: they contain hashes and
    # control metadata, never comment or reply bodies.
    return {
        "action": event.action,
        "actor": event.actor,
        "createdAt": event.created_at,
        "id": event.id,
        "result": event.result,
        "target": event.target,
    }


def _message_rule_to_dict(rule) -> dict[str, Any]:
    return {
        "createdAt": rule.created_at,
        "enabled": rule.enabled,
        "id": rule.id,
        "keywords": rule.keywords,
        "name": rule.name,
        "replyTemplate": rule.reply_template,
        "updatedAt": rule.updated_at,
        "version": rule.version,
    }


def _live_lead_to_dict(record) -> dict[str, Any]:
    payload = record.event.payload
    drafts = _service().evidence.list_reply_drafts(
        record.lead.workspace_id, record.lead.id
    )
    dm_service = _direct_message_service()
    actions = [
        action
        for action in dm_service.list(record.lead.workspace_id, limit=200)
        if action.lead_id == record.lead.id
    ]
    return {
        "authorId": payload.get("author_id"),
        "authorLabel": payload.get("author_label"),
        "authorProfileUrl": payload.get("author_profile_url"),
        "createdAt": record.lead.created_at,
        "id": record.lead.id,
        "intentLabels": record.lead.intent_labels,
        "intentScore": record.lead.intent_score,
        "liveEventId": record.event.id,
        "liveSessionId": record.event.live_session_id,
        "directMessageActions": [
            dm_service.to_dict(action) for action in actions
        ],
        "drafts": [reply_draft_to_dict(draft) for draft in drafts],
        "lookup": (
            _profile_lookup_to_dict(record.lookup)
            if record.lookup is not None
            else None
        ),
        "matchedKeywords": record.match.matched_keywords,
        "messageRule": {
            "id": record.match.message_rule_id,
            "name": record.match.rule_snapshot.get("name"),
            "version": record.match.message_rule_version,
        },
        "observedAt": record.event.observed_at,
        "rationale": record.lead.rationale,
        "status": record.lead.status,
        "text": payload.get("text"),
        "updatedAt": record.lead.updated_at,
    }


def _reply_action_result(service: ReplyActionService, action) -> dict[str, Any]:
    audits = [
        *service.audit.list_for_target(action.workspace_id, action.draft_id),
        *service.audit.list_for_target(action.workspace_id, action.action_id),
    ]
    audits.sort(key=lambda event: (event.created_at, event.id))
    return {
        "action": _reply_action_to_dict(action),
        "auditEvents": [_audit_event_to_dict(event) for event in audits],
    }


def _enqueue_job(job_id: str, workspace_id: str) -> None:
    try:
        from plugins.douyin_lead.domain.runner_runtime import (
            get_collection_runner_coordinator,
        )

        coordinator = get_collection_runner_coordinator()
        if coordinator is not None:
            coordinator.enqueue(job_id=job_id, workspace_id=workspace_id)
    except Exception:
        # The persisted queued state is authoritative; readiness/events expose
        # configuration or startup failures without failing the HTTP command.
        return


def _enqueue_analysis(job_id: str, workspace_id: str) -> None:
    try:
        from plugins.douyin_lead.domain.runner_runtime import (
            get_collection_runner_coordinator,
        )

        coordinator = get_collection_runner_coordinator()
        if coordinator is not None:
            coordinator.enqueue_analysis(job_id=job_id, workspace_id=workspace_id)
    except Exception:
        return


def _stop_external(job_id: str, workspace_id: str) -> None:
    try:
        from plugins.douyin_lead.domain.runner_runtime import (
            get_collection_runner_coordinator,
        )

        coordinator = get_collection_runner_coordinator()
        if coordinator is not None:
            coordinator.request_stop(job_id=job_id, workspace_id=workspace_id)
    except Exception:
        return


@router.get("/health")
def get_health(
    operator_session_id: str | None = Query(
        default=None, alias="operatorSessionId", max_length=500
    ),
) -> dict[str, Any]:
    return _service().health(
        operator_browser_check=_operator_browser_check(operator_session_id)
    )


@router.get("/config")
def get_config() -> dict[str, Any]:
    return _service().public_config()


@router.get("/collector/service")
def get_collector_service() -> dict[str, Any]:
    return _sidecar().status().to_dict()


@router.post("/collector/service/start", response_model=None)
def start_collector_service() -> dict[str, Any] | JSONResponse:
    try:
        return _sidecar().start().to_dict()
    except SidecarRuntimeError as exc:
        return _problem(exc)


@router.post("/collector/service/stop", response_model=None)
def stop_collector_service() -> dict[str, Any] | JSONResponse:
    try:
        return _sidecar().stop().to_dict()
    except SidecarRuntimeError as exc:
        return _problem(exc)


@router.post("/collector/service/restart", response_model=None)
def restart_collector_service() -> dict[str, Any] | JSONResponse:
    try:
        return _sidecar().restart().to_dict()
    except SidecarRuntimeError as exc:
        return _problem(exc)


@router.post("/collector/login/open", response_model=None)
def open_collector_login() -> dict[str, str] | JSONResponse:
    try:
        return _sidecar().open_login()
    except SidecarRuntimeError as exc:
        return _problem(exc)


@router.put("/config", response_model=None)
def update_config(body: UpdateConfigRequest) -> dict[str, Any] | JSONResponse:
    updates = body.model_dump(exclude_unset=True)
    try:
        return _service().update_config(updates)
    except ValueError as exc:
        return _problem(DouyinLeadServiceError("INVALID_REQUEST", str(exc), status=422))


@router.post("/jobs", status_code=201, response_model=None)
def create_job(
    body: CreateJobRequest, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        service = _service()
        job = service.create_job(
            _workspace_id(request),
            kind=body.kind,
            query=body.query.model_dump(),
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return service.job_to_dict(job)


@router.get("/jobs")
def list_jobs(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=500),
) -> dict[str, Any]:
    del cursor  # Cursor pagination is introduced with the collection runner.
    service = _service()
    jobs = service.list_jobs(_workspace_id(request), limit=limit)
    return {"items": [service.job_to_dict(job) for job in jobs], "nextCursor": None}


@router.post("/research-projects", status_code=201, response_model=None)
def create_research_project(
    body: ResearchProjectRequest, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        project = _service().create_research_project(
            _workspace_id(request), payload=body.model_dump()
        )
        return research_project_to_dict(project) or {}
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.get("/research-projects")
def list_research_projects(
    request: Request,
    include_archived: bool = Query(default=False, alias="includeArchived"),
) -> dict[str, Any]:
    items = _service().list_research_projects(
        _workspace_id(request), include_archived=include_archived
    )
    return {"items": [research_project_to_dict(item) for item in items], "nextCursor": None}


@router.get("/jobs/{job_id}", response_model=None)
def get_job(job_id: str, request: Request) -> dict[str, Any] | JSONResponse:
    try:
        service = _service()
        job = service.get_job(_workspace_id(request), job_id)
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return service.job_to_dict(job)


@router.get("/jobs/{job_id}/events", response_model=None)
def get_job_events(
    job_id: str,
    request: Request,
    cursor: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any] | JSONResponse:
    try:
        items = _service().list_job_events(
            _workspace_id(request),
            job_id,
            cursor=cursor,
            limit=limit,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    next_cursor = str(items[-1]["sequence"]) if items else cursor
    return {"items": items, "nextCursor": next_cursor}


@router.get("/jobs/{job_id}/results", response_model=None)
def get_job_results(
    job_id: str,
    request: Request,
    kind: Literal["works", "comments", "leads"] = Query(default="works"),
    cursor: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any] | JSONResponse:
    try:
        items, next_cursor = _service().list_job_results(
            _workspace_id(request),
            job_id,
            kind=kind,
            cursor=cursor,
            limit=limit,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return {"items": items, "nextCursor": next_cursor}


@router.post("/jobs/{job_id}/exports/xlsx", response_model=None)
def export_job_results_xlsx(
    job_id: str, request: Request
) -> dict[str, str] | JSONResponse:
    try:
        filename, workbook = _service().export_job_results_xlsx(
            _workspace_id(request), job_id
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return {
        "base64": base64.b64encode(workbook).decode("ascii"),
        "filename": filename,
        "mimeType": XLSX_MIME_TYPE,
    }


@router.post("/jobs/{job_id}/start", response_model=None)
def start_job(job_id: str, request: Request) -> dict[str, Any] | JSONResponse:
    workspace_id = _workspace_id(request)
    service = _service()
    try:
        service.preflight_start_job(workspace_id, job_id)
        _ensure_collector_ready()
        job = service.start_job(workspace_id, job_id)
    except (DouyinLeadServiceError, SidecarRuntimeError) as exc:
        return _problem(exc)
    _enqueue_job(job.id, workspace_id)
    return collection_job_to_dict(job)


@router.post("/jobs/{job_id}/analyze", status_code=202, response_model=None)
def analyze_existing_comments(
    job_id: str, request: Request
) -> dict[str, Any] | JSONResponse:
    workspace_id = _workspace_id(request)
    try:
        job = _service().preflight_analyze_collection_job(workspace_id, job_id)
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    _enqueue_analysis(job.id, workspace_id)
    return _service().job_to_dict(job)


@router.post("/jobs/{job_id}/pause", response_model=None)
def pause_job(job_id: str, request: Request) -> dict[str, Any] | JSONResponse:
    workspace_id = _workspace_id(request)
    try:
        job = _service().pause_job(workspace_id, job_id)
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    _stop_external(job.id, workspace_id)
    return collection_job_to_dict(job)


@router.post("/jobs/{job_id}/cancel", response_model=None)
def cancel_job(job_id: str, request: Request) -> dict[str, Any] | JSONResponse:
    workspace_id = _workspace_id(request)
    try:
        job = _service().cancel_job(workspace_id, job_id)
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    _stop_external(job.id, workspace_id)
    return collection_job_to_dict(job)




@router.post("/analysis-runs", status_code=201, response_model=None)
def create_analysis_run(
    body: CreateAnalysisRunRequest, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        run = _service().create_analysis_run(
            _workspace_id(request),
            body.collection_job_id,
            trigger_kind=body.trigger_kind,
            model_ref=body.model_ref,
            taxonomy_version=body.taxonomy_version,
            prompt_version=body.prompt_version,
        )
        finished = _service().execute_analysis_run(_workspace_id(request), run.id)
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return analysis_run_to_dict(finished)


@router.get("/analysis-runs", response_model=None)
def list_analysis_runs(
    request: Request,
    collection_job_id: str | None = Query(default=None, alias="collectionJobId", max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any] | JSONResponse:
    try:
        runs = _service().list_analysis_runs(
            _workspace_id(request),
            collection_job_id=collection_job_id,
            limit=limit,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return {"items": [analysis_run_to_dict(run) for run in runs], "nextCursor": None}


@router.get("/comment-insights", response_model=None)
def list_comment_insights(
    request: Request,
    analysis_run_id: str | None = Query(default=None, alias="analysisRunId", max_length=120),
    collection_job_id: str | None = Query(default=None, alias="collectionJobId", max_length=120),
    demand_type: str | None = Query(default=None, alias="demandType", max_length=80),
    min_confidence: float | None = Query(default=None, alias="minConfidence", ge=0, le=1),
    review_status: Literal["reviewed", "unreviewed"] | None = Query(
        default=None, alias="reviewStatus"
    ),
    cursor: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any] | JSONResponse:
    try:
        items, next_cursor = _service().list_comment_insights(
            _workspace_id(request),
            analysis_run_id=analysis_run_id,
            collection_job_id=collection_job_id,
            demand_type=demand_type,
            min_confidence=min_confidence,
            review_status=review_status,
            cursor=cursor,
            limit=limit,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return {"items": items, "nextCursor": next_cursor}


@router.get("/comment-insights/{insight_id}", response_model=None)
def get_comment_insight(
    insight_id: str, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        return _service().get_comment_insight_detail(_workspace_id(request), insight_id)
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.get("/demand-radar", response_model=None)
def get_demand_radar(
    request: Request,
    comparison_key: str | None = Query(
        default=None, alias="comparisonKey", max_length=128
    ),
    research_project_id: str | None = Query(
        default=None, alias="researchProjectId", max_length=160
    ),
    include_partial: bool = Query(default=False, alias="includePartial"),
    limit: int = Query(default=8, ge=2, le=24),
) -> dict[str, Any] | JSONResponse:
    try:
        return _service().get_demand_radar(
            _workspace_id(request),
            comparison_key=comparison_key,
            research_project_id=research_project_id,
            include_partial=include_partial,
            limit=limit,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.post("/demand-radar/briefs/{analysis_run_id}", response_model=None)
def regenerate_demand_brief(
    analysis_run_id: str, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        brief = _service().generate_demand_brief(_workspace_id(request), analysis_run_id)
        return brief
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.post("/comment-insights/{insight_id}/reviews", response_model=None)
def review_comment_insight(
    insight_id: str, body: InsightReviewRequest, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        return _service().append_insight_review(
            _workspace_id(request),
            insight_id,
            demand_type=body.demand_type,
            is_real_demand=body.is_real_demand,
            note=body.note,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.post("/comment-insights/reviews", response_model=None)
def batch_review_comment_insights(
    body: BatchInsightReviewRequest, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        items = _service().batch_append_insight_reviews(
            _workspace_id(request),
            insight_ids=body.insight_ids,
            demand_type=body.demand_type,
            is_real_demand=body.is_real_demand,
            note=body.note,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return {"items": items}





@router.get("/benchmark-accounts", response_model=None)
def list_benchmark_accounts(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    include_archived: bool = Query(default=False, alias="includeArchived"),
) -> dict[str, Any] | JSONResponse:
    try:
        items = _service().list_benchmark_accounts(
            _workspace_id(request), include_archived=include_archived, limit=limit
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return {"items": items, "nextCursor": None}


@router.post("/benchmark-accounts", status_code=201, response_model=None)
def create_benchmark_account(
    body: CreateBenchmarkAccountRequest, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        return _service().create_benchmark_account(
            _workspace_id(request),
            profile_url=body.profile_url,
            display_name=body.display_name,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.get("/benchmark-accounts/{account_id}", response_model=None)
def get_benchmark_account(
    account_id: str, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        return _service().get_benchmark_account_detail(
            _workspace_id(request), account_id
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.post("/benchmark-accounts/{account_id}/archive", response_model=None)
def archive_benchmark_account(
    account_id: str, request: Request, archived: bool = Query(default=True)
) -> dict[str, Any] | JSONResponse:
    try:
        return _service().set_benchmark_account_archived(
            _workspace_id(request), account_id, archived=archived
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.delete("/benchmark-accounts/{account_id}", status_code=204, response_model=None)
def delete_benchmark_account(account_id: str, request: Request) -> None | JSONResponse:
    try:
        _service().delete_benchmark_account(_workspace_id(request), account_id)
        return None
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.post("/benchmark-accounts/{account_id}/runs", status_code=202, response_model=None)
def start_benchmark_account_research(
    account_id: str, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        return _service().start_benchmark_research(
            _workspace_id(request), account_id
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)

@router.post("/report-previews", response_model=None)
def create_report_preview(
    body: ReportPreviewRequest, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        return _service().create_report_preview(
            _workspace_id(request),
            collection_job_ids=body.collection_job_ids,
            include_partial_analysis=body.include_partial_analysis,
            field_keys=body.field_keys,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.post("/exports/xlsx", status_code=201, response_model=None)
def create_report_export(
    body: CreateReportExportRequest, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        export = _service().create_report_export(
            _workspace_id(request),
            collection_job_ids=body.collection_job_ids,
            include_partial_analysis=body.include_partial_analysis,
            field_keys=body.field_keys,
            confirm_empty=body.confirm_empty,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return report_export_to_dict(export)


@router.get("/exports", response_model=None)
def list_report_exports(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any] | JSONResponse:
    try:
        items = _service().list_report_exports(_workspace_id(request), limit=limit)
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return {"items": [report_export_to_dict(item) for item in items], "nextCursor": None}


@router.get("/exports/{export_id}/download", response_model=None)
def download_report_export(
    export_id: str, request: Request
) -> dict[str, Any] | JSONResponse:
    service = _service()
    try:
        export = service.get_report_export(_workspace_id(request), export_id)
        content = service.read_export_file(_workspace_id(request), export_id)
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return {
        "base64": base64.b64encode(content).decode("ascii"),
        "filename": export.filename,
        "mimeType": XLSX_MIME_TYPE,
        "export": report_export_to_dict(export),
    }

@router.get("/leads", response_model=None)
def list_leads(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=100),
    min_intent_score: int | None = Query(
        default=None, alias="minIntentScore", ge=0, le=100
    ),
    risk_label: str | None = Query(default=None, alias="riskLabel", max_length=80),
    status: Literal["candidate", "qualified", "dismissed"] | None = Query(default=None),
) -> dict[str, Any] | JSONResponse:
    try:
        leads, next_cursor = _service().list_leads(
            _workspace_id(request),
            cursor=cursor,
            limit=limit,
            min_intent_score=min_intent_score,
            risk_label=risk_label,
            status=status,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return {"items": [lead_to_dict(lead) for lead in leads], "nextCursor": next_cursor}


@router.get("/leads/{lead_id}", response_model=None)
def get_lead(lead_id: str, request: Request) -> dict[str, Any] | JSONResponse:
    try:
        return _service().get_lead_detail(_workspace_id(request), lead_id)
    except DouyinLeadServiceError as exc:
        return _problem(exc)


@router.patch("/leads/{lead_id}/status", response_model=None)
def update_lead_status(
    lead_id: str,
    body: UpdateLeadStatusRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    try:
        lead = _service().update_lead_status(
            _workspace_id(request), lead_id, status=body.status
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return lead_to_dict(lead)


@router.post("/leads/{lead_id}/profile-lookup", status_code=201, response_model=None)
def enqueue_comment_lead_profile_lookup(
    lead_id: str,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    try:
        lookup = _service().enqueue_comment_profile_lookup(
            _workspace_id(request), lead_id
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return profile_lookup_to_dict(lookup)


@router.post("/leads/{lead_id}/drafts", status_code=201, response_model=None)
def generate_drafts(
    lead_id: str,
    body: GenerateDraftRequest,
    request: Request,
) -> list[dict[str, Any]] | JSONResponse:
    try:
        draft = _service().generate_draft(
            _workspace_id(request),
            lead_id,
            knowledge_ids=tuple(body.knowledge_base_ids),
            language=body.language,
            tone=body.tone,
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return [reply_draft_to_dict(draft)]


@router.post("/drafts/{draft_id}/approve", response_model=None)
def approve_draft(draft_id: str, request: Request) -> dict[str, Any] | JSONResponse:
    try:
        draft = _service().review_draft(
            _workspace_id(request), draft_id, decision="approved"
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return reply_draft_to_dict(draft)


@router.post("/drafts/{draft_id}/reject", response_model=None)
def reject_draft(draft_id: str, request: Request) -> dict[str, Any] | JSONResponse:
    try:
        draft = _service().review_draft(
            _workspace_id(request), draft_id, decision="rejected"
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return reply_draft_to_dict(draft)


@router.post("/drafts/{draft_id}/revisions", status_code=201, response_model=None)
def revise_draft(
    draft_id: str,
    body: ReviseDraftRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    try:
        draft = _service().revise_draft(
            _workspace_id(request), draft_id, text=body.text
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return reply_draft_to_dict(draft)


@router.post("/drafts/{draft_id}/reply-actions", status_code=201, response_model=None)
def prepare_reply_action(
    draft_id: str,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    workspace_id = _workspace_id(request)
    service = _reply_action_service()
    try:
        draft = service.evidence.get_reply_draft(workspace_id, draft_id)
        lead = service.evidence.get_lead(workspace_id, draft.lead_id)
        action = service.prepare_for_draft(
            workspace_id=workspace_id,
            draft_id=draft_id,
            task_id=lead.id,
            run_id=draft.id,
        )
    except KeyError:
        return _problem(ReplyActionError("NOT_FOUND", "回复草稿不存在。", status=404))
    except ReplyActionError as exc:
        return _problem(exc)
    return _reply_action_to_dict(action)


@router.get("/reply-actions", response_model=None)
def list_reply_actions(
    request: Request,
    cursor: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    status: Literal[
        "pending_approval",
        "approved",
        "target_verified",
        "dispatched",
        "verified",
        "verification_failed",
        "unknown",
    ]
    | None = Query(default=None),
) -> dict[str, Any] | JSONResponse:
    service = _reply_action_service()
    try:
        actions, next_cursor = service.list(
            _workspace_id(request), cursor=cursor, limit=limit, status=status
        )
    except ReplyActionError as exc:
        return _problem(exc)
    return {
        "items": [_reply_action_to_dict(action) for action in actions],
        "nextCursor": next_cursor,
    }


@router.get("/reply-actions/{action_id}", response_model=None)
def get_reply_action(
    action_id: str,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    service = _reply_action_service()
    try:
        action = service.get(_workspace_id(request), action_id)
    except ReplyActionError as exc:
        return _problem(exc)
    return _reply_action_result(service, action)


@router.post("/reply-actions/{action_id}/request-approval", response_model=None)
def request_reply_approval(
    action_id: str,
    body: RequestReplyApprovalRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    service = _reply_action_service()
    try:
        action = service.request_approval(
            workspace_id=_workspace_id(request),
            action_id=action_id,
            expires_in_seconds=body.expires_in_seconds,
            actor="current-user",
        )
    except ReplyActionError as exc:
        return _problem(exc)
    return _reply_action_to_dict(action)


@router.post("/reply-actions/{action_id}/execute", response_model=None)
def execute_reply_action(
    action_id: str,
    body: ReplyBrowserRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    workspace_id = _workspace_id(request)
    service = _reply_action_service()
    adapter = _reply_browser_adapter(body.operator_session_id)
    if adapter is None:
        return _problem(
            ReplyActionError(
                "OPERATOR_BROWSER_UNAVAILABLE",
                "请先打开抖音获客 Agent，并保持该 Desktop 会话和内置浏览器处于活动状态。",
                status=409,
                retryable=True,
            )
        )
    try:
        current = service.get(workspace_id, action_id)
        action = service.execute(
            workspace_id=workspace_id,
            action_id=action_id,
            task_id=current.task_id,
            run_id=current.run_id,
            adapter=adapter,
        )
    except ReplyActionError as exc:
        return _problem(exc)
    return _reply_action_result(service, action)


@router.post("/reply-actions/{action_id}/verify", response_model=None)
def verify_reply_action(
    action_id: str,
    body: ReplyBrowserRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    workspace_id = _workspace_id(request)
    service = _reply_action_service()
    adapter = _reply_browser_adapter(body.operator_session_id)
    if adapter is None:
        return _problem(
            ReplyActionError(
                "OPERATOR_BROWSER_UNAVAILABLE",
                "无法连接批准该动作的 Desktop 内置浏览器会话。",
                status=409,
                retryable=True,
            )
        )
    try:
        action = service.verify(
            workspace_id=workspace_id,
            action_id=action_id,
            adapter=adapter,
        )
    except ReplyActionError as exc:
        return _problem(exc)
    return _reply_action_result(service, action)


@router.get("/message-rules", response_model=None)
def list_message_rules(request: Request) -> dict[str, Any]:
    rules = _message_rule_service().list(_workspace_id(request))
    return {
        "items": [_message_rule_to_dict(rule) for rule in rules],
        "nextCursor": None,
    }


@router.post("/message-rules", status_code=201, response_model=None)
def create_message_rule(
    body: MessageRuleRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    try:
        rule = _message_rule_service().create(
            workspace_id=_workspace_id(request),
            name=body.name,
            keywords=body.keywords,
            reply_template=body.reply_template,
            enabled=body.enabled,
        )
    except MessageRuleValidationError as exc:
        return JSONResponse(
            status_code=422,
            content={
                "code": "INVALID_REQUEST",
                "message": str(exc),
                "retryable": False,
            },
        )
    except sqlite3.IntegrityError:
        return JSONResponse(
            status_code=409,
            content={
                "code": "MESSAGE_RULE_NAME_CONFLICT",
                "message": "规则名称已存在。",
                "retryable": False,
            },
        )
    return _message_rule_to_dict(rule)


@router.patch("/message-rules/{rule_id}", response_model=None)
def update_message_rule(
    rule_id: str,
    body: MessageRuleRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    try:
        rule = _message_rule_service().update(
            workspace_id=_workspace_id(request),
            rule_id=rule_id,
            name=body.name,
            keywords=body.keywords,
            reply_template=body.reply_template,
            enabled=body.enabled,
        )
    except KeyError:
        return JSONResponse(
            status_code=404,
            content={
                "code": "NOT_FOUND",
                "message": "消息规则不存在。",
                "retryable": False,
            },
        )
    except MessageRuleValidationError as exc:
        return JSONResponse(
            status_code=422,
            content={
                "code": "INVALID_REQUEST",
                "message": str(exc),
                "retryable": False,
            },
        )
    except sqlite3.IntegrityError:
        return JSONResponse(
            status_code=409,
            content={
                "code": "MESSAGE_RULE_NAME_CONFLICT",
                "message": "规则名称已存在。",
                "retryable": False,
            },
        )
    return _message_rule_to_dict(rule)


@router.get("/live-leads", response_model=None)
def list_live_leads(
    request: Request,
    limit: int = Query(default=100, ge=1, le=200),
) -> dict[str, Any]:
    records = _live_lead_service().list(
        _workspace_id(request),
        limit=limit,
    )
    return {
        "items": [_live_lead_to_dict(record) for record in records],
        "nextCursor": None,
    }


@router.get("/live-leads/{lead_id}", response_model=None)
def get_live_lead(
    lead_id: str,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    try:
        record = _live_lead_service().get(_workspace_id(request), lead_id)
    except KeyError:
        return JSONResponse(
            status_code=404,
            content={
                "code": "NOT_FOUND",
                "message": "直播高价值用户不存在。",
                "retryable": False,
            },
        )
    return _live_lead_to_dict(record)


@router.post("/live-leads/{lead_id}/drafts/ensure", response_model=None)
def ensure_live_lead_draft(
    lead_id: str,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    database = _service().database
    try:
        draft = LiveLeadDraftService(database).ensure_for_lead(
            workspace_id=_workspace_id(request),
            lead_id=lead_id,
        )
    except LiveLeadDraftError as exc:
        return JSONResponse(
            status_code=exc.status,
            content={
                "code": exc.code,
                "message": str(exc),
                "retryable": exc.retryable,
            },
        )
    return reply_draft_to_dict(draft)


@router.post(
    "/live-leads/{lead_id}/direct-message-actions",
    status_code=201,
    response_model=None,
)
def prepare_direct_message_action(
    lead_id: str,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    service = _direct_message_service()
    try:
        action = service.prepare(
            workspace_id=_workspace_id(request),
            lead_id=lead_id,
        )
    except DirectMessageActionError as exc:
        return JSONResponse(
            status_code=exc.status,
            content={
                "code": exc.code,
                "message": str(exc),
                "retryable": exc.retryable,
            },
        )
    return service.to_dict(action)


@router.post(
    "/leads/{lead_id}/direct-message-actions",
    status_code=201,
    response_model=None,
)
def prepare_comment_direct_message_action(
    lead_id: str,
    body: PrepareCommentDirectMessageRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    lead_service = _service()
    workspace_id = _workspace_id(request)
    try:
        lead_service.enqueue_comment_profile_lookup(workspace_id, lead_id)
        service = DirectMessageActionService(lead_service.database)
        action = service.prepare(
            workspace_id=workspace_id,
            lead_id=lead_id,
            message_text=body.message_text,
        )
    except (DirectMessageActionError, DouyinLeadServiceError) as exc:
        return JSONResponse(
            status_code=exc.status,
            content={
                "code": exc.code,
                "message": str(exc),
                "retryable": exc.retryable,
            },
        )
    return service.to_dict(action)


@router.post(
    "/jobs/{job_id}/direct-message-batches",
    status_code=201,
    response_model=None,
)
def prepare_comment_direct_message_batch(
    job_id: str,
    body: PrepareCommentDirectMessageBatchRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    lead_service = _service()
    workspace_id = _workspace_id(request)
    try:
        lead_service.get_job(workspace_id, job_id)
        selected = []
        offset = 0
        while True:
            records, next_offset = lead_service.evidence.list_job_leads(
                workspace_id,
                job_id,
                limit=200,
                offset=offset,
            )
            selected.extend(
                lead for lead, _comment, _content, _model_ref in records
                if lead.status == "qualified"
            )
            if next_offset is None:
                break
            offset = next_offset
        if not selected:
            raise DouyinLeadServiceError(
                "INVALID_STATE_TRANSITION",
                "当前任务没有人工确认或 AI 自动勾选的高价值用户。",
                status=409,
            )
        if len(selected) > 10:
            raise DouyinLeadServiceError(
                "INVALID_REQUEST",
                "一次最多处理 10 位已勾选用户，请拆分任务后重试。",
                status=422,
            )

        blocked = []
        for lead in selected:
            lookup = lead_service.enqueue_comment_profile_lookup(
                workspace_id, lead.id
            )
            if (
                lookup.status != "verified"
                or not lookup.profile_url
                or not lookup.douyin_id
            ):
                blocked.append(lookup.nickname)
        if blocked:
            sample = "、".join(blocked[:3])
            suffix = f"等 {len(blocked)} 人" if len(blocked) > 3 else ""
            raise DouyinLeadServiceError(
                "LOOKUP_NOT_VERIFIED",
                f"{sample}{suffix}尚未取得可核验的主页链接和抖音号，请先完成身份核对。",
                status=409,
            )

        service = DirectMessageActionService(lead_service.database)
        prepared = [
            service.prepare(
                workspace_id=workspace_id,
                lead_id=lead.id,
                message_text=body.message_text,
            )
            for lead in selected
        ]
        actions = []
        already_processed = []
        seen_ids: set[str] = set()
        for action in prepared:
            if action.id in seen_ids:
                continue
            seen_ids.add(action.id)
            if action.status in {
                "blocked",
                "dispatched",
                "target_verified",
                "unknown",
                "verification_failed",
                "verified",
            }:
                already_processed.append(action)
                continue
            actions.append(
                service.request_approval(
                    workspace_id=workspace_id,
                    action_id=action.id,
                    expires_in_seconds=body.expires_in_seconds,
                )
            )
    except (DirectMessageActionError, DouyinLeadServiceError) as exc:
        return JSONResponse(
            status_code=exc.status,
            content={
                "code": exc.code,
                "message": str(exc),
                "retryable": exc.retryable,
            },
        )
    return {
        "actions": [service.to_dict(action) for action in actions],
        "alreadyProcessed": [
            service.to_dict(action) for action in already_processed
        ],
        "selectedCount": len(selected),
    }


@router.get("/direct-message-actions", response_model=None)
def list_direct_message_actions(
    request: Request,
    limit: int = Query(default=100, ge=1, le=200),
) -> dict[str, Any]:
    service = _direct_message_service()
    actions = service.list(_workspace_id(request), limit=limit)
    return {
        "items": [service.to_dict(action) for action in actions],
        "nextCursor": None,
    }


@router.get("/direct-message-automation-policy", response_model=None)
def get_direct_message_automation_policy(
    request: Request,
) -> dict[str, Any]:
    return _direct_message_service().automation_status(_workspace_id(request))


@router.patch("/direct-message-automation-policy", response_model=None)
def update_direct_message_automation_policy(
    body: UpdateDirectMessageAutomationPolicyRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    service = _direct_message_service()
    try:
        return service.update_automation_policy(
            workspace_id=_workspace_id(request), mode=body.mode
        )
    except DirectMessageActionError as exc:
        return JSONResponse(
            status_code=exc.status,
            content={
                "code": exc.code,
                "message": str(exc),
                "retryable": exc.retryable,
            },
        )


@router.post("/direct-message-automation-policy/next-task", response_model=None)
def claim_next_direct_message_automation_task(
    request: Request,
) -> dict[str, Any]:
    return _direct_message_service().claim_next_automatic_task(
        workspace_id=_workspace_id(request)
    )


@router.post("/direct-message-automation-policy/circuit-break", response_model=None)
def open_direct_message_automation_circuit(
    body: AutomationCircuitRequest,
    request: Request,
) -> dict[str, Any]:
    return _direct_message_service().trip_automation_circuit(
        workspace_id=_workspace_id(request),
        reason=body.reason,
        actor="automation-runner",
    )


@router.get("/direct-message-actions/{action_id}", response_model=None)
def get_direct_message_action(
    action_id: str,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    service = _direct_message_service()
    try:
        action = service.get(_workspace_id(request), action_id)
    except DirectMessageActionError as exc:
        return JSONResponse(
            status_code=exc.status,
            content={
                "code": exc.code,
                "message": str(exc),
                "retryable": exc.retryable,
            },
        )
    audits = service.audit.list_for_target(_workspace_id(request), action.id)
    return {
        "action": service.to_dict(action),
        "auditEvents": [_audit_event_to_dict(event) for event in audits],
    }


@router.post(
    "/direct-message-actions/{action_id}/approve",
    response_model=None,
)
def approve_direct_message_action(
    action_id: str,
    body: RequestReplyApprovalRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    service = _direct_message_service()
    try:
        action = service.request_approval(
            workspace_id=_workspace_id(request),
            action_id=action_id,
            expires_in_seconds=body.expires_in_seconds,
        )
    except DirectMessageActionError as exc:
        return JSONResponse(
            status_code=exc.status,
            content={
                "code": exc.code,
                "message": str(exc),
                "retryable": exc.retryable,
            },
        )
    return service.to_dict(action)


@router.post("/live-sessions", status_code=201, response_model=None)
def create_live_session(
    body: CreateLiveSessionRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    try:
        # Validate before resolving a renderer callback so malformed URLs never
        # cause browser activity or hide behind a connection error.
        room_url = canonical_live_room_url(body.room_url)
        callback = _resolve_desktop_browser_callback(
            body.operator_session_id,
            request_timeout_seconds=_OPERATOR_REQUEST_TIMEOUT_SECONDS,
        )
        if callback is None:
            raise LiveMonitorError(
                "OPERATOR_BROWSER_UNAVAILABLE",
                "请先打开抖音获客 Agent，并保持该 Desktop 会话和内置浏览器处于活动状态。",
                status=409,
                retryable=True,
            )
        session = _live_monitor().start(
            workspace_id=_workspace_id(request),
            room_url=room_url,
            keywords=tuple(body.keywords),
            browser_partition="douyin-operator",
            adapter=DesktopBrowserLiveAdapter(callback),
        )
    except LiveMonitorError as exc:
        return _problem(exc)
    return live_session_to_dict(session)


@router.get("/live-sessions", response_model=None)
def list_live_sessions(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    sessions = _live_monitor().list_sessions(
        workspace_id=_workspace_id(request),
        limit=limit,
    )
    return {
        "items": [live_session_to_dict(session) for session in sessions],
        "nextCursor": None,
    }


@router.get("/live-sessions/{live_session_id}", response_model=None)
def get_live_session(
    live_session_id: str, request: Request
) -> dict[str, Any] | JSONResponse:
    try:
        session = _live_monitor().get_session(
            workspace_id=_workspace_id(request),
            live_session_id=live_session_id,
        )
    except LiveMonitorError as exc:
        return _problem(exc)
    return live_session_to_dict(session)


@router.get("/live-sessions/{live_session_id}/events", response_model=None)
def list_live_events(
    live_session_id: str,
    request: Request,
    cursor: str | None = Query(default=None, max_length=100),
    event_type: Literal["comment", "enter", "follow", "gift", "system", "unknown"]
    | None = Query(default=None, alias="eventType"),
    limit: int = Query(default=100, ge=1, le=500),
    operator_session_id: str | None = Query(
        default=None, alias="operatorSessionId", max_length=500
    ),
) -> dict[str, Any] | JSONResponse:
    workspace_id = _workspace_id(request)
    monitor = _live_monitor()
    try:
        session = monitor.get_session(
            workspace_id=workspace_id,
            live_session_id=live_session_id,
        )
        if session.status == "watching":
            callback = _resolve_desktop_browser_callback(
                operator_session_id or "",
                request_timeout_seconds=_OPERATOR_REQUEST_TIMEOUT_SECONDS,
            )
            if callback is None:
                raise LiveMonitorError(
                    "OPERATOR_BROWSER_UNAVAILABLE",
                    "直播监听仍在等待原 Desktop 会话重新附加。",
                    status=409,
                    retryable=True,
                )
            polled = monitor.poll(
                workspace_id=workspace_id,
                live_session_id=live_session_id,
                adapter=DesktopBrowserLiveAdapter(callback),
                max_events=min(limit, 100),
            )
            session = polled.session
        items, next_cursor = monitor.list_events(
            workspace_id=workspace_id,
            live_session_id=live_session_id,
            cursor=cursor,
            limit=limit,
            event_type=event_type,
        )
    except LiveMonitorError as exc:
        return _problem(exc)
    return {
        "items": [live_event_to_dict(event) for event in items],
        "nextCursor": next_cursor,
        "session": live_session_to_dict(session),
    }


@router.post("/live-sessions/{live_session_id}/stop", response_model=None)
def stop_live_session(
    live_session_id: str,
    request: Request,
    operator_session_id: str | None = Query(
        default=None, alias="operatorSessionId", max_length=500
    ),
) -> dict[str, Any] | JSONResponse:
    callback = _resolve_desktop_browser_callback(
        operator_session_id or "",
        request_timeout_seconds=_OPERATOR_REQUEST_TIMEOUT_SECONDS,
    )
    adapter = DesktopBrowserLiveAdapter(callback) if callback is not None else None
    try:
        session = _live_monitor().stop(
            workspace_id=_workspace_id(request),
            live_session_id=live_session_id,
            adapter=adapter,
        )
    except LiveMonitorError as exc:
        return _problem(exc)
    return live_session_to_dict(session)


def _profile_lookup_to_dict(lookup) -> dict[str, Any]:
    return profile_lookup_to_dict(lookup)


@router.post("/profile-lookups", status_code=201, response_model=None)
def enqueue_profile_lookup(
    payload: EnqueueProfileLookupRequest,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    try:
        record = enqueue_lookup(
            _service().database,
            _workspace_id(request),
            nickname=payload.nickname,
            room_url=payload.room_url,
        )
    except ValueError as exc:
        return JSONResponse(
            status_code=422,
            content={"code": "INVALID_REQUEST", "message": str(exc), "retryable": False},
        )
    return _profile_lookup_to_dict(record)


@router.get("/profile-lookups", response_model=None)
def list_profile_lookups(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    items = list_lookups(_service().database, _workspace_id(request), limit=limit)
    return {
        "items": [_profile_lookup_to_dict(item) for item in items],
        "nextCursor": None,
    }


@router.get("/profile-lookups/{lookup_id}", response_model=None)
def get_profile_lookup(
    lookup_id: str,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    try:
        record = get_lookup(
            _service().database,
            _workspace_id(request),
            lookup_id,
        )
    except KeyError:
        return JSONResponse(
            status_code=404,
            content={
                "code": "NOT_FOUND",
                "message": "公开抖音号核对任务不存在。",
                "retryable": False,
            },
        )
    return _profile_lookup_to_dict(record)


@router.post("/profile-lookups/{lookup_id}/retry", response_model=None)
def retry_profile_lookup(
    lookup_id: str,
    request: Request,
) -> dict[str, Any] | JSONResponse:
    try:
        record = retry_lookup(
            _service().database,
            _workspace_id(request),
            lookup_id,
        )
    except KeyError:
        return JSONResponse(
            status_code=404,
            content={
                "code": "NOT_FOUND",
                "message": "公开抖音号核对任务不存在。",
                "retryable": False,
            },
        )
    except InvalidStateTransition as exc:
        return JSONResponse(
            status_code=409,
            content={
                "code": exc.code,
                "message": str(exc),
                "retryable": False,
            },
        )
    return _profile_lookup_to_dict(record)
