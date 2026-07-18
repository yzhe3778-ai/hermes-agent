"""Authenticated dashboard API for the Douyin lead workspace.

The dashboard plugin loader mounts this router at
``/api/plugins/douyin-lead`` behind the canonical dashboard auth middleware.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from plugins.douyin_lead.domain.service import (
    DouyinLeadService,
    DouyinLeadServiceError,
    collection_job_to_dict,
    lead_to_dict,
    reply_draft_to_dict,
)


router = APIRouter()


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


class CreateJobRequest(ApiModel):
    kind: Literal["keyword_search"]
    query: KeywordCollectionQuery


class UpdateConfigRequest(ApiModel):
    collector_base_url: str | None = None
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


def _service() -> DouyinLeadService:
    return DouyinLeadService()


def _workspace_id(request: Request) -> str:
    scoped = getattr(request.state, "workspace_id", None)
    return scoped if isinstance(scoped, str) and scoped else "local-default"


def _problem(error: DouyinLeadServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status,
        content={
            "code": error.code,
            "message": str(error),
            "retryable": error.retryable,
        },
    )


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
def get_health() -> dict[str, Any]:
    return _service().health()


@router.get("/config")
def get_config() -> dict[str, Any]:
    return _service().public_config()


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
        job = _service().create_job(
            _workspace_id(request),
            kind=body.kind,
            query=body.query.model_dump(),
        )
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return collection_job_to_dict(job)


@router.get("/jobs")
def list_jobs(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None, max_length=500),
) -> dict[str, Any]:
    del cursor  # Cursor pagination is introduced with the collection runner.
    jobs = _service().list_jobs(_workspace_id(request), limit=limit)
    return {"items": [collection_job_to_dict(job) for job in jobs], "nextCursor": None}


@router.get("/jobs/{job_id}", response_model=None)
def get_job(job_id: str, request: Request) -> dict[str, Any] | JSONResponse:
    try:
        job = _service().get_job(_workspace_id(request), job_id)
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    return collection_job_to_dict(job)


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


@router.post("/jobs/{job_id}/start", response_model=None)
def start_job(job_id: str, request: Request) -> dict[str, Any] | JSONResponse:
    workspace_id = _workspace_id(request)
    try:
        job = _service().start_job(workspace_id, job_id)
    except DouyinLeadServiceError as exc:
        return _problem(exc)
    _enqueue_job(job.id, workspace_id)
    return collection_job_to_dict(job)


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
