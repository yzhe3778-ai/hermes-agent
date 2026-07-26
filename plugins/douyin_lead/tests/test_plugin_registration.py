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
    assert len(ctx.skills) == 1
    name, path, description = ctx.skills[0]
    assert name == "douyin-lead-analysis"
    assert path.name == "SKILL.md"
    assert path.is_file()
    assert "review" in description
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
