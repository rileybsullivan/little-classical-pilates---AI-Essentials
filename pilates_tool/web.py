from datetime import date, datetime
from urllib.parse import urlsplit

from flask import Flask, Response, abort, flash, g, redirect, render_template, request, url_for
from jinja2 import pass_context

from . import csv_import, db, pdf_import, tax_export


def create_app(db_path=None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "local-only-app"
    app.config["DB_PATH"] = db_path

    def conn():
        if "conn" not in g:
            g.conn = db.connect(app.config["DB_PATH"])
        return g.conn

    @app.teardown_appcontext
    def close(_exc):
        c = g.pop("conn", None)
        if c is not None:
            c.close()

    @app.context_processor
    def inject():
        return {"pending": db.uncategorized_count(conn()),
                "charges_negative": db.charges_negative(conn())}

    @app.template_filter("money")
    @pass_context
    def money(ctx, value):
        # Amounts are stored as positive = spent; the display setting only flips how they look.
        if ctx.get("charges_negative"):
            value = -value
        return f"-${abs(value):,.2f}" if value < 0 else f"${value:,.2f}"

    @app.template_filter("spent")
    def spent(value):
        # Tax pages always show money spent as positive, whatever the sign display setting.
        return f"-${abs(value):,.2f}" if value < 0 else f"${value:,.2f}"

    @app.post("/settings/sign")
    def toggle_sign():
        db.set_charges_negative(conn(), not db.charges_negative(conn()))
        conn().commit()
        return redirect(request.referrer or url_for("dashboard"))

    @app.route("/")
    def dashboard():
        month = request.args.get("month") or date.today().strftime("%Y-%m")
        rows = conn().execute(
            """SELECT COALESCE(category, 'Uncategorized') AS category, SUM(amount) AS total
               FROM expenses WHERE substr(date, 1, 7) = ? AND kind IS NULL
               GROUP BY 1 ORDER BY total DESC""",
            (month,),
        ).fetchall()
        total = sum(r["total"] for r in rows)
        biggest = max((r["total"] for r in rows), default=0) or 1
        months = [r[0] for r in conn().execute(
            "SELECT DISTINCT substr(date, 1, 7) FROM expenses WHERE kind IS NULL ORDER BY 1 DESC")]
        if month not in months:
            months.insert(0, month)
        # Year to date: January 1 of the selected month's year through the end of that month.
        ytd = conn().execute(
            "SELECT COALESCE(SUM(amount), 0) FROM expenses "
            "WHERE kind IS NULL AND substr(date, 1, 4) = ? AND substr(date, 1, 7) <= ?",
            (month[:4], month)).fetchone()[0]
        excluded = conn().execute(
            "SELECT COUNT(*) FROM expenses WHERE substr(date, 1, 7) = ? AND kind = 'personal'",
            (month,)).fetchone()[0]
        revenue = db.revenue_total(conn(), month)
        return render_template("dashboard.html", month=month, months=months,
                               rows=rows, total=total, biggest=biggest, excluded=excluded, ytd=ytd,
                               revenue=revenue, net=revenue - total)

    @app.route("/categorize")
    def categorize():
        after = request.args.get("after", 0, type=int)
        c = conn()
        exp = c.execute(
            "SELECT * FROM expenses WHERE category IS NULL AND kind IS NULL AND id > ? ORDER BY id LIMIT 1",
            (after,)
        ).fetchone() or c.execute(
            "SELECT * FROM expenses WHERE category IS NULL AND kind IS NULL ORDER BY id LIMIT 1"
        ).fetchone()
        if exp is None:
            return render_template("categorize.html", exp=None)
        return render_template("categorize.html", exp=exp, categories=db.categories(c),
                               suggestion=db.suggest_category(c, exp["description"]))

    @app.post("/categorize/<int:expense_id>")
    def save_category(expense_id):
        c = conn()
        category = request.form.get("new_category", "").strip() or request.form.get("category", "")
        if not category:
            flash("Pick a category first.")
            return redirect(url_for("categorize"))
        db.add_category(c, category)
        c.execute("UPDATE expenses SET category=? WHERE id=?", (category, expense_id))
        if request.form.get("remember"):
            desc = c.execute("SELECT description FROM expenses WHERE id=?", (expense_id,)).fetchone()[0]
            db.remember_vendor(c, desc, category)
        c.commit()
        if request.form.get("remember") and db.similar_charges(c, expense_id, category):
            return redirect(url_for("learn", expense_id=expense_id, category=category, next=url_for("categorize")))
        return redirect(url_for("categorize"))

    def safe_next(default):
        target = request.values.get("next", "")
        return target if target.startswith("/") and not target.startswith("//") else default

    @app.route("/learn/<int:expense_id>", methods=["GET", "POST"])
    def learn(expense_id):
        """Offer to apply a category she just chose to the same vendor's other charges."""
        c = conn()
        exp = c.execute("SELECT * FROM expenses WHERE id=?", (expense_id,)).fetchone()
        category = request.values.get("category", "").strip()
        nxt = safe_next(url_for("expenses"))
        if exp is None or not category:
            return redirect(nxt)
        if request.method == "POST":
            ids = [int(i) for i in request.form.getlist("ids")]
            # Only change charges that really are this vendor's, whatever the form says.
            allowed = {r["id"] for r in db.similar_charges(c, expense_id, category)}
            changed = db.apply_category(c, [i for i in ids if i in allowed], category)
            if request.form.get("remember"):
                db.remember_vendor(c, exp["description"], category)
            c.commit()
            if changed:
                flash(f"Categorized {changed} more charge{'' if changed == 1 else 's'} as {category}.")
            return redirect(nxt)
        similar = db.similar_charges(c, expense_id, category)
        if not similar:
            return redirect(nxt)
        return render_template("learn.html", exp=exp, category=category, similar=similar,
                               vendor=db.merchant_key(exp["description"]).title(), next=nxt)

    @app.route("/review")
    def review():
        groups, unknown = db.grouped_suggestions(conn())
        return render_template("review.html", groups=groups, unknown=unknown,
                               categories=db.categories(conn()))

    @app.post("/review/approve")
    def approve_group():
        c = conn()
        category = request.form.get("category", "").strip()
        ids = [int(i) for i in request.form.getlist("ids")]
        if not category or not ids:
            flash("Nothing was approved. Tick at least one charge and choose a category.")
            return redirect(url_for("review"))
        db.add_category(c, category)
        c.executemany("UPDATE expenses SET category=? WHERE id=? AND category IS NULL",
                      [(category, i) for i in ids])
        c.commit()
        flash(f"Categorized {len(ids)} charge(s) as {category}.")
        return redirect(url_for("review"))

    @app.post("/review/mark")
    def mark_selected():
        c = conn()
        kind = request.args.get("kind")
        ids = [int(i) for i in request.form.getlist("ids")]
        if kind not in db.KINDS or not ids:
            flash("Nothing was changed. Tick at least one charge first.")
            return redirect(url_for("review"))
        for i in ids:
            db.set_kind(c, i, kind)
        c.commit()
        flash(f"Marked {len(ids)} charge(s) as " + ("revenue." if kind == "revenue" else "not business."))
        return redirect(url_for("review"))

    @app.route("/expenses")
    def expenses():
        c = conn()
        category = request.args.get("category", "")
        month = request.args.get("month", "")
        sql, params = "SELECT * FROM expenses WHERE 1=1", []
        if category == "__ignored__":
            sql += " AND kind IS NOT NULL"
        else:
            sql += " AND kind IS NULL"  # revenue / personal items never count as expenses
            if category == "__none__":
                sql += " AND category IS NULL"
            elif category:
                sql += " AND category = ?"
                params.append(category)
        if month:
            sql += " AND substr(date, 1, 7) = ?"
            params.append(month)
        rows = c.execute(sql + " ORDER BY date DESC, id DESC", params).fetchall()
        months = [r[0] for r in c.execute(
            "SELECT DISTINCT substr(date, 1, 7) FROM expenses ORDER BY 1 DESC")]
        return render_template("expenses.html", rows=rows, categories=db.categories(c),
                               receipt_counts=db.receipt_counts(c),
                               months=months, category=category, month=month,
                               total=sum(r["amount"] for r in rows), kinds=db.KINDS)

    @app.route("/excluded")
    def excluded_items():
        c = conn()
        kind = request.args.get("kind", "")
        summary = {k: {"count": 0, "total": 0.0} for k in db.KINDS}
        for r in c.execute("SELECT kind, COUNT(*) n, SUM(amount) total FROM expenses "
                           "WHERE kind IS NOT NULL GROUP BY kind"):
            if r["kind"] in summary:
                summary[r["kind"]] = {"count": r["n"], "total": r["total"]}
        sql, params = "SELECT * FROM expenses WHERE kind IS NOT NULL", []
        if kind in db.KINDS:
            sql += " AND kind = ?"
            params.append(kind)
        else:
            kind = ""
        rows = c.execute(sql + " ORDER BY date DESC, id DESC", params).fetchall()
        return render_template("excluded.html", rows=rows, kind=kind, kinds=db.KINDS, summary=summary,
                               all_count=sum(s["count"] for s in summary.values()))

    @app.post("/expenses/<int:expense_id>/relabel")
    def relabel_expense(expense_id):
        kind = request.form.get("kind") or None  # empty = back to business expenses
        try:
            db.set_kind(conn(), expense_id, kind)
        except ValueError:
            return redirect(request.referrer or url_for("excluded_items"))
        conn().commit()
        flash("Relabeled as " + db.KINDS[kind].lower() + "." if kind
              else "Moved back to your expenses. Categorize it from the Review suggestions tab.")
        return redirect(request.referrer or url_for("excluded_items"))

    @app.post("/expenses/<int:expense_id>/mark")
    def mark_expense(expense_id):
        kind = request.args.get("kind") or None  # 'revenue', 'personal', or empty to restore
        try:
            db.set_kind(conn(), expense_id, kind)
        except ValueError:
            return redirect(request.referrer or url_for("expenses"))
        conn().commit()
        flash(("Marked as revenue — it counts as income, not an expense." if kind == "revenue"
               else "Marked as not a business expense — it's left out of everything.")
              if kind else "Restored to your expenses.")
        return redirect(request.referrer or url_for("expenses"))

    @app.post("/expenses/<int:expense_id>/category")
    def set_category(expense_id):
        category = request.form.get("category") or None
        conn().execute("UPDATE expenses SET category=? WHERE id=?", (category, expense_id))
        conn().commit()
        back = request.referrer or url_for("expenses")
        if category and db.similar_charges(conn(), expense_id, category):
            ref = urlsplit(back)  # keep only the local path and filters, so the learn page can safely link back
            local = ref.path + (f"?{ref.query}" if ref.query else "")
            return redirect(url_for("learn", expense_id=expense_id, category=category, next=local))
        return redirect(back)

    @app.post("/expenses/<int:expense_id>/delete")
    def delete_expense(expense_id):
        conn().execute("DELETE FROM receipts WHERE expense_id=?", (expense_id,))
        conn().execute("DELETE FROM expenses WHERE id=?", (expense_id,))
        conn().commit()
        return redirect(request.referrer or url_for("expenses"))

    def save_receipts(c, expense_id):
        """Attach every file in the request's 'files' field to an expense. Returns (added, problems)."""
        added, problems = 0, []
        for upload in request.files.getlist("files"):
            if not upload.filename:
                continue
            try:
                db.add_receipt(c, expense_id, upload.filename[:200], upload.read(),
                               datetime.now().strftime("%Y-%m-%d %H:%M"))
                added += 1
            except ValueError as e:
                problems.append(str(e))
        return added, problems

    @app.get("/expenses/<int:expense_id>/receipts")
    def receipts(expense_id):
        c = conn()
        exp = c.execute("SELECT * FROM expenses WHERE id=?", (expense_id,)).fetchone()
        if exp is None:
            abort(404)
        back = request.args.get("back", "")
        if not back.startswith("/") or back.startswith("//"):  # only ever link back into this app
            back = ""
        return render_template("receipts.html", exp=exp, receipts=db.receipts_for(c, expense_id),
                               types=db.RECEIPT_TYPES, inline=db.RECEIPT_INLINE,
                               back=back or url_for("expenses"), has_back=bool(back))

    @app.post("/expenses/<int:expense_id>/receipts")
    def upload_receipts(expense_id):
        c = conn()
        added, problems = save_receipts(c, expense_id)
        c.commit()
        if added:
            flash(f"Attached {added} file{'' if added == 1 else 's'}.")
        for p in problems:
            flash(p)
        if not added and not problems:
            flash("Choose a photo or PDF first.")
        wants_json = request.headers.get("X-Requested-With") == "fetch"
        if wants_json:  # drag-and-drop upload: the page reloads itself afterwards
            return {"added": added, "problems": problems}, (200 if added or not problems else 400)
        return redirect(url_for("receipts", expense_id=expense_id, back=request.args.get("back") or None))

    @app.get("/receipts/<int:receipt_id>")
    def receipt_file(receipt_id):
        row = conn().execute("SELECT * FROM receipts WHERE id=?", (receipt_id,)).fetchone()
        if row is None:
            abort(404)
        inline = row["mimetype"] in db.RECEIPT_INLINE and not request.args.get("download")
        name = row["filename"].replace('"', "").replace("\r", "").replace("\n", "")
        return Response(row["data"], mimetype=row["mimetype"], headers={
            "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{name}"',
            "X-Content-Type-Options": "nosniff",  # only whitelisted image/PDF bytes are ever served, as that type
        })

    @app.post("/receipts/<int:receipt_id>/delete")
    def delete_receipt(receipt_id):
        c = conn()
        expense_id = db.delete_receipt(c, receipt_id)
        c.commit()
        if expense_id is None:
            return redirect(url_for("expenses"))
        flash("Removed that receipt.")
        return redirect(url_for("receipts", expense_id=expense_id, back=request.args.get("back") or None))

    @app.route("/add", methods=["GET", "POST"])
    def add():
        c = conn()
        if request.method == "POST":
            try:
                amount = float(request.form["amount"].replace("$", "").replace(",", ""))
            except ValueError:
                flash("Amount must be a number.")
                return redirect(url_for("add"))
            category = request.form.get("new_category", "").strip() or request.form.get("category")
            if category:
                db.add_category(c, category)
            db.add_expense(c, request.form["date"], request.form["description"].strip(),
                           amount, category, request.form.get("notes", "").strip())
            expense_id = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            added, problems = save_receipts(c, expense_id)
            c.commit()
            flash("Expense added" + (f" with {added} receipt{'' if added == 1 else 's'}." if added else "."))
            if problems:  # keep the expense, and show what went wrong where she can retry the attachment
                for p in problems:
                    flash(p)
                return redirect(url_for("receipts", expense_id=expense_id))
            return redirect(url_for("expenses"))
        return render_template("add.html", categories=db.categories(c), today=date.today().isoformat())

    @app.route("/import", methods=["GET", "POST"])
    def import_csv():
        if request.method == "POST":
            upload = request.files.get("file")
            if not upload or not upload.filename:
                flash("Choose a CSV or PDF file first.")
                return redirect(url_for("import_csv"))
            try:
                purchases_are = request.form.get("purchases_are", "auto")
                body = upload.read()
                is_pdf = upload.filename.lower().endswith(".pdf") or body.lstrip()[:5] == b"%PDF-"
                if is_pdf:
                    parsed = pdf_import.parse(body, purchases_are)
                else:
                    parsed = csv_import.parse(body.decode("utf-8-sig", errors="replace"), purchases_are)
            except (csv_import.CsvError, ValueError) as e:
                flash(f"Couldn't read that file: {e}")
                return redirect(url_for("import_csv"))
            c = conn()
            batch = db.next_batch(c)
            added = db.add_imported(c, parsed, "card-import", batch)
            if added:
                db.record_import(c, batch, "Statement PDF" if is_pdf else upload.filename, datetime.now().strftime("%Y-%m-%d %H:%M"))
            c.commit()
            skipped = len(parsed) - added
            flash(f"Imported {added} new charge(s)" + (f", skipped {skipped} duplicate(s)." if skipped else "."))
            return redirect(url_for("review") if added else url_for("expenses"))
        return render_template("import.html", pdf_ready=pdf_import.available(), last_import_count=db.last_import_count(conn()),
                               imports=db.list_imports(conn()))

    @app.post("/import/<int:batch>/delete")
    def delete_import(batch):
        c = conn()
        deleted = db.delete_import(c, batch)
        c.commit()
        flash(f"Deleted that import ({deleted} charge{'' if deleted == 1 else 's'}). You can upload a new file now."
              if deleted else "That import was already gone.")
        return redirect(url_for("import_csv"))

    @app.post("/import/flip")
    def flip_import():
        c = conn()
        flipped = db.flip_last_import(c)
        c.commit()
        flash(f"Flipped the sign on {flipped} charge(s) from your last import." if flipped
              else "There's no import to fix.")
        return redirect(url_for("expenses"))

    def year_arg(years):
        year = request.args.get("year", "")
        if not (year.isdigit() and len(year) == 4):
            year = years[0] if years else str(date.today().year)
        if year not in years:
            years.insert(0, year)
        return year, years

    def tax_year_arg():
        return year_arg(db.tax_years(conn()))

    @app.route("/profit")
    def profit():
        year, years = year_arg(db.profit_loss_years(conn()))
        return render_template("profit.html", year=year, years=years, pl=db.profit_loss(conn(), year))

    @app.route("/tax")
    def tax():
        year, years = tax_year_arg()
        return render_template("tax.html", year=year, years=years, report=db.tax_report(conn(), year),
                               category_lines=db.category_tax_lines(conn()),
                               schedule_c_lines=db.SCHEDULE_C_LINES, formats=tax_export.FORMATS)

    @app.route("/tax/export")
    def tax_download():
        year, _ = tax_year_arg()
        try:
            data, mimetype, filename = tax_export.build(db.tax_report(conn(), year),
                                                        request.args.get("format", "csv"))
        except (ValueError, RuntimeError) as e:
            flash(str(e))
            return redirect(url_for("tax", year=year))
        return Response(data, mimetype=mimetype,
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    @app.post("/tax/lines")
    def save_tax_lines():
        c = conn()
        for name, line in zip(request.form.getlist("category"), request.form.getlist("tax_line")):
            try:
                db.set_tax_line(c, name, line or None)
            except ValueError:
                continue
        c.commit()
        flash("Saved tax lines.")
        return redirect(url_for("tax", year=request.form.get("year") or None))

    return app
