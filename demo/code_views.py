"""Read-only pages for the back-end sections of the video (demo only).

The auto-player cannot drive GitHub or a terminal, so the demo server shows the same things itself:
  /__demo/readme   the README's project-layout table
  /__demo/code     a real source file with line numbers and a highlighted block (?file=...&lines=151-152)
  /__demo/gitlog   the real `git log --oneline` of this project
  /__demo/tests    the real output of `pytest -q` (run when the demo starts)
  /__demo/prefs    the two saved-preference files, and only those two
Everything is read from the project on disk, so these pages never drift from the code.
"""
from __future__ import annotations

import html
import io
import keyword
import re
import subprocess
import sys
import threading
import tokenize
from pathlib import Path

from flask import Response, abort, request

ROOT = Path(__file__).resolve().parent.parent
CODE_FILES = {"README.md"} | {f"pilates_tool/{p.name}" for p in (ROOT / "pilates_tool").glob("*.py")}
PREFERENCE_FILES = ("feedback_active-voice.md", "feedback_oxford-commas.md")

STYLE = """
<style>
  body { margin: 0; background: #f6f8fa; color: #1f2328; font: 16px/1.5 "Segoe UI", system-ui, sans-serif; }
  .bar { background: #ffffff; border-bottom: 1px solid #d0d7de; padding: 12px 24px; font-weight: 600; }
  .bar small { color: #656d76; font-weight: 400; margin-left: 10px; }
  .wrap { max-width: 1100px; margin: 22px auto 60vh; padding: 0 24px; }
  pre, code { font-family: Consolas, "Cascadia Mono", monospace; }
  .code { background: #fff; border: 1px solid #d0d7de; border-radius: 8px; padding: 10px 0; font-size: 16px; }
  .ln { display: flex; white-space: pre; line-height: 1.55; }
  .no { flex: none; width: 64px; padding-right: 16px; text-align: right; color: #8c959f; user-select: none; }
  .tx { flex: 1; padding-right: 16px; }
  #focus { background: #fff8c5; border-top: 1px solid #eac54f; border-bottom: 1px solid #eac54f; margin: 2px 0; }
  .k { color: #cf222e; } .s { color: #0a3069; } .c { color: #6e7781; font-style: italic; } .n { color: #0550ae; }
  .d { color: #8250df; }
  table { border-collapse: collapse; width: 100%; background: #fff; }
  th, td { border: 1px solid #d0d7de; padding: 10px 14px; text-align: left; }
  th { background: #f6f8fa; }
  .term { background: #0d1117; color: #e6edf3; border-radius: 8px; padding: 18px 22px; font-size: 17px; line-height: 1.6; white-space: pre-wrap; }
  .term .p { color: #7ee787; } .term .ok { color: #7ee787; font-weight: 700; }
  .card { background: #fff; border: 1px solid #d0d7de; border-radius: 8px; margin: 0 0 22px; }
  .card h3 { margin: 0; padding: 10px 18px; border-bottom: 1px solid #d0d7de; font: 600 15px Consolas, monospace; background: #f6f8fa; }
  .card pre { margin: 0; padding: 14px 18px; white-space: pre-wrap; font-size: 15.5px; }
</style>
"""


def page(title: str, subtitle: str, body: str, script: str = "") -> Response:
    text = (f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{html.escape(title)}</title>{STYLE}<body>"
            f"<div class='bar'>{html.escape(title)}<small>{html.escape(subtitle)}</small></div>"
            f"<div class='wrap'>{body}</div><script>{script}</script></body></html>")
    return Response(text, mimetype="text/html")


# ------------------------------------------------------------------ Python highlighting
def highlight_python(source: str) -> list[str]:
    """One HTML string per source line, with keywords, strings, comments, and numbers colored."""
    lines = source.split("\n")
    marks: list[list[tuple[int, int, str]]] = [[] for _ in lines]
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            kind = None
            if tok.type == tokenize.COMMENT:
                kind = "c"
            elif tok.type == tokenize.STRING:
                kind = "s"
            elif tok.type == tokenize.NUMBER:
                kind = "n"
            elif tok.type == tokenize.NAME and keyword.iskeyword(tok.string):
                kind = "k"
            if not kind:
                continue
            (r1, c1), (r2, c2) = tok.start, tok.end
            for row in range(r1, r2 + 1):
                if row - 1 >= len(lines):
                    break
                start = c1 if row == r1 else 0
                end = c2 if row == r2 else len(lines[row - 1])
                marks[row - 1].append((start, end, kind))
    except (tokenize.TokenError, IndentationError):
        pass
    out = []
    for text, spans in zip(lines, marks):
        pieces, at = [], 0
        for start, end, kind in sorted(spans):
            if start < at:
                continue
            pieces.append(html.escape(text[at:start]))
            pieces.append(f"<span class='{kind}'>{html.escape(text[start:end])}</span>")
            at = end
        pieces.append(html.escape(text[at:]))
        out.append("".join(pieces) or " ")
    return out


