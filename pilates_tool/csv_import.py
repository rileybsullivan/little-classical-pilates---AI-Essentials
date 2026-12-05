import csv
import io
from datetime import datetime

DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%m-%d-%Y", "%b %d, %Y")


class CsvError(ValueError):
    pass


def _parse_date(text: str) -> str:
    text = text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise CsvError(f"Unrecognized date: {text!r}")


def _parse_amount(text: str) -> float | None:
    text = text.strip().replace("$", "").replace(",", "")
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")")
    value = float(text.strip("()"))
    return -value if negative else value


def _find(headers: list[str], *needles: str) -> int | None:
    for needle in needles:
        for i, h in enumerate(headers):
            if needle in h:
                return i
    return None


def parse(text: str, purchases_are: str = "auto") -> list[tuple[str, str, float]]:
    """Parse a card statement CSV into (date, description, amount) rows.

    Returned amounts are positive for money spent and negative for refunds.
    purchases_are: "positive", "negative", or "auto" (guess from the file).
    """
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise CsvError("The file looks empty.")

    # Some banks put a summary block above the transactions, so look for the real header row.
    for start, row in enumerate(rows):
        headers = [h.strip().lower() for h in row]
        date_i = _find(headers, "transaction date", "trans date", "posting date", "post date", "date")
        desc_i = _find(headers, "description", "merchant", "payee", "name", "memo")
        amt_i = _find(headers, "amount")
        debit_i = _find(headers, "debit")
        credit_i = _find(headers, "credit")
        if date_i is not None and desc_i is not None and (amt_i is not None or debit_i is not None):
            break
    else:
        raise CsvError(
            "Couldn't find Date, Description, and Amount columns. "
            f"First row was: {', '.join(rows[0])}"
        )

    parsed: list[tuple[str, str, float]] = []
    for r in rows[start + 1:]:
        if len(r) <= max(i for i in (date_i, desc_i, amt_i, debit_i, credit_i) if i is not None):
            continue
        try:
            date = _parse_date(r[date_i])
        except CsvError:
            continue  # totals, notes, or other non-transaction lines
        if amt_i is not None:
            amount = _parse_amount(r[amt_i])
        else:  # separate Debit / Credit columns: debit = spent
            debit = _parse_amount(r[debit_i]) if debit_i is not None else None
            credit = _parse_amount(r[credit_i]) if credit_i is not None else None
            amount = abs(debit) if debit else (-abs(credit) if credit else None)
        if amount is None:
            continue
        parsed.append((date, r[desc_i].strip(), amount))

    if not parsed:
        raise CsvError("Found the columns but no transactions with a date and amount.")

    if amt_i is not None:
        if purchases_are == "auto":
            negatives = sum(1 for *_, a in parsed if a < 0)
            purchases_are = "negative" if negatives > len(parsed) / 2 else "positive"
        if purchases_are == "negative":
            parsed = [(d, desc, -a) for d, desc, a in parsed]
    return parsed
