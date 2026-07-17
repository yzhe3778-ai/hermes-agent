"""Dreamina / 即梦 image generation backend."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from agent.image_gen_provider import (
    DEFAULT_ASPECT_RATIO,
    ImageGenProvider,
    error_response,
    resolve_aspect_ratio,
    save_url_image,
    success_response,
)

logger = logging.getLogger(__name__)


DEFAULT_MODEL = "5.0"
DEFAULT_RESOLUTION = "2k"
DEFAULT_POLL_SECONDS = 180
MODELS: Dict[str, Dict[str, Any]] = {
    "5.0": {
        "display": "Dreamina Image 5.0",
        "speed": "queued async",
        "strengths": "Current Dreamina text-to-image model",
        "price": "Dreamina credits",
    },
    "4.6": {
        "display": "Dreamina Image 4.6",
        "speed": "queued async",
        "strengths": "Stable prior Dreamina image model",
        "price": "Dreamina credits",
    },
    "4.5": {
        "display": "Dreamina Image 4.5",
        "speed": "queued async",
        "strengths": "Stable prior Dreamina image model",
        "price": "Dreamina credits",
    },
}

ASPECT_TO_RATIO = {
    "landscape": "16:9",
    "square": "1:1",
    "portrait": "9:16",
}


def _dreamina_bin() -> Optional[str]:
    candidates = [
        os.environ.get("DREAMINA_BIN"),
        shutil.which("dreamina"),
        str(Path.home() / ".local" / "bin" / "dreamina"),
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def _load_image_gen_section() -> Dict[str, Any]:
    try:
        from hermes_cli.config import load_config

        cfg = load_config()
        section = cfg.get("image_gen") if isinstance(cfg, dict) else None
        return section if isinstance(section, dict) else {}
    except Exception as exc:
        logger.debug("Could not load image_gen config: %s", exc)
        return {}


def _resolve_model(explicit: Optional[str]) -> str:
    candidates: List[Optional[str]] = [
        explicit,
        os.environ.get("DREAMINA_IMAGE_MODEL"),
    ]

    cfg = _load_image_gen_section()
    dreamina_cfg = cfg.get("dreamina") if isinstance(cfg.get("dreamina"), dict) else {}
    if isinstance(dreamina_cfg, dict):
        candidates.append(dreamina_cfg.get("model"))
    top = cfg.get("model")
    if isinstance(top, str):
        candidates.append(top)

    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip() in MODELS:
            return candidate.strip()
    return DEFAULT_MODEL


def _run_json(args: List[str], *, timeout: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    try:
        proc = subprocess.run(
            args,
            check=False,
            text=True,
            capture_output=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        return None, "dreamina CLI was not found"
    except subprocess.TimeoutExpired:
        return None, f"dreamina CLI timed out after {timeout}s"

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    raw = stdout or stderr
    if proc.returncode != 0:
        return None, raw or f"dreamina CLI exited with code {proc.returncode}"
    if not raw:
        return None, "dreamina CLI returned empty output"

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None, raw
    if isinstance(parsed, dict):
        return parsed, None
    return None, raw


def _walk_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _walk_strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_strings(child)


def _looks_like_image(value: str) -> bool:
    lower = value.lower()
    return (
        lower.startswith("http")
        and any(token in lower for token in (".png", ".jpg", ".jpeg", ".webp", "image"))
    ) or (
        value.startswith("/")
        and lower.endswith((".png", ".jpg", ".jpeg", ".webp"))
    )


def _extract_image(payload: Dict[str, Any]) -> Optional[str]:
    for key in ("image_url", "image", "url", "download_url", "media_url"):
        value = payload.get(key)
        if isinstance(value, str) and _looks_like_image(value):
            return value
        if isinstance(value, dict):
            nested = value.get("url")
            if isinstance(nested, str) and _looks_like_image(nested):
                return nested
    for value in _walk_strings(payload):
        if _looks_like_image(value):
            return value
    return None


def _download_if_remote(image: str) -> str:
    if image.startswith("/"):
        return image
    try:
        return str(save_url_image(image, prefix="dreamina"))
    except Exception as exc:
        logger.debug("Could not save Dreamina image URL locally: %s", exc)
        return image


class DreaminaImageGenProvider(ImageGenProvider):
    @property
    def name(self) -> str:
        return "dreamina"

    @property
    def display_name(self) -> str:
        return "Dreamina / 即梦"

    def is_available(self) -> bool:
        return _dreamina_bin() is not None

    def list_models(self) -> List[Dict[str, Any]]:
        return [{"id": model_id, **meta} for model_id, meta in MODELS.items()]

    def default_model(self) -> Optional[str]:
        return DEFAULT_MODEL

    def get_setup_schema(self) -> Dict[str, Any]:
        return {
            "name": "Dreamina / 即梦",
            "badge": "credits",
            "tag": "Uses the local dreamina CLI and the logged-in macOS Keychain account",
            "env_vars": [],
        }

    def generate(
        self,
        prompt: str,
        aspect_ratio: str = DEFAULT_ASPECT_RATIO,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        binary = _dreamina_bin()
        if not binary:
            return error_response(
                error="dreamina CLI was not found. Install it or set DREAMINA_BIN.",
                error_type="missing_dependency",
                provider=self.name,
                prompt=prompt,
            )

        prompt = (prompt or "").strip()
        normalized_aspect = resolve_aspect_ratio(aspect_ratio)
        if not prompt:
            return error_response(
                error="prompt is required.",
                error_type="missing_prompt",
                provider=self.name,
                prompt=prompt,
                aspect_ratio=normalized_aspect,
            )

        model_id = _resolve_model(kwargs.get("model"))
        ratio = ASPECT_TO_RATIO.get(normalized_aspect, "16:9")
        resolution = str(kwargs.get("resolution_type") or DEFAULT_RESOLUTION).lower()
        if model_id in {"4.0", "4.1", "4.5", "4.6", "5.0"} and resolution not in {"2k", "4k"}:
            resolution = DEFAULT_RESOLUTION

        args = [
            binary,
            "text2image",
            f"--prompt={prompt}",
            f"--ratio={ratio}",
            f"--model_version={model_id}",
            f"--resolution_type={resolution}",
            f"--poll={DEFAULT_POLL_SECONDS}",
        ]

        payload, err = _run_json(args, timeout=DEFAULT_POLL_SECONDS + 60)
        if err:
            return error_response(
                error=f"Dreamina image generation failed: {err}",
                error_type="cli_error",
                provider=self.name,
                model=model_id,
                prompt=prompt,
                aspect_ratio=normalized_aspect,
            )

        assert payload is not None
        image = _extract_image(payload)
        submit_id = str(payload.get("submit_id") or "")
        status = str(payload.get("gen_status") or payload.get("status") or "")
        if not image:
            queue_info = payload.get("queue_info")
            detail = f" status={status}" if status else ""
            if submit_id:
                detail += f" submit_id={submit_id}"
            if queue_info:
                detail += f" queue_info={queue_info}"
            return error_response(
                error=f"Dreamina task has not returned an image URL yet.{detail}",
                error_type="queued_or_empty_response",
                provider=self.name,
                model=model_id,
                prompt=prompt,
                aspect_ratio=normalized_aspect,
            )

        extra = {"submit_id": submit_id, "ratio": ratio}
        if payload.get("credit_count") is not None:
            extra["credit_count"] = payload["credit_count"]

        return success_response(
            image=_download_if_remote(image),
            model=model_id,
            prompt=prompt,
            aspect_ratio=normalized_aspect,
            provider=self.name,
            extra=extra,
        )


def register(ctx) -> None:
    ctx.register_image_gen_provider(DreaminaImageGenProvider())
