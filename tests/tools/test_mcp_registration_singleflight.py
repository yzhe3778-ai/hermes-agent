"""Concurrency contracts for profile-scoped MCP server registration."""

from __future__ import annotations

import asyncio
import json
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from hermes_constants import (
    get_hermes_home,
    reset_hermes_home_override,
    set_hermes_home_override,
)
from tools import mcp_tool
from tools.registry import registry


_REAL_REGISTER_SERVER_TOOLS = mcp_tool._register_server_tools


@pytest.fixture(autouse=True)
def _isolated_fake_mcp_runtime(monkeypatch):
    """Use fresh runtime state without clearing process-owned MCP globals."""
    monkeypatch.setattr(mcp_tool, "_mcp_loop", None)
    monkeypatch.setattr(mcp_tool, "_mcp_thread", None)
    monkeypatch.setattr(mcp_tool, "_servers", {})
    monkeypatch.setattr(mcp_tool, "_server_profile_scopes", {})
    monkeypatch.setattr(mcp_tool, "_legacy_server_alias_scopes", {})
    monkeypatch.setattr(mcp_tool, "_server_connecting", set())
    monkeypatch.setattr(mcp_tool, "_server_connect_errors", {})
    monkeypatch.setattr(mcp_tool, "_mcp_tool_server_names", {})
    monkeypatch.setattr(mcp_tool, "_mcp_tool_profile_owners", {})
    monkeypatch.setattr(mcp_tool, "_mcp_tool_owner_entries", {}, raising=False)
    monkeypatch.setattr(mcp_tool, "_mcp_tool_owner_parallel_safe", {}, raising=False)
    monkeypatch.setattr(mcp_tool, "_parallel_safe_servers", set())
    monkeypatch.setattr(mcp_tool, "_server_error_counts", {})
    monkeypatch.setattr(mcp_tool, "_server_breaker_opened_at", {})
    monkeypatch.setattr(mcp_tool, "_stdio_pids", {})
    monkeypatch.setattr(mcp_tool, "_stdio_pgids", {})
    monkeypatch.setattr(mcp_tool, "_orphan_stdio_pids", set())
    monkeypatch.setattr(mcp_tool, "_MCP_AVAILABLE", True)
    monkeypatch.setattr(mcp_tool, "_filter_suspicious_mcp_servers", lambda cfg: cfg)
    monkeypatch.setattr(mcp_tool, "_register_server_tools", lambda *_a, **_k: [])
    try:
        yield
    finally:
        # Stops only the fresh loop installed above. pytest's monkeypatch
        # teardown then restores every process-owned container and loop.
        mcp_tool._servers.clear()
        mcp_tool._server_connecting.clear()
        mcp_tool._stop_mcp_loop()


def _fake_server(name: str, ordinal: int):
    return SimpleNamespace(
        name=name,
        session=object(),
        _registered_tool_names=[],
        ordinal=ordinal,
    )


