---
purpose: "Every change set to Maria, newest first, with the reason for it"
update_when: "After every change set (and add one line to the log in CLAUDE.md)"
status: active
---

# Changelog

Commit hashes are given where the commit is known. Entries name the reason for a change as well as the change.

## 2026-12-13: every Workshop tab opens at once (1.3.1)

*Why:* the owner found that switching to the Workshop's System tab took time and seemed stuck, unlike the others.

- Measured with a staging Maria whose examination was slowed to three seconds (`MARIA_STAGE_SLOW_DOCTOR`, standing
  in for probing model servers that are not there, which takes about two seconds a port on Windows):
  - **System** took 3.0 to 3.3 s every time. It waited for the whole self-examination before showing anything, and
    the previous tab stayed on screen meanwhile.
  - **Manner & voice** took 1.5 s, waiting for the system's list of voices.
  - Every other tab took 13 to 33 ms.
- `ui.js: sheet`: a tab change now shows the new page at once and lets slow parts fill in where they stand. A
  refresh of the same tab (after a setting changes) is still built aside and swapped whole, so it does not jump.
- System tab: the last examination is shown at once, marked "examining again…", and replaced when the new one
  arrives. One runs at a time, shared by every visit. Its other parts appear without waiting.
- Manner & voice: the voice list fills in when the system has it.
- `doctor.py`: the folder-permission check and the archive check run in threads. The archive check runs on a
  read-only connection of its own (`Store.examine`), so her conversations go on while a large archive is checked.
  The active-vessel question and the search for local servers are asked side by side. Before, a slow examination
  could stall the rest of Maria too.
- Verified:
  - **every tab** shows its page in 12 to 45 ms with the slow examination (the check is now in
    `dev/windows_check.js`), and a return visit to System shows the last examination at once;
  - **`tests/test_doctor.py`**, three new tests. Its first version passed against the old code too, so it was
    strengthened until the old code fails it ("her loop stood still for 0.36 s");
  - **`maria doctor`** run in a throwaway home;
  - **the earlier checks** (the windows at three sizes, the file cards, phone access) still pass;
  - **the suite:** 187 tests, 185 passed, 2 skipped.

  Not verified: on the owner's Windows PC, where the examination's real cost was felt.

## 2026-12-13: phone access from the Workshop, with a QR code (1.3.0)

*Why:* the owner asked whether Maria works from a smartphone, then for a Workshop switch and a QR code.

- `server/phone.py` (new): `PhoneAccess` opens one listener per home-network address on her port, while she runs,
  and closes them when switched off. Each listener is a uvicorn server that leaves signals to the main one, and
  serves the **guarded** application, so the token, host check and CSRF checks apply to the phone as to the
  computer. The phone's host names are added to the guard's set while on, and removed after. `lan_addresses` now
  offers private ranges only (and 100.64.0.0/10, used by home VPNs). The main listener stays on 127.0.0.1: `--lan`
  no longer binds `0.0.0.0`, so she never listens on every network the computer is attached to.
