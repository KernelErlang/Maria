"""What she makes besides presentations, and how she judges pictures: each with its safety rule held by a test."""
import asyncio
import io
import json
import re
import zipfile

import pytest
from docx import Document
from PIL import Image
from starlette.testclient import TestClient

from maria.agent.crafts import TOPICS, topics_in
from maria.config import ProviderSettings
from maria.office import calendar, document, images, judge, mail, quiz, sheet, slides
from maria.office.images import Picture, PictureFinder
from maria.server.app import create_app

from test_agent import Scripted, call, text, turn


def png(colour=(40, 60, 90), size=(900, 600)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "PNG")
    return out.getvalue()


def fake_web(monkeypatch, count=4):
    """Commons answers `count` candidates, each a different colour; nothing touches the network."""
    async def search(query, *, client, limit=8):
        return [{"url": f"https://upload.example/{query}/{i}.jpg", "page": f"https://commons.example/{i}",
                 "credit": f"Candidate {i + 1}: Ada, CC BY 4.0 (Wikimedia Commons)"} for i in range(count)]

    async def download(url, *, client, allow_private=False, agent=None):
        return png((30 * (int(url[-5]) + 1), 40, 60))
    monkeypatch.setattr(images, "commons_search", search)
    monkeypatch.setattr(images, "download", download)


# -- judging pictures ---------------------------------------------------------------------------------------------------
def test_the_judges_reply_is_read_leniently_but_never_invented():
    assert judge.parse_choice('{"choice": 2, "reason": "sharp"}', 3) == (1, "sharp")
    assert judge.parse_choice('<think>hm</think> I pick picture 3.', 3) == (2, "")
    assert judge.parse_choice('{"choice": 0, "reason": "all blurry"}', 3) == (None, "all blurry")
    assert judge.parse_choice("2", 3) == (1, "")
    assert judge.parse_choice("None of the 4 pictures fits.", 4) == (None, "none was good enough")
    assert judge.parse_choice("The best is picture 2; none of the others is sharp.", 4) == (1, "")
    for bad in ('{"choice": 7}', "no idea", "I like the 3rd and 4th"):
        with pytest.raises(ValueError):
            judge.parse_choice(bad, 3)


def test_the_judge_chooses_rejects_or_steps_aside(monkeypatch):
    fake_web(monkeypatch)
    seen = {}

    async def choose_third(context, pictures):
        seen["context"], seen["count"] = context, len(pictures)
        return 2, "the clearest"

    async def none_good(context, pictures):
        return None, "all watermarked"

    async def broken(context, pictures):
        raise RuntimeError("the vision server is down")

    async def scenario():
        async with PictureFinder(allow_net=True, judge=choose_third) as finder:
            chosen = await finder.find(query="lighthouse", context="Lighthouses at night")
        assert seen == {"context": "Lighthouses at night", "count": 4} and chosen.credit.startswith("Candidate 3")
        assert "chose 3 of 4 (the clearest)" in finder.judgements[0]
        async with PictureFinder(allow_net=True, judge=none_good) as finder:
            assert await finder.find(query="lighthouse") is None
        assert "none of 4 was good enough" in finder.judgements[0]
        async with PictureFinder(allow_net=True, judge=broken) as finder:
            fallback = await finder.find(query="lighthouse")
        assert fallback.credit.startswith("Candidate 1") and "could not be judged" in finder.problems[0]
        async with PictureFinder(allow_net=True) as finder:             # no judge: the first, as before
            assert (await finder.find(query="lighthouse")).credit.startswith("Candidate 1")
    asyncio.run(scenario())


