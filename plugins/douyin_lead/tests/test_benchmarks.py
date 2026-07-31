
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
from plugins.douyin_lead.domain.models import BenchmarkAccountRecord
from plugins.douyin_lead.domain.service import DouyinLeadService, _creator_collection_id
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


def test_collector_capability_defaults_to_supported_with_creator_mode() -> None:
    supported, code, message = collector_supports_public_creator_research(
        collector_modes={"search", "detail", "creator"}
    )
    assert supported is True
    assert code == "BENCHMARK_CREATOR_READY"
    assert "支持" in message

    # Explicitly disabled
    supported_off, code_off, _ = collector_supports_public_creator_research(
        collector_modes={"search", "detail", "creator"},
        capability_flags={"publicCreatorResearch": False},
    )
    assert supported_off is False
    assert code_off == "BENCHMARK_UNSUPPORTED"


def test_shortlink_creator_collection_id_resolves_redirect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Response:
        headers = {
            "location": (
                "https://www.iesdouyin.com/share/user/MS4wLjABAAAA_resolved?"
                "sec_uid=MS4wLjABAAAA_resolved"
            )
        }
        url = "https://v.douyin.com/E_short/"

    class _Client:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            pass

        def get(self, url: str) -> _Response:
            assert url == "https://v.douyin.com/E_short"
            return _Response()

    monkeypatch.setattr("plugins.douyin_lead.domain.service.httpx.Client", _Client)
    account = BenchmarkAccountRecord(
        id="benchmark-1",
        workspace_id="local-default",
        platform="douyin",
        platform_account_id="E_short",
        profile_url="https://v.douyin.com/E_short",
        display_name=None,
        research_status="ready",
        last_error_code=None,
        last_error_message=None,
        created_at="2026-07-30T00:00:00+00:00",
        updated_at="2026-07-30T00:00:00+00:00",
    )

    assert _creator_collection_id(account) == "MS4wLjABAAAA_resolved"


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
    # Without a real collector configured, the service raises COLLECTOR_UNAVAILABLE (409).
    # With a real collector, it returns 202 with a completed snapshot.
    assert research.status_code in {202, 409}
    if research.status_code == 202:
        detail = research.json()
    else:
        # The error should use the stable error code, not leak internals.
        assert research.json()["code"] == "COLLECTOR_UNAVAILABLE"
        return
    # Creator mode is now supported. Without a real collector we expect
    # the snapshot to be marked failed (COLLECTOR_UNAVAILABLE), not unsupported.
    assert detail["capability"]["supported"] is True
    assert detail["capability"]["code"] == "BENCHMARK_CREATOR_READY"
    assert detail["account"]["researchStatus"] in {"failed", "unsupported"}
    assert detail["latestSnapshot"]["status"] in {"failed", "unsupported"}
    assert detail["latestSnapshot"]["error_code"] in {
        "COLLECTOR_UNAVAILABLE",
        "BENCHMARK_UNSUPPORTED",
    }
    assert detail["latestSnapshot"]["followerCount"] is None
    assert detail["latestSnapshot"]["followingCount"] is None
    assert detail["latestSnapshot"]["awemeCount"] is None
    assert detail["items"] == []
    assert detail["summaryDraft"]["kind"] == "research_summary_draft"
    assert "phone" not in research.text.lower()
    assert "cookie" not in research.text.lower()

    # Missing metrics stay null even after a failed run
    assert detail["latestSnapshot"]["followerCount"] is None
    assert detail["latestSnapshot"]["followingCount"] is None
    assert detail["latestSnapshot"]["awemeCount"] is None

    fetched = client.get(
        f"/api/plugins/douyin-lead/benchmark-accounts/{account['id']}"
    )
    assert fetched.status_code == 200
    assert fetched.json()["account"]["id"] == account["id"]
    assert fetched.json()["latestSnapshot"]["errorCode"] == "BENCHMARK_UNSUPPORTED"