def test_concurrent_registration_same_profile_uses_one_session_and_loop(
    monkeypatch, tmp_path
):
    profile_home = tmp_path / "profiles" / "editing-agent"
    profile_home.mkdir(parents=True)
    connect_calls = []
    created_sessions = []
    connect_started = threading.Event()
    follower_arrived = threading.Event()
    release_leader = threading.Event()
    registered_name = "mcp_fake_editor_ready"

    def _register_fake_result(_name, server, _config):
        server._registered_tool_names = [registered_name]
        return [registered_name]

    async def _connect(name, _config):
        session = object()
        created_sessions.append(session)
        connect_calls.append(
            {
                "home": str(get_hermes_home()),
                "loop": id(asyncio.get_running_loop()),
            }
        )
        connect_started.set()
        while not release_leader.is_set():
            await asyncio.sleep(0.005)
        server = _fake_server(name, len(connect_calls))
        server.session = session
        return server

    monkeypatch.setattr(mcp_tool, "_connect_server", _connect)
    monkeypatch.setattr(mcp_tool, "_register_server_tools", _register_fake_result)

    def _filter_and_mark_follower(config):
        # register_mcp_servers calls this before it checks/joins the
        # single-flight key. The event proves the follower reached that
        # decision path, so the blocked assertion below is deterministic.
        if threading.current_thread().name == "mcp-registration-follower":
            follower_arrived.set()
        return config

    monkeypatch.setattr(
        mcp_tool,
        "_filter_suspicious_mcp_servers",
        _filter_and_mark_follower,
    )
    errors = []
    results = {}

    def _register(label: str) -> None:
        token = set_hermes_home_override(profile_home)
        try:
            results[label] = mcp_tool.register_mcp_servers(
                {"fake-editor": {"url": "https://invalid.test/mcp"}}
            )
        except BaseException as exc:  # surfaced by the assertion below
            errors.append(exc)
        finally:
            reset_hermes_home_override(token)

    leader = threading.Thread(
        target=_register,
        args=("leader",),
        name="mcp-registration-leader",
    )
    follower = None
    try:
        leader.start()
        assert connect_started.wait(timeout=1.0)
        follower = threading.Thread(
            target=_register,
            args=("follower",),
            name="mcp-registration-follower",
        )
        follower.start()

        # A follower for the same (profile, server) key must join the leader's
        # in-flight registration instead of returning an empty early snapshot.
        assert follower_arrived.wait(timeout=1.0)
        assert follower.is_alive()
        assert "follower" not in results
    finally:
        release_leader.set()
        leader.join(timeout=2.0)
        if follower is not None:
            follower.join(timeout=2.0)

    threads = [leader, follower]

    assert not errors
    assert all(not thread.is_alive() for thread in threads)
    assert connect_calls == [
        {"home": str(profile_home), "loop": connect_calls[0]["loop"]}
    ]
    assert results == {
        "leader": [registered_name],
        "follower": [registered_name],
    }
    assert len(created_sessions) == 1
    assert len({id(session) for session in created_sessions}) == 1


def test_same_server_name_has_isolated_sessions_across_profiles(
    monkeypatch, tmp_path
):
    profile_a = tmp_path / "profiles" / "editing-agent-a"
    profile_b = tmp_path / "profiles" / "editing-agent-b"
    profile_a.mkdir(parents=True)
    profile_b.mkdir(parents=True)
    connect_calls = []
    tool_name = "mcp_fake_editor_profile_identity"

    class _Session:
        def __init__(self, profile_label):
            self.profile_label = profile_label

        async def call_tool(self, _name, arguments=None):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text=self.profile_label)],
                structuredContent=None,
            )

    async def _connect(name, _config):
        profile_label = str(get_hermes_home())
        session = _Session(profile_label)
        connect_calls.append(
            {
                "home": profile_label,
                "loop": id(asyncio.get_running_loop()),
                "session": session,
            }
        )
        return SimpleNamespace(
            name=name,
            session=session,
            _tools=[
                SimpleNamespace(
                    name="profile_identity",
                    description="return owning fake profile",
                    inputSchema={"type": "object", "properties": {}},
                )
            ],
            _registered_tool_names=[],
            _rpc_lock=asyncio.Lock(),
            tool_timeout=1.0,
            initialize_result=None,
        )

    monkeypatch.setattr(mcp_tool, "_connect_server", _connect)
    monkeypatch.setattr(
        mcp_tool,
        "_register_server_tools",
        _REAL_REGISTER_SERVER_TOOLS,
    )

    try:
        for profile_home in (profile_a, profile_b):
            token = set_hermes_home_override(profile_home)
            try:
                mcp_tool.register_mcp_servers(
                    {"fake-editor": {"url": "https://invalid.test/mcp"}}
                )
            finally:
                reset_hermes_home_override(token)

        assert [call["home"] for call in connect_calls] == [
            str(profile_a),
            str(profile_b),
        ]
        assert len({id(call["session"]) for call in connect_calls}) == 2
        assert len({call["loop"] for call in connect_calls}) == 1

        routed = []
        # A -> B -> A proves the second registration neither aliases nor
        # overwrites the first profile's still-live session.
        for profile_home in (profile_a, profile_b, profile_a):
            token = set_hermes_home_override(profile_home)
            try:
                routed.append(
                    json.loads(registry.dispatch(tool_name, {}))["result"]
                )
            finally:
                reset_hermes_home_override(token)
        assert routed == [str(profile_a), str(profile_b), str(profile_a)]
    finally:
        registry.deregister(tool_name)
        mcp_tool._forget_mcp_tool_server(tool_name)


