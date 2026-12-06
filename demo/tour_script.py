r"""The six-minute video, as data: what to say, when to say it, and what the auto-player does on screen.

This one file feeds three things, so they can never drift apart:
  * the auto-player (autoplay.js) that moves the cursor and clicks through each demo section,
  * the prompter window that shows each narration line when its time comes,
  * the "Filming script" part of demo/TOUR_DEMO.md.

Run  python demo\tour_script.py          to check the timing of every line (words per second).
Run  python demo\tour_script.py --write  to rewrite the script table in demo\TOUR_DEMO.md.

A section's "beats" start at `t` seconds. `say` is the narration, `screen` describes what the viewer sees,
and `steps` are the auto-player's actions (the back-end sections use the demo's read-only code pages).

Step vocabulary (a target is "css" or "css::text", and "a >> b" means "b inside a"):
  hl target ms        outline an element for ms
  move target         glide the cursor to an element
  click target        glide, then click
  check target        glide, then click a checkbox or radio button
  type target text    glide, click, then type slowly
  set target value    glide, then fill a date or text field at once
  select target text  glide, then choose a drop-down option
  scroll target       scroll an element to the middle of the window
  file target url name  glide, then attach a file fetched from the demo server
  addfield target name value  add a hidden form field (used to show the PDF in the browser)
  park x y            move the cursor to a spot on the screen (x and y are fractions, 0.88 and 0.5 = right of center)
  goto url            go to a page (as if she clicked a link)
  wait ms             pause
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORDS_PER_SECOND_LIMIT = 2.5   # faster than this is hard to say naturally

NAV = "nav a::"


def view(file: str, lines: str) -> str:
    """A link to the demo's read-only code page, with a highlighted block of lines."""
    return f"/__demo/code?file={file}&lines={lines}"


