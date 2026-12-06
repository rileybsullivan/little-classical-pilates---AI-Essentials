# Pilates Small Business Tool

A local web app for tracking business expenses, with a prompt to categorize each new credit card charge.

## Setup (once)

Requires Python 3.10+ (https://www.python.org/downloads/ — tick "Add python.exe to PATH").

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

## Run

```bash
python -m pilates_tool
```

It opens in your browser at http://127.0.0.1:5000. Data is stored in `expenses.db` next to the project.

## How it works

- **Import statements** – upload a CSV downloaded from the business credit card; new charges (duplicates skipped) go to the categorize list.
- **Categorize** – one page for every uncategorized charge. Charges the app is unsure about come first, one at a time (with a new-category box and an "always suggest this" option); below them, charges with a suggested category are grouped so you can approve them in bulk. (Stripe, Acuity, NACAMS, Northwest, Microsoft are pre-set; the app learns new vendors.) A banner on every page and a count on the tab remind her until the list is empty.
- **Overview / Expense Log** – monthly totals by category, filterable list, inline category changes.

- **Revenue and Profit & loss** – click **Revenue** on a deposit (or other income) to count it as revenue instead of an expense; use **Not business** for things like transfers from her own account. The Overview shows revenue, spending, and net income for the month, and the Profit & loss page shows each month of a year, a plain-language summary, and a full profit & loss statement. Older "Deposit" labels became Revenue.
- **Tax export** – pick a tax year and download a Schedule C expense report as CSV or PDF: a summary by Schedule C line, then the detail by her own categories. Each category has a Schedule C line (starting suggestions that can be changed on that page). If PDF export fails after an update, re-run `pip install -e ".[dev]"`.

- **Receipts** – on the **Expense Log**, click **📎 Add receipt** under any line to attach photos or PDFs (drag-and-drop or Choose files; JPEG, PNG, WebP, GIF, HEIC, or PDF, up to 20 MB each). They're stored inside `expenses.db`, so backing up that one file backs up the receipts too. Deleting an expense (or a whole import) deletes its receipts.

- **Add Expense** – for purchases that never appear on an imported statement, such as cash, Venmo or Zelle, a personal card or check, mileage, or the business share of a mixed purchase. The optional **Reason(s) for manual entry** list lets her tick why she added the expense by hand (paid in cash, paid with Venmo or Zelle, paid with a personal card or check, mileage, business share of a mixed purchase, or statement hasn't arrived yet). The Expense Log shows the reasons under the expense as "Added by hand: …".

- **Merging duplicates** – if she adds an expense by hand before its statement arrives, the tool catches the overlap after the next import. It compares each hand-entered expense with each imported charge and offers a match when the amounts are equal and the dates fall within 7 days. It ignores descriptions, because her words rarely match the bank's. The **Is this the same purchase?** page shows each pair, and a banner on every page links to it until she resolves them. **Same purchase — merge** keeps the statement charge (so re-importing the same file never duplicates it), moves all of her receipts onto it, keeps her notes and category, saves her own description as a note when it differs, and deletes the hand-entered copy. **Different purchases — keep both** leaves both charges and stops asking about that pair. A merge has no Undo, and deleting the import afterward also deletes the receipts that moved onto its charges.

- **Undo** – after an import or a categorization (single, bulk approve, same-vendor, or marking Revenue / Not business), the **Import** and **Categorize** pages show **Last action: … Undo…**. It opens a page that lists exactly which charges the tool will remove or restore, and asks you to confirm. Undo reverses only the most recent action, and it expires after 7 days. The tool skips charges you have edited since (you categorized or marked them, added notes or a receipt, or changed them again) and leaves your changes alone, and the result tells you how many it skipped. Undo does not reverse vendor rules you saved with "always suggest this."

- **Backup** – the first time the app is opened each day it saves a dated copy of `expenses.db` (for example `expenses-2026-12-05_093000.db`) to `Desktop\Pilates Backups`. The **Backup** page has a **Back up now** button, a **Download a copy** link, and a list of folders where copies go. The newest 30 copies are kept per folder. To restore, click **Restore** next to a copy (or choose a file) on the Backup page: it shows what's in the copy compared with what you have now, asks you to confirm, and first saves your current data as `expenses-before-restore-...db` so you can undo it.

## Demo (for filming)

Double-click `demo\start_demo.bat`, or run `.\.venv\Scripts\python.exe demo\run_demo.py`. It opens http://127.0.0.1:5001/categorize with sample charges, including a charge the tool is unsure about (MYSTERY VENDOR) and one with a mixed history (BALLET SUPPLY 9). Every run rebuilds `demo\demo.db`, so the demo always starts in the same state, and it never touches your real `expenses.db`.

## Tests

```bash
pytest
```
