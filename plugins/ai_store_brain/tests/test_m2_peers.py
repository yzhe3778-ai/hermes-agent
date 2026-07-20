from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from plugins.ai_store_brain.cli import _load_peer_import_file
from plugins.ai_store_brain.domain.service import StoreBrainServiceError

from .test_m0_api import client, create_sync, snapshot_payload


def seed_product(client: TestClient) -> str:
    run = create_sync(client, include_metrics=False)
    response = client.post(
        f"/api/plugins/ai-store-brain/sync-runs/{run['id']}/ingest",
        json=snapshot_payload(),
    )
    assert response.status_code == 200
    return client.get(
        "/api/plugins/ai-store-brain/products", params={"storeId": "store-1"}
    ).json()["items"][0]["id"]


def create_sample(
    client: TestClient, product_id: str, index: int, *, price_fen: int
) -> dict:
    response = client.post(
        "/api/plugins/ai-store-brain/peer-samples",
        json={
            "capturedAt": "2026-07-20T00:00:00Z",
            "city": "杭州",
            "distanceMeters": 800 + index * 100,
            "priceKind": "exact",
            "priceFen": price_fen,
            "priceUnit": "package",
            "productId": product_id,
            "sourceLabel": "公开商品页",
            "sourceUrl": f"https://example.com/public-product-{index}",
            "storeName": f"同行门店 {index}",
            "summary": f"这是仅用于结构比较的公开摘要 {index}，不得在分析结果中逐字复制。",
            "tags": ["下午茶", "双人"],
            "title": f"同行双人下午茶套餐 {index}",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_peer_group_requires_two_to_five_public_samples_and_synthesizes_gaps(
    client: TestClient,
) -> None:
    product_id = seed_product(client)
    first = create_sample(client, product_id, 1, price_fen=7_800)
    second = create_sample(client, product_id, 2, price_fen=9_800)

    listed = client.get(
        "/api/plugins/ai-store-brain/peer-samples",
        params={
            "city": "杭州",
            "maxDistanceMeters": 2_000,
            "productId": product_id,
        },
    ).json()
    assert {item["id"] for item in listed["items"]} == {first["id"], second["id"]}
    assert all(item["qualityScore"] >= 80 for item in listed["items"])
    filtered = client.get(
        "/api/plugins/ai-store-brain/peer-samples",
        params={
            "city": "杭州",
            "maxDistanceMeters": 950,
            "maxPriceFen": 8_000,
            "minPriceFen": 7_000,
            "productId": product_id,
            "query": "门店 1",
        },
    ).json()
    assert [item["id"] for item in filtered["items"]] == [first["id"]]

    too_small = client.post(
        "/api/plugins/ai-store-brain/peer-groups",
        json={"name": "不足样本", "productId": product_id, "sampleIds": [first["id"]]},
    )
    assert too_small.status_code == 422

    group = client.post(
        "/api/plugins/ai-store-brain/peer-groups",
        json={
            "name": "杭州双人下午茶",
            "productId": product_id,
            "sampleIds": [first["id"], second["id"]],
        },
    )
    assert group.status_code == 201

    comparison = client.post(
        "/api/plugins/ai-store-brain/analysis/generate",
        json={"peerGroupId": group.json()["id"]},
    )
    assert comparison.status_code == 200
    result = comparison.json()
    assert result["sampleCount"] == 2
    assert result["medianPeerPriceFen"] == 8_800
    assert result["commonTags"] == ["下午茶", "双人"]
    assert len(result["gapSummary"]) == 3
    assert "不得在分析结果中逐字复制" not in comparison.text


def test_non_package_peer_prices_are_preserved_but_excluded_from_exact_median(
    client: TestClient,
) -> None:
    product_id = seed_product(client)
    samples = []
    for index, payload in enumerate(
        (
            {
                "priceKind": "starting_from",
                "priceMinFen": 1_900,
                "priceUnit": "unknown",
            },
            {
                "priceKind": "range",
                "priceMinFen": 6_800,
                "priceMaxFen": 15_800,
                "priceUnit": "per_hour",
            },
            {
                "priceKind": "exact",
                "priceFen": 4_800,
                "priceUnit": "per_person",
            },
        ),
        start=1,
    ):
        response = client.post(
            "/api/plugins/ai-store-brain/peer-samples",
            json={
                "capturedAt": "2026-07-20T00:00:00Z",
                "city": "成都",
                "productId": product_id,
                "sourceLabel": "公开场地页",
                "sourceUrl": f"https://example.com/chengdu-peer-{index}",
                "storeName": f"成都同行 {index}",
                "summary": "公开页面只给出了起售价或价格区间，不能当作精确套餐价。",
                "tags": ["茶艺", "棋牌"],
                "title": f"成都同行价格样本 {index}",
                **payload,
            },
        )
        assert response.status_code == 201
        samples.append(response.json())

    assert samples[0]["priceKind"] == "starting_from"
    assert samples[0]["priceFen"] is None
    assert samples[0]["priceMinFen"] == 1_900
    assert samples[1]["priceKind"] == "range"
    assert samples[1]["priceMaxFen"] == 15_800
    assert samples[1]["priceUnit"] == "per_hour"
    assert samples[2]["priceKind"] == "exact"
    assert samples[2]["priceUnit"] == "per_person"

    group = client.post(
        "/api/plugins/ai-store-brain/peer-groups",
        json={
            "name": "成都非精确价格样本",
            "productId": product_id,
            "sampleIds": [sample["id"] for sample in samples],
        },
    )
    comparison = client.post(
        "/api/plugins/ai-store-brain/analysis/generate",
        json={"peerGroupId": group.json()["id"]},
    )
    assert comparison.status_code == 200
    assert comparison.json()["medianPeerPriceFen"] is None
    assert any(
        "未计入套餐价格中位数" in item for item in comparison.json()["gapSummary"]
    )


def test_peer_source_rejects_non_public_or_non_https_urls(client: TestClient) -> None:
    product_id = seed_product(client)
    response = client.post(
        "/api/plugins/ai-store-brain/peer-samples",
        json={
            "capturedAt": "2026-07-20T00:00:00Z",
            "productId": product_id,
            "sourceLabel": "非法来源",
            "sourceUrl": "http://localhost/private",
            "storeName": "本机",
            "summary": "不应保存",
            "tags": [],
            "title": "非法样本",
        },
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_agent_peer_import_file_has_strict_public_summary_schema(
    tmp_path: Path,
) -> None:
    file_path = tmp_path / "peers.json"
    file_path.write_text(
        json.dumps(
            [
                {
                    "captured_at": "2026-07-20T00:00:00Z",
                    "city": "杭州",
                    "distance_meters": 1200,
                    "price_kind": "exact",
                    "price_fen": 8800,
                    "price_unit": "package",
                    "source_label": "公开商品页",
                    "source_url": "https://example.com/public",
                    "store_name": "公开同行",
                    "summary": "只保留结构化摘要。",
                    "tags": ["下午茶"],
                    "title": "双人套餐",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    assert _load_peer_import_file(str(file_path))[0]["price_fen"] == 8800

    file_path.write_text(
        json.dumps([
            {
                "captured_at": "2026-07-20T00:00:00Z",
                "city": "成都",
                "price_kind": "starting_from",
                "price_min_fen": 1900,
                "price_unit": "unknown",
                "source_label": "公开场地页",
                "source_url": "https://example.com/starting-from",
                "store_name": "成都同行",
                "summary": "公开页面仅提供起售价。",
                "tags": ["棋牌"],
                "title": "棋牌茶室起售价",
            }
        ]),
        encoding="utf-8",
    )
    loaded = _load_peer_import_file(str(file_path))[0]
    assert loaded["price_kind"] == "starting_from"
    assert loaded["price_min_fen"] == 1900
    assert loaded["price_unit"] == "unknown"

    file_path.write_text(
        json.dumps([
            {
                "captured_at": "2026-07-20T00:00:00Z",
                "cookie": "secret",
                "source_label": "公开商品页",
                "source_url": "https://example.com/public",
                "store_name": "公开同行",
                "summary": "摘要",
                "tags": [],
                "title": "双人套餐",
            }
        ]),
        encoding="utf-8",
    )
    with pytest.raises(StoreBrainServiceError) as raised:
        _load_peer_import_file(str(file_path))

    assert raised.value.code == "INVALID_REQUEST"
