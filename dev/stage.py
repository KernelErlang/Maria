"""A staging Maria whose models are scripts, for trying the interface in a browser without any real model.

    .venv/bin/python dev/stage.py /tmp/maria-stage 7790
    open http://127.0.0.1:7790/?token=ssss...  (the token is printed on start)

Try: "calc", "inscribe", "write a note", "edit the garden", "passages", "slow", or the Divide mode (/divide).
Everything lives under the folder you pass; delete it afterwards. Nothing here is used by Maria itself.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

import uvicorn

from maria.config import ProviderSettings
from maria.core import Maria
from maria.llm.client import BaseClient
from maria.paths import Paths
from maria.server.app import create_app

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/maria-stage")
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 7790
TOKEN = "s" * 43
if len(sys.argv) > 3:   # a fixed hour for her greeting (for repeatable screenshots)
    from datetime import datetime as _dt
    import maria.persona as _persona
    _fixed = _dt.fromisoformat(sys.argv[3])

    class _Fixed(_dt):
        @classmethod
        def now(cls, tz=None):
            return _fixed if tz is None else _fixed.astimezone(tz)

    _persona.datetime = _Fixed

notes = ROOT / "notes"
notes.mkdir(parents=True, exist_ok=True)
(notes / "Hunting.md").write_text("# The Hunt\n\nThe night of the hunt begins at dusk.\nBlood moon nights are the "
                                  "most dangerous.\n\n## Tools\n\nA saw cleaver and a pistol.\n", encoding="utf-8")
(notes / "Garden.md").write_text("# Garden\n\nThe roses need water every morning.\nThe moonflowers bloom only at "
                                 "night.\n", encoding="utf-8")
lore = ROOT / "Lore"                    # granted read only: she may read and quote it, never change it
lore.mkdir(parents=True, exist_ok=True)
(lore / "The Clocktower.md").write_text("# The Clocktower\n\nIts great clock has kept the hour since the first "
                                        "hunt.\n", encoding="utf-8")

MARKDOWN = """Of course. A small demonstration of what I can write:

| Hour | Task |
|------|------|
| Dusk | Light the lamps |
| Midnight | **Wind the clock** |

```python
def toll(hour: int) -> str:
    return "dong " * (hour % 12 or 12)
```

> The night is long, but the clock keeps its count.

- [x] Oil the gears
- [ ] Mend the bell rope"""

PLAN = {"divide": True, "subtasks": [
    {"id": "t1", "title": "Check the pricing formula", "complexity": 5, "importance": 5, "depends_on": [],
     "instructions": "Prove that p = c * 1.6 + 0.4 keeps a margin above 35% for every cost c over 2."},
    {"id": "t2", "title": "Name the shop", "complexity": 1, "importance": 3, "depends_on": [],
     "instructions": "List five names for a small bakery."},
    {"id": "t3", "title": "Write the welcome sign", "complexity": 2, "importance": 2, "depends_on": ["t2"],
     "instructions": "Write a short welcome sign using the best of the names."},
    {"id": "t4", "title": "Draft the baking schedule", "complexity": 3, "importance": 4, "depends_on": [],
     "instructions": "Draft a weekly baking schedule for two people."},
]}
PARTS = {
    "Check the pricing formula": "Margin is (p - c) / p = (0.6c + 0.4) / (1.6c + 0.4). It falls as c grows and tends "
                                 "to 0.6 / 1.6 = 37.5%, so it stays above 35% for every c > 2 (at c = 2 it is 44.4%).",
    "Name the shop": "1. The Moonlit Loaf\n2. Ember & Crumb\n3. The Hunter's Rest Bakery\n4. Lantern Rye\n5. Dawn Oven",
    "Write the welcome sign": "Welcome to **The Moonlit Loaf**. Bread at dawn, sweetness by lamplight.",
    "Draft the baking schedule": "| Day | Baker A | Baker B |\n|---|---|---|\n| Mon–Fri | Bread 4–8 am | Pastry 6–10 am |\n"
                                 "| Sat | Bread and rolls | Cakes to order |\n| Sun | Rest | Rest |",
}
ASSEMBLED = """Your bakery's plan, hunter, set in order.

**Pricing.** The margin is (0.6c + 0.4) / (1.6c + 0.4). It shrinks as cost rises but never below 37.5%, so it stays above 35% for every cost over 2.

**Names.** The Moonlit Loaf, Ember & Crumb, The Hunter's Rest Bakery, Lantern Rye, Dawn Oven.

**Welcome sign.** *Welcome to The Moonlit Loaf. Bread at dawn, sweetness by lamplight.*

**Schedule.**

