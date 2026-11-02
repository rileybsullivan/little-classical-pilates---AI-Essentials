import pytest

from pilates_tool import csv_import, db
from pilates_tool.web import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "test.db")
    app.config["TESTING"] = True
    return app.test_client()


def test_parse_negative_purchases_are_flipped():
    text = "Transaction Date,Description,Amount\n11/01/2026,STRIPE FEE,-12.50\n11/02/2026,Refund,5.00\n11/03/2026,ACUITY,-20\n"
    rows = csv_import.parse(text)
    assert rows == [("2026-11-01", "STRIPE FEE", 12.5), ("2026-11-02", "Refund", -5.0), ("2026-11-03", "ACUITY", 20.0)]


def test_parse_skips_summary_block_above_header():
    text = (
        "Description,,Summary Amt.\n"
        "Beginning balance as of 11/01/2026,,\"1,000.00\"\n"
        "Total debits,,\"-30.00\"\n"
        "\n"
        "Date,Description,Amount,Running Bal.\n"
        "11/01/2026,Beginning balance as of 11/01/2026,,\"1,000.00\"\n"
        "11/02/2026,ACUITY SCHEDULING,\"-30.00\",\"970.00\"\n"
    )
    assert csv_import.parse(text) == [("2026-11-02", "ACUITY SCHEDULING", 30.0)]


def test_parse_debit_credit_columns():
    text = "Date,Description,Debit,Credit\n2026-11-01,NACAMS,100.00,\n2026-11-02,Payment,,100.00\n"
    assert csv_import.parse(text) == [("2026-11-01", "NACAMS", 100.0), ("2026-11-02", "Payment", -100.0)]