# ------------------------------------------------------------------ pytest, run once in the background
_tests = {"output": None, "done": threading.Event()}


def _run_tests() -> None:
    try:
        result = subprocess.run([sys.executable, "-m", "pytest", "-q", "--no-header", "--color=no", "-p", "no:cacheprovider"],
                                cwd=ROOT, capture_output=True, text=True, timeout=300)
        _tests["output"] = (result.stdout + result.stderr).strip()
    except Exception as e:   # shown on the page instead of hiding the problem
        _tests["output"] = f"Could not run the tests: {e}"
    _tests["done"].set()


def start_tests() -> None:
    if not _tests["done"].is_set() and not any(t.name == "demo-tests" for t in threading.enumerate()):
        threading.Thread(target=_run_tests, name="demo-tests", daemon=True).start()


def wait_for_tests(seconds: float = 120) -> None:
    start_tests()
    _tests["done"].wait(seconds)


def install(app) -> None:
    start_tests()   # by the time you reach section 12, the results are ready

    @app.route("/__demo/readme")
    def view_readme():
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        match = re.search(r"^\| Path \|.*?(?=\n\n)", text, re.S | re.M)
        rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in match.group(0).splitlines()
                if not re.match(r"^\|[-| ]+\|$", line)]

        def cell(value: str) -> str:
            return re.sub(r"`([^`]+)`", r"<code>\1</code>", html.escape(value))
        body = ("<h2>Project layout</h2><table><tr>" + "".join(f"<th>{cell(h)}</th>" for h in rows[0]) + "</tr>" +
                "".join("<tr>" + "".join(f"<td>{cell(c)}</td>" for c in r) + "</tr>" for r in rows[1:]) + "</table>")
        return page("README.md", "Project layout", body)

    @app.route("/__demo/code")
    def view_code():
        name = request.args.get("file", "")
        if name not in CODE_FILES:
            abort(404)
        source = (ROOT / name).read_text(encoding="utf-8").replace("\r\n", "\n")
        lines = highlight_python(source) if name.endswith(".py") else [html.escape(x) or " " for x in source.split("\n")]
        match = re.fullmatch(r"(\d+)-(\d+)", request.args.get("lines", ""))
        first, last = (int(match[1]), int(match[2])) if match else (0, -1)
        rows = []
        for number, text in enumerate(lines, 1):
            if number == first:
                rows.append("<div id='focus'>")
            rows.append(f"<div class='ln'><span class='no'>{number}</span><span class='tx'>{text}</span></div>")
            if number == last:
                rows.append("</div>")
        if match:
            subtitle = f"lines {first} to {last}"
            script = "var f=document.getElementById('focus');if(f){f.scrollIntoView({block:'center'});}"
        else:
            subtitle, script = "", ""
        return page(name, subtitle, f"<div class='code'>{''.join(rows)}</div>", script)

    @app.route("/__demo/gitlog")
    def view_gitlog():
        out = subprocess.run(["git", "--no-pager", "log", "--oneline"], cwd=ROOT, capture_output=True, text=True).stdout
        body = ("<div class='term' id='log'><span class='p'>$</span> git log --oneline\n" +
                html.escape(out.strip()) + "</div>")
        return page("Terminal", "git log", body)

    @app.route("/__demo/tests")
    def view_tests():
        wait_for_tests()
        out = html.escape(_tests["output"] or "No test output yet.")
        out = re.sub(r"(\d+ passed[^\n]*)", r"<span class='ok' id='passed'>\1</span>", out)
        body = f"<div class='term' id='run'><span class='p'>$</span> pytest -q\n{out}</div>"
        return page("Terminal", "pytest", body)

    @app.route("/__demo/prefs")
    def view_prefs():
        folder = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ROOT)) / "memory"
        cards = []
        for name in PREFERENCE_FILES:
            path = folder / name
            text = path.read_text(encoding="utf-8").strip() if path.exists() else "(file not found on this computer)"
            cards.append(f"<div class='card' id='pref-{len(cards)}'><h3>{html.escape(name)}</h3><pre>{html.escape(text)}</pre></div>")
        return page("Saved preferences", "the rules Claude follows when it writes for this project", "".join(cards))