SECTIONS = [
    # ------------------------------------------------------------------ demo
    {"n": 1, "title": "Overview", "budget": 21, "kind": "app", "start": "/?month=2026-11", "state": "base",
     "beats": [
         {"t": 0, "say": "I built this tool for my fiancée Katie, who runs little classical studio. "
                         "The tool tracks finances to simplify Katie's first tax filing.",
          "screen": "Overview for November. Only the title lights up, for the whole 10 seconds.",
          "steps": [["hl", "header h1", 9800]]},
         {"t": 10, "say": "Here's November revenue, spending, and profit, with spending broken out by category.",
          "screen": "The month drop-down (set to November) lights up, then the revenue box, the expenses box, the profit box, and the by-category box, one at a time.",
          "steps": [["hl", "select[name=month]", 950], ["hl", ".totals .card:nth-child(1)", 1200],
                    ["hl", ".totals .card:nth-child(2)", 1200], ["hl", ".totals .card:nth-child(3)", 1200],
                    ["hl", ".card::By category", 2200]]},
         {"t": 17, "say": "The tool runs locally for privacy and for ease of use.",
          "screen": "The cursor moves to the right side of the middle of the screen and rests there.",
          "steps": [["park", 0.88, 0.5]]},
     ]},
    {"n": 2, "title": "Add an expense by hand", "budget": 20, "kind": "app",
     "start": "/expenses?month=2026-11", "state": "base",
     "beats": [
         {"t": 0, "say": "Some business purchases never reach an account statement, like parking paid for with cash. "
                         "Other purchases take weeks, like springs charged to a card.",
          "screen": "Expense Log, November. The two hand-entered rows light up.",
          "steps": [["hlmany", ["tr::Reformer springs", "tr::Parking for client visit"], 10000]]},
         {"t": 10, "say": "When Katie adds an expense by hand, she can say why. Some reasons include cash, Venmo, a personal card, "
                          "or an account statement that isn't published yet.",
          "screen": "Add Expense opens, Reason(s) for manual entry stays lit, the list expands, and Paid in cash gets ticked. Nothing is saved.",
          "steps": [["click", NAV + "Add Expense"], ["hlbg", "summary::Reason(s) for manual entry", 20],
                     ["click", "summary::Reason(s) for manual entry"],
                    ["check", "input[name=reasons][value=cash]"]]},
     ]},
    {"n": 3, "title": "Import a statement", "budget": 20, "kind": "app", "start": "/import", "state": "base",
     "beats": [
         {"t": 0, "say": "December's statement arrives. Katie downloads a CSV from her card, "
                         "or uses a PDF statement, and uploads it here.",
          "screen": "Import Statements. The statement file attaches to the upload box.",
          "steps": [["file", "input[type=file]", "/__demo/tour_statement.csv", "tour_statement.csv"]]},
         {"t": 9, "say": "The tool skips charges that it already has, so an overlapping file is safe. "
                         "From a PDF, it reads only the date, description, and amount.",
          "screen": "Previous imports list lights up, then Import is clicked and the review page opens.",
          "steps": [["hl", "h2::Previous imports", 6500], ["click", "button::Import"]]},
     ]},
    {"n": 4, "title": "Merge duplicates", "budget": 40, "kind": "app", "start": "/duplicates", "state": "imported",
     "beats": [
         {"t": 0, "say": "The tool notices that two manual entries match statement charges. "
                         "It compares amounts and dates, not descriptions, because Katie's descriptions don't often match the bank's descriptions.",
          "screen": "Is this the same purchase? Each pair lights up in turn, parking first, then springs.",
          "steps": [["hl", "div.card::Parking for client visit", 2600], ["hl", "div.card::Reformer springs", 2200]]},
         {"t": 12, "say": "The parking charge looks similar to a manual entry. Katie paid cash for one visit, "
                          "and paid by card for another, so she keeps both.",
          "screen": "Click Different purchases, keep both, on the parking pair.",
          "steps": [["click", "div.card::Parking for client visit >> button::keep both"]]},
         {"t": 22, "say": "The springs charges are the same purchase. One click merges them.",
          "screen": "Click Same purchase, merge, on the springs pair.",
          "steps": [["click", "div.card::Reformer springs >> button::Same purchase"]]},
         {"t": 28, "say": "The statement charge keeps Katie's receipt, note, and category from the manual entry, and it only counts the amount once.",
          "screen": "Expense Log for December. The statement charge for ballet supplies lights up with its note and receipt.",
          "steps": [["goto", "/expenses?month=2026-12"], ["hl", "tr::BALLET SUPPLY #4821", 3000],
                    ["move", "tr::BALLET SUPPLY #4821 >> a.clip"]]},
     ]},
    {"n": 5, "title": "Categorize", "budget": 65, "kind": "app", "start": "/categorize", "state": "merged",
     "beats": [
         {"t": 0, "say": "Each new charge needs a category before it counts on her taxes. "
                         "Katie picks a category for charges that the tool hasn't seen before. Parking is Travel and Meals.",
          "screen": "Categorize. The first unsure charge, City Parking, lights up, then gets Travel and Meals and Save and next.",
          "steps": [["hl", "div.card.big", 6500], ["click", "label.choice::Travel & Meals"], ["wait", 2000],
                     ["click", "button::Save & next"]]},
         {"t": 12, "say": "Katie files the first Pilates Props charge under Equipment, "
                          "and the tool offers to do the same for that vendor's other charge.",
          "screen": "Pilates Props gets Equipment. The same-vendor pop-up opens and she applies it.",
          "steps": [["click", "label.choice::Equipment"], ["click", "button::Save & next"], ["wait", 900],
                    ["hl", "dialog[open]", 1500], ["click", "dialog button::Apply to selected"]]},
         {"t": 23, "say": "A transfer from her checking account isn't income, so Katie marks it Not business.",
          "screen": "Online Transfer gets Not a business expense.",
          "steps": [["click", "button::Not a business expense"]]},
         {"t": 31, "say": "Charges that the tool recognizes land below in groups, and each one says why: "
                          "For example, Katie categorized 11 of 11 past Acuity charges as Software.",
          "screen": "Scroll to the suggested groups. The reason under Acuity Scheduling lights up.",
          "steps": [["scroll", "form.card::ACUITY SCHEDULING"],
                    ["hl", "form.card::ACUITY SCHEDULING >> div.why::Acuity", 3000]]},
         {"t": 42, "say": "She approves a whole group in one click.",
          "screen": "Approve selected on the Software group.",
          "steps": [["click", "form.card::ACUITY SCHEDULING >> button::Approve selected"]]},
         {"t": 47, "say": "The Stripe payout is revenue, not a fee, so Katie marks it Revenue.",
          "screen": "Revenue on the Stripe Payout row.",
          "steps": [["click", "tr::STRIPE PAYOUT >> button::Revenue"]]},
         {"t": 53, "say": "Then Katie approves the rest. The tool saves nothing until she does.",
          "screen": "Approve selected on the fees group, and then the supplies group.",
          "steps": [["click", "form.card::STRIPE FEES >> button::Approve selected"],
                    ["click", "form.card::BALLET SUPPLY >> button::Approve selected"]]},
     ]},
    {"n": 6, "title": "Receipts and search", "budget": 20, "kind": "app",
     "start": "/expenses?month=2026-12", "state": "categorized",
     "beats": [
         {"t": 0, "say": "In the log, the springs charge carries Katie's receipt photo. "
                         "She attaches receipts with a click, and they live inside the same database file.",
          "screen": "Expense Log. The springs row lights up and its receipt link opens the photo.",
          "steps": [["hl", "tr::BALLET SUPPLY #4821", 6500], ["click", "tr::BALLET SUPPLY #4821 >> a.clip"]]},
         {"t": 11, "say": "The search box finds vendors, notes, amounts, dates, and receipt names. "
                          "Typing receipt lists every charge that has one.",
          "screen": "Type receipt in the search box and press Search.",
          "steps": [["type", "input[type=search]", "receipt"], ["click", "button::Search"]]},
     ]},
    {"n": 7, "title": "Mileage and home studio", "budget": 45, "kind": "app", "start": "/mileage", "state": "categorized",
     "beats": [
         {"t": 0, "say": "Katie logs each business drive with its miles and purpose, essential info for her tax filing.",
          "screen": "Mileage. The Log a trip form lights up.",
          "steps": [["hl", "h2::Log a trip", 6500]]},
         {"t": 7, "say": "The tool doubles a round trip and uses the IRS rate in effect on the trip's date, "
                         "so the IRS's mid-year rate change calculation takes care of itself.",
          "screen": "Fill in the trip: November 12, 18 miles, round trip, Continuing education, then Log trip.",
          "steps": [["set", "input[name=date]", "2026-11-12"], ["type", "input[name=miles]", "18"],
                    ["check", "input[name=round_trip]"], ["select", "select[name=purpose]", "Continuing education"],
                    ["type", "input[name=destination]", "Balanced Body training, Chicago"],
                    ["click", "button::Log trip"]]},
         {"t": 19, "say": "36 miles earns a 27 dollar deduction, which flows into line 9 of her Schedule C tax form.",
          "screen": "The 2026 mileage deduction card lights up.",
          "steps": [["hl", "h2::mileage deduction", 6500]]},
         {"t": 26, "say": "Then the home studio. She enters her studio's size, her home's size, "
                          "...a year of rent, and picks a method.",
          "screen": "Home Studio. Fill in 150 square feet, 900 square feet, and 14,400 dollars of rent, and tick Regular method.",
          "steps": [["click", NAV + "Home Studio"], ["type", "input[name=studio_sqft]", "150"],
                    ["type", "input[name=home_sqft]", "900"], ["type", "input[name=rent]", "14400"],
                    ["check", "input[name=method][value=regular]"]]},
         {"t": 35, "say": "The tool works out both IRS methods and warns her if the deduction would exceed profit.",
          "screen": "Save and calculate. Your two options lights up.",
          "steps": [["click", "button::Save and calculate"], ["hl", "h2::Your two options", 6500]]},
     ]},
    {"n": 8, "title": "Profit and loss, and the tax export", "budget": 40, "kind": "app",
     "start": "/profit", "state": "deductions",
     "beats": [
         {"t": 0, "say": "Katie's entries roll into the Profit and Loss page. "
                         "The P&L page serves as a plain-language summary for every month of the year.",
          "screen": "Profit & Loss. The summary lights up, then the month-by-month table.",
          "steps": [["hl", "h2::How is the business doing", 4500], ["scroll", "h2::Month by month"],
                    ["hl", "h2::Month by month", 3500]]},
         {"t": 10, "say": "At the end of the year, Katie opens the Tax Export and selects the current year. "
                          "The report starts with her gross receipts, her total expenses, and her net profit.",
          "screen": "Tax Export. The Income and net profit table lights up.",
          "steps": [["click", NAV + "Tax Export"], ["hl", "h2::Income and net profit", 7000]]},
         {"t": 21, "say": "Then the report covers each Schedule C line, with mileage listed on line 9 and home studio data listed on line 30.",
          "screen": "Scroll to the summary by line. Line 9 and line 30 light up in turn.",
          "steps": [["scroll", "h2::Summary by Schedule C line"], ["hl", "tr::Car and truck", 3500],
                    ["hl", "tr::business use of home", 3500]]},
         {"t": 30, "say": "Katie then downloads the tax export as a PDF or CSV to provide to her tax advisor for review.",
          "screen": "PDF is ticked and Download is clicked. The PDF opens in the browser.",
          "steps": [["scroll", "h2::Income and net profit"], ["check", "input[name=format][value=pdf]"],
                    ["addfield", "form[action*='tax/export']", "inline", "1"], ["click", "button::Download"]]},
     ]},
    {"n": 9, "title": "Backup", "budget": 14, "kind": "app", "start": "/backup", "state": "deductions",
     "beats": [
         {"t": 0, "say": "The first time that Katie opens the tool each day, it saves a dated copy of her data, "
                         "and restores copies with a click.",
          "screen": "Backup. The page title lights up, then Restore is clicked and the restore preview opens. Nothing is restored.",
          "steps": [["hl", "h2::Back up your data", 7000], ["click", "button::Restore"]]},
         {"t": 10.3, "say": "Summarizing her year takes minutes instead of a weekend.",
          "screen": "Cursor rests on the page.",
          "steps": []},
     ]},
    # ------------------------------------------------------------------ back end (shown by hand)
    {"n": 10, "title": "Back end: the layout", "budget": 25, "kind": "app", "start": "/__demo/readme",
     "beats": [
         {"t": 0, "say": "Now the back end: the README's layout table maps every piece.",
          "screen": "The README's project-layout table lights up.",
          "steps": [["hl", "table", 4000]]},
         {"t": 4.5, "say": "A statement enters through the pages in web.py.",
          "screen": "web.py opens at the categorize page (line 144).",
          "steps": [["goto", view("pilates_tool/web.py", "144-150")], ["hl", "#focus", 3300]]},
         {"t": 9, "say": "db.py stores it, along with undo and merging.",
          "screen": "db.py opens at the merge function (line 632).",
          "steps": [["goto", view("pilates_tool/db.py", "632-638")], ["hl", "#focus", 2900]]},
         {"t": 13, "say": "tax_export.py turns it into her Schedule C report,",
          "screen": "tax_export.py opens at the CSV report function (line 52).",
          "steps": [["goto", view("pilates_tool/tax_export.py", "52-56")], ["hl", "#focus", 3400]]},
         {"t": 17.5, "say": "and backup.py copies Katie's data file to her selected folder.",
          "screen": "backup.py opens at the backup function (line 63), then the restore function (line 123).",
          "steps": [["goto", view("pilates_tool/backup.py", "63-66")], ["hl", "#focus", 2600],
                    ["goto", view("pilates_tool/backup.py", "123-126")], ["hl", "#focus", 2600]]},
     ]},
    {"n": 11, "title": "Back end: privacy and trust", "budget": 35, "kind": "app",
     "start": view("pilates_tool/pdf_import.py", "151-152"),
     "beats": [
         {"t": 0, "say": "I made privacy and transparency design choices. The PDF parser returns only dates, descriptions, and amounts. "
                         "The tool doesn't retain the PDF.",
          "screen": "pdf_import.py at the parse function (line 151). Its first line says it returns only date, description, and amount.",
          "steps": [["hl", "#focus", 7500]]},
         {"t": 8.5, "say": "The scrub function strips emails, phone numbers, and account numbers from descriptions.",
          "screen": "pdf_import.py at the scrub function (lines 39 to 48).",
          "steps": [["goto", view("pilates_tool/pdf_import.py", "39-48")], ["hl", "#focus", 4300]]},
         {"t": 14, "say": "explain_charges returns a category and justification for each suggestion. "
                          "For example, you categorized eleven previous Acuity charges as Software.",
          "screen": "db.py at explain_charges (line 346), then the sentence it writes (line 303).",
          "steps": [["goto", view("pilates_tool/db.py", "346-349")], ["hl", "#focus", 4300],
                    ["goto", view("pilates_tool/db.py", "302-304")], ["hl", "#focus", 3600]]},
         {"t": 24, "say": "Lastly, the Undo function builds trust in the system. snapshot_states saves expenses before Katie's edits. "
                          "Undo skips charges that she's since edited.",
          "screen": "db.py at snapshot_states (line 752), then the check for edited charges (line 786).",
          "steps": [["goto", view("pilates_tool/db.py", "752-759")], ["hl", "#focus", 4400],
                    ["goto", view("pilates_tool/db.py", "786-797")], ["hl", "#focus", 4000]]},
     ]},
    {"n": 12, "title": "How I built the back end", "budget": 15, "kind": "app", "start": "/__demo/gitlog",
     "beats": [
         {"t": 0, "say": "I built the back end in chunks. The git log shows each feature as a commit.",
          "screen": "The project's real git log, newest commit first.",
          "steps": [["hl", "#log", 6200]]},
         {"t": 6.5, "say": "94 automated tests confirm it works.",
          "screen": "The real output of the test run (it runs when the demo starts).",
          "steps": [["goto", "/__demo/tests"], ["hl", "#passed", 1500]]},
         {"t": 9, "say": "My saved preferences, such as active voice and Oxford commas, shaped sentences that Claude wrote.",
          "screen": "The two saved-preference files, one after the other.",
          "steps": [["goto", "/__demo/prefs"], ["hl", "#pref-0", 2200], ["hl", "#pref-1", 2200]]},
     ]},
]

