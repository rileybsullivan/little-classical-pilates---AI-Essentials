"""Two deductions that never appear on a bank statement: business mileage and the home studio.

Both feed the Schedule C report through report_items(). This module takes a sqlite connection
and never imports db, so db can import it.
"""
import sqlite3
from datetime import date

# IRS standard mileage rate for business use, in dollars per mile: year -> [(first day "MM-DD", rate)].
# The IRS sets one rate each December and sometimes changes it mid-year (2026 did, on July 1; source:
# irs.gov/tax-professionals/standard-mileage-rates). She can override any year on the Mileage page.
DEFAULT_MILEAGE_RATES = {
    "2023": [("01-01", 0.655)],
    "2024": [("01-01", 0.67)],
    "2025": [("01-01", 0.70)],
    "2026": [("01-01", 0.725), ("07-01", 0.76)],
}

# Why she drove: key -> label. The keys go in the database, so keep them stable.
TRIP_PURPOSES = {
    "education": "Continuing education",
    "supplies": "Supply run",
    "client": "Client or studio visit",
    "errand": "Business errand (bank, post office)",
    "other": "Other business trip",
}

SIMPLIFIED_RATE = 5.0       # dollars per square foot
SIMPLIFIED_MAX_SQFT = 300   # the simplified method stops counting at 300 square feet
HOME_METHODS = {"simplified": "Simplified method", "regular": "Regular method (actual costs)"}

MILEAGE_LINE = "9"   # Schedule C: Car and truck expenses
HOME_LINE = "30"     # Schedule C: Expenses for business use of home


# ---- Mileage -------------------------------------------------------------------------------

def default_rate(day: str) -> float:
    """The built-in rate on a date (YYYY-MM-DD). Years after the last known one reuse its final rate."""
    year, md = day[:4], day[5:10]
    if year not in DEFAULT_MILEAGE_RATES:
        known = sorted(DEFAULT_MILEAGE_RATES)
        older = [y for y in known if y < year]
        year = older[-1] if older else known[0]
        md = "12-31" if older else "01-01"
    return [r for start, r in DEFAULT_MILEAGE_RATES[year] if start <= md][-1]


def year_rates(year: str) -> list[tuple[str, float]]:
    """The built-in (first day, rate) periods for a year, for showing on the page."""
    return DEFAULT_MILEAGE_RATES.get(year) or [("01-01", default_rate(f"{year}-12-31"))]


def mileage_rate(conn: sqlite3.Connection, day: str) -> float:
    """The rate for a trip date: her own rate for that year if she set one, else the IRS rate that day."""
    row = conn.execute("SELECT value FROM settings WHERE key=?", (f"mileage_rate_{day[:4]}",)).fetchone()
    return float(row["value"]) if row else default_rate(day)


def rate_is_custom(conn: sqlite3.Connection, year: str) -> bool:
    return conn.execute("SELECT 1 FROM settings WHERE key=?", (f"mileage_rate_{year}",)).fetchone() is not None


def set_mileage_rate(conn: sqlite3.Connection, year: str, rate: float | None) -> None:
    """Save her own rate for a year, or pass None to go back to the built-in rate."""
    key = f"mileage_rate_{year}"
    if rate is None:
        conn.execute("DELETE FROM settings WHERE key=?", (key,))
        return
    if not 0 < rate < 5:
        raise ValueError("Enter the rate in dollars per mile, for example 0.70.")
    conn.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, repr(rate)))


def add_trip(conn: sqlite3.Connection, day: str, miles: float, purpose: str,
             destination: str = "", round_trip: bool = False) -> int:
    """Log one trip. With round_trip, `miles` is one way and the log stores twice that."""
    try:
        date.fromisoformat(day)
    except ValueError:
        raise ValueError("Enter a valid date.") from None
    if purpose not in TRIP_PURPOSES:
        raise ValueError("Pick why you drove.")
    if not miles > 0:
        raise ValueError("Miles must be more than zero.")
    total = round(miles * (2 if round_trip else 1), 1)
    return conn.execute(
        "INSERT INTO mileage (date, miles, purpose, destination) VALUES (?,?,?,?)",
        (day, total, purpose, destination.strip())).lastrowid


def delete_trip(conn: sqlite3.Connection, trip_id: int) -> bool:
    return conn.execute("DELETE FROM mileage WHERE id=?", (trip_id,)).rowcount > 0


def trips(conn: sqlite3.Connection, year: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM mileage WHERE substr(date, 1, 4)=? ORDER BY date DESC, id DESC",
                        (year,)).fetchall()


