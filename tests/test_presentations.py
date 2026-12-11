"""Presentations: the deck description is repaired, every layout draws, pictures are guarded, and the tool keeps the
same rules as everything else (the veil, granted folders, approval)."""
import asyncio
import io
import json

import httpx
import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Emu
from starlette.testclient import TestClient

from maria.office import images, slides
from maria.office.images import Picture, PictureFinder
from maria.server.app import create_app
from maria.vault.vault import Vault, VaultError
from maria.web import WebError

from test_agent import Scripted, call, text, turn


def png(width=800, height=500, colour=(40, 60, 90), mode="RGB") -> bytes:
    out = io.BytesIO()
    Image.new(mode, (width, height), colour).save(out, "PNG")
    return out.getvalue()


def picture(width=1200, height=800, credit="Lighthouse: Ada Example, CC BY 4.0 (Wikimedia Commons)") -> Picture:
    data, ext, w, h = images.normalise(png(width, height))
    return Picture(data, ext, w, h, credit=credit, source="https://commons.wikimedia.org/wiki/File:Example.jpg")


EVERY_LAYOUT = {
    "title": "The Lighthouses of the Atlantic Coast", "subtitle": "Light, stone and the keepers", "theme": "ivory",
    "author": "Ada",
    "slides": [
        {"layout": "title", "image_query": "lighthouse"},
        {"layout": "agenda", "title": "What we will cover", "bullets": ["Why", "How", "Who", "Today"]},
        {"layout": "section", "title": "Why they were built"},
        {"layout": "bullets", "title": "A coast that wrecked ships", "text": "Lead sentence.",
         "bullets": ["One", "Two", "Three"], "notes": "Talk about the storms."},
        {"layout": "two_column", "title": "Then and now", "left": {"heading": "Then", "bullets": ["Oil", "Keepers"]},
         "right": {"heading": "Now", "bullets": ["LED", "Automation"]}},
        {"layout": "image", "title": "The lens", "bullets": ["Fresnel, 1822"], "image_query": "fresnel lens",
         "caption": "A first-order lens"},
        {"layout": "full_image", "title": "At night", "caption": "Still guiding ships", "image_query": "night"},
        {"layout": "quote", "quote": "The light must never go out.", "attribution": "Standing orders"},
        {"layout": "stats", "title": "In numbers", "stats": [{"value": "142", "label": "lights"},
                                                             {"value": "68%", "label": "fewer wrecks"}]},
        {"layout": "timeline", "title": "History", "steps": [{"label": "1820s", "text": "Oil"},
                                                             {"label": "1920s", "text": "Electric"}]},
        {"layout": "table", "title": "Five lights", "table": {"columns": ["Light", "Lit"],
                                                              "rows": [["Skerry", 1834], ["Gull Rock", "1851"]]}},
        {"layout": "chart", "title": "Wrecks", "chart": {"type": "bar", "categories": ["1840s", "1890s"],
                                                         "series": [{"name": "Wrecks", "values": [212, "68"]}]}},
        {"layout": "chart", "title": "Power", "chart": {"type": "pie", "categories": ["Electric", "Oil"],
                                                        "series": [{"name": "Share", "values": [60, 40]}]}},
        {"layout": "closing", "title": "Thank you"},
    ],
    "sources": [{"title": "Coast survey", "url": "https://en.wikipedia.org/wiki/Lighthouse"}, "https://en.wikipedia.org/wiki/Fresnel_lens"],
}


# -- the description ----------------------------------------------------------------------------------------------------
def test_a_rough_description_is_repaired_and_bounded():
    deck = slides.normalise({"title": "X" * 500, "theme": "neon", "slides": [
        {"layout": "wat", "bullets": [f"point {i}" for i in range(13)], "title": "Many points"},
        {"chart": {"type": "radar", "categories": ["a", "b"], "series": [{"values": ["1,200", None]}]}},
        {"layout": "chart", "title": "No data"},
        {"layout": "stats", "stats": "not a list"},
        "not even a slide",
        {"image_query": "moon"},
    ]})
    assert deck["theme"] == "clocktower" and len(deck["title"]) <= 140
    layouts = [s["layout"] for s in deck["slides"]]
    assert layouts[0] == "title"                                     # a title slide is always first
    assert layouts[1:3] == ["bullets", "bullets"] and deck["slides"][2]["title"].endswith("(continued)")
    chart = deck["slides"][4]["chart"]
    assert chart["type"] == "bar" and chart["series"][0]["values"] == [1200.0, 0.0]
    assert layouts[5:7] == ["bullets", "bullets"]                    # a chart or stats slide with no data degrades
    assert layouts[-1] == "full_image" and deck["slides"][-1]["picture"]["query"] == "moon"
    assert slides.safe_filename('Plans: "Q3"/Q4?') == "Plans Q3 Q4.pptx"


