"""Report preview and multi-job XLSX export for Douyin demand research."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

from plugins.douyin_lead.domain.models import AnalysisRunRecord, CollectionJobRecord
from plugins.douyin_lead.domain.xlsx_export import build_collection_results_xlsx


DEFAULT_SHEETS = ("任务摘要", "作品", "评论", "需求线索", "字段说明")

# Public-safe field keys only. Internal platform IDs and secrets are excluded.
DEFAULT_FIELD_KEYS = (
    "job_label",
    "job_status",
    "analysis_status",
    "work_title",
    "work_author_label",
    "work_published_at",
    "work_url",
    "comment_author_label",
    "comment_platform_user_id",
    "comment_platform_user_id_kind",
    "comment_author_visible_id",
    "comment_author_profile_url",
    "comment_like_count",
    "comment_text",
    "comment_published_at",
    "lead_status",
    "intent_score",
    "intent_labels",
    "risk_labels",
    "rationale",
)

FORBIDDEN_FIELD_KEYS = frozenset(
    {
        "cookie",
        "token",
        "authorization",
        "password",
        "secret",
        "cdp",
        "platform_item_id",
        "platform_comment_id",
        "author_id",
        "platformItemId",
        "platformCommentId",
        "authorId",
    }
)

FIELD_DESCRIPTIONS: tuple[tuple[str, str, str], ...] = (
    ("任务标签", "任务摘要", "关键词或指定视频标签，仅公开目标描述。"),
    ("任务状态", "任务摘要", "采集任务当前状态。"),
    ("分析状态", "任务摘要", "最新分析批次状态与覆盖率。"),
    ("作品标题", "作品", "公开作品标题。"),
    ("作品作者", "作品", "公开昵称；不含平台内部作者 ID。"),
    ("作品发布时间", "作品", "公开可见发布时间。"),
    ("作品链接", "作品", "公开 HTTPS 作品链接。"),
    ("评论作者", "评论", "公开昵称；不含平台内部作者 ID。"),
    ("官方用户 ID", "评论", "授权来源明确提供的非匿名用户标识。"),
    ("用户 ID 类型", "评论", "comment_user_id、open_id 或 visible_douyin_id。"),
    ("抖音号", "评论", "采集来源明确提供的公开抖音号；不含匿名哈希。"),
    ("用户主页", "评论", "采集来源明确提供的公开抖音主页。"),
    ("评论获赞", "评论", "评论采集时公开可见的获赞数。"),
    ("评论内容", "评论", "公开评论正文。"),
    ("评论发布时间", "评论", "公开可见发布时间。"),
    ("线索状态", "需求线索", "当前线索投影状态。"),
    ("意向分", "需求线索", "当前分析引擎生成的意向评分 0-100。"),
    ("意向标签", "需求线索", "当前分析引擎生成的意向标签。"),
    ("风险标签", "需求线索", "当前分析引擎生成的风险标签。"),
    ("评分理由", "需求线索", "分析判断理由；可被人工复核覆盖为当前展示值。"),
)

# Column-to-field-key mapping per sheet. None means always included (structural column).
_SHEET_COLUMN_FIELD_KEYS: dict[str, list[str | None]] = {
    "任务摘要": [
        "job_label",        # 任务标签
        "job_status",       # 采集状态
        "analysis_status",  # 分析状态
        None,               # 已分析数
        None,               # 输入数
        None,               # 部分分析导出
        None,               # 作品数
        None,               # 评论数
        None,               # 线索数
    ],
    "作品": [
        "job_label",           # 任务标签
        "work_title",          # 标题
        "work_author_label",   # 作者
        "work_published_at",   # 发布时间
        "work_url",            # 链接
    ],
    "评论": [
        "job_label",              # 任务标签
        "comment_author_label",   # 评论作者
        "comment_platform_user_id",  # 官方用户 ID
        "comment_platform_user_id_kind",  # 用户 ID 类型
        "comment_author_visible_id",  # 抖音号
        "comment_author_profile_url", # 用户主页
        "comment_like_count",     # 评论获赞
        "comment_text",           # 评论内容
        "comment_published_at",   # 发布时间
        None,                     # 作品标题
        None,                     # 作品链接
    ],
    "需求线索": [
        "job_label",     # 任务标签
        "lead_status",   # 状态
        "intent_score",  # 意向分
        "intent_labels", # 意向标签
        "risk_labels",   # 风险标签
        "rationale",     # 评分理由
        None,            # 评论作者
        "comment_platform_user_id",       # 官方用户 ID
        "comment_platform_user_id_kind",  # 用户 ID 类型
        "comment_author_visible_id",  # 抖音号
        "comment_author_profile_url", # 用户主页
        "comment_like_count",          # 评论获赞
        None,            # 评论内容
        None,            # 作品标题
        None,            # 作品链接
    ],
}


@dataclass(frozen=True)
class ReportPreviewIssue:
    code: str
    level: str
    message: str
    job_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "jobId": self.job_id,
            "level": self.level,
            "message": self.message,
        }


@dataclass(frozen=True)
class ReportPreview:
    collection_job_ids: list[str]
    analysis_run_ids: list[str]
    sheet_names: list[str]
    field_keys: list[str]
    counts: dict[str, Any]
    issues: list[ReportPreviewIssue]
    can_export: bool
    requires_partial_confirmation: bool
    include_partial_analysis: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "analysisRunIds": self.analysis_run_ids,
            "canExport": self.can_export,
            "collectionJobIds": self.collection_job_ids,
            "counts": self.counts,
            "fieldKeys": self.field_keys,
            "includePartialAnalysis": self.include_partial_analysis,
            "issues": [issue.to_dict() for issue in self.issues],
            "requiresPartialConfirmation": self.requires_partial_confirmation,
            "sheetNames": self.sheet_names,
        }


def sanitize_field_keys(field_keys: Sequence[str] | None) -> list[str]:
    if not field_keys:
        return list(DEFAULT_FIELD_KEYS)
    cleaned: list[str] = []
    for key in field_keys:
        value = str(key).strip()
        if not value:
            continue
        lowered = value.lower()
        if any(marker in lowered for marker in FORBIDDEN_FIELD_KEYS):
            continue
        if value in FORBIDDEN_FIELD_KEYS:
            continue
        if value not in cleaned:
            cleaned.append(value)
    return cleaned or list(DEFAULT_FIELD_KEYS)


def _apply_field_key_filter(
    sheets: list[tuple[str, tuple[str, ...], list[tuple[object, ...]]]],
    field_keys: Sequence[str],
) -> list[tuple[str, tuple[str, ...], list[tuple[object, ...]]]]:
    """Filter each sheet's columns to only those whose field_key is in the whitelist."""
    field_set = set(field_keys)
    result: list[tuple[str, tuple[str, ...], list[tuple[object, ...]]]] = []
    for name, headers, rows in sheets:
        mapping = _SHEET_COLUMN_FIELD_KEYS.get(name)
        if mapping is None:
            result.append((name, headers, rows))
            continue
        indices = [j for j, fk in enumerate(mapping) if fk is None or fk in field_set]
        new_headers = tuple(headers[j] for j in indices)
        new_rows = [tuple(row[j] for j in indices) for row in rows]
        result.append((name, new_headers, new_rows))
    return result


