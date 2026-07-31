from __future__ import annotations

import json

import httpx
import pytest

from plugins.douyin_lead.adapters.tikhub import TikHubDouyinClient, TikHubError


def _response(request: httpx.Request, data: dict, *, status_code: int = 200) -> httpx.Response:
    return httpx.Response(status_code, json={"code": status_code, "data": data}, request=request)


def test_collects_all_pages_backfills_play_count_and_selects_viral_comments() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        assert request.url.path.startswith("/api/v1/douyin/app/v3/")
        query = dict(request.url.params)
        if request.url.path.endswith("handler_user_profile"):
            return _response(request, {"user": {"nickname": "示例账号", "aweme_count": 3, "follower_count": 10}})
        if request.url.path.endswith("fetch_user_post_videos"):
            if query["max_cursor"] == "0":
                return _response(request, {
                    "aweme_list": [_work("1", 10), _work("2", 20)], "has_more": 1, "max_cursor": 20,
                })
            return _response(request, {"aweme_list": [_work("3", 30)], "has_more": 0, "max_cursor": 40})
        if request.url.path.endswith("fetch_video_statistics"):
            if query["aweme_ids"] == "3":
                return _response(request, {"statistics_list": [{"aweme_id": "3", "play_count": 1000}]})
            return _response(request, {"statistics_list": [
                {"aweme_id": "1", "play_count": 100},
                {"aweme_id": "2", "play_count": 200},
            ]})
        if request.url.path.endswith("fetch_video_comments"):
            assert query["aweme_id"] in {"1", "2", "3"}
            return _response(request, {"comments": [{"cid": "c-1", "text": "想看更多", "create_time": 1, "user": {"nickname": "观众"}}], "has_more": 0})
        raise AssertionError(request.url)

    client = httpx.Client(base_url="https://api.tikhub.io/api/v1/douyin/app/v3", transport=httpx.MockTransport(handler))
    result = TikHubDouyinClient("test-key", client=client).collect("sec-user")

    assert [work["platformItemId"] for work in result.works] == ["1", "2", "3"]
    assert [work["playCount"] for work in result.works] == [100, 200, 1000]
    assert result.viral_work_ids == {"3"}
    assert result.works_pagination_complete is True
    assert {
        "platformCommentId": "c-1", "platformItemId": "3", "text": "想看更多",
        "authorLabel": "观众", "publishedAt": "1970-01-01T00:00:01+00:00",
    } in result.comments
    assert result.comment_work_ids == {"1", "2", "3"}
    assert result.comment_collection_complete is True
    assert calls.count("/api/v1/douyin/app/v3/fetch_user_post_videos") == 2


def test_zero_homepage_play_count_is_not_used_as_a_real_metric() -> None:
    client = TikHubDouyinClient("test-key")
    work = client._project_work(_work("1", 0))
    assert work is not None
    assert work["playCount"] is None


def test_prefers_browser_safe_cover_over_heic_variants() -> None:
    work = TikHubDouyinClient("test-key")._project_work({
        **_work("1", 0),
        "video": {
            "cover": {
                "url_list": [
                    "https://cover.example/first.heic?signature=one",
                    "https://cover.example/second.heic?signature=two",
                    "https://cover.example/preview.jpeg?signature=three",
                ]
            },
            "download_addr": {"url_list": ["https://download.example/1"]},
        },
    })

    assert work is not None
    assert work["coverUrl"] == "https://cover.example/preview.jpeg?signature=three"


def test_comment_failure_keeps_work_data_and_marks_comment_coverage_partial() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("handler_user_profile"):
            return _response(request, {"user": {"aweme_count": 1}})
        if request.url.path.endswith("fetch_user_post_videos"):
            return _response(request, {"aweme_list": [_work("1", 1)], "has_more": 0})
        if request.url.path.endswith("fetch_video_statistics"):
            return _response(request, {"statistics_list": [{"aweme_id": "1", "play_count": 100}]})
        if request.url.path.endswith("fetch_video_comments"):
            return httpx.Response(429, request=request)
        raise AssertionError(request.url)

    client = httpx.Client(base_url="https://api.tikhub.io/api/v1/douyin/app/v3", transport=httpx.MockTransport(handler))
    result = TikHubDouyinClient("test-key", client=client).collect("sec-user")

    assert result.works[0]["platformItemId"] == "1"
    assert result.comments == []
    assert result.comment_collection_complete is False


@pytest.mark.parametrize(
    ("status_code", "code", "retryable"),
    [
        (400, "TIKHUB_UPSTREAM_RETRY", True),
        (401, "TIKHUB_AUTH_FAILED", False),
        (429, "TIKHUB_RATE_LIMITED", True),
    ],
)
def test_errors_do_not_leak_credentials(status_code: int, code: str, retryable: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text=json.dumps({"detail": "untrusted response"}), request=request)

    client = httpx.Client(base_url="https://api.tikhub.io/api/v1/douyin/app/v3", transport=httpx.MockTransport(handler))
    with pytest.raises(TikHubError) as exc:
        TikHubDouyinClient("top-secret", client=client).collect("sec-user")
    assert exc.value.code == code
    assert exc.value.retryable is retryable
    assert "top-secret" not in str(exc.value)


def _work(aweme_id: str, play_count: int) -> dict:
    return {
        "aweme_id": aweme_id,
        "desc": f"作品 {aweme_id}",
        "create_time": 1,
        "statistics": {"digg_count": 1, "comment_count": 2, "share_count": 3, "collect_count": 4, "play_count": play_count},
        "video": {"download_addr": {"url_list": [f"https://download.example/{aweme_id}"]}},
    }