def test_fit_size_shrinks_text_to_its_box_but_not_below_the_minimum():
    short = slides.fit_size(["A few words"], 6, 2, start=28, minimum=12)
    long = slides.fit_size(["word " * 200], 6, 2, start=28, minimum=12)
    assert short == 28 and 12 <= long < short


# -- drawing --------------------------------------------------------------------------------------------------------------
def test_every_layout_draws_a_widescreen_deck_with_notes_pictures_charts_and_sources():
    deck = slides.normalise(EVERY_LAYOUT)
    data, report = slides.build(deck, {0: picture(), 5: picture(900, 900), 6: picture(2000, 900)})
    prs = Presentation(io.BytesIO(data))
    assert (round(Emu(prs.slide_width).inches, 3), round(Emu(prs.slide_height).inches, 2)) == (13.333, 7.5)
    assert report["slides"] == len(prs.slides) == len(deck["slides"]) + 1          # plus the sources slide
    assert report["pictures"] == 3 and report["theme"] == "ivory"
    assert prs.core_properties.title == EVERY_LAYOUT["title"]
    kinds = [[shape.shape_type for shape in slide.shapes] for slide in prs.slides]
    assert sum(1 for shapes in kinds for kind in shapes if kind == 13) == 3        # 13: pictures
    assert sum(1 for slide in prs.slides for shape in slide.shapes if shape.has_chart) == 2
    assert sum(1 for slide in prs.slides for shape in slide.shapes if shape.has_table) == 1
    assert prs.slides[3].notes_slide.notes_text_frame.text == "Talk about the storms."
    texts = [shape.text_frame.text for slide in prs.slides for shape in slide.shapes if shape.has_text_frame]
    assert any("Coast survey" in t for t in texts) and any("Wikimedia Commons" in t for t in texts)
    fonts = {run.font.name for slide in prs.slides for shape in slide.shapes if shape.has_text_frame
             for p in shape.text_frame.paragraphs for run in p.runs}
    assert {"Calibri Light", "Calibri"} <= fonts                                   # the theme's fonts
    assert str(prs.slides[1].background.fill.fore_color.rgb) == "FFFFFF"           # the theme's background


def test_a_slide_whose_picture_could_not_be_found_still_reads_well():
    deck = slides.normalise({"title": "T", "slides": [
        {"layout": "image", "title": "Lens", "bullets": ["Fresnel"], "image_query": "lens"},
        {"layout": "full_image", "title": "Night", "image_query": "night"}]})
    _, report = slides.build(deck, {})
    assert report["layouts"].get("image", 0) == 0 and report["layouts"]["bullets"] == 1
    assert report["layouts"]["section"] == 1 and report["pictures"] == 0


@pytest.mark.parametrize("theme", sorted(slides.THEMES))
def test_every_theme_draws(theme):
    data, report = slides.build(slides.normalise({**EVERY_LAYOUT, "theme": theme}), {0: picture()})
    assert report["theme"] == theme and Presentation(io.BytesIO(data)).slides


# -- pictures -------------------------------------------------------------------------------------------------------------
def test_pictures_are_checked_shrunk_and_re_encoded():
    data, ext, w, h = images.normalise(png(4000, 1000))
    assert ext == "jpg" and (w, h) == (2000, 500) and Image.open(io.BytesIO(data)).format == "JPEG"
    _, ext, _, _ = images.normalise(png(200, 200, (0, 0, 0, 0), mode="RGBA"))
    assert ext == "png"                                                            # transparency is kept
    for bad in (b"<html>not a picture</html>", png(10, 10)):
        with pytest.raises(WebError):
            images.normalise(bad)