def mileage_years(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT DISTINCT substr(date, 1, 4) FROM mileage ORDER BY 1 DESC")]


def mileage_summary(conn: sqlite3.Connection, year: str) -> dict:
    """Miles and deduction for a year. Each trip uses the rate in effect on its date.

    "by_rate" lists (rate, miles, deduction) for each rate used. "by_purpose" lists miles per purpose.
    """
    by_rate: dict[float, float] = {}
    by_purpose: dict[str, float] = {}
    for t in trips(conn, year):
        rate = mileage_rate(conn, t["date"])
        by_rate[rate] = by_rate.get(rate, 0) + t["miles"]
        by_purpose[t["purpose"]] = by_purpose.get(t["purpose"], 0) + t["miles"]
    hand_entered = conn.execute(
        "SELECT COUNT(*) FROM expenses WHERE kind IS NULL AND substr(date, 1, 4)=? "
        "AND (',' || COALESCE(reasons, '') || ',') LIKE '%,mileage,%'", (year,)).fetchone()[0]
    amounts = [(r, m, round(m * r, 2)) for r, m in sorted(by_rate.items())]
    return {"year": year, "miles": sum(by_rate.values()), "custom_rate": rate_is_custom(conn, year),
            "by_rate": amounts, "deduction": round(sum(a for _, _, a in amounts), 2),
            "by_purpose": [(TRIP_PURPOSES[k], by_purpose[k]) for k in TRIP_PURPOSES if k in by_purpose],
            "hand_entered": hand_entered}


# ---- Home studio ---------------------------------------------------------------------------

# Regular-method costs, each a total for the whole year (the page says so on every label).
COST_FIELDS = (("rent", "Rent for the whole year (monthly rent × 12; owners enter mortgage interest and property taxes)"),
               ("utilities", "Utilities for the whole year"),
               ("insurance", "Home or renter's insurance for the whole year"),
               ("other_costs", "Repairs and other home costs for the whole year"))

# One plain-language description of each method, shown beside the choice.
HOME_METHOD_HINTS = {
    "simplified": "It ignores your rent and bills. The deduction is $5 for each square foot of studio, "
                  "up to 300 square feet, so it never exceeds $1,500 a year. It needs the least paperwork, "
                  "and it works well for a small studio.",
    "regular": "Add up a full year of the home's costs, then deduct the share that matches your studio's size. "
               "A 150 square foot studio in a 900 square foot home deducts 16.7% of the costs. "
               "It can give a larger deduction when your rent is high, but it needs Form 8829 and records of every bill.",
}


def home_inputs(conn: sqlite3.Connection, year: str) -> dict | None:
    row = conn.execute("SELECT * FROM home_studio WHERE year=?", (year,)).fetchone()
    return dict(row) if row else None


def save_home(conn: sqlite3.Connection, year: str, method: str, studio_sqft: float, home_sqft: float,
              months: int, costs: dict[str, float]) -> None:
    if method not in HOME_METHODS:
        raise ValueError("Pick a method.")
    if not studio_sqft > 0:
        raise ValueError("Enter your studio's square footage.")
    if not 1 <= months <= 12:
        raise ValueError("Months of use must be between 1 and 12.")
    if home_sqft < 0 or any(costs.get(k, 0) < 0 for k, _ in COST_FIELDS):
        raise ValueError("Amounts can't be negative.")
    if method == "regular" or home_sqft:
        if home_sqft < studio_sqft:
            raise ValueError("Your home must be at least as big as your studio. Enter the total square feet of the home.")
    conn.execute(
        "INSERT OR REPLACE INTO home_studio (year, method, studio_sqft, home_sqft, months, rent, utilities, "
        "insurance, other_costs) VALUES (?,?,?,?,?,?,?,?,?)",
        (year, method, studio_sqft, home_sqft, months, *(costs.get(k, 0.0) for k, _ in COST_FIELDS)))


def delete_home(conn: sqlite3.Connection, year: str) -> None:
    conn.execute("DELETE FROM home_studio WHERE year=?", (year,))


def home_calculation(inputs: dict | None) -> dict | None:
    """Work out both IRS methods from what she entered.

    Returns None with no inputs. Otherwise {"simplified", "regular", "chosen", "deduction", ...}, where
    "regular" is None until she has entered the home's total square feet. `deduction` follows her choice.
    """
    if not inputs:
        return None
    studio, months = inputs["studio_sqft"], inputs["months"]
    counted = min(studio, SIMPLIFIED_MAX_SQFT)
    simplified = {"sqft_counted": counted, "capped": studio > SIMPLIFIED_MAX_SQFT,
                  "amount": round(counted * SIMPLIFIED_RATE * months / 12, 2)}
    regular = None
    if inputs["home_sqft"] > 0:
        percent = studio / inputs["home_sqft"]
        costs = sum(inputs[k] for k, _ in COST_FIELDS)
        regular = {"percent": percent * 100, "costs": costs, "amount": round(costs * percent, 2)}
    chosen = inputs["method"] if (inputs["method"] == "simplified" or regular) else "simplified"
    amount = (regular if chosen == "regular" else simplified)["amount"]
    better = None
    if regular and regular["amount"] != simplified["amount"]:
        better = "regular" if regular["amount"] > simplified["amount"] else "simplified"
    return {"inputs": inputs, "simplified": simplified, "regular": regular, "chosen": chosen,
            "deduction": amount, "better": better}


# ---- Schedule C ----------------------------------------------------------------------------

def report_items(conn: sqlite3.Connection, year: str) -> list[tuple[str, str, float]]:
    """(Schedule C line, label, amount) for each deduction this module adds to the report."""
    items = []
    m = mileage_summary(conn, year)
    if m["deduction"] > 0:
        rates = " and ".join(f"${r:.3f}" for r, _, _ in m["by_rate"])
        items.append((MILEAGE_LINE, f"Mileage log: {m['miles']:,.1f} miles at {rates} per mile", m["deduction"]))
    calc = home_calculation(home_inputs(conn, year))
    if calc and calc["deduction"] > 0:
        chosen = calc["chosen"]
        detail = (f"{calc['simplified']['sqft_counted']:,.0f} sq ft" if chosen == "simplified"
                  else f"{calc['regular']['percent']:.1f}% of home costs")
        items.append((HOME_LINE, f"Home studio ({HOME_METHODS[chosen].split(' (')[0].lower()}, {detail})",
                      calc["deduction"]))
    return items
