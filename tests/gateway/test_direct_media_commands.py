"""Gateway direct media commands bypass the conversation model."""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from gateway.config import GatewayConfig, Platform, PlatformConfig
from gateway.platforms.base import MessageEvent, MessageType
from gateway.session import SessionEntry, SessionSource, build_session_key


def _make_source() -> SessionSource:
    return SessionSource(
        platform=Platform.TELEGRAM,
        user_id="u1",
        chat_id="c1",
        user_name="tester",
        chat_type="dm",
    )


def _make_event(text: str) -> MessageEvent:
    return MessageEvent(text=text, source=_make_source(), message_id="m1")


def _make_photo_event(text: str, image_path: str = "/tmp/hermes-input.png") -> MessageEvent:
    return MessageEvent(
        text=text,
        message_type=MessageType.PHOTO,
        source=_make_source(),
        message_id="m1",
        media_urls=[image_path],
        media_types=["image/png"],
    )


def _make_runner():
    from gateway.run import GatewayRunner

    runner = object.__new__(GatewayRunner)
    runner.config = GatewayConfig(
        platforms={Platform.TELEGRAM: PlatformConfig(enabled=True, token="***")}
    )
    adapter = MagicMock()
    adapter.send = AsyncMock()
    runner.adapters = {Platform.TELEGRAM: adapter}
    runner._voice_mode = {}
    runner.hooks = SimpleNamespace(
        emit=AsyncMock(),
        emit_collect=AsyncMock(return_value=[]),
        loaded_hooks=False,
    )

    session_entry = SessionEntry(
        session_key=build_session_key(_make_source()),
        session_id="sess-1",
        created_at=datetime.now(),
        updated_at=datetime.now(),
        platform=Platform.TELEGRAM,
        chat_type="dm",
    )
    runner.session_store = MagicMock()
    runner.session_store.get_or_create_session.return_value = session_entry
    runner.session_store.load_transcript.return_value = []
    runner.session_store.has_any_sessions.return_value = True
    runner.session_store.append_to_transcript = MagicMock()
    runner.session_store.rewrite_transcript = MagicMock()
    runner.session_store.update_session = MagicMock()
    runner._running_agents = {}
    runner._pending_messages = {}
    runner._pending_approvals = {}
    runner._session_db = None
    runner._reasoning_config = None
    runner._provider_routing = {}
    runner._fallback_model = None
    runner._show_reasoning = False
    runner._is_user_authorized = lambda _source: True
    runner._set_session_env = lambda _context: None
    runner._should_send_voice_reply = lambda *_args, **_kwargs: False
    runner._send_voice_reply = AsyncMock()
    runner._capture_gateway_honcho_if_configured = lambda *args, **kwargs: None
    runner._emit_gateway_run_progress = AsyncMock()
    return runner


@pytest.mark.asyncio
async def test_imagine_command_bypasses_agent_and_preserves_prompt(monkeypatch):
    from tools import image_generation_tool

    runner = _make_runner()
    runner._run_agent = AsyncMock(
        side_effect=AssertionError("direct image command reached the agent")
    )
    captured = {}

    def fake_image_generate(args, **_kw):
        captured.update(args)
        return json.dumps({
            "success": True,
            "image": "/tmp/hermes-direct-image.png",
        })

    monkeypatch.setattr(image_generation_tool, "_handle_image_generate", fake_image_generate)

    result = await runner._handle_message(
        _make_event("/imagine --aspect 9:16 赛博城市 --不要改写提示词")
    )

    assert result == "MEDIA:/tmp/hermes-direct-image.png"
    assert captured == {
        "prompt": "赛博城市 --不要改写提示词",
        "aspect_ratio": "portrait",
    }
    runner._run_agent.assert_not_called()


@pytest.mark.asyncio
async def test_image_gen_alias_keeps_unflagged_prompt_exact(monkeypatch):
    from tools import image_generation_tool

    runner = _make_runner()
    captured = {}

    def fake_image_generate(args, **_kw):
        captured.update(args)
        return json.dumps({
            "success": True,
            "image": "https://example.com/generated.png",
        })

    monkeypatch.setattr(image_generation_tool, "_handle_image_generate", fake_image_generate)
    cache_image = AsyncMock(return_value="/tmp/hermes-remote-image.png")
    monkeypatch.setattr("gateway.platforms.base.cache_image_from_url", cache_image)

    prompt = 'A "quoted" prompt -- these are literal words'
    result = await runner._handle_direct_media_command(
        _make_event(f"/image_gen {prompt}"),
        "imagine",
    )

    assert result == "MEDIA:/tmp/hermes-remote-image.png"
    assert captured == {"prompt": prompt}
    cache_image.assert_awaited_once_with("https://example.com/generated.png", ext=".png")


