# Architecture

Maria is one Python process, and the browser talks to it. A single application object (`maria.core.Maria`) holds
settings, the archive, the memory bank, the model router, covenants and the approval queue. Both the web server and
the command line use that object.

```text
 browser (vanilla ES modules, no build)            terminal (maria chat / ask / …)
        │  JSON + server-sent events                     │
        ▼                                                ▼
 server/app.py  ── Guard: host, token, X-Maria, CSP ──  cli.py
        │                                                │
        └──────────────────►  core.Maria  ◄──────────────┘
                                  │
     ┌──────────────┬─────────────┼───────────────┬─────────────────┬──────────────┐
     ▼              ▼             ▼               ▼                 ▼              ▼
 agent/runner   llm/router   memory/bank     vault/            mcp/manager     rituals
 (one turn)     + clients    + store         (notes, index,    (covenants)     (scheduler)
     │          (OpenAI,     + journal        grounding)            │
     │          Ollama,      + reflect                              ▼
     │          demo)                                          MCP servers
     ▼
 agent/context (window planner) · agent/tools (built-ins + MCP tools) · approvals · event bus
```

## A turn, step by step

1. **The browser posts** `POST /api/chat` with the text, attachments, mode and optional model. The server creates a
   **run** and returns its id at once. The page follows `GET /api/runs/{id}/events` (server-sent events). A run keeps
   its events, so a reconnecting window catches up.
2. **Local commands first.** `remember that …`, `/memory …`, `/personality …` and `/help` are answered by
   `memory/commands.py` without any model. A request to list notes takes a fast path, and pure small talk runs without
   tools.
3. **Choosing a vessel.** `llm/router.py` resolves the conversation's model, or picks a route (`classify_task`), and
   returns ordered candidates. For each candidate, the **veil** and **consent** gate in `agent/runner.py` decides
   whether it may read the conversation. A cloud provider may need an approval card, and a veiled conversation skips
   cloud models.
4. **Planning the window.** `agent/context.py` budgets the request. The system prompt comes first: persona from
   `persona.py`, the situation, tool rules, memories from `MemoryBank.relevant`, and the chapter summary. Then come
   tool schemas, the answer reserve, the newest message, pinned messages and history, newest first. When the window
   passes `compact_at`, or something had to be left out, older pages are condensed into the running summary first.
5. **The loop.** The model streams `text`, `reasoning`, `tool_calls` and `usage` events, normalised by
   `llm/client.py`; `<think>` blocks are split out by `llm/think.py`. Tool calls are native, or come through the JSON
   action protocol. Each call is parsed, validated against its schema, checked for permission, executed with a
   timeout, timed and reported (`tool_start` / `tool_end`). Writes wait for a human through `Approvals`. The loop is
   bounded by `max_iterations`, and repeated identical calls are refused.
   *Divided tasks* (`agent/divide.py`) insert a step here. A planner splits the request into rated parts. Each part
   runs on the first ready vessel of its tier, through the same veil and consent gate, with no tools and only the
   context it needs: strong parts first and alone, lighter parts side by side. Their results reach the final pass as
   a block of data in the system prompt. The live progress streams as `division` and `subtask` events.
6. **Failure is handled in place.** A model that refuses native tools is switched to JSON and remembered (`model_caps`
   table). A context-length error trims and retries once. Rate limits and outages fall to the next candidate in the
   same route.
7. **Saving.** The answer is stored with its reasoning, steps, sources, model, tokens and timings, and the message
   tree advances.
8. **Afterwards, in the background:** a title, follow-up suggestions, and every few messages a **reflection**
   (`memory/reflect.py`). Those changes reach every open window through the event bus (`GET /api/events`).

## Storage

`memory/store.py` keeps one SQLite file in WAL mode, with `secure_delete` and incremental vacuum:

| Table | Holds |
|---|---|
| `conversations` | Title, veil, model, pin, archive flag, current leaf, running summary, chapter (`episode`) |
| `messages` | A tree (`parent_id`): edits and regenerations become branches. Bodies are compressed JSON. |
| `message_fts`, `episode_fts` | Contentless FTS5 indexes (Porter stemming, diacritics folded) |
| `memories`, `memory_fts` | Memories and their search index (with optional local embedding vectors) |
| `attachments` | Uploaded files, compressed (images stored as they are) |
| `prompts`, `rituals` | Incantations and scheduled rituals |
| `consents` | Which providers may read which conversations (`*` for always) |
| `model_caps` | What each model was found to support |

Dreams use a second store opened on `:memory:`. Notes are never copied into the archive: `vault/retrieval.py` keeps
a separate, derived index over the granted folders under `data/index/`.

## Memory

`memory/bank.py` is the single door to memory. It de-duplicates, refuses secrets, recalls within a budget, enforces
the caps, and keeps `MARIA_MEMORY.md` in sync in both directions (`memory/journal.py`). See [MEMORY.md](MEMORY.md).

## Notes