def test_pictures_obey_the_veil_the_private_network_guard_and_attachments():
    async def scenario():
        veiled = PictureFinder(allow_net=False, attachments={"Me.png": {"name": "Me.png", "data": png()}})
        async with veiled:
            assert await veiled.find(query="moon") is None
            mine = await veiled.find(attachment="me.PNG")
        assert mine is not None and "provided by you" in mine.credit
        assert any("veiled" in p for p in veiled.problems)
        guarded = PictureFinder(allow_net=True, allow_private=False)
        async with guarded:
            assert await guarded.find(url="http://127.0.0.1/secret.png") is None
            assert await guarded.find(url="file:///etc/passwd") is None
        assert len(guarded.problems) == 2 and "private or local" in guarded.problems[0]
    asyncio.run(scenario())


def test_commons_results_become_credited_pictures():
    picture_bytes = png(1600, 1000)

    def handler(request: httpx.Request) -> httpx.Response:
        if "api.php" in request.url.path:
            return httpx.Response(200, json={"query": {"pages": {
                "2": {"index": 2, "title": "File:Small.png", "imageinfo": [{"mime": "image/png", "width": 100,
                                                                             "height": 80, "url": "https://x/small"}]},
                "1": {"index": 1, "title": "File:Gull_Rock_Light.jpg", "imageinfo": [{
                    "mime": "image/jpeg", "width": 3000, "height": 2000, "url": "https://upload.example/full.jpg",
                    "thumburl": "https://upload.example/thumb.jpg", "descriptionurl": "https://commons.example/Gull",
                    "extmetadata": {"Artist": {"value": "<a href='x'>Ada Example</a>"},
                                    "LicenseShortName": {"value": "CC BY-SA 4.0"}}}]}}}})
        return httpx.Response(200, content=picture_bytes, headers={"content-type": "image/png"})

    async def scenario(monkeypatch_public):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        found = await images.commons_search("gull rock lighthouse", client=client)
        assert [f["url"] for f in found] == ["https://upload.example/thumb.jpg"]            # too small: skipped
        assert found[0]["credit"] == "Gull Rock Light: Ada Example, CC BY-SA 4.0 (Wikimedia Commons)"
        async with PictureFinder(allow_net=True, client=client) as finder:
            pic = await finder.find(query="gull rock lighthouse")
        assert pic is not None and pic.source == "https://commons.example/Gull" and pic.ext == "jpg"
        await client.aclose()

    async def public(url):
        return None

    import maria.office.images as module
    original = module._check_public
    module._check_public = public                     # the mock hosts do not resolve; the guard is tested above
    try:
        asyncio.run(scenario(None))
    finally:
        module._check_public = original


# -- the tool in a conversation -----------------------------------------------------------------------------------------
def deck_call(**extra):
    spec = {"title": "Lighthouses", "theme": "ocean", "slides": [
        {"layout": "title", "subtitle": "A short history"},
        {"layout": "bullets", "title": "Why", "bullets": ["Storms", "Trade"], "notes": "Open with a wreck."},
        {"layout": "image", "title": "Lens", "bullets": ["Fresnel"], "image_query": "fresnel lens"}],
        "sources": [{"title": "Survey", "url": "https://en.wikipedia.org/wiki/Lighthouse"}], **extra}
    return call("create_presentation", spec)


def test_the_tool_is_offered_only_when_the_conversation_is_about_slides(make_app):
    client = Scripted([text("Good evening.")], [text("Gladly.")])
    app = make_app({"local": client})

    async def scenario():
        conversation = app.new_conversation()
        await turn(app, conversation["id"], "Tell me about lighthouses and their keepers")
        await turn(app, conversation["id"], "Now make a short presentation of that, please")
    asyncio.run(scenario())
    first, second = ({t["function"]["name"] for t in c["tools"] or []} for c in client.calls)
    assert "create_presentation" not in first and "create_presentation" in second
    assert "Making a presentation" in client.calls[1]["messages"][0]["content"]       # her guide comes with it


