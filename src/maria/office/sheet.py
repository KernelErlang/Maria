"""Spreadsheets (.xlsx): tables with a styled header, real numbers and dates, safe formulas, totals and a chart.

What a model writes may come from web pages, so a formula is kept only if it uses plain cell references, numbers,
operators and a short list of harmless functions (SUM, AVERAGE, ...). Anything else (HYPERLINK, WEBSERVICE, external
links, DDE commands like `=cmd|...`) is written as plain text, which a spreadsheet never runs. Text that merely starts
with = + - @ is written as text too.
"""

from __future__ import annotations

from datetime import date, datetime
import io
import re

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name

from maria.office.slides import THEMES, _s

SAFE_FUNCTIONS = frozenset("""SUM AVERAGE MIN MAX COUNT COUNTA COUNTBLANK ROUND ROUNDUP ROUNDDOWN ABS MEDIAN MODE PRODUCT
SUMIF SUMIFS COUNTIF COUNTIFS AVERAGEIF AVERAGEIFS IF IFS IFERROR AND OR NOT LEN UPPER LOWER PROPER TRIM CONCAT
CONCATENATE LEFT RIGHT MID TEXT VALUE INT MOD POWER SQRT STDEV VAR LARGE SMALL RANK PERCENTILE TODAY YEAR MONTH DAY
DATE EOMONTH NETWORKDAYS VLOOKUP HLOOKUP XLOOKUP INDEX MATCH""".split())
_TOKEN = re.compile(r"""\s*(?:(?P<func>[A-Z][A-Z0-9.]*)\s*\(|(?P<ref>\$?[A-Z]{1,3}\$?\d{1,7}(?::\$?[A-Z]{1,3}\$?\d{1,7})?)
                        |(?P<num>\d+(?:\.\d+)?%?)|(?P<str>"[^"|]{0,200}")|(?P<op><>|<=|>=|[-+*/^&=<>(),:;%]))""",
                    re.X)
