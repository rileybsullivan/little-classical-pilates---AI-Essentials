import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from . import deductions

DB_PATH = Path(__file__).resolve().parent.parent / "expenses.db"

DEFAULT_CATEGORIES = [
    "Software & Subscriptions",
    "Payment Processing Fees",
    "Insurance",
    "Registered Agent & Legal",
    "Rent & Studio",
    "Equipment",
    "Supplies",
    "Marketing & Advertising",
    "Education & Certification",
    "Travel & Meals",
    "Other",
]

# IRS Schedule C (Form 1040) Part II expense lines: (line number, description). Line numbers
# have been stable for years but can shift; the export tells her to check them against the
# current form.
SCHEDULE_C_LINES = [
    ("8", "Advertising"),
    ("9", "Car and truck expenses"),
    ("10", "Commissions and fees"),
    ("11", "Contract labor"),
    ("13", "Depreciation and section 179 expense"),
    ("14", "Employee benefit programs"),
    ("15", "Insurance (other than health)"),
    ("16a", "Interest: mortgage"),
    ("16b", "Interest: other"),
    ("17", "Legal and professional services"),
    ("18", "Office expense"),
    ("19", "Pension and profit-sharing plans"),
    ("20a", "Rent or lease: vehicles, machinery, equipment"),
    ("20b", "Rent or lease: other business property"),
    ("21", "Repairs and maintenance"),
    ("22", "Supplies"),
    ("23", "Taxes and licenses"),
    ("24a", "Travel"),
    ("24b", "Deductible meals"),
    ("25", "Utilities"),
    ("26", "Wages"),
    ("27a", "Other expenses"),
    ("30", "Expenses for business use of home"),
]
TAX_LINE_NAMES = dict(SCHEDULE_C_LINES)

# Starting tax line for each built-in category. She can change any of them on the Tax export page.
DEFAULT_TAX_LINES = {
    "Software & Subscriptions": "18",
    "Payment Processing Fees": "10",
    "Insurance": "15",
    "Registered Agent & Legal": "17",
    "Rent & Studio": "20b",
    "Equipment": "13",
    "Supplies": "22",
    "Marketing & Advertising": "8",
    "Education & Certification": "27a",
    "Travel & Meals": "24a",
    "Other": "27a",
}

# Vendor keyword -> suggested category. Only used as a suggestion she confirms.
DEFAULT_RULES = [
    ("stripe", "Payment Processing Fees"),
    ("acuity", "Software & Subscriptions"),
    ("squarespace", "Software & Subscriptions"),
    ("microsoft", "Software & Subscriptions"),
    ("outlook", "Software & Subscriptions"),
    ("nacams", "Insurance"),
    ("northwest registered", "Registered Agent & Legal"),
    ("northwest", "Registered Agent & Legal"),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (name TEXT PRIMARY KEY, tax_line TEXT);
CREATE TABLE IF NOT EXISTS imports (batch INTEGER PRIMARY KEY, filename TEXT, imported_at TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rules (keyword TEXT PRIMARY KEY, category TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,            -- YYYY-MM-DD
    description TEXT NOT NULL,
    amount REAL NOT NULL,          -- positive = money spent, negative = refund
    category TEXT,                 -- NULL until she categorizes it
    notes TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'manual',
    kind TEXT,                     -- NULL = business expense; 'revenue' = income; 'personal' = ignored
    batch INTEGER,                 -- which CSV import added it (NULL = the first import, or manual)
    reasons TEXT                   -- why she added it by hand: comma-separated REASONS keys (NULL = none given)
);
CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date);
CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    expense_id INTEGER NOT NULL,
    filename TEXT NOT NULL,
    mimetype TEXT NOT NULL,
    data BLOB NOT NULL,
    added_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_receipts_expense ON receipts(expense_id);
-- Pairs (a hand-entered expense, an imported charge) that she said are different purchases.
CREATE TABLE IF NOT EXISTS not_duplicates (
    manual_id INTEGER NOT NULL,
    imported_id INTEGER NOT NULL,
    PRIMARY KEY (manual_id, imported_id)
);
-- Business trips for the mileage deduction (see deductions.py).
CREATE TABLE IF NOT EXISTS mileage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,            -- YYYY-MM-DD
    miles REAL NOT NULL,           -- total miles driven (already doubled for a round trip)
    purpose TEXT NOT NULL,         -- a deductions.TRIP_PURPOSES key
    destination TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_mileage_date ON mileage(date);
-- One home-studio calculation per tax year (see deductions.py).
CREATE TABLE IF NOT EXISTS home_studio (
    year TEXT PRIMARY KEY,
    method TEXT NOT NULL,          -- 'simplified' or 'regular'
    studio_sqft REAL NOT NULL,
    home_sqft REAL NOT NULL DEFAULT 0,
    months INTEGER NOT NULL DEFAULT 12,
    rent REAL NOT NULL DEFAULT 0,
    utilities REAL NOT NULL DEFAULT 0,
    insurance REAL NOT NULL DEFAULT 0,
    other_costs REAL NOT NULL DEFAULT 0
);
-- The last few actions that can be undone, newest (highest id) first to be reversed.
CREATE TABLE IF NOT EXISTS undo_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,          -- 'import' or 'categorize'
    label TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL          -- JSON: what to reverse
);
"""

MAX_RECEIPT_BYTES = 20 * 1024 * 1024

# Receipt file types, recognised by the file's first bytes (never by its name or the browser's claim).
# Phone photos are usually JPEG, or HEIC from iPhones.
RECEIPT_TYPES = {
    "image/jpeg": "JPEG photo", "image/png": "PNG image", "image/webp": "WebP image",
    "image/gif": "GIF image", "image/heic": "HEIC photo", "application/pdf": "PDF",
}
# Types a browser can show directly; anything else (HEIC) is offered as a download.
RECEIPT_INLINE = {"image/jpeg", "image/png", "image/webp", "image/gif", "application/pdf"}


def sniff_receipt_type(data: bytes) -> str | None:
    head = data[:16]
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"hevc", b"mif1", b"heim", b"heis"):
        return "image/heic"
    if data.lstrip()[:5] == b"%PDF-":
        return "application/pdf"
    return None


def add_receipt(conn: sqlite3.Connection, expense_id: int, filename: str, data: bytes, added_at: str) -> int:
    """Attach a photo or PDF to an expense and return the receipt id. Raises ValueError if it can't be used."""
    if not conn.execute("SELECT 1 FROM expenses WHERE id=?", (expense_id,)).fetchone():
        raise ValueError("That expense no longer exists.")
    if not data:
        raise ValueError(f"{filename or 'The file'} is empty.")
    if len(data) > MAX_RECEIPT_BYTES:
        raise ValueError(f"{filename} is larger than {MAX_RECEIPT_BYTES // (1024 * 1024)} MB.")
    mimetype = sniff_receipt_type(data)
    if mimetype is None:
        raise ValueError(f"{filename} isn't a photo or PDF. The tool supports JPEG, PNG, WebP, GIF, HEIC, and PDF.")
    return conn.execute(
        "INSERT INTO receipts (expense_id, filename, mimetype, data, added_at) VALUES (?,?,?,?,?)",
        (expense_id, filename or "receipt", mimetype, data, added_at)).lastrowid


