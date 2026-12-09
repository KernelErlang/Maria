"""Memory and persona commands typed by the user.

These are handled locally and never sent to a model, and a model can never
trigger them (only text typed by the human reaches this parser). The syntax is
a superset of Kira's: ``remember that …``, ``/memory list|edit|forget``,
``/personality show|set|reset``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Callable

from maria.memory.bank import MemoryBank, MemoryRejected
from maria.memory.store import MEMORY_KINDS
from maria.persona import INTENSITY_NAMES, describe_persona


@dataclass
class CommandResult:
    text: str
    event: str | None = None
    data: dict = field(default_factory=dict)
    ok: bool = True


HELP = """**Commands** (typed by you; handled locally and never sent to a model)

| Command | What it does |
| --- | --- |
| `remember that …` or `/remember …` | Inscribe a memory in Maria's journal |
| `/memory list [kind]` | Show active memories (kinds: identity, preference, project, person, goal, skill, fact, other) |
| `/memory search …` | Search memories |
| `/memory edit ID new text` | Rewrite a memory |
| `/memory forget ID` | Archive a memory (`/memory forget ID --hard` erases it) |
| `/memory pin ID` · `/memory unpin ID` | Keep a memory always in mind |
| `/memory restore ID` | Bring an archived memory back |
| `/memory stats` · `/memory journal` | Counts and Insight · where the journal file lives |
| `/personality show` | Show Maria's persona and your custom style |
| `/personality set …` · `/personality reset` | Set or clear your custom style |
| `/personality intensity 0-3` | Veiled · Measured · Huntress · Astral |
| `/ask …` | Ask without any tools (pure conversation) |
| `/notes …` | Answer from your notes with verified quotations |
| `/web …` | Answer with a web search first |
| `/help` | This list |