def test_suggestion_from_default_rules(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    assert db.suggest_category(conn, "NACAMS INSURANCE 800-123") == "Insurance"
    assert db.suggest_category(conn, "Random shop") is None


def test_merchant_key_ignores_bank_noise():
    assert db.merchant_key("CHECKCARD 1101 BALLET SUPPLY #4412 PORTLAND OR") == "ballet supply"
    assert db.merchant_key("BALLET SUPPLY 998 SEATTLE") == "ballet supply"


def test_learns_from_past_choices_and_groups(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.add_expense(conn, "2026-10-01", "BALLET SUPPLY 111 PORTLAND", 40, category="Supplies")
    db.add_expense(conn, "2026-11-01", "BALLET SUPPLY 222 SEATTLE", 25, source="card-import")
    db.add_expense(conn, "2026-11-02", "NACAMS INSURANCE", 90, source="card-import")
    db.add_expense(conn, "2026-11-03", "MYSTERY VENDOR", 5, source="card-import")
    groups, unknown = db.grouped_suggestions(conn)
    assert [e["description"] for e in groups["Supplies"]] == ["BALLET SUPPLY 222 SEATTLE"]
    assert [e["description"] for e in groups["Insurance"]] == ["NACAMS INSURANCE"]
    assert [e["description"] for e in unknown] == ["MYSTERY VENDOR"]


def test_review_approval_only_applies_selected(client):
    from io import BytesIO
    csv_bytes = b"Date,Description,Amount\n11/01/2026,NACAMS A,90\n11/02/2026,NACAMS B,90\n"
    client.post("/import", data={"file": (BytesIO(csv_bytes), "c.csv"), "purchases_are": "positive"},
                content_type="multipart/form-data")
    page = client.get("/review").data
    assert b"Insurance" in page and b"NACAMS A" in page and b"NACAMS B" in page
    client.post("/review/approve", data={"category": "Insurance", "ids": ["1"]})
    page = client.get("/review").data
    assert b"NACAMS A" not in page and b"NACAMS B" in page


def test_deposits_and_personal_items_are_excluded_everywhere(client):
    from io import BytesIO
    csv_bytes = (b"Date,Description,Amount\n11/01/2026,ONLINE TRANSFER FROM KATIE,500\n"
                 b"11/02/2026,GROCERY STORE,40\n11/03/2026,NACAMS INSURANCE,90\n")
    client.post("/import", data={"file": (BytesIO(csv_bytes), "c.csv"), "purchases_are": "positive"},
                content_type="multipart/form-data")
    client.post("/expenses/1/mark?kind=deposit")
    client.post("/expenses/2/mark?kind=personal")
    client.post("/expenses/3/category", data={"category": "Insurance"})

    home = client.get("/?month=2026-11").data
    assert b"$90.00" in home and b"$500.00" not in home and b"2 revenue / deposit" in home
    assert b"KATIE" not in client.get("/expenses").data
    assert b"KATIE" in client.get("/expenses?category=__ignored__").data
    review = client.get("/review").data
    assert b"KATIE" not in review and b"GROCERY" not in review
    assert b"All caught up" in client.get("/categorize").data

    client.post("/expenses/1/mark")  # restore
    assert b"KATIE" in client.get("/review").data


def test_flip_only_affects_most_recent_import(client):
    from io import BytesIO
    def upload(body):
        client.post("/import", data={"file": (BytesIO(body), "c.csv"), "purchases_are": "positive"},
                    content_type="multipart/form-data")
    upload(b"Date,Description,Amount\n11/01/2026,FIRST IMPORT,10\n")
    upload(b"Date,Description,Amount\n11/02/2026,SECOND IMPORT,20\n")
    client.post("/import/flip")
    page = client.get("/expenses").data
    # Charges display as negative by default, so a flipped (credit) shows positive.
    assert b'<td class="num">$20.00</td>' in page    # second import flipped
    assert b'<td class="num">-$10.00</td>' in page   # first import untouched


def test_charges_display_negative_by_default_and_can_toggle(client):
    client.post("/add", data={"date": "2026-11-01", "description": "Springs", "amount": "12.50"})
    assert b'<td class="num">-$12.50</td>' in client.get("/expenses").data
    client.post("/settings/sign")
    assert b'<td class="num">$12.50</td>' in client.get("/expenses").data


def test_revenue_is_excluded_from_expenses(client):
    from io import BytesIO
    csv_bytes = b"Date,Description,Amount\n11/01/2026,CLIENT PAYMENT,300\n11/02/2026,NACAMS INSURANCE,90\n"
    client.post("/import", data={"file": (BytesIO(csv_bytes), "c.csv"), "purchases_are": "positive"},
                content_type="multipart/form-data")
    client.post("/expenses/1/mark?kind=revenue")
    home = client.get("/?month=2026-11").data
    assert b"$90.00" in home and b"$300.00" not in home and b"1 revenue" in home
    assert b"CLIENT PAYMENT" not in client.get("/review").data
    ignored = client.get("/expenses?category=__ignored__").data
    assert b"CLIENT PAYMENT" in ignored and b"Revenue" in ignored


def test_delete_import_then_reupload(client):
    from io import BytesIO
    def upload(body, name="c.csv"):
        return client.post("/import", data={"file": (BytesIO(body), name), "purchases_are": "positive"},
                           content_type="multipart/form-data", follow_redirects=True)
    old = b"Date,Description,Amount\n11/01/2026,NACAMS INSURANCE,90\n11/02/2026,BALLET SUPPLY,25\n"
    upload(old, "week1.csv")
    client.post("/expenses/2/category", data={"category": "Supplies"})
    client.post("/add", data={"date": "2026-11-03", "description": "Manual thing", "amount": "5"})

    page = client.get("/import").data
    assert b"week1.csv" in page and b"1 of 2" in page

    r = client.post("/import/1/delete", follow_redirects=True)
    assert b"Deleted that import (2 charges)" in r.data
    expenses = client.get("/expenses").data
    assert b"NACAMS INSURANCE" not in expenses and b"Manual thing" in expenses

    # Replacement file: same charges import again (no duplicates), and the category is still suggested
    upload(old, "week2.csv")
    review = client.get("/review").data
    assert b"NACAMS INSURANCE" in review and b"BALLET SUPPLY" in review
    from pilates_tool import db as dbm
    conn = dbm.connect(client.application.config["DB_PATH"])
    assert dbm.suggest_category(conn, "BALLET SUPPLY") == "Supplies"


def test_overview_shows_year_to_date(client):
    for d, amt in (("2025-12-15", "1000"), ("2026-01-10", "100"), ("2026-02-10", "200"), ("2026-03-10", "400")):
        client.post("/add", data={"date": d, "description": "x", "amount": amt})
    client.post("/expenses/2/mark?kind=revenue")  # excluded items never count
    page = client.get("/?month=2026-02").data
    # Feb 2026: month = 200; YTD = Jan(excluded) + Feb = 200; Dec 2025 and Mar 2026 are outside
    assert b"Year to date (2026, through 2026-02)" in page
    assert page.count(b"-$200.00") >= 2
    assert b"-$700.00" not in page and b"-$1,200.00" not in page


def test_excluded_tab_lists_filters_and_relabels(client):
    for desc in ("CLIENT PAYMENT", "TRANSFER FROM KATIE", "GROCERIES"):
        client.post("/add", data={"date": "2026-11-01", "description": desc, "amount": "50"})
    client.post("/expenses/1/mark?kind=revenue")
    client.post("/expenses/2/mark?kind=deposit")
    client.post("/expenses/3/mark?kind=personal")

    page = client.get("/excluded").data
    assert b"CLIENT PAYMENT" in page and b"TRANSFER FROM KATIE" in page and b"GROCERIES" in page
    only_rev = client.get("/excluded?kind=revenue").data
    assert b"CLIENT PAYMENT" in only_rev and b"GROCERIES" not in only_rev

    client.post("/expenses/2/relabel", data={"kind": "revenue"})   # change the label
    assert b"TRANSFER FROM KATIE" in client.get("/excluded?kind=revenue").data
    client.post("/expenses/3/relabel", data={"kind": ""})          # back to expenses
    assert b"GROCERIES" not in client.get("/excluded").data
    assert b"GROCERIES" in client.get("/expenses").data


def test_import_then_categorize_flow(client):
    csv_bytes = b"Date,Description,Amount\n11/01/2026,ACUITY SCHEDULING,20.00\n"
    from io import BytesIO
    r = client.post("/import", data={"file": (BytesIO(csv_bytes), "c.csv"), "purchases_are": "positive"},
                    content_type="multipart/form-data", follow_redirects=True)
    assert b"ACUITY SCHEDULING" in r.data and b"waiting" not in r.data  # on categorize page
    r = client.post("/categorize/1", data={"category": "Software & Subscriptions", "remember": "on"},
                    follow_redirects=True)
    assert b"All caught up" in r.data
    # Re-importing the same file is a no-op
    r = client.post("/import", data={"file": (BytesIO(csv_bytes), "c.csv"), "purchases_are": "positive"},
                    content_type="multipart/form-data", follow_redirects=True)
    assert b"skipped 1 duplicate" in r.data