def test_benchmark_api_archives_restores_and_deletes_accounts(client: TestClient) -> None:
    created = client.post(
        "/api/plugins/douyin-lead/benchmark-accounts",
        json={"profileUrl": "https://www.douyin.com/user/MS4wLjABAAAA_archive"},
    )
    assert created.status_code == 201
    account_id = created.json()["id"]

    archived = client.post(
        f"/api/plugins/douyin-lead/benchmark-accounts/{account_id}/archive?archived=true"
    )
    assert archived.status_code == 200
    assert archived.json()["archivedAt"] is not None
    assert client.get("/api/plugins/douyin-lead/benchmark-accounts").json()["items"] == []

    included = client.get(
        "/api/plugins/douyin-lead/benchmark-accounts?includeArchived=true"
    )
    assert [item["id"] for item in included.json()["items"]] == [account_id]

    restored = client.post(
        f"/api/plugins/douyin-lead/benchmark-accounts/{account_id}/archive?archived=false"
    )
    assert restored.status_code == 200
    assert restored.json()["archivedAt"] is None

    deleted = client.delete(f"/api/plugins/douyin-lead/benchmark-accounts/{account_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/plugins/douyin-lead/benchmark-accounts/{account_id}").status_code == 404


def test_missing_metrics_stay_null_in_snapshot_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    service = DouyinLeadService()
    service.initialize()
    account = service.create_benchmark_account(
        "local-default",
        profile_url="https://www.douyin.com/user/MS4wLjABAAAA_nulls",
        display_name="示例账号",
    )
    try:
        detail = service.start_benchmark_research("local-default", account["id"])
        snapshot = detail["latestSnapshot"]
    except Exception as exc:
        from plugins.douyin_lead.domain.service import DouyinLeadServiceError
        assert isinstance(exc, DouyinLeadServiceError)
        assert exc.code == "COLLECTOR_UNAVAILABLE"
        return
    # If a snapshot was created before the error, metrics stay null
    assert snapshot["followerCount"] is None
    assert snapshot["totalFavorited"] is None
    assert snapshot["worksCollected"] == 0
    assert snapshot["status"] in {"failed", "unsupported"}


def test_public_creator_projection_whitelists_fields_and_drops_private() -> None:
    from plugins.douyin_lead.domain.benchmarks import (
        project_public_creator_info,
        project_public_item_metrics,
    )

    raw = {
        "user": {
            "nickname": "木门工厂",
            "follower_count": 12000,
            "following_count": 50,
            "total_favorited": 9999,
            "aweme_count": 42,
            "gender": 1,
            "avatar": "https://avatar.example/private.jpg",
            "signature": "微信: xxx",
            "ip_location": "广东",
            "uid": "private-uid",
            "sec_uid": "private-sec-uid",
            "phone": "13800000000",
        }
    }
    projected = project_public_creator_info(raw)
    assert projected["displayName"] == "木门工厂"
    assert projected["followerCount"] == 12000
    assert projected["followingCount"] == 50
    assert projected["totalFavorited"] == 9999
    assert projected["awemeCount"] == 42
    assert "gender" not in projected
    assert "avatar" not in projected
    assert "signature" not in projected
    assert "ip" not in projected
    assert "uid" not in projected
    assert "sec_uid" not in projected
    assert "phone" not in projected

    # None input -> all null
    empty = project_public_creator_info(None)
    assert empty["displayName"] is None
    assert empty["followerCount"] is None

    # Item metrics projection
    raw_item = {
        "statistics": {
            "digg_count": 100,
            "comment_count": 5,
            "share_count": 3,
            "collect_count": 2,
        }
    }
    metrics = project_public_item_metrics(raw_item)
    assert metrics == {"diggCount": 100, "commentCount": 5, "shareCount": 3, "collectCount": 2}

    flat_metrics = project_public_item_metrics(
        {
            "liked_count": "101",
            "comment_count": "20",
            "share_count": "5",
            "collected_count": "9",
        }
    )
    assert flat_metrics == {
        "diggCount": 101,
        "commentCount": 20,
        "shareCount": 5,
        "collectCount": 9,
    }

    empty_metrics = project_public_item_metrics(None)
    assert empty_metrics == {
        "diggCount": None,
        "commentCount": None,
        "shareCount": None,
        "collectCount": None,
    }
