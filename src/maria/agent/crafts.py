"""What Maria makes for the user: presentations, documents, spreadsheets, quizzes, email drafts and calendar events.

Every tool here follows the same rules:
* it is offered only when the recent conversation is about it (see TOPICS), so ordinary chats stay quick;
* the file is kept like an attachment and offered as a card under her answer; it is never written anywhere else
  unless the user asks, and then only into a folder granted read and write, as a new file, after approval;
* pictures from the web obey the veil and the same guard as her web reading, and a vision vessel may judge them;
* nothing is sent anywhere: an email is a draft the user sends from their own mail program.
"""

from __future__ import annotations

import asyncio
import re

from maria.agent.toolkit import ToolContext, ToolFailure, ToolOutput, ToolSpec, _schema
from maria.office import DOCX_MIME, XLSX_MIME
from maria.vault.vault import VaultError

# -- when each is offered --------------------------------------------------------------------------------------------
TOPICS: dict[str, re.Pattern] = {
    "create_presentation": re.compile(r"\b(pptx?|power ?points?|presentations?|slides?|slide ?decks?|decks?|keynotes?)\b",
                                      re.I),
    "create_document": re.compile(r"\b(docx?|word (?:docs?|documents?|files?)|documents?|reports?|essays?|letters?|"
                                  r"write-?ups?|handouts?|memos?|white ?papers?|articles?|briefs?|cover letters?)\b",
                                  re.I),
    "create_spreadsheet": re.compile(r"\b(xlsx|excel|spreadsheets?|workbooks?|csv|budgets?|trackers?|ledgers?|"
                                     r"timesheets?)\b", re.I),
    "create_quiz": re.compile(r"\b(quiz(?:zes)?|test me|flash ?cards?|exams?|practice questions|mcqs?|"
                              r"questionnaires?|trivia)\b", re.I),
    "draft_email": re.compile(r"\b(e-?mails?|mails?|inbox|reply to|write to|message to)\b", re.I),
    "create_event": re.compile(r"\b(calendars?|events?|meetings?|appointments?|ics|reminders?|remind me|"
                               r"schedule (?:a|an|the|my))\b", re.I),
}
SETTING = {"create_presentation": "presentations", "create_document": "documents",
           "create_spreadsheet": "spreadsheets", "create_quiz": "quizzes", "draft_email": "email_drafts",
           "create_event": "calendar_events"}


def topics_in(texts: list[str]) -> set[str]:
    return {name for name, pattern in TOPICS.items() if any(pattern.search(t or "") for t in texts)}


# -- shared: what is in the conversation, pictures, delivery ------------------------------------------------------------
def _conversation_files(ctx: ToolContext, wanted: list[str], *, images_only: bool = False) -> dict[str, dict]:
    """The files in this conversation called by the wanted names (what the user attached, and what she made, this turn
    included), by name. Only those are read from the store: a long conversation may hold many large files."""
    wanted_names = {name.strip().casefold() for name in wanted if name and name.strip()}
    if not wanted_names:
        return {}
    store = ctx.app.store_for(ctx.conversation_id)
    refs: list[dict] = []
    try:
        for message in store.active_path(ctx.conversation_id):
            meta = message.get("meta") or {}
            refs += [r for r in (meta.get("attachments") or []) if isinstance(r, dict)]
            refs += [r for r in (meta.get("sources") or []) if isinstance(r, dict) and r.get("type") == "file"]
    except Exception:
        pass
    refs += list(ctx.made)
    chosen: dict[str, str] = {}                       # name -> id; the latest file of a name wins
    for ref in refs:
        name = str(ref.get("name") or "")
        if name.casefold() in wanted_names and ref.get("id") and \
                (not images_only or str(ref.get("mime", "")).startswith("image/")):
            chosen[name] = str(ref["id"])
    found: dict[str, dict] = {}
    for name, attachment_id in chosen.items():
        item = store.get_attachment(attachment_id)
        if item:
            found[item["name"]] = item
    return found


