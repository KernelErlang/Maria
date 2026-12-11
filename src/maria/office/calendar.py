"""Calendar events as .ics files (RFC 5545), which Outlook, Google Calendar and Apple Calendar all open.

Times without a zone are taken as this computer's local time and written in UTC. A date alone makes an all-day event.
Text is escaped and long lines folded as the standard requires; reminders and simple repeats are supported.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re
import uuid

YEARS = (1971, 2199)        # local-time conversion fails outside these on some systems; no calendar needs more
FREQUENCIES = {"daily": "DAILY", "weekly": "WEEKLY", "monthly": "MONTHLY", "yearly": "YEARLY"}


class EventError(ValueError):
    """The event could not be understood (no usable start time)."""


def _s(value, limit: int) -> str:
    text = value if isinstance(value, str) else ("" if value is None else str(value))
    return text.strip()[:limit]


def _when(value) -> datetime | date | None:
    text = _s(value, 40)
    if not text:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            day = date.fromisoformat(text)
            return day if YEARS[0] <= day.year <= YEARS[1] else None
        moment = datetime.fromisoformat(text.replace("Z", "+00:00").replace(" ", "T", 1))
        if not YEARS[0] <= moment.year <= YEARS[1]:
            return None
        return moment if moment.tzinfo else moment.astimezone()    # naive: this computer's local time
    except (ValueError, OverflowError, OSError):                   # OSError: Windows refuses some local times
        return None


def normalise(raw: dict) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    start = _when(raw.get("start"))
    if start is None:
        raise EventError("The event needs a start between 1971 and 2199, such as 2026-12-12T15:00, or 2026-12-12 "
                         "for a whole day.")
    all_day = bool(raw.get("all_day")) or not isinstance(start, datetime)
    end = _when(raw.get("end"))
    if all_day:
        first = start.date() if isinstance(start, datetime) else start
        last = (end.date() if isinstance(end, datetime) else end) if end else first
        start, end = first, max(last, first) + timedelta(days=1)          # all-day ends are exclusive
    else:
        if not isinstance(end, datetime) or end <= start:
            minutes = raw.get("duration_minutes")
            minutes = int(minutes) if isinstance(minutes, (int, float)) and 0 < minutes <= 60 * 24 * 14 else 60
            end = start + timedelta(minutes=minutes)
    reminders = sorted({int(m) for m in (raw.get("reminders_minutes") or []) if isinstance(m, (int, float))
                        and 0 <= m <= 60 * 24 * 28})[:4]
    repeat = str(raw.get("repeat") or "").lower()
    count = raw.get("repeat_count")
    return {"title": _s(raw.get("title"), 200) or "Event", "start": start, "end": end, "all_day": all_day,
            "location": _s(raw.get("location"), 300), "description": _s(raw.get("description"), 4000),
            "reminders": reminders, "repeat": FREQUENCIES.get(repeat, ""),
            "repeat_count": int(count) if isinstance(count, (int, float)) and 1 <= count <= 500 else 0}


def _escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n"))


def _fold(line: str) -> str:
    """Lines longer than 75 octets continue on the next line, which starts with a space."""
    data = line.encode("utf-8")
    if len(data) <= 75:
        return line
    pieces, current = [], b""
    for char in line:
        encoded = char.encode("utf-8")
        if len(current) + len(encoded) > (75 if not pieces else 74):
            pieces.append(current.decode("utf-8"))
            current = b""
        current += encoded
    pieces.append(current.decode("utf-8"))
    return "\r\n ".join(pieces)


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def build_ics(event: dict) -> bytes:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Maria//Maria//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "BEGIN:VEVENT", f"UID:{uuid.uuid4()}@maria.local",
             f"DTSTAMP:{_stamp(datetime.now(timezone.utc))}"]
    if event["all_day"]:
        lines += [f"DTSTART;VALUE=DATE:{event['start'].strftime('%Y%m%d')}",
                  f"DTEND;VALUE=DATE:{event['end'].strftime('%Y%m%d')}"]
    else:
        lines += [f"DTSTART:{_stamp(event['start'])}", f"DTEND:{_stamp(event['end'])}"]
    lines.append(f"SUMMARY:{_escape(event['title'])}")
    if event["location"]:
        lines.append(f"LOCATION:{_escape(event['location'])}")
    if event["description"]:
        lines.append(f"DESCRIPTION:{_escape(event['description'])}")
    if event["repeat"]:
        lines.append(f"RRULE:FREQ={event['repeat']}" + (f";COUNT={event['repeat_count']}"
                                                         if event["repeat_count"] else ""))
    for minutes in event["reminders"]:
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_escape(event['title'])}",
                  f"TRIGGER:-PT{minutes}M", "END:VALARM"]
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return ("\r\n".join(_fold(line) for line in lines) + "\r\n").encode("utf-8")


def _repeats(event: dict) -> str:
    if not event["repeat"]:
        return ""
    every = {"DAILY": "day", "WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}.get(event["repeat"], "time")
    count = event["repeat_count"]
    return f", every {every}" + (f", {count} times" if count else "")


def describe(event: dict) -> str:
    """A short human description: 'Fri 12 Dec 2026, 15:00 to 16:00'."""
    if event["all_day"]:
        last = event["end"] - timedelta(days=1)
        first = event["start"].strftime("%a %d %b %Y")
        text = first + ("" if last == event["start"] else f" to {last.strftime('%a %d %b %Y')}") + " (all day)"
    else:
        start, end = event["start"].astimezone(), event["end"].astimezone()
        same_day = start.date() == end.date()
        text = (start.strftime("%a %d %b %Y, %H:%M") + " to "
                + (end.strftime("%H:%M") if same_day else end.strftime("%a %d %b %Y, %H:%M")))
    return text + _repeats(event)