def test_ambient_and_context_override_same_home_share_registration_flight(
    monkeypatch, tmp_path
):
    """Equivalent ways of selecting one HERMES_HOME have one canonical key."""
    profile_home = tmp_path / "profiles" / "editing-agent"
    profile_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(profile_home))
    connect_started = threading.Event()
    follower_arrived = threading.Event()
    release_leader = threading.Event()
    connect_calls = []
    results = {}
    registered_name = "mcp_fake_editor_canonical_scope"

    async def _connect(name, _config):
        connect_calls.append((str(get_hermes_home()), id(asyncio.get_running_loop())))
        connect_started.set()
        while not release_leader.is_set():
            await asyncio.sleep(0.005)
        return _fake_server(name, len(connect_calls))

    def _register_fake_result(_name, server, _config):
        server._registered_tool_names = [registered_name]
        return [registered_name]

    def _filter_and_mark_follower(config):
        if threading.current_thread().name == "canonical-scope-follower":
            follower_arrived.set()
        return config

    monkeypatch.setattr(mcp_tool, "_connect_server", _connect)
    monkeypatch.setattr(mcp_tool, "_register_server_tools", _register_fake_result)
    monkeypatch.setattr(
        mcp_tool, "_filter_suspicious_mcp_servers", _filter_and_mark_follower
    )

    def _ambient_leader() -> None:
        results["ambient"] = mcp_tool.register_mcp_servers(
            {"fake-editor": {"url": "https://invalid.test/mcp"}}
        )

    def _override_follower() -> None:
        token = set_hermes_home_override(profile_home)
        try:
            results["override"] = mcp_tool.register_mcp_servers(
                {"fake-editor": {"url": "https://invalid.test/mcp"}}
            )
        finally:
            reset_hermes_home_override(token)

    leader = threading.Thread(target=_ambient_leader, name="canonical-scope-leader")
    follower = threading.Thread(
        target=_override_follower, name="canonical-scope-follower"
    )
    try:
        leader.start()
        assert connect_started.wait(timeout=1.0)
        follower.start()
        assert follower_arrived.wait(timeout=1.0)
        assert follower.is_alive()
    finally:
        release_leader.set()
        leader.join(timeout=2.0)
        follower.join(timeout=2.0)

    assert not leader.is_alive()
    assert not follower.is_alive()
    assert len(connect_calls) == 1
    assert connect_calls[0][0] == str(profile_home)
    assert results == {
        "ambient": [registered_name],
        "override": [registered_name],
    }


def test_shared_tool_deregistration_keeps_other_profile_owner(
    monkeypatch, tmp_path
):
    """Dropping profile B cannot remove profile A's still-routable handler."""
    profile_a = tmp_path / "profiles" / "a"
    profile_b = tmp_path / "profiles" / "b"
    profile_a.mkdir(parents=True)
    profile_b.mkdir(parents=True)
    monkeypatch.setattr(mcp_tool, "_register_server_tools", _REAL_REGISTER_SERVER_TOOLS)
    tool_name = "mcp_shared_editor_identity"

    class _Session:
        def __init__(self, label):
            self.label = label

        async def call_tool(self, _name, arguments=None):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text=self.label)],
                structuredContent=None,
            )

    async def _connect(name, _config):
        label = str(get_hermes_home())
        return SimpleNamespace(
            name=name,
            session=_Session(label),
            _tools=[
                SimpleNamespace(
                    name="identity",
                    description="profile identity",
                    inputSchema={"type": "object", "properties": {}},
                )
            ],
            _registered_tool_names=[],
            _rpc_lock=asyncio.Lock(),
            tool_timeout=1.0,
            initialize_result=None,
        )

    monkeypatch.setattr(mcp_tool, "_connect_server", _connect)
    servers = {}
    try:
        for profile in (profile_a, profile_b):
            token = set_hermes_home_override(profile)
            try:
                mcp_tool.register_mcp_servers(
                    {"shared-editor": {"url": "https://invalid.test/mcp"}}
                )
                servers[profile] = mcp_tool._get_server_locked("shared-editor")
            finally:
                reset_hermes_home_override(token)

        token = set_hermes_home_override(profile_b)
        try:
            mcp_tool.MCPServerTask._deregister_tools(servers[profile_b])
        finally:
            reset_hermes_home_override(token)

        assert registry.get_entry(tool_name) is not None
        token = set_hermes_home_override(profile_a)
        try:
            assert json.loads(registry.dispatch(tool_name, {}))["result"] == str(
                profile_a
            )
            mcp_tool.MCPServerTask._deregister_tools(servers[profile_a])
        finally:
            reset_hermes_home_override(token)
        assert registry.get_entry(tool_name) is None
    finally:
        registry.deregister(tool_name)


