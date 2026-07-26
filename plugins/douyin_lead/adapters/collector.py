"""Stable collector contract that isolates Hermes from MediaCrawler changes."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal, Mapping, Protocol, runtime_checkable


CollectorRunState = Literal["queued", "running", "completed", "failed", "stopped"]


@dataclass(frozen=True)
class CollectionSpec:
    keywords: tuple[str, ...]
    works_limit: int
    comments_per_work: int
    poc: bool
    mode: Literal["search", "detail", "creator"] = "search"
    specified_ids: tuple[str, ...] = ()
    creator_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.mode == "search" and (
            not self.keywords or any(not keyword.strip() for keyword in self.keywords)
        ):
            raise ValueError("search mode requires at least one non-empty keyword")
        if self.mode == "detail" and (
            not self.specified_ids
            or any(not specified_id.strip() for specified_id in self.specified_ids)
        ):
            raise ValueError("detail mode requires at least one non-empty specified id")
        if self.mode == "creator" and (
            not self.creator_ids
            or any(not creator_id.strip() for creator_id in self.creator_ids)
        ):
            raise ValueError("creator mode requires at least one non-empty creator id")
        if self.works_limit < 1 or self.comments_per_work < 1:
            raise ValueError("collection limits must be positive")


@dataclass(frozen=True)
class CollectorHealth:
    ready: bool
    message: str
    version: str | None = None


@dataclass(frozen=True)
class ExternalRun:
    id: str
    state: CollectorRunState
    started_at: str


@dataclass(frozen=True)
class ExternalRunStatus:
    id: str
    state: CollectorRunState
    started_at: str | None
    ended_at: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class CollectorLogEntry:
    id: int
    timestamp: str
    level: Literal["info", "warning", "error", "success", "debug"]
    message: str


@dataclass(frozen=True)
class LogPage:
    entries: tuple[CollectorLogEntry, ...]
    next_cursor: str | None


@dataclass(frozen=True)
class RawContentItem:
    platform_item_id: str
    url: str
    author_id: str | None
    author_label: str | None
    title: str | None
    published_at: int | str | None
    source_keyword: str | None
    source_metadata: Mapping[str, Any] = field(default_factory=dict)
    record_type: Literal["content"] = "content"


@dataclass(frozen=True)
class RawComment:
    platform_comment_id: str
    platform_item_id: str
    author_id: str | None
    author_label: str | None
    text: str
    published_at: int | str | None
    parent_comment_id: str | None
    author_id_kind: str | None = None
    author_visible_id: str | None = None
    author_profile_url: str | None = None
    like_count: int | None = None
    source_metadata: Mapping[str, Any] = field(default_factory=dict)
    record_type: Literal["comment"] = "comment"


@dataclass(frozen=True)
class RawCreator:
    """Public aggregate creator data emitted by the reviewed sidecar patch.

    ``author_id`` is an anonymized hash used only to bind this record to the
    collected works. Raw platform IDs and private profile fields never enter
    the collector contract.
    """

    author_id: str
    display_name: str | None
    follower_count: int | None
    following_count: int | None
    total_favorited: int | None
    aweme_count: int | None
    record_type: Literal["creator"] = "creator"


RawRecord = RawContentItem | RawComment | RawCreator

_PRIVATE_METADATA_KEYS = frozenset(
    {
        "avatar",
        "email",
        "gender",
        "ip_location",
        "mobile",
        "phone",
        "sec_uid",
        "short_user_id",
        "signature",
        "uid",
        "unique_id",
        "user_id",
    }
)


def _bounded_metadata(raw: Mapping[str, Any], known: set[str]) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    for key in sorted(raw):
        if key in known or key in _PRIVATE_METADATA_KEYS or len(metadata) >= 32:
            continue
        value = raw[key]
        if value is None or isinstance(value, (bool, int, float, str)):
            metadata[key] = value if not isinstance(value, str) else value[:2_000]
    return metadata


def raw_record_from_mapping(raw: Mapping[str, Any]) -> RawRecord:
    record_type = raw.get("record_type")
    if record_type == "creator":
        author_id = str(raw.get("creator_hash") or "").strip()
        if not author_id:
            raise ValueError("creator record requires an anonymized creator hash")
        return RawCreator(
            author_id=author_id,
            display_name=_optional_string(raw.get("nickname")),
            follower_count=_optional_int(raw.get("follower_count")),
            following_count=_optional_int(raw.get("following_count")),
            total_favorited=_optional_int(raw.get("total_favorited")),
            aweme_count=_optional_int(raw.get("aweme_count")),
        )
    if record_type == "content" or (record_type is None and raw.get("aweme_url")):
        known = {
            "record_type",
            "aweme_id",
            "aweme_url",
            "creator_hash",
            "nickname",
            "title",
            "desc",
            "create_time",
            "source_keyword",
        }
        platform_item_id = str(raw.get("aweme_id") or "").strip()
        url = str(raw.get("aweme_url") or "").strip()
        if not platform_item_id or not url:
            raise ValueError("content record requires aweme_id and aweme_url")
        return RawContentItem(
            platform_item_id=platform_item_id,
            url=url,
            author_id=_optional_string(raw.get("creator_hash")),
            author_label=_optional_string(raw.get("nickname")),
            title=_optional_string(raw.get("title") or raw.get("desc")),
            published_at=raw.get("create_time"),
            source_keyword=_optional_string(raw.get("source_keyword")),
            source_metadata=_bounded_metadata(raw, known),
        )
    if record_type == "comment" or (record_type is None and raw.get("comment_id")):
        known = {
            "record_type",
            "comment_id",
            "aweme_id",
            "creator_hash",
            "nickname",
            "content",
            "create_time",
            "parent_comment_id",
            "platform_user_id",
            "platform_user_id_kind",
            "visible_douyin_id",
            "profile_url",
            "like_count",
        }
        platform_comment_id = str(raw.get("comment_id") or "").strip()
        platform_item_id = str(raw.get("aweme_id") or "").strip()
        text = str(raw.get("content") or "").strip()
        if not platform_comment_id or not platform_item_id or not text:
            raise ValueError("comment record requires comment_id, aweme_id, and content")
        return RawComment(
            platform_comment_id=platform_comment_id,
            platform_item_id=platform_item_id,
            author_id=_optional_string(
                raw.get("platform_user_id") or raw.get("creator_hash")
            ),
            author_label=_optional_string(raw.get("nickname")),
            text=text,
            published_at=raw.get("create_time"),
            parent_comment_id=_optional_string(raw.get("parent_comment_id")),
            author_id_kind=(
                _optional_string(raw.get("platform_user_id_kind"))
                or ("anonymous_hash" if raw.get("creator_hash") else None)
            ),
            author_visible_id=_optional_string(raw.get("visible_douyin_id")),
            author_profile_url=_optional_string(raw.get("profile_url")),
            like_count=_optional_int(raw.get("like_count")),
            source_metadata=_bounded_metadata(raw, known),
        )
    raise ValueError("unknown collector record type")


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None


def _optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    normalized = str(value).strip()
    if not normalized or not re.fullmatch(r"-?\d+", normalized):
        return None
    return int(normalized)


@runtime_checkable
class CollectorAdapter(Protocol):
    def health(self) -> CollectorHealth: ...

    def start(self, spec: CollectionSpec) -> ExternalRun: ...

    def status(self, external_run_id: str) -> ExternalRunStatus: ...

    def logs(self, external_run_id: str, cursor: str | None) -> LogPage: ...

    def stop(self, external_run_id: str) -> None: ...

    def iter_records(self, external_run_id: str) -> Iterable[RawRecord]: ...