In the app you also have `/new`, `/dream`, `/veil`, `/model`, `/compact`, `/export` and `/clear`."""


def _fmt(memory: dict) -> str:
    pin = " · pinned" if memory["pinned"] else ""
    when = time.strftime("%Y-%m-%d", time.localtime(memory["updated"]))
    return f"- `{memory['id']}` **[{memory['kind']}]** {memory['text']} _(importance {memory['importance']:.2f}{pin}, {when})_"


def run_command(text: str, bank: MemoryBank, *, get_persona: Callable[[], dict],
                update_persona: Callable[[dict], None]) -> CommandResult | None:
    """Return a result if ``text`` is a local command, else ``None``."""
    request = text.strip()
    lower = request.casefold()
    try:
        if lower.startswith("remember that ") or lower.startswith("/remember "):
            body = request.split(" ", 2)[2] if lower.startswith("remember that ") else request.split(" ", 1)[1]
            return _remember(bank, body)
        if lower in {"/help", "/?", "/commands"}:
            return CommandResult(HELP, event="help")
        if lower in {"/memory", "/memories", "/memory list"} or lower.startswith("/memory list "):
            kind = request.split()[2].lower() if len(request.split()) > 2 else None
            if kind and kind not in MEMORY_KINDS:
                return CommandResult(f"Unknown kind '{kind}'. Kinds: {', '.join(MEMORY_KINDS)}.", ok=False)
            memories = bank.store.list_memories(kind=kind, limit=200)
            if not memories:
                return CommandResult("My journal holds no memories of that kind yet.", event="memory_list")
            stats = bank.stats()
            return CommandResult(f"**{len(memories)} memories** (Insight {stats['insight']}):\n\n"
                                 + "\n".join(_fmt(m) for m in memories), event="memory_list")
        if lower.startswith("/memory remember ") or lower.startswith("/memory add "):
            return _remember(bank, request.split(" ", 2)[2])
        if lower.startswith("/memory search "):
            query = request.split(" ", 2)[2]
            found = bank.store.search_memories(query, limit=20, status=None)
            if not found:
                return CommandResult(f"Nothing in my journal speaks of “{query}”.")
            return CommandResult("\n".join(_fmt(m) + (" _(archived)_" if m["status"] != "active" else "") for m in found))
        if lower.startswith("/memory edit "):
            parts = request.split(maxsplit=3)
            if len(parts) != 4:
                return CommandResult("Usage: `/memory edit ID new text`", ok=False)
            memory = bank.edit(parts[2], text=parts[3])
            return CommandResult(f"Rewritten: {_fmt(memory)}", event="memory_updated", data=memory)
        if lower.startswith("/memory forget ") or lower.startswith("/forget "):
            parts = request.split()
            identity = parts[2] if lower.startswith("/memory") else parts[1]
            hard = "--hard" in parts
            if not bank.forget(identity, hard=hard):
                return CommandResult("No memory carries that id. Try `/memory list`.", ok=False)
            return CommandResult("Erased, as if it never was." if hard else
                                 "Let go. It rests in the archive; `/memory restore " + identity + "` brings it back.",
                                 event="memory_forgotten", data={"id": identity})
        if lower.startswith("/memory pin ") or lower.startswith("/memory unpin "):
            parts = request.split()
            memory = bank.edit(parts[2], pinned=parts[1].lower() == "pin")
            return CommandResult(("Pinned: " if memory["pinned"] else "Unpinned: ") + memory["text"],
                                 event="memory_updated", data=memory)
        if lower.startswith("/memory restore "):
            memory = bank.edit(request.split()[2], status="active")
            return CommandResult("Restored: " + memory["text"], event="memory_updated", data=memory)
        if lower == "/memory stats":
            stats = bank.stats()
            kinds = ", ".join(f"{k}: {v}" for k, v in sorted(stats["by_kind"].items())) or "none"
            return CommandResult(f"**Insight {stats['insight']}** · {stats['active']} active, {stats['archived']} archived "
                                 f"memories ({kinds}).")
        if lower == "/memory journal":
            return CommandResult(f"My journal lives at `{stats_path(bank)}`. Edit it freely; I will read your changes.")
        if lower.startswith("/memory"):
            return CommandResult("Try `/memory list`, `/memory search …`, `/memory edit ID …`, `/memory forget ID`, "
                                 "`/memory pin ID`, `/memory stats` or `remember that …`.", ok=False)
        if lower.startswith("/personality") or lower.startswith("/persona"):
            return _persona(request, get_persona, update_persona)
    except MemoryRejected as exc:
        return CommandResult(str(exc), ok=False)
    return None


def stats_path(bank: MemoryBank) -> str:
    return str(bank.journal_path) if bank.journal_path else "(journal disabled)"


def _remember(bank: MemoryBank, body: str) -> CommandResult:
    body = body.strip().rstrip(".") + "."
    kind = "preference" if body.lower().startswith(("i prefer", "i like", "i love", "i hate", "i dislike")) else "fact"
    memory, created = bank.remember(body, kind=kind, importance=0.8, source="user")
    verb = "Inscribed" if created else "I already knew; reinforced"
    return CommandResult(f"{verb} in my journal: “{memory['text']}” (`{memory['id']}`)",
                         event="memory_added" if created else "memory_reinforced", data=memory)


def _persona(request: str, get_persona, update_persona) -> CommandResult:
    parts = request.split(maxsplit=2)
    action = parts[1].lower() if len(parts) > 1 else "show"
    persona = get_persona()
    if action == "show":
        return CommandResult(describe_persona(persona))
    if action == "set" and len(parts) == 3:
        style = parts[2].strip()
        if len(style) > 1600:
            return CommandResult("Keep your custom style under 1,600 characters.", ok=False)
        update_persona({"custom_style": style})
        return CommandResult("Your custom style is woven into my manner.", event="persona_updated")
    if action == "reset":
        update_persona({"custom_style": "", "intensity": 2})
        return CommandResult("My manner is my own again.", event="persona_updated")
    if action == "intensity" and len(parts) == 3 and parts[2].strip() in {"0", "1", "2", "3"}:
        level = int(parts[2].strip())
        update_persona({"intensity": level})
        return CommandResult(f"Intensity set to **{INTENSITY_NAMES[level]}**.", event="persona_updated")
    return CommandResult("Use `/personality show`, `/personality set …`, `/personality reset` or "
                         "`/personality intensity 0-3`.", ok=False)
