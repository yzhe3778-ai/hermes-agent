"""Narrow authenticated proxy for Baidu JavaScript API assets."""

from __future__ import annotations

import re
from urllib.parse import urlencode

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse, Response

from hermes_cli.config import get_env_value_prefer_dotenv


BAIDU_JSAPI_ORIGIN = "https://api.map.baidu.com"
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
PROXY_TIMEOUT_SECONDS = 15.0
_SAFE_PATH = re.compile(r"^[A-Za-z0-9._~!$&'()+,;=:@/-]{1,512}$")
_SAFE_CONTENT_TYPES = (
    "application/javascript",
    "application/json",
    "application/octet-stream",
    "font/",
    "image/",
    "text/css",
    "text/javascript",
    "text/plain",
)


def validate_proxy_path(path: str) -> bool:
    if not _SAFE_PATH.fullmatch(path) or "\\" in path or "//" in path:
        return False
    return all(segment not in {".", ".."} for segment in path.split("/"))


def normalize_proxy_path(path: str) -> str | None:
    """Normalize the one extra leading slash emitted by Baidu JSAPI assets."""
    normalized = path[1:] if path.startswith("/") else path
    if (
        not normalized
        or normalized.startswith("/")
        or not validate_proxy_path(normalized)
    ):
        return None
    return normalized


def build_baidu_proxy_service_host(base_url: str) -> str:
    """Return the header value Baidu extends with `/getscript` and asset paths."""
    return f"{base_url.rstrip('/')}/api/plugins/map-location/_BMapService"


async def proxy_baidu_jsapi(request: Request, path: str) -> Response:
    normalized_path = normalize_proxy_path(path)
    if (
        request.method not in {"GET", "HEAD"}
        or normalized_path is None
        or len(str(request.url)) > 4096
        or len(request.query_params.multi_items()) > 64
    ):
        return JSONResponse(
            status_code=400,
            content={"code": "MAP_PROXY_REJECTED", "message": "地图资源请求不合法。"},
        )

    api_key = get_env_value_prefer_dotenv("BAIDU_MAP_BROWSER_API_KEY")
    if not api_key:
        return JSONResponse(
            status_code=409,
            content={
                "code": "MAP_BROWSER_KEY_NOT_CONFIGURED",
                "message": "尚未配置百度地图浏览器端 AK。",
            },
        )

    query = [
        (key, value)
        for key, value in request.query_params.multi_items()
        if key.lower() != "ak"
    ]
    service_host = build_baidu_proxy_service_host(str(request.base_url))
    query.append(("ak", api_key))
    url = f"{BAIDU_JSAPI_ORIGIN}/{normalized_path}?{urlencode(query)}"

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(PROXY_TIMEOUT_SECONDS),
            follow_redirects=False,
            headers={
                "Accept": "*/*",
                "BMAP_PROXY_URL": service_host,
                "User-Agent": "Hermes-Map-Proxy/1.0",
            },
        ) as client:
            async with client.stream(request.method, url) as upstream:
                if upstream.status_code >= 400:
                    return JSONResponse(
                        status_code=502,
                        content={
                            "code": "MAP_PROXY_UPSTREAM_ERROR",
                            "message": "百度地图资源暂时不可用。",
                        },
                    )
                content_type = (
                    upstream.headers
                    .get("content-type", "application/octet-stream")
                    .split(";", 1)[0]
                    .strip()
                    .lower()
                )
                if not any(
                    content_type.startswith(allowed) for allowed in _SAFE_CONTENT_TYPES
                ):
                    return JSONResponse(
                        status_code=502,
                        content={
                            "code": "MAP_PROXY_CONTENT_REJECTED",
                            "message": "百度地图返回了不支持的资源类型。",
                        },
                    )
                body = bytearray()
                if request.method != "HEAD":
                    async for chunk in upstream.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_RESPONSE_BYTES:
                            return JSONResponse(
                                status_code=502,
                                content={
                                    "code": "MAP_PROXY_RESPONSE_TOO_LARGE",
                                    "message": "百度地图资源超过安全大小限制。",
                                },
                            )
                headers = {
                    "Content-Type": upstream.headers.get("content-type", content_type),
                    "Cache-Control": upstream.headers.get(
                        "cache-control", "private, max-age=300"
                    ),
                }
                return Response(
                    content=bytes(body),
                    status_code=upstream.status_code,
                    headers=headers,
                )
    except httpx.TimeoutException:
        return JSONResponse(
            status_code=504,
            content={"code": "MAP_PROXY_TIMEOUT", "message": "百度地图资源请求超时。"},
        )
    except httpx.HTTPError:
        return JSONResponse(
            status_code=502,
            content={
                "code": "MAP_PROXY_UNAVAILABLE",
                "message": "无法连接百度地图资源服务。",
            },
        )
