"""Owned lifecycle manager for the local MediaCrawler API sidecar.

The manager deliberately separates service lifecycle from crawler lifecycle:
starting Uvicorn only makes MediaCrawler available. A collection starts later,
through the existing job command. Existing healthy listeners are usable but
classified as external. Only a listener whose persisted owner record proves it
was started by a dead Hermes process may be reclaimed or stopped.
"""

from __future__ import annotations

import atexit
import json
import os
import re
import signal
import shutil
import socket
import sqlite3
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
LoginState = Literal["not_opened", "awaiting_user", "saved", "verified_by_run", "error"]
StoredLoginState = Literal["not_opened", "awaiting_user", "verified_by_run", "error"]
LoginEvidenceState = Literal["missing", "saved", "expired", "unavailable"]

_PERSISTENT_PROFILE_DIRNAME = "browser-profile"
_DOUYIN_AUTH_COOKIE_NAMES = ("sessionid", "sessionid_ss", "sid_tt")
_CHROME_EPOCH_OFFSET_SECONDS = 11_644_473_600
_PROFILE_COPY_IGNORES = {
    "BrowserMetrics",
    "Cache",
    "Code Cache",
    "Crashpad",
    "DawnGraphiteCache",
    "DawnWebGPUCache",
    "DevToolsActivePort",
    "GPUCache",
    "GrShaderCache",
    "GraphiteDawnCache",
    "ShaderCache",
    "SingletonCookie",
    "SingletonLock",
    "SingletonSocket",
}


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
    login_browser_open: bool = False
    login_message: str = "尚未保存采集登录。"
    login_expires_at: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "serviceState": self.service_state,
            "crawlerState": self.crawler_state,
            "ownership": self.ownership,
            "pid": self.pid,
            "origin": self.origin,
            "loginState": self.login_state,
            "loginBrowserOpen": self.login_browser_open,
            "loginMessage": self.login_message,
            "loginExpiresAt": self.login_expires_at,
            "message": self.message,
        }


@dataclass(frozen=True)
class LoginEvidence:
    state: LoginEvidenceState
    expires_at: str | None = None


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
CrawlerStopper = Callable[[str], bool]
OrphanTerminator = Callable[[int], None]
ProcessAliveProbe = Callable[[int], bool]


