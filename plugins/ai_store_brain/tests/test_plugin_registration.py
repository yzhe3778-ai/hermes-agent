from __future__ import annotations

from pathlib import Path

import pytest

from plugins.ai_store_brain import register


class FakeContext:
    def __init__(self) -> None:
        self.cli_commands: list[dict] = []
        self.skills: list[tuple] = []
        self.tools: list[dict] = []

    def register_cli_command(self, **kwargs) -> None:
        self.cli_commands.append(kwargs)

    def register_skill(self, *args) -> None:
        self.skills.append(args)

    def register_tool(self, **kwargs) -> None:
        self.tools.append(kwargs)


def test_plugin_registers_cli_and_skill_without_model_tools() -> None:
    context = FakeContext()

    register(context)

    assert context.tools == []
    assert [command["name"] for command in context.cli_commands] == [
        "ai-store-brain"
    ]
    assert context.skills[0][0] == "ai-store-brain-analysis"
    assert Path(context.skills[0][1]).is_file()
    skill_text = Path(context.skills[0][1]).read_text(encoding="utf-8")
    assert "不要改用 `sqlite3`" in skill_text


def test_repeated_agent_turns_cannot_add_plugin_model_tools() -> None:
    tool_schemas = []

    for _ in range(2):
        context = FakeContext()
        register(context)
        tool_schemas.append(context.tools)

    assert tool_schemas == [[], []]
    manifest = Path(__file__).resolve().parents[1] / "plugin.yaml"
    assert "provides_tools: []" in manifest.read_text(encoding="utf-8")


def test_namespaced_plugin_skill_loads_in_cron_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cron.scheduler import _build_job_prompt
    from hermes_cli import plugins as plugins_module
    from hermes_cli.plugins import PluginManager

    context = FakeContext()
    register(context)
    bare_name, skill_path, description = context.skills[0]
    manager = PluginManager()
    manager._plugin_skills[f"ai-store-brain:{bare_name}"] = {
        "bare_name": bare_name,
        "description": description,
        "path": skill_path,
        "plugin": "ai-store-brain",
    }
    monkeypatch.setattr(plugins_module, "_plugin_manager", manager)
    monkeypatch.setattr(plugins_module, "discover_plugins", lambda: manager)

    prompt = _build_job_prompt(
        {
            "id": "cron-ai-store-brain",
            "name": "AI 店脑巡店",
            "prompt": "只读巡店。",
            "skills": ["ai-store-brain:ai-store-brain-analysis"],
        }
    )

    assert prompt is not None
    assert "你是门店经营分析员" in prompt
    assert "could not be found" not in prompt
