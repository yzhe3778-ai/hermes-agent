"""Optimization-plan validation with factual and margin safety gates."""

from __future__ import annotations

from typing import Any


ALLOWED_FIELDS = {"cover", "title", "description", "tags", "price", "benefits"}
RISK_TERMS = ("百分百", "绝对", "全网最低", "第一名", "治愈", "永久有效")


def validate_changes(
    changes: list[dict[str, Any]],
    *,
    baseline: dict[str, Any],
    cost_fen: int | None,
    min_margin_rate: float,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(code: str, field: str | None, message: str, severity: str) -> None:
        findings.append(
            {"code": code, "field": field, "message": message, "severity": severity}
        )

    if not changes:
        add("NO_CHANGES", None, "至少修改一个商品字段。", "error")
        return findings

    for change in changes:
        field = str(change.get("field") or "")
        value = change.get("proposed_value")
        evidence_ids = change.get("source_evidence_ids") or []
        if field not in ALLOWED_FIELDS:
            add("FIELD_NOT_ALLOWED", None, "方案包含不允许修改的字段。", "error")
            continue
        if field in seen:
            add("DUPLICATE_FIELD", field, "同一字段只能出现一次。", "error")
            continue
        seen.add(field)
        baseline_key = {
            "benefits": "benefits",
            "cover": "coverImageUrl",
            "description": "description",
            "price": "priceFen",
            "tags": "tags",
            "title": "title",
        }[field]
        if value == baseline.get(baseline_key):
            add("NO_EFFECT", field, "建议值与当前线上基线相同。", "error")

        if field == "title":
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 60:
                add("TITLE_LENGTH", field, "标题必须是 1 到 60 个字符。", "error")
            elif any(term in value for term in RISK_TERMS):
                add("RISK_TERM", field, "标题包含未经证实的高风险承诺。", "error")
        elif field == "description":
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 500:
                add("DESCRIPTION_LENGTH", field, "简介必须是 1 到 500 个字符。", "error")
            elif any(term in value for term in RISK_TERMS):
                add("RISK_TERM", field, "简介包含未经证实的高风险承诺。", "error")
        elif field == "tags":
            if (
                not isinstance(value, list)
                or not 1 <= len(value) <= 10
                or any(not isinstance(tag, str) or not 1 <= len(tag.strip()) <= 20 for tag in value)
            ):
                add("TAG_LIMIT", field, "标签需为 1 到 10 个、每个不超过 20 字。", "error")
        elif field == "price":
            if not isinstance(value, int) or value <= 0:
                add("PRICE_INVALID", field, "价格必须是大于零的分整数。", "error")
            elif cost_fen is None:
                add("COST_REQUIRED", field, "调整价格前必须填写可核实成本。", "error")
            elif (value - cost_fen) / value < min_margin_rate:
                add("MARGIN_FLOOR", field, "新价格低于设定的最低毛利率。", "error")
        elif field == "benefits":
            if not isinstance(value, list) or not value:
                add("BENEFITS_REQUIRED", field, "权益至少包含一项。", "error")
            elif not evidence_ids:
                add("BENEFIT_EVIDENCE_REQUIRED", field, "权益变更必须引用本店证据。", "error")
        elif field == "cover":
            if not isinstance(value, str) or not value.startswith("asset_"):
                add("OWNED_ASSET_REQUIRED", field, "封面必须引用已确认的本店素材。", "error")

        if not str(change.get("rationale") or "").strip():
            add("RATIONALE_REQUIRED", field, "每个字段变更都必须说明依据。", "error")

    if not any(finding["severity"] == "error" for finding in findings):
        add("READY", None, "事实、格式和利润保护检查通过，可提交审批。", "info")
    return findings