- `vault/vault.py` is one guarded folder with its access level (`read` or `write`). Paths are validated, reads are
  paged, and writes are two-step proposals: `propose_*` builds a diff, and `commit` checks for staleness, backs up the
  original and writes. Both refuse unless the folder is granted `write` and the system lets this account write there;
  `commit` checks again, in case the grant changed while the user decided.
- `vault/library.py` holds every granted folder behind the same interface. With several folders, a path begins with
  the folder's label, and each operation is routed to that folder and checked against its own grant. `core.Maria.vault`
  builds it from the settings, refusing grants that overlap each other or Maria's own folders.
- `vault/retrieval.py` is the passage index: FTS5 BM25, plus optional embeddings, combined by reciprocal-rank fusion.
- `vault/grounding.py` verifies quotations and builds citations.

## Covenants

- `mcp/client.py` speaks MCP over stdio and streamable HTTP.
- `mcp/manager.py` owns the configured servers: their lifecycle, `${NAME}` expansion and tool listing.
- `agent/tools.py` turns their tools into `ToolSpec`s beside the built-ins.
- `mcp/server.py` is Maria's own MCP server, on stdio.

## Files she makes

- `agent/crafts.py` holds the tools that make files: a deck, a Word document, an Excel workbook, a quiz, an email
  draft and a calendar event. Each is offered only when recent messages are about it and its setting is on.
- The model describes the file as data; `office/` draws it in code: `slides.py`, `document.py`, `sheet.py`,
  `quiz.py`, `mail.py` and `calendar.py`. Each has a `normalise` that repairs and bounds what a model wrote.
- `office/images.py` finds pictures (Wikimedia Commons, a URL, an attachment) through the web guard; with a vessel
  that can see, `office/judge.py` shows it the candidates and it chooses one, or none.
- The file is stored in `attachments` and shown as a card under her answer; a copy goes into a read-and-write folder
  only when asked, after approval. Nothing is sent anywhere: an email is a draft.

## The interface

`static/` holds plain files served as they are. It has no bundler and no framework:

| Module | Role |
|---|---|
| `app.js` | Boot, routing (`#c/<id>`, `#new`, `#dream`, rooms), keyboard shortcuts, the event bus |
| `api.js` | `fetch` wrapper (token header, `X-Maria`), SSE helpers, downloads |
| `state.js` | Shared state and a tiny emitter |
| `chat.js` | The thread: messages, streaming, tool cards, approvals, branches, header controls, context meter |
| `composer.js` | Input, modes, attachments, slash menu, incantations, drafts, editing |
| `sidebar.js` | Conversations by date, search, dreams, archive shelf, rooms, vessel status |
| `panels.js` | Rooms: journal, archive, covenants, rituals |
| `workshop.js` | Settings |
| `palette.js` | The command palette and shortcut list |
| `onboarding.js` | The first-night guide |
| `markdown.js` | The escaping Markdown renderer and code highlighter |
| `art.js` · `icons.js` · `effects.js` | SVG art generated in code, icons, themes, moon phase, particles, synthesised sound |
| `voice.js` | Dictation and read-aloud through the browser's speech APIs |
| `ui.js` | Elements, menus, modals, toasts, tooltips |

`index.html` carries no inline script, which keeps the CSP strict. `early.js` applies the saved theme before first
paint. `sw.js` is a minimal service worker: it shows an offline page for navigations and never caches the API.

## Server security

The `Guard` ASGI middleware in `server/app.py` checks every request:

- the Host allowlist, against DNS rebinding;
- the token, from a cookie or a header;
- on state-changing methods, the `X-Maria` header and a same-origin `Origin`;
- security headers: CSP, `X-Frame-Options: DENY`, `no-store` for the API.

`POST /api/rest` (*Let her rest*, `maria stop`) asks the launcher to stop the server. It works only when the server
was started by `maria`, which hands the app a `rest` hook (and, in desktop mode, closes the window too).

See [PRIVACY.md](PRIVACY.md).

## Tests

`tests/` holds a pytest suite that needs no network or model. Scripted fake clients play back model events, and a
fake MCP server (`tests/fake_mcp_server.py`) runs over stdio. It covers:

- the agent loop, both tool protocols, fallbacks, veils and consent, and redaction;
- memory: the store, de-duplication, budgets, the journal round trip and reflection validation;
- the vault's guards, retrieval and grounding;
- the MCP client, manager and server;
- the server's security guard, and the CLI;
- task division: plan validation, tiers, order, batches, fallbacks, the veil and the assembled answer;
- folder privacy, including Windows access lists parsed from raw security descriptors;
- the installers' safety rules: they remove only what they made, and never her data.

## Installers

`install.sh` (Linux and macOS) and `install.ps1` (Windows) create a private virtual environment outside her data
folders, install Maria from the folder they sit in or from a GitHub archive (falling back to `git`, which can use the
user's own login), then install the optional parts separately, read from Maria's own package metadata. They add a
`maria` launcher on `PATH` and a shortcut. Everything they create carries a `maria-installer` mark, and `--uninstall`
removes only marked things. `Install Maria.bat` and `Install Maria.command` are double-click wrappers. The
`.gitattributes` file pins their line endings.
