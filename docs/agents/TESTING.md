---
purpose: "What the tests cover, how to write new ones, and what cannot be tested here"
update_when: "A suite, fixture or verification method is added or changed"
status: active
---

# Testing

The suite needs no network and no model: `.venv/bin/python -m pytest -q -p no:warnings` (123 tests).

## Suites

| File | Covers |
|---|---|
| `test_llm.py` | Clients, streaming, `<think>` splitting, token estimates, routing and fallbacks |
| `test_memory.py` | The store, de-duplication, credential guard, budgets, journal round trip, reflection, local commands |
| `test_agent.py` | The turn runner: both tool protocols, switching, argument repair, fallbacks, veil and consent, redaction, compaction, rituals |
| `test_divide.py` | Plan validation, tiers, order, batches, chains, prompts, suggestions, and divided turns end to end |
| `test_folders.py` | Folder grants: read only and read and write, several folders, refused grants, tools, the API, the index |
| `test_vault.py` | Path guards, listing, search, edits with backups and stale checks, the index, grounding, Kira's faults |
| `test_privacy.py` | Private folders on POSIX, and Windows access lists parsed from raw bytes |
| `test_mcp.py` | The MCP client and manager against `fake_mcp_server.py`, and Maria as an MCP server |
| `test_server.py` | The `Guard` (token, host, CSRF, cookie), SSE, every API group, `/api/rest`, divide mode |
| `test_installers.py` | `install.sh` parses; uninstall removes only marked things and never her data; Windows files keep ASCII and CRLF |

## Fixtures and fakes

- **`make_app`** (`tests/conftest.py`) builds a `Maria` in a temporary home with a local vessel (`local/m`) and a cloud
  one (`cloudy/big`). Pass `clients={"local": Scripted(...), "cloudy": Scripted(...)}` and any settings patch.
- **`Scripted`** (`tests/test_agent.py`) is a fake model. It plays back one script per call (a list of events, or an
  exception such as `ModelError(..., kind="rate_limit")`), records each call in `.calls`, and answers background
  chores (titles, suggestions, reflection) on its own.
- **`turn(app, conversation_id, text, approve=...)`** runs one turn and returns its events; `approve` answers approval
  cards.
- Server tests use Starlette's `TestClient` with the token in `X-Maria-Token`.

## Browser checks

Not part of `pytest`. Use `dev/stage.py` and a Playwright script (see [WORKFLOW.md](WORKFLOW.md)). Check for page
errors (`page.on('pageerror')`) and failed requests as well as looking at screenshots.

## What cannot be tested here, and must be said so

- **Live models.** Grounding and division are tested with scripted replies, which show that failure modes are
  handled, not how often a real model triggers them.
- **Windows.** `winacl.py`'s ctypes calls, `install.ps1` and `Install Maria.bat` have not run on Windows.
- **macOS.** `install.sh`'s `Maria.app` and icon steps, and `Install Maria.command`, have not run on macOS.
- **Her own window** (`pywebview`) has not been opened in these sessions.
