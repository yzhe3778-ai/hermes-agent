from __future__ import annotations

from pathlib import Path

import pytest

from plugins.douyin_lead.adapters.mediacrawler import CheckoutVerification
from plugins.douyin_lead.config import DouyinLeadConfig
from plugins.douyin_lead.domain.sidecar_runtime import (
    SidecarProbe,
    SidecarRuntime,
    SidecarRuntimeError,
)


class FakeProcess:
    def __init__(self, pid: int = 4321) -> None:
        self.pid = pid
        self.returncode: int | None = None
        self.terminate_calls = 0
        self.kill_calls = 0

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminate_calls += 1
        self.returncode = 0

    def kill(self) -> None:
        self.kill_calls += 1
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        del timeout
        if self.returncode is None:
            raise TimeoutError
        return self.returncode


def _config(tmp_path: Path) -> DouyinLeadConfig:
    checkout = tmp_path / "MediaCrawler"
    checkout.mkdir()
    python = checkout / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    python.chmod(0o755)
    return DouyinLeadConfig(
        collector_base_url="http://127.0.0.1:18080",
        collector_checkout=checkout,
    )


def _verified() -> CheckoutVerification:
    return CheckoutVerification(
        ready=True,
        commit="0" * 40,
        message="verified",
        profile_dir="browser_data/cdp_hermes_poc_dy_user_data_dir",
        poc_cap_enforced=True,
    )


def test_configured_absent_service_is_read_only_and_reports_stopped(tmp_path: Path) -> None:
    spawned: list[tuple[str, ...]] = []
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: False,
        probe=lambda _origin: SidecarProbe(False, "unknown"),
        process_launcher=lambda command, **_kwargs: spawned.append(tuple(command)),
    )

    status = runtime.status()

    assert status.service_state == "stopped"
    assert status.ownership == "none"
    assert status.crawler_state == "unknown"
    assert spawned == []


def test_start_is_loopback_only_waits_for_idle_and_is_idempotent(tmp_path: Path) -> None:
    process = FakeProcess()
    config = _config(tmp_path)
    spawned: list[tuple[tuple[str, ...], Path]] = []
    probe_calls = 0

    def probe(_origin: str) -> SidecarProbe:
        nonlocal probe_calls
        probe_calls += 1
        return SidecarProbe(probe_calls >= 3, "idle" if probe_calls >= 3 else "unknown")

    def launch(command: list[str], **kwargs: object) -> FakeProcess:
        spawned.append((tuple(command), Path(str(kwargs["cwd"]))))
        return process

    runtime = SidecarRuntime(
        config,
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: False,
        probe=probe,
        process_launcher=launch,
        readiness_timeout_seconds=1,
        poll_interval_seconds=0,
    )

    started = runtime.start()
    repeated = runtime.start()

    assert started.service_state == "ready"
    assert started.crawler_state == "idle"
    assert started.ownership == "owned"
    assert started.pid == 4321
    assert repeated.ownership == "owned"
    assert len(spawned) == 1
    command, cwd = spawned[0]
    assert command[3:] == (
        "api.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        "18080",
        "--log-level",
        "warning",
    )
    assert cwd == config.collector_checkout


def test_external_healthy_service_is_usable_but_cannot_be_stopped(tmp_path: Path) -> None:
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: True,
        probe=lambda _origin: SidecarProbe(True, "idle"),
    )

    status = runtime.start()

    assert status.service_state == "ready"
    assert status.ownership == "external"
    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.stop()
    assert captured.value.code == "SIDECAR_NOT_OWNED"


def test_unhealthy_occupied_port_is_never_killed(tmp_path: Path) -> None:
    launched = False

    def launch(_command: list[str], **_kwargs: object) -> FakeProcess:
        nonlocal launched
        launched = True
        return FakeProcess()

    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: True,
        probe=lambda _origin: SidecarProbe(False, "unknown"),
        process_launcher=launch,
    )

    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.start()

    assert captured.value.code == "SIDECAR_PORT_IN_USE"
    assert launched is False


def test_non_loopback_origin_is_rejected_before_any_probe_or_spawn(tmp_path: Path) -> None:
    config = _config(tmp_path)
    config = DouyinLeadConfig(
        collector_base_url="https://collector.example.com",
        collector_checkout=config.collector_checkout,
    )
    probe_calls = 0

    def probe(_origin: str) -> SidecarProbe:
        nonlocal probe_calls
        probe_calls += 1
        return SidecarProbe(True, "idle")

    runtime = SidecarRuntime(
        config,
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        probe=probe,
    )

    assert runtime.status().service_state == "error"
    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.start()

    assert captured.value.code == "SIDECAR_MANAGED_ORIGIN_REQUIRED"
    assert probe_calls == 0


def test_readiness_timeout_terminates_only_spawned_process(tmp_path: Path) -> None:
    process = FakeProcess()
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: False,
        probe=lambda _origin: SidecarProbe(False, "unknown"),
        process_launcher=lambda _command, **_kwargs: process,
        readiness_timeout_seconds=0.001,
        poll_interval_seconds=0,
    )

    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.start()

    assert captured.value.code == "SIDECAR_START_TIMEOUT"
    assert process.terminate_calls == 1
    assert process.kill_calls == 0


def test_login_launch_uses_reviewed_dedicated_profile_without_exposing_command(tmp_path: Path) -> None:
    launched: list[tuple[str, ...]] = []
    browser = tmp_path / "Google Chrome"
    browser.write_text("", encoding="utf-8")
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: False,
        probe=lambda _origin: SidecarProbe(False, "unknown"),
        browser_resolver=lambda: browser,
        browser_launcher=lambda command, **_kwargs: launched.append(tuple(command)),
    )

    result = runtime.open_login()

    assert result["loginState"] == "awaiting_user"
    assert "cookie" not in str(result).lower()
    assert "token" not in str(result).lower()
    assert len(launched) == 1
    command = launched[0]
    assert command[0] == str(browser)
    assert "https://www.douyin.com/" in command
    user_data_arg = next(item for item in command if item.startswith("--user-data-dir="))
    assert user_data_arg.endswith("browser_data/cdp_hermes_poc_dy_user_data_dir")


def test_login_launch_is_refused_while_crawler_is_running(tmp_path: Path) -> None:
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        probe=lambda _origin: SidecarProbe(True, "running"),
        port_probe=lambda _host, _port: True,
        browser_resolver=lambda: tmp_path / "Chrome",
    )

    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.open_login()

    assert captured.value.code == "SIDECAR_BUSY"


def test_collection_is_refused_while_dedicated_login_profile_is_open(tmp_path: Path) -> None:
    profile_busy = True
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        probe=lambda _origin: SidecarProbe(True, "idle"),
        port_probe=lambda _host, _port: True,
        profile_busy_probe=lambda _profile: profile_busy,
    )

    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.ensure_collection_ready()

    assert captured.value.code == "COLLECTOR_BROWSER_BUSY"
    assert "关闭" in str(captured.value)


def test_default_profile_probe_recognizes_a_live_chrome_singleton_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "plugins.douyin_lead.domain.sidecar_runtime.os.readlink",
        lambda _path: "test-host-4321",
    )
    monkeypatch.setattr(
        "plugins.douyin_lead.domain.sidecar_runtime.os.kill",
        lambda pid, signal: (pid, signal),
    )
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        probe=lambda _origin: SidecarProbe(True, "idle"),
        port_probe=lambda _host, _port: True,
    )

    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.ensure_collection_ready()

    assert captured.value.code == "COLLECTOR_BROWSER_BUSY"