def test_only_a_vessel_that_can_see_and_may_see_judges(make_app):
    app = make_app()
    app.settings.providers.append(ProviderSettings(id="lens", name="Lens", kind="openai", locality="local",
                                                   base_url="http://127.0.0.1:9/v1", custom=True,
                                                   models=["qwen2.5-vl-7b"]))
    app.settings.providers.append(ProviderSettings(id="far", name="Far Eye", kind="openai", locality="cloud",
                                                   base_url="https://far.example/v1", custom=True,
                                                   models=["gemini-flash"]))
    conversation = app.new_conversation(veil="ask")
    cid = conversation["id"]
    pick = lambda veil, current="": judge.vision_vessel(app, conversation_id=cid, veil=veil, current=current)
    assert pick("ask") == ("", "no vessel that can see is set (Workshop → Tools → Vessel that judges pictures)")
    assert pick("ask", current="lens/qwen2.5-vl-7b")[0] == "lens/qwen2.5-vl-7b"      # her own vessel, if it sees
    assert pick("ask", current="local/m")[0] == ""                                   # "m" cannot see
    app.settings.tools.picture_judge = "far/gemini-flash"
    assert pick("ask")[0] == "" and "consent" in pick("ask")[1]                      # cloud: only with consent
    assert pick("veiled")[0] == "" and "veiled" in pick("veiled")[1]
    assert pick("open")[0] == "far/gemini-flash"
    app.grant_consent(cid, "far")
    assert pick("ask")[0] == "far/gemini-flash"


def test_in_a_turn_the_vision_vessel_sees_the_candidates_and_its_choice_is_used(make_app, monkeypatch):
    fake_web(monkeypatch, count=3)
    deck = call("create_presentation", {"title": "Lights", "slides": [
        {"layout": "image", "title": "The lens", "bullets": ["Fresnel"], "image_query": "fresnel lens"}]})
    client = Scripted([deck], [text('{"choice": 2, "reason": "sharpest"}')], [text("Here it is.")])
    app = make_app({"local": client})
    app.settings.providers[-2].model_info = {"m": {"vision": True}}                  # the local vessel can see
    app.settings.providers[-2].models = ["m"]

    async def scenario():
        conversation = app.new_conversation(veil="ask")
        return await turn(app, conversation["id"], "Make a presentation about lighthouses")
    asyncio.run(scenario())
    judged = client.calls[1]["messages"][0]["content"]
    assert sum(part["type"] == "image_url" for part in judged) == 3
    first_picture = next(part for part in judged if part["type"] == "image_url")
    assert "The lens" in judged[0]["text"] and first_picture["image_url"]["url"].startswith("data:image/jpeg;base64,")
    reply = client.calls[2]["messages"][-1]["content"]
    assert "chosen by looking at them, with local/m" in reply and "chose 2 of 3 (sharpest)" in reply


# -- quizzes ------------------------------------------------------------------------------------------------------------
def test_a_quiz_is_repaired_and_its_page_cannot_run_injected_code():
    made = quiz.normalise({"title": "Night <b>watch</b>", "questions": [
        {"question": "Who keeps the hours?</script><script>alert(1)</script>", "options": ["Maria", "Ada", "Nobody"],
         "answer": "A", "explanation": "She does."},
        {"question": "The bell rings at midnight.", "type": "truefalse", "answer": "true"},
        {"question": "Which are tools?", "options": ["Saw", "Pistol", "Cake"], "answer": [1, 2]},
        {"question": "No options", "answer": 1},
        {"question": "Answer out of range", "options": ["a", "b"], "answer": 9}]})
    assert [(q["type"], q["answer"]) for q in made["questions"]] == [("single", [0]), ("truefalse", [0]),
                                                                     ("multiple", [0, 1])]
    page = quiz.build_html(made).decode()
    assert "<script>alert(1)" not in page and "&lt;/script&gt;" in page and "Night &lt;b&gt;watch" in page
    data = re.search(r'<script id="answers" type="application/json">(.*?)</script>', page, re.S).group(1)
    assert json.loads(data) == [[0], [0], [0, 1]]



def test_a_quiz_answer_written_as_the_options_text_means_that_option():
    made = quiz.normalise({"title": "Sums", "questions": [
        {"question": "2 + 2?", "options": ["3", "4", "5", "6"], "answer": "4"},           # the option "4", not the 4th
        {"question": "3 + 3?", "options": ["5", "6", "7"], "answer": 2},                  # a number counts from 1
        {"question": "Capital?", "options": ["London", "Paris"], "answer": "B) Paris"}]})
    assert [q["answer"] for q in made["questions"]] == [[1], [1], [1]]


