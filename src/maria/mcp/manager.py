"""Covenants: the MCP servers Maria is bound to.

Configuration lives in ``mcp.json`` using the same ``mcpServers`` layout as
Claude Desktop, so existing configs can be pasted in. Extra keys Maria
understands: ``disabled``, ``offline`` (safe inside veiled conversations) and
``timeout`` (seconds per tool call). ``${NAME}`` in args, env or headers is
filled from the environment or from Maria's secret store.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import time
from typing import Callable

from maria.mcp.client import HttpSession, MCPError, StdioSession, tool_result_text
from maria.paths import atomic_write

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")


def tool_id(server: str, tool: str) -> str:
    """An OpenAI-safe function name for an MCP tool (``^[a-zA-Z0-9_-]{1,64}$``)."""
    raw = f"mcp_{re.sub(r'[^A-Za-z0-9]+', '_', server)}__{re.sub(r'[^A-Za-z0-9_-]+', '_', tool)}"
    return raw[:64]


class ServerState:
    def __init__(self, name: str, config: dict):
        self.name = name
        self.config = config
        self.session: StdioSession | HttpSession | None = None
        self.state = "stopped"
        self.error = ""
        self.tools: list[dict] = []
        self.started_at = 0.0
        self.stale_tools = False
        self.lock = asyncio.Lock()

    def public(self) -> dict:
        tail = list(getattr(self.session, "stderr_tail", []) or [])[-12:]
        return {"name": self.name, "state": self.state, "error": self.error,
                "transport": "http" if self.config.get("url") else "stdio",
                "command": " ".join([self.config.get("command", "")] + list(self.config.get("args", []))).strip()
                if not self.config.get("url") else self.config.get("url"),
                "disabled": bool(self.config.get("disabled")), "offline": bool(self.config.get("offline")),
                "catalog": self.config.get("catalog"),
                "server_info": getattr(self.session, "server_info", {}) if self.session else {},
                "tools": [{"name": t["name"], "id": tool_id(self.name, t["name"]),
                           "description": (t.get("description") or "")[:500],
                           "read_only": bool((t.get("annotations") or {}).get("readOnlyHint")),
                           "destructive": bool((t.get("annotations") or {}).get("destructiveHint"))}
                          for t in self.tools],
                "log": tail}


class MCPManager:
    def __init__(self, config_path: Path, *, resolve_secret: Callable[[str], str | None] | None = None,
                 on_event: Callable[[str, dict], None] | None = None):
        self.config_path = config_path
        self.resolve_secret = resolve_secret or (lambda name: None)
        self.on_event = on_event
        self.servers: dict[str, ServerState] = {}
        self.load()

    # -- configuration --------------------------------------------------------
    def load(self) -> None:
        data: dict = {}
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError):
            data = {}
            self._emit("mcp_error", {"error": f"{self.config_path.name} is not valid JSON; covenants were not loaded."})
        servers = data.get("mcpServers", {}) if isinstance(data, dict) else {}
        for name, config in servers.items():
            if _NAME.match(name) and isinstance(config, dict):
                existing = self.servers.get(name)
                if existing:
                    existing.config = config
                else:
                    self.servers[name] = ServerState(name, config)
        for name in list(self.servers):
            if name not in servers:
                self.servers.pop(name)

    def save(self) -> None:
        payload = {"mcpServers": {name: state.config for name, state in self.servers.items()}}
        atomic_write(self.config_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    def raw_config(self) -> str:
        return json.dumps({"mcpServers": {n: s.config for n, s in self.servers.items()}}, indent=2, ensure_ascii=False)

    def replace_config(self, text: str) -> None:
        data = json.loads(text)
        if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
            raise ValueError('Expected {"mcpServers": {...}}')
        for name, config in data.get("mcpServers", {}).items():
            validate_config(name, config)
        atomic_write(self.config_path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        self.load()

    def upsert(self, name: str, config: dict) -> ServerState:
        validate_config(name, config)
        state = self.servers.get(name)
        if state:
            state.config = config
        else:
            state = self.servers[name] = ServerState(name, config)
        self.save()
        return state

    async def remove(self, name: str) -> None:
        await self.stop(name)
        self.servers.pop(name, None)
        self.save()

    # -- lifecycle ------------------------------------------------------------------
    def _emit(self, event: str, payload: dict) -> None:
        if self.on_event:
            try:
                self.on_event(event, payload)
            except Exception:
                pass

    def _expand(self, value: str) -> str:
        def substitute(match: re.Match) -> str:
            name = match.group(1)
            return os.environ.get(name) or self.resolve_secret(name) or ""
        return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", substitute, value)

    async def start(self, name: str) -> ServerState:
        state = self.servers[name]
        async with state.lock:
            if state.session is not None and state.state == "ready":
                return state
            if state.config.get("disabled"):
                state.state = "stopped"
                return state
            state.state, state.error = "starting", ""
            self._emit("mcp_status", state.public())
            config = state.config
            try:
                if config.get("url"):
                    headers = {k: self._expand(str(v)) for k, v in (config.get("headers") or {}).items()}
                    session = HttpSession(self._expand(config["url"]), headers)
                else:
                    session = StdioSession(config["command"], [self._expand(str(a)) for a in config.get("args", [])],
                                           env={k: self._expand(str(v)) for k, v in (config.get("env") or {}).items()},
                                           cwd=config.get("cwd"))
                state.session = session
                session.on_notification = lambda method, params, s=state: self._notified(s, method)
                await session.start()
                await session.initialize(timeout=float(config.get("startup_timeout", 60)))
                state.tools = await session.list_tools()
                state.state, state.started_at = "ready", time.time()
            except (MCPError, OSError, KeyError, ValueError) as exc:
                state.state = "error"
                detail = str(exc)
                last = getattr(state.session, "last_error", None)
                if callable(last) and last() and last() not in detail:
                    detail += " " + last()
                state.error = detail[:800]
                if state.session:
                    await state.session.close()
                state.session = None
            self._emit("mcp_status", state.public())
            return state

    def _notified(self, state: ServerState, method: str) -> None:
        if method == "notifications/tools/list_changed":
            state.stale_tools = True

    async def stop(self, name: str) -> None:
        state = self.servers.get(name)
        if not state:
            return
        async with state.lock:
            if state.session:
                await state.session.close()
            state.session, state.state, state.tools = None, "stopped", []
        self._emit("mcp_status", state.public())

    async def restart(self, name: str) -> ServerState:
        await self.stop(name)
        return await self.start(name)

    async def start_all(self) -> None:
        names = [n for n, s in self.servers.items() if not s.config.get("disabled")]
        await asyncio.gather(*(self.start(n) for n in names), return_exceptions=True)

    async def stop_all(self) -> None:
        await asyncio.gather(*(self.stop(n) for n in list(self.servers)), return_exceptions=True)

    # -- tools ----------------------------------------------------------------------
    def status(self) -> list[dict]:
        return [state.public() for state in self.servers.values()]

    def available_tools(self, *, offline_only: bool = False) -> list[tuple[str, dict]]:
        out = []
        for name, state in self.servers.items():
            if state.state != "ready" or (offline_only and not state.config.get("offline")):
                continue
            for tool in state.tools:
                out.append((name, tool))
        return out

    async def refresh_if_stale(self) -> None:
        for state in self.servers.values():
            if state.stale_tools and state.session and state.state == "ready":
                try:
                    state.tools = await state.session.list_tools()
                    state.stale_tools = False
                    self._emit("mcp_status", state.public())
                except MCPError:
                    pass

    async def call(self, server: str, tool: str, arguments: dict) -> tuple[str, bool]:
        state = self.servers.get(server)
        if state is None or state.state != "ready" or state.session is None:
            raise MCPError(f"The covenant '{server}' is not connected.")
        timeout = float(state.config.get("timeout", 120))
        try:
            result = await state.session.call_tool(tool, arguments, timeout=timeout)
        except MCPError:
            if state.session and isinstance(state.session, StdioSession) and (
                    state.session.process is None or state.session.process.returncode is not None):
                state.state, state.error = "error", "The server exited."
                self._emit("mcp_status", state.public())
            raise
        return tool_result_text(result)


def validate_config(name: str, config: dict) -> None:
    if not _NAME.match(name or ""):
        raise ValueError("Server names use letters, digits, '.', '_' or '-' (max 40).")
    if not isinstance(config, dict):
        raise ValueError("A server config must be an object.")
    if config.get("url"):
        if not str(config["url"]).startswith(("http://", "https://")):
            raise ValueError("A remote MCP server needs an http(s) URL.")
    elif not isinstance(config.get("command"), str) or not config["command"].strip():
        raise ValueError("A local MCP server needs a command (for example npx or uvx).")
    if not isinstance(config.get("args", []), list) or not all(isinstance(a, str) for a in config.get("args", [])):
        raise ValueError("args must be a list of strings.")
    for key in ("env", "headers"):
        value = config.get(key, {})
        if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
            raise ValueError(f"{key} must map strings to strings.")