def receipts_for(conn: sqlite3.Connection, expense_id: int) -> list[sqlite3.Row]:
    """An expense's receipts (without the file contents), oldest first."""
    return conn.execute(
        "SELECT id, expense_id, filename, mimetype, length(data) AS size, added_at "
        "FROM receipts WHERE expense_id=? ORDER BY id", (expense_id,)).fetchall()


def receipt_counts(conn: sqlite3.Connection) -> dict[int, int]:
    return {r[0]: r[1] for r in conn.execute("SELECT expense_id, COUNT(*) FROM receipts GROUP BY expense_id")}


def delete_receipt(conn: sqlite3.Connection, receipt_id: int) -> int | None:
    """Remove one receipt; returns its expense id (None if it was already gone)."""
    row = conn.execute("SELECT expense_id FROM receipts WHERE id=?", (receipt_id,)).fetchone()
    if row:
        conn.execute("DELETE FROM receipts WHERE id=?", (receipt_id,))
    return row["expense_id"] if row else None


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='undo_log'").fetchone():
        # Databases from the one-level undo: keep that saved action as the first history entry.
        conn.execute("INSERT INTO undo_history (action, label, created_at, payload) "
                     "SELECT action, label, created_at, payload FROM undo_log")
        conn.execute("DROP TABLE undo_log")
    existing =[r["name"] for r in conn.execute("PRAGMA table_info(expenses)")]
    for column, sql_type in (("kind", "TEXT"), ("batch", "INTEGER"), ("reasons", "TEXT")):
        if column not in existing:  # databases created before this column existed
            conn.execute(f"ALTER TABLE expenses ADD COLUMN {column} {sql_type}")
    if "tax_line" not in [r["name"] for r in conn.execute("PRAGMA table_info(categories)")]:
        conn.execute("ALTER TABLE categories ADD COLUMN tax_line TEXT")  # database from before tax export
        conn.executemany("UPDATE categories SET tax_line=? WHERE name=?",
                         [(line, name) for name, line in DEFAULT_TAX_LINES.items()])
    conn.execute("UPDATE expenses SET kind='revenue' WHERE kind='deposit'")  # deposits now count as revenue
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
        conn.executemany("INSERT INTO categories (name, tax_line) VALUES (?, ?)",
                         [(c, DEFAULT_TAX_LINES.get(c)) for c in DEFAULT_CATEGORIES])
        conn.executemany("INSERT OR IGNORE INTO rules VALUES (?, ?)", DEFAULT_RULES)
        conn.commit()
    return conn


_NOISE_WORDS = {
    "checkcard", "purchase", "pos", "debit", "card", "recurring", "online", "payment",
    "ach", "des", "id", "transfer", "the", "to", "from", "of",
}


