"""Word documents (.docx): reports, essays, letters and handouts, styled to the same themes as her presentations.

The model describes the document as data (a title and sections, each with a heading and paragraphs, lists, a table,
a quote or a picture); `normalise` bounds it and `build` writes it with python-docx: a title block, themed headings,
real bullet and numbered lists, shaded tables, pictures with captions and credits, a sources section, the title in
the header and page numbers in the footer. Documents are always printed on white, whatever the theme.
"""

from __future__ import annotations

import io
import re

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from maria.office.images import Picture
from maria.office.slides import THEMES, _list, _luminance, _s

MAX_SECTIONS = 60
TEXT = "1F1F24"
MUTED = "6B6B74"


def _ink(hex_colour: str) -> str:
    """A theme colour made dark enough to read on white paper."""
    if _luminance(hex_colour) < 0.45:
        return hex_colour
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (0, 2, 4))
    return "%02X%02X%02X" % (int(r * 0.6), int(g * 0.6), int(b * 0.6))


def _tint(hex_colour: str, amount: float = 0.88) -> str:
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (0, 2, 4))
    return "%02X%02X%02X" % tuple(int(c + (255 - c) * amount) for c in (r, g, b))


def _section(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    level = raw.get("level")
    table = raw.get("table") if isinstance(raw.get("table"), dict) else {}
    columns = _list(table.get("columns"), 8, 60)
    rows = [[_s(cell, 200) for cell in row[:len(columns)]] for row in (table.get("rows") or [])
            if isinstance(row, list)][:60]
    section = {"heading": _s(raw.get("heading") or raw.get("title"), 160),
               "level": level if isinstance(level, int) and 1 <= level <= 3 else 1,
               "paragraphs": [p for p in (_s(x, 4000) for x in (raw.get("paragraphs") or
                              ([raw["text"]] if isinstance(raw.get("text"), str) else []))) if p][:30],
               "bullets": _list(raw.get("bullets"), 30, 600), "numbered": _list(raw.get("numbered"), 30, 600),
               "table": {"columns": columns, "rows": rows} if columns and rows else None,
               "quote": _s(raw.get("quote"), 800), "attribution": _s(raw.get("attribution"), 160),
               "caption": _s(raw.get("caption"), 240),
               "picture": {"attachment": _s(raw.get("image_attachment"), 200), "url": _s(raw.get("image_url"), 2000),
                           "query": _s(raw.get("image_query"), 120)}}
    if not any((section["heading"], section["paragraphs"], section["bullets"], section["numbered"], section["table"],
                section["quote"], any(section["picture"].values()))):
        return None
    return section


def normalise(doc: dict) -> dict:
    doc = doc if isinstance(doc, dict) else {}
    theme = str(doc.get("theme") or "ivory").strip().lower()
    sources = []
    for source in (doc.get("sources") or [])[:60]:
        if isinstance(source, dict) and (source.get("url") or source.get("title")):
            sources.append({"title": _s(source.get("title"), 200), "url": _s(source.get("url"), 400)})
        elif isinstance(source, str) and source.strip():
            sources.append({"title": "", "url": _s(source, 400)})
    return {"title": _s(doc.get("title"), 160) or "Untitled", "subtitle": _s(doc.get("subtitle"), 300),
            "author": _s(doc.get("author"), 100), "theme": theme if theme in THEMES else "ivory",
            "sections": [s for s in (_section(raw) for raw in (doc.get("sections") or [])) if s][:MAX_SECTIONS],
            "sources": sources}


def picture_requests(doc: dict) -> dict[int, dict]:
    requests = {}
    for i, s in enumerate(doc["sections"]):
        if any(s["picture"].values()):
            about = s["heading"] or doc["title"]
            detail = s["caption"] or (s["paragraphs"][0][:160] if s["paragraphs"] else "")
            requests[i] = {**s["picture"], "context": f"{about}. {detail}".strip(". ") if detail else about}
    return requests


def _runs(paragraph, text: str, *, font: str, size: float, colour: str, italic: bool = False) -> None:
    """Text with **bold** and *italic* marks turned into real formatting."""
    for piece in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text):
        if not piece:
            continue
        bold = piece.startswith("**") and piece.endswith("**") and len(piece) > 4
        slanted = not bold and piece.startswith("*") and piece.endswith("*") and len(piece) > 2
        run = paragraph.add_run(piece[2:-2] if bold else piece[1:-1] if slanted else piece)
        run.bold = bold or None
        run.italic = (slanted or italic) or None
        run.font.name = font
        run.font.size = Pt(size)
        run.font.color.rgb = RGBColor.from_string(colour)


