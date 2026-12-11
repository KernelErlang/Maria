"""PowerPoint decks from a plain description: themes, shapes, fonts, pictures, charts, tables and speaker notes.

The model describes the deck as data (a title, a theme and a list of slides, each with a layout and its content);
`normalise` repairs and bounds that description, and `build` draws every slide on a blank 16:9 page with shapes and
text boxes, so the look does not depend on any template. Text is sized to fit its box, and slides with too many
points are continued on another slide rather than overflowing.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import io
import math
import re

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from maria.office import PPTX_MIME
from maria.office.images import Picture

W, H = 13.333, 7.5                     # a 16:9 slide, in inches
MARGIN = 0.6
MAX_SLIDES = 40
MAX_BULLETS = 7

MIME = PPTX_MIME


@dataclass(frozen=True)
class Theme:
    label: str
    dark: bool
    bg: str
    panel: str
    text: str
    muted: str
    accent: str
    accent2: str
    title_font: str
    body_font: str


# Fonts that ship with Windows and Office (PowerPoint substitutes a near match elsewhere).
THEMES: dict[str, Theme] = {
    "clocktower": Theme("Astral Clocktower: night blue, gold and crimson", True,
                        "0F0E17", "1C1B29", "EDE6D3", "A39D8C", "C9A45C", "A3283B", "Georgia", "Palatino Linotype"),
    "parchment": Theme("Parchment: warm paper, ink and rust", False,
                       "F4ECD8", "E9DDC0", "2B2118", "6E5E4A", "8C2F1B", "A47A2C", "Georgia", "Cambria"),
    "midnight": Theme("Midnight: deep navy with electric blue", True,
                      "0B1220", "16213A", "E6ECF7", "8FA0BF", "5B9CFF", "A78BFA", "Segoe UI Semibold", "Segoe UI"),
    "ivory": Theme("Ivory: clean white with royal blue", False,
                   "FFFFFF", "F1F4F9", "1F2937", "6B7280", "2563EB", "F59E0B", "Calibri Light", "Calibri"),
    "ocean": Theme("Ocean: teal depths and coral", True,
                   "062A36", "0D3B4A", "ECF8FB", "93B8C2", "2EC4B6", "FF9F68", "Trebuchet MS", "Trebuchet MS"),
    "forest": Theme("Forest: sage paper, pine and ochre", False,
                    "F4F2EA", "E4E8DC", "1E2A22", "5E6B60", "2F6B4F", "C08B3E", "Constantia", "Corbel"),
    "crimson": Theme("Crimson: dark wine with ember", True,
                     "1A0D10", "2B151A", "F3E9E6", "B79A96", "E05555", "E8B04B", "Century Gothic", "Century Gothic"),
    "slate": Theme("Slate: calm grey with sky blue", False,
                   "F8FAFC", "E8EEF5", "0F172A", "64748B", "0284C7", "F97316", "Segoe UI Semibold", "Segoe UI"),
}

LAYOUTS = ("title", "agenda", "section", "bullets", "two_column", "image", "full_image", "quote", "stats",
           "timeline", "table", "chart", "closing")


# -- the description: repaired and bounded ---------------------------------------------------------------------------
def _s(value, limit: int) -> str:
    text = value if isinstance(value, str) else ("" if value is None else str(value))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _list(value, limit_items: int, limit_chars: int) -> list[str]:
    if isinstance(value, str):
        value = [part for part in re.split(r"\n+|(?:^|\s)[•\-\*]\s", value) if part.strip()]
    if not isinstance(value, list):
        return []
    return [item for item in (_s(v, limit_chars) for v in value) if item][:limit_items]


def _number(value) -> float | None:
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    if isinstance(value, str):
        cleaned = re.sub(r"[^\d.\-]", "", value.replace(",", ""))
        try:
            return float(cleaned) if cleaned not in {"", "-", ".", "-."} else None
        except ValueError:
            return None
    return None


def _picture_request(raw: dict) -> dict:
    return {"attachment": _s(raw.get("image_attachment"), 200), "url": _s(raw.get("image_url"), 2000),
            "query": _s(raw.get("image_query"), 120)}


def _infer_layout(raw: dict) -> str:
    if raw.get("chart"):
        return "chart"
    if raw.get("table"):
        return "table"
    if raw.get("stats"):
        return "stats"
    if raw.get("steps"):
        return "timeline"
    if raw.get("quote"):
        return "quote"
    if raw.get("left") or raw.get("right"):
        return "two_column"
    has_picture = any(raw.get(k) for k in ("image_query", "image_url", "image_attachment"))
    if has_picture:
        return "image" if (raw.get("bullets") or raw.get("text")) else "full_image"
    return "bullets"


def _slide(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    layout = str(raw.get("layout") or "").strip().lower().replace("-", "_").replace(" ", "_")
    layout = {"two_columns": "two_column", "comparison": "two_column", "picture": "image", "photo": "image",
              "process": "timeline", "steps": "timeline", "numbers": "stats", "statistics": "stats",
              "graph": "chart", "end": "closing", "thanks": "closing", "contents": "agenda"}.get(layout, layout)
    if layout not in LAYOUTS:
        layout = _infer_layout(raw)
    slide = {"layout": layout, "title": _s(raw.get("title"), 140), "subtitle": _s(raw.get("subtitle"), 240),
             "text": _s(raw.get("text"), 700), "bullets": _list(raw.get("bullets"), 14, 260),
             "notes": _s(raw.get("notes"), 4000), "caption": _s(raw.get("caption"), 200),
             "picture": _picture_request(raw)}
    for side in ("left", "right"):
        column = raw.get(side) if isinstance(raw.get(side), dict) else {}
        slide[side] = {"heading": _s(column.get("heading"), 80), "bullets": _list(column.get("bullets"), 8, 200)}
    slide["quote"] = _s(raw.get("quote"), 400)
    slide["attribution"] = _s(raw.get("attribution"), 120)
    slide["stats"] = [{"value": _s(s.get("value"), 16), "label": _s(s.get("label"), 90)}
                      for s in (raw.get("stats") or []) if isinstance(s, dict) and s.get("value")][:4]
    slide["steps"] = [{"label": _s(s.get("label"), 40), "text": _s(s.get("text"), 150)}
                      for s in (raw.get("steps") or []) if isinstance(s, dict) and (s.get("label") or s.get("text"))][:6]
    table = raw.get("table") if isinstance(raw.get("table"), dict) else {}
    columns = _list(table.get("columns"), 6, 40)
    rows = [[_s(cell, 90) for cell in row[:len(columns) or 6]] for row in (table.get("rows") or [])
            if isinstance(row, list)][:12]
    slide["table"] = {"columns": columns, "rows": rows} if (columns and rows) else None
    chart = raw.get("chart") if isinstance(raw.get("chart"), dict) else {}
    categories = _list(chart.get("categories"), 12, 40)
    series = []
    for item in (chart.get("series") or [])[:4]:
        if isinstance(item, dict) and isinstance(item.get("values"), list):
            values = [_number(v) for v in item["values"][:len(categories)]]
            if categories and any(v is not None for v in values):
                series.append({"name": _s(item.get("name"), 40) or "Series",
                               "values": [v if v is not None else 0.0 for v in values] +
                                         [0.0] * (len(categories) - len(values))})
    kind = str(chart.get("type") or "bar").lower()
    slide["chart"] = ({"type": kind if kind in {"bar", "column", "hbar", "line", "pie", "doughnut"} else "bar",
                       "categories": categories, "series": series, "unit": _s(chart.get("unit"), 20)}
                      if series else None)
    # A layout whose content is missing becomes the layout its content allows.
    needs = {"chart": "chart", "table": "table", "stats": "stats", "timeline": "steps", "quote": "quote"}
    if layout in needs and not slide[needs[layout]]:
        slide["layout"] = "bullets"
    if layout == "two_column" and not (slide["left"]["bullets"] or slide["right"]["bullets"]):
        slide["layout"] = "bullets"
    return slide


def normalise(deck: dict) -> dict:
    """A deck description made safe to draw: known layouts and themes, bounded text, a title slide first."""
    if not isinstance(deck, dict):
        deck = {}
    theme = str(deck.get("theme") or "clocktower").strip().lower()
    out = {"title": _s(deck.get("title"), 140) or "Untitled", "subtitle": _s(deck.get("subtitle"), 240),
           "author": _s(deck.get("author"), 80), "theme": theme if theme in THEMES else "clocktower",
           "sources": [], "slides": []}
    out["sources"], out["dropped_sources"] = real_sources(deck.get("sources"), 40)
    slides = [s for s in (_slide(raw) for raw in (deck.get("slides") or [])) if s]
    for slide in slides:                 # a content slide without a title would show an empty heading and its rule
        if not slide["title"] and slide["layout"] in {"agenda", "bullets", "two_column", "image", "stats", "timeline",
                                                       "table", "chart"}:
            headings = [slide[side]["heading"] for side in ("left", "right")
                        if slide["layout"] == "two_column" and slide[side]["heading"]]
            slide["title"] = " and ".join(headings) or ("Agenda" if slide["layout"] == "agenda" else out["title"])
    if not slides or slides[0]["layout"] != "title":
        slides.insert(0, {**_slide({"layout": "title"}), "title": out["title"], "subtitle": out["subtitle"]})
    elif not slides[0]["title"]:
        slides[0]["title"] = out["title"]
    # Too many points for one slide: continue them on the next, instead of shrinking them to dust.
    expanded: list[dict] = []
    for slide in slides:
        if slide["layout"] in {"bullets", "image"} and len(slide["bullets"]) > MAX_BULLETS:
            chunks = [slide["bullets"][i:i + 6] for i in range(0, len(slide["bullets"]), 6)]
            for n, chunk in enumerate(chunks):
                part = {**slide, "bullets": chunk}
                if n:
                    part = {**part, "layout": "bullets", "title": f"{slide['title']} (continued)", "text": "",
                            "picture": {"attachment": "", "url": "", "query": ""}}
                expanded.append(part)
        else:
            expanded.append({**slide, "bullets": slide["bullets"][:MAX_BULLETS]})
    out["slides"] = expanded[:MAX_SLIDES]
    return out


def picture_requests(deck: dict) -> dict[int, dict]:
    """The pictures each slide asks for, by slide index, with what the slide is about (for judging them)."""
    requests = {}
    for i, s in enumerate(deck["slides"]):
        if any(s["picture"].values()):
            about = s["title"] or deck["title"]
            detail = s["text"] or s["caption"] or "; ".join(s["bullets"][:2])
            requests[i] = {**s["picture"], "context": f"{about}. {detail}".strip(". ") if detail else about}
    return requests


MADE_SUFFIXES = re.compile(r"(\.(pptx?|docx?|xlsx?|csv|html?|eml|ics|pdf|txt|md))+$", re.I)
PLACEHOLDER_HOST = re.compile(r"^(?:[^/]*\.)?(?:example\.(?:com|org|net)|[^/]*\.(?:example|invalid|test)|localhost)"
                              r"(?::\d+)?(?:/|$)", re.I)


def safe_filename(title: str) -> str:
    """A file name from a title (or a name the model gave, with or without an extension): always one `.pptx`."""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", title or "Presentation")
    stem = MADE_SUFFIXES.sub("", re.sub(r"\s+", " ", stem).strip())
    stem = stem.strip(" .")[:80] or "Presentation"
    return f"{stem}.pptx"


def real_sources(raw, limit: int) -> tuple[list[dict], int]:
    """Sources as {title, url}, and how many were left out because their address is a placeholder (example.com and
    the like): a model sometimes invents those, and a citation to nowhere is worse than none."""
    kept, dropped = [], 0
    for source in (raw if isinstance(raw, list) else [])[:limit]:
        if isinstance(source, dict) and (source.get("url") or source.get("title")):
            item = {"title": _s(source.get("title"), 160), "url": _s(source.get("url"), 400)}
        elif isinstance(source, str) and source.strip():
            item = {"title": "", "url": _s(source, 400)}
        else:
            continue
        if item["url"] and PLACEHOLDER_HOST.match(re.sub(r"^[a-z]+://", "", item["url"], flags=re.I)):
            dropped += 1
            continue
        kept.append(item)
    return kept, dropped


# -- drawing -----------------------------------------------------------------------------------------------------------
def _rgb(hex_colour: str) -> RGBColor:
    return RGBColor.from_string(hex_colour)


def _luminance(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _on(fill: str, theme: Theme) -> str:
    """Readable text colour on a fill."""
    return "111111" if _luminance(fill) > 0.55 else "FFFFFF"


def fit_size(paragraphs: list[str], width: float, height: float, *, start: int, minimum: int,
             avg: float = 0.5, leading: float = 1.2, gap: float = 0.45) -> int:
    """The largest font size (pt) at which the paragraphs should fit the box (a careful estimate)."""
    paragraphs = [p for p in paragraphs if p] or [""]
    for size in range(start, minimum - 1, -1):
        per_line = max(6, int(width * 72 / (size * avg)))
        lines = sum(max(1, math.ceil(len(p) / per_line)) for p in paragraphs)
        needed = (lines * size * leading + (len(paragraphs) - 1) * size * gap) / 72
        if needed <= height:
            return size
    return minimum


class _Painter:
    def __init__(self, theme: Theme, deck_title: str):
        self.t = theme
        self.deck_title = deck_title
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        self.blank = self.prs.slide_layouts[6]
        self.number = 0

    # primitives
    def new(self, bg: str | None = None):
        slide = self.prs.slides.add_slide(self.blank)
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = _rgb(bg or self.t.bg)
        self.number += 1
        return slide

    def box(self, slide, x, y, w, h, fill: str, *, shape=MSO_SHAPE.RECTANGLE, radius: float | None = None,
            alpha: float | None = None, line: str | None = None):
        item = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        item.shadow.inherit = False
        item.fill.solid()
        item.fill.fore_color.rgb = _rgb(fill)
        if line:
            item.line.color.rgb = _rgb(line)
            item.line.width = Pt(1)
        else:
            item.line.fill.background()
        if radius is not None and len(item.adjustments):
            item.adjustments[0] = radius
        if alpha is not None:
            colour = item._element.spPr.find(qn("a:solidFill"))[0]
            colour.append(colour.makeelement(qn("a:alpha"), {"val": str(int(alpha * 100000))}))
        return item

    def text(self, slide, x, y, w, h, paragraphs, *, size: int, colour: str | None = None, font: str | None = None,
             bold=False, italic=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, bullets=False,
             gap: float = 0.45, spacing: float = 1.08, bullet_colour: str | None = None):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        frame = box.text_frame
        frame.word_wrap = True
        frame.auto_size = MSO_AUTO_SIZE.NONE
        frame.vertical_anchor = anchor
        frame.margin_left = frame.margin_right = Inches(0.04)
        frame.margin_top = frame.margin_bottom = Inches(0.02)
        if isinstance(paragraphs, str):
            paragraphs = [paragraphs]
        for i, content in enumerate(paragraphs or [""]):
            paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            paragraph.alignment = align
            paragraph.line_spacing = spacing
            paragraph.space_after = Pt(size * gap) if i < len(paragraphs) - 1 else Pt(0)
            run = paragraph.add_run()
            run.text = content
            run.font.size = Pt(size)
            run.font.name = font or self.t.body_font
            run.font.bold = bold
            run.font.italic = italic
            run.font.color.rgb = _rgb(colour or self.t.text)
            if bullets:
                self._bullet(paragraph, bullet_colour or self.t.accent, size)
        return box

    @staticmethod
    def _bullet(paragraph, colour: str, size: int) -> None:
        properties = paragraph._p.get_or_add_pPr()
        indent = int(Inches(0.22 + size / 160))
        properties.set("marL", str(indent))
        properties.set("indent", str(-indent))
        clr = properties.makeelement(qn("a:buClr"), {})
        clr.append(clr.makeelement(qn("a:srgbClr"), {"val": colour}))
        properties.append(clr)
        properties.append(properties.makeelement(qn("a:buSzPct"), {"val": "90000"}))
        properties.append(properties.makeelement(qn("a:buFont"), {"typeface": "Arial"}))
        properties.append(properties.makeelement(qn("a:buChar"), {"char": "•"}))

    def picture(self, slide, picture: Picture, x, y, w, h):
        """Place a picture so it fills the box, cropping the overflow evenly (never stretching it)."""
        shape = slide.shapes.add_picture(io.BytesIO(picture.data), Inches(x), Inches(y), Inches(w), Inches(h))
        ratio, box = picture.width / picture.height, w / h
        if ratio > box:
            cut = (1 - box / ratio) / 2
            shape.crop_left = shape.crop_right = cut
        else:
            cut = (1 - ratio / box) / 2
            shape.crop_top = shape.crop_bottom = cut
        return shape

    def credit(self, slide, picture: Picture, x, y, w, *, colour: str | None = None, align=PP_ALIGN.LEFT):
        if picture.credit:
            self.text(slide, x, y, w, 0.28, _s(picture.credit, 160), size=8, colour=colour or self.t.muted,
                      align=align)

    def chrome(self, slide, title: str, *, on: str | None = None):
        """The title and footer every content slide shares."""
        t = self.t
        size = fit_size([title], W - 2 * MARGIN, 0.9, start=32, minimum=22, avg=0.55)
        self.text(slide, MARGIN, 0.42, W - 2 * MARGIN, 0.95, title, size=size, font=t.title_font, bold=True,
                  colour=on or t.text, anchor=MSO_ANCHOR.BOTTOM)
        self.box(slide, MARGIN, 1.45, 1.0, 0.06, t.accent)
        self.footer(slide)

    def footer(self, slide, colour: str | None = None):
        t = self.t
        self.text(slide, MARGIN, H - 0.48, 8.5, 0.3, _s(self.deck_title, 90), size=10, colour=colour or t.muted)
        self.text(slide, W - MARGIN - 1.2, H - 0.48, 1.2, 0.3, str(self.number), size=10,
                  colour=colour or t.muted, align=PP_ALIGN.RIGHT)

    def notes(self, slide, notes: str):
        if notes:
            slide.notes_slide.notes_text_frame.text = notes

    def bullets_box(self, slide, x, y, w, h, lead: str, bullets: list[str], *, start=26, minimum=13):
        """A lead sentence (if any) and bullet points, sized together to fit."""
        t = self.t
        lead_h = 0.0
        size = fit_size(([lead] if lead else []) + bullets, w - 0.45, h, start=start, minimum=minimum)
        if lead:
            lead_size = min(size + 2, 28)
            per_line = max(6, int((w - 0.1) * 72 / (lead_size * 0.53)))
            lead_h = min(h * 0.5, math.ceil(len(lead) / per_line) * lead_size * 1.32 / 72 + 0.22)
            self.text(slide, x, y, w, lead_h, lead, size=lead_size, colour=t.muted, italic=True)
            size = fit_size(bullets, w - 0.45, h - lead_h, start=size, minimum=minimum)
        if bullets:
            self.text(slide, x, y + lead_h, w, h - lead_h, bullets, size=size, bullets=True, gap=0.55)

    # layouts
    def title_slide(self, s: dict, picture: Picture | None, deck: dict, *, closing: bool = False):
        t = self.t
        slide = self.new()
        self.box(slide, 9.6, -2.2, 6.0, 6.0, t.panel, shape=MSO_SHAPE.OVAL)
        self.box(slide, 11.3, 4.6, 3.2, 3.2, t.panel, shape=MSO_SHAPE.OVAL, alpha=0.6)
        width = 6.3 if picture else 10.2
        if picture:
            self.picture(slide, picture, 7.35, 0, W - 7.35, H)
            self.box(slide, 7.35, 0, 0.08, H, t.accent)
            self.credit(slide, picture, 7.6, H - 0.42, W - 7.85, colour="FFFFFF" if not t.dark else t.muted)
        self.box(slide, MARGIN, 2.05, 0.09, 2.9, t.accent)
        kicker = deck.get("author") if not closing else ""
        if kicker:
            self.text(slide, MARGIN + 0.35, 1.45, width, 0.4, kicker.upper(), size=12, colour=t.accent, bold=True)
        title = s["title"] or deck["title"]
        size = fit_size([title], width, 1.9, start=46 if not closing else 40, minimum=26, avg=0.56, leading=1.1)
        self.text(slide, MARGIN + 0.35, 1.95, width, 2.0, title, size=size, font=t.title_font, bold=True,
                  anchor=MSO_ANCHOR.BOTTOM, spacing=0.98)
        subtitle = s["subtitle"] or s["text"] or (deck.get("subtitle") if not closing else "")
        if subtitle:
            self.text(slide, MARGIN + 0.35, 4.1, width, 1.3, subtitle,
                      size=fit_size([subtitle], width, 1.2, start=20, minimum=13), colour=t.muted)
        if closing and s["bullets"]:
            self.text(slide, MARGIN + 0.35, 5.2, width, 1.6, s["bullets"][:4], size=14, colour=t.muted,
                      bullets=True)
        return slide

    def agenda(self, s: dict):
        t = self.t
        slide = self.new()
        self.chrome(slide, s["title"] or "Agenda")
        items = s["bullets"][:10] or [s["text"]] if (s["bullets"] or s["text"]) else []
        columns = 2 if len(items) > 5 else 1
        per = math.ceil(len(items) / columns) if items else 1
        col_w = (W - 2 * MARGIN - 0.5 * (columns - 1)) / columns
        row_h = min(0.95, 4.9 / max(1, per))
        for i, item in enumerate(items):
            col, row = divmod(i, per)
            x, y = MARGIN + col * (col_w + 0.5), 1.95 + row * row_h
            self.text(slide, x, y, 0.9, row_h, f"{i + 1:02d}", size=26, colour=t.accent, font=t.title_font,
                      bold=True, anchor=MSO_ANCHOR.MIDDLE)
            self.text(slide, x + 1.0, y, col_w - 1.0, row_h, item,
                      size=fit_size([item], col_w - 1.0, row_h - 0.1, start=20, minimum=12),
                      anchor=MSO_ANCHOR.MIDDLE)
        return slide

    def section(self, s: dict, index: int):
        t = self.t
        slide = self.new(t.panel)
        self.box(slide, -1.5, 4.2, 5.2, 5.2, t.bg, shape=MSO_SHAPE.OVAL, alpha=0.7)
        self.text(slide, MARGIN, 1.2, 4.0, 1.8, f"{index:02d}", size=88, colour=t.accent, font=t.title_font,
                  bold=True)
        title = s["title"] or "Section"
        self.text(slide, MARGIN, 3.0, W - 2 * MARGIN, 1.6, title,
                  size=fit_size([title], W - 2 * MARGIN, 1.5, start=44, minimum=26, avg=0.56), font=t.title_font,
                  bold=True)
        subtitle = s["subtitle"] or s["text"]
        if subtitle:
            self.text(slide, MARGIN, 4.65, W - 2 * MARGIN - 2, 1.2, subtitle,
                      size=fit_size([subtitle], W - 2 * MARGIN - 2, 1.1, start=20, minimum=13), colour=t.muted)
        self.footer(slide)
        return slide

    def bullets(self, s: dict):
        slide = self.new()
        self.chrome(slide, s["title"])
        self.bullets_box(slide, MARGIN, 1.85, W - 2 * MARGIN, 4.9, s["text"], s["bullets"])
        return slide

    def two_column(self, s: dict):
        t = self.t
        slide = self.new()
        self.chrome(slide, s["title"])
        lead_h = 0.0
        if s["text"]:
            lead_h = 0.75
            self.text(slide, MARGIN, 1.75, W - 2 * MARGIN, 0.7, s["text"],
                      size=fit_size([s["text"]], W - 2 * MARGIN, 0.65, start=18, minimum=12), colour=t.muted,
                      italic=True)
        col_w = (W - 2 * MARGIN - 0.4) / 2
        y, h = 1.9 + lead_h, 4.85 - lead_h
        everything = s["left"]["bullets"] + s["right"]["bullets"]
        size = fit_size(everything[:8], col_w - 0.9, (h - 1.1) * len(everything[:8]) / max(1, max(
            len(s["left"]["bullets"]), len(s["right"]["bullets"]))), start=20, minimum=12)
        for n, side in enumerate(("left", "right")):
            column = s[side]
            x = MARGIN + n * (col_w + 0.4)
            self.box(slide, x, y, col_w, h, t.panel, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.05)
            self.box(slide, x, y, col_w, 0.08, t.accent if n == 0 else t.accent2)
            if column["heading"]:
                self.text(slide, x + 0.35, y + 0.25, col_w - 0.7, 0.6, column["heading"], size=20,
                          colour=t.accent if n == 0 else t.accent2, font=t.title_font, bold=True)
            col_size = fit_size(column["bullets"], col_w - 1.0, h - 1.15, start=size, minimum=11)
            self.text(slide, x + 0.35, y + 0.95, col_w - 0.7, h - 1.15, column["bullets"], size=col_size,
                      bullets=True, gap=0.5, bullet_colour=t.accent if n == 0 else t.accent2)
        return slide

    def image(self, s: dict, picture: Picture):
        t = self.t
        slide = self.new()
        self.chrome(slide, s["title"])
        self.box(slide, MARGIN - 0.06, 1.79, 6.42, 4.42, t.panel, shape=MSO_SHAPE.RECTANGLE)
        self.picture(slide, picture, MARGIN, 1.85, 6.3, 4.3)
        caption = s["caption"]
        if caption:
            self.text(slide, MARGIN, 6.22, 6.3, 0.3, caption, size=11, colour=t.muted, italic=True)
        self.credit(slide, picture, MARGIN, 6.22 + (0.28 if caption else 0), 6.3)
        self.bullets_box(slide, 7.35, 1.85, W - 7.35 - MARGIN, 4.85, s["text"], s["bullets"], start=22, minimum=12)
        return slide

    def full_image(self, s: dict, picture: Picture):
        t = self.t
        slide = self.new()
        self.picture(slide, picture, 0, 0, W, H)
        self.box(slide, 0, H - 2.35, W, 2.35, t.bg if t.dark else "111111", alpha=0.78)
        self.box(slide, MARGIN, H - 2.05, 1.0, 0.06, t.accent)
        title = s["title"]
        if title:
            self.text(slide, MARGIN, H - 1.95, W - 2 * MARGIN, 0.85, title,
                      size=fit_size([title], W - 2 * MARGIN, 0.8, start=34, minimum=20, avg=0.56),
                      font=t.title_font, bold=True, colour="FFFFFF" if not t.dark else t.text)
        words = s["caption"] or s["text"]
        if words:
            self.text(slide, MARGIN, H - 1.1, W - 2 * MARGIN - 2.5, 0.7, words,
                      size=fit_size([words], W - 2 * MARGIN - 2.5, 0.65, start=16, minimum=11),
                      colour="DDDDDD" if not t.dark else t.muted)
        self.credit(slide, picture, W - MARGIN - 4.2, H - 0.42, 4.2, colour="BBBBBB", align=PP_ALIGN.RIGHT)
        return slide

    def quote(self, s: dict):
        t = self.t
        slide = self.new()
        self.box(slide, W - 4.4, -1.4, 5.6, 5.6, t.panel, shape=MSO_SHAPE.OVAL)
        self.text(slide, MARGIN + 0.1, 0.55, 2.2, 2.2, "“", size=160, colour=t.accent, font=t.title_font, bold=True)
        quote = s["quote"]
        self.text(slide, MARGIN + 0.9, 2.05, W - 2 * MARGIN - 1.8, 3.3, quote,
                  size=fit_size([quote], W - 2 * MARGIN - 1.8, 3.2, start=32, minimum=18, avg=0.5),
                  font=t.title_font, italic=True, anchor=MSO_ANCHOR.MIDDLE, spacing=1.12)
        if s["attribution"]:
            self.text(slide, MARGIN + 0.9, 5.45, W - 2 * MARGIN - 1.8, 0.5, f"— {s['attribution']}", size=18,
                      colour=t.accent2 if t.dark else t.accent, bold=True)
        self.footer(slide)
        return slide

    def stats(self, s: dict):
        t = self.t
        slide = self.new()
        self.chrome(slide, s["title"])
        items = s["stats"]
        gap = 0.35
        card_w = (W - 2 * MARGIN - gap * (len(items) - 1)) / len(items)
        y = 2.15 if not s["text"] else 2.0
        for i, item in enumerate(items):
            x = MARGIN + i * (card_w + gap)
            self.box(slide, x, y, card_w, 3.15, t.panel, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.06)
            self.box(slide, x + 0.35, y + 0.35, 0.7, 0.06, t.accent if i % 2 == 0 else t.accent2)
            value_size = fit_size([item["value"]], card_w - 0.7, 1.2, start=60, minimum=26, avg=0.58, leading=1.0)
            self.text(slide, x + 0.35, y + 0.55, card_w - 0.7, 1.35, item["value"], size=value_size,
                      colour=t.accent if i % 2 == 0 else t.accent2, font=t.title_font, bold=True,
                      anchor=MSO_ANCHOR.MIDDLE)
            if item["label"]:
                self.text(slide, x + 0.35, y + 1.95, card_w - 0.7, 1.05, item["label"],
                          size=fit_size([item["label"]], card_w - 0.7, 1.0, start=16, minimum=11))
        if s["text"]:
            self.text(slide, MARGIN, 5.5, W - 2 * MARGIN, 1.1, s["text"],
                      size=fit_size([s["text"]], W - 2 * MARGIN, 1.0, start=16, minimum=11), colour=t.muted)
        return slide

    def timeline(self, s: dict):
        t = self.t
        slide = self.new()
        self.chrome(slide, s["title"])
        steps = s["steps"]
        n = len(steps)
        span = W - 2 * MARGIN
        slot = span / n
        line_y = 2.75
        self.box(slide, MARGIN + slot / 2, line_y - 0.025, span - slot, 0.05, t.muted)
        sizes = [fit_size([st["text"]], slot - 0.3, 2.3, start=15, minimum=10) for st in steps if st["text"]]
        text_size = min(sizes) if sizes else 14
        for i, step in enumerate(steps):
            cx = MARGIN + slot * i + slot / 2
            colour = t.accent if i % 2 == 0 else t.accent2
            dot = self.box(slide, cx - 0.33, line_y - 0.33, 0.66, 0.66, colour, shape=MSO_SHAPE.OVAL)
            frame = dot.text_frame
            frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
            frame.paragraphs[0].alignment = PP_ALIGN.CENTER
            frame.vertical_anchor = MSO_ANCHOR.MIDDLE
            run = frame.paragraphs[0].add_run()
            run.text = str(i + 1)
            run.font.size, run.font.bold, run.font.name = Pt(16), True, t.title_font
            run.font.color.rgb = _rgb(_on(colour, t))
            if step["label"]:
                self.text(slide, cx - slot / 2 + 0.12, line_y + 0.55, slot - 0.24, 0.75, step["label"],
                          size=fit_size([step["label"]], slot - 0.24, 0.7, start=18, minimum=11, avg=0.55),
                          font=t.title_font, bold=True, align=PP_ALIGN.CENTER)
            if step["text"]:
                self.text(slide, cx - slot / 2 + 0.12, line_y + 1.35, slot - 0.24, 2.4, step["text"], size=text_size,
                          colour=t.muted, align=PP_ALIGN.CENTER)
        if s["text"]:
            self.text(slide, MARGIN, 1.7, W - 2 * MARGIN, 0.6, s["text"], size=15, colour=t.muted, italic=True)
        return slide

    def table(self, s: dict):
        t = self.t
        slide = self.new()
        self.chrome(slide, s["title"])
        columns, rows = s["table"]["columns"], s["table"]["rows"]
        top = 1.9 + (0.65 if s["text"] else 0)
        if s["text"]:
            self.text(slide, MARGIN, 1.75, W - 2 * MARGIN, 0.6, s["text"], size=15, colour=t.muted, italic=True)
        size = 15 if len(rows) <= 6 else 13 if len(rows) <= 9 else 11
        row_h = min(0.62, (H - top - 0.75) / (len(rows) + 1))
        frame = slide.shapes.add_table(len(rows) + 1, len(columns), Inches(MARGIN), Inches(top),
                                       Inches(W - 2 * MARGIN), Inches(row_h * (len(rows) + 1)))
        table = frame.table
        for r in range(len(rows) + 1):
            table.rows[r].height = Inches(row_h)
            for c in range(len(columns)):
                cell = table.cell(r, c)
                cell.text = columns[c] if r == 0 else (rows[r - 1][c] if c < len(rows[r - 1]) else "")
                cell.fill.solid()
                fill = t.accent if r == 0 else (t.panel if r % 2 else t.bg)
                cell.fill.fore_color.rgb = _rgb(fill)
                cell.margin_left = cell.margin_right = Inches(0.12)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                for paragraph in cell.text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.size = Pt(size)
                        run.font.name = t.title_font if r == 0 else t.body_font
                        run.font.bold = r == 0
                        run.font.color.rgb = _rgb(_on(fill, t) if r == 0 else t.text)
        return slide

    def chart(self, s: dict):
        t = self.t
        slide = self.new()
        self.chrome(slide, s["title"])
        spec = s["chart"]
        side = bool(s["text"] or s["bullets"])
        width = 8.1 if side else W - 2 * MARGIN
        data = CategoryChartData()
        data.categories = spec["categories"]
        for series in spec["series"]:
            data.add_series(series["name"], series["values"])
        kind = {"bar": XL_CHART_TYPE.COLUMN_CLUSTERED, "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
                "hbar": XL_CHART_TYPE.BAR_CLUSTERED, "line": XL_CHART_TYPE.LINE_MARKERS,
                "pie": XL_CHART_TYPE.PIE, "doughnut": XL_CHART_TYPE.DOUGHNUT}[spec["type"]]
        chart = slide.shapes.add_chart(kind, Inches(MARGIN), Inches(1.8), Inches(width), Inches(4.95), data).chart
        chart.has_title = False             # the slide's own title says what the chart shows
        chart.font.size = Pt(12)
        chart.font.name = t.body_font
        chart.font.color.rgb = _rgb(t.text)
        palette = [t.accent, t.accent2, t.muted, t.text]
        plot = chart.plots[0]
        round_chart = spec["type"] in {"pie", "doughnut"}
        chart.has_legend = round_chart or len(spec["series"]) > 1
        if chart.has_legend:
            chart.legend.position = XL_LEGEND_POSITION.BOTTOM
            chart.legend.include_in_layout = False
            chart.legend.font.color.rgb = _rgb(t.text)
        if round_chart:
            extra = ["%02X%02X%02X" % tuple(int(int(c[i:i + 2], 16) * 0.7 + int(t.bg[i:i + 2], 16) * 0.3)
                                            for i in (0, 2, 4)) for c in palette]
            for i, point in enumerate(plot.series[0].points):
                point.format.fill.solid()
                point.format.fill.fore_color.rgb = _rgb((palette + extra)[i % 8])
            plot.has_data_labels = True
            labels = plot.data_labels
            labels.show_percentage = True
            labels.show_value = False
            labels.show_category_name = False
            labels.font.size = Pt(13)
            labels.font.bold = True
            labels.font.color.rgb = _rgb(t.text)
            if spec["type"] == "pie":
                labels.position = XL_LABEL_POSITION.OUTSIDE_END
        else:
            for i, series in enumerate(plot.series):
                colour = _rgb(palette[i % len(palette)])
                if spec["type"] == "line":
                    series.format.line.color.rgb = colour
                    series.format.line.width = Pt(3)
                    series.smooth = False
                else:
                    series.format.fill.solid()
                    series.format.fill.fore_color.rgb = colour
            try:
                chart.value_axis.major_gridlines.format.line.color.rgb = _rgb(t.panel)
                chart.value_axis.format.line.fill.background()
                chart.value_axis.tick_labels.font.color.rgb = _rgb(t.muted)
                chart.category_axis.tick_labels.font.color.rgb = _rgb(t.text)
                chart.category_axis.format.line.color.rgb = _rgb(t.muted)
                if spec["unit"]:
                    chart.value_axis.has_title = True
                    chart.value_axis.axis_title.text_frame.text = spec["unit"]
                    chart.value_axis.axis_title.text_frame.paragraphs[0].runs[0].font.color.rgb = _rgb(t.muted)
            except (AttributeError, ValueError, IndexError):
                pass
        if side:
            self.bullets_box(slide, MARGIN + width + 0.4, 1.95, W - 2 * MARGIN - width - 0.4, 4.7, s["text"],
                             s["bullets"], start=18, minimum=11)
        return slide

    def sources(self, sources: list[dict], credits: list[str]):
        t = self.t
        slide = self.new()
        self.chrome(slide, "Sources")
        lines = [f"{s['title']} — {s['url']}" if s["title"] and s["url"] else (s["title"] or s["url"])
                 for s in sources]
        blocks = lines + ([""] if lines and credits else []) + (["Pictures:"] + credits if credits else [])
        columns = 2 if len(blocks) > 9 else 1
        per = math.ceil(len(blocks) / columns)
        col_w = (W - 2 * MARGIN - 0.4 * (columns - 1)) / columns
        size = min(fit_size(blocks[i * per:(i + 1) * per], col_w, 4.9, start=14, minimum=8, avg=0.5)
                   for i in range(columns))
        for i in range(columns):
            chunk = [b for b in blocks[i * per:(i + 1) * per]]
            if chunk:
                self.text(slide, MARGIN + i * (col_w + 0.4), 1.85, col_w, 4.95, chunk, size=size, colour=t.muted,
                          gap=0.35)
        return slide


def build(deck: dict, pictures: dict[int, Picture] | None = None) -> tuple[bytes, dict]:
    """Draw a normalised deck. Returns the .pptx bytes and a short report of what was made."""
    pictures = pictures or {}
    theme = THEMES[deck["theme"]]
    painter = _Painter(theme, deck["title"])
    painter.prs.core_properties.title = deck["title"]
    painter.prs.core_properties.subject = deck.get("subtitle", "")
    painter.prs.core_properties.author = deck.get("author") or "Maria"
    layouts: Counter = Counter()
    used_pictures: list[Picture] = []
    section_number = 0
    for index, s in enumerate(deck["slides"]):
        picture = pictures.get(index)
        layout = s["layout"]
        if layout in {"image", "full_image"} and picture is None:
            layout = "bullets" if (s["bullets"] or s["text"]) else "section"
        if layout == "title":
            slide = painter.title_slide(s, picture, deck)
        elif layout == "closing":
            slide = painter.title_slide(s, picture, deck, closing=True)
        elif layout == "section":
            section_number += 1
            slide = painter.section(s, section_number)
        elif layout == "image":
            slide = painter.image(s, picture)
        elif layout == "full_image":
            slide = painter.full_image(s, picture)
        else:
            slide = getattr(painter, layout)(s)
        painter.notes(slide, s["notes"])
        layouts[layout] += 1
        if picture is not None and layout in {"title", "closing", "image", "full_image"}:
            used_pictures.append(picture)
    credits = [p.credit + (f" — {p.source}" if p.source and p.source not in p.credit else "")
               for p in used_pictures if p.credit]
    if deck["sources"] or credits:
        slide = painter.sources(deck["sources"], credits)
        layouts["sources"] += 1
    out = io.BytesIO()
    painter.prs.save(out)
    report = {"slides": len(painter.prs.slides), "pictures": len(used_pictures), "theme": deck["theme"],
              "layouts": dict(layouts)}
    return out.getvalue(), report
