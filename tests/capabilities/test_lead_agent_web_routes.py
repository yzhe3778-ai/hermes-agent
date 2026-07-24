"""Hermes Desktop routes for the Docker-free enterprise lead capability."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def clients(tmp_path, monkeypatch, _isolate_hermes_home):
    from starlette.testclient import TestClient

    from capabilities.lead_agent import service
    from hermes_cli.web_server import app, _SESSION_HEADER_NAME, _SESSION_TOKEN

    data_root = tmp_path / "lead-agent"
    monkeypatch.setattr(service, "DATA_ROOT", data_root)
    monkeypatch.setattr(service, "STATE_ROOT", data_root / "state")
    monkeypatch.setattr(service, "JOBS_ROOT", data_root / "state" / "jobs")
    monkeypatch.setattr(service, "OUTPUT_ROOT", data_root / "outputs")
    monkeypatch.setattr(service, "FEISHU_TARGET_PATH", data_root / "config" / "feishu-target.json")
    monkeypatch.setattr(app.state, "auth_required", False, raising=False)

    anonymous = TestClient(app)
    authenticated = TestClient(app)
    authenticated.headers[_SESSION_HEADER_NAME] = _SESSION_TOKEN
    return anonymous, authenticated


def test_lead_agent_routes_require_session_and_preserve_post_json(clients):
    anonymous, authenticated = clients
    prompt = "找杭州做宠物用品、有出口欧美经验的中型工厂，筛1家，做2999海外获客诊断外联名单。"

    assert anonymous.get("/api/capabilities/lead-agent/config").status_code == 401
    assert anonymous.post("/api/capabilities/lead-agent/jobs", json={"prompt": prompt}).status_code == 401

    created = authenticated.post("/api/capabilities/lead-agent/jobs", json={"prompt": prompt})

    assert created.status_code == 201
    payload = created.json()
    assert payload["prompt"] == prompt
    assert payload["parsed"]["city"] == "杭州"
    assert payload["parsed"]["industry"] == "宠物用品"

    queued = authenticated.post(
        f"/api/capabilities/lead-agent/jobs/{payload['id']}/start-research",
        json={},
    )
    assert queued.status_code == 200
    assert queued.json()["status"] == "agent_queued"


def test_lead_agent_config_route_is_hermes_native(clients):
    _anonymous, authenticated = clients

    response = authenticated.get("/api/capabilities/lead-agent/config")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service_url"] == "/api/capabilities/lead-agent"
    assert "Docker" not in payload["search"]["note"]
