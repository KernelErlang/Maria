"""Rituals: prompts Maria performs on a schedule (a morning briefing, a weekly review…).

Schedules are small strings, easy to type and to read:

* ``hourly`` · ``every@30m`` · ``every@2h`` · ``every@1d``
* ``daily@08:30`` · ``weekdays@09:00`` · ``weekly@mon@18:00``
* ``once@2026-12-24T09:00``

Rituals run unattended: anything that needs approval (note writes, "ask"
tools, cloud consent not yet given) is declined, and the result is posted to
the ritual's own conversation with a notification. The scheduler also lets
conversations that went quiet settle into memory.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import re
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from maria.core import Maria

_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_EVERY = re.compile(r"^every@(\d{1,4})([mhd])$")
_DAILY = re.compile(r"^(daily|weekdays|weekends)@([01]?\d|2[0-3]):([0-5]\d)$")
_WEEKLY = re.compile(r"^weekly@(mon|tue|wed|thu|fri|sat|sun)@([01]?\d|2[0-3]):([0-5]\d)$")
_ONCE = re.compile(r"^once@(\d{4}-\d{2}-\d{2})[t ](\d{2}):(\d{2})$")


class ScheduleError(ValueError):
    pass


def validate_schedule(schedule: str) -> str:
    text = (schedule or "").strip().lower()
    if text == "hourly" or _EVERY.match(text) or _DAILY.match(text) or _WEEKLY.match(text) or _ONCE.match(text):
        match = _EVERY.match(text)
        if match:
            minutes = int(match.group(1)) * {"m": 1, "h": 60, "d": 1440}[match.group(2)]
            if minutes < 5:
                raise ScheduleError("Rituals run at most every 5 minutes.")
        return text
    raise ScheduleError("Use hourly, every@30m, daily@08:30, weekdays@09:00, weekly@mon@18:00 or once@2026-12-24T09:00.")


def next_run(schedule: str, after: float | None = None) -> float | None:
    """The next time (epoch seconds, local time rules) strictly after ``after``; None when finished."""
    schedule = validate_schedule(schedule)
    after = after if after is not None else time.time()
    now = datetime.fromtimestamp(after).astimezone()
    if schedule == "hourly":
        return (now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).timestamp()
    match = _EVERY.match(schedule)
    if match:
        unit = {"m": 60, "h": 3600, "d": 86400}[match.group(2)]
        return after + int(match.group(1)) * unit
    match = _DAILY.match(schedule)
    if match:
        kind, hour, minute = match.group(1), int(match.group(2)), int(match.group(3))
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        for _ in range(9):
            if candidate.timestamp() > after and (kind == "daily" or (kind == "weekdays") == (candidate.weekday() < 5)):
                return candidate.timestamp()
            candidate += timedelta(days=1)
        return None
    match = _WEEKLY.match(schedule)
    if match:
        day, hour, minute = _DAYS.index(match.group(1)), int(match.group(2)), int(match.group(3))
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        candidate += timedelta(days=(day - candidate.weekday()) % 7)
        if candidate.timestamp() <= after:
            candidate += timedelta(days=7)
        return candidate.timestamp()
    match = _ONCE.match(schedule)
    if match:
        moment = datetime.strptime(f"{match.group(1)} {match.group(2)}:{match.group(3)}", "%Y-%m-%d %H:%M").astimezone()
        return moment.timestamp() if moment.timestamp() > after else None
    return None


def describe(schedule: str) -> str:
    schedule = validate_schedule(schedule)
    if schedule == "hourly":
        return "every hour"
    if match := _EVERY.match(schedule):
        unit = {"m": "minute", "h": "hour", "d": "day"}[match.group(2)]
        count = int(match.group(1))
        return f"every {count} {unit}{'s' if count != 1 else ''}"
    if match := _DAILY.match(schedule):
        when = {"daily": "every day", "weekdays": "on weekdays", "weekends": "at weekends"}[match.group(1)]
        return f"{when} at {int(match.group(2)):02d}:{match.group(3)}"
    if match := _WEEKLY.match(schedule):
        return f"every {match.group(1).capitalize()} at {int(match.group(2)):02d}:{match.group(3)}"
    if match := _ONCE.match(schedule):
        return f"once, on {match.group(1)} at {match.group(2)}:{match.group(3)}"
    return schedule


class RitualScheduler:
    def __init__(self, app: "Maria"):
        self.app = app
        self.task: asyncio.Task | None = None
        self.active: set[str] = set()
        self.interval = 30.0
        self._settled: dict[str, float] = {}

    def start(self) -> None:
        if self.task is None or self.task.done():
            self.task = asyncio.ensure_future(self._loop())

    async def stop(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):
                pass
        self.task = None

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:   # the clock keeps turning whatever happens
                self.app.bus.publish("background_error", {"error": f"Ritual scheduler: {exc}"[:300]})
            await asyncio.sleep(self.interval)

    def save(self, data: dict) -> dict:
        """Create or update a ritual, recomputing its next run."""
        title = str(data.get("title", "")).strip()
        prompt = str(data.get("prompt", "")).strip()
        if not title or not prompt:
            raise ScheduleError("A ritual needs a title and a prompt.")
        schedule = validate_schedule(data.get("schedule", "daily@09:00"))
        payload = {**data, "title": title[:120], "prompt": prompt[:8000], "schedule": schedule}
        payload["next_run"] = next_run(schedule) or 0
        return self.app.store.save_ritual(payload)

    async def tick(self, now: float | None = None) -> list[str]:
        now = now or time.time()
        started: list[str] = []
        for ritual in self.app.store.list_rituals():
            if not ritual["enabled"] or not ritual["next_run"] or ritual["next_run"] > now:
                continue
            if ritual["id"] in self.active:
                continue
            started.append(ritual["id"])
            self.app.spawn(self.perform(ritual["id"]))
        await self._settle_quiet_conversations(now)
        return started

    async def perform(self, ritual_id: str) -> dict:
        """Run a ritual now (also used by the "Run now" button)."""
        from maria.agent.runner import TurnRequest

        ritual = self.app.store.get_ritual(ritual_id)
        if ritual is None:
            raise KeyError(ritual_id)
        if ritual_id in self.active:
            return {"status": "busy"}
        self.active.add(ritual_id)
        started = time.time()
        try:
            conversation = self.app.store.get_conversation(ritual["conversation_id"] or "")
            if conversation is None:
                conversation = self.app.new_conversation(title=f"✦ {ritual['title']}", origin="ritual",
                                                         model=ritual["model"] or "")
                self.app.store.save_ritual({"id": ritual_id, "conversation_id": conversation["id"]})
            run = self.app.start_run(TurnRequest(conversation["id"], text=ritual["prompt"],
                                                 model=ritual["model"] or None, unattended=True))
            self.app.bus.publish("ritual_started", {"id": ritual_id, "title": ritual["title"], "run_id": run.id,
                                                    "conversation_id": conversation["id"]})
            await asyncio.shield(run.task)
            result = run.result or {}
            status = result.get("status", run.status)
            text = result.get("text") or result.get("error") or ""
            outcome = {"id": ritual_id, "title": ritual["title"], "status": status,
                       "conversation_id": conversation["id"], "preview": text[:280]}
        except Exception as exc:
            status = "error"
            outcome = {"id": ritual_id, "title": ritual["title"], "status": "error", "preview": str(exc)[:280]}
        finally:
            self.active.discard(ritual_id)
        following = next_run(ritual["schedule"], max(time.time(), started))
        self.app.store.save_ritual({"id": ritual_id, "last_run": started, "next_run": following or 0,
                                    "enabled": bool(ritual["enabled"] and following),
                                    "last_status": f"{status}: {outcome.get('preview', '')}"[:500]})
        self.app.bus.publish("ritual_done", outcome)
        return outcome

    async def _settle_quiet_conversations(self, now: float) -> None:
        """Reflect on conversations that went quiet for ten minutes (one per tick, oldest first)."""
        from maria.agent.runner import maybe_reflect

        settings = self.app.settings.memory
        if not (settings.enabled and settings.reflect) or settings.autonomy == "off":
            return
        for conversation in self.app.store.list_conversations(archived=None, limit=60):
            if conversation["updated"] > now - 600:
                continue
            if conversation.get("message_count", 0) - (conversation.get("reflected_count") or 0) < 2:
                continue
            if self._settled.get(conversation["id"]) == conversation["updated"]:
                continue
            if any(run.conversation_id == conversation["id"] and not run.done for run in self.app.runs.values()):
                continue
            self._settled[conversation["id"]] = conversation["updated"]
            if await maybe_reflect(self.app, conversation["id"], conversation.get("model") or None, force=True):
                return
