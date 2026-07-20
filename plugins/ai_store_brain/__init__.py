"""AI Store Brain edge plugin.

The dashboard API and isolated business database live in this plugin. Browser
credentials remain owned by Electron and are never registered as model tools.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .cli import ai_store_brain_command, register_cli


def register(ctx: Any) -> None:
    """Register an operator CLI and skill without adding model tools."""

    ctx.register_cli_command(
        name="ai-store-brain",
        help="Read synchronized AI Store Brain business data",
        setup_fn=register_cli,
        handler_fn=ai_store_brain_command,
        description=(
            "Read authorized, sanitized store metrics and evidence-backed product "
            "diagnoses. Browser credentials remain inside Electron."
        ),
    )
    skill_path = (
        Path(__file__).resolve().parent
        / "skills"
        / "ai-store-brain-analysis"
        / "SKILL.md"
    )
    ctx.register_skill(
        "ai-store-brain-analysis",
        skill_path,
        "Analyze synchronized store metrics and product diagnoses with evidence IDs.",
    )
