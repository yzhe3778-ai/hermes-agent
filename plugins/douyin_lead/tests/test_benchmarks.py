
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from plugins.douyin_lead.dashboard import plugin_api
from plugins.douyin_lead.dashboard.plugin_api import router
from plugins.douyin_lead.domain.benchmarks import (
    BenchmarkValidationError,
    canonical_public_douyin_profile_url,
    collector_supports_public_creator_research,
)
from plugins.douyin_lead.domain.service import DouyinLeadService
from plugins.douyin_lead.storage.database import DouyinLeadDatabase


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    monkeypatch.setattr(plugin_api, "_ensure_collector_ready", lambda: None)
    app = FastAPI()
    app.include_router(router, prefix="/api/plugins/douyin-lead")
    return TestClient(app)


def test_public_profile_url_accepts_https_user_home_and_rejects_private_shapes() -> None:
    target = canonical_public_douyin_profile_url(
        "https://www.douyin.com/user/MS4wLjABAAAA_demo?from=search"
    )
    assert target.profile_url == "https://www.douyin.com/user/MS4wLjABAAAA_demo"
    assert target.platform_account_id == "MS4wLjABAAAA_demo"

    with pytest.raises(BenchmarkValidationError) as not_https:
        canonical_public_douyin_profile_url("http://www.douyin.com/user/abc")
    assert not_https.value.code == "BENCHMARK_NOT_PUBLIC"

    with pytest.raises(BenchmarkValidationError) as video:
        canonical_public_douyin_profile_url("https://www.douyin.com/video/123")
    assert video.value.code == "BENCHMARK_NOT_PUBLIC"


def test_collector_capability_defaults_to_unsupported_without_creator_mode() -> None:
    supported, code, message = collector_supports_public_creator_research(
        collector_modes={"search", "detail"}
    )
    assert supported is False
    assert code == "BENCHMARK_UNSUPPORTED"
    assert "不会伪造" in message or "不支持" in message


def test_benchmark_api_saves_account_and_honestly_marks_unsupported_research(
    client: TestClient,
) -> None:
    created = client.post(
        "/api/plugins/douyin-lead/benchmark-accounts",
        json={
            "profileUrl": "https://www.douyin.com/user/MS4wLjABAAAA_demo",
            "displayName": "木门工厂老周",
        },
    )
    assert created.status_code == 201
    account = created.json()
    assert account["profileUrl"] == "https://www.douyin.com/user/MS4wLjABAAAA_demo"
    assert account["displayName"] == "木门工厂老周"
    assert account["researchStatus"] == "ready"
    assert "cookie" not in created.text.lower()

    listed = client.get("/api/plugins/douyin-lead/benchmark-accounts")
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 1

    research = client.post(
        f"/api/plugins/douyin-lead/benchmark-accounts/{account['id']}/runs"
    )
    assert research.status_code == 202
    detail = research.json()
    assert detail["capability"]["supported"] is False
    assert detail["capability"]["code"] == "BENCHMARK_UNSUPPORTED"
    assert detail["account"]["researchStatus"] == "unsupported"
    assert detail["latestSnapshot"]["status"] == "unsupported"
    assert detail["latestSnapshot"]["followerCount"] is None
    assert detail["latestSnapshot"]["followingCount"] is None
    assert detail["latestSnapshot"]["awemeCount"] is None
    assert detail["items"] == []
    assert detail["summaryDraft"]["kind"] == "research_summary_draft"
    assert "phone" not in research.text.lower()
    assert "cookie" not in research.text.lower()

    fetched = client.get(
        f"/api/plugins/douyin-lead/benchmark-accounts/{account['id']}"
    )
    assert fetched.status_code == 200
    assert fetched.json()["account"]["id"] == account["id"]
    assert fetched.json()["latestSnapshot"]["errorCode"] == "BENCHMARK_UNSUPPORTED"


def test_missing_metrics_stay_null_in_snapshot_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    service = DouyinLeadService()
    service.initialize()
    account = service.create_benchmark_account(
        "local-default",
        profile_url="https://www.douyin.com/user/MS4wLjABAAAA_nulls",
        display_name="示例账号",
    )
    detail = service.start_benchmark_research("local-default", account["id"])
    snapshot = detail["latestSnapshot"]
    assert snapshot["followerCount"] is None
    assert snapshot["totalFavorited"] is None
    assert snapshot["worksCollected"] == 0
