# CLAUDE.md: working on Maria

Maria is a local-first AI companion with a gothic, Bloodborne-inspired interface and the manner of Lady Maria of the
Astral Clocktower. It is a Python 3.11+ package (`maria-agent`, code in `src/maria/`): a FastAPI server, a vanilla-JS
interface with no build step, and the `maria` command. She keeps long-term memory in one SQLite file plus an editable
journal, talks to local or free cloud models, uses MCP servers, answers from a guarded notes folder with verified
quotations, can divide large tasks among models by difficulty, and makes PowerPoint presentations, Word documents,
Excel workbooks, quizzes, email drafts and calendar events. She may touch only the folders the user grants, each read
only or read and write.

## Read first

1. [`docs/agents/RULES.md`](docs/agents/RULES.md): the rules (the hard ones are repeated below).
2. [`docs/agents/STATUS.md`](docs/agents/STATUS.md): what is done, how it was verified, and what is open.
3. [`docs/agents/CODEMAP.md`](docs/agents/CODEMAP.md): where everything lives.

The index of every agent note is [`docs/agents/README.md`](docs/agents/README.md). User-facing guides are the
[README](README.md) and [`docs/`](docs).

## Hard rules

- **Kira is for reference only.** [Kira](https://github.com/arka18720-bit/KIRA) belongs to someone else. Read it;
  never edit, commit, branch, push, open issues or pull requests, or run anything that writes there (in Claude's
  cloud sessions it is checked out at `/home/user/KIRA`; `git -C /home/user/KIRA status --short` must stay empty).
- **Maria is the only place to write.** Every change goes to this repository, on the branch assigned to the session.
  Open a pull request only when the owner asks.
- **Nothing is copied.** A feature seen in Kira is re-implemented in Maria's own code. Kira's code, text, tests,
  prompts, comments and documents are never copied or closely paraphrased, even where Kira learned something from
  Maria.
- **Every feature is verified independently before it is added**, whether or not the idea came from Kira:
  - its own tests, written for Maria and seen to fail without the change where that is practical;
  - the full suite and the checks below passing;
  - a browser check for anything in the interface;
  - an honest record in the changelog of what was verified and what was not.

  "Kira has it" or "Kira's tests pass" is not evidence for Maria. These rules bind agents working on this
  repository; they do not limit Maria the app, which may work in any folder its user grants her.
- **No personal data.** Never write the owner's name, email address, city or other personal details into the
  repository. Test fixtures use the name *Ada* and the city *Lisbon*.
- **No model identifiers as authorship.** Do not write the identifier of the AI model doing the work into commits,
  code comments or docs. (Model names in provider presets and examples are product data and are fine.)
- **Never weaken a guard to pass a test**: folder grants (read only / read and write), note-write approvals, path
  guards, the server's token, host and CSRF checks, the veil and consent, secret redaction, private folders.
- **Report evidence honestly.** Say what ran (unit tests, a browser check, a live model) and what did not. A Linux run
  with scripted models proves nothing about a live model, Windows or macOS.

## Commands

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev,pdf]"
.venv/bin/python -m pytest -q -p no:warnings           # 187 tests, no network or model needed (CI: Linux, Windows, macOS)
.venv/bin/python -m pyflakes src tests dev              # lint (pip install pyflakes)
for f in src/maria/static/js/*.js; do node --check "$f"; done
sh -n install.sh                                       # the installer must stay POSIX sh (shellcheck -s sh, if you have it)
.venv/bin/python dev/stage.py /tmp/maria-stage 7790    # scripted models, for trying the interface in a browser
MARIA_HOME=/tmp/maria-try .venv/bin/maria serve --no-browser --port 7801   # a real server in a throwaway home
```

## After every change set

1. Add an entry at the top of [`docs/agents/CHANGELOG.md`](docs/agents/CHANGELOG.md), and one line to the log below.
2. Update [`STATUS.md`](docs/agents/STATUS.md) if something became done, verified, broken or blocked.
3. Record a design choice that a later agent might question in [`DECISIONS.md`](docs/agents/DECISIONS.md).
4. If behaviour changed, update the README and the guide in `docs/` that owns it, and the in-app guide
   (`src/maria/static/js/guide.js`) if a step or a label changed.

## Log (newest first; details in the changelog)

- **2026-12-13**: 1.3.1. The Workshop's System tab waited for her whole self-examination (3 s and more) and Manner &
  voice for the system's voices (1.5 s); every tab now shows at once and fills in (`sheet` swaps on a tab change).
  The examination runs off her event loop, its network questions side by side (`doctor.py`, `Store.examine`).

- **2026-12-13**: 1.3.0. Phone access from the Workshop (*System → Your phone*): a switch that opens and closes
  listeners on home-network addresses while she runs (`server/phone.py`, never `0.0.0.0`), a QR code, and *Forge a
  new link*; the microphone hidden where the page is not secure.

- **2026-12-13**: the rules on Kira written out for every assistant (`AGENTS.md`, new `GEMINI.md` and
  `.github/copilot-instructions.md`, `RULES.md` 2 to 3c): Kira for reference only, Maria the only place to write,
  nothing copied, every feature verified independently before it is added.

- **2026-12-13**: 1.2.2. Windows that could not scroll or close: the welcome guide (its model and free-key step was
  cut off, and only a button closed it), and model lists capped at 40 or 60 of OpenRouter's hundreds. Menus can now
  search (`menu(..., { filter })`); every window passes `dev/windows_check.js`.

- **2026-12-11**: the plan between Maria and Kira (Kira's author improves Kira with Maria; then the updated Kira
  guides Maria's next round), with the rules for that round, in [`docs/agents/KIRA.md`](docs/agents/KIRA.md).

- **2026-12-11**: 1.2.1. *Vessel that judges pictures* listed Ollama's suggested `gemma3` although it was never
  downloaded; it now lists only models a server reported (`listed` in `/api/models`). From the first deck a live
  model made: no more `.pptx.pptx` names, untitled slides, or placeholder (example.com) sources. Thinking:
  background work asks Qwen3-style models not to think (`llm/think.py: quiet`), and *Think before answering* can
  turn it off for her answers.

- **2026-12-10**, review of 1.2.0: an import loop (`agent/toolkit.py` now holds the shared tool types), quiz answers
  given as option text, the judge's prose replies; parallel picture downloads and lighter file handling.

- **2026-12-10**: 1.2.0. Word documents, Excel workbooks (safe formulas only), quizzes taken in the chat, email
  drafts (never sent) and calendar events (`agent/crafts.py`, `src/maria/office/`); pictures chosen by sight with a
  vision vessel (`office/judge.py`).

- **2026-12-10**: 1.1.0. Presentations: `create_presentation` makes PowerPoint decks (themes, shapes, charts, tables,
  notes, credited Commons pictures) from research, files or notes (`src/maria/office/`).

- **2026-12-10**: 1.0.2. Prices and other changing facts from the web: read from the page, sourced, or marked as
  unconfirmed (`WEB_GUIDE`), after a user got a stale price from a search snippet.

- **2026-12-10**: 1.0.1. A user's Windows Python had SQLite < 3.43 (no FTS5 `contentless_delete`), so Maria closed at
  once; then re-running the installer did not update her (pip skips a same-version URL). Both fixed; CI now tests
  updates.

- **2026-12-09**, after folder grants: CI on real Linux, Windows and macOS machines (tests, and the one-line
  installers end to end), which found and fixed a Windows installer bug and a macOS folder bug; the in-app guide
  *How to use Maria* (F1, the ? button, `/guide`).

- **2026-12-09**, after the agent notes: folder grants. She may use only the folders granted to her, each **read
  only** or **read and write**, enforced on every operation (`vault/library.py`, `maria folders`, the Archive's
  *Folders & index* tab); a stale-settings bug in that tab found by a browser check and fixed.

- **2026-12-09**, after `4aed576`: agent notes (this file, `AGENTS.md`, `docs/agents/`) and updated guides.
- **2026-12-09**, `4aed576`: *Let her rest* (`/api/rest`, `maria stop`); installers for Linux, macOS and Windows,
  with double-click versions; a fix for an unhandled rejection when the event stream broke.
- **2026-12-09**, `0515f70`: dividing the hunt: subtasks rated by complexity and importance, the hardest first on
  the strongest vessel, the rest on lighter ones; a live and saved division card; tier suggestions.
- **2026-12-09**, `ae04ea2`: Kira's recorded retrieval faults (L02, L03, L05, L06, L07, L09) handled in grounded
  answers; Windows folder access lists created privately and verified, with `maria doctor --repair`.
- **2026-12-09**, `35a3487` to `9ee32ce`: the whole of Maria (foundation, archive and agent loop, server and CLI, the
  interface), fixes found while documenting, then the README and guides with screenshots.
