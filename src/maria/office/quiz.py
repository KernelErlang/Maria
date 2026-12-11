"""Quizzes: questions with explanations, taken in the chat or as a self-contained page.

`normalise` turns whatever the model wrote into a bounded quiz whose answers are valid indices. `build_html` makes one
HTML file with its own small script, so the quiz works offline in any browser. Every piece of text is escaped, and the
quiz data is embedded as JSON that cannot close its script element, so nothing a web page or a model writes can run.
"""

from __future__ import annotations

import html
import json
import re

MAX_QUESTIONS = 40
KINDS = ("single", "multiple", "truefalse")


def _s(value, limit: int) -> str:
    text = value if isinstance(value, str) else ("" if value is None else str(value))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _indices(answer, options: list[str]) -> list[int]:
    """Answers given as the option's own text, a letter, or a number (counting from 1, or from 0 if a 0 appears).

    Text comes first: in "What is 2 + 2?" with options 3, 4, 5, 6, the answer "4" is the option 4, not the fourth."""
    items = answer if isinstance(answer, list) else [answer]
    lowered = [o.casefold() for o in options]
    exact: list[int] = []
    numbers: list[int] = []
    for item in items:
        if isinstance(item, bool):
            continue
        if isinstance(item, (int, float)):
            numbers.append(int(item))
            continue
        if not isinstance(item, str):
            continue
        token = item.strip()
        marked = re.match(r"^\(?([A-Fa-f]|\d{1,2})[).:]\s*\S", token)     # "B) Paris", "2. Paris"
        if token.casefold() in lowered:
            exact.append(lowered.index(token.casefold()))
        elif re.fullmatch(r"[A-Fa-f]", token) or (marked and marked.group(1).isalpha()):
            exact.append(ord((marked.group(1) if marked else token).upper()) - ord("A"))
        elif re.fullmatch(r"\d+", token) or marked:
            numbers.append(int(marked.group(1) if marked else token))
    if numbers and all(1 <= i <= len(options) for i in numbers) and 0 not in numbers:
        numbers = [i - 1 for i in numbers]           # 1-based, as people count
    return sorted({i for i in exact + numbers if 0 <= i < len(options)})


