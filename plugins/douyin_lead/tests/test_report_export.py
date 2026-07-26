import xml.etree.ElementTree as ET

import base64
import os
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from plugins.douyin_lead.adapters.collector import RawComment, RawContentItem
from plugins.douyin_lead.dashboard import plugin_api
from plugins.douyin_lead.dashboard.plugin_api import router
from plugins.douyin_lead.domain.ingestion import IngestionService
from plugins.douyin_lead.domain.report_export import (
    DEFAULT_SHEETS,
    build_report_preview,
    sanitize_field_keys,
    workbook_sheet_names,
)
from plugins.douyin_lead.domain.service import DouyinLeadService
from plugins.douyin_lead.storage.database import DouyinLeadDatabase
from plugins.douyin_lead.storage.raw_evidence import RawEvidenceStore
from plugins.douyin_lead.storage.repositories import CollectionJobRepository


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> TestClient:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    monkeypatch.setattr(plugin_api, "_ensure_collector_ready", lambda: None)
    app = FastAPI()
    app.include_router(router, prefix="/api/plugins/douyin-lead")
    return TestClient(app)


def _job_payload() -> dict:
    return {
        "kind": "keyword_search",
        "query": {
            "commentsPerWork": 20,
            "excludedKeywords": [],
            "keywords": ["木门 装修"],
            "language": "zh-CN",
            "poc": True,
            "replyTone": "helpful",
            "researchMode": "collect_and_analyze",
            "targetAudience": "有明确装修需求的公开评论用户",
            "worksLimit": 3,
        },
    }


