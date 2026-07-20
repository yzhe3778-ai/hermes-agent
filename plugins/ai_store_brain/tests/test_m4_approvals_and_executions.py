from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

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


def title_plan_ready_for_approval(client: TestClient, product: dict) -> dict:
    created = client.post(
        "/api/plugins/ai-store-brain/plans",
        json={
            "diagnosisIds": [],
            "fields": ["title"],
            "productId": product["id"],
        },
    ).json()
    saved = client.patch(
        f"/api/plugins/ai-store-brain/plans/{created['id']}",
        json={
            "changes": [
                {
                    "field": "title",
                    "proposedValue": "杭州双人功夫茶体验",
                    "rationale": "只修改一个低风险标题字段",
                    "sourceEvidenceIds": [],
                }
            ],
            "expectedUpdatedAt": created["updatedAt"],
        },
    ).json()
    validated = client.post(
        f"/api/plugins/ai-store-brain/plans/{saved['id']}/validate"
    ).json()
    assert validated["status"] == "ready_for_approval"
    return validated


def authorization_payload(authorization: dict, *, token: str | None = None) -> dict:
    return {
        "approvalId": authorization["approvalId"],
        "authorizationToken": token or authorization["token"],
        "baselineFingerprint": authorization["baseline"]["fingerprint"],
        "changes": [
            {
                "field": item["field"],
                "proposedValue": item["proposedValue"],
            }
            for item in authorization["changes"]
        ],
        "idempotencyKey": authorization["idempotencyKey"],
        "platformProductId": authorization["platformProductId"],
    }


def test_approval_reject_and_revision_require_and_preserve_reviewer_notes(
    client: TestClient,
) -> None:
    product = seed_product(client)
    rejected_plan = title_plan_ready_for_approval(client, product)
    rejected_approval = client.post(
        f"/api/plugins/ai-store-brain/plans/{rejected_plan['id']}/submit"
    ).json()

    missing_note = client.post(
        f"/api/plugins/ai-store-brain/approvals/{rejected_approval['id']}/decision",
        json={
            "decision": "reject",
            "expectedPlanFingerprint": rejected_plan["baseline"]["fingerprint"],
        },
    )
    assert missing_note.status_code == 400
    rejected = client.post(
        f"/api/plugins/ai-store-brain/approvals/{rejected_approval['id']}/decision",
        json={
            "decision": "reject",
            "expectedPlanFingerprint": rejected_plan["baseline"]["fingerprint"],
            "note": "标题承诺缺少依据",
        },
    )
    assert rejected.status_code == 200
    assert rejected.json()["reviewerNote"] == "标题承诺缺少依据"
    assert (
        client.get(f"/api/plugins/ai-store-brain/plans/{rejected_plan['id']}").json()[
            "status"
        ]
        == "rejected"
    )

    revision_plan = title_plan_ready_for_approval(client, product)
    revision_approval = client.post(
        f"/api/plugins/ai-store-brain/plans/{revision_plan['id']}/submit"
    ).json()
    revision = client.post(
        f"/api/plugins/ai-store-brain/approvals/{revision_approval['id']}/decision",
        json={
            "decision": "request_revision",
            "expectedPlanFingerprint": revision_plan["baseline"]["fingerprint"],
            "note": "请只保留标题单变量",
        },
    )
    assert revision.status_code == 200
    assert revision.json()["reviewerNote"] == "请只保留标题单变量"
    assert (
        client.get(f"/api/plugins/ai-store-brain/plans/{revision_plan['id']}").json()[
            "status"
        ]
        == "draft"
    )


