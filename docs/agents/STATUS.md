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
| Gothic interface | Implemented | Browser checks with Playwright and scripted models; screenshots in `docs/screenshots/` |
| Dividing the hunt | Implemented | Unit tests (`test_divide`, one server test); browser check of the Divide mode, the live and saved card, the Workshop section and tier suggestions |
| Folder grants (read only / read and write) | Implemented | Unit tests (`test_folders`, with a check that the tests fail when the guard is removed); browser check of the Archive (tree badges, read-only note, granting, refusing, switching access); `maria folders` run in a sandbox |
| Private folders | Implemented | POSIX: unit tests and real runs. Windows: the access-list logic is unit-tested on raw security descriptors; **the Windows API calls have never run on Windows** |
| *Let her rest* and `maria stop` | Implemented | Server test; real server stopped by `maria stop` and from the window (Playwright) |
| `install.sh` (Linux) | Implemented | Run in a sandboxed home: from a folder, from an archive URL, piped into `sh`, re-run to update, uninstall; shellcheck clean; safety tests (`test_installers`) |
| `install.sh` (macOS branch: `Maria.app`, icon) | Implemented | **Not run**: no macOS machine was available |
| `install.ps1`, `Install Maria.bat` | Implemented | **Not run**: PowerShell was not available. Reviewed by hand; ASCII and CRLF checked by tests |

The suite has 123 tests and needs no network or model. Last full run: all passed (Linux, Python 3.13).

## Known limits

- **The one-line installers need a public repository with the code on `main`.** The archive URL currently returns an
  HTML page and `main` does not exist on the remote. The installers then try `git` with the user's own login, which
  fails until `main` exists. The double-click installers work from a download or a clone.
- **No live model has been run against Maria in this environment.** Answers were exercised with scripted models and
  the offline demo vessel.
- **Division depends on the planner** returning JSON. If it does not, Maria answers directly and the card says the
  division was skipped.
- **On Linux, her own window** (`--desktop`) needs GTK or Qt bindings from the system, so the Linux shortcut opens the
  browser instead.
- **No licence** has been chosen. All rights are reserved by the owner until one is added.

## Blocked

- **Pushing to GitHub.** Pushes to `KernelErlang/Maria` are refused with HTTP 403 ("Claude doesn't have GitHub access
  to KernelErlang/Maria"). The owner must install the Claude GitHub App on the repository, or reconnect GitHub.
  The commits exist locally, and a git bundle of the branch was handed to the owner.

## Next steps

1. Push the branch once access is granted; merge to `main` if the owner wishes, so the one-liners work.
2. Run `install.ps1` on Windows 10 and 11: a fresh install, an update, uninstall, the shortcut and her own window.
3. Run `install.sh` on macOS: `Maria.app`, its icon, her own window, uninstall.
4. Confirm the Windows access lists on a real machine: `maria doctor`, then `maria doctor --repair` on a widened folder.
5. Try grounded answers and division with real models (a local Ollama model and a free cloud tier).
6. Choose a licence.

## Proposed (ideas, not approved)

- `maria update`, a command that re-runs the installer.
- A Flatpak or AppImage for Linux, and signed installers for Windows and macOS.
- Showing the planner's reasoning for each part's rating in the division card.
