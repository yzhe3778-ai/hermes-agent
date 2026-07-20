"""Owned lifecycle manager for the local MediaCrawler API sidecar.

The manager deliberately separates service lifecycle from crawler lifecycle:
starting Uvicorn only makes MediaCrawler available. A collection starts later,
through the existing job command. Existing healthy listeners are usable but are
classified as external and can never be terminated by this process.
"""

from __future__ import annotations

import atexit
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, Protocol, cast
from urllib.parse import urlsplit

import httpx

from plugins.douyin_lead.adapters.mediacrawler import (
    CheckoutVerification,
    inspect_mediacrawler_checkout,
)
from plugins.douyin_lead.config import (
    DouyinLeadConfig,
    is_loopback_hostname,
    load_douyin_lead_config,
    resolve_douyin_lead_paths,
)
from utils import atomic_json_write


ServiceState = Literal["stopped", "starting", "ready", "running", "stopping", "error"]
CrawlerState = Literal["idle", "running", "stopping", "error", "unknown"]
ServiceOwnership = Literal["none", "owned", "external"]
LoginState = Literal["not_opened", "awaiting_user", "verified_by_run", "error"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class SidecarProbe:
    healthy: bool
    crawler_state: CrawlerState


@dataclass(frozen=True)
class SidecarStatus:
    service_state: ServiceState
    crawler_state: CrawlerState
    ownership: ServiceOwnership
    pid: int | None
    origin: str | None
    login_state: LoginState
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "serviceState": self.service_state,
            "crawlerState": self.crawler_state,
            "ownership": self.ownership,
            "pid": self.pid,
            "origin": self.origin,
            "loginState": self.login_state,
            "message": self.message,
        }


class SidecarRuntimeError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int = 409,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.retryable = retryable


class ManagedProcess(Protocol):
    pid: int
    returncode: int | None

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


ProcessLauncher = Callable[..., ManagedProcess]
BrowserLauncher = Callable[..., object]
ProfileBusyProbe = Callable[[Path], bool]


