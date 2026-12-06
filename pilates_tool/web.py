import re
import sqlite3
import tempfile
import uuid
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

from flask import Flask, Response, abort, flash, g, redirect, render_template, request, session, url_for
from jinja2 import pass_context

from . import backup, csv_import, db, deductions, pdf_import, search, tax_export


def create_app(db_path=None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "local-only-app"
    app.config["DB_PATH"] = db_path
    app.config["AUTO_BACKUP"] = False  # turned on by __main__ so tests never write to her folders
    auto_state = {"day": None}
    restore_dir = Path(tempfile.gettempdir()) / "pilates_tool_restore"  # uploaded files awaiting confirmation

    def conn():
        if "conn" not in g:
            g.conn = db.connect(app.config["DB_PATH"])
        return g.conn

    @app.teardown_appcontext
    def close(_exc):
        c = g.pop("conn", None)
        if c is not None:
            c.close()

    @app.before_request
    def auto_backup():
        # At most one automatic backup per day: the first page opened each day saves a dated copy.
        today = date.today().isoformat()
        if not app.config["AUTO_BACKUP"] or auto_state["day"] == today or request.endpoint == "static":
            return
        auto_state["day"] = today
        failed = [f for f, _, err in backup.run_backup(app.config["DB_PATH"], backup.get_folders(conn()),
                                                       only_if_missing_today=True) if err]
        if failed:
            flash("Automatic backup could not save to: " + ", ".join(failed) + ". Check the Backup page.")

    def top_undo_id():
        top = db.get_undo(conn())
        return top["id"] if top else 0

    @app.before_request
    def note_undo_before():
        g.undo_before = top_undo_id() if request.method == "POST" else None

    @app.after_request
    def note_undo_after(response):
        # A change that just saved something new to undo: the next page offers Undo once.
        if g.get("undo_before") is not None and "conn" in g and top_undo_id() > g.undo_before:
            session["undo_fresh"] = top_undo_id()
        return response

    @app.context_processor
    def inject():
        top = db.get_undo(conn())
        just_changed = request.method == "GET" and request.endpoint not in ("static", "undo_last")             and top is not None and session.pop("undo_fresh", None) == top["id"]
        return {"pending": db.uncategorized_count(conn()),
                "duplicate_count": len(db.possible_duplicates(conn())),
                "charges_negative": db.charges_negative(conn()),
                "undo": top,
                "undo_bar": just_changed,
                "learn": learn_prompt()}

    @app.template_filter("ago")
    def ago(stamp):
        """'3 hours ago' for a saved timestamp."""
        seconds = int((datetime.now() - datetime.fromisoformat(stamp)).total_seconds())
        for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
            if seconds >= size:
                n = seconds // size
                return f"{n} {unit}{'' if n == 1 else 's'} ago"
        return "just now"

    app.add_template_filter(db.reason_labels, "reason_labels")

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
            "SELECT DISTINCT substr(date, 1, 7) FROM expenses "
            "WHERE kind IS NULL OR kind = 'revenue' ORDER BY 1 DESC")]
        if month not in months:
            months.insert(0, month)
        # Years with data, plus the current year, so a new year appears on its own when it begins.
        this_year = date.today().strftime("%Y")
        year = request.args.get("year") or this_year
        years = sorted(set(db.profit_loss_years(conn())) | {this_year, year}, reverse=True)
        year_pl = db.profit_loss(conn(), year)
        excluded = conn().execute(
            "SELECT COUNT(*) FROM expenses WHERE substr(date, 1, 7) = ? AND kind = 'personal'",
            (month,)).fetchone()[0]
        revenue = db.revenue_total(conn(), month)
        return render_template("dashboard.html", month=month, months=months, year=year, years=years,
                               year_pl=year_pl, year_biggest=max((a for _, a in year_pl["by_category"]), default=0) or 1,
                               rows=rows, total=total, biggest=biggest, excluded=excluded,
                               revenue=revenue, net=revenue - total)

    @app.route("/search")
    def search_page():
        query = request.args.get("q", "").strip()
        origin = request.args.get("from", "")
        # Clearing the box sends her back to the page she started from (local paths only).
        if not query and origin.startswith("/") and not origin.startswith("//") \
                and urlsplit(origin).path != url_for("search_page"):
            return redirect(origin)
        return render_template("search.html", q=query, result=search.search(conn(), query),
                               kinds=db.KINDS, max_results=search.MAX_RESULTS)

    @app.route("/categorize")
    def categorize():
        """Top: charges the tool is unsure about, one at a time. Below: suggested groups to approve in bulk."""
        after = request.args.get("after", 0, type=int)
        c = conn()
        groups, unknown = db.grouped_suggestions(c)
        unknown.sort(key=lambda e: e["id"])
        exp = next((e for e in unknown if e["id"] > after), None) or (unknown[0] if unknown else None)
        everything = [e for items in groups.values() for e in items] + unknown
        return render_template("categorize.html", exp=exp, unknown=unknown, groups=groups,
                               categories=db.categories(c), why=db.explain_charges(c, everything))

    @app.post("/categorize/<int:expense_id>")
    def save_category(expense_id):
        c = conn()
        category = request.form.get("new_category", "").strip() or request.form.get("category", "")
        if not category:
            flash("Pick a category first.")
            return redirect(url_for("categorize"))
        db.add_category(c, category)
        before = db.snapshot_states(c, [expense_id])
        c.execute("UPDATE expenses SET category=? WHERE id=?", (category, expense_id))
        db.save_categorize_undo(c, "Categorized {charges} as " + category, before)
        ask = request.form.get("remember") and db.similar_charges(c, expense_id, category)
        if request.form.get("remember") and not ask:  # with the pop-up, the choice waits for her answer
            desc = c.execute("SELECT description FROM expenses WHERE id=?", (expense_id,)).fetchone()[0]
            db.remember_vendor(c, desc, category)
        c.commit()
        if ask:
            return redirect(with_learn(url_for("categorize"), expense_id, category))
        return redirect(url_for("categorize"))

    def safe_next(default):
        target = request.values.get("next", "")
        return target if target.startswith("/") and not target.startswith("//") else default

    LEARN_PARAMS = ("learn", "learn_category")

    def with_learn(local_url, expense_id, category):
        """`local_url` plus the parameters that make its page pop up the same-vendor question."""
        parts = urlsplit(local_url)
        query = [(k, v) for k, v in parse_qsl(parts.query) if k not in LEARN_PARAMS]
        query += [("learn", str(expense_id)), ("learn_category", category)]
        return parts.path + "?" + urlencode(query)

    def learn_prompt():
        """The same-vendor question to show over the current page (None when there isn't one)."""
        expense_id = request.args.get("learn", type=int)
        category = request.args.get("learn_category", "").strip()
        if request.method != "GET" or not expense_id or not category:
            return None
        c = conn()
        exp = c.execute("SELECT * FROM expenses WHERE id=?", (expense_id,)).fetchone()
        similar = db.similar_charges(c, expense_id, category) if exp else []
        if not similar:
            return None
        rest = [(k, v) for k, v in request.args.items(multi=True) if k not in LEARN_PARAMS]
        return {"exp": exp, "category": category, "similar": similar,
                "vendor": db.merchant_key(exp["description"]).title(),
                "next": request.path + ("?" + urlencode(rest) if rest else "")}

    @app.post("/learn/<int:expense_id>/cancel")
    def learn_cancel(expense_id):
        """She canceled the pop-up: take back the category change that opened it."""
        c = conn()
        nxt = safe_next(url_for("expenses"))
        top = db.get_undo(c)
        rows = top["payload"].get("rows", []) if top and top["action"] == "categorize" else []
        category = request.form.get("category", "")
        if len(rows) == 1 and rows[0]["id"] == expense_id and rows[0]["after"][0] == category:
            db.apply_undo(c)
            c.commit()
            flash("Canceled. The category change didn't happen.")
        return redirect(nxt)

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
            ids = [] if request.form.get("decline") else [int(i) for i in request.form.getlist("ids")]
            # Only change charges that really are this vendor's, whatever the form says.
            allowed = {r["id"] for r in db.similar_charges(c, expense_id, category)}
            chosen = [i for i in ids if i in allowed]
            before = db.snapshot_states(c, chosen)
            changed = db.apply_category(c, chosen, category)
            db.save_categorize_undo(c, "Categorized {charges} as " + category + " (same vendor)", before)
            if request.form.get("remember"):
                db.remember_vendor(c, exp["description"], category)
            c.commit()
            if changed:
                flash(f"Categorized {changed} more charge{'' if changed == 1 else 's'} as {category}.")
            return redirect(nxt)
        # Older links land here: show the question as a pop-up over the page she came from.
        return redirect(with_learn(nxt, expense_id, category) if db.similar_charges(c, expense_id, category) else nxt)

    @app.route("/review")
    def review():
        return redirect(url_for("categorize"))

    @app.post("/review/approve")
    def approve_group():
        c = conn()
        category = request.form.get("category", "").strip()
        ids = [int(i) for i in request.form.getlist("ids")]
        if not category or not ids:
            flash("You didn't approve anything. Tick at least one charge and choose a category.")
            return redirect(url_for("categorize"))
        db.add_category(c, category)
        before = db.snapshot_states(c, ids)
        c.executemany("UPDATE expenses SET category=? WHERE id=? AND category IS NULL",
                      [(category, i) for i in ids])
        db.save_categorize_undo(c, "Categorized {charges} as " + category, before)
        c.commit()
        flash(f"Categorized {len(ids)} charge(s) as {category}.")
        return redirect(url_for("categorize"))

    @app.post("/review/mark")
    def mark_selected():
        c = conn()
        kind = request.args.get("kind")
        ids = [int(i) for i in request.form.getlist("ids")]
        if kind not in db.KINDS or not ids:
            flash("You didn't change anything. Tick at least one charge first.")
            return redirect(url_for("categorize"))
        before = db.snapshot_states(c, ids)
        for i in ids:
            db.set_kind(c, i, kind)
        db.save_categorize_undo(c, "Marked {charges} as " + ("revenue" if kind == "revenue" else "not business"), before)
        c.commit()
        flash(f"Marked {len(ids)} charge(s) as " + ("revenue." if kind == "revenue" else "not business."))
        return redirect(url_for("categorize"))

    @app.post("/categorize/bulk")
    def categorize_selected():
        """Give several ticked charges one category, replacing any category they already have."""
        c = conn()
        nxt = safe_next(url_for("categorize"))
        category = request.form.get("new_category", "").strip() or request.form.get("category", "").strip()
        ids = [int(i) for i in request.form.getlist("ids")]
        if not category or not ids:
            flash("You didn't change anything. Tick at least one charge and choose a category.")
            return redirect(nxt)
        before = db.snapshot_states(c, ids)
        changed = db.apply_category(c, ids, category)
        db.save_categorize_undo(c, "Categorized {charges} as " + category, before)
        c.commit()
        flash(f"Categorized {changed} charge{'' if changed == 1 else 's'} as {category}.")
        return redirect(nxt)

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
        year = request.args.get("year", "")
        if year:  # linked from the overview's annual breakdown
            sql += " AND substr(date, 1, 4) = ?"
            params.append(year)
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
        before = db.snapshot_states(conn(), [expense_id])
        try:
            db.set_kind(conn(), expense_id, kind)
        except ValueError:
            return redirect(request.referrer or url_for("excluded_items"))
        db.save_categorize_undo(conn(), "Relabeled {charges} as " + (db.KINDS[kind].lower() if kind else "a business expense"), before)
        conn().commit()
        flash("Relabeled as " + db.KINDS[kind].lower() + "." if kind
              else "Moved back to your expenses. Categorize it from the Categorize tab.")
        return redirect(request.referrer or url_for("excluded_items"))

    @app.post("/expenses/<int:expense_id>/mark")
    def mark_expense(expense_id):
        kind = request.args.get("kind") or None  # 'revenue', 'personal', or empty to restore
        before = db.snapshot_states(conn(), [expense_id])
        try:
            db.set_kind(conn(), expense_id, kind)
        except ValueError:
            return redirect(request.referrer or url_for("expenses"))
        db.save_categorize_undo(conn(), "Marked {charges} as " + {"revenue": "revenue", "personal": "not business"}.get(kind, "a business expense"), before)
        conn().commit()
        flash(("Marked as revenue — it counts as income, not an expense." if kind == "revenue"
               else "Marked as not a business expense — the tool leaves it out of everything.")
              if kind else "Restored to your expenses.")
        return redirect(request.referrer or url_for("expenses"))

    @app.post("/expenses/<int:expense_id>/category")
    def set_category(expense_id):
        category = request.form.get("category") or None
        before = db.snapshot_states(conn(), [expense_id])
        conn().execute("UPDATE expenses SET category=? WHERE id=?", (category, expense_id))
        db.save_categorize_undo(conn(), ("Categorized {charges} as " + category) if category else "Cleared the category on {charges}", before)
        conn().commit()
        back = request.referrer or url_for("expenses")
        if category and db.similar_charges(conn(), expense_id, category):
            ref = urlsplit(back)  # keep only the local path and filters, so the learn page can safely link back
            local = ref.path + (f"?{ref.query}" if ref.query else "")
            return redirect(with_learn(local, expense_id, category))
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
                           amount, category, request.form.get("notes", "").strip(),
                           reasons=[k for k in request.form.getlist("reasons") if k in db.REASONS])
            expense_id = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            added, problems = save_receipts(c, expense_id)
            c.commit()
            flash("Expense added" + (f" with {added} receipt{'' if added == 1 else 's'}." if added else "."))
            if problems:  # keep the expense, and show what went wrong where she can retry the attachment
                for p in problems:
                    flash(p)
                return redirect(url_for("receipts", expense_id=expense_id))
            return redirect(url_for("expenses"))
        return render_template("add.html", categories=db.categories(c), today=date.today().isoformat(),
                               reasons=db.REASONS)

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
                name = "Statement PDF" if is_pdf else upload.filename
                db.record_import(c, batch, name, datetime.now().strftime("%Y-%m-%d %H:%M"))
                db.save_import_undo(c, batch, name)
            c.commit()
            skipped = len(parsed) - added
            flash(f"Imported {added} new charge(s)" + (f", skipped {skipped} duplicate(s)." if skipped else "."))
            if added and db.possible_duplicates(c):  # something she entered by hand may be on this statement
                return redirect(url_for("duplicates"))
            return redirect(url_for("categorize") if added else url_for("expenses"))
        return render_template("import.html", pdf_ready=pdf_import.available(), last_import_count=db.last_import_count(conn()),
                               imports=db.list_imports(conn()))

    @app.get("/duplicates")
    def duplicates():
        c = conn()
        return render_template("duplicates.html", pairs=db.possible_duplicates(c), window=db.DUPLICATE_WINDOW_DAYS,
                               receipt_counts=db.receipt_counts(c))

    @app.post("/duplicates/merge")
    def merge_duplicate():
        c = conn()
        if db.merge_duplicate(c, int(request.form["manual_id"]), int(request.form["imported_id"])):
            c.commit()
            flash("Merged. The statement charge now has your receipts and notes.")
        else:
            flash("One of those charges no longer exists, so nothing changed.")
        return redirect(url_for("duplicates"))

    @app.post("/duplicates/keep")
    def keep_duplicate():
        c = conn()
        db.keep_both(c, int(request.form["manual_id"]), int(request.form["imported_id"]))
        c.commit()
        flash("Kept both charges.")
        return redirect(url_for("duplicates"))

    @app.post("/import/<int:batch>/delete")
    def delete_import(batch):
        c = conn()
        deleted = db.delete_import(c, batch)
        c.commit()
        flash(f"Deleted that import ({deleted} charge{'' if deleted == 1 else 's'}). You can upload a new file now."
              if deleted else "That import no longer exists.")
        return redirect(url_for("import_csv"))

    @app.route("/undo", methods=["GET", "POST"])
    def undo_last():
        """Show exactly what Undo would reverse; only a confirmed POST changes anything."""
        c = conn()
        plan = db.undo_plan(c)
        if plan is None:
            flash("There's nothing to undo.")
            return redirect(url_for("expenses"))
        back = url_for("import_csv") if plan["action"] == "import" else url_for("categorize")
        if request.method == "POST":
            if request.form.get("stamp") != str(plan["id"]):  # a newer action replaced the one she was shown
                flash("Something changed since you opened that. Please review it again.")
                return redirect(url_for("undo_last"))
            result = db.apply_undo(c)
            c.commit()
            msg = f"Undid: {result['label']}. Reversed {db.charges_phrase(result['reverted'])}."
            if result["skipped"]:
                msg += (f" Skipped {db.charges_phrase(result['skipped'])} that you've edited since, "
                        "so your changes to those charges remain.")
            flash(msg)
            return redirect(back)
        return render_template("undo.html", plan=plan, back=back, shown=15)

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

    def number(name, default=None):
        """A number from the form ('1,200' and '$5' work). Raises ValueError for anything else."""
        raw = request.form.get(name, "").replace("$", "").replace(",", "").strip()
        if not raw and default is not None:
            return default
        return float(raw)

    @app.route("/mileage")
    def mileage():
        c = conn()
        year, years = year_arg(sorted(set(deductions.mileage_years(c)) | {str(date.today().year)}, reverse=True))
        return render_template("mileage.html", year=year, years=years, trips=deductions.trips(c, year),
                               summary=deductions.mileage_summary(c, year), purposes=deductions.TRIP_PURPOSES,
                               today=date.today().isoformat(), irs_rates=deductions.year_rates(year))

    @app.post("/mileage/add")
    def mileage_add():
        c = conn()
        day = request.form.get("date", "")
        try:
            deductions.add_trip(c, day, number("miles"), request.form.get("purpose", ""),
                                request.form.get("destination", ""), bool(request.form.get("round_trip")))
        except ValueError as e:
            flash(str(e) if "float" not in str(e) else "Miles must be a number.")
            return redirect(url_for("mileage", year=day[:4] or None))
        c.commit()
        flash("Trip logged.")
        return redirect(url_for("mileage", year=day[:4]))

    @app.post("/mileage/<int:trip_id>/delete")
    def mileage_delete(trip_id):
        deductions.delete_trip(conn(), trip_id)
        conn().commit()
        return redirect(request.referrer or url_for("mileage"))

    @app.post("/mileage/rate")
    def mileage_rate():
        c = conn()
        year = request.form.get("year", "")
        try:
            deductions.set_mileage_rate(c, year, None if request.form.get("reset") else number("rate"))
        except ValueError as e:
            flash(str(e) if "float" not in str(e) else "Enter the rate as a number, for example 0.70.")
            return redirect(url_for("mileage", year=year))
        c.commit()
        flash("Saved the mileage rate.")
        return redirect(url_for("mileage", year=year))

    @app.route("/home-studio", methods=["GET", "POST"])
    def home_studio():
        c = conn()
        if request.method == "POST":
            year = request.form.get("year", "")
            if request.form.get("remove"):
                deductions.delete_home(c, year)
                c.commit()
                flash("Removed the home studio deduction for " + year + ".")
                return redirect(url_for("home_studio", year=year))
            try:
                deductions.save_home(c, year, request.form.get("method", ""), number("studio_sqft"),
                                     number("home_sqft", 0.0), int(number("months", 12)),
                                     {k: number(k, 0.0) for k, _ in deductions.COST_FIELDS})
            except ValueError as e:
                flash("Use numbers in every box." if "float" in str(e) else str(e))
                return redirect(url_for("home_studio", year=year))
            c.commit()
            flash("Saved your home studio figures for " + year + ".")
            return redirect(url_for("home_studio", year=year))
        year, years = year_arg(sorted({str(date.today().year)} | {r[0] for r in c.execute(
            "SELECT year FROM home_studio")}, reverse=True))
        return render_template("home_studio.html", year=year, years=years,
                               calc=deductions.home_calculation(deductions.home_inputs(c, year)),
                               methods=deductions.HOME_METHODS, hints=deductions.HOME_METHOD_HINTS, cost_fields=deductions.COST_FIELDS,
                               max_sqft=deductions.SIMPLIFIED_MAX_SQFT, rate=deductions.SIMPLIFIED_RATE,
                               over_limit=db.tax_report(c, year)["home_over_limit"])

    @app.route("/backup")
    def backup_page():
        return render_template("backup.html", keep=backup.KEEP,
                               folders=[(f, backup.list_restorable(f)) for f in backup.get_folders(conn())])

    def restore_source():
        """The file chosen on the form: a saved copy in one of her backup folders, or an earlier upload."""
        token = request.form.get("upload", "")
        if token:
            if not re.fullmatch(r"[0-9a-f]{32}", token):
                abort(400)
            return restore_dir / f"{token}.db"
        folder, name = request.form.get("folder", ""), request.form.get("name", "")
        if folder not in backup.get_folders(conn()) or not (backup.NAME_RE.match(name) or backup.SAFETY_RE.match(name)):
            abort(400)
        return Path(folder) / name

    @app.post("/backup/restore")
    def restore_preview():
        upload = request.files.get("file")
        token = ""
        if upload and upload.filename:
            token = uuid.uuid4().hex
            restore_dir.mkdir(exist_ok=True)
            upload.save(restore_dir / f"{token}.db")
            source = restore_dir / f"{token}.db"
        else:
            source = restore_source()
        try:
            info = backup.inspect(source)
        except (ValueError, OSError) as e:
            if token:
                source.unlink(missing_ok=True)
            flash(str(e))
            return redirect(url_for("backup_page"))
        conn()  # makes sure the live database file exists before it's summarised
        current = backup.inspect(app.config["DB_PATH"] or db.DB_PATH)
        return render_template("restore.html", info=info, current=current, upload=token,
                               folder=request.form.get("folder", ""), name=request.form.get("name") or "the file you chose")

    @app.post("/backup/restore/confirm")
    def restore_confirm():
        source = restore_source()
        folders = backup.get_folders(conn())
        conn().close()  # let go of the database file before it's replaced
        g.pop("conn", None)
        try:
            safety = backup.restore(app.config["DB_PATH"], source, folders[0] if folders else None)
        except (ValueError, OSError, sqlite3.Error) as e:
            flash(f"Restore failed, and your current data stays the same: {e}")
            return redirect(url_for("backup_page"))
        finally:
            if request.form.get("upload"):
                source.unlink(missing_ok=True)
        flash(f"Restored. Your data from just before is saved as {safety.name} in {safety.parent}, "
              "so you can undo this from the Backup page.")
        return redirect(url_for("backup_page"))

    @app.post("/backup/run")
    def backup_run():
        folders = backup.get_folders(conn())
        if not folders:
            flash("Add a backup folder first.")
        for folder, saved, err in backup.run_backup(app.config["DB_PATH"], folders):
            flash(f"Saved {saved.name} to {folder}" if saved else f"Could not save to {folder}: {err}")
        return redirect(url_for("backup_page"))

    @app.post("/backup/folders")
    def backup_folders():
        backup.set_folders(conn(), request.form.get("folders", ""))
        conn().commit()
        flash("Saved backup folders.")
        return redirect(url_for("backup_page"))

    @app.route("/backup/download")
    def backup_download():
        data, filename = backup.download_bytes(app.config["DB_PATH"])
        return Response(data, mimetype="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    return app