def test_approval_one_time_grant_execution_verification_and_rollback(
    client: TestClient,
) -> None:
    product = seed_product(client)
    plan = title_plan_ready_for_approval(client, product)
    submitted = client.post(f"/api/plugins/ai-store-brain/plans/{plan['id']}/submit")
    assert submitted.status_code == 201
    approval = submitted.json()
    assert approval["status"] == "pending"

    denied = client.post(
        f"/api/plugins/ai-store-brain/approvals/{approval['id']}/decision",
        json={
            "confirmed": False,
            "decision": "approve",
            "expectedPlanFingerprint": plan["baseline"]["fingerprint"],
        },
    )
    assert denied.status_code == 409
    assert denied.json()["code"] == "APPROVAL_REQUIRED"

    approved = client.post(
        f"/api/plugins/ai-store-brain/approvals/{approval['id']}/decision",
        json={
            "confirmed": True,
            "decision": "approve",
            "expectedPlanFingerprint": plan["baseline"]["fingerprint"],
            "note": "仅批准测试商品标题字段",
        },
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    prepared = client.post(
        "/api/plugins/ai-store-brain/executions", json={"planId": plan["id"]}
    )
    assert prepared.status_code == 201, prepared.text
    execution = prepared.json()
    authorization = execution["authorization"]
    assert execution["status"] == "queued"
    assert authorization["changes"][0]["field"] == "title"
    assert len(authorization["token"]) >= 32

    repeated = client.post(
        "/api/plugins/ai-store-brain/executions", json={"planId": plan["id"]}
    ).json()
    assert repeated["id"] == execution["id"]
    assert (
        repeated["authorization"]["idempotencyKey"] == authorization["idempotencyKey"]
    )
    authorization = repeated["authorization"]

    with default_database().connection() as conn:
        stored = conn.execute(
            "SELECT token_digest FROM approvals WHERE id = ?", (approval["id"],)
        ).fetchone()["token_digest"]
    assert stored != authorization["token"]
    assert len(stored) == 64

    post_content = {
        **product["content"],
        "title": "杭州双人功夫茶体验",
    }
    result = {
        "baselineFingerprint": plan["baseline"]["fingerprint"],
        "executionId": execution["id"],
        "fieldResults": [
            {
                "errorCode": None,
                "field": "title",
                "status": "succeeded",
                "verifiedAt": "2026-07-20T01:00:00Z",
            }
        ],
        "idempotencyKey": authorization["idempotencyKey"],
        "postWriteContent": post_content,
        "preWriteContent": product["content"],
    }
    verify_before_authorize = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/verify",
        json={"authorizationToken": "x" * 48, "result": result},
    )
    assert verify_before_authorize.status_code == 409
    assert verify_before_authorize.json()["code"] == "EXECUTION_NOT_AUTHORIZED"

    invalid = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/authorize",
        json=authorization_payload(authorization, token="x" * 48),
    )
    assert invalid.status_code == 403
    assert invalid.json()["code"] == "APPROVAL_REQUIRED"

    tampered_payload = authorization_payload(authorization)
    tampered_payload["changes"][0]["proposedValue"] = "未经批准的标题"
    tampered = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/authorize",
        json=tampered_payload,
    )
    assert tampered.status_code == 400
    assert tampered.json()["code"] == "INVALID_REQUEST"

    authorized = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/authorize",
        json=authorization_payload(authorization),
    )
    assert authorized.status_code == 200, authorized.text
    assert authorized.json()["status"] == "running"

    invalid_result = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/verify",
        json={"authorizationToken": "x" * 48, "result": result},
    )
    assert invalid_result.status_code == 403
    assert invalid_result.json()["code"] == "APPROVAL_REQUIRED"

    verified = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/verify",
        json={"authorizationToken": authorization["token"], "result": result},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "succeeded"
    assert verified.json()["fieldResults"][0]["status"] == "succeeded"

    replay = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/verify",
        json={"authorizationToken": authorization["token"], "result": result},
    )
    assert replay.status_code == 409
    assert replay.json()["code"] == "EXECUTION_ALREADY_STARTED"

    rollback = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/rollback"
    )
    assert rollback.status_code == 201
    assert rollback.json()["status"] == "pending_approval"
    assert rollback.json()["changes"][0]["proposedValue"] == "双人下午茶"
    approvals = client.get("/api/plugins/ai-store-brain/approvals").json()
    cursor_page = client.get(
        "/api/plugins/ai-store-brain/approvals",
        params={"cursor": approvals["items"][0]["id"], "limit": 1},
    )
    assert cursor_page.status_code == 200
    rollback_approval = next(
        item
        for item in approvals["items"]
        if item["planId"] == rollback.json()["id"] and item["status"] == "pending"
    )
    assert (
        client.post(
            f"/api/plugins/ai-store-brain/approvals/{rollback_approval['id']}/decision",
            json={
                "confirmed": True,
                "decision": "approve",
                "expectedPlanFingerprint": rollback.json()["baseline"]["fingerprint"],
                "note": "确认恢复执行前标题",
            },
        ).status_code
        == 200
    )
    rollback_execution = client.post(
        "/api/plugins/ai-store-brain/executions",
        json={"planId": rollback.json()["id"]},
    ).json()
    assert rollback_execution["rollbackOfExecutionId"] == execution["id"]
    rollback_authorization = rollback_execution["authorization"]
    rollback_authorized = client.post(
        f"/api/plugins/ai-store-brain/executions/{rollback_execution['id']}/authorize",
        json=authorization_payload(rollback_authorization),
    )
    assert rollback_authorized.status_code == 200
    assert rollback_authorized.json()["status"] == "running"
    rollback_result = {
        "baselineFingerprint": rollback.json()["baseline"]["fingerprint"],
        "executionId": rollback_execution["id"],
        "fieldResults": [
            {
                "errorCode": None,
                "field": "title",
                "status": "succeeded",
                "verifiedAt": "2026-07-20T01:05:00Z",
            }
        ],
        "idempotencyKey": rollback_authorization["idempotencyKey"],
        "postWriteContent": product["content"],
        "preWriteContent": post_content,
    }
    rolled_back = client.post(
        f"/api/plugins/ai-store-brain/executions/{rollback_execution['id']}/verify",
        json={
            "authorizationToken": rollback_authorization["token"],
            "result": rollback_result,
        },
    )
    assert rolled_back.status_code == 200
    assert rolled_back.json()["status"] == "succeeded"
    restored_product = client.get(
        f"/api/plugins/ai-store-brain/products/{product['id']}"
    ).json()
    assert restored_product["content"]["title"] == "双人下午茶"


