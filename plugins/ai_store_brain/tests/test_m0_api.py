from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from plugins.ai_store_brain.dashboard.plugin_api import router


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    app = FastAPI()
    app.include_router(router, prefix="/api/plugins/ai-store-brain")
    return TestClient(app)


def snapshot_payload() -> dict:
    return {
        "account": {
            "displayName": "测试门店",
            "id": "account-1",
            "maskedIdentity": None,
        },
        "capturedAt": "2026-07-20T00:00:00Z",
        "metrics": [],
        "products": [
            {
                "content": {
                    "benefits": [],
                    "coverImageUrl": None,
                    "description": "下午功夫茶",
                    "priceFen": 8800,
                    "tags": [],
                    "title": "双人下午茶",
                },
                "platformDisplayedSales": 32,
                "platformProductId": "product-platform-1",
                "status": "active",
                "storeId": "store-1",
            }
        ],
        "selectedStoreId": "store-1",
        "stores": [
            {
                "accountId": "account-1",
                "city": "杭州",
                "id": "store-1",
                "name": "测试门店",
                "status": "active",
            }
        ],
    }


def create_sync(client: TestClient, *, include_metrics: bool = True) -> dict:
    resources = ["account", "stores", "products"]
    if include_metrics:
        resources.append("business_metrics")
    response = client.post(
        "/api/plugins/ai-store-brain/sync-runs",
        json={
            "range": {
                "from": "2026-07-13T00:00:00Z",
                "to": "2026-07-20T00:00:00Z",
                "timezone": "Asia/Shanghai",
            },
            "resources": resources,
            "storeId": "store-1",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_health_initializes_an_isolated_database_without_credentials(
    client: TestClient,
) -> None:
    response = client.get("/api/plugins/ai-store-brain/health")

    assert response.status_code == 200
    assert response.json()["database"] == "ready"
    database = Path(os.environ["HERMES_HOME"]) / "ai-store-brain" / "ai_store_brain.db"
    assert database.exists()
    assert not (Path(os.environ["HERMES_HOME"]) / "state.db").exists()
    assert "cookie" not in response.text.lower()
    assert "token" not in response.text.lower()


def test_first_sync_is_partial_when_business_metrics_are_not_authorized(
    client: TestClient,
) -> None:
    sync_run = create_sync(client)
    response = client.post(
        f"/api/plugins/ai-store-brain/sync-runs/{sync_run['id']}/ingest",
        json=snapshot_payload(),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "partial"
    metrics = next(
        resource
        for resource in result["resources"]
        if resource["resource"] == "business_metrics"
    )
    assert metrics["status"] == "skipped"
    assert metrics["errorCode"] == "CAPABILITY_NOT_ALLOWED"

    connection = client.get("/api/plugins/ai-store-brain/connection").json()
    assert connection["state"] == "connected"
    assert connection["selectedStore"]["name"] == "测试门店"
    assert connection["capabilities"]["canReadProducts"] is True
    assert connection["capabilities"]["canReadBusinessMetrics"] is False

    products = client.get(
        "/api/plugins/ai-store-brain/products",
        params={"storeId": "store-1"},
    ).json()
    assert len(products["items"]) == 1
    assert products["items"][0]["content"]["title"] == "双人下午茶"
    assert products["items"][0]["platformDisplayedSales"] == 32
    assert products["items"][0]["metrics"]["orders"] is None


def test_sync_distinguishes_platform_read_failure_from_missing_authorization(
    client: TestClient,
) -> None:
    sync_run = create_sync(client)
    payload = snapshot_payload()
    payload["businessMetricsStatus"] = {
        "errorCode": "PLATFORM_READ_FAILED",
        "state": "unavailable",
    }

    response = client.post(
        f"/api/plugins/ai-store-brain/sync-runs/{sync_run['id']}/ingest",
        json=payload,
    )

    assert response.status_code == 200
    metrics = next(
        resource
        for resource in response.json()["resources"]
        if resource["resource"] == "business_metrics"
    )
    assert metrics["status"] == "failed"
    assert metrics["errorCode"] == "PLATFORM_READ_FAILED"


def test_snapshot_ingestion_is_idempotent(client: TestClient) -> None:
    sync_run = create_sync(client, include_metrics=False)
    url = f"/api/plugins/ai-store-brain/sync-runs/{sync_run['id']}/ingest"

    first = client.post(url, json=snapshot_payload())
    second = client.post(url, json=snapshot_payload())

    assert first.status_code == 200
    assert first.json()["status"] == "succeeded"
    assert second.status_code == 200
    assert second.json() == first.json()
    products = client.get(
        "/api/plugins/ai-store-brain/products", params={"storeId": "store-1"}
    ).json()
    assert len(products["items"]) == 1


def test_ingest_rejects_sensitive_keys_without_echoing_values(
    client: TestClient,
) -> None:
    sync_run = create_sync(client, include_metrics=False)
    payload = snapshot_payload()
    payload["cookie"] = "session=do-not-echo"

    response = client.post(
        f"/api/plugins/ai-store-brain/sync-runs/{sync_run['id']}/ingest",
        json=payload,
    )

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
    assert "do-not-echo" not in response.text


def test_overview_marks_unavailable_metrics_instead_of_fabricating_values(
    client: TestClient,
) -> None:
    sync_run = create_sync(client, include_metrics=False)
    client.post(
        f"/api/plugins/ai-store-brain/sync-runs/{sync_run['id']}/ingest",
        json=snapshot_payload(),
    )

    overview = client.get(
        "/api/plugins/ai-store-brain/overview",
        params={
            "storeId": "store-1",
            "from": "2026-07-13T00:00:00Z",
            "to": "2026-07-20T00:00:00Z",
        },
    ).json()

    assert overview["orders"]["value"] is None
    assert overview["orders"]["completeness"] == "unavailable"
    assert overview["grossMerchandiseValueFen"]["value"] is None


def test_store_selection_keeps_products_isolated_and_rejects_invalid_filters(
    client: TestClient,
) -> None:
    sync_run = create_sync(client, include_metrics=False)
    payload = snapshot_payload()
    payload["stores"].append({
        "accountId": "account-1",
        "city": "成都",
        "id": "store-2",
        "name": "测试二店",
        "status": "active",
    })
    payload["products"].append({
        "content": {
            "benefits": [],
            "coverImageUrl": None,
            "description": "二店专属",
            "priceFen": 12800,
            "tags": [],
            "title": "二店双人茶位",
        },
        "platformDisplayedSales": 8,
        "platformProductId": "product-platform-2",
        "status": "active",
        "storeId": "store-2",
    })
    ingested = client.post(
        f"/api/plugins/ai-store-brain/sync-runs/{sync_run['id']}/ingest",
        json=payload,
    )
    assert ingested.status_code == 200

    stores = client.get("/api/plugins/ai-store-brain/stores").json()
    assert {store["id"] for store in stores} == {"store-1", "store-2"}

    selected = client.put("/api/plugins/ai-store-brain/stores/store-2/select")
    assert selected.status_code == 200
    assert selected.json()["selectedStore"]["id"] == "store-2"

    store_one = client.get(
        "/api/plugins/ai-store-brain/products", params={"storeId": "store-1"}
    ).json()["items"]
    store_two = client.get(
        "/api/plugins/ai-store-brain/products", params={"storeId": "store-2"}
    ).json()["items"]
    assert [item["platformProductId"] for item in store_one] == ["product-platform-1"]
    assert [item["platformProductId"] for item in store_two] == ["product-platform-2"]

    invalid_status = client.get(
        "/api/plugins/ai-store-brain/products",
        params={"storeId": "store-2", "status": "deleted"},
    )
    assert invalid_status.status_code == 422
    invalid_limit = client.get(
        "/api/plugins/ai-store-brain/products",
        params={"storeId": "store-2", "limit": 101},
    )
    assert invalid_limit.status_code == 422