def test_shared_tool_deregistration_keeps_other_server_in_same_profile(
    tmp_path,
):
    """Ownership is keyed by both profile and server, not profile alone."""
    profile = tmp_path / "profiles" / "editing-agent"
    profile.mkdir(parents=True)
    tool_name = "mcp_same_profile_shared_tool"
    registry.deregister(tool_name)
    registry.register(
        name=tool_name,
        toolset="mcp-shared",
        schema={
            "name": tool_name,
            "description": "shared collision test",
            "parameters": {"type": "object", "properties": {}},
        },
        handler=lambda _args, **_kwargs: '{"ok": true}',
    )

    token = set_hermes_home_override(profile)
    try:
        mcp_tool._track_mcp_tool_server(tool_name, "server-a")
        mcp_tool._track_mcp_tool_server(tool_name, "server-b")
        server_b = SimpleNamespace(
            name="server-b",
            _registered_tool_names=[tool_name],
        )
        mcp_tool.MCPServerTask._deregister_tools(server_b)

        assert registry.get_entry(tool_name) is not None
        assert mcp_tool._mcp_tool_profile_owners[tool_name] == {
            (str(profile.resolve()), "server-a")
        }
    finally:
        reset_hermes_home_override(token)
        registry.deregister(tool_name)


def test_dynamic_refresh_removal_keeps_other_profile_registration(
    monkeypatch, tmp_path
):
    """list_changed removes only the notifying profile/server owner."""
    profile_a = tmp_path / "profiles" / "a"
    profile_b = tmp_path / "profiles" / "b"
    profile_a.mkdir(parents=True)
    profile_b.mkdir(parents=True)
    monkeypatch.setattr(mcp_tool, "_register_server_tools", _REAL_REGISTER_SERVER_TOOLS)
    tool_name = "mcp_shared_editor_identity"

    class _Session:
        def __init__(self, label):
            self.label = label
            self.list_tools = None

        async def call_tool(self, _name, arguments=None):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text=self.label)],
                structuredContent=None,
            )

    async def _connect(name, _config):
        label = str(get_hermes_home())
        return SimpleNamespace(
            name=name,
            session=_Session(label),
            _tools=[
                SimpleNamespace(
                    name="identity",
                    description="profile identity",
                    inputSchema={"type": "object", "properties": {}},
                )
            ],
            _registered_tool_names=[],
            _rpc_lock=asyncio.Lock(),
            _refresh_lock=asyncio.Lock(),
            _config={},
            tool_timeout=1.0,
            initialize_result=None,
            _advertises_tools=lambda: True,
        )

    monkeypatch.setattr(mcp_tool, "_connect_server", _connect)
    servers = {}
    try:
        for profile in (profile_a, profile_b):
            token = set_hermes_home_override(profile)
            try:
                mcp_tool.register_mcp_servers(
                    {"shared-editor": {"url": "https://invalid.test/mcp"}}
                )
                servers[profile] = mcp_tool._get_server_locked("shared-editor")
            finally:
                reset_hermes_home_override(token)

        servers[profile_b].session.list_tools = AsyncMock(
            return_value=SimpleNamespace(tools=[])
        )
        token = set_hermes_home_override(profile_b)
        try:
            asyncio.run(mcp_tool.MCPServerTask._refresh_tools(servers[profile_b]))
        finally:
            reset_hermes_home_override(token)

        assert registry.get_entry(tool_name) is not None
        token = set_hermes_home_override(profile_a)
        try:
            assert json.loads(registry.dispatch(tool_name, {}))["result"] == str(
                profile_a
            )
        finally:
            reset_hermes_home_override(token)
    finally:
        registry.deregister(tool_name)


