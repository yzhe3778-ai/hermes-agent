"""Authenticated dashboard API for AI Store Brain.

Mounted at ``/api/plugins/ai-store-brain`` by the dashboard plugin loader.
The ingest endpoint accepts only the structured output of the compiled
Electron adapter; credential-shaped keys are rejected before validation.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from plugins.ai_store_brain.domain.service import (
    SYNC_RESOURCES,
    StoreBrainService,
    StoreBrainServiceError,
)


router = APIRouter()


def _to_camel(value: str) -> str:
    return re.sub(r"_([a-z])", lambda match: match.group(1).upper(), value)


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=_to_camel, populate_by_name=True, extra="forbid"
    )


class TimeRange(ApiModel):
    from_: datetime = Field(alias="from")
    to: datetime
    timezone: str = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def validate_order(self) -> "TimeRange":
        if self.from_.utcoffset() is None or self.to.utcoffset() is None:
            raise ValueError("range timestamps must include a timezone offset")
        if self.to <= self.from_:
            raise ValueError("range.to must follow range.from")
        if self.to - self.from_ > timedelta(days=31):
            raise ValueError("range must not exceed 31 days")
        if self.timezone != "Asia/Shanghai":
            raise ValueError("range.timezone must be Asia/Shanghai")
        return self


class CreateSyncRequest(ApiModel):
    range: TimeRange
    resources: list[Literal["account", "stores", "products", "business_metrics"]] = (
        Field(default_factory=lambda: list(SYNC_RESOURCES), min_length=1, max_length=4)
    )
    store_id: str = Field(min_length=1, max_length=200)


class AccountRead(ApiModel):
    display_name: str = Field(min_length=1, max_length=120)
    id: str = Field(min_length=1, max_length=200)
    masked_identity: str | None = Field(default=None, max_length=120)


class StoreRead(ApiModel):
    account_id: str = Field(min_length=1, max_length=200)
    city: str | None = Field(default=None, max_length=80)
    id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=120)
    status: Literal["active", "inactive", "unknown"]


class ProductContentRead(ApiModel):
    benefits: list[str] = Field(default_factory=list, max_length=50)
    cover_image_url: None = None
    description: str = Field(default="", max_length=2_000)
    price_fen: int = Field(ge=0, le=1_000_000_000)
    tags: list[str] = Field(default_factory=list, max_length=50)
    title: str = Field(min_length=1, max_length=240)


class ProductRead(ApiModel):
    content: ProductContentRead
    platform_displayed_sales: int | None = Field(default=None, ge=0)
    platform_product_id: str = Field(min_length=1, max_length=200)
    status: Literal["active", "inactive", "sold_out", "reviewing", "unknown"]
    store_id: str = Field(min_length=1, max_length=200)


class MetricRead(ApiModel):
    conversion_rate: float | None = Field(default=None, ge=0, le=1)
    gross_merchandise_value_fen: int | None = Field(default=None, ge=0)
    impressions: int | None = Field(default=None, ge=0)
    orders: int | None = Field(default=None, ge=0)
    platform_product_id: str = Field(min_length=1, max_length=200)
    range: TimeRange
    refunds: int | None = Field(default=None, ge=0)
    store_id: str = Field(min_length=1, max_length=200)
    unit_price_fen: int | None = Field(default=None, ge=0)
    visitors: int | None = Field(default=None, ge=0)


class BusinessMetricsStatusRead(ApiModel):
    error_code: str | None = Field(default=None, max_length=80)
    state: Literal["available", "not_authorized", "unavailable", "not_requested"]


class StoreMetricRead(ApiModel):
    gross_merchandise_value_change_rate: float | None = None
    gross_merchandise_value_fen: int | None = Field(default=None, ge=0)
    orders: int | None = Field(default=None, ge=0)
    orders_change_rate: float | None = None
    platform_updated_label: str | None = Field(default=None, max_length=120)
    range: TimeRange
    refund_amount_change_rate: float | None = None
    refund_amount_fen: int | None = Field(default=None, ge=0)
    source_range_label: Literal[
        "today", "yesterday", "last_7_days", "last_30_days", "this_month"
    ]
    store_id: str = Field(min_length=1, max_length=200)
    verified_amount_change_rate: float | None = None
    verified_amount_fen: int | None = Field(default=None, ge=0)
    verified_orders: int | None = Field(default=None, ge=0)
    verified_orders_change_rate: float | None = None
    visitors: int | None = Field(default=None, ge=0)


class ReadSnapshot(ApiModel):
    account: AccountRead
    business_metrics_status: BusinessMetricsStatusRead = Field(
        default_factory=lambda: BusinessMetricsStatusRead(
            error_code="CAPABILITY_NOT_ALLOWED", state="not_authorized"
        )
    )
    captured_at: datetime
    metrics: list[MetricRead] = Field(default_factory=list, max_length=10_000)
    products: list[ProductRead] = Field(min_length=1, max_length=10_000)
    selected_store_id: str = Field(min_length=1, max_length=200)
    store_metrics: list[StoreMetricRead] = Field(default_factory=list, max_length=1_000)
    stores: list[StoreRead] = Field(min_length=1, max_length=1_000)

    @model_validator(mode="after")
    def validate_relations(self) -> "ReadSnapshot":
        if self.captured_at.utcoffset() is None:
            raise ValueError("capturedAt must include a timezone offset")
        store_ids = {store.id for store in self.stores}
        if self.selected_store_id not in store_ids:
            raise ValueError("selectedStoreId must reference a supplied store")
        if any(store.account_id != self.account.id for store in self.stores):
            raise ValueError("every store must reference the supplied account")
        if any(product.store_id not in store_ids for product in self.products):
            raise ValueError("every product must reference a supplied store")
        product_keys = {
            (product.store_id, product.platform_product_id) for product in self.products
        }
        if any(metric.store_id not in store_ids for metric in self.metrics):
            raise ValueError("every metric must reference a supplied store")
        if any(metric.store_id not in store_ids for metric in self.store_metrics):
            raise ValueError("every store metric must reference a supplied store")
        if any(
            (metric.store_id, metric.platform_product_id) not in product_keys
            for metric in self.metrics
        ):
            raise ValueError("every metric must reference a supplied product")
        return self


class CreatePeerSampleRequest(ApiModel):
    captured_at: datetime
    city: str | None = Field(default=None, max_length=80)
    distance_meters: int | None = Field(default=None, ge=0, le=1_000_000)
    price_kind: Literal["exact", "starting_from", "range", "unknown"] | None = None
    price_fen: int | None = Field(default=None, ge=0, le=1_000_000_000)
    price_max_fen: int | None = Field(default=None, ge=0, le=1_000_000_000)
    price_min_fen: int | None = Field(default=None, ge=0, le=1_000_000_000)
    price_unit: Literal["package", "per_person", "per_hour", "unknown"] | None = None
    product_id: str = Field(min_length=1, max_length=200)
    source_label: str = Field(min_length=1, max_length=120)
    source_published_at: datetime | None = None
    source_url: str = Field(min_length=8, max_length=2_000)
    store_name: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=20)
    title: str = Field(min_length=1, max_length=240)

    @model_validator(mode="after")
    def validate_price_shape(self) -> "CreatePeerSampleRequest":
        kind = self.price_kind
        if kind is None:
            kind = "exact" if self.price_fen is not None else "unknown"
            self.price_kind = kind
        if self.price_unit is None:
            self.price_unit = "package" if kind == "exact" else "unknown"
        if kind == "exact" and (
            self.price_fen is None
            or self.price_min_fen is not None
            or self.price_max_fen is not None
        ):
            raise ValueError("exact price requires priceFen only")
        if kind == "starting_from" and (
            self.price_min_fen is None
            or self.price_fen is not None
            or self.price_max_fen is not None
        ):
            raise ValueError("starting-from price requires priceMinFen only")
        if kind == "range" and (
            self.price_min_fen is None
            or self.price_max_fen is None
            or self.price_min_fen > self.price_max_fen
            or self.price_fen is not None
        ):
            raise ValueError("range price requires ordered min/max values")
        if kind == "unknown" and any(
            value is not None
            for value in (self.price_fen, self.price_min_fen, self.price_max_fen)
        ):
            raise ValueError("unknown price cannot include amounts")
        if (
            self.source_published_at is not None
            and self.source_published_at.utcoffset() is None
        ):
            raise ValueError("sourcePublishedAt must include a timezone offset")
        return self


class SavePeerGroupRequest(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    product_id: str = Field(min_length=1, max_length=200)
    sample_ids: list[str] = Field(min_length=2, max_length=5)


class GeneratePeerComparisonRequest(ApiModel):
    peer_group_id: str = Field(min_length=1, max_length=200)


OptimizationField = Literal[
    "cover", "title", "description", "tags", "price", "benefits"
]


class FieldChangeRequest(ApiModel):
    field: OptimizationField
    proposed_value: Any
    rationale: str = Field(max_length=1_000)
    source_evidence_ids: list[str] = Field(default_factory=list, max_length=100)


class OptimizationStrategyRequest(ApiModel):
    expected_direction: Literal["decrease", "increase", "maintain"] | None = None
    risk_note: str | None = Field(default=None, min_length=1, max_length=1_000)
    rollback_point: str | None = Field(default=None, min_length=1, max_length=1_000)
    stop_condition: str | None = Field(default=None, min_length=1, max_length=1_000)
    suggested_experiment_days: int | None = Field(default=None, ge=1, le=90)
    target_metric: Literal["gmv", "orders", "conversion_rate", "unit_price"] | None = (
        None
    )


class CreateOptimizationPlanRequest(ApiModel):
    cost_fen: int | None = Field(default=None, ge=0, le=1_000_000_000)
    diagnosis_ids: list[str] = Field(default_factory=list, max_length=100)
    fields: list[OptimizationField] = Field(min_length=1, max_length=6)
    min_margin_rate: float = Field(default=0.3, ge=0, lt=1)
    peer_group_id: str | None = Field(default=None, max_length=200)
    product_id: str = Field(min_length=1, max_length=200)
    strategy: OptimizationStrategyRequest | None = None

    @model_validator(mode="after")
    def validate_unique_fields(self) -> "CreateOptimizationPlanRequest":
        if len(self.fields) != len(set(self.fields)):
            raise ValueError("fields must be unique")
        return self


class UpdateOptimizationPlanRequest(ApiModel):
    changes: list[FieldChangeRequest] = Field(min_length=1, max_length=6)
    cost_fen: int | None = Field(default=None, ge=0, le=1_000_000_000)
    expected_updated_at: datetime
    min_margin_rate: float | None = Field(default=None, ge=0, lt=1)
    strategy: OptimizationStrategyRequest | None = None


class CreateGeneratedAssetTaskRequest(ApiModel):
    aspect_ratio: str = Field(min_length=1, max_length=20)
    count: int = Field(ge=1, le=10)
    credit_confirmed: bool
    model_ref: str = Field(default="5.0", min_length=1, max_length=30)
    plan_id: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=4_000)
    reference_asset_ids: list[str] = Field(default_factory=list, max_length=10)


class CreateImageProviderTaskRequest(ApiModel):
    aspect_ratio: Literal["1:1"] = "1:1"
    confirmed: bool
    count: int = Field(default=1, ge=1, le=4)
    model_ref: Literal["gemini-3.1-flash-lite-image"] = (
        "gemini-3.1-flash-lite-image"
    )
    plan_id: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=1, max_length=4_000)
    reference_asset_ids: list[str] = Field(default_factory=list, max_length=4)


class ImportOwnedAssetRequest(ApiModel):
    content_base64: str = Field(min_length=4, max_length=12_000_000)
    mime_type: Literal["image/jpeg", "image/png", "image/webp"]
    original_name: str = Field(min_length=1, max_length=255)


class ReviewOwnedAssetRequest(ApiModel):
    decision: Literal["approve", "reject"]


class ApprovalDecisionRequest(ApiModel):
    confirmed: bool = False
    decision: Literal["approve", "reject", "request_revision"]
    expected_plan_fingerprint: str = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=2_000)


class ScheduleApprovalRequest(ApiModel):
    confirmed: bool = False
    execute_at: datetime
    expected_plan_fingerprint: str = Field(min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=2_000)

    @model_validator(mode="after")
    def validate_timezone(self) -> "ScheduleApprovalRequest":
        if self.execute_at.tzinfo is None:
            raise ValueError("executeAt must include a timezone")
        return self


class CompleteScheduledExecutionRequest(ApiModel):
    error_code: str | None = Field(default=None, max_length=200)
    execution_id: str | None = Field(default=None, max_length=200)
    succeeded: bool


class CreateExecutionRequest(ApiModel):
    plan_id: str = Field(min_length=1, max_length=200)


class FieldExecutionResultRequest(ApiModel):
    error_code: str | None = Field(default=None, max_length=200)
    field: OptimizationField
    status: Literal["pending_review", "succeeded", "failed", "skipped", "unknown"]
    verified_at: datetime | None = None


class PlatformExecutionResultRequest(ApiModel):
    baseline_fingerprint: str = Field(min_length=1, max_length=200)
    execution_id: str = Field(min_length=1, max_length=200)
    field_results: list[FieldExecutionResultRequest] = Field(min_length=1, max_length=6)
    idempotency_key: str = Field(min_length=1, max_length=200)
    post_write_content: dict[str, Any] | None
    pre_write_content: dict[str, Any]


class VerifyExecutionRequest(ApiModel):
    authorization_token: str = Field(min_length=32, max_length=500)
    result: PlatformExecutionResultRequest


class ManualExecutionVerificationRequest(ApiModel):
    content: ProductContentRead
    platform_product_id: str = Field(min_length=1, max_length=200)


class AuthorizedChangeRequest(ApiModel):
    field: OptimizationField
    proposed_value: Any


class AuthorizeExecutionRequest(ApiModel):
    approval_id: str = Field(min_length=1, max_length=200)
    authorization_token: str = Field(min_length=32, max_length=500)
    baseline_fingerprint: str = Field(min_length=1, max_length=200)
    changes: list[AuthorizedChangeRequest] = Field(min_length=1, max_length=6)
    idempotency_key: str = Field(min_length=1, max_length=200)
    platform_product_id: str = Field(min_length=1, max_length=200)


class UpdatePatrolScheduleRequest(ApiModel):
    cron_expression: str = Field(min_length=3, max_length=120)
    enabled: bool
    timezone: str = Field(min_length=1, max_length=80)


class StartPatrolRequest(ApiModel):
    store_id: str = Field(min_length=1, max_length=200)


class StartExperimentRequest(ApiModel):
    plan_id: str = Field(min_length=1, max_length=200)


class ReviewExperimentRequest(ApiModel):
    decision: Literal["keep", "rerun", "rollback"]
    note: str = Field(min_length=1, max_length=2_000)


SENSITIVE_KEY_PARTS = (
    "authorization",
    "cookie",
    "documenthtml",
    "domsnapshot",
    "localstorage",
    "password",
    "sessionstorage",
    "token",
)


def _reject_sensitive_keys(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = re.sub(r"[^a-z]", "", str(key).lower())
            if any(part in normalized for part in SENSITIVE_KEY_PARTS):
                raise StoreBrainServiceError(
                    "INVALID_REQUEST",
                    "同步请求包含不允许的敏感字段。",
                    status=400,
                )
            _reject_sensitive_keys(item)
    elif isinstance(value, list):
        for item in value:
            _reject_sensitive_keys(item)


def _service() -> StoreBrainService:
    return StoreBrainService()


def _workspace_id(request: Request) -> str:
    scoped = getattr(request.state, "workspace_id", None)
    return scoped if isinstance(scoped, str) and scoped else "local-default"


def _problem(error: StoreBrainServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status,
        content={
            "code": error.code,
            "correlationId": None,
            "message": str(error),
            "retryable": error.retryable,
        },
    )


def _utc_iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _snapshot_payload(model: ReadSnapshot) -> dict[str, Any]:
    value = model.model_dump(by_alias=False, mode="json")
    value["captured_at"] = _utc_iso(model.captured_at)
    for dumped, metric in zip(value["metrics"], model.metrics, strict=True):
        dumped["range"] = {
            "from": _utc_iso(metric.range.from_),
            "timezone": metric.range.timezone,
            "to": _utc_iso(metric.range.to),
        }
    for dumped, metric in zip(value["store_metrics"], model.store_metrics, strict=True):
        dumped["range"] = {
            "from": _utc_iso(metric.range.from_),
            "timezone": metric.range.timezone,
            "to": _utc_iso(metric.range.to),
        }
    return value


@router.get("/health")
def get_health() -> dict[str, Any]:
    return _service().health()


@router.get("/connection")
def get_connection(request: Request) -> dict[str, Any]:
    return _service().connection(_workspace_id(request))


@router.get("/stores")
def list_stores(request: Request) -> list[dict[str, Any]]:
    return _service().list_stores(_workspace_id(request))


@router.put("/stores/{store_id}/select")
def select_store(store_id: str, request: Request):
    try:
        return _service().select_store(_workspace_id(request), store_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/sync-runs", status_code=201)
def create_sync_run(payload: CreateSyncRequest, request: Request):
    try:
        return _service().create_sync_run(
            _workspace_id(request),
            store_id=payload.store_id,
            range_from=_utc_iso(payload.range.from_),
            range_to=_utc_iso(payload.range.to),
            timezone=payload.range.timezone,
            resources=list(payload.resources),
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/sync-runs/{sync_run_id}")
def get_sync_run(sync_run_id: str, request: Request):
    try:
        return _service().get_sync_run(_workspace_id(request), sync_run_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/sync-runs/{sync_run_id}/ingest")
def ingest_sync_run(sync_run_id: str, payload: dict[str, Any], request: Request):
    try:
        _reject_sensitive_keys(payload)
        try:
            snapshot = ReadSnapshot.model_validate(payload)
        except ValidationError:
            raise StoreBrainServiceError(
                "INVALID_REQUEST", "只读同步数据格式不正确。", status=400
            ) from None
        return _service().ingest_snapshot(
            _workspace_id(request), sync_run_id, _snapshot_payload(snapshot)
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/products")
def list_products(
    request: Request,
    store_id: str = Query(alias="storeId", min_length=1, max_length=200),
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    query: str | None = Query(default=None, max_length=200),
    status: Literal["active", "inactive", "sold_out", "reviewing", "unknown"]
    | None = Query(default=None),
):
    return _service().list_products(
        _workspace_id(request),
        store_id=store_id,
        cursor=cursor,
        limit=limit,
        query=query,
        status=status,
    )


@router.get("/products/{product_id}")
def get_product(product_id: str, request: Request):
    try:
        return _service().get_product(_workspace_id(request), product_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/products/{product_id}/versions")
def list_product_versions(product_id: str, request: Request):
    return _service().list_product_versions(_workspace_id(request), product_id)


@router.get("/products/{product_id}/diagnosis")
def list_product_diagnoses(
    product_id: str,
    request: Request,
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
):
    return _service().list_diagnoses(
        _workspace_id(request), product_id, cursor=cursor, limit=limit
    )


@router.post("/products/{product_id}/diagnoses")
def regenerate_product_diagnoses(product_id: str, request: Request):
    try:
        return _service().regenerate_diagnoses(_workspace_id(request), product_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/evidence/{evidence_id}")
def get_evidence(evidence_id: str, request: Request):
    try:
        return _service().get_evidence(_workspace_id(request), evidence_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/overview")
def get_overview(
    request: Request,
    store_id: str = Query(alias="storeId", min_length=1, max_length=200),
    range_from: str = Query(alias="from", min_length=1, max_length=80),
    range_to: str = Query(alias="to", min_length=1, max_length=80),
    timezone: str = Query(default="Asia/Shanghai", min_length=1, max_length=80),
):
    try:
        parsed = TimeRange.model_validate({
            "from": range_from,
            "to": range_to,
            "timezone": timezone,
        })
        return _service().overview(
            _workspace_id(request),
            store_id=store_id,
            range_value={
                "from": _utc_iso(parsed.from_),
                "to": _utc_iso(parsed.to),
                "timezone": parsed.timezone,
            },
        )
    except ValidationError:
        return _problem(
            StoreBrainServiceError(
                "INVALID_REQUEST", "经营数据区间格式不正确。", status=400
            )
        )


@router.post("/peer-samples", status_code=201)
def create_peer_sample(payload: CreatePeerSampleRequest, request: Request):
    try:
        value = payload.model_dump(by_alias=False, mode="json")
        value["captured_at"] = payload.captured_at.isoformat().replace("+00:00", "Z")
        if payload.source_published_at is not None:
            value["source_published_at"] = (
                payload.source_published_at.isoformat().replace("+00:00", "Z")
            )
        return _service().create_peer_sample(_workspace_id(request), value)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/peer-samples")
def list_peer_samples(
    request: Request,
    product_id: str = Query(alias="productId", min_length=1, max_length=200),
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    city: str | None = Query(default=None, max_length=80),
    max_distance_meters: int | None = Query(
        default=None, alias="maxDistanceMeters", ge=0, le=1_000_000
    ),
    max_price_fen: int | None = Query(
        default=None, alias="maxPriceFen", ge=0, le=1_000_000_000
    ),
    min_price_fen: int | None = Query(
        default=None, alias="minPriceFen", ge=0, le=1_000_000_000
    ),
    query: str | None = Query(default=None, max_length=200),
):
    return _service().list_peer_samples(
        _workspace_id(request),
        product_id=product_id,
        cursor=cursor,
        limit=limit,
        city=city,
        max_distance_meters=max_distance_meters,
        max_price_fen=max_price_fen,
        min_price_fen=min_price_fen,
        query=query,
    )


@router.post("/peer-groups", status_code=201)
def save_peer_group(payload: SavePeerGroupRequest, request: Request):
    try:
        return _service().save_peer_group(
            _workspace_id(request),
            product_id=payload.product_id,
            name=payload.name,
            sample_ids=list(payload.sample_ids),
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/analysis/generate")
def generate_peer_comparison(payload: GeneratePeerComparisonRequest, request: Request):
    try:
        return _service().generate_peer_comparison(
            _workspace_id(request), payload.peer_group_id
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/plans", status_code=201)
def create_optimization_plan(payload: CreateOptimizationPlanRequest, request: Request):
    try:
        return _service().create_optimization_plan(
            _workspace_id(request),
            product_id=payload.product_id,
            fields=list(payload.fields),
            diagnosis_ids=list(payload.diagnosis_ids),
            peer_group_id=payload.peer_group_id,
            cost_fen=payload.cost_fen,
            min_margin_rate=payload.min_margin_rate,
            strategy=(
                payload.strategy.model_dump(exclude_none=True)
                if payload.strategy
                else {}
            ),
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/plans/{plan_id}")
def get_optimization_plan(plan_id: str, request: Request):
    try:
        return _service().get_optimization_plan(_workspace_id(request), plan_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.patch("/plans/{plan_id}")
def update_optimization_plan(
    plan_id: str, payload: UpdateOptimizationPlanRequest, request: Request
):
    try:
        changes = payload.model_dump(by_alias=False, mode="json")["changes"]
        expected_updated_at = payload.expected_updated_at.isoformat().replace(
            "+00:00", "Z"
        )
        return _service().update_optimization_plan(
            _workspace_id(request),
            plan_id,
            changes=changes,
            expected_updated_at=expected_updated_at,
            cost_fen=payload.cost_fen,
            min_margin_rate=payload.min_margin_rate,
            cost_supplied="cost_fen" in payload.model_fields_set,
            strategy=(
                payload.strategy.model_dump(exclude_none=True)
                if payload.strategy
                else None
            ),
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/plans/{plan_id}/validate")
def validate_optimization_plan(plan_id: str, request: Request):
    try:
        return _service().validate_optimization_plan(_workspace_id(request), plan_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/assets/dreamina", status_code=201)
def create_generated_asset_task(
    payload: CreateGeneratedAssetTaskRequest, request: Request
):
    try:
        return _service().create_generated_asset_task(
            _workspace_id(request),
            plan_id=payload.plan_id,
            prompt=payload.prompt,
            model_ref=payload.model_ref,
            aspect_ratio=payload.aspect_ratio,
            count=payload.count,
            credit_confirmed=payload.credit_confirmed,
            reference_asset_ids=payload.reference_asset_ids,
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/assets/generated", status_code=201)
def create_image_provider_task(
    payload: CreateImageProviderTaskRequest, request: Request
):
    try:
        return _service().create_generated_asset_task(
            _workspace_id(request),
            plan_id=payload.plan_id,
            prompt=payload.prompt,
            model_ref=payload.model_ref,
            aspect_ratio=payload.aspect_ratio,
            count=payload.count,
            credit_confirmed=payload.confirmed,
            reference_asset_ids=payload.reference_asset_ids,
            provider="yunwu",
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/assets/dreamina/{task_id}")
def get_generated_asset_task(task_id: str, request: Request):
    try:
        return _service().get_generated_asset_task(_workspace_id(request), task_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/assets/generated/{task_id}")
def get_image_provider_task(task_id: str, request: Request):
    try:
        return _service().get_generated_asset_task(_workspace_id(request), task_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/assets/dreamina/{task_id}/outputs/{asset_id}")
def get_generated_asset_output(task_id: str, asset_id: str, request: Request):
    try:
        return _service().get_generated_asset_output(
            _workspace_id(request), task_id, asset_id
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/assets/generated/{task_id}/outputs/{asset_id}")
def get_image_provider_output(task_id: str, asset_id: str, request: Request):
    try:
        return _service().get_generated_asset_output(
            _workspace_id(request), task_id, asset_id
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/assets/owned", status_code=201)
def import_owned_asset(payload: ImportOwnedAssetRequest, request: Request):
    try:
        return _service().import_owned_asset(
            _workspace_id(request),
            original_name=payload.original_name,
            mime_type=payload.mime_type,
            content_base64=payload.content_base64,
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/assets/owned")
def list_owned_assets(
    request: Request,
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
):
    return _service().list_owned_assets(
        _workspace_id(request), cursor=cursor, limit=limit
    )


@router.post("/assets/owned/{asset_id}/decision")
def review_owned_asset(
    asset_id: str, payload: ReviewOwnedAssetRequest, request: Request
):
    try:
        return _service().review_owned_asset(
            _workspace_id(request), asset_id, decision=payload.decision
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/plans/{plan_id}/submit", status_code=201)
def submit_optimization_plan(plan_id: str, request: Request):
    try:
        return _service().submit_optimization_plan(_workspace_id(request), plan_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/approvals")
def list_approvals(
    request: Request,
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
):
    return _service().list_approvals(_workspace_id(request), cursor=cursor, limit=limit)


@router.get("/approvals/{approval_id}")
def get_approval(approval_id: str, request: Request):
    try:
        return _service().get_approval(_workspace_id(request), approval_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/approvals/{approval_id}/decision")
def decide_approval(
    approval_id: str, payload: ApprovalDecisionRequest, request: Request
):
    try:
        return _service().decide_approval(
            _workspace_id(request),
            approval_id,
            decision=payload.decision,
            expected_plan_fingerprint=payload.expected_plan_fingerprint,
            confirmed=payload.confirmed,
            note=payload.note,
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/approvals/{approval_id}/schedule", status_code=201)
def schedule_approval(
    approval_id: str, payload: ScheduleApprovalRequest, request: Request
):
    try:
        return _service().schedule_approval(
            _workspace_id(request),
            approval_id,
            execute_at=payload.execute_at.isoformat(),
            expected_plan_fingerprint=payload.expected_plan_fingerprint,
            confirmed=payload.confirmed,
            note=payload.note,
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/scheduled-executions")
def list_scheduled_executions(
    request: Request,
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
):
    return _service().list_scheduled_executions(
        _workspace_id(request), cursor=cursor, limit=limit
    )


@router.post("/scheduled-executions/claim")
def claim_scheduled_execution(request: Request):
    try:
        return _service().claim_due_scheduled_execution(_workspace_id(request))
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/scheduled-executions/{scheduled_id}/complete")
def complete_scheduled_execution(
    scheduled_id: str,
    payload: CompleteScheduledExecutionRequest,
    request: Request,
):
    try:
        return _service().complete_scheduled_execution(
            _workspace_id(request),
            scheduled_id,
            succeeded=payload.succeeded,
            execution_id=payload.execution_id,
            error_code=payload.error_code,
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/executions", status_code=201)
def create_execution(payload: CreateExecutionRequest, request: Request):
    try:
        return _service().prepare_plan_execution(
            _workspace_id(request), payload.plan_id
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/executions/{execution_id}")
def get_execution(execution_id: str, request: Request):
    try:
        return _service().get_plan_execution(_workspace_id(request), execution_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/executions/{execution_id}/authorize")
def authorize_execution(
    execution_id: str, payload: AuthorizeExecutionRequest, request: Request
):
    try:
        return _service().authorize_plan_execution(
            _workspace_id(request),
            execution_id,
            authorization_token=payload.authorization_token,
            approval_id=payload.approval_id,
            baseline_fingerprint=payload.baseline_fingerprint,
            idempotency_key=payload.idempotency_key,
            platform_product_id=payload.platform_product_id,
            changes=payload.model_dump(by_alias=False)["changes"],
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/executions/{execution_id}/verify")
def verify_execution(
    execution_id: str, payload: VerifyExecutionRequest, request: Request
):
    try:
        result = payload.result.model_dump(by_alias=False, mode="json")
        for item in result["field_results"]:
            if item["verified_at"]:
                item["verified_at"] = item["verified_at"].replace("+00:00", "Z")
        return _service().verify_plan_execution(
            _workspace_id(request),
            execution_id,
            authorization_token=payload.authorization_token,
            result=result,
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/executions/{execution_id}/rollback", status_code=201)
def create_rollback(execution_id: str, request: Request):
    try:
        return _service().create_rollback_plan(_workspace_id(request), execution_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/executions/{execution_id}/retry", status_code=201)
def create_retry(execution_id: str, request: Request):
    try:
        return _service().create_retry_plan(_workspace_id(request), execution_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/executions/{execution_id}/manual-verify")
def verify_manual_execution(
    execution_id: str,
    payload: ManualExecutionVerificationRequest,
    request: Request,
):
    try:
        value = payload.content.model_dump(by_alias=False)
        content = {
            "benefits": value["benefits"],
            "coverImageUrl": value["cover_image_url"],
            "description": value["description"],
            "priceFen": value["price_fen"],
            "tags": value["tags"],
            "title": value["title"],
        }
        return _service().verify_manual_execution(
            _workspace_id(request),
            execution_id,
            platform_product_id=payload.platform_product_id,
            content=content,
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/executions/{execution_id}/review-verify")
def verify_platform_review_execution(
    execution_id: str,
    payload: ManualExecutionVerificationRequest,
    request: Request,
):
    try:
        value = payload.content.model_dump(by_alias=False)
        content = {
            "benefits": value["benefits"],
            "coverImageUrl": value["cover_image_url"],
            "description": value["description"],
            "priceFen": value["price_fen"],
            "tags": value["tags"],
            "title": value["title"],
        }
        return _service().verify_platform_review_execution(
            _workspace_id(request),
            execution_id,
            platform_product_id=payload.platform_product_id,
            content=content,
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/schedules/{store_id}")
def get_patrol_schedule(store_id: str, request: Request):
    return _service().get_patrol_schedule(_workspace_id(request), store_id)


@router.put("/schedules/{store_id}")
def update_patrol_schedule(
    store_id: str, payload: UpdatePatrolScheduleRequest, request: Request
):
    try:
        return _service().update_patrol_schedule(
            _workspace_id(request),
            store_id,
            cron_expression=payload.cron_expression,
            timezone=payload.timezone,
            enabled=payload.enabled,
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.delete("/schedules/{store_id}")
def delete_patrol_schedule(store_id: str, request: Request):
    try:
        return _service().delete_patrol_schedule(_workspace_id(request), store_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/runs", status_code=201)
def start_patrol(payload: StartPatrolRequest, request: Request):
    try:
        return _service().start_patrol(_workspace_id(request), payload.store_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/runs")
def list_patrol_runs(
    request: Request,
    schedule_id: str = Query(alias="scheduleId", min_length=1, max_length=200),
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
):
    return _service().list_patrol_runs(
        _workspace_id(request),
        schedule_id,
        cursor=cursor,
        limit=limit,
    )


@router.get("/reports/{run_id}")
def get_patrol_report(run_id: str, request: Request):
    try:
        return _service().get_patrol_report(_workspace_id(request), run_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.post("/experiments", status_code=201)
def start_experiment(payload: StartExperimentRequest, request: Request):
    try:
        return _service().start_experiment(_workspace_id(request), payload.plan_id)
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/experiments")
def list_experiments(
    request: Request,
    product_id: str = Query(alias="productId", min_length=1, max_length=200),
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
):
    return _service().list_experiments(
        _workspace_id(request),
        product_id,
        cursor=cursor,
        limit=limit,
    )


@router.post("/experiments/{experiment_id}/complete")
def complete_experiment(
    experiment_id: str, payload: ReviewExperimentRequest, request: Request
):
    try:
        return _service().complete_experiment(
            _workspace_id(request),
            experiment_id,
            decision=payload.decision,
            note=payload.note,
        )
    except StoreBrainServiceError as error:
        return _problem(error)


@router.get("/audit-events")
def list_audit_events(
    request: Request,
    cursor: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    entity_id: str | None = Query(default=None, alias="entityId", max_length=200),
    entity_type: str | None = Query(default=None, alias="entityType", max_length=120),
    outcome: str | None = Query(default=None, max_length=40),
):
    return _service().list_audit_events(
        _workspace_id(request),
        cursor=cursor,
        limit=limit,
        entity_id=entity_id,
        entity_type=entity_type,
        outcome=outcome,
    )