def _default_port_probe(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def _default_process_alive_probe(pid: int) -> bool:
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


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


def _default_crawler_stopper(origin: str) -> bool:
    try:
        with httpx.Client(
            base_url=origin,
            timeout=httpx.Timeout(connect=1.0, read=20.0, write=2.0, pool=1.0),
            follow_redirects=False,
        ) as client:
            response = client.post("/api/crawler/stop")
            return response.status_code in {200, 400}
    except httpx.HTTPError:
        return False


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


def _clean_sidecar_env(checkout: Path, profile: Path) -> dict[str, str]:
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
    env["HERMES_DOUYIN_PROFILE_DIR"] = str(profile)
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
        crawler_stopper: CrawlerStopper = _default_crawler_stopper,
        orphan_terminator: OrphanTerminator | None = None,
        process_alive_probe: ProcessAliveProbe = _default_process_alive_probe,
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
        self._crawler_stopper = crawler_stopper
        self._orphan_terminator = orphan_terminator or self._terminate_orphan_process
        self._process_alive_probe = process_alive_probe
        self._readiness_timeout_seconds = readiness_timeout_seconds
        self._shutdown_timeout_seconds = shutdown_timeout_seconds
        self._poll_interval_seconds = poll_interval_seconds
        self._process: ManagedProcess | None = None
        self._lock = threading.RLock()
        self._ownership_path = self.state_root / "sidecar-owner.json"
        self._login_path = self.state_root / "collector-login.json"
        self._log_handle: Any | None = None
        self._verification_cache: tuple[tuple[tuple[str, int, int], ...], CheckoutVerification] | None = None
        self._login_evidence_cache: tuple[
            tuple[tuple[str, int, int], ...], LoginEvidence
        ] | None = None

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
                    message="MediaCrawler 缺少经过审核的 Hermes 集成补丁。",
                )
            if not verification.persistent_profile_supported:
                return self._status(
                    "error",
                    message="MediaCrawler 尚未启用 Hermes 持久登录档案补丁。",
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
            profile = self._prepare_profile(verification)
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
                    env=_clean_sidecar_env(checkout, profile),
                    stdin=subprocess.DEVNULL,
                    stdout=self._log_handle,
                    stderr=subprocess.STDOUT,
                    # Keep the child in the backend process group so a hard
                    # desktop/backend shutdown cannot leave it detached.
                    start_new_session=False,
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
            profile = self._prepare_profile(verification)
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
                orphan = self._orphan_record(self._origin())
                if orphan is None:
                    raise SidecarRuntimeError(
                        "SIDECAR_NOT_OWNED",
                        "该 MediaCrawler Sidecar 不是由当前 Hermes 启动，无法停止。",
                    )
                self._require_crawler_stopped(current)
                self._orphan_terminator(int(orphan["pid"]))
                self._ownership_path.unlink(missing_ok=True)
                host, port = self._managed_target()
                deadline = time.monotonic() + self._shutdown_timeout_seconds
                while self._port_probe(host, port) and time.monotonic() <= deadline:
                    time.sleep(self._poll_interval_seconds)
                if self._port_probe(host, port):
                    raise SidecarRuntimeError(
                        "SIDECAR_STOP_TIMEOUT",
                        "上一 Hermes 留下的 MediaCrawler Sidecar 未能停止。",
                        retryable=True,
                    )
                return self._status("stopped", message="上一 Hermes 留下的采集服务已停止。")
            if not self._owned_alive():
                self._forget_owned()
                return self._status("stopped", message="采集服务已停止。")
            self._require_crawler_stopped(current)
            self._terminate_owned()
            return self._status("stopped", message="采集服务已停止。")

    def restart(self) -> SidecarStatus:
        with self._lock:
            current = self.status()
            if current.ownership == "external":
                orphan = self._orphan_record(self._origin())
                if orphan is None:
                    raise SidecarRuntimeError(
                        "SIDECAR_NOT_OWNED",
                        "外部管理的 MediaCrawler Sidecar 不能由 Hermes 重启。",
                    )
                self._require_crawler_stopped(current)
                self._orphan_terminator(int(orphan["pid"]))
                self._ownership_path.unlink(missing_ok=True)
                host, port = self._managed_target()
                deadline = time.monotonic() + self._shutdown_timeout_seconds
                while self._port_probe(host, port) and time.monotonic() <= deadline:
                    time.sleep(self._poll_interval_seconds)
                if self._port_probe(host, port):
                    raise SidecarRuntimeError(
                        "SIDECAR_STOP_TIMEOUT",
                        "上一 Hermes 留下的 MediaCrawler Sidecar 未能停止。",
                        retryable=True,
                    )
            if self._owned_alive():
                self._require_crawler_stopped(current)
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

            checkout = self._checkout()
            profile = self._prepare_profile(verification)
            if self._profile_busy_probe(profile):
                self._write_login_state("awaiting_user")
                return {
                    "loginState": "awaiting_user",
                    "message": "采集登录浏览器已经打开；请在现有窗口完成扫码，登录态会自动保存，无需重复打开。",
                }
            browser = self._configured_browser() or self._browser_resolver()
            if browser is None or not browser.is_file():
                raise SidecarRuntimeError(
                    "COLLECTOR_BROWSER_UNAVAILABLE",
                    "未找到支持的 Chrome 或 Chromium，无法打开采集登录页。",
                    retryable=True,
                )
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
                self._stop_active_crawler(self.status())
                self._terminate_owned()

    def _stop_active_crawler(self, status: SidecarStatus) -> bool:
        if status.crawler_state not in {"running", "stopping"}:
            return True
        return self._crawler_stopper(self._origin())

    def _require_crawler_stopped(self, status: SidecarStatus) -> None:
        if self._stop_active_crawler(status):
            return
        raise SidecarRuntimeError(
            "CRAWLER_STOP_FAILED",
            "采集任务未能安全停止；Hermes 已保留服务进程，请稍后重试。",
            retryable=True,
        )

    def _verification(self) -> CheckoutVerification:
        signature = self._verification_signature()
        if self._verification_cache is not None and self._verification_cache[0] == signature:
            return self._verification_cache[1]
        verification = self._checkout_verifier(self.config.collector_checkout)
        self._verification_cache = (signature, verification)
        return verification

    def _verification_signature(self) -> tuple[tuple[str, int, int], ...]:
        checkout = self.config.collector_checkout
        if checkout is None:
            return ()
        root = checkout.expanduser().resolve(strict=False)
        paths = (
            root / ".git" / "HEAD",
            root / ".git" / "index",
            root / "config" / "base_config.py",
            root / "media_platform" / "douyin" / "client.py",
            root / "media_platform" / "douyin" / "core.py",
            root / "tools" / "cdp_browser.py",
        )
        signature: list[tuple[str, int, int]] = []
        for path in paths:
            try:
                stat = path.stat()
            except OSError:
                signature.append((str(path), -1, -1))
            else:
                signature.append((str(path), stat.st_mtime_ns, stat.st_size))
        return tuple(signature)

    def _require_verified(self, verification: CheckoutVerification) -> None:
        if not verification.ready:
            raise SidecarRuntimeError(
                verification.error_code or "COLLECTOR_PROFILE_NOT_ISOLATED",
                verification.message,
            )
        if not self.config.commercial_use_authorized and not verification.poc_cap_enforced:
            raise SidecarRuntimeError(
                "COLLECTOR_VERSION_MISMATCH",
                "MediaCrawler 缺少经过审核的 Hermes 集成补丁。",
            )
        if not verification.persistent_profile_supported:
            raise SidecarRuntimeError(
                "COLLECTOR_VERSION_MISMATCH",
                "MediaCrawler 尚未启用 Hermes 持久登录档案补丁。",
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
        del verification
        root = self.state_root.expanduser().resolve(strict=False)
        profile = (root / _PERSISTENT_PROFILE_DIRNAME).resolve(strict=False)
        if not profile.is_relative_to(root):
            raise SidecarRuntimeError(
                "COLLECTOR_PROFILE_NOT_ISOLATED",
                "MediaCrawler 持久登录档案路径不安全。",
            )
        return profile

    def _legacy_profile_path(self, verification: CheckoutVerification) -> Path | None:
        if verification.profile_dir is None:
            return None
        checkout = self._checkout()
        profile = (checkout / verification.profile_dir).resolve(strict=False)
        if not profile.is_relative_to(checkout):
            raise SidecarRuntimeError(
                "COLLECTOR_PROFILE_NOT_ISOLATED",
                "MediaCrawler 旧登录档案路径不安全。",
            )
        return profile

    def _prepare_profile(self, verification: CheckoutVerification) -> Path:
        profile = self._profile_path(verification)
        if profile.is_dir() and any(profile.iterdir()):
            return profile
        if profile.exists() and not profile.is_dir():
            raise SidecarRuntimeError(
                "COLLECTOR_PROFILE_NOT_ISOLATED",
                "Hermes 持久登录档案位置被其他文件占用。",
            )

        legacy = self._legacy_profile_path(verification)
        if legacy is None or not legacy.is_dir() or legacy == profile:
            profile.mkdir(parents=True, mode=0o700, exist_ok=True)
            return profile
        if self._profile_busy_probe(legacy):
            raise SidecarRuntimeError(
                "COLLECTOR_BROWSER_BUSY",
                "旧的 MediaCrawler 登录浏览器仍在运行；请先关闭窗口再迁移登录档案。",
                retryable=True,
            )

        self.state_root.mkdir(parents=True, mode=0o700, exist_ok=True)
        staging = self.state_root / f".{_PERSISTENT_PROFILE_DIRNAME}-migrating"
        try:
            if staging.exists():
                shutil.rmtree(staging)
            shutil.copytree(
                legacy,
                staging,
                symlinks=True,
                ignore=shutil.ignore_patterns(*_PROFILE_COPY_IGNORES),
            )
            if profile.exists():
                profile.rmdir()
            os.replace(staging, profile)
            try:
                profile.chmod(0o700)
            except OSError:
                pass
        except OSError as exc:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
            raise SidecarRuntimeError(
                "COLLECTOR_PROFILE_NOT_ISOLATED",
                "无法把旧登录状态迁移到 Hermes 持久档案。",
                retryable=True,
            ) from exc
        return profile

    def _configured_browser(self) -> Path | None:
        if self.config.collector_browser_path is None:
            return None
        candidate = self.config.collector_browser_path.expanduser().resolve(strict=False)
        if not self._is_allowed_browser_executable(candidate):
            raise SidecarRuntimeError(
                "COLLECTOR_BROWSER_UNAVAILABLE",
                "配置的采集登录浏览器不是受支持的 Chrome 或 Chromium。",
                retryable=True,
            )
        return candidate

    @staticmethod
    def _is_allowed_browser_executable(candidate: Path) -> bool:
        if not candidate.is_file() or not os.access(candidate, os.X_OK):
            return False
        normalized = candidate.as_posix().casefold()
        allowed_names = {
            "chrome",
            "chrome.exe",
            "chromium",
            "chromium-browser",
            "google chrome",
            "google chrome for testing",
            "google-chrome",
            "google-chrome-stable",
        }
        if candidate.name.casefold() not in allowed_names:
            return False
        if sys.platform == "darwin":
            return ".app/contents/macos/" in normalized
        return True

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

    def _orphan_record(self, origin: str) -> dict[str, int | str] | None:
        try:
            payload = json.loads(self._ownership_path.read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError):
            return None
        if not (
            isinstance(payload.get("pid"), int)
            and isinstance(payload.get("ownerPid"), int)
            and payload.get("ownerPid") != os.getpid()
            and not self._process_alive_probe(int(payload["ownerPid"]))
            and payload.get("origin") == origin
        ):
            return None
        return {
            "pid": int(payload["pid"]),
            "ownerPid": int(payload["ownerPid"]),
            "origin": str(payload["origin"]),
        }

    def _orphan_record_matches(self, origin: str) -> bool:
        return self._orphan_record(origin) is not None

    def _terminate_orphan_process(self, pid: int) -> None:
        if pid <= 1 or sys.platform == "win32":
            raise SidecarRuntimeError(
                "SIDECAR_NOT_OWNED",
                "无法安全确认上一 Hermes 留下的 MediaCrawler Sidecar。",
            )
        try:
            command = subprocess.run(
                ["ps", "-p", str(pid), "-o", "command="],
                check=False,
                capture_output=True,
                text=True,
                timeout=2,
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError) as exc:
            raise SidecarRuntimeError(
                "SIDECAR_NOT_OWNED",
                "无法安全确认上一 Hermes 留下的 MediaCrawler Sidecar。",
            ) from exc

        checkout = str(self._checkout())
        _host, port = self._managed_target()
        expected = (
            checkout,
            "-m uvicorn",
            "api.main:app",
            "--port",
            str(port),
        )
        if not command or any(fragment not in command for fragment in expected):
            raise SidecarRuntimeError(
                "SIDECAR_NOT_OWNED",
                "残留进程与已登记的 MediaCrawler Sidecar 不一致，Hermes 不会终止它。",
            )

        try:
            process_group = os.getpgid(pid)
            if process_group != pid:
                raise OSError("orphan sidecar is not its own process-group leader")
            os.killpg(process_group, signal.SIGTERM)
        except ProcessLookupError:
            return
        except OSError as exc:
            raise SidecarRuntimeError(
                "SIDECAR_STOP_FAILED",
                "无法停止上一 Hermes 留下的 MediaCrawler Sidecar。",
                retryable=True,
            ) from exc

        deadline = time.monotonic() + self._shutdown_timeout_seconds
        while time.monotonic() <= deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            except PermissionError as exc:
                raise SidecarRuntimeError(
                    "SIDECAR_STOP_FAILED",
                    "没有权限停止上一 Hermes 留下的 MediaCrawler Sidecar。",
                ) from exc
            time.sleep(self._poll_interval_seconds)
        try:
            os.killpg(process_group, signal.SIGKILL)
        except ProcessLookupError:
            return
        except OSError as exc:
            raise SidecarRuntimeError(
                "SIDECAR_STOP_FAILED",
                "残留 MediaCrawler Sidecar 未能强制停止。",
                retryable=True,
            ) from exc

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
        login_state, login_message, login_expires_at = self._login_status()
        profile = (self.state_root / _PERSISTENT_PROFILE_DIRNAME).resolve(strict=False)
        login_browser_open = profile.is_dir() and self._profile_busy_probe(profile)
        return SidecarStatus(
            service_state=service_state,
            crawler_state=crawler_state,
            ownership=ownership,
            pid=pid,
            origin=self.config.collector_base_url,
            login_state=login_state,
            login_browser_open=login_browser_open,
            login_message=login_message,
            login_expires_at=login_expires_at,
            message=message,
        )

    def _login_status(self) -> tuple[LoginState, str, str | None]:
        stored = self._read_login_state()
        evidence = self._saved_login_evidence()
        if evidence.state == "saved":
            state: LoginState = "verified_by_run" if stored == "verified_by_run" else "saved"
            message = (
                "登录已由真实采集验证，并在 Hermes 中长期保存。"
                if state == "verified_by_run"
                else "登录档案已在 Hermes 中长期保存，关闭并重新打开后会继续复用。"
            )
            return state, message, evidence.expires_at
        if evidence.state == "expired":
            return "error", "采集登录已过期，请重新扫码登录。", evidence.expires_at
        if stored == "awaiting_user":
            return stored, "请在已打开的专用浏览器中完成扫码，然后关闭窗口。", None
        if stored == "verified_by_run":
            return "error", "原登录档案已不可用，请重新扫码登录。", None
        if stored == "error":
            return stored, "采集登录需要重新检查。", None
        return "not_opened", "尚未保存采集登录；首次扫码后将长期复用。", None

    def _saved_login_evidence(self) -> LoginEvidence:
        profile = (self.state_root / _PERSISTENT_PROFILE_DIRNAME).resolve(strict=False)
        profile_roots = [profile]
        if not profile.is_dir():
            try:
                legacy = self._legacy_profile_path(self._verification())
            except SidecarRuntimeError:
                legacy = None
            if legacy is not None and legacy.is_dir():
                profile_roots.append(legacy)
        candidates: list[Path] = []
        for profile_root in profile_roots:
            candidates.extend(
                [profile_root / "Cookies", profile_root / "Default" / "Cookies"]
            )
            candidates.extend(profile_root.glob("*/Cookies"))
        cookie_databases = list(dict.fromkeys(path for path in candidates if path.is_file()))
        if not cookie_databases:
            self._login_evidence_cache = ((), LoginEvidence("missing"))
            return LoginEvidence("missing")

        signature: list[tuple[str, int, int]] = []
        for database in cookie_databases:
            for path in (database, Path(f"{database}-wal")):
                try:
                    stat = path.stat()
                except OSError:
                    signature.append((str(path), -1, -1))
                else:
                    signature.append((str(path), stat.st_mtime_ns, stat.st_size))
        cache_key = tuple(signature)
        if self._login_evidence_cache is not None and self._login_evidence_cache[0] == cache_key:
            cached = self._login_evidence_cache[1]
            if cached.expires_at is None:
                return cached
            try:
                cached_expiry = datetime.fromisoformat(cached.expires_at)
            except ValueError:
                pass
            else:
                if cached_expiry > datetime.now(timezone.utc):
                    return cached

        saw_read_error = False
        expired_at: datetime | None = None
        now = datetime.now(timezone.utc)
        placeholders = ",".join("?" for _name in _DOUYIN_AUTH_COOKIE_NAMES)
        query = (
            "SELECT expires_utc FROM cookies "
            "WHERE (host_key = 'douyin.com' OR host_key LIKE '%.douyin.com') "
            f"AND name IN ({placeholders}) "
            "AND (length(value) > 0 OR length(encrypted_value) > 0)"
        )
        for database in cookie_databases:
            try:
                with sqlite3.connect(
                    f"file:{database}?mode=ro",
                    uri=True,
                    timeout=0.2,
                ) as connection:
                    rows = connection.execute(query, _DOUYIN_AUTH_COOKIE_NAMES).fetchall()
            except sqlite3.Error:
                saw_read_error = True
                continue
            for row in rows:
                try:
                    chrome_timestamp = int(row[0] or 0)
                except (TypeError, ValueError):
                    continue
                if chrome_timestamp == 0:
                    evidence = LoginEvidence("saved")
                    self._login_evidence_cache = (cache_key, evidence)
                    return evidence
                try:
                    expires = datetime.fromtimestamp(
                        chrome_timestamp / 1_000_000 - _CHROME_EPOCH_OFFSET_SECONDS,
                        tz=timezone.utc,
                    )
                except (OverflowError, OSError, ValueError):
                    continue
                if expires > now:
                    evidence = LoginEvidence("saved", expires.isoformat(timespec="seconds"))
                    self._login_evidence_cache = (cache_key, evidence)
                    return evidence
                if expired_at is None or expires > expired_at:
                    expired_at = expires
        if expired_at is not None:
            evidence = LoginEvidence("expired", expired_at.isoformat(timespec="seconds"))
        else:
            evidence = LoginEvidence("unavailable" if saw_read_error else "missing")
        self._login_evidence_cache = (cache_key, evidence)
        return evidence

    def _read_login_state(self) -> StoredLoginState:
        try:
            payload = json.loads(self._login_path.read_text(encoding="utf-8"))
            state = payload.get("state")
        except (OSError, ValueError, TypeError):
            return "not_opened"
        return (
            cast(StoredLoginState, state)
            if state in {"awaiting_user", "verified_by_run", "error"}
            else "not_opened"
        )

    def _write_login_state(self, state: StoredLoginState) -> None:
        self._write_json(self._login_path, {"state": state, "updatedAt": _now()})

    def _write_json(self, path: Path, payload: dict[str, Any]) -> None:
        atomic_json_write(path, payload, indent=None)


_RUNTIMES: dict[tuple[str, str, str, str, bool], SidecarRuntime] = {}
_RUNTIMES_LOCK = threading.Lock()


def get_sidecar_runtime() -> SidecarRuntime:
    config = load_douyin_lead_config()
    paths = resolve_douyin_lead_paths()
    key = (
        str(paths.root),
        config.collector_base_url or "",
        str(config.collector_browser_path or ""),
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
