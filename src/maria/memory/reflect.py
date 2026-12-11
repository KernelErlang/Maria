"""Reflection: Maria distils conversations into lasting memories and chapter summaries.

Runs in the background every few messages (and when a conversation goes
quiet). A small model call returns strict JSON operations (add / update /
reinforce / archive) that are validated before anything is written. When no
capable model is available, conservative pattern matching still catches the
essentials ("my name is…", "I prefer…", "I'm working on…").
"""

from __future__ import annotations

import json
import re
from typing import Any

from maria.llm.think import strip_think
from maria.llm.tokens import truncate_to_tokens
from maria.memory.bank import MemoryBank, MemoryRejected
from maria.memory.store import MEMORY_KINDS, plain_text

REFLECT_SYSTEM = """You keep the long-term memory journal of Maria, a personal AI companion.
Read the new conversation excerpt and decide what is worth remembering about the USER
for future conversations, weeks from now.

Remember: stable facts about them (name, role, location, background), preferences
(style, tools, likes and dislikes), ongoing projects, goals, important people, skills.
Do NOT remember: passing small talk, things only true for this moment, the assistant's
own claims, generic knowledge, anything sensitive such as passwords, keys, health or
financial account details, or anything the user asked to keep private.

Write each memory as one short third-person sentence (under 200 characters), for
example "They prefer concise answers with code examples." Prefer updating or
reinforcing an existing memory over adding a near-duplicate. Archive a memory only if
the conversation clearly shows it is no longer true.

Also write "episode": 1-3 sentences summarising what this conversation was about and
what was concluded, for your future self.

Reply with ONLY a JSON object, no prose:
{"episode": "...", "operations": [
  {"op": "add", "kind": "preference", "text": "...", "importance": 0.7},
  {"op": "update", "id": "<memory id>", "text": "...", "importance": 0.8},
  {"op": "reinforce", "id": "<memory id>"},
  {"op": "archive", "id": "<memory id>"}
]}
Kinds: identity, preference, project, person, goal, skill, fact, other.
Importance: 0.9+ core identity, 0.7 useful, 0.5 minor. At most 6 operations; [] is fine."""

TITLE_SYSTEM = ("Give this conversation a short, evocative title of 2-6 words, in title case, without quotes "
                "or trailing punctuation. Reply with the title only.")

SUGGEST_SYSTEM = ("Suggest exactly three short follow-up messages the USER might send next, each under 70 "
                  "characters, written in the user's voice. Reply with ONLY a JSON array of three strings.")

COMPACT_SYSTEM = """Condense the earlier part of a conversation so it can continue in a smaller context window.
Keep: facts established, decisions made, the user's goals and constraints, names, numbers, code identifiers,
open questions and promised next steps. Drop pleasantries and repetition. Write compact bullet points under 350 words.
If a previous summary is supplied, merge it in. Reply with the summary only."""


def extract_json(text: str) -> Any:
    """Find the first complete JSON object/array in a model reply."""
    text = strip_think(text or "")
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        while start >= 0:
            depth, in_string, escape = 0, False, False
            for index in range(start, len(text)):
                char = text[index]
                if in_string:
                    if escape:
                        escape = False
                    elif char == "\\":
                        escape = True
                    elif char == '"':
                        in_string = False
                    continue
                if char == '"':
                    in_string = True
                elif char == opener:
                    depth += 1
                elif char == closer:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[start:index + 1])
                        except ValueError:
                            break
            start = text.find(opener, start + 1)
    raise ValueError("No JSON found in the reply.")


