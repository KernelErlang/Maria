---
purpose: "Why Maria is built the way she is, so that later changes do not undo a choice by accident"
update_when: "A design choice is made that someone might later question"
status: active
---

# Decisions

Each entry gives the choice, the reason, and what was given up. Newest last.

**D1. One Python process, FastAPI, and plain ES modules with no build step.** Anyone with Python can run her, there
is no Node toolchain to install, and the strict Content-Security-Policy (no inline scripts) is easy to keep. Given up:
framework conveniences in the interface.

**D2. One SQLite file, with compressed message bodies and FTS5 indexes.** It keeps storage small for years, needs no
server, and backs up as one file. Notes are never copied into it: the passage index is a separate, derived store.

**D3. A human-readable journal (`MARIA_MEMORY.md`) synced in both directions.** The user can read and correct what
she remembers with any editor. An unreadable journal is preserved, not applied.

**D4. A token, a host check and an `X-Maria` header, even on loopback.** Any web page can send requests to
`127.0.0.1`. Without these, a page could read her memories or write notes.

**D5. A veil per conversation, and consent per cloud provider.** A user can mix local and cloud models without
losing track of what leaves the machine. A LiteLLM gateway counts as cloud, because it forwards to cloud providers.

**D6. Routing by inspecting the request, with fallbacks only within the route.** No extra model call is spent on
choosing a model, and a fallback never jumps to a model of a different kind.

**D7. Grounded answers repair what they safely can, and say what they cannot.** A near-miss quotation is replaced by
the note's exact words, but never when a number or negation differs, because that changes the meaning. One bad claim
is dropped, not the whole answer. Weak evidence produces "the notes do not say", not a guess. Drafts are recognised
from markers (a status line, the file name, the title), not from the word "draft" in passing.

**D8. Dividing a task only when it changes which vessel does the work.** Division costs extra calls; if every tier
leads to the same vessel, it only adds time. Strong parts run one at a time, because free tiers of strong models have
strict rate limits. Parts get no tools, memories or notes: they are often cloud models, and a part only needs its own
instructions. The conversation's own vessel writes the final answer, so her voice and the context stay whole.

**D9. Tier suggestions offer only local models Maria has seen.** Preset model names are examples, not proof that a
model is installed. A suggestion that cannot run is worse than none.

**D10. On Windows, a protected access list for her folders, checked at every start.** Per-user `AppData` folders are
usually private, but inherited permissions can widen them (shared or redirected profiles). Only the user, SYSTEM and
Administrators may enter. The access lists are parsed in pure Python, so the logic is testable on any system, and
the result is reported and repaired on request, never silently changed.

**D11. Installers make a private virtual environment outside her data, and remove only what they marked.** Updating
or removing the program can never touch her memories. Optional parts are installed on their own, so one that will
not build cannot block the install. No administrator rights. For a private repository, they fall back to `git`, which
can use the user's own login. On Windows and macOS the shortcut opens her own window, so closing it stops her; Linux
uses the browser, because her own window would need system GUI libraries.

**D12. *Let her rest* works only for a server started by `maria`.** The launcher owns the server, so the API asks the
launcher to stop it (answering 409 otherwise). In desktop mode, the window closes too.

**D13. Kira is a reference, never a dependency or a source of code.** Maria re-implements Kira's guarantees in
original code, and Kira's repository is never written to. See [KIRA.md](KIRA.md).

**D14. Folder grants are enforced in the vault, not in the prompt.** Each granted folder is read only or read and
write, and the check sits in `Vault` itself (and again in `commit`), so every door (tools, the Archive, the API, the
MCP server) obeys it. The prompt describes the grants only so the model does not waste turns. New grants default to
read only; the older single-folder setting keeps its old meaning, read and write. A write grant that the operating
system refuses counts as read only. Grants may not overlap (one file would have two access levels) nor reach her own
folders (her keys and memories). With one folder, paths stay as they were; with several, they begin with the folder's
label, so a path always names exactly one grant.

**D15. Only hidden folders above a granted folder are refused, not every "sensitive" name.** The granted folder
itself may not be hidden or sensitive (`.ssh`, `secrets`), and no folder above it may be hidden. Refusing every
sensitive name above it refused all of `/private` on macOS (where `/tmp` and `/var` live) and any notes kept under a
folder called "Private". Files inside a granted folder are still screened by name as before.

**D16. Other operating systems are verified in CI, not assumed.** The agent works in a Linux container, so Windows and
macOS behaviour is checked on GitHub's machines: the test suite, and the installers exactly as a user runs them.
Its first Windows run found a bug that no review had (double quotes lost on the way to a program). A claim about
Windows or macOS should name the CI run that supports it.