async def _pictures(ctx: ToolContext, requests: dict[int, dict]) -> tuple[dict, list[str], list[str]]:
    """(pictures by index, notes for the model, problems). Judged by a vision vessel when one may be used."""
    from maria.office.images import PictureFinder
    from maria.office.judge import make_judge, vision_vessel

    if not requests:
        return {}, [], []
    app = ctx.app
    tools = app.settings.tools
    allow_net = ctx.veil != "veiled" and (tools.web_search or tools.fetch)
    judge, notes = None, []
    wants_search = any(r.get("query") for r in requests.values())
    if wants_search and allow_net and tools.judge_pictures:
        ref, why = vision_vessel(app, conversation_id=ctx.conversation_id, veil=ctx.veil, current=ctx.model)
        if ref:
            judge = make_judge(app, ref)
            notes.append(f"Pictures were chosen by looking at them, with {ref}.")
        else:
            notes.append(f"Pictures were not judged by sight: {why}.")
    named = [str(r.get("attachment") or "") for r in requests.values()]
    async with PictureFinder(allow_net=allow_net, allow_private=app.settings.privacy.allow_private_network_fetch,
                             attachments=_conversation_files(ctx, named, images_only=True), judge=judge) as finder:
        pictures = await finder.find_all(requests)
    if finder.judgements:
        notes.append("Judgements: " + " ".join(finder.judgements[:8]))
    return pictures, notes, list(finder.problems)


def _size(n: int) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, n // 1024)} KB"


async def _deliver(ctx: ToolContext, *, name: str, mime: str, data: bytes, preview: str, save_to: str,
                   description: str, kind: str, detail: str, extra: dict | None = None) -> tuple[list[str], dict, list[str]]:
    """Keep the file for download, and save a copy into a granted folder if asked (with approval)."""
    app = ctx.app
    item = await asyncio.to_thread(app.store_for(ctx.conversation_id).add_attachment, name, mime, data, preview[:4000])
    lines = [f"Made '{name}' ({detail}, {_size(len(data))}). The user can download it from the card under your "
             "answer; do not write a link to it yourself."]
    problems: list[str] = []
    saved = ""
    save_to = (save_to or "").strip().replace("\\", "/")
    if save_to:
        vault = app.vault
        suffix = "." + name.rsplit(".", 1)[-1].lower()
        path = save_to if save_to.lower().endswith(suffix) else f"{save_to.rstrip('/')}/{name}"
        if vault is None:
            problems.append("It was not saved to a folder: no folder is granted.")
        else:
            try:
                proposal = vault.propose_file(path, data, f"{description} ({_size(len(data))})")
            except VaultError as exc:
                problems.append(f"It was not saved to {path}: {exc}")
            else:
                decision = await ctx.ask("note_write", {**proposal.public(), "action": "create", "file": True})
                if decision in {"allow", "always"}:
                    try:
                        saved = vault.commit(proposal)["path"]
                        app.notes_changed()
                        lines.append(f"A copy was saved to {saved}.")
                    except VaultError as exc:
                        problems.append(f"It was not saved to {path}: {exc}")
                else:
                    problems.append(f"The user declined saving it to {path}; it is still available to download.")
    source = {"type": "file", "id": item["id"], "name": name, "size": len(data), "mime": mime, "kind": kind,
              "detail": detail, "saved": saved, **(extra or {})}
    ctx.made.append({"id": item["id"], "name": name, "mime": mime})
    return lines, source, problems


def _placeholders(made: dict) -> list[str]:
    count = made.get("dropped_sources") or 0
    return [f"{count} source(s) with a placeholder address (such as example.com) were left out: cite only pages you "
            "actually read, with their real addresses."] if count else []