def job_label(job: CollectionJobRecord) -> str:
    if job.kind == "video_comments":
        video_url = str(job.query.get("video_url", ""))
        video_id = video_url.rstrip("/").rsplit("/", 1)[-1]
        return f"指定视频-{video_id or job.id}"
    keywords = [str(value) for value in job.query.get("keywords", [])[:3] if str(value).strip()]
    return "、".join(keywords) or job.id


def analysis_status_label(run: AnalysisRunRecord | None) -> str:
    if run is None:
        return "未分析"
    engine = "规则" if run.model_ref.startswith("deterministic/") else "AI"
    if run.status in {"queued", "running"}:
        return f"{engine}分析中 {run.analyzed_count}/{run.input_count or '?'}"
    if run.status == "partial":
        return f"{engine}部分分析 {run.analyzed_count}/{run.input_count}"
    if run.status == "completed":
        return f"{engine}分析完成 {run.analyzed_count}/{run.input_count}"
    if run.status == "failed":
        return f"{engine}分析失败"
    return run.status


def build_report_preview(
    *,
    jobs: Sequence[CollectionJobRecord],
    latest_runs: dict[str, AnalysisRunRecord | None],
    result_counts: dict[str, dict[str, int]],
    include_partial_analysis: bool = False,
    field_keys: Sequence[str] | None = None,
) -> ReportPreview:
    if not jobs:
        issue = ReportPreviewIssue(
            code="EXPORT_EMPTY",
            level="error",
            message="请至少选择一个采集任务。",
        )
        return ReportPreview(
            collection_job_ids=[],
            analysis_run_ids=[],
            sheet_names=list(DEFAULT_SHEETS),
            field_keys=sanitize_field_keys(field_keys),
            counts={
                "jobs": 0,
                "works": 0,
                "comments": 0,
                "leads": 0,
                "duplicates": 0,
                "unlinked": 0,
            },
            issues=[issue],
            can_export=False,
            requires_partial_confirmation=False,
            include_partial_analysis=include_partial_analysis,
        )

    issues: list[ReportPreviewIssue] = []
    analysis_run_ids: list[str] = []
    total_works = 0
    total_comments = 0
    total_leads = 0
    total_duplicates = 0
    incomplete_analysis = False

    for job in jobs:
        counts = result_counts.get(job.id, {})
        works = int(counts.get("works", 0))
        comments = int(counts.get("comments", 0))
        leads = int(counts.get("leads", 0))
        duplicates = int(job.counts.get("comments_duplicate", 0)) + int(
            job.counts.get("works_duplicate", 0)
        )
        total_works += works
        total_comments += comments
        total_leads += leads
        total_duplicates += duplicates

        if job.status in {"draft", "queued", "running", "paused"}:
            issues.append(
                ReportPreviewIssue(
                    code="EXPORT_FAILED",
                    level="error",
                    message="任务仍在采集或尚未完成，不能导出。",
                    job_id=job.id,
                )
            )
            continue
        if job.status not in {"completed", "failed"}:
            issues.append(
                ReportPreviewIssue(
                    code="EXPORT_FAILED",
                    level="error",
                    message=f"任务状态 {job.status} 不支持导出。",
                    job_id=job.id,
                )
            )
            continue

        # Compare accepted+duplicate counts with materialized rows when available.
        expected_comments = int(job.counts.get("comments_accepted", 0)) + int(
            job.counts.get("comments_duplicate", 0)
        )
        expected_works = int(job.counts.get("works_accepted", 0)) + int(
            job.counts.get("works_duplicate", 0)
        )
        if expected_comments and comments != expected_comments:
            issues.append(
                ReportPreviewIssue(
                    code="EXPORT_COUNT_MISMATCH",
                    level="error",
                    message="评论计数与任务结果不一致，请刷新后再导出。",
                    job_id=job.id,
                )
            )
        if expected_works and works != expected_works:
            issues.append(
                ReportPreviewIssue(
                    code="EXPORT_COUNT_MISMATCH",
                    level="error",
                    message="作品计数与任务结果不一致，请刷新后再导出。",
                    job_id=job.id,
                )
            )

        run = latest_runs.get(job.id)
        if run is not None:
            analysis_run_ids.append(run.id)
            if run.status in {"queued", "running"}:
                incomplete_analysis = True
                issues.append(
                    ReportPreviewIssue(
                        code="ANALYSIS_INCOMPLETE",
                        level="warning",
                        message="分析仍在进行；可等待完整报告，或确认导出部分分析。",
                        job_id=job.id,
                    )
                )
            elif run.status in {"partial", "failed"}:
                incomplete_analysis = True
                issues.append(
                    ReportPreviewIssue(
                        code="ANALYSIS_INCOMPLETE",
                        level="warning",
                        message="分析未完整完成；导出时任务摘要会标记部分分析。",
                        job_id=job.id,
                    )
                )
        else:
            incomplete_analysis = True
            issues.append(
                ReportPreviewIssue(
                    code="ANALYSIS_INCOMPLETE",
                    level="warning",
                    message="尚未创建分析批次；导出将仅包含采集证据。",
                    job_id=job.id,
                )
            )

    if total_works == 0 and total_comments == 0 and total_leads == 0:
        issues.append(
            ReportPreviewIssue(
                code="EXPORT_EMPTY",
                level="warning",
                message="当前选择没有可导出的作品、评论或线索，将生成空表。",
            )
        )

    blocking = [issue for issue in issues if issue.level == "error"]
    requires_partial = incomplete_analysis and not include_partial_analysis
    can_export = not blocking and not requires_partial

    return ReportPreview(
        collection_job_ids=[job.id for job in jobs],
        analysis_run_ids=analysis_run_ids,
        sheet_names=list(DEFAULT_SHEETS),
        field_keys=sanitize_field_keys(field_keys),
        counts={
            "jobs": len(jobs),
            "works": total_works,
            "comments": total_comments,
            "leads": total_leads,
            "duplicates": total_duplicates,
            "unlinked": 0,
            "byJob": {
                job.id: {
                    "works": int(result_counts.get(job.id, {}).get("works", 0)),
                    "comments": int(result_counts.get(job.id, {}).get("comments", 0)),
                    "leads": int(result_counts.get(job.id, {}).get("leads", 0)),
                    "status": job.status,
                    "analysisStatus": analysis_status_label(latest_runs.get(job.id)),
                    "label": job_label(job),
                }
                for job in jobs
            },
        },
        issues=issues,
        can_export=can_export,
        requires_partial_confirmation=requires_partial,
        include_partial_analysis=include_partial_analysis,
    )