_PATTERNS: list[tuple[re.Pattern, str, str, float]] = [
    (re.compile(r"\bmy name is ([A-Z][\w'-]+(?: [A-Z][\w'-]+)?)", re.I), "identity", "Their name is {0}.", 0.95),
    (re.compile(r"\b(?:please )?call me ([A-Z][\w'-]+)", re.I), "identity", "They like to be called {0}.", 0.9),
    (re.compile(r"\bi (?:live|am based|'m based) in ([A-Z][\w .,'-]{2,40})", re.I), "identity", "They live in {0}.", 0.8),
    (re.compile(r"\bi(?:'m| am) from ([A-Z][\w .,'-]{2,40})", re.I), "identity", "They are from {0}.", 0.75),
    (re.compile(r"\bi work as (?:an? )?([\w .,'-]{3,60})", re.I), "identity", "They work as {0}.", 0.85),
    (re.compile(r"\bi(?:'m| am) an? ((?:\w+ ){0,3}(?:developer|engineer|student|designer|writer|researcher|teacher|"
                r"scientist|artist|doctor|nurse|manager|founder|programmer|analyst|lawyer|musician))\b", re.I),
     "identity", "They are a {0}.", 0.85),
    (re.compile(r"\bi (?:really )?(?:prefer|like|love|enjoy) ([^.!?\n]{3,120})", re.I), "preference", "They like {0}.", 0.65),
    (re.compile(r"\bi (?:really )?(?:hate|dislike|can't stand|don't like) ([^.!?\n]{3,120})", re.I), "preference",
     "They dislike {0}.", 0.65),
    (re.compile(r"\bi(?:'m| am) (?:working on|building|writing|making|developing) ([^.!?\n]{3,140})", re.I), "project",
     "They are working on {0}.", 0.75),
    (re.compile(r"\bmy (?:goal|dream|plan) is to ([^.!?\n]{3,140})", re.I), "goal", "Their goal is to {0}.", 0.75),
    (re.compile(r"\bi(?:'m| am) (?:learning|studying) ([^.!?\n]{3,100})", re.I), "skill", "They are learning {0}.", 0.7),
    (re.compile(r"\bmy (wife|husband|partner|girlfriend|boyfriend|son|daughter|mother|mom|mum|father|dad|sister|brother|"
                r"best friend|friend|boss|dog|cat)(?:'s name)? is ([A-Z][\w'-]+)", re.I), "person",
     "Their {0} is {1}.", 0.8),
]


def heuristic_memories(user_text: str) -> list[tuple[str, str, float]]:
    """Conservative pattern extraction from the user's own words."""
    found: list[tuple[str, str, float]] = []
    for pattern, kind, template, importance in _PATTERNS:
        for match in pattern.finditer(user_text or ""):
            groups = [re.sub(r"\s+", " ", g).strip(" .,'\"") for g in match.groups()]
            if not all(groups):
                continue
            text = template.format(*groups)
            text = re.sub(r"\bmy\b", "their", text, flags=re.I)
            text = re.sub(r"\bme\b", "them", text, flags=re.I)
            text = re.sub(r"\bI\b", "they", text)
            found.append((kind, text[0].upper() + text[1:], importance))
    return found[:6]


def transcript(messages: list[dict], token_budget: int = 5000) -> str:
    lines = []
    for message in messages:
        if message["role"] not in {"user", "assistant"}:
            continue
        who = "USER" if message["role"] == "user" else "MARIA"
        lines.append(f"{who}: {plain_text(message['content']).strip()}")
    return truncate_to_tokens("\n\n".join(lines), token_budget)


def validate_operations(data: Any, known_ids: set[str]) -> tuple[str, list[dict]]:
    if not isinstance(data, dict):
        raise ValueError("Reflection must be a JSON object.")
    episode = data.get("episode", "")
    episode = re.sub(r"\s+", " ", episode).strip()[:700] if isinstance(episode, str) else ""
    operations = data.get("operations", data.get("memories", []))
    if not isinstance(operations, list):
        raise ValueError("operations must be a list.")
    clean: list[dict] = []
    for op in operations[:8]:
        if not isinstance(op, dict) or op.get("op") not in {"add", "update", "reinforce", "archive"}:
            continue
        kind = op.get("kind", "fact")
        importance = op.get("importance", 0.7)
        try:
            importance = max(0.0, min(1.0, float(importance)))
        except (TypeError, ValueError):
            importance = 0.7
        text = op.get("text")
        if op["op"] in {"add", "update"}:
            if not isinstance(text, str) or not 3 <= len(text.strip()) <= 400:
                continue
        if op["op"] != "add" and op.get("id") not in known_ids:
            continue
        clean.append({"op": op["op"], "id": op.get("id"), "kind": kind if kind in MEMORY_KINDS else "fact",
                      "text": text.strip() if isinstance(text, str) else None, "importance": importance})
    return episode, clean


