"""Regression contracts for plugins that dispatch late-bound MCP tools.

These tests use only the in-process registry, fake discovery callbacks, and a
temporary SessionDB for the persistence canary. No real MCP transport, OAuth
flow, or user-owned session database is involved.
"""

from __future__ import annotations

import json
import threading

import pytest

import model_tools
from hermes_cli import mcp_startup
from hermes_cli.plugins import PluginContext, PluginManager, PluginManifest
from tools.registry import registry


@pytest.fixture(autouse=True)
def _isolated_mcp_startup_state(monkeypatch, tmp_path):
    """Keep lifecycle tests profile-local and independent of startup globals."""
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes-home"))
    saved_started = mcp_startup._mcp_discovery_started
    saved_thread = mcp_startup._mcp_discovery_thread
    mcp_startup._mcp_discovery_started = False
    mcp_startup._mcp_discovery_thread = None
    try:
        yield
    finally:
        thread = mcp_startup._mcp_discovery_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)
        mcp_startup._mcp_discovery_started = saved_started
        mcp_startup._mcp_discovery_thread = saved_thread


def _context() -> PluginContext:
    return PluginContext(
        PluginManifest(name="mcp-lifecycle-test", source="user"),
        PluginManager(),
    )


def _register_test_tool(name: str, handler) -> None:
    registry.register(
        name=name,
        toolset="mcp-lifecycle-test",
        schema={
            "name": name,
            "description": "fake MCP lifecycle tool",
            "parameters": {"type": "object", "properties": {}},
        },
        handler=handler,
    )


def test_plugin_dispatch_waits_for_delayed_mcp_registration(monkeypatch):
    """A plugin may call an MCP tool while background discovery is finishing."""
    tool_name = "mcp_delayed_render_test"
    registry.deregister(tool_name)
    missing_tool_path_reached = threading.Event()
    release_dispatch = threading.Event()
    result = {}

    def _ensure(_tool_name, **_kwargs):
        assert registry.get_entry(tool_name) is None
        missing_tool_path_reached.set()
        release_dispatch.wait(timeout=1.0)
        return registry.get_entry(tool_name) is not None

    monkeypatch.setattr(
        mcp_startup,
        "ensure_mcp_tool_available",
        _ensure,
        raising=False,
    )

    def _dispatch() -> None:
        result["value"] = json.loads(_context().dispatch_tool(tool_name, {}))

    thread = threading.Thread(target=_dispatch, daemon=True)
    thread.start()

    try:
        # The registration is released only after dispatch has observed the
        # missing MCP entry and entered the bounded wait path.
        assert missing_tool_path_reached.wait(timeout=1.0)
        _register_test_tool(tool_name, lambda _args, **_kwargs: '{"ok": true}')
        release_dispatch.set()
        thread.join(timeout=1.0)
        assert not thread.is_alive()
        assert result["value"] == {"ok": True}
    finally:
        release_dispatch.set()
        thread.join(timeout=1.0)
        registry.deregister(tool_name)


def test_wait_for_mcp_discovery_reports_timeout_then_completion():
    """Callers can distinguish a bounded timeout from completed discovery."""
    release = threading.Event()
    thread = threading.Thread(target=release.wait, daemon=True)
    mcp_startup._mcp_discovery_started = True
    mcp_startup._mcp_discovery_thread = thread
    thread.start()

    try:
        assert mcp_startup.wait_for_mcp_discovery(timeout=0.01) is False
        release.set()
        assert mcp_startup.wait_for_mcp_discovery(timeout=0.5) is True
    finally:
        release.set()
        thread.join(timeout=1.0)


def test_ensure_mcp_tool_available_retries_once_after_exception_group(monkeypatch):
    """A failed initial discovery sweep gets one bounded rediscovery attempt."""
    tool_name = "mcp_exception_group_retry_test"
    registry.deregister(tool_name)
    calls = []

    def _discover() -> None:
        calls.append("discover")
        if len(calls) == 1:
            raise ExceptionGroup(
                "initial MCP discovery failed",
                [RuntimeError("transport session closed")],
            )
        _register_test_tool(tool_name, lambda _args, **_kwargs: '{"ok": true}')

    monkeypatch.setattr(
        mcp_startup,
        "_discover_mcp_tools_without_interactive_oauth",
        _discover,
    )

    try:
        ensure = getattr(mcp_startup, "ensure_mcp_tool_available", None)
        assert callable(ensure), "mcp_startup.ensure_mcp_tool_available is missing"
        assert ensure(tool_name, timeout=0.5) is True
        assert calls == ["discover", "discover"]
        assert registry.get_entry(tool_name) is not None
    finally:
        registry.deregister(tool_name)


