"""Canonical target and approval bindings for one external reply action."""

from __future__ import annotations

import hashlib
import hmac
import json
import unicodedata
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit, urlunsplit


@dataclass(frozen=True)
class ReplyTargetBinding:
    action_id: str
    author_id: str | None
    comment_id: str
    comment_text_sha256: str
    reply_sha256: str
    run_id: str
    target_url: str
    task_id: str


def normalize_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value or "").split())


def text_sha256(value: str) -> str:
    return hashlib.sha256(normalize_text(value).encode("utf-8")).hexdigest()


def normalize_target_url(value: str) -> str:
    raw = str(value or "").strip()
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("reply target URL is invalid") from exc
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or host not in {"www.douyin.com", "live.douyin.com"}
        or port not in {None, 443}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not parsed.path.strip("/")
    ):
        raise ValueError("reply target must be a canonical HTTPS Douyin URL")
    path = "/" + parsed.path.strip("/")
    return urlunsplit(("https", host, path, "", ""))


def _canonical_payload(binding: ReplyTargetBinding) -> dict[str, str]:
    payload = {key: str(value or "") for key, value in asdict(binding).items()}
    payload["target_url"] = normalize_target_url(binding.target_url)
    return payload


def _digest(payload: dict[str, str]) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_target_fingerprint(binding: ReplyTargetBinding) -> str:
    payload = _canonical_payload(binding)
    return _digest({
        "author_id": payload["author_id"],
        "comment_id": payload["comment_id"],
        "comment_text_sha256": payload["comment_text_sha256"],
        "target_url": payload["target_url"],
    })


def build_idempotency_key(
    binding: ReplyTargetBinding,
    *,
    expires_at: str,
) -> str:
    return _digest({**_canonical_payload(binding), "expires_at": str(expires_at)})


def constant_time_equal(left: str | None, right: str | None) -> bool:
    return hmac.compare_digest(str(left or ""), str(right or ""))
