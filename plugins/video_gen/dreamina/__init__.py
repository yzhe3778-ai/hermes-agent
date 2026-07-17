"""Dreamina / 即梦 video generation backend.

This provider wraps the locally installed ``dreamina`` CLI. Authentication is
handled by the CLI through macOS Keychain, so Hermes does not store API keys.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from agent.video_gen_provider import (
    VideoGenProvider,
    error_response,
    success_response,
)

logger = logging.getLogger(__name__)


DEFAULT_MODEL = "seedance2.0fast"
DEFAULT_DURATION = 5
DEFAULT_ASPECT_RATIO = "16:9"
DEFAULT_RESOLUTION = "720p"
DEFAULT_POLL_SECONDS = 240

MODELS: Dict[str, Dict[str, Any]] = {
    "seedance2.0fast": {
        "display": "Seedance 2.0 Fast",
        "speed": "queued async",
        "strengths": "Fast Dreamina text-to-video and image-to-video",
        "price": "Dreamina credits",
        "modalities": ["text", "image"],
    },
    "seedance2.0": {
        "display": "Seedance 2.0",
        "speed": "queued async",
        "strengths": "Higher quality Dreamina generation",
        "price": "Dreamina credits",
        "modalities": ["text", "image"],
    },
    "seedance2.0fast_vip": {
        "display": "Seedance 2.0 Fast VIP",
        "speed": "queued async",
        "strengths": "VIP fast queue on supported accounts",
        "price": "Dreamina credits",
        "modalities": ["text", "image"],
    },
    "seedance2.0_vip": {
        "display": "Seedance 2.0 VIP",
        "speed": "queued async",
        "strengths": "VIP quality tier; supports 1080p",
        "price": "Dreamina credits",
        "modalities": ["text", "image"],
    },
}

ASPECT_RATIOS = {"1:1", "3:4", "16:9", "4:3", "9:16", "21:9"}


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


def _load_video_gen_section() -> Dict[str, Any]:
    try:
        from hermes_cli.config import load_config

        cfg = load_config()
        section = cfg.get("video_gen") if isinstance(cfg, dict) else None
        return section if isinstance(section, dict) else {}
    except Exception as exc:
        logger.debug("Could not load video_gen config: %s", exc)
        return {}


def _resolve_model(explicit: Optional[str]) -> str:
    candidates: List[Optional[str]] = [
        explicit,
        os.environ.get("DREAMINA_VIDEO_MODEL"),
    ]

    cfg = _load_video_gen_section()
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


def _clamp_duration(duration: Optional[int]) -> int:
    value = duration if isinstance(duration, int) else DEFAULT_DURATION
    return max(4, min(15, value))


def _clamp_aspect_ratio(aspect_ratio: str) -> str:
    value = (aspect_ratio or DEFAULT_ASPECT_RATIO).strip()
    return value if value in ASPECT_RATIOS else DEFAULT_ASPECT_RATIO


def _clamp_resolution(model: str, resolution: str) -> str:
    value = (resolution or DEFAULT_RESOLUTION).strip().lower()
    if model == "seedance2.0_vip" and value == "1080p":
        return "1080p"
    return "720p"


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


def _looks_like_video(value: str) -> bool:
    lower = value.lower()
    return (
        lower.startswith("http")
        and any(token in lower for token in (".mp4", ".mov", "video"))
    ) or (
        value.startswith("/")
        and lower.endswith((".mp4", ".mov", ".webm", ".m4v"))
    )


def _extract_video_url(payload: Dict[str, Any]) -> Optional[str]:
    for key in ("video_url", "video", "url", "download_url", "media_url"):
        value = payload.get(key)
        if isinstance(value, str) and _looks_like_video(value):
            return value
        if isinstance(value, dict):
            nested = value.get("url")
            if isinstance(nested, str) and _looks_like_video(nested):
                return nested
    for value in _walk_strings(payload):
        if _looks_like_video(value):
            return value
    return None


def _download_dir() -> str:
    from hermes_constants import get_hermes_home

    path = get_hermes_home() / "cache" / "videos" / "dreamina"
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def _query_result(binary: str, submit_id: str, timeout: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    return _run_json(
        [
            binary,
            "query_result",
            f"--submit_id={submit_id}",
            f"--download_dir={_download_dir()}",
        ],
        timeout=timeout,
    )


def _materialize_remote_image(binary: str, image_url: str) -> Tuple[Optional[str], Optional[str]]:
    value = (image_url or "").strip()
    if not value:
        return None, "image_url is empty"
    if value.startswith("/") and os.path.exists(value):
        return value, None
    if not value.lower().startswith(("http://", "https://")):
        return None, "Dreamina image-to-video requires a local image path or HTTP(S) image URL"

    try:
        import requests

        response = requests.get(value, timeout=60)
        response.raise_for_status()
        content_type = (response.headers.get("Content-Type") or "").split(";", 1)[0].lower()
        ext = "png"
        if content_type in {"image/jpeg", "image/jpg"}:
            ext = "jpg"
        elif content_type == "image/webp":
            ext = "webp"

        target = Path(_download_dir()) / f"dreamina_reference.{ext}"
        target.write_bytes(response.content)
        return str(target), None
    except Exception as exc:
        return None, f"failed to download image_url for Dreamina image-to-video: {exc}"


class DreaminaVideoGenProvider(VideoGenProvider):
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

    def capabilities(self) -> Dict[str, Any]:
        return {
            "modalities": ["text", "image"],
            "aspect_ratios": sorted(ASPECT_RATIOS),
            "resolutions": ["720p", "1080p"],
            "min_duration": 4,
            "max_duration": 15,
            "supports_audio": False,
            "supports_negative_prompt": False,
            "max_reference_images": 0,
        }

    def generate(
        self,
        prompt: str,
        *,
        model: Optional[str] = None,
        image_url: Optional[str] = None,
        reference_image_urls: Optional[List[str]] = None,
        duration: Optional[int] = None,
        aspect_ratio: str = DEFAULT_ASPECT_RATIO,
        resolution: str = DEFAULT_RESOLUTION,
        negative_prompt: Optional[str] = None,
        audio: Optional[bool] = None,
        seed: Optional[int] = None,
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
        if not prompt:
            return error_response(
                error="prompt is required.",
                error_type="missing_prompt",
                provider=self.name,
                prompt=prompt,
            )

        model_id = _resolve_model(model)
        duration_value = _clamp_duration(duration)
        resolution_value = _clamp_resolution(model_id, resolution)
        image_url_norm = (image_url or "").strip() or None

        if image_url_norm:
            local_image, image_error = _materialize_remote_image(binary, image_url_norm)
            if image_error:
                return error_response(
                    error=image_error,
                    error_type="invalid_image_url",
                    provider=self.name,
                    model=model_id,
                    prompt=prompt,
                )
            args = [
                binary,
                "image2video",
                f"--image={local_image}",
                f"--prompt={prompt}",
                f"--duration={duration_value}",
                f"--model_version={model_id}",
                f"--video_resolution={resolution_value}",
                f"--poll={DEFAULT_POLL_SECONDS}",
            ]
            modality = "image"
            aspect_value = ""
        else:
            aspect_value = _clamp_aspect_ratio(aspect_ratio)
            args = [
                binary,
                "text2video",
                f"--prompt={prompt}",
                f"--duration={duration_value}",
                f"--ratio={aspect_value}",
                f"--model_version={model_id}",
                f"--video_resolution={resolution_value}",
                f"--poll={DEFAULT_POLL_SECONDS}",
            ]
            modality = "text"

        payload, err = _run_json(args, timeout=DEFAULT_POLL_SECONDS + 90)
        if err:
            return error_response(
                error=f"Dreamina video generation failed: {err}",
                error_type="cli_error",
                provider=self.name,
                model=model_id,
                prompt=prompt,
                aspect_ratio=aspect_value,
            )

        assert payload is not None
        video = _extract_video_url(payload)
        submit_id = str(payload.get("submit_id") or "")
        status = str(payload.get("gen_status") or payload.get("status") or "")

        if not video and submit_id and status.lower() in {"querying", "queueing", "running", "processing"}:
            queried, query_err = _query_result(binary, submit_id, timeout=60)
            if query_err:
                logger.debug("Dreamina follow-up query failed: %s", query_err)
            if queried:
                video = _extract_video_url(queried)
                payload = queried

        if not video:
            queue_info = payload.get("queue_info")
            detail = f" status={status}" if status else ""
            if submit_id:
                detail += f" submit_id={submit_id}"
            if queue_info:
                detail += f" queue_info={queue_info}"
            return error_response(
                error=f"Dreamina task has not returned a video URL yet.{detail}",
                error_type="queued_or_empty_response",
                provider=self.name,
                model=model_id,
                prompt=prompt,
                aspect_ratio=aspect_value,
            )

        extra = {
            "submit_id": submit_id,
            "resolution": resolution_value,
        }
        if payload.get("credit_count") is not None:
            extra["credit_count"] = payload["credit_count"]

        return success_response(
            video=video,
            model=model_id,
            prompt=prompt,
            modality=modality,
            aspect_ratio=aspect_value,
            duration=duration_value,
            provider=self.name,
            extra=extra,
        )


def register(ctx) -> None:
    ctx.register_video_gen_provider(DreaminaVideoGenProvider())
