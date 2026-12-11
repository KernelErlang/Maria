"""Separate a model's visible answer from inline reasoning blocks while streaming.

Reasoning models (DeepSeek R1 distills, Qwen3, many local finetunes) often emit
``<think> ... </think>`` inside the normal content. Maria shows that part in a
collapsible "musings" panel instead of mixing it into the answer.
"""

from __future__ import annotations

import re

# Models that think only when they choose to, and obey Qwen3's soft switch "/no_think" (the first Qwen3 releases).
# Their Instruct, Thinking, Coder and VL cousins either never think or always do, and are left alone.
CHOOSES_TO_THINK = re.compile(r"qwen3(?!.*(?:vl|thinking|instruct|coder|2507))", re.I)
# Models that reason before every answer whatever they are told: a short answer needs room for that first.
ALWAYS_THINKS = re.compile(r"deepseek-r1|r1-distill|qwq|thinking|reasoner|magistral|gpt-oss|phi-4-reasoning", re.I)
THINKING_ROOM = 2048


def quiet(model: str, messages: list[dict]) -> list[dict]:
    """The messages, asking a model that thinks by choice to answer at once (a copy; nothing stored changes).

    Background work (titles, suggestions, journal notes, summaries, judging pictures) needs no deliberation, and on a
    busy machine a model's thinking can take minutes and use up a short answer's whole allowance."""
    if not CHOOSES_TO_THINK.search(model or ""):
        return messages
    out = list(messages)
    for index in range(len(out) - 1, -1, -1):          # the most recent user message: the switch follows the latest
        message = out[index]
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            out[index] = {**message, "content": content.rstrip() + " /no_think"}
            return out
        if isinstance(content, list):
            out[index] = {**message, "content": [*content, {"type": "text", "text": "/no_think"}]}
            return out
    for index, message in enumerate(out):              # no user message: the system message
        if message.get("role") == "system" and isinstance(message.get("content"), str):
            out[index] = {**message, "content": message["content"].rstrip() + "\n/no_think"}
            return out
    return out


_OPEN = ("<think>", "<thinking>", "<reasoning>")
_CLOSE = ("</think>", "</thinking>", "</reasoning>")


class ThinkSplitter:
    """Feed streamed text; receive ``("text"|"reasoning", chunk)`` pieces."""

    def __init__(self) -> None:
        self.state = "start"   # start -> (think|text); think -> text
        self.buffer = ""

    @staticmethod
    def _partial_suffix(text: str, tags: tuple[str, ...]) -> int:
        """Length of the longest suffix of ``text`` that could begin one of ``tags``."""
        best = 0
        for tag in tags:
            for size in range(1, len(tag)):
                if text.endswith(tag[:size]):
                    best = max(best, size)
        return best

    def feed(self, chunk: str) -> list[tuple[str, str]]:
        if not chunk:
            return []
        self.buffer += chunk
        out: list[tuple[str, str]] = []
        while self.buffer:
            if self.state == "start":
                stripped = self.buffer.lstrip()
                if not stripped:
                    return out
                lowered = stripped.lower()
                tag = next((t for t in _OPEN if lowered.startswith(t)), None)
                if tag:
                    self.buffer = stripped[len(tag):]
                    self.state = "think"
                    continue
                if any(t.startswith(lowered) for t in _OPEN) and len(stripped) < 12:
                    return out          # might still become an opening tag
                self.state = "text"
                continue
            if self.state == "think":
                lowered = self.buffer.lower()
                positions = [(lowered.find(t), t) for t in _CLOSE if lowered.find(t) >= 0]
                if positions:
                    index, tag = min(positions)
                    if index:
                        out.append(("reasoning", self.buffer[:index]))
                    self.buffer = self.buffer[index + len(tag):].lstrip("\n")
                    self.state = "text"
                    continue
                keep = self._partial_suffix(lowered, _CLOSE)
                emit = self.buffer[:len(self.buffer) - keep] if keep else self.buffer
                if emit:
                    out.append(("reasoning", emit))
                self.buffer = self.buffer[len(emit):]
                return out
            # text state: drop stray closing tags, keep everything else.
            lowered = self.buffer.lower()
            positions = [(lowered.find(t), t) for t in _CLOSE if lowered.find(t) >= 0]
            if positions:
                index, tag = min(positions)
                if index:
                    out.append(("text", self.buffer[:index]))
                self.buffer = self.buffer[index + len(tag):]
                continue
            keep = self._partial_suffix(lowered, _CLOSE)
            emit = self.buffer[:len(self.buffer) - keep] if keep else self.buffer
            if emit:
                out.append(("text", emit))
            self.buffer = self.buffer[len(emit):]
            return out
        return out

    def flush(self) -> list[tuple[str, str]]:
        rest, self.buffer = self.buffer, ""
        if not rest:
            return []
        if self.state == "think":
            return [("reasoning", rest)]
        if self.state == "start" and not rest.strip():
            return []
        return [("text", rest)]


def strip_think(text: str) -> str:
    """Remove reasoning blocks from a complete (non-streamed) answer."""
    splitter = ThinkSplitter()
    pieces = splitter.feed(text or "") + splitter.flush()
    return "".join(chunk for kind, chunk in pieces if kind == "text").strip()
