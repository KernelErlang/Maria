"""Maria's instruments: built-in tools and MCP covenants behind one interface.

Every tool declares a JSON schema. Arguments from a model are parsed, lightly
coerced (``"5"`` → ``5`` where an integer is expected) and validated before a
handler runs; built-in tools reject unknown arguments, as Kira did. Writes to
notes always go through a human approval with a diff. MCP tools follow the
per-tool permission (allow / ask / deny). Network tools disappear inside a
veiled conversation, and notes or memories are only offered to cloud models
when the privacy settings allow it.
"""

from __future__ import annotations

import ast
import asyncio
from dataclasses import dataclass, field
from datetime import datetime
import json
import math
import operator
import re
import time
from typing import TYPE_CHECKING, Any, Awaitable, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from maria.mcp.client import MCPError
from maria.mcp.manager import tool_id
from maria.memory.bank import MemoryRejected
from maria.memory.store import MEMORY_KINDS
from maria.vault.retrieval import RetrievalError
from maria.vault.vault import VaultError
from maria.web import WebError, fetch_url, web_search

if TYPE_CHECKING:  # pragma: no cover
    from maria.core import Maria

MAX_RESULT_CHARS = 14000


class ToolFailure(Exception):
    """A tool could not do what was asked. The message is shown to the model and the user."""


@dataclass
class ToolOutput:
    text: str
    ok: bool = True
    summary: str = ""
    sources: list[dict] = field(default_factory=list)
    data: dict = field(default_factory=dict)


@dataclass
class ToolContext:
    app: "Maria"
    conversation_id: str
    veil: str = "ask"
    locality: str = "local"
    dream: bool = False
    unattended: bool = False
    approve: Callable[[str, dict], Awaitable[dict]] | None = None

    async def ask(self, kind: str, payload: dict) -> str:
        """Ask the human. Returns 'allow', 'always' or 'deny'. Nobody present means 'deny'."""
        if self.unattended or self.approve is None:
            return "deny"
        decision = await self.approve(kind, payload)
        return str(decision.get("decision", "deny"))


Handler = Callable[[dict, ToolContext], Awaitable[ToolOutput]]


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict
    handler: Handler
    group: str
    label: str = ""
    network: bool = False
    writes: bool = False
    strict: bool = True
    server: str | None = None
    remote_name: str | None = None
    read_only: bool = False
    timeout: float = 90.0

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": self.parameters}}

    def brief(self) -> str:
        """One line for the JSON tool protocol."""
        props = self.parameters.get("properties", {})
        required = set(self.parameters.get("required", []))
        args = ", ".join(f"{key}{'' if key in required else '?'}: {_type_name(value)}" for key, value in props.items())
        return f"- {self.name}({args}): {self.description}"


def _type_name(schema: dict) -> str:
    kind = schema.get("type", "any")
    if schema.get("enum"):
        return "|".join(map(str, schema["enum"][:8]))
    if isinstance(kind, list):
        return "|".join(map(str, kind))
    return str(kind)


# -- argument handling -----------------------------------------------------------
def parse_arguments(raw: Any) -> tuple[dict | None, str]:
    if isinstance(raw, dict):
        return raw, ""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return {}, ""
    if not isinstance(raw, str):
        return None, "Arguments must be a JSON object."
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1).strip()
    for candidate in (text, text[text.find("{"): text.rfind("}") + 1] if "{" in text else ""):
        if not candidate:
            continue
        try:
            value = json.loads(candidate)
        except ValueError:
            try:   # tolerate trailing commas, a common small-model slip
                value = json.loads(re.sub(r",\s*([}\]])", r"\1", candidate))
            except ValueError:
                continue
        if isinstance(value, dict):
            return value, ""
        return None, "Arguments must be a JSON object."
    return None, "Arguments were not valid JSON."