async def reflect_conversation(bank: MemoryBank, client, model: str | None, conversation: dict,
                               messages: list[dict], *, use_model: bool = True) -> dict:
    """Reflect on the messages since the last reflection. Returns a report of changes."""
    report = {"added": [], "reinforced": [], "updated": [], "archived": [], "episode": None, "mode": "heuristic"}
    new_messages = messages[conversation.get("reflected_count", 0):]
    if not any(m["role"] == "user" for m in new_messages):
        return report
    user_text = "\n".join(plain_text(m["content"]) for m in new_messages if m["role"] == "user")
    episode = ""
    operations: list[dict] = []
    if use_model and client is not None and model:
        query = user_text[:600]
        existing = bank.store.search_memories(query, limit=25) or []
        for memory in bank.store.list_memories(limit=15):
            if all(memory["id"] != e["id"] for e in existing):
                existing.append(memory)
        known = {m["id"]: m for m in existing}
        payload = {
            "existing_memories": [{"id": m["id"], "kind": m["kind"], "text": m["text"]} for m in existing[:40]],
            "previous_episode": conversation.get("episode") or "",
            "conversation_title": conversation.get("title") or "",
            "new_excerpt": transcript(new_messages),
        }
        try:
            reply = await client.complete(model, [
                {"role": "system", "content": REFLECT_SYSTEM},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ], temperature=0.2, max_tokens=900, think=False)
            episode, operations = validate_operations(extract_json(reply), set(known))
            report["mode"] = "model"
        except Exception:
            operations = []
    if report["mode"] == "heuristic":
        operations = [{"op": "add", "kind": kind, "text": text, "importance": importance}
                      for kind, text, importance in heuristic_memories(user_text)]
        first = next((plain_text(m["content"]) for m in new_messages if m["role"] == "user"), "")
        first = re.sub(r"\s+", " ", first)[:180]
        episode = conversation.get("episode") or (f"They asked about: {first}" if first else "")
    for op in operations:
        try:
            if op["op"] == "add":
                memory, created = bank.remember(op["text"], kind=op["kind"], importance=op["importance"],
                                                source=conversation["id"])
                report["added" if created else "reinforced"].append(memory)
            elif op["op"] == "update":
                report["updated"].append(bank.edit(op["id"], text=op["text"], importance=op["importance"]))
            elif op["op"] == "reinforce":
                memory = bank.store.get_memory(op["id"])
                if memory:
                    report["reinforced"].append(bank.store.update_memory(
                        op["id"], importance=min(1.0, memory["importance"] + 0.05), uses=memory["uses"] + 1))
            elif op["op"] == "archive":
                if bank.forget(op["id"]):
                    report["archived"].append(op["id"])
        except MemoryRejected:
            continue
    if episode:
        bank.store.update_conversation(conversation["id"], episode=episode, reflected_count=len(messages))
        report["episode"] = episode
    else:
        bank.store.update_conversation(conversation["id"], reflected_count=len(messages))
    if report["added"] or report["updated"] or report["archived"] or episode:
        bank.export_journal()
    return report


async def make_title(client, model: str, first_user: str, first_reply: str) -> str | None:
    try:
        title = await client.complete(model, [
            {"role": "system", "content": TITLE_SYSTEM},
            {"role": "user", "content": f"User: {first_user[:800]}\n\nAssistant: {first_reply[:800]}"},
        ], temperature=0.4, max_tokens=24, think=False)
    except Exception:
        return None
    title = strip_think(title).strip().strip('"“”\'*#').split("\n")[0]
    title = re.sub(r"^(title:)\s*", "", title, flags=re.I).strip()
    return title[:80] if 2 <= len(title) <= 80 else None


def fallback_title(text: str) -> str:
    words = re.findall(r"[\w'-]+", text or "")
    return " ".join(words[:6]).capitalize()[:60] or "A New Hunt"


async def suggest_followups(client, model: str, last_user: str, last_reply: str) -> list[str]:
    try:
        reply = await client.complete(model, [
            {"role": "system", "content": SUGGEST_SYSTEM},
            {"role": "user", "content": f"User said: {last_user[:1200]}\n\nAssistant replied: {last_reply[:2400]}"},
        ], temperature=0.6, max_tokens=160, think=False)
        items = extract_json(reply)
    except Exception:
        return []
    if not isinstance(items, list):
        return []
    return [re.sub(r"\s+", " ", s).strip()[:90] for s in items if isinstance(s, str) and s.strip()][:3]


async def compact_history(client, model: str, previous_summary: str, messages: list[dict]) -> str:
    body = transcript(messages, token_budget=6000)
    content = (f"Previous summary:\n{previous_summary}\n\n" if previous_summary else "") + f"Conversation:\n{body}"
    summary = await client.complete(model, [
        {"role": "system", "content": COMPACT_SYSTEM},
        {"role": "user", "content": content},
    ], temperature=0.2, max_tokens=700, think=False)
    return strip_think(summary).strip()