def _font(style, name: str, size: float, colour: str, *, bold: bool = False) -> None:
    style.font.name = name
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = RGBColor.from_string(colour)
    fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
    for attribute in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(attribute), name)


def _border(paragraph, side: str, colour: str, size: int = 12, space: int = 4) -> None:
    properties = paragraph._p.get_or_add_pPr()
    borders = properties.find(qn("w:pBdr"))
    if borders is None:
        borders = OxmlElement("w:pBdr")
        properties.append(borders)
    edge = OxmlElement(f"w:{side}")
    for key, value in (("w:val", "single"), ("w:sz", str(size)), ("w:space", str(space)), ("w:color", colour)):
        edge.set(qn(key), value)
    borders.append(edge)


def _shade(cell, colour: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    for key, value in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", colour)):
        shading.set(qn(key), value)
    properties.append(shading)


def _page_number(paragraph, font: str) -> None:
    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            char = OxmlElement("w:fldChar")
            char.set(qn("w:fldCharType"), kind)
            run._r.append(char)
        else:
            instruction = OxmlElement("w:instrText")
            instruction.set(qn("xml:space"), "preserve")
            instruction.text = text
            run._r.append(instruction)
    run.font.name = font
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor.from_string(MUTED)


def _numbered_list(document):
    """A fresh numbering for one numbered list, so each list starts again at 1 (Word otherwise runs them on)."""
    numbering = document.part.numbering_part.element
    style = document.styles["List Number"].element
    num_id = style.pPr.numPr.numId.val
    abstract = next(n.abstractNumId.val for n in numbering.num_lst if n.numId == num_id)
    fresh = numbering.add_num(abstract)
    override = OxmlElement("w:lvlOverride")
    override.set(qn("w:ilvl"), "0")
    start = OxmlElement("w:startOverride")
    start.set(qn("w:val"), "1")
    override.append(start)
    fresh.append(override)

    def add(text: str, **look):
        paragraph = document.add_paragraph(style="List Number")
        properties = paragraph._p.get_or_add_pPr()
        number = OxmlElement("w:numPr")
        level, which = OxmlElement("w:ilvl"), OxmlElement("w:numId")
        level.set(qn("w:val"), "0")
        which.set(qn("w:val"), str(fresh.numId))
        number.extend([level, which])
        properties.append(number)
        _runs(paragraph, text, **look)
    return add


def build(doc: dict, pictures: dict[int, Picture] | None = None) -> tuple[bytes, dict]:
    pictures = pictures or {}
    theme = THEMES[doc["theme"]]
    accent, accent2 = _ink(theme.accent), _ink(theme.accent2)
    document = Document()
    for section in document.sections:
        section.left_margin = section.right_margin = Inches(1)
        section.top_margin = section.bottom_margin = Inches(0.9)
    styles = document.styles
    _font(styles["Normal"], theme.body_font, 11, TEXT)
    styles["Normal"].paragraph_format.space_after = Pt(6)
    styles["Normal"].paragraph_format.line_spacing = 1.15
    for level, size in ((1, 17), (2, 14), (3, 12)):
        style = styles[f"Heading {level}"]
        _font(style, theme.title_font, size, accent if level < 3 else accent2, bold=True)
        style.paragraph_format.space_before = Pt(16 if level == 1 else 12)
        style.paragraph_format.space_after = Pt(6)
    for name in ("List Bullet", "List Number"):
        _font(styles[name], theme.body_font, 11, TEXT)

    # The header carries the title; the footer, the page number.
    header = document.sections[0].header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _runs(header, doc["title"], font=theme.body_font, size=9, colour=MUTED)
    footer = document.sections[0].footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _page_number(footer, theme.body_font)

    title = document.add_paragraph()
    _runs(title, doc["title"], font=theme.title_font, size=26, colour=accent)
    title.runs[0].bold = True
    title.paragraph_format.space_after = Pt(4)
    if doc["subtitle"]:
        _runs(document.add_paragraph(), doc["subtitle"], font=theme.body_font, size=13, colour=MUTED, italic=True)
    byline = document.add_paragraph()
    if doc["author"]:
        _runs(byline, doc["author"], font=theme.body_font, size=10, colour=MUTED)
    _border(byline, "bottom", accent, size=12, space=6)
    byline.paragraph_format.space_after = Pt(14)

    used: list[Picture] = []
    words = 0
    for index, section in enumerate(doc["sections"]):
        if section["heading"]:
            document.add_heading(section["heading"], level=section["level"])
        for text in section["paragraphs"]:
            _runs(document.add_paragraph(), text, font=theme.body_font, size=11, colour=TEXT)
            words += len(text.split())
        for text in section["bullets"]:
            _runs(document.add_paragraph(style="List Bullet"), text, font=theme.body_font, size=11, colour=TEXT)
            words += len(text.split())
        if section["numbered"]:
            add = _numbered_list(document)
            for text in section["numbered"]:
                add(text, font=theme.body_font, size=11, colour=TEXT)
                words += len(text.split())
        if section["quote"]:
            quote = document.add_paragraph()
            quote.paragraph_format.left_indent = Inches(0.35)
            _border(quote, "left", accent, size=24, space=10)
            _runs(quote, section["quote"], font=theme.title_font, size=12.5, colour=TEXT, italic=True)
            if section["attribution"]:
                credit = document.add_paragraph()
                credit.paragraph_format.left_indent = Inches(0.35)
                _runs(credit, f"— {section['attribution']}", font=theme.body_font, size=10, colour=accent2)
        if section["table"]:
            columns, rows = section["table"]["columns"], section["table"]["rows"]
            table = document.add_table(rows=len(rows) + 1, cols=len(columns))
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            for r in range(len(rows) + 1):
                for c in range(len(columns)):
                    cell = table.cell(r, c)
                    cell.text = ""
                    value = columns[c] if r == 0 else (rows[r - 1][c] if c < len(rows[r - 1]) else "")
                    _runs(cell.paragraphs[0], value, font=theme.title_font if r == 0 else theme.body_font,
                          size=10, colour="FFFFFF" if r == 0 else TEXT)
                    if r == 0:
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
                        _shade(cell, accent)
                    elif r % 2 == 0:
                        _shade(cell, _tint(theme.accent, 0.9))
            document.add_paragraph()
        picture = pictures.get(index)
        if picture is not None:
            document.add_picture(io.BytesIO(picture.data),
                                 width=Inches(6.5 if picture.width >= picture.height else 4.2))
            document.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            if section["caption"]:
                caption = document.add_paragraph()
                caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _runs(caption, section["caption"], font=theme.body_font, size=10, colour=MUTED, italic=True)
            if picture.credit:
                credit = document.add_paragraph()
                credit.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _runs(credit, picture.credit, font=theme.body_font, size=8, colour=MUTED)
            used.append(picture)

    if doc["sources"] or used:
        document.add_heading("Sources", level=1)
        if doc["sources"]:
            add = _numbered_list(document)
            for source in doc["sources"]:
                line = f"{source['title']} — {source['url']}" if source["title"] and source["url"] else \
                    (source["title"] or source["url"])
                add(line, font=theme.body_font, size=10, colour=TEXT)
        if used:
            label = document.add_paragraph()
            label.paragraph_format.space_before = Pt(8)
            _runs(label, "Pictures", font=theme.body_font, size=10, colour=MUTED, italic=True)
        for picture in used:
            line = picture.credit + (f" — {picture.source}" if picture.source and picture.source not in picture.credit
                                     else "")
            _runs(document.add_paragraph(style="List Bullet"), line, font=theme.body_font, size=9, colour=MUTED)

    properties = document.core_properties
    properties.title = doc["title"]
    properties.subject = doc["subtitle"]
    properties.author = doc["author"] or "Maria"
    out = io.BytesIO()
    document.save(out)
    return out.getvalue(), {"sections": len(doc["sections"]), "pictures": len(used), "words": words,
                            "theme": doc["theme"]}
