"""Cheap, dependency-free token estimates for context budgeting.

Exact counts depend on each model's tokenizer; Maria only needs a stable,
slightly conservative estimate to decide what fits in the context window.
"""

from __future__ import annotations

import json
import math

IMAGE_TOKENS = 800
MESSAGE_OVERHEAD = 4


def estimate_tokens(text: str | None) -> int:
    if not text:
        return 0
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    other = len(text) - ascii_chars
    # ~4 chars/token for English prose and code, ~1.5 for CJK/other scripts.
    return int(math.ceil(ascii_chars / 3.8 + other / 1.5))


def content_tokens(content) -> int:
    if content is None:
        return 0
    if isinstance(content, str):
        return estimate_tokens(content)
    total = 0
    if isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                total += estimate_tokens(part.get("text", ""))
            elif part.get("type") in {"image_url", "image"}:
                total += IMAGE_TOKENS
    return total


def message_tokens(message: dict) -> int:
    total = MESSAGE_OVERHEAD + content_tokens(message.get("content"))
    for call in message.get("tool_calls") or []:
        function = call.get("function", {}) if isinstance(call, dict) else {}
        total += estimate_tokens(function.get("name", "")) + estimate_tokens(str(function.get("arguments", "")))
    return total


def messages_tokens(messages: list[dict]) -> int:
    return sum(message_tokens(m) for m in messages) + 3


def tools_tokens(tools: list[dict] | None) -> int:
    if not tools:
        return 0
    return estimate_tokens(json.dumps(tools, ensure_ascii=False, separators=(",", ":")))


def truncate_to_tokens(text: str, budget: int) -> str:
    """Trim ``text`` so its estimate fits ``budget`` tokens (keeps the start)."""
    if estimate_tokens(text) <= budget:
        return text
    budget = max(0, budget - 1)  # room for the ellipsis
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if estimate_tokens(text[:mid]) <= budget:
            low = mid
        else:
            high = mid - 1
    return text[:low].rstrip() + "…"
