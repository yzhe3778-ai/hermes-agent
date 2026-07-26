"""Fail-closed adapter for MediaCrawler's singleton WebUI API.

The upstream API controls one global crawler process and does not return a run
identifier. This adapter synthesizes a local run ID, snapshots JSON file counts
before start, and exposes only records appended by that run.
"""

from __future__ import annotations

import ipaddress
import re
import subprocess
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterable, Literal, Mapping, cast
from urllib.parse import quote, urlsplit, urlunsplit

import httpx

from .collector import (
    CollectionSpec,
    CollectorHealth,
    CollectorLogEntry,
    CollectorRunState,
    ExternalRun,
    ExternalRunStatus,
    LogPage,
    RawComment,
    RawCreator,
    RawRecord,
    raw_record_from_mapping,
)


TESTED_MEDIACRAWLER_COMMIT = "0625e01a6bc717a3fc9c96d3dac7fb8957043838"
MAX_UPSTREAM_RECORDS = 10_000
POC_CAP_PATCH_MARKER = "HERMES_POC_CAP_PATCH_V1"
SEARCH_STREAM_PATCH_MARKER = "HERMES_DOUYIN_SEARCH_STREAM_PATCH_V1"
PERSISTENT_PROFILE_PATCH_MARKER = "HERMES_PERSISTENT_PROFILE_PATCH_V1"
NAVIGATION_PATCH_MARKER = "HERMES_DOUYIN_NAVIGATION_PATCH_V1"
CREATOR_CAP_PATCH_MARKER = "HERMES_DOUYIN_CREATOR_CAP_PATCH_V1"
PUBLIC_CREATOR_METRICS_PATCH_MARKER = "HERMES_PUBLIC_CREATOR_METRICS_PATCH_V1"
PUBLIC_COMMENT_IDENTITY_PATCH_MARKER = "HERMES_PUBLIC_COMMENT_IDENTITY_PATCH_V1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class CheckoutVerification:
    ready: bool
    commit: str | None
    message: str
    profile_dir: str | None
    error_code: str | None = None
    poc_cap_enforced: bool = False
    persistent_profile_supported: bool = False
    public_creator_metrics_supported: bool = False
    public_comment_identity_supported: bool = False


def _git_head(checkout: Path) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "-C", str(checkout), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = completed.stdout.strip().lower()
    return value if re.fullmatch(r"[0-9a-f]{40}", value) else None


