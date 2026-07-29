from agent.agent_init import _ensure_desktop_browser_tool_schemas
from tools.desktop_browser_tool import DESKTOP_BROWSER_TOOL_NAMES


def _tool_names(tools: list[dict]) -> set[str]:
    return {tool["function"]["name"] for tool in tools}


def test_desktop_browser_bridge_exposes_existing_browser_tools_without_cdp() -> None:
    tools = _ensure_desktop_browser_tool_schemas(
        [],
        enabled_toolsets=None,
        disabled_toolsets=None,
    )

    assert _tool_names(tools) == set(DESKTOP_BROWSER_TOOL_NAMES)


def test_desktop_browser_bridge_respects_disabled_browser_toolset() -> None:
    tools = _ensure_desktop_browser_tool_schemas(
        [],
        enabled_toolsets=None,
        disabled_toolsets=["browser"],
    )

    assert tools == []


def test_desktop_browser_bridge_respects_explicit_non_browser_toolsets() -> None:
    tools = _ensure_desktop_browser_tool_schemas(
        [],
        enabled_toolsets=["terminal", "file"],
        disabled_toolsets=None,
    )

    assert tools == []
