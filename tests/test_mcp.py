import asyncio
import json
from pathlib import Path
import sys

import httpx
import pytest

from maria.mcp.catalog import BY_ID, build_config
from maria.mcp.client import HttpSession, MCPError, StdioSession, tool_result_text
from maria.mcp.manager import MCPManager, tool_id, validate_config

FAKE = str(Path(__file__).with_name("fake_mcp_server.py"))


def run(coro):
    return asyncio.run(coro)


def test_stdio_session_round_trip():
    async def scenario():
        session = StdioSession(sys.executable, [FAKE])
        await session.start()
        try:
            await session.initialize()
            assert session.server_info["name"] == "fake"
            tools = await session.list_tools()
            assert [t["name"] for t in tools] == ["echo", "fail", "add"]   # paginated
            result = await session.call_tool("echo", {"text": "the moon"})
            assert tool_result_text(result) == ("the moon", False)
            text, is_error = tool_result_text(await session.call_tool("fail", {}))
            assert is_error and "broke" in text
            with pytest.raises(MCPError):
                await session.call_tool("missing", {})
        finally:
            process = session.process
            await session.close()
        assert process.returncode is not None
    run(scenario())


def test_stdio_missing_command_is_clear():
    async def scenario():
        session = StdioSession("definitely-not-a-real-command-xyz", [])
        with pytest.raises((MCPError, OSError)):
            await session.start()
    run(scenario())


def test_manager_lifecycle(tmp_path):
    events = []
    config = tmp_path / "mcp.json"
    config.write_text(json.dumps({"mcpServers": {
        "fake": {"command": sys.executable, "args": [FAKE], "offline": True},
        "off": {"command": sys.executable, "args": [FAKE], "disabled": True},
        "bad name!": {"command": "x"},
    }}))

    async def scenario():
        manager = MCPManager(config, on_event=lambda e, p: events.append(e))
        assert set(manager.servers) == {"fake", "off"}
        await manager.start_all()
        try:
            assert manager.servers["fake"].state == "ready"
            assert manager.servers["off"].state == "stopped"
            names = [tool["name"] for _, tool in manager.available_tools()]
            assert names == ["echo", "fail", "add"]
            assert manager.available_tools(offline_only=True)
            text, is_error = await manager.call("fake", "add", {"a": 2, "b": 3})
            assert text == "5" and not is_error
            status = {s["name"]: s for s in manager.status()}
            assert status["fake"]["tools"][0]["read_only"] is True
            assert status["fake"]["tools"][0]["id"] == "mcp_fake__echo"
        finally:
            await manager.stop_all()
        assert manager.servers["fake"].state == "stopped"
        with pytest.raises(MCPError):
            await manager.call("fake", "echo", {"text": "x"})
    run(scenario())
    assert "mcp_status" in events


def test_manager_config_round_trip(tmp_path):
    config = tmp_path / "mcp.json"
    manager = MCPManager(config)
    manager.upsert("time", {"command": "uvx", "args": ["mcp-server-time"], "offline": True})
    assert json.loads(config.read_text())["mcpServers"]["time"]["args"] == ["mcp-server-time"]
    with pytest.raises(ValueError):
        manager.replace_config('{"mcpServers": {"x": {"args": ["no command"]}}}')
    manager.replace_config('{"mcpServers": {"web": {"url": "https://example.com/mcp"}}}')
    assert set(manager.servers) == {"web"}
    run(manager.remove("web"))
    assert manager.servers == {}


def test_failed_server_reports_error(tmp_path):
    config = tmp_path / "mcp.json"
    config.write_text(json.dumps({"mcpServers": {"broken": {"command": sys.executable, "args": ["-c", "import sys; sys.exit(3)"]}}}))

    async def scenario():
        manager = MCPManager(config)
        state = await manager.start("broken")
        assert state.state == "error" and state.error
    run(scenario())


def test_secret_interpolation(tmp_path):
    manager = MCPManager(tmp_path / "mcp.json",
                         resolve_secret=lambda name: "s3cret" if name == "MARIA_TEST_ONLY_TOKEN" else None)
    assert manager._expand("Bearer ${MARIA_TEST_ONLY_TOKEN}") == "Bearer s3cret"
    assert manager._expand("${NOPE_NOT_SET_ANYWHERE}") == ""


def test_validate_and_catalog():
    with pytest.raises(ValueError):
        validate_config("x", {"url": "ftp://nope"})
    with pytest.raises(ValueError):
        validate_config("x", {"command": "npx", "env": {"A": 1}})
    name, config = build_config("filesystem", {"folder": "/home/me/notes"})
    assert config["args"][-1] == "/home/me/notes" and config["offline"] is True
    with pytest.raises(ValueError):
        build_config("git", {})
    name, config = build_config("github", {})
    assert config["headers"]["Authorization"] == "Bearer ${GITHUB_TOKEN}"
    assert all(entry["docs"].startswith("https://") for entry in BY_ID.values())
    assert len(tool_id("a" * 80, "b" * 80)) <= 64


def test_http_session_json_and_sse():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            return httpx.Response(200)
        body = json.loads(request.content)
        calls.append((body.get("method"), request.headers.get("mcp-session-id")))
        if "id" not in body:
            return httpx.Response(202)
        if body["method"] == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {
                "protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "remote"}}},
                headers={"Mcp-Session-Id": "abc"})
        if body["method"] == "tools/list":
            sse = ("event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {
                "tools": [{"name": "hello", "inputSchema": {"type": "object"}}]}}) + "\n\n")
            return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {
            "content": [{"type": "text", "text": "hi"}]}})

    async def scenario():
        session = HttpSession("https://mcp.example/mcp", transport=httpx.MockTransport(handler))
        await session.start()
        await session.initialize()
        tools = await session.list_tools()
        assert tools[0]["name"] == "hello"
        result = await session.call_tool("hello", {})
        assert tool_result_text(result)[0] == "hi"
        await session.close()
    run(scenario())
    assert calls[0] == ("initialize", None)
    assert all(sid == "abc" for method, sid in calls[1:])


def test_maria_as_mcp_server_respects_memory_autonomy(tmp_path):
    from maria.core import Maria
    from maria.mcp.server import MariaMCPServer
    from maria.paths import Paths

    async def scenario():
        maria = Maria(Paths.resolve(home=tmp_path / "home"))
        server = MariaMCPServer(maria)
        try:
            maria.update_settings({"memory": {"autonomy": "auto"}})
            text, failed = await server.call("remember", {"text": "They keep a garden of moonflowers."})
            assert not failed and maria.bank.store.list_memories(status="active")
            maria.update_settings({"memory": {"autonomy": "ask"}})
            text, failed = await server.call("remember", {"text": "They ring the tower bell at dusk."})
            assert not failed and maria.bank.store.list_memories(status="pending")   # awaits the owner's blessing
            maria.update_settings({"memory": {"autonomy": "off"}})
            before = len(maria.bank.store.list_memories(status=None))
            text, failed = await server.call("remember", {"text": "They fear the deep sea."})
            assert failed and "closed" in text
            assert len(maria.bank.store.list_memories(status=None)) == before
        finally:
            await maria.close()

    run(scenario())