# -- email drafts -------------------------------------------------------------------------------------------------------
def test_an_email_draft_keeps_headers_clean_and_carries_files_made_in_the_same_turn(make_app):
    deck = call("create_presentation", {"title": "Q3 Review", "slides": [{"layout": "bullets", "title": "Results",
                                                                         "bullets": ["Up"]}]}, "c1")
    draft = call("draft_email", {"to": ["Ada <ada@example.org>", "not-an-address"],
                                 "subject": "Q3 review\r\nBcc: spy@example.org", "body": "Hello Ada,\nthe deck.",
                                 "attach": ["Q3 Review.pptx", "missing.pdf"]}, "c2")
    client = Scripted([deck], [draft], [text("The draft is ready for you to send.")])
    app = make_app({"local": client})

    async def scenario():
        conversation = app.new_conversation(veil="veiled")
        await turn(app, conversation["id"], "Make a short deck and email it to Ada")
        return conversation
    conversation = asyncio.run(scenario())
    reply = client.calls[2]["messages"][-1]["content"]
    assert "DRAFT: nothing was sent" in reply and "not-an-address" in reply and "missing.pdf" in reply
    answer = app.store.active_path(conversation["id"])[-1]
    email = next(s for s in answer["meta"]["sources"] if s.get("kind") == "email")
    assert email["email"]["to"] == ['"Ada" <ada@example.org>'] and "\n" not in email["email"]["subject"]
    assert email["email"]["mailto"].startswith("mailto:ada@example.org?subject=Q3%20review")
    raw = app.store.get_attachment(email["id"])["data"].decode()
    assert "X-Unsent: 1" in raw and not re.search(r"^Bcc:", raw, re.M) and 'filename="Q3 Review.pptx"' in raw
    source = open(mail.__file__).read() + open(__import__("maria.agent.crafts", fromlist=["x"]).__file__).read()
    assert "smtplib" not in source                                            # she has no way to send mail


# -- calendar events ----------------------------------------------------------------------------------------------------
def test_a_calendar_event_is_valid_escaped_and_folded():
    event = calendar.normalise({"title": "Dentist; Dr. Lisbon, checkup", "start": "2026-12-12T15:00+00:00",
                                "duration_minutes": 45, "reminders_minutes": [60, 1440], "repeat": "yearly",
                                "repeat_count": 3, "description": "x" * 200 + "\nBring the card."})
    ics = calendar.build_ics(event).decode()
    lines = ics.split("\r\n")
    assert "DTSTART:20261212T150000Z" in lines and "DTEND:20261212T154500Z" in lines
    assert "SUMMARY:Dentist\\; Dr. Lisbon\\, checkup" in lines and "RRULE:FREQ=YEARLY;COUNT=3" in lines
    assert lines.count("BEGIN:VALARM") == 2 and "TRIGGER:-PT1440M" in lines
    assert all(len(line.encode()) <= 75 for line in lines)                  # folded as the standard requires
    day = calendar.normalise({"title": "Holiday", "start": "2026-12-24", "end": "2026-12-26"})
    assert "DTEND;VALUE=DATE:20261227" in calendar.build_ics(day).decode()   # all-day ends are exclusive
    with pytest.raises(calendar.EventError):
        calendar.normalise({"title": "When?", "start": "next friday-ish"})


