"""Read bank / credit card statement PDFs into (date, description, amount) rows.

Privacy: only the transaction lines are used. Header text (names, addresses, account
numbers) is never stored, and descriptions are scrubbed of anything that looks like an
account/card number, phone number, email, or SSN before being returned.
"""
import io
import re
from datetime import date, datetime

from .csv_import import CsvError

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
_DATE = rf"(?:\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?|{_MON}\s+\d{{1,2}}(?:,?\s+\d{{4}})?)"
_MONEY = r"[-(]?\$?\s?\d{1,3}(?:,\d{3})*\.\d{2}\)?-?(?:\s?(?:CR|DR))?"

LINE_RE = re.compile(
    rf"^\s*(?P<d1>{_DATE})(?:\s+(?P<d2>{_DATE}))?\s+(?P<desc>.+?)\s+(?P<money>(?:{_MONEY}\s*){{1,3}})$",
    re.IGNORECASE,
)
MONEY_RE = re.compile(_MONEY, re.IGNORECASE)

# Section headings that tell us which direction the lines beneath them go.
# "spend" lines become positive amounts; "credit" lines (payments, deposits, refunds) negative.
CREDIT_HEADS = re.compile(
    r"^\s*(payments?( and other credits?)?|deposits?( and (other )?(additions|credits))?|"
    r"other credits|credits|refunds?( and adjustments)?|additions|interest (paid|earned))\s*:?\s*$", re.I)
SPEND_HEADS = re.compile(
    r"^\s*(purchases?( and (other )?(debits|adjustments))?|(other )?(withdrawals|debits)( and (other )?(subtractions|debits))?|"
    r"checks?( paid)?|electronic (withdrawals|payments)|atm (and|&) debit card withdrawals|fees( charged)?|"
    r"subtractions|interest charged|cash advances)\s*:?\s*$", re.I)
# Balance tables (e.g. Bank of America's "Daily ledger balances") look like dated amounts but aren't charges.
BALANCE_HEADS = re.compile(r"daily (ledger |ending )?balances?|balance summary", re.I)
SKIP_DESC = re.compile(r"beginning balance|ending balance|previous balance|new balance|total |balance forward|"
                       r"statement (period|date)|payment due|minimum payment|credit limit|available credit", re.I)


def scrub(text: str) -> str:
    """Remove account numbers and other personal identifiers from a description."""
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "", text)                          # emails
    text = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", "", text)                             # SSN
    text = re.sub(r"\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b", "", text)              # phone numbers
    text = re.sub(r"(?i)\b(?:acct|account|card|ending|ending in|x+|\*+)[\s#:.-]*[x*]*\d{2,}\b", "", text)  # masked numbers
    text = re.sub(r"[x*]{2,}[\s-]*\d*", "", text, flags=re.I)                     # leftover masks
    text = re.sub(r"\b\d(?:[\s-]?\d){5,}\b", "", text)                            # 6+ digit runs
    text = re.sub(r"#\s*\d{4,}", "", text)                                        # reference/confirmation #s
    return re.sub(r"\s{2,}", " ", text).strip(" -:,")


def _money(token: str) -> float:
    t = token.strip()
    cr = bool(re.search(r"CR$", t, re.I))
    neg = t.startswith("-") or t.endswith("-") or (t.startswith("(") and t.endswith(")")) or t.startswith("(")
    value = float(re.sub(r"[^\d.]", "", re.sub(r"(?i)(CR|DR)$", "", t)))
    # Negative here means "printed as a credit".
    return -value if (neg or cr) else value


def _statement_year(text: str) -> tuple[int, int | None]:
    """Find the statement's year, and its closing month if one is printed."""
    m = re.search(rf"(?:through|to|-|closing date|statement date|period ending)[:\s]+({_DATE})", text, re.I)
    full = re.findall(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text) or []
    if m:
        d = _parse_date(m.group(1), date.today().year, None)
        if d:
            return d.year, d.month
    if full:
        mo, _, y = full[-1]
        return int(y), int(mo)
    years = re.findall(r"\b(20\d{2})\b", text)
    return (int(years[0]) if years else date.today().year), None


def _parse_date(text: str, year: int, close_month: int | None) -> date | None:
    text = text.strip().replace(".", "")
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%b %d, %Y", "%b %d %Y", "%B %d, %Y", "%B %d %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    # No year printed: parse with a leap year attached (Python refuses day-without-year formats).
    for fmt in ("%m/%d/%Y", "%b %d %Y", "%B %d %Y"):
        try:
            d = datetime.strptime(f"{text} 2000" if fmt != "%m/%d/%Y" else f"{text}/2000", fmt)
        except ValueError:
            continue
        y = year - 1 if close_month and d.month > close_month else year  # Dec charges on a Jan statement
        try:
            return date(y, d.month, d.day)
        except ValueError:
            return None
    return None