def inspect_mediacrawler_checkout(checkout: Path | None) -> CheckoutVerification:
    if checkout is None:
        return CheckoutVerification(
            False,
            None,
            "MediaCrawler checkout is not configured",
            None,
            "COLLECTOR_PROFILE_NOT_ISOLATED",
        )
    root = Path(checkout).expanduser().resolve(strict=False)
    if not root.is_dir():
        return CheckoutVerification(
            False,
            None,
            "MediaCrawler checkout does not exist",
            None,
            "COLLECTOR_PROFILE_NOT_ISOLATED",
        )

    commit = _git_head(root)
    if commit != TESTED_MEDIACRAWLER_COMMIT:
        return CheckoutVerification(
            False,
            commit,
            "MediaCrawler checkout does not match the reviewed commit",
            None,
            "COLLECTOR_VERSION_MISMATCH",
        )

    config_path = root / "config" / "base_config.py"
    try:
        resolved_config = config_path.resolve(strict=True)
        resolved_config.relative_to(root)
        if resolved_config.stat().st_size > 512_000:
            raise ValueError("configuration file is unexpectedly large")
        source = resolved_config.read_text(encoding="utf-8")
    except (OSError, UnicodeError, ValueError):
        return CheckoutVerification(
            False,
            commit,
            "MediaCrawler base_config.py cannot be verified",
            None,
            "COLLECTOR_PROFILE_NOT_ISOLATED",
        )

    isolated = re.search(
        r"^\s*CDP_CONNECT_EXISTING\s*=\s*False\s*(?:#.*)?$",
        source,
        flags=re.MULTILINE,
    )
    if not isolated:
        return CheckoutVerification(
            False,
            commit,
            "MediaCrawler is configured to connect to an existing Chrome; set CDP_CONNECT_EXISTING = False",
            None,
            "COLLECTOR_PROFILE_NOT_ISOLATED",
        )

    user_data_match = re.search(
        r"^\s*USER_DATA_DIR\s*=\s*[\"']([^\"']+)[\"']",
        source,
        flags=re.MULTILINE,
    )
    pattern = user_data_match.group(1) if user_data_match else ""
    if "%s" not in pattern or any(marker in pattern for marker in ("/", "\\", "..")):
        return CheckoutVerification(
            False,
            commit,
            "MediaCrawler USER_DATA_DIR is not an isolated platform profile",
            None,
            "COLLECTOR_PROFILE_NOT_ISOLATED",
        )
    try:
        profile_name = pattern % "dy"
    except (TypeError, ValueError):
        return CheckoutVerification(
            False,
            commit,
            "MediaCrawler USER_DATA_DIR format is invalid",
            None,
            "COLLECTOR_PROFILE_NOT_ISOLATED",
        )

    poc_cap_enforced = False
    persistent_profile_supported = False
    public_creator_metrics_supported = False
    public_comment_identity_supported = False
    try:
        core_path = (root / "media_platform" / "douyin" / "core.py").resolve(strict=True)
        core_path.relative_to(root)
        if core_path.stat().st_size > 2_000_000:
            raise ValueError("Douyin crawler source is unexpectedly large")
        core_source = core_path.read_text(encoding="utf-8")
        persistent_profile_supported = all(
            marker in core_source
            for marker in (
                PERSISTENT_PROFILE_PATCH_MARKER,
                "HERMES_DOUYIN_PROFILE_DIR",
            )
        )
        poc_cap_enforced = all(
            marker in core_source
            for marker in (
                POC_CAP_PATCH_MARKER,
                NAVIGATION_PATCH_MARKER,
                'goto(self.index_url, wait_until="commit")',
                "remaining_notes = config.CRAWLER_MAX_NOTES_COUNT",
                "while remaining_notes > 0:",
                'for post_item in posts_res.get("data")[:remaining_notes]:',
            )
        )
        client_path = (root / "media_platform" / "douyin" / "client.py").resolve(
            strict=True
        )
        client_path.relative_to(root)
        if client_path.stat().st_size > 2_000_000:
            raise ValueError("Douyin client source is unexpectedly large")
        client_source = client_path.read_text(encoding="utf-8")
        poc_cap_enforced = poc_cap_enforced and all(
            marker in client_source
            for marker in (
                SEARCH_STREAM_PATCH_MARKER,
                CREATOR_CAP_PATCH_MARKER,
                '"/aweme/v1/web/general/search/stream/"',
                "expect_response(",
                "_decode_search_stream",
                "limit: Optional[int] = None",
                "aweme_list = aweme_list[:remaining]",
                "if limit is not None and len(result) >= limit:",
            )
        )
        poc_cap_enforced = poc_cap_enforced and all(
            marker in core_source
            for marker in (
                "callback=self.fetch_creator_video_detail",
                "limit=config.CRAWLER_MAX_NOTES_COUNT",
            )
        )

        cdp_path = (root / "tools" / "cdp_browser.py").resolve(strict=True)
        cdp_path.relative_to(root)
        if cdp_path.stat().st_size > 2_000_000:
            raise ValueError("CDP browser source is unexpectedly large")
        cdp_source = cdp_path.read_text(encoding="utf-8")
        persistent_profile_supported = persistent_profile_supported and all(
            marker in cdp_source
            for marker in (
                PERSISTENT_PROFILE_PATCH_MARKER,
                "HERMES_DOUYIN_PROFILE_DIR",
            )
        )
        store_path = (root / "store" / "douyin" / "__init__.py").resolve(
            strict=True
        )
        store_path.relative_to(root)
        if store_path.stat().st_size > 2_000_000:
            raise ValueError("Douyin store source is unexpectedly large")
        store_source = store_path.read_text(encoding="utf-8")
        public_creator_metrics_supported = all(
            marker in store_source
            for marker in (
                PUBLIC_CREATOR_METRICS_PATCH_MARKER,
                '"creator_hash"',
                '"follower_count"',
                '"following_count"',
                '"total_favorited"',
                '"aweme_count"',
                "store_creator(creator=public_creator)",
            )
        )
        public_comment_identity_supported = all(
            marker in store_source
            for marker in (
                PUBLIC_COMMENT_IDENTITY_PATCH_MARKER,
                '"visible_douyin_id"',
                '"profile_url"',
                'user_info.get("sec_uid")',
                'user_info.get("unique_id")',
                'user_info.get("short_id")',
            )
        )
    except (OSError, UnicodeError, ValueError):
        poc_cap_enforced = False
        persistent_profile_supported = False
        public_creator_metrics_supported = False
        public_comment_identity_supported = False

    return CheckoutVerification(
        True,
        commit,
        "Reviewed commit and dedicated crawler profile are configured",
        f"browser_data/cdp_{profile_name}",
        poc_cap_enforced=poc_cap_enforced,
        persistent_profile_supported=persistent_profile_supported,
        public_creator_metrics_supported=public_creator_metrics_supported,
        public_comment_identity_supported=public_comment_identity_supported,
    )


