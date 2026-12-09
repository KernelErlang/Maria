"""MARIA_MEMORY.md: Maria's own, human-editable memory file.

Maria writes it after every memory change, and reads your edits back:

* edit a bullet's text and she updates that memory;
* delete a bullet and she lets the memory go (it is archived, not destroyed);
* add a bullet (no id comment needed) under any heading to teach her something;
* add ``pin`` inside a bullet's comment to keep it always in mind.

The trailing ``<!-- m:… -->`` comments carry the memory id and importance so
edits sync reliably. They are invisible when the Markdown is rendered.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re

HEADER = "# Maria's Journal"

SECTIONS: tuple[tuple[str, str], ...] = (
    ("identity", "The Hunter"),
    ("preference", "Preferences"),
    ("project", "Projects & Pursuits"),
    ("person", "People"),
    ("goal", "Goals & Vows"),
    ("skill", "Skills & Knowledge"),
    ("fact", "Facts Worth Keeping"),
    ("other", "Miscellany"),
)
CHAPTERS = "Recent Chapters"
_TITLE_TO_KIND = {title.casefold(): kind for kind, title in SECTIONS}
_ALIASES = {"identity": "identity", "about you": "identity", "you": "identity", "preferences": "preference",
            "projects": "project", "people": "person", "goals": "goal", "skills": "skill", "facts": "fact",
            "other": "other", "notes": "other"}

_INTRO = """<!--
  Written by Maria; yours to edit. Each bullet is one memory.
  - Change a bullet's words and Maria updates that memory.
  - Delete a bullet and she lets it go (it is archived, not destroyed).
  - Add a bullet under any heading to teach her something new.
  - Put "pin" inside a bullet's comment to keep it always in mind.
  Keep the hidden "m:…" markers at the end of each bullet: they let your edits sync.
  "Recent Chapters" is rewritten automatically from conversation summaries.
-->"""

_BULLET = re.compile(r"^\s*[-*+]\s+(?P<text>.*?)\s*(?:<!--\s*(?P<attrs>.*?)\s*-->)?\s*$")


@dataclass
class JournalEntry:
    kind: str
    text: str
    id: str | None = None
    importance: float | None = None
    pinned: bool = False


@dataclass
class ParsedJournal:
    valid: bool
    entries: list[JournalEntry]


def _date(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d")


def render(memories: list[dict], episodes: list[dict], *, user_name: str = "") -> str:
    """Render active memories (grouped by kind) and recent episode summaries."""
    by_kind: dict[str, list[dict]] = {}
    for memory in memories:
        by_kind.setdefault(memory["kind"], []).append(memory)
    lines = [HEADER, "", _INTRO, ""]
    who = f" of {user_name}" if user_name else ""
    lines.append(f"_Kept{who} · {len(memories)} memories · last inscribed "
                 f"{datetime.now().strftime('%Y-%m-%d %H:%M')}_")
    for kind, title in SECTIONS:
        items = sorted(by_kind.get(kind, []), key=lambda m: (not m["pinned"], -m["importance"], m["created"]))
        lines += ["", f"## {title}", ""]
        if not items:
            lines.append("_Nothing yet._")
            continue
        for memory in items:
            attrs = f"m:{memory['id']} i:{memory['importance']:.2f}" + (" pin" if memory["pinned"] else "")
            text = memory["text"].replace("\n", " ").replace("<!--", "<!-").strip()
            lines.append(f"- {text} <!-- {attrs} -->")
    lines += ["", f"## {CHAPTERS}", ""]
    if episodes:
        for episode in episodes:
            title = (episode.get("title") or "Untitled").replace("\n", " ")
            summary = (episode.get("episode") or "").replace("\n", " ")
            lines.append(f"- {_date(episode['updated'])} · *{title}*: {summary}")
    else:
        lines.append("_No chapters written yet._")
    lines.append("")
    return "\n".join(lines)


def parse(text: str) -> ParsedJournal:
    """Read bullets back into entries. Unknown headings become 'other'; chapters are ignored."""
    if not isinstance(text, str) or HEADER.casefold() not in text[:400].casefold():
        return ParsedJournal(False, [])
    entries: list[JournalEntry] = []
    kind: str | None = None
    in_comment = False
    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            continue
        if stripped.startswith("<!--") and "-->" not in stripped:
            in_comment = True
            continue
        if stripped.startswith("## "):
            title = stripped[3:].strip().casefold()
            if title == CHAPTERS.casefold():
                kind = None
            else:
                kind = _TITLE_TO_KIND.get(title) or _ALIASES.get(title) or "other"
            continue
        if stripped.startswith("# "):
            kind = None
            continue
        if kind is None:
            continue
        match = _BULLET.match(line)
        if not match:
            continue
        body = match.group("text").strip()
        if not body or body.startswith("_") and body.endswith("_"):
            continue
        attrs = match.group("attrs") or ""
        identity = re.search(r"\bm:([a-f0-9]{6,32})\b", attrs)
        importance = re.search(r"\bi:([01](?:\.\d+)?)\b", attrs)
        entries.append(JournalEntry(
            kind=kind, text=body, id=identity.group(1) if identity else None,
            importance=float(importance.group(1)) if importance else None,
            pinned=bool(re.search(r"\bpin(ned)?\b", attrs)),
        ))
    return ParsedJournal(True, entries)