def _finish(lines: list[str], source: dict, notes: list[str], problems: list[str], summary: str) -> ToolOutput:
    if notes:
        lines += notes
    if problems:
        lines.append("Notes: " + " ".join(problems[:8]))
    return ToolOutput("\n".join(lines), summary=summary, sources=[source])


# -- presentations ---------------------------------------------------------------------------------------------------
async def _create_presentation(args: dict, ctx: ToolContext) -> ToolOutput:
    from maria.office import slides
    deck = slides.normalise(args)
    pictures, notes, problems = await _pictures(ctx, slides.picture_requests(deck))
    try:
        data, report = await asyncio.to_thread(slides.build, deck, pictures)
    except Exception as exc:
        raise ToolFailure(f"The presentation could not be drawn ({exc.__class__.__name__}: {exc}).") from exc
    name = slides.safe_filename(str(args.get("filename") or deck["title"]))
    detail = f"{report['slides']} slides, theme '{report['theme']}'" + _pictures_note(report["pictures"])
    outline = "\n".join(f"{i + 1}. {s['title'] or s['layout']}" for i, s in enumerate(deck["slides"]))
    lines, source, more = await _deliver(ctx, name=name, mime=slides.MIME, data=data, preview=outline,
                                         save_to=str(args.get("save_to") or ""), kind="presentation", detail=detail,
                                         description=f"A PowerPoint presentation: {deck['title']}",
                                         extra={"slides": report["slides"]})
    return _finish(lines, source, notes, _placeholders(deck) + problems + more,
                   f"Made {name} ({report['slides']} slides)")


# -- documents ---------------------------------------------------------------------------------------------------------
async def _create_document(args: dict, ctx: ToolContext) -> ToolOutput:
    from maria.office import document, slides
    doc = document.normalise(args)
    if not doc["sections"]:
        raise ToolFailure("A document needs at least one section with a heading or some text.")
    pictures, notes, problems = await _pictures(ctx, document.picture_requests(doc))
    try:
        data, report = await asyncio.to_thread(document.build, doc, pictures)
    except Exception as exc:
        raise ToolFailure(f"The document could not be written ({exc.__class__.__name__}: {exc}).") from exc
    name = slides.safe_filename(str(args.get("filename") or doc["title"]))[:-5] + ".docx"
    detail = f"{report['sections']} sections, about {report['words']} words" + _pictures_note(report["pictures"])
    outline = "\n".join(s["heading"] for s in doc["sections"] if s["heading"])
    lines, source, more = await _deliver(ctx, name=name, mime=DOCX_MIME, data=data, preview=outline,
                                         save_to=str(args.get("save_to") or ""), kind="document", detail=detail,
                                         description=f"A Word document: {doc['title']}")
    return _finish(lines, source, notes, _placeholders(doc) + problems + more, f"Made {name}")


# -- spreadsheets ------------------------------------------------------------------------------------------------------
async def _create_spreadsheet(args: dict, ctx: ToolContext) -> ToolOutput:
    from maria.office import sheet, slides
    book = sheet.normalise(args)
    if not book["sheets"]:
        raise ToolFailure("A spreadsheet needs at least one sheet with columns or rows.")
    try:
        data, report = await asyncio.to_thread(sheet.build, book)
    except Exception as exc:
        raise ToolFailure(f"The spreadsheet could not be made ({exc.__class__.__name__}: {exc}).") from exc
    name = slides.safe_filename(str(args.get("filename") or book["title"]))[:-5] + ".xlsx"
    detail = f"{report['sheets']} sheet{'s' if report['sheets'] != 1 else ''}, {report['rows']} rows" + \
        (f", {report['charts']} chart{'s' if report['charts'] != 1 else ''}" if report["charts"] else "")
    problems = ([f"{report['neutralised']} formula(s) used functions that are not allowed (only plain arithmetic and "
                 "common functions such as SUM or AVERAGE are), so they were written as text."]
                if report["neutralised"] else [])
    lines, source, more = await _deliver(ctx, name=name, mime=XLSX_MIME, data=data,
                                         preview="\n".join(s["name"] for s in book["sheets"]),
                                         save_to=str(args.get("save_to") or ""), kind="spreadsheet", detail=detail,
                                         description=f"An Excel workbook: {book['title']}")
    return _finish(lines, source, [], problems + more, f"Made {name}")


