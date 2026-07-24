from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from plugins.ai_store_brain.adapters.dreamina import (
    CommandResult,
    DreaminaAdapterError,
    DreaminaCliAdapter,
)
from plugins.ai_store_brain.adapters.image_provider import (
    GeneratedImage,
    ImageGenerationResult,
)
from plugins.ai_store_brain.dashboard import plugin_api
from plugins.ai_store_brain.domain.service import StoreBrainService, default_database

from .test_m0_api import client, create_sync, snapshot_payload


def seed_product(client: TestClient) -> dict:
    run = create_sync(client, include_metrics=False)
    response = client.post(
        f"/api/plugins/ai-store-brain/sync-runs/{run['id']}/ingest",
        json=snapshot_payload(),
    )
    assert response.status_code == 200
    return client.get(
        "/api/plugins/ai-store-brain/products", params={"storeId": "store-1"}
    ).json()["items"][0]


def create_plan(client: TestClient, product_id: str, **overrides: object) -> dict:
    payload: dict[str, object] = {
        "costFen": 6_000,
        "diagnosisIds": [],
        "fields": ["title", "price"],
        "minMarginRate": 0.3,
        "productId": product_id,
        "strategy": {
            "expectedDirection": "increase",
            "riskNote": "先验证单一变量",
            "rollbackPoint": "恢复执行前快照",
            "stopCondition": "转化连续两天下降时停止",
            "suggestedExperimentDays": 7,
            "targetMetric": "conversion_rate",
        },
    }
    payload.update(overrides)
    response = client.post("/api/plugins/ai-store-brain/plans", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def update_plan(
    client: TestClient, plan: dict, changes: list[dict], **overrides: object
) -> dict:
    payload: dict[str, object] = {
        "changes": changes,
        "expectedUpdatedAt": plan["updatedAt"],
    }
    payload.update(overrides)
    response = client.patch(
        f"/api/plugins/ai-store-brain/plans/{plan['id']}", json=payload
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_plan_keeps_immutable_baseline_and_rejects_stale_updates(
    client: TestClient,
) -> None:
    product = seed_product(client)
    plan = create_plan(client, product["id"])
    assert plan["baseline"]["content"]["title"] == "双人下午茶"
    assert plan["strategy"]["targetMetric"] == "conversion_rate"
    assert plan["strategy"]["suggestedExperimentDays"] == 7

    changed = snapshot_payload()
    changed["products"][0]["content"]["title"] = "线上标题后来已更新"
    second_run = create_sync(client, include_metrics=False)
    assert (
        client.post(
            f"/api/plugins/ai-store-brain/sync-runs/{second_run['id']}/ingest",
            json=changed,
        ).status_code
        == 200
    )
    fetched = client.get(f"/api/plugins/ai-store-brain/plans/{plan['id']}").json()
    assert fetched["baseline"] == plan["baseline"]

    saved = update_plan(
        client,
        fetched,
        [
            {
                "field": "title",
                "proposedValue": "杭州双人功夫茶体验",
                "rationale": "名称更明确",
                "sourceEvidenceIds": [],
            }
        ],
        strategy={
            "expectedDirection": "increase",
            "riskNote": "标题变化需观察",
            "rollbackPoint": "恢复执行前快照",
            "stopCondition": "订单连续两天下降时停止",
            "suggestedExperimentDays": 10,
            "targetMetric": "orders",
        },
    )
    assert saved["strategy"]["targetMetric"] == "orders"
    assert saved["strategy"]["suggestedExperimentDays"] == 10
    conflict = client.patch(
        f"/api/plugins/ai-store-brain/plans/{plan['id']}",
        json={
            "changes": saved["changes"],
            "expectedUpdatedAt": fetched["updatedAt"],
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "BASELINE_CONFLICT"


def test_plan_validation_enforces_claim_and_margin_rules(client: TestClient) -> None:
    product = seed_product(client)
    plan = create_plan(client, product["id"])
    unsafe = update_plan(
        client,
        plan,
        [
            {
                "field": "title",
                "proposedValue": "杭州百分百第一名下午茶",
                "rationale": "希望提高点击",
                "sourceEvidenceIds": [],
            },
            {
                "field": "price",
                "proposedValue": 7_000,
                "rationale": "尝试降价",
                "sourceEvidenceIds": [],
            },
        ],
    )
    validated = client.post(
        f"/api/plugins/ai-store-brain/plans/{plan['id']}/validate"
    ).json()
    assert validated["status"] == "needs_revision"
    assert {item["code"] for item in validated["validation"]} >= {
        "MARGIN_FLOOR",
        "RISK_TERM",
    }

    safe = update_plan(
        client,
        validated,
        [
            {
                "field": "title",
                "proposedValue": "杭州双人功夫茶体验",
                "rationale": "突出城市、人数和体验内容",
                "sourceEvidenceIds": [],
            },
            {
                "field": "price",
                "proposedValue": 10_000,
                "rationale": "覆盖可核实成本并守住最低毛利率",
                "sourceEvidenceIds": [],
            },
        ],
    )
    validated = client.post(
        f"/api/plugins/ai-store-brain/plans/{safe['id']}/validate"
    ).json()
    assert validated["status"] == "ready_for_approval"
    assert validated["validation"] == [
        {
            "code": "READY",
            "field": None,
            "message": "事实、格式和利润保护检查通过，可提交审批。",
            "severity": "info",
        }
    ]


def test_plan_requires_evidence_for_benefits_and_rejects_unmanaged_fields(
    client: TestClient,
) -> None:
    product = seed_product(client)
    plan = create_plan(client, product["id"], fields=["benefits"])
    updated = update_plan(
        client,
        plan,
        [
            {
                "field": "benefits",
                "proposedValue": ["赠送果盘"],
                "rationale": "补充权益表达",
                "sourceEvidenceIds": [],
            }
        ],
    )
    validated = client.post(
        f"/api/plugins/ai-store-brain/plans/{updated['id']}/validate"
    )
    assert validated.status_code == 200
    assert "BENEFIT_EVIDENCE_REQUIRED" in {
        finding["code"] for finding in validated.json()["validation"]
    }

    unsupported = client.post(
        "/api/plugins/ai-store-brain/plans",
        json={
            "diagnosisIds": [],
            "fields": ["inventory", "validity"],
            "productId": product["id"],
        },
    )
    assert unsupported.status_code == 422


class FakeDreamina:
    def __init__(self) -> None:
        self.submissions: list[dict] = []
        self.image_submissions: list[dict] = []
        self.queries: list[str] = []
        self.credit_balances = iter([100, 97])

    def health(self) -> str:
        return "ready"

    def submit_text_to_image(self, **input_value: object) -> dict:
        self.submissions.append(input_value)
        return {"gen_status": "querying", "submit_id": "submit-m3-1"}

    def submit_image_to_image(self, **input_value: object) -> dict:
        self.image_submissions.append(input_value)
        return {"gen_status": "querying", "submit_id": "submit-m3-image-1"}

    def query_result(self, submit_id: str, *, download_dir: str) -> dict:
        self.queries.append(submit_id)
        output_path = Path(download_dir) / "cover.png"
        output_path.write_bytes(
            base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
            )
        )
        return {
            "fail_reason": None,
            "gen_status": "success",
            "outputs": [{"height": 2048, "path": str(output_path), "width": 2048}],
            "submit_id": submit_id,
        }

    def credit_balance(self) -> int:
        return next(self.credit_balances)


class FakeImageProvider:
    provider_id = "yunwu"

    def __init__(self) -> None:
        self.generations: list[dict] = []

    def health(self) -> str:
        return "ready"

    def generate(self, **input_value: object) -> ImageGenerationResult:
        self.generations.append(input_value)
        return ImageGenerationResult(
            images=[
                GeneratedImage(
                    payload=base64.b64decode(
                        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
                    ),
                    mime_type="image/png",
                    provider_request_id="yunwu-request-1",
                )
            ]
        )


def test_yunwu_generation_is_synchronous_and_uses_reviewed_references(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = seed_product(client)
    plan = create_plan(client, product["id"], fields=["cover"])
    provider = FakeImageProvider()
    service = StoreBrainService(default_database(), image_provider=provider)
    monkeypatch.setattr(plugin_api, "_service", lambda: service)

    text_task = client.post(
        "/api/plugins/ai-store-brain/assets/generated",
        json={
            "aspectRatio": "1:1",
            "confirmed": True,
            "count": 1,
            "modelRef": "gemini-3.1-flash-lite-image",
            "planId": plan["id"],
            "prompt": "真实茶空间商品封面，无文字、无水印",
            "referenceAssetIds": [],
        },
    )
    assert text_task.status_code == 201, text_task.text
    assert text_task.json()["provider"] == "yunwu"
    assert text_task.json()["status"] == "succeeded"
    assert provider.generations[0]["reference_paths"] == []
    assert "secret" not in text_task.text.lower()
    assert "relative_path" not in text_task.text

    png_base64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    imported = client.post(
        "/api/plugins/ai-store-brain/assets/owned",
        json={
            "contentBase64": png_base64,
            "mimeType": "image/png",
            "originalName": "本店茶空间.png",
        },
    ).json()
    client.post(
        f"/api/plugins/ai-store-brain/assets/owned/{imported['id']}/decision",
        json={"decision": "approve"},
    )

    image_task = client.post(
        "/api/plugins/ai-store-brain/assets/generated",
        json={
            "aspectRatio": "1:1",
            "confirmed": True,
            "count": 1,
            "modelRef": "gemini-3.1-flash-lite-image",
            "planId": plan["id"],
            "prompt": "保留本店商品主体，优化商业光线，无文字、无水印",
            "referenceAssetIds": [imported["id"]],
        },
    )
    assert image_task.status_code == 201, image_task.text
    assert len(provider.generations[1]["reference_paths"]) == 1
    output_id = image_task.json()["outputAssetIds"][0]
    output = client.get(
        f"/api/plugins/ai-store-brain/assets/generated/{image_task.json()['id']}"
        f"/outputs/{output_id}"
    )
    assert output.status_code == 200
    assert output.json()["dataUrl"].startswith("data:image/png;base64,")
    assert set(output.json()) == {"dataUrl", "id", "mimeType"}


def test_dreamina_requires_credit_confirmation_and_tracks_async_result(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = seed_product(client)
    plan = create_plan(client, product["id"])
    fake = FakeDreamina()
    service = StoreBrainService(default_database(), dreamina=fake)  # type: ignore[arg-type]
    monkeypatch.setattr(plugin_api, "_service", lambda: service)

    denied = client.post(
        "/api/plugins/ai-store-brain/assets/dreamina",
        json={
            "aspectRatio": "1:1",
            "count": 1,
            "creditConfirmed": False,
            "modelRef": "5.0",
            "planId": plan["id"],
            "prompt": "茶室双人下午茶商品封面",
            "referenceAssetIds": [],
        },
    )
    assert denied.status_code == 409
    assert denied.json()["code"] == "APPROVAL_REQUIRED"
    assert fake.submissions == []

    unsupported = client.post(
        "/api/plugins/ai-store-brain/assets/dreamina",
        json={
            "aspectRatio": "1:1",
            "count": 1,
            "creditConfirmed": True,
            "modelRef": "5.0",
            "planId": plan["id"],
            "prompt": "双人下午茶封面，突出龙虾和免费赠送",
            "referenceAssetIds": [],
        },
    )
    assert unsupported.status_code == 409
    assert unsupported.json()["code"] == "CAPABILITY_NOT_ALLOWED"
    assert "龙虾" in unsupported.json()["message"]
    assert fake.submissions == []

    created = client.post(
        "/api/plugins/ai-store-brain/assets/dreamina",
        json={
            "aspectRatio": "1:1",
            "count": 1,
            "creditConfirmed": True,
            "modelRef": "5.0",
            "planId": plan["id"],
            "prompt": "茶室双人下午茶商品封面",
            "referenceAssetIds": [],
        },
    )
    assert created.status_code == 201
    assert created.json()["status"] == "submitted"
    assert fake.submissions[0]["model_ref"] == "5.0"

    completed = client.get(
        f"/api/plugins/ai-store-brain/assets/dreamina/{created.json()['id']}"
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "succeeded"
    assert completed.json()["outputAssetIds"][0].startswith("asset_")
    assert completed.json()["outputs"] == [
        {
            "byteSize": 68,
            "height": 2048,
            "id": completed.json()["outputAssetIds"][0],
            "mimeType": "image/png",
            "width": 2048,
        }
    ]
    assert completed.json()["creditBalanceBefore"] == 100
    assert completed.json()["creditBalanceAfter"] == 97
    assert completed.json()["creditsConsumed"] == 3
    assert "relative_path" not in completed.text
    output = client.get(
        f"/api/plugins/ai-store-brain/assets/dreamina/{created.json()['id']}"
        f"/outputs/{completed.json()['outputAssetIds'][0]}"
    )
    assert output.status_code == 200
    assert output.json()["dataUrl"].startswith("data:image/png;base64,")
    assert set(output.json()) == {"dataUrl", "id", "mimeType"}
    assert fake.queries == ["submit-m3-1"]


def test_owned_asset_must_be_signature_valid_reviewed_and_is_used_by_image_to_image(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = seed_product(client)
    plan = create_plan(client, product["id"])
    fake = FakeDreamina()
    service = StoreBrainService(default_database(), dreamina=fake)  # type: ignore[arg-type]
    monkeypatch.setattr(plugin_api, "_service", lambda: service)
    png_base64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="

    mismatch = client.post(
        "/api/plugins/ai-store-brain/assets/owned",
        json={
            "contentBase64": png_base64,
            "mimeType": "image/jpeg",
            "originalName": "not-jpeg.jpg",
        },
    )
    assert mismatch.status_code == 400

    imported = client.post(
        "/api/plugins/ai-store-brain/assets/owned",
        json={
            "contentBase64": png_base64,
            "mimeType": "image/png",
            "originalName": "../本店茶室.png",
        },
    )
    assert imported.status_code == 201
    assert imported.json()["originalName"] == "本店茶室.png"
    assert imported.json()["reviewStatus"] == "pending"
    assert "relative" not in str(imported.json()).lower()

    denied = client.post(
        "/api/plugins/ai-store-brain/assets/dreamina",
        json={
            "aspectRatio": "1:1",
            "count": 1,
            "creditConfirmed": True,
            "modelRef": "5.0",
            "planId": plan["id"],
            "prompt": "基于本店茶室实拍优化商品封面",
            "referenceAssetIds": [imported.json()["id"]],
        },
    )
    assert denied.status_code == 409
    assert denied.json()["code"] == "CAPABILITY_NOT_ALLOWED"

    reviewed = client.post(
        f"/api/plugins/ai-store-brain/assets/owned/{imported.json()['id']}/decision",
        json={"decision": "approve"},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["reviewStatus"] == "approved"
    listed = client.get("/api/plugins/ai-store-brain/assets/owned").json()
    assert listed["items"] == [reviewed.json()]

    created = client.post(
        "/api/plugins/ai-store-brain/assets/dreamina",
        json={
            "aspectRatio": "1:1",
            "count": 1,
            "creditConfirmed": True,
            "modelRef": "5.0",
            "planId": plan["id"],
            "prompt": "基于本店茶室实拍优化商品封面",
            "referenceAssetIds": [imported.json()["id"]],
        },
    )
    assert created.status_code == 201
    assert created.json()["referenceAssetIds"] == [imported.json()["id"]]
    assert fake.image_submissions[0]["model_ref"] == "5.0"
    assert len(fake.image_submissions[0]["image_paths"]) == 1
    assert fake.submissions == []


def test_dreamina_image_to_image_is_help_first() -> None:
    calls: list[list[str]] = []

    def runner(argv: list[str]) -> CommandResult:
        calls.append(argv)
        if argv[-2:] == ["image2image", "-h"]:
            return CommandResult(0, "model_version: 4.7, 5.0, 5.0Pro", "")
        return CommandResult(
            0, json.dumps({"gen_status": "querying", "submit_id": "image-1"}), ""
        )

    adapter = DreaminaCliAdapter(executable="dreamina", runner=runner)
    result = adapter.submit_image_to_image(
        image_paths=["/tmp/owned.png"],
        prompt="安全测试",
        model_ref="5.0",
        aspect_ratio="1:1",
        count=1,
    )

    assert result["submit_id"] == "image-1"
    assert calls[0] == ["dreamina", "image2image", "-h"]
    assert calls[1][1] == "image2image"
    assert "--images=/tmp/owned.png" in calls[1]
    assert "--resolution_type=2k" in calls[1]


def test_dreamina_adapter_is_help_first_and_rejects_ambiguous_submission() -> None:
    calls: list[list[str]] = []

    def runner(argv: list[str]) -> CommandResult:
        calls.append(argv)
        if argv[-2:] == ["text2image", "-h"]:
            return CommandResult(0, "model_version: 4.7, 5.0, 5.0Pro", "")
        return CommandResult(0, json.dumps({"gen_status": "querying"}), "")

    adapter = DreaminaCliAdapter(executable="dreamina", runner=runner)
    with pytest.raises(DreaminaAdapterError) as raised:
        adapter.submit_text_to_image(
            prompt="安全测试",
            model_ref="5.0",
            aspect_ratio="1:1",
            count=1,
        )

    assert raised.value.code == "DREAMINA_SUBMIT_FAILED"
    assert calls[0] == ["dreamina", "text2image", "-h"]
    assert calls[1][1] == "text2image"
    assert "--resolution_type=2k" in calls[1]


def test_dreamina_adapter_parses_real_result_json_and_credit_balance() -> None:
    calls: list[list[str]] = []

    def runner(argv: list[str]) -> CommandResult:
        calls.append(argv)
        if argv[1] == "user_credit":
            return CommandResult(0, json.dumps({"total_credit": 13122}), "")
        return CommandResult(
            0,
            json.dumps({
                "gen_status": "success",
                "result_json": {
                    "images": [
                        {
                            "height": 2048,
                            "path": "/safe/task/image.png",
                            "width": 2048,
                        }
                    ]
                },
                "submit_id": "real-submit-1",
            }),
            "",
        )

    adapter = DreaminaCliAdapter(executable="dreamina", runner=runner)
    result = adapter.query_result("real-submit-1", download_dir="/safe/task")

    assert result["outputs"] == [
        {"height": 2048, "path": "/safe/task/image.png", "width": 2048}
    ]
    assert calls[0] == [
        "dreamina",
        "query_result",
        "--submit_id=real-submit-1",
        "--download_dir=/safe/task",
    ]
    assert adapter.credit_balance() == 13122
