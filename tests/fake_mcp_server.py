"""A tiny MCP server over stdio, used by the tests (no dependencies)."""

import json
import sys

TOOLS = [
    {"name": "echo", "description": "Echo the text back.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
     "annotations": {"readOnlyHint": True}},
    {"name": "fail", "description": "Always fails.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "add", "description": "Add two numbers.",
     "inputSchema": {"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                     "required": ["a", "b"]}},
]


def send(message):
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def main():
    print("fake server starting", file=sys.stderr, flush=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        method, ident = message.get("method"), message.get("id")
        if ident is None:
            continue  # notification
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": ident, "result": {
                "protocolVersion": message["params"]["protocolVersion"],
                "capabilities": {"tools": {"listChanged": True}},
                "serverInfo": {"name": "fake", "version": "0.1"}}})
        elif method == "tools/list":
            cursor = (message.get("params") or {}).get("cursor")
            if cursor is None:
                send({"jsonrpc": "2.0", "id": ident, "result": {"tools": TOOLS[:2], "nextCursor": "page2"}})
            else:
                send({"jsonrpc": "2.0", "id": ident, "result": {"tools": TOOLS[2:]}})
        elif method == "tools/call":
            name = message["params"]["name"]
            args = message["params"].get("arguments") or {}
            if name == "echo":
                # The server pings the client mid-call, as real servers may.
                send({"jsonrpc": "2.0", "id": "srv-1", "method": "ping"})
                send({"jsonrpc": "2.0", "id": ident, "result": {"content": [{"type": "text", "text": args.get("text", "")}]}})
            elif name == "add":
                send({"jsonrpc": "2.0", "id": ident, "result": {
                    "content": [{"type": "text", "text": str(args["a"] + args["b"])}],
                    "structuredContent": {"sum": args["a"] + args["b"]}}})
            elif name == "fail":
                send({"jsonrpc": "2.0", "id": ident, "result": {"content": [{"type": "text", "text": "it broke"}],
                                                                "isError": True}})
            else:
                send({"jsonrpc": "2.0", "id": ident, "error": {"code": -32602, "message": f"Unknown tool {name}"}})
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": ident, "result": {}})
        else:
            send({"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "nope"}})


if __name__ == "__main__":
    main()
