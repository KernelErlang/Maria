"""A compact Model Context Protocol client (stdio and streamable HTTP).

Implements what an agent needs from MCP: the initialize handshake with
version negotiation, ``tools/list`` with pagination, ``tools/call``, server
pings and ``list_changed`` notifications. JSON-RPC 2.0, newline-delimited on
stdio; JSON or SSE responses over HTTP with session ids.
"""

from __future__ import annotations

import asyncio
import collections
import itertools
import json
import os
import shutil
import sys
from typing import Any, Callable

import httpx

from maria import __version__

PROTOCOL_VERSIONS = ("2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
REQUESTED_VERSION = "2025-11-25"
CLIENT_INFO = {"name": "maria", "title": "Maria", "version": __version__}


class MCPError(Exception):
    """An MCP server failed, refused or misbehaved."""


def tool_result_text(result: dict, limit: int = 16000) -> tuple[str, bool]:
    """Flatten an MCP ``CallToolResult`` into text for the model. Returns (text, is_error)."""
    parts: list[str] = []
    for item in result.get("content") or []:
        if not isinstance(item, dict):
            continue
        kind = item.get("type")
        if kind == "text":
            parts.append(str(item.get("text", "")))
        elif kind in {"image", "audio"}:
            parts.append(f"[{kind} returned ({item.get('mimeType', 'unknown type')})]")
        elif kind == "resource":
            resource = item.get("resource") or {}
            if "text" in resource:
                parts.append(f"[resource {resource.get('uri', '')}]\n{resource['text']}")
            else:
                parts.append(f"[binary resource {resource.get('uri', '')}]")
        elif kind == "resource_link":
            parts.append(f"[link {item.get('name', '')}: {item.get('uri', '')}]")
    if not parts and result.get("structuredContent") is not None:
        parts.append(json.dumps(result["structuredContent"], ensure_ascii=False)[:limit])
    text = "\n".join(parts).strip() or "(no output)"
    if len(text) > limit:
        text = text[:limit] + f"\n… [truncated {len(text) - limit} characters]"
    return text, bool(result.get("isError"))


class _Session:
    """Shared JSON-RPC bookkeeping."""

    def __init__(self) -> None:
        self._ids = itertools.count(1)
        self.server_info: dict = {}
        self.capabilities: dict = {}
        self.protocol_version: str | None = None
        self.instructions: str = ""
        self.on_notification: Callable[[str, dict], None] | None = None

    async def request(self, method: str, params: dict | None = None, timeout: float = 60.0) -> Any:
        raise NotImplementedError

    async def notify(self, method: str, params: dict | None = None) -> None:
        raise NotImplementedError

    async def initialize(self, timeout: float = 30.0) -> dict:
        result = await self.request("initialize", {
            "protocolVersion": REQUESTED_VERSION,
            "capabilities": {"roots": {"listChanged": False}},
            "clientInfo": CLIENT_INFO,
        }, timeout=timeout)
        if not isinstance(result, dict):
            raise MCPError("The server sent an invalid initialize response.")
        version = result.get("protocolVersion")
        if version not in PROTOCOL_VERSIONS:
            raise MCPError(f"Unsupported MCP protocol version: {version!r}.")
        self.protocol_version = version
        self.server_info = result.get("serverInfo") or {}
        self.capabilities = result.get("capabilities") or {}
        self.instructions = str(result.get("instructions") or "")[:4000]
        await self.notify("notifications/initialized")
        return result

    async def list_tools(self, timeout: float = 30.0) -> list[dict]:
        tools: list[dict] = []
        cursor = None
        for _ in range(50):
            result = await self.request("tools/list", {"cursor": cursor} if cursor else {}, timeout=timeout)
            for tool in (result or {}).get("tools", []):
                if isinstance(tool, dict) and isinstance(tool.get("name"), str):
                    tools.append(tool)
            cursor = (result or {}).get("nextCursor")
            if not cursor:
                break
        return tools

    async def call_tool(self, name: str, arguments: dict, timeout: float = 120.0) -> dict:
        result = await self.request("tools/call", {"name": name, "arguments": arguments}, timeout=timeout)
        if not isinstance(result, dict):
            raise MCPError("The server sent an invalid tool result.")
        return result

    def _reply_to_server(self, message: dict) -> dict | None:
        method = message.get("method")
        if method == "ping":
            return {"jsonrpc": "2.0", "id": message["id"], "result": {}}
        if method == "roots/list":
            return {"jsonrpc": "2.0", "id": message["id"], "result": {"roots": []}}
        return {"jsonrpc": "2.0", "id": message["id"],
                "error": {"code": -32601, "message": f"Maria does not support {method}"}}

    def _notification(self, message: dict) -> None:
        if self.on_notification:
            try:
                self.on_notification(message.get("method", ""), message.get("params") or {})
            except Exception:
                pass

    async def close(self) -> None:
        return None


def resolve_command(command: str) -> str:
    """Find ``npx``/``uvx``/... on PATH (``npx.cmd`` on Windows)."""
    found = shutil.which(command)
    if found:
        return found
    if os.name == "nt":
        for suffix in (".cmd", ".exe", ".bat"):
            found = shutil.which(command + suffix)
            if found:
                return found
    raise MCPError(f"'{command}' was not found on PATH. Install it (Node.js for npx, uv for uvx) and restart Maria.")


class StdioSession(_Session):
    def __init__(self, command: str, args: list[str], *, env: dict[str, str] | None = None, cwd: str | None = None):
        super().__init__()
        self.command = command
        self.args = list(args)
        self.env = env or {}
        self.cwd = cwd
        self.process: asyncio.subprocess.Process | None = None
        self.stderr_tail: collections.deque[str] = collections.deque(maxlen=200)
        self._pending: dict[int, asyncio.Future] = {}
        self._reader: asyncio.Task | None = None
        self._stderr: asyncio.Task | None = None
        self._write_lock = asyncio.Lock()

    async def start(self) -> None:
        executable = resolve_command(self.command)
        environment = {**os.environ, **self.env}
        kwargs: dict = {}
        if os.name == "nt":
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        try:
            self.process = await asyncio.create_subprocess_exec(
                executable, *self.args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, env=environment, cwd=self.cwd or None, limit=32 * 1024 * 1024, **kwargs)
        except OSError as exc:
            raise MCPError(f"Could not start {self.command}: {exc}") from exc
        self._reader = asyncio.create_task(self._read_loop())
        self._stderr = asyncio.create_task(self._stderr_loop())

    async def _stderr_loop(self) -> None:
        assert self.process and self.process.stderr
        while True:
            line = await self.process.stderr.readline()
            if not line:
                return
            self.stderr_tail.append(line.decode("utf-8", "replace").rstrip()[:500])

    async def _read_loop(self) -> None:
        assert self.process and self.process.stdout
        try:
            while True:
                line = await self.process.stdout.readline()
                if not line:
                    break
                try:
                    message = json.loads(line)
                except ValueError:
                    self.stderr_tail.append("[stdout] " + line.decode("utf-8", "replace").rstrip()[:300])
                    continue
                for item in message if isinstance(message, list) else [message]:
                    await self._dispatch(item)
        finally:
            for future in self._pending.values():
                if not future.done():
                    future.set_exception(MCPError("The MCP server exited. " + self.last_error()))
            self._pending.clear()

    async def _dispatch(self, message: dict) -> None:
        if not isinstance(message, dict):
            return
        if "method" in message and "id" in message:
            reply = self._reply_to_server(message)
            if reply:
                await self._write(reply)
        elif "method" in message:
            self._notification(message)
        elif "id" in message:
            future = self._pending.pop(message["id"], None)
            if future and not future.done():
                if "error" in message:
                    error = message["error"] or {}
                    future.set_exception(MCPError(str(error.get("message", "MCP error"))[:500]))
                else:
                    future.set_result(message.get("result"))

    async def _write(self, message: dict) -> None:
        if not self.process or not self.process.stdin or self.process.returncode is not None:
            raise MCPError("The MCP server is not running. " + self.last_error())
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        async with self._write_lock:
            try:
                self.process.stdin.write(data)
                await self.process.stdin.drain()
            except (OSError, ConnectionError) as exc:
                raise MCPError("The MCP server stopped reading its input. " + self.last_error()) from exc

    def last_error(self) -> str:
        lines = [line for line in self.stderr_tail if line.strip()]
        return ("Last output: " + " | ".join(lines[-3:]))[:600] if lines else ""

    async def request(self, method: str, params: dict | None = None, timeout: float = 60.0) -> Any:
        identifier = next(self._ids)
        future = asyncio.get_running_loop().create_future()
        self._pending[identifier] = future
        message = {"jsonrpc": "2.0", "id": identifier, "method": method}
        if params is not None:
            message["params"] = params
        try:
            await self._write(message)
            return await asyncio.wait_for(future, timeout)
        except asyncio.TimeoutError as exc:
            await self.notify("notifications/cancelled", {"requestId": identifier, "reason": "timeout"})
            raise MCPError(f"The MCP server did not answer '{method}' within {int(timeout)}s.") from exc
        finally:
            self._pending.pop(identifier, None)

    async def notify(self, method: str, params: dict | None = None) -> None:
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        try:
            await self._write(message)
        except (MCPError, OSError, ConnectionError):
            pass

    async def close(self) -> None:
        process, self.process = self.process, None
        if process and process.returncode is None:
            try:
                if process.stdin:
                    process.stdin.close()
                await asyncio.wait_for(process.wait(), 2)
            except (asyncio.TimeoutError, OSError, ProcessLookupError):
                try:
                    process.terminate()
                    await asyncio.wait_for(process.wait(), 3)
                except (asyncio.TimeoutError, ProcessLookupError, OSError):
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
        for task in (self._reader, self._stderr):
            if task and not task.done():
                task.cancel()


class HttpSession(_Session):
    """Streamable HTTP transport (one POST per message; JSON or SSE replies)."""

    def __init__(self, url: str, headers: dict[str, str] | None = None, *,
                 transport: httpx.AsyncBaseTransport | None = None):
        super().__init__()
        self.url = url
        self.headers = dict(headers or {})
        self.session_id: str | None = None
        self.stderr_tail: collections.deque[str] = collections.deque(maxlen=50)
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(connect=10, read=180, write=30, pool=10),
                                      transport=transport, follow_redirects=True)

    async def start(self) -> None:
        return None

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **self.headers}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self.protocol_version:
            headers["MCP-Protocol-Version"] = self.protocol_version
        return headers

    async def _post(self, message: dict, timeout: float) -> list[dict]:
        try:
            async with self.http.stream("POST", self.url, json=message, headers=self._headers(),
                                        timeout=httpx.Timeout(timeout, connect=10)) as response:
                if response.headers.get("mcp-session-id"):
                    self.session_id = response.headers["mcp-session-id"]
                if response.status_code == 202:
                    return []
                if response.status_code in {401, 403}:
                    raise MCPError(f"The MCP server refused the credentials ({response.status_code}).")
                if response.status_code >= 400:
                    body = (await response.aread())[:400].decode("utf-8", "replace")
                    raise MCPError(f"The MCP server answered HTTP {response.status_code}: {body}")
                kind = response.headers.get("content-type", "")
                messages: list[dict] = []
                if "text/event-stream" in kind:
                    data_lines: list[str] = []
                    async for line in response.aiter_lines():
                        if line.startswith("data:"):
                            data_lines.append(line[5:].lstrip())
                        elif not line.strip() and data_lines:
                            try:
                                parsed = json.loads("\n".join(data_lines))
                                messages.extend(parsed if isinstance(parsed, list) else [parsed])
                            except ValueError:
                                pass
                            data_lines = []
                            if any(m.get("id") == message.get("id") and ("result" in m or "error" in m)
                                   for m in messages if isinstance(m, dict)):
                                break
                    if data_lines:
                        try:
                            messages.append(json.loads("\n".join(data_lines)))
                        except ValueError:
                            pass
                else:
                    raw = await response.aread()
                    if raw.strip():
                        parsed = json.loads(raw)
                        messages.extend(parsed if isinstance(parsed, list) else [parsed])
                return [m for m in messages if isinstance(m, dict)]
        except httpx.HTTPError as exc:
            raise MCPError(f"Could not reach the MCP server at {self.url} ({exc.__class__.__name__}).") from exc
        except ValueError as exc:
            raise MCPError("The MCP server sent an unreadable response.") from exc

    async def request(self, method: str, params: dict | None = None, timeout: float = 60.0) -> Any:
        identifier = next(self._ids)
        message = {"jsonrpc": "2.0", "id": identifier, "method": method}
        if params is not None:
            message["params"] = params
        replies = await self._post(message, timeout)
        for reply in replies:
            if reply.get("id") == identifier and ("result" in reply or "error" in reply):
                if "error" in reply:
                    raise MCPError(str((reply["error"] or {}).get("message", "MCP error"))[:500])
                return reply.get("result")
            if "method" in reply and "id" not in reply:
                self._notification(reply)
        raise MCPError(f"The MCP server sent no answer to '{method}'.")

    async def notify(self, method: str, params: dict | None = None) -> None:
        message = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        try:
            await self._post(message, 15)
        except MCPError:
            pass

    async def close(self) -> None:
        if self.session_id:
            try:
                await self.http.delete(self.url, headers=self._headers(), timeout=5)
            except httpx.HTTPError:
                pass
        await self.http.aclose()


def python_command() -> str:
    return sys.executable
