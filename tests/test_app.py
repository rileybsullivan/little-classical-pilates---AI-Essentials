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
    page = client.get("/categorize").data
    assert b"Insurance" in page and b"NACAMS A" in page and b"NACAMS B" in page
    client.post("/review/approve", data={"category": "Insurance", "ids": ["1"]})
    page = client.get("/categorize").data
    assert b"NACAMS A" not in page and b"NACAMS B" in page


def test_revenue_and_personal_items_never_count_as_expenses(client):
    from io import BytesIO
    csv_bytes = (b"Date,Description,Amount\n11/01/2026,ONLINE TRANSFER FROM KATIE,500\n"
                 b"11/02/2026,GROCERY STORE,40\n11/03/2026,NACAMS INSURANCE,90\n")
    client.post("/import", data={"file": (BytesIO(csv_bytes), "c.csv"), "purchases_are": "positive"},
                content_type="multipart/form-data")
    client.post("/expenses/1/mark?kind=revenue")
    client.post("/expenses/2/mark?kind=personal")
    client.post("/expenses/3/category", data={"category": "Insurance"})

    home = client.get("/?month=2026-11").data
    assert b"-$90.00" in home and b"1 non-business item" in home       # only the insurance is spending
    assert b"Revenue in 2026-11" in home and b"$500.00" in home         # the deposit counts as revenue
    assert b"$410.00" in home                                           # net income: 500 - 90
    assert b"KATIE" not in client.get("/expenses").data
    assert b"KATIE" in client.get("/expenses?category=__ignored__").data
    review = client.get("/categorize").data
    assert b"KATIE" not in review and b"GROCERY" not in review
    assert b"All caught up" in client.get("/categorize").data

    client.post("/expenses/1/mark")  # restore
    assert b"KATIE" in client.get("/categorize").data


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
    assert b"-$90.00" in home and b"$300.00" in home and b"$210.00" in home  # spent, revenue, net
    assert b"CLIENT PAYMENT" not in client.get("/categorize").data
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
    review = client.get("/categorize").data
    assert b"NACAMS INSURANCE" in review and b"BALLET SUPPLY" in review
    from pilates_tool import db as dbm
    conn = dbm.connect(client.application.config["DB_PATH"])
    assert dbm.suggest_category(conn, "BALLET SUPPLY") == "Supplies"


def test_overview_shows_year_to_date(client):
    for d, amt in (("2025-12-15", "1000"), ("2026-01-10", "100"), ("2026-02-10", "200"), ("2026-03-10", "400")):
        client.post("/add", data={"date": d, "description": "x", "amount": amt})
    client.post("/expenses/2/mark?kind=revenue")  # excluded items never count
    page = client.get("/?month=2026-02&year=2026").data
    # Feb 2026 expenses = 200; 2026 YTD = Feb + Mar = 600 (Jan is revenue); Dec 2025 is another year
    assert b"Expenses, 2026 year to date" in page and b"Profit, 2026 year to date" in page
    assert b"$600.00" in page and b"$200.00" in page
    assert b"$1,600.00" not in page and b"$1,000.00" not in page
    assert b'<option value="2025"' in page and b'<option value="2026"' in page


def test_excluded_tab_lists_filters_and_relabels(client):
    for desc in ("CLIENT PAYMENT", "TRANSFER FROM KATIE", "GROCERIES"):
        client.post("/add", data={"date": "2026-11-01", "description": desc, "amount": "50"})
    client.post("/expenses/1/mark?kind=revenue")
    client.post("/expenses/2/mark?kind=personal")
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


