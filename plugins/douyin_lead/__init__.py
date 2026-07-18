"""Hermes plugin registration for safe Douyin lead read tools."""

from __future__ import annotations

import json
from typing import Any

from .config import load_douyin_lead_config, resolve_douyin_lead_paths


def _health_handler(_args: dict[str, Any], **_: Any) -> str:
    config = load_douyin_lead_config()
    paths = resolve_douyin_lead_paths()
    return json.dumps(
        {
            "ok": True,
            "database_configured": paths.database.parent == paths.root,
            **config.public_dict(),
        },
        ensure_ascii=False,
    )


def _empty_list_handler(_args: dict[str, Any], **_: Any) -> str:
    return json.dumps({"ok": True, "items": [], "next_cursor": None})


_READ_TOOLS = (
    (
        "douyin_lead_health",
        "Read non-secret readiness for the Douyin lead workspace.",
        _health_handler,
    ),
    (
        "douyin_lead_list_jobs",
        "List Douyin collection jobs. This tool is read-only.",
        _empty_list_handler,
    ),
    (
        "douyin_lead_list_leads",
        "List qualified Douyin lead summaries. This tool is read-only.",
        _empty_list_handler,
    ),
)


def register(ctx: Any) -> None:
    for name, description, handler in _READ_TOOLS:
        ctx.register_tool(
            name=name,
            toolset="douyin_lead",
            schema={
                "name": name,
                "description": description,
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
            handler=handler,
            description=description,
            emoji="🔎",
        )
