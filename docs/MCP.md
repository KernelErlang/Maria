# Covenants: MCP servers

The [Model Context Protocol](https://modelcontextprotocol.io) lets an agent use tools that other programs provide.
Maria calls the servers she is bound to her **covenants**. She also works the other way round: she is an MCP server
herself, and can lend her memory and notes to other agents.

## Maria's MCP client

The client is compact and written for Maria. It supports:

- **stdio** servers (a command Maria starts) and **streamable HTTP** servers (a URL, with JSON or server-sent-event
  responses and session ids);
- the `initialize` handshake with protocol-version negotiation, `tools/list` with pagination, `tools/call`, pings,
  and `notifications/tools/list_changed` (a server's tool list is refreshed when it changes).

Each covenant's tools appear to the model as `mcp_<server>__<tool>`. In the conversation they appear by their own
titles, for example *Filesystem · read_text_file*.

## The catalogue

Add these in one step from the *Catalog* tab of *Covenants*, or with `maria mcp add`:

| Id | Name | Runtime | Offline | What it gives her |
|---|---|---|---|---|
| `filesystem` | Filesystem | Node (`npx`) | yes | Read, search and, with approval, write files in folders you choose |
| `fetch` | Fetch | Python (`uvx`) | no | Fetch web pages as Markdown |
| `git` | Git | Python (`uvx`) | yes | History, diffs and branches of a local repository |
| `time` | Time | Python (`uvx`) | yes | The current time and time-zone conversions |
| `memory-graph` | Knowledge Graph | Node (`npx`) | yes | A separate entity-and-relation memory graph |
| `sequential-thinking` | Sequential Thinking | Node (`npx`) | yes | A planning scratchpad that helps smaller models |
| `playwright` | Browser (Playwright) | Node (`npx`) | no | Drive a real browser: open pages, click, fill forms, take snapshots |
| `context7` | Context7 Docs | Node (`npx`) | no | Up-to-date library documentation and examples |
| `duckduckgo` | DuckDuckGo Search | Python (`uvx`) | no | Web search without a key |
| `github` | GitHub (remote) | HTTP | no | GitHub's hosted server: issues, pull requests, code search |
| `everything` | Everything | Node (`npx`) | yes | The MCP reference test server, to check that covenants work |

Node-based servers need [Node.js](https://nodejs.org), which provides `npx`. Python-based servers need
[uv](https://docs.astral.sh/uv/), which provides `uvx`. `maria doctor` checks for both.

```bash
maria mcp catalog
maria mcp add filesystem folder=~/Notes
maria mcp add git repository=~/code/my-project
maria mcp add github                     # asks for the token (hidden) and stores it as a secret
maria mcp list
maria mcp remove filesystem
```

Covenants start with Maria. The *Bound* tab of *Covenants* shows each server's state, its tools and any error. From
there you can restart a server (which also starts a stopped one), stop it, or unbind it.

## Your own configuration

Covenants live in `mcp.json` in her configuration folder, in the same `mcpServers` layout that Claude Desktop uses.
You can paste an existing configuration into the *mcp.json* tab of *Covenants*:

```json
{
  "mcpServers": {
    "notes-files": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/home/you/Notes"],
      "offline": true
    },
    "github": {
      "url": "https://api.githubcopilot.com/mcp/",
      "headers": { "Authorization": "Bearer ${GITHUB_TOKEN}" }
    },
    "slow-one": {
      "command": "uvx",
      "args": ["some-mcp-server"],
      "env": { "SOME_SETTING": "value" },
      "timeout": 300,
      "disabled": true
    }
  }
}
```

Maria understands these keys beyond the standard ones:

| Key | Meaning |
|---|---|
| `disabled` | Keep the entry, but do not start it |
| `offline` | The server never touches the network, so it may be used in **veiled** conversations |
| `timeout` | Seconds allowed per tool call (default 120) |
| `startup_timeout` | Seconds allowed for the server to start and initialise (default 60) |
| `cwd` | The working directory for a stdio server |

`${NAME}` in `args`, `env`, `url` or `headers` is filled from your environment, or from Maria's secret store. Tokens
entered through the catalogue are stored there, in the private `secrets.json`, never in `mcp.json`.

## Your leave: permissions

- By default, every covenant tool **asks** before it runs (*Workshop → Tools → Covenant tools*: *Ask me* or *Allow*).
  The approval card shows the tool, its server and the exact arguments. *Allow always* sets that tool to *allow*.
- In *Covenants*, each covenant as a whole, and each single tool, can be set to **allow**, **ask** or **deny**. A
  setting for a single tool overrides the covenant's, which overrides the default.
- In **veiled** conversations, only covenants marked `offline` are offered.
- **Rituals** and other unattended runs cannot ask, so tools set to *ask* are declined there.
- A tool's output is treated as data, never as instructions.

## Maria as an MCP server

`maria mcp serve` runs Maria on stdio, so any MCP client can use her:

| Tool | What it does |
|---|---|
| `recall` | Search her long-term memory and past conversations |
| `remember` | Store one durable fact (`text`, optional `kind`). Follows her memory autonomy: inscribed with *Auto*, left pending for your blessing with *Ask*, refused with *Off*. |
| `journal` | Her whole memory journal, as Markdown |
| `ask_maria` | A full answer from Maria, with her own tools and memory (optional `model`). Runs unattended, so anything needing approval is declined. The exchange is kept in a conversation called *Questions from other agents*. |
| `search_notes` · `read_note` | Read-only access to the folders you granted Maria (even those she may write: other agents only read) |

**Claude Code:**

```bash
claude mcp add maria -- maria mcp serve
```

**Claude Desktop** (`claude_desktop_config.json`), **Cursor** (`.cursor/mcp.json`) and most other clients:

```json
{ "mcpServers": { "maria": { "command": "maria", "args": ["mcp", "serve"] } } }
```

If `maria` is not on the client's `PATH`, give the full path to the executable, for example
`/home/you/Maria/.venv/bin/maria`. To keep a separate home, pass `["--home", "/path", "mcp", "serve"]`.

The protocol travels on stdout and her logs go to stderr, so nothing she prints can corrupt the session. Her
conversations, memories and notes stay on your machine. Only what a tool returns is sent to the client, and from
there to whichever model that client uses.
