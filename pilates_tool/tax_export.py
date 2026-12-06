"""Year-end Schedule C report as CSV or PDF.

Both formats have the same three parts: income and net profit, a summary of expenses by
Schedule C line, then the detail by her own categories under each line. The report dict comes from db.tax_report().
"""
import csv
import io

BUSINESS_NAME = "little classical studio"
NOTE = ("Expense amounts are money spent; refunds reduce them. Gross receipts count only the charges "
        "you labeled as revenue, so label every deposit before you file. "
        "Label a refund as \"Not business\", or leave it as an expense credit, so that your gross receipts stay accurate. Line numbers are for Schedule C (Form 1040): "
        "confirm them against the current-year form. Treatment of startup costs, equipment "
        "(depreciation / section 179) and meals (generally 50% deductible) is for your tax preparer to decide.")
HOME_LINE = "30"
HOME_NAME = "Expenses for business use of home"
UNASSIGNED_LABEL = "Not yet assigned a tax line"
UNCATEGORIZED_LABEL = "Uncategorized charges"

FORMATS = {"csv": ("text/csv; charset=utf-8", "csv"), "pdf": ("application/pdf", "pdf")}


def _income_rows(report: dict) -> list[tuple[str, str, float]]:
    """Schedule C Part I gross receipts (line 1), total expenses (line 28), and net profit (line 31)."""
    rows = [("1", "Gross receipts (charges labeled revenue)", report["revenue"]),
            ("28", "Total expenses (before the home deduction)" if report["home"] else "Total expenses",
             report["expenses_before_home"])]
    if report["home"]:
        rows += [("29", "Tentative profit", report["revenue"] - report["expenses_before_home"]),
                 ("30", HOME_NAME, report["home"])]
    return rows + [("31", "Net profit or loss", report["net"])]


def _summary_rows(report: dict) -> list[tuple[str, str, float]]:
    rows = [(l["key"], l["name"], l["total"]) for l in report["lines"] if l["key"] != HOME_LINE]
    unassigned = sum(t for _, t in report["unassigned"])
    if report["unassigned"]:
        rows.append(("", UNASSIGNED_LABEL, unassigned))
    if report["uncategorized"]:
        rows.append(("", UNCATEGORIZED_LABEL, report["uncategorized"]))
    return rows


def _detail_rows(report: dict) -> list[tuple[str, str, str, float]]:
    rows = [(l["key"], l["name"], cat, t) for l in report["lines"] for cat, t in l["categories"]]
    rows += [("", UNASSIGNED_LABEL, cat, t) for cat, t in report["unassigned"]]
    if report["uncategorized"]:
        rows.append(("", UNCATEGORIZED_LABEL, "(no category)", report["uncategorized"]))
    return rows


def to_csv(report: dict) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([f"{BUSINESS_NAME} - Schedule C report"])
    w.writerow(["Tax year", report["year"]])
    w.writerow([NOTE])
    w.writerow([])
    w.writerow(["INCOME AND NET PROFIT"])
    w.writerow(["Line", "Description", "Total"])
    for key, name, total in _income_rows(report):
        w.writerow([key, name, f"{total:.2f}"])
    w.writerow([])
    w.writerow(["SUMMARY BY SCHEDULE C LINE"])
    w.writerow(["Line", "Description", "Total"])
    for key, name, total in _summary_rows(report):
        w.writerow([key, name, f"{total:.2f}"])
    w.writerow(["", "TOTAL EXPENSES", f"{report['expenses_before_home']:.2f}"])
    if report["home"]:
        w.writerow([HOME_LINE, HOME_NAME + " (not part of line 28)", f"{report['home']:.2f}"])
    w.writerow([])
    w.writerow(["DETAIL BY CATEGORY"])
    w.writerow(["Line", "Description", "Category", "Total"])
    for key, name, cat, total in _detail_rows(report):
        w.writerow([key, name, cat, f"{total:.2f}"])
    return out.getvalue().encode("utf-8-sig")  # BOM so Excel reads accents correctly


def _money(value: float) -> str:
    return f"-${abs(value):,.2f}" if value < 0 else f"${value:,.2f}"


def to_pdf(report: dict) -> bytes:
    try:
        from fpdf import FPDF
    except ImportError as e:  # installed with `pip install -e .`; older setups need a re-run
        raise RuntimeError("PDF export needs the fpdf2 package. Run: pip install -e .") from e

    def t(text: str) -> str:  # built-in PDF fonts only cover Latin-1
        return str(text).encode("latin-1", "replace").decode("latin-1")

    pdf = FPDF(format="Letter")
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 8, t(f"{BUSINESS_NAME} - Schedule C report"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 7, t(f"Tax year {report['year']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(0, 4, t(NOTE), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    def heading(text):
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, t(text), new_x="LMARGIN", new_y="NEXT")

    def row(cells, widths, bold=False, aligns=None, fill=False):
        pdf.set_font("Helvetica", "B" if bold else "", 10)
        if fill:
            pdf.set_fill_color(230, 236, 230)
        for i, (text, width) in enumerate(zip(cells, widths)):
            last = i == len(cells) - 1
            pdf.cell(width, 7, t(text), border="B", fill=fill, align=(aligns or "L" * len(cells))[i],
                     new_x="LMARGIN" if last else "RIGHT", new_y="NEXT" if last else "TOP")

    widths = [18, 117, 45]
    heading("Income and net profit")
    row(["Line", "Description", "Total"], widths, bold=True, aligns="LLR", fill=True)
    for key, name, total in _income_rows(report):
        row([key, name, _money(total)], widths, bold=key == "31", aligns="LLR")
    pdf.ln(6)

    heading("Summary by Schedule C line")
    row(["Line", "Description", "Total"], widths, bold=True, aligns="LLR", fill=True)
    for key, name, total in _summary_rows(report):
        row([key, name, _money(total)], widths, aligns="LLR")
    row(["", "TOTAL EXPENSES", _money(report["expenses_before_home"])], widths, bold=True, aligns="LLR")
    if report["home"]:
        row([HOME_LINE, HOME_NAME + " (not part of line 28)", _money(report["home"])], widths, aligns="LLR")
    pdf.ln(6)

    heading("Detail by category")
    widths = [18, 117, 45]
    row(["Line", "Category", "Total"], widths, bold=True, aligns="LLR", fill=True)
    groups = [(l["key"], l["name"], l["categories"]) for l in report["lines"]]
    if report["unassigned"]:
        groups.append(("", UNASSIGNED_LABEL, report["unassigned"]))
    if report["uncategorized"]:
        groups.append(("", UNCATEGORIZED_LABEL, [("(no category)", report["uncategorized"])]))
    for key, name, cats in groups:
        row([key, name, _money(sum(total for _, total in cats))], widths, bold=True, aligns="LLR")
        for cat, total in cats:
            row(["", "    " + cat, _money(total)], widths, aligns="LLR")
    return bytes(pdf.output())


def build(report: dict, fmt: str) -> tuple[bytes, str, str]:
    """Return (file bytes, mimetype, filename) for 'csv' or 'pdf'."""
    if fmt not in FORMATS:
        raise ValueError(f"Unknown format: {fmt}")
    mimetype, ext = FORMATS[fmt]
    data = to_csv(report) if fmt == "csv" else to_pdf(report)
    return data, mimetype, f"schedule-c-expenses-{report['year']}.{ext}"
