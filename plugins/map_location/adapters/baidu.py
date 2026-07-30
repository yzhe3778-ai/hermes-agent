"""Bounded Baidu Maps Web API adapter.

The adapter never exposes the AK, upstream URL, or unbounded response bodies.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx


GEOCODING_URL = "https://api.map.baidu.com/geocoding/v3/"
PLACE_SEARCH_URL = "https://api.map.baidu.com/place/v2/search"


@dataclass(frozen=True)
class BaiduMapsError(Exception):
    code: str
    message: str
    retryable: bool
    status: int

    def __str__(self) -> str:
        return self.message


class BaiduMapsClient:
    def __init__(
        self,
        api_key: str,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout_seconds: float = 12.0,
    ) -> None:
        self._api_key = api_key
        self._transport = transport
        self._timeout = httpx.Timeout(timeout_seconds)

    def _get(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            with httpx.Client(
                timeout=self._timeout,
                transport=self._transport,
                headers={"Accept": "application/json"},
            ) as client:
                response = client.get(url, params={**params, "ak": self._api_key})
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise BaiduMapsError(
                "MAP_PROVIDER_TIMEOUT",
                "百度地图请求超时，请稍后重试。",
                True,
                504,
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise BaiduMapsError(
                "MAP_PROVIDER_UNAVAILABLE",
                "百度地图服务暂时不可用。",
                True,
                502,
            ) from exc

        if not isinstance(payload, dict):
            raise BaiduMapsError(
                "MAP_PROVIDER_INVALID_RESPONSE",
                "百度地图返回了无法识别的数据。",
                True,
                502,
            )

        status = int(payload.get("status", -1))
        if status == 0:
            return payload

        error_map = {
            2: ("MAP_PROVIDER_INVALID_REQUEST", "地图查询参数不完整。", False, 422),
            3: ("MAP_PROVIDER_PERMISSION", "百度地图权限校验失败。", False, 403),
            4: ("MAP_PROVIDER_QUOTA", "百度地图当日调用配额已用完。", True, 429),
            5: ("MAP_PROVIDER_AUTH", "百度地图密钥无效。", False, 403),
            101: ("MAP_PROVIDER_AUTH", "百度地图密钥未配置。", False, 403),
            102: ("MAP_PROVIDER_PERMISSION", "百度地图白名单校验失败。", False, 403),
            210: (
                "MAP_PROVIDER_PERMISSION",
                "百度地图 IP 白名单校验失败。",
                False,
                403,
            ),
            240: (
                "MAP_PROVIDER_DISABLED",
                "当前百度地图应用未开通所需服务。",
                False,
                403,
            ),
            302: ("MAP_PROVIDER_QUOTA", "百度地图当日调用配额已用完。", True, 429),
            401: (
                "MAP_PROVIDER_CONCURRENCY",
                "百度地图并发配额已达到上限。",
                True,
                429,
            ),
        }
        code, message, retryable, http_status = error_map.get(
            status,
            ("MAP_PROVIDER_ERROR", "百度地图未能完成本次查询。", True, 502),
        )
        raise BaiduMapsError(code, message, retryable, http_status)

    def geocode(self, address: str, city: str | None) -> dict[str, Any]:
        params: dict[str, Any] = {
            "address": address,
            "output": "json",
            "extension_analys_level": "1",
            "extension_poi_infos": "true",
        }
        if city:
            params["city"] = city
        return self._get(GEOCODING_URL, params)

    def search_nearby(
        self,
        *,
        latitude: float,
        longitude: float,
        query: str,
        radius: int,
    ) -> dict[str, Any]:
        return self._get(
            PLACE_SEARCH_URL,
            {
                "query": query,
                "location": f"{latitude},{longitude}",
                "radius": radius,
                "radius_limit": "true",
                "scope": 2,
                "page_size": 20,
                "page_num": 0,
                "output": "json",
            },
        )
