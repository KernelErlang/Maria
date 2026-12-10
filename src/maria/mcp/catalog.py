"""Recommended MCP servers ("covenants") that Maria can add in one click.

Package names were checked against npm and PyPI when this list was written.
``offline`` marks servers that never touch the network: only those stay
available inside a veiled (local-only) conversation.
"""

from __future__ import annotations

CATALOG: list[dict] = [
    {
        "id": "filesystem", "name": "Filesystem", "runtime": "node", "offline": True,
        "description": "Read, search and (with approval) write files in folders you choose.",
        "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "{folder}"],
        "inputs": [{"key": "folder", "label": "Folder to share", "kind": "path"}],
        "docs": "https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem",
    },
    {
        "id": "fetch", "name": "Fetch", "runtime": "python", "offline": False,
        "description": "Fetch web pages and convert them to Markdown.",
        "command": "uvx", "args": ["mcp-server-fetch"],
        "docs": "https://github.com/modelcontextprotocol/servers/tree/main/src/fetch",
    },
    {
        "id": "git", "name": "Git", "runtime": "python", "offline": True,
        "description": "Inspect history, diffs and branches of a local Git repository.",
        "command": "uvx", "args": ["mcp-server-git", "--repository", "{repository}"],
        "inputs": [{"key": "repository", "label": "Repository folder", "kind": "path"}],
        "docs": "https://github.com/modelcontextprotocol/servers/tree/main/src/git",
    },
    {
        "id": "time", "name": "Time", "runtime": "python", "offline": True,
        "description": "Current time and timezone conversions.",
        "command": "uvx", "args": ["mcp-server-time"],
        "docs": "https://github.com/modelcontextprotocol/servers/tree/main/src/time",
    },
    {
        "id": "memory-graph", "name": "Knowledge Graph", "runtime": "node", "offline": True,
        "description": "A separate entity/relation memory graph, for structured knowledge.",
        "command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory"],
        "docs": "https://github.com/modelcontextprotocol/servers/tree/main/src/memory",
    },
    {
        "id": "sequential-thinking", "name": "Sequential Thinking", "runtime": "node", "offline": True,
        "description": "A scratchpad tool that helps smaller models plan step by step.",
        "command": "npx", "args": ["-y", "@modelcontextprotocol/server-sequential-thinking"],
        "docs": "https://github.com/modelcontextprotocol/servers/tree/main/src/sequentialthinking",
    },
    {
        "id": "playwright", "name": "Browser (Playwright)", "runtime": "node", "offline": False,
        "description": "Drive a real browser: open pages, click, fill forms, take snapshots.",
        "command": "npx", "args": ["-y", "@playwright/mcp@latest"],
        "docs": "https://github.com/microsoft/playwright-mcp",
    },
    {
        "id": "context7", "name": "Context7 Docs", "runtime": "node", "offline": False,
        "description": "Up-to-date documentation and code examples for libraries.",
        "command": "npx", "args": ["-y", "@upstash/context7-mcp"],
        "docs": "https://github.com/upstash/context7",
    },
    {
        "id": "duckduckgo", "name": "DuckDuckGo Search", "runtime": "python", "offline": False,
        "description": "Web search and page content via DuckDuckGo (no key).",
        "command": "uvx", "args": ["duckduckgo-mcp-server"],
        "docs": "https://github.com/nickclyde/duckduckgo-mcp-server",
    },
    {
        "id": "github", "name": "GitHub (remote)", "runtime": "remote", "offline": False,
        "description": "GitHub's hosted MCP server: issues, pull requests, code search.",
        "url": "https://api.githubcopilot.com/mcp/", "headers": {"Authorization": "Bearer ${GITHUB_TOKEN}"},
        "inputs": [{"key": "GITHUB_TOKEN", "label": "GitHub token (stored as a Maria secret)", "kind": "secret"}],
        "docs": "https://github.com/github/github-mcp-server",
    },
    {
        "id": "everything", "name": "Everything (test server)", "runtime": "node", "offline": True,
        "description": "The MCP reference test server: handy for checking that covenants work.",
        "command": "npx", "args": ["-y", "@modelcontextprotocol/server-everything"],
        "docs": "https://github.com/modelcontextprotocol/servers/tree/main/src/everything",
    },
]

BY_ID = {entry["id"]: entry for entry in CATALOG}


def build_config(entry_id: str, values: dict[str, str]) -> tuple[str, dict]:
    """Turn a catalog entry plus user inputs into an ``mcpServers`` config entry."""
    entry = BY_ID.get(entry_id)
    if entry is None:
        raise KeyError(entry_id)
    config: dict = {"offline": entry["offline"], "catalog": entry_id}
    for item in entry.get("inputs", []):
        if item["kind"] != "secret" and not str(values.get(item["key"], "")).strip():
            raise ValueError(f"{item['label']} is required.")
    if "command" in entry:
        config["command"] = entry["command"]
        config["args"] = [arg.format(**{k: str(v) for k, v in values.items()}) if "{" in arg else arg
                          for arg in entry["args"]]
    else:
        config["url"] = entry["url"]
        config["headers"] = dict(entry.get("headers", {}))
    return entry_id, config
