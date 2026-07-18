"""Hermes plugin registration for the bounded Douyin lead workspace."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .domain.drafts import ProfileBackedDraftAdapter, configure_runtime_draft_adapter
from .domain.scoring import (
    ProfileBackedLeadIntelligenceAdapter,
    configure_runtime_analysis_adapter,
)
from .tools import register_tools


def register(ctx: Any) -> None:
    """Register local tools, host-owned model adapters, and the analysis skill."""

    configure_runtime_analysis_adapter(ProfileBackedLeadIntelligenceAdapter(ctx.llm))
    configure_runtime_draft_adapter(ProfileBackedDraftAdapter(ctx.llm))
    register_tools(ctx)

    skill_path = (
        Path(__file__).resolve().parent / "skills" / "douyin-lead-analysis" / "SKILL.md"
    )
    ctx.register_skill(
        "douyin-lead-analysis",
        skill_path,
        "Analyze normalized Douyin evidence and save explainable scores or knowledge-grounded drafts for human review.",
    )
