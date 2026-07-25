"""Persistence and orchestration for one-sentence lead acquisition jobs — Hermes-native edition.

No Docker, no SearXNG, no external project directory. Runs inside Hermes.
Search readiness is reported based on Hermes' own web search providers.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from hermes_constants import get_hermes_home

from .knowledge import knowledge_manifest, knowledge_ready
from .prompt_parser import LeadBrief, parse_lead_prompt
from .workbook import (
    build_workbook,
    has_resolved_value,
    is_queue_ready,
    is_strict_ready,
    load_rows,
    personalized_draft,
    validate_dataset_contract,
)


HERMES_HOME = get_hermes_home()
# A dedicated Agent profile keeps its credentials and sessions isolated, but a
# Desktop-created lead job belongs to the Desktop capability store.  The
# launching prompt pins this root for every callback so the research Agent
# cannot accidentally create a second, profile-local task state tree.
DATA_ROOT = Path(os.environ.get("HERMES_LEAD_AGENT_DATA_ROOT", HERMES_HOME / "data" / "lead-agent")).expanduser()
STATE_ROOT = DATA_ROOT / "state"
JOBS_ROOT = STATE_ROOT / "jobs"
OUTPUT_ROOT = DATA_ROOT / "outputs"
FEISHU_TARGET_PATH = DATA_ROOT / "config" / "feishu-target.json"
FEISHU_REQUIRED_FIELDS = (
    "线索ID",
    "企业名称",
    "收件邮箱",
    "产品/市场定位",
    "邮件主题",
    "邮件正文",
    "发件人",
    "发件邮箱",
    "发送状态",
    "回复状态",
    "来源/证据",
    "个性化事实",
    "监控备注",
    "停止联系",
    "下一步",
    "实际发送时间",
    "最后检查时间",
    "回复摘要",
    "回复时间",
)
RESEARCH_STRATEGIES = ("hybrid", "api", "browser")
RESEARCH_STRATEGY_LABELS = {
    "hybrid": "混合型（API 建候选池 + 浏览器核验）",
    "api": "API 型（Tavily 搜索与提取）",
    "browser": "浏览器型（逐站搜索与核验）",
}
PUBLIC_MAIL_DOMAINS = {
    "126.com",
    "163.com",
    "gmail.com",
    "hotmail.com",
    "outlook.com",
    "qq.com",
    "sina.com",
    "yahoo.com",
}
RESEARCH_STALE_AFTER_SECONDS = max(
    60,
    int(os.environ.get("LEAD_AGENT_RESEARCH_STALE_AFTER_SECONDS", "900")),
)


def now_iso() -> str:
    return datetime.now(UTC).astimezone().isoformat(timespec="seconds")


def _parse_iso(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _fail_stale_research(job: dict[str, Any], *, now: datetime | None = None) -> bool:
    """Close a research job whose Agent stopped without posting a terminal event."""
    if job.get("status") not in {"agent_queued", "research_running"}:
        return False
    research = dict(job.get("research") or {})
    activity_candidates = [
        parsed
        for key in ("progress_at", "started_at", "queued_at")
        if (parsed := _parse_iso(research.get(key))) is not None
    ]
    activity_at = max(activity_candidates) if activity_candidates else None
    if activity_at is None:
        activity_at = _parse_iso(job.get("updated_at"))
    current = now or datetime.now(UTC)
    if activity_at is None or current.astimezone(UTC) - activity_at.astimezone(UTC) <= timedelta(
        seconds=RESEARCH_STALE_AFTER_SECONDS
    ):
        return False

    event_time = current.astimezone().isoformat(timespec="seconds")
    message = (
        f"Agent 超过 {RESEARCH_STALE_AFTER_SECONDS // 60} 分钟未回写进度，"
        "已自动结束假运行状态；请查看 Agent 日志后重试。"
    )
    events = list(job.get("research_events") or [])
    events.append(
        {
            "id": f"research-{uuid4().hex[:12]}",
            "event_type": "failed",
            "detail": message,
            "dataset_path": "",
            "created_at": event_time,
        }
    )
    job["research_events"] = events
    research.update({"last_event": "failed", "last_message": message, "failed_at": event_time})
    job["research"] = research
    job["status"] = "research_failed"
    return True


def _source_urls(value: str) -> list[str]:
    return [
        item.strip()
        for item in re.split(r"\s*[;；]\s*", value)
        if item.strip().startswith(("https://", "http://"))
    ]


def load_feishu_target() -> dict[str, Any]:
    if not FEISHU_TARGET_PATH.is_file():
        return {}
    payload = json.loads(FEISHU_TARGET_PATH.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("飞书目标配置必须是 JSON 对象")
    return payload


def _search_provider_ready() -> bool:
    """Check whether any web search provider is configured in Hermes."""
    try:
        from hermes_cli.config import get_env_value, load_config
        config = load_config()
        web = config.get("web", {}) if isinstance(config, dict) else {}
        backend = web.get("backend", "") or web.get("search_backend", "")
        if backend:
            return True
        env_keys = (
            "SEARXNG_URL", "BRAVE_SEARCH_API_KEY", "EXA_API_KEY",
            "TAVILY_API_KEY", "PARALLEL_API_KEY", "FIRECRAWL_API_KEY",
        )
        return any(bool(os.environ.get(key, "").strip()) for key in env_keys)
    except Exception:
        return False


def config_status() -> dict[str, Any]:
    feishu_keys = ("FEISHU_APP_ID", "FEISHU_APP_SECRET", "FEISHU_BITABLE_APP_TOKEN", "FEISHU_BITABLE_TABLE_ID")
    direct_feishu_ready = all(bool(os.environ.get(key, "").strip()) for key in feishu_keys)
    feishu_target = load_feishu_target()
    configured_feishu_fields = {str(item) for item in (feishu_target.get("required_fields") or [])}
    missing_feishu_fields = [field for field in FEISHU_REQUIRED_FIELDS if field not in configured_feishu_fields]
    agent_feishu_ready = (
        feishu_target.get("provider") == "hermes_lark_cli"
        and bool(str(feishu_target.get("base_url") or "").strip())
        and bool(str(feishu_target.get("table_name") or "").strip())
        and not missing_feishu_fields
    )

    search_ready = _search_provider_ready()

    return {
        "project_root": str(DATA_ROOT),
        "service_url": "/api/capabilities/lead-agent",
        "search": {
            "ready": search_ready,
            "api_ready": search_ready,
            "searxng_ready": False,
            "searxng_endpoint": "",
            "provider": "Hermes 内置搜索" if search_ready else "Hermes Agent 浏览器",
            "note": (
                "Hermes 已配置搜索 Provider，可直接使用。"
                if search_ready
                else "搜索 Provider 尚未配置；Hermes Agent 将使用内置浏览器进行真实搜索。"
            ),
        },
        "knowledge": {"ready": knowledge_ready(), "count": len(knowledge_manifest())},
        "gmail": {
            "ready": False,
            "mode": "Hermes 专用浏览器人工登录",
            "note": "页面不保存 Google 密码。需用户在 Agent 浏览器中完成登录后才可验收。",
        },
        "feishu": {
            "ready": direct_feishu_ready or agent_feishu_ready,
            "mode": "open_api" if direct_feishu_ready else ("hermes_lark_cli" if agent_feishu_ready else "unconfigured"),
            "missing": (
                []
                if direct_feishu_ready or agent_feishu_ready
                else [f"飞书字段:{field}" for field in missing_feishu_fields]
                if feishu_target.get("provider") == "hermes_lark_cli"
                else [key for key in feishu_keys if not os.environ.get(key, "").strip()]
            ),
            "target": (
                {
                    "base_title": str(feishu_target.get("base_title") or ""),
                    "table_name": str(feishu_target.get("table_name") or ""),
                    "required_field_count": len(feishu_target.get("required_fields") or []),
                }
                if agent_feishu_ready
                else None
            ),
            "note": (
                "复用 Hermes 主机上的 lark-cli 用户授权；每次写入前重新读取真实字段。"
                if agent_feishu_ready and not direct_feishu_ready
                else "使用飞书应用凭证直连 OpenAPI。"
                if direct_feishu_ready
                else "尚未配置飞书目标。"
            ),
        },
        "cron": {
            "ready": True,
            "provider": "Hermes Cron",
            "note": "待人工批准并产生真实 Gmail sent 与飞书同步记录后在 Desktop 页创建。",
        },
    }


def _job_path(job_id: str) -> Path:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{6,80}", job_id):
        raise ValueError("非法任务 ID")
    return JOBS_ROOT / f"{job_id}.json"


def _migrate_job_paths(job: dict[str, Any]) -> bool:
    """Repair paths from a legacy project import when matching local data exists.

    Import copies CSV/XLSX artifacts into ``DATA_ROOT``.  Legacy job JSON still
    contains absolute developer-machine paths, so resolve only a same-named
    local artifact and never follow the old path at runtime.
    """
    changed = False
    dataset_path = str(job.get("dataset_path") or "")
    if dataset_path:
        local_dataset = DATA_ROOT / "data" / Path(dataset_path).name
        if local_dataset.is_file() and Path(dataset_path) != local_dataset:
            job["dataset_path"] = str(local_dataset)
            changed = True

    artifact = job.get("artifact")
    if isinstance(artifact, dict):
        output_path = str(artifact.get("output_path") or "")
        if output_path:
            local_output = OUTPUT_ROOT / str(job.get("id") or "") / Path(output_path).name
            if local_output.is_file() and Path(output_path) != local_output:
                artifact["output_path"] = str(local_output)
                changed = True
    return changed


def save_job(job: dict[str, Any]) -> dict[str, Any]:
    JOBS_ROOT.mkdir(parents=True, exist_ok=True)
    job["updated_at"] = now_iso()
    path = _job_path(str(job["id"]))
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return job


def get_job(job_id: str) -> dict[str, Any]:
    path = _job_path(job_id)
    if not path.is_file():
        raise FileNotFoundError(f"任务不存在：{job_id}")
    job = json.loads(path.read_text(encoding="utf-8"))
    if _migrate_job_paths(job):
        save_job(job)
    return job


def list_jobs() -> list[dict[str, Any]]:
    if not JOBS_ROOT.is_dir():
        return []
    jobs = [json.loads(path.read_text(encoding="utf-8")) for path in JOBS_ROOT.glob("*.json")]
    for job in jobs:
        if _migrate_job_paths(job) or _fail_stale_research(job):
            save_job(job)
    return sorted(jobs, key=lambda item: str(item.get("created_at", "")), reverse=True)


def _sendable_target(parsed: dict[str, Any]) -> int:
    target_count = int(parsed.get("target_count") or 0)
    explicit = int(parsed.get("sendable_target_count") or 0)
    if explicit > 0:
        return explicit
    return target_count if target_count else 1


def normalize_research_strategy(value: object) -> str:
    """Return the stable per-job research strategy or reject unknown values."""
    strategy = str(value or "hybrid").strip().lower()
    if strategy not in RESEARCH_STRATEGIES:
        raise ValueError("research_strategy 必须是 hybrid、api 或 browser")
    return strategy


def _research_strategy(job: dict[str, Any]) -> str:
    """Read persisted strategy while keeping jobs created before this field usable."""
    return normalize_research_strategy(job.get("research_strategy") or "hybrid")


def _quality_retrospective(quality: dict[str, Any]) -> dict[str, Any]:
    failure_codes: list[str] = []
    if int(quality.get("rows") or 0) < int(quality.get("target_count") or 0):
        failure_codes.append("candidate_shortfall")
    if int(quality.get("queue_ready_count") or 0) < int(quality.get("required_queue_ready_count") or 0):
        failure_codes.append("sendable_shortfall")
    for field, code in (
        ("missing_product_count", "missing_product_evidence"),
        ("unresolved_export_count", "unresolved_export_evidence"),
        ("unresolved_scale_count", "unresolved_scale_evidence"),
        ("out_of_city_count", "location_scope_mismatch"),
        ("duplicate_company_count", "duplicate_companies"),
        ("missing_source_count", "missing_source_urls"),
        ("invalid_status_count", "invalid_status_values"),
    ):
        if int(quality.get(field) or 0):
            failure_codes.append(code)
    return {
        "candidate_target": int(quality.get("target_count") or 0),
        "candidate_actual": int(quality.get("rows") or 0),
        "sendable_target": int(quality.get("required_queue_ready_count") or 0),
        "sendable_actual": int(quality.get("queue_ready_count") or 0),
        "strict_ready_actual": int(quality.get("strict_ready_count") or 0),
        "failure_codes": failure_codes,
        "passed": bool(quality.get("passed")),
        "generated_at": now_iso(),
        "policy": "只保存服务端计算的门禁计数；网页内容不得自动改写 Skill。",
    }


def _prior_gate_lesson(job: dict[str, Any]) -> dict[str, Any] | None:
    parsed = job.get("parsed") or {}
    for prior in list_jobs():
        if prior.get("id") == job.get("id"):
            continue
        prior_parsed = prior.get("parsed") or {}
        if prior_parsed.get("city") != parsed.get("city") or prior_parsed.get("industry") != parsed.get("industry"):
            continue
        retrospective = (prior.get("research") or {}).get("retrospective")
        if isinstance(retrospective, dict):
            return retrospective
    return None


def _runtime_path(path_text: str) -> Path:
    candidate = Path(path_text).expanduser()
    if not candidate.is_absolute():
        candidate = DATA_ROOT / candidate
    candidate = candidate.resolve()
    try:
        relative = candidate.relative_to(DATA_ROOT)
        return (DATA_ROOT / relative).resolve()
    except ValueError:
        pass
    raise ValueError("数据集必须位于 Hermes 获客数据目录内")


def _host_path(runtime_path: Path) -> Path:
    return runtime_path


def attach_dataset(job_id: str, dataset_path: str) -> dict[str, Any]:
    job = get_job(job_id)
    path = _runtime_path(dataset_path)
    if path.suffix.lower() != ".csv" or not path.is_file():
        raise ValueError("数据集必须是存在的 CSV 文件")
    strategy = _research_strategy(job)
    contract = validate_dataset_contract(path, require_company_profile=strategy == "api")
    parsed = job["parsed"]
    target_count = int(parsed.get("target_count") or 0)
    sendable_target_count = _sendable_target(parsed)
    output = OUTPUT_ROOT / job_id / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-海外获客名单.xlsx"
    result = build_workbook(
        path,
        output,
        prompt=job["prompt"],
        offer_name=str(parsed["offer_name"]),
        offer_price=int(parsed["offer_price_cny"]),
        target_count=target_count,
        sendable_target_count=sendable_target_count,
    )
    result["output_path"] = str(_host_path(Path(str(result["output_path"]))))
    rows = load_rows(path)
    target_rows = rows[:target_count] if target_count else rows
    candidate_count = len(target_rows)
    name_counts = Counter(
        row.get("company_name", "").strip().casefold()
        for row in target_rows
        if row.get("company_name", "").strip()
    )
    duplicate_names = sorted(name for name, count in name_counts.items() if count > 1)
    missing_source_rows = [index for index, row in enumerate(target_rows, start=1) if not row.get("source_url", "").strip()]
    city = str(parsed.get("city") or "").strip()
    out_of_city_rows = [
        index
        for index, row in enumerate(target_rows, start=1)
        if city and city not in row.get("location", "")
    ]
    missing_product_rows = [
        index for index, row in enumerate(target_rows, start=1) if not row.get("product_focus", "").strip()
    ]
    unresolved_export_rows = [
        index for index, row in enumerate(target_rows, start=1) if not has_resolved_value(row, "export_or_market_evidence")
    ]
    unresolved_scale_rows = [
        index for index, row in enumerate(target_rows, start=1) if not has_resolved_value(row, "scale_evidence")
    ]
    public_email_count = sum(bool(row.get("public_business_contact", "").strip()) for row in target_rows)
    strict_ready_count = sum(is_strict_ready(row) for row in target_rows)
    queue_ready_count = sum(is_queue_ready(row) for row in target_rows)
    required_queue_ready_count = sendable_target_count
    blocking_issues: list[str] = []
    if candidate_count < target_count:
        blocking_issues.append(f"候选企业不足：目标 {target_count} 家，实际 {candidate_count} 家")
    if missing_source_rows:
        blocking_issues.append(f"{len(missing_source_rows)} 家缺少证据 URL")
    if duplicate_names:
        blocking_issues.append(f"发现 {len(duplicate_names)} 个重复企业名")
    if out_of_city_rows:
        blocking_issues.append(f"目标名单前 {len(target_rows)} 家中有 {len(out_of_city_rows)} 家不在{city}")
    if missing_product_rows:
        blocking_issues.append(f"{len(missing_product_rows)} 家缺少产品方向")
    if unresolved_export_rows:
        blocking_issues.append(f"{len(unresolved_export_rows)} 家出口欧美证据仍待核验")
    if unresolved_scale_rows:
        blocking_issues.append(f"{len(unresolved_scale_rows)} 家中型规模证据仍待核验")
    if queue_ready_count < required_queue_ready_count:
        blocking_issues.append(
            f"可审批邮箱不足：目标 {required_queue_ready_count} 家，实际 {queue_ready_count} 家"
        )
    quality = {
        "target_count": target_count,
        "source_rows": len(rows),
        "rows": candidate_count,
        "evaluated_rows": candidate_count,
        "missing_source_count": len(missing_source_rows),
        "duplicate_company_count": len(duplicate_names),
        "out_of_city_count": len(out_of_city_rows),
        "missing_product_count": len(missing_product_rows),
        "unresolved_export_count": len(unresolved_export_rows),
        "unresolved_scale_count": len(unresolved_scale_rows),
        "public_business_email_count": public_email_count,
        "strict_ready_count": strict_ready_count,
        "required_queue_ready_count": required_queue_ready_count,
        "queue_ready_count": queue_ready_count,
        "dataset_contract": contract,
        "blocking_issues": blocking_issues,
        "passed": not blocking_issues,
    }
    job.update(
        {
            "status": "draft_ready" if quality["passed"] else "data_review_required",
            "dataset_path": str(_host_path(path)),
            "artifact": result,
            "data_quality": quality,
            "queue_companies": [row.get("company_name", "") for row in target_rows if is_queue_ready(row)],
            "approved": False,
            "approved_company_names": [],
        }
    )
    research = dict(job.get("research") or {})
    research["retrospective"] = _quality_retrospective(quality)
    if quality["passed"]:
        research["last_message"] = "数据集已绑定，Excel 与审核队列已生成。"
    else:
        research["last_message"] = (
            "数据集已绑定并生成 Excel，但未开放审批："
            + "；".join(quality["blocking_issues"])
        )
    research["dataset_bound_at"] = now_iso()
    job["research"] = research
    return save_job(job)


def create_job(prompt: str, research_strategy: str = "hybrid") -> dict[str, Any]:
    brief = parse_lead_prompt(prompt)
    strategy = normalize_research_strategy(research_strategy)
    created_at = now_iso()
    job_id = f"lead-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid4().hex[:8]}"
    job: dict[str, Any] = {
        "id": job_id,
        "prompt": prompt.strip(),
        "parsed": brief.to_dict(),
        "research_strategy": strategy,
        "status": "needs_review" if brief.needs_review else "research_pending",
        "created_at": created_at,
        "updated_at": created_at,
        "dataset_path": "",
        "artifact": None,
        "approved": False,
        "approved_company_names": [],
        "feishu": {"synced": 0, "failed": 0, "record_ids": {}},
    }
    save_job(job)
    return job


def queue_research(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if job.get("status") == "needs_review":
        raise ValueError("任务条件不完整，请补充城市、行业等信息后再启动。")
    job["status"] = "agent_queued"
    research = dict(job.get("research") or {})
    research["queued_at"] = now_iso()
    research.pop("progress_at", None)
    research.pop("failed_at", None)
    job["research"] = research
    events = list(job.get("research_events") or [])
    events.append(
        {
            "id": f"research-{uuid4().hex[:12]}",
            "event_type": "queued",
            "detail": "Hermes Desktop 已接收任务，准备创建企业获客 Agent 会话。",
            "created_at": now_iso(),
        }
    )
    job["research_events"] = events
    return save_job(job)


def record_research_event(
    job_id: str,
    event_type: str,
    detail: str = "",
    dataset_path: str = "",
) -> dict[str, Any]:
    job = get_job(job_id)
    event_time = now_iso()
    event: dict[str, Any] = {
        "id": f"research-{uuid4().hex[:12]}",
        "event_type": event_type,
        "detail": detail,
        "dataset_path": dataset_path,
        "created_at": event_time,
    }
    events = list(job.get("research_events") or [])
    events.append(event)
    job["research_events"] = events
    research = dict(job.get("research") or {})
    if event_type == "queued":
        job["status"] = "agent_queued"
        research["queued_at"] = event_time
    elif event_type == "started":
        job["status"] = "research_running"
        research["started_at"] = event_time
    elif event_type == "progress":
        job["status"] = "research_running"
        research["progress_at"] = event_time
    elif event_type == "completed":
        if dataset_path:
            completed = attach_dataset(job_id, dataset_path)
            return completed
        research["completed_at"] = event_time
    elif event_type == "failed":
        job["status"] = "research_failed"
        research["failed_at"] = event_time
    research["last_event"] = event_type
    research["last_message"] = detail
    job["research"] = research
    return save_job(job)


def agent_prompt(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    parsed = job["parsed"]
    brief = parse_lead_prompt(job["prompt"])
    prior = _prior_gate_lesson(job)
    target = int(parsed.get("target_count") or 30)
    sendable = _sendable_target(parsed)
    city = str(parsed.get("city") or "")
    industry = str(parsed.get("industry") or "")
    strategy = _research_strategy(job)
    prompt_lines = [
        f"创建企业获客研究任务：{job['prompt']}",
        f"目标：{city} 做 {industry} 的制造企业，候选 {target} 家，严格可发送 {sendable} 家。",
        f"本任务共享数据根目录：{DATA_ROOT}。调用 python -m capabilities.lead_agent.cli 前，必须在同一命令前缀设置 HERMES_LEAD_AGENT_DATA_ROOT={DATA_ROOT}，确保回写此任务而非专用 profile 的空目录。",
        f"本轮检索策略：{RESEARCH_STRATEGY_LABELS[strategy]}。必须严格遵循，不得自行切换策略。",
        "只使用公开可追溯来源（官网、展会、B2B 平台），不抓取个人联系方式。",
        "输出 CSV 必须包含所有必需字段，且 status 字段为 Ready 或 Review。",
        "研究发现写入 research-events 接口逐步回报进度；完成且数据集绑定后调用 completed。",
    ]
    if strategy == "hybrid":
        prompt_lines.extend(
            [
                "先用已配置的 Tavily API（web_search）以中英文、细分类目建立约 3-4 倍候选池；搜索摘要和目录页只能作为候选线索。",
                "随后必须用浏览器打开官网、展会或其他可追溯公开页面逐家核验；不要因 Tavily 有结果而跳过官网核验。",
                "每次发现候选页面后，必须回到官网逐家核验制造商身份、产品、出口/规模证据和公开业务联系入口。",
            ]
        )
    elif strategy == "api":
        prompt_lines.extend(
            [
                "只使用 Tavily 的 web_search 和 web_extract 建立并核验候选，不得调用浏览器工具或改走网页搜索。",
                "每家企业必须从可追溯公开页面提取：company_overview（企业简介）、main_business（主营范围）、public_business_phone（公开业务电话；无公开电话写“未公开”）、public_business_contact（公开业务邮箱；无公开邮箱保留为空）、contact_route（官网联系页或表单）与 source_url。",
                "同时填写 email_personalization_fact：用于首封邮件的单条真实公开事实，必须来自 source_url，不得从摘要臆测或拼造。",
                "用 web_extract 读取候选官网、展会或公开目录页面；无法从 API 返回内容核验企业简介、主营范围或公开联系路径的企业一律标为 Review，不得补造证据或联系方式。",
                "此策略用于可预测 API 成本与广覆盖；最终 Ready 只允许保留 API 内容中可追溯到公开页面的证据。只有公开企业邮箱 + 公开来源 + MX 已验证才可进入邮件发送队列；电话仅供人工复核，不自动外呼。",
            ]
        )
    else:
        prompt_lines.extend(
            [
                "只使用浏览器工具搜索、打开候选和核验页面；不得调用 web_search 或 web_extract，也不得消耗 Tavily API 配额。",
                "通过中英文与细分类目逐步扩大搜索范围，并逐家打开官网、展会或其他可追溯公开页面核验制造商身份、产品、出口/规模证据和公开业务联系入口。",
            ]
        )
    if prior:
        prompt_lines.append(
            f"历史安全复盘：同一城市/行业上一次任务可发送 {prior.get('sendable_actual', '?')}/{prior.get('sendable_target', '?')}，"
            f"失败码：{', '.join(str(f) for f in prior.get('failure_codes', []))}。"
        )
    return {"job_id": job_id, "prompt": "\n".join(prompt_lines), "destination_csv": str(DATA_ROOT / "data" / f"{job_id}-data.csv")}


def review_queue(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if not job.get("dataset_path"):
        raise FileNotFoundError("尚未绑定数据集")
    rows = load_rows(Path(str(job["dataset_path"])))
    queue_rows = [row for row in rows if is_queue_ready(row)]
    parsed = job["parsed"]
    items: list[dict[str, Any]] = []
    for row in queue_rows:
        subject, body = personalized_draft(row, str(parsed["offer_name"]), int(parsed["offer_price_cny"]))
        email = row.get("public_business_contact", "")
        domain = ""
        if "@" in email:
            domain = email.rsplit("@", 1)[-1].lower()
        items.append(
            {
                "company_name": row.get("company_name", ""),
                "email": email,
                "email_kind": "企业域名邮箱" if domain not in PUBLIC_MAIL_DOMAINS else "公共邮箱",
                "email_warning": "公共邮箱域名" if domain in PUBLIC_MAIL_DOMAINS else "",
                "subject": subject,
                "body": body,
                "evidence_url": row.get("source_url", ""),
                "evidence_urls": _source_urls(row.get("source_url", "")),
                "export_evidence": row.get("export_or_market_evidence", ""),
                "scale_evidence": row.get("scale_evidence", ""),
                "public_listing": row.get("email_public_listing", ""),
                "mx_status": row.get("email_domain_mx", ""),
                "contact_route": row.get("contact_route", ""),
                "approved": job.get("approved_company_names", []).count(row.get("company_name", "")) > 0,
                "sent": any(
                    event.get("event_type") == "sent" and event.get("company_name") == row.get("company_name")
                    for event in (job.get("outreach_events") or [])
                ),
            }
        )
    sent_count = sum(1 for item in items if item["sent"])
    approved_count = sum(1 for item in items if item["approved"])
    return {"items": items, "count": len(items), "sent_count": sent_count, "approved_count": approved_count}


def approve_job(
    job_id: str,
    *,
    confirmed: bool = False,
    approved_by: str = "",
    company_names: list[str],
) -> dict[str, Any]:
    if not confirmed:
        raise ValueError("请确认审批操作")
    job = get_job(job_id)
    queue = [row for row in load_rows(Path(str(job["dataset_path"]))) if is_queue_ready(row)]
    queue_names = {row.get("company_name", "") for row in queue}
    approved = sorted(set(name for name in company_names if name in queue_names))
    if not approved:
        raise ValueError("只能批准 Ready 队列中的企业")
    job["approved"] = True
    job["approved_company_names"] = approved
    job["approved_by"] = approved_by
    job["approved_at"] = now_iso()
    quality = job.get("data_quality") or {}
    sendable_target = int(quality.get("required_queue_ready_count") or 0)
    if len(approved) < sendable_target:
        job["status"] = "approved_partial"
        job["approval_scope"] = {
            "mode": "partial",
            "approved_count": len(approved),
            "sendable_target_count": sendable_target,
            "remaining_gap": sendable_target - len(approved),
            "quality_passed": False,
        }
    else:
        job["status"] = "approved"
    return save_job(job)


def send_manifest(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    if not job.get("approved"):
        raise ValueError("尚未批准任何企业")
    queue = review_queue(job_id)["items"]
    pending = [item for item in queue if item["approved"] and not item["sent"]]
    return {
        "items": pending,
        "pending_count": len(pending),
        "max_per_batch": 5,
        "rules": [
            "一企一封，不使用批量密送。",
            "默认每日最多 5 封。",
            "每封引用一条可追溯真实企业事实。",
            "退信停止自动重试；明确拒绝立即标记 Do not contact。",
        ],
    }


def record_outreach_event(
    job_id: str,
    *,
    company_name: str,
    event_type: str,
    detail: str = "",
    thread_url: str = "",
) -> dict[str, Any]:
    job = get_job(job_id)
    if company_name not in job.get("approved_company_names", []):
        raise ValueError("只能对已批准企业记录外联事件")
    events = list(job.get("outreach_events") or [])
    sent_events = [e for e in events if e.get("company_name") == company_name and e.get("event_type") == "sent"]
    if event_type == "sent":
        if sent_events:
            raise ValueError("禁止重复发送")
        if not detail or "Gmail" not in detail:
            raise ValueError("Gmail 可见结果不能为空")
    else:
        if not sent_events:
            raise ValueError("尚无已发送记录，不能记录回复/退信")
    event_time = now_iso()
    events.append(
        {
            "id": f"outreach-{uuid4().hex[:12]}",
            "company_name": company_name,
            "event_type": event_type,
            "detail": detail,
            "thread_url": thread_url,
            "created_at": event_time,
        }
    )
    job["outreach_events"] = events
    summary = {"sent_count": 0, "replied_count": 0, "bounced_count": 0, "opted_out_count": 0, "approved_count": len(job.get("approved_company_names", []))}
    for event in events:
        key = f"{event['event_type']}_count"
        if key in summary:
            summary[key] += 1
    summary["last_event_at"] = event_time
    job["outreach_summary"] = summary
    if summary["sent_count"] > 0 and not job.get("status", "").startswith("monitoring"):
        job["status"] = "monitoring"
    save_job(job)
    return {**events[-1]}


def feishu_payload(job_id: str) -> dict[str, Any]:
    job = get_job(job_id)
    target = load_feishu_target()
    if not target:
        raise ValueError("尚未配置飞书目标")
    events = job.get("outreach_events") or []
    items: list[dict[str, Any]] = []
    for row in load_rows(Path(str(job["dataset_path"]))):
        company = row.get("company_name", "")
        if company not in job.get("approved_company_names", []):
            continue
        company_events = [e for e in events if e.get("company_name") == company]
        sent = any(e.get("event_type") == "sent" for e in company_events)
        last_reply = next(
            (e.get("event_type", "") for e in reversed(company_events) if e.get("event_type") != "sent"),
            "待首次检查",
        )
        items.append(
            {
                "company_name": company,
                "fields": {
                    "线索ID": f"{job_id}:{company}",
                    "企业名称": company,
                    "收件邮箱": row.get("public_business_contact", ""),
                    "产品/市场定位": f"{row.get('product_focus', '')} / {row.get('export_or_market_evidence', '')}",
                    "来源/证据": row.get("source_url", ""),
                    "个性化事实": f"{row.get('scale_evidence', '')}; {row.get('export_or_market_evidence', '')}",
                    "发送状态": "已发送" if sent else "未发送",
                    "回复状态": last_reply,
                },
            }
        )
    return {"items": items, "count": len(items), "target": target}


def feishu_agent_prompt(job_id: str) -> dict[str, Any]:
    target = load_feishu_target()
    if not target:
        raise ValueError("飞书目标未配置")
    payload = feishu_payload(job_id)
    prompt = (
        f"将 {payload['count']} 条企业获客记录写入飞书多维表格。\n"
        f"飞书 Base: {target.get('base_title', '')} / {target.get('table_name', '')}\n"
        f"Base URL: {target.get('base_url', '')}\n"
        f"必需字段：{', '.join(target.get('required_fields', []))}\n"
        "使用 lark-cli base +field-list 查看真实字段，再用 +record-search 和 +record-upsert 逐条幂等写入。\n"
        "完成后回写 feishu-sync-events 接口（不要只返回成功信息）。"
    )
    return {"job_id": job_id, "prompt": prompt}


def record_feishu_agent_sync(
    job_id: str,
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    if not records:
        raise ValueError("同步结果不能为空")
    job = get_job(job_id)
    job.setdefault("feishu", {})
    synced = sum(1 for r in records if r.get("status") == "success")
    failed = len(records) - synced
    record_ids = (job["feishu"].get("record_ids") or {}).copy()
    for record in records:
        if record.get("company_name") and record.get("record_id"):
            record_ids[record["company_name"]] = record["record_id"]
    job["feishu"] = {
        "synced": synced,
        "failed": failed,
        "record_ids": record_ids,
        "last_sync_at": now_iso(),
    }
    return save_job(job)["feishu"]


def feishu_sync(job_id: str) -> dict[str, Any]:
    from .feishu import tenant_access_token, upsert_record

    job = get_job(job_id)
    feishu_keys = ("FEISHU_APP_ID", "FEISHU_APP_SECRET", "FEISHU_BITABLE_APP_TOKEN", "FEISHU_BITABLE_TABLE_ID")
    app_id = os.environ.get(feishu_keys[0], "")
    app_secret = os.environ.get(feishu_keys[1], "")
    app_token = os.environ.get(feishu_keys[2], "")
    table_id = os.environ.get(feishu_keys[3], "")
    if not all([app_id, app_secret, app_token, table_id]):
        raise ValueError("飞书 OpenAPI 未配置")
    target = f"{app_token}:{table_id}"
    previous_feishu = job.get("feishu") or {}
    record_ids = (
        (previous_feishu.get("record_ids") or {}).copy()
        if previous_feishu.get("target") in {None, "", target}
        else {}
    )
    token = tenant_access_token(app_id, app_secret)
    events = list(job.get("outreach_events") or [])
    successes = 0
    failures: list[dict[str, str]] = []
    for row in load_rows(Path(str(job["dataset_path"]))):
        company = row.get("company_name", "")
        company_events = [event for event in events if event.get("company_name") == company]
        sent = any(event.get("event_type") == "sent" for event in company_events)
        reply_events = [event for event in company_events if event.get("event_type") in {"replied", "bounced", "opted_out", "no_reply"}]
        latest_reply = reply_events[-1].get("event_type", "") if reply_events else "未检查"
        fields = {
            "任务ID": job_id,
            "企业名称": company,
            "地区": row.get("location", ""),
            "产品": row.get("product_focus", ""),
            "公开业务邮箱": row.get("public_business_contact", ""),
            "证据URL": row.get("source_url", ""),
            "MX状态": row.get("email_domain_mx", ""),
            "名单状态": row.get("status", ""),
            "人工审核": "已批准" if company in job.get("approved_company_names", []) else "待审核",
            "发送状态": "已发送" if sent else "未发送",
            "回复状态": latest_reply,
        }
        try:
            record_ids[company] = upsert_record(
                token=token,
                app_token=app_token,
                table_id=table_id,
                fields=fields,
                record_id=record_ids.get(company, ""),
            )
            successes += 1
        except Exception:
            failures.append({"company": company, "error": "飞书写入失败"})
    job["feishu"] = {
        "synced": successes,
        "failed": len(failures),
        "failures": failures,
        "record_ids": record_ids,
        "target": target,
        "last_sync_at": now_iso(),
    }
    save_job(job)
    return job["feishu"]


def record_reply_cron(
    job_id: str,
    *,
    cron_job_id: str,
    name: str,
    schedule: str,
    enabled: bool = True,
) -> dict[str, Any]:
    job = get_job(job_id)
    if not job.get("approved"):
        raise ValueError("尚未批准任何企业")
    events = job.get("outreach_events") or []
    if not any(event.get("event_type") == "sent" for event in events):
        raise ValueError("至少有 1 家已发送记录才能创建回复巡检")
    feishu = job.get("feishu") or {}
    if not feishu.get("synced"):
        raise ValueError("至少成功同步飞书 1 条记录才能创建回复巡检")
    existing = job.get("reply_cron")
    if existing:
        if existing.get("cron_job_id") != cron_job_id:
            raise ValueError("禁止重复创建回复巡检")
        job["reply_cron"] = {**existing, "enabled": enabled, "recorded_at": now_iso()}
    else:
        job["reply_cron"] = {
            "cron_job_id": cron_job_id,
            "name": name,
            "schedule": schedule,
            "enabled": enabled,
            "recorded_at": now_iso(),
        }
    return save_job(job)
