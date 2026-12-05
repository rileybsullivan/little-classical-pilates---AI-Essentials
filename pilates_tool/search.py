"""Free-text search across every charge: vendor, notes, category, amount, date, status, and receipts.

Every word or phrase in the query must match (AND). Special forms:
  "exact phrase"     quoted text, matched as one phrase
  $45.00, 45         a charge of that amount (a plain number also matches text, like a store number)
  >100, <=20, $10-50 amounts above, below, or between (the sign of the charge never matters)
  2026, 2026-11,     dates (also 11/5/2026 and 11/2026)
  2026-11-05
  uncategorized, revenue, personal, receipt   status words
"""
import re
import sqlite3

from . import db

MAX_RESULTS = 500

_TOKEN = re.compile(r'"([^"]*)"|(\S+)')
_MONEY = r"\$?\s*(\d[\d,]*(?:\.\d+)?|\.\d+)"
_RANGE = re.compile(rf"^{_MONEY}\s*(?:-|\.\.|to)\s*{_MONEY}$")
_COMPARE = re.compile(rf"^(>=|<=|>|<)\s*{_MONEY}$")
_AMOUNT = re.compile(rf"^{_MONEY}$")
_ISO_DATE = re.compile(r"^\d{4}(-\d{1,2}(-\d{1,2})?)?$")
_US_DATE = re.compile(r"^(\d{1,2})/(?:(\d{1,2})/)?(\d{4})$")

_STATUS_WORDS = {
    "uncategorized": "needs category",
    "uncategorised": "needs category",
    "unsorted": "needs category",
}


def _num(text: str) -> float:
    return float(text.replace(",", ""))


def _term_matcher(raw: str, quoted: bool):
    """Return a function (row, haystack) -> bool for one search term."""
    text = raw.strip().lower()
    if quoted:
        return lambda row, hay: text in hay
    if (m := _COMPARE.match(text)):
        op, value = m.group(1), _num(m.group(2))
        compare = {">": lambda a: a > value + 0.004, ">=": lambda a: a >= value - 0.004,
                   "<": lambda a: a < value - 0.004, "<=": lambda a: a <= value + 0.004}[op]
        return lambda row, hay: compare(abs(row["amount"]))
    if _ISO_DATE.match(text):
        parts = text.split("-")
        prefix = "-".join([parts[0]] + [p.zfill(2) for p in parts[1:]])
        return lambda row, hay: row["date"].startswith(prefix)
    if (m := _RANGE.match(text)):
        low, high = sorted((_num(m.group(1)), _num(m.group(2))))
        return lambda row, hay: low - 0.004 <= abs(row["amount"]) <= high + 0.004
    if (m := _US_DATE.match(text)):
        month, day, year = int(m.group(1)), m.group(2), m.group(3)
        prefix = f"{year}-{month:02d}" + (f"-{int(day):02d}" if day else "")
        return lambda row, hay: row["date"].startswith(prefix)
    if (m := _AMOUNT.match(text)):
        value = _num(m.group(1))
        has_dollar = text.startswith("$")
        # A "$" or a decimal point means money. A bare whole number could also be part of a vendor or note.
        is_money = has_dollar or "." in text
        return lambda row, hay: (abs(abs(row["amount"]) - value) < 0.005
                                 or (not is_money and text in hay))
    if text in _STATUS_WORDS:
        return lambda row, hay: row["category"] is None and row["kind"] is None
    if text == "revenue" or text == "income":
        return lambda row, hay: row["kind"] == "revenue"
    if text in ("personal", "ignored"):
        return lambda row, hay: row["kind"] == "personal"
    if text == "receipt" or text == "receipts":
        return lambda row, hay: row["receipts"] > 0
    return lambda row, hay: text in hay


def parse_query(query: str) -> list:
    """Split a query into term matchers. Quotes group a phrase; everything else splits on spaces."""
    matchers = []
    for m in _TOKEN.finditer(query):
        phrase, word = m.group(1), m.group(2)
        if phrase is not None:
            if phrase.strip():
                matchers.append(_term_matcher(phrase, True))
        elif word.strip('"'):
            matchers.append(_term_matcher(word.strip('"'), False))
    return matchers


def _haystack(row: sqlite3.Row, tax_lines: dict[str, str]) -> str:
    """The searchable words for one charge, lowercased. Dates and amounts have their own terms."""
    tax = tax_lines.get(row["category"] or "", "")
    status = db.KINDS.get(row["kind"], "") if row["kind"] else ""
    if row["category"] is None and row["kind"] is None:
        status = "uncategorized needs category"
    parts = [row["description"], row["notes"], row["category"] or "", tax, status,
             row["source"], row["receipt_files"] or "", row["import_file"] or ""]
    return "\n".join(parts).lower()


def search(conn: sqlite3.Connection, query: str) -> dict:
    """Find charges matching every term in `query`.

    Returns {"rows": [...up to MAX_RESULTS rows, newest first...], "count", "truncated",
    "expense_total", "revenue_count", "personal_count", "terms"}. Each row is a dict with the
    charge's columns plus "receipts" (how many files are attached).
    """
    matchers = parse_query(query)
    if not matchers:
        return {"rows": [], "count": 0, "truncated": False, "expense_total": 0.0,
                "revenue_count": 0, "personal_count": 0, "terms": 0}
    tax_lines = {c["name"]: db.TAX_LINE_NAMES.get(c["tax_line"], "") for c in db.category_tax_lines(conn)}
    rows = conn.execute(
        """SELECT e.*,
                  (SELECT COUNT(*) FROM receipts r WHERE r.expense_id = e.id) AS receipts,
                  (SELECT GROUP_CONCAT(r.filename, ' ') FROM receipts r WHERE r.expense_id = e.id) AS receipt_files,
                  i.filename AS import_file
           FROM expenses e LEFT JOIN imports i ON i.batch = COALESCE(e.batch, 0) AND e.source = 'card-import'
           ORDER BY e.date DESC, e.id DESC""").fetchall()
    found = []
    for row in rows:
        hay = _haystack(row, tax_lines)
        if all(match(row, hay) for match in matchers):
            found.append(dict(row))
    return {
        "rows": found[:MAX_RESULTS], "count": len(found), "truncated": len(found) > MAX_RESULTS,
        "expense_total": sum(r["amount"] for r in found if r["kind"] is None),
        "revenue_count": sum(1 for r in found if r["kind"] == "revenue"),
        "personal_count": sum(1 for r in found if r["kind"] == "personal"),
        "terms": len(matchers),
    }