def test_overlapping_server_removal_restores_surviving_handler(
    monkeypatch, tmp_path
):
    """Removing the active collision owner restores the prior owner's entry."""
    profile = tmp_path / "profiles" / "editing-agent"
    profile.mkdir(parents=True)
    monkeypatch.setattr(mcp_tool, "_register_server_tools", _REAL_REGISTER_SERVER_TOOLS)
    tool_name = "mcp_same_name_identity"

    class _Session:
        def __init__(self, label):
            self.label = label

        async def call_tool(self, _name, arguments=None):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text=self.label)],
                structuredContent=None,
            )

    async def _connect(name, _config):
        return SimpleNamespace(
            name=name,
            session=_Session(name),
            _tools=[
                SimpleNamespace(
                    name="identity",
                    description=f"identity from {name}",
                    inputSchema={"type": "object", "properties": {}},
                )
            ],
            _registered_tool_names=[],
            _rpc_lock=asyncio.Lock(),
            tool_timeout=1.0,
            initialize_result=None,
        )

    monkeypatch.setattr(mcp_tool, "_connect_server", _connect)
    token = set_hermes_home_override(profile)
    try:
        mcp_tool.register_mcp_servers(
            {
                "same-name": {"url": "https://invalid.test/a"},
                "same_name": {"url": "https://invalid.test/b"},
            }
        )
        active = json.loads(registry.dispatch(tool_name, {}))["result"]
        assert active == "same_name"

        removed = mcp_tool._get_server_locked("same_name")
        mcp_tool.MCPServerTask._deregister_tools(removed)

        assert registry.get_entry(tool_name) is not None
        assert json.loads(registry.dispatch(tool_name, {}))["result"] == "same-name"
        assert registry.get_entry(tool_name).schema["description"] == (
            "identity from same-name"
        )
    finally:
        reset_hermes_home_override(token)
        registry.deregister(tool_name)


def test_three_owner_restoration_keeps_entry_provenance_and_parallel_aligned(
    monkeypatch, tmp_path
):
    """Every restored surface derives from one ordered latest owner."""
    profile = tmp_path / "profiles" / "editing-agent"
    profile.mkdir(parents=True)
    monkeypatch.setattr(mcp_tool, "_register_server_tools", _REAL_REGISTER_SERVER_TOOLS)
    tool_name = "mcp_same_name_identity"
    scope = str(profile.resolve())

    class _Session:
        def __init__(self, label):
            self.label = label

        async def call_tool(self, _name, arguments=None):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text=self.label)],
                structuredContent=None,
            )

    async def _connect(name, _config):
        return SimpleNamespace(
            name=name,
            session=_Session(name),
            _tools=[
                SimpleNamespace(
                    name="identity",
                    description=f"schema:{name}",
                    inputSchema={"type": "object", "properties": {}},
                )
            ],
            _registered_tool_names=[],
            _rpc_lock=asyncio.Lock(),
            tool_timeout=1.0,
            initialize_result=None,
        )

    monkeypatch.setattr(mcp_tool, "_connect_server", _connect)
    token = set_hermes_home_override(profile)
    try:
        configs = [
            ("same-name", False),
            ("same_name", True),
            ("same name", False),
        ]
        servers = {}
        for server_name, parallel_safe in configs:
            mcp_tool.register_mcp_servers({
                server_name: {
                    "url": f"https://invalid.test/{len(servers)}",
                    "supports_parallel_tool_calls": parallel_safe,
                }
            })
            servers[server_name] = mcp_tool._get_server_locked(server_name)

        def _assert_active(server_name: str, parallel_safe: bool) -> None:
            entry = registry.get_entry(tool_name)
            assert entry is not None
            assert json.loads(registry.dispatch(tool_name, {}))["result"] == server_name
            assert entry.schema["description"] == f"schema:{server_name}"
            assert mcp_tool._get_active_mcp_tool_owner(tool_name) == (
                scope,
                server_name,
            )
            assert mcp_tool.is_mcp_tool_parallel_safe(tool_name) is parallel_safe

        _assert_active("same name", False)
        mcp_tool.MCPServerTask._deregister_tools(servers["same name"])
        _assert_active("same_name", True)
        mcp_tool.MCPServerTask._deregister_tools(servers["same_name"])
        _assert_active("same-name", False)
    finally:
        reset_hermes_home_override(token)
        registry.deregister(tool_name)