_NUMBER = re.compile(r"^\s*(?P<sign>-)?(?P<cur>[$€£₹¥])?\s*(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
                     r"\s*(?P<pct>%)?\s*$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def safe_formula(text: str) -> bool:
    """True when a formula uses only references, numbers, operators, quoted text and harmless functions."""
    body = text[1:]
    if not body.strip() or len(body) > 400 or "!" in body or "[" in body or "|" in body:
        return False
    position = 0
    while position < len(body):
        match = _TOKEN.match(body, position)
        if not match or match.end() == position:
            return False
        if match.group("func") and match.group("func") not in SAFE_FUNCTIONS:
            return False
        position = match.end()
    return True


def _cell(value):
    """('number'|'date'|'formula'|'text', value, number format or None)."""
    if isinstance(value, bool):
        return "text", "TRUE" if value else "FALSE", None
    if isinstance(value, (int, float)):
        return "number", value, None
    text = _s(value, 2000)
    if not text:
        return "blank", "", None
    if text.startswith("="):
        return ("formula", text, None) if safe_formula(text) else ("text", text, None)
    number = _NUMBER.match(text)
    if number:
        amount = float(number.group("num").replace(",", "")) * (-1 if number.group("sign") else 1)
        if number.group("pct"):
            return "number", amount / 100, "0.0%"
        if number.group("cur"):
            return "number", amount, f'"{number.group("cur")}"#,##0.00'
        if "," not in number.group("num"):
            return "number", amount, None
        decimals = len(number.group("num").partition(".")[2])  # "#,##0.##" would leave a stray point in Excel
        return "number", amount, "#,##0" + ("." + "0" * decimals if decimals else "")
    if _DATE.match(text):
        try:
            return "date", date.fromisoformat(text), "yyyy-mm-dd"
        except ValueError:
            pass
    return "text", text, None


def _sheet_name(name: str, taken: set[str]) -> str:
    clean = re.sub(r"\s+", " ", re.sub(r"[\[\]:*?/\\']", " ", name or "Sheet")).strip()[:31] or "Sheet"
    candidate, n = clean, 2
    while candidate.casefold() in taken:
        suffix = f" {n}"
        candidate, n = clean[:31 - len(suffix)] + suffix, n + 1
    taken.add(candidate.casefold())
    return candidate


def normalise(book: dict) -> dict:
    book = book if isinstance(book, dict) else {}
    theme = str(book.get("theme") or "ivory").strip().lower()
    sheets, taken = [], set()
    for raw in (book.get("sheets") or [])[:12]:
        if not isinstance(raw, dict):
            continue
        columns = [_s(c, 80) for c in (raw.get("columns") or [])][:40]
        rows = [list(row[:len(columns) or 40]) for row in (raw.get("rows") or []) if isinstance(row, list)][:5000]
        if not columns and not rows:
            continue
        chart = raw.get("chart") if isinstance(raw.get("chart"), dict) else None
        sheets.append({"name": _sheet_name(_s(raw.get("name"), 40), taken), "columns": columns, "rows": rows,
                       "totals": bool(raw.get("totals")), "notes": _s(raw.get("notes"), 1000), "chart": chart})
    return {"title": _s(book.get("title"), 160) or "Workbook", "theme": theme if theme in THEMES else "ivory",
            "sheets": sheets}


def build(book: dict) -> tuple[bytes, dict]:
    theme = THEMES[book["theme"]]
    out = io.BytesIO()
    workbook = xlsxwriter.Workbook(out, {"in_memory": True, "strings_to_formulas": False,
                                         "strings_to_urls": False, "strings_to_numbers": False})
    workbook.set_properties({"title": book["title"], "author": "Maria"})
    header = workbook.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": f"#{theme.accent}",
                                  "border": 1, "border_color": "#D0D0D0", "valign": "vcenter", "text_wrap": True,
                                  "font_name": "Calibri"})
    plain = workbook.add_format({"border": 1, "border_color": "#E3E3E3", "valign": "top", "font_name": "Calibri"})
    total = workbook.add_format({"bold": True, "top": 2, "font_name": "Calibri"})
    formats: dict[str, object] = {}

    def fmt(number_format: str | None, *, bold=False):
        key = f"{number_format}|{bold}"
        if key not in formats:
            spec = {"border": 1, "border_color": "#E3E3E3", "font_name": "Calibri", "bold": bold}
            if number_format:
                spec["num_format"] = number_format
            formats[key] = workbook.add_format(spec)
        return formats[key]

    report = {"sheets": 0, "rows": 0, "formulas": 0, "neutralised": 0, "charts": 0}
    for sheet in book["sheets"]:
        ws = workbook.add_worksheet(sheet["name"])
        columns, rows = sheet["columns"], sheet["rows"]
        width = max([len(columns)] + [len(r) for r in rows])
        widths = [len(c) + 2 for c in columns] + [8] * (width - len(columns))
        numeric = [True] * width
        sums: list[float | None] = [0.0] * width  # None once a column holds a formula she cannot add up herself
        shown: list[str | None] = [None] * width  # each column's number format, for its total
        top = 0
        if columns:
            for c, name in enumerate(columns):
                ws.write_string(0, c, name, header)
            ws.set_row(0, 22)
            top = 1
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                kind, content, number_format = _cell(value)
                where = (top + r, c)
                if kind == "number":
                    ws.write_number(*where, content, fmt(number_format))
                    if sums[c] is not None:
                        sums[c] += content
                    shown[c] = shown[c] or number_format
                elif kind == "date":
                    ws.write_datetime(*where, datetime(content.year, content.month, content.day), fmt(number_format))
                elif kind == "formula":
                    ws.write_formula(*where, content, plain)
                    report["formulas"] += 1
                    sums[c] = None
                elif kind == "blank":
                    ws.write_blank(*where, None, plain)
                else:
                    ws.write_string(*where, content, plain)
                    if isinstance(value, str) and value.strip().startswith("="):
                        report["neutralised"] += 1
                if kind not in {"number", "formula", "blank"}:
                    numeric[c] = False
                widths[c] = max(widths[c], min(60, len(str(content)) + 2))
        last = top + len(rows) - 1
        if sheet["totals"] and rows:
            ws.write_string(last + 1, 0, "Total", total)
            for c in range(1, width):
                if numeric[c]:
                    column = xl_col_to_name(c)
                    # The sum is stored with its result too, so viewers that do not recalculate show it rightly.
                    look = total if not shown[c] else workbook.add_format(
                        {"bold": True, "top": 2, "font_name": "Calibri", "num_format": shown[c]})
                    ws.write_formula(last + 1, c, f"=SUM({column}{top + 1}:{column}{last + 1})", look,
                                     round(sums[c], 10) if sums[c] is not None else 0)
        for c, w in enumerate(widths):
            ws.set_column(c, c, w)
        # Printing: across the page, one page wide, the header row repeated on every page.
        ws.set_landscape()
        ws.fit_to_pages(1, 0)
        if columns:
            ws.repeat_rows(0)
        if columns:
            ws.freeze_panes(1, 0)
            if rows:
                ws.autofilter(0, 0, last, width - 1)
        if sheet["notes"]:
            ws.write_string(last + (3 if sheet["totals"] else 2), 0, sheet["notes"],
                            workbook.add_format({"italic": True, "font_color": "#6B6B74"}))
        chart_spec = sheet["chart"]
        if chart_spec and columns and rows:
            kind = {"bar": "column", "column": "column", "hbar": "bar", "line": "line", "pie": "pie",
                    "doughnut": "doughnut"}.get(str(chart_spec.get("type") or "bar").lower(), "column")

            def index_of(ref):
                if isinstance(ref, int) and 0 <= ref < len(columns):
                    return ref
                if isinstance(ref, str) and ref in columns:
                    return columns.index(ref)
                return None
            category = index_of(chart_spec.get("category_column", 0))
            values = [i for i in (index_of(v) for v in (chart_spec.get("value_columns") or [])) if i is not None]
            values = [i for i in values if numeric[i]] or [i for i in range(1, width) if numeric[i]][:3]
            if category is not None and values:
                chart = workbook.add_chart({"type": kind})
                palette = [theme.accent, theme.accent2, theme.muted, theme.text]
                for n, v in enumerate(values[:4] if kind not in {"pie", "doughnut"} else values[:1]):
                    series = {"name": [sheet["name"], 0, v], "categories": [sheet["name"], 1, category, last, category],
                              "values": [sheet["name"], 1, v, last, v]}
                    if kind not in {"pie", "doughnut"}:
                        series["fill" if kind != "line" else "line"] = {"color": f"#{palette[n % 4]}"}
                    chart.add_series(series)
                chart.set_title({"name": _s(chart_spec.get("title"), 80) or sheet["name"]})
                chart.set_legend({"position": "bottom"})
                ws.insert_chart(1, width + 1, chart, {"x_scale": 1.3, "y_scale": 1.2})
                report["charts"] += 1
        report["sheets"] += 1
        report["rows"] += len(rows)
    workbook.close()
    return out.getvalue(), report

