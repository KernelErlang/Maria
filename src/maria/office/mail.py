"""Email drafts. Maria never sends mail: she writes a draft, and the user sends it from their own mail program.

Two ways out: a `mailto:` link that opens the user's mail program with the message filled in, and an `.eml` draft file
(marked unsent, so Outlook opens it ready to send) that can also carry files she made. Addresses are checked, headers
cannot carry line breaks, and everything is bounded.
"""

from __future__ import annotations

from email import policy
from email.message import EmailMessage
from email.utils import formatdate, parseaddr
import re
from urllib.parse import quote

ADDRESS = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                     r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")
MAILTO_LIMIT = 1900         # characters in the whole link: mail programs (on Windows especially) cut longer ones


def _line(value, limit: int) -> str:
    text = value if isinstance(value, str) else ("" if value is None else str(value))
    text = re.sub(r"[\r\n\t]+", " ", text).strip()
    return text[:limit]


def _addresses(value, problems: list[str]) -> list[str]:
    items = value if isinstance(value, list) else re.split(r"[;,]", value) if isinstance(value, str) else []
    found: list[str] = []
    for item in items[:30]:
        raw = _line(item, 320)
        if not raw:
            continue
        name, address = parseaddr(raw)
        if not address or not ADDRESS.match(address):
            problems.append(f"'{raw}' is not an email address, so it was left out.")
            continue
        name = re.sub(r'["<>\\]', "", name).strip()
        entry = f'"{name}" <{address}>' if name else address
        if entry not in found:
            found.append(entry)
    return found


def normalise(raw: dict) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    problems: list[str] = []
    body = raw.get("body") if isinstance(raw.get("body"), str) else ""
    body = re.sub(r"\r\n?", "\n", body).strip()[:20000]
    return {"to": _addresses(raw.get("to"), problems), "cc": _addresses(raw.get("cc"), problems),
            "bcc": _addresses(raw.get("bcc"), problems), "subject": _line(raw.get("subject"), 200),
            "body": body, "attach": [_line(a, 200) for a in (raw.get("attach") or []) if _line(a, 200)][:6]
            if isinstance(raw.get("attach"), list) else [], "problems": problems}


def build_eml(draft: dict, attachments: list[tuple[str, str, bytes]] | None = None) -> bytes:
    message = EmailMessage()
    if draft["to"]:
        message["To"] = ", ".join(draft["to"])
    if draft["cc"]:
        message["Cc"] = ", ".join(draft["cc"])
    if draft["bcc"]:
        message["Bcc"] = ", ".join(draft["bcc"])
    message["Subject"] = draft["subject"]
    message["Date"] = formatdate(localtime=True)
    message["X-Unsent"] = "1"                      # Outlook opens this as a draft, ready to send
    message.set_content(draft["body"] or "")
    for name, mime, data in attachments or []:
        main, _, sub = (mime or "application/octet-stream").partition("/")
        message.add_attachment(data, maintype=main or "application", subtype=sub or "octet-stream", filename=name)
    return message.as_bytes(policy=policy.SMTP)


def mailto(draft: dict) -> tuple[str, bool]:
    """A mailto: link, and whether the body had to be shortened to fit one.

    The limit counts the link as sent, after encoding: a letter outside ASCII takes up to 12 characters there."""
    head = "mailto:" + quote(",".join(parseaddr(a)[1] for a in draft["to"]), safe="@,") + "?" + \
        f"subject={quote(draft['subject'])}"
    for field in ("cc", "bcc"):
        if draft[field]:
            head += f"&{field}=" + quote(",".join(parseaddr(a)[1] for a in draft[field]), safe="@,")
    body = draft["body"]
    room = MAILTO_LIMIT - len(head) - len("&body=")
    if len(quote(body)) <= room:
        return f"{head}&body={quote(body)}", False
    note = "\n\n[…the rest is in the draft file]"
    keep, low, high = "", 0, len(body)
    while low <= high:                                # the longest start of the body that still fits
        middle = (low + high) // 2
        if len(quote(body[:middle].rstrip() + note)) <= room:
            keep, low = body[:middle].rstrip() + note, middle + 1
        else:
            high = middle - 1
    return f"{head}&body={quote(keep)}", True
