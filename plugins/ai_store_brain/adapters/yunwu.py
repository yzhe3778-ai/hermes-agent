"""Strict OpenAI-compatible image adapter for the Yunwu gateway."""

from __future__ import annotations

import base64
import binascii
import ipaddress
import json
import mimetypes
import os
import secrets
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from .image_provider import (
    GeneratedImage,
    ImageGenerationResult,
    ImageProviderError,
)


YUNWU_BASE_URL = "https://yunwu.ai/v1"
YUNWU_DEFAULT_MODEL = "gemini-3.1-flash-lite-image"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
SUPPORTED_IMAGE_MIME = {"image/jpeg", "image/png", "image/webp"}


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    final_url: str | None = None


Transport = Callable[..., HttpResponse]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        request: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        return None


def _image_mime(payload: bytes) -> str | None:
    if payload.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if payload.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP":
        return "image/webp"
    return None


def _public_https_url(value: str) -> bool:
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username:
        return False
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, 443)}
    except socket.gaierror:
        return False
    if not addresses:
        return False
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        if not ip.is_global:
            return False
    return True


def _default_transport(
    *, method: str, url: str, headers: dict[str, str], body: bytes
) -> HttpResponse:
    request = urllib.request.Request(url, data=body or None, headers=headers, method=method)
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=120) as response:
            payload = response.read(MAX_IMAGE_BYTES + 1)
            return HttpResponse(
                status=response.status,
                headers={key: value for key, value in response.headers.items()},
                body=payload,
                final_url=response.geturl(),
            )
    except urllib.error.HTTPError as error:
        return HttpResponse(
            status=error.code,
            headers={key: value for key, value in error.headers.items()},
            body=error.read(64 * 1024),
            final_url=error.geturl(),
        )
    except (OSError, TimeoutError, urllib.error.URLError) as error:
        raise ImageProviderError(
            "YUNWU_UNAVAILABLE", "Yunwu 图片服务暂时不可用。", retryable=True
        ) from error