# -- documents ----------------------------------------------------------------------------------------------------------
def test_a_word_document_has_its_structure_picture_and_sources():
    doc = document.normalise({"title": "Lighthouses", "subtitle": "A report", "author": "Ada", "theme": "forest",
                              "sections": [
                                  {"heading": "Introduction", "paragraphs": ["They **guided** ships."],
                                   "bullets": ["Light", "Stone"], "image_query": "lighthouse", "caption": "Gull Rock"},
                                  {"heading": "Numbers", "level": 2, "numbered": ["One", "Two"],
                                   "table": {"columns": ["Light", "Lit"], "rows": [["Skerry", 1834]]}},
                                  {"quote": "The light must never go out.", "attribution": "Orders",
                                   "numbered": ["Trim", "Wind"]},
                                  {"not": "a section"}],
                              "sources": [{"title": "Survey", "url": "https://en.wikipedia.org/wiki/Lighthouse"}]})
    picture = Picture(*images.normalise(png())[0:1], "jpg", 900, 600, credit="Gull Rock: Ada, CC BY 4.0")
    data, report = document.build(doc, {0: picture})
    assert report["sections"] == 3 and report["pictures"] == 1
    word = Document(io.BytesIO(data))
    styles = [p.style.name for p in word.paragraphs]
    assert styles.count("Heading 1") == 2 and styles.count("Heading 2") == 1             # with "Sources"
    assert styles.count("List Bullet") >= 2 and styles.count("List Number") >= 3
    assert len(word.tables) == 1 and word.tables[0].cell(1, 1).text == "1834"
    assert len(word.inline_shapes) == 1
    assert any(r.bold for p in word.paragraphs for r in p.runs if r.text == "guided")
    assert "PAGE" in word.sections[0].footer._element.xml
    # Each numbered list (two in sections, one of sources) counts from 1 again, instead of running on to 3, 4, 5.
    numbers = [p._p.pPr.numPr.numId.val for p in word.paragraphs if p.style.name == "List Number"]
    assert len(numbers) == 5 and len(set(numbers)) == 3


# -- spreadsheets -------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("formula,safe", [
    ("=SUM(B2:B9)", True), ("=B2*C2+1", True), ('=IF(A2>10,"high","low")', True), ("=AVERAGE($B$2:$B$9)", True),
    ('=HYPERLINK("http://evil.example","x")', False), ('=WEBSERVICE("http://x")', False),
    ("=cmd|' /c calc'!A0", False), ("=Sheet2!A1", False), ("=[book.xlsx]A1", False), ("=INDIRECT(A1)", False)])
def test_only_harmless_formulas_survive(formula, safe):
    assert sheet.safe_formula(formula) is safe


def test_a_workbook_keeps_numbers_neutralises_bad_formulas_and_adds_totals_and_a_chart():
    book = sheet.normalise({"title": "Budget", "sheets": [{"name": "Q1: costs",
                            "columns": ["Item", "Jan", "Share", "Note"],
                            "rows": [["Rent", "1,200", "40%", "fixed"], ["Food", "$300.50", "10%", "+cmd"],
                                     ["Trap", 90, "5%", '=HYPERLINK("http://evil.example")']],
                            "totals": True, "chart": {"type": "bar", "category_column": "Item",
                                                      "value_columns": ["Jan"]}}]})
    data, report = sheet.build(book)
    assert report == {"sheets": 1, "rows": 3, "formulas": 0, "neutralised": 1, "charts": 1}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml").decode()
        strings = archive.read("xl/sharedStrings.xml").decode()
    assert "<v>1200</v>" in xml and "<v>0.4</v>" in xml                     # "1,200" and "40%" became numbers
    assert "HYPERLINK" not in xml and "HYPERLINK" in strings                 # kept only as plain text
    assert "<f>SUM(B2:B4)</f><v>1590.5</v>" in xml                           # her totals, with the sum stored
    assert book["sheets"][0]["name"] == "Q1 costs"


# -- offered only when asked for, and delivered as downloads -------------------------------------------------------------
def test_each_craft_is_offered_only_when_the_conversation_is_about_it(make_app):
    assert topics_in(["Quiz me on Rome"]) == {"create_quiz"}
    assert topics_in(["Put the dentist in my calendar"]) == {"create_event"}
    assert topics_in(["write an email to the team"]) == {"draft_email"}
    assert topics_in(["Make a budget spreadsheet"]) == {"create_spreadsheet"}
    assert topics_in(["Hello, how are you?"]) == set()
    app = make_app()
    names = lambda topics: {s.name for s in app.tools.available(veil="open", locality="local", topics=topics)}
    assert not names(set()) & set(TOPICS)
    assert names(set(TOPICS)) >= set(TOPICS)
    app.update_settings({"tools": {"quizzes": False}})
    assert "create_quiz" not in names(set(TOPICS))