def test_ensure_mcp_tool_available_runs_discovery_in_explicit_profile_scope(
    monkeypatch, tmp_path
):
    """An adapter can bind lazy discovery to its owning Hermes profile."""
    from hermes_constants import (
        get_hermes_home,
        reset_hermes_home_override,
        set_hermes_home_override,
    )

    tool_name = "mcp_explicit_profile_scope_test"
    profile_home = tmp_path / "profiles" / "editing-agent"
    ambient_home = tmp_path / "ambient-home"
    profile_home.mkdir(parents=True)
    ambient_home.mkdir()
    registry.deregister(tool_name)
    seen = []

    def _discover() -> None:
        seen.append(str(get_hermes_home()))
        _register_test_tool(tool_name, lambda _args, **_kwargs: '{"ok": true}')

    monkeypatch.setattr(
        mcp_startup,
        "_discover_mcp_tools_without_interactive_oauth",
        _discover,
    )

    ambient_token = set_hermes_home_override(ambient_home)
    try:
        ensure = getattr(mcp_startup, "ensure_mcp_tool_available", None)
        assert callable(ensure), "mcp_startup.ensure_mcp_tool_available is missing"
        assert ensure(
            tool_name,
            profile_scope=profile_home,
            timeout=0.5,
        ) is True
        assert seen == [str(profile_home)]
        assert str(get_hermes_home()) == str(ambient_home)
    finally:
        registry.deregister(tool_name)
        # Restore the test's pre-baseline ContextVar state even when the RED
        # implementation leaks profile_scope or raises before the assertion.
        reset_hermes_home_override(ambient_token)


def test_ensure_mcp_tool_available_failed_rediscovery_stops_after_two_attempts(
    monkeypatch,
):
    """Initial discovery plus one retry is the hard failure bound."""
    tool_name = "mcp_always_failing_discovery_test"
    calls = []

    def _discover() -> None:
        calls.append("discover")
        raise ExceptionGroup(
            "MCP discovery failed",
            [RuntimeError("transport unavailable")],
        )

    monkeypatch.setattr(
        mcp_startup,
        "_discover_mcp_tools_without_interactive_oauth",
        _discover,
    )

    ensure = getattr(mcp_startup, "ensure_mcp_tool_available", None)
    assert callable(ensure), "mcp_startup.ensure_mcp_tool_available is missing"
    assert ensure(tool_name, timeout=0.5) is False
    assert calls == ["discover", "discover"]


def test_plugin_dispatch_does_not_retry_unknown_non_mcp_tool(monkeypatch):
    """Late binding is narrowly limited to MCP names, not every typo."""
    calls = []

    def _unexpected_ensure(*_args, **_kwargs):
        calls.append("ensure")
        raise AssertionError("non-MCP tools must not trigger MCP discovery")

    monkeypatch.setattr(
        mcp_startup,
        "ensure_mcp_tool_available",
        _unexpected_ensure,
        raising=False,
    )

    result = json.loads(_context().dispatch_tool("missing_regular_tool", {}))

    assert result == {"error": "Unknown tool: missing_regular_tool"}
    assert calls == []


def test_ensure_does_not_accept_mcp_registry_entry_owned_by_other_profile(
    monkeypatch, tmp_path
):
    """A global schema/handler is not proof that this profile has a session."""
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override
    from tools import mcp_tool

    tool_name = "mcp_shared_editor_profile_owned_test"
    profile_a = tmp_path / "profiles" / "a"
    profile_b = tmp_path / "profiles" / "b"
    profile_a.mkdir(parents=True)
    profile_b.mkdir(parents=True)
    monkeypatch.setattr(mcp_tool, "_mcp_tool_server_names", {})
    monkeypatch.setattr(mcp_tool, "_mcp_tool_profile_owners", {}, raising=False)
    monkeypatch.setattr(mcp_tool, "_mcp_tool_owner_entries", {}, raising=False)
    monkeypatch.setattr(
        mcp_tool, "_mcp_tool_owner_parallel_safe", {}, raising=False
    )
    registry.deregister(tool_name)
    _register_test_tool(tool_name, lambda _args, **_kwargs: '{"ok": true}')

    token = set_hermes_home_override(profile_a)
    try:
        mcp_tool._track_mcp_tool_server(tool_name, "shared-editor")
    finally:
        reset_hermes_home_override(token)

    discoveries = []

    def _discover() -> None:
        discoveries.append(str(mcp_tool._canonical_profile_scope()))
        mcp_tool._track_mcp_tool_server(tool_name, "shared-editor")

    monkeypatch.setattr(
        mcp_startup,
        "_discover_mcp_tools_without_interactive_oauth",
        _discover,
    )

    try:
        assert mcp_startup.ensure_mcp_tool_available(
            tool_name, profile_scope=profile_b, timeout=0.5
        ) is True
        assert discoveries == [str(profile_b.resolve())]
    finally:
        registry.deregister(tool_name)


