"""The context window: what Maria holds in mind for one request.

Budget, in order of priority:

1. the system prompt (persona, situation, tools, journal entries, chapter summary)
2. tool schemas and the reserve for her answer
3. the newest message, then pinned messages, then history from newest to oldest

Whatever does not fit is left out of this request; when automatic compaction
is on, the runner condenses it into the conversation's running summary so the
thread is never silently forgotten.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import re
from typing import Callable

from maria.llm.tokens import message_tokens, messages_tokens, tools_tokens, truncate_to_tokens
from maria.memory.store import plain_text
from maria.safety import redact_secrets

_VISION = re.compile(r"llava|vision|[-_.]vl\b|vl[-_:]|qwen2\.5vl|qwen3-vl|minicpm-v|moondream|bakllava|gemma3|gemma-3|"
                     r"llama4|pixtral|gpt-4o|gpt-4\.1|gpt-5|gemini|claude|mistral-small-3\.[12]|granite3\.2-vision|"
                     r"internvl|kimi-k2\.[56]|glm-4\.[56]v", re.I)


def supports_vision(model: str, info: dict | None = None) -> bool:
    info = info or {}
    if "vision" in info:
        return bool(info["vision"])
    return bool(_VISION.search(model or ""))


@dataclass
class ContextPlan:
    messages: list[dict]
    stats: dict
    dropped: list[dict] = field(default_factory=list)


def attachment_parts(message: dict, load: Callable[[str], dict | None], *, vision: bool,
                     text_budget: int = 6000) -> list[dict]:
    """Turn a stored user message (text + attachment references) into API content parts."""
    text = plain_text(message.get("content"))
    parts: list[dict] = []
    notes: list[str] = []
    for ref in (message.get("meta") or {}).get("attachments", []):
        item = load(ref.get("id", ""))
        if item is None:
            notes.append(f"[Attachment {ref.get('name', '?')} is no longer available.]")
            continue
        if item["mime"].startswith("image/"):
            if vision:
                encoded = base64.b64encode(item["data"]).decode("ascii")
                parts.append({"type": "image_url", "image_url": {"url": f"data:{item['mime']};base64,{encoded}"}})
                notes.append(f"[Image attached: {item['name']}]")
            else:
                notes.append(f"[Image attached: {item['name']}. This model cannot see images; say so if it matters. "
                             "It can still be placed in a presentation by its name.]")
        else:
            body = item.get("text") or item["data"][:200000].decode("utf-8", "replace")
            body = truncate_to_tokens(body, text_budget)
            fence = "~~~~" if "```" in body else "```"
            notes.append(f"Attached file: {item['name']}\n{fence}\n{body}\n{fence}")
    combined = "\n\n".join([*notes, text] if notes else [text])
    if parts:
        return [{"type": "text", "text": combined}, *parts]
    return [{"type": "text", "text": combined}]


def api_message(message: dict, load: Callable[[str], dict | None], *, vision: bool, text_budget: int = 6000) -> dict:
    role = message["role"]
    if role == "user":
        parts = attachment_parts(message, load, vision=vision, text_budget=text_budget)
        if len(parts) == 1:
            return {"role": "user", "content": parts[0]["text"]}
        return {"role": "user", "content": parts}
    content = plain_text(message.get("content"))
    return {"role": "assistant", "content": content or "…"}


def history_after_summary(path: list[dict], conversation: dict) -> tuple[list[dict], str]:
    """Messages not yet covered by the conversation's running summary."""
    summary = (conversation or {}).get("summary") or ""
    upto = (conversation or {}).get("summary_upto")
    ids = [m["id"] for m in path]
    if summary and upto in ids:
        return path[ids.index(upto) + 1:], summary
    return path, ""


def build_plan(*, system: str, history: list[dict], tools: list[dict] | None, window: int, reserve: int,
               load: Callable[[str], dict | None], vision: bool, redact: bool = False) -> ContextPlan:
    """Fit ``history`` (stored messages, oldest first, newest last) into the window."""
    reserve = max(256, min(reserve, window // 3))
    available = window - reserve
    system_message = {"role": "system", "content": system}
    system_cost = message_tokens(system_message)
    tool_cost = tools_tokens(tools)
    history_budget = max(256, available - system_cost - tool_cost)
    converted: list[tuple[dict, dict, int]] = []
    text_budget = max(800, history_budget // 3)
    for stored in history:
        message = api_message(stored, load, vision=vision, text_budget=text_budget)
        if redact:
            message = redact_message(message)
        converted.append((stored, message, message_tokens(message)))
    chosen: set[int] = set()
    used = 0
    if converted:
        last = len(converted) - 1
        stored, message, cost = converted[last]
        if cost > history_budget:      # a single enormous message: keep its start
            message = dict(message)
            if isinstance(message["content"], str):
                message["content"] = truncate_to_tokens(message["content"], history_budget - 16)
            cost = message_tokens(message)
            converted[last] = (stored, message, cost)
        chosen.add(last)
        used += cost
        for index, (stored, _, cost) in enumerate(converted[:-1]):   # pinned messages stay in mind
            if stored.get("pinned") and used + cost <= history_budget:
                chosen.add(index)
                used += cost
        for index in range(last - 1, -1, -1):
            if index in chosen:
                continue
            cost = converted[index][2]
            if used + cost > history_budget:
                break
            chosen.add(index)
            used += cost
    kept = [converted[i][1] for i in sorted(chosen)]
    while kept and kept[0]["role"] == "assistant" and len(kept) > 1:   # start on a user turn
        kept.pop(0)
    dropped = [converted[i][0] for i in range(len(converted)) if i not in chosen]
    messages = [system_message, *kept]
    total = messages_tokens(messages) + tool_cost
    return ContextPlan(messages, {
        "window": window, "reserve": reserve, "system": system_cost, "tools": tool_cost,
        "history": used, "total": total, "messages": len(kept), "dropped": len(dropped),
        "pressure": round(used / history_budget, 3) if history_budget else 1.0,
        "history_budget": history_budget,
    }, dropped)


def redact_message(message: dict) -> dict:
    content = message.get("content")
    if isinstance(content, str):
        return {**message, "content": redact_secrets(content)}
    if isinstance(content, list):
        parts = [{**p, "text": redact_secrets(p["text"])} if p.get("type") == "text" else p for p in content]
        return {**message, "content": parts}
    return message


def fit_working(messages: list[dict], window: int, reserve: int) -> list[dict]:
    """During a tool loop, elide the oldest tool results if the working set outgrows the window."""
    limit = window - reserve
    if messages_tokens(messages) <= limit:
        return messages
    trimmed = [dict(m) for m in messages]
    for message in trimmed:
        if message["role"] == "tool" or (message["role"] == "user" and str(message.get("content", "")).startswith("TOOL RESULT")):
            content = str(message.get("content", ""))
            if len(content) > 300:
                message["content"] = content[:240] + "\n… [older tool output elided to fit the context window]"
                if messages_tokens(trimmed) <= limit:
                    break
    return trimmed


def result_budget_chars(window: int) -> int:
    """How much of one tool result fits comfortably: a quarter of the window, 2k-14k characters."""
    return max(2000, min(14000, int(window * 0.25 * 3.6)))