- `server/app.py`: `GET/PUT /api/phone` (state, links, QR code; on or off, saved as `server.allow_lan`);
  `POST /api/phone/new-link` forges a new token, applies it at once (the guard and the page's own login), sets this
  window's cookie, and shuts out every other device. Phone access starts with her when it was left on, or with
  `maria serve --lan` (for that run only), and stops when she rests.
- Workshop → System → *Your phone*: the switch, the QR code (segno, a small pure-Python library, dark on white), steps,
  a shortened link with *Copy the link*, *Forge a new link*, and cautions (home Wi-Fi only, anyone with the link,
  the Windows firewall question, no dictation on the phone). The in-app guide has *Use Maria on your phone*.
- `voice.js`: dictation is offered only on a secure page. A home-network link is not one, so the phone hides the
  microphone instead of failing when it is pressed.
- `dev/stage.py` gains `MARIA_STAGE_LAN` (a stand-in home-network address).
- Verified:
  - **unit tests:** `test_phone.py`, five tests with real listeners on 127.0.0.2. With the listener given the
    unguarded app on purpose, they fail (200 where 401 is required).
  - **a browser run** with a desktop and a phone-sized browser:
    - switch on: the QR code appears, and OpenCV decodes it from the screenshot to the exact link;
    - the phone opens the link and talks to her;
    - switch off: connections are refused and the phone shows her out of reach;
    - *Forge a new link* keeps the window in and shuts the phone out, and the new link lets it back in.

    It found that switching off waited 2.4 seconds on the phone's open connection (now about a second), and that a
    reload check was fooled by her offline page (checked directly now).
  - **`maria serve --lan` run for real** in a throwaway home: it listens only on 127.0.0.1 and the home-network
    address (not on 127.0.0.3), a request without the token is refused, and `maria stop` closes everything.
  - **the microphone:** hidden on a non-loopback address, shown on the computer.
  - **the suite:** 184 tests, 182 passed, 2 skipped.

  - **CI:** the first run failed on Windows, in the test, not in Maria. Every check passed there (real listeners on
    127.0.0.2, the guard, the cookie), but Windows takes about two seconds to refuse a connection to a closed port, so
    the test's 2-second timeout fired first. It now allows ten seconds and still requires a refusal. macOS skips the
    three tests that need 127.0.0.2, so phone access is proven on Linux and Windows, not on macOS.

  Not verified: a real phone, Windows Firewall's question, Edge's WebView2.

## 2026-12-13: the rules on Kira, for every assistant (notes only)

*Why:* the owner asked that every AI assistant working here be told that Kira is for reference only, Maria is the
only place to write, nothing is copied, and every feature is verified independently before it is added.

- The hard rules in `CLAUDE.md`, `AGENTS.md` and `docs/agents/RULES.md` (rules 2, 3, and new 3a to 3c) now say so
  in those words. "Verified independently" means Maria's own tests (seen to fail without the change where practical),
  the full suite and lint, a browser check for the interface, a measured gain for a borrowed idea, and an honest
  changelog entry. "Kira does it" is not evidence.
- New `GEMINI.md` and `.github/copilot-instructions.md` repeat the rules for assistants that read those files.
- The rules bind agents working on this repository, not Maria the app, which may work in any folder her user grants
  (Kira's folder on its author's machine included, as the owner's plan intends).

## 2026-12-13: windows that scroll, and close with a click outside (1.2.2)

*Why:* the owner found that the windows for choosing models (OpenRouter's, and the free-key step) could not be
scrolled, and asked that every window scroll, take clicks and close with a click outside, without friction.

- Found with a browser probe and a staging Maria holding 320 OpenRouter models (`MARIA_STAGE_MANY=1`):
  - **The welcome guide** (`onboarding.js`) had `overflow: hidden`. On a 768-pixel-high screen its vessel step was
    taller than the window, so the free-key box, Bind and Onward could be cut off, and only its buttons closed it.
    Its middle now scrolls while the picture and buttons stay put. The picture shrinks below 760 pixels. A click
    outside or Esc closes it and keeps what was chosen.
  - **The welcome guide's vessel list** called cloud models "on this machine" and showed only the first 12. It now
    lists local models first, under an honest heading, with a search box when there are more than 12.
  - **The header model menu** listed at most 40 models per provider. It now lists them all, with a search box at the
    top: typing starts the search, Enter takes the first match, and the arrow keys skip hidden items.
  - **The Workshop's provider cards** showed at most 60 models. They now show all of them in a box that scrolls,
    with a filter that survives the Workshop redrawing after a choice.
- `ui.js: menu()` gains `filter` (a sticky search box) and `keep` items (always shown). A menu now follows a window
  resize instead of closing: a phone's keyboard opening for the search no longer shuts it.
- Menus no longer pass the wheel to the page behind (`overscroll-behavior: contain`).
- Side panels (the Workshop, the guide, the Journal and the others) leave a 2.5rem strip of the page visible, so on
  a phone there is still somewhere outside to tap to close them.
- `dev/stage.py` gains `MARIA_STAGE_MANY`; `dev/windows_check.js` is the probe, kept for later checks.
- Verified: `dev/windows_check.js` passes at 1366×768, 1280×600 and 390×844. It checks:
  - the wheel scrolls each window;
  - a model far down a list can be found and chosen;
  - choosing closes the menu;
  - a click outside closes the model menu, the Workshop, the guide, the palette, the welcome guide and the key
    dialog, and the key dialog leaves the Workshop open beneath it.

  Also checked once: the Journal, Archive, Covenants and Rituals panels, the conversation and veil menus, and the
  incantations popover all close with a click outside. The earlier browser runs for the file cards still pass, as do
  179 tests (177 passed, 2 skipped). Not checked: Edge's WebView2 on Windows (her own window there); Chromium only.

## 2026-12-11: the plan between Maria and Kira (notes only)

- `docs/agents/KIRA.md` records the owner's plan: Kira's author improves Kira with Maria, then the updated Kira guides
  the next round of work on Maria. The note adds how that round should read Kira (a fresh copy from the owner, its
  history since the last commit consulted), and keeps the rules: never write to Kira, never copy it, record each
  borrowed idea in `KIRA_PARITY.md`, and prove each gain.

## 2026-12-11: only real models as picture judges (1.2.1)

- *Why:* the owner, with Qwen3-VL loaded in LM Studio, was offered `gemma3` in *Vessel that judges pictures*. A
  local provider starts with its preset's suggested names (Ollama's include `gemma3`) and counts as available before
  anyone asks its server, so a model never downloaded looked ready.
- `/api/models` now marks each model `listed`: a local provider's names count once its server has been asked
  (`discovered_at`); added-by-hand and cloud models count as before. The judge picker lists only `listed`, not
  `suggested` models that can see, with the provider's name beside each (`workshop.js`).
- From the first deck a live model made (on the owner's PC): the file was called `apple_presentation.pptx.pptx`
  (`safe_filename` now drops any extension it is given, for every kind of file); a two-column slide had no title,
  which left an empty heading and its rule (an untitled content slide now takes its column headings, or the deck's
  title); and its sources were invented `example.com` addresses. Placeholder addresses (example.com/.org/.net,
  `.example`, `.invalid`, `.test`, localhost) are now left out of decks, documents and quizzes, the tool tells the
  model so, and the deck guide forbids them. Its answer also claimed a picture was judged by sight; the guide now
  says to describe only what the tool reported. Test fixtures that cited example.org now cite real-looking pages.
- Thinking, after that deck took 47 minutes on a 14B Qwen3: background work had answer limits a thinking model
  spends on thinking (a title had 24 tokens), so titles and suggestions could come back empty while the graphics
  card stayed busy after every answer. `BaseClient.complete(think=False)` now asks a model that thinks by choice
  (`CHOOSES_TO_THINK`, the first Qwen3 models) to answer at once with Qwen3's `/no_think`, and gives a model that
  always thinks (`ALWAYS_THINKS`) 2,048 more tokens. Titles, suggestions, journal notes, summaries and the picture
  judge use it. New setting `think_first` (*Workshop → Vessels → Think before answering*, on by default): off, her
  answers, plans, helpers and grounded answers ask the same. The deck guide scales research to the deck (a short
  deck needs one or two searches) and keeps to a slide count the user names. The in-app guide's *She is slow* gives
  these steps and the GPU-memory check.
- Verified: a server test (an undiscovered Ollama `gemma3` is not listed; a discovered LM Studio `qwen3-vl` is); the
  picker in the staging interface, which had shown the phantom `gemma3 (Ollama)`, now shows none. Not run against
  a real LM Studio.

## 2026-12-10: review before merging 1.2.0

*Why:* the owner asked for every test and check, and for the necessary parts to be optimised, before merging.

- Fixed: importing `agent/crafts.py` before `agent/tools.py` failed (an import loop that only worked one way round).
  The shared tool types moved to `agent/toolkit.py`; `tools.py` re-exports them. New `test_imports.py` imports every
  module first in a fresh interpreter.
- Fixed: a quiz answer written as an option's text was read as a position ("4" among options 3, 4, 5, 6 marked "6").
  Text now comes first, then letters, then numbers; "B) Paris" and "2. Paris" are understood.
- Fixed: the picture judge took a stray digit in prose for a choice ("none of the 4 fits" chose picture 4). Its prompt
  now fits document sections as well as slides.
- Faster: picture candidates are downloaded side by side (at most four downloads at once) and decoded off the event
  loop, as are the judge's thumbnails; only the files an email or a picture asks for are read from the store; Office
  files are stored without compressing them a second time, off the event loop; a turn reads its conversation once.
- Safer: the email card shows its mail link only if it is a `mailto:` link, and quiz and email cards check their data
  (an imported conversation could carry anything); a mail link is limited by its encoded length (1,900 characters),
  not by the body's letters; a backslash can no longer break a quoted name; events outside 1971 to 2199 are refused
  instead of failing on some systems.
- Verified: the full suite (172 passed, 2 skipped), `pyflakes`, `node --check`, `sh -n install.sh`; the browser run
  again (each card, the quiz scored, the email card, every download); the downloaded files reopened (LibreOffice for
  the document and workbook, Python's email parser for the draft, the event's lines checked); the import test seen
  failing when the loop is put back.

## 2026-12-10: documents, workbooks, quizzes, emails, events, and pictures chosen by sight (1.2.0)

*Why:* the owner asked for a picture-judging step with a model that can see, and for "almost anything" else useful,
naming quizzes and mail.

- `office/judge.py` and `office/images.py`: with a vessel that can see, `PictureFinder` gathers up to four Commons
  candidates per picture and the vessel chooses one by number, or none (0). `vision_vessel` picks the vessel set in
  `tools.picture_judge`, else the *Images* route, else her own vessel, and only one that supports images; a cloud one
  only where the veil and consent allow it. A failed judge falls back to the first picture. Wikimedia requests carry a
  descriptive User-Agent (`COMMONS_AGENT`). Workshop → Tools → *Vessel that judges pictures* lists only models that
  can see (the model list now reports `vision`).
- `agent/crafts.py` (new): the file-making tools in one place, `create_presentation` moved there from `tools.py`, and
  five new ones, each offered only when recent messages are about it (`TOPICS`) and its setting is on (`SETTING`):
  - `create_document` → `office/document.py`: Word files with python-docx (title block, themed headings, lists that
    restart their numbering, shaded tables, quotes, pictures with credits, sources, header and page numbers).
  - `create_spreadsheet` → `office/sheet.py`: Excel files with XlsxWriter. Text such as "1,200", "40%", "$3.50" and
    ISO dates becomes real numbers and dates; only formulas that pass `safe_formula` are kept (D20); optional totals
    (stored with their value) and a chart; printed landscape, one page wide.
  - `create_quiz` → `office/quiz.py`: taken in the chat (checked in the page, with explanations and a score) and a
    self-contained `.html` page with every text escaped.
  - `draft_email` → `office/mail.py`: an `.eml` draft (marked unsent, attachments by file name, including a file made
    in the same answer) and a `mailto:` link; header injection flattened; invalid addresses reported. No sending (D20).
  - `create_event` → `office/calendar.py`: an `.ics` event (local times converted to UTC, all-day events, reminders,
    simple repeats; text escaped and lines folded).
- Delivery shared by all: the file is stored like an attachment and shown as a card (`chat.js`, `KINDS`); `save_to`
  writes into a read-and-write folder with approval (`CREATION_SUFFIXES` now `.pptx .docx .xlsx .html`); the server
  serves every made type as a download (`MADE_TYPES`). Her guides for each (`persona.py`), Workshop toggles, the
  in-app guide, the README, `docs/PRIVACY.md`. Dependencies: python-docx and XlsxWriter.
- Verified: `test_crafts.py` (21 tests; removing the formula guard or the quiz page's escaping makes 8 of them fail);
  the full suite (170 passed, 2 skipped); documents and workbooks rendered with LibreOffice and inspected, which found
  and fixed numbered lists running on across lists, totals shown as 0 by viewers that do not recalculate, a stray
  decimal point in Excel's number format, and the print layout; a browser run with scripted models (`dev/stage.py`
  now has a scenario for each): each card, the quiz taken and scored, the email card and its link, every download,
  the quiz page opened offline with no network requests, and a phone-sized screen (which found the file card's button
  squeezing the name; fixed). Not verified: a live model, a live vision model, Word, Excel, Outlook or a mail program
  (LibreOffice and Chromium were used), and Wikimedia (this sandbox cannot reach it).

## 2026-12-10: presentations (1.1.0)

- `office/slides.py`: decks drawn on blank 16:9 slides with shapes and text boxes (no template): 8 themes (colours and
  fonts), 13 layouts (title, agenda, section, bullets, two_column, image, full_image, quote, stats, timeline, table,
  chart, closing) and an automatic sources and picture-credits slide; native charts and tables; speaker notes; text
  sized to its box (`fit_size`) and long lists continued on the next slide; `normalise` repairs any description a
  model writes. *Why:* the owner asked that she make PPT files with shapes, themes, fonts and pictures from the net,
  from deep research or from files.
- `office/images.py`: pictures from Wikimedia Commons (free licences, author and licence credited), a URL she found,
  or a picture the user attached; every download through `web._check_public`, size-capped, opened with Pillow,
  shrunk and re-encoded. No web pictures in a veiled conversation.
- The `create_presentation` tool (`tools.py`), offered only when the recent conversation mentions slides, a deck or a
  presentation (`DECK_WORDS`), with `DECK_GUIDE` in her instructions (research first, then design) and a larger answer
  reserve so a whole deck is not cut off. The file is stored like an attachment and offered as a download card;
  `save_to` writes a copy into a read-and-write folder with approval (`Vault.propose_file`: `.pptx` only, new files
  only). Her window allows downloads (`ALLOW_DOWNLOADS`). Setting: `tools.presentations`.
- Verified: unit tests (20, one live test that runs only in CI with the open internet), decks rendered through
  LibreOffice and inspected in several themes (fixes: lead text overlap, credit and footer collision, stray chart
  titles, pie labels), and a browser run: the card appears and Download saves a .pptx that opens. Not verified: a live
  model writing a deck; PowerPoint itself (LibreOffice rendered the checks); this sandbox cannot reach Wikimedia.

## 2026-12-10: changing facts from the web are confirmed or marked (1.0.2)

- A user asked a game's price with the Web mode: she cited the right store page but gave a stale number (from a
  search snippet) as the current price. Her instructions now include `WEB_GUIDE` (`persona.py`) whenever she has web
  tools: snippets are often out of date; for prices and other changing facts, open the page with `fetch_url` and use
  the value shown there, say where it came from, and say plainly when it could not be confirmed. The Web-mode preface
  and `web_search`'s description say the same briefly; the in-app guide tells the user. Test:
  `test_changing_facts_from_the_web_are_marked_unless_confirmed` (scripted model: it proves the guidance reaches her,
  not that a given model follows it).

## 2026-12-10: re-running the installer did not update Maria (1.0.1)

- The same user ran the installer again after the SQLite fix, and still got the old code. pip skips a web address
  whose version is already installed, and Maria was 1.0.0 both times, so an "update" changed nothing. The earlier
  local check installed from a folder, which pip always rebuilds, and CI only tested fresh installs, so neither saw it.
  Both installers now reinstall Maria herself (`--force-reinstall --no-deps`) after installing what she needs; the
  version is 1.0.1; CI now runs each installer twice and fails if the old code survives. *Proof:* in a sandbox the old
  installer kept a marker added to the installed code, the new one replaced it.
- `store.py`: if creating the compact search tables fails with an unknown option anyway (a SQLite that reports 3.43
  but lacks it), she falls back to ordinary tables instead of refusing to start. Tested.
- Lesson recorded in TESTING: a change to an installer must be checked as an *update*, not only as a fresh install.

## 2026-12-10: Maria opened and closed at once on a user's Windows laptop

- Their Python bundled a SQLite older than 3.43, which has no FTS5 `contentless_delete`, so opening the archive failed
  with `OperationalError: contentless_delete` and the shortcut's hidden window closed at once. The search tables are
  now ordinary ones (keeping their own copy of the text) when SQLite is older; `store.COMPACT_FTS` decides.
  *Why CI missed it:* GitHub's runners ship a recent Python and SQLite. Test: `test_search_works_with_or_without_
  contentless_delete`, run in both forms. The hidden-console behaviour of the shortcut is still a weakness: an error
  at start-up is invisible (see STATUS, next steps).

## 2026-12-09: checks on real machines, and How to use Maria (`26e3277` to the guide commit)

- `.github/workflows/checks.yml`: the tests on Linux, Windows and macOS, and the one-line installers end to end on
  all three. *Why:* the owner asked to be sure the Windows one-liner works once merged, and PowerShell could not run
  in the agent's container.
- Found by its first Windows run: Windows PowerShell 5.1 strips double quotes from arguments passed to a program,
  so the Python snippet that finds `maria.ico` broke; the shortcuts had no icon and the installer ended with a failure
  code. Fixed with single quotes, a test that forbids double quotes in `python -c` code, and a CI check of the icon.
- Found by its first macOS run: a granted folder was refused if any folder above it had a sensitive name, which
  refused all of `/private` on macOS (and any `Private/Notes`). Now only hidden folders above it are refused (D15).
- `install.ps1` runs in its own scope (nothing left in the user's session) and creates a missing Start menu or Desktop
  folder; the CLI replaces characters an old Windows code page cannot write instead of crashing; the symlink test is
  skipped where Windows refuses symlinks; a Windows-only test drives the real security calls.
- `guide.js`: *How to use Maria*, nine pages (start, models, talking, notes and folders, ways to answer, memory,
  privacy, more, problems) of plain, numbered steps with buttons to the right place. Opened by the ? button, F1,
  `/guide`, the command palette, *New here?* on the welcome screen (for the first few conversations), Workshop →
  System, and a toast after the first-night guide. *Why:* the owner asked for a guide anyone could follow without
  having to think.

## 2026-12-09: folder grants, read only or read and write (the commit after `13fceca`)

- `vault/vault.py`: each folder carries an access level, `read` or `write`. `propose_create`, `propose_edit` and
  `commit` refuse unless the grant is `write` and the system lets this account write there; `commit` checks again,
  in case the grant changed while the user was deciding. *Why:* the owner asked that she use only the folders she is
  given, of two kinds (read only, and read and write), and never reach for anything else.
- `vault/library.py`: several granted folders behind one interface; with more than one, paths begin with the
  folder's label. The passage index spans all of them and lives outside each.
- Settings: `vault.folders` (path, access, label; new grants default to read only). The older `vault.root` migrates
  to a read-and-write grant, which was its meaning. `core.Maria.vault` refuses grants that overlap one another or
  reach into her own config and data folders, and reports each refused grant without disabling the others.
- The write tools are not offered when every folder is read only; her system prompt names each folder's access;
  the Archive API answers 403 for a save into a read-only folder; the MCP server stays read-only.
- Interface: *Archive → Folders & index* grants, changes and revokes folders; read-only folders and notes show a
  lock and a *Read only* badge instead of *Edit*; the first-night guide asks for the access. CLI: `maria folders
  list | grant [--write] | revoke`, and `maria setup` asks. `maria doctor` reports each folder's access and warns
  when the system blocks a write grant.
- Fix found by the browser check: the Folders tab redrew before the saved settings arrived, so it could show a
  stale access level. It now uses the settings the save returns.
- Each proposed change records the folder it was previewed in, and is committed there or nowhere. *Why:* a review found that with one folder, swapping the grant while an approval waited could have written the note into the new folder.
- `dev/stage.py` grants two folders (Notes, read and write; Lore, read only). Tests: `test_folders.py` (12).

## 2026-12-09: notes for agents, and guides brought up to date (the commit after `4aed576`)

- `CLAUDE.md` and `AGENTS.md` at the root, and this folder, `docs/agents/`, by category: rules, status, changelog,
  code map, workflow, testing, invariants, decisions and Kira. *Why:* the owner asked for a record that lets an agent
  pick up the work with the full picture, organised like Kira's notes.
- README: installers, *Dividing the hunt*, *Let her rest*, `maria stop`, troubleshooting, development. Guides: division
  in `MODELS.md`, Windows access lists and divided tasks in `PRIVACY.md`, Kira's faults and the Windows row in
  `KIRA_PARITY.md`, division, rest and installers in `ARCHITECTURE.md`.

## 2026-12-09: let her rest, and install her in one line (`4aed576`)

- `POST /api/rest`, `maria stop`, and *Let her rest* in the palette, `/rest` and *Workshop → System*. The window shows
  a quiet resting screen instead of the "connection lost" warning. *Why:* a shortcut starts her without a terminal, so
  there was no Ctrl+C.
- `install.sh` (Linux and macOS), `install.ps1` (Windows), `Install Maria.bat` and `Install Maria.command`: a private
  virtual environment, a `maria` launcher on `PATH`, a menu entry, `Maria.app` or Start menu and desktop shortcuts.
  Optional parts are installed separately. They update in place and uninstall only what they made. *Why:* the owner
  asked for a one-line or one-click install.
- `src/maria/static/art/maria.ico`, and `.gitattributes` to pin the installers' line endings.
- Fix: the event stream's reader cancelled a broken stream with a promise that nobody caught, which logged an
  unhandled rejection whenever the server stopped.
- Tests: `test_installers.py` (4), and a server test for `/api/rest`.

## 2026-12-09: dividing the hunt (`0515f70`)

- `agent/divide.py`: plans are validated (ids renumbered, cycles broken, count capped, extreme ratings tempered); tiers
  by complexity; an order that puts strong parts first and lifts the parts they need; batches; tier chains with
  fallbacks; prompts for the planner, the parts and the assembly; tier suggestions. *Why:* the owner asked that complex
  subtasks go first to a better model, such as a free tier of a paid one, and the rest to lighter or local models.
- `agent/runner.py`: division before the answer, consent shared by parallel parts, redaction for cloud parts,
  `division` and `subtask` events, a saved `division` record.
- Settings `divide` (`DivideSettings`), `GET /api/divide/suggest`, mode `divide` in the API and in `maria ask`.
- Interface: the Divide mode chip, `/divide`, a live and saved division card, *Workshop → Vessels → Dividing the hunt*.
- Tier suggestions offer a local model only once Maria has seen it (discovered, refreshed, added by hand, or in use).
  *Why:* the browser check showed a suggestion of `llama3.2` from an Ollama that was not running.
- `dev/stage.py`, the scripted staging server, now with a division scenario; `docs/screenshots/divide.jpg`.
- `tests/conftest.py` holds the shared `make_app` fixture. Tests: `test_divide.py` (11) and a server test.

## 2026-12-09: Kira's faults, and private folders on Windows (`ae04ea2`)

- `vault/grounding.py`: lenient JSON repair, salvage of a cut-off reply, near-miss quotations corrected to the exact
  words (never when a number or negation differs), quotes re-attributed to the passage that holds them, single bad
  claims dropped, draft and unsettled notes detected from their markers, numeric conflicts across notes, and an honest
  no-match when the evidence is weak. *Why:* the owner asked whether Kira's recorded faults were fixed in Maria; before
  this, only the prompt asked the model to flag drafts.
- `winacl.py` and `paths.py`: on Windows, folders are created with a protected access list (the user, SYSTEM,
  Administrators) and read back at every start; `maria doctor --repair` re-applies it; the window warns of exposed
  files. *Why:* the owner asked that the folder privacy check be done, as Kira does.
- Tests: seven in `test_vault.py`, one in `test_agent.py`, seven in `test_privacy.py`.

## 2026-12-09: the README and guides, with screenshots (`9ee32ce`)

- README with a tour in pictures, every feature, the Kira parity table, shortcuts, commands, configuration, security,
  troubleshooting and credits; guides `MODELS`, `MEMORY`, `MCP`, `PRIVACY`, `ARCHITECTURE`, `KIRA_PARITY`.

## 2026-12-09: faults found while writing the docs (`d6a3799`)

- A bare `maria` crashed and rotated the token on every start. Note embeddings stay local unless notes may be shared
  with the cloud. Maria as an MCP server respects memory autonomy. `/remember` guesses the kind of memory. A test for
  each.

## 2026-12-09: the interface (`06e7128`)

- Original SVG art drawn in code, six themes, particles, sounds, streaming chat with thoughts, tool and approval cards,
  branches, duels, voice; the Journal, Archive, Covenants, Rituals and Workshop; command palette, search, shortcuts,
  onboarding; a PWA; vendored OFL fonts.

## 2026-12-09: the server, CLI and MCP server (`a02e5b8`)

- FastAPI with token, host and CSRF guards and SSE; the terminal chat, `ask`, `setup`, `doctor`, memory, index,
  covenant, backup and restore commands; Maria as an MCP server; reading attachments.

## 2026-12-09: notes, covenants and the agent loop (`7fa14ce`)

- The guarded notes folder, hybrid retrieval and grounded answers; web search and fetching; the MCP client and
  covenant manager; the tool registry; the context-window planner; the turn runner; rituals.

## 2026-12-09: the foundation (`35a3487`)

- Settings and secrets, streaming clients (OpenAI-compatible, Ollama, an offline demo), routing with fallback chains,
  the SQLite archive with branching conversations, the memory bank and its journal, reflection and local commands.
