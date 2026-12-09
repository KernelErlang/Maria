"""Maria as an MCP server: lend her memory and notes to other agents.

Add this to Claude Desktop, Claude Code, Cursor or any MCP client::

    {"mcpServers": {"maria": {"command": "maria", "args": ["mcp", "serve"]}}}

Tools exposed: ``recall``, ``remember`` (respects your memory-autonomy
setting), ``journal``, ``search_notes`` and ``read_note`` (when a notes folder
is connected) and ``ask_maria`` (a full answer from Maria, run unattended).
Logs go to stderr; stdout carries only protocol messages.
"""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from typing import Any

from maria import __version__
from maria.mcp.client import PROTOCOL_VERSIONS, REQUESTED_VERSION

INSTRUCTIONS = ("Maria is the user's personal AI companion. Use `recall` before asking the user something they may "
                "have told Maria before; use `remember` for durable facts about the user (one short third-person "
                "sentence, never secrets).")


class MariaMCPServer:
    def __init__(self, maria):
        self.maria = maria

    def tools(self) -> list[dict]:
        tools = [
            {"name": "recall", "description": "Search Maria's long-term memory of the user and past conversations.",
             "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
             "annotations": {"readOnlyHint": True}},
            {"name": "remember", "description": "Store one durable fact about the user in Maria's journal.",
             "inputSchema": {"type": "object", "properties": {
                 "text": {"type": "string", "maxLength": 400},
                 "kind": {"type": "string", "enum": ["identity", "preference", "project", "person", "goal", "skill",
                                                     "fact", "other"]}}, "required": ["text"]}},
            {"name": "journal", "description": "Read Maria's whole memory journal (Markdown).",
             "inputSchema": {"type": "object", "properties": {}}, "annotations": {"readOnlyHint": True}},
            {"name": "ask_maria", "description": "Ask Maria a question; she answers with her own tools and memory.",
             "inputSchema": {"type": "object", "properties": {"question": {"type": "string"},
                                                              "model": {"type": "string"}}, "required": ["question"]}},
        ]
        if self.maria.vault is not None:
            tools += [
                {"name": "search_notes", "description": "Search the notes folders the user granted Maria.",
                 "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
                 "annotations": {"readOnlyHint": True}},
                {"name": "read_note", "description": "Read one note from a granted folder by its path.",
                 "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
                 "annotations": {"readOnlyHint": True}},
            ]
        return tools

    async def call(self, name: str, args: dict) -> tuple[str, bool]:
        from maria.agent.runner import TurnRequest
        from maria.agent.tools import BUILTIN_BY_NAME, ToolContext, ToolFailure

        maria = self.maria
        if name == "journal":
            maria.bank.sync_journal()
            return maria.bank.render_journal(), False
        if name == "ask_maria":
            conversation = next((c for c in maria.store.list_conversations(limit=50, origin="mcp")), None)
            if conversation is None:
                conversation = maria.new_conversation(title="✦ Questions from other agents", origin="mcp")
            run = maria.start_run(TurnRequest(conversation["id"], text=str(args.get("question", "")),
                                              model=args.get("model") or None, unattended=True))
            await run.task
            result = run.result or {}
            return result.get("text") or result.get("error") or "Maria could not answer.", result.get("status") != "ok"
        if name == "remember" and (not maria.settings.memory.enabled or maria.settings.memory.autonomy == "off"):
            # Autonomy "off" means only her owner inscribes memories, so another agent may not either.
            return ("Maria's memory is closed to other agents: memory autonomy is off (or memory is disabled) "
                    "in her Workshop."), True
        spec = BUILTIN_BY_NAME.get({"recall": "recall", "remember": "remember", "search_notes": "search_notes",
                                    "read_note": "read_note"}.get(name, ""))
        if spec is None:
            return f"Unknown tool: {name}", True
        context = ToolContext(maria, "mcp", veil="open", locality="local", unattended=True)
        try:
            output = await spec.handler(args, context)
        except ToolFailure as exc:
            return str(exc), True
        except KeyError as exc:
            return f"Missing argument {exc}", True
        return output.text, not output.ok

    async def handle(self, message: dict) -> dict | None:
        method = message.get("method")
        ident = message.get("id")
        if ident is None:
            return None
        try:
            if method == "initialize":
                requested = (message.get("params") or {}).get("protocolVersion")
                version = requested if requested in PROTOCOL_VERSIONS else REQUESTED_VERSION
                result: Any = {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
                               "serverInfo": {"name": "maria", "title": "Maria", "version": __version__},
                               "instructions": INSTRUCTIONS}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tools()}
            elif method == "tools/call":
                params = message.get("params") or {}
                arguments = params.get("arguments") or {}
                if not isinstance(arguments, dict):
                    raise ValueError("arguments must be an object")
                text, is_error = await self.call(str(params.get("name", "")), arguments)
                result = {"content": [{"type": "text", "text": text}], "isError": is_error}
            else:
                return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": f"Unknown method {method}"}}
        except Exception as exc:   # report, never crash the pipe
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32603, "message": str(exc)[:500]}}
        return {"jsonrpc": "2.0", "id": ident, "result": result}


async def serve_stdio(maria) -> None:
    """Speak MCP over stdin/stdout until stdin closes."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    server = MariaMCPServer(maria)
    write_lock = asyncio.Lock()

    def reader() -> None:
        for line in sys.stdin:
            loop.call_soon_threadsafe(queue.put_nowait, line)
        loop.call_soon_threadsafe(queue.put_nowait, None)

    threading.Thread(target=reader, daemon=True).start()

    async def respond(message: dict) -> None:
        reply = await server.handle(message)
        if reply is not None:
            async with write_lock:
                sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
                sys.stdout.flush()

    pending: set[asyncio.Task] = set()
    while True:
        line = await queue.get()
        if line is None:
            break
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            print("maria mcp: ignoring a line that is not JSON", file=sys.stderr)
            continue
        for item in message if isinstance(message, list) else [message]:
            if isinstance(item, dict):
                task = asyncio.ensure_future(respond(item))
                pending.add(task)
                task.add_done_callback(pending.discard)
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
