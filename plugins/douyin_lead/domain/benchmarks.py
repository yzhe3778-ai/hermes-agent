"""Public benchmark-account helpers for single-account research."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping
from urllib.parse import urlparse, urlunparse


_DOUYIN_HOSTS = {
    "douyin.com",
    "www.douyin.com",
    "v.douyin.com",
    "iesdouyin.com",
    "www.iesdouyin.com",
}

_PROFILE_PATH = re.compile(
    r"^/(?:user/|share/user/)?(?P<account>[A-Za-z0-9._-]+)/?$"
)


class BenchmarkValidationError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PublicBenchmarkTarget:
    profile_url: str
    platform_account_id: str | None
    display_name_hint: str | None = None


def canonical_public_douyin_profile_url(value: str) -> PublicBenchmarkTarget:
    raw = (value or "").strip()
    if not raw:
        raise BenchmarkValidationError("INVALID_REQUEST", "请输入公开主页链接。")
    try:
        parsed = urlparse(raw)
    except Exception as exc:  # pragma: no cover - urllib edge cases
        raise BenchmarkValidationError(
            "BENCHMARK_NOT_PUBLIC", "对标账号链接无效。"
        ) from exc

    if parsed.scheme != "https":
        raise BenchmarkValidationError(
            "BENCHMARK_NOT_PUBLIC", "对标账号只接受公开 HTTPS 主页。"
        )
    if parsed.username or parsed.password:
        raise BenchmarkValidationError(
            "BENCHMARK_NOT_PUBLIC", "对标账号链接不能包含凭据。"
        )
    host = (parsed.hostname or "").lower()
    if host not in _DOUYIN_HOSTS:
        raise BenchmarkValidationError(
            "BENCHMARK_NOT_PUBLIC", "对标账号只接受抖音公开主页。"
        )
    if parsed.query or parsed.fragment:
        # Keep the public profile identity stable and free of tracking params.
        parsed = parsed._replace(query="", fragment="")

    path = parsed.path or "/"
    if host == "v.douyin.com":
        token = path.strip("/")
        if not token or "/" in token:
            raise BenchmarkValidationError(
                "BENCHMARK_NOT_PUBLIC", "短链主页缺少有效账号标识。"
            )
        profile_url = urlunparse(
            ("https", "v.douyin.com", f"/{token}", "", "", "")
        )
        return PublicBenchmarkTarget(
            profile_url=profile_url,
            platform_account_id=token,
            display_name_hint=None,
        )

    match = _PROFILE_PATH.fullmatch(path)
    if not match:
        raise BenchmarkValidationError(
            "BENCHMARK_NOT_PUBLIC",
            "请输入公开账号主页，例如 https://www.douyin.com/user/<id>。",
        )
    account = match.group("account")
    # Reject obvious non-profile paths.
    if account.lower() in {"video", "note", "search", "discover", "live", "hot"}:
        raise BenchmarkValidationError(
            "BENCHMARK_NOT_PUBLIC", "链接看起来不是公开账号主页。"
        )
    profile_url = f"https://www.douyin.com/user/{account}"
    return PublicBenchmarkTarget(
        profile_url=profile_url,
        platform_account_id=account,
        display_name_hint=None,
    )


def collector_supports_public_creator_research(
    *,
    collector_modes: set[str] | None = None,
    capability_flags: Mapping[str, Any] | None = None,
) -> tuple[bool, str | None, str]:
    """Return (supported, capability_code, message).

    The Hermes MediaCrawler adapter now exposes a reviewed creator mode that
    maps to the upstream ``creator`` crawler type. Public benchmark research
    is supported; the adapter enforces single-account and POC limits.
    """
    flags = dict(capability_flags or {})
    modes = set(collector_modes or {"search", "detail", "creator"})
    if flags.get("publicCreatorResearch") is False:
        return (
            False,
            "BENCHMARK_UNSUPPORTED",
            "采集器当前配置已禁用公开创作者研究。",
        )
    if "creator" in modes or "profile" in modes:
        return True, "BENCHMARK_CREATOR_READY", "采集器支持公开创作者研究。"
    return (
        False,
        "BENCHMARK_UNSUPPORTED",
        "当前 MediaCrawler 适配器尚未启用 creator 模式。",
    )


def empty_public_metrics() -> dict[str, None]:
    return {
        "followerCount": None,
        "followingCount": None,
        "totalFavorited": None,
        "awemeCount": None,
    }


# Whitelisted public creator fields. Private attributes (gender, avatar,
# signature, IP location, phone, contact info) are never projected.
_PUBLIC_CREATOR_FIELD_MAP = {
    "follower_count": "followerCount",
    "following_count": "followingCount",
    "total_favorited": "totalFavorited",
    "aweme_count": "awemeCount",
    "nickname": "displayName",
}

_FORBIDDEN_CREATOR_FIELDS = frozenset({
    "gender", "avatar", "desc", "signature", "ip_location",
    "phone", "mobile", "email", "wechat", "address",
    "uid", "sec_uid", "short_id",
})


def project_public_creator_info(raw_creator: Mapping[str, Any] | None) -> dict[str, Any]:
    """Project only whitelisted public fields from a raw creator dict.

    Missing metrics stay ``None``. Never returns private attributes.
    """
    if not raw_creator or not isinstance(raw_creator, Mapping):
        return {"displayName": None, **empty_public_metrics()}

    user_info = raw_creator.get("user") if isinstance(raw_creator.get("user"), Mapping) else raw_creator
    projected: dict[str, Any] = {"displayName": None, **empty_public_metrics()}

    for src_key, dst_key in _PUBLIC_CREATOR_FIELD_MAP.items():
        value = user_info.get(src_key)
        if value is None:
            continue
        if dst_key == "displayName":
            projected[dst_key] = str(value)[:240]
        elif isinstance(value, (int, float)):
            projected[dst_key] = int(value)
        elif isinstance(value, str) and value.strip().isdigit():
            projected[dst_key] = int(value.strip())

    return projected


def project_public_item_metrics(raw_item: Mapping[str, Any] | None) -> dict[str, Any]:
    """Project only whitelisted public interaction metrics from a raw aweme."""
    if not raw_item or not isinstance(raw_item, Mapping):
        return {
            "diggCount": None,
            "commentCount": None,
            "shareCount": None,
            "collectCount": None,
        }

    stats = raw_item.get("statistics") or raw_item.get("interact_info") or raw_item
    if not isinstance(stats, Mapping):
        stats = {}

    def _int(value: Any) -> int | None:
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str) and value.strip().isdigit():
            return int(value.strip())
        return None

    def _first(*values: Any) -> Any:
        return next((value for value in values if value is not None), None)

    return {
        "diggCount": _int(_first(stats.get("digg_count"), stats.get("liked_count"))),
        "commentCount": _int(stats.get("comment_count")),
        "shareCount": _int(stats.get("share_count")),
        "collectCount": _int(
            _first(stats.get("collect_count"), stats.get("collected_count"))
        ),
    }


def benchmark_data_completeness(
    *,
    account_metrics: Mapping[str, Any],
    works: list[Mapping[str, Any]],
) -> dict[str, Any]:
    """Describe whether a bounded public snapshot contains its expected fields."""
    account_fields = (
        "followerCount",
        "followingCount",
        "totalFavorited",
        "awemeCount",
    )
    work_fields = ("diggCount", "commentCount", "shareCount", "collectCount")
    missing_fields = [
        f"account.{field}"
        for field in account_fields
        if account_metrics.get(field) is None
    ]
    for index, work in enumerate(works):
        missing_fields.extend(
            f"works[{index}].{field}"
            for field in work_fields
            if work.get(field) is None
        )

    expected = len(account_fields) + len(works) * len(work_fields)
    available = expected - len(missing_fields)
    complete = bool(works) and not missing_fields
    return {
        "accountMetricsAvailable": sum(
            account_metrics.get(field) is not None for field in account_fields
        ),
        "accountMetricsExpected": len(account_fields),
        "complete": complete,
        "completenessRate": round(available / expected, 4) if expected else 0.0,
        "missingFieldCount": len(missing_fields),
        "missingFields": missing_fields,
        "workMetricsAvailable": sum(
            work.get(field) is not None for work in works for field in work_fields
        ),
        "workMetricsExpected": len(works) * len(work_fields),
    }


def draft_summary_from_public_evidence(
    *,
    display_name: str | None,
    profile_url: str,
    works: list[dict[str, Any]],
    comments: list[dict[str, Any]],
    capability_code: str | None,
) -> dict[str, Any]:
    """Bounded local summary draft. Never invent private attributes."""
    themes: list[str] = []
    for work in works[:8]:
        title = str(work.get("title") or "").strip()
        if title and title not in themes:
            themes.append(title)
    demand_snippets: list[str] = []
    for comment in comments[:8]:
        text = str(comment.get("text") or "").strip()
        if text and text not in demand_snippets:
            demand_snippets.append(text[:120])

    if capability_code == "BENCHMARK_UNSUPPORTED":
        narrative = (
            f"已登记公开账号 {display_name or profile_url}，但当前采集适配器不支持创作者主页研究。"
            "在能力接入前，不会生成虚构的账号风格或受众结论。"
        )
        confidence = 0.0
    elif not works and not comments:
        narrative = (
            f"公开账号 {display_name or profile_url} 已保存，但本次没有可比较的公开作品/评论证据。"
        )
        confidence = 0.15
    else:
        narrative = (
            f"基于 {len(works)} 条公开作品和 {len(comments)} 条公开评论整理的研究摘要草稿；"
            "账号风格与受众需求均为推断，需回到证据确认。"
        )
        confidence = min(0.75, 0.25 + 0.05 * len(works) + 0.03 * len(comments))

    return {
        "confidence": confidence,
        "displayName": display_name,
        "evidenceCount": {"comments": len(comments), "works": len(works)},
        "inferredAudienceNeeds": demand_snippets[:5],
        "inferredThemes": themes[:5],
        "kind": "research_summary_draft",
        "narrative": narrative,
        "profileUrl": profile_url,
        "warnings": [
            "推断字段不是事实标签",
            "缺失公开指标保持 null",
            "不包含手机号、私信或跨站身份",
        ],
    }
