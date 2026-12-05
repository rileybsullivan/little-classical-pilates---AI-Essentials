"""Start a demo copy of the tool with sample charges, for screenshots and videos.

Run from the project folder:  .\.venv\Scripts\python.exe demo\run_demo.py
Then open http://127.0.0.1:5001/categorize

Every run rebuilds demo\demo.db from scratch, so the demo always starts in the same state.
It never touches your real expenses.db.
"""
import sys
import threading
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from pilates_tool import db  # noqa: E402
from pilates_tool.web import create_app  # noqa: E402

PORT = 5001
DB_PATH = HERE / "demo.db"


def build_demo_db() -> None:
    DB_PATH.unlink(missing_ok=True)
    conn = db.connect(DB_PATH)
    past = [("BALLET SUPPLY 1", "Supplies"), ("BALLET SUPPLY 2", "Supplies"), ("BALLET SUPPLY 3", "Equipment"),
            ("OFFICE DEPOT 1", "Supplies"), ("OFFICE DEPOT 2", "Supplies")]
    for i, (desc, category) in enumerate(past, 1):
        db.add_expense(conn, f"2026-10-{i:02d}", desc, 20, category=category)
    db.remember_vendor(conn, "YOGA MATS CO 55", "Equipment")
    new = [("BALLET SUPPLY 9", 31.5), ("OFFICE DEPOT 7", 12.25), ("ACUITY SCHEDULING", 20),
           ("STRIPE FEES", 8.4), ("YOGA MATS CO 99", 64), ("MYSTERY VENDOR", 30)]
    for i, (desc, amount) in enumerate(new, 1):
        db.add_expense(conn, f"2026-11-{i:02d}", desc, amount, source="card-import")
    conn.commit()
    conn.close()


if __name__ == "__main__":
    build_demo_db()
    threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}/categorize")).start()
    create_app(DB_PATH).run(host="127.0.0.1", port=PORT)
