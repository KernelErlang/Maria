---
purpose: "Where everything lives in Maria's code, and which files a typical change touches"
update_when: "A module, endpoint, event or setting group is added, moved or removed"
status: active
---

# Code map

How a turn flows, how storage is laid out and how the server is guarded are described once, in
[`docs/ARCHITECTURE.md`](../ARCHITECTURE.md). This note is the index: where to look.

## Python (`src/maria/`)

| Path | What it is | Look here for |
|---|---|---|
| `core.py` | `Maria`, the application object shared by the server and the CLI | Start-up, runs, consents, status, privacy problems |
| `config.py` | Pydantic settings (`Settings` and its groups) and the secret store | A new setting: add it to its group, with bounds |
| `paths.py` | Where files live, private folders, atomic writes | `ensure_private_dir`, `privacy_problems`, `repair_privacy` |
| `winacl.py` | Windows access lists: build, parse, assess, apply (ctypes, `advapi32`) | Anything about folder privacy on Windows |
| `persona.py` | Her manner: the system prompt's voice, greetings | Changing how she speaks |
| `agent/runner.py` | One turn: modes, routing, consent, tools, grounding, division, saving | Most behaviour changes |
| `agent/divide.py` | Dividing a task: plans, tiers, order, batches, prompts, tier suggestions | Pure functions; the runner calls them |
| `agent/context.py` | The context-window planner and compaction | Token budgets |
| `agent/tools.py` | Built-in tools and MCP tools behind one `ToolSpec` interface | A new tool |
| `agent/toolkit.py` | What every tool shares: `ToolSpec`, `ToolContext`, `ToolOutput`, `ToolFailure`, `_schema` (apart, so tool modules and the registry need not import each other) | The shape of a tool |
| `agent/crafts.py` | The tools that make files (deck, document, workbook, quiz, email draft, event): when each is offered (`TOPICS`, `SETTING`), pictures and their judge, delivery as a download card, saving into a folder with approval | A new kind of file |
| `llm/think.py` | Splitting `<think>` from answers; `quiet` (Qwen3's `/no_think`) for background work and *Think before answering* | Thinking models |
| `llm/client.py` | Streaming clients: OpenAI-compatible, Ollama, demo | Provider quirks, `ModelError` kinds |
| `llm/router.py` | Model references, routes, fallbacks, discovery, availability | Which vessel answers |
| `llm/providers.py` | Provider presets (local and free cloud) | A new provider |
| `memory/` | `store.py` (SQLite), `bank.py` (the one door to memory), `journal.py`, `reflect.py`, `commands.py` | Memory behaviour |
| `office/` | `slides.py` (decks), `document.py` (Word), `sheet.py` (Excel, `safe_formula`), `quiz.py` (the quiz and its page), `mail.py` (drafts: `.eml`, `mailto:`), `calendar.py` (`.ics`), `images.py` (Commons search, guarded download, picture checks, candidates), `judge.py` (the vision vessel that chooses pictures) | Files she makes |
| `vault/` | `vault.py` (one guarded folder and its access level), `library.py` (every granted folder, routed by label), `retrieval.py` (passage index), `grounding.py` (verified quotations) | Notes, folder grants and grounded answers |
| `mcp/` | `client.py`, `manager.py`, `catalog.py`, `server.py` (Maria as an MCP server) | Covenants |
| `server/app.py` | FastAPI app, the `Guard` middleware, every API route | A new endpoint |
| `server/launch.py` | Token, port, browser or desktop window, `rest` hook, `stop_running` | Starting and stopping |
| `server/phone.py` | Phone access: listeners on home-network addresses switched on and off while she runs, `lan_addresses`, the QR code | Using her from a phone |
| `cli.py` | The `maria` command (Typer) | A new command |
| `doctor.py`, `rituals.py`, `web.py`, `attachments.py`, `safety.py` | Self-examination, schedules, web tools, file reading, small guards | |

## The interface (`src/maria/static/`)

Plain ES modules, no build step. `index.html` has no inline script (strict CSP).

| Module | Role |
|---|---|
| `app.js` | Boot, the app-wide event stream, wiring between parts, *Let her rest* |
| `api.js` | `get`/`post`/`patch`, server-sent events (`readEvents`, `followRun`, `connectEvents`), downloads |
| `chat.js` | Messages, the live answer (`LiveAnswer`), tool, approval and division cards |
| `composer.js` | The composer, mode chips (`MODES`), slash commands (`COMMANDS`), incantations |
| `guide.js` | *How to use Maria*: nine pages of plain, numbered steps (`GUIDE`), each with buttons that open the right place |
| `workshop.js` | Every setting, by tab (`vessels`, `manner`, `memory`, `privacy`, `context`, `tools`, `appearance`, `system`) |
| `panels.js` | The Journal, Archive, Covenants and Rituals rooms |
| `palette.js` | Command palette (`commands()`), search, shortcuts |
| `ui.js`, `icons.js`, `markdown.js` | Elements, dialogs and toasts; icons; the escaping Markdown renderer |
| `effects.js`, `art.js`, `early.js` | Themes, particles, sounds; the SVG art; the theme before first paint |
| `state.js`, `sidebar.js`, `onboarding.js`, `voice.js` | Shared state and events; conversation list; first-night guide; speech |
| `css/maria.css` | All styles, with theme variables |

## API (all under the `Guard`: token, host check, `X-Maria` on writes)

| Group | Routes |
|---|---|
| App | `GET /api/ping` (no token), `/api/bootstrap`, `/api/status`, `/api/greeting`, `/api/doctor`, `/api/events` (SSE), `POST /api/rest` |
| Settings and vessels | `GET`/`PATCH /api/settings`, `GET /api/models`, `/api/providers…` (add, edit, key, test, refresh, discover), `GET /api/divide/suggest` |
| Conversations | `/api/conversations…` (list, create, read, edit, delete, branch, compact, reflect, export, import), `/api/messages/{id}`, `/api/search` |
| Answers | `POST /api/chat` returns a run id; `GET /api/runs/{id}/events` (SSE); `POST /api/runs/{id}/cancel`; `/api/approvals…` |
| Memory | `/api/memories…`, `/api/memory/journal`, `/api/memory/export`, `/api/memory/import`, `/api/memory/maintenance` |
| Notes | `/api/notes/tree` (with each grant's status), `/read` (with the note's access), `/search`, `/save` (403 in a read-only folder), `/index/rebuild`, `DELETE /api/notes/index` |
| Other | `/api/attachments…`, `/api/prompts…`, `/api/rituals…`, `/api/mcp…`, `/api/privacy/consents`, `GET /api/backup` |

## Run events (`/api/runs/{id}/events`)

`start`, `user_message`, `status`, `context`, `text`, `reasoning`, `step`, `step_text`, `tool_start`, `tool_end`,
`approval`, `notice`, `model`, `division`, `subtask`, `reset`, `message`, `error`, `done`.

## Which files a typical change touches

- **A new setting:** `config.py` (with bounds) → where it is used → `workshop.js` → a test → the README or guide.
- **A new mode:** `runner.py` (`_MODE_PREFIX`, modes) → `server/app.py` (`ChatBody.mode`) → `cli.py` (`ask --mode`)
  → `composer.js` (`MODES`, `COMMANDS`) → `chat.js` (`MODE_LABEL`, `MODE_ICON`).
- **A new run event:** `runner.py` (`emit`) → `chat.js` (`LiveAnswer`) → `cli.py` (`_stream_turn`).
- **A new tool:** `agent/tools.py` (schema, permission, privacy) → tests in `test_agent.py`.

## Outside the package

- `install.sh`, `install.ps1`, `Install Maria.bat`, `Install Maria.command`: the installers.
- `.github/workflows/checks.yml`: CI on Linux, Windows and macOS (tests, and the one-line installers end to end).
- `dev/stage.py`: the scripted staging server for browser checks.
- When the interface changes a label, update the steps in `guide.js` that name it.