@pytest.mark.asyncio
async def test_video_gen_alias_bypasses_agent_and_returns_remote_video_link(monkeypatch):
    from tools import video_generation_tool

    runner = _make_runner()
    runner._run_agent = AsyncMock(
        side_effect=AssertionError("direct video command reached the agent")
    )
    captured = {}

    def fake_video_generate(args, **_kw):
        captured.update(args)
        return json.dumps({
            "success": True,
            "video": "https://cdn.example.com/generated.mp4",
        })

    monkeypatch.setattr(video_generation_tool, "_handle_video_generate", fake_video_generate)

    result = await runner._handle_message(
        _make_event("/video_gen --duration 8 --resolution 720p --aspect 16:9 云海延时摄影")
    )

    assert result == "Video generated:\nhttps://cdn.example.com/generated.mp4"
    assert captured == {
        "prompt": "云海延时摄影",
        "aspect_ratio": "16:9",
        "duration": 8,
        "resolution": "720p",
    }
    runner._run_agent.assert_not_called()


@pytest.mark.asyncio
async def test_plain_chinese_video_request_bypasses_agent(monkeypatch):
    from tools import video_generation_tool

    runner = _make_runner()
    runner._run_agent = AsyncMock(
        side_effect=AssertionError("plain direct video request reached the agent")
    )
    captured = {}

    def fake_video_generate(args, **_kw):
        captured.update(args)
        return json.dumps({
            "success": True,
            "video": "https://cdn.example.com/plain.mp4",
        })

    monkeypatch.setattr(video_generation_tool, "_handle_video_generate", fake_video_generate)

    prompt = "生成一个海边派对的视频，16:9，人物很多"
    result = await runner._handle_message(_make_event(prompt))

    assert result == "Video generated:\nhttps://cdn.example.com/plain.mp4"
    assert captured == {
        "prompt": prompt,
        "aspect_ratio": "16:9",
    }
    runner._run_agent.assert_not_called()


@pytest.mark.asyncio
async def test_leading_video_flags_bypass_agent(monkeypatch):
    from tools import video_generation_tool

    runner = _make_runner()
    runner._run_agent = AsyncMock(
        side_effect=AssertionError("flag-only direct video request reached the agent")
    )
    captured = {}

    def fake_video_generate(args, **_kw):
        captured.update(args)
        return json.dumps({
            "success": True,
            "video": "https://cdn.example.com/flagged.mp4",
        })

    monkeypatch.setattr(video_generation_tool, "_handle_video_generate", fake_video_generate)

    result = await runner._handle_message(
        _make_event("--aspect 16:9 --duration 8 海边日落延时摄影，电影感")
    )

    assert result == "Video generated:\nhttps://cdn.example.com/flagged.mp4"
    assert captured == {
        "prompt": "海边日落延时摄影，电影感",
        "aspect_ratio": "16:9",
        "duration": 8,
    }
    runner._run_agent.assert_not_called()


@pytest.mark.asyncio
async def test_bare_chinese_image_prompt_bypasses_agent(monkeypatch):
    from tools import image_generation_tool

    runner = _make_runner()
    runner._run_agent = AsyncMock(
        side_effect=AssertionError("bare direct image prompt reached the agent")
    )
    captured = {}

    def fake_image_generate(args, **_kw):
        captured.update(args)
        return json.dumps({
            "success": True,
            "image": "/tmp/bare-direct-image.png",
        })

    monkeypatch.setattr(image_generation_tool, "_handle_image_generate", fake_image_generate)

    prompt = "一张未来城市夜景，霓虹灯，16:9"
    result = await runner._handle_message(_make_event(prompt))

    assert result == "MEDIA:/tmp/bare-direct-image.png"
    assert captured == {
        "prompt": prompt,
        "aspect_ratio": "landscape",
    }
    runner._run_agent.assert_not_called()


@pytest.mark.asyncio
async def test_bare_english_image_prompt_bypasses_agent_when_visual(monkeypatch):
    from tools import image_generation_tool

    runner = _make_runner()
    runner._run_agent = AsyncMock(
        side_effect=AssertionError("bare direct English image prompt reached the agent")
    )
    captured = {}

    def fake_image_generate(args, **_kw):
        captured.update(args)
        return json.dumps({
            "success": True,
            "image": "/tmp/bare-english-direct-image.png",
        })

    monkeypatch.setattr(image_generation_tool, "_handle_image_generate", fake_image_generate)

    prompt = "A futuristic city skyline at night, glowing neon, 16:9"
    result = await runner._handle_message(_make_event(prompt))

    assert result == "MEDIA:/tmp/bare-english-direct-image.png"
    assert captured == {
        "prompt": prompt,
        "aspect_ratio": "landscape",
    }
    runner._run_agent.assert_not_called()