# -- quizzes -----------------------------------------------------------------------------------------------------------
async def _create_quiz(args: dict, ctx: ToolContext) -> ToolOutput:
    from maria.office import quiz, slides
    made = quiz.normalise(args)
    if not made["questions"]:
        raise ToolFailure("None of the questions could be used: each needs a question, at least two options (or "
                          "true/false) and a correct answer.")
    dropped = len(args.get("questions") or []) - len(made["questions"])
    name = slides.safe_filename(str(args.get("filename") or made["title"]))[:-5] + ".html"
    count = len(made["questions"])
    lines, source, more = await _deliver(ctx, name=name, mime="text/html", data=quiz.build_html(made),
                                         preview="\n".join(q["question"] for q in made["questions"]),
                                         save_to=str(args.get("save_to") or ""), kind="quiz",
                                         detail=f"{count} question{'s' if count != 1 else ''}",
                                         description=f"A quiz: {made['title']}", extra={"quiz": quiz.for_chat(made)})
    lines.append("The user can take the quiz right in the chat; do not repeat the questions or reveal the answers "
                 "unless asked.")
    problems = [f"{dropped} question(s) were left out: each needs options and a correct answer."] if dropped > 0 else []
    problems += _placeholders(made)
    return _finish(lines, source, [], problems + more, f"Made a quiz ({count} questions)")


# -- email drafts ------------------------------------------------------------------------------------------------------
async def _draft_email(args: dict, ctx: ToolContext) -> ToolOutput:
    from maria.office import mail, slides
    draft = mail.normalise(args)
    if not (draft["subject"] or draft["body"]):
        raise ToolFailure("An email needs a subject or a body.")
    files = _conversation_files(ctx, draft["attach"])
    lowered = {n.casefold(): item for n, item in files.items()}
    attachments, problems = [], list(draft["problems"])
    for wanted in draft["attach"]:
        item = lowered.get(wanted.casefold())
        if item is None:
            problems.append(f"No file called '{wanted}' is in this conversation, so it was not attached.")
        else:
            attachments.append((item["name"], item["mime"], item["data"]))
    link, shortened = mail.mailto(draft)
    name = slides.safe_filename(draft["subject"] or "Email")[:-5] + ".eml"
    recipients = ", ".join(draft["to"]) or "no one yet"
    lines, source, more = await _deliver(
        ctx, name=name, mime="message/rfc822", data=mail.build_eml(draft, attachments), preview=draft["body"],
        save_to="", kind="email", detail=f"to {recipients}" + (f", {len(attachments)} attachment"
                                                                 f"{'s' if len(attachments) != 1 else ''}"
                                                                 if attachments else ""),
        description="An email draft",
        extra={"email": {"to": draft["to"], "cc": draft["cc"], "subject": draft["subject"], "body": draft["body"],
                         "mailto": link, "shortened": shortened, "attachments": [a[0] for a in attachments]}})
    lines.append("This is a DRAFT: nothing was sent, and you cannot send mail. The user opens it in their mail "
                 "program from the card and sends it themselves.")
    if shortened:
        problems.append("The body was too long for a mail link, so the link carries the start; the draft file has all.")
    if attachments:
        problems.append("Attachments travel only in the draft file (the mail link cannot carry them).")
    return _finish(lines, source, [], problems + more, f"Drafted an email to {recipients}")


def _pictures_note(count: int) -> str:
    return f", {count} picture{'s' if count != 1 else ''}" if count else ""