def test_failed_field_retry_requires_new_approval_and_manual_close_re_reads_value(
    client: TestClient,
) -> None:
    product = seed_product(client)
    plan = title_plan_ready_for_approval(client, product)
    approval = client.post(
        f"/api/plugins/ai-store-brain/plans/{plan['id']}/submit"
    ).json()
    assert (
        client.post(
            f"/api/plugins/ai-store-brain/approvals/{approval['id']}/decision",
            json={
                "confirmed": True,
                "decision": "approve",
                "expectedPlanFingerprint": plan["baseline"]["fingerprint"],
            },
        ).status_code
        == 200
    )
    execution = client.post(
        "/api/plugins/ai-store-brain/executions", json={"planId": plan["id"]}
    ).json()
    authorization = execution["authorization"]
    assert (
        client.post(
            f"/api/plugins/ai-store-brain/executions/{execution['id']}/authorize",
            json=authorization_payload(authorization),
        ).status_code
        == 200
    )
    failed_result = {
        "baselineFingerprint": plan["baseline"]["fingerprint"],
        "executionId": execution["id"],
        "fieldResults": [
            {
                "errorCode": "PLATFORM_PAGE_CHANGED",
                "field": "title",
                "status": "failed",
                "verifiedAt": "2026-07-20T01:00:00Z",
            }
        ],
        "idempotencyKey": authorization["idempotencyKey"],
        "postWriteContent": None,
        "preWriteContent": product["content"],
    }
    failed = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/verify",
        json={"authorizationToken": authorization["token"], "result": failed_result},
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "failed"

    retry = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/retry"
    )
    assert retry.status_code == 201, retry.text
    assert retry.json()["status"] == "pending_approval"
    assert [item["field"] for item in retry.json()["changes"]] == ["title"]
    repeated = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/retry"
    )
    assert repeated.status_code == 201
    assert repeated.json()["id"] == retry.json()["id"]

    mismatched = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/manual-verify",
        json={
            "content": product["content"],
            "platformProductId": product["platformProductId"],
        },
    )
    assert mismatched.status_code == 409
    assert mismatched.json()["code"] == "EXECUTION_VERIFICATION_UNKNOWN"

    manually_verified = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/manual-verify",
        json={
            "content": {**product["content"], "title": "杭州双人功夫茶体验"},
            "platformProductId": product["platformProductId"],
        },
    )
    assert manually_verified.status_code == 200, manually_verified.text
    assert manually_verified.json()["status"] == "succeeded"
    assert manually_verified.json()["fieldResults"][0]["status"] == "succeeded"