def test_every_made_file_downloads_as_a_file_never_as_a_page_in_her_window(make_app):
    app = make_app()
    token = "t" * 43
    made = {"Quiz.html": "text/html", "Plan.docx": slides.MIME.replace("presentationml.presentation",
                                                                       "wordprocessingml.document"),
            "Meet.ics": "text/calendar", "Mail.eml": "message/rfc822"}
    ids = {name: app.store.add_attachment(name, mime, b"data")["id"] for name, mime in made.items()}
    with TestClient(create_app(app, token=token, port=7777, hosts={"127.0.0.1:7777"}, manage_lifecycle=False),
                    base_url="http://127.0.0.1:7777") as web:
        for name, attachment in ids.items():
            response = web.get(f"/api/attachments/{attachment}", headers={"X-Maria-Token": token})
            assert response.headers["content-disposition"].startswith(f'attachment; filename="{name}"'), name


def test_only_models_a_local_server_reported_are_offered_as_judges(make_app):
    app = make_app()
    token = "t" * 43
    lmstudio = next(p for p in app.settings.providers if p.id == "lmstudio")
    ollama = next(p for p in app.settings.providers if p.id == "ollama")
    ollama.enabled = lmstudio.enabled = True
    lmstudio.models, lmstudio.discovered_at = ["qwen/qwen3-vl-4b", "qwen/qwen3-14b"], 1.0   # LM Studio was asked
    with TestClient(create_app(app, token=token, port=7777, hosts={"127.0.0.1:7777"}, manage_lifecycle=False),
                    base_url="http://127.0.0.1:7777") as web:
        models = web.get("/api/models", headers={"X-Maria-Token": token}).json()["models"]
    by_ref = {m["ref"]: m for m in models}
    assert by_ref["lmstudio/qwen/qwen3-vl-4b"]["vision"] and by_ref["lmstudio/qwen/qwen3-vl-4b"]["listed"]
    assert not by_ref["lmstudio/qwen/qwen3-14b"]["vision"]
    assert by_ref["ollama/gemma3"]["vision"] and not by_ref["ollama/gemma3"]["listed"]          # never downloaded
    assert by_ref["local/m"]["listed"]                                                          # added by hand


def test_names_untitled_slides_and_placeholder_sources_are_put_right():
    # Found in a deck made by a live model: "apple_presentation.pptx.pptx", a two-column slide with no title,
    # and sources at example.com.
    assert slides.safe_filename("apple_presentation.pptx") == "apple_presentation.pptx"
    assert slides.safe_filename("Report.docx")[:-5] + ".docx" == "Report.docx"
    assert slides.safe_filename(".pptx") == "Presentation.pptx"
    deck = slides.normalise({"title": "The Apple", "slides": [
        {"layout": "two_column", "left": {"heading": "Nutrition", "bullets": ["Fibre"]},
         "right": {"heading": "Health", "bullets": ["Heart"]}},
        {"layout": "bullets", "bullets": ["One", "Two"]}],
        "sources": [{"title": "Apple history", "url": "https://example.com/apple"}, "http://www.example.org/x",
                    {"title": "Apple", "url": "https://en.wikipedia.org/wiki/Apple"}]})
    assert [s["title"] for s in deck["slides"][1:]] == ["Nutrition and Health", "The Apple"]
    assert deck["sources"] == [{"title": "Apple", "url": "https://en.wikipedia.org/wiki/Apple"}]
    assert deck["dropped_sources"] == 2
    assert document.normalise({"title": "x", "sections": [{"heading": "a"}],
                               "sources": ["https://example.net/"]})["dropped_sources"] == 1