# -- calendar events ---------------------------------------------------------------------------------------------------
async def _create_event(args: dict, ctx: ToolContext) -> ToolOutput:
    from maria.office import calendar, slides
    try:
        event = calendar.normalise(args)
    except calendar.EventError as exc:
        raise ToolFailure(str(exc)) from exc
    when = calendar.describe(event)
    name = slides.safe_filename(event["title"])[:-5] + ".ics"
    lines, source, more = await _deliver(ctx, name=name, mime="text/calendar", data=calendar.build_ics(event),
                                         preview=f"{event['title']}\n{when}\n{event['location']}", save_to="",
                                         kind="event", detail=when, description="A calendar event")
    lines.append(f"Event: {event['title']}, {when}" + (f", at {event['location']}" if event["location"] else "")
                 + ". Nothing was added to any calendar yet: the user opens the file to add it.")
    return _finish(lines, source, [], more, f"Made a calendar event for {when}")


# -- the tools ----------------------------------------------------------------------------------------------------------
_STR = {"type": "string"}
_SOURCES = {"type": "array", "description": "[{title, url}] for every source used"}
_SAVE = {"type": "string", "description": "only if the user asks: a folder (or file path) in a folder granted read "
                                           "and write; the user approves the save"}
_PICTURE = {"image_query": _STR, "image_url": _STR, "image_attachment": _STR, "caption": _STR}

