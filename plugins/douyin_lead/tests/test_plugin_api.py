import base64
import os
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from plugins.douyin_lead.dashboard import plugin_api
from plugins.douyin_lead.dashboard.plugin_api import router
from plugins.douyin_lead.adapters.collector import RawComment, RawContentItem
from plugins.douyin_lead.domain.drafts import DraftCandidate, DraftGenerationResult
from plugins.douyin_lead.domain.ingestion import IngestionService
from plugins.douyin_lead.domain.knowledge import KnowledgeStore
from plugins.douyin_lead.domain.live_lead_qualification import (
    LiveLeadQualificationService,
)
from plugins.douyin_lead.domain.scoring import LeadAnalysis
from plugins.douyin_lead.domain.service import DouyinLeadService
from plugins.douyin_lead.domain.sidecar_runtime import SidecarRuntimeError, SidecarStatus
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.raw_evidence import RawEvidenceStore
from plugins.douyin_lead.storage.repositories import (
    CollectionEventRepository,
    CollectionJobRepository,
    EvidenceRepository,
    LiveEventRepository,
    ProfileLookupRepository,
)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    monkeypatch.setattr(plugin_api, "_ensure_collector_ready", lambda: None)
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


def _video_job_payload(*, video_url: str = "https://www.douyin.com/video/7646665973897973043") -> dict:
    return {
        "kind": "video_comments",
        "query": {
            "commentsPerWork": 20,
            "language": "zh-CN",
            "poc": True,
            "replyTone": "helpful",
            "targetAudience": "对该作品表达明确需求的公开评论用户",
            "videoUrl": video_url,
            "worksLimit": 1,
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


def test_health_reports_attached_douyin_operator_browser_without_leaking_snapshot(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, dict]] = []

    def callback(tool_name: str, args: dict) -> dict:
        calls.append((tool_name, args))
        return {
            "desktop_browser": True,
            "element_count": 12,
            "snapshot": "Title: 抖音\nURL: https://www.douyin.com/\nInteractive elements:\n@e0 button 消息",
            "success": True,
            "title": "抖音",
            "url": "https://www.douyin.com/",
        }

    monkeypatch.setattr(
        plugin_api,
        "_resolve_desktop_browser_callback",
        lambda session_id, **_kwargs: callback if session_id == "desktop-session-1" else None,
    )

    response = client.get(
        "/api/plugins/douyin-lead/health",
        params={"operatorSessionId": "desktop-session-1"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["checks"]["operatorBrowser"] == {
        "code": "OPERATOR_BROWSER_READY",
        "message": "Hermes 内置浏览器已连接抖音，且未检测到登录提示。",
        "state": "ready",
    }
    assert calls == [("browser_snapshot", {})]
    assert "desktop-session-1" not in response.text
    assert "Interactive elements" not in response.text


def test_health_keeps_explicit_douyin_login_prompt_degraded(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        plugin_api,
        "_resolve_desktop_browser_callback",
        lambda _session_id, **_kwargs: lambda _tool_name, _args: {
            "desktop_browser": True,
            "element_count": 3,
            "snapshot": 'Title: 抖音\nURL: https://www.douyin.com/\n@e0 button text="登录"',
            "success": True,
            "title": "抖音",
            "url": "https://www.douyin.com/",
        },
    )

    response = client.get(
        "/api/plugins/douyin-lead/health",
        params={"operatorSessionId": "desktop-session-1"},
    )

    assert response.status_code == 200
    assert response.json()["checks"]["operatorBrowser"] == {
        "code": "OPERATOR_BROWSER_LOGIN_REQUIRED",
        "message": "抖音已打开，正在等待你手动完成登录。",
        "state": "degraded",
    }


def test_health_uses_a_short_operator_browser_probe_timeout(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, float]] = []

    def resolve_callback(
        session_id: str, *, request_timeout_seconds: float
    ):
        calls.append((session_id, request_timeout_seconds))
        return lambda _tool_name, _args: {
            "desktop_browser": True,
            "error": "Desktop browser did not respond",
            "success": False,
        }

    monkeypatch.setattr(
        plugin_api,
        "_resolve_desktop_browser_callback",
        resolve_callback,
    )

    response = client.get(
        "/api/plugins/douyin-lead/health",
        params={"operatorSessionId": "desktop-session-1"},
    )

    assert response.status_code == 200
    assert calls == [("desktop-session-1", 2.0)]
    assert response.json()["checks"]["operatorBrowser"] == {
        "code": "OPERATOR_BROWSER_UNAVAILABLE",
        "message": "操作浏览器未连接。请点击“打开操作浏览器”，保持抖音页面打开后重试。",
        "state": "degraded",
    }


def test_health_rejects_an_attached_non_douyin_page_as_operator_ready(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        plugin_api,
        "_resolve_desktop_browser_callback",
        lambda _session_id, **_kwargs: lambda _tool_name, _args: {
            "desktop_browser": True,
            "element_count": 20,
            "snapshot": "Title: Inbox",
            "success": True,
            "title": "Inbox",
            "url": "https://mail.google.com/mail/u/0/#inbox",
        },
    )

    response = client.get(
        "/api/plugins/douyin-lead/health",
        params={"operatorSessionId": "desktop-session-1"},
    )

    assert response.status_code == 200
    assert response.json()["checks"]["operatorBrowser"] == {
        "code": "OPERATOR_BROWSER_NOT_DOUYIN",
        "message": "内置浏览器已连接，但当前页面不是抖音。",
        "state": "degraded",
    }


def test_profile_lookup_create_and_list(client: TestClient) -> None:
    created = client.post(
        "/api/plugins/douyin-lead/profile-lookups",
        json={
            "nickname": "需要价格",
            "roomUrl": "https://live.douyin.com/20764739274",
        },
    )

    assert created.status_code == 201
    lookup = created.json()
    assert lookup["nickname"] == "需要价格"
    assert lookup["roomUrl"] == "https://live.douyin.com/20764739274"
    assert lookup["status"] == "queued"
    assert lookup["douyinId"] is None
    assert lookup["profileUrl"] is None

    listed = client.get(
        "/api/plugins/douyin-lead/profile-lookups", params={"limit": 10}
    )

    assert listed.status_code == 200
    assert listed.json() == {"items": [lookup], "nextCursor": None}


def test_profile_lookup_rejects_non_live_room_url(client: TestClient) -> None:
    response = client.post(
        "/api/plugins/douyin-lead/profile-lookups",
        json={"nickname": "需要价格", "roomUrl": "https://example.com/room"},
    )

    assert response.status_code == 422


def test_profile_lookup_detail_and_explicit_retry(client: TestClient) -> None:
    created = client.post(
        "/api/plugins/douyin-lead/profile-lookups",
        json={
            "nickname": "测试用户",
            "roomUrl": "https://live.douyin.com/123",
        },
    ).json()
    database = DouyinLeadDatabase(
        Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "douyin_lead.db"
    )
    repository = ProfileLookupRepository(database)
    repository.claim(
        workspace_id="local-default",
        lookup_id=created["id"],
    )
    repository.resolve(
        workspace_id="local-default",
        lookup_id=created["id"],
        status="blocked",
        failure_code="RISK_CONTROL",
        failure_message="页面出现风险提示",
    )

    detail = client.get(
        f"/api/plugins/douyin-lead/profile-lookups/{created['id']}"
    )
    retried = client.post(
        f"/api/plugins/douyin-lead/profile-lookups/{created['id']}/retry"
    )

    assert detail.status_code == 200
    assert detail.json()["status"] == "blocked"
    assert detail.json()["failureCode"] == "RISK_CONTROL"
    assert retried.status_code == 200
    assert retried.json()["status"] == "queued"
    assert retried.json()["attemptCount"] == 1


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


def test_video_comment_job_accepts_a_douyin_video_url(client: TestClient) -> None:
    response = client.post(
        "/api/plugins/douyin-lead/jobs", json=_video_job_payload()
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["kind"] == "video_comments"
    assert payload["query"]["videoUrl"] == (
        "https://www.douyin.com/video/7646665973897973043"
    )
    assert payload["query"]["worksLimit"] == 1


@pytest.mark.parametrize(
    "video_url",
    (
        "https://example.com/video/7646665973897973043",
        "https://www.douyin.com/user/MS4wLjABAAAA",
        "javascript:alert(1)",
    ),
)
def test_video_comment_job_rejects_non_video_urls(
    client: TestClient, video_url: str
) -> None:
    response = client.post(
        "/api/plugins/douyin-lead/jobs",
        json=_video_job_payload(video_url=video_url),
    )

    assert response.status_code == 422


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


def test_config_update_persists_only_validated_non_secret_fields(
    client: TestClient,
) -> None:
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
    assert (
        "must-not-store"
        not in (Path(os.environ["HERMES_HOME"]) / "config.yaml").read_text()
    )

    missing_authorization_ref = client.put(
        "/api/plugins/douyin-lead/config",
        json={"commercialUseAuthorized": True},
    )
    assert missing_authorization_ref.status_code == 422
    assert missing_authorization_ref.json()["code"] == "INVALID_REQUEST"


def test_start_returns_queued_state_and_dispatches_background_work(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = client.post("/api/plugins/douyin-lead/jobs", json=_job_payload()).json()
    dispatched: list[tuple[str, str]] = []
    monkeypatch.setattr(
        plugin_api,
        "_enqueue_job",
        lambda job_id, workspace_id: dispatched.append((job_id, workspace_id)),
    )

    response = client.post(f"/api/plugins/douyin-lead/jobs/{created['id']}/start")

    assert response.status_code == 200
    assert response.json()["status"] == "queued"
    assert dispatched == [(created["id"], "local-default")]


def test_start_keeps_job_in_draft_when_sidecar_cannot_become_ready(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = client.post("/api/plugins/douyin-lead/jobs", json=_job_payload()).json()

    def fail() -> None:
        raise SidecarRuntimeError(
            "SIDECAR_START_TIMEOUT",
            "MediaCrawler Sidecar 启动超时。",
            retryable=True,
        )

    monkeypatch.setattr(plugin_api, "_ensure_collector_ready", fail)

    response = client.post(f"/api/plugins/douyin-lead/jobs/{created['id']}/start")

    assert response.status_code == 409
    assert response.json() == {
        "code": "SIDECAR_START_TIMEOUT",
        "message": "MediaCrawler Sidecar 启动超时。",
        "retryable": True,
    }
    assert client.get(f"/api/plugins/douyin-lead/jobs/{created['id']}").json()["status"] == "draft"


def test_invalid_job_start_does_not_touch_sidecar(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    readiness_calls: list[str] = []
    monkeypatch.setattr(
        plugin_api,
        "_ensure_collector_ready",
        lambda: readiness_calls.append("ensure"),
    )

    missing = client.post("/api/plugins/douyin-lead/jobs/job-missing/start")
    created = client.post("/api/plugins/douyin-lead/jobs", json=_job_payload()).json()
    cancelled = client.post(f"/api/plugins/douyin-lead/jobs/{created['id']}/cancel")
    terminal = client.post(f"/api/plugins/douyin-lead/jobs/{created['id']}/start")

    assert missing.status_code == 404
    assert cancelled.status_code == 200
    assert terminal.status_code == 409
    assert terminal.json()["code"] == "INVALID_STATE_TRANSITION"
    assert readiness_calls == []


class _FakeSidecar:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self._status = SidecarStatus(
            service_state="stopped",
            crawler_state="unknown",
            ownership="none",
            pid=None,
            origin="http://127.0.0.1:18080",
            login_state="not_opened",
            message="采集服务未启动。",
        )

    def status(self) -> SidecarStatus:
        self.calls.append("status")
        return self._status

    def start(self) -> SidecarStatus:
        self.calls.append("start")
        return SidecarStatus(
            service_state="ready",
            crawler_state="idle",
            ownership="owned",
            pid=1234,
            origin=self._status.origin,
            login_state="not_opened",
            message="服务已就绪，当前空闲。",
        )

    def stop(self) -> SidecarStatus:
        self.calls.append("stop")
        return self._status

    def restart(self) -> SidecarStatus:
        self.calls.append("restart")
        return self.start()

    def open_login(self) -> dict[str, str]:
        self.calls.append("login")
        return {"loginState": "awaiting_user", "message": "请扫码登录。"}


def test_sidecar_lifecycle_and_login_routes_are_explicit_and_secret_free(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sidecar = _FakeSidecar()
    monkeypatch.setattr(plugin_api, "_sidecar", lambda: sidecar)

    status = client.get("/api/plugins/douyin-lead/collector/service")
    started = client.post("/api/plugins/douyin-lead/collector/service/start")
    restarted = client.post("/api/plugins/douyin-lead/collector/service/restart")
    stopped = client.post("/api/plugins/douyin-lead/collector/service/stop")
    login = client.post("/api/plugins/douyin-lead/collector/login/open")

    assert status.json()["serviceState"] == "stopped"
    assert started.json()["crawlerState"] == "idle"
    assert restarted.json()["ownership"] == "owned"
    assert stopped.json()["serviceState"] == "stopped"
    assert login.json()["loginState"] == "awaiting_user"
    assert sidecar.calls == ["status", "start", "restart", "start", "stop", "login"]
    serialized = " ".join(
        response.text for response in (status, started, restarted, stopped, login)
    ).lower()
    assert "cookie" not in serialized
    assert "token" not in serialized


def test_job_events_are_append_only_and_cursor_paginated(client: TestClient) -> None:
    created = client.post("/api/plugins/douyin-lead/jobs", json=_job_payload()).json()
    database = DouyinLeadDatabase(
        Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "douyin_lead.db"
    )
    events = CollectionEventRepository(database)
    events.append(
        workspace_id="local-default",
        collection_job_id=created["id"],
        event_type="runner.claimed",
        event_key="runner-claimed:test",
        payload={"safe": True},
    )
    events.append(
        workspace_id="local-default",
        collection_job_id=created["id"],
        event_type="collector.log",
        event_key="collector-log:test:1",
        payload={"message": "started"},
    )

    first = client.get(
        f"/api/plugins/douyin-lead/jobs/{created['id']}/events",
        params={"limit": 1},
    ).json()
    second = client.get(
        f"/api/plugins/douyin-lead/jobs/{created['id']}/events",
        params={"cursor": first["nextCursor"], "limit": 10},
    ).json()

    assert [item["eventType"] for item in first["items"]] == ["runner.claimed"]
    assert [item["eventType"] for item in second["items"]] == ["collector.log"]
    assert second["nextCursor"] == "2"

    invalid = client.get(
        f"/api/plugins/douyin-lead/jobs/{created['id']}/events",
        params={"cursor": "not-a-number"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "INVALID_REQUEST"


def test_completed_job_results_are_visible_and_exportable_as_real_xlsx(
    client: TestClient,
) -> None:
    created = client.post("/api/plugins/douyin-lead/jobs", json=_job_payload()).json()
    hermes_home = Path(os.environ["HERMES_HOME"])
    database = DouyinLeadDatabase(hermes_home / "douyin-lead" / "douyin_lead.db")
    jobs = CollectionJobRepository(database)
    jobs.transition(created["id"], expected="draft", target="queued")
    jobs.transition(created["id"], expected="queued", target="running")

    ingestion = IngestionService(
        database,
        RawEvidenceStore(hermes_home / "douyin-lead" / "raw"),
    )
    ingestion.ingest(
        job_id=created["id"],
        workspace_id="local-default",
        records=[
            RawContentItem(
                platform_item_id="work-result-1",
                url="https://www.douyin.com/video/work-result-1",
                author_id="creator-1",
                author_label="木门工厂老周",
                title="全屋木门怎么选",
                published_at=1752796800,
                source_keyword="木门 装修",
            ),
            RawComment(
                platform_comment_id="comment-result-1",
                platform_item_id="work-result-1",
                author_id="official-comment-user-id",
                author_label="准备装修的小林",
                text="最近在装修，想了解木门报价。",
                published_at=1752796810,
                parent_comment_id=None,
                author_id_kind="comment_user_id",
                author_visible_id="public_douyin_123",
                author_profile_url="https://www.douyin.com/user/public-profile-123",
                like_count=23,
            ),
        ],
        cursor="records:2",
    )
    jobs.transition(created["id"], expected="running", target="completed")

    works = client.get(
        f"/api/plugins/douyin-lead/jobs/{created['id']}/results",
        params={"kind": "works", "limit": 50},
    )
    comments = client.get(
        f"/api/plugins/douyin-lead/jobs/{created['id']}/results",
        params={"kind": "comments", "limit": 50},
    )

    assert works.status_code == 200
    assert works.json()["items"] == [
        {
            "authorId": "creator-1",
            "authorLabel": "木门工厂老周",
            "id": works.json()["items"][0]["id"],
            "platformItemId": "work-result-1",
            "publishedAt": "2025-07-18T00:00:00+00:00",
            "title": "全屋木门怎么选",
            "url": "https://www.douyin.com/video/work-result-1",
        }
    ]
    assert comments.status_code == 200
    assert comments.json()["items"][0]["text"] == "最近在装修，想了解木门报价。"
    assert comments.json()["items"][0]["authorId"] == "official-comment-user-id"
    assert comments.json()["items"][0]["authorIdKind"] == "comment_user_id"
    assert comments.json()["items"][0]["authorVisibleId"] == "public_douyin_123"
    assert comments.json()["items"][0]["authorProfileUrl"] == (
        "https://www.douyin.com/user/public-profile-123"
    )
    assert comments.json()["items"][0]["likeCount"] == 23
    assert comments.json()["items"][0]["contentItem"]["platformItemId"] == "work-result-1"
    assert comments.json()["nextCursor"] is None

    exported = client.post(
        f"/api/plugins/douyin-lead/jobs/{created['id']}/exports/xlsx"
    )
    assert exported.status_code == 200
    payload = exported.json()
    assert payload["filename"].endswith(".xlsx")
    assert payload["mimeType"] == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    workbook_bytes = base64.b64decode(payload["base64"], validate=True)
    with zipfile.ZipFile(BytesIO(workbook_bytes)) as workbook:
        names = set(workbook.namelist())
        assert "xl/workbook.xml" in names
        assert "xl/worksheets/sheet1.xml" in names
        workbook_xml = workbook.read("xl/workbook.xml").decode("utf-8")
        shared_text = " ".join(
            workbook.read(name).decode("utf-8")
            for name in names
            if name.startswith("xl/worksheets/")
        )
    assert "作品" in workbook_xml
    assert "评论" in workbook_xml
    assert "需求线索" in workbook_xml
    assert "全屋木门怎么选" in shared_text
    assert "最近在装修，想了解木门报价。" in shared_text


def test_xlsx_export_requires_a_completed_job(client: TestClient) -> None:
    created = client.post(
        "/api/plugins/douyin-lead/jobs",
        json=_video_job_payload(),
    ).json()

    exported = client.post(
        f"/api/plugins/douyin-lead/jobs/{created['id']}/exports/xlsx"
    )

    assert exported.status_code == 409
    assert exported.json()["code"] == "INVALID_STATE_TRANSITION"


def _seed_lead() -> tuple[DouyinLeadService, str]:
    service = DouyinLeadService()
    service.initialize()
    evidence = EvidenceRepository(service.database)
    content, _ = evidence.put_content_item(
        workspace_id="local-default",
        platform="douyin",
        platform_item_id="7420001",
        url="https://www.douyin.com/video/7420001",
        author_id="creator-hash",
        author_label="木门工厂老周",
        title="全屋木门怎么选",
        raw_ref="raw/job-1/1",
    )
    comment, _ = evidence.put_comment(
        workspace_id="local-default",
        content_item_id=content.id,
        platform="douyin",
        platform_comment_id="comment-1",
        author_id="viewer-hash",
        author_label="准备装修的小林",
        text="最近在装修，想了解木门怎么选。",
        canonical_hash="comment-hash-1",
        raw_ref="raw/job-1/2",
    )
    lead = evidence.create_lead(
        workspace_id="local-default",
        source_kind="comment",
        source_id=comment.id,
        intent_score=82,
        intent_labels=["explicit_need"],
        risk_labels=[],
        rationale="用户明确表达装修和选型需求。",
    )
    return service, lead.id


def test_lead_list_and_detail_include_public_evidence_without_raw_paths(
    client: TestClient,
) -> None:
    _, lead_id = _seed_lead()

    listed = client.get(
        "/api/plugins/douyin-lead/leads",
        params={"minIntentScore": 80, "status": "candidate"},
    )
    detail = client.get(f"/api/plugins/douyin-lead/leads/{lead_id}")

    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [lead_id]
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["evidence"]["text"] == "最近在装修，想了解木门怎么选。"
    assert payload["evidence"]["authorLabel"] == "准备装修的小林"
    assert payload["evidence"]["contentItem"]["authorLabel"] == "木门工厂老周"
    assert (
        payload["evidence"]["contentItem"]["url"]
        == "https://www.douyin.com/video/7420001"
    )
    serialized = detail.text.lower()
    assert "raw_ref" not in serialized
    assert "raw/job-1" not in serialized


def test_ai_analysis_auto_qualifies_high_intent_and_allows_user_override(
    client: TestClient,
) -> None:
    service, lead_id = _seed_lead()
    lead = service.evidence.get_lead("local-default", lead_id)

    analyzed = service.submit_analysis(
        "local-default",
        source_id=lead.source_id,
        source_kind="comment",
        analysis=LeadAnalysis.from_mapping(
            {
                "intentScore": 92,
                "intentLabels": ["explicit_need", "budget_mentioned"],
                "riskLabels": [],
                "rationale": "用户明确表达购买需求和预算。",
            }
        ),
    )
    confirmed = client.patch(
        f"/api/plugins/douyin-lead/leads/{lead_id}/status",
        json={"status": "qualified"},
    )
    dismissed = client.patch(
        f"/api/plugins/douyin-lead/leads/{lead_id}/status",
        json={"status": "dismissed"},
    )

    assert analyzed.status == "qualified"
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "qualified"
    assert dismissed.status_code == 200
    assert dismissed.json()["status"] == "dismissed"


def test_high_intent_comment_lead_can_enqueue_one_profile_lookup(
    client: TestClient,
) -> None:
    _, lead_id = _seed_lead()

    first = client.post(
        f"/api/plugins/douyin-lead/leads/{lead_id}/profile-lookup"
    )
    replay = client.post(
        f"/api/plugins/douyin-lead/leads/{lead_id}/profile-lookup"
    )

    assert first.status_code == 201
    lookup = first.json()
    assert lookup["leadId"] == lead_id
    assert lookup["source"] == "task-center-comment"
    assert lookup["sourceUrl"] == "https://www.douyin.com/video/7420001"
    assert lookup["roomUrl"] == lookup["sourceUrl"]
    assert lookup["status"] == "queued"
    assert replay.status_code == 201
    assert replay.json()["id"] == lookup["id"]


def test_dismissed_comment_lead_cannot_enqueue_profile_lookup(
    client: TestClient,
) -> None:
    service, lead_id = _seed_lead()
    service.evidence.update_lead_status(
        "local-default", lead_id=lead_id, status="dismissed"
    )

    response = client.post(
        f"/api/plugins/douyin-lead/leads/{lead_id}/profile-lookup"
    )

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE_TRANSITION"


def test_completed_job_can_analyze_existing_comments_idempotently(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = client.post("/api/plugins/douyin-lead/jobs", json=_job_payload()).json()
    database = DouyinLeadDatabase(
        Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "douyin_lead.db"
    )
    jobs = CollectionJobRepository(database)
    jobs.transition(created["id"], expected="draft", target="queued")
    jobs.transition(created["id"], expected="queued", target="running")
    ingestion = IngestionService(
        database,
        RawEvidenceStore(Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "raw"),
    )
    ingestion.ingest(
        job_id=created["id"],
        workspace_id="local-default",
        records=[
            RawContentItem(
                platform_item_id="analysis-work-1",
                url="https://www.douyin.com/video/analysis-work-1",
                author_id="creator-1",
                author_label="作者",
                title="木门选择",
                published_at=1752796800,
                source_keyword="木门 装修",
            ),
            RawComment(
                platform_comment_id="analysis-comment-1",
                platform_item_id="analysis-work-1",
                author_id="viewer-1",
                author_label="求购用户",
                text="我最近装修，想问一下价格",
                published_at=1752796810,
                parent_comment_id=None,
            ),
        ],
        cursor="records:2",
    )
    jobs.transition(created["id"], expected="running", target="completed")

    first = client.post(f"/api/plugins/douyin-lead/jobs/{created['id']}/analyze")
    second = client.post(f"/api/plugins/douyin-lead/jobs/{created['id']}/analyze")

    assert first.status_code == 202
    assert first.json()["status"] == "completed"
    assert second.status_code == 202


def test_only_completed_job_can_analyze_existing_comments(client: TestClient) -> None:
    created = client.post("/api/plugins/douyin-lead/jobs", json=_job_payload()).json()

    response = client.post(f"/api/plugins/douyin-lead/jobs/{created['id']}/analyze")

    assert response.status_code == 409
    assert response.json()["code"] == "INVALID_STATE_TRANSITION"


class FakeDraftAdapter:
    def generate(self, request):
        return DraftGenerationResult(
            candidate=DraftCandidate(
                text="可以先说说你更关注隔音、材质还是预算，我可以按需求整理选型建议。",
                knowledge_ref_ids=(request.knowledge_snippets[0].id,),
                factual_claims=("可以按需求整理选型建议。",),
                policy_findings=(),
            ),
            model_ref="fake-provider/fake-model",
        )


def test_generate_draft_is_grounded_and_stops_at_needs_review(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, lead_id = _seed_lead()
    knowledge_root = Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "knowledge"
    knowledge_root.mkdir(parents=True)
    (knowledge_root / "product.md").write_text(
        "可根据用户的空间需求提供木门选型建议。",
        encoding="utf-8",
    )
    knowledge = KnowledgeStore.default()
    item = knowledge.list_items()[0]
    service = DouyinLeadService(
        draft_adapter=FakeDraftAdapter(),
        knowledge_store=knowledge,
    )
    monkeypatch.setattr(plugin_api, "_service", lambda: service)

    response = client.post(
        f"/api/plugins/douyin-lead/leads/{lead_id}/drafts",
        json={
            "knowledgeBaseIds": [item.id],
            "language": "zh-CN",
            "tone": "helpful",
        },
    )

    assert response.status_code == 201
    drafts = response.json()
    assert len(drafts) == 1
    assert drafts[0]["status"] == "needs_review"
    assert drafts[0]["knowledgeRefs"] == [
        {"id": item.id, "label": "product.md", "version": item.version}
    ]
    assert "send" not in response.text.lower()


def test_draft_review_revision_and_rejection_are_content_only(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, lead_id = _seed_lead()
    knowledge_root = Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "knowledge"
    knowledge_root.mkdir(parents=True)
    (knowledge_root / "product.md").write_text(
        "可根据用户的空间需求提供木门选型建议。",
        encoding="utf-8",
    )
    service = DouyinLeadService(
        draft_adapter=FakeDraftAdapter(),
        knowledge_store=KnowledgeStore.default(),
    )
    monkeypatch.setattr(plugin_api, "_service", lambda: service)
    item = service.knowledge.list_items()[0]
    generated = client.post(
        f"/api/plugins/douyin-lead/leads/{lead_id}/drafts",
        json={"knowledgeBaseIds": [item.id], "language": "zh-CN", "tone": "helpful"},
    ).json()[0]

    approved = client.post(f"/api/plugins/douyin-lead/drafts/{generated['id']}/approve")
    revised = client.post(
        f"/api/plugins/douyin-lead/drafts/{generated['id']}/revisions",
        json={"text": "可以先告诉我空间、预算和隔音需求，我再帮您梳理选型方向。"},
    )
    rejected = client.post(
        f"/api/plugins/douyin-lead/drafts/{revised.json()['id']}/reject"
    )

    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert revised.status_code == 201
    assert revised.json()["status"] == "needs_review"
    assert revised.json()["textSha256"] != generated["textSha256"]
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    with service.database.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM reply_actions").fetchone()[0] == 0


def test_message_rule_api_and_live_lead_restoration(client: TestClient) -> None:
    created = client.post(
        "/api/plugins/douyin-lead/message-rules",
        json={
            "name": "价格咨询",
            "keywords": ["ＡＩ   报价"],
            "replyTemplate": "您好，可以给您介绍方案。",
            "enabled": True,
        },
    )

    assert created.status_code == 201
    assert created.json()["version"] == 1
    database = DouyinLeadDatabase(
        Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "douyin_lead.db"
    )
    events = LiveEventRepository(database)
    session = events.create_session(
        workspace_id="local-default",
        room_url="https://live.douyin.com/123",
        browser_partition="persist:hermes-browser-douyin-operator",
    )
    event, _ = events.append(
        workspace_id="local-default",
        live_session_id=session.id,
        event_type="comment",
        event_key="room:123:event:api-qualified",
        payload={
            "author_id": None,
            "author_label": "测试用户",
            "text": "我想了解 ai 报价",
        },
    )
    qualified = LiveLeadQualificationService(database).qualify(
        workspace_id="local-default",
        room_url=session.room_url,
        event=event,
    )
    assert qualified is not None
    events.set_status(
        workspace_id="local-default",
        live_session_id=session.id,
        status="watching",
    )

    rules = client.get("/api/plugins/douyin-lead/message-rules")
    leads = client.get("/api/plugins/douyin-lead/live-leads")
    sessions = client.get("/api/plugins/douyin-lead/live-sessions")
    detail = client.get(
        f"/api/plugins/douyin-lead/live-leads/{qualified.lead.id}"
    )

    assert rules.status_code == 200
    assert rules.json()["items"][0]["keywords"] == ["ＡＩ 报价"]
    assert leads.status_code == 200
    assert leads.json()["items"][0]["authorLabel"] == "测试用户"
    assert leads.json()["items"][0]["lookup"]["status"] == "queued"
    assert sessions.status_code == 200
    assert sessions.json()["items"][0]["id"] == session.id
    assert sessions.json()["items"][0]["status"] == "watching"
    assert detail.status_code == 200
    assert detail.json()["matchedKeywords"] == ["ai 报价"]


def test_message_rule_update_increments_version(client: TestClient) -> None:
    created = client.post(
        "/api/plugins/douyin-lead/message-rules",
        json={
            "name": "价格咨询",
            "keywords": ["价格"],
            "replyTemplate": "第一版",
            "enabled": True,
        },
    ).json()

    updated = client.patch(
        f"/api/plugins/douyin-lead/message-rules/{created['id']}",
        json={
            "name": "价格咨询",
            "keywords": ["价格", "报价"],
            "replyTemplate": "第二版",
            "enabled": True,
        },
    )

    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    assert updated.json()["replyTemplate"] == "第二版"


def test_analysis_run_api_creates_insights_and_reviews(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = client.post("/api/plugins/douyin-lead/jobs", json=_job_payload()).json()
    database = DouyinLeadDatabase(
        Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "douyin_lead.db"
    )
    jobs = CollectionJobRepository(database)
    jobs.transition(created["id"], expected="draft", target="queued")
    jobs.transition(created["id"], expected="queued", target="running")
    ingestion = IngestionService(
        database,
        RawEvidenceStore(Path(os.environ["HERMES_HOME"]) / "douyin-lead" / "raw"),
    )
    ingestion.ingest(
        job_id=created["id"],
        workspace_id="local-default",
        records=[
            RawContentItem(
                platform_item_id="api-analysis-work-1",
                url="https://www.douyin.com/video/api-analysis-work-1",
                author_id="creator-1",
                author_label="作者",
                title="木门选择",
                published_at=1752796800,
                source_keyword="木门 装修",
            ),
            RawComment(
                platform_comment_id="api-analysis-comment-1",
                platform_item_id="api-analysis-work-1",
                author_id="viewer-1",
                author_label="求购用户",
                text="预算三万元，想买一个，求推荐",
                published_at=1752796810,
                parent_comment_id=None,
            ),
        ],
        cursor="records:2",
    )
    jobs.transition(created["id"], expected="running", target="completed")

    run_response = client.post(
        "/api/plugins/douyin-lead/analysis-runs",
        json={"collectionJobId": created["id"], "triggerKind": "manual"},
    )
    assert run_response.status_code == 201
    run = run_response.json()
    assert run["status"] in {"completed", "partial"}
    assert run["analyzedCount"] >= 1

    insights = client.get(
        "/api/plugins/douyin-lead/comment-insights",
        params={"collectionJobId": created["id"]},
    )
    assert insights.status_code == 200
    items = insights.json()["items"]
    assert len(items) >= 1
    insight_id = items[0]["id"]

    detail = client.get(f"/api/plugins/douyin-lead/comment-insights/{insight_id}")
    assert detail.status_code == 200
    assert "cookie" not in detail.text.lower()

    reviewed = client.post(
        f"/api/plugins/douyin-lead/comment-insights/{insight_id}/reviews",
        json={"isRealDemand": True, "note": "人工确认"},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["effectiveInsight"]["isRealDemand"] is True
    assert reviewed.json()["aiInsight"]["id"] == insight_id

    radar = client.get(
        "/api/plugins/douyin-lead/demand-radar",
        params={"comparisonKey": run["comparisonKey"], "limit": 8},
    )
    assert radar.status_code == 200
    radar_payload = radar.json()
    assert radar_payload["comparisonKey"] == run["comparisonKey"]
    assert radar_payload["includedRuns"][0]["analysisRunId"] == run["id"]
    assert radar_payload["topics"][0]["representativeEvidence"][0]["text"]
    serialized_radar = radar.text.lower()
    assert "raw_ref" not in serialized_radar
    assert "cookie" not in serialized_radar
