"""Create the review-first four-sheet outreach workbook."""

from __future__ import annotations

import csv
import re
from datetime import date
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

REQUIRED_DATASET_COLUMNS = (
    "rank",
    "priority",
    "company_name",
    "location",
    "product_focus",
    "export_or_market_evidence",
    "scale_evidence",
    "public_business_contact",
    "contact_route",
    "source_url",
    "fit_score",
    "status",
    "research_note",
)
QUEUE_DATASET_COLUMNS = ("email_public_listing", "email_domain_mx")
PROFILE_DATASET_COLUMNS = (
    "company_overview",
    "main_business",
    "public_business_phone",
    "email_personalization_fact",
)
DEPRECATED_COLUMN_ALIASES = {
    "products": "product_focus",
    "mail_status": "status",
    "export_evidence": "export_or_market_evidence",
    "company_size_evidence": "scale_evidence",
}
UNRESOLVED_MARKERS = (
    "待核验",
    "待官网复核",
    "待补证",
    "待首通确认",
    "待确认",
    "待核",
    "需复核",
    "需补证",
    "未核实",
    "未公开",
    "未披露",
    "未找到",
    "无明确",
    "缺少",
    "不详",
)


def validate_dataset_contract(csv_path: Path, *, require_company_profile: bool = False) -> dict[str, object]:
    """Fail closed when an Agent invents aliases instead of the project schema."""

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = list(reader.fieldnames or [])
        rows = list(reader)
    duplicate_headers = sorted({header for header in headers if headers.count(header) > 1})
    deprecated_aliases = sorted(alias for alias in DEPRECATED_COLUMN_ALIASES if alias in headers)
    required_columns = REQUIRED_DATASET_COLUMNS + (PROFILE_DATASET_COLUMNS if require_company_profile else ())
    missing = [column for column in required_columns if column not in headers]
    ready_rows = [row for row in rows if (row.get("status") or "").strip() == "Ready"]
    if ready_rows:
        missing.extend(column for column in QUEUE_DATASET_COLUMNS if column not in headers)
    if missing or duplicate_headers or deprecated_aliases:
        alias_hints = [
            (
                "mail_status 是发送状态，不能替代名单资格字段 status"
                if alias == "mail_status"
                else f"{alias} 不能替代 {canonical}"
            )
            for alias, canonical in DEPRECATED_COLUMN_ALIASES.items()
            if alias in headers
        ]
        parts = []
        if missing:
            parts.append(f"缺少标准字段：{', '.join(dict.fromkeys(missing))}")
        if duplicate_headers:
            parts.append(f"重复字段：{', '.join(duplicate_headers)}")
        if alias_hints:
            parts.append(f"检测到禁用别名：{'，'.join(alias_hints)}")
        raise ValueError("CSV 字段合同不合格；" + "；".join(parts))
    profile_incomplete_rows: list[dict[str, object]] = []
    if require_company_profile:
        for index, row in enumerate(rows, start=1):
            missing_profile_fields = [
                field
                for field in ("company_overview", "main_business", "email_personalization_fact")
                if not has_resolved_value(row, field)
            ]
            has_public_contact_path = any(
                has_resolved_value(row, field)
                for field in ("public_business_contact", "public_business_phone", "contact_route")
            )
            if missing_profile_fields or not has_public_contact_path:
                profile_incomplete_rows.append(
                    {
                        "row": index,
                        "missing": missing_profile_fields
                        + ([] if has_public_contact_path else ["公开电话、邮箱或联系入口"]),
                    }
                )
    if profile_incomplete_rows:
        details = "；".join(
            f"第{item['row']}行缺少{'、'.join(item['missing'])}" for item in profile_incomplete_rows
        )
        raise ValueError("API 企业档案不完整；" + details)
    return {
        "headers": headers,
        "row_count": len(rows),
        "ready_row_count": len(ready_rows),
        "deprecated_aliases": deprecated_aliases,
        "require_company_profile": require_company_profile,
    }


def has_resolved_value(row: dict[str, str], field: str) -> bool:
    value = row.get(field, "").strip()
    return bool(value) and not any(marker in value for marker in UNRESOLVED_MARKERS)


