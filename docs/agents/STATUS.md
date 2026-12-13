---
purpose: "The current state of Maria: what works, how it was verified, what is open"
update_when: "Something becomes done, verified, broken or blocked, or a next step changes"
status: active
---

# Status

*Last updated: 2026-12-09.*

## Done, and how it was verified

| Area | State | Evidence |
|---|---|---|
| Core: settings, model clients, router, memory, journal, reflection | Implemented | Unit tests (`test_llm`, `test_memory`) |
| Agent loop: tools, both tool protocols, fallbacks, veil and consent, context window | Implemented | Unit tests with scripted models (`test_agent`) |
| Notes: guarded folder, hybrid retrieval, grounded answers | Implemented | Unit tests (`test_vault`) |
| Kira's recorded faults L02, L03, L05, L06, L07, L09 | Handled | Unit tests with scripted replies that reproduce each fault; **not** re-run against live models |
| MCP client, covenant manager, Maria as an MCP server | Implemented | Unit tests with a fake MCP server (`test_mcp`) |
| Server and CLI | Implemented | Unit tests (`test_server`), manual runs of `maria serve` and `maria stop` |
| Gothic interface | Implemented | Browser checks with Playwright and scripted models; screenshots in `docs/screenshots/`. Windows, menus and long model lists: `dev/windows_check.js` at a laptop, a short and a phone screen (2026-12-13, all checks pass) |
| Dividing the hunt | Implemented | Unit tests (`test_divide`, one server test); browser check of the Divide mode, the live and saved card, the Workshop section and tier suggestions |
| Folder grants (read only / read and write) | Implemented | Unit tests (`test_folders`, with a check that the tests fail when the guard is removed); browser check of the Archive (tree badges, read-only note, granting, refusing, switching access); `maria folders` run in a sandbox |
| Private folders | Implemented | POSIX: unit tests and real runs. Windows: unit tests on raw security descriptors, and on a real Windows machine in CI: a folder is created private, widened to Everyone, detected and repaired; the installed Maria's folders are checked private |
| *Let her rest* and `maria stop` | Implemented | Server test; real server stopped by `maria stop` and from the window (Playwright) |
| `install.sh` (Linux) | Implemented | Run in a sandboxed home: from a folder, from an archive URL, piped into `sh`, re-run to update, uninstall; shellcheck clean; safety tests (`test_installers`) |
| `install.sh` (macOS branch: `Maria.app`, icon) | Implemented | Run in CI on GitHub's macOS machine, piped from the commit's raw URL: `Maria.app` and its `maria.icns`, start, answer, stop, uninstall. Not opened by a person (her window, the Dock icon) |
| `install.ps1` | Implemented | Run in CI on GitHub's Windows machine exactly as a user would, `irm … \| iex` in Windows PowerShell 5.1 from an empty folder: PATH, both shortcuts with her icon, private folders, start, answer, stop, uninstall, and no side effects in the session. The first run found a real bug (see the changelog) |
| `Install Maria.bat`, `Install Maria.command` | Implemented | Not run: they wait for a key press or a person. Each only calls the installer above |
| Presentations (PowerPoint) | Implemented | Unit tests; decks rendered with LibreOffice and inspected; a browser run (card, Download, the file opens); a live Wikimedia Commons test in CI. **Made once by a live model** (2026-12-11, the owner's Windows PC, LM Studio, a 14B model with a 4B vision judge): the deck was made with a Commons picture and saved with approval, which found the flaws fixed in 1.2.1; it took about 47 minutes because the two models overflowed the GPU's memory. Not yet opened in PowerPoint by us |
| Word documents, Excel workbooks, quizzes, email drafts, calendar events | Implemented | Unit tests (`test_crafts`, with a check that they fail when the formula guard or the quiz page's escaping is removed); documents and workbooks rendered with LibreOffice and inspected (fixes: numbered lists that ran on across lists, totals shown as 0 by viewers that do not recalculate, the print layout); a browser run with scripted models: each card, the quiz taken in the chat and its score, the email card and its mail link, each download, the quiz page opened offline, a phone-sized screen. **Not** yet made by a live model, nor opened in Word, Excel, Outlook or a mail program |
| Choosing pictures by sight | Implemented | Unit tests: the reply parser, choose / reject all / fall back on failure, which vessel may look (cloud needs consent, never when veiled), and a whole turn in which a scripted vision vessel receives the candidates as images. **Not** run with a live vision model |
| Phone access (Workshop switch, QR code, new link) | Implemented | Unit tests with real listeners (`test_phone.py`, seen failing when the listener is unguarded); a browser run with a desktop and a phone-sized browser: switch on, QR code decoded by OpenCV to the exact link, the phone opens Maria and talks to her, switch off refuses connections within about a second, a new link shuts the phone out and keeps the window in; `maria serve --lan` run for real (listens only on 127.0.0.1 and the home-network address); the microphone hidden on a non-loopback address. CI: the listener tests pass on Linux and Windows; macOS skips them (it does not route 127.0.0.2). **Not** tried with a real phone, nor through Windows Firewall |
| How to use Maria (in-app guide) | Implemented | Browser check: every entry point (?, F1, `/guide`, palette, welcome card, Workshop), all nine pages, the buttons that open the right place, a phone-sized screen |

The suite has 184 tests (one runs only on Windows, one only with the open internet in CI) and needs no network or model. CI (`.github/workflows/checks.yml`) runs it on Linux, Windows and macOS. Last full run: 182 passed and 2 skipped (Linux, Python 3.13).

## Known limits

- **No live model has been run against Maria in this environment.** Answers were exercised with scripted models and
  the offline demo vessel.
- **Division depends on the planner** returning JSON. If it does not, Maria answers directly and the card says the
  division was skipped.
- **On Linux, her own window** (`--desktop`) needs GTK or Qt bindings from the system, so the Linux shortcut opens the
  browser instead.
- **No licence** has been chosen. All rights are reserved by the owner until one is added.

## Blocked

- Nothing at present. (`main` now exists and the one-line installers fetch from it; the owner has installed and
  updated Maria with them on Windows.)

## Next steps

0. Make a start-up failure visible when she is opened from a shortcut (it hides the console, so an error looks like
   "opens and closes at once"): show a message box on Windows, or log to a file and say where. Found when a user's
   old SQLite broke the archive (fixed 2026-12-10).

1. Ask a live model for each kind of file (deck, document, workbook, quiz, email, event) and open the results in
   PowerPoint, Word, Excel and a mail program; try picture judging with a local vision model.
2. Open Maria from the Windows shortcut on a real desktop (CI cannot click): her own window, the tray of the console.
3. Open `Maria.app` on a real Mac: her own window and the Dock icon.
5. Try grounded answers and division with real models (a local Ollama model and a free cloud tier).
6. Choose a licence.

## Proposed (ideas, not approved)

- `maria update`, a command that re-runs the installer.
- A Flatpak or AppImage for Linux, and signed installers for Windows and macOS.
- Showing the planner's reasoning for each part's rating in the division card.