def _seed_completed_job_with_data(client: TestClient) -> str:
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
    result = ingestion.ingest(
        job_id=created["id"],
        workspace_id="local-default",
        records=[
            RawContentItem(
                platform_item_id="export-work-1",
                url="https://www.douyin.com/video/export-work-1",
                author_id="creator-1",
                author_label="木门工厂老周",
                title="全屋木门怎么选",
                published_at=1752796800,
                source_keyword="木门 装修",
            ),
            RawComment(
                platform_comment_id="export-comment-1",
                platform_item_id="export-work-1",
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
    jobs.update_counts(
        created["id"],
        counts={
            "comments_accepted": result.comments_accepted,
            "comments_duplicate": result.comments_duplicate,
            "comments_rejected": result.comments_rejected,
            "leads_created": 0,
            "records_seen": result.records_seen,
            "works_accepted": result.works_accepted,
            "works_duplicate": result.works_duplicate,
        },
    )
    jobs.transition(created["id"], expected="running", target="completed")
    # create analysis so leads exist
    analyzed = client.post(
        "/api/plugins/douyin-lead/analysis-runs",
        json={"collectionJobId": created["id"], "triggerKind": "manual"},
    )
    assert analyzed.status_code == 201
    return created["id"]


def test_sanitize_field_keys_drops_private_and_internal_ids() -> None:
    cleaned = sanitize_field_keys(
        ["work_title", "cookie", "platform_item_id", "authorId", "comment_text", "token"]
    )
    assert cleaned == ["work_title", "comment_text"]


def test_report_preview_blocks_running_jobs_and_requires_partial_confirmation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    service = DouyinLeadService()
    service.initialize()
    job = service.create_job(
        "local-default",
        kind="keyword_search",
        query={
            "comments_per_work": 20,
            "excluded_keywords": [],
            "keywords": ["木门"],
            "language": "zh-CN",
            "poc": True,
            "reply_tone": "helpful",
            "research_mode": "collect_only",
            "target_audience": "x",
            "works_limit": 3,
        },
    )
    jobs = CollectionJobRepository(service.database)
    jobs.transition(job.id, expected="draft", target="queued")
    running = jobs.transition(job.id, expected="queued", target="running")

    preview = build_report_preview(
        jobs=[running],
        latest_runs={running.id: None},
        result_counts={running.id: {"works": 0, "comments": 0, "leads": 0}},
        include_partial_analysis=False,
    )
    assert preview.can_export is False
    assert any(issue.code == "EXPORT_FAILED" for issue in preview.issues)


def test_report_export_api_writes_history_and_five_sheets(client: TestClient) -> None:
    job_id = _seed_completed_job_with_data(client)

    preview = client.post(
        "/api/plugins/douyin-lead/report-previews",
        json={"collectionJobIds": [job_id], "includePartialAnalysis": True},
    )
    assert preview.status_code == 200
    body = preview.json()
    assert body["canExport"] is True
    assert body["sheetNames"] == list(DEFAULT_SHEETS)
    assert body["counts"]["works"] == 1
    assert body["counts"]["comments"] == 1
    assert "cookie" not in preview.text.lower()
    assert "token" not in preview.text.lower()

    exported = client.post(
        "/api/plugins/douyin-lead/exports/xlsx",
        json={
            "collectionJobIds": [job_id],
            "includePartialAnalysis": True,
            "confirmEmpty": False,
        },
    )
    assert exported.status_code == 201
    export = exported.json()
    assert export["status"] == "completed"
    assert export["relativePath"].startswith("exports/")
    assert export["byteSize"] > 0
    assert export["sha256"]
    assert "/" not in export["relativePath"].split("exports/", 1)[1]  # basename only
    assert "Users" not in (export["relativePath"] or "")

    history = client.get("/api/plugins/douyin-lead/exports")
    assert history.status_code == 200
    assert len(history.json()["items"]) >= 1

    download = client.get(f"/api/plugins/douyin-lead/exports/{export['id']}/download")
    assert download.status_code == 200
    payload = download.json()
    workbook_bytes = base64.b64decode(payload["base64"], validate=True)
    names = workbook_sheet_names(workbook_bytes)
    assert names == list(DEFAULT_SHEETS)
    with zipfile.ZipFile(BytesIO(workbook_bytes)) as workbook:
        shared = " ".join(
            workbook.read(name).decode("utf-8")
            for name in workbook.namelist()
            if name.startswith("xl/worksheets/")
        )
    assert "全屋木门怎么选" in shared
    assert "最近在装修，想了解木门报价。" in shared
    assert "official-comment-user-id" in shared
    assert "comment_user_id" in shared
    assert "public_douyin_123" in shared
    assert "https://www.douyin.com/user/public-profile-123" in shared
    assert ">23<" in shared
    assert "字段说明" in " ".join(names)
    assert "cookie" not in shared.lower()
    assert "platform_item_id" not in shared.lower()


def test_single_job_export_compatibility_uses_report_service(client: TestClient) -> None:
    job_id = _seed_completed_job_with_data(client)
    exported = client.post(f"/api/plugins/douyin-lead/jobs/{job_id}/exports/xlsx")
    assert exported.status_code == 200
    payload = exported.json()
    workbook_bytes = base64.b64decode(payload["base64"], validate=True)
    names = workbook_sheet_names(workbook_bytes)
    assert "作品" in names
    assert "评论" in names
    assert "需求线索" in names
    assert "任务摘要" in names




def _extract_sheet_xml(workbook_bytes: bytes, sheet_name: str) -> str:
    """Extract the XML content of a specific sheet from an XLSX archive."""
    with zipfile.ZipFile(BytesIO(workbook_bytes)) as archive:
        # Read workbook.xml to find sheet index
        wb_xml = archive.read("xl/workbook.xml").decode("utf-8")
        wb_root = ET.fromstring(wb_xml)
        ns = {"": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        sheets = wb_root.findall(".//sheet", ns)
        sheet_index = None
        for idx, sheet in enumerate(sheets, start=1):
            if sheet.get("name") == sheet_name:
                sheet_index = idx
                break
        if sheet_index is None:
            return ""
        return archive.read(f"xl/worksheets/sheet{sheet_index}.xml").decode("utf-8")


def test_xlsx_excludes_internal_ids(client: TestClient) -> None:
    """Summary sheet must not contain job.id or run.id."""
    job_id = _seed_completed_job_with_data(client)

    exported = client.post(
        "/api/plugins/douyin-lead/exports/xlsx",
        json={
            "collectionJobIds": [job_id],
            "includePartialAnalysis": True,
            "confirmEmpty": False,
        },
    )
    assert exported.status_code == 201
    export = exported.json()
    assert export["status"] == "completed"

    download = client.get(f"/api/plugins/douyin-lead/exports/{export['id']}/download")
    assert download.status_code == 200
    workbook_bytes = base64.b64decode(download.json()["base64"], validate=True)

    with zipfile.ZipFile(BytesIO(workbook_bytes)) as archive:
        shared = " ".join(
            archive.read(name).decode("utf-8")
            for name in archive.namelist()
            if name.startswith("xl/") and name.endswith(".xml")
        )
    assert "任务ID" not in shared, "header '任务ID' should not be in XLSX"
    assert "分析批次ID" not in shared, "header '分析批次ID' should not be in XLSX"


def test_field_keys_filters_xlsx_columns(client: TestClient) -> None:
    """When field_keys is provided, only matching columns appear in the XLSX."""
    job_id = _seed_completed_job_with_data(client)

    exported = client.post(
        "/api/plugins/douyin-lead/exports/xlsx",
        json={
            "collectionJobIds": [job_id],
            "includePartialAnalysis": True,
            "confirmEmpty": False,
            "fieldKeys": ["job_label", "work_title", "work_url"],
        },
    )
    assert exported.status_code == 201
    export = exported.json()
    assert export["status"] == "completed"

    download = client.get(f"/api/plugins/douyin-lead/exports/{export['id']}/download")
    assert download.status_code == 200
    workbook_bytes = base64.b64decode(download.json()["base64"], validate=True)

    # Verify sheet names — all sheets should still be present
    names = workbook_sheet_names(workbook_bytes)
    assert "作品" in names

    # Extract the 作品 sheet and check its columns
    works_xml = _extract_sheet_xml(workbook_bytes, "作品")
    # Header row should contain "标题" and "链接" but not "作者"
    assert "标题" in works_xml, "column '标题' should be present"
    assert "链接" in works_xml, "column '链接' should be present"
    assert "作者" not in works_xml, "column '作者' should be filtered out"
    # Also verify "发布时间" is filtered out
    assert "发布时间" not in works_xml, "column '发布时间' should be filtered out"
