"""Hermes plugin registration for the bounded Douyin lead workspace."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

from .domain.drafts import ProfileBackedDraftAdapter, configure_runtime_draft_adapter
from .domain.scoring import (
    ProfileBackedLeadIntelligenceAdapter,
    configure_runtime_analysis_adapter,
)
from .tools import register_tools


def _configure_runtime_adapters(llm: Any) -> None:
    configure_runtime_analysis_adapter(ProfileBackedLeadIntelligenceAdapter(llm))
    configure_runtime_draft_adapter(ProfileBackedDraftAdapter(llm))

    # Directory plugins are loaded under hermes_plugins.<slug>, while dashboard
    # APIs import the bundled package through plugins.<slug>. Mirror the
    # host-owned adapters into that canonical package so both entrypoints share
    # the same configured LLM instead of silently selecting deterministic mode.
    if __name__ == "plugins.douyin_lead":
        return
    canonical_scoring = importlib.import_module(
        "plugins.douyin_lead.domain.scoring"
    )
    canonical_drafts = importlib.import_module("plugins.douyin_lead.domain.drafts")
    canonical_scoring.configure_runtime_analysis_adapter(
        canonical_scoring.ProfileBackedLeadIntelligenceAdapter(llm)
    )
    canonical_drafts.configure_runtime_draft_adapter(
        canonical_drafts.ProfileBackedDraftAdapter(llm)
    )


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
    _configure_runtime_adapters(ctx.llm)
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
    ctx.register_skill(
        "douyin-dm-lead-batch",
        skill_root / "douyin-dm-lead-batch" / "SKILL.md",
        "Execute a bounded list of persisted and approved private-message actions sequentially, preserving per-target verification and at-most-once dispatch.",
    )
