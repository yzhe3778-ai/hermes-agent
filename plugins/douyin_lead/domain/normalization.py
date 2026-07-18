"""Deterministic normalization for bounded MediaCrawler records."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from plugins.douyin_lead.adapters.collector import RawComment, RawContentItem


_HORIZONTAL_SPACE = re.compile(r"[^\S\r\n]+")
_BLANK_LINES = re.compile(r"\n(?:[ \t]*\n)+")
_CONTROL_CHARACTER = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class NormalizationError(ValueError):
    code = "INVALID_RECORD"


@dataclass(frozen=True)
class NormalizedContentItem:
    platform_item_id: str
    url: str
    author_id: str | None
    author_label: str | None
    title: str | None
    published_at: str | None


@dataclass(frozen=True)
class NormalizedComment:
    platform_comment_id: str | None
    platform_item_id: str
    author_id: str | None
    author_label: str | None
    text: str
    published_at: str | None
    canonical_hash: str


def normalize_text(value: str, *, max_length: int = 4_000) -> str:
    if not isinstance(value, str):
        raise NormalizationError("text must be a string")
    normalized = (
        unicodedata.normalize("NFC", value).replace("\r\n", "\n").replace("\r", "\n")
    )
    normalized = _CONTROL_CHARACTER.sub("", normalized)
    normalized = _HORIZONTAL_SPACE.sub(" ", normalized)
    normalized = "\n".join(line.strip() for line in normalized.split("\n"))
    normalized = _BLANK_LINES.sub("\n", normalized).strip()
    if not normalized:
        raise NormalizationError("text is empty after normalization")
    if len(normalized) > max_length:
        raise NormalizationError("text exceeds the accepted length")
    return normalized


def _identifier(
    value: Any, *, field: str, required: bool, max_length: int = 256
) -> str | None:
    if value is None:
        if required:
            raise NormalizationError(f"{field} is required")
        return None
    normalized = unicodedata.normalize("NFC", str(value)).strip()
    if not normalized:
        if required:
            raise NormalizationError(f"{field} is required")
        return None
    if len(normalized) > max_length or _CONTROL_CHARACTER.search(normalized):
        raise NormalizationError(f"{field} is invalid")
    return normalized


def _timestamp(value: Any) -> str | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)) or (
            isinstance(value, str) and value.strip().isdigit()
        ):
            timestamp = float(value)
            parsed = datetime.fromtimestamp(timestamp, tz=timezone.utc)
        elif isinstance(value, str):
            candidate = value.strip()
            if len(candidate) > 64:
                raise ValueError
            parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            parsed = parsed.astimezone(timezone.utc)
        else:
            raise ValueError
    except (OverflowError, OSError, TypeError, ValueError) as exc:
        raise NormalizationError("published_at is invalid") from exc
    return parsed.isoformat()


def _douyin_video_url(value: str, platform_item_id: str) -> str:
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except (AttributeError, ValueError) as exc:
        raise NormalizationError("content URL is invalid") from exc
    host = (parsed.hostname or "").rstrip(".").lower()
    if (
        parsed.scheme not in {"http", "https"}
        or not host
        or (host != "douyin.com" and not host.endswith(".douyin.com"))
        or parsed.username
        or parsed.password
    ):
        raise NormalizationError("content URL is not a credential-free Douyin URL")
    if not parsed.path.startswith("/video/"):
        raise NormalizationError("content URL is not a Douyin video URL")
    path_id = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    if path_id != platform_item_id:
        raise NormalizationError("content URL does not match platform_item_id")
    host_with_port = f"{host}:{port}" if port is not None else host
    return urlunsplit(("https", host_with_port, parsed.path.rstrip("/"), "", ""))


def normalize_content_item(record: RawContentItem) -> NormalizedContentItem:
    platform_item_id = _identifier(
        record.platform_item_id, field="platform_item_id", required=True
    )
    assert platform_item_id is not None
    title = normalize_text(record.title, max_length=4_000) if record.title else None
    return NormalizedContentItem(
        platform_item_id=platform_item_id,
        url=_douyin_video_url(record.url, platform_item_id),
        author_id=_identifier(record.author_id, field="author_id", required=False),
        author_label=_identifier(
            record.author_label, field="author_label", required=False, max_length=240
        ),
        title=title,
        published_at=_timestamp(record.published_at),
    )


def _comment_hash_parts(record: RawComment) -> tuple[str, ...]:
    platform_comment_id = _identifier(
        record.platform_comment_id,
        field="platform_comment_id",
        required=False,
    )
    if platform_comment_id:
        return ("douyin-comment-v1", "platform-id", platform_comment_id)
    platform_item_id = _identifier(
        record.platform_item_id, field="platform_item_id", required=True
    )
    author_id = (
        _identifier(record.author_id, field="author_id", required=False) or "anonymous"
    )
    text = normalize_text(record.text)
    published_at = _timestamp(record.published_at) or "unknown-time"
    assert platform_item_id is not None
    return (
        "douyin-comment-v1",
        "fallback",
        platform_item_id,
        author_id,
        published_at,
        text,
    )


def canonical_comment_hash(record: RawComment) -> str:
    material = "\x1f".join(_comment_hash_parts(record)).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def normalize_comment(record: RawComment) -> NormalizedComment:
    platform_item_id = _identifier(
        record.platform_item_id, field="platform_item_id", required=True
    )
    assert platform_item_id is not None
    return NormalizedComment(
        platform_comment_id=_identifier(
            record.platform_comment_id,
            field="platform_comment_id",
            required=False,
        ),
        platform_item_id=platform_item_id,
        author_id=_identifier(record.author_id, field="author_id", required=False),
        author_label=_identifier(
            record.author_label, field="author_label", required=False, max_length=240
        ),
        text=normalize_text(record.text),
        published_at=_timestamp(record.published_at),
        canonical_hash=canonical_comment_hash(record),
    )
