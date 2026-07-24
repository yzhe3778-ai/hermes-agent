from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from plugins.ai_store_brain.adapters.image_provider import ImageProviderError
from plugins.ai_store_brain.adapters.yunwu import HttpResponse, YunwuImageProvider


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class FakeTransport:
    def __init__(self, responses: list[HttpResponse]) -> None:
        self.responses = iter(responses)
        self.requests: list[dict[str, object]] = []

    def __call__(self, **request: object) -> HttpResponse:
        self.requests.append(request)
        return next(self.responses)


def response(payload: dict, status: int = 200) -> HttpResponse:
    return HttpResponse(status=status, headers={}, body=json.dumps(payload).encode())


def test_text_to_image_accepts_b64_json() -> None:
    transport = FakeTransport(
        [response({"data": [{"b64_json": base64.b64encode(PNG).decode()}]})]
    )
    provider = YunwuImageProvider(api_key="secret-test-key", transport=transport)

    result = provider.generate(
        prompt="tea product, no text",
        model_ref="gemini-3.1-flash-lite-image",
        aspect_ratio="1:1",
        count=1,
        reference_paths=[],
    )

    assert result.images[0].payload == PNG
    assert result.images[0].mime_type == "image/png"
    assert transport.requests[0]["url"] == "https://yunwu.ai/v1/images/generations"
    assert b"secret-test-key" not in transport.requests[0]["body"]


def test_image_to_image_uses_multipart_edit(tmp_path: Path) -> None:
    image_path = tmp_path / "owned.png"
    image_path.write_bytes(PNG)
    transport = FakeTransport(
        [response({"data": [{"b64_json": base64.b64encode(PNG).decode()}]})]
    )
    provider = YunwuImageProvider(api_key="secret-test-key", transport=transport)

    result = provider.generate(
        prompt="preserve the tea product, no text",
        model_ref="gemini-3.1-flash-lite-image",
        aspect_ratio="1:1",
        count=1,
        reference_paths=[str(image_path)],
    )

    request = transport.requests[0]
    assert request["url"] == "https://yunwu.ai/v1/images/edits"
    assert str(request["headers"]["Content-Type"]).startswith("multipart/form-data;")  # type: ignore[index]
    assert b'filename="owned.png"' in request["body"]  # type: ignore[operator]
    assert result.images[0].payload == PNG


@pytest.mark.parametrize(
    ("status", "expected_code", "retryable"),
    [
        (401, "YUNWU_AUTH_FAILED", False),
        (403, "YUNWU_QUOTA_EXCEEDED", False),
        (429, "YUNWU_RATE_LIMITED", True),
        (503, "YUNWU_UNAVAILABLE", True),
    ],
)
def test_http_errors_are_mapped_and_key_is_redacted(
    status: int, expected_code: str, retryable: bool
) -> None:
    key = "secret-test-key"
    transport = FakeTransport(
        [response({"error": {"message": f"provider failed {key}"}}, status=status)]
    )
    provider = YunwuImageProvider(api_key=key, transport=transport)

    with pytest.raises(ImageProviderError) as captured:
        provider.generate(
            prompt="tea",
            model_ref="gemini-3.1-flash-lite-image",
            aspect_ratio="1:1",
            count=1,
            reference_paths=[],
        )

    assert captured.value.code == expected_code
    assert captured.value.retryable is retryable
    assert key not in str(captured.value)


def test_rejects_private_output_url_without_downloading() -> None:
    transport = FakeTransport([response({"data": [{"url": "https://127.0.0.1/a.png"}]})])
    provider = YunwuImageProvider(api_key="secret-test-key", transport=transport)

    with pytest.raises(ImageProviderError, match="不安全") as captured:
        provider.generate(
            prompt="tea",
            model_ref="gemini-3.1-flash-lite-image",
            aspect_ratio="1:1",
            count=1,
            reference_paths=[],
        )

    assert captured.value.code == "YUNWU_INVALID_RESPONSE"
    assert len(transport.requests) == 1


def test_rejects_download_redirect_to_private_target(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = FakeTransport(
        [
            response({"data": [{"url": "https://images.example.com/a.png"}]}),
            HttpResponse(
                status=302,
                headers={"location": "https://127.0.0.1/private.png"},
                body=b"",
            ),
        ]
    )
    monkeypatch.setattr(
        "plugins.ai_store_brain.adapters.yunwu._public_https_url",
        lambda value: value == "https://images.example.com/a.png",
    )
    provider = YunwuImageProvider(api_key="secret-test-key", transport=transport)

    with pytest.raises(ImageProviderError, match="不安全") as captured:
        provider.generate(
            prompt="tea",
            model_ref="gemini-3.1-flash-lite-image",
            aspect_ratio="1:1",
            count=1,
            reference_paths=[],
        )

    assert captured.value.code == "YUNWU_INVALID_RESPONSE"
    assert len(transport.requests) == 2


def test_rejects_missing_key_invalid_image_and_too_many_references(tmp_path: Path) -> None:
    with pytest.raises(ImageProviderError) as missing:
        YunwuImageProvider(api_key="").generate(
            prompt="tea",
            model_ref="gemini-3.1-flash-lite-image",
            aspect_ratio="1:1",
            count=1,
            reference_paths=[],
        )
    assert missing.value.code == "YUNWU_UNCONFIGURED"

    invalid = FakeTransport([response({"data": [{"b64_json": "bm90LWltYWdl"}]})])
    with pytest.raises(ImageProviderError) as malformed:
        YunwuImageProvider(api_key="key", transport=invalid).generate(
            prompt="tea",
            model_ref="gemini-3.1-flash-lite-image",
            aspect_ratio="1:1",
            count=1,
            reference_paths=[],
        )
    assert malformed.value.code == "YUNWU_INVALID_RESPONSE"

    paths = []
    for index in range(5):
        path = tmp_path / f"{index}.png"
        path.write_bytes(PNG)
        paths.append(str(path))
    with pytest.raises(ImageProviderError) as references:
        YunwuImageProvider(api_key="key").generate(
            prompt="tea",
            model_ref="gemini-3.1-flash-lite-image",
            aspect_ratio="1:1",
            count=1,
            reference_paths=paths,
        )
    assert references.value.code == "YUNWU_INVALID_REQUEST"
