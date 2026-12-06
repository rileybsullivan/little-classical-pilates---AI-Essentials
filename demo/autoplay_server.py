"""Demo-only server extras for the six-minute tour: section setup, the auto-player script, and the prompter.

`install(app, db_path, build_base)` adds routes under /__demo/ and adds the auto-player script to every page.
It exists only in the demo (run_demo.py tour). The real app (python -m pilates_tool) never loads it.
"""
from __future__ import annotations

import io
import json
import threading
from pathlib import Path

from flask import Response, abort, redirect, request, send_file

import code_views
import tour_script
from pilates_tool import db, deductions

HERE = Path(__file__).resolve().parent
STATEMENT = HERE / "tour_statement.csv"
LEVELS = ["base", "imported", "merged", "categorized", "deductions"]


def fast_forward(app, db_path, state: str) -> None:
    """Replay what the earlier sections did, so a later section can start from its own beginning."""
    upto = LEVELS.index(state)
    if upto >= 1:   # the statement is imported
        reply = app.test_client().post("/import", content_type="multipart/form-data",
                                       data={"file": (io.BytesIO(STATEMENT.read_bytes()), "tour_statement.csv")})
        assert reply.status_code in (302, 303), "the tour statement did not import"
    conn = db.connect(db_path)
    if upto >= 2:   # parking stays separate, springs merge into the statement charge
        for pair in db.possible_duplicates(conn):
            manual, imported = pair["manual"], pair["imported"]
            if "parking" in manual["description"].lower():
                db.keep_both(conn, manual["id"], imported["id"])
            else:
                db.merge_duplicate(conn, manual["id"], imported["id"])
    if upto >= 3:   # every December charge sorted
        def categorize(like: str, category: str) -> None:
            conn.execute("UPDATE expenses SET category=? WHERE description LIKE ? AND category IS NULL AND kind IS NULL",
                         (category, like))

        def mark(like: str, kind: str) -> None:
            for row in conn.execute("SELECT id FROM expenses WHERE description LIKE ? AND category IS NULL AND kind IS NULL", (like,)).fetchall():
                db.set_kind(conn, row["id"], kind)
        categorize("CITY PARKING%", "Travel & Meals")
        categorize("PILATES PROPS%", "Equipment")
        db.remember_vendor(conn, "PILATES PROPS PLUS #118", "Equipment")
        mark("ONLINE TRANSFER%", "personal")
        mark("STRIPE PAYOUT%", "revenue")
        categorize("ACUITY%", "Software & Subscriptions")
        categorize("MICROSOFT%", "Software & Subscriptions")
        categorize("STRIPE FEES%", "Payment Processing Fees")
        categorize("BALLET SUPPLY%", "Supplies")
    if upto >= 4:   # the mileage trip and the home studio from section 7
        deductions.add_trip(conn, "2026-11-12", 18, "education", "Balanced Body training, Chicago", True)
        costs = {key: 0.0 for key, _ in deductions.COST_FIELDS}
        costs["rent"] = 14400.0
        deductions.save_home(conn, "2026", "regular", 150, 900, 12, costs)
    conn.commit()
    conn.close()


def install(app, db_path, build_base) -> None:
    sections = {s["n"]: s for s in tour_script.SECTIONS}
    code_views.install(app)
    shown = ("/__demo/readme", "/__demo/code", "/__demo/gitlog", "/__demo/tests", "/__demo/prefs")   # pages the player drives

    def ready(n: int) -> None:
        sec = sections.get(n) or abort(404)
        if sec.get("state") is None:   # the back-end pages need no data; section 12 needs the test results
            if n == 12:
                code_views.wait_for_tests()
            return
        failure = []

        def work():
            try:
                build_base()
                fast_forward(app, db_path, sec["state"])
            except Exception as e:   # reported below, on the request's own thread
                failure.append(e)
        # A separate thread gives the setup its own app context, so it cannot share this request's database connection.
        worker = threading.Thread(target=work)
        worker.start()
        worker.join()
        if failure:
            raise failure[0]

    @app.after_request
    def add_player(response):
        if (response.status_code == 200 and response.mimetype == "text/html"
                and (not request.path.startswith("/__demo/") or request.path in shown)):
            body = response.get_data()
            if b"</body>" in body:
                response.set_data(body.replace(b"</body>", b'<script src="/__demo/autoplay.js"></script></body>', 1))
        if request.path == "/tax/export" and request.args.get("inline"):   # show the PDF in the browser, not as a download
            response.headers["Content-Disposition"] = response.headers.get("Content-Disposition", "").replace("attachment", "inline")
        return response

    @app.route("/__demo/")
    def demo_index():
        return send_file(HERE / "demo_index.html")

    @app.route("/__demo/prompter/<int:n>")
    def demo_prompter(n):
        sections.get(n) or abort(404)
        return send_file(HERE / "prompter.html")

    @app.route("/__demo/autoplay.js")
    def demo_player():
        return send_file(HERE / "autoplay.js", mimetype="text/javascript", max_age=0)

    @app.route("/__demo/data.json")
    def demo_data():
        return Response(tour_script.as_json(), mimetype="application/json")

    @app.route("/__demo/tour_statement.csv")
    def demo_statement():
        return send_file(STATEMENT, mimetype="text/csv")

    @app.route("/__demo/reset/<int:n>")
    def demo_reset(n):
        ready(n)
        return {"ok": True}

    @app.route("/__demo/play/<int:n>")
    def demo_play(n):
        """Set up section n, mark this tab as the demo tab, and open the section's first page."""
        ready(n)
        start = sections[n].get("start", "/")
        run = (f"localStorage.setItem('demo:run', JSON.stringify({{section: {n}, at: Date.now() + 1500, token: Date.now()}}));"
               if request.args.get("autostart") else "localStorage.removeItem('demo:run');")   # autostart is for testing a section
        page = ("<!doctype html><title>Getting ready</title><script>"
                "sessionStorage.clear();"
                f"sessionStorage.setItem('demo:section', '{n}');"
                f"sessionStorage.setItem('demo:start', {json.dumps(start)});"
                f"{run}"
                f"location.replace({json.dumps(start)});</script>")
        return Response(page, mimetype="text/html")

    @app.post("/__demo/log")
    def demo_log():
        print("[demo]", request.get_data(as_text=True), flush=True)
        return "", 204
