from __future__ import annotations

from pathlib import Path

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


def test_repeated_agent_turns_cannot_add_plugin_model_tools() -> None:
    tool_schemas = []

    for _ in range(2):
        context = FakeContext()
        register(context)
        tool_schemas.append(context.tools)

    assert tool_schemas == [[], []]
    manifest = Path(__file__).resolve().parents[1] / "plugin.yaml"
    assert "provides_tools: []" in manifest.read_text(encoding="utf-8")
