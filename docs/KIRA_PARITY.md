# Kira parity map

[Kira](https://github.com/arka18720-bit/KIRA) is a terminal agent for authorised Markdown notes. Maria was built with
Kira as a **read-only reference**. Every capability below was re-implemented in fresh code, no Kira source was copied,
and Kira's repository was not changed.

The table maps each Kira module to where its guarantees live in Maria, and notes where Maria goes further or
deliberately differs.

## Module by module

| Kira | Guarantee | Maria |
|---|---|---|
| `vault.py` | One explicitly authorised folder. Only relative paths inside it. Refuses `..`, absolute and drive paths, hidden and sensitive names, Windows device names, symlinks, junctions and hard-linked aliases. UTF-8 notes up to 1 MiB; at most 10,000 notes. | [`vault/vault.py`](../src/maria/vault/vault.py), with the same rules. |
| `vault.py` | Listing, exact-then-keyword search (`literal_only`), paged reading | `list_notes`, `search_notes`, `read_note`, and the Archive room |
| `vault.py` | Create (never overwrite) and edit (append, prepend, replace, insert before, insert after). A unified-diff preview, approval defaulting to *No*, refusal of stale previews, originals backed up outside the folder. | The same two-step proposal and commit. The approval is a diff card in the browser (*Seal it* / *Forbid*) or a `y/a/N` prompt in the terminal. |
| `index.py` | A private, per-folder SQLite index outside the notes; note reads stay in the vault | `vault/retrieval.py`, with one index per folder under `data/index/` (private) |
| `retrieval.py` | Opt-in hybrid passages: FTS5 BM25 plus embeddings, reciprocal-rank fusion, distinct files, SHA-256 freshness, re-validation of each passage before use | The same, with vectors stored as float16. `maria index rebuild` / `clear`, or the Archive. |
| `embeddings.py` | Bounded Nomic embeddings over an explicitly configured **loopback** endpoint | Any embedding model you configure, with Nomic prefixes applied automatically. Notes are embedded by a **local** model (loopback *or* your LAN), and by a cloud model only if you allow cloud vessels to see notes. Memory recall uses local embedders only. |
| `grounding.py` | Claims must quote the notes; quotations verified; `path:Lx-Ly` citations; excerpts instead of unverifiable synthesis; answers withheld when the evidence is stale | `vault/grounding.py`. *Notes* mode, `/notes …`, `maria ask --mode notes`. |
| `agent.py` | A bounded loop. Strict argument validation. Native tools with a JSON-action fallback and automatic switching. Repair prompts. A listing fast path and a conversational fast path. A sources and audit footer. | `agent/runner.py` and `agent/tools.py`. Model capabilities are remembered per model, and identical repeated calls are refused. Every answer shows its sources, steps, tools, timings and tokens. |
| `model.py` | A small OpenAI-compatible adapter whose endpoint and model come only from settings | `llm/client.py` (OpenAI-compatible, native Ollama, offline demo), plus `llm/router.py` for providers, discovery and routes |
| `activity.py` | Visible, factual activity for model requests and file work | Run events streamed to the page: steps, tool cards, notices, timings. `safe_display` for terminal output. |
| `profile.py` | A small explicit profile, never a model-callable tool: `remember that …`, `/memory list\|edit\|forget`, `/personality show\|set\|reset`. A credential guard. Opt-in use (`--use-profile`). | `memory/commands.py` handles the same commands locally, and models cannot trigger them. Credentials are refused. Maria adds automatic memory; see *Deliberate differences*. |
| `config.py` | `--config`, then `KIRA_CONFIG`, then the platform default; validated settings | `--config`, then `MARIA_CONFIG`, then the platform default, plus `MARIA_HOME`. Pydantic-validated settings. Keys are kept in `secrets.json` or the environment, never in settings. |
| `cli.py` | A setup wizard; interactive chat by default; one-shot commands; `--version`; `--tool-mode` | `maria setup`. Bare `maria` opens her window, and `maria chat` is the terminal. `maria ask "…"` (with `--json`), `--version`, `--tool-mode`. |
| Cloud routing (PR #10) | LiteLLM aliases (`reasoning`, `general`, `agentic`) with ordered fallback | Built-in routes (`general`, `reasoning`, `agentic`, `vision`, `fast`) with ordered fallback within a route. A LiteLLM gateway still works as a provider, treated as cloud. |
| KIRA-007 (proposed) | Explicit consent before task data reaches a remote model. Ask again if a fallback changes the destination. Denial prevents the request. | Implemented by the **veil**. *Ask* shows the provider, the model and what would be shared. Consent is per provider, so a fallback to a new provider asks again. A refusal sends nothing. *Veiled* never leaves the machine. |
| `windows_privacy.py` | On Windows, verifies the ACLs of private cache folders and creates them privately | **Not reproduced.** Maria keeps her files in the per-user `%APPDATA%` and `%LOCALAPPDATA%` folders, which are private by default, but she does not inspect their ACLs. On Linux and macOS she sets 0700 folders and 0600 files. |

## Typed commands

| Kira | Maria |
|---|---|
| `remember that I prefer worked examples.` | The same, or `/remember …` |
| `/memory list` | The same (`/memory list KIND` filters) |
| `/memory edit ID NEW TEXT` | The same |
| `/memory forget ID` | Archives the memory. `/memory restore ID` undoes it; `maria memory forget ID --hard` erases it. |
| `/personality show` · `set TEXT` · `reset` | The same, plus `/personality intensity 0-3` |
| `/ask QUESTION` | The same: an answer without tools. Also `/notes …` (grounded) and `/web …` |

## Deliberate differences

- **Memory is on, and automatic.** Kira's profile is explicit and opt-in per process. Maria remembers by default, with
  reflection, a journal file, caps and decay, because remembering conversations over time was the point of this
  project. To get Kira's behaviour, set *Workshop → Memory → Autonomy* to **Off**: she then keeps only what you tell
  her. Turn off *Relevant memories* in *Workshop → Privacy* to keep memories away from cloud models.
- **Relevant memories, not all of them.** Kira sends the whole small profile when opted in. Maria sends only what is
  relevant, within a share of the context window.
- **Note sharing with cloud models is off by default**, which matches Kira's conservative stance. Turning it on is an
  explicit choice in *Workshop → Privacy*.
- **A graphical interface first**, with the terminal still fully supported.

## Tests that guard parity

- `tests/test_vault.py`: path guards, listing, search modes, paging, create and edit operations, backups, stale
  rejection, index refresh and re-validation, grounding.
- `tests/test_agent.py`: both tool protocols and automatic switching, argument repair, route fallback, veil and
  consent, secret redaction, local commands, and local-only note embeddings.
- `tests/test_memory.py`: Kira-compatible commands (`test_commands_are_local_and_kira_compatible`), the credential
  guard, de-duplication, journal sync and budgets.