CRAFT_SPECS: list[ToolSpec] = [
    ToolSpec("create_presentation",
             "Make a PowerPoint presentation (.pptx) the user can download: a title, a theme and a list of slides. "
             "Follow the guide for presentations in your instructions: research first, then call this once.",
             _schema({
                 "title": _STR, "subtitle": _STR, "author": _STR,
                 "theme": {"type": "string", "description": "clocktower, parchment, midnight, ivory, ocean, forest, "
                                                            "crimson or slate"},
                 "slides": {"type": "array", "maxItems": 40, "items": {"type": "object", "properties": {
                     "layout": {"type": "string", "description": "title, agenda, section, bullets, two_column, image, "
                                                                 "full_image, quote, stats, timeline, table, chart or "
                                                                 "closing"},
                     "title": _STR, "subtitle": _STR, "text": _STR,
                     "bullets": {"type": "array", "items": _STR},
                     "left": {"type": "object", "description": "{heading, bullets}"},
                     "right": {"type": "object", "description": "{heading, bullets}"},
                     **_PICTURE, "quote": _STR, "attribution": _STR,
                     "stats": {"type": "array", "description": "[{value, label}], 2 to 4"},
                     "steps": {"type": "array", "description": "[{label, text}], 2 to 6"},
                     "table": {"type": "object", "description": "{columns: [..], rows: [[..], ..]}"},
                     "chart": {"type": "object", "description": "{type: bar|hbar|line|pie|doughnut, categories: [..], "
                                                                "series: [{name, values: [numbers]}], unit}"},
                     "notes": {"type": "string", "description": "speaker notes"}}}},
                 "sources": _SOURCES, "filename": _STR, "save_to": _SAVE,
             }, ["title", "slides"]),
             _create_presentation, "office", "Make a presentation", timeout=420.0),
    ToolSpec("create_document",
             "Write a Word document (.docx) the user can download: a report, essay, letter or handout, with "
             "sections of paragraphs, lists, tables, quotes and pictures. Follow the guide for documents.",
             _schema({
                 "title": _STR, "subtitle": _STR, "author": _STR,
                 "theme": {"type": "string", "description": "as for presentations; ivory or slate suit most documents"},
                 "sections": {"type": "array", "maxItems": 60, "items": {"type": "object", "properties": {
                     "heading": _STR, "level": {"type": "integer", "description": "1, 2 or 3"},
                     "paragraphs": {"type": "array", "items": _STR,
                                    "description": "**bold** and *italic* are honoured"},
                     "bullets": {"type": "array", "items": _STR}, "numbered": {"type": "array", "items": _STR},
                     "table": {"type": "object", "description": "{columns: [..], rows: [[..], ..]}"},
                     "quote": _STR, "attribution": _STR, **_PICTURE}}},
                 "sources": _SOURCES, "filename": _STR, "save_to": _SAVE,
             }, ["title", "sections"]),
             _create_document, "office", "Write a document", timeout=420.0),
    ToolSpec("create_spreadsheet",
             "Make an Excel workbook (.xlsx) the user can download: sheets of columns and rows, optional totals and "
             "a chart. Numbers stay numbers; only simple formulas (SUM, AVERAGE, IF, ...) are kept.",
             _schema({
                 "title": _STR, "theme": _STR,
                 "sheets": {"type": "array", "maxItems": 12, "items": {"type": "object", "properties": {
                     "name": _STR, "columns": {"type": "array", "items": _STR},
                     "rows": {"type": "array", "description": "[[cell, ..], ..]; numbers, text, dates (YYYY-MM-DD) "
                                                              "or formulas like =SUM(B2:B9)"},
                     "totals": {"type": "boolean", "description": "add a row of column totals"},
                     "chart": {"type": "object", "description": "{type: bar|hbar|line|pie, category_column, "
                                                                "value_columns: [..], title}"},
                     "notes": _STR}}},
                 "filename": _STR, "save_to": _SAVE,
             }, ["title", "sheets"]),
             _create_spreadsheet, "office", "Make a spreadsheet", timeout=120.0),
    ToolSpec("create_quiz",
             "Make a quiz the user can take right in the chat (and download as a page): questions with options, the "
             "correct answer(s) and a short explanation each. Follow the guide for quizzes.",
             _schema({
                 "title": _STR, "description": _STR,
                 "questions": {"type": "array", "maxItems": 40, "items": {"type": "object", "properties": {
                     "type": {"type": "string", "description": "single, multiple or truefalse"},
                     "question": _STR, "options": {"type": "array", "items": _STR},
                     "answer": {"description": "the number(s) of the correct option(s), counting from 1, or true/false"},
                     "explanation": _STR}}},
                 "sources": _SOURCES, "filename": _STR, "save_to": _SAVE,
             }, ["title", "questions"]),
             _create_quiz, "office", "Make a quiz", timeout=60.0),
    ToolSpec("draft_email",
             "Write an email DRAFT the user sends from their own mail program (you cannot send mail). Optionally "
             "attach files made or attached in this conversation, by file name.",
             _schema({
                 "to": {"type": "array", "items": _STR, "description": "addresses, e.g. \"Ada <ada@example.org>\""},
                 "cc": {"type": "array", "items": _STR}, "bcc": {"type": "array", "items": _STR},
                 "subject": _STR, "body": {"type": "string", "description": "plain text"},
                 "attach": {"type": "array", "items": _STR, "description": "file names from this conversation"},
             }, ["subject", "body"]),
             _draft_email, "office", "Draft an email", timeout=60.0),
    ToolSpec("create_event",
             "Make a calendar event (.ics) the user opens in Outlook or Apple Calendar, or imports into Google "
             "Calendar. Times are the user's local time unless a zone is given.",
             _schema({
                 "title": _STR, "start": {"type": "string", "description": "YYYY-MM-DDTHH:MM, or YYYY-MM-DD for a "
                                                                          "whole day"},
                 "end": _STR, "duration_minutes": {"type": "integer"}, "all_day": {"type": "boolean"},
                 "location": _STR, "description": _STR,
                 "reminders_minutes": {"type": "array", "items": {"type": "integer"},
                                       "description": "e.g. [30, 1440] for 30 minutes and a day before"},
                 "repeat": {"type": "string", "description": "daily, weekly, monthly or yearly"},
                 "repeat_count": {"type": "integer"},
             }, ["title", "start"]),
             _create_event, "office", "Make a calendar event", timeout=30.0),
]