def _safe_filename_part(value: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", value).strip("-")
    return cleaned or "export"


def build_export_filename(jobs: Sequence[CollectionJobRecord], stamp: str) -> str:
    if len(jobs) == 1:
        return f"抖音研究-{_safe_filename_part(job_label(jobs[0]))}-{stamp[:10]}.xlsx"
    return f"抖音研究-多任务{len(jobs)}个-{stamp[:10]}.xlsx"


def build_research_report_xlsx(
    *,
    jobs: Sequence[CollectionJobRecord],
    latest_runs: dict[str, AnalysisRunRecord | None],
    works_by_job: dict[str, list[dict[str, Any]]],
    comments_by_job: dict[str, list[dict[str, Any]]],
    leads_by_job: dict[str, list[dict[str, Any]]],
    include_partial_analysis: bool,
    field_keys: Sequence[str] | None = None,
) -> bytes:
    summary_rows: list[tuple[object, ...]] = []
    work_rows: list[tuple[object, ...]] = []
    comment_rows: list[tuple[object, ...]] = []
    lead_rows: list[tuple[object, ...]] = []

    def platform_identity(item: dict[str, Any]) -> tuple[str | None, str | None]:
        kind = item.get("authorIdKind")
        if kind not in {"comment_user_id", "open_id", "visible_douyin_id"}:
            return None, None
        value = item.get("authorId")
        return (str(value), str(kind)) if value else (None, None)

    for job in jobs:
        run = latest_runs.get(job.id)
        summary_rows.append(
            (
                job_label(job),
                job.status,
                analysis_status_label(run),
                run.analyzed_count if run else 0,
                run.input_count if run else 0,
                "是" if include_partial_analysis and run and run.status != "completed" else "否",
                len(works_by_job.get(job.id, [])),
                len(comments_by_job.get(job.id, [])),
                len(leads_by_job.get(job.id, [])),
            )
        )
        for item in works_by_job.get(job.id, []):
            work_rows.append(
                (
                    job_label(job),
                    item.get("title"),
                    item.get("authorLabel"),
                    item.get("publishedAt"),
                    item.get("url"),
                )
            )
        for item in comments_by_job.get(job.id, []):
            content = item.get("contentItem") or {}
            platform_user_id, platform_user_id_kind = platform_identity(item)
            comment_rows.append(
                (
                    job_label(job),
                    item.get("authorLabel"),
                    platform_user_id,
                    platform_user_id_kind,
                    item.get("authorVisibleId"),
                    item.get("authorProfileUrl"),
                    item.get("likeCount"),
                    item.get("text"),
                    item.get("publishedAt"),
                    content.get("title"),
                    content.get("url"),
                )
            )
        for item in leads_by_job.get(job.id, []):
            lead = item.get("lead") or {}
            evidence = item.get("evidence") or {}
            content = evidence.get("contentItem") or {}
            platform_user_id, platform_user_id_kind = platform_identity(evidence)
            lead_rows.append(
                (
                    job_label(job),
                    lead.get("status"),
                    lead.get("intentScore"),
                    "、".join(lead.get("intentLabels") or []),
                    "、".join(lead.get("riskLabels") or []),
                    lead.get("rationale"),
                    evidence.get("authorLabel"),
                    platform_user_id,
                    platform_user_id_kind,
                    evidence.get("authorVisibleId"),
                    evidence.get("authorProfileUrl"),
                    evidence.get("likeCount"),
                    evidence.get("text"),
                    content.get("title"),
                    content.get("url"),
                )
            )

    field_rows = [(name, sheet, desc) for name, sheet, desc in FIELD_DESCRIPTIONS]
    sheets: list[tuple[str, tuple[str, ...], list[tuple[object, ...]]]] = [
        (
            "任务摘要",
            (
                "任务标签",
                "采集状态",
                "分析状态",
                "已分析数",
                "输入数",
                "部分分析导出",
                "作品数",
                "评论数",
                "线索数",
            ),
            summary_rows,
        ),
        (
            "作品",
            ("任务标签", "标题", "作者", "发布时间", "链接"),
            work_rows,
        ),
        (
            "评论",
            (
                "任务标签",
                "评论作者",
                "官方用户 ID",
                "用户 ID 类型",
                "抖音号",
                "用户主页",
                "评论获赞",
                "评论内容",
                "发布时间",
                "作品标题",
                "作品链接",
            ),
            comment_rows,
        ),
        (
            "需求线索",
            (
                "任务标签", "状态", "意向分", "意向标签", "风险标签",
                "评分理由", "评论作者", "官方用户 ID", "用户 ID 类型",
                "抖音号", "用户主页", "评论获赞", "评论内容", "作品标题",
                "作品链接",
            ),
            lead_rows,
        ),
        (
            "字段说明",
            ("字段", "工作表", "说明"),
            field_rows,
        ),
    ]
    if field_keys is not None:
        sheets = _apply_field_key_filter(sheets, field_keys)
    return build_collection_results_xlsx(tuple(sheets))


def write_export_file(
    *,
    exports_root: Path,
    filename: str,
    content: bytes,
) -> tuple[str, int, str]:
    exports_root.mkdir(parents=True, exist_ok=True)
    # Keep only the basename to avoid absolute path leakage and traversal.
    safe_name = Path(filename).name
    target = exports_root / safe_name
    if target.exists():
        stem = target.stem
        suffix = target.suffix
        digest = hashlib.sha256(content).hexdigest()[:8]
        target = exports_root / f"{stem}-{digest}{suffix}"
        safe_name = target.name
    target.write_bytes(content)
    relative_path = f"exports/{safe_name}"
    sha256 = hashlib.sha256(content).hexdigest()
    return relative_path, len(content), sha256


def workbook_sheet_names(content: bytes) -> list[str]:
    import zipfile
    from io import BytesIO
    import xml.etree.ElementTree as ET

    with zipfile.ZipFile(BytesIO(content)) as archive:
        root = ET.fromstring(archive.read("xl/workbook.xml"))
    names: list[str] = []
    for node in root.iter():
        if node.tag.endswith("sheet"):
            name = node.attrib.get("name")
            if name:
                names.append(name)
    return names