def charges_negative(conn: sqlite3.Connection) -> bool:
    """Display setting: show charges as negative numbers (like a bank statement). Default on."""
    row = conn.execute("SELECT value FROM settings WHERE key='charges_negative'").fetchone()
    return row is None or row["value"] == "1"


def set_charges_negative(conn: sqlite3.Connection, value: bool) -> None:
    conn.execute("INSERT OR REPLACE INTO settings VALUES ('charges_negative', ?)", ("1" if value else "0",))


def merchant_key(description: str) -> str:
    """Identify the vendor in a bank description: first two meaningful words, lowercased.

    Skips words containing digits (dates, store numbers) and common bank filler like
    'CHECKCARD' so that different charges from one vendor share a key.
    """
    words = [w for w in re.findall(r"[a-z0-9]+", description.lower())
             if w not in _NOISE_WORDS and not any(ch.isdigit() for ch in w)]
    return " ".join(words[:2])


def _history(conn: sqlite3.Connection) -> dict[str, dict[str, tuple[int, int]]]:
    """Vendor key -> {category: (times she used it, position of the latest use)}."""
    counts: dict[str, dict[str, tuple[int, int]]] = {}
    rows = conn.execute(
        "SELECT description, category FROM expenses WHERE category IS NOT NULL ORDER BY date, id"
    ).fetchall()
    for i, row in enumerate(rows):
        key = merchant_key(row["description"])
        if not key:
            continue
        cats = counts.setdefault(key, {})
        cats[row["category"]] = (cats.get(row["category"], (0, 0))[0] + 1, i)
    return counts


def _top_category(cats: dict[str, tuple[int, int]]) -> str:
    """The category she used most (ties go to the most recent)."""
    return max(cats, key=lambda c: cats[c])


def explain_suggestion(conn: sqlite3.Connection, description: str, history=None,
                       rules: list | None = None) -> dict:
    """Suggest a category and say why.

    Returns {"category", "source", "confidence", "reason"}. `source` is "history" (her past
    choices for this vendor), "saved" (a vendor rule she taught the tool), "builtin" (a rule that
    ships with the tool), or "none". `confidence` is "high", "medium", "low", or None.
    """
    if history is None:
        history = _history(conn)
    key = merchant_key(description)
    vendor = key.title()
    cats = history.get(key)
    if cats:
        top = _top_category(cats)
        times = cats[top][0]
        total = sum(n for n, _ in cats.values())
        noun = "charge" if total == 1 else "charges"
        reason = f"You categorized {times} of {total} past {vendor} {noun} as {top}."
        others = sorted((c for c in cats if c != top), key=lambda c: -cats[c][0])
        if others:
            reason += " The others went to " + _join(others) + "."
        share = times / total
        if share == 1 and total >= 2:
            confidence = "high"
        elif share >= 0.6 or total == 1:
            confidence = "medium"
        else:
            confidence = "low"
        return {"category": top, "source": "history", "confidence": confidence, "reason": reason}
    desc = description.lower()
    if rules is None:
        rules = conn.execute("SELECT keyword, category FROM rules").fetchall()
    for rule in sorted(rules, key=lambda r: len(r["keyword"]), reverse=True):
        if rule["keyword"] in desc:
            category = rule["category"]
            if (rule["keyword"], category) in DEFAULT_RULES:
                reason = (f"The description contains “{rule['keyword']}”, "
                          f"which the tool's built-in rules file under {category}.")
                return {"category": category, "source": "builtin", "confidence": "medium", "reason": reason}
            reason = f"You told the tool to file “{rule['keyword']}” charges under {category}."
            return {"category": category, "source": "saved", "confidence": "high", "reason": reason}
    if key:
        reason = f"The tool hasn't seen {vendor} before, and no built-in rule matches it."
    else:
        reason = "The description has no vendor name the tool can recognize."
    return {"category": None, "source": "none", "confidence": None, "reason": reason}


def _join(items: list[str]) -> str:
    """'A', 'A and B', or 'A, B, and C'."""
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def suggest_category(conn: sqlite3.Connection, description: str, history=None) -> str | None:
    """Suggest a category: her own past choices for this vendor first, then vendor rules."""
    return explain_suggestion(conn, description, history)["category"]


def explain_charges(conn: sqlite3.Connection, expenses) -> dict[int, dict]:
    """Map each expense id to its suggestion and the reason for it."""
    history = _history(conn)
    rules = conn.execute("SELECT keyword, category FROM rules").fetchall()
    return {e["id"]: explain_suggestion(conn, e["description"], history, rules) for e in expenses}


def similar_charges(conn: sqlite3.Connection, expense_id: int, category: str) -> list[sqlite3.Row]:
    """Other business charges from the same vendor that don't have `category` yet (newest first).

    Each row is a charge that is either uncategorized or filed under a different category.
    """
    row = conn.execute("SELECT description FROM expenses WHERE id=?", (expense_id,)).fetchone()
    key = merchant_key(row["description"]) if row else ""
    if not key:
        return []
    rows = conn.execute(
        "SELECT * FROM expenses WHERE id != ? AND kind IS NULL AND (category IS NULL OR category != ?) "
        "ORDER BY date DESC, id DESC", (expense_id, category)).fetchall()
    return [r for r in rows if merchant_key(r["description"]) == key]