def _seed_tax(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.add_expense(conn, "2026-03-01", "Facebook ads", 100.0, "Marketing & Advertising")
    db.add_expense(conn, "2026-03-02", "Ad refund", -10.0, "Marketing & Advertising")
    db.add_expense(conn, "2026-04-01", "Acuity", 20.0, "Software & Subscriptions")
    db.add_expense(conn, "2026-04-02", "Mystery", 5.0)
    db.add_expense(conn, "2025-12-31", "Last year", 99.0, "Supplies")
    db.add_category(conn, "Plants")
    db.add_expense(conn, "2026-05-01", "Ferns", 7.0, "Plants")
    conn.commit()
    return conn


def test_default_categories_have_tax_lines(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    lines = {c["name"]: c["tax_line"] for c in db.category_tax_lines(conn)}
    assert lines["Insurance"] == "15" and lines["Rent & Studio"] == "20b"
    assert all(lines[c] in db.TAX_LINE_NAMES for c in db.DEFAULT_CATEGORIES)


def test_old_database_gets_tax_lines(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE categories (name TEXT PRIMARY KEY)")
    raw.execute("INSERT INTO categories VALUES ('Insurance')")
    raw.execute("INSERT INTO categories VALUES ('My Custom')")
    raw.commit()
    raw.close()
    lines = {c["name"]: c["tax_line"] for c in db.category_tax_lines(db.connect(path))}
    assert lines == {"Insurance": "15", "My Custom": None}


def test_tax_report_groups_by_line(tmp_path):
    report = db.tax_report(_seed_tax(tmp_path), "2026")
    by_key = {l["key"]: l for l in report["lines"]}
    assert by_key["8"]["total"] == 90.0 and by_key["8"]["categories"] == [("Marketing & Advertising", 90.0)]
    assert by_key["18"]["total"] == 20.0
    assert report["unassigned"] == [("Plants", 7.0)]
    assert report["uncategorized"] == 5.0
    assert report["total"] == 122.0  # 2025 expense excluded


def test_tax_report_excludes_non_business_kinds(tmp_path):
    conn = _seed_tax(tmp_path)
    conn.execute("UPDATE expenses SET kind='personal' WHERE description='Acuity'")
    assert db.tax_report(conn, "2026")["total"] == 102.0


def test_csv_has_summary_then_detail(tmp_path):
    from pilates_tool import tax_export
    text = tax_export.to_csv(db.tax_report(_seed_tax(tmp_path), "2026")).decode("utf-8-sig")
    assert text.index("SUMMARY BY SCHEDULE C LINE") < text.index("DETAIL BY CATEGORY")
    assert "8,Advertising,90.00" in text
    assert "8,Advertising,Marketing & Advertising,90.00" in text
    assert ",TOTAL EXPENSES,122.00" in text


def test_tax_report_has_revenue_and_net(tmp_path):
    conn = _seed_tax(tmp_path)
    db.add_expense(conn, "2026-06-01", "Stripe deposit", 500.0)
    db.add_expense(conn, "2025-06-01", "Old deposit", 300.0)
    conn.execute("UPDATE expenses SET kind='revenue' WHERE description IN ('Stripe deposit', 'Old deposit')")
    report = db.tax_report(conn, "2026")
    assert report["revenue"] == 500.0  # 2025 deposit excluded
    assert report["total"] == 122.0  # revenue stays out of expenses
    assert report["net"] == 378.0


def test_csv_and_pdf_include_income_section(tmp_path):
    from pilates_tool import tax_export
    conn = _seed_tax(tmp_path)
    db.add_expense(conn, "2026-06-01", "Stripe deposit", 500.0)
    conn.execute("UPDATE expenses SET kind='revenue' WHERE description='Stripe deposit'")
    report = db.tax_report(conn, "2026")
    text = tax_export.to_csv(report).decode("utf-8-sig")
    assert text.index("INCOME AND NET PROFIT") < text.index("SUMMARY BY SCHEDULE C LINE")
    assert "1,Gross receipts (charges labeled revenue),500.00" in text
    assert "31,Net profit or loss,378.00" in text
    assert tax_export.to_pdf(report).startswith(b"%PDF")


def test_tax_page_and_downloads(tmp_path):
    _seed_tax(tmp_path)
    client = create_app(tmp_path / "t.db").test_client()
    page = client.get("/tax?year=2026")
    assert page.status_code == 200 and b"Advertising" in page.data
    csv_resp = client.get("/tax/export?year=2026&format=csv")
    assert csv_resp.mimetype == "text/csv" and "schedule-c-expenses-2026.csv" in csv_resp.headers["Content-Disposition"]
    pdf_resp = client.get("/tax/export?year=2026&format=pdf")
    assert pdf_resp.mimetype == "application/pdf" and pdf_resp.data.startswith(b"%PDF")
    assert client.get("/tax/export?year=2026&format=xls", follow_redirects=True).status_code == 200


def test_pdf_survives_non_latin_category(tmp_path):
    from pilates_tool import tax_export
    conn = db.connect(tmp_path / "t.db")
    db.add_category(conn, "Café — “supplies” 日本")
    db.add_expense(conn, "2026-01-01", "x", 3.0, "Café — “supplies” 日本")
    assert tax_export.to_pdf(db.tax_report(conn, "2026")).startswith(b"%PDF")


def test_save_tax_lines(tmp_path):
    app = create_app(tmp_path / "t.db")
    client = app.test_client()
    client.get("/")  # creates the database
    client.post("/tax/lines", data={"category": ["Insurance", "Other"], "tax_line": ["27a", ""]})
    lines = {c["name"]: c["tax_line"] for c in db.category_tax_lines(db.connect(tmp_path / "t.db"))}
    assert lines["Insurance"] == "27a" and lines["Other"] is None


def test_deposit_label_from_older_database_becomes_revenue(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.add_expense(conn, "2026-11-01", "STRIPE TRANSFER", -200.0)
    conn.execute("UPDATE expenses SET kind='deposit'")
    conn.commit()
    conn.close()
    conn = db.connect(tmp_path / "t.db")
    assert conn.execute("SELECT kind FROM expenses").fetchone()[0] == "revenue"
    assert "deposit" not in db.KINDS


def _seed_profit(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.add_expense(conn, "2026-10-05", "STRIPE TRANSFER", -300.0)   # credit: stored negative
    db.add_expense(conn, "2026-10-20", "Rent", 100.0, "Rent & Studio")
    db.add_expense(conn, "2026-11-03", "CLIENT PAYMENT", 50.0)      # marked revenue even though positive
    db.add_expense(conn, "2026-11-04", "Acuity", 200.0, "Software & Subscriptions")
    db.add_expense(conn, "2026-11-05", "FROM KATIE", -999.0)
    db.add_expense(conn, "2025-12-01", "Last year", 5.0, "Supplies")
    conn.execute("UPDATE expenses SET kind='revenue' WHERE description IN ('STRIPE TRANSFER', 'CLIENT PAYMENT')")
    conn.execute("UPDATE expenses SET kind='personal' WHERE description='FROM KATIE'")
    conn.commit()
    return conn


def test_profit_loss_totals_and_months(tmp_path):
    pl = db.profit_loss(_seed_profit(tmp_path), "2026")
    assert [m["month"] for m in pl["months"]] == ["2026-10", "2026-11"]
    assert pl["months"][0]["revenue"] == 300.0 and pl["months"][0]["net"] == 200.0
    assert pl["months"][1]["revenue"] == 50.0 and pl["months"][1]["net"] == -150.0
    assert (pl["revenue"], pl["expenses"], pl["net"]) == (350.0, 300.0, 50.0)
    assert round(pl["margin"], 1) == 14.3
    assert pl["best"]["month"] == "2026-10" and pl["latest"]["month"] == "2026-11"
    assert pl["by_category"][0] == ("Software & Subscriptions", 200.0)


def test_profit_page_and_overview_link(tmp_path):
    _seed_profit(tmp_path)
    client = create_app(tmp_path / "t.db").test_client()
    page = client.get("/profit?year=2026").data
    assert b"$350.00" in page and b"$300.00" in page and b"$50.00" in page
    assert b"Profit &amp; loss statement" in page
    assert b"FROM KATIE" not in page and b"$999.00" not in page


def test_profit_page_with_no_data(client):
    page = client.get("/profit").data
    assert b"recorded anything for" in page


from io import BytesIO


def _statement_pdf(lines):
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Courier", size=9)
    for ln in lines:
        pdf.cell(0, 5, ln, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def test_pdf_card_statement_omits_pii():
    from pilates_tool import pdf_import
    data = _statement_pdf([
        "JANE Q CUSTOMER  123 Main St  Account Number: 4111 1111 1111 1234",
        "Statement Period 11/05/2026 - 12/04/2026",
        "Payments and Other Credits",
        "11/20 Payment Thank You 100.00CR",
        "Purchases",
        "11/12 11/13 ACUITY SCHEDULING ACCT 4111111111111234 30.00",
        "12/01 12/02 NACAMS INSURANCE jane@example.com 1,090.50",
    ])
    rows = pdf_import.parse(data)
    assert rows == [("2026-11-20", "Payment Thank You", -100.0),
                    ("2026-11-12", "ACUITY SCHEDULING", 30.0),
                    ("2026-12-01", "NACAMS INSURANCE", 1090.5)]
    assert all("4111" not in d and "@" not in d for _, d, _ in rows)


def test_pdf_bank_statement_with_balance_column(client):
    data = _statement_pdf([
        "Statement Period 11/01/2026 to 11/30/2026   Acct ending 6789",
        "Deposits",
        "11/03/2026 ZELLE FROM KATIE 500.00 1,500.00",
        "Withdrawals",
        "11/05/2026 STRIPE FEE 12.50 1,487.50",
    ])
    r = client.post("/import", data={"file": (BytesIO(data), "stmt-6789.pdf")}, content_type="multipart/form-data",
                    follow_redirects=True)
    assert b"Imported 2 new" in r.data
    page = client.get("/import").data
    assert b"6789" not in page and b"Statement PDF" in page


def test_pdf_ignores_daily_ledger_balances():
    from pilates_tool import pdf_import
    data = _statement_pdf([
        "Statement Period 11/01/2026 to 11/30/2026",
        "Deposits and other credits",
        "11/03/26 ZELLE FROM KATIE 500.00",
        "Withdrawals and other debits - continued",
        "11/05/26 STRIPE FEE 12.50",
        "Daily ledger balances",
        "Date Balance ($) Date Balance ($)",
        "11/24 233.10 11/27 208.10",
    ])
    assert pdf_import.parse(data) == [("2026-11-03", "ZELLE FROM KATIE", -500.0), ("2026-11-05", "STRIPE FEE", 12.5)]
    # Even with no heading, a "row" with no merchant text is not a charge.
    bare = _statement_pdf(["Statement Period 11/01/2026 to 11/30/2026", "11/05/26 STRIPE FEE 12.50", "11/24 233.10 11/27 208.10"])
    assert pdf_import.parse(bare) == [("2026-11-05", "STRIPE FEE", 12.5)]


def test_pdf_multiline_card_statement_amex_style():
    from pilates_tool import pdf_import
    data = _statement_pdf([
        "Closing Date 07/24/26",
        "Payments",
        "07/09/26* MOBILE PAYMENT - THANK YOU",
        "-$915.84",
        "New Charges",
        "06/25/26 ACUITY SCHEDULING SAN FRANCISCO CA",
        "+14155551234",
        "$30.00 *",
        "07/02/26 NACAMS INSURANCE CHICAGO IL",
        "Account 123456789012345",
        "$1,090.50 *",
    ])
    assert pdf_import.parse(data) == [("2026-07-09", "MOBILE PAYMENT - THANK YOU", -915.84),
                                      ("2026-06-25", "ACUITY SCHEDULING SAN FRANCISCO CA", 30.0),
                                      ("2026-07-02", "NACAMS INSURANCE CHICAGO IL", 1090.5)]


def test_identical_charges_in_one_file_are_all_kept_but_reupload_adds_nothing(client):
    body = (b"Date,Description,Amount\n07/09/2026,PARKING,2.20\n07/09/2026,PARKING,2.20\n"
            b"07/09/2026,PARKING,2.20\n07/10/2026,COFFEE,4.00\n")
    def upload():
        return client.post("/import", data={"file": (BytesIO(body), "c.csv"), "purchases_are": "positive"},
                           content_type="multipart/form-data", follow_redirects=True).data
    assert b"Imported 4 new" in upload()
    assert b"Imported 0 new" in upload() or b"skipped 4 duplicate" in upload()




def test_bulk_mark_selected_as_revenue_and_personal(client):
    import re
    body = (b"Date,Description,Amount\n11/01/2026,CLIENT A,300\n11/02/2026,CLIENT B,200\n"
            b"11/03/2026,MOVE TO SAVINGS,500\n11/04/2026,ACUITY,30\n")
    client.post("/import", data={"file": (BytesIO(body), "c.csv"), "purchases_are": "positive"},
                content_type="multipart/form-data")
    page = client.get("/categorize").data.decode()
    assert "Selected" in page
    ids = [int(x) for x in re.findall(r'name="ids" value="(\d+)"', page)]
    assert len(ids) == 4
    r = client.post("/review/mark?kind=revenue", data={"ids": ids[:2]}, follow_redirects=True)
    assert b"Marked 2 charge(s) as revenue" in r.data
    r = client.post("/review/mark?kind=personal", data={"ids": ids[2:3]}, follow_redirects=True)
    assert b"Marked 1 charge(s) as not business" in r.data
    left = re.findall(r'name="ids" value="(\d+)"', client.get("/categorize").data.decode())
    assert [int(x) for x in left] == ids[3:]
    assert b"You didn&#39;t change anything" in client.post("/review/mark?kind=revenue", data={}, follow_redirects=True).data


def test_bulk_recategorize_replaces_existing_category_and_undoes(client):
    import re
    for desc in ("Ballet shoes", "Mat cleaner", "Studio rent"):
        client.post("/add", data={"date": "2026-11-05", "description": desc, "amount": "30", "category": "Supplies"})
    client.post("/review/mark?kind=revenue", data={"ids": [3]})  # revenue items are left alone
    r = client.post("/categorize/bulk", data={"ids": [1, 2, 3], "category": "Rent", "next": "/expenses"},
                    follow_redirects=True)
    assert b"Categorized 2 charges as Rent" in r.data
    page = client.get("/expenses?category=Rent").data.decode()
    assert len(re.findall(r'name="ids" value="\d+"', page)) == 2
    assert 'form="bulk-form"' in page
    stamp = re.search(r'name="stamp" value="([^"]*)"', client.get("/undo").data.decode()).group(1)
    client.post("/undo", data={"stamp": stamp})
    assert len(re.findall(r'name="ids" value="\d+"', client.get("/expenses?category=Rent").data.decode())) == 0
    r = client.post("/categorize/bulk", data={"ids": [1]}, follow_redirects=True)
    assert b"You didn&#39;t change anything" in r.data
    # An outside address in `next` falls back to the Categorize page.
    r = client.post("/categorize/bulk", data={"ids": [1], "category": "Rent", "next": "//evil.com"})
    assert r.headers["Location"].endswith("/categorize")


def test_undo_bar_appears_once_after_a_change_and_nav_link_stays(client):
    client.post("/add", data={"date": "2026-11-05", "description": "Ballet shoes", "amount": "30", "category": "Supplies"})
    assert b"Last action:" not in client.get("/expenses").data and b">Undo</a>" not in client.get("/expenses").data
    client.post("/categorize/bulk", data={"ids": [1], "category": "Rent"})
    first = client.get("/expenses").data
    assert b"Last action:" in first and b"Categorized 1 charge as Rent" in first  # shown right after the change
    for path in ("/", "/expenses", "/categorize", "/excluded", "/profit", "/tax", "/backup", "/import", "/add"):
        page = client.get(path).data
        assert b"Last action:" not in page, path  # gone on every later page
        assert b'>Undo</a>' in page, path  # but the Undo link in the menu stays
    assert b"Last action:" not in client.get("/undo").data
    # Undoing doesn't pop the bar up again for the older action.
    _confirm_undo(client)
    assert b"Last action:" not in client.get("/expenses").data


JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 50
PDF = b"%PDF-1.4\n%fake\n"


def _expense_id(client):
    client.post("/add", data={"date": "2026-11-05", "description": "Ballet shoes", "amount": "30", "category": "Supplies"})
    return 1


def _upload(client, eid, name, data):
    import io
    return client.post(f"/expenses/{eid}/receipts", data={"files": (io.BytesIO(data), name)},
                       content_type="multipart/form-data", follow_redirects=True)


def test_attach_view_and_remove_receipt(client):
    eid = _expense_id(client)
    assert b"Attached 1 file" in _upload(client, eid, "shoes.jpg", JPEG).data
    _upload(client, eid, "invoice.pdf", PDF)
    assert b"Receipts (2)" in client.get("/expenses").data
    page = client.get(f"/expenses/{eid}/receipts").data
    assert b"shoes.jpg" in page and b"invoice.pdf" in page
    r = client.get("/receipts/1")
    assert r.data == JPEG and r.mimetype == "image/jpeg"
    assert "inline" in r.headers["Content-Disposition"]
    assert "attachment" in client.get("/receipts/1?download=1").headers["Content-Disposition"]
    client.post("/receipts/1/delete")
    assert client.get("/receipts/1").status_code == 404
    assert b"Receipts (1)" in client.get("/expenses").data


def test_receipt_rejects_non_photo_or_pdf(client):
    eid = _expense_id(client)
    page = _upload(client, eid, "evil.pdf", b"<html><script>alert(1)</script></html>")
    assert b"isn&#39;t a photo or PDF" in page.data
    assert client.get("/receipts/1").status_code == 404


def test_receipt_type_comes_from_contents_not_name(client):
    eid = _expense_id(client)
    _upload(client, eid, "scan.txt", PDF)
    assert client.get("/receipts/1").mimetype == "application/pdf"


def test_deleting_expense_removes_its_receipts(client):
    eid = _expense_id(client)
    _upload(client, eid, "shoes.jpg", JPEG)
    client.post(f"/expenses/{eid}/delete")
    assert client.get("/receipts/1").status_code == 404


def test_fetch_upload_returns_json(client):
    import io
    eid = _expense_id(client)
    r = client.post(f"/expenses/{eid}/receipts", data={"files": (io.BytesIO(JPEG), "a.jpg")},
                    content_type="multipart/form-data", headers={"X-Requested-With": "fetch"})
    assert r.get_json() == {"added": 1, "problems": []}


def test_receipts_page_ignores_offsite_back_link(client):
    eid = _expense_id(client)
    page = client.get(f"/expenses/{eid}/receipts?back=javascript:alert(1)").data
    assert b"href=\"javascript:" not in page  # the hidden search field may echo the URL, but no link may use it


def test_delete_warnings_mention_receipts_only_when_present(client):
    eid = _expense_id(client)
    assert b"permanently delete its" not in client.get("/expenses").data
    _upload(client, eid, "shoes.jpg", JPEG)
    _upload(client, eid, "inv.pdf", PDF)
    assert b"permanently delete its 2 receipts" in client.get("/expenses").data

    conn = db.connect(client.application.config["DB_PATH"])
    db.add_imported(conn, [("2026-11-06", "STRIPE FEE", 5.0)], "card-import", 1)
    db.record_import(conn, 1, "x.csv", "2026-11-06 10:00")
    conn.commit()
    assert b"also permanently delete the" not in client.get("/import").data
    imp_id = conn.execute("SELECT id FROM expenses WHERE source='card-import'").fetchone()[0]
    _upload(client, imp_id, "fee.pdf", PDF)
    assert b"permanently delete the 1 receipt you attached" in client.get("/import").data


def test_import_page_warns_when_pdf_addon_missing(client, monkeypatch):
    from pilates_tool import pdf_import
    monkeypatch.setattr(pdf_import, "available", lambda: False)
    assert b"This computer can't import PDF statements" in client.get("/import").data
    monkeypatch.setattr(pdf_import, "available", lambda: True)
    assert b"This computer can't import PDF statements" not in client.get("/import").data


def test_add_expense_with_receipts_attached(client):
    import io
    r = client.post("/add", data={
        "date": "2026-11-05", "description": "Reformer springs", "amount": "42", "category": "Equipment",
        "files": [(io.BytesIO(JPEG), "springs.jpg"), (io.BytesIO(PDF), "invoice.pdf")]},
        content_type="multipart/form-data", follow_redirects=True)
    assert b"Expense added with 2 receipts." in r.data
    assert b"Receipts (2)" in r.data


def test_add_expense_without_receipt_still_works(client):
    r = client.post("/add", data={"date": "2026-11-05", "description": "Tape", "amount": "3"},
                    content_type="multipart/form-data", follow_redirects=True)
    assert b"Expense added." in r.data and b"Add receipt" in r.data


def test_add_expense_keeps_expense_when_receipt_is_bad(client):
    import io
    r = client.post("/add", data={"date": "2026-11-05", "description": "Tape", "amount": "3",
                                  "files": (io.BytesIO(b"not a photo"), "notes.txt")},
                    content_type="multipart/form-data", follow_redirects=True)
    assert b"isn&#39;t a photo or PDF" in r.data and b"Tape" in r.data
    assert b"Drag a photo or PDF here" in r.data  # sent to the receipts page to retry


def test_excluded_page_separates_revenue_from_non_business(client):
    db_path = client.application.config["DB_PATH"]
    conn = db.connect(db_path)
    db.add_expense(conn, "2026-11-01", "CLIENT DEPOSIT", 100)
    db.add_expense(conn, "2026-11-02", "OWN TRANSFER", 50)
    db.set_kind(conn, 1, "revenue")
    db.set_kind(conn, 2, "personal")
    conn.commit()

    def sections():
        html = client.get("/excluded").data.decode()
        marker = "leaves these out of all expense and revenue summaries</span>"  # heading of the non-business section
        rev, other = html.split(marker)
        return rev, other
    rev, other = sections()
    assert "CLIENT DEPOSIT" in rev and "OWN TRANSFER" not in rev
    assert "OWN TRANSFER" in other and "CLIENT DEPOSIT" not in other
    assert "Line items that you&#39;ve labeled" in client.get("/excluded").data.decode() or \
        "Line items that you've labeled" in client.get("/excluded").data.decode()
    assert b"excludes non-business items from its expense and revenue summaries" in client.get("/excluded").data

    client.post("/expenses/1/relabel", data={"kind": "personal"})  # change the label: it must move sections
    rev, other = sections()
    assert "CLIENT DEPOSIT" not in rev and "CLIENT DEPOSIT" in other


def _seed_stripe(tmp_path, n=14):
    conn = db.connect(tmp_path / "learn.db")
    for i in range(n):
        db.add_expense(conn, f"2026-{(i % 12) + 1:02d}-05", f"STRIPE FEE {i}", 3.0 + i, source="card-import")
    db.add_expense(conn, "2026-02-01", "Stripe Fee adjustment", 2.0, category="Other")
    db.add_expense(conn, "2026-02-02", "ACUITY SCHEDULING", 20.0, source="card-import")
    conn.commit()
    conn.close()
    return tmp_path / "learn.db"


def test_similar_charges_finds_same_vendor_only(tmp_path):
    conn = db.connect(_seed_stripe(tmp_path))
    first = conn.execute("SELECT id FROM expenses WHERE description='STRIPE FEE 0'").fetchone()[0]
    similar = db.similar_charges(conn, first, "Payment Processing Fees")
    assert len(similar) == 14  # 13 uncategorized + the one filed under Other
    assert all("stripe" in r["description"].lower() for r in similar)
    db.apply_category(conn, [r["id"] for r in similar], "Payment Processing Fees")
    assert db.similar_charges(conn, first, "Payment Processing Fees") == []


def test_similar_charges_skip_revenue_and_other_categories_match(tmp_path):
    conn = db.connect(_seed_stripe(tmp_path, n=3))
    ids = [r[0] for r in conn.execute("SELECT id FROM expenses WHERE description GLOB 'STRIPE FEE*' ORDER BY id")]
    db.set_kind(conn, ids[1], "revenue")
    assert [r["id"] for r in db.similar_charges(conn, ids[0], "Insurance") if r["id"] in ids] == [ids[2]]


def test_changing_category_offers_then_applies_to_past_charges(tmp_path):
    path = _seed_stripe(tmp_path)
    app = create_app(path)
    app.config["TESTING"] = True
    client = app.test_client()
    conn = db.connect(path)
    first = conn.execute("SELECT id FROM expenses WHERE description='STRIPE FEE 0'").fetchone()[0]
    other = conn.execute("SELECT id FROM expenses WHERE category='Other'").fetchone()[0]

    resp = client.post(f"/expenses/{first}/category", data={"category": "Payment Processing Fees"},
                       headers={"Referer": "http://localhost/expenses?month=2026-02"})
    # The question opens as a pop-up over the same page (with its month filter), not on a new page.
    loc = resp.headers["Location"]
    assert resp.status_code == 302 and loc.startswith("/expenses?month=2026-02") and f"learn={first}" in loc
    page = client.get(loc).data.decode()
    dialog = page[page.index('<dialog id="learn-dialog"'):page.index("</dialog>")]
    assert "STRIPE FEE 5" in dialog and "Stripe Fee adjustment" in dialog
    assert "ACUITY" not in dialog
    assert 'value="/expenses?month=2026-02"' in dialog  # applying returns to the filtered page without the pop-up

    # Only uncategorized charges are ticked by default; the one filed under Other is not.
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM expenses WHERE description LIKE 'STRIPE FEE%' AND category IS NULL")]
    client.post(f"/learn/{first}", data={"category": "Payment Processing Fees", "ids": [str(i) for i in ids] + [str(other)],
                                          "remember": "1", "next": "/expenses"})
    cats = [r[0] for r in conn.execute("SELECT DISTINCT category FROM expenses WHERE description LIKE 'STRIPE%'")]
    assert cats == ["Payment Processing Fees"]
    # A forged id for another vendor is ignored.
    acuity = conn.execute("SELECT id FROM expenses WHERE description='ACUITY SCHEDULING'").fetchone()[0]
    client.post(f"/learn/{first}", data={"category": "Insurance", "ids": [str(acuity)]})
    assert conn.execute("SELECT category FROM expenses WHERE id=?", (acuity,)).fetchone()[0] is None
    assert conn.execute("SELECT category FROM rules WHERE keyword='stripe fee'").fetchone()[0] == "Payment Processing Fees"


def test_learn_page_without_similar_charges_goes_straight_back(client):
    client.post("/add", data={"date": "2026-11-01", "description": "SOLO VENDOR", "amount": "5", "category": "Other"})
    resp = client.post("/expenses/1/category", data={"category": "Supplies"})
    assert "learn" not in resp.headers["Location"]
    assert client.get("/learn/1?category=Supplies&next=//evil.example").headers["Location"] == "/expenses"
    assert b"learn-dialog" not in client.get("/expenses?learn=1&learn_category=Supplies").data


def test_categorize_flow_offers_to_apply_remembered_choice(tmp_path):
    path = _seed_stripe(tmp_path, n=3)
    app = create_app(path)
    app.config["TESTING"] = True
    client = app.test_client()
    first = db.connect(path).execute("SELECT id FROM expenses WHERE description='STRIPE FEE 0'").fetchone()[0]
    resp = client.post(f"/categorize/{first}", data={"category": "Payment Processing Fees", "remember": "1"})
    assert resp.headers["Location"].startswith("/categorize?") and f"learn={first}" in resp.headers["Location"]
    assert b'<dialog id="learn-dialog"' in client.get(resp.headers["Location"]).data
    assert b'<dialog id="learn-dialog"' not in client.get("/categorize").data
    resp = client.post(f"/categorize/{first}", data={"category": "Payment Processing Fees"})
    assert resp.headers["Location"].endswith("/categorize")


def test_cancel_in_the_pop_up_takes_back_the_category_change(tmp_path):
    path = _seed_stripe(tmp_path, n=3)
    app = create_app(path)
    app.config["TESTING"] = True
    client = app.test_client()
    conn = db.connect(path)
    first = conn.execute("SELECT id FROM expenses WHERE description='STRIPE FEE 0'").fetchone()[0]
    client.post(f"/expenses/{first}/category", data={"category": "Education"})
    client.post(f"/expenses/{first}/category", data={"category": "Supplies"},
                headers={"Referer": "http://localhost/expenses?month=2026-02"})
    assert conn.execute("SELECT category FROM expenses WHERE id=?", (first,)).fetchone()[0] == "Supplies"
    r = client.post(f"/learn/{first}/cancel", data={"category": "Supplies", "next": "/expenses?month=2026-02"},
                    follow_redirects=True)
    assert b"Canceled" in r.data
    assert conn.execute("SELECT category FROM expenses WHERE id=?", (first,)).fetchone()[0] == "Education"
    # Canceling again must not undo the earlier Education change.
    client.post(f"/learn/{first}/cancel", data={"category": "Supplies"})
    assert conn.execute("SELECT category FROM expenses WHERE id=?", (first,)).fetchone()[0] == "Education"


def test_categorize_waits_for_the_pop_up_before_remembering_the_vendor(tmp_path):
    path = _seed_stripe(tmp_path, n=3)
    app = create_app(path)
    app.config["TESTING"] = True
    client = app.test_client()
    conn = db.connect(path)
    first = conn.execute("SELECT id FROM expenses WHERE description='STRIPE FEE 0'").fetchone()[0]
    client.post(f"/categorize/{first}", data={"category": "Payment Processing Fees", "remember": "1"})
    assert conn.execute("SELECT COUNT(*) FROM rules WHERE keyword='stripe fee'").fetchone()[0] == 0
    client.post(f"/learn/{first}/cancel", data={"category": "Payment Processing Fees", "next": "/categorize"})  # canceling leaves no rule and no category
    assert conn.execute("SELECT category FROM expenses WHERE id=?", (first,)).fetchone()[0] is None
    assert conn.execute("SELECT COUNT(*) FROM rules WHERE keyword='stripe fee'").fetchone()[0] == 0
    client.post(f"/categorize/{first}", data={"category": "Payment Processing Fees", "remember": "1"})
    client.post(f"/learn/{first}", data={"category": "Payment Processing Fees", "decline": "1",
                                         "remember": "1", "ids": ["99"], "next": "/categorize"})  # "No thanks"
    assert conn.execute("SELECT category FROM rules WHERE keyword='stripe fee'").fetchone()[0] == "Payment Processing Fees"
    assert conn.execute("SELECT COUNT(*) FROM expenses WHERE category='Payment Processing Fees'").fetchone()[0] == 1


def test_backup_makes_consistent_dated_copy_and_prunes(tmp_path):
    from pilates_tool import backup
    path = tmp_path / "live.db"
    conn = db.connect(path)
    conn.execute("INSERT INTO expenses (date, description, amount) VALUES ('2026-11-01', 'ACUITY', 20)")
    conn.commit()
    dest = tmp_path / "out"
    [(folder, saved, err)] = backup.run_backup(path, [str(dest)])
    assert err is None and backup.NAME_RE.match(saved.name)
    assert db.connect(saved).execute("SELECT description FROM expenses").fetchone()[0] == "ACUITY"
    assert backup.backed_up_today(dest)
    assert backup.run_backup(path, [str(dest)], only_if_missing_today=True) == []
    for i in range(backup.KEEP + 3):  # files beyond the limit are pruned; unrelated files are untouched
        (dest / f"expenses-2020-01-01_{i:06d}.db").write_bytes(b"x")
    (dest / "notes.txt").write_text("keep me")
    backup.run_backup(path, [str(dest)])
    assert len(backup.list_backups(dest)) == backup.KEEP and (dest / "notes.txt").exists()


def test_backup_page_and_routes(client, tmp_path):
    target = tmp_path / "bk"
    assert client.post("/backup/folders", data={"folders": str(target)}).status_code == 302
    assert client.get("/backup").status_code == 200
    client.post("/backup/run")
    assert len(list(target.glob("expenses-*.db"))) == 1
    r = client.get("/backup/download")
    assert r.data.startswith(b"SQLite format 3") and "attachment" in r.headers["Content-Disposition"]


def test_backup_reports_unwritable_folder(tmp_path):
    from pilates_tool import backup
    blocker = tmp_path / "file.txt"
    blocker.write_text("x")
    db.connect(tmp_path / "live.db")
    [(_, saved, err)] = backup.run_backup(tmp_path / "live.db", [str(blocker / "sub")])
    assert saved is None and err


def _add_expense(path, desc):
    conn = db.connect(path)
    conn.execute("INSERT INTO expenses (date, description, amount) VALUES ('2026-11-01', ?, 5)", (desc,))
    conn.commit()
    conn.close()


def test_restore_replaces_data_and_keeps_safety_copy(tmp_path):
    from pilates_tool import backup
    live = tmp_path / "live.db"
    _add_expense(live, "OLD")
    [(_, saved, _)] = backup.run_backup(live, [str(tmp_path / "bk")])
    _add_expense(live, "NEWER")
    safety = backup.restore(live, saved, tmp_path / "bk")
    rows = [r[0] for r in db.connect(live).execute("SELECT description FROM expenses")]
    assert rows == ["OLD"]
    assert backup.SAFETY_RE.match(safety.name)
    assert [r[0] for r in db.connect(safety).execute("SELECT description FROM expenses ORDER BY id")] == ["OLD", "NEWER"]
    assert safety in backup.list_restorable(tmp_path / "bk")


def test_restore_rejects_bad_files_without_touching_data(tmp_path):
    from pilates_tool import backup
    import sqlite3
    live = tmp_path / "live.db"
    _add_expense(live, "KEEP")
    junk = tmp_path / "junk.db"
    junk.write_text("not a database")
    other = tmp_path / "other.db"
    c = sqlite3.connect(other)
    c.execute("CREATE TABLE unrelated (x)")
    c.commit()
    c.close()
    for bad in (junk, other):
        with pytest.raises(ValueError):
            backup.restore(live, bad)
    assert [r[0] for r in db.connect(live).execute("SELECT description FROM expenses")] == ["KEEP"]


def test_restore_routes_preview_confirm_and_upload(client, tmp_path):
    from pilates_tool import backup
    target = tmp_path / "bk"
    client.post("/backup/folders", data={"folders": str(target)})
    live = client.application.config["DB_PATH"]
    _add_expense(live, "ORIGINAL")
    client.post("/backup/run")
    name = backup.list_backups(target)[0].name
    _add_expense(live, "LATER")
    form = {"folder": str(target), "name": name}
    page = client.post("/backup/restore", data=form)
    assert page.status_code == 200 and b"Yes, restore" in page.data
    client.post("/backup/restore/confirm", data=form)
    assert [r[0] for r in db.connect(live).execute("SELECT description FROM expenses")] == ["ORIGINAL"]
    assert any(backup.SAFETY_RE.match(f.name) for f in target.iterdir())
    # names outside her backup folders or the backup naming pattern are refused
    assert client.post("/backup/restore", data={"folder": str(target), "name": "../live.db"}).status_code == 400
    assert client.post("/backup/restore", data={"folder": str(tmp_path), "name": name}).status_code == 400
    # uploading a file shows the preview, and a non-database upload is reported, not restored
    import io
    bad = client.post("/backup/restore", data={"file": (io.BytesIO(b"nope"), "x.db")},
                      content_type="multipart/form-data", follow_redirects=True)
    assert b"can" in bad.data and b"Yes, restore" not in bad.data


def test_categorize_page_puts_unsure_charges_above_suggested_ones(client):
    client.post("/add", data={"date": "2026-11-01", "description": "ACUITY SCHEDULING", "amount": "20"})
    client.post("/add", data={"date": "2026-11-02", "description": "MYSTERY VENDOR", "amount": "30"})
    page = client.get("/categorize").data.decode()
    assert page.index("Needs your help") < page.index("MYSTERY VENDOR") < page.index("Suggested categories")
    assert page.index("Suggested categories") < page.index("ACUITY SCHEDULING")
    old = client.get("/review")  # the old Review tab now just leads here
    assert old.status_code == 302 and old.headers["Location"].endswith("/categorize")


# ---- Undo (last import or categorization) ----

def _upload_csv(client, body, name="c.csv"):
    from io import BytesIO
    return client.post("/import", data={"file": (BytesIO(body), name), "purchases_are": "positive"},
                       content_type="multipart/form-data", follow_redirects=True)


def _confirm_undo(client):
    page = client.get("/undo").data.decode()
    stamp = page.split('name="stamp" value="')[1].split('"')[0]
    return client.post("/undo", data={"stamp": stamp}, follow_redirects=True)


def _states(client):
    import sqlite3
    conn = sqlite3.connect(client.application.config["DB_PATH"])
    rows = conn.execute("SELECT id, category, kind FROM expenses ORDER BY id").fetchall()
    conn.close()
    return rows


def test_undo_import_shows_preview_then_removes_charges(client):
    _upload_csv(client, b"Date,Description,Amount\n11/01/2026,NACAMS INSURANCE,90\n11/02/2026,BALLET SUPPLY,25\n", "week1.csv")
    assert b"Imported 2 charges from week1.csv" in client.get("/categorize").data
    preview = client.get("/undo").data
    assert b"The tool will remove <strong>2 charges</strong>" in preview and b"NACAMS INSURANCE" in preview
    assert len(_states(client)) == 2  # merely looking changes nothing
    r = _confirm_undo(client)
    assert b"Reversed 2 charges" in r.data and b"Skipped" not in r.data
    assert _states(client) == []
    assert b"week1.csv" not in client.get("/import").data  # its import record is gone too
    assert b"nothing to undo" in client.get("/undo", follow_redirects=True).data


def _edit_directly(client, sql):
    """Change the database without recording an undo, like an edit made outside the undo history."""
    import sqlite3
    conn = sqlite3.connect(client.application.config["DB_PATH"])
    conn.execute(sql)
    conn.commit()
    conn.close()


def test_undo_import_skips_charges_edited_since(client):
    _upload_csv(client, b"Date,Description,Amount\n11/01/2026,NACAMS INSURANCE,90\n11/02/2026,BALLET SUPPLY,25\n")
    _edit_directly(client, "UPDATE expenses SET category='Insurance' WHERE id=1")
    assert b"The tool will skip <strong>1 charge</strong>" in client.get("/undo").data
    r = _confirm_undo(client)
    assert b"Reversed 1 charge." in r.data and b"Skipped 1 charge that you&#39;ve edited since, so your changes to those charges remain." in r.data
    assert _states(client) == [(1, "Insurance", None)]
    assert b"1 of 1" in client.get("/import").data  # the import still lists what remains


def test_undo_bulk_categorize_restores_previous_state(client):
    _upload_csv(client, b"Date,Description,Amount\n11/01/2026,ALPHA ONE,10\n11/02/2026,BETA TWO,20\n11/03/2026,GAMMA THREE,30\n")
    client.post("/categorize/1", data={"category": "Other"})  # an earlier action stays in the history
    client.post("/review/approve", data={"category": "Supplies", "ids": ["2", "3"]})
    assert b"Categorized 2 charges as Supplies" in client.get("/undo").data
    r = _confirm_undo(client)
    assert b"Reversed 2 charges" in r.data
    assert _states(client) == [(1, "Other", None), (2, None, None), (3, None, None)]  # only the newest action


def test_undo_mark_revenue_restores_category_and_kind(client):
    _upload_csv(client, b"Date,Description,Amount\n11/01/2026,CLIENT PAYMENT,100\n")
    client.post("/categorize/1", data={"category": "Other"})
    client.post("/review/mark?kind=revenue", data={"ids": ["1"]})
    assert _states(client) == [(1, None, "revenue")]
    _confirm_undo(client)
    assert _states(client) == [(1, "Other", None)]


def test_undo_categorize_skips_rows_changed_again(client):
    _upload_csv(client, b"Date,Description,Amount\n11/01/2026,ALPHA ONE,10\n11/02/2026,BETA TWO,20\n")
    client.post("/review/approve", data={"category": "Supplies", "ids": ["1", "2"]})
    _edit_directly(client, "UPDATE expenses SET category='Equipment' WHERE id=2")  # edited after the bulk action
    r = _confirm_undo(client)
    assert b"Reversed 1 charge." in r.data and b"Skipped 1 charge that you&#39;ve edited since, so your changes to those charges remain." in r.data
    assert _states(client) == [(1, None, None), (2, "Equipment", None)]


def test_stale_undo_confirmation_is_refused_after_a_newer_action(client):
    _upload_csv(client, b"Date,Description,Amount\n11/01/2026,ALPHA ONE,10\n")
    stamp = client.get("/undo").data.decode().split('name="stamp" value="')[1].split('"')[0]
    client.post("/categorize/1", data={"category": "Other"})  # a newer action is now the one Undo would reverse
    r = client.post("/undo", data={"stamp": stamp}, follow_redirects=True)
    assert b"Something changed" in r.data
    assert _states(client) == [(1, "Other", None)]  # nothing was undone


def test_undo_expires(tmp_path):
    from datetime import datetime, timedelta
    conn = db.connect(tmp_path / "u.db")
    db.add_expense(conn, "2026-11-01", "ALPHA ONE", 10, source="card-import", batch=1)
    now = datetime(2026, 12, 1, 9, 0)
    db.save_import_undo(conn, 1, "a.csv", now=now)
    assert db.get_undo(conn, now + timedelta(days=db.UNDO_EXPIRY_DAYS - 1)) is not None
    assert db.get_undo(conn, now + timedelta(days=db.UNDO_EXPIRY_DAYS, seconds=1)) is None
    assert conn.execute("SELECT COUNT(*) FROM undo_history").fetchone()[0] == 0  # expired snapshot is deleted


def test_undo_history_reverses_newest_first_and_keeps_five(client):
    _upload_csv(client, b"Date,Description,Amount\n11/01/2026,ALPHA ONE,10\n")
    for cat in ("A", "B", "C", "D", "E"):
        client.post("/expenses/1/category", data={"category": cat})  # six actions in total, the import is oldest
    assert b"earlier action" not in client.get("/expenses").data  # the bar shows only the latest action
    page = client.get("/undo").data.decode()
    assert "Next in line" in page and page.count("just now") == 4  # the four older actions, listed by name
    assert page.index("Categorized 1 charge as C") < page.index("Categorized 1 charge as B") < page.index("Categorized 1 charge as A")
    for expected in ("D", "C", "B", "A", None):
        _confirm_undo(client)
        assert _states(client) == [(1, expected, None)]
    assert b"nothing to undo" in client.get("/undo", follow_redirects=True).data  # the import fell off the end
    assert len(_states(client)) == 1


def test_undo_history_expires_each_entry_separately(tmp_path):
    from datetime import datetime, timedelta
    conn = db.connect(tmp_path / "u.db")
    t0 = datetime(2026, 12, 1, 9, 0)
    for n, label in enumerate(("old", "new")):
        db.save_undo(conn, "categorize", label, {"rows": []}, now=t0 + timedelta(days=n * 3))
    assert db.get_undo(conn, t0 + timedelta(days=6))["label"] == "new"
    assert db.get_undo(conn, t0 + timedelta(days=8))["label"] == "new"  # "old" expired, "new" has days left
    assert db.get_undo(conn, t0 + timedelta(days=8))["earlier"] == []


def test_old_one_level_undo_moves_into_history(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    db.connect(path).close()
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE undo_log (id INTEGER PRIMARY KEY, action TEXT, label TEXT, created_at TEXT, payload TEXT)")
    raw.execute("INSERT INTO undo_log VALUES (1, 'categorize', 'Categorized 1 charge as Rent', ?, '{\"rows\": []}')",
                (datetime_now_text(),))
    raw.commit()
    raw.close()
    conn = db.connect(path)
    assert db.get_undo(conn)["label"] == "Categorized 1 charge as Rent"
    assert conn.execute("SELECT 1 FROM sqlite_master WHERE name='undo_log'").fetchone() is None


def datetime_now_text():
    from datetime import datetime
    return datetime.now().isoformat(sep=" ")


# ---- Reasons for suggestions ----

def test_reason_from_history_counts_and_mentions_other_categories(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    for desc, cat in [("BALLET SUPPLY 1", "Supplies"), ("BALLET SUPPLY 2", "Supplies"),
                      ("BALLET SUPPLY 3", "Equipment"), ("BALLET SUPPLY 4", "Marketing & Advertising")]:
        conn.execute("INSERT INTO expenses (date, description, amount, category) VALUES ('2026-11-01', ?, 5, ?)",
                     (desc, cat))
    why = db.explain_suggestion(conn, "BALLET SUPPLY 9")
    assert why["category"] == "Supplies" and why["source"] == "history" and why["confidence"] == "low"
    assert "2 of 4" in why["reason"] and "Equipment and Marketing & Advertising" in why["reason"]


def test_reason_confidence_is_high_when_history_agrees(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    for n in (1, 2):
        conn.execute("INSERT INTO expenses (date, description, amount, category) VALUES ('2026-11-01', ?, 5, 'Supplies')",
                     (f"BALLET SUPPLY {n}",))
    assert db.explain_suggestion(conn, "BALLET SUPPLY 7")["confidence"] == "high"


def test_reason_for_builtin_saved_and_unknown(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    builtin = db.explain_suggestion(conn, "STRIPE TRANSFER")
    assert builtin["source"] == "builtin" and "stripe" in builtin["reason"]
    db.remember_vendor(conn, "YOGA MATS CO 55", "Equipment")
    saved = db.explain_suggestion(conn, "YOGA MATS CO 99")
    assert saved["source"] == "saved" and saved["category"] == "Equipment" and "You told the tool" in saved["reason"]
    none = db.explain_suggestion(conn, "MYSTERY VENDOR")
    assert none["category"] is None and none["source"] == "none" and "Mystery Vendor" in none["reason"]


def test_categorize_page_shows_reasons(client):
    client.post("/add", data={"date": "2026-11-01", "description": "ACUITY SCHEDULING", "amount": "20"})
    client.post("/add", data={"date": "2026-11-02", "description": "MYSTERY VENDOR", "amount": "30"})
    page = client.get("/categorize").data.decode()
    assert "built-in rules file under Software" in page
    assert "hasn&#39;t seen Mystery Vendor before" in page


@pytest.fixture
def searchable(client):
    for date_, desc, amount, notes in [
        ("2026-11-01", "ACUITY SCHEDULING", "20", ""),
        ("2026-11-05", "STRIPE FEE", "12.50", "monthly processing"),
        ("2026-10-09", "NACAMS LIABILITY INSURANCE", "150", "annual premium"),
    ]:
        client.post("/add", data={"date": date_, "description": desc, "amount": amount, "notes": notes})
    return client


def _found(client, q):
    page = client.get("/search", query_string={"q": q}).data.decode()
    return [v for v in ("ACUITY", "STRIPE", "NACAMS") if v in page.split("<main>")[1]]


def test_search_words_phrases_and_notes(searchable):
    assert _found(searchable, "acuity") == ["ACUITY"]
    assert _found(searchable, "processing") == ["STRIPE"]
    assert _found(searchable, '"liability insurance"') == ["NACAMS"]
    assert _found(searchable, "stripe acuity") == []  # every word must match


def test_search_amounts_and_dates(searchable):
    assert _found(searchable, "$12.50") == ["STRIPE"]
    assert _found(searchable, "20") == ["ACUITY"]
    assert _found(searchable, ">100") == ["NACAMS"]
    assert _found(searchable, "$10-25") == ["ACUITY", "STRIPE"]
    assert _found(searchable, "2026-10") == ["NACAMS"]
    assert _found(searchable, "11/5/2026") == ["STRIPE"]


def test_search_status_category_and_empty(searchable):
    assert _found(searchable, "uncategorized") == ["ACUITY", "STRIPE", "NACAMS"]
    searchable.post("/categorize/1", data={"category": "Software & Subscriptions"})
    assert _found(searchable, "software") == ["ACUITY"]
    assert searchable.get("/search").status_code == 200
    assert searchable.get("/search?q=zzzz").status_code == 200


def test_clearing_search_returns_to_origin_page(searchable):
    page = searchable.get("/expenses?month=2026-11").data.decode()
    assert 'name="from" value="/expenses?month=2026-11"' in page
    results = searchable.get("/search", query_string={"q": "acuity", "from": "/expenses?month=2026-11"})
    assert 'name="from" value="/expenses?month=2026-11"' in results.data.decode()  # kept across searches
    back = searchable.get("/search", query_string={"q": "", "from": "/expenses?month=2026-11"})
    assert back.status_code == 302 and back.headers["Location"] == "/expenses?month=2026-11"
    for bad in ("https://evil.example", "//evil.example", "/search?q=x"):
        assert searchable.get("/search", query_string={"q": "", "from": bad}).status_code == 200


def test_manual_expense_saves_and_shows_reasons(client):
    client.post("/add", data={"date": "2026-11-01", "description": "Studio rent", "amount": "40",
                              "reasons": ["cash", "mileage", "bogus"]})
    page = client.get("/expenses").data
    assert b"Paid in cash, Mileage" in page and b"bogus" not in page
    assert b"Reason(s) for manual entry" in client.get("/add").data


def _import_csv(client, body):
    return client.post("/import", data={"file": (BytesIO(body), "c.csv"), "purchases_are": "positive"},
                       content_type="multipart/form-data")


def test_merge_keeps_receipt_notes_category_and_removes_hand_entry(client, tmp_path):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    client.post("/add", data={"date": "2026-11-28", "description": "Reformer springs", "amount": "40",
                              "category": "Supplies", "notes": "for studio A",
                              "files": (BytesIO(png), "r.png")}, content_type="multipart/form-data")
    r = _import_csv(client, b"Date,Description,Amount\n12/01/2026,BALLET SUPPLY #4821,40\n12/02/2026,OTHER,9\n")
    assert r.status_code == 302 and r.headers["Location"].endswith("/duplicates")
    page = client.get("/duplicates").data
    assert b"Reformer springs" in page and b"BALLET SUPPLY #4821" in page and b"OTHER" not in page

    c = db.connect(tmp_path / "test.db")
    man = c.execute("SELECT id FROM expenses WHERE source='manual'").fetchone()["id"]
    imp = c.execute("SELECT id FROM expenses WHERE description='BALLET SUPPLY #4821'").fetchone()["id"]
    c.close()
    client.post("/duplicates/merge", data={"manual_id": man, "imported_id": imp})

    c = db.connect(tmp_path / "test.db")
    assert c.execute("SELECT COUNT(*) FROM expenses WHERE source='manual'").fetchone()[0] == 0
    row = c.execute("SELECT * FROM expenses WHERE id=?", (imp,)).fetchone()
    assert row["date"] == "2026-12-01" and row["category"] == "Supplies"
    assert "for studio A" in row["notes"] and "Reformer springs" in row["notes"]
    assert c.execute("SELECT COUNT(*) FROM receipts WHERE expense_id=?", (imp,)).fetchone()[0] == 1
    assert db.possible_duplicates(c) == []
    c.close()


def test_keep_both_stops_asking_and_far_dates_never_match(client, tmp_path):
    client.post("/add", data={"date": "2026-11-01", "description": "Cash thing", "amount": "25"})
    client.post("/add", data={"date": "2026-11-20", "description": "Cash far", "amount": "30"})
    _import_csv(client, b"Date,Description,Amount\n11/03/2026,CARD A,25\n11/03/2026,CARD B,30\n")
    c = db.connect(tmp_path / "test.db")
    pairs = db.possible_duplicates(c)
    assert [p["manual"]["description"] for p in pairs] == ["Cash thing"]  # 30 is 17 days away
    client.post("/duplicates/keep", data={"manual_id": pairs[0]["manual"]["id"],
                                          "imported_id": pairs[0]["imported"]["id"]})
    assert db.possible_duplicates(c) == []
    assert c.execute("SELECT COUNT(*) FROM expenses").fetchone()[0] == 4
    c.close()


# ---- Mileage and home studio ----------------------------------------------------------------

def test_mileage_round_trip_doubles_and_rate_applies(tmp_path):
    from pilates_tool import deductions
    conn = db.connect(tmp_path / "t.db")
    deductions.add_trip(conn, "2026-03-01", 10.0, "education", "Chicago", round_trip=True)
    deductions.add_trip(conn, "2026-04-01", 5.5, "supplies")
    deductions.add_trip(conn, "2025-04-01", 99.0, "supplies")
    summary = deductions.mileage_summary(conn, "2026")
    assert summary["miles"] == 25.5
    assert summary["deduction"] == round(25.5 * 0.725, 2)


def test_mileage_rate_changes_on_july_first_2026(tmp_path):
    from pilates_tool import deductions
    conn = db.connect(tmp_path / "t.db")
    deductions.add_trip(conn, "2026-06-30", 100.0, "supplies")
    deductions.add_trip(conn, "2026-07-01", 100.0, "supplies")
    summary = deductions.mileage_summary(conn, "2026")
    assert summary["by_rate"] == [(0.725, 100.0, 72.5), (0.76, 100.0, 76.0)]
    assert summary["deduction"] == 148.5


def test_mileage_rejects_bad_input(tmp_path):
    from pilates_tool import deductions
    conn = db.connect(tmp_path / "t.db")
    for args in (("2026-13-01", 5, "supplies"), ("2026-03-01", 0, "supplies"), ("2026-03-01", 5, "joyride")):
        with pytest.raises(ValueError):
            deductions.add_trip(conn, *args)


def test_custom_mileage_rate_and_reset(tmp_path):
    from pilates_tool import deductions
    conn = db.connect(tmp_path / "t.db")
    deductions.set_mileage_rate(conn, "2026", 0.5)
    assert deductions.mileage_rate(conn, "2026-09-01") == 0.5
    deductions.set_mileage_rate(conn, "2026", None)
    assert deductions.mileage_rate(conn, "2026-09-01") == 0.76
    assert deductions.default_rate("2031-05-01") == 0.76  # years past the table reuse the latest rate


def test_home_studio_both_methods():
    from pilates_tool import deductions
    base = {"year": "2026", "method": "simplified", "studio_sqft": 400.0, "home_sqft": 1600.0, "months": 12,
            "rent": 12000.0, "utilities": 2000.0, "insurance": 400.0, "other_costs": 0.0}
    calc = deductions.home_calculation(base)
    assert calc["simplified"]["amount"] == 1500.0 and calc["simplified"]["capped"]
    assert calc["regular"]["amount"] == 3600.0 and calc["better"] == "regular"
    assert calc["deduction"] == 1500.0  # follows her chosen method
    assert deductions.home_calculation({**base, "method": "regular"})["deduction"] == 3600.0
    part_year = deductions.home_calculation({**base, "studio_sqft": 200.0, "months": 6})
    assert part_year["simplified"]["amount"] == 500.0


def test_home_studio_regular_needs_home_size(tmp_path):
    from pilates_tool import deductions
    conn = db.connect(tmp_path / "t.db")
    with pytest.raises(ValueError):
        deductions.save_home(conn, "2026", "regular", 200.0, 100.0, 12, {})
    deductions.save_home(conn, "2026", "simplified", 200.0, 0.0, 12, {})  # home size is optional here
    assert deductions.home_calculation(deductions.home_inputs(conn, "2026"))["regular"] is None


def test_tax_report_includes_mileage_and_home(tmp_path):
    from pilates_tool import deductions, tax_export
    conn = _seed_tax(tmp_path)
    deductions.add_trip(conn, "2026-03-01", 100.0, "education")
    deductions.save_home(conn, "2026", "simplified", 100.0, 0.0, 12, {})
    report = db.tax_report(conn, "2026")
    by_key = {l["key"]: l for l in report["lines"]}
    assert by_key["9"]["total"] == 72.5 and by_key["30"]["total"] == 500.0
    assert report["total"] == 122.0 + 72.5 + 500.0
    assert report["home_over_limit"]  # no revenue, so the deduction exceeds profit
    text = tax_export.to_csv(report).decode("utf-8-sig")
    assert "9,Car and truck expenses,72.50" in text and "30,Expenses for business use of home,500.00" in text
    assert tax_export.to_pdf(report).startswith(b"%PDF")


def test_line_28_excludes_home_deduction(tmp_path):
    from pilates_tool import deductions, tax_export
    conn = _seed_tax(tmp_path)
    db.add_expense(conn, "2026-06-01", "Stripe deposit", 2000.0)
    conn.execute("UPDATE expenses SET kind='revenue' WHERE description='Stripe deposit'")
    deductions.save_home(conn, "2026", "simplified", 100.0, 0.0, 12, {})
    conn.commit()  # the page below opens its own connection
    report = db.tax_report(conn, "2026")
    assert report["expenses_before_home"] == 122.0 and report["home"] == 500.0
    text = tax_export.to_csv(report).decode("utf-8-sig")
    assert "28,Total expenses (before the home deduction),122.00" in text
    assert "29,Tentative profit,1878.00" in text and "31,Net profit or loss,1378.00" in text
    assert ",TOTAL EXPENSES,122.00" in text
    page = create_app(tmp_path / "t.db").test_client().get("/tax?year=2026").data
    assert b"Tentative profit" in page and b"not part of line 28" in page


def test_mileage_only_year_appears_in_tax_years(tmp_path):
    from pilates_tool import deductions
    conn = db.connect(tmp_path / "t.db")
    deductions.add_trip(conn, "2024-03-01", 10.0, "supplies")
    assert db.tax_years(conn) == ["2024"]


def test_mileage_and_home_pages(tmp_path):
    client = create_app(tmp_path / "t.db").test_client()
    client.post("/mileage/add", data={"date": "2026-05-02", "miles": "12.5", "round_trip": "on",
                                      "purpose": "education", "destination": "Training"})
    page = client.get("/mileage?year=2026").data
    assert b"Training" in page and b"25.0" in page
    client.post("/mileage/add", data={"date": "2026-05-02", "miles": "abc", "purpose": "supplies"})
    assert client.get("/mileage?year=2026").data.count(b"Training") == 1
    client.post("/mileage/rate", data={"year": "2026", "rate": "0.60"})
    assert b"your rate" in client.get("/mileage?year=2026").data
    client.post("/mileage/1/delete")
    assert b"Training" not in client.get("/mileage?year=2026").data

    client.post("/home-studio", data={"year": "2026", "method": "regular", "studio_sqft": "150",
                                      "home_sqft": "1,000", "months": "12", "rent": "$10,000"})
    page = client.get("/home-studio?year=2026").data
    assert b"15.0%" in page and b"$1,500.00" in page
    client.post("/home-studio", data={"year": "2026", "remove": "1"})
    assert b"Your two options" not in client.get("/home-studio?year=2026").data