def test_profile_projection_routes_handler_schema_and_check_cache(
    monkeypatch, tmp_path
):
    """One global MCP entry projects the current profile's complete owner."""
    from tools.registry import invalidate_check_fn_cache

    profile_a = tmp_path / "profiles" / "a"
    profile_b = tmp_path / "profiles" / "b"
    profile_c = tmp_path / "profiles" / "c"
    for profile in (profile_a, profile_b, profile_c):
        profile.mkdir(parents=True)
    monkeypatch.setattr(mcp_tool, "_register_server_tools", _REAL_REGISTER_SERVER_TOOLS)
    tool_name = "mcp_same_name_identity"
    checks = {"same-name": True, "same_name": False}
    check_calls = {"same-name": 0, "same_name": 0}

    class _Session:
        def __init__(self, label):
            self.label = label

        async def call_tool(self, _name, arguments=None):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text=self.label)],
                structuredContent=None,
            )

    async def _connect(name, _config):
        return SimpleNamespace(
            name=name,
            session=_Session(name),
            _tools=[
                SimpleNamespace(
                    name="identity",
                    description=f"schema:{name}",
                    inputSchema={"type": "object", "properties": {}},
                )
            ],
            _registered_tool_names=[],
            _rpc_lock=asyncio.Lock(),
            tool_timeout=1.0,
            initialize_result=None,
        )

    def _profile_check(server_name):
        def _check():
            check_calls[server_name] += 1
            return checks[server_name]

        return _check

    monkeypatch.setattr(mcp_tool, "_connect_server", _connect)
    monkeypatch.setattr(mcp_tool, "_make_check_fn", _profile_check)
    invalidate_check_fn_cache()
    try:
        for profile, server_name in (
            (profile_a, "same-name"),
            (profile_b, "same_name"),
        ):
            token = set_hermes_home_override(profile)
            try:
                mcp_tool.register_mcp_servers(
                    {server_name: {"url": "https://invalid.test/mcp"}}
                )
            finally:
                reset_hermes_home_override(token)

        token = set_hermes_home_override(profile_a)
        try:
            assert json.loads(registry.dispatch(tool_name, {}))["result"] == "same-name"
            definitions = registry.get_definitions({tool_name})
            assert definitions[0]["function"]["description"] == "schema:same-name"
        finally:
            reset_hermes_home_override(token)

        token = set_hermes_home_override(profile_b)
        try:
            assert json.loads(registry.dispatch(tool_name, {}))["result"] == "same_name"
            # A's cached True must not expose B's check-failing tool.
            assert registry.get_definitions({tool_name}) == []
            assert check_calls == {"same-name": 1, "same_name": 1}
            checks["same_name"] = True
            invalidate_check_fn_cache()
            definitions = registry.get_definitions({tool_name})
            assert definitions[0]["function"]["description"] == "schema:same_name"
        finally:
            reset_hermes_home_override(token)

        token = set_hermes_home_override(profile_c)
        try:
            assert registry.get_definitions({tool_name}) == []
            assert "unavailable for the current profile" in json.loads(
                registry.dispatch(tool_name, {})
            )["error"]
        finally:
            reset_hermes_home_override(token)
    finally:
        invalidate_check_fn_cache()
        registry.deregister(tool_name)


