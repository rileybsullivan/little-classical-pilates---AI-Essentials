r"""Start a demo copy of the tool with sample charges, for screenshots and videos.

Run from the project folder:  .\.venv\Scripts\python.exe demo\run_demo.py
Then open http://127.0.0.1:5001/categorize

Every run rebuilds demo\demo.db from scratch, so the demo always starts in the same state.
It never touches your real expenses.db.
"""
import shutil
import struct
import sys
import threading
import zlib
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


def sample_receipt_png() -> bytes:
    """A small valid PNG that looks like a receipt: a white slip with grey text lines."""
    w, h = 160, 220
    rows = []
    for y in range(h):
        row = bytearray([255] * w * 3)
        if 20 <= y < h - 20 and y % 14 < 4:  # a "line of text" every 14 pixels
            end = 20 + (w - 40) * (60 + (y * 7) % 40) // 100
            for x in range(20, end):
                row[x * 3:x * 3 + 3] = bytes([150, 150, 150])
        rows.append(bytes([0]) + bytes(row))
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    signature = bytes([0x89]) + b"PNG" + bytes([0x0D, 0x0A, 0x1A, 0x0A])
    return (signature + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


def build_merge_demo_db() -> None:
    """A tool that already holds hand-entered expenses, waiting for a statement (demo/sample_statement.csv)."""
    DB_PATH.unlink(missing_ok=True)
    conn = db.connect(DB_PATH)
    for i, (desc, category) in enumerate([("BALLET SUPPLY 1", "Supplies"), ("OFFICE DEPOT 1", "Supplies")], 1):
        db.add_expense(conn, f"2026-10-{i:02d}", desc, 20, category=category, source="card-import")
    # Entered before the statement arrived. The receipt, note, and category should survive the merge.
    db.add_expense(conn, "2026-11-28", "Reformer springs", 40, category="Supplies",
                   notes="For studio A reformer", reasons=["not-yet"])
    db.add_receipt(conn, conn.execute("SELECT last_insert_rowid()").fetchone()[0], "springs-receipt.png",
                   sample_receipt_png(), "2026-11-28 15:10")
    # Paid in cash. The statement has a similar-looking charge that is a different purchase.
    db.add_expense(conn, "2026-11-30", "Parking for client visit", 12, category="Travel & Meals",
                   reasons=["cash"])
    conn.commit()
    conn.close()


BACKUP_DIR = HERE / "backups"


def build_tour_db() -> None:
    """Eleven months of history plus one pending statement, for the six-minute tour (demo/TOUR_DEMO.md)."""
    from pilates_tool import backup

    DB_PATH.unlink(missing_ok=True)
    shutil.rmtree(BACKUP_DIR, ignore_errors=True)
    conn = db.connect(DB_PATH)
    batch = db.next_batch(conn)
    monthly = [("STUDIO RENT", 650, "Rent & Studio"), ("ACUITY SCHEDULING", 20, "Software & Subscriptions"),
               ("MICROSOFT 365", 12.99, "Software & Subscriptions"), ("NACAMS MEMBERSHIP", 38, "Insurance")]
    for month in range(1, 12):
        d = f"2026-{month:02d}"
        for i, (desc, amount, category) in enumerate(monthly, 1):
            db.add_expense(conn, f"{d}-{i:02d}", desc, amount, category=category, source="card-import", batch=batch)
        db.add_expense(conn, f"{d}-09", "STRIPE FEES", round(62 + month * 3.1, 2),
                       category="Payment Processing Fees", source="card-import", batch=batch)
        for desc, category in (("BALLET SUPPLY 1", "Supplies"), ("BALLET SUPPLY 2", "Supplies")):
            if month % 3 == 0:
                db.add_expense(conn, f"{d}-15", desc, 28 + month, category=category, source="card-import", batch=batch)
        if month in (4, 9):
            db.add_expense(conn, f"{d}-20", "BALLET SUPPLY 3", 180, category="Equipment", source="card-import", batch=batch)
        for desc, amount in (("STRIPE PAYOUT", 2100 + month * 130), ("ACUITY PAYOUT", 540 + month * 35)):
            db.add_expense(conn, f"{d}-25", desc, -amount, source="card-import", batch=batch)
    conn.execute("UPDATE expenses SET kind='revenue' WHERE amount < 0")
    db.record_import(conn, batch, "january-to-november.csv", "2026-12-01 08:30")
    # Entered by hand before the December statement arrived: the receipt, note, and category survive the merge.
    db.add_expense(conn, "2026-11-28", "Reformer springs", 40, category="Supplies",
                   notes="For studio A reformer", reasons=["not-yet"])
    db.add_receipt(conn, conn.execute("SELECT last_insert_rowid()").fetchone()[0], "springs-receipt.png",
                   sample_receipt_png(), "2026-11-28 15:10")
    db.add_expense(conn, "2026-11-30", "Parking for client visit", 12, category="Travel & Meals", reasons=["cash"])
    backup.set_folders(conn, str(BACKUP_DIR))  # the Backup page shows demo copies, not her real folder
    conn.commit()
    conn.close()
    BACKUP_DIR.mkdir()
    for stamp in ("2026-12-03_091500", "2026-12-04_083000"):
        backup.snapshot(DB_PATH, BACKUP_DIR / f"expenses-{stamp}.db")


if __name__ == "__main__":
    mode = next((m for m in ("merge", "tour") if m in sys.argv[1:]), "")
    for arg in sys.argv[1:]:
        if arg.startswith("--port="):
            PORT = int(arg.split("=", 1)[1])
    import socket
    with socket.socket() as probe:   # Windows lets two servers share a port, and then pages come from the wrong one
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            sys.exit(f"Port {PORT} is already in use, probably by an earlier demo window. "
                     "Close that black window, then start this demo again.")
    {"merge": build_merge_demo_db, "tour": build_tour_db}.get(mode, build_demo_db)()
    app = create_app(DB_PATH)
    if mode == "tour":   # the auto-player and prompter (demo/autoplay_server.py)
        import autoplay_server
        autoplay_server.install(app, DB_PATH, build_tour_db)
    start = {"merge": "expenses", "tour": "__demo/"}.get(mode, "categorize")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}/{start}")).start()
    app.run(host="127.0.0.1", port=PORT)
