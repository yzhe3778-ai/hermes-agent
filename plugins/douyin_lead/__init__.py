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

    ctx.register_auxiliary_task(
        key="douyin_lead_analysis",
        display_name="Douyin comment analysis",
        description="Score collected public Douyin comments into traceable demand insights.",
        defaults={
            "provider": "custom:yunwu",
            "model": "gpt-5.6-luna",
            "timeout": 60,
        },
    )
    configure_runtime_analysis_adapter(
        ProfileBackedLeadIntelligenceAdapter(
            ctx.llm,
            provider="custom:yunwu",
            model="gpt-5.6-luna",
        )
    )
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