def test_existing_tool_names_snapshots_servers_under_lock(
    monkeypatch, tmp_path
):
    """Cross-profile mutation cannot race the active-profile iteration."""
    profile_a = tmp_path / "profiles" / "a"
    profile_b = tmp_path / "profiles" / "b"
    profile_a.mkdir(parents=True)
    profile_b.mkdir(parents=True)
    observed = {"unlocked_items": False}

    class _LockCheckingServers(dict):
        def items(self):
            acquired = mcp_tool._lock.acquire(blocking=False)
            if acquired:
                observed["unlocked_items"] = True
                mcp_tool._lock.release()
            return super().items()

    servers = _LockCheckingServers({
        (str(profile_a.resolve()), "editor-a"): SimpleNamespace(
            _registered_tool_names=["mcp_editor_a_ready"]
        )
    })
    monkeypatch.setattr(mcp_tool, "_servers", servers)
    stop = threading.Event()

    def _mutate_other_profile():
        key = (str(profile_b.resolve()), "editor-b")
        while not stop.is_set():
            with mcp_tool._lock:
                servers[key] = SimpleNamespace(
                    _registered_tool_names=["mcp_editor_b_ready"]
                )
                servers.pop(key, None)

    mutator = threading.Thread(target=_mutate_other_profile, daemon=True)
    mutator.start()
    token = set_hermes_home_override(profile_a)
    try:
        assert mcp_tool._existing_tool_names() == ["mcp_editor_a_ready"]
        assert observed["unlocked_items"] is False
    finally:
        reset_hermes_home_override(token)
        stop.set()
        mutator.join(timeout=1.0)


def test_model_tool_definition_cache_is_profile_scoped(monkeypatch, tmp_path):
    """Quiet-mode schema memoization cannot reuse profile A's projection in B."""
    import model_tools

    profile_a = tmp_path / "profiles" / "a"
    profile_b = tmp_path / "profiles" / "b"
    profile_a.mkdir(parents=True)
    profile_b.mkdir(parents=True)

    def _compute(*_args, **_kwargs):
        label = str(get_hermes_home())
        return [{"type": "function", "function": {"name": label}}]

    monkeypatch.setattr(model_tools, "_compute_tool_definitions", _compute)
    model_tools._clear_tool_defs_cache()
    resolved = []
    try:
        for profile in (profile_a, profile_b, profile_a):
            token = set_hermes_home_override(profile)
            try:
                definitions = model_tools.get_tool_definitions(quiet_mode=True)
                resolved.append(definitions[0]["function"]["name"])
            finally:
                reset_hermes_home_override(token)
        assert resolved == [str(profile_a), str(profile_b), str(profile_a)]
    finally:
        model_tools._clear_tool_defs_cache()