@pytest.mark.asyncio
async def test_plain_image_to_video_url_sets_image_url(monkeypatch):
    from tools import video_generation_tool

    runner = _make_runner()
    captured = {}

    def fake_video_generate(args, **_kw):
        captured.update(args)
        return json.dumps({
            "success": True,
            "video": "https://cdn.example.com/i2v.mp4",
        })

    monkeypatch.setattr(video_generation_tool, "_handle_video_generate", fake_video_generate)

    prompt = "https://i.imgur.com/TEqkU28.png按这个图床链接的图来图生视频，生成视频的尺寸比例要和图床链接的图完全一致"
    result = await runner._handle_message(_make_event(prompt))

    assert result == "Video generated:\nhttps://cdn.example.com/i2v.mp4"
    assert captured["prompt"] == prompt
    assert captured["image_url"] == "https://i.imgur.com/TEqkU28.png"


@pytest.mark.asyncio
async def test_image_to_video_prompt_value_word_still_bypasses_agent(monkeypatch):
    from tools import video_generation_tool

    runner = _make_runner()
    runner._run_agent = AsyncMock(
        side_effect=AssertionError("image-to-video prompt value reached the agent")
    )
    captured = {}

    def fake_video_generate(args, **_kw):
        captured.update(args)
        return json.dumps({
            "success": True,
            "video": "https://cdn.example.com/prompt-value.mp4",
        })

    monkeypatch.setattr(video_generation_tool, "_handle_video_generate", fake_video_generate)

    prompt = (
        "https://i.imgur.com/TEqkU28.png按这个图床链接的图来图生视频，"
        "生成视频的尺寸比例要和图床链接的图完全一致，图生视频提示词为：镜头缓慢推进"
    )
    result = await runner._handle_message(_make_event(prompt))

    assert result == "Video generated:\nhttps://cdn.example.com/prompt-value.mp4"
    assert captured["prompt"] == prompt
    assert captured["image_url"] == "https://i.imgur.com/TEqkU28.png"
    runner._run_agent.assert_not_called()


@pytest.mark.asyncio
async def test_attached_image_to_video_bypasses_agent_and_passes_local_image(monkeypatch):
    from tools import video_generation_tool

    runner = _make_runner()
    runner._run_agent = AsyncMock(
        side_effect=AssertionError("attached image-to-video request reached the agent")
    )
    captured = {}

    def fake_video_generate(args, **_kw):
        captured.update(args)
        return json.dumps({
            "success": True,
            "video": "https://cdn.example.com/attached.mp4",
        })

    monkeypatch.setattr(video_generation_tool, "_handle_video_generate", fake_video_generate)

    prompt = "按这个图来图生视频，图生视频提示词为：镜头缓慢推进"
    result = await runner._handle_message(_make_photo_event(prompt, "/tmp/input-reference.png"))

    assert result == "Video generated:\nhttps://cdn.example.com/attached.mp4"
    assert captured["prompt"] == prompt
    assert captured["image_url"] == "/tmp/input-reference.png"
    runner._run_agent.assert_not_called()


@pytest.mark.asyncio
async def test_prompt_writing_request_does_not_use_direct_media(monkeypatch):
    runner = _make_runner()
    runner._run_agent = AsyncMock(return_value={
        "final_response": "ok",
        "messages": [],
        "history_offset": 0,
    })
    monkeypatch.setattr("gateway.run._resolve_runtime_agent_kwargs", lambda: {"api_key": "***"})
    runner._handle_message_with_agent = AsyncMock(return_value="agent response")

    result = await runner._handle_message(_make_event("帮我生成一个视频提示词"))

    assert result == "agent response"
    runner._handle_message_with_agent.assert_awaited_once()


def test_direct_media_commands_are_gateway_known():
    from hermes_cli.commands import GATEWAY_KNOWN_COMMANDS, resolve_command

    assert "imagine" in GATEWAY_KNOWN_COMMANDS
    assert "image_gen" in GATEWAY_KNOWN_COMMANDS
    assert "video" in GATEWAY_KNOWN_COMMANDS
    assert "video_gen" in GATEWAY_KNOWN_COMMANDS
    assert resolve_command("image_gen").name == "imagine"
    assert resolve_command("video_gen").name == "video"