_START_RE = re.compile(rf"^\s*(?P<d>{_DATE})\*?\s+(?P<desc>\S.*)$", re.I)
_AMOUNT_ONLY_RE = re.compile(rf"^\s*(?P<m>{_MONEY})\s*\W?\s*$", re.I)


def _parse_multiline(text, year, close_month):
    """Statements (e.g. Amex) that print date + merchant on one line, detail lines, then the amount alone."""
    rows = []
    pending = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _START_RE.match(line)
        if m and not MONEY_RE.search(m["desc"]):
            d = _parse_date(m["d"], year, close_month)
            pending = (d.isoformat(), scrub(m["desc"].replace("⧫", ""))) if d else None
            continue
        a = _AMOUNT_ONLY_RE.match(line)
        if a and pending:
            d, desc = pending
            pending = None
            if re.search(r"[A-Za-z]", desc) and not SKIP_DESC.search(desc):
                rows.append((d, desc, _money(a["m"]), None))
    return rows


def available() -> bool:
    """True if the pypdf add-on is installed (CSV import works without it)."""
    try:
        import pypdf  # noqa: F401
    except ImportError:
        return False
    return True


MISSING_MESSAGE = ("PDF import needs an add-on that isn't installed on this computer. Open a terminal in the "
                   "project folder, activate the virtual environment, and run: pip install -e \".[dev]\"")


def extract_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as e:  # pragma: no cover
        raise CsvError(MISSING_MESSAGE) from e
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise CsvError("That PDF is password protected. Remove the password and try again.")
        # Layout mode keeps columns on one line, but returns nothing for some PDFs (e.g. Amex), so fall back.
        return "\n".join((p.extract_text(extraction_mode="layout") or p.extract_text() or "") for p in reader.pages)
    except PdfReadError as e:
        raise CsvError(f"That doesn't look like a valid PDF ({e}).") from e


def parse(data: bytes, purchases_are: str = "auto") -> list[tuple[str, str, float]]:
    """Parse a statement PDF into (date, description, amount); spending positive, credits negative."""
    text = extract_text(data)
    if not text.strip():
        raise CsvError("No text found in that PDF. It may be a scanned image; download the statement "
                       "directly from your bank's website instead (or export a CSV).")
    year, close_month = _statement_year(text)

    rows: list[tuple[str, str, float, str | None]] = []  # date, desc, printed-sign amount, section
    section = None
    for raw in text.splitlines():
        line = re.sub(r"\s{2,}", "  ", raw.strip())
        if not line:
            continue
        line = re.sub(r"\s*[-(]?\s*continued\)?\s*$", "", line, flags=re.I)  # "Deposits ... - continued"
        if BALANCE_HEADS.search(line) and not LINE_RE.match(re.sub(r"\s{2,}", " ", line)):
            section = "skip"
            continue
        if CREDIT_HEADS.match(line):
            section = "credit"
            continue
        if SPEND_HEADS.match(line):
            section = "spend"
            continue
        m = LINE_RE.match(re.sub(r"\s{2,}", " ", line))
        if not m or section == "skip":
            continue
        d = _parse_date(m["d1"], year, close_month)
        desc = scrub(m["desc"])
        if not d or not re.search(r"[A-Za-z]", desc) or SKIP_DESC.search(desc):
            continue
        amounts = MONEY_RE.findall(m["money"])
        rows.append((d.isoformat(), desc, _money(amounts[0]), section))  # 2nd amount, if any, is a running balance

    if not rows:
        rows = _parse_multiline(text, year, close_month)
    if not rows:
        raise CsvError("Couldn't find any transactions in that PDF. Try the CSV download from your bank instead.")

    sectioned = any(s for *_, s in rows)
    out: list[tuple[str, str, float]] = []
    if sectioned:
        for d, desc, amt, s in rows:
            if s == "credit":
                out.append((d, desc, -abs(amt)))
            elif s == "spend":
                out.append((d, desc, abs(amt)))
            else:
                out.append((d, desc, amt))
    else:
        out = [(d, desc, amt) for d, desc, amt, _ in rows]
        if purchases_are == "auto":
            negatives = sum(1 for *_, a in out if a < 0)
            purchases_are = "negative" if negatives > len(out) / 2 else "positive"
        if purchases_are == "negative":
            out = [(d, desc, -a) for d, desc, a in out]
    return out