def _multipart_body(
    *, fields: dict[str, str], image_paths: list[str]
) -> tuple[bytes, str]:
    boundary = f"hermes-{secrets.token_hex(16)}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode(),
                b"\r\n",
            ]
        )
    for image_path in image_paths:
        path = Path(image_path)
        payload = path.read_bytes()
        mime_type = _image_mime(payload)
        if (
            not path.is_file()
            or not payload
            or len(payload) > MAX_IMAGE_BYTES
            or mime_type not in SUPPORTED_IMAGE_MIME
        ):
            raise ImageProviderError(
                "YUNWU_INVALID_REQUEST", "参考图格式或大小不符合安全限制。"
            )
        filename = path.name.replace('"', "_")
        chunks.extend(
            [
                f"--{boundary}\r\n".encode(),
                (
                    'Content-Disposition: form-data; name="image[]"; '
                    f'filename="{filename}"\r\n'
                ).encode(),
                f"Content-Type: {mime_type}\r\n\r\n".encode(),
                payload,
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


class YunwuImageProvider:
    provider_id = "yunwu"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        transport: Transport = _default_transport,
    ) -> None:
        self.api_key = (api_key if api_key is not None else os.getenv("YUNWU_API_KEY", "")).strip()
        self.transport = transport

    def health(self) -> str:
        return "ready" if self.api_key else "blocked"

    def _error(self, response: HttpResponse) -> ImageProviderError:
        try:
            value = json.loads(response.body.decode("utf-8"))
            raw_message = str(
                (value.get("error") or {}).get("message")
                or value.get("message")
                or "Yunwu 图片生成失败。"
            )
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            raw_message = "Yunwu 图片生成失败。"
        message = raw_message.replace(self.api_key, "[redacted]")[:500]
        mapping = {
            401: ("YUNWU_AUTH_FAILED", False),
            403: ("YUNWU_QUOTA_EXCEEDED", False),
            429: ("YUNWU_RATE_LIMITED", True),
        }
        code, retryable = mapping.get(
            response.status, ("YUNWU_UNAVAILABLE", response.status >= 500)
        )
        return ImageProviderError(code, message, retryable=retryable)

    def _request(
        self, *, method: str, url: str, headers: dict[str, str], body: bytes
    ) -> HttpResponse:
        try:
            return self.transport(method=method, url=url, headers=headers, body=body)
        except ImageProviderError:
            raise
        except (OSError, TimeoutError, urllib.error.URLError) as error:
            raise ImageProviderError(
                "YUNWU_UNAVAILABLE", "Yunwu 图片服务暂时不可用。", retryable=True
            ) from error

    def _download_output(self, url: str) -> bytes:
        current_url = url
        for _ in range(4):
            if not _public_https_url(current_url):
                raise ImageProviderError(
                    "YUNWU_INVALID_RESPONSE", "Yunwu 返回了不安全的图片地址。"
                )
            response = self._request(
                method="GET",
                url=current_url,
                headers={"Accept": "image/png,image/jpeg,image/webp"},
                body=b"",
            )
            if response.status == 200:
                return response.body
            if response.status in {301, 302, 303, 307, 308}:
                location = response.headers.get("location") or response.headers.get(
                    "Location"
                )
                if not location:
                    break
                current_url = location
                continue
            break
        raise ImageProviderError(
            "YUNWU_INVALID_RESPONSE", "无法安全下载 Yunwu 生成图片。", retryable=True
        )

    def _parse_images(
        self, response: HttpResponse, *, expected_count: int
    ) -> ImageGenerationResult:
        if response.status < 200 or response.status >= 300:
            raise self._error(response)
        try:
            value = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ImageProviderError(
                "YUNWU_INVALID_RESPONSE", "Yunwu 返回了无法解析的结果。"
            ) from error
        items = value.get("data") if isinstance(value, dict) else None
        if not isinstance(items, list):
            raise ImageProviderError(
                "YUNWU_INVALID_RESPONSE", "Yunwu 没有返回图片结果。"
            )
        request_id = response.headers.get("x-request-id") or response.headers.get(
            "X-Request-Id"
        )
        images: list[GeneratedImage] = []
        for item in items[:expected_count]:
            if not isinstance(item, dict):
                continue
            payload: bytes | None = None
            raw_base64 = item.get("b64_json")
            if isinstance(raw_base64, str):
                try:
                    payload = base64.b64decode(raw_base64, validate=True)
                except (binascii.Error, ValueError):
                    payload = None
            elif isinstance(item.get("url"), str):
                payload = self._download_output(item["url"])
            if not payload or len(payload) > MAX_IMAGE_BYTES:
                continue
            mime_type = _image_mime(payload)
            if mime_type is None:
                continue
            images.append(
                GeneratedImage(
                    payload=payload,
                    mime_type=mime_type,
                    provider_request_id=request_id,
                )
            )
        if not images:
            raise ImageProviderError(
                "YUNWU_INVALID_RESPONSE", "Yunwu 没有返回可验证的图片。"
            )
        return ImageGenerationResult(images=images)

    def generate(
        self,
        *,
        prompt: str,
        model_ref: str,
        aspect_ratio: str,
        count: int,
        reference_paths: list[str],
    ) -> ImageGenerationResult:
        if not self.api_key:
            raise ImageProviderError(
                "YUNWU_UNCONFIGURED", "AI 店脑尚未配置 Yunwu API Key。"
            )
        if model_ref != YUNWU_DEFAULT_MODEL:
            raise ImageProviderError(
                "YUNWU_MODEL_UNSUPPORTED", "AI 店脑当前只允许已审核的 Yunwu 图片模型。"
            )
        if aspect_ratio != "1:1" or not 1 <= count <= 4:
            raise ImageProviderError(
                "YUNWU_INVALID_REQUEST", "Yunwu 封面仅支持 1:1 和 1 至 4 张候选。"
            )
        if not 0 <= len(reference_paths) <= 4:
            raise ImageProviderError(
                "YUNWU_INVALID_REQUEST", "Yunwu 参考图必须为 1 至 4 张。"
            )

        headers = {"Authorization": f"Bearer {self.api_key}"}
        if reference_paths:
            body, content_type = _multipart_body(
                fields={
                    "model": model_ref,
                    "prompt": prompt,
                    "n": str(count),
                    "size": "1024x1024",
                    "response_format": "b64_json",
                },
                image_paths=reference_paths,
            )
            headers["Content-Type"] = content_type
            url = f"{YUNWU_BASE_URL}/images/edits"
        else:
            body = json.dumps(
                {
                    "model": model_ref,
                    "prompt": prompt,
                    "n": count,
                    "size": "1024x1024",
                    "response_format": "b64_json",
                },
                separators=(",", ":"),
            ).encode()
            headers["Content-Type"] = "application/json"
            url = f"{YUNWU_BASE_URL}/images/generations"
        response = self._request(method="POST", url=url, headers=headers, body=body)
        return self._parse_images(response, expected_count=count)
