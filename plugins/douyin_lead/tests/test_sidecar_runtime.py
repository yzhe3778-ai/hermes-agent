from __future__ import annotations

import json
import sqlite3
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
        persistent_profile_supported=True,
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


def test_status_reports_when_the_dedicated_login_browser_still_owns_the_profile(
    tmp_path: Path,
) -> None:
    state_root = tmp_path / "state"
    (state_root / "browser-profile").mkdir(parents=True)
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=state_root,
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: False,
        probe=lambda _origin: SidecarProbe(False, "unknown"),
        profile_busy_probe=lambda _profile: True,
    )

    status = runtime.status().to_dict()

    assert status["loginBrowserOpen"] is True


def test_start_is_loopback_only_waits_for_idle_and_is_idempotent(tmp_path: Path) -> None:
    process = FakeProcess()
    config = _config(tmp_path)
    spawned: list[tuple[tuple[str, ...], Path, dict[str, str], bool]] = []
    probe_calls = 0

    def probe(_origin: str) -> SidecarProbe:
        nonlocal probe_calls
        probe_calls += 1
        return SidecarProbe(probe_calls >= 3, "idle" if probe_calls >= 3 else "unknown")

    def launch(command: list[str], **kwargs: object) -> FakeProcess:
        spawned.append(
            (
                tuple(command),
                Path(str(kwargs["cwd"])),
                dict(kwargs["env"]),  # type: ignore[arg-type]
                bool(kwargs["start_new_session"]),
            )
        )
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
    command, cwd, env, start_new_session = spawned[0]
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
    assert env["HERMES_DOUYIN_PROFILE_DIR"] == str(tmp_path / "state" / "browser-profile")
    assert start_new_session is False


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


def test_restart_reclaims_registered_orphan_before_starting_fresh_sidecar(
    tmp_path: Path,
) -> None:
    process = FakeProcess(pid=9876)
    state_root = tmp_path / "state"
    state_root.mkdir()
    (state_root / "sidecar-owner.json").write_text(
        json.dumps(
            {
                "ownerPid": 1111,
                "pid": 2222,
                "origin": "http://127.0.0.1:18080",
            }
        ),
        encoding="utf-8",
    )
    probe_calls = 0
    port_in_use = True
    terminated: list[int] = []

    def probe(_origin: str) -> SidecarProbe:
        nonlocal probe_calls
        probe_calls += 1
        if port_in_use:
            return SidecarProbe(True, "error")
        return SidecarProbe(probe_calls >= 3, "idle" if probe_calls >= 3 else "unknown")

    def terminate_orphan(pid: int) -> None:
        nonlocal port_in_use
        terminated.append(pid)
        port_in_use = False

    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=state_root,
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: port_in_use,
        probe=probe,
        process_launcher=lambda _command, **_kwargs: process,
        orphan_terminator=terminate_orphan,
        process_alive_probe=lambda _pid: False,
        readiness_timeout_seconds=1,
        poll_interval_seconds=0,
    )

    restarted = runtime.restart()

    assert terminated == [2222]
    assert restarted.service_state == "ready"
    assert restarted.ownership == "owned"
    assert restarted.pid == 9876


def test_stop_reclaims_registered_orphan_without_starting_a_new_sidecar(
    tmp_path: Path,
) -> None:
    state_root = tmp_path / "state"
    state_root.mkdir()
    (state_root / "sidecar-owner.json").write_text(
        json.dumps(
            {
                "ownerPid": 1111,
                "pid": 2222,
                "origin": "http://127.0.0.1:18080",
            }
        ),
        encoding="utf-8",
    )
    port_in_use = True
    terminated: list[int] = []

    def terminate_orphan(pid: int) -> None:
        nonlocal port_in_use
        terminated.append(pid)
        port_in_use = False

    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=state_root,
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: port_in_use,
        probe=lambda _origin: SidecarProbe(port_in_use, "idle" if port_in_use else "unknown"),
        orphan_terminator=terminate_orphan,
        process_alive_probe=lambda _pid: False,
        shutdown_timeout_seconds=1,
        poll_interval_seconds=0,
    )

    stopped = runtime.stop()

    assert terminated == [2222]
    assert stopped.service_state == "stopped"
    assert stopped.ownership == "none"
    assert not (state_root / "sidecar-owner.json").exists()


def test_restart_never_kills_external_service_without_matching_owner_record(
    tmp_path: Path,
) -> None:
    terminated: list[int] = []
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: True,
        probe=lambda _origin: SidecarProbe(True, "idle"),
        orphan_terminator=terminated.append,
    )

    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.restart()

    assert captured.value.code == "SIDECAR_NOT_OWNED"
    assert terminated == []


def test_restart_does_not_reclaim_sidecar_while_recorded_owner_is_alive(
    tmp_path: Path,
) -> None:
    state_root = tmp_path / "state"
    state_root.mkdir()
    (state_root / "sidecar-owner.json").write_text(
        json.dumps(
            {
                "ownerPid": 1111,
                "pid": 2222,
                "origin": "http://127.0.0.1:18080",
            }
        ),
        encoding="utf-8",
    )
    terminated: list[int] = []
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=state_root,
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: True,
        probe=lambda _origin: SidecarProbe(True, "idle"),
        orphan_terminator=terminated.append,
        process_alive_probe=lambda pid: pid == 1111,
    )

    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.restart()

    assert captured.value.code == "SIDECAR_NOT_OWNED"
    assert terminated == []


