"""Provider-neutral image generation contracts for AI Store Brain."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class GeneratedImage:
    payload: bytes
    mime_type: str
    provider_request_id: str | None = None
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True)
class ImageGenerationResult:
    images: list[GeneratedImage]
    status: Literal["succeeded"] = "succeeded"


class ImageProviderError(RuntimeError):
    def __init__(
        self, code: str, message: str, *, retryable: bool = False
    ) -> None:
        super().__init__(message[:500])
        self.code = code
        self.retryable = retryable


class ImageProvider(Protocol):
    provider_id: str

    def health(self) -> str: ...

    def generate(
        self,
        *,
        prompt: str,
        model_ref: str,
        aspect_ratio: str,
        count: int,
        reference_paths: list[str],
    ) -> ImageGenerationResult: ...

