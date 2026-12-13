---
purpose: "What the tests cover, how to write new ones, and what cannot be tested here"
update_when: "A suite, fixture or verification method is added or changed"
status: active
---

# Testing

The suite needs no network and no model: `.venv/bin/python -m pytest -q -p no:warnings` (187 tests: one runs only
on Windows, one only with the open internet in CI).

## Suites

| File | Covers |
|---|---|
| `test_llm.py` | Clients, streaming, `<think>` splitting, token estimates, routing and fallbacks |
| `test_memory.py` | The store, de-duplication, credential guard, budgets, journal round trip, reflection, local commands |
| `test_agent.py` | The turn runner: both tool protocols, switching, argument repair, fallbacks, veil and consent, redaction, compaction, rituals |
| `test_divide.py` | Plan validation, tiers, order, batches, chains, prompts, suggestions, and divided turns end to end |
| `test_folders.py` | Folder grants: read only and read and write, several folders, refused grants, tools, the API, the index |
| `test_presentations.py` | Deck descriptions repaired, every layout and theme drawn, pictures checked and guarded, the tool offered only for slides, veiled decks, downloads, saving into folders by grant; one live Commons test (CI only, `MARIA_LIVE_NET=1`) |
| `test_crafts.py` | Picture judging (the reply parser, choose / reject / fall back, which vessel may look, a whole turn with a scripted vision vessel); quizzes (repair, escaping); email drafts (clean headers, attachments made in the same turn, never sent); calendar events (valid, escaped, folded); Word documents (structure, lists that restart, pictures, sources); workbooks (numbers, safe formulas, stored totals, a chart); topic gating and settings; downloads |
| `test_imports.py` | Every module imports first, on its own, in a fresh interpreter (catches import loops that work in only one order) |
| `test_doctor.py` | The self-examination: its slow parts never stall her event loop, its two network questions run side by side (seen failing with the old code), an absent server is reported, the archive check uses its own connection |
| `test_phone.py` | Phone access with real listeners on 127.0.0.2: guarded like her window, on and off from the Workshop, remembered, started with her, a new link shutting out the old one, private addresses only (skipped on macOS, which routes only 127.0.0.1) |
| `test_thinking.py` | `/no_think` only for models that think by choice; background work asks for it and leaves room for models that always think; *Think before answering* off reaches her answers |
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

**Windows, menus and lists:** `dev/windows_check.js` checks that the model menu, the Workshop, the guide, the command
palette, the welcome guide and a small dialog scroll with the wheel, can be clicked, and close with a click outside,
with hundreds of models. Start the staging Maria with `MARIA_STAGE_MANY=1` (cloud keys and 320 OpenRouter models),
then run it at three sizes: `1366 768`, `1280 600` and `390 844`. With `MARIA_STAGE_SLOW_DOCTOR=3` the System tab's
examination takes three seconds, and the check that every Workshop tab shows its page within 300 ms means something. Run it after any change to `ui.js` (menus, modals,
sheets), the Workshop's vessels, or the welcome guide.

## On real Windows, macOS and Linux machines (CI)

`.github/workflows/checks.yml` runs on every pull request, on `main`, and by hand (*Actions → checks → Run
workflow*, or `gh api -X POST repos/OWNER/REPO/actions/workflows/checks.yml/dispatches -f ref=BRANCH`):

- **tests** on `ubuntu-latest`, `windows-latest` and `macos-latest`: lint and the whole suite (on Windows this
  includes the real security calls of `winacl.py`);
- **one-line install** on all three, from an empty folder, fetching the installer from the commit under test:
  `irm … | iex` in Windows PowerShell 5.1, `curl … | sh` elsewhere; then the launcher, PATH, shortcuts and icon,
  private folders, `serve`, `ask`, `stop`, and an uninstall that must leave her data.

Read a failed job's log with `gh api repos/OWNER/REPO/actions/jobs/JOB_ID/logs`.

**Installers: test updates, not only fresh installs.** pip treats a web address differently from a folder: with the
same version installed, `--upgrade` from a URL does nothing. CI runs each installer a second time and fails if a
marker added to the installed code survives.

## What cannot be tested here, and must be said so

- **Live models.** Grounding and division are tested with scripted replies, which show that failure modes are
  handled, not how often a real model triggers them.
- **Windows and macOS here.** This container is Linux. Windows and macOS are covered by CI instead (below); what CI
  cannot do is a person's part: opening her window from a shortcut, the double-click installers (they wait for a key).
- **Her own window** (`pywebview`) has not been opened in these sessions.