**D17. The in-app guide is written for someone who has never used such a program.** One action per step, the exact
words of each button in bold, where to find it, and a button that goes there. It is plain English with none of her
gothic vocabulary except where the screen itself uses it. When a label changes, the guide changes with it.

**D18. Decks are drawn, not templated, and described as data.** The model writes a small description (a theme and
slides with layouts and content) and Python draws every slide with python-pptx on blank pages. A model cannot place
shapes reliably, but it can describe slides; drawing in code gives consistent design, fitted text and real charts.
`normalise` accepts rough descriptions, because local models make small mistakes. Pictures come from Wikimedia
Commons because it needs no key and every picture carries a licence and an author to credit. The tool is offered only
when the conversation is about slides, because its description and guide cost tokens on every request.

**D19. Pictures are judged by a vision vessel, with fallbacks, never by guesswork.** A model that cannot see cannot
judge a picture, so judging needs a vessel that supports images: the one set in *Workshop → Tools*, else the *Images*
route, else her own vessel. It sees small copies of up to four candidates and answers with a number, or 0 for none. A
cloud vessel may look only where the veil and consent allow the cloud. If it fails or no such vessel exists, she uses
the first picture as before and says so: judging improves pictures, and must never stop a deck.

**D20. She drafts email but cannot send it, and workbooks keep only safe formulas.** Sending mail needs the user's
account credentials and acts in their name; a draft (`.eml` and a `mailto:` link) gives the same help with no such
power, and a prompt hidden in a web page cannot make her mail anyone. Workbooks are often built from web pages, and a
formula such as `HYPERLINK`, `WEBSERVICE`, a DDE call or a link to another file could act when the file is opened, so
only formulas made of references, numbers, operators and an allow-list of functions are written as formulas; anything
else is kept as plain text. Totals are written with their computed value too, for viewers that do not recalculate.

**D21. Each kind of file is a separate tool, offered only when the conversation is about it.** One "make a file"
tool would need every schema in one description, on every request. Separate tools, each gated by words in the recent
messages and by its own setting, keep ordinary chats as quick as before and let a user turn off one kind alone.

**D22. Shared tool types live in `agent/toolkit.py`.** Tools are defined in more than one module (`tools.py`,
`crafts.py`), and the registry gathers them. With the types in `tools.py`, `crafts.py` and `tools.py` imported each
other, which worked only when `tools.py` was imported first. A module of plain types that imports nothing of Maria's
breaks the loop for good; `test_imports.py` keeps it broken.

**D23. Background work asks models not to think; her answers think unless the user says otherwise.** Titles,
suggestions, journal notes, summaries and picture judgements are short and simple, and a thinking model spent their
small answer allowance on thinking (seen with Qwen3 14B on the owner's PC). The switch is Qwen3's own `/no_think`
added to the request (never stored), because servers have no common setting for it (Ollama's `think` field is not
in LM Studio or llama.cpp), and it is sent only to models known to obey it: to any other it would be stray text.
Models that always think get room instead. Her own answers keep thinking by default, since it often helps; the
*Think before answering* switch trades that for speed.

**D24. Every window closes with a click outside, the welcome guide included.** The welcome guide used to refuse it,
so that a stray click could not end it. The owner asked for every window to close that way. Each choice in the guide
is saved as it is made, and closing it now keeps the rest of the answers (as finishing does). It can be run again from
the in-app guide. Side panels leave a strip of the page visible so that a phone, too, has an outside to tap.

**D25. Phone access adds listeners on home-network addresses, while she runs; it never binds every address.** A
switch that needs a restart is friction, and binding `0.0.0.0` would also listen on any other network the computer
joins. So each home-network address (private ranges, and the range home VPNs use) gets its own listener on her port,
opened and closed at once, serving the same guarded app. The link is plain HTTP: certificates for a home address
would need the user to trust a self-made authority on every phone, which is more friction and more risk than the
feature is worth. The screen says home Wi-Fi only, the link is a key, and *Forge a new link* revokes it. The
microphone is hidden there because browsers allow it only on secure pages.

**D26. A Workshop tab never waits to be shown.** A tab change swaps in the new page at once and lets slow parts (the
examination, the voice list) fill in. A refresh of the same tab is still built aside, because a settings change
should not make the page jump. Anything that can take seconds (probing servers, checking the archive) runs off her
event loop or on its own connection, so it cannot stall her conversations either.