def test_a_deck_made_in_a_veiled_conversation_is_downloadable_and_fetches_nothing(make_app):
    client = Scripted([deck_call()], [text("Your deck is ready.")])
    app = make_app({"local": client})

    async def scenario():
        conversation = app.new_conversation(veil="veiled")
        run = await turn(app, conversation["id"], "Make a presentation about lighthouses")
        return conversation, run
    conversation, run = asyncio.run(scenario())
    answer = app.store.active_path(conversation["id"])[-1]
    file = next(s for s in answer["meta"]["sources"] if s["type"] == "file")
    assert file["name"] == "Lighthouses.pptx" and file["slides"] == 4                 # with the sources slide
    reply = client.calls[1]["messages"][-1]["content"]
    assert "download it from the card" in reply and "veiled" in reply                 # no picture was fetched
    token = "t" * 43
    with TestClient(create_app(app, token=token, port=7777, hosts={"127.0.0.1:7777"}, manage_lifecycle=False),
                    base_url="http://127.0.0.1:7777") as web:
        response = web.get(f"/api/attachments/{file['id']}", headers={"X-Maria-Token": token})
    assert response.status_code == 200 and response.headers["content-type"].startswith(slides.MIME)
    assert response.headers["content-disposition"].startswith('attachment; filename="Lighthouses.pptx"')
    assert len(Presentation(io.BytesIO(response.content)).slides) == 4


def test_a_copy_is_saved_only_into_a_read_and_write_folder_and_only_with_approval(make_app, tmp_path):
    notes, archive = tmp_path / "Notes", tmp_path / "Archive"
    notes.mkdir()
    archive.mkdir()
    client = Scripted([deck_call(save_to="Archive/Decks")], [text("Saved?")],
                      [deck_call(save_to="Notes/Decks")], [text("Declined.")],
                      [deck_call(save_to="Notes/Decks")], [text("Saved.")])
    app = make_app({"local": client}, vault={"folders": [{"path": str(notes), "access": "write"},
                                                         {"path": str(archive), "access": "read"}]})

    async def scenario():
        conversation = app.new_conversation(veil="veiled")
        first = await turn(app, conversation["id"], "make the deck and save it", approve="allow")
        assert not any(e["type"] == "approval" for e in first.events)                 # read-only: never even asked
        assert "read-only" in client.calls[1]["messages"][-1]["content"]
        await turn(app, conversation["id"], "make the deck again and save it", approve="deny")
        assert not (notes / "Decks").exists() and "declined" in client.calls[3]["messages"][-1]["content"]
        third = await turn(app, conversation["id"], "make the deck again and save it", approve="allow")
        approval = next(e for e in third.events if e["type"] == "approval")
        assert approval["payload"]["file"] is True and approval["payload"]["path"] == "Notes/Decks/Lighthouses.pptx"
    asyncio.run(scenario())
    saved = notes / "Decks" / "Lighthouses.pptx"
    assert saved.exists() and len(Presentation(str(saved)).slides) == 4
    assert not list(archive.rglob("*.pptx"))


def test_folders_accept_only_new_presentations_from_her():
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as root:
        folder = Path(root) / "Notes"
        folder.mkdir()
        vault = Vault(folder, Path(root) / "backups", access="write")
        for bad in ("run.exe", "notes.md", "../escape.pptx"):
            with pytest.raises(VaultError):
                vault.propose_file(bad, b"PK", "x")
        proposal = vault.propose_file("Deck.pptx", b"PK\x03\x04deck", "A deck")
        assert vault.commit(proposal)["status"] == "created" and (folder / "Deck.pptx").read_bytes()[:2] == b"PK"
        with pytest.raises(VaultError, match="already exists"):
            vault.propose_file("Deck.pptx", b"PK", "again")
        with pytest.raises(VaultError, match="read-only"):
            Vault(folder, Path(root) / "backups", access="read").propose_file("Other.pptx", b"PK", "x")
    assert json.dumps(slides.LAYOUTS)                                                 # the layout list is plain data


@pytest.mark.skipif(not __import__("os").environ.get("MARIA_LIVE_NET"), reason="needs the open internet (CI sets it)")
def test_live_a_real_free_picture_from_wikimedia_commons_reaches_a_slide():
    deck = slides.normalise({"title": "The Moon", "theme": "midnight", "slides": [
        {"layout": "title", "image_query": "full moon"},
        {"layout": "image", "title": "Apollo 11", "bullets": ["July 1969"], "image_query": "Apollo 11 Aldrin"}]})

    async def scenario():
        async with PictureFinder(allow_net=True) as finder:
            return await finder.find_all(slides.picture_requests(deck)), finder.problems
    pictures, problems = asyncio.run(scenario())
    assert pictures, problems
    assert all("Wikimedia Commons" in p.credit and p.source.startswith("https://") for p in pictures.values())
    data, report = slides.build(deck, pictures)
    assert report["pictures"] == len(pictures) and Presentation(io.BytesIO(data)).slides