def test_stop_owned_sidecar_stops_active_crawler_before_parent_process(tmp_path: Path) -> None:
    process = FakeProcess()
    crawler_running = True
    stop_calls: list[str] = []

    def probe(_origin: str) -> SidecarProbe:
        return SidecarProbe(True, "running" if crawler_running else "idle")

    def stop_crawler(origin: str) -> bool:
        nonlocal crawler_running
        stop_calls.append(origin)
        crawler_running = False
        return True

    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: True,
        probe=probe,
        crawler_stopper=stop_crawler,
    )
    runtime._process = process

    stopped = runtime.stop()

    assert stopped.service_state == "stopped"
    assert stop_calls == ["http://127.0.0.1:18080"]
    assert process.terminate_calls == 1


def test_stop_keeps_sidecar_alive_when_crawler_cannot_stop_safely(tmp_path: Path) -> None:
    process = FakeProcess()
    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: True,
        probe=lambda _origin: SidecarProbe(True, "running"),
        crawler_stopper=lambda _origin: False,
    )
    runtime._process = process

    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.stop()

    assert captured.value.code == "CRAWLER_STOP_FAILED"
    assert captured.value.retryable is True
    assert process.terminate_calls == 0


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
    config = _config(tmp_path)
    legacy_profile = (
        config.collector_checkout
        / "browser_data"
        / "cdp_hermes_poc_dy_user_data_dir"
    )
    assert legacy_profile is not None
    legacy_profile.mkdir(parents=True)
    (legacy_profile / "Local State").write_text("legacy-login", encoding="utf-8")
    runtime = SidecarRuntime(
        config,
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
    assert user_data_arg == f"--user-data-dir={tmp_path / 'state' / 'browser-profile'}"
    assert (tmp_path / "state" / "browser-profile" / "Local State").read_text(
        encoding="utf-8"
    ) == "legacy-login"


def test_login_launch_prefers_explicit_hermes_browser_path(tmp_path: Path) -> None:
    browser = (
        tmp_path
        / "Google Chrome for Testing.app"
        / "Contents"
        / "MacOS"
        / "Google Chrome for Testing"
    )
    browser.parent.mkdir(parents=True)
    browser.write_text("", encoding="utf-8")
    browser.chmod(0o755)
    base = _config(tmp_path)
    config = DouyinLeadConfig(
        collector_base_url=base.collector_base_url,
        collector_browser_path=browser,
        collector_checkout=base.collector_checkout,
    )
    launched: list[tuple[str, ...]] = []
    runtime = SidecarRuntime(
        config,
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: False,
        probe=lambda _origin: SidecarProbe(False, "unknown"),
        browser_resolver=lambda: (_ for _ in ()).throw(AssertionError("fallback used")),
        browser_launcher=lambda command, **_kwargs: launched.append(tuple(command)),
    )

    runtime.open_login()

    assert launched[0][0] == str(browser)


def test_login_launch_reuses_an_already_open_persistent_profile(tmp_path: Path) -> None:
    browser = tmp_path / "Google Chrome"
    browser.write_text("", encoding="utf-8")
    config = _config(tmp_path)
    launched: list[tuple[str, ...]] = []
    runtime = SidecarRuntime(
        config,
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        browser_resolver=lambda: browser,
        browser_launcher=lambda command, **_kwargs: launched.append(tuple(command)),
        profile_busy_probe=lambda _profile: True,
    )

    result = runtime.open_login()

    assert result["loginState"] == "awaiting_user"
    assert "已经打开" in result["message"]
    assert launched == []


def test_login_launch_rejects_non_browser_executable_from_config(tmp_path: Path) -> None:
    executable = tmp_path / "helper"
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    base = _config(tmp_path)
    config = DouyinLeadConfig(
        collector_base_url=base.collector_base_url,
        collector_browser_path=executable,
        collector_checkout=base.collector_checkout,
    )
    runtime = SidecarRuntime(
        config,
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: False,
        probe=lambda _origin: SidecarProbe(False, "unknown"),
    )

    with pytest.raises(SidecarRuntimeError) as captured:
        runtime.open_login()

    assert captured.value.code == "COLLECTOR_BROWSER_UNAVAILABLE"


def test_status_detects_saved_douyin_login_without_reading_cookie_values(tmp_path: Path) -> None:
    cookie_db = tmp_path / "state" / "browser-profile" / "Default" / "Cookies"
    cookie_db.parent.mkdir(parents=True)
    with sqlite3.connect(cookie_db) as connection:
        connection.execute(
            "CREATE TABLE cookies ("
            "host_key TEXT, name TEXT, value TEXT, encrypted_value BLOB, expires_utc INTEGER"
            ")"
        )
        connection.execute(
            "INSERT INTO cookies VALUES (?, ?, ?, ?, ?)",
            (".douyin.com", "sessionid", "", b"encrypted", 14_000_000_000_000_000),
        )

    runtime = SidecarRuntime(
        _config(tmp_path),
        state_root=tmp_path / "state",
        checkout_verifier=lambda _checkout: _verified(),
        port_probe=lambda _host, _port: False,
        probe=lambda _origin: SidecarProbe(False, "unknown"),
    )

    status = runtime.status()

    assert status.login_state == "saved"
    assert status.login_expires_at == "2044-08-23T00:53:20+00:00"
    assert "长期保存" in status.login_message
    serialized = str(status.to_dict()).lower()
    assert "encrypted" not in serialized
    assert "sessionid" not in serialized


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
