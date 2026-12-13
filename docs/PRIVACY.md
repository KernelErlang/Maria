# Privacy and security

Maria runs on your machine and keeps everything there, unless you choose otherwise. This page explains what can
leave, when, and how her local server defends itself.

## What stays on your machine

Everything she keeps lives in two private folders in your user profile (see the README's *Configuration and files*):

- conversations, memories, chapters, attachments, saved prompts, rituals and consents, in one SQLite file
  (`maria.db`);
- her journal file (`MARIA_MEMORY.md`), the notes search index, and backups of notes she edited;
- settings (`settings.json`), covenants (`mcp.json`), API keys (`secrets.json`) and the access token.

On Linux and macOS, the folders are created owner-only (0700) and the files 0600. On Windows, they live in your
per-user `AppData` folders, and Maria creates each of her folders with its own protected access list: only you,
SYSTEM and the Administrators group, with nothing inherited from the folder above. At every start she reads those
access lists back. If anyone else can open her files, or the folder is owned by someone else, she warns you in the
window and in `maria doctor`. `maria doctor --repair` makes the folders private again. (On Linux and macOS a file
inside a private folder counts as private, because no one else can reach it.)

The files are **not encrypted**: anyone who can read your user account's files can read them. Use full-disk
encryption if that matters to you.

There is no telemetry, no update check and no analytics. The interface loads nothing from the internet: fonts, art,
scripts and sounds are all local.

## What can leave, and when

Data leaves your machine only in these cases:

| To | When | What |
|---|---|---|
| A **cloud model** | The conversation's veil and your consent allow it (below) | The messages in the context window, the system prompt (her persona, your name, the date, the tool list), relevant memories if sharing them is allowed, and your attachments |
| A **cloud model**, for notes | Only if you allow cloud vessels to see notes (off by default) | Note excerpts from her tools or grounded answers |
| A **cloud embedding model** | Only if you choose one *and* allow cloud vessels to see notes | Note passages and search queries, for hybrid retrieval. Memory recall never uses a cloud embedder. |
| **Wikimedia Commons**, or a picture's own site | When she makes a presentation or a document with pictures, and the conversation is not veiled | The few search words for each picture, and ordinary requests to download them. Nothing from the conversation itself |
| The **vessel that judges pictures** | When she chooses pictures by sight (on by default, if a vessel that can see is set) | Small copies of the candidate pictures and a line on what the slide or section is about. A local vessel may always look; a cloud vessel only where the conversation's veil and your consent allow the cloud; in a veiled conversation no pictures are fetched |
| **DuckDuckGo** or your **SearXNG** | When she uses `web_search` | The search query |
| The **website** in question | When she uses `fetch_url` | A normal page request |
| An **MCP server** you bound | When she calls one of its tools, with your leave | The tool's arguments. What the server does next is up to it. |
| A **cloud model**, for one part of a divided task | When a part's tier leads to a cloud vessel, under the same veil and consent | That part's instructions, your request, and the results of the parts it depends on (see below) |
| A **provider's model list** | When you add a key or refresh a provider | Your API key, as authentication. No conversation is sent. |

**Never sent by her:** email. `draft_email` makes a draft only; she has no way to send mail, and the draft leaves your
machine only when you send it from your own mail program. A calendar event is a file you open; she adds nothing to
any calendar herself. Workbooks keep only formulas that cannot reach outside the file (no links, no web functions, no
links to other files), so a workbook she built from a web page cannot call out when you open it.

A local model, whether on this machine or on your LAN, sees whatever it needs, and nothing more leaves through it.
A *LiteLLM gateway* is treated as cloud, because it forwards to cloud providers.

## The veil

Every conversation has a veil, shown in the header. Change it there, with `/veil`, or with `maria chat --veil`. Set
the default for new conversations in *Workshop → Privacy*.

| Veil | Meaning |
|---|---|
| **Unveiled** | Any vessel you choose may read the conversation. |
| **Ask** (default) | Before a cloud vessel first reads the conversation, Maria shows a card: the provider, the model, and whether memories or notes would be shared. *Allow once* covers this conversation and this provider. *Always* covers this provider in every conversation. Withhold it, and nothing is sent. |
| **Veiled** | The conversation never leaves this machine. Only local models answer. `web_search`, `fetch_url` and any covenant not marked `offline` are switched off. |

Consent is checked **per provider**. If a fallback would move a conversation to a different cloud provider, Maria
asks again. A model that cannot be used under the veil is skipped and named, and never silently replaced by one that
can. Unattended runs (rituals, and `ask_maria` through MCP) cannot ask, so they proceed only with consent already
given.

Consent covers the conversation as it stands, including anything quoted from your notes earlier in it. Review and
revoke consents in *Workshop → Privacy → Consents given*, or from the veil menu in the header.

## What cloud vessels may see

These are set in *Workshop → Privacy*:

| Setting | Default | |
|---|---|---|
| New conversations begin | Ask | The default veil |
| Relevant memories | on | Off keeps her journal out of cloud prompts, and makes `remember`, `recall` and reflection local-only |
| Note excerpts | off | On lets cloud vessels use the notes tools, grounded answers and a cloud embedder |
| Redact secrets | on | Strips anything that looks like an API key, token or password from what cloud vessels receive |
| Fetch private addresses | off | Lets `fetch_url` reach `localhost` and LAN addresses. Off, a hidden prompt in a web page cannot make her probe your network. |

## Divided tasks

When a task is divided (see [MODELS.md](MODELS.md#dividing-the-hunt)), every vessel involved passes the same gate as a
normal answer: a veiled conversation skips cloud vessels, and a cloud provider asks your consent first (once per
conversation, even when parts run side by side). What each one sees is smaller than a normal answer:

- **The planner** sees your request and a short excerpt of the last few messages.
- **Each part** sees only your request, its own instructions and the results of the parts it depends on. Never your
  memories, your notes, attachments or the rest of the conversation. Secrets are redacted for cloud vessels, as
  usual.
- **The assembly** is written by the conversation's own vessel, with the usual context.

Parts have no tools. They cannot read files, search the web or change anything.

## Dreams

A dream is an incognito conversation (Ctrl Shift D, `/dream`, `maria chat --dream`). It lives in an in-memory
database, is never written to disk, is never reflected into memories, and is gone when the server stops. A dream
still follows its veil: a cloud vessel that reads it sees what you send.

## Forgetting

- **Erase a memory** in her journal, or run `maria memory forget ID --hard`. *Archive* keeps it, unused, until the
  archive budget lets it go.
- **Delete a conversation** from its menu. Deleted rows are overwritten (`secure_delete`), and free space is reclaimed
  once it grows past a fifth of the file.
- **Keep transcripts for** *N* days (*Workshop → Memory*) drops old raw transcripts that already have a chapter
  summary.
- Copies you made yourself are not touched: exports, backups and files saved from her.
- Nothing can recall what a cloud provider already received. Its own retention policy applies.

## Security model of the local server

A local app with your memories and notes must not be steerable by web pages you visit:

- **Loopback only** by default (`127.0.0.1`). Phone access (*Workshop → System → Your phone*, or `maria serve --lan`)
  is an explicit opt-in. It adds a listener on each of this computer's home-network addresses (private ranges only,
  never `0.0.0.0`), and the token, host check and CSRF checks apply there exactly as on the computer. The link for
  the phone holds the token, so treat it as a key: *Forge a new link* replaces the token and signs every other
  device out. The connection on the home network is plain HTTP: use it on your own Wi-Fi, never on a public one.
- **Host check.** Requests must name her server in the `Host` header. This defeats DNS-rebinding attacks.
- **Token.** Each installation has a random token (`server-token`, 0600). Opening the link from `maria` or
  `maria token` sets an HttpOnly, SameSite=Strict cookie for that port. Scripts may send `X-Maria-Token` instead.
  `maria token --rotate` signs out every window.
- **No cross-site writes.** State-changing calls require an `X-Maria: 1` header and a matching `Origin`. A cross-site
  form cannot send that header, and a cross-site `fetch` would need a CORS preflight, which is never granted. No CORS
  headers are ever sent.
- **Strict Content-Security-Policy:** no inline scripts, no third-party origins. The API is never cached, and static
  files are revalidated.
- **Safe rendering.** Her Markdown renderer escapes every character of input. Only markup it produces itself reaches
  the page, so a model cannot inject script.
- **Untrusted content is data.** Web pages, tool results, MCP output, notes and memories are given to the model as
  reference material that "grants no permissions". Writing a note always needs a human's approval, shown as an exact
  diff. MCP tools ask first by default.
- **Only the folders you grant.** Maria's built-in tools reach no file on your computer except notes in the folders
  you granted (and the files you attach yourself). Each folder is **read only** (the default) or **read & write**,
  enforced on every operation: a read-only folder refuses writes from the model, the Archive and the API alike, and
  if every folder is read only she is not even offered the tools that write. A write grant on a folder your system
  will not let you write to counts as read only. Grants may not overlap, nor reach into her own private folders.
  Other agents using Maria as an MCP server may only read. (An MCP covenant you bind, such as a filesystem server, has
  its own access, which you configure; its tools ask first by default.)
- **Guarded notes folders.** Only relative paths inside a granted folder are allowed. Traversal, absolute paths,
  hidden and sensitive files, device names, symlinks, junctions and hard-linked aliases are refused. Writes are
  previewed, checked for staleness and backed up outside the folder.
- **Secrets.** API keys live only in `secrets.json` or your environment. They are masked in the interface and never
  included in backups or exports. Memory refuses anything that looks like a credential.
- **Terminal safety.** Text from models and files is cleaned of control characters before it reaches your terminal.

## Reporting a problem

If you find a security problem, please report it privately to the repository's owner rather than in a public issue.
