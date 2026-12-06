# Six-minute video: demo (4:45) and back end (1:15)

The video has two parts. Part 1 is an **auto-played demo** of the tool, in nine sections. Part 2 is an **auto-played walk through the code**, in three more. You record all twelve one at a time. A prompter window shows you what to say and times each line, so you never need to look at this file while you record.

## Record a section

1. Double-click `demo\start_tour_demo.bat`. A black window opens, then your browser opens the **start page** at http://127.0.0.1:5001/__demo/. Leave the black window open.
2. On the start page, click **Get section N ready**. That window becomes the **demo window**, and a small **prompter** window opens.
3. Arrange the two windows side by side (Windows key plus the left or right arrow). Do not minimize the demo window, and do not cover it completely, or the browser may pause it.
4. Record **only the demo window**: Xbox Game Bar (Windows key plus G, then Record) or OBS "Window Capture". The prompter stays out of the video.
5. Start recording, click the prompter, and press **Space**. A countdown runs, then the demo plays itself. Read each line when the prompter highlights it.
6. To retake, press **Space** again. Every take starts from fresh data. Trim the countdown in editing.
7. For the next section, go back to the start page (the **Back** button, or http://127.0.0.1:5001/__demo/) and click the next **Get ready** button. Each section sets up the exact data it needs, so you can record them in any order.

The prompter shows a clock and a bar. If the bar stays green when the demo stops, you finished on time. The prompter also reports when the auto-play finished.

**Part 2 sections** (10 to 12) work the same way. Their demo window shows read-only pages the demo builds from the real project files: the README table, source code with line numbers and a highlighted block, the real `git log`, the real test results, and your two preference files. You do not open an editor, GitHub, or a terminal.

## Time budget

| Part | Sections | Time |
|---|---|---|
| 1. Demo | 1. Overview | 0:20 |
| | 2. Add an expense by hand | 0:20 |
| | 3. Import a statement | 0:20 |
| | 4. Merge duplicates | 0:40 |
| | 5. Categorize | 1:05 |
| | 6. Receipts and search | 0:20 |
| | 7. Mileage and home studio | 0:45 |
| | 8. Profit and loss, and the tax export | 0:40 |
| | 9. Backup | 0:15 |
| | **Demo total** | **4:45** |
| 2. Back end | 10. The layout | 0:25 |
| | 11. Privacy and trust | 0:35 |
| | 12. How it was built | 0:15 |
| | **Back-end total** | **1:15** |

The demo gave up 75 seconds from the original six-minute tour. Merge duplicates lost 5 seconds, and mileage and home studio and profit and loss and the tax export lost none. The cuts came from Overview, Add expense, Import, Categorize (the Undo mention moved to the back end), Receipts and search, and Backup.

## Before you record

- **Close the older demo windows.** Another black demo window on port 5001 makes the new one refuse to start, and it says so.
- **Zoom the browser to 110 or 125 percent** (Ctrl and +) on the demo window so viewers can read the amounts. The auto-player works at any zoom.
- **Hide the bookmarks bar** and close other tabs in the demo window.
- **Give section 12 a moment.** The demo runs the tests in the background when it starts (about 15 seconds), so section 12 shows real results.
- **Personal details are already handled in section 12.** The preferences page shows only `feedback_active-voice.md` and `feedback_oxford-commas.md`, not the note about Katie.

## If something goes wrong

- **The cursor stops or a click misses:** press Space on the prompter and retake. Each take rebuilds the data.
- **A section runs long:** the prompter's bar turns red. Shorten that section's pauses in `tour_script.py`, or trim in editing.
- **You change the wording:** edit `demo\tour_script.py`, then run `.\.venv\Scripts\python.exe demo\tour_script.py` to check that every line still fits its time (it flags any line faster than 2.5 words per second). Then run it with `--write` to refresh the script below.

## The old demos

`demo\start_demo.bat` (categorize only) and `demo\start_merge_demo.bat` (a two-minute merge story, see `MERGE_DEMO.md`) still work.

## What the tour leaves out

- PDF statement import in action (Amex statements work), flipping the sign on an import, and deleting a whole import.
- Bulk recategorizing, and bulk Revenue or Not business marking.
- Editing each category's Schedule C line.
- Restoring from a backup, including the automatic "before restore" safety copy.
- Undo itself (the back end covers how it works).

# Script

The tables below come from `demo\tour_script.py`. The "Seconds" column counts from the start of that section.

<!-- BEGIN SCRIPT -->

## Part 1: the demo (4:45, auto-played)

### 1. Overview — 0:00 to 0:21 (21 seconds)

**Get it ready:** on the demo's start page, click **Get section 1 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | Overview for November. Only the title lights up, for the whole 10 seconds. | “I built this tool for my fiancée Katie, who runs little classical studio. The tool tracks finances to simplify Katie's first tax filing.” |
| 10 | The month drop-down (set to November) lights up, then the revenue box, the expenses box, the profit box, and the by-category box, one at a time. | “Here's November revenue, spending, and profit, with spending broken out by category.” |
| 17 | The cursor moves to the right side of the middle of the screen and rests there. | “The tool runs locally for privacy and for ease of use.” |

*46 words.*

### 2. Add an expense by hand — 0:21 to 0:41 (20 seconds)

**Get it ready:** on the demo's start page, click **Get section 2 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | Expense Log, November. The two hand-entered rows light up. | “Some business purchases never reach an account statement, like parking paid for with cash. Other purchases take weeks, like springs charged to a card.” |
| 10 | Add Expense opens, Reason(s) for manual entry stays lit, the list expands, and Paid in cash gets ticked. Nothing is saved. | “When Katie adds an expense by hand, she can say why. Some reasons include cash, Venmo, a personal card, or an account statement that isn't published yet.” |

*51 words.*

### 3. Import a statement — 0:41 to 1:01 (20 seconds)

**Get it ready:** on the demo's start page, click **Get section 3 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | Import Statements. The statement file attaches to the upload box. | “December's statement arrives. Katie downloads a CSV from her card, or uses a PDF statement, and uploads it here.” |
| 9 | Previous imports list lights up, then Import is clicked and the review page opens. | “The tool skips charges that it already has, so an overlapping file is safe. From a PDF, it reads only the date, description, and amount.” |

*44 words.*

### 4. Merge duplicates — 1:01 to 1:41 (40 seconds)

**Get it ready:** on the demo's start page, click **Get section 4 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | Is this the same purchase? Each pair lights up in turn, parking first, then springs. | “The tool notices that two manual entries match statement charges. It compares amounts and dates, not descriptions, because Katie's descriptions don't often match the bank's descriptions.” |
| 12 | Click Different purchases, keep both, on the parking pair. | “The parking charge looks similar to a manual entry. Katie paid cash for one visit, and paid by card for another, so she keeps both.” |
| 22 | Click Same purchase, merge, on the springs pair. | “The springs charges are the same purchase. One click merges them.” |
| 28 | Expense Log for December. The statement charge for ballet supplies lights up with its note and receipt. | “The statement charge keeps Katie's receipt, note, and category from the manual entry, and it only counts the amount once.” |

*82 words.*

### 5. Categorize — 1:41 to 2:46 (65 seconds)

**Get it ready:** on the demo's start page, click **Get section 5 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | Categorize. The first unsure charge, City Parking, lights up, then gets Travel and Meals and Save and next. | “Each new charge needs a category before it counts on her taxes. Katie picks a category for charges that the tool hasn't seen before. Parking is Travel and Meals.” |
| 12 | Pilates Props gets Equipment. The same-vendor pop-up opens and she applies it. | “Katie files the first Pilates Props charge under Equipment, and the tool offers to do the same for that vendor's other charge.” |
| 23 | Online Transfer gets Not a business expense. | “A transfer from her checking account isn't income, so Katie marks it Not business.” |
| 31 | Scroll to the suggested groups. The reason under Acuity Scheduling lights up. | “Charges that the tool recognizes land below in groups, and each one says why: For example, Katie categorized 11 of 11 past Acuity charges as Software.” |
| 42 | Approve selected on the Software group. | “She approves a whole group in one click.” |
| 47 | Revenue on the Stripe Payout row. | “The Stripe payout is revenue, not a fee, so Katie marks it Revenue.” |
| 53 | Approve selected on the fees group, and then the supplies group. | “Then Katie approves the rest. The tool saves nothing until she does.” |

*124 words.*

### 6. Receipts and search — 2:46 to 3:06 (20 seconds)

**Get it ready:** on the demo's start page, click **Get section 6 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | Expense Log. The springs row lights up and its receipt link opens the photo. | “In the log, the springs charge carries Katie's receipt photo. She attaches receipts with a click, and they live inside the same database file.” |
| 11 | Type receipt in the search box and press Search. | “The search box finds vendors, notes, amounts, dates, and receipt names. Typing receipt lists every charge that has one.” |

*43 words.*

### 7. Mileage and home studio — 3:06 to 3:51 (45 seconds)

**Get it ready:** on the demo's start page, click **Get section 7 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | Mileage. The Log a trip form lights up. | “Katie logs each business drive with its miles and purpose, essential info for her tax filing.” |
| 7 | Fill in the trip: November 12, 18 miles, round trip, Continuing education, then Log trip. | “The tool doubles a round trip and uses the IRS rate in effect on the trip's date, so the IRS's mid-year rate change calculation takes care of itself.” |
| 19 | The 2026 mileage deduction card lights up. | “36 miles earns a 27 dollar deduction, which flows into line 9 of her Schedule C tax form.” |
| 26 | Home Studio. Fill in 150 square feet, 900 square feet, and 14,400 dollars of rent, and tick Regular method. | “Then the home studio. She enters her studio's size, her home's size, ...a year of rent, and picks a method.” |
| 35 | Save and calculate. Your two options lights up. | “The tool works out both IRS methods and warns her if the deduction would exceed profit.” |

*99 words.*

### 8. Profit and loss, and the tax export — 3:51 to 4:31 (40 seconds)

**Get it ready:** on the demo's start page, click **Get section 8 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | Profit & Loss. The summary lights up, then the month-by-month table. | “Katie's entries roll into the Profit and Loss page. The P&L page serves as a plain-language summary for every month of the year.” |
| 10 | Tax Export. The Income and net profit table lights up. | “At the end of the year, Katie opens the Tax Export and selects the current year. The report starts with her gross receipts, her total expenses, and her net profit.” |
| 21 | Scroll to the summary by line. Line 9 and line 30 light up in turn. | “Then the report covers each Schedule C line, with mileage listed on line 9 and home studio data listed on line 30.” |
| 30 | PDF is ticked and Download is clicked. The PDF opens in the browser. | “Katie then downloads the tax export as a PDF or CSV to provide to her tax advisor for review.” |

*96 words.*

### 9. Backup — 4:31 to 4:45 (14 seconds)

**Get it ready:** on the demo's start page, click **Get section 9 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | Backup. The page title lights up, then Restore is clicked and the restore preview opens. Nothing is restored. | “The first time that Katie opens the tool each day, it saves a dated copy of her data, and restores copies with a click.” |
| 10.3 | Cursor rests on the page. | “Summarizing her year takes minutes instead of a weekend.” |

*33 words.*

## Part 2: the back end (1:15, auto-played)

These sections auto-play too. The demo window shows read-only pages built from the real project files (the README table, source code with line numbers, the git log, the test results, and your two preference files).

### 10. Back end: the layout — 0:00 to 0:25 (25 seconds)

**Get it ready:** on the demo's start page, click **Get section 10 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | The README's project-layout table lights up. | “Now the back end: the README's layout table maps every piece.” |
| 4.5 | web.py opens at the categorize page (line 144). | “A statement enters through the pages in web.py.” |
| 9 | db.py opens at the merge function (line 632). | “db.py stores it, along with undo and merging.” |
| 13 | tax_export.py opens at the CSV report function (line 52). | “tax_export.py turns it into her Schedule C report,” |
| 17.5 | backup.py opens at the backup function (line 63), then the restore function (line 123). | “and backup.py copies Katie's data file to her selected folder.” |

*49 words.*

### 11. Back end: privacy and trust — 0:25 to 1:00 (35 seconds)

**Get it ready:** on the demo's start page, click **Get section 11 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | pdf_import.py at the parse function (line 151). Its first line says it returns only date, description, and amount. | “I made privacy and transparency design choices. The PDF parser returns only dates, descriptions, and amounts. The tool doesn't retain the PDF.” |
| 8.5 | pdf_import.py at the scrub function (lines 39 to 48). | “The scrub function strips emails, phone numbers, and account numbers from descriptions.” |
| 14 | db.py at explain_charges (line 346), then the sentence it writes (line 303). | “explain_charges returns a category and justification for each suggestion. For example, you categorized eleven previous Acuity charges as Software.” |
| 24 | db.py at snapshot_states (line 752), then the check for edited charges (line 786). | “Lastly, the Undo function builds trust in the system. snapshot_states saves expenses before Katie's edits. Undo skips charges that she's since edited.” |

*75 words.*

### 12. How I built the back end — 1:00 to 1:15 (15 seconds)

**Get it ready:** on the demo's start page, click **Get section 12 ready**.

| Seconds | On screen | Say |
|---|---|---|
| 0 | The project's real git log, newest commit first. | “I built the back end in chunks. The git log shows each feature as a commit.” |
| 6.5 | The real output of the test run (it runs when the demo starts). | “94 automated tests confirm it works.” |
| 9 | The two saved-preference files, one after the other. | “My saved preferences, such as active voice and Oxford commas, shaped sentences that Claude wrote.” |

*37 words.*

<!-- END SCRIPT -->
