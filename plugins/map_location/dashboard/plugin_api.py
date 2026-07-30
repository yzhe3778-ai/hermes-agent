"""Authenticated dashboard API for the map location workspace."""

from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from plugins.map_location.domain.service import (
    MapLocationService,
    MapLocationServiceError,
)
from plugins.map_location.dashboard.baidu_proxy import proxy_baidu_jsapi


router = APIRouter()
_SERVICE = MapLocationService()


def _to_camel(value: str) -> str:
    return re.sub(r"_([a-z])", lambda match: match.group(1).upper(), value)


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=_to_camel, populate_by_name=True, extra="forbid"
    )


class BudgetInput(ApiModel):
    monthly_rent: float | None = Field(default=None, ge=0, le=100_000_000)
    deposit_months: int = Field(default=2, ge=0, le=24)
    prepaid_rent_months: int = Field(default=1, ge=0, le=24)
    fit_out_cost: float | None = Field(default=None, ge=0, le=1_000_000_000)
    equipment_cost: float | None = Field(default=None, ge=0, le=1_000_000_000)
    transfer_fee: float = Field(default=0, ge=0, le=1_000_000_000)
    licence_and_service_cost: float = Field(default=0, ge=0, le=1_000_000_000)
    initial_inventory_cost: float = Field(default=0, ge=0, le=1_000_000_000)
    opening_marketing_cost: float = Field(default=0, ge=0, le=1_000_000_000)
    working_capital: float = Field(default=0, ge=0, le=1_000_000_000)
    monthly_staff_cost: float | None = Field(default=None, ge=0, le=100_000_000)
    monthly_other_fixed_cost: float = Field(default=0, ge=0, le=100_000_000)
    gross_margin_rate: float | None = Field(default=None, gt=0, le=1)
    operating_days_per_month: int = Field(default=30, ge=1, le=31)
    unit_price: float | None = Field(default=None, gt=0, le=1_000_000)


class CreateScanRequest(ApiModel):
    address: str | None = Field(default=None, min_length=4, max_length=128)
    city: str | None = Field(default=None, min_length=2, max_length=40)
    business_type: Literal["tea_drink", "light_meal"]
    budget: BudgetInput | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def normalize_text(self) -> "CreateScanRequest":
        if self.address is not None:
            self.address = self.address.strip()
        if self.city is not None:
            self.city = self.city.strip()
        has_address = bool(self.address)
        has_latitude = self.latitude is not None
        has_longitude = self.longitude is not None
        if not has_address and not (has_latitude and has_longitude):
            raise ValueError("地址或完整经纬度至少提供一种。")
        if has_latitude != has_longitude:
            raise ValueError("纬度和经度必须同时提供。")
        return self


def _problem(exc: MapLocationServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content={
            "code": exc.code,
            "message": exc.message,
            "retryable": exc.retryable,
        },
    )


@router.get("/health")
def get_health() -> dict[str, Any]:
    return _SERVICE.health()


@router.post("/site-scans", status_code=201, response_model=None)
def create_site_scan(body: CreateScanRequest) -> dict[str, Any] | JSONResponse:
    try:
        return _SERVICE.create_scan(
            address=body.address,
            city=body.city,
            business_type=body.business_type,
            budget=body.budget.model_dump(by_alias=True)
            if body.budget is not None
            else None,
            latitude=body.latitude,
            longitude=body.longitude,
        )
    except MapLocationServiceError as exc:
        return _problem(exc)


@router.api_route(
    "/_BMapService/{path:path}", methods=["GET", "HEAD"], response_model=None
)
async def get_baidu_jsapi_resource(request: Request, path: str):
    return await proxy_baidu_jsapi(request, path)


@router.get("/site-scans/{scan_id}", response_model=None)
def get_site_scan(scan_id: str) -> dict[str, Any] | JSONResponse:
    try:
        return _SERVICE.get_scan(scan_id)
    except MapLocationServiceError as exc:
        return _problem(exc)