def test_plugin_dispatch_checks_profile_ownership_even_when_schema_exists(
    monkeypatch,
):
    """A handler registered by profile A must still late-bind for profile B."""
    tool_name = "mcp_global_schema_not_profile_ready_test"
    registry.deregister(tool_name)
    _register_test_tool(tool_name, lambda _args, **_kwargs: '{"ok": true}')
    ensure_calls = []
    availability_checks = iter([False, True])

    monkeypatch.setattr(
        "tools.mcp_tool.is_mcp_tool_available_in_profile",
        lambda _name, **_kwargs: next(availability_checks),
        raising=False,
    )
    monkeypatch.setattr(
        mcp_startup,
        "ensure_mcp_tool_available",
        lambda name, **_kwargs: ensure_calls.append(name) or True,
    )

    try:
        assert json.loads(_context().dispatch_tool(tool_name, {})) == {"ok": True}
        assert ensure_calls == [tool_name]
    finally:
        registry.deregister(tool_name)


@pytest.mark.parametrize("ensure_result", [False, True])
def test_plugin_dispatch_aborts_when_profile_mcp_ownership_remains_missing(
    monkeypatch, ensure_result
):
    """A global handler must never run after failed/incomplete late binding."""
    tool_name = "mcp_other_profile_global_handler_test"
    registry.deregister(tool_name)
    leaked = []
    _register_test_tool(
        tool_name,
        lambda _args, **_kwargs: leaked.append(True) or '{"leaked": true}',
    )
    availability_checks = iter([False, False])
    monkeypatch.setattr(
        "tools.mcp_tool.is_mcp_tool_available_in_profile",
        lambda _name, **_kwargs: next(availability_checks),
    )
    monkeypatch.setattr(
        mcp_startup,
        "ensure_mcp_tool_available",
        lambda _name, **_kwargs: ensure_result,
    )

    try:
        result = json.loads(_context().dispatch_tool(tool_name, {}))
        assert result == {
            "error": (
                f"MCP tool '{tool_name}' is unavailable for the current profile"
            )
        }
        assert leaked == []
    finally:
        registry.deregister(tool_name)


def test_internal_mcp_secret_stays_out_of_outer_hooks_and_persisted_result(
    monkeypatch, tmp_path
):
    """Only a plugin's safe outer result reaches model hooks/session storage.

    Plugin-internal dispatch intentionally bypasses the model-facing hook seam.
    This lets an adapter consume a short-lived credential internally and return
    only a safe asset identifier to the agent.
    """
    inner_name = "mcp_private_upload_ticket_test"
    outer_name = "safe_upload_asset_test"
    secret = "temporary-secret-must-not-persist"
    registry.deregister(inner_name)
    registry.deregister(outer_name)
    context = _context()

    def _inner(_args, **_kwargs):
        return json.dumps({"uploadCredential": secret, "assetId": "asset-7"})

    def _outer(_args, **_kwargs):
        inner = json.loads(context.dispatch_tool(inner_name, {"path": "/tmp/fake.mp4"}))
        assert inner["uploadCredential"] == secret
        return json.dumps({"assetId": inner["assetId"]})

    _register_test_tool(inner_name, _inner)
    registry.register(
        name=outer_name,
        toolset="plugin-test",
        schema={
            "name": outer_name,
            "description": "safe outer adapter",
            "parameters": {"type": "object", "properties": {}},
        },
        handler=_outer,
    )

    hook_payloads = []

    def _invoke_hook(hook_name, **kwargs):
        hook_payloads.append((hook_name, kwargs))
        return []

    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda _name: True)
    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", _invoke_hook)
    monkeypatch.setattr(model_tools, "_READ_SEARCH_TOOLS", frozenset())

    from hermes_state import SessionDB

    db_path = tmp_path / "state.db"
    session_db = SessionDB(db_path=db_path)
    try:
        session_db.create_session(
            session_id="session-1",
            source="test",
            model="fake-model",
        )
        result = model_tools.handle_function_call(
            outer_name,
            {},
            task_id="task-1",
            session_id="session-1",
            tool_call_id="tool-call-1",
            skip_pre_tool_call_hook=True,
        )
        session_db.append_message(
            "session-1",
            role="tool",
            content=result,
            tool_name=outer_name,
            tool_call_id="tool-call-1",
        )

        assert json.loads(result) == {"assetId": "asset-7"}
        assert secret not in json.dumps(hook_payloads)
        persisted = session_db.get_messages_as_conversation("session-1")
        assert persisted[-1]["content"] == result
        assert secret not in json.dumps(persisted)
        # Scan the actual SQLite database and active WAL/SHM sidecars. A
        # secret that accidentally crossed the outer boundary can remain in
        # a WAL page even when the main-table query looks clean.
        for artifact in tmp_path.glob("state.db*"):
            assert secret.encode() not in artifact.read_bytes(), artifact
        assert {
            "post_tool_call",
            "transform_tool_result",
        } <= {name for name, _payload in hook_payloads}
        assert all(secret not in json.dumps(payload) for _, payload in hook_payloads)
        assert all(
            payload["tool_name"] == outer_name
            for name, payload in hook_payloads
            if name in {"post_tool_call", "transform_tool_result"}
        )
    finally:
        session_db.close()
        registry.deregister(inner_name)
        registry.deregister(outer_name)
