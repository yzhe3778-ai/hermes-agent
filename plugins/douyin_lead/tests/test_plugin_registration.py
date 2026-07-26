from pathlib import Path

import yaml

from plugins.douyin_lead import register
from plugins.douyin_lead.domain.drafts import runtime_draft_adapter
from plugins.douyin_lead.domain.scoring import runtime_analysis_adapter
from plugins.douyin_lead.tools.read_tools import TOOL_SPECS


class FakeContext:
    def __init__(self) -> None:
        self.llm = object()
        self.tools: list[dict] = []
        self.skills: list[tuple[str, Path, str]] = []
        self.auxiliary_tasks: list[tuple[str, dict]] = []

    def register_tool(self, **kwargs) -> None:
        self.tools.append(kwargs)

    def register_skill(self, name: str, path: Path, description: str) -> None:
        self.skills.append((name, path, description))

    def register_auxiliary_task(self, key: str, **kwargs) -> None:
        self.auxiliary_tasks.append((key, kwargs))


def test_plugin_registers_bounded_tools_adapters_and_namespaced_skill() -> None:
    ctx = FakeContext()

    register(ctx)

    assert {item["name"] for item in ctx.tools} == {spec.name for spec in TOOL_SPECS}
    assert runtime_analysis_adapter() is not None
    assert runtime_draft_adapter() is not None
    assert {name for name, _path, _description in ctx.skills} == {
        "douyin-lead-analysis",
        "douyin-dm-lead-recommendation",
        "douyin-native-profile-id-handoff",
    }
    for _name, path, _description in ctx.skills:
        assert path.name == "SKILL.md"
        assert path.is_file()
    assert len(ctx.auxiliary_tasks) == 1
    key, task = ctx.auxiliary_tasks[0]
    assert key == "douyin_lead_analysis"
    assert task["defaults"]["provider"] == "auto"
    assert task["defaults"]["model"] == ""


def test_plugin_manifest_lists_every_registered_tool() -> None:
    manifest_path = Path(__file__).resolve().parents[1] / "plugin.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))

    assert set(manifest["provides_tools"]) == {
        spec.name for spec in TOOL_SPECS
    }


def test_profile_and_dm_skills_use_immutable_ids_and_fail_closed() -> None:
    skill_root = Path(__file__).resolve().parents[1] / "skills"
    lookup = (
        skill_root / "douyin-native-profile-id-handoff" / "SKILL.md"
    ).read_text(encoding="utf-8")
    dm = (
        skill_root / "douyin-dm-lead-recommendation" / "SKILL.md"
    ).read_text(encoding="utf-8")

    assert "Accept exactly one immutable `lookup_id`" in lookup
    assert "douyin_lead_claim_profile_lookup" in lookup
    assert "Do not retry automatically" in lookup
    assert "Accept exactly one immutable `action_id`" in dm
    assert "douyin_lead_claim_direct_message_dispatch" in dm
    assert "no path in this Skill may call it again" in dm
    assert "`douyinReply`" in dm