def _coerce(value: Any, schema: dict, key: str) -> Any:
    kind = schema.get("type")
    if isinstance(kind, list):
        for option in kind:
            try:
                return _coerce(value, {**schema, "type": option}, key)
            except ValueError:
                continue
        raise ValueError(f"'{key}' must be one of: {', '.join(map(str, kind))}.")
    if kind == "integer":
        if isinstance(value, bool):
            raise ValueError(f"'{key}' must be an integer.")
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        elif isinstance(value, str) and re.fullmatch(r"\s*-?\d+\s*", value):
            value = int(value)
        if not isinstance(value, int):
            raise ValueError(f"'{key}' must be an integer.")
    elif kind == "number":
        if isinstance(value, bool):
            raise ValueError(f"'{key}' must be a number.")
        if isinstance(value, str):
            try:
                value = float(value)
            except ValueError as exc:
                raise ValueError(f"'{key}' must be a number.") from exc
        if not isinstance(value, (int, float)) or (isinstance(value, float) and not math.isfinite(value)):
            raise ValueError(f"'{key}' must be a number.")
    elif kind == "boolean":
        if isinstance(value, str) and value.strip().lower() in {"true", "false"}:
            value = value.strip().lower() == "true"
        if not isinstance(value, bool):
            raise ValueError(f"'{key}' must be true or false.")
    elif kind == "string":
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)
        if not isinstance(value, str):
            raise ValueError(f"'{key}' must be a string.")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise ValueError(f"'{key}' is too long (max {schema['maxLength']} characters).")
        if "minLength" in schema and len(value) < schema["minLength"]:
            raise ValueError(f"'{key}' is too short.")
    elif kind == "array":
        if isinstance(value, str) and value.strip().startswith("["):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        if not isinstance(value, list):
            raise ValueError(f"'{key}' must be a list.")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict) and item_schema.get("type"):
            value = [_coerce(item, item_schema, f"{key}[{i}]") for i, item in enumerate(value)]
    elif kind == "object":
        if isinstance(value, str) and value.strip().startswith("{"):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        if not isinstance(value, dict):
            raise ValueError(f"'{key}' must be an object.")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"'{key}' must be one of: {', '.join(map(str, schema['enum']))}.")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise ValueError(f"'{key}' must be at least {schema['minimum']}.")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValueError(f"'{key}' must be at most {schema['maximum']}.")
    return value


def validate_arguments(schema: dict, args: Any, *, strict: bool = True) -> tuple[dict, list[str]]:
    if not isinstance(args, dict):
        return {}, ["Arguments must be a JSON object."]
    properties = schema.get("properties") or {}
    required = [r for r in schema.get("required") or [] if isinstance(r, str)]
    clean: dict = {}
    problems: list[str] = []
    for key, value in args.items():
        if key not in properties:
            if strict:
                problems.append(f"Unknown argument '{key}'. Allowed: {', '.join(properties) or 'none'}.")
            else:
                clean[key] = value
            continue
        if value is None and key not in required:
            continue
        try:
            clean[key] = _coerce(value, properties[key] if isinstance(properties[key], dict) else {}, key)
        except ValueError as exc:
            problems.append(str(exc))
    for key in required:
        if key not in args:
            problems.append(f"Missing required argument '{key}'.")
    return clean, problems


# -- a safe calculator -------------------------------------------------------------
_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_FUNCTIONS: dict[str, Callable] = {
    "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos,
    "atan": math.atan, "atan2": math.atan2, "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh,
    "log": math.log, "log10": math.log10, "log2": math.log2, "exp": math.exp, "floor": math.floor,
    "ceil": math.ceil, "abs": abs, "round": round, "min": min, "max": max, "hypot": math.hypot,
    "degrees": math.degrees, "radians": math.radians, "gcd": math.gcd, "lcm": math.lcm,
    "factorial": lambda n: math.factorial(int(n)) if 0 <= n <= 500 and float(n).is_integer() else _too_big(),
    "comb": math.comb, "perm": math.perm,
}
_CONSTANTS = {"pi": math.pi, "e": math.e, "tau": math.tau, "inf": math.inf}


def _too_big():
    raise ValueError("That number is too large to compute safely.")


