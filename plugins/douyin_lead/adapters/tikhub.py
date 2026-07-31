"""Credential-safe TikHub client for public Douyin benchmark research."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

import httpx


_API_ROOT = "https://api.tikhub.io/api/v1/douyin/app/v3"
_PAGE_SIZE = 20
# TikHub documents a comma-separated parameter, but the live endpoint currently
# returns metrics for at most two IDs. Keep batches aligned with observed output.
_STATISTICS_BATCH_SIZE = 2
_COMMENTS_PER_WORK = 100
_MAX_COMMENT_WORKS = 10


class TikHubError(RuntimeError):
    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True)
class TikHubBenchmarkData:
    account: dict[str, Any]
    comments: list[dict[str, Any]]
    works: list[dict[str, Any]]
    viral_work_ids: frozenset[str]
    works_pagination_complete: bool = True
    statistics_complete: bool = True
    comment_collection_complete: bool = True
    comment_work_ids: frozenset[str] = frozenset()


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _first_int(mapping: Mapping[str, Any], *keys: str) -> int | None:
    for key in keys:
        value = _as_int(mapping.get(key))
        if value is not None:
            return value
    return None


def _timestamp(value: Any) -> str | None:
    parsed = _as_int(value)
    if parsed is None:
        return str(value) if isinstance(value, str) and value.strip() else None
    return datetime.fromtimestamp(parsed, tz=timezone.utc).isoformat()


def _median(values: list[int]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2


def _browser_cover_url(values: Any) -> str | None:
    """Prefer a web-safe public cover over the HEIC variants returned first."""
    if not isinstance(values, list):
        return None
    urls = [value for value in values if isinstance(value, str) and value.startswith("https://")]
    for extension in (".jpeg", ".jpg", ".webp", ".png"):
        for url in urls:
            if url.split("?", 1)[0].lower().endswith(extension):
                return url
    return urls[0] if urls else None


class TikHubDouyinClient:
    """Fetches only public Douyin benchmark data; never exposes the API key."""

    def __init__(self, api_key: str | None = None, *, client: httpx.Client | None = None) -> None:
        self.api_key = (api_key if api_key is not None else os.getenv("TIKHUB_API_KEY", "")).strip()
        self._client = client

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def collect(self, sec_user_id: str) -> TikHubBenchmarkData:
        if not self.configured:
            raise TikHubError("TIKHUB_NOT_CONFIGURED", "TikHub 未配置，已改用本地采集器。")

        with self._request_client() as client:
            account = self._fetch_account(client, sec_user_id)
            works, works_pagination_complete = self._fetch_all_works(client, sec_user_id)
            statistics, statistics_complete = self._fetch_statistics(
                client, [work["platformItemId"] for work in works]
            )
            for work in works:
                metrics = statistics.get(work["platformItemId"], {})
                # The homepage response commonly returns a placeholder zero.
                play_count = _first_int(metrics, "play_count", "playCount")
                work["playCount"] = play_count if play_count and play_count > 0 else None
                for source, destination in (
                    ("digg_count", "diggCount"),
                    ("comment_count", "commentCount"),
                    ("share_count", "shareCount"),
                    ("collect_count", "collectCount"),
                ):
                    value = _first_int(metrics, source)
                    if value is not None:
                        work[destination] = value

            viral_work_ids = self._viral_work_ids(works)
            comments, comment_work_ids, comment_collection_complete = (
                self._fetch_representative_comments(client, works, viral_work_ids)
            )
        return TikHubBenchmarkData(
            account=account,
            comments=comments,
            works=works,
            viral_work_ids=frozenset(viral_work_ids),
            works_pagination_complete=works_pagination_complete,
            statistics_complete=statistics_complete,
            comment_collection_complete=comment_collection_complete,
            comment_work_ids=frozenset(comment_work_ids),
        )

    def _request_client(self):
        if self._client is not None:
            return _BorrowedClient(self._client)
        return httpx.Client(
            base_url=_API_ROOT,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=httpx.Timeout(connect=5.0, read=30.0, write=10.0, pool=10.0),
        )

    def _get(self, client: httpx.Client, path: str, params: Mapping[str, Any]) -> dict[str, Any]:
        try:
            response = client.get(path.lstrip("/"), params=params)
        except httpx.TimeoutException as exc:
            raise TikHubError("TIKHUB_TIMEOUT", "TikHub 请求超时，请重试。", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise TikHubError("TIKHUB_UNAVAILABLE", "TikHub 暂时不可用，请重试。", retryable=True) from exc
        if response.status_code == 401:
            raise TikHubError("TIKHUB_AUTH_FAILED", "TikHub 密钥无效或已失效。")
        if response.status_code == 402:
            raise TikHubError("TIKHUB_BALANCE_EXHAUSTED", "TikHub 余额不足，无法完成本次研究。")
        if response.status_code == 400:
            # TikHub can return a transient 400 with an explicit retry instruction.
            raise TikHubError("TIKHUB_UPSTREAM_RETRY", "TikHub 请求失败，请重试。", retryable=True)
        if response.status_code == 429:
            raise TikHubError("TIKHUB_RATE_LIMITED", "TikHub 请求过于频繁，请稍后重试。", retryable=True)
        if response.status_code >= 400:
            raise TikHubError("TIKHUB_UNAVAILABLE", "TikHub 未能返回公开数据。", retryable=response.status_code >= 500)
        try:
            payload = response.json()
        except ValueError as exc:
            raise TikHubError("TIKHUB_INVALID_RESPONSE", "TikHub 返回了无法解析的数据。", retryable=True) from exc
        if not isinstance(payload, Mapping):
            raise TikHubError("TIKHUB_INVALID_RESPONSE", "TikHub 返回了无效数据。", retryable=True)
        if _as_int(payload.get("code")) not in {None, 200}:
            raise TikHubError("TIKHUB_UNAVAILABLE", "TikHub 未能返回公开数据。", retryable=True)
        data = payload.get("data")
        return dict(data) if isinstance(data, Mapping) else {}

    def _retry_get(
        self, client: httpx.Client, path: str, params: Mapping[str, Any]
    ) -> dict[str, Any]:
        for attempt in range(3):
            try:
                return self._get(client, path, params)
            except TikHubError as exc:
                if not exc.retryable or attempt == 2:
                    raise
                time.sleep(0.5 * (2**attempt))
        raise AssertionError("retry loop must return or raise")  # pragma: no cover

    def _fetch_account(self, client: httpx.Client, sec_user_id: str) -> dict[str, Any]:
        data = self._retry_get(client, "/handler_user_profile", {"sec_user_id": sec_user_id})
        user = data.get("user") or data.get("user_info") or data
        user = user if isinstance(user, Mapping) else {}
        return {
            "displayName": str(user.get("nickname") or "").strip() or None,
            "followerCount": _first_int(user, "follower_count", "followerCount"),
            "followingCount": _first_int(user, "following_count", "followingCount"),
            "totalFavorited": _first_int(user, "total_favorited", "totalFavorited"),
            "awemeCount": _first_int(user, "aweme_count", "awemeCount"),
        }

    def _fetch_all_works(self, client: httpx.Client, sec_user_id: str) -> tuple[list[dict[str, Any]], bool]:
        cursor: int | str = 0
        seen_cursors: set[str] = set()
        works: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        while str(cursor) not in seen_cursors:
            seen_cursors.add(str(cursor))
            try:
                data = self._retry_get(client, "/fetch_user_post_videos", {
                    "sec_user_id": sec_user_id,
                    "max_cursor": cursor,
                    "count": _PAGE_SIZE,
                    "sort_type": 0,
                })
            except TikHubError:
                if works:
                    return works, False
                raise
            raw_works = data.get("aweme_list")
            if not isinstance(raw_works, list):
                return works, True
            for raw in raw_works:
                if not isinstance(raw, Mapping):
                    continue
                work = self._project_work(raw)
                if not work or work["platformItemId"] in seen_ids:
                    continue
                seen_ids.add(work["platformItemId"])
                works.append(work)
            if not data.get("has_more"):
                return works, True
            next_cursor = data.get("max_cursor")
            if next_cursor is None:
                return works, False
            cursor = next_cursor
        return works, False

    def _fetch_statistics(
        self, client: httpx.Client, aweme_ids: Iterable[str]
    ) -> tuple[dict[str, Mapping[str, Any]], bool]:
        statistics: dict[str, Mapping[str, Any]] = {}
        complete = True
        ids = [item for item in aweme_ids if item]
        for start in range(0, len(ids), _STATISTICS_BATCH_SIZE):
            try:
                data = self._retry_get(client, "/fetch_video_statistics", {
                    "aweme_ids": ",".join(ids[start:start + _STATISTICS_BATCH_SIZE])
                })
            except TikHubError:
                complete = False
                continue
            values = data.get("statistics_list")
            if not isinstance(values, list):
                continue
            for item in values:
                if isinstance(item, Mapping) and item.get("aweme_id"):
                    statistics[str(item["aweme_id"])] = item
        # The upstream batch endpoint can omit individual IDs. Retry those
        # records one by one before declaring their public play count missing.
        for aweme_id in (item for item in ids if item not in statistics):
            try:
                data = self._retry_get(
                    client, "/fetch_video_statistics", {"aweme_ids": aweme_id}
                )
            except TikHubError:
                complete = False
                continue
            values = data.get("statistics_list")
            if not isinstance(values, list):
                continue
            for item in values:
                if isinstance(item, Mapping) and item.get("aweme_id"):
                    statistics[str(item["aweme_id"])] = item
        return statistics, complete and len(statistics) == len(ids)

    def _fetch_representative_comments(
        self, client: httpx.Client, works: list[dict[str, Any]], viral_work_ids: set[str]
    ) -> tuple[list[dict[str, Any]], set[str], bool]:
        viral = [work for work in works if work["platformItemId"] in viral_work_ids]
        representative = sorted(
            (work for work in works if work["platformItemId"] not in viral_work_ids),
            key=lambda item: (
                -(item.get("commentCount") or 0),
                -(item.get("shareCount") or 0),
                -(item.get("playCount") or 0),
            ),
        )
        ranked = (viral + representative)[:_MAX_COMMENT_WORKS]
        comments: list[dict[str, Any]] = []
        comment_work_ids: set[str] = set()
        complete = True
        for work in ranked:
            cursor: int | str = 0
            seen_cursors: set[str] = set()
            collected_for_work = 0
            while str(cursor) not in seen_cursors and collected_for_work < _COMMENTS_PER_WORK:
                seen_cursors.add(str(cursor))
                try:
                    data = self._retry_get(client, "/fetch_video_comments", {
                        "aweme_id": work["platformItemId"], "cursor": cursor, "count": _COMMENTS_PER_WORK,
                    })
                except TikHubError:
                    complete = False
                    break
                raw_comments = data.get("comments")
                if not isinstance(raw_comments, list):
                    break
                for raw in raw_comments:
                    if not isinstance(raw, Mapping) or not raw.get("cid") or not raw.get("text"):
                        continue
                    user = raw.get("user") if isinstance(raw.get("user"), Mapping) else {}
                    comments.append({
                        "platformCommentId": str(raw["cid"]),
                        "platformItemId": work["platformItemId"],
                        "text": str(raw["text"])[:2_000],
                        "authorLabel": str(user.get("nickname") or "").strip() or None,
                        "publishedAt": _timestamp(raw.get("create_time")),
                    })
                    comment_work_ids.add(work["platformItemId"])
                    collected_for_work += 1
                    if collected_for_work >= _COMMENTS_PER_WORK:
                        break
                if not data.get("has_more"):
                    break
                next_cursor = data.get("cursor")
                if next_cursor is None:
                    break
                cursor = next_cursor
        return comments, comment_work_ids, complete

    @staticmethod
    def _project_work(raw: Mapping[str, Any]) -> dict[str, Any] | None:
        aweme_id = str(raw.get("aweme_id") or "").strip()
        if not aweme_id:
            return None
        statistics = raw.get("statistics") if isinstance(raw.get("statistics"), Mapping) else {}
        video = raw.get("video") if isinstance(raw.get("video"), Mapping) else {}
        download = video.get("download_addr") if isinstance(video.get("download_addr"), Mapping) else {}
        urls = download.get("url_list") if isinstance(download.get("url_list"), list) else []
        cover = video.get("cover") if isinstance(video.get("cover"), Mapping) else {}
        cover_urls = cover.get("url_list")
        author = raw.get("author") if isinstance(raw.get("author"), Mapping) else {}
        return {
            "platformItemId": aweme_id,
            "title": str(raw.get("desc") or "").strip() or None,
            "url": f"https://www.douyin.com/video/{aweme_id}",
            "publishedAt": _timestamp(raw.get("create_time")),
            "authorLabel": str(author.get("nickname") or "").strip() or None,
            "diggCount": _first_int(statistics, "digg_count"),
            "commentCount": _first_int(statistics, "comment_count"),
            "shareCount": _first_int(statistics, "share_count", "forward_count"),
            "collectCount": _first_int(statistics, "collect_count"),
            "playCount": None,
            "coverUrl": _browser_cover_url(cover_urls),
            "downloadUrl": str(urls[0]) if urls and isinstance(urls[0], str) else None,
        }

    @staticmethod
    def _viral_work_ids(works: list[dict[str, Any]]) -> set[str]:
        plays = [item["playCount"] for item in works if isinstance(item.get("playCount"), int) and item["playCount"] > 0]
        if not plays:
            return set()
        sorted_plays = sorted(plays)
        percentile_index = max(0, (len(sorted_plays) * 9 + 9) // 10 - 1)
        threshold = max(sorted_plays[percentile_index], int((_median(plays) or 0) * 3))
        return {item["platformItemId"] for item in works if (item.get("playCount") or 0) >= threshold}


class _BorrowedClient:
    def __init__(self, client: httpx.Client) -> None:
        self.client = client

    def __enter__(self) -> httpx.Client:
        return self.client

    def __exit__(self, *_args: object) -> None:
        return None