def _default_port_probe(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def _default_profile_busy_probe(profile: Path) -> bool:
    lock_path = profile / "SingletonLock"
    try:
        target = os.readlink(lock_path)
    except (OSError, TypeError, ValueError):
        return False
    match = re.search(r"-(\d+)$", target)
    if match is None:
        return False
    try:
        os.kill(int(match.group(1)), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _default_probe(origin: str) -> SidecarProbe:
    try:
        with httpx.Client(
            base_url=origin,
            timeout=httpx.Timeout(connect=0.75, read=1.5, write=1.0, pool=0.75),
            follow_redirects=False,
        ) as client:
            health = client.get("/api/health")
            if health.status_code != 200 or health.json().get("status") != "ok":
                return SidecarProbe(False, "unknown")
            crawler = client.get("/api/crawler/status")
            if crawler.status_code != 200:
                return SidecarProbe(True, "unknown")
            raw_state = str(crawler.json().get("status") or "unknown").lower()
    except (httpx.HTTPError, TypeError, ValueError):
        return SidecarProbe(False, "unknown")

    state: CrawlerState = (
        cast(CrawlerState, raw_state)
        if raw_state in {"idle", "running", "stopping", "error"}
        else "unknown"
    )
    return SidecarProbe(True, state)


def _default_browser_resolver() -> Path | None:
    candidates: list[Path] = []
    if sys.platform == "darwin":
        candidates.extend(
            [
                Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
            ]
        )
    elif sys.platform == "win32":
        for root_name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            root = os.environ.get(root_name)
            if root:
                candidates.append(Path(root) / "Google/Chrome/Application/chrome.exe")
    else:
        for executable in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
            resolved = shutil.which(executable)
            if resolved:
                candidates.append(Path(resolved))

    return next((candidate for candidate in candidates if candidate.is_file()), None)


def _clean_sidecar_env(checkout: Path) -> dict[str, str]:
    keep = (
        "HOME",
        "USER",
        "LOGNAME",
        "TMPDIR",
        "TEMP",
        "TMP",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "SSL_CERT_FILE",
        "REQUESTS_CA_BUNDLE",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
    )
    env = {key: value for key in keep if (value := os.environ.get(key)) is not None}
    venv_bin = checkout / ".venv" / ("Scripts" if sys.platform == "win32" else "bin")
    base_path = os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")
    env["PATH"] = os.pathsep.join([str(venv_bin), base_path])
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    return env


class SidecarRuntime:
    def __init__(
        self,
        config: DouyinLeadConfig,
        *,
        state_root: Path,
        checkout_verifier: Callable[[Path | None], CheckoutVerification] = inspect_mediacrawler_checkout,
        probe: Callable[[str], SidecarProbe] = _default_probe,
        port_probe: Callable[[str, int], bool] = _default_port_probe,
        process_launcher: ProcessLauncher = subprocess.Popen,
        browser_resolver: Callable[[], Path | None] = _default_browser_resolver,
        browser_launcher: BrowserLauncher = subprocess.Popen,
        profile_busy_probe: ProfileBusyProbe = _default_profile_busy_probe,
        readiness_timeout_seconds: float = 15.0,
        shutdown_timeout_seconds: float = 5.0,
        poll_interval_seconds: float = 0.2,
    ) -> None:
        self.config = config
        self.state_root = Path(state_root)
        self._checkout_verifier = checkout_verifier
        self._probe = probe
        self._port_probe = port_probe
        self._process_launcher = process_launcher
        self._browser_resolver = browser_resolver
        self._browser_launcher = browser_launcher
        self._profile_busy_probe = profile_busy_probe
        self._readiness_timeout_seconds = readiness_timeout_seconds
        self._shutdown_timeout_seconds = shutdown_timeout_seconds
        self._poll_interval_seconds = poll_interval_seconds
        self._process: ManagedProcess | None = None
        self._lock = threading.RLock()
        self._ownership_path = self.state_root / "sidecar-owner.json"
        self._login_path = self.state_root / "collector-login.json"
        self._log_handle: Any | None = None

    def status(self) -> SidecarStatus:
        with self._lock:
            origin = self.config.collector_base_url
            if not origin:
                return self._status(
                    "stopped",
                    message="尚未配置 MediaCrawler Sidecar。",
                )

            verification = self._verification()
            if not verification.ready:
                return self._status("error", message=verification.message)
            if not self.config.commercial_use_authorized and not verification.poc_cap_enforced:
                return self._status(
                    "error",
                    message="MediaCrawler 缺少经过审核的 Hermes POC 限额补丁。",
                )

            try:
                host, port = self._managed_target()
            except SidecarRuntimeError as exc:
                return self._status("error", message=str(exc))

            owned = self._owned_alive()
            orphaned_owned_process = not owned and self._orphan_record_matches(origin)
            probe = self._probe(origin)
            if probe.healthy:
                service_state: ServiceState
                if probe.crawler_state == "running":
                    service_state = "running"
                elif probe.crawler_state == "stopping":
                    service_state = "stopping"
                elif probe.crawler_state == "error":
                    service_state = "error"
                else:
                    service_state = "ready"
                return self._status(
                    service_state,
                    crawler_state=probe.crawler_state,
                    ownership="owned" if owned else "external",
                    pid=self._process.pid if owned and self._process else None,
                    message=(
                        "检测到上一 Hermes 进程留下的 Sidecar；当前按外部服务保护。"
                        if orphaned_owned_process
                        else (
                            "服务已就绪，当前空闲。"
                            if probe.crawler_state == "idle"
                            else "MediaCrawler Sidecar 正在运行。"
                        )
                    ),
                )

            if owned:
                return self._status(
                    "starting",
                    ownership="owned",
                    pid=self._process.pid if self._process else None,
                    message="MediaCrawler Sidecar 正在启动。",
                )

            if self._port_probe(host, port):
                return self._status(
                    "error",
                    ownership="external",
                    message="配置端口已被其他进程占用，且未通过 MediaCrawler 健康检查。",
                )
            self._ownership_path.unlink(missing_ok=True)
            return self._status("stopped", message="采集服务未启动。")

    def start(self) -> SidecarStatus:
        with self._lock:
            current = self.status()
            if current.service_state in {"ready", "running"}:
                return current
            if current.service_state == "error":
                self._managed_target()
                if current.ownership == "external":
                    raise SidecarRuntimeError(
                        "SIDECAR_PORT_IN_USE",
                        current.message,
                        retryable=False,
                    )
                self._raise_verification_error()

            verification = self._verification()
            self._require_verified(verification)
            host, port = self._managed_target()
            if self._port_probe(host, port):
                external = self._probe(self._origin())
                if external.healthy:
                    return self.status()
                raise SidecarRuntimeError(
                    "SIDECAR_PORT_IN_USE",
                    "配置端口已被其他进程占用；Hermes 不会停止该进程。",
                )

            checkout = self._checkout()
            python = self._checkout_python(checkout)
            command = [
                str(python),
                "-m",
                "uvicorn",
                "api.main:app",
                "--host",
                host,
                "--port",
                str(port),
                "--log-level",
                "warning",
            ]
            self.state_root.mkdir(parents=True, exist_ok=True)
            log_path = self.state_root / "mediacrawler-sidecar.log"
            self._log_handle = log_path.open("ab")
            try:
                self._process = self._process_launcher(
                    command,
                    cwd=checkout,
                    env=_clean_sidecar_env(checkout),
                    stdin=subprocess.DEVNULL,
                    stdout=self._log_handle,
                    stderr=subprocess.STDOUT,
                    start_new_session=(sys.platform != "win32"),
                )
            except OSError as exc:
                self._close_log()
                raise SidecarRuntimeError(
                    "SIDECAR_START_FAILED",
                    "无法启动 MediaCrawler Sidecar。",
                    retryable=True,
                ) from exc
            if not hasattr(self._process, "pid"):
                self._process = None
                self._close_log()
                raise SidecarRuntimeError("SIDECAR_START_FAILED", "Sidecar 启动器未返回有效进程。")
            self._write_json(
                self._ownership_path,
                {
                    "ownerPid": os.getpid(),
                    "pid": self._process.pid,
                    "origin": self._origin(),
                    "startedAt": _now(),
                },
            )

            deadline = time.monotonic() + self._readiness_timeout_seconds
            while time.monotonic() <= deadline:
                if not self._owned_alive():
                    self._forget_owned()
                    raise SidecarRuntimeError(
                        "SIDECAR_START_FAILED",
                        "MediaCrawler Sidecar 在就绪前退出。",
                        retryable=True,
                    )
                if self._probe(self._origin()).healthy:
                    return self.status()
                time.sleep(self._poll_interval_seconds)

            self._terminate_owned()
            raise SidecarRuntimeError(
                "SIDECAR_START_TIMEOUT",
                "MediaCrawler Sidecar 启动超时，已停止本次启动的进程。",
                retryable=True,
            )

    def ensure_running(self) -> SidecarStatus:
        return self.start()

    def ensure_collection_ready(self) -> SidecarStatus:
        with self._lock:
            verification = self._verification()
            self._require_verified(verification)
            profile = self._profile_path(verification)
            if self._profile_busy_probe(profile):
                raise SidecarRuntimeError(
                    "COLLECTOR_BROWSER_BUSY",
                    "MediaCrawler 专用浏览器仍在运行；请先关闭该窗口，再开始采集。",
                    retryable=True,
                )
            return self.start()

    def stop(self) -> SidecarStatus:
        with self._lock:
            current = self.status()
            if current.ownership == "external":
                raise SidecarRuntimeError(
                    "SIDECAR_NOT_OWNED",
                    "该 MediaCrawler Sidecar 不是由当前 Hermes 启动，无法停止。",
                )
            if not self._owned_alive():
                self._forget_owned()
                return self._status("stopped", message="采集服务已停止。")
            self._terminate_owned()
            return self._status("stopped", message="采集服务已停止。")

    def restart(self) -> SidecarStatus:
        with self._lock:
            current = self.status()
            if current.ownership == "external":
                raise SidecarRuntimeError(
                    "SIDECAR_NOT_OWNED",
                    "外部管理的 MediaCrawler Sidecar 不能由 Hermes 重启。",
                )
            if self._owned_alive():
                self._terminate_owned()
            return self.start()

    def open_login(self) -> dict[str, str]:
        with self._lock:
            verification = self._verification()
            self._require_verified(verification)
            status = self.status()
            if status.crawler_state in {"running", "stopping"}:
                raise SidecarRuntimeError(
                    "SIDECAR_BUSY",
                    "采集任务运行中，不能同时打开采集登录浏览器。",
                    retryable=True,
                )

            browser = self._browser_resolver()
            if browser is None or not browser.is_file():
                raise SidecarRuntimeError(
                    "COLLECTOR_BROWSER_UNAVAILABLE",
                    "未找到支持的 Chrome 或 Chromium，无法打开采集登录页。",
                    retryable=True,
                )
            checkout = self._checkout()
            profile = self._profile_path(verification)
            profile.mkdir(parents=True, exist_ok=True)
            command = [
                str(browser),
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--new-window",
                "https://www.douyin.com/",
            ]
            try:
                self._browser_launcher(
                    command,
                    cwd=checkout,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=(sys.platform != "win32"),
                )
            except OSError as exc:
                self._write_login_state("error")
                raise SidecarRuntimeError(
                    "COLLECTOR_BROWSER_UNAVAILABLE",
                    "无法打开 MediaCrawler 采集登录浏览器。",
                    retryable=True,
                ) from exc

            self._write_login_state("awaiting_user")
            return {
                "loginState": "awaiting_user",
                "message": "已打开 MediaCrawler 专用登录浏览器；扫码后请关闭该窗口，再开始采集。",
            }

    def mark_login_verified(self) -> None:
        with self._lock:
            self._write_login_state("verified_by_run")

    def shutdown(self) -> None:
        with self._lock:
            if self._owned_alive():
                self._terminate_owned()

    def _verification(self) -> CheckoutVerification:
        return self._checkout_verifier(self.config.collector_checkout)

    def _require_verified(self, verification: CheckoutVerification) -> None:
        if not verification.ready:
            raise SidecarRuntimeError(
                verification.error_code or "COLLECTOR_PROFILE_NOT_ISOLATED",
                verification.message,
            )
        if not self.config.commercial_use_authorized and not verification.poc_cap_enforced:
            raise SidecarRuntimeError(
                "COLLECTOR_VERSION_MISMATCH",
                "MediaCrawler 缺少经过审核的 Hermes POC 限额补丁。",
            )

    def _raise_verification_error(self) -> None:
        self._require_verified(self._verification())
        raise SidecarRuntimeError("SIDECAR_START_FAILED", "MediaCrawler Sidecar 当前无法启动。")

    def _managed_target(self) -> tuple[str, int]:
        parsed = urlsplit(self._origin())
        hostname = parsed.hostname or ""
        if parsed.scheme != "http" or not is_loopback_hostname(hostname):
            raise SidecarRuntimeError(
                "SIDECAR_MANAGED_ORIGIN_REQUIRED",
                "Hermes 只能启动绑定在本机回环地址的 MediaCrawler Sidecar。",
            )
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return hostname, port

    def _checkout(self) -> Path:
        if self.config.collector_checkout is None:
            raise SidecarRuntimeError(
                "COLLECTOR_PROFILE_NOT_ISOLATED",
                "尚未配置审核通过的 MediaCrawler checkout。",
            )
        return self.config.collector_checkout.resolve(strict=False)

    def _profile_path(self, verification: CheckoutVerification) -> Path:
        checkout = self._checkout()
        if verification.profile_dir is None:
            raise SidecarRuntimeError(
                "COLLECTOR_PROFILE_NOT_ISOLATED",
                "MediaCrawler 登录 profile 未通过审核。",
            )
        profile = (checkout / verification.profile_dir).resolve(strict=False)
        try:
            profile.relative_to(checkout)
        except ValueError as exc:
            raise SidecarRuntimeError(
                "COLLECTOR_PROFILE_NOT_ISOLATED",
                "MediaCrawler 登录 profile 不在审核通过的 checkout 中。",
            ) from exc
        return profile

    @staticmethod
    def _checkout_python(checkout: Path) -> Path:
        candidates = (
            checkout / ".venv" / "bin" / "python",
            checkout / "venv" / "bin" / "python",
            checkout / ".venv" / "Scripts" / "python.exe",
            checkout / "venv" / "Scripts" / "python.exe",
        )
        python = next((candidate for candidate in candidates if candidate.is_file()), None)
        if python is None:
            raise SidecarRuntimeError(
                "SIDECAR_RUNTIME_MISSING",
                "MediaCrawler checkout 中未找到可用的独立 Python 环境。",
            )
        return python

    def _origin(self) -> str:
        origin = self.config.collector_base_url
        if not origin:
            raise SidecarRuntimeError("COLLECTOR_UNAVAILABLE", "尚未配置 MediaCrawler Sidecar。")
        return origin

    def _owned_alive(self) -> bool:
        process = self._process
        return process is not None and process.poll() is None

    def _orphan_record_matches(self, origin: str) -> bool:
        try:
            payload = json.loads(self._ownership_path.read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError):
            return False
        return (
            isinstance(payload.get("pid"), int)
            and isinstance(payload.get("ownerPid"), int)
            and payload.get("ownerPid") != os.getpid()
            and payload.get("origin") == origin
        )

    def _terminate_owned(self) -> None:
        process = self._process
        if process is None or process.poll() is not None:
            self._forget_owned()
            return
        process.terminate()
        try:
            process.wait(timeout=self._shutdown_timeout_seconds)
        except (subprocess.TimeoutExpired, TimeoutError):
            process.kill()
            try:
                process.wait(timeout=2)
            except (subprocess.TimeoutExpired, TimeoutError):
                pass
        self._forget_owned()

    def _forget_owned(self) -> None:
        self._process = None
        self._ownership_path.unlink(missing_ok=True)
        self._close_log()

    def _close_log(self) -> None:
        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except OSError:
                pass
            self._log_handle = None

    def _status(
        self,
        service_state: ServiceState,
        *,
        crawler_state: CrawlerState = "unknown",
        ownership: ServiceOwnership = "none",
        pid: int | None = None,
        message: str,
    ) -> SidecarStatus:
        return SidecarStatus(
            service_state=service_state,
            crawler_state=crawler_state,
            ownership=ownership,
            pid=pid,
            origin=self.config.collector_base_url,
            login_state=self._read_login_state(),
            message=message,
        )

    def _read_login_state(self) -> LoginState:
        try:
            payload = json.loads(self._login_path.read_text(encoding="utf-8"))
            state = payload.get("state")
        except (OSError, ValueError, TypeError):
            return "not_opened"
        return cast(LoginState, state) if state in {"awaiting_user", "verified_by_run", "error"} else "not_opened"

    def _write_login_state(self, state: LoginState) -> None:
        self._write_json(self._login_path, {"state": state, "updatedAt": _now()})

    def _write_json(self, path: Path, payload: dict[str, Any]) -> None:
        atomic_json_write(path, payload, indent=None)


_RUNTIMES: dict[tuple[str, str, str, bool], SidecarRuntime] = {}
_RUNTIMES_LOCK = threading.Lock()


def get_sidecar_runtime() -> SidecarRuntime:
    config = load_douyin_lead_config()
    paths = resolve_douyin_lead_paths()
    key = (
        str(paths.root),
        config.collector_base_url or "",
        str(config.collector_checkout or ""),
        config.commercial_use_authorized,
    )
    stale: list[SidecarRuntime] = []
    with _RUNTIMES_LOCK:
        for existing_key in tuple(_RUNTIMES):
            if existing_key[0] == key[0] and existing_key != key:
                stale.append(_RUNTIMES.pop(existing_key))
        runtime = _RUNTIMES.get(key)
        if runtime is None:
            runtime = SidecarRuntime(config, state_root=paths.root)
            _RUNTIMES[key] = runtime
    for previous in stale:
        previous.shutdown()
    return runtime


def shutdown_sidecar_runtimes() -> None:
    with _RUNTIMES_LOCK:
        runtimes = list(_RUNTIMES.values())
        _RUNTIMES.clear()
    for runtime in runtimes:
        runtime.shutdown()


atexit.register(shutdown_sidecar_runtimes)
