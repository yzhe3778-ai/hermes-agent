from pathlib import Path

import pytest

from plugins.douyin_lead.config import DouyinLeadConfig, resolve_douyin_lead_paths


def test_paths_follow_isolated_hermes_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    hermes_home = tmp_path / "hermes-home"
    monkeypatch.setenv("HERMES_HOME", str(hermes_home))

    paths = resolve_douyin_lead_paths()

    assert paths.root == hermes_home / "douyin-lead"
    assert paths.database == hermes_home / "douyin-lead" / "douyin_lead.db"
    assert paths.raw_root == hermes_home / "douyin-lead" / "raw"
    assert paths.exports_root == hermes_home / "douyin-lead" / "exports"
    assert not str(paths.root).startswith(str(Path.home() / ".hermes"))


def test_config_defaults_to_non_commercial_separate_profiles() -> None:
    config = DouyinLeadConfig.from_mapping({})

    assert config.commercial_use_authorized is False
    assert config.agent_profile_id == "douyin-lead-agent"
    assert config.operator_profile_id == "douyin-operator"
    assert config.collector_base_url is None


@pytest.mark.parametrize(
    "url",
    [
        "http://collector.example.com:8080",
        "http://10.0.0.8:8080",
        "ftp://127.0.0.1:8080",
        "https://user:password@example.com",
        "https://example.com?token=secret",
        "https://example.com/collector",
    ],
)
def test_config_rejects_unsafe_collector_urls(url: str) -> None:
    with pytest.raises(ValueError):
        DouyinLeadConfig.from_mapping({"collector_base_url": url})


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8080",
        "http://localhost:8080/",
        "http://[::1]:8080",
        "https://collector.example.com",
    ],
)
def test_config_accepts_loopback_http_or_https(url: str) -> None:
    config = DouyinLeadConfig.from_mapping({"collector_base_url": url})

    assert config.collector_base_url


def test_config_stores_an_explicit_non_secret_collector_browser_path(tmp_path: Path) -> None:
    browser = tmp_path / "Google Chrome for Testing"

    config = DouyinLeadConfig.from_mapping({"collector_browser_path": str(browser)})

    assert config.collector_browser_path == browser
    assert config.storage_dict()["collector_browser_path"] == str(browser)
    assert "collector_browser_path" not in config.public_dict()


@pytest.mark.parametrize("secret_key", ["cookie", "password", "token", "cdp_endpoint", "authorization"])
def test_config_rejects_secret_fields(secret_key: str) -> None:
    with pytest.raises(ValueError, match="secret or browser credential"):
        DouyinLeadConfig.from_mapping({secret_key: "must-not-be-stored"})