def apply_category(conn: sqlite3.Connection, ids: list[int], category: str) -> int:
    """Set one category on several business charges. Returns how many were changed."""
    add_category(conn, category)
    changed = 0
    for i in ids:
        changed += conn.execute("UPDATE expenses SET category=? WHERE id=? AND kind IS NULL",
                                (category, i)).rowcount
    return changed


def remember_vendor(conn: sqlite3.Connection, description: str, category: str) -> None:
    """Suggest `category` for this vendor on future charges and imports."""
    key = merchant_key(description)
    if key:
        conn.execute("INSERT OR REPLACE INTO rules VALUES (?, ?)", (key, category))


def grouped_suggestions(conn: sqlite3.Connection) -> tuple[dict[str, list], list]:
    """Group uncategorized expenses by suggested category. Returns (groups, no_suggestion)."""
    history = _history(conn)
    rules = conn.execute("SELECT keyword, category FROM rules").fetchall()
    groups: dict[str, list] = {}
    unknown = []
    for exp in conn.execute(
            "SELECT * FROM expenses WHERE category IS NULL AND kind IS NULL ORDER BY date DESC, id DESC"):
        cat = explain_suggestion(conn, exp["description"], history, rules)["category"]
        if cat:
            groups.setdefault(cat, []).append(exp)
        else:
            unknown.append(exp)
    return dict(sorted(groups.items())), unknown


def categories(conn: sqlite3.Connection) -> list[str]:
    return [r["name"] for r in conn.execute("SELECT name FROM categories ORDER BY name")]


def add_category(conn: sqlite3.Connection, name: str) -> None:
    conn.execute("INSERT OR IGNORE INTO categories (name) VALUES (?)", (name.strip(),))


def category_tax_lines(conn: sqlite3.Connection) -> list[dict]:
    """Every category with its Schedule C line key (None = not assigned yet)."""
    return [dict(r) for r in conn.execute("SELECT name, tax_line FROM categories ORDER BY name")]


def set_tax_line(conn: sqlite3.Connection, category: str, tax_line: str | None) -> None:
    if tax_line is not None and tax_line not in TAX_LINE_NAMES:
        raise ValueError(f"Unknown Schedule C line: {tax_line}")
    conn.execute("UPDATE categories SET tax_line=? WHERE name=?", (tax_line, category))


def tax_years(conn: sqlite3.Connection) -> list[str]:
    years = {r[0] for r in conn.execute("SELECT DISTINCT substr(date, 1, 4) FROM expenses WHERE kind IS NULL")}
    years |= set(deductions.mileage_years(conn))
    years |= {r[0] for r in conn.execute("SELECT year FROM home_studio")}
    return sorted(years, reverse=True)


def tax_report(conn: sqlite3.Connection, year: str) -> dict:
    """Business expenses for one calendar year, as spent amounts (refunds reduce them).

    Returns {"year", "lines": [...], "total", "unassigned": [...], "uncategorized"}, where each
    line is {"key", "name", "total", "categories": [(category, total), ...]}. Categories with no
    tax line yet are listed in "unassigned" and uncategorized charges in "uncategorized" rather
    than being guessed onto a line; both are included in "total". "revenue" is the year's gross
    receipts (charges labeled revenue) and "net" is revenue minus "total".
    """
    cat_total = {r["category"]: r["total"] for r in conn.execute(
        "SELECT category, SUM(amount) AS total FROM expenses "
        "WHERE kind IS NULL AND category IS NOT NULL AND substr(date, 1, 4) = ? GROUP BY category", (year,))}
    uncategorized = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM expenses "
        "WHERE kind IS NULL AND category IS NULL AND substr(date, 1, 4) = ?", (year,)).fetchone()[0]
    by_line: dict[str, list[tuple[str, float]]] = {}
    unassigned: list[tuple[str, float]] = []
    for cat in sorted(cat_total):
        row = conn.execute("SELECT tax_line FROM categories WHERE name=?", (cat,)).fetchone()
        key = row["tax_line"] if row else None
        if key in TAX_LINE_NAMES:
            by_line.setdefault(key, []).append((cat, cat_total[cat]))
        else:
            unassigned.append((cat, cat_total[cat]))
    extra = deductions.report_items(conn, year)  # mileage log and home studio, which have no charge
    for key, label, amount in extra:
        by_line.setdefault(key, []).append((label, amount))
    lines = [{"key": key, "name": name, "categories": by_line[key],
              "total": sum(t for _, t in by_line[key])}
             for key, name in SCHEDULE_C_LINES if key in by_line]
    total = sum(l["total"] for l in lines) + sum(t for _, t in unassigned) + uncategorized
    revenue = revenue_total(conn, year)  # same figure as the Profit & loss page
    home = sum(a for k, _, a in extra if k == deductions.HOME_LINE)
    # The IRS caps the home deduction at the business's profit before it. Flag it; don't change the number.
    return {"year": year, "lines": lines, "unassigned": unassigned,
            "uncategorized": uncategorized, "total": total,
            "revenue": revenue, "net": revenue - total,
            # Schedule C line 28 leaves out the home deduction, which has its own line 30.
            "home": home, "expenses_before_home": total - home,
            "home_over_limit": home > 0 and home > max(revenue - (total - home), 0)}


