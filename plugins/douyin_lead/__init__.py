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
    """Register local tools, host-owned model adapters, and plugin skills."""

    ctx.register_auxiliary_task(
        key="douyin_lead_analysis",
        display_name="Douyin comment analysis",
        description="Score collected public Douyin comments into traceable demand insights.",
        defaults={
            "provider": "auto",
            "model": "",
            "timeout": 60,
        },
    )
    # Follow the host's active model instead of pinning a specific provider/model.
    # Pinning custom:yunwu/gpt-5.6-luna breaks whenever the user switches main models
    # (the trust gate denies the override and every call silently falls back to
    # deterministic/v1). Using the host default keeps analysis working across model changes.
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
    skill_root = Path(__file__).resolve().parent / "skills"
    ctx.register_skill(
        "douyin-native-profile-id-handoff",
        skill_root / "douyin-native-profile-id-handoff" / "SKILL.md",
        "Resolve one persisted live-room lookup to a verified public Douyin profile and visible ID without messaging.",
    )
    ctx.register_skill(
        "douyin-dm-lead-recommendation",
        skill_root / "douyin-dm-lead-recommendation" / "SKILL.md",
        "Execute one persisted, explicitly approved private-message action with an at-most-once dispatch permit and read-back verification.",
    )