def test_async_platform_review_stays_serial_until_fresh_read_verifies_new_title(
    client: TestClient,
) -> None:
    product = seed_product(client)
    plan = title_plan_ready_for_approval(client, product)
    approval = client.post(
        f"/api/plugins/ai-store-brain/plans/{plan['id']}/submit"
    ).json()
    assert (
        client.post(
            f"/api/plugins/ai-store-brain/approvals/{approval['id']}/decision",
            json={
                "confirmed": True,
                "decision": "approve",
                "expectedPlanFingerprint": plan["baseline"]["fingerprint"],
            },
        ).status_code
        == 200
    )
    execution = client.post(
        "/api/plugins/ai-store-brain/executions", json={"planId": plan["id"]}
    ).json()
    authorization = execution["authorization"]
    authorized = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/authorize",
        json=authorization_payload(authorization),
    )
    assert authorized.status_code == 200
    assert authorized.json()["status"] == "running"
    assert (
        client.get(f"/api/plugins/ai-store-brain/plans/{plan['id']}").json()["status"]
        == "executing"
    )

    pending_result = {
        "baselineFingerprint": plan["baseline"]["fingerprint"],
        "executionId": execution["id"],
        "fieldResults": [
            {
                "errorCode": None,
                "field": "title",
                "status": "pending_review",
                "verifiedAt": "2026-07-20T01:00:00Z",
            }
        ],
        "idempotencyKey": authorization["idempotencyKey"],
        "postWriteContent": None,
        "preWriteContent": product["content"],
    }
    pending = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/verify",
        json={
            "authorizationToken": authorization["token"],
            "result": pending_result,
        },
    )
    assert pending.status_code == 200, pending.text
    assert pending.json()["status"] == "running"
    assert pending.json()["fieldResults"][0]["status"] == "pending_review"
    assert pending.json()["completedAt"] is None

    replay = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/verify",
        json={
            "authorizationToken": authorization["token"],
            "result": pending_result,
        },
    )
    assert replay.status_code == 409
    assert replay.json()["code"] == "EXECUTION_ALREADY_STARTED"

    blocked_rollback = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/rollback"
    )
    assert blocked_rollback.status_code == 409

    still_pending = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/review-verify",
        json={
            "content": product["content"],
            "platformProductId": product["platformProductId"],
        },
    )
    assert still_pending.status_code == 200, still_pending.text
    assert still_pending.json()["status"] == "running"

    conflict = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/review-verify",
        json={
            "content": {**product["content"], "title": "未批准的第三个标题"},
            "platformProductId": product["platformProductId"],
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "BASELINE_CONFLICT"

    verified = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/review-verify",
        json={
            "content": {**product["content"], "title": "杭州双人功夫茶体验"},
            "platformProductId": product["platformProductId"],
        },
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "succeeded"
    assert verified.json()["fieldResults"][0]["status"] == "succeeded"
    assert (
        client.get(f"/api/plugins/ai-store-brain/products/{product['id']}").json()[
            "content"
        ]["title"]
        == "杭州双人功夫茶体验"
    )

    rollback = client.post(
        f"/api/plugins/ai-store-brain/executions/{execution['id']}/rollback"
    )
    assert rollback.status_code == 201
    assert rollback.json()["changes"][0]["proposedValue"] == "双人下午茶"


def test_approval_fails_closed_when_synced_baseline_changed(client: TestClient) -> None:
    product = seed_product(client)
    plan = title_plan_ready_for_approval(client, product)
    approval = client.post(
        f"/api/plugins/ai-store-brain/plans/{plan['id']}/submit"
    ).json()

    changed = snapshot_payload()
    changed["products"][0]["content"]["title"] = "人工已修改标题"
    run = create_sync(client, include_metrics=False)
    assert (
        client.post(
            f"/api/plugins/ai-store-brain/sync-runs/{run['id']}/ingest",
            json=changed,
        ).status_code
        == 200
    )

    response = client.post(
        f"/api/plugins/ai-store-brain/approvals/{approval['id']}/decision",
        json={
            "confirmed": True,
            "decision": "approve",
            "expectedPlanFingerprint": plan["baseline"]["fingerprint"],
        },
    )
    assert response.status_code == 409
    assert response.json()["code"] == "BASELINE_CONFLICT"


def test_approved_schedule_is_leased_once_and_completes_only_after_verified_write(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = seed_product(client)
    plan = title_plan_ready_for_approval(client, product)
    approval = client.post(
        f"/api/plugins/ai-store-brain/plans/{plan['id']}/submit"
    ).json()
    clock_value = {"now": datetime.now(UTC)}
    service = StoreBrainService(default_database(), clock=lambda: clock_value["now"])
    monkeypatch.setattr(plugin_api, "_service", lambda: service)
    execute_at = clock_value["now"] + timedelta(minutes=2)

    scheduled_response = client.post(
        f"/api/plugins/ai-store-brain/approvals/{approval['id']}/schedule",
        json={
            "confirmed": True,
            "executeAt": execute_at.isoformat(),
            "expectedPlanFingerprint": plan["baseline"]["fingerprint"],
            "note": "已核对测试商品，预约单字段标题执行",
        },
    )
    assert scheduled_response.status_code == 201, scheduled_response.text
    scheduled = scheduled_response.json()
    assert scheduled["status"] == "pending"
    assert (
        client.get(f"/api/plugins/ai-store-brain/approvals/{approval['id']}").json()[
            "status"
        ]
        == "approved"
    )

    early = client.post("/api/plugins/ai-store-brain/scheduled-executions/claim").json()
    assert early["item"] is None
    assert early["nextDueAt"] == scheduled["executeAt"]

    clock_value["now"] = execute_at + timedelta(seconds=1)
    repeated = client.post(
        f"/api/plugins/ai-store-brain/approvals/{approval['id']}/schedule",
        json={
            "confirmed": True,
            "executeAt": execute_at.isoformat(),
            "expectedPlanFingerprint": plan["baseline"]["fingerprint"],
        },
    )
    assert repeated.status_code == 201
    assert repeated.json()["id"] == scheduled["id"]
    claimed = client.post(
        "/api/plugins/ai-store-brain/scheduled-executions/claim"
    ).json()
    assert claimed["item"]["status"] == "executing"
    execution = claimed["preparedExecution"]
    authorization = execution["authorization"]

    assert (
        client.post(
            f"/api/plugins/ai-store-brain/executions/{execution['id']}/authorize",
            json=authorization_payload(authorization),
        ).status_code
        == 200
    )
    result = {
        "baselineFingerprint": plan["baseline"]["fingerprint"],
        "executionId": execution["id"],
        "fieldResults": [
            {
                "errorCode": None,
                "field": "title",
                "status": "succeeded",
                "verifiedAt": clock_value["now"].isoformat(),
            }
        ],
        "idempotencyKey": authorization["idempotencyKey"],
        "postWriteContent": {
            **product["content"],
            "title": "杭州双人功夫茶体验",
        },
        "preWriteContent": product["content"],
    }
    assert (
        client.post(
            f"/api/plugins/ai-store-brain/executions/{execution['id']}/verify",
            json={"authorizationToken": authorization["token"], "result": result},
        ).json()["status"]
        == "succeeded"
    )
    completed = client.post(
        f"/api/plugins/ai-store-brain/scheduled-executions/{scheduled['id']}/complete",
        json={
            "executionId": execution["id"],
            "succeeded": True,
        },
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["item"]["status"] == "succeeded"
    assert completed.json()["nextDueAt"] is None
    listed = client.get("/api/plugins/ai-store-brain/scheduled-executions").json()
    assert listed["items"][0]["status"] == "succeeded"
