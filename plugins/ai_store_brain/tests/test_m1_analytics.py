from __future__ import annotations

from fastapi.testclient import TestClient

from .test_m0_api import client, create_sync, snapshot_payload


def snapshot_with_metric(
    *,
    range_from: str = "2026-07-13T00:00:00Z",
    range_to: str = "2026-07-20T00:00:00Z",
    gmv_fen: int = 17_600,
    orders: int = 2,
) -> dict:
    payload = snapshot_payload()
    payload["metrics"] = [
        {
            "conversionRate": orders / 10,
            "grossMerchandiseValueFen": gmv_fen,
            "impressions": 100,
            "orders": orders,
            "platformProductId": "product-platform-1",
            "range": {
                "from": range_from,
                "to": range_to,
                "timezone": "Asia/Shanghai",
            },
            "refunds": 0,
            "storeId": "store-1",
            "unitPriceFen": round(gmv_fen / orders) if orders else None,
            "visitors": 10,
        }
    ]
    return payload


def snapshot_with_store_metric() -> dict:
    payload = snapshot_payload()
    payload["businessMetricsStatus"] = {"errorCode": None, "state": "available"}
    payload["storeMetrics"] = [
        {
            "grossMerchandiseValueChangeRate": 0.6038,
            "grossMerchandiseValueFen": 83_780,
            "orders": 11,
            "ordersChangeRate": -0.2667,
            "platformUpdatedLabel": "体验数据 16:23 更新",
            "range": {
                "from": "2026-07-13T00:00:00Z",
                "to": "2026-07-20T00:00:00Z",
                "timezone": "Asia/Shanghai",
            },
            "refundAmountChangeRate": 40.9681,
            "refundAmountFen": 78_900,
            "sourceRangeLabel": "last_7_days",
            "storeId": "store-1",
            "verifiedAmountChangeRate": -0.9193,
            "verifiedAmountFen": 1_880,
            "verifiedOrders": 1,
            "verifiedOrdersChangeRate": -0.8333,
            "visitors": None,
        }
    ]
    return payload


def ingest(client: TestClient, payload: dict, *, include_metrics: bool = True) -> dict:
    run = create_sync(client, include_metrics=include_metrics)
    response = client.post(
        f"/api/plugins/ai-store-brain/sync-runs/{run['id']}/ingest",
        json=payload,
    )
    assert response.status_code == 200
    return response.json()


def test_authorized_metrics_keep_their_range_and_drive_explainable_kpis(
    client: TestClient,
) -> None:
    ingest(
        client,
        snapshot_with_metric(
            range_from="2026-07-06T00:00:00Z",
            range_to="2026-07-13T00:00:00Z",
            gmv_fen=8_800,
            orders=1,
        ),
    )
    result = ingest(client, snapshot_with_metric())

    assert result["status"] == "succeeded"
    connection = client.get("/api/plugins/ai-store-brain/connection").json()
    assert connection["capabilities"]["canReadBusinessMetrics"] is True

    products = client.get(
        "/api/plugins/ai-store-brain/products", params={"storeId": "store-1"}
    ).json()
    product = products["items"][0]
    assert product["metrics"]["grossMerchandiseValueFen"] == 17_600
    assert product["metrics"]["orders"] == 2
    assert product["metrics"]["range"]["from"] == "2026-07-13T00:00:00Z"

    overview = client.get(
        "/api/plugins/ai-store-brain/overview",
        params={
            "storeId": "store-1",
            "from": "2026-07-13T00:00:00Z",
            "to": "2026-07-20T00:00:00Z",
        },
    ).json()
    assert overview["grossMerchandiseValueFen"]["value"] == 17_600
    assert overview["grossMerchandiseValueFen"]["changeRate"] == 1.0
    assert overview["orders"]["value"] == 2
    assert overview["unitPriceFen"]["value"] == 8_800
    assert overview["visitors"]["value"] == 10
    assert overview["conversionRate"]["value"] == 0.2
    assert overview["conversionRate"]["changeRate"] == 1.0
    assert len(overview["orders"]["evidenceIds"]) == 1


