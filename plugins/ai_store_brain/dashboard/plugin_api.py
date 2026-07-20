"""Authenticated dashboard API for AI Store Brain.

Mounted at ``/api/plugins/ai-store-brain`` by the dashboard plugin loader.
The ingest endpoint accepts only the structured output of the compiled
Electron adapter; credential-shaped keys are rejected before validation.
"""

from __future__ import annotations

import re
from datetime import datetime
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
        if self.to < self.from_:
            raise ValueError("range.to must not precede range.from")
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
    product_id: str = Field(min_length=1, max_length=200)
    range: TimeRange
    refunds: int | None = Field(default=None, ge=0)
    unit_price_fen: int | None = Field(default=None, ge=0)
    visitors: int | None = Field(default=None, ge=0)


class ReadSnapshot(ApiModel):
    account: AccountRead
    captured_at: datetime
    metrics: list[MetricRead] = Field(default_factory=list, max_length=10_000)
    products: list[ProductRead] = Field(min_length=1, max_length=10_000)
    selected_store_id: str = Field(min_length=1, max_length=200)
    stores: list[StoreRead] = Field(min_length=1, max_length=1_000)

    @model_validator(mode="after")
    def validate_relations(self) -> "ReadSnapshot":
        store_ids = {store.id for store in self.stores}
        if self.selected_store_id not in store_ids:
            raise ValueError("selectedStoreId must reference a supplied store")
        if any(store.account_id != self.account.id for store in self.stores):
            raise ValueError("every store must reference the supplied account")
        if any(product.store_id not in store_ids for product in self.products):
            raise ValueError("every product must reference a supplied store")
        return self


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


def _snapshot_payload(model: ReadSnapshot) -> dict[str, Any]:
    value = model.model_dump(by_alias=False, mode="json")
    value["captured_at"] = model.captured_at.isoformat().replace("+00:00", "Z")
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
            range_from=payload.range.from_.isoformat(),
            range_to=payload.range.to.isoformat(),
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
    status: str | None = Query(default=None, max_length=40),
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


@router.get("/overview")
def get_overview(
    request: Request,
    store_id: str = Query(alias="storeId", min_length=1, max_length=200),
    range_from: str = Query(alias="from", min_length=1, max_length=80),
    range_to: str = Query(alias="to", min_length=1, max_length=80),
    timezone: str = Query(default="Asia/Shanghai", min_length=1, max_length=80),
):
    return _service().overview(
        _workspace_id(request),
        store_id=store_id,
        range_value={"from": range_from, "to": range_to, "timezone": timezone},
    )
