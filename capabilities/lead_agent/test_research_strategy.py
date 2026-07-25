"""Contract tests for per-job lead research strategies."""

from __future__ import annotations

import csv

import pytest

from capabilities.lead_agent import service
from capabilities.lead_agent.workbook import REQUIRED_DATASET_COLUMNS, validate_dataset_contract


def _job(strategy: str) -> dict[str, object]:
    return {
        "id": "lead-test",
        "prompt": "找宁波做口红中型工厂，筛10家",
        "parsed": {
            "city": "宁波",
            "industry": "口红",
            "target_count": 10,
            "sendable_target_count": 10,
        },
        "research_strategy": strategy,
    }


@pytest.mark.parametrize(
    ("strategy", "must_contain", "must_not_contain"),
    [
        ("hybrid", "Tavily API", "只使用 Tavily 的 web_search"),
        ("api", "不得调用浏览器工具", "先用已配置的 Tavily API（web_search）"),
        ("browser", "不得调用 web_search 或 web_extract", "只使用 Tavily 的 web_search"),
    ],
)
def test_agent_prompt_enforces_selected_strategy(monkeypatch, strategy, must_contain, must_not_contain):
    monkeypatch.setattr(service, "get_job", lambda _: _job(strategy))
    monkeypatch.setattr(service, "_prior_gate_lesson", lambda _: None)

    prompt = service.agent_prompt("lead-test")["prompt"]

    assert must_contain in prompt
    assert must_not_contain not in prompt


def test_create_job_persists_strategy(monkeypatch):
    monkeypatch.setattr(service, "save_job", lambda job: job)

    job = service.create_job("找宁波做口红中型工厂，筛10家", "browser")

    assert job["research_strategy"] == "browser"


def test_unknown_strategy_is_rejected():
    with pytest.raises(ValueError, match="research_strategy"):
        service.normalize_research_strategy("free-form")


def test_api_prompt_requires_company_profile_and_email_fact(monkeypatch):
    monkeypatch.setattr(service, "get_job", lambda _: _job("api"))
    monkeypatch.setattr(service, "_prior_gate_lesson", lambda _: None)

    prompt = service.agent_prompt("lead-test")["prompt"]

    for field in ("company_overview", "main_business", "public_business_phone", "email_personalization_fact"):
        assert field in prompt
    assert "HERMES_LEAD_AGENT_DATA_ROOT" in prompt


def test_api_dataset_requires_complete_company_profile(tmp_path):
    path = tmp_path / "leads.csv"
    headers = list(REQUIRED_DATASET_COLUMNS) + [
        "company_overview",
        "main_business",
        "public_business_phone",
        "email_personalization_fact",
    ]
    row = {header: "证据" for header in headers}
    row.update({"company_name": "Example Factory", "contact_route": "https://example.com/contact"})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerow(row)

    assert validate_dataset_contract(path, require_company_profile=True)["require_company_profile"] is True

    row["main_business"] = "未公开"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerow(row)
    with pytest.raises(ValueError, match="API 企业档案不完整"):
        validate_dataset_contract(path, require_company_profile=True)
