"""Deterministic, evidence-backed M1 product diagnostics."""

from __future__ import annotations

import hashlib
from typing import Any


def _diagnosis_id(product_id: str, fingerprint: str, dimension: str) -> str:
    digest = hashlib.sha256(
        f"{product_id}:{fingerprint}:{dimension}".encode()
    ).hexdigest()
    return f"diagnosis_{digest[:24]}"


def diagnose_product(
    product: dict[str, Any], *, evidence_ids: list[str]
) -> list[dict[str, Any]]:
    """Return explainable opportunities without inventing unavailable metrics."""

    findings: list[dict[str, Any]] = []
    product_id = product["id"]
    fingerprint = product["content_fingerprint"]

    def add(
        dimension: str,
        severity: str,
        score: int,
        rationale: str,
        recommendation: str,
    ) -> None:
        findings.append(
            {
                "dimension": dimension,
                "evidence_ids": list(evidence_ids),
                "id": _diagnosis_id(product_id, fingerprint, dimension),
                "opportunity_score": score,
                "product_id": product_id,
                "rationale": rationale,
                "recommendation": recommendation,
                "severity": severity,
            }
        )

    if not product.get("cover_image_url"):
        add(
            "cover",
            "warning",
            88,
            "当前同步结果没有可验证的商品封面素材。",
            "先从本店已授权素材中选择真实图片，再制作突出核心套餐与使用场景的封面草稿。",
        )

    title = str(product.get("title") or "").strip()
    if len(title) < 8:
        add(
            "title",
            "opportunity",
            76,
            f"当前标题仅 {len(title)} 个字符，商品、场景或核心权益表达可能不足。",
            "补充品类、人数或场景信息，但不要写入后台未提供的份量与权益。",
        )
    elif len(title) > 40:
        add(
            "title",
            "info",
            58,
            f"当前标题为 {len(title)} 个字符，移动端首屏可能难以快速识别重点。",
            "把核心品类和购买理由前置，删去重复修饰语。",
        )

    description = str(product.get("description") or "").strip()
    if len(description) < 20:
        add(
            "description",
            "opportunity",
            72,
            f"当前简介仅 {len(description)} 个字符，可验证的使用说明和购买理由不足。",
            "围绕适用场景、使用规则和已确认权益补充结构化简介。",
        )

    if not product.get("tags"):
        add(
            "tags",
            "info",
            54,
            "当前同步结果没有可验证的标签。",
            "从真实品类、场景和客群中选择标签，避免堆砌与商品无关的热词。",
        )

    if int(product.get("price_fen") or 0) <= 0:
        add(
            "price",
            "critical",
            100,
            "商品价格缺失或为零，不能进入任何价格优化与执行流程。",
            "先在来源后台核实真实价格和有效期，再重新同步。",
        )

    metric = product.get("metric")
    if not metric:
        add(
            "funnel",
            "info",
            45,
            "生意经经营指标尚未授权，当前无法判断曝光、访问、下单和营业额漏斗。",
            "登录抖音生活服务生意经并完成授权同步后，再生成量化漏斗诊断。",
        )
    else:
        visitors = metric.get("visitors")
        orders = metric.get("orders")
        if isinstance(visitors, int) and visitors > 0 and orders == 0:
            add(
                "funnel",
                "warning",
                92,
                f"当前区间有 {visitors} 个访问但没有可验证订单。",
                "优先检查封面、标题、权益说明和价格阻力，并以单变量实验验证。",
            )

    return sorted(findings, key=lambda item: item["opportunity_score"], reverse=True)
