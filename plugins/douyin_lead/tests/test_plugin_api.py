import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from plugins.douyin_lead.dashboard.plugin_api import router


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    app = FastAPI()
    app.include_router(router, prefix="/api/plugins/douyin-lead")
    return TestClient(app)


def _job_payload(*, poc: bool = True) -> dict:
    return {
        "kind": "keyword_search",
        "query": {
            "commentsPerWork": 20,
            "excludedKeywords": [],
            "keywords": ["木门 装修"],
            "language": "zh-CN",
            "poc": poc,
            "replyTone": "helpful",
            "targetAudience": "有明确装修需求的公开评论用户",
            "worksLimit": 3,
        },
    }


def test_health_is_safe_and_initializes_isolated_database(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = client.get("/api/plugins/douyin-lead/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["checks"]["database"]["state"] == "ready"
    serialized = response.text.lower()
    assert "cookie" not in serialized
    assert "token" not in serialized
    assert "cdp" not in serialized
    hermes_home = Path(os.environ["HERMES_HOME"])
    assert (hermes_home / "douyin-lead" / "douyin_lead.db").exists()
    assert not (hermes_home / "state.db").exists()


def test_job_create_list_get_start_and_cancel(client: TestClient) -> None:
    created_response = client.post("/api/plugins/douyin-lead/jobs", json=_job_payload())
    assert created_response.status_code == 201
    created = created_response.json()
    assert created["status"] == "draft"
    assert created["workspaceId"] == "local-default"
    job_id = created["id"]

    listed = client.get("/api/plugins/douyin-lead/jobs").json()
    assert [item["id"] for item in listed["items"]] == [job_id]
    assert listed["nextCursor"] is None

    fetched = client.get(f"/api/plugins/douyin-lead/jobs/{job_id}")
    assert fetched.status_code == 200
    assert fetched.json() == created

    queued = client.post(f"/api/plugins/douyin-lead/jobs/{job_id}/start")
    assert queued.status_code == 200
    assert queued.json()["status"] == "queued"

    cancelled = client.post(f"/api/plugins/douyin-lead/jobs/{job_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    repeated_cancel = client.post(f"/api/plugins/douyin-lead/jobs/{job_id}/cancel")
    assert repeated_cancel.status_code == 409
    assert repeated_cancel.json()["code"] == "INVALID_STATE_TRANSITION"


def test_workspace_scope_cannot_be_supplied_by_body(client: TestClient) -> None:
    body = _job_payload()
    body["workspaceId"] = "attacker-workspace"

    response = client.post("/api/plugins/douyin-lead/jobs", json=body)

    assert response.status_code == 422


def test_unlicensed_mode_rejects_non_poc_or_oversized_jobs(client: TestClient) -> None:
    non_poc = client.post("/api/plugins/douyin-lead/jobs", json=_job_payload(poc=False))
    assert non_poc.status_code == 403
    assert non_poc.json()["code"] == "LICENSE_NOT_AUTHORIZED"

    oversized = _job_payload()
    oversized["query"]["worksLimit"] = 4
    too_many = client.post("/api/plugins/douyin-lead/jobs", json=oversized)
    assert too_many.status_code == 403
    assert too_many.json()["code"] == "LICENSE_NOT_AUTHORIZED"


def test_unknown_job_returns_stable_not_found(client: TestClient) -> None:
    response = client.get("/api/plugins/douyin-lead/jobs/job_missing")

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_config_update_persists_only_validated_non_secret_fields(client: TestClient) -> None:
    updated = client.put(
        "/api/plugins/douyin-lead/config",
        json={"collectorBaseUrl": "http://127.0.0.1:9090/"},
    )

    assert updated.status_code == 200
    assert updated.json()["collectorConfigured"] is True
    assert updated.json()["collectorOrigin"] == "http://127.0.0.1:9090"
    assert client.get("/api/plugins/douyin-lead/config").json() == updated.json()

    secret = client.put(
        "/api/plugins/douyin-lead/config",
        json={"cookie": "must-not-store"},
    )
    assert secret.status_code == 422
    assert "must-not-store" not in (Path(os.environ["HERMES_HOME"]) / "config.yaml").read_text()

    missing_authorization_ref = client.put(
        "/api/plugins/douyin-lead/config",
        json={"commercialUseAuthorized": True},
    )
    assert missing_authorization_ref.status_code == 422
    assert missing_authorization_ref.json()["code"] == "INVALID_REQUEST"
