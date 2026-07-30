from plugins.map_location.domain.scoring import score_scan


COUNTS = {
    "commercial": 5,
    "direct_competitor": 4,
    "office": 6,
    "residential": 8,
    "school": 2,
    "transit": 4,
}


def test_missing_budget_blocks_recommendation() -> None:
    result = score_scan(
        category_counts=COUNTS,
        geocode_confidence=100,
        geocode_comprehension=100,
        precise=True,
        successful_categories=7,
        total_categories=7,
        budget=None,
    )

    assert result["allHardGatesPassed"] is False
    assert result["decision"] == "needs_evidence"
    assert "monthlyRent" in result["missingInputs"]
    assert result["capital"] is None


def test_complete_budget_calculates_break_even_and_passes_gates() -> None:
    result = score_scan(
        category_counts=COUNTS,
        geocode_confidence=100,
        geocode_comprehension=100,
        precise=True,
        successful_categories=7,
        total_categories=7,
        budget={
            "depositMonths": 2,
            "equipmentCost": 50_000,
            "fitOutCost": 100_000,
            "grossMarginRate": 0.65,
            "monthlyRent": 10_000,
            "monthlyStaffCost": 20_000,
            "operatingDaysPerMonth": 30,
            "prepaidRentMonths": 1,
            "unitPrice": 20,
            "workingCapital": 120_000,
        },
    )

    assert result["allHardGatesPassed"] is True
    assert result["capital"]["openingCapital"] == 300_000
    assert result["capital"]["dailyBreakEvenOrders"] == 77
    assert result["capital"]["cashBufferMonths"] == 4
    assert result["capital"]["allocation"] == [
        {
            "id": "rent",
            "label": "押金与预付租金",
            "amount": 30_000,
            "percentage": 10.0,
        },
        {
            "id": "fit_out",
            "label": "装修",
            "amount": 100_000,
            "percentage": 33.3,
        },
        {
            "id": "equipment",
            "label": "设备",
            "amount": 50_000,
            "percentage": 16.7,
        },
        {
            "id": "working_capital",
            "label": "流动资金",
            "amount": 120_000,
            "percentage": 40.0,
        },
    ]
    resilience = next(
        dimension
        for dimension in result["dimensions"]
        if dimension["id"] == "resilience"
    )
    assert resilience["score"] is None
    assert result["decision"] == "recommend"


def test_low_geocode_confidence_fails_location_gate() -> None:
    result = score_scan(
        category_counts=COUNTS,
        geocode_confidence=40,
        geocode_comprehension=50,
        precise=False,
        successful_categories=7,
        total_categories=7,
        budget=None,
    )

    location_gate = next(
        gate for gate in result["hardGates"] if gate["id"] == "location_confirmed"
    )
    assert location_gate["passed"] is False
    assert result["allHardGatesPassed"] is False