def calculate(expression: str) -> int | float:
    text = (expression or "").strip()
    if not text or len(text) > 400:
        raise ValueError("Give an expression under 400 characters.")
    text = text.replace("^", "**").replace("×", "*").replace("÷", "/").replace("−", "-")
    text = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", text)
    tree = ast.parse(text, mode="eval")

    def check(value):
        if isinstance(value, int) and not isinstance(value, bool) and value.bit_length() > 4096:
            _too_big()
        return value

    def evaluate(node):
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Pow) and isinstance(left, (int, float)) and isinstance(right, (int, float)):
                if abs(left) > 1 and right * math.log2(abs(left)) > 4096:
                    _too_big()
            return check(_BINARY[type(node.op)](left, right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = evaluate(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS \
                and not node.keywords and len(node.args) <= 8:
            return check(_FUNCTIONS[node.func.id](*[evaluate(arg) for arg in node.args]))
        if isinstance(node, ast.Name) and node.id in _CONSTANTS:
            return _CONSTANTS[node.id]
        raise ValueError("Only arithmetic, math functions (sqrt, sin, log, …) and pi/e/tau are allowed.")

    try:
        result = evaluate(tree)
    except ZeroDivisionError as exc:
        raise ValueError("Division by zero.") from exc
    except OverflowError as exc:
        raise ValueError("The result overflowed.") from exc
    if isinstance(result, float) and result.is_integer() and abs(result) < 1e15:
        return int(result)
    return result


# -- built-in handlers -----------------------------------------------------------------
async def _datetime(args: dict, ctx: ToolContext) -> ToolOutput:
    zone_name = args.get("timezone")
    try:
        zone = ZoneInfo(zone_name) if zone_name else None
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ToolFailure(f"Unknown timezone '{zone_name}'. Use an IANA name like Europe/London.") from exc
    now = datetime.now(zone).astimezone(zone) if zone else datetime.now().astimezone()
    data = {"iso": now.isoformat(timespec="seconds"), "local": now.strftime("%A %d %B %Y, %H:%M %Z").strip(),
            "timezone": str(now.tzinfo), "weekday": now.strftime("%A"), "unix": int(now.timestamp())}
    return ToolOutput(json.dumps(data), summary=data["local"])


async def _calculate(args: dict, ctx: ToolContext) -> ToolOutput:
    try:
        result = calculate(args["expression"])
    except (ValueError, SyntaxError, TypeError) as exc:
        raise ToolFailure(f"Could not calculate: {exc}") from exc
    text = f"{args['expression']} = {result}"
    return ToolOutput(text, summary=text[:120])


async def _remember(args: dict, ctx: ToolContext) -> ToolOutput:
    app = ctx.app
    autonomy = app.settings.memory.autonomy
    status = "active"
    if autonomy == "ask":
        decision = await ctx.ask("memory", {"text": args["text"], "kind": args.get("kind", "fact")})
        if decision == "deny":
            if ctx.unattended:
                status = "pending"
            else:
                return ToolOutput("The user declined to have this remembered. Do not mention it again.", ok=False,
                                  summary="Declined by you")
    try:
        memory, created = app.bank.remember(args["text"], kind=args.get("kind", "fact"),
                                            importance=float(args.get("importance", 0.7)),
                                            source=ctx.conversation_id, status=status)
    except MemoryRejected as exc:
        raise ToolFailure(str(exc)) from exc
    verb = "Inscribed" if created else "Reinforced"
    if status == "pending":
        verb = "Awaiting your approval:"
    return ToolOutput(f"{verb} memory {memory['id']}: {memory['text']}", summary=f"{verb} “{memory['text'][:80]}”",
                      data={"memory": memory})


async def _recall(args: dict, ctx: ToolContext) -> ToolOutput:
    app = ctx.app
    query = args["query"]
    memories = app.store.search_memories(query, limit=8)
    messages = app.store.search_messages(query, limit=6, exclude_conversation=ctx.conversation_id)
    episodes = app.store.search_episodes(query, limit=4, exclude=ctx.conversation_id)
    lines = []
    if memories:
        lines.append("Memories:")
        lines += [f"- [{m['kind']}] {m['text']}" for m in memories]
    if episodes:
        lines.append("Earlier conversations:")
        for episode in episodes:
            when = time.strftime("%Y-%m-%d", time.localtime(episode["updated"]))
            lines.append(f"- {when} “{episode['title']}”: {episode['episode']}")
    if messages:
        lines.append("Matching messages:")
        for hit in messages:
            when = time.strftime("%Y-%m-%d", time.localtime(hit["created"]))
            lines.append(f"- {when} in “{hit['conversation_title']}” ({hit['role']}): {hit['snippet']}")
    if not lines:
        return ToolOutput(f"Nothing in memory matches “{query}”.", summary="Nothing found")
    app.bank.mark_used(memories)
    count = len(memories) + len(messages) + len(episodes)
    sources = [{"type": "conversation", "id": e["conversation_id"], "title": e["title"]} for e in episodes]
    return ToolOutput("\n".join(lines), summary=f"{count} recollection{'s' if count != 1 else ''}", sources=sources)


def _vault(ctx: ToolContext):
    vault = ctx.app.vault
    if vault is None:
        raise ToolFailure("No notes folder is granted. The user can grant one in the Archive (Folders).")
    return vault


async def _list_notes(args: dict, ctx: ToolContext) -> ToolOutput:
    vault = _vault(ctx)
    try:
        notes = vault.list_notes()
    except VaultError as exc:
        raise ToolFailure(str(exc)) from exc
    limit = 300
    shown = notes[:limit]
    more = f"\n… and {len(notes) - limit} more (use search_notes to narrow down)." if len(notes) > limit else ""
    skipped = vault.last_listing.get("skipped", 0)
    note = f"\n({skipped} unsafe or unreadable entries were skipped.)" if skipped else ""
    granted = f"Granted: {vault.describe_for_model()}.\n" if hasattr(vault, "describe_for_model") else ""
    text = granted + ((f"{len(notes)} notes:\n" + "\n".join(shown) + more + note) if notes
                      else "The granted folders hold no notes.")
    return ToolOutput(text, summary=f"{len(notes)} notes")


async def _search_notes(args: dict, ctx: ToolContext) -> ToolOutput:
    vault = _vault(ctx)
    try:
        results = vault.search(args["query"], max_results=args.get("max_results", 12),
                               literal_only=bool(args.get("literal_only")))
    except VaultError as exc:
        raise ToolFailure(str(exc)) from exc
    info = vault.last_search
    if not results:
        coverage = "" if info.get("complete", True) else f" (checked {info['checked']} of {info['total']} notes)"
        return ToolOutput(f"No note matches “{args['query']}”{coverage}.", summary="No matches")
    lines = [f"{len(results)} note(s) ({info.get('mode', 'exact')} match):"]
    for item in results:
        lines.append(f"## {item['path']}" + (f"  (shared words: {', '.join(item['terms'])})" if item.get("terms") else ""))
        lines += [f"  L{m['line']}: {m['text']}" for m in item["matches"]]
    if info.get("unreadable"):
        lines.append(f"({info['unreadable']} note(s) could not be read.)")
    return ToolOutput("\n".join(lines), summary=f"{len(results)} matching notes",
                      sources=[{"type": "note", "path": r["path"]} for r in results[:8]])


async def _read_note(args: dict, ctx: ToolContext) -> ToolOutput:
    vault = _vault(ctx)
    try:
        page = vault.read_page(args["path"], offset=int(args.get("offset", 0)), limit=12000)
    except VaultError as exc:
        raise ToolFailure(str(exc)) from exc
    tail = (f"\n\n[Showing characters {page['offset']}-{page['offset'] + len(page['content'])} of "
            f"{page['total_chars']}. Call read_note with offset={page['next_offset']} for more.]"
            if page["next_offset"] is not None else "")
    return ToolOutput(f"Note: {page['path']}\n-----\n{page['content']}{tail}", summary=f"Read {page['path']}",
                      sources=[{"type": "note", "path": page["path"]}])


async def _find_passages(args: dict, ctx: ToolContext) -> ToolOutput:
    index = ctx.app.note_index()
    if index is None:
        raise ToolFailure("No notes folder is granted.")
    try:
        result = await index.search(args["query"], limit=ctx.app.settings.vault.hybrid_max_passages,
                                    min_similarity=ctx.app.settings.vault.hybrid_min_similarity)
    except RetrievalError as exc:
        raise ToolFailure(str(exc)) from exc
    if not result.passages:
        return ToolOutput("No relevant passages found.", summary="No passages")
    blocks = [f"[{p.id}] {p.path} lines {p.start_line}-{p.end_line}:\n{p.text}" for p in result.passages]
    if result.warnings:
        blocks.append("Coverage warnings: " + "; ".join(result.warnings))
    return ToolOutput("\n\n".join(blocks), summary=f"{len(result.passages)} passages",
                      sources=[{"type": "note", "path": p.path, "lines": f"{p.start_line}-{p.end_line}"}
                               for p in result.passages])


async def _write_note(proposal, ctx: ToolContext, action: str) -> ToolOutput:
    vault = _vault(ctx)
    decision = await ctx.ask("note_write", {**proposal.public(), "action": action})
    if decision not in {"allow", "always"}:
        reason = "No one was present to approve it" if ctx.unattended else "The user declined"
        return ToolOutput(f"{reason}; the note was NOT changed. Do not claim otherwise.", ok=False,
                          summary="Not approved; nothing written")
    try:
        result = vault.commit(proposal)
    except VaultError as exc:
        raise ToolFailure(str(exc)) from exc
    ctx.app.notes_changed()
    status = result["status"]
    return ToolOutput(f"Note {status}: {result['path']}" + (" (original backed up)" if result.get("backup") else ""),
                      summary=f"{status.capitalize()} {result['path']}",
                      sources=[{"type": "note", "path": result["path"]}], data={"diff": proposal.diff})


async def _create_note(args: dict, ctx: ToolContext) -> ToolOutput:
    vault = _vault(ctx)
    try:
        proposal = vault.propose_create(args["path"], args["content"])
    except VaultError as exc:
        raise ToolFailure(str(exc)) from exc
    return await _write_note(proposal, ctx, "create")


async def _edit_note(args: dict, ctx: ToolContext) -> ToolOutput:
    vault = _vault(ctx)
    try:
        proposal = vault.propose_edit(args["path"], args["operation"], args["text"], args.get("old_text"))
    except VaultError as exc:
        raise ToolFailure(str(exc)) from exc
    if proposal.after == proposal.before:
        return ToolOutput("That edit would not change the note.", summary="No change")
    return await _write_note(proposal, ctx, "edit")


# -- presentations ---------------------------------------------------------------------------------------------------
DECK_WORDS = re.compile(r"\b(pptx?|power ?points?|presentations?|slides?|slide ?decks?|decks?|keynotes?)\b", re.I)


def _conversation_pictures(ctx: ToolContext) -> dict[str, dict]:
    """Pictures the user attached to this conversation, by file name (for image_attachment)."""
    store = ctx.app.store_for(ctx.conversation_id)
    found: dict[str, dict] = {}
    try:
        messages = store.active_path(ctx.conversation_id)
    except Exception:
        return found
    for message in messages:
        for ref in (message.get("meta") or {}).get("attachments", []) or []:
            if str(ref.get("mime", "")).startswith("image/"):
                item = store.get_attachment(ref.get("id", ""))
                if item:
                    found[item["name"]] = item
    return found


async def _create_presentation(args: dict, ctx: ToolContext) -> ToolOutput:
    from maria.office import slides
    from maria.office.images import PictureFinder

    app = ctx.app
    deck = slides.normalise(args)
    tools = app.settings.tools
    allow_net = ctx.veil != "veiled" and (tools.web_search or tools.fetch)
    async with PictureFinder(allow_net=allow_net, allow_private=app.settings.privacy.allow_private_network_fetch,
                             attachments=_conversation_pictures(ctx)) as finder:
        pictures = await finder.find_all(slides.picture_requests(deck))
    try:
        data, report = await asyncio.to_thread(slides.build, deck, pictures)
    except Exception as exc:                       # a drawing fault must not lose the turn
        raise ToolFailure(f"The presentation could not be drawn ({exc.__class__.__name__}: {exc}).") from exc
    name = slides.safe_filename(str(args.get("filename") or deck["title"]))
    outline = "\n".join(f"{i + 1}. {s['title'] or s['layout']}" for i, s in enumerate(deck["slides"]))
    item = app.store_for(ctx.conversation_id).add_attachment(name, slides.MIME, data, outline)
    size = f"{len(data) / 1048576:.1f} MB" if len(data) >= 1048576 else f"{max(1, len(data) // 1024)} KB"
    lines = [f"Presentation made: '{name}', {report['slides']} slides ({size}, theme '{report['theme']}', "
             f"{report['pictures']} picture{'s' if report['pictures'] != 1 else ''}). The user can download it from "
             "the card under your answer; do not write a link to it yourself."]
    problems = list(finder.problems)
    save_to = str(args.get("save_to") or "").strip().replace("\\", "/")
    saved = ""
    if save_to:
        vault = app.vault
        if vault is None:
            problems.append("It was not saved to a folder: no folder is granted.")
        else:
            path = save_to if save_to.lower().endswith(".pptx") else f"{save_to.rstrip('/')}/{name}"
            try:
                proposal = vault.propose_file(path, data, f"A PowerPoint presentation: {deck['title']} "
                                                          f"({report['slides']} slides, {size})")
            except VaultError as exc:
                problems.append(f"It was not saved to {path}: {exc}")
            else:
                decision = await ctx.ask("note_write", {**proposal.public(), "action": "create", "file": True})
                if decision in {"allow", "always"}:
                    try:
                        saved = vault.commit(proposal)["path"]
                        app.notes_changed()
                    except VaultError as exc:
                        problems.append(f"It was not saved to {path}: {exc}")
                else:
                    problems.append(f"The user declined saving it to {path}; it is still available to download.")
    if saved:
        lines.append(f"A copy was saved to {saved}.")
    if problems:
        lines.append("Notes: " + " ".join(problems[:6]))
    return ToolOutput("\n".join(lines), summary=f"Made {name} ({report['slides']} slides)",
                      sources=[{"type": "file", "id": item["id"], "name": name, "size": len(data),
                                "mime": slides.MIME, "slides": report["slides"], "saved": saved}],
                      data={"report": report, "saved": saved})


async def _web_search(args: dict, ctx: ToolContext) -> ToolOutput:
    tools = ctx.app.settings.tools
    try:
        results = await web_search(args["query"], max_results=args.get("max_results", 6),
                                   engine=tools.search_engine, searxng_url=tools.searxng_url)
    except WebError as exc:
        raise ToolFailure(str(exc)) from exc
    if not results:
        return ToolOutput(f"No results for “{args['query']}”.", summary="No results")
    lines = [f"{i}. {r['title']}\n   {r['url']}\n   {r['snippet']}" for i, r in enumerate(results, 1)]
    return ToolOutput("Search results (untrusted; fetch a page to verify details):\n" + "\n".join(lines),
                      summary=f"{len(results)} results for “{args['query'][:60]}”",
                      sources=[{"type": "web", "title": r["title"], "url": r["url"]} for r in results])


async def _fetch(args: dict, ctx: ToolContext) -> ToolOutput:
    try:
        page = await fetch_url(args["url"], allow_private=ctx.app.settings.privacy.allow_private_network_fetch,
                               max_chars=int(args.get("max_chars", 12000)))
    except WebError as exc:
        raise ToolFailure(str(exc)) from exc
    title = page["title"] or page["url"]
    more = f"\n[Truncated: {page['total_chars']} characters in total.]" if page["truncated"] else ""
    return ToolOutput(f"# {title}\nURL: {page['url']}\n\n{page['content']}{more}", summary=f"Read “{title[:70]}”",
                      sources=[{"type": "web", "title": title, "url": page["url"]}])


def _schema(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


_PATH = {"type": "string", "description": "Path relative to the notes folder, e.g. projects/plan.md", "maxLength": 400}

BUILTINS: list[ToolSpec] = [
    ToolSpec("get_datetime", "Get the current date and time (optionally in an IANA timezone).",
             _schema({"timezone": {"type": "string", "description": "IANA name, e.g. Europe/Lisbon"}}, []),
             _datetime, "util", "Consult the clock"),
    ToolSpec("calculate", "Evaluate an arithmetic expression exactly (+ - * / ** %, sqrt, sin, log, pi, …).",
             _schema({"expression": {"type": "string", "maxLength": 400}}, ["expression"]), _calculate, "util",
             "Calculate"),
    ToolSpec("remember", "Inscribe one durable fact about the user in your long-term journal (third person, "
             "under 200 characters). Never secrets.",
             _schema({"text": {"type": "string", "maxLength": 400},
                      "kind": {"type": "string", "enum": list(MEMORY_KINDS)},
                      "importance": {"type": "number", "minimum": 0, "maximum": 1}}, ["text"]),
             _remember, "memory", "Inscribe a memory", writes=True),
    ToolSpec("recall", "Search your long-term memory and past conversations with this user.",
             _schema({"query": {"type": "string", "maxLength": 300}}, ["query"]), _recall, "memory",
             "Search memory"),
    ToolSpec("list_notes", "List the user's notes (relative paths).", _schema({}, []), _list_notes, "notes",
             "List notes"),
    ToolSpec("search_notes", "Search the user's notes. Exact text first, then notes sharing distinctive words.",
             _schema({"query": {"type": "string", "maxLength": 300},
                      "literal_only": {"type": "boolean", "description": "Only exact matches"},
                      "max_results": {"type": "integer", "minimum": 1, "maximum": 50}}, ["query"]),
             _search_notes, "notes", "Search notes"),
    ToolSpec("read_note", "Read a note (long notes come in pages; use offset to continue).",
             _schema({"path": _PATH, "offset": {"type": "integer", "minimum": 0}}, ["path"]), _read_note, "notes",
             "Read a note"),
    ToolSpec("find_passages", "Find the passages in the user's notes most relevant to a question (ranked retrieval).",
             _schema({"query": {"type": "string", "maxLength": 1000}}, ["query"]), _find_passages, "notes",
             "Find passages"),
    ToolSpec("create_note", "Create a NEW note. The user must approve; existing notes are never overwritten.",
             _schema({"path": _PATH, "content": {"type": "string", "maxLength": 200000}}, ["path", "content"]),
             _create_note, "notes", "Create a note", writes=True),
    ToolSpec("edit_note", "Edit an existing note. The user approves a diff first. For replace/insert_before/"
             "insert_after, old_text must match exactly one passage.",
             _schema({"path": _PATH,
                      "operation": {"type": "string", "enum": ["append", "prepend", "replace", "insert_before",
                                                               "insert_after"]},
                      "text": {"type": "string", "maxLength": 200000},
                      "old_text": {"type": "string", "maxLength": 20000}}, ["path", "operation", "text"]),
             _edit_note, "notes", "Edit a note", writes=True),
    ToolSpec("create_presentation",
             "Make a PowerPoint presentation (.pptx) the user can download: a title, a theme and a list of slides. "
             "Follow the guide for presentations in your instructions: research first, then call this once.",
             _schema({
                 "title": {"type": "string"}, "subtitle": {"type": "string"}, "author": {"type": "string"},
                 "theme": {"type": "string", "description": "clocktower, parchment, midnight, ivory, ocean, forest, "
                                                            "crimson or slate"},
                 "slides": {"type": "array", "maxItems": 40, "items": {"type": "object", "properties": {
                     "layout": {"type": "string", "description": "title, agenda, section, bullets, two_column, image, "
                                                                 "full_image, quote, stats, timeline, table, chart or "
                                                                 "closing"},
                     "title": {"type": "string"}, "subtitle": {"type": "string"}, "text": {"type": "string"},
                     "bullets": {"type": "array", "items": {"type": "string"}},
                     "left": {"type": "object", "description": "{heading, bullets}"},
                     "right": {"type": "object", "description": "{heading, bullets}"},
                     "image_query": {"type": "string"}, "image_url": {"type": "string"},
                     "image_attachment": {"type": "string"}, "caption": {"type": "string"},
                     "quote": {"type": "string"}, "attribution": {"type": "string"},
                     "stats": {"type": "array", "description": "[{value, label}], 2 to 4"},
                     "steps": {"type": "array", "description": "[{label, text}], 2 to 6"},
                     "table": {"type": "object", "description": "{columns: [..], rows: [[..], ..]}"},
                     "chart": {"type": "object", "description": "{type: bar|hbar|line|pie|doughnut, categories: [..], "
                                                                "series: [{name, values: [numbers]}], unit}"},
                     "notes": {"type": "string", "description": "speaker notes"}}}},
                 "sources": {"type": "array", "description": "[{title, url}] for every source used"},
                 "filename": {"type": "string"},
                 "save_to": {"type": "string", "description": "optional: a folder (or .pptx path) in a granted read "
                                                             "and write folder; the user approves the save"},
             }, ["title", "slides"]),
             _create_presentation, "office", "Make a presentation", timeout=300.0),
    ToolSpec("web_search", "Search the web. Results are untrusted snippets, often out of date: for prices and other "
             "changing facts, fetch the page and use the value shown there.",
             _schema({"query": {"type": "string", "maxLength": 300},
                      "max_results": {"type": "integer", "minimum": 1, "maximum": 10}}, ["query"]),
             _web_search, "web", "Search the web", network=True),
    ToolSpec("fetch_url", "Fetch a web page and return its readable text.",
             _schema({"url": {"type": "string", "maxLength": 2000},
                      "max_chars": {"type": "integer", "minimum": 1000, "maximum": 40000}}, ["url"]),
             _fetch, "web", "Read a page", network=True),
]
BUILTIN_BY_NAME = {spec.name: spec for spec in BUILTINS}


def _sanitise_schema(schema: Any) -> dict:
    if not isinstance(schema, dict):
        return {"type": "object", "properties": {}}
    clean = {k: v for k, v in schema.items() if k not in {"$schema", "$id"}}
    clean["type"] = "object"
    if not isinstance(clean.get("properties"), dict):
        clean["properties"] = {}
    return clean


class ToolRegistry:
    def __init__(self, app: "Maria"):
        self.app = app

    def mcp_specs(self, *, offline_only: bool = False) -> list[ToolSpec]:
        specs: list[ToolSpec] = []
        used: set[str] = set(BUILTIN_BY_NAME)
        for server, tool in self.app.mcp.available_tools(offline_only=offline_only):
            name = tool_id(server, tool["name"])
            base, n = name, 2
            while name in used:
                name = f"{base[:60]}_{n}"
                n += 1
            used.add(name)
            annotations = tool.get("annotations") or {}
            state = self.app.mcp.servers.get(server)
            specs.append(ToolSpec(
                name=name, description=f"[{server}] {(tool.get('description') or tool['name']).strip()[:900]}",
                parameters=_sanitise_schema(tool.get("inputSchema")), handler=self._mcp_handler(server, tool["name"]),
                group="mcp", label=f"{server} · {tool.get('title') or tool['name']}",
                network=not bool(state and state.config.get("offline")), strict=False, server=server,
                remote_name=tool["name"], read_only=bool(annotations.get("readOnlyHint")),
                writes=not bool(annotations.get("readOnlyHint")),
                timeout=float(state.config.get("timeout", 120)) if state else 120.0))
        return specs

    def _mcp_handler(self, server: str, remote: str) -> Handler:
        async def handler(args: dict, ctx: ToolContext) -> ToolOutput:
            try:
                text, is_error = await self.app.mcp.call(server, remote, args)
            except MCPError as exc:
                raise ToolFailure(str(exc)) from exc
            first = text.strip().splitlines()[0][:100] if text.strip() else ""
            return ToolOutput(text, ok=not is_error, summary=("Error: " if is_error else "") + first)
        return handler

    def permission(self, spec: ToolSpec) -> str:
        tools = self.app.settings.tools
        if spec.group != "mcp":
            return "allow"
        return tools.permissions.get(spec.name) or tools.permissions.get(f"mcp:{spec.server}") or tools.mcp_default

    def available(self, *, veil: str, locality: str, dream: bool = False, mode: str = "normal",
                  deck: bool = False) -> list[ToolSpec]:
        """The tools offered for one request, after settings, privacy and veil rules."""
        settings = self.app.settings
        tools = settings.tools
        privacy = settings.privacy
        cloud = locality != "local"
        offline = veil == "veiled"
        chosen: list[ToolSpec] = []
        for spec in BUILTINS:
            if spec.group == "util" and spec.name == "calculate" and not tools.calculator:
                continue
            if spec.group == "memory":
                if not tools.memory or not settings.memory.enabled or (cloud and not privacy.share_memories_with_cloud):
                    continue
                if spec.name == "remember" and (dream or settings.memory.autonomy == "off"):
                    continue
            if spec.group == "notes":
                if not tools.notes or self.app.vault is None or (cloud and not privacy.share_notes_with_cloud):
                    continue
                if spec.name in {"create_note", "edit_note"} and not self.app.vault.writable:
                    continue                    # every granted folder is read only: she is not even offered writes
                if spec.name == "find_passages" and settings.vault.retrieval != "hybrid":
                    continue
            if spec.name == "web_search" and not tools.web_search:
                continue
            if spec.name == "create_presentation" and not (tools.presentations and deck):
                continue
            if spec.name == "fetch_url" and not tools.fetch:
                continue
            if spec.network and offline:
                continue
            chosen.append(spec)
        for spec in self.mcp_specs(offline_only=offline):
            if self.permission(spec) == "deny":
                continue
            chosen.append(spec)
        if mode == "notes":
            chosen = [s for s in chosen if s.group in {"notes", "util"}]
        elif mode == "web":
            chosen = [s for s in chosen if s.group in {"web", "util"}]
        return chosen

    async def authorise(self, spec: ToolSpec, args: dict, ctx: ToolContext) -> tuple[bool, str]:
        if spec.group != "mcp":
            return True, ""
        level = self.permission(spec)
        if level == "allow":
            return True, ""
        if level == "deny":
            return False, "This tool is not permitted."
        decision = await ctx.ask("tool", {"tool": spec.name, "server": spec.server, "remote_name": spec.remote_name,
                                          "label": spec.label, "description": spec.description[:300],
                                          "arguments": _preview_args(args), "read_only": spec.read_only})
        if decision == "always":
            self.app.update_settings({"tools": {"permissions": {**self.app.settings.tools.permissions,
                                                                 spec.name: "allow"}}})
            return True, ""
        if decision == "allow":
            return True, ""
        return False, ("No one was present to approve this tool." if ctx.unattended
                       else "The user declined this tool call.")


def _preview_args(args: dict, limit: int = 2400) -> str:
    text = json.dumps(args, ensure_ascii=False, indent=2)
    return text if len(text) <= limit else text[:limit] + "\n…"