def test_store_aggregate_metrics_drive_complete_platform_kpis(
    client: TestClient,
) -> None:
    result = ingest(client, snapshot_with_store_metric())

    assert result["status"] == "succeeded"
    connection = client.get("/api/plugins/ai-store-brain/connection").json()
    assert connection["capabilities"]["canReadBusinessMetrics"] is True

    overview = client.get(
        "/api/plugins/ai-store-brain/overview",
        params={
            "storeId": "store-1",
            "from": "2026-07-13T00:00:00Z",
            "to": "2026-07-20T00:00:00Z",
        },
    ).json()

    assert overview["grossMerchandiseValueFen"] == {
        "changeRate": 0.6038,
        "completeness": "complete",
        "evidenceIds": overview["grossMerchandiseValueFen"]["evidenceIds"],
        "value": 83_780,
    }
    assert len(overview["grossMerchandiseValueFen"]["evidenceIds"]) == 1
    assert overview["orders"]["value"] == 11
    assert overview["orders"]["changeRate"] == -0.2667
    assert overview["unitPriceFen"]["value"] == 7_616
    assert overview["verifiedAmountFen"]["value"] == 1_880
    assert overview["verifiedOrders"]["value"] == 1
    assert overview["refundAmountFen"]["value"] == 78_900
    assert overview["refundAmountFen"]["changeRate"] == 40.9681
    assert overview["visitors"]["value"] is None

    millisecond_query = client.get(
        "/api/plugins/ai-store-brain/overview",
        params={
            "storeId": "store-1",
            "from": "2026-07-13T00:00:00.000Z",
            "to": "2026-07-20T00:00:00.000Z",
        },
    ).json()
    assert millisecond_query["grossMerchandiseValueFen"]["value"] == 83_780

    broader_query = client.get(
        "/api/plugins/ai-store-brain/overview",
        params={
            "storeId": "store-1",
            "from": "2026-07-06T00:00:00Z",
            "to": "2026-07-20T00:00:00Z",
        },
    ).json()
    assert broader_query["grossMerchandiseValueFen"]["value"] is None


def test_diagnosis_is_deterministic_and_calls_out_missing_metric_authorization(
    client: TestClient,
) -> None:
    ingest(client, snapshot_payload(), include_metrics=False)
    product = client.get(
        "/api/plugins/ai-store-brain/products", params={"storeId": "store-1"}
    ).json()["items"][0]

    response = client.post(
        f"/api/plugins/ai-store-brain/products/{product['id']}/diagnoses"
    )

    assert response.status_code == 200
    diagnoses = response.json()["items"]
    assert diagnoses == sorted(
        diagnoses, key=lambda item: item["opportunityScore"], reverse=True
    )
    assert {item["dimension"] for item in diagnoses} >= {
        "cover",
        "description",
        "funnel",
        "tags",
    }
    funnel = next(item for item in diagnoses if item["dimension"] == "funnel")
    assert "尚未授权" in funnel["rationale"]
    assert funnel["evidence"]

    listed = client.get(
        f"/api/plugins/ai-store-brain/products/{product['id']}/diagnosis"
    ).json()
    assert listed == response.json()

    versions = client.get(
        f"/api/plugins/ai-store-brain/products/{product['id']}/versions"
    ).json()
    assert len(versions) == 1
    assert versions[0]["content"] == {
        "benefits": [],
        "coverImageUrl": None,
        "description": "下午功夫茶",
        "priceFen": 8800,
        "tags": [],
        "title": "双人下午茶",
    }
    assert "price_fen" not in versions[0]["content"]

    evidence = client.get(
        f"/api/plugins/ai-store-brain/evidence/{funnel['evidence'][0]['id']}"
    )
    assert evidence.status_code == 200
    assert evidence.json()["source"] == "douyin_life"