def is_strict_ready(row: dict[str, str]) -> bool:
    source_urls = [item.strip() for item in re.split(r"\s*[;；]\s*", row.get("source_url", ""))]
    return (
        row.get("status") == "Ready"
        and bool(row.get("company_name", "").strip())
        and bool(row.get("location", "").strip())
        and bool(row.get("product_focus", "").strip())
        and any(url.startswith(("https://", "http://")) for url in source_urls)
        and has_resolved_value(row, "export_or_market_evidence")
        and has_resolved_value(row, "scale_evidence")
    )


def load_rows(csv_path: Path) -> list[dict[str, str]]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [{key: (value or "").strip() for key, value in row.items()} for row in csv.DictReader(handle)]


def is_queue_ready(row: dict[str, str]) -> bool:
    email = row.get("public_business_contact", "")
    public = row.get("email_public_listing", "")
    mx = row.get("email_domain_mx", "")
    return (
        is_strict_ready(row)
        and bool(EMAIL_RE.match(email))
        and "公开" in public
        and not any(marker in public for marker in UNRESOLVED_MARKERS)
        and (mx == "MX 已验证" or mx.startswith("MX 已验证（"))
    )


def personalized_draft(row: dict[str, str], offer_name: str, offer_price: int) -> tuple[str, str]:
    company = row.get("company_name", "贵司")
    fact = (
        row.get("email_personalization_fact")
        or row.get("main_business")
        or row.get("export_or_market_evidence")
        or row.get("scale_evidence")
        or row.get("research_note")
        or "贵司已在公开渠道展示产品与海外业务"
    ).rstrip("。！？!?；;，, ")
    subject = f"关于{company}海外获客的3个可检查点"
    body = (
        f"您好，{company} 外贸/海外市场负责人：\n\n"
        f"我看到贵司公开资料提到：{fact}。\n\n"
        "我们帮助制造企业出海，不是泛建站：先做能承接海外采购询盘的多语言网站，"
        "再通过 SEO 提升核心产品词在 Google/Bing 的自然搜索表现，用 GEO 建立让 ChatGPT、Gemini、"
        "Perplexity 等 AI 更容易理解和引用的品牌证据，并把线索接进 CRM 追到商机和营收。\n\n"
        f"我们目前有一个 {offer_price} 元的“{offer_name}”，会基于公开页面给出网站承接、SEO/GEO 可见性"
        "和海外询盘路径的优先级清单，不会在未核验基线前承诺排名或营收结果。\n\n"
        "方便约 20 分钟吗？我会把目前最影响海外曝光和询盘转化的三个问题讲清楚；若不相关，"
        "回复“不需要”即可，我不会再打扰。\n\n"
        "祝好，\n"
        "若宇｜外贸经理\n"
        "yzhe3778@gmail.com｜19222671164\n"
        "微信：若宇 9488"
    )
    return subject, body


