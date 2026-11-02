import re
import sqlite3
from pathlib import Path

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
CREATE TABLE IF NOT EXISTS categories (name TEXT PRIMARY KEY);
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
    kind TEXT,                     -- NULL = business expense; 'deposit' or 'personal' = excluded from totals
    batch INTEGER                  -- which CSV import added it (NULL = the first import, or manual)
);
CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date);
"""


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    existing = [r["name"] for r in conn.execute("PRAGMA table_info(expenses)")]
    for column, sql_type in (("kind", "TEXT"), ("batch", "INTEGER")):
        if column not in existing:  # databases created before this column existed
            conn.execute(f"ALTER TABLE expenses ADD COLUMN {column} {sql_type}")
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
        conn.executemany("INSERT INTO categories VALUES (?)", [(c,) for c in DEFAULT_CATEGORIES])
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


def _history(conn: sqlite3.Connection) -> dict[str, str]:
    """Vendor key -> the category she has used most for it (ties go to the most recent)."""
    counts: dict[str, dict[str, int]] = {}
    last: dict[tuple[str, str], int] = {}
    rows = conn.execute(
        "SELECT description, category FROM expenses WHERE category IS NOT NULL ORDER BY date, id"
    ).fetchall()
    for i, row in enumerate(rows):
        key = merchant_key(row["description"])
        if not key:
            continue
        counts.setdefault(key, {})
        counts[key][row["category"]] = counts[key].get(row["category"], 0) + 1
        last[(key, row["category"])] = i
    return {
        key: max(cats, key=lambda c: (cats[c], last[(key, c)]))
        for key, cats in counts.items()
    }


def suggest_category(conn: sqlite3.Connection, description: str,
                     history: dict[str, str] | None = None) -> str | None:
    """Suggest a category: her own past choices for this vendor first, then built-in vendor rules."""
    if history is None:
        history = _history(conn)
    suggestion = history.get(merchant_key(description))
    if suggestion:
        return suggestion
    desc = description.lower()
    rules = conn.execute("SELECT keyword, category FROM rules").fetchall()
    for rule in sorted(rules, key=lambda r: len(r["keyword"]), reverse=True):
        if rule["keyword"] in desc:
            return rule["category"]
    return None


def grouped_suggestions(conn: sqlite3.Connection) -> tuple[dict[str, list], list]:
    """Group uncategorized expenses by suggested category. Returns (groups, no_suggestion)."""
    history = _history(conn)
    groups: dict[str, list] = {}
    unknown = []
    for exp in conn.execute(
            "SELECT * FROM expenses WHERE category IS NULL AND kind IS NULL ORDER BY date DESC, id DESC"):
        cat = suggest_category(conn, exp["description"], history)
        if cat:
            groups.setdefault(cat, []).append(exp)
        else:
            unknown.append(exp)
    return dict(sorted(groups.items())), unknown


def categories(conn: sqlite3.Connection) -> list[str]:
    return [r["name"] for r in conn.execute("SELECT name FROM categories ORDER BY name")]


def add_category(conn: sqlite3.Connection, name: str) -> None:
    conn.execute("INSERT OR IGNORE INTO categories VALUES (?)", (name.strip(),))


def uncategorized_count(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM expenses WHERE category IS NULL AND kind IS NULL").fetchone()[0]


KINDS = {"deposit": "Deposit", "revenue": "Revenue", "personal": "Not a business expense"}


def set_kind(conn: sqlite3.Connection, expense_id: int, kind: str | None) -> None:
    """Mark a line item as a deposit / personal (excluded from totals), or restore it with kind=None."""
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
                  i.filename, i.imported_at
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
    deleted = conn.execute(f"DELETE FROM expenses WHERE {where}", (batch,)).rowcount
    conn.execute("DELETE FROM imports WHERE batch=?", (batch,))
    return deleted


def add_expense(conn, date, description, amount, category=None, notes="", source="manual",
                batch=None) -> bool:
    """Insert an expense. Imported rows that already exist (same date/description/amount/source) are skipped."""
    if source != "manual":
        dup = conn.execute(
            "SELECT 1 FROM expenses WHERE date=? AND description=? AND amount=? AND source=?",
            (date, description, amount, source),
        ).fetchone()
        if dup:
            return False
    conn.execute(
        "INSERT INTO expenses (date, description, amount, category, notes, source, batch) VALUES (?,?,?,?,?,?,?)",
        (date, description, amount, category or None, notes, source, batch),
    )
    return True