class MediaCrawlerAdapterError(RuntimeError):
    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


def _normalize_collector_origin(value: str) -> str:
    """Accept local HTTP or a credential-free configured HTTPS origin."""
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except (AttributeError, ValueError) as exc:
        raise MediaCrawlerAdapterError("INVALID_REQUEST", "MediaCrawler origin is invalid") from exc

    hostname = parsed.hostname
    if parsed.scheme not in {"http", "https"} or not hostname:
        raise MediaCrawlerAdapterError(
            "INVALID_REQUEST", "MediaCrawler origin must use HTTP or HTTPS"
        )
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise MediaCrawlerAdapterError(
            "INVALID_REQUEST", "MediaCrawler origin must not contain credentials or query data"
        )
    if parsed.path not in {"", "/"}:
        raise MediaCrawlerAdapterError(
            "INVALID_REQUEST", "MediaCrawler base URL must be an origin without a path"
        )
    if parsed.scheme == "http":
        normalized_host = hostname.rstrip(".").lower()
        try:
            is_loopback = ipaddress.ip_address(normalized_host).is_loopback
        except ValueError:
            is_loopback = normalized_host == "localhost"
        if not is_loopback:
            raise MediaCrawlerAdapterError(
                "INVALID_REQUEST", "Plain HTTP MediaCrawler origins must be loopback"
            )

    host = f"[{hostname}]" if ":" in hostname else hostname
    netloc = f"{host}:{port}" if port is not None else host
    return urlunsplit((parsed.scheme.lower(), netloc, "", "", ""))


@dataclass(frozen=True)
class _DataFile:
    name: str
    path: str
    record_count: int


@dataclass
class _MediaCrawlerRun:
    id: str
    spec: CollectionSpec
    started_at: str
    state: CollectorRunState
    baseline_counts: dict[str, int]
    ended_at: str | None = None
    error_message: str | None = None
    cached_logs: dict[int, CollectorLogEntry] = field(default_factory=dict)