def _style_sheet(sheet, widths: Iterable[int] | None = None, *, fit_to_width: int = 1) -> None:
    header_fill = PatternFill("solid", fgColor="17324D")
    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = Font(name="PingFang SC", size=10, color="FFFFFF", bold=True)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.font = Font(name="PingFang SC", size=9)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    for index, width in enumerate(widths or [], start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.row_dimensions[1].height = 30
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.page_setup.fitToWidth = fit_to_width
    sheet.page_setup.fitToHeight = 0
    sheet.print_title_rows = "1:1"
    sheet.print_area = sheet.dimensions
    sheet.page_margins.left = 0.2
    sheet.page_margins.right = 0.2
    sheet.page_margins.top = 0.4
    sheet.page_margins.bottom = 0.4


def build_workbook(
    csv_path: Path,
    output_path: Path,
    *,
    prompt: str,
    offer_name: str,
    offer_price: int,
    target_count: int | None = None,
    sendable_target_count: int | None = None,
) -> dict[str, object]:
    source_rows = load_rows(csv_path)
    rows = source_rows[:target_count] if target_count else source_rows
    queue = [row for row in rows if is_queue_ready(row)]
    workbook = Workbook()
    leads = workbook.active
    leads.title = "外联名单"
    lead_headers = [
        "序号", "优先级", "企业名称", "地区", "产品重点", "出口/市场证据", "规模证据",
        "企业简介", "主营范围", "公开业务电话", "公开商务邮箱/联系入口", "联系路径", "公开性", "MX 状态",
        "邮件个性化事实", "证据 URL", "适配分", "状态", "研究备注",
    ]
    leads.append(lead_headers)
    for row in rows:
        leads.append(
            [
                row.get("rank"), row.get("priority"), row.get("company_name"), row.get("location"),
                row.get("product_focus"), row.get("export_or_market_evidence"), row.get("scale_evidence"),
                row.get("company_overview"), row.get("main_business"), row.get("public_business_phone"),
                row.get("public_business_contact"), row.get("contact_route"), row.get("email_public_listing"),
                row.get("email_domain_mx"), row.get("email_personalization_fact"), row.get("source_url"), row.get("fit_score"), row.get("status"),
                row.get("research_note"),
            ]
        )
    _style_sheet(
        leads,
        [8, 10, 34, 16, 28, 42, 38, 42, 38, 22, 28, 30, 22, 18, 16, 42, 44, 10, 12, 46],
        fit_to_width=2,
    )

    guide = workbook.create_sheet("使用说明")
    guide.append(["项目", "内容"])
    for key, value in [
        ("原始需求", prompt),
        ("数据来源", str(csv_path)),
        ("生成日期", date.today().isoformat()),
        ("候选企业", str(len(rows))),
        ("候选目标", str(target_count or len(rows))),
        ("Agent 可审批队列", str(len(queue))),
        ("可发送目标", str(sendable_target_count or len(queue))),
        ("可发送缺口", str(max((sendable_target_count or len(queue)) - len(queue), 0))),
        ("目标状态", "已达标" if len(rows) >= (target_count or 0) and len(queue) >= (sendable_target_count or 0) else "未达标"),
        ("联系信息口径", "只使用公开的企业级商务邮箱或官网入口，不包含私人联系方式。"),
        ("MX 说明", "MX 只证明域名公布了收信设施，不证明单个邮箱存在或邮件必然送达。"),
        ("发送边界", "本工作簿只生成草稿与待审批队列；人工批准前不得发送。"),
    ]:
        guide.append([key, value])
    _style_sheet(guide, [24, 110])

    send_queue = workbook.create_sheet("Agent发送队列")
    send_queue.append(["序号", "企业名称", "公开业务邮箱", "MX", "证据 URL", "邮件主题", "邮件草稿", "人工审核", "发送状态", "回复状态"])
    for index, row in enumerate(queue, start=1):
        subject, body = personalized_draft(row, offer_name, offer_price)
        send_queue.append([index, row.get("company_name"), row.get("public_business_contact"), row.get("email_domain_mx"), row.get("source_url"), subject, body, "待人工审核", "未发送", "未检查"])
    _style_sheet(send_queue, [8, 34, 32, 16, 44, 42, 90, 18, 16, 16], fit_to_width=2)

    rules = workbook.create_sheet("Agent执行规则")
    rules.append(["规则", "强制约束"])
    for title, constraint in [
        ("入队条件", "只有 Ready + 公开业务邮箱 + MX 已验证可进入队列。"),
        ("人工审批", "发送前逐家勾选；批准不等于自动发送。"),
        ("发送节奏", "默认每日最多 5 封，一企一封，不使用批量密送。"),
        ("个性化", "每封必须引用外联名单中一条可追溯的真实企业事实。"),
        ("退信/拒绝", "退信停止自动重试；明确拒绝或退订立即标记 Do not contact。"),
        ("验证口径", "已发送不等于已送达；MX 已验证不等于邮箱存在。"),
    ]:
        rules.append([title, constraint])
    _style_sheet(rules, [24, 110])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(output_path)
    candidate_target = target_count or len(rows)
    sendable_target = sendable_target_count or len(queue)
    return {
        "source_rows": len(source_rows),
        "rows": len(rows),
        "target_count": candidate_target,
        "queue_ready": len(queue),
        "sendable_target_count": sendable_target,
        "sendable_gap": max(sendable_target - len(queue), 0),
        "goal_met": len(rows) >= candidate_target and len(queue) >= sendable_target,
        "output_path": str(output_path),
    }