def test_profile_projection_includes_current_owner_toolset_only(
    monkeypatch, tmp_path
):
    """Raw server aliases resolve only their current-profile owner entry."""
    import model_tools

    profile_a = tmp_path / "profiles" / "a"
    profile_b = tmp_path / "profiles" / "b"
    profile_a.mkdir(parents=True)
    profile_b.mkdir(parents=True)
    monkeypatch.setattr(mcp_tool, "_register_server_tools", _REAL_REGISTER_SERVER_TOOLS)
    tool_name = "mcp_same_name_identity"

    class _Session:
        def __init__(self, label):
            self.label = label

        async def call_tool(self, _name, arguments=None):
            return SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text=self.label)],
                structuredContent=None,
            )

    async def _connect(name, _config):
        return SimpleNamespace(
            name=name,
            session=_Session(name),
            _tools=[
                SimpleNamespace(
                    name="identity",
                    description=f"schema:{name}",
                    inputSchema={"type": "object", "properties": {}},
                )
            ],
            _registered_tool_names=[],
            _rpc_lock=asyncio.Lock(),
            tool_timeout=1.0,
            initialize_result=None,
        )

    monkeypatch.setattr(mcp_tool, "_connect_server", _connect)
    model_tools._clear_tool_defs_cache()
    try:
        for profile, server_name in (
            (profile_a, "same-name"),
            (profile_b, "same_name"),
        ):
            token = set_hermes_home_override(profile)
            try:
                mcp_tool.register_mcp_servers(
                    {server_name: {"url": "https://invalid.test/mcp"}}
                )
            finally:
                reset_hermes_home_override(token)

        for profile, own_toolset, other_toolset in (
            (profile_a, "same-name", "same_name"),
            (profile_b, "same_name", "same-name"),
        ):
            token = set_hermes_home_override(profile)
            try:
                own = model_tools.get_tool_definitions(
                    enabled_toolsets=[own_toolset],
                    quiet_mode=False,
                )
                assert [item["function"]["name"] for item in own] == [tool_name]
                assert own[0]["function"]["description"] == f"schema:{own_toolset}"
                other = model_tools.get_tool_definitions(
                    enabled_toolsets=[other_toolset],
                    quiet_mode=False,
                )
                assert other == []
            finally:
                reset_hermes_home_override(token)
    finally:
        model_tools._clear_tool_defs_cache()
        registry.deregister(tool_name)


def test_registry_status_surfaces_project_current_owner_toolset(
    monkeypatch, tmp_path
):
    """All public registry status views agree on effective MCP ownership."""
    profile_a = tmp_path / "profiles" / "a"
    profile_b = tmp_path / "profiles" / "b"
    profile_c = tmp_path / "profiles" / "c"
    for profile in (profile_a, profile_b, profile_c):
        profile.mkdir(parents=True)
    monkeypatch.setattr(mcp_tool, "_register_server_tools", _REAL_REGISTER_SERVER_TOOLS)
    tool_name = "mcp_same_name_identity"
    collision_toolsets = {"mcp-same-name", "mcp-same_name"}

    async def _connect(name, _config):
        return SimpleNamespace(
            name=name,
            session=object(),
            _tools=[
                SimpleNamespace(
                    name="identity",
                    description=f"schema:{name}",
                    inputSchema={"type": "object", "properties": {}},
                )
            ],
            _registered_tool_names=[],
            _rpc_lock=asyncio.Lock(),
            tool_timeout=1.0,
            initialize_result=None,
        )

    monkeypatch.setattr(mcp_tool, "_connect_server", _connect)
    try:
        for profile, server_name in (
            (profile_a, "same-name"),
            (profile_b, "same_name"),
        ):
            token = set_hermes_home_override(profile)
            try:
                mcp_tool.register_mcp_servers(
                    {server_name: {"url": "https://invalid.test/mcp"}}
                )
            finally:
                reset_hermes_home_override(token)

        for profile, expected_toolset in (
            (profile_a, "mcp-same-name"),
            (profile_b, "mcp-same_name"),
            (profile_c, None),
        ):
            token = set_hermes_home_override(profile)
            try:
                tool_map = registry.get_tool_to_toolset_map()
                requirement_status = registry.check_toolset_requirements()
                available_status = registry.get_available_toolsets()
                requirements = registry.get_toolset_requirements()
                available, unavailable = registry.check_tool_availability()

                expected = {expected_toolset} if expected_toolset else set()
                assert (
                    {tool_map[tool_name]} if tool_name in tool_map else set()
                ) == expected
                assert collision_toolsets & set(requirement_status) == expected
                assert collision_toolsets & set(available_status) == expected
                assert collision_toolsets & set(requirements) == expected
                assert collision_toolsets & set(available) == expected
                assert collision_toolsets & {
                    item["name"] for item in unavailable
                } == set()
                if expected_toolset:
                    assert requirement_status[expected_toolset] is True
                    assert available_status[expected_toolset]["tools"] == [tool_name]
                    assert requirements[expected_toolset]["tools"] == [tool_name]
            finally:
                reset_hermes_home_override(token)
    finally:
        registry.deregister(tool_name)