class MediaCrawlerAdapter:
    def __init__(
        self,
        base_url: str,
        *,
        checkout: Path | None = None,
        commercial_use_authorized: bool = False,
        client: httpx.Client | None = None,
        checkout_verifier: Callable[[], CheckoutVerification] | None = None,
    ) -> None:
        self.base_url = _normalize_collector_origin(base_url)
        self.commercial_use_authorized = commercial_use_authorized
        self._checkout_verifier = checkout_verifier or (lambda: inspect_mediacrawler_checkout(checkout))
        self._client = client or httpx.Client(
            base_url=self.base_url,
            timeout=httpx.Timeout(connect=3.0, read=15.0, write=10.0, pool=3.0),
            follow_redirects=False,
        )
        self._runs: dict[str, _MediaCrawlerRun] = {}
        self._active_run_id: str | None = None

    def health(self, *, raise_on_error: bool = False) -> CollectorHealth:
        verification = self._checkout_verifier()
        if not verification.ready:
            error = MediaCrawlerAdapterError(
                verification.error_code or "COLLECTOR_PROFILE_NOT_ISOLATED",
                verification.message,
            )
            if raise_on_error:
                raise error
            return CollectorHealth(False, str(error), verification.commit)
        if not self.commercial_use_authorized and not verification.poc_cap_enforced:
            error = MediaCrawlerAdapterError(
                "COLLECTOR_VERSION_MISMATCH",
                "MediaCrawler checkout is missing the reviewed Hermes integration patches",
            )
            if raise_on_error:
                raise error
            return CollectorHealth(False, str(error), verification.commit)
        if not verification.public_comment_identity_supported:
            error = MediaCrawlerAdapterError(
                "COLLECTOR_VERSION_MISMATCH",
                "MediaCrawler checkout is missing the reviewed public comment identity patch",
            )
            if raise_on_error:
                raise error
            return CollectorHealth(False, str(error), verification.commit)
        try:
            payload = self._request_json("GET", "/api/health")
            if payload.get("status") != "ok":
                raise MediaCrawlerAdapterError("COLLECTOR_UNAVAILABLE", "MediaCrawler health check was not ok")
        except MediaCrawlerAdapterError as exc:
            if raise_on_error:
                raise
            return CollectorHealth(False, str(exc), verification.commit)
        return CollectorHealth(True, verification.message, verification.commit)

    def start(self, spec: CollectionSpec) -> ExternalRun:
        self._require_license(spec)
        verification = self._checkout_verifier()
        if not verification.ready:
            raise MediaCrawlerAdapterError(
                verification.error_code or "COLLECTOR_PROFILE_NOT_ISOLATED",
                verification.message,
            )
        if not self.commercial_use_authorized and not verification.poc_cap_enforced:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_VERSION_MISMATCH",
                "MediaCrawler checkout is missing the reviewed Hermes integration patches",
            )
        if not verification.public_comment_identity_supported:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_VERSION_MISMATCH",
                "MediaCrawler checkout is missing the reviewed public comment identity patch",
            )
        if spec.mode == "creator" and not verification.public_creator_metrics_supported:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_VERSION_MISMATCH",
                "MediaCrawler checkout is missing the reviewed public creator metrics patch",
            )
        if self._active_run_id:
            active = self._runs[self._active_run_id]
            if active.state == "running":
                raise MediaCrawlerAdapterError("COLLECTOR_UNAVAILABLE", "MediaCrawler is already running")

        upstream_status = self._request_json("GET", "/api/crawler/status")
        if upstream_status.get("status") not in {"idle", "error"}:
            raise MediaCrawlerAdapterError("COLLECTOR_UNAVAILABLE", "MediaCrawler singleton is not idle")

        baseline = {item.path: item.record_count for item in self._list_data_files()}
        payload: dict[str, object] = {
            "platform": "dy",
            "login_type": "qrcode",
            "crawler_type": spec.mode,
            "start_page": 1,
            "enable_comments": True,
            "enable_sub_comments": False,
            "save_option": "json",
            "headless": False,
            "max_notes_count": spec.works_limit,
            "max_comments_count": spec.comments_per_work,
        }
        if spec.mode == "detail":
            payload["specified_ids"] = ",".join(spec.specified_ids)
        elif spec.mode == "creator":
            payload["creator_ids"] = ",".join(spec.creator_ids)
        else:
            payload["keywords"] = ",".join(spec.keywords)
        started = self._request_json("POST", "/api/crawler/start", json=payload)
        if started.get("status") != "ok":
            raise MediaCrawlerAdapterError("COLLECTOR_UNAVAILABLE", "MediaCrawler did not accept the run")

        run_id = f"mc_{uuid.uuid4().hex}"
        started_at = _now()
        self._runs[run_id] = _MediaCrawlerRun(
            id=run_id,
            spec=spec,
            started_at=started_at,
            state="running",
            baseline_counts=baseline,
        )
        self._active_run_id = run_id
        return ExternalRun(id=run_id, state="running", started_at=started_at)

    def status(self, external_run_id: str) -> ExternalRunStatus:
        run = self._run(external_run_id)
        if run.state in {"completed", "failed", "stopped"}:
            return self._status_record(run)
        payload = self._request_json("GET", "/api/crawler/status")
        upstream_state = payload.get("status")
        terminal_failure = (
            self._terminal_failure_message(run, payload)
            if upstream_state in {"error", "idle"}
            else None
        )
        if upstream_state == "error" or terminal_failure is not None:
            run.state = "failed"
            run.error_message = terminal_failure or "MediaCrawler 报告采集失败。"
            run.ended_at = _now()
            self._active_run_id = None
        elif upstream_state == "idle":
            run.state = "completed"
            run.ended_at = _now()
            self._active_run_id = None
        elif upstream_state in {"running", "stopping"}:
            run.state = "running"
        else:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_MALFORMED_RESPONSE",
                "MediaCrawler returned an unknown status",
            )
        return self._status_record(run)

    def logs(self, external_run_id: str, cursor: str | None) -> LogPage:
        run = self._run(external_run_id)
        if self._active_run_id == run.id or not run.cached_logs:
            payload = self._request_json("GET", "/api/crawler/logs", params={"limit": 500})
            raw_logs = payload.get("logs")
            if not isinstance(raw_logs, list):
                raise MediaCrawlerAdapterError(
                    "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler logs response is malformed"
                )
            for item in raw_logs:
                if not isinstance(item, Mapping):
                    continue
                try:
                    entry = CollectorLogEntry(
                        id=int(item["id"]),
                        timestamp=str(item.get("timestamp") or ""),
                        level=self._log_level(item.get("level")),
                        message=self._redact_log(str(item.get("message") or ""))[:4_000],
                    )
                except (KeyError, TypeError, ValueError):
                    continue
                run.cached_logs[entry.id] = entry
        try:
            after = int(cursor) if cursor else 0
        except (TypeError, ValueError) as exc:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler log cursor is invalid"
            ) from exc
        if after < 0:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler log cursor is invalid"
            )
        entries = tuple(run.cached_logs[key] for key in sorted(run.cached_logs) if key > after)
        next_cursor = str(entries[-1].id) if entries else cursor
        return LogPage(entries=entries, next_cursor=next_cursor)

    def stop(self, external_run_id: str) -> None:
        run = self._run(external_run_id)
        if run.state != "running" or self._active_run_id != run.id:
            raise MediaCrawlerAdapterError("COLLECTOR_UNAVAILABLE", "MediaCrawler run is not active")
        payload = self._request_json("POST", "/api/crawler/stop")
        if payload.get("status") != "ok":
            raise MediaCrawlerAdapterError("COLLECTOR_UNAVAILABLE", "MediaCrawler did not stop")
        run.state = "stopped"
        run.ended_at = _now()
        self._active_run_id = None

    def iter_records(self, external_run_id: str) -> Iterable[RawRecord]:
        run = self._run(external_run_id)
        if self.status(run.id).state != "completed":
            raise MediaCrawlerAdapterError("COLLECTOR_UNAVAILABLE", "MediaCrawler run is not complete")
        run_work_ids = (
            self._creator_work_ids(run)
            if run.spec.mode == "creator"
            else self._detail_work_ids(run)
            if run.spec.mode == "detail"
            else self._search_work_ids(run)
        )
        allowed_work_ids: set[str] = set()
        allowed_creator_hashes: set[str] = set()
        seen_comment_ids: set[str] = set()
        seen_creator_hashes: set[str] = set()
        comments_per_work: dict[str, int] = defaultdict(int)
        current_files = self._list_data_files()
        ordered = sorted(
            current_files,
            key=lambda item: (
                0
                if "_contents_" in item.name
                else 1
                if "_comments_" in item.name
                else 2,
                item.path,
            ),
        )
        for data_file in ordered:
            if not data_file.name.startswith(f"{run.spec.mode}_"):
                continue
            baseline = run.baseline_counts.get(data_file.path, 0)
            # Detail/creator storage is upserted by aweme/comment ID. Re-collecting
            # the same video or creator can therefore leave record counts unchanged.
            # When the requested IDs are known (detail) or in creator mode (which
            # always reads the full file filtered by works_limit), read from start.
            start_index = 0 if run_work_ids or run.spec.mode == "creator" else baseline
            if data_file.record_count <= start_index:
                continue
            path = self._safe_data_path(data_file.path)
            if data_file.record_count > MAX_UPSTREAM_RECORDS:
                raise MediaCrawlerAdapterError(
                    "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler data file exceeds the adapter limit"
                )
            payload = self._request_json(
                "GET",
                f"/api/data/files/{quote(path, safe='/')}",
                params={"preview": "true", "limit": data_file.record_count},
            )
            records = payload.get("data")
            if not isinstance(records, list) or len(records) < data_file.record_count:
                raise MediaCrawlerAdapterError(
                    "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler data preview is incomplete"
                )
            record_type = (
                "content"
                if "_contents_" in data_file.name
                else "comment"
                if "_comments_" in data_file.name
                else "creator"
            )
            record_batch = records[start_index : data_file.record_count]
            if record_type == "comment" and start_index == 0:
                latest_comments: dict[str, Any] = {}
                for raw in record_batch:
                    if not isinstance(raw, Mapping):
                        raise MediaCrawlerAdapterError(
                            "COLLECTOR_MALFORMED_RESPONSE",
                            "MediaCrawler emitted a non-object record",
                        )
                    comment_id = str(raw.get("comment_id") or "").strip()
                    if not comment_id:
                        raise MediaCrawlerAdapterError(
                            "COLLECTOR_MALFORMED_RESPONSE",
                            "MediaCrawler emitted an invalid Douyin record",
                        )
                    latest_comments[comment_id] = raw
                record_batch = list(latest_comments.values())
            for raw in record_batch:
                if not isinstance(raw, Mapping):
                    raise MediaCrawlerAdapterError(
                        "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler emitted a non-object record"
                    )
                candidate = dict(raw)
                candidate["record_type"] = record_type
                # Douyin can return sticker/image-only comments whose text is
                # empty. They are valid upstream records but cannot be scored
                # or drafted against, so skip only that comment instead of
                # rejecting the entire otherwise valid collection run.
                if record_type == "comment" and not str(
                    candidate.get("content") or ""
                ).strip():
                    continue
                try:
                    record = raw_record_from_mapping(candidate)
                except ValueError as exc:
                    raise MediaCrawlerAdapterError(
                        "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler emitted an invalid Douyin record"
                    ) from exc
                if record_type == "content":
                    if run_work_ids and record.platform_item_id not in run_work_ids:
                        continue
                    if record.platform_item_id in allowed_work_ids:
                        continue
                    if len(allowed_work_ids) >= run.spec.works_limit:
                        continue
                    allowed_work_ids.add(record.platform_item_id)
                    if record.author_id:
                        allowed_creator_hashes.add(record.author_id)
                    yield record
                    continue
                if record_type == "creator":
                    creator = cast(RawCreator, record)
                    if (
                        creator.author_id not in allowed_creator_hashes
                        or creator.author_id in seen_creator_hashes
                    ):
                        continue
                    seen_creator_hashes.add(creator.author_id)
                    yield creator
                    continue

                comment = cast(RawComment, record)
                if comment.platform_item_id not in allowed_work_ids:
                    continue
                if comment.platform_comment_id in seen_comment_ids:
                    continue
                if comments_per_work[comment.platform_item_id] >= run.spec.comments_per_work:
                    continue
                seen_comment_ids.add(comment.platform_comment_id)
                comments_per_work[comment.platform_item_id] += 1
                yield comment

        if run.spec.mode == "detail" and not allowed_work_ids:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_UNAVAILABLE",
                "MediaCrawler did not return the requested Douyin video",
            )

    @staticmethod
    def _search_work_ids(run: _MediaCrawlerRun) -> set[str]:
        work_ids: set[str] = set()
        for entry in run.cached_logs.values():
            for pattern in (
                r"douyin aweme id:\s*(\d{5,})",
                r"aweme_list:\s*\[([^\]]*)\]",
            ):
                match = re.search(pattern, entry.message)
                if match is None:
                    continue
                work_ids.update(re.findall(r"\d{5,}", match.group(0)))
        return work_ids

    @staticmethod
    def _detail_work_ids(run: _MediaCrawlerRun) -> set[str]:
        work_ids: set[str] = set()
        for value in run.spec.specified_ids:
            match = re.search(r"(?:/video/|^)(\d{5,})(?:$|[/?#])", value)
            if match:
                work_ids.add(match.group(1))
        for entry in run.cached_logs.values():
            match = re.search(r"Parsed aweme ID:\s*(\d{5,})", entry.message)
            if match:
                work_ids.add(match.group(1))
        return work_ids

    @staticmethod
    def _creator_work_ids(run: _MediaCrawlerRun) -> set[str]:
        # Creator mode does not have a pre-known set of aweme IDs. Upstream
        # emits them into the data files; we allow all files matching the
        # creator_ prefix and rely on the works_limit cap in iter_records.
        return set()

    def _list_data_files(self) -> list[_DataFile]:
        payload = self._request_json(
            "GET",
            "/api/data/files",
            params={"platform": "douyin", "file_type": "json"},
        )
        files = payload.get("files")
        if not isinstance(files, list):
            raise MediaCrawlerAdapterError(
                "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler data file response is malformed"
            )
        result: list[_DataFile] = []
        for raw in files:
            if not isinstance(raw, Mapping):
                continue
            name = str(raw.get("name") or "")
            path = str(raw.get("path") or "")
            if not name.startswith(("search_", "detail_", "creator_")) or not name.endswith(".json"):
                continue
            if (
                "_contents_" not in name
                and "_comments_" not in name
                and "_creators_" not in name
            ):
                continue
            try:
                count = int(raw.get("record_count") or 0)
                self._safe_data_path(path)
            except (TypeError, ValueError, MediaCrawlerAdapterError):
                continue
            result.append(_DataFile(name=name, path=path, record_count=max(0, count)))
        return result

    @staticmethod
    def _safe_data_path(value: str) -> str:
        path = PurePosixPath(value)
        if path.is_absolute() or ".." in path.parts or path.suffix.lower() != ".json":
            raise MediaCrawlerAdapterError(
                "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler returned an unsafe data path"
            )
        if len(path.parts) < 3 or path.parts[0] != "douyin" or path.parts[1] != "json":
            raise MediaCrawlerAdapterError(
                "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler returned an unexpected data path"
            )
        return str(path)

    def _request_json(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_TIMEOUT", "MediaCrawler request timed out", retryable=True
            ) from exc
        except httpx.RequestError as exc:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_UNAVAILABLE", "MediaCrawler could not be reached", retryable=True
            ) from exc
        if not 200 <= response.status_code < 300:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_UNAVAILABLE",
                f"MediaCrawler returned HTTP {response.status_code}",
                retryable=response.status_code >= 500,
            )
        try:
            payload = response.json()
        except (ValueError, UnicodeError) as exc:
            raise MediaCrawlerAdapterError(
                "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler returned invalid JSON"
            ) from exc
        if not isinstance(payload, dict):
            raise MediaCrawlerAdapterError(
                "COLLECTOR_MALFORMED_RESPONSE", "MediaCrawler returned a non-object response"
            )
        return payload

    def _require_license(self, spec: CollectionSpec) -> None:
        if self.commercial_use_authorized:
            return
        if not spec.poc or spec.works_limit > 3 or spec.comments_per_work > 20:
            raise MediaCrawlerAdapterError(
                "LICENSE_NOT_AUTHORIZED",
                "MediaCrawler is limited to an internal 3 x 20 POC until commercial authorization is recorded",
            )

    def _run(self, external_run_id: str) -> _MediaCrawlerRun:
        try:
            return self._runs[external_run_id]
        except KeyError as exc:
            raise KeyError(external_run_id) from exc

    @staticmethod
    def _status_record(run: _MediaCrawlerRun) -> ExternalRunStatus:
        return ExternalRunStatus(
            id=run.id,
            state=run.state,
            started_at=run.started_at,
            ended_at=run.ended_at,
            error_message=run.error_message,
        )

    def _terminal_failure_message(
        self, run: _MediaCrawlerRun, status_payload: Mapping[str, Any]
    ) -> str | None:
        if not run.cached_logs:
            self.logs(run.id, cursor=None)
        messages = [str(status_payload.get("error_message") or "")]
        messages.extend(entry.message for entry in run.cached_logs.values())
        for message in messages:
            match = re.search(r"Crawler exited with code:\s*(-?\d+)", message, flags=re.IGNORECASE)
            if match and int(match.group(1)) != 0:
                return f"MediaCrawler 采集进程异常退出（代码 {match.group(1)}）。"
        return None

    @staticmethod
    def _log_level(
        value: Any,
    ) -> Literal["info", "warning", "error", "success", "debug"]:
        level = str(value or "info").lower()
        if level not in {"info", "warning", "error", "success", "debug"}:
            return "info"
        return cast(Literal["info", "warning", "error", "success", "debug"], level)

    @staticmethod
    def _redact_log(message: str) -> str:
        redacted = re.sub(r"(?i)(--cookies?\s+)(\S+)", r"\1[REDACTED]", message)
        redacted = re.sub(r"(?i)(authorization\s*[:=]\s*)(\S+)", r"\1[REDACTED]", redacted)
        redacted = re.sub(r"(?i)(bearer\s+)(\S+)", r"\1[REDACTED]", redacted)
        redacted = re.sub(
            r"(?i)([?&](?:token|key|signature|credential)=)[^&\s]+",
            r"\1[REDACTED]",
            redacted,
        )
        # MediaCrawler logs its ephemeral DevTools browser endpoint and the
        # dedicated browser profile path at INFO level.  Both are local
        # control-plane details and must not be copied into durable collection
        # events or exported POC evidence.
        redacted = re.sub(
            r"(?i)\b(?:ws|wss)://[^\s'\"<>]+",
            "[REDACTED_CDP_ENDPOINT]",
            redacted,
        )
        redacted = re.sub(
            r"(?i)(user data directory:\s*).*$",
            r"\1[REDACTED_PROFILE_PATH]",
            redacted,
        )
        redacted = re.sub(
            r"(?i)(--user-data-dir(?:=|\s+))(?:\"[^\"]*\"|'[^']*'|\S+)",
            r"\1[REDACTED_PROFILE_PATH]",
            redacted,
        )
        return redacted
