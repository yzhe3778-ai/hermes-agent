"""Credential resolution guardrails for direct xAI HTTP integrations."""

from __future__ import annotations

import json
from unittest.mock import patch


def test_resolver_skips_redacted_runtime_secret_and_uses_env(monkeypatch):
    from tools import xai_http

    monkeypatch.delenv("XAI_API_KEY", raising=False)

    def fake_env(name, default=None):
        values = {
            "XAI_API_KEY": "xai-real-key-from-dotenv",
            "XAI_BASE_URL": "https://api.x.ai/v1",
        }
        return values.get(name, default)

    with patch(
        "hermes_cli.runtime_provider.resolve_runtime_provider",
        return_value={
            "provider": "xai-oauth",
            "base_url": "https://api.x.ai/v1",
            "api_key": "***",
        },
    ), patch(
        "hermes_cli.auth.resolve_xai_oauth_runtime_credentials",
        return_value={},
    ), patch.object(xai_http, "get_env_value", side_effect=fake_env):
        creds = xai_http.resolve_xai_http_credentials()

    assert creds["provider"] == "xai"
    assert creds["api_key"] == "xai-real-key-from-dotenv"


def test_resolver_rejects_all_redacted_xai_secrets(monkeypatch):
    from tools import xai_http

    monkeypatch.delenv("XAI_API_KEY", raising=False)

    with patch(
        "hermes_cli.runtime_provider.resolve_runtime_provider",
        return_value={"provider": "xai-oauth", "api_key": "***"},
    ), patch(
        "hermes_cli.auth.resolve_xai_oauth_runtime_credentials",
        return_value={"provider": "xai-oauth", "api_key": "***"},
    ), patch.object(xai_http, "get_env_value", return_value="***"):
        creds = xai_http.resolve_xai_http_credentials()

    assert creds["provider"] == "xai"
    assert creds["api_key"] == ""


def test_has_xai_credentials_rejects_placeholder_auth_state(tmp_path, monkeypatch):
    from tools import xai_http

    hermes_home = tmp_path / "hermes"
    hermes_home.mkdir()
    (hermes_home / "auth.json").write_text(json.dumps({
        "providers": {
            "xai-oauth": {
                "tokens": {
                    "access_token": "***",
                    "refresh_token": "***",
                }
            }
        }
    }))
    monkeypatch.setenv("HERMES_HOME", str(hermes_home))
    monkeypatch.delenv("XAI_API_KEY", raising=False)

    assert xai_http.has_xai_credentials() is False