def _question(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    text = _s(raw.get("question") or raw.get("text"), 400)
    if not text:
        return None
    kind = str(raw.get("type") or "").lower().replace("-", "").replace("_", "").replace(" ", "")
    kind = {"truefalse": "truefalse", "tf": "truefalse", "boolean": "truefalse", "multiple": "multiple",
            "multi": "multiple", "checkbox": "multiple", "single": "single", "choice": "single",
            "mcq": "single"}.get(kind, "")
    answer = raw.get("answer", raw.get("answers", raw.get("correct")))
    if kind == "truefalse" or (not raw.get("options") and isinstance(answer, bool)):
        options = ["True", "False"]
        if isinstance(answer, str):
            answer = answer.strip().lower() in {"true", "t", "yes", "1"}
        correct = [0 if answer is True else 1] if isinstance(answer, bool) else _indices(answer, options)
        kind = "truefalse"
    else:
        options = [_s(o, 200) for o in (raw.get("options") or []) if _s(o, 200)][:6]
        if len(options) < 2:
            return None
        correct = _indices(answer, options)
        if not kind:
            kind = "multiple" if len(correct) > 1 else "single"
        if kind == "single":
            correct = correct[:1]
    if not correct:
        return None
    return {"type": kind, "question": text, "options": options, "answer": correct,
            "explanation": _s(raw.get("explanation"), 600)}


def normalise(quiz: dict) -> dict:
    if not isinstance(quiz, dict):
        quiz = {}
    questions = [q for q in (_question(raw) for raw in (quiz.get("questions") or [])) if q][:MAX_QUESTIONS]
    sources = []
    for source in (quiz.get("sources") or [])[:20]:
        if isinstance(source, dict) and (source.get("url") or source.get("title")):
            sources.append({"title": _s(source.get("title"), 160), "url": _s(source.get("url"), 400)})
    return {"title": _s(quiz.get("title"), 140) or "Quiz", "description": _s(quiz.get("description"), 400),
            "questions": questions, "sources": sources}


_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body{{margin:0;background:#0f0e17;color:#ede6d3;font:17px/1.55 Georgia,'Palatino Linotype',serif}}
main{{max-width:760px;margin:0 auto;padding:32px 20px 64px}}
h1{{font-weight:600;color:#e3c27c;margin:0 0 6px}} .lead{{color:#a39d8c;margin:0 0 24px}}
.q{{background:#1c1b29;border:1px solid #2e2c40;border-radius:12px;padding:16px 18px;margin:14px 0}}
.q h2{{font-size:17px;margin:0 0 10px}} .n{{color:#c9a45c;margin-right:6px}}
label{{display:flex;gap:10px;align-items:flex-start;padding:6px 8px;border-radius:8px;cursor:pointer}}
label:hover{{background:#26253a}} input{{margin-top:5px;accent-color:#c9a45c}}
.right{{background:#1f3a2a}} .wrong{{background:#4a1f26}} .why{{display:none;color:#cfc6b0;margin-top:8px;font-size:15px}}
.done .why{{display:block}} .hint{{color:#a39d8c;font-size:14px;margin:0 0 6px}}
button{{font:inherit;background:#c9a45c;color:#111;border:0;border-radius:8px;padding:9px 18px;cursor:pointer;margin-right:8px}}
button.ghost{{background:transparent;color:#e3c27c;border:1px solid #6b5b3a}} #score{{font-size:20px;color:#e3c27c;margin:18px 0}}
.sources{{color:#a39d8c;font-size:14px;margin-top:28px}} a{{color:#e3c27c}}
@media print{{body{{background:#fff;color:#000}} .q{{background:#fff;border-color:#999}} button{{display:none}}}}
</style></head><body><main>
<h1>{title}</h1>{description}
<form id="quiz">{questions}</form>
<div id="score" aria-live="polite"></div>
<button type="button" id="check">Check my answers</button><button type="button" class="ghost" id="again">Try again</button>
{sources}
<p class="lead" style="margin-top:28px;font-size:13px">Made by Maria.</p>
</main>
<script id="answers" type="application/json">{answers}</script>
<script>
(function () {{
  var answers = JSON.parse(document.getElementById('answers').textContent);
  var form = document.getElementById('quiz');
  document.getElementById('check').onclick = function () {{
    var right = 0;
    answers.forEach(function (correct, q) {{
      var box = document.getElementById('q' + q), picked = [];
      box.querySelectorAll('input').forEach(function (input, i) {{
        if (input.checked) picked.push(i);
        input.parentNode.className = correct.indexOf(i) >= 0 ? 'right' : (input.checked ? 'wrong' : '');
      }});
      if (picked.length === correct.length && picked.every(function (i) {{ return correct.indexOf(i) >= 0; }})) right++;
      box.classList.add('done');
    }});
    document.getElementById('score').textContent = 'You scored ' + right + ' of ' + answers.length + '.';
  }};
  document.getElementById('again').onclick = function () {{
    form.reset();
    form.querySelectorAll('label').forEach(function (l) {{ l.className = ''; }});
    form.querySelectorAll('.q').forEach(function (q) {{ q.classList.remove('done'); }});
    document.getElementById('score').textContent = '';
  }};
}})();
</script></body></html>
"""


def build_html(quiz: dict) -> bytes:
    e = html.escape
    blocks = []
    for n, q in enumerate(quiz["questions"]):
        kind = "checkbox" if q["type"] == "multiple" else "radio"
        hint = '<p class="hint">Choose every right answer.</p>' if q["type"] == "multiple" else ""
        options = "".join(f'<label><input type="{kind}" name="q{n}" value="{i}"><span>{e(o)}</span></label>'
                          for i, o in enumerate(q["options"]))
        why = f'<div class="why">{e(q["explanation"])}</div>' if q["explanation"] else '<div class="why"></div>'
        blocks.append(f'<div class="q" id="q{n}"><h2><span class="n">{n + 1}.</span>{e(q["question"])}</h2>'
                      f'{hint}{options}{why}</div>')
    sources = ""
    if quiz["sources"]:
        items = "".join(f'<li>{e(s["title"] or s["url"])}'
                        + (f' — <a href="{e(s["url"])}" rel="noopener noreferrer">{e(s["url"])}</a>'
                           if re.match(r"^https?://", s["url"] or "") else "") + "</li>" for s in quiz["sources"])
        sources = f'<div class="sources"><strong>Sources</strong><ul>{items}</ul></div>'
    answers = json.dumps([q["answer"] for q in quiz["questions"]]).replace("<", "\\u003c")
    page = _PAGE.format(title=e(quiz["title"]),
                        description=f'<p class="lead">{e(quiz["description"])}</p>' if quiz["description"] else "",
                        questions="".join(blocks), sources=sources, answers=answers)
    return page.encode("utf-8")


def for_chat(quiz: dict) -> dict:
    """What the chat needs to let the user take the quiz there (answers included: it is their own quiz)."""
    return {"title": quiz["title"], "description": quiz["description"], "questions": quiz["questions"]}
