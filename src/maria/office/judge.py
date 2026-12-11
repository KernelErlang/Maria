"""Choosing pictures by looking at them: a vision model judges the candidates for a slide or a document section.

The judge is a vessel that can see: the one chosen in Workshop → Tools, then the Images (vision) route, then the
conversation's own vessel if it can see. Local vessels are always allowed. A cloud vessel is used only if the
conversation is unveiled or its provider already has the user's consent for this conversation, and never in a veiled
conversation. Without one, pictures are chosen as before (the first usable free picture).

The judge sees small copies of up to 4 candidates and what the slide or section is about, and answers which one fits
best, or none.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
from typing import Awaitable, Callable

from PIL import Image

from maria.agent.context import supports_vision
from maria.llm.client import ModelError
from maria.llm.think import strip_think
from maria.office.images import Picture

Judge = Callable[[str, list[Picture]], Awaitable[tuple[int | None, str]]]

PROMPT = """You choose the picture for one slide of a presentation, or one section of a document.
It is about: {context}
You will see {n} numbered candidate pictures. Judge each for:
- relevance: does it clearly show what this part is about?
- quality: sharp, well lit, well composed; no watermarks, borders, collages or large text;
- fit: would it look good shown large, and is it suitable for any audience?
Reply with JSON only: {{"choice": <the number of the best picture, or 0 if none is good enough>, "reason": "<a few words>"}}"""


def thumbnail(picture: Picture, side: int = 448) -> str:
    """A small JPEG of the picture, as a data URL (keeps the request light)."""
    with Image.open(io.BytesIO(picture.data)) as image:
        image = image.convert("RGB")
        image.thumbnail((side, side))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def parse_choice(reply: str, count: int) -> tuple[int | None, str]:
    """(index of the chosen picture, or None for none; reason). Raises ValueError if the reply says nothing usable."""
    text = strip_think(reply or "").strip()
    reason = ""
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        try:
            data = json.loads(match.group(0))
            choice = int(data.get("choice"))
            reason = str(data.get("reason") or "")[:160]
        except (ValueError, TypeError, AttributeError):
            choice = None
    else:
        choice = None
    if choice is None:
        # Prose instead of JSON: a named picture ("picture 2"), else "none", else a reply that is only a number.
        # A stray digit ("none of the 4 fits") is never taken for a choice.
        named = re.search(r"\b(?:choice|picture|number|option|image)\s*(?:is\s*)?[:#]?\s*([0-9])\b", text, re.I)
        bare = re.fullmatch(r"\W*([0-9])\W*", text)
        if named or (bare and not re.search(r"\bnone\b", text, re.I)):
            choice = int((named or bare).group(1))
        elif re.search(r"\b(?:none|no picture|neither)\b", text, re.I):
            return None, "none was good enough"
        else:
            raise ValueError("The judge's reply named no picture.")
    if choice == 0:
        return None, reason or "none was good enough"
    if not 1 <= choice <= count:
        raise ValueError(f"The judge chose picture {choice} of {count}.")
    return choice - 1, reason


def vision_vessel(app, *, conversation_id: str, veil: str, current: str = "") -> tuple[str, str]:
    """(the vessel to judge with, or ''; why none, if none). Local first in each place, consent respected."""
    router = app.router
    chosen = app.settings.tools.picture_judge
    candidates = ([chosen] if chosen else []) + list(app.settings.routes.get("vision") or []) + \
        ([current] if current else [])
    skipped = ""
    for ref in dict.fromkeys(candidates):
        try:
            provider, model = router.resolve(ref)
        except Exception:
            continue
        if not router.availability(ref)[0] or not supports_vision(model, router.model_info(ref)):
            continue
        if provider.effective_locality() != "local":
            if veil == "veiled":
                skipped = "this conversation is veiled, so a cloud vessel may not judge pictures"
                continue
            if veil != "open" and not app.has_consent(conversation_id, provider.id):
                skipped = f"{provider.name} has not been given consent in this conversation"
                continue
        return ref, ""
    return "", skipped or "no vessel that can see is set (Workshop → Tools → Vessel that judges pictures)"


def make_judge(app, ref: str, *, redact: Callable[[str], str] | None = None, timeout: float = 120.0) -> Judge:
    """A judge that asks one vision vessel. Errors are raised to the caller, which falls back to the first picture."""
    client, model, _provider = app.router.client_for(ref)
    num_ctx = app.router.num_ctx(ref)
    gate = asyncio.Semaphore(1)                    # one judgement at a time: local servers answer one by one

    async def judge(context: str, pictures: list[Picture]) -> tuple[int | None, str]:
        content: list[dict] = [{"type": "text", "text": PROMPT.format(context=context[:300], n=len(pictures))}]
        small = await asyncio.gather(*(asyncio.to_thread(thumbnail, picture) for picture in pictures))
        for number, url in enumerate(small, 1):
            content.append({"type": "text", "text": f"Picture {number}:"})
            content.append({"type": "image_url", "image_url": {"url": url}})
        async with gate:
            try:
                reply = await asyncio.wait_for(
                    client.complete(model, [{"role": "user", "content": content}], temperature=0, num_ctx=num_ctx,
                                    think=False),
                    timeout)
            except asyncio.TimeoutError as exc:
                raise ModelError("The vision vessel took too long to judge.", kind="timeout") from exc
        return parse_choice(reply, len(pictures))

    return judge
