"""Profile-aware, secret-free configuration for the Douyin lead plugin."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit, urlunsplit

from hermes_constants import get_hermes_home


_ALLOWED_FIELDS = {
    "agent_profile_id",
    "collector_base_url",
    "collector_browser_path",
    "collector_checkout",
    "collector_data_dir",
    "commercial_authorization_ref",
    "commercial_use_authorized",
    "operator_profile_id",
}

_SECRET_FIELD_MARKERS = (
    "authorization",
    "cdp",
    "cookie",
    "credential",
    "password",
    "secret",
    "token",
)


def _optional_path(value: Any, field_name: str) -> Path | None:
    if value is None or value == "":
        return None
    if not isinstance(value, (str, Path)):
        raise ValueError(f"{field_name} must be a filesystem path")
    return Path(value).expanduser().resolve(strict=False)


def is_loopback_hostname(hostname: str) -> bool:
    normalized = hostname.rstrip(".").lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _collector_base_url(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError("collector_base_url must be a URL string")

    parsed = urlsplit(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("collector_base_url must use HTTP or HTTPS")
    if parsed.username or parsed.password:
        raise ValueError("collector_base_url must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("collector_base_url must not contain a query or fragment")
    if parsed.path not in {"", "/"}:
        raise ValueError("collector_base_url must be an origin without a path")
    if parsed.scheme == "http" and not is_loopback_hostname(parsed.hostname):
        raise ValueError("plain HTTP collector URLs are allowed only on loopback")
    if any(part == ".." for part in parsed.path.split("/")):
        raise ValueError("collector_base_url path must not contain parent traversal")

    path = parsed.path.rstrip("/")
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


@dataclass(frozen=True)
class DouyinLeadPaths:
    root: Path
    database: Path
    raw_root: Path
    exports_root: Path

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.raw_root.mkdir(parents=True, exist_ok=True)
        self.exports_root.mkdir(parents=True, exist_ok=True)


def resolve_douyin_lead_paths() -> DouyinLeadPaths:
    root = get_hermes_home() / "douyin-lead"
    return DouyinLeadPaths(
        root=root,
        database=root / "douyin_lead.db",
        raw_root=root / "raw",
        exports_root=root / "exports",
    )


@dataclass(frozen=True)
class DouyinLeadConfig:
    collector_base_url: str | None = None
    collector_browser_path: Path | None = None
    collector_checkout: Path | None = None
    collector_data_dir: Path | None = None
    commercial_use_authorized: bool = False
    commercial_authorization_ref: str | None = None
    operator_profile_id: str = "douyin-operator"
    agent_profile_id: str = "douyin-lead-agent"

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> "DouyinLeadConfig":
        values = dict(raw or {})
        unknown = set(values) - _ALLOWED_FIELDS
        secret_like = sorted(
            key for key in unknown if any(marker in key.lower() for marker in _SECRET_FIELD_MARKERS)
        )
        if secret_like:
            raise ValueError(
                "Douyin lead config cannot store a secret or browser credential field: "
                + ", ".join(secret_like)
            )
        if unknown:
            raise ValueError("Unknown Douyin lead config fields: " + ", ".join(sorted(unknown)))

        commercial_authorization_ref = values.get("commercial_authorization_ref")
        if commercial_authorization_ref is not None and not isinstance(commercial_authorization_ref, str):
            raise ValueError("commercial_authorization_ref must be a string")

        commercial_use_authorized = values.get("commercial_use_authorized", False)
        if not isinstance(commercial_use_authorized, bool):
            raise ValueError("commercial_use_authorized must be a boolean")
        if commercial_use_authorized and not (commercial_authorization_ref or "").strip():
            raise ValueError("commercial authorization requires a non-secret authorization reference")

        operator_profile_id = values.get("operator_profile_id", "douyin-operator")
        agent_profile_id = values.get("agent_profile_id", "douyin-lead-agent")
        for field_name, profile_id in (
            ("operator_profile_id", operator_profile_id),
            ("agent_profile_id", agent_profile_id),
        ):
            if not isinstance(profile_id, str) or not profile_id.strip():
                raise ValueError(f"{field_name} must be a non-empty string")

        return cls(
            collector_base_url=_collector_base_url(values.get("collector_base_url")),
            collector_browser_path=_optional_path(
                values.get("collector_browser_path"), "collector_browser_path"
            ),
            collector_checkout=_optional_path(values.get("collector_checkout"), "collector_checkout"),
            collector_data_dir=_optional_path(values.get("collector_data_dir"), "collector_data_dir"),
            commercial_use_authorized=commercial_use_authorized,
            commercial_authorization_ref=(commercial_authorization_ref or None),
            operator_profile_id=operator_profile_id.strip(),
            agent_profile_id=agent_profile_id.strip(),
        )

    def public_dict(self) -> dict[str, Any]:
        """Return only UI-safe readiness data, never browser or auth material."""
        return {
            "agent_profile_id": self.agent_profile_id,
            "collector_configured": bool(self.collector_base_url),
            "collector_origin": self.collector_base_url,
            "commercial_authorization_ref": self.commercial_authorization_ref,
            "commercial_use_authorized": self.commercial_use_authorized,
            "operator_profile_id": self.operator_profile_id,
            "poc_limits": {"works": 3, "comments_per_work": 20},
        }

    def storage_dict(self) -> dict[str, Any]:
        return {
            "agent_profile_id": self.agent_profile_id,
            "collector_base_url": self.collector_base_url,
            "collector_browser_path": (
                str(self.collector_browser_path) if self.collector_browser_path else None
            ),
            "collector_checkout": str(self.collector_checkout) if self.collector_checkout else None,
            "collector_data_dir": str(self.collector_data_dir) if self.collector_data_dir else None,
            "commercial_authorization_ref": self.commercial_authorization_ref,
            "commercial_use_authorized": self.commercial_use_authorized,
            "operator_profile_id": self.operator_profile_id,
        }


def load_douyin_lead_config() -> DouyinLeadConfig:
    """Read plugin config from Hermes' canonical config loader.

    The supported location is ``plugins.entries.douyin-lead.config``. An
    underscore key is accepted for older hand-written configurations.
    """
    try:
        from hermes_cli.config import load_config

        root = load_config() or {}
    except Exception:
        root = {}

    plugins = root.get("plugins") if isinstance(root, dict) else None
    entries = plugins.get("entries") if isinstance(plugins, dict) else None
    entry = None
    if isinstance(entries, dict):
        entry = entries.get("douyin-lead") or entries.get("douyin_lead")
    raw = entry.get("config") if isinstance(entry, dict) else None
    return DouyinLeadConfig.from_mapping(raw if isinstance(raw, dict) else {})


def save_douyin_lead_config(config: DouyinLeadConfig) -> None:
    """Persist only validated non-secret fields in canonical ``config.yaml``."""
    from hermes_cli.config import read_raw_config, save_config

    root = read_raw_config() or {}
    if not isinstance(root, dict):
        root = {}
    plugins = root.setdefault("plugins", {})
    if not isinstance(plugins, dict):
        raise ValueError("plugins config must be a mapping")
    entries = plugins.setdefault("entries", {})
    if not isinstance(entries, dict):
        raise ValueError("plugins.entries config must be a mapping")
    entry = entries.setdefault("douyin-lead", {})
    if not isinstance(entry, dict):
        raise ValueError("plugins.entries.douyin-lead must be a mapping")
    entry["config"] = config.storage_dict()
    save_config(root, strip_defaults=False)