def uncategorized_count(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM expenses WHERE category IS NULL AND kind IS NULL").fetchone()[0]


KINDS = {"revenue": "Revenue", "personal": "Not a business expense"}


def set_kind(conn: sqlite3.Connection, expense_id: int, kind: str | None) -> None:
    """Mark a line item as revenue (counts as income) or not business (ignored), or restore it with kind=None."""
    if kind is not None and kind not in KINDS:
        raise ValueError(f"Unknown kind: {kind}")
    conn.execute("UPDATE expenses SET kind=?, category=NULL WHERE id=?", (kind, expense_id))


def _last_batch(conn: sqlite3.Connection) -> int | None:
    return conn.execute(
        "SELECT MAX(COALESCE(batch, 0)) FROM expenses WHERE source='card-import'").fetchone()[0]


def next_batch(conn: sqlite3.Connection) -> int:
    return (_last_batch(conn) or 0) + 1


def last_import_count(conn: sqlite3.Connection) -> int:
    batch = _last_batch(conn)
    if batch is None:
        return 0
    return conn.execute(
        "SELECT COUNT(*) FROM expenses WHERE source='card-import' AND COALESCE(batch, 0)=?",
        (batch,)).fetchone()[0]


def flip_last_import(conn: sqlite3.Connection) -> int:
    """Swap + and - on every charge from the most recent CSV import (for a wrong sign choice)."""
    batch = _last_batch(conn)
    if batch is None:
        return 0
    cur = conn.execute(
        "UPDATE expenses SET amount = -amount WHERE source='card-import' AND COALESCE(batch, 0)=?",
        (batch,))
    return cur.rowcount


def record_import(conn: sqlite3.Connection, batch: int, filename: str, imported_at: str) -> None:
    conn.execute("INSERT OR REPLACE INTO imports VALUES (?, ?, ?)", (batch, filename, imported_at))


def list_imports(conn: sqlite3.Connection) -> list[dict]:
    """One entry per CSV import, newest first, with how much work has been done on it."""
    rows = conn.execute(
        """SELECT COALESCE(e.batch, 0) AS batch, COUNT(*) AS charges,
                  MIN(e.date) AS first_date, MAX(e.date) AS last_date,
                  SUM(e.category IS NOT NULL OR e.kind IS NOT NULL) AS handled,
                  i.filename, i.imported_at,
                  (SELECT COUNT(*) FROM receipts r JOIN expenses x ON x.id = r.expense_id
                   WHERE x.source = 'card-import' AND COALESCE(x.batch, 0) = COALESCE(e.batch, 0)) AS receipts
           FROM expenses e LEFT JOIN imports i ON i.batch = COALESCE(e.batch, 0)
           WHERE e.source = 'card-import'
           GROUP BY COALESCE(e.batch, 0) ORDER BY 1 DESC"""
    ).fetchall()
    return [dict(r) for r in rows]


def delete_import(conn: sqlite3.Connection, batch: int) -> int:
    """Delete every charge from one CSV import (manual expenses are never touched).

    Category choices on the deleted charges are kept as vendor rules so the next upload
    is still suggested the same categories.
    """
    where = "source='card-import' AND COALESCE(batch, 0)=?"
    for row in conn.execute(
            f"SELECT description, category FROM expenses WHERE {where} AND category IS NOT NULL", (batch,)):
        key = merchant_key(row["description"])
        if key:
            conn.execute("INSERT OR IGNORE INTO rules VALUES (?, ?)", (key, row["category"]))
    conn.execute(f"DELETE FROM receipts WHERE expense_id IN (SELECT id FROM expenses WHERE {where})", (batch,))
    deleted = conn.execute(f"DELETE FROM expenses WHERE {where}", (batch,)).rowcount
    conn.execute("DELETE FROM imports WHERE batch=?", (batch,))
    return deleted


# Why an expense gets entered by hand: key -> (label, hint). The keys go in the database, so keep them stable.
REASONS = {
    "cash": ("Paid in cash", "No bank or card record exists."),
    "venmo-zelle": ("Paid with Venmo or Zelle", "She does not import that account."),
    "personal-card": ("Paid with a personal card or check", "She does not import that statement."),
    "mileage": ("Mileage", "Miles driven times the IRS rate. No charge exists."),
    "partial": ("Business share of a mixed purchase", "Phone, internet, home office, or a split receipt."),
    "not-yet": ("Statement has not arrived yet", "When the statement arrives, the tool offers to merge the two."),
}


def reason_labels(keys: str | None) -> list[str]:
    """Turn a stored comma-separated reasons string into display labels."""
    return [REASONS[k][0] for k in (keys or "").split(",") if k in REASONS]


def add_expense(conn, date, description, amount, category=None, notes="", source="manual",
                batch=None, skip_duplicates=True, reasons=None) -> bool:
    """Insert an expense. Imported rows that already exist (same date/description/amount/source) are skipped."""
    if source != "manual" and skip_duplicates:
        dup = conn.execute(
            "SELECT 1 FROM expenses WHERE date=? AND description=? AND amount=? AND source=?",
            (date, description, amount, source),
        ).fetchone()
        if dup:
            return False
    conn.execute(
        "INSERT INTO expenses (date, description, amount, category, notes, source, batch, reasons) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (date, description, amount, category or None, notes, source, batch, ",".join(reasons or []) or None),
    )
    return True


def add_imported(conn, rows, source, batch) -> int:
    """Insert imported (date, description, amount) rows and return how many were new.

    Identical rows within one file are real, separate charges, so for each distinct row we add only the
    shortfall between how many the file has and how many are already saved (re-uploads add nothing).
    """
    added = 0
    for (date, desc, amt), n in Counter(rows).items():
        have = conn.execute(
            "SELECT COUNT(*) FROM expenses WHERE date=? AND description=? AND amount=? AND source=?",
            (date, desc, amt, source)).fetchone()[0]
        for _ in range(max(0, n - have)):
            added += add_expense(conn, date, desc, amt, source=source, batch=batch, skip_duplicates=False)
    return added


DUPLICATE_WINDOW_DAYS = 7  # a card usually posts a purchase within a few days, so allow a week


def possible_duplicates(conn: sqlite3.Connection) -> list[dict]:
    """Hand-entered expenses that may be the same purchase as an imported charge.

    A pair matches when the amounts are equal and the dates are within DUPLICATE_WINDOW_DAYS. The
    description never counts, because her own words ("Reformer springs") differ from the bank's.
    Each expense appears in at most one pair (closest dates first), and pairs she marked as
    different are skipped. Each item is {"manual": row, "imported": row, "days_apart": int}.
    """
    pairs = conn.execute(
        "SELECT m.id AS mid, i.id AS iid, CAST(ABS(julianday(m.date) - julianday(i.date)) AS INTEGER) AS gap "
        "FROM expenses m JOIN expenses i ON ROUND(m.amount, 2) = ROUND(i.amount, 2) "
        "WHERE m.source = 'manual' AND i.source = 'card-import' AND m.kind IS NULL AND i.kind IS NULL "
        "AND ABS(julianday(m.date) - julianday(i.date)) <= ? "
        "AND NOT EXISTS (SELECT 1 FROM not_duplicates n WHERE n.manual_id = m.id AND n.imported_id = i.id) "
        "ORDER BY gap, m.id, i.id", (DUPLICATE_WINDOW_DAYS,)).fetchall()
    used_manual, used_imported, found = set(), set(), []
    for p in pairs:
        if p["mid"] in used_manual or p["iid"] in used_imported:
            continue
        used_manual.add(p["mid"])
        used_imported.add(p["iid"])
        found.append({"manual": conn.execute("SELECT * FROM expenses WHERE id=?", (p["mid"],)).fetchone(),
                      "imported": conn.execute("SELECT * FROM expenses WHERE id=?", (p["iid"],)).fetchone(),
                      "days_apart": p["gap"]})
    found.sort(key=lambda f: (f["imported"]["date"], f["imported"]["id"]), reverse=True)
    return found


def merge_duplicate(conn: sqlite3.Connection, manual_id: int, imported_id: int) -> bool:
    """Fold a hand-entered expense into the imported charge that is the same purchase.

    The imported charge stays (its date, description, and amount come from the statement, and a
    re-import still recognizes it). It receives everything she added by hand: all receipts, her notes,
    her description when it differs (as a note), and her category when the charge has none.
    The hand-entered copy is then deleted. Returns False, changing nothing, if either side is gone.
    """
    man = conn.execute("SELECT * FROM expenses WHERE id=? AND source='manual'", (manual_id,)).fetchone()
    imp = conn.execute("SELECT * FROM expenses WHERE id=? AND source='card-import'", (imported_id,)).fetchone()
    if man is None or imp is None:
        return False
    notes = [n for n in (imp["notes"], man["notes"]) if n]
    if man["description"].strip().lower() != imp["description"].strip().lower():
        notes.append(f'Entered by hand as "{man["description"]}"')
    conn.execute("UPDATE receipts SET expense_id=? WHERE expense_id=?", (imported_id, manual_id))
    conn.execute("UPDATE expenses SET notes=?, category=COALESCE(category, ?) WHERE id=?",
                 ("; ".join(notes), man["category"], imported_id))
    conn.execute("DELETE FROM not_duplicates WHERE manual_id=? OR imported_id=?", (manual_id, manual_id))
    conn.execute("DELETE FROM expenses WHERE id=?", (manual_id,))
    return True


def keep_both(conn: sqlite3.Connection, manual_id: int, imported_id: int) -> None:
    """Remember that these two are different purchases, so the tool stops asking about the pair."""
    conn.execute("INSERT OR IGNORE INTO not_duplicates (manual_id, imported_id) VALUES (?, ?)",
                 (manual_id, imported_id))


def revenue_total(conn: sqlite3.Connection, date_prefix: str) -> float:
    """Revenue for a month ('2026-11') or year ('2026'). A credit is stored negative, so use the size of each amount."""
    return conn.execute(
        "SELECT COALESCE(SUM(ABS(amount)), 0) FROM expenses WHERE kind='revenue' AND date LIKE ?",
        (date_prefix + "%",)).fetchone()[0]


def profit_loss_years(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT substr(date, 1, 4) FROM expenses WHERE kind IS NULL OR kind='revenue' ORDER BY 1 DESC")]


def profit_loss(conn: sqlite3.Connection, year: str) -> dict:
    """Revenue, expenses and net income for a calendar year, month by month and in total.

    Expenses are business expenses only (refunds reduce them); 'personal' items are ignored.
    Months are listed only if they have any revenue or expenses.
    """
    revenue = {r["m"]: r["total"] for r in conn.execute(
        "SELECT substr(date, 1, 7) AS m, SUM(ABS(amount)) AS total FROM expenses "
        "WHERE kind='revenue' AND substr(date, 1, 4) = ? GROUP BY m", (year,))}
    expenses = {r["m"]: r["total"] for r in conn.execute(
        "SELECT substr(date, 1, 7) AS m, SUM(amount) AS total FROM expenses "
        "WHERE kind IS NULL AND substr(date, 1, 4) = ? GROUP BY m", (year,))}
    months = [{"month": m, "revenue": revenue.get(m, 0.0), "expenses": expenses.get(m, 0.0),
               "net": revenue.get(m, 0.0) - expenses.get(m, 0.0)}
              for m in sorted(set(revenue) | set(expenses))]
    for m in months:
        m["margin"] = m["net"] / m["revenue"] * 100 if m["revenue"] else None
    total_revenue = sum(m["revenue"] for m in months)
    total_expenses = sum(m["expenses"] for m in months)
    by_category = [(r["category"], r["total"]) for r in conn.execute(
        "SELECT COALESCE(category, 'Uncategorized') AS category, SUM(amount) AS total FROM expenses "
        "WHERE kind IS NULL AND substr(date, 1, 4) = ? GROUP BY 1 ORDER BY total DESC", (year,))]
    net = total_revenue - total_expenses
    return {
        "year": year, "months": months, "revenue": total_revenue, "expenses": total_expenses,
        "net": net, "margin": net / total_revenue * 100 if total_revenue else None,
        "by_category": by_category,
        "latest": months[-1] if months else None,
        "previous": months[-2] if len(months) > 1 else None,
        "best": max(months, key=lambda m: m["net"]) if months else None,
        "average_net": net / len(months) if months else 0.0,
    }


# ---- Undo (one level: the last import or categorization) -----------------------------------

UNDO_EXPIRY_DAYS = 7  # a saved undo is dropped after this long, so a stale one can't linger
UNDO_MAX_ENTRIES = 5  # how many recent actions Undo remembers


def charges_phrase(n: int) -> str:
    return f"{n} charge" + ("" if n == 1 else "s")


def _state_text(category: str | None, kind: str | None) -> str:
    return KINDS.get(kind, kind) if kind else (category or "Uncategorized")


def save_undo(conn: sqlite3.Connection, action: str, label: str, payload: dict,
              now: datetime | None = None) -> None:
    """Remember this action so Undo can reverse it. Only the last UNDO_MAX_ENTRIES actions are kept."""
    conn.execute("INSERT INTO undo_history (action, label, created_at, payload) VALUES (?, ?, ?, ?)",
                 (action, label, (now or datetime.now()).isoformat(sep=" "), json.dumps(payload)))
    conn.execute("DELETE FROM undo_history WHERE id NOT IN "
                 "(SELECT id FROM undo_history ORDER BY id DESC LIMIT ?)", (UNDO_MAX_ENTRIES,))


def clear_undo(conn: sqlite3.Connection, entry_id: int) -> None:
    """Drop one history entry (after it was undone or found to have nothing left to reverse)."""
    conn.execute("DELETE FROM undo_history WHERE id=?", (entry_id,))


def get_undo(conn: sqlite3.Connection, now: datetime | None = None) -> dict | None:
    """The most recent undoable action, or None. Expired entries are deleted here."""
    cutoff = (now or datetime.now()) - timedelta(days=UNDO_EXPIRY_DAYS)
    expired = conn.execute("DELETE FROM undo_history WHERE created_at < ?",
                           (cutoff.isoformat(sep=" "),)).rowcount
    if expired:
        conn.commit()
    row = conn.execute("SELECT * FROM undo_history ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:
        return None
    expires = datetime.fromisoformat(row["created_at"]) + timedelta(days=UNDO_EXPIRY_DAYS)
    return {"id": row["id"], "action": row["action"], "label": row["label"], "created_at": row["created_at"],
            "expires_at": expires, "payload": json.loads(row["payload"]),
            "earlier": [{"label": r["label"], "created_at": r["created_at"]} for r in conn.execute(
                "SELECT label, created_at FROM undo_history WHERE id < ? ORDER BY id DESC", (row["id"],))]}


def snapshot_states(conn: sqlite3.Connection, ids: list[int]) -> dict[int, tuple]:
    """(category, kind) of each existing expense, taken before a categorization changes them."""
    out = {}
    for i in dict.fromkeys(ids):
        r = conn.execute("SELECT category, kind FROM expenses WHERE id=?", (i,)).fetchone()
        if r:
            out[i] = (r["category"], r["kind"])
    return out


def save_categorize_undo(conn: sqlite3.Connection, label: str, before: dict[int, tuple],
                         now: datetime | None = None) -> None:
    """Call after the change (before commit) with the `snapshot_states` taken before it.

    `label` may contain {charges}, replaced by e.g. "3 charges". Charges that didn't actually
    change are left out; if nothing changed, the previous undo is kept.
    """
    after = snapshot_states(conn, list(before))
    rows = [{"id": i, "before": list(before[i]), "after": list(after[i])}
            for i in before if i in after and before[i] != after[i]]
    if rows:
        save_undo(conn, "categorize", label.replace("{charges}", charges_phrase(len(rows))),
                  {"rows": rows}, now)


def save_import_undo(conn: sqlite3.Connection, batch: int, name: str, now: datetime | None = None) -> None:
    """Call right after an import has added its charges (before commit)."""
    rows = [{"id": r["id"], "amount": r["amount"]} for r in conn.execute(
        "SELECT id, amount FROM expenses WHERE source='card-import' AND COALESCE(batch, 0)=?", (batch,))]
    if rows:
        save_undo(conn, "import", f"Imported {charges_phrase(len(rows))} from {name}",
                  {"batch": batch, "rows": rows}, now)


def _edited_reason(conn: sqlite3.Connection, exp: sqlite3.Row, imported_amount: float) -> str | None:
    """Why an imported charge must be kept when its import is undone (None = untouched since import)."""
    if exp["category"] is not None or exp["kind"] is not None:
        return "you categorized or marked it since the import"
    if exp["notes"]:
        return "it has notes"
    if abs(exp["amount"]) != abs(imported_amount):
        return "you edited the amount"
    if conn.execute("SELECT 1 FROM receipts WHERE expense_id=?", (exp["id"],)).fetchone():
        return "it has a receipt"
    return None


def _undo_rows(conn: sqlite3.Connection, undo: dict) -> tuple[list[dict], list[dict]]:
    """Split the saved action's charges into (will be reversed, skipped because edited since)."""
    revert, skipped = [], []
    for item in undo["payload"]["rows"]:
        exp = conn.execute("SELECT * FROM expenses WHERE id=?", (item["id"],)).fetchone()
        if exp is None:  # already deleted by other means: nothing left to reverse
            continue
        info = {"id": exp["id"], "date": exp["date"], "description": exp["description"], "amount": exp["amount"]}
        if undo["action"] == "import":
            reason = _edited_reason(conn, exp, item["amount"])
            info.update({"from": "In your expenses", "to": "Gone"})
        else:
            reason = None if [exp["category"], exp["kind"]] == item["after"] else "you changed it again since"
            info.update({"from": _state_text(*item["after"]), "to": _state_text(*item["before"]),
                         "before": item["before"]})
        if reason:
            info["reason"] = reason
            skipped.append(info)
        else:
            revert.append(info)
    return revert, skipped


def undo_plan(conn: sqlite3.Connection, now: datetime | None = None) -> dict | None:
    """What Undo would do right now: the action, the charges it will reverse, and those it will skip."""
    undo = get_undo(conn, now)
    if undo is None:
        return None
    revert, skipped = _undo_rows(conn, undo)
    return {"id": undo["id"], "action": undo["action"], "label": undo["label"],
            "created_at": undo["created_at"], "expires_at": undo["expires_at"],
            "earlier": undo["earlier"], "revert": revert, "skipped": skipped}


def apply_undo(conn: sqlite3.Connection, now: datetime | None = None) -> dict | None:
    """Reverse the saved action, skipping charges edited since. Returns {"label", "reverted", "skipped"}."""
    undo = get_undo(conn, now)
    if undo is None:
        return None
    revert, skipped = _undo_rows(conn, undo)
    if undo["action"] == "import":
        for r in revert:
            conn.execute("DELETE FROM expenses WHERE id=?", (r["id"],))
        batch = undo["payload"]["batch"]
        if not conn.execute("SELECT 1 FROM expenses WHERE source='card-import' AND COALESCE(batch, 0)=?",
                            (batch,)).fetchone():
            conn.execute("DELETE FROM imports WHERE batch=?", (batch,))
    else:
        for r in revert:
            conn.execute("UPDATE expenses SET category=?, kind=? WHERE id=?", (*r["before"], r["id"]))
    clear_undo(conn, undo["id"])
    return {"label": undo["label"], "reverted": len(revert), "skipped": len(skipped)}
