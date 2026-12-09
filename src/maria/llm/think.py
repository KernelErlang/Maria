"""Separate a model's visible answer from inline reasoning blocks while streaming.

Reasoning models (DeepSeek R1 distills, Qwen3, many local finetunes) often emit
``<think> ... </think>`` inside the normal content. Maria shows that part in a
collapsible "musings" panel instead of mixing it into the answer.
"""

from __future__ import annotations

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
