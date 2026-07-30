"""Deterministic, inspectable location scoring."""

from __future__ import annotations

from typing import Any


WEIGHTS = {
    "demand": 25,
    "capital": 25,
    "accessibility": 15,
    "competition": 15,
    "location_fit": 10,
    "resilience": 10,
}


def _clamp(value: float) -> int:
    return round(max(0.0, min(100.0, value)))


def _capital(budget: dict[str, Any] | None) -> tuple[dict[str, Any] | None, list[str]]:
    if budget is None:
        return None, [
            "monthlyRent",
            "fitOutCost",
            "equipmentCost",
            "monthlyStaffCost",
            "grossMarginRate",
        ]

    required = (
        "monthlyRent",
        "fitOutCost",
        "equipmentCost",
        "monthlyStaffCost",
        "grossMarginRate",
    )
    missing = [field for field in required if budget.get(field) is None]
    if missing:
        return None, missing

    rent = float(budget["monthlyRent"])
    monthly_fixed = (
        rent
        + float(budget["monthlyStaffCost"])
        + float(budget.get("monthlyOtherFixedCost") or 0)
    )
    allocation_items = [
        (
            "rent",
            "押金与预付租金",
            rent
            * (
                int(budget.get("depositMonths") or 0)
                + int(budget.get("prepaidRentMonths") or 0)
            ),
        ),
        ("fit_out", "装修", float(budget["fitOutCost"])),
        ("equipment", "设备", float(budget["equipmentCost"])),
        ("transfer", "转让费", float(budget.get("transferFee") or 0)),
        (
            "licence",
            "证照与开办服务",
            float(budget.get("licenceAndServiceCost") or 0),
        ),
        ("inventory", "首批备货", float(budget.get("initialInventoryCost") or 0)),
        ("marketing", "开业营销", float(budget.get("openingMarketingCost") or 0)),
        ("working_capital", "流动资金", float(budget.get("workingCapital") or 0)),
    ]
    opening_capital = sum(amount for _, _, amount in allocation_items)
    margin = float(budget["grossMarginRate"])
    operating_days = int(budget.get("operatingDaysPerMonth") or 30)
    monthly_break_even = monthly_fixed / margin
    daily_break_even = monthly_break_even / operating_days
    unit_price = float(budget.get("unitPrice") or 0)
    cash_buffer = (
        float(budget.get("workingCapital") or 0) / monthly_fixed
        if monthly_fixed > 0
        else 0
    )
    return (
        {
            "openingCapital": round(opening_capital, 2),
            "monthlyFixedCost": round(monthly_fixed, 2),
            "monthlyBreakEvenRevenue": round(monthly_break_even, 2),
            "dailyBreakEvenRevenue": round(daily_break_even, 2),
            "dailyBreakEvenOrders": (
                round(daily_break_even / unit_price) if unit_price > 0 else None
            ),
            "cashBufferMonths": round(cash_buffer, 1),
            "allocation": [
                {
                    "id": item_id,
                    "label": label,
                    "amount": round(amount, 2),
                    "percentage": round(amount / opening_capital * 100, 1),
                }
                for item_id, label, amount in allocation_items
                if amount > 0 and opening_capital > 0
            ],
        },
        [],
    )


def score_scan(
    *,
    category_counts: dict[str, int],
    geocode_confidence: int,
    geocode_comprehension: int,
    precise: bool,
    successful_categories: int,
    total_categories: int,
    budget: dict[str, Any] | None,
    user_confirmed: bool = False,
) -> dict[str, Any]:
    demand = _clamp(
        category_counts.get("residential", 0) * 6
        + category_counts.get("office", 0) * 5
        + category_counts.get("school", 0) * 5
        + category_counts.get("commercial", 0) * 4
        + category_counts.get("transit", 0) * 3
    )
    competitor_count = category_counts.get("direct_competitor", 0)
    if competitor_count == 0:
        competition = 45
    elif competitor_count <= 8:
        competition = _clamp(85 - abs(competitor_count - 4) * 7)
    else:
        competition = _clamp(65 - (competitor_count - 8) * 5)
    accessibility = _clamp(
        25
        + category_counts.get("transit", 0) * 9
        + category_counts.get("commercial", 0) * 2
    )
    location_fit = _clamp(
        20
        + min(40, category_counts.get("commercial", 0) * 5)
        + min(
            40,
            (category_counts.get("residential", 0) + category_counts.get("office", 0))
            * 3,
        )
    )
    resilience = None
    capital, missing = _capital(budget)
    capital_score = None
    if capital is not None:
        capital_score = _clamp(30 + min(capital["cashBufferMonths"], 6) * 12)

    location_gate = user_confirmed or (
        precise and geocode_confidence >= 70 and geocode_comprehension >= 70
    )
    capital_gate = capital is not None
    cash_gate = capital is not None and capital["cashBufferMonths"] >= 3
    hard_gates = [
        {
            "id": "location_confirmed",
            "label": "候选地址定位可信",
            "passed": location_gate,
            "detail": (
                "用户已在地图上确认该坐标。"
                if user_confirmed
                else "地址解析精度满足自动分析要求。"
                if location_gate
                else "地址需要人工确认后才能形成投资建议。"
            ),
        },
        {
            "id": "capital_inputs",
            "label": "资金输入完整",
            "passed": capital_gate,
            "detail": (
                "已取得最低资金模型输入。"
                if capital_gate
                else "补充租金、装修、设备、人员与毛利率。"
            ),
        },
        {
            "id": "cash_buffer",
            "label": "现金缓冲不少于 3 个月",
            "passed": cash_gate,
            "detail": (
                f"当前流动资金约覆盖 {capital['cashBufferMonths']} 个月固定成本。"
                if capital is not None
                else "需先补充资金模型。"
            ),
        },
    ]

    dimension_values = {
        "demand": demand,
        "accessibility": accessibility,
        "competition": competition,
        "location_fit": location_fit,
        "resilience": resilience,
        "capital": capital_score,
    }
    available = {
        key: value for key, value in dimension_values.items() if value is not None
    }
    available_weight = sum(WEIGHTS[key] for key in available)
    provisional = round(
        sum(available[key] * WEIGHTS[key] for key in available) / available_weight
    )
    confidence = _clamp(
        (50 if user_confirmed else (geocode_confidence + geocode_comprehension) / 4)
        + (successful_categories / max(1, total_categories)) * 40
        + (10 if capital_gate else 0)
    )
    all_gates_passed = all(gate["passed"] for gate in hard_gates)
    decision = (
        "recommend"
        if all_gates_passed and provisional >= 75 and confidence >= 70
        else "conditional"
        if all_gates_passed and provisional >= 60
        else "needs_evidence"
    )

    labels = {
        "demand": "需求与客群匹配",
        "capital": "资金与现金健康",
        "accessibility": "交通可达",
        "competition": "竞争空间",
        "location_fit": "地段与店型匹配",
        "resilience": "经营韧性",
    }
    return {
        "overallScore": provisional,
        "confidence": confidence,
        "decision": decision,
        "allHardGatesPassed": all_gates_passed,
        "dimensions": [
            {
                "id": key,
                "label": labels[key],
                "score": dimension_values[key],
                "weight": WEIGHTS[key],
            }
            for key in WEIGHTS
        ],
        "hardGates": hard_gates,
        "missingInputs": missing,
        "capital": capital,
    }
