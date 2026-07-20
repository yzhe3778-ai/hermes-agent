from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from plugins.ai_store_brain.dashboard import plugin_api
from plugins.ai_store_brain.adapters.cron import HermesCronAdapter
from plugins.ai_store_brain.domain.service import (
    StoreBrainService,
    StoreBrainServiceError,
    default_database,
)

from .test_m0_api import client, create_sync, snapshot_payload
from .test_m1_analytics import snapshot_with_store_metric


class FakeCron:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.removed: list[str] = []

    def remove(self, cron_job_id: str) -> bool:
        self.removed.append(cron_job_id)
        return True

    def upsert(self, **input_value: object) -> dict:
        self.calls.append(input_value)
        return {
            "cron_job_id": "cron-store-brain-1",
            "enabled": input_value["enabled"],
            "next_run_at": "2026-07-21T01:00:00Z" if input_value["enabled"] else None,
        }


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


def ingest_metric_period(
    client: TestClient,
    *,
    captured_at: str,
    range_from: str,
    range_to: str,
    conversion_rate: float,
) -> None:
    run_response = client.post(
        "/api/plugins/ai-store-brain/sync-runs",
        json={
            "range": {
                "from": range_from,
                "to": range_to,
                "timezone": "Asia/Shanghai",
            },
            "resources": ["account", "stores", "products", "business_metrics"],
            "storeId": "store-1",
        },
    )
    assert run_response.status_code == 201
    payload = snapshot_payload()
    payload["capturedAt"] = captured_at
    payload["metrics"] = [
        {
            "conversionRate": conversion_rate,
            "grossMerchandiseValueFen": 120_000,
            "impressions": 1_000,
            "orders": 12,
            "platformProductId": "product-platform-1",
            "range": {
                "from": range_from,
                "to": range_to,
                "timezone": "Asia/Shanghai",
            },
            "refunds": 0,
            "storeId": "store-1",
            "unitPriceFen": 10_000,
            "visitors": 120,
        }
    ]
    ingested = client.post(
        f"/api/plugins/ai-store-brain/sync-runs/{run_response.json()['id']}/ingest",
        json=payload,
    )
    assert ingested.status_code == 200, ingested.text


def test_patrol_maps_to_hermes_cron_is_idempotent_and_never_writes_platform(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_product(client)
    fake_cron = FakeCron()
    service = StoreBrainService(
        default_database(),
        cron=fake_cron,  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 7, 20, 12, tzinfo=UTC),
    )
    monkeypatch.setattr(plugin_api, "_service", lambda: service)

    schedule = client.put(
        "/api/plugins/ai-store-brain/schedules/store-1",
        json={
            "cronExpression": "0 9 * * *",
            "enabled": True,
            "timezone": "Asia/Shanghai",
        },
    )
    assert schedule.status_code == 200
    assert schedule.json()["cronJobId"] == "cron-store-brain-1"
    assert schedule.json()["nextRunAt"] == "2026-07-21T01:00:00Z"
    assert fake_cron.calls == [
        {
            "cron_job_id": None,
            "enabled": True,
            "schedule": "0 9 * * *",
            "store_id": "store-1",
        }
    ]

    run = client.post("/api/plugins/ai-store-brain/runs", json={"storeId": "store-1"})
    assert run.status_code == 201
    assert run.json()["status"] == "succeeded"
    assert run.json()["diagnosesCreated"] > 0
    assert run.json()["traceId"].startswith("trace_")
    assert run.json()["modelRef"] == "local_rule_engine"
    assert run.json()["costFen"] == 0
    assert run.json()["durationMs"] >= 0
    assert run.json()["steps"][0]["name"] == "data_freshness"
    assert run.json()["steps"][0]["status"] == "succeeded"
    assert any(step["name"] == "diagnose_product" for step in run.json()["steps"])
    report = client.get(f"/api/plugins/ai-store-brain/reports/{run.json()['id']}")
    assert report.status_code == 200
    assert report.json()["runId"] == run.json()["id"]
    assert report.json()["dataAsOf"] == "2026-07-20T00:00:00Z"
    assert report.json()["metricCompleteness"] == {
        "authorizedProductCount": 0,
        "storeAggregateAvailable": False,
        "totalProductCount": 1,
    }
    assert report.json()["range"] is None
    assert 0 < len(report.json()["priorities"]) <= 3
    assert "cookie" not in str(report.json()).lower()
    assert "token" not in str(report.json()).lower()
    assert "dom" not in str(report.json()).lower()

    with default_database().transaction() as conn:
        conn.execute(
            """
            INSERT INTO patrol_runs(
                id, workspace_id, schedule_id, status, created_at
            ) VALUES ('patrol_run_active', 'local-default', ?, 'running', '2026-07-20T12:01:00Z')
            """,
            (schedule.json()["id"],),
        )
    repeated = client.post(
        "/api/plugins/ai-store-brain/runs", json={"storeId": "store-1"}
    )
    assert repeated.status_code == 201
    assert repeated.json()["id"] == "patrol_run_active"
    incomplete_report = client.get(
        "/api/plugins/ai-store-brain/reports/patrol_run_active"
    )
    assert incomplete_report.status_code == 409
    cursor_page = client.get(
        "/api/plugins/ai-store-brain/runs",
        params={
            "scheduleId": schedule.json()["id"],
            "cursor": repeated.json()["id"],
            "limit": 1,
        },
    )
    assert cursor_page.status_code == 200

    with default_database().transaction() as conn:
        conn.execute(
            "UPDATE patrol_runs SET status = 'succeeded', completed_at = '2026-07-20T12:02:00Z' WHERE id = 'patrol_run_active'"
        )
    deleted = client.delete("/api/plugins/ai-store-brain/schedules/store-1")
    assert deleted.status_code == 200
    assert deleted.json() is True
    assert fake_cron.removed == ["cron-store-brain-1"]
    with default_database().connection() as conn:
        retained = conn.execute(
            "SELECT enabled, cron_job_id FROM patrol_schedules WHERE id = ?",
            (schedule.json()["id"],),
        ).fetchone()
    assert retained["enabled"] == 0
    assert retained["cron_job_id"] is None

    audits = client.get("/api/plugins/ai-store-brain/audit-events").json()["items"]
    cursor_page = client.get(
        "/api/plugins/ai-store-brain/audit-events",
        params={"cursor": audits[0]["id"], "limit": 1},
    )
    assert cursor_page.status_code == 200
    patrol_audit = next(item for item in audits if item["action"] == "patrol.run")
    assert "未配置任何自动平台写入" in patrol_audit["summary"]
    assert patrol_audit["correlationId"] == run.json()["traceId"]
    assert "cookie" not in str(audits).lower()
    assert "token" not in str(audits).lower()


