<p align="center">
  <img src="src/maria/static/art/icon.svg" width="112" alt="Maria's sigil: a clock face, a crescent moon and a blood-red blade">
</p>

<h1 align="center">Maria</h1>

<p align="center">
  <em>of the Astral Clocktower</em><br>
  A local-first AI agent with a gothic face, a memory of her own,<br>
  and the manners of a hunter who has seen too much.
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#a-tour">A tour</a> ·
  <a href="#features">Features</a> ·
  <a href="#vessels-local-and-free-cloud-models">Models</a> ·
  <a href="#her-memory">Memory</a> ·
  <a href="#everything-kira-does-and-more">Kira parity</a> ·
  <a href="#keyboard-shortcuts">Shortcuts</a> ·
  <a href="#command-line">CLI</a>
</p>

![Maria's home on a full-moon evening: the clocktower sigil, a moonlit skyline and the composer](docs/screenshots/hero.jpg)

Maria is a personal AI agent that runs on your own computer. She speaks through a gothic web interface (or your
terminal). She works with **private local models** or **free cloud models**, and you can switch between them at any
moment. She **remembers what matters across conversations** in a small journal that you can read and edit. She reads
your notes and, with your leave, amends them. She calls tools from **MCP servers**, and she performs scheduled
**rituals**.

Her manner is inspired by Lady Maria of the Astral Clocktower: noble, dry, protective, a little haunted. You can turn
that down to plain and professional with one setting. Substance always comes first: atmosphere never hides an answer,
a code block or a step.

> [!NOTE]
> **A fan project.** Maria is an unofficial, non-commercial fan work. It is not affiliated with or endorsed by
> FromSoftware or Sony Interactive Entertainment. It contains no game assets: no images, music, sound, dialogue or
> fonts from the game. Every picture is original SVG drawn in code, the sounds are synthesised in the browser, and the
> fonts are open-licensed. Her personality is an original characterisation, and no game dialogue is reproduced.

---

## Contents

- [Highlights](#highlights)
- [Quick start](#quick-start)
  - [Install in one line or one click](#install-in-one-line-or-one-click)
- [A tour](#a-tour)
- [Features](#features)
  - [Conversation](#conversation)
  - [Vessels: local and free cloud models](#vessels-local-and-free-cloud-models)
  - [Dividing the hunt: hard parts to strong vessels](#dividing-the-hunt-hard-parts-to-strong-vessels)
  - [The context window](#the-context-window)
  - [Her memory](#her-memory)
  - [The Archive: your notes](#the-archive-your-notes)
  - [Presentations](#presentations)
  - [Documents, workbooks, quizzes, emails and events](#documents-workbooks-quizzes-emails-and-events)
  - [Choosing pictures by sight](#choosing-pictures-by-sight)
  - [Her instruments: built-in tools](#her-instruments-built-in-tools)
  - [Covenants: MCP servers](#covenants-mcp-servers)
  - [Rituals: scheduled prompts](#rituals-scheduled-prompts)
  - [The veil: privacy](#the-veil-privacy)
  - [Her manner and voice](#her-manner-and-voice)
  - [Appearance](#appearance)
  - [Quality of life](#quality-of-life)
- [Everything Kira does, and more](#everything-kira-does-and-more)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Commands in the composer](#commands-in-the-composer)
- [Command line](#command-line)
- [Configuration and files](#configuration-and-files)
- [Security model](#security-model)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Credits, fonts and licence](#credits-fonts-and-licence)

Deeper guides live in [`docs/`](docs): [models](docs/MODELS.md), [memory](docs/MEMORY.md), [MCP](docs/MCP.md),
[privacy and security](docs/PRIVACY.md), [architecture](docs/ARCHITECTURE.md) and the full
[Kira parity map](docs/KIRA_PARITY.md). Notes for AI coding agents working on Maria are in
[`docs/agents/`](docs/agents/README.md), starting from [`CLAUDE.md`](CLAUDE.md).

## Highlights

- **A gorgeous gothic interface.** Six themes, a moon that follows the real lunar phase, and drifting motes, ash,
  rain, petals or snow. The art (clocktower, skyline, sigils, cameo) is original SVG generated in code. The interface
  works with mouse, keyboard and touch, labels its controls for screen readers, and can be installed as an app from
  your browser.
- **Memory like a confidant's.** She distils conversations into short memories and chapter summaries in one compact
  SQLite file. She keeps a human-readable journal, `MARIA_MEMORY.md`, that you can edit by hand: your edits sync back.
  Memories fade when unused, are capped, and are de-duplicated, so storage stays small for years.
- **Any model, local or free.** Ollama, LM Studio, llama.cpp, Jan, KoboldCpp, vLLM, text-generation-webui and GPT4All
  on your machine. OpenRouter's free models, Google Gemini, Groq, Cerebras, Mistral, GitHub Models, Hugging Face,
  NVIDIA NIM and SambaNova in the cloud. Any other OpenAI-compatible server or LiteLLM gateway also works. Switch per
  conversation or per answer, and set fallback chains for when a free tier runs dry.
- **She divides great tasks.** Ask for something large and many-sided, and she splits it into parts, rates each
  part's complexity and importance, and sends only the hardest parts, first, to your strongest vessel (a free tier
  of an otherwise paid model, say). Lighter, local or free vessels do the rest, and she assembles the answer.
- **A context window that never silently forgets.** A token budget plans every request. A meter shows how full the
  window is. When it fills, older pages are condensed into a running summary.
- **Everything Kira does.** Guarded notes folders (each read only, or read and write), exact and keyword search, hybrid passage retrieval, and grounded
  answers with verified quotations and line citations. Note edits are previewed as diffs and need your approval.
- **MCP both ways.** Bind MCP servers (filesystem, git, fetch, browser, docs, GitHub, and more) from a one-click
  catalogue, or paste a Claude-Desktop-style `mcp.json`. Maria can also serve her own memory and notes to Claude
  Desktop, Claude Code, Cursor or any other MCP client.
- **Privacy by default.** Each conversation has a veil. Veiled conversations never leave your machine. By default, a
  cloud model must ask your consent before it reads a conversation. Dreams are incognito conversations that are never
  written to disk.
- **One line to install.** An installer for Linux and macOS, another for Windows, and double-click versions of
  both. Each sets up a private Python environment, a `maria` command and a shortcut, and updates or removes itself
  cleanly.
- **She makes presentations.** Ask for a deck on any subject, or from a file you give her. She researches it, then
  builds a real PowerPoint file: eight themes, layouts drawn with shapes, charts, tables, speaker notes, free pictures
  from the web (credited), and a sources slide. Download it from the card under her answer.
- **And documents, workbooks, quizzes, emails and events.** Word reports and letters, Excel workbooks with totals
  and charts, quizzes you take right in the chat, email drafts you send from your own mail program (she never sends
  mail), and calendar events you add with one click. With a model that can see, she looks at candidate pictures and
  chooses the best, or none.
- **Effort-saving touches throughout.** A command palette, slash commands, saved prompts ("incantations"), drafts,
  branches, voice dictation and read-aloud, follow-up suggestions, rituals, exports, backups and a one-command doctor.

## Quick start

### Install in one line or one click

**Linux and macOS** (in a terminal):

```bash
curl -fsSL https://raw.githubusercontent.com/KernelErlang/Maria/main/install.sh | sh
```

**Windows** (in PowerShell):

```powershell
irm https://raw.githubusercontent.com/KernelErlang/Maria/main/install.ps1 | iex
```

**Or with a double-click.** Download the repository (*Code → Download ZIP*), unzip it, and open
**`Install Maria.bat`** on Windows or **`Install Maria.command`** on macOS. On Linux, run `sh install.sh` in the
folder. The installer works from that folder, then opens Maria. The first time, macOS may refuse a downloaded
script: right-click it, choose *Open*, then *Open* again.

Each installer:

- finds Python 3.11 or newer. If there is none, the Windows installer offers to fetch Python 3.12 with `winget`; on
  Linux and macOS it says how to get one (or uses [uv](https://docs.astral.sh/uv/) if you have it);
- puts Maria in a private Python environment of her own (`~/.local/share/maria-app`, or
  `%LOCALAPPDATA%\Programs\Maria`), separate from your other Python packages;
- adds a `maria` command to your `PATH`, plus a shortcut: the applications menu on Linux, `~/Applications/Maria.app`
  on macOS, and the Start menu and desktop on Windows. On macOS and Windows the shortcut opens her in her own
  window, and closing it lets her rest;
- installs the optional parts (PDF reading, her own window) separately, so one that cannot be built on your machine
  never blocks the rest;
- needs no administrator rights, updates Maria when run again, and removes only what it made:
  `sh install.sh --uninstall`, or `install.ps1 -Uninstall`. Her memories and settings are never touched.

Options include `--ref` (a branch or tag), `--from` (a folder or archive URL), `--extras`, `--no-shortcut` and
`--launch`. Run `sh install.sh --help`, or read the top of [`install.ps1`](install.ps1).

> **Before the one-liners work** this repository must be public, and the code must be on its `main` branch. Until
> then, use the double-click installers from a download or a clone. Alternatively, run the installer with
> `--ref <branch>` (`-Ref` on Windows), which can then use your own `git` login to fetch a private repository.

**By hand**, for development:

```bash
git clone https://github.com/KernelErlang/Maria.git
cd Maria
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[all]"            # or: pip install -e .   (core only)
maria                              # the same as: maria serve
```

`maria` starts her server on `http://127.0.0.1:7777` and opens your browser with an access token. If she is already
running, it simply opens her window. A short
first-night guide asks your name, a model, a default veil, her manner, an optional notes folder (read only, or read
and write) and a theme. Each
choice is saved as you make it, and each can be changed later. **Stuck at any point? Press F1, or the ? at the top
right: *How to use Maria* explains every task in small, plain steps, with a button that takes you there.** When she
was opened from a shortcut, stop her with
*Let her rest* (command palette, `/rest`, or *Workshop → System*) or `maria stop`.

The `all` extra adds `pywebview` (a native window: `maria serve --desktop`) and `pypdf` (reading PDF attachments).
Word documents, text and images need no extras.

**Give her a vessel** (a model):

- **Local and private.** Install Ollama and pull a model, for example `ollama pull qwen3` or `ollama pull llama3.2`.
  The first-night guide looks for it, or open *Workshop → Vessels* and choose *Seek local vessels*. Maria knocks on
  the usual ports and lists every model server that answers. LM Studio, llama.cpp, Jan and the others are found the
  same way.
- **Free in the cloud.** Get a free key from [OpenRouter](https://openrouter.ai/keys),
  [Google AI Studio](https://aistudio.google.com/apikey), [Groq](https://console.groq.com/keys) or any other listed
  provider. Paste it into *Workshop → Vessels*, or set its environment variable, such as `OPENROUTER_API_KEY` (see
  [docs/MODELS.md](docs/MODELS.md)). Keys are stored apart from your settings, in a private file, and are only ever
  shown masked.

Prefer the terminal? `maria setup` asks the essentials (your name, a model, notes and privacy), `maria chat`
converses in the terminal, and `maria ask "question"` answers once and exits.

## A tour

> These screenshots were taken with a scripted test model so that they can be reproduced. The answers are
> illustrative.

| | |
|---|---|
| ![A conversation with a table, highlighted code, a quotation, a checklist, message actions and follow-up suggestions](docs/screenshots/conversation.jpg) | ![A note edit awaiting approval, shown as a unified diff with "Seal it" and "Forbid" buttons](docs/screenshots/approval.jpg) |
| **A conversation.** Streamed Markdown with tables, highlighted code (wrap and copy), collapsible "thoughts", per-answer timings and token counts, and follow-up suggestions. | **Her word is never enough.** Every change to your notes is shown as an exact diff, and nothing is written until you seal it. |
| ![Her journal: memories grouped by kind, with importance, pins and actions](docs/screenshots/journal.jpg) | ![The Archive: your notes folder as a tree beside a rendered note](docs/screenshots/archive.jpg) |
| **Her journal.** Every memory she keeps, in your keeping: amend, pin, archive or erase. Pending memories await your approval when you want her to ask first. | **The Archive.** Browse, read, search and edit your notes, connect a folder, and rebuild the search index. |
| ![The workshop (settings) on the Vessels tab](docs/screenshots/workshop.jpg) | ![The command palette listing actions, conversations and incantations](docs/screenshots/palette.jpg) |
| **The workshop.** Vessels, manner and voice, memory, privacy, context, tools, appearance and system, each with plain explanations. | **The command palette** (Ctrl K). Every action, conversation and saved prompt, a few keystrokes away. |

![A divided task: four parts rated for complexity and importance, the hardest sent first to a strong cloud vessel and the rest to local ones, then one assembled answer](docs/screenshots/divide.jpg)

**Dividing the hunt.** A large request split into parts. The hardest went first to the strong vessel, and the rest
to lighter local ones. Each row shows its tier, complexity (◆), importance (▮), the vessel that did it and how long
it took.

![All six themes: Astral Clocktower, Blood Moon, Fishing Hamlet, Hunter's Dream, Cainhurst and Parchment](docs/screenshots/themes.jpg)

<p align="center"><img src="docs/screenshots/phone.jpg" width="640" alt="Maria on a phone: the home screen and a conversation"></p>

## Features

### Conversation

- **Streaming answers** rendered by a small, safe Markdown renderer. It handles tables, task lists, quotations, code
  with syntax highlighting, and wrap and copy buttons. Unfinished code fences render as code while they stream.
- **Her thoughts.** Reasoning from thinking models, such as `<think>` blocks from Qwen3 or DeepSeek-R1 distills, is
  split from the answer and shown in a collapsible "Her thoughts" panel. It can be hidden entirely. Background work
  (titles, suggestions, journal notes, summaries, judging pictures) asks such models not to think, and *Think before
  answering* (*Workshop → Vessels*) can turn it off for her answers too: much faster on a busy computer.
- **Message actions.** Copy; read aloud; answer again; *let another vessel answer* (regenerate with a different
  model); inscribe a memory; pin; edit and ask again; delete.
- **Branches.** Editing a message or answering again keeps the original as a branch. Arrows let you walk between
  branches, like pages torn from and returned to a journal.
- **Pinned messages** stay in her view even when older pages leave the context window.
- **Follow-up suggestions** after each answer, and **automatic titles** for conversations.
- **Activity in plain sight.** Every tool call appears as a card with its arguments, result and timing. Every answer
  carries its model, duration, token counts and tool mode, and grounded answers carry their sources.
- **Four modes** in the composer: *Converse* (she chooses her own tools), *No tools*, *Notes* (answer only from your
  notes, with verified quotations) and *Web* (search first, then answer with sources).
- **Attachments.** Drag and drop, paste, or pick up to 12 files of up to 20 MiB each. Supported: text and source code
  in 77 file types (Markdown, CSV and JSON among them), PDF (with the `pdf` extra), Word `.docx`, and images for
  vision models.
- **Conversations** are grouped by when you last touched them, and are searchable, renamable, archivable (with undo),
  importable and exportable as Markdown or JSON. They can also be copied as Markdown or printed and saved as PDF.
- **Search everything** (Ctrl Shift F): every conversation and every memory at once, ranked by full-text search.
- **Dreams** (Ctrl Shift D) are incognito conversations. A dream lives only in memory: it is never written to disk,
  never reflected into memories, and is gone when the server stops.

### Vessels: local and free cloud models

Maria calls models *vessels*. A model is named `provider/model`, for example `ollama/qwen3:8b` or
`openrouter/moonshotai/kimi-k2.6:free`.

| On this machine (private) | In the cloud (free tiers) | Other |
|---|---|---|
| Ollama · LM Studio · llama.cpp server · Jan · KoboldCpp · vLLM · text-generation-webui · GPT4All | OpenRouter (`:free` models) · Google Gemini (AI Studio) · Groq · Cerebras · Mistral · GitHub Models · Hugging Face · NVIDIA NIM · SambaNova | LiteLLM gateway · any OpenAI-compatible server you add · *Dream Echo*, an offline demo |

- **Discovery.** *Seek local vessels* probes the usual ports and fills in each server's models, along with their
  context lengths, vision support and embedding models where the server reports them.
- **Switch anywhere.** Use the model chip in the header (per conversation; its list has a search box, so a model among
  OpenRouter's hundreds is a few letters away), `/model name` in the composer, the command
  palette, or *let another vessel answer* on any single message. Set a **default vessel**, and optionally a small
  **utility vessel** for titles, suggestions, summaries and reflection.
- **Routes with fallbacks.** With routing set to *Auto*, five routes (general, reasoning, agentic, vision, fast) hold
  ordered chains of models. Maria picks the route from the request itself, with no extra model call: images go to
  vision, code and tool work to agentic, long or analytical questions to reasoning, and quick replies to fast. If a
  model is rate-limited or down, she tries the next one *in the same route*. Your default vessel also falls back
  along any route it belongs to. A vessel you pick for one conversation is used alone.
- **Local means local.** Servers on loopback or private network addresses count as local. A LiteLLM gateway counts as
  cloud, because it forwards to cloud providers. You can override either for any provider.
- **Tool calling either way.** Native tool calls are used where the model supports them. Otherwise Maria falls back
  to a strict JSON action protocol. She switches automatically, and remembers, when a model's server refuses native
  tools. `--tool-mode` forces either.
- **Keys stay out of settings.** Keys come from environment variables or a private `secrets.json` (mode 0600). They
  are only ever shown masked and are never included in backups.

More in [docs/MODELS.md](docs/MODELS.md).

### Dividing the hunt: hard parts to strong vessels

A large request often mixes a few hard parts with many easy ones. Maria can split it and give each part the vessel
it deserves:

1. **Plan.** A planner vessel (the conversation's, unless you choose one) splits the request into self-contained parts
   (six at most, by default). It rates each part's **complexity** and **importance** from 1 to 5, and names the parts
   it depends on. The planner sees the request and a short excerpt of the last few messages. Maria then checks the
   plan: she renumbers the parts, breaks circular dependencies, and tempers a complexity rating that is far from what
   the part's own words suggest.
2. **Tier.** Parts of complexity 4 or more are **strong**, 2 or less **light**, and the rest **standard**. Each tier
   has its own chain of vessels. *Strong* is the place for a free tier of an otherwise paid model, with fallbacks
   after it. *Light* suits a small local model.
3. **Order.** Strong parts go first, then the most important, then the most complex. A part that a more urgent part
   needs is moved up with it. Strong parts run one at a time, so a strict rate limit is respected. Independent
   lighter parts run side by side (two at once, by default).
4. **Run.** Each part sees only the request, its own instructions and the results of the parts it depends on: never
   your memories, notes or the rest of the conversation. If a vessel is rate-limited or down, the next in its tier
   takes over, then the standard vessels, then the conversation's own vessel.
5. **Assemble.** The conversation's vessel receives the parts' results as data (not instructions), checks them
   against each other, covers anything a part could not finish, and writes the answer in her voice.

Use the **Divide** mode chip, or `/divide your task`. With *Decide for me* on, she also divides large, many-part
requests on her own, but only when your tiers lead to different vessels; otherwise dividing would only cost time.
In *Workshop → Vessels → Dividing the hunt*, set the three tiers by hand, or press **Suggest tiers from my vessels**:
she proposes the largest free cloud models for *strong* and your smallest local model for *light*, and asks before
she saves anything.

The veil still holds. In a veiled conversation, cloud vessels are skipped. A cloud vessel still asks your consent,
once per conversation, and secrets are still redacted on the way out. A live card shows each part's tier, ratings,
vessel, status and time, and it is saved with the answer.

### The context window

- **A budget for every request.** The system prompt (persona, situation, tool list, relevant memories, chapter
  summary) comes first. Then come tool schemas and a reserve for her answer, then your newest message, then pinned
  messages, then history from newest to oldest.
- **Knows each model's size.** Context lengths come from the server where it reports them. Otherwise she uses your
  default (8,192 tokens), capped by a maximum (131,072).
- **Ollama done right.** Ollama's default context is small and it truncates silently, so Maria sets `num_ctx` for
  you. The default is 16,384, and you can change it.
- **Automatic condensing.** When the window is 85% full, older pages are condensed into the conversation's running
  summary. The 6 most recent messages are always kept verbatim, so the thread is never silently forgotten. Click
  *Condense now* at any time, or read what she remembers of the earlier pages.
- **A meter** in the header shows how full the window is at a glance.
- Memories take at most a set share of the window (12% by default), so recall never crowds out the conversation.

### Her memory

Maria remembers you much as a thoughtful companion would. She keeps a handful of short, durable facts, summaries of
past conversations, and a sense of what matters. All of it lives on your disk, and you can read and edit it.

- **How memories form.**
  - You tell her: *"remember that I prefer worked examples"*, `/remember …`, or *Journal → Inscribe*.
  - She notices: with **autonomy** set to *auto*, she can inscribe memories herself with her `remember` tool.
  - She reflects: every few messages (6 by default), and when a conversation goes quiet, a background pass distils
    it into strict, validated operations (add, update, reinforce or archive a memory). The pass also writes a
    one-to-three-sentence **chapter** summary. Without a capable model, conservative pattern matching still catches
    the essentials ("my name is…", "I prefer…", "I'm working on…").
- **You stay in charge.** With autonomy set to *ask*, she asks before keeping anything. A memory she wants to keep
  appears as a card (*Inscribe it* / *Let it pass*), and what she learns by reflection waits in *Journal → Pending*
  for your blessing. With autonomy *off*, she remembers nothing on her own.
- **Recall.** Pinned memories, identity and the most important memories are always in mind. The rest are chosen by
  relevance (full-text search, plus embeddings when a local embedding model is configured) within a token budget.
  **Echoes** of related past conversations are surfaced too.
- **Small on disk, on purpose.**
  - One SQLite file holds everything. In a test with 4,000 messages of ordinary prose (about 200 long
    conversations), the whole file, search index included, came to 3.3 MB: about 0.8 KB per message.
  - Message bodies are zlib-compressed: about 1.6 times smaller for ordinary prose, and more for code and tool output.
  - The full-text index is *contentless*, so words are indexed without storing the text twice (on an older SQLite,
    before 3.43, it keeps its own copy: same behaviour, a little more disk).
  - A memory is at most 400 characters. At most 300 are active and 2,000 archived; the weakest are archived first and
    dropped last.
  - Importance fades with a half-life of about 120 days unless a memory keeps proving useful.
  - Repeating a fact reinforces it instead of storing it twice.
  - Forgotten data is overwritten (`secure_delete`), and the file is vacuumed when much of it is free space.
  - Optionally, raw transcripts can expire after N days. Their chapter summaries and memories remain.
- **`MARIA_MEMORY.md`, her journal file.** It is rewritten after every change and grouped under headings: *The
  Hunter*, *Preferences*, *Projects & Pursuits*, *People*, *Goals & Vows*, *Skills & Knowledge*, *Facts Worth Keeping*,
  *Miscellany* and *Recent Chapters*. Edit a bullet and she updates that memory. Delete one and she lets it go. Add a
  bullet to teach her something. Put `pin` in a bullet's comment to keep it always in mind.
- **No secrets.** Anything that looks like a key, token or password is refused, whether a model or you try to store it.
- **Insight.** *Journal → Insight* shows how much she knows, what kinds of things, and how little space it takes.

A full description of the journal format, the reflection protocol and the budgets is in
[docs/MEMORY.md](docs/MEMORY.md).

### The Archive: your notes

Grant Maria folders of Markdown or text notes (an Obsidian vault works). She may use those folders and nothing else
on your computer, and each folder has its own access:

| Access | She may | She may not |
|---|---|---|
| **Read only** (the default) | List, search, read and quote its notes | Change anything in it, ever |
| **Read & write** | Do all of that, and propose changes | Write anything you have not approved as an exact diff |

The access is enforced in code on every operation, not merely asked of the model. If every folder is read only, she
is not even offered the tools that write. A read-only folder refuses writes from the model, from the Archive's editor
and from the API. A folder granted *read & write* that your system does not let your account write to is treated as
read only. A grant may not overlap another grant, nor reach into Maria's own private folders (her settings, keys and
memories). With one folder, note paths are relative to it; with several, a path begins with the folder's name, for
example `Research/Plan.md`.

Grant, change and revoke folders in *Archive → Folders & index*, during the first-night guide, or in the terminal:

```bash
maria folders grant ~/Notes --write        # read and write (each change still needs your approval)
maria folders grant ~/Research             # read only
maria folders list
maria folders revoke Research
```

- **Guarded access.** Only relative paths inside the folder are allowed. These are all refused: `..`, absolute and
  drive paths, hidden and sensitive names (`.env`, keys and the like), Windows device names, symlinks, junctions and
  hard-linked aliases. Notes are `.md`, `.markdown` or `.txt` in UTF-8, up to 1 MiB each, with at most 10,000 notes
  per folder.
- **Tools.** She can list notes; search them (exact text first, then notes sharing distinctive words; `literal_only`
  for exact matches only); read a note (long notes come in pages); and, with hybrid retrieval on, find the most
  relevant passages.
- **Writes are proposals**, and only in folders granted *read & write*. `create_note` never overwrites. `edit_note` can append, prepend, replace, insert before
  or insert after. Either way, you see an exact unified diff, and nothing is written unless you choose *Seal it* (in
  the terminal, the default answer is no). If the file changed since the preview, the proposal is refused as stale. The original bytes of every edited note are backed up
  *outside* the folder.
- **Hybrid retrieval.** Notes are split into passages with exact line numbers. SQLite FTS5 (BM25) ranking always runs.
  Embeddings (for example `ollama/nomic-embed-text`) can join in, combined by reciprocal-rank fusion with relevance
  floors and a preference for distinct files. Notes are embedded only by a local model, unless you have allowed cloud
  vessels to see notes. The index is private, small (float16 vectors) and kept
  outside your folder, and it notices external edits by hashing. Every passage is re-read and checked before it is
  used as evidence.
- **Grounded answers** (*Notes* mode or `/notes`). The model must return claims with quotations from your notes.
  Maria checks that each quotation really occurs in the cited passage and attaches `path:Lx-Ly` citations herself. If
  the claims cannot be checked, she shows the retrieved excerpts instead of an unverified synthesis.
- You can also browse, read and edit notes yourself in the Archive (notes in read-only folders show a *Read only*
  badge instead of *Edit*), and rebuild or clear the index there or with `maria index`.

### Presentations

Ask in plain words: *"Make a presentation about the history of lighthouses"*, or attach a PDF or Word file and say
*"Turn this into a deck for my team"*. She works like a researcher first, then like a designer:

1. **Research.** Several web searches from different angles, then she reads the best pages. With a file, or your
   notes, she works from those. She keeps a list of every source.
2. **Design.** A title slide, an agenda, sections and a closing slide, usually 10 to 18 slides. She varies the layouts:
   bullets, two columns, picture beside text, full-page picture, quote, big numbers, timeline, table and chart (bar,
   line, pie). Numbers and charts come only from her sources. Speaker notes go on each slide.
3. **Pictures.** Free pictures from **Wikimedia Commons**, each credited with its author and licence. She can also use
   a picture she found while researching, or one you attached (by its file name). Every download passes the same guard
   as her web reading, and is checked to really be a picture.
4. **The file.** A real `.pptx` (16:9) appears as a card under her answer: click **Download**. If you ask, she also
   saves a copy into a folder you granted **read & write**, after you approve it. She never saves into a read-only
   folder, and never replaces an existing file.

Themes: *clocktower* (night blue and gold), *midnight*, *ocean*, *crimson* (dark), and *ivory*, *slate*, *parchment*,
*forest* (light). Name one, or let her choose. Text is sized to fit its box, and slides with too many points continue
on the next slide.

The tool is offered only when a conversation is about slides, a deck or a presentation, so ordinary chats stay quick.
In a **veiled** conversation she still makes the deck, without pictures from the web. Turn the ability off in
*Workshop → Tools → Presentations*. A deep deck is a long answer: give your model a context of 16,000 tokens or more
(32,000 is better; in LM Studio, set the context length when you load the model).

### Documents, workbooks, quizzes, emails and events

She makes more than decks. Each is offered only when the conversation is about it, each can be switched off in
*Workshop → Tools*, and each arrives as a card under her answer. Like a deck, any file can also be saved into a folder
you granted **read & write**, after you approve it, and never over an existing file.

| Ask for | You get |
|---|---|
| *"Write me a report on…"*, a letter, an essay, a handout | A **Word document** (`.docx`): a title block, themed headings, real bullet and numbered lists, shaded tables, quotes, pictures with captions and credits, a sources section, the title in the header and page numbers in the footer. Always printed on white, whatever the theme |
| *"Make a budget"*, a tracker, a table of figures | An **Excel workbook** (`.xlsx`): real numbers, percentages, amounts and dates (not text), a styled and frozen header with filters, an optional totals row and a chart, set to print one page wide. Only simple formulas are kept (`SUM`, `AVERAGE`, `IF`, `ROUND` and the like, on this sheet); anything that could reach outside the workbook, such as `HYPERLINK`, `WEBSERVICE` or a link to another file, is written as plain text, so a web page she read cannot plant one |
| *"Quiz me on…"*, practice questions, trivia | A **quiz** you take in the chat (single answer, several answers, true or false), checked on the spot with explanations and a score, plus a self-contained page (`.html`) to keep or share. It works offline and runs no outside code |
| *"Write an email to…"* | An **email draft**. She cannot send mail. The card shows the draft, with **Open in my mail app** (a `mailto:` link), **Copy the text** and **Download the draft** (an `.eml` file your mail program opens, carrying any attachments, including a file she made in the same answer) |
| *"Put it in my calendar"*, a meeting, a reminder | A **calendar event** (`.ics`): **Add to calendar** downloads it; open it and Outlook or Apple Calendar adds it (Google Calendar: *Settings → Import*). Times are your local time unless you say otherwise; reminders and simple repeats (daily, weekly, monthly, yearly) are supported. Nothing is added to any calendar until you open the file |

### Choosing pictures by sight

For a deck or a document, she can **look** at the pictures before she uses them. With a model that can see (a vision
model), she fetches up to four candidates for each picture, shows them to that model with what the slide or section
is about, and uses the one it chooses, or none if none fits (a blurred photo, a map when a portrait was asked for,
text in the wrong language). Without such a model she uses the first good result, as before, and says so.

Set the vessel in *Workshop → Tools → Vessel that judges pictures*. Any vision model works; in LM Studio or Ollama,
**Qwen2.5-VL 7B** or **Gemma 3 12B** are good choices on a 16 GB machine, and **Gemma 3 4B** on less. Left blank, she
uses the *Images* route, then her own vessel if it can see. A local vessel may always look; a cloud vessel looks only
in conversations where you allowed the cloud, and in a **veiled** conversation no pictures are fetched at all. If the
judge fails, she falls back to the first picture rather than stopping. Turn judging off with *Judge pictures by
sight*.

### Her instruments: built-in tools

| Tool | What it does |
|---|---|
| `get_datetime` | The date and time, in any IANA time zone |
| `calculate` | Exact arithmetic with a safe evaluator (`sqrt`, `log`, `sin`, `pi`, …), never `eval` |
| `remember` · `recall` | Inscribe a memory · search memories and past conversations |
| `list_notes` · `search_notes` · `read_note` · `find_passages` | Read your Archive |
| `create_note` · `edit_note` | Propose changes to your Archive (always approved by you) |
| `create_presentation` | Make a PowerPoint deck from her research, your files or your notes (see *Presentations*) |
| `create_document` · `create_spreadsheet` | Make a Word document · an Excel workbook (see *Documents, workbooks…*) |
| `create_quiz` · `draft_email` · `create_event` | Make a quiz · an email draft (never sent) · a calendar event |
| `web_search` · `fetch_url` | Search the web without a key (DuckDuckGo, or your own SearXNG) and read pages as clean text. For prices and other changing facts she is told to read the page itself, say where a number came from, and say plainly when she could not confirm it, because search snippets are often out of date |

Every call is validated against its schema, timed and shown. Each group of tools (notes, memory, web search, page
fetching, calculator) can be switched off in *Workshop → Tools*. A turn has a bounded number of tool steps (12 by
default). Web pages are treated as untrusted. `fetch_url`
refuses loopback and private-network addresses by default, so a prompt hidden in a page cannot make Maria probe your
network.

### Covenants: MCP servers

Maria includes a compact [Model Context Protocol](https://modelcontextprotocol.io) client. It supports stdio and
streamable HTTP, version negotiation, pagination, `list_changed` notifications and pings.

- **One-click catalogue.** Filesystem, Fetch, Git, Time, Knowledge Graph, Sequential Thinking, Browser (Playwright),
  Context7 docs, DuckDuckGo search, GitHub (remote) and the Everything test server. Each entry asks only for what it
  needs, such as a folder or a token. Tokens are stored as secrets.
- **Bring your own.** Paste any Claude-Desktop-style `mcpServers` config. Maria understands three extra keys:
  `disabled`, `offline` (safe to use in veiled conversations) and `timeout`. `${NAME}` placeholders are filled from
  your environment or Maria's secret store.
- **Your leave.** Covenant tools ask before running by default. Each covenant, and each single tool, can be set to
  allow, ask or deny.
- **Maria as an MCP server.** `maria mcp serve` lends her memory and notes to other agents through `recall`,
  `remember` (which follows her memory autonomy), `journal`, `search_notes`, `read_note` and `ask_maria`:

```bash
claude mcp add maria -- maria mcp serve        # Claude Code
```

```json
{ "mcpServers": { "maria": { "command": "maria", "args": ["mcp", "serve"] } } }
```

More in [docs/MCP.md](docs/MCP.md).

### Rituals: scheduled prompts

A ritual is a prompt Maria performs on a schedule while her server runs, such as a morning briefing, a weekly review
or a reminder. Its results are posted to the ritual's own conversation, with a notification.

```
hourly · every@30m · every@2h · daily@08:30 · weekdays@09:00 · weekends@10:00 · weekly@mon@18:00 · once@2026-12-24T09:00
```

Rituals run unattended, so anything that would need your approval is declined: note writes, tools set to *ask*, and
cloud consent not yet given. Use *Perform now* to rehearse one.

### The veil: privacy

Each conversation has a **veil** that decides which models may read it:

| Veil | Meaning |
|---|---|
| **Unveiled** | Any vessel you choose may read it. |
| **Ask** (default) | Before a cloud vessel reads it, Maria shows the provider, the model, and whether memories or notes would be shared, and asks you. Allow it once, or always for that provider. If a fallback would move to a different provider, she asks again. |
| **Veiled** | It never leaves this machine. Only local models answer, and web tools and network covenants are switched off. |

You also choose what cloud vessels may see: memories (on by default), notes (off by default), and secret redaction
(on). Consents can be reviewed and revoked at any time, and **dreams** are never stored at all. See
[docs/PRIVACY.md](docs/PRIVACY.md).

### Her manner and voice

- **Four intensities.** *Veiled* (plain and modern), *Measured* (composed, a touch of old-world grace), *Huntress*
  (her own voice: noble, wry, protective; the default) and *Astral* (candlelight, stars and old blood).
- **Length.** Concise, balanced or detailed answers.
- **Your style.** Add custom style notes (up to 1,600 characters), choose how she addresses you, or use
  `/personality show | set … | reset | intensity 0-3`.
- **Voice.** Dictate with the microphone, and have answers read aloud (Ctrl Shift S) or spoken automatically. You
  choose the voice, rate and pitch. Both use your browser's speech engine. Recognition may be processed by your
  browser's speech service: whether it stays on the device depends on the browser.

### Appearance

- **Six themes**, each with its own palette and particles:
  - *Astral Clocktower*: moonlit gold, with motes.
  - *Blood Moon*: ash.
  - *Fishing Hamlet*: rain.
  - *Hunter's Dream*: petals.
  - *Cainhurst*: snow.
  - *Parchment*: a light theme, with dust.
- **A living sky.** The moon over the skyline follows the real lunar phase. Within about a day of a full moon, between
  midnight and 3 a.m., the moon runs red. A clock in her sigil keeps the actual time.
- **Original art, drawn in code.** The clocktower, the Gothic skyline, sigils, her cameo and the app icons are SVG
  generated in the browser, with no image assets. Sounds (a bell, a quill, a night wind) are synthesised on the spot.
  Both sounds and ambience are off by default.
- **Comfort.** Reduce motion (it also respects your system setting), a more readable font, font scale (75 to 160%),
  and cozy or compact density.
- **Responsive.** The layout adapts from a wide desktop to a phone, respecting safe areas and on-screen keyboards. It
  is touch-friendly, has visible focus, labelled controls and full keyboard use.

### Quality of life

- **How to use Maria** (F1, the ? at the top right, `/guide`, or *New here?* on the welcome screen): an in-app guide
  of nine short pages and about 150 plain, numbered steps, from opening her to granting a folder, each with a button
  that takes you to the right place.
- **Command palette** (Ctrl K) and **slash commands** with autocomplete. See the lists below.
- **Type anywhere** to start writing; the composer catches the keystroke.
- **Incantations**: saved prompts. Write `{{input}}` in one, and whatever is in the composer fills that place.
- **Drafts** are kept per conversation, so switching away never loses a half-written thought. Press ↑ in an empty
  composer to rewrite your last message.
- **Stop** (Esc) at any moment. Approvals that arrive while you are elsewhere wait in a toast.
- **Desktop notifications** while the tab is in the background: when she answers, finishes a ritual or needs your
  word.
- **Installable app (PWA)** with an offline page, and app shortcuts for a new conversation, a dream and the journal.
- **On your phone.** Turn on *Workshop → System → Your phone* and scan the QR code with the phone's camera: Maria
  opens in the phone's browser, on the same Wi-Fi. It takes effect at once, and turning it off closes the door at
  once. The phone meets the same token and host checks as the computer, *Forge a new link* signs every other device
  out, and she listens only on this computer's home-network addresses, never on every network it is attached to.
  Home Wi-Fi only (the link is not encrypted). Dictation needs a secure page, so the microphone button is hidden on
  the phone. `maria serve --lan` turns it on for one run.
- **Native window** (`maria serve --desktop`) and a terminal client (`maria chat`).
- **Let her rest.** Stop her server from the window (command palette, `/rest`, *Workshop → System*) or with
  `maria stop`: handy when she was opened from a shortcut with no terminal. A second launch only reopens her window.
- **`maria doctor`** examines everything: her folders, archive, journal, active model, local model servers, notes
  folder, MCP runtimes and each covenant. It suggests a remedy for each ailment, and is also in *Workshop → System*.
- **Backups.** `maria backup` and `maria restore`, or *Workshop → System*, cover settings, covenants, conversations,
  memories and the journal. API keys are never included. Memories can also be exported and imported as JSON.

## Everything Kira does, and more

Maria was built with [Kira](https://github.com/arka18720-bit/KIRA) as a reference: a terminal agent for Markdown
notes. Every Kira capability was re-implemented in fresh code, and no Kira source was copied. Kira itself was not
modified.

| Kira | Maria |
|---|---|
| A folder you explicitly authorise; relative paths only; hidden, sensitive, symlinked, junctioned, hard-linked, device-named and traversal paths refused; 1 MiB notes; 10,000 notes | The same guards, re-implemented ([`vault/vault.py`](src/maria/vault/vault.py)) |
| List notes; search (exact, then keyword fallback; literal-only); paged reading | `list_notes`, `search_notes`, `read_note`, plus the Archive panel |
| Create (never overwrite) and edit (append, prepend, replace, insert before or after) with a diff preview, default *No*, stale-preview check and backups outside the folder | The same, with a visual diff card (*Seal it* / *Forbid*) in the browser and a prompt in the terminal |
| Opt-in hybrid retrieval: FTS5 BM25 plus embeddings, reciprocal-rank fusion, distinct files, SHA-256 freshness, private rebuildable index | The same, with float16 vectors; `maria index rebuild` / `clear` |
| Grounded answers: claims with quotations verified against the notes, `path:Lx-Ly` citations, excerpts when unverifiable, withheld when stale | *Notes* mode and `/notes`, with sources shown under the answer |
| Bounded agent loop; strict argument validation; native tools with a JSON-action fallback and automatic switching; repair prompts; fast paths; sources and audit footer | The same, with timed activity cards, plus MCP tools with per-tool permissions |
| `remember that …`, `/memory list\|edit\|forget`, `/personality show\|set\|reset`, `/ask`; a credential guard; a small opt-in profile | A superset: automatic memory with reflection, journal file, pins, decay, search and an approval queue, plus control over what cloud models may see |
| `--config`, `KIRA_CONFIG`, platform defaults; setup wizard; one-shot CLI; `--version`; `--tool-mode` | `--config`, `MARIA_CONFIG`, `MARIA_HOME`; `maria setup`; `maria ask`; `--version`; `--tool-mode` |
| Optional cloud routing through LiteLLM aliases (reasoning, general, agentic) with ordered fallback | Built-in routes (plus vision and fast) with ordered fallback; LiteLLM still works as a provider |
| *Proposed* (KIRA-007): explicit consent before task data goes to a remote model | Implemented: the *Ask* veil names provider and model, says what would be shared, and asks again when a fallback changes the provider |

**Beyond Kira:**
- A full graphical interface.
- Automatic long-term memory and the journal file.
- Conversations with branches.
- Free cloud and local providers with discovery.
- Context-window management.
- MCP client and server.
- Web search and fetch.
- Rituals, voice, attachments and vision.
- Dreams and veils.
- Dividing large tasks among vessels by difficulty.
- Backups, a doctor, and one-line installers.

Kira's Windows safeguard is reproduced too. Maria creates her folders with a private access list and checks it at
every start; this runs on a real Windows machine in every check of a pull request. Maria also handles the retrieval faults
that Kira's own benchmark recorded (altered quotations, broken replies, unapproved drafts presented as settled,
answers invented for questions the notes cannot answer). The line-by-line map, and a table of those faults, are in
[docs/KIRA_PARITY.md](docs/KIRA_PARITY.md).

## Keyboard shortcuts

On macOS, ⌘ works wherever Ctrl is shown.

| Keys | Action |
|---|---|
| `Ctrl K` | Command palette: every action, conversation and incantation |
| `Ctrl Shift O` | New conversation |
| `Ctrl Shift D` | Begin a dream (nothing is remembered) |
| `Ctrl Shift F` | Search every conversation and memory |
| `Ctrl B` | Show or hide the sidebar |
| `Ctrl J` | Her journal (memories) |
| `Ctrl ,` | The workshop (settings) |
| `Alt ↑` / `Alt ↓` | Previous or next conversation |
| `Ctrl Shift C` | Copy her last answer |
| `Ctrl Shift R` | Ask her to answer again |
| `Ctrl Shift S` | Read her last answer aloud (again to stop) |
| `Ctrl L` or `/` | Focus the composer |
| `↑` | Rewrite your last message (from an empty composer) |
| `Enter` / `Shift Enter` | Send / new line (can be swapped) |
| `Esc` | Stop her answering, or close what is open |
| `Ctrl /` | Show this list |

## Commands in the composer

Typed commands are handled on your machine and never sent to a model. A model cannot trigger them either: only text
you type reaches this parser.

| Command | Effect |
|---|---|
| `remember that …` · `/remember …` | Inscribe a memory |
| `/memory list \| search \| edit \| forget \| pin \| stats` | Tend memories by command |
| `/personality show \| set … \| reset \| intensity 0-3` | Adjust her manner |
| `/ask …` | Ask without tools |
| `/notes …` | Answer from your notes, with verified quotations |
| `/web …` | Answer with a web search |
| `/new` · `/dream` · `/clear` | New conversation · new dream · start afresh (the old one is kept) |
| `/model name` · `/veil open \| ask \| veiled` | Choose the vessel · set the veil |
| `/compact` · `/export md \| json` | Condense older pages now · export this conversation |
| `/theme name` · `/search words` | Change the look · search everything |
| `/journal` · `/archive` · `/rituals` · `/covenants` · `/workshop` | Open a room |
| `/help` | Every command she knows |

## Command line

```text
maria                                        start her (or open her window if she is already running)
maria serve [--port N] [--no-browser] [--desktop] [--lan] [--new-token]   the same, with options
maria open                                   open the window of a Maria that is already running
maria stop                                   let a running Maria rest (stop her server)
maria chat [-m provider/model] [--veil open|ask|veiled] [--dream]          converse in the terminal
maria ask "question" [-m …] [--mode normal|ask|notes|web|divide] [--keep] [--json]  one answer, then exit
maria setup                                  guided first binding: name, model, notes, privacy
maria doctor [--repair]                      examine everything and suggest remedies (--repair: make her folders private)
maria models [--all]                         list vessels and whether they are ready
maria backup [out.zip] · maria restore archive.zip [--yes]
maria token [--rotate]                       print the link that opens Maria with her token

maria memory list [--archived] | add "text" [--kind K] [--pin] | search "q" | forget ID [--hard]
maria memory journal | stats | export [file.json] | import file.json
maria folders list | grant PATH [--write] [--name N] | revoke PATH|NAME   folders she may use
maria index rebuild | clear                  the passage index over your notes
maria mcp list | catalog | add ENTRY key=value… | remove NAME | serve
```

Global options: `--home PATH` (or `MARIA_HOME`) keeps everything under one folder, which is handy for a portable
install. `--config FILE` (or `MARIA_CONFIG`) selects a settings file. `--tool-mode auto|native|json` sets the tool
mode for this session.

## Configuration and files

Everything is editable in the Workshop. The files are plain JSON if you prefer them.

| What | Linux and macOS | Windows |
|---|---|---|
| Settings, `secrets.json` (0600), `mcp.json`, `server-token` | `~/.config/maria/` | `%APPDATA%\Maria\` |
| `maria.db`, `MARIA_MEMORY.md`, `backups/`, `index/`, `logs/` | `~/.local/share/maria/` | `%LOCALAPPDATA%\Maria\` |

`XDG_CONFIG_HOME` and `XDG_DATA_HOME` are respected. `MARIA_HOME=/some/dir` puts both under `/some/dir/config` and
`/some/dir/data`. API keys can always be given as environment variables instead (`OPENROUTER_API_KEY`,
`GEMINI_API_KEY`, `GROQ_API_KEY`, `CEREBRAS_API_KEY`, `MISTRAL_API_KEY`, `GITHUB_TOKEN`, `HF_TOKEN`,
`NVIDIA_API_KEY`, `SAMBANOVA_API_KEY`, `LITELLM_API_KEY`).

## Security model

Maria is a local app that holds your memories and can touch your notes, so web pages must not be able to puppeteer
her:

- She binds to `127.0.0.1` by default. LAN access is an explicit opt-in and still needs the token.
- The `Host` header must name her server, which defeats DNS rebinding.
- The API needs the per-installation token: an HttpOnly, SameSite=Strict cookie set when you open the token link, or
  an `X-Maria-Token` header.
- State-changing calls also need an `X-Maria` header, which a cross-site form or `fetch` cannot send. No CORS headers
  are ever sent.
- Pages are served with a strict Content-Security-Policy (no inline scripts), and the API is never cached.
- All rendered text is escaped first. Only markup that her renderer produces reaches the page.
- Web pages, tool results and notes are treated as data, not instructions. Note writes always need a human. Private
  network addresses are refused when fetching.
- Anything that looks like a secret is refused by memory and redacted from what cloud vessels receive (on by
  default). API keys live in a private file.

`maria token --rotate` signs out every window. More in [docs/PRIVACY.md](docs/PRIVACY.md).

## Troubleshooting

Run `maria doctor` first. It names each problem and its remedy. Common cases:

- **"No vessel is ready."** Start Ollama or LM Studio and choose *Seek local vessels*, or add a free cloud key, in
  *Workshop → Vessels*.
- **"This conversation is veiled… none is ready."** A veiled conversation may only use local models. Start one, or
  lift the veil from the header.
- **A free model stops answering.** Free tiers have daily limits. Set routing to *Auto* and add a second model to the
  same route, so Maria falls back automatically.
- **Long chats feel forgetful on Ollama.** Raise *Ollama window (num_ctx)* in *Workshop → Context*. Larger windows
  need more memory.
- **An MCP server will not start.** The catalogue needs Node.js (`npx`) or [uv](https://docs.astral.sh/uv/) (`uvx`)
  on your `PATH`. *Covenants* shows the server's error.
- **The one-line installer fails to download.** The repository is private, or the code is not on `main` yet. Use
  the double-click installer from a download, or `--ref <branch>`, which tries `git` with your own login.
- **"Others may be able to open some of Maria's files."** Run `maria doctor --repair`. It makes her folders private
  again (owner-only on Linux and macOS; on Windows, an access list of only you, SYSTEM and Administrators).
- **"I do not recognise you, stranger."** The window was opened without her token. Use `maria open`, or
  `maria token` for a fresh link.

## Development

```bash
pip install -e ".[dev]"
pytest -q                     # 187 tests: memory, models, agent, division, folders, vault, privacy, MCP, server, installers
```

Every pull request runs [`.github/workflows/checks.yml`](.github/workflows/checks.yml) on GitHub's Linux, Windows and
macOS machines: the tests and linters on all three, and the one-line installers exactly as a user runs them (install,
start, answer, stop, uninstall), fetched from the commit under test.

The frontend is plain ES modules with no build step: edit [`src/maria/static/`](src/maria/static) and reload.
To try the interface without any real model, run the scripted staging server:
`python dev/stage.py /tmp/maria-stage 7790` (it prints the link; try the Divide mode).

```
src/maria/
  cli.py, core.py           command line; the application object shared by CLI and server
  persona.py                her manner (original characterisation)
  agent/                    the turn runner, tools, context-window planner and task division
  llm/                      providers, streaming clients, router, token estimates, <think> splitting
  memory/                   SQLite archive, memory bank, journal file sync, reflection, typed commands
  vault/                    granted folders (read only or read and write), retrieval, grounded answers
  mcp/                      MCP client, covenant manager and catalogue, Maria as an MCP server
  server/                   FastAPI app (JSON + SSE) with the security guard; launcher
  rituals.py, web.py, attachments.py, safety.py, doctor.py, paths.py, winacl.py (Windows folder privacy)
  static/                   the interface: HTML, CSS, JS modules, SVG art, fonts, PWA files
tests/                      pytest suite (with a fake MCP server)
docs/                       guides and screenshots; docs/agents/ holds notes for AI coding agents
dev/                        the scripted staging server for trying the interface
install.sh, install.ps1     the installers (and their double-click versions)
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how a turn flows through the system.

## Credits, fonts and licence

- **Fonts**, vendored as WOFF2 under the SIL Open Font License 1.1 (licence texts beside them in
  [`src/maria/static/fonts/`](src/maria/static/fonts)): *Cinzel* by Natanael Gama, *Cormorant Garamond* by Christian
  Thalmann, and *IM Fell English* and *IM Fell English SC* by Igino Marini.
- **Art**: original SVG generated in code for this project. **Sounds**: synthesised with the Web Audio API. No
  external assets are loaded at run time.
- **Reference**: [Kira](https://github.com/arka18720-bit/KIRA), whose guarantees Maria re-implements.
- **Inspiration**: Lady Maria of the Astral Clocktower, from *Bloodborne: The Old Hunters*. This is a fan tribute,
  unaffiliated with FromSoftware or Sony Interactive Entertainment, and it contains none of their assets.

**Licence.** No licence file has been chosen for this repository yet, so all rights are reserved by its owner until
one is added. The bundled fonts keep their own OFL licences.

<p align="center"><em>"Tonight, the clock keeps its count, and so shall I."</em></p>