| Day | Baker A | Baker B |
|---|---|---|
| Mon–Fri | Bread 4–8 am | Pastry 6–10 am |
| Sat | Bread and rolls | Cakes to order |
| Sun | Rest | Rest |"""


def _text(message) -> str:
    content = message.get("content")
    return content if isinstance(content, str) else " ".join(p.get("text", "") for p in content if isinstance(p, dict))


class Scenario(BaseClient):
    kind = "scripted"

    async def stream(self, model, messages, *, tools=None, temperature=None, max_tokens=None, num_ctx=None):
        system = messages[0]["content"] if messages and messages[0]["role"] == "system" else ""
        system = system if isinstance(system, str) else ""
        chores = {"Give this conversation a short": "A Test by Moonlight",
                  "Suggest exactly three": '["Show me another table?", "What hour is it?", "Read my garden note?"]',
                  "You keep the long-term memory journal": '{"episode": "They tested Maria\'s tools.", "operations": []}',
                  "Condense the earlier part": "- Earlier, they spoke of clocks."}
        for marker, reply in chores.items():
            if system.startswith(marker):
                yield {"type": "text", "text": reply}
                yield {"type": "done", "finish_reason": "stop"}
                return
        if system.startswith("You plan work for Maria's helpers"):
            await asyncio.sleep(1.2)
            yield {"type": "text", "text": json.dumps(PLAN)}
            yield {"type": "done", "finish_reason": "stop"}
            return
        if system.startswith("You are one of Maria's helpers"):
            asked = _text(messages[-1])
            title = next((t for t in PARTS if t in asked), None)
            await asyncio.sleep(2.5 if title == "Check the pricing formula" else 1.5)
            yield {"type": "text", "text": PARTS.get(title, "Done.")}
            yield {"type": "done", "finish_reason": "stop"}
            return
        last = messages[-1]
        if last["role"] == "tool":
            yield {"type": "text", "text": f"It is done. The tool answered: {str(last.get('content'))[:160]}"}
            yield {"type": "done", "finish_reason": "stop"}
            return
        low = _text(last).lower()

        def call(name, args):
            return {"type": "tool_calls", "calls": [{"id": "c1", "name": name, "arguments": json.dumps(args)}]}

        if "## Your helpers' work on this request" in system:
            for chunk in [ASSEMBLED[i:i + 48] for i in range(0, len(ASSEMBLED), 48)]:
                await asyncio.sleep(0.03)
                yield {"type": "text", "text": chunk}
        elif "presentation" in low and not any(m.get("role") == "tool" for m in messages[-1:]):
            yield {"type": "reasoning", "text": "A short deck: a title, the points, a few numbers, a timeline."}
            yield call("create_presentation", {
                "title": "The Night Watch", "subtitle": "Keeping the clocktower's hours", "theme": "clocktower",
                "slides": [{"layout": "title"},
                           {"layout": "bullets", "title": "The duties", "bullets": ["Wind the clock at midnight",
                            "Oil the gears weekly", "Mend the bell rope"], "notes": "Begin with the midnight bell."},
                           {"layout": "stats", "title": "In numbers", "stats": [{"value": "12", "label": "bells a night"},
                            {"value": "3", "label": "keepers"}]},
                           {"layout": "timeline", "title": "A night", "steps": [{"label": "Dusk", "text": "Light the lamps"},
                            {"label": "Midnight", "text": "Wind the clock"}, {"label": "Dawn", "text": "Rest"}]},
                           {"layout": "closing", "title": "Good night"}],
                "sources": [{"title": "The keepers' book", "url": "https://en.wikipedia.org/wiki/Clock_tower"}]})
        elif "quiz" in low:
            yield call("create_quiz", {
                "title": "The Clocktower", "description": "Three questions on the night watch.",
                "questions": [{"type": "single", "question": "When is the clock wound?",
                               "options": ["At dawn", "At midnight", "At noon"], "answer": 2,
                               "explanation": "Always at the midnight bell."},
                              {"type": "truefalse", "question": "The bell rope is mended monthly.", "answer": False,
                               "explanation": "It is mended when it frays."},
                              {"type": "multiple", "question": "Which are a keeper's duties?",
                               "options": ["Oil the gears", "Wind the clock", "Sell tickets"], "answer": [1, 2]}]})
        elif "email" in low:
            yield call("draft_email", {"to": ["Ada <ada@example.org>"], "cc": ["keepers@example.org"],
                                       "subject": "The midnight watch on Friday",
                                       "body": "Dear Ada,\n\nCould you take the midnight watch on Friday? "
                                               "The gears were oiled on Tuesday.\n\nWith thanks,\nMaria"})
        elif "calendar" in low:
            yield call("create_event", {"title": "Wind the great clock", "start": "2026-12-12T23:45",
                                        "duration_minutes": 30, "location": "Astral Clocktower",
                                        "reminders_minutes": [30], "repeat": "weekly", "repeat_count": 4})
        elif "report" in low:
            yield call("create_document", {
                "title": "The Night Watch", "subtitle": "A short report", "theme": "ivory",
                "sections": [{"heading": "Duties", "paragraphs": ["The keepers wind the clock at **midnight**."],
                              "numbered": ["Wind the clock", "Oil the gears"]},
                             {"heading": "Hours", "table": {"columns": ["Keeper", "Hours"],
                                                            "rows": [["Ada", "6"], ["Lisbon watch", "4"]]}}]})
        elif "budget" in low:
            yield call("create_spreadsheet", {
                "title": "Tower budget", "theme": "ivory",
                "sheets": [{"name": "Costs", "columns": ["Item", "January", "February"],
                            "rows": [["Oil", "$12.50", "$14.00"], ["Rope", 30, 0], ["Candles", "1,200", "1,150"]],
                            "totals": True, "chart": {"type": "bar", "title": "Costs by month"}}]})
        elif "calc" in low:
            yield {"type": "reasoning", "text": "They want arithmetic. The calculator is surer than my memory."}
            yield call("calculate", {"expression": "12 * 7 + 3"})
        elif "inscribe" in low:
            yield call("remember", {"text": "The user winds the clock at midnight.", "kind": "fact"})
        elif "write a note" in low:
            yield call("create_note", {"path": "Notes/Clock.md", "content": "# The Clock\n\nWind it at midnight.\n"})
        elif "edit the garden" in low:
            yield call("edit_note", {"path": "Notes/Garden.md", "operation": "append", "text": "\nThe lilies prefer shade."})
        elif "passages" in low:
            yield call("search_notes", {"query": "blood moon"})
        elif "slow" in low:
            for word in ("The ", "bells ", "toll ", "slowly ", "tonight, ") * 40:
                await asyncio.sleep(0.15)
                yield {"type": "text", "text": word}
        else:
            yield {"type": "reasoning", "text": "A plain request. I shall answer with a table, code and a list."}
            for chunk in [MARKDOWN[i:i + 40] for i in range(0, len(MARKDOWN), 40)]:
                yield {"type": "text", "text": chunk}
        yield {"type": "done", "finish_reason": "stop"}


if os.environ.get("MARIA_STAGE_MANY"):     # cloud keys and hundreds of models, for checking long lists
    os.environ.setdefault("OPENROUTER_API_KEY", "sk-or-stage-not-a-real-key")
    os.environ.setdefault("GROQ_API_KEY", "gsk-stage-not-a-real-key")
if os.environ.get("MARIA_STAGE_LAN"):      # a stand-in home-network address for phone access, e.g. 127.0.0.2
    import maria.server.phone as _phone
    _phone.lan_addresses = lambda: [os.environ["MARIA_STAGE_LAN"]]
if os.environ.get("MARIA_STAGE_SLOW_DOCTOR"):   # an examination as slow as one probing absent model servers
    import maria.doctor as _doctor
    _diagnose = _doctor.diagnose

    async def _slow_diagnose(*args, **kwargs):
        await asyncio.sleep(float(os.environ["MARIA_STAGE_SLOW_DOCTOR"]))
        return await _diagnose(*args, **kwargs)
    _doctor.diagnose = _slow_diagnose
maria = Maria(Paths.resolve(home=ROOT / "home"))
if os.environ.get("MARIA_STAGE_MANY"):
    vendors = ["meta-llama", "qwen", "google", "mistralai", "deepseek", "microsoft", "nvidia", "z-ai", "moonshotai"]
    for provider in maria.settings.providers:
        if provider.id in {"openrouter", "groq"}:
            count = 320 if provider.id == "openrouter" else 40
            provider.models = [f"{vendors[i % len(vendors)]}/stage-model-{i:03d}" + (":free" if provider.id == "openrouter"
                               else "") for i in range(count)]
            provider.model_info = {m: {"context": 32768 * (1 + i % 4)} for i, m in enumerate(provider.models)}
            provider.discovered_at = 1.0
            provider.enabled = True
maria.settings.providers.append(ProviderSettings(id="local", name="Scripted", kind="openai",
                                                 base_url="http://127.0.0.1:9/v1", locality="local", custom=True,
                                                 models=["maria-scripted", "maria-small"]))
maria.settings.providers.append(ProviderSettings(id="forge", name="Scripted Forge", kind="openai",
                                                 base_url="https://forge.invalid/v1", locality="cloud", custom=True,
                                                 models=["forge-large"]))
maria.update_settings({"active_model": "local/maria-scripted", "onboarded": True, "user_name": "Ada",
                       "memory": {"autonomy": "ask"},
                       "vault": {"folders": [{"path": str(notes), "access": "write", "label": "Notes"},
                                             {"path": str(lore), "access": "read"}]},
                       "privacy": {"default_veil": "open"},
                       "divide": {"strong": ["forge/forge-large"], "standard": ["local/maria-scripted"],
                                  "light": ["local/maria-small"]}})
real = maria.router.client
scenario = Scenario()
maria.router.client = lambda provider: scenario if provider.id in {"local", "forge"} else real(provider)
print(f"Staging Maria: http://127.0.0.1:{PORT}/?token={TOKEN}", flush=True)
uvicorn.run(create_app(maria, token=TOKEN, port=PORT, hosts={f"127.0.0.1:{PORT}", f"localhost:{PORT}"}),
            host="127.0.0.1", port=PORT, log_level="warning")