def test_patrol_records_stale_and_analysis_failures_without_platform_writes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_product(client)
    fake_cron = FakeCron()
    stale_service = StoreBrainService(
        default_database(),
        cron=fake_cron,  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 7, 22, 12, tzinfo=UTC),
    )
    monkeypatch.setattr(plugin_api, "_service", lambda: stale_service)
    schedule = client.put(
        "/api/plugins/ai-store-brain/schedules/store-1",
        json={
            "cronExpression": "0 9 * * *",
            "enabled": True,
            "timezone": "Asia/Shanghai",
        },
    ).json()

    stale = client.post("/api/plugins/ai-store-brain/runs", json={"storeId": "store-1"})
    assert stale.status_code == 409
    assert stale.json()["code"] == "DATA_STALE"
    stale_runs = client.get(
        "/api/plugins/ai-store-brain/runs",
        params={"scheduleId": schedule["id"]},
    ).json()["items"]
    assert stale_runs[0]["status"] == "failed"
    assert stale_runs[0]["errorCode"] == "DATA_STALE"
    assert stale_runs[0]["steps"][-1]["name"] == "data_freshness"
    assert stale_runs[0]["steps"][-1]["status"] == "failed"

    with default_database().transaction() as conn:
        conn.execute(
            "UPDATE products SET freshness_at = '2026-07-22T12:00:00Z' WHERE workspace_id = 'local-default'"
        )
    failing_service = StoreBrainService(
        default_database(),
        cron=fake_cron,  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 7, 22, 12, tzinfo=UTC),
    )

    def fail_diagnosis(_workspace_id: str, _product_id: str) -> dict:
        raise StoreBrainServiceError(
            "PLATFORM_READ_FAILED", "结构化诊断失败。", status=503
        )

    monkeypatch.setattr(failing_service, "regenerate_diagnoses", fail_diagnosis)
    monkeypatch.setattr(plugin_api, "_service", lambda: failing_service)
    failed = client.post(
        "/api/plugins/ai-store-brain/runs", json={"storeId": "store-1"}
    )
    assert failed.status_code == 201
    assert failed.json()["status"] == "failed"
    assert failed.json()["errorCode"] == "PLATFORM_READ_FAILED"
    assert failed.json()["steps"][-1]["status"] == "failed"
    assert "cookie" not in str(failed.json()).lower()
    assert "token" not in str(failed.json()).lower()


def test_patrol_report_prefers_authorized_store_aggregate_metrics(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sync = create_sync(client)
    ingested = client.post(
        f"/api/plugins/ai-store-brain/sync-runs/{sync['id']}/ingest",
        json=snapshot_with_store_metric(),
    )
    assert ingested.status_code == 200

    service = StoreBrainService(
        default_database(),
        cron=FakeCron(),  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 7, 20, 12, tzinfo=UTC),
    )
    monkeypatch.setattr(plugin_api, "_service", lambda: service)
    schedule = client.put(
        "/api/plugins/ai-store-brain/schedules/store-1",
        json={
            "cronExpression": "0 9 * * *",
            "enabled": True,
            "timezone": "Asia/Shanghai",
        },
    )
    assert schedule.status_code == 200
    run = client.post("/api/plugins/ai-store-brain/runs", json={"storeId": "store-1"})
    assert run.status_code == 201

    report = client.get(
        f"/api/plugins/ai-store-brain/reports/{run.json()['id']}"
    ).json()
    assert report["metricCompleteness"]["storeAggregateAvailable"] is True
    assert report["summary"]["grossMerchandiseValueFen"] == 83_780
    assert report["summary"]["orders"] == 11
    assert report["summary"]["verifiedAmountFen"] == 1_880
    assert report["summary"]["refundAmountFen"] == 78_900
    assert report["range"]["from"] == "2026-07-13T00:00:00Z"


