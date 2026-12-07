# Bookkeeping & Tax Prep Tool

A local web app for bookkeeping and tax prep: it tracks business expenses and revenue, prompts her to categorize each new credit card charge, and prepares her Schedule C. It runs only on her computer: no accounts, no cloud, and no internet connection needed. All data lives in one file, `expenses.db`, next to the project.

## Setup (once)

Requires Python 3.10+ (https://www.python.org/downloads/ — tick "Add python.exe to PATH").

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

This also installs `flask` (the web app), `pypdf` (PDF statement import), and `fpdf2` (PDF tax export). If PDF import or PDF export stops working after an update, re-run the `pip install` line.

## Run

```bash
python -m pilates_tool
```

It opens in your browser at http://127.0.0.1:5000. Keep the terminal window open while you use the tool, because that window runs it. Close the window to stop it.

## How it works

### Getting charges in

- **Import statements** – upload a CSV downloaded from the business credit card, or a bank or credit card statement as a PDF (Amex statements work). New charges go to the categorize list, and charges already imported are skipped, so uploading an overlapping file is safe. For PDFs, the tool reads only the date, description, and amount of each transaction. It never saves account numbers or other personal details, and it does not keep the PDF. The **Previous imports** list on the same page lets her delete a whole import (the tool remembers her category choices as vendor rules), and a **Flip + / −** button fixes an import whose charges and refunds came out swapped.
- **Add Expense** – for purchases that never appear on an imported statement, such as cash, Venmo or Zelle, a personal card or check, mileage, or the business share of a mixed purchase. The optional **Reason(s) for manual entry** list lets her tick why she added the expense by hand (paid in cash, paid with Venmo or Zelle, paid with a personal card or check, mileage, business share of a mixed purchase, or statement hasn't arrived yet). The Expense Log shows the reasons under the expense as "Added by hand: …".
- **Merging duplicates** – if she adds an expense by hand before its statement arrives, the tool catches the overlap after the next import. It compares each hand-entered expense with each imported charge and offers a match when the amounts are equal and the dates fall within 7 days. It ignores descriptions, because her words rarely match the bank's. The **Is this the same purchase?** page shows each pair, and a banner on every page links to it until she resolves them. **Same purchase — merge** keeps the statement charge (so re-importing the same file never duplicates it), moves all of her receipts onto it, keeps her notes and category, saves her own description as a note when it differs, and deletes the hand-entered copy. **Different purchases — keep both** leaves both charges and stops asking about that pair.

### Sorting charges

- **Categorize** – one page for every uncategorized charge. Charges the app is unsure about come first, one at a time (with a new-category box and an "always suggest this" option); below them, charges with a suggested category are grouped so she can approve them in bulk. Each suggestion says why the tool chose it. (Stripe, Acuity, NACAMS, Northwest, and Microsoft are pre-set, and the app learns new vendors.) She can also tick several charges and give them one category at once. A banner on every page and a count on the tab remind her until the list is empty.
- **Same-vendor prompt** – after she categorizes a charge, the tool offers to apply that category to the same vendor's other charges.
- **Revenue and not-business marks** – click **Revenue** on a deposit (or other income) to count it as revenue instead of an expense. Use **Not business** for things like transfers from her own account. Bulk marking works too. She should label a refund as Not business, or leave it as an expense credit, so that her gross receipts stay accurate. The **Revenue & Other** page lists everything marked either way and lets her send an item back to her expenses.

### Looking at the numbers

- **Overview / Expense Log** – monthly totals by category, a filterable list, and inline category changes. A link at the bottom of every page switches charges between showing as negative (−) and positive (+).
- **Search** – the box at the top of every page searches vendors, notes, categories, amounts, dates, status, and receipt file names. Every word must match. Quote a phrase to match it exactly, use `>100`, `<=20`, or `$10-50` for amounts, `2026-11` or `11/2026` for dates, and words like `uncategorized`, `revenue`, `personal`, or `receipt` for status.
- **Profit & loss** – the Overview shows revenue, spending, and net income for the month, and the Profit & loss page shows each month of a year, a plain-language summary, and a full profit & loss statement. Older "Deposit" labels became Revenue.
- **Tax export** – pick a tax year and download a Schedule C report as CSV or PDF: gross receipts, total expenses, and net profit, then a summary by Schedule C line, then the detail by her own categories. Each category has a Schedule C line (starting suggestions that she can change on that page).
- **Mileage log** – log each business drive (continuing education, supply runs) with its date, miles, and purpose. A round-trip box doubles the miles. Each trip uses the IRS business rate in effect on its date, so the 2026 rate change on July 1 (72.5 to 76 cents) is handled. She can replace a year's rates with one of her own. The tool adds the total to Schedule C line 9.
- **Home studio calculator** – enter the studio's square feet, and the tool works out both the simplified method ($5 per square foot, up to 300) and the regular method (the studio's share of a full year of home costs, entered as annual totals). Each method has a short description beside it. She picks which one goes on Schedule C line 30, and the tool warns her when the deduction exceeds her profit. The tool leaves line 30 out of line 28, as the form does, and adds line 29 (tentative profit) to the export.

### Receipts, undo, and backup

- **Receipts** – on the **Expense Log**, click **📎 Add receipt** under any line to attach photos or PDFs (drag-and-drop or Choose files; JPEG, PNG, WebP, GIF, HEIC, or PDF, up to 20 MB each). They live inside `expenses.db`, so backing up that one file backs up the receipts too. Deleting an expense (or a whole import) deletes its receipts, and the tool warns her first.
- **Undo** – the tool remembers her last five imports and categorizations (single, bulk, same-vendor, or marking Revenue / Not business) for 7 days. The **Undo** link opens a page that lists exactly which charges the tool will remove or restore, plus the earlier actions waiting behind it, and asks her to confirm. Each Undo reverses the newest remaining action. The tool skips charges she edited since (she categorized or marked them, added notes or a receipt, or changed them again), leaves her changes alone, and reports how many it skipped. Undo does not reverse vendor rules she saved with "always suggest this."
- **Backup** – the first time the app opens each day, it saves a dated copy of `expenses.db` (for example `expenses-2026-12-05_093000.db`) to `Desktop\Pilates Backups`. The **Backup** page has a **Back up now** button, a **Download a copy** link, and a list of folders where copies go. The tool keeps the newest 30 copies per folder. To restore, click **Restore** next to a copy (or choose a file) on the Backup page. It shows what is in the copy compared with what she has now, asks her to confirm, and first saves her current data as `expenses-before-restore-...db` so she can undo the restore.

## Known limits

- A merge of duplicates has no Undo. Deleting an import afterward also deletes the receipts that moved onto its charges.
- The import's own duplicate check compares imported charges only with other imported charges. It never matches a hand-entered expense, which is why the merge review exists.
- Undo covers imports and categorizing only, not hand-entered expenses, deletions, or merges. Backups cover those.

## Project layout

| Path | What it holds |
|---|---|
| `pilates_tool/web.py` | The pages and what each button does (Flask routes). |
| `pilates_tool/db.py` | The database: schema, categories, rules, undo, receipts, merging. |
| `pilates_tool/csv_import.py`, `pdf_import.py` | Reading CSV and PDF statements. |
| `pilates_tool/search.py` | The search box. |
| `pilates_tool/tax_export.py` | The Schedule C CSV and PDF report. |
| `pilates_tool/backup.py` | Daily backups and restore. |
| `pilates_tool/templates/`, `static/` | The page layouts and styles. |
| `tests/` | The automated tests. |
| `ROADMAP.md` | Feature ideas for later. |

## Demo (for filming)

Double-click `demo\start_demo.bat`, or run `.\.venv\Scripts\python.exe demo\run_demo.py`. It opens http://127.0.0.1:5001/categorize with sample charges, including a charge the tool is unsure about (MYSTERY VENDOR) and one with a mixed history (BALLET SUPPLY 9). Every run rebuilds `demo\demo.db`, so the demo always starts in the same state, and it never touches your real `expenses.db`. For the six-minute video, double-click `demo\start_tour_demo.bat`. It opens a start page where each demo section plays itself, with a prompter window that shows the narration. `demo\TOUR_DEMO.md` explains how to record each section and holds the full script (`demo\tour_script.py` is its source). For a two-minute story about merging duplicates, use `demo\start_merge_demo.bat` and `demo\MERGE_DEMO.md`.

## Tests

```bash
pytest
```