DEMO_SECONDS = 285   # 4:45
CODE_SECONDS = 75    # 1:15


def words(text: str) -> int:
    return len(re.findall(r"[\w'’]+", text))


def step_seconds(step: list) -> float:
    if step[0] in ("hl", "hlmany"):
        return max(step[2] / 1000, 1.0)   # the outline time includes the cursor glide
    if step[0] == "wait":
        return step[1] / 1000
    if step[0] == "type":
        return 1.0 + 0.045 * len(step[2])
    return {"move": 1.0, "park": 1.0, "click": 1.5, "check": 1.5, "set": 1.3, "select": 1.5, "scroll": 1.0,
            "file": 1.6, "addfield": 0.1, "goto": 0.8}.get(step[0], 0)


def check() -> int:
    problems = 0
    for sec in SECTIONS:
        beats = sec["beats"]
        print(f"\n{sec['n']:>2}. {sec['title']}  (budget {sec['budget']} s)")
        for i, b in enumerate(beats):
            end = beats[i + 1]["t"] if i + 1 < len(beats) else sec["budget"]
            window = end - b["t"]
            wps = words(b["say"]) / window
            work = sum(step_seconds(s) for s in b["steps"])
            flag = []
            if wps > WORDS_PER_SECOND_LIMIT:
                flag.append("TOO FAST TO SAY")
            if work > window + 0.5:
                flag.append(f"ACTIONS NEED ~{work:.1f}s")
            problems += bool(flag)
            print(f"   t={b['t']:>4}  {words(b['say']):>2} words in {window:>4.1f}s = {wps:.2f}/s   actions ~{work:>4.1f}s  {' '.join(flag)}")
    demo = sum(s["budget"] for s in SECTIONS if s["n"] < 10)
    code = sum(s["budget"] for s in SECTIONS if s["n"] >= 10)
    print(f"\nDemo total {demo} s (target {DEMO_SECONDS}), back end {code} s (target {CODE_SECONDS}), "
          f"video {demo + code} s")
    if demo != DEMO_SECONDS or code != CODE_SECONDS:
        problems += 1
    return problems


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def markdown() -> str:
    out, start = [], 0
    for sec in SECTIONS:
        if sec["n"] == 10:
            start = 0   # the back end restarts its own clock
            out.append("## Part 2: the back end (1:15, auto-played)\n\n"
                       "These sections auto-play too. The demo window shows read-only pages built from the real project files "
                       "(the README table, source code with line numbers, the git log, the test results, and your two preference files).\n")
        elif sec["n"] == 1:
            out.append("## Part 1: the demo (4:45, auto-played)\n")
        end = start + sec["budget"]
        out.append(f"### {sec['n']}. {sec['title']} — {clock(start)} to {clock(end)} ({sec['budget']} seconds)\n")
        out.append(f"**Get it ready:** on the demo's start page, click **Get section {sec['n']} ready**.\n")
        rows = ["| Seconds | On screen | Say |", "|---|---|---|"]
        for b in sec["beats"]:
            t = f"{b['t']:g}"
            rows.append(f"| {t} | {b['screen']} | “{b['say']}” |")
        out.append("\n".join(rows) + "\n")
        total = sum(words(b["say"]) for b in sec["beats"])
        out.append(f"*{total} words.*\n")
        start = end if sec["n"] != 9 else 0
    return "\n".join(out)


def write_markdown() -> None:
    path = HERE / "TOUR_DEMO.md"
    text = path.read_text(encoding="utf-8")
    begin, end = "<!-- BEGIN SCRIPT -->", "<!-- END SCRIPT -->"
    head, rest = text.split(begin)
    _, tail = rest.split(end)
    path.write_text(head + begin + "\n\n" + markdown() + "\n" + end + tail, encoding="utf-8")
    print(f"Rewrote the script in {path}")


def as_json() -> str:
    return json.dumps(SECTIONS)


if __name__ == "__main__":
    if "--write" in sys.argv:
        write_markdown()
    else:
        sys.exit(1 if check() else 0)