def test_experiment_requires_verified_execution_and_audit_is_append_only(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = seed_product(client)
    service = StoreBrainService(
        default_database(),
        cron=FakeCron(),  # type: ignore[arg-type]
        clock=lambda: datetime(2026, 7, 20, 12, tzinfo=UTC),
    )
    monkeypatch.setattr(plugin_api, "_service", lambda: service)
    plan = client.post(
        "/api/plugins/ai-store-brain/plans",
        json={
            "diagnosisIds": [],
            "fields": ["title"],
            "productId": product["id"],
        },
    ).json()

    denied = client.post(
        "/api/plugins/ai-store-brain/experiments", json={"planId": plan["id"]}
    )
    assert denied.status_code == 409

    with default_database().transaction() as conn:
        conn.execute(
            "UPDATE optimization_plans SET status = 'executed' WHERE id = ?",
            (plan["id"],),
        )
    without_baseline = client.post(
        "/api/plugins/ai-store-brain/experiments", json={"planId": plan["id"]}
    )
    assert without_baseline.status_code == 409
    assert without_baseline.json()["code"] == "DATA_NOT_AUTHORIZED"

    ingest_metric_period(
        client,
        captured_at="2026-07-20T00:00:00Z",
        range_from="2026-07-13T00:00:00Z",
        range_to="2026-07-20T00:00:00Z",
        conversion_rate=0.1,
    )
    created = client.post(
        "/api/plugins/ai-store-brain/experiments", json={"planId": plan["id"]}
    )
    assert created.status_code == 201
    assert created.json()["status"] == "running"
    listed = client.get(
        "/api/plugins/ai-store-brain/experiments",
        params={"productId": product["id"]},
    ).json()
    assert listed["items"] == [created.json()]
    cursor_page = client.get(
        "/api/plugins/ai-store-brain/experiments",
        params={
            "productId": product["id"],
            "cursor": created.json()["id"],
            "limit": 1,
        },
    )
    assert cursor_page.status_code == 200

    too_early = client.post(
        f"/api/plugins/ai-store-brain/experiments/{created.json()['id']}/complete",
        json={"decision": "keep", "note": "实验期尚无新数据"},
    )
    assert too_early.status_code == 409
    assert too_early.json()["code"] == "DATA_STALE"

    ingest_metric_period(
        client,
        captured_at="2026-07-27T00:00:00Z",
        range_from="2026-07-20T00:00:01Z",
        range_to="2026-07-27T00:00:00Z",
        conversion_rate=0.12,
    )

    reviewed = client.post(
        f"/api/plugins/ai-store-brain/experiments/{created.json()['id']}/complete",
        json={"decision": "keep", "note": "样本期较短，继续观察"},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "completed"
    assert "不能证明" in reviewed.json()["result"]["interpretation"]
    assert reviewed.json()["result"]["decision"] == "keep"

    with pytest.raises(sqlite3.IntegrityError):
        with default_database().transaction() as conn:
            audit_id = conn.execute("SELECT id FROM audit_events LIMIT 1").fetchone()[0]
            conn.execute(
                "UPDATE audit_events SET summary = 'tampered' WHERE id = ?", (audit_id,)
            )


def test_cron_adapter_uses_existing_profile_scoped_jobs_and_read_only_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import cron.jobs

    captured: dict = {}

    def create_job(**payload: object) -> dict:
        captured.update(payload)
        return {"enabled": True, "id": "cron-1", "next_run_at": "2026-07-21T01:00:00Z"}

    monkeypatch.setattr(cron.jobs, "create_job", create_job)
    monkeypatch.setattr(cron.jobs, "resume_job", lambda _job_id: None)
    monkeypatch.setattr(cron.jobs, "pause_job", lambda _job_id, reason=None: None)
    monkeypatch.setattr(cron.jobs, "update_job", lambda _job_id, _updates: None)

    result = HermesCronAdapter().upsert(
        cron_job_id=None,
        schedule="0 9 * * *",
        store_id="store-1",
        enabled=True,
    )

    assert result["cron_job_id"] == "cron-1"
    assert captured["skills"] == ["ai-store-brain:ai-store-brain-analysis"]
    assert captured["deliver"] == "local"
    assert "ai-store-brain:ai-store-brain-analysis" in str(captured["prompt"])
    assert "Never write to Douyin Life" in str(captured["prompt"])
    assert "--store-id store-1" in str(captured["prompt"])
