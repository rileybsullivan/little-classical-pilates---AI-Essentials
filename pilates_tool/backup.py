"""Dated copies of expenses.db, saved to one or more folders, and restoring from one of them.

Copies are made with SQLite's own backup API, so they are consistent even while the app is open.
"""
import re
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

from . import db

KEEP = 30  # newest backups kept per folder
NAME_RE = re.compile(r"^expenses-(\d{4}-\d{2}-\d{2})_\d{6}\.db$")
# Saved automatically just before a restore so it can be undone. Never pruned.
SAFETY_RE = re.compile(r"^expenses-before-restore-\d{4}-\d{2}-\d{2}_\d{6}\.db$")


def default_folder() -> Path:
    return Path.home() / "Desktop" / "Pilates Backups"


def get_folders(conn: sqlite3.Connection) -> list[str]:
    row = conn.execute("SELECT value FROM settings WHERE key='backup_folders'").fetchone()
    if row is None:
        return [str(default_folder())]
    return [line for line in row["value"].splitlines() if line.strip()]


def set_folders(conn: sqlite3.Connection, text: str) -> list[str]:
    folders = []
    for line in text.splitlines():
        line = line.strip().strip('"')
        if line and line not in folders:
            folders.append(line)
    conn.execute("INSERT OR REPLACE INTO settings VALUES ('backup_folders', ?)", ("\n".join(folders),))
    return folders


def list_backups(folder: str | Path) -> list[Path]:
    p = Path(folder)
    if not p.is_dir():
        return []
    return sorted((f for f in p.iterdir() if NAME_RE.match(f.name)), key=lambda f: f.name, reverse=True)


def backed_up_today(folder: str | Path) -> bool:
    today = datetime.now().strftime("%Y-%m-%d")
    return any(NAME_RE.match(f.name).group(1) == today for f in list_backups(folder))


def snapshot(source: Path | str, dest: Path | str) -> None:
    """Write a consistent copy of the database at `source` to `dest`."""
    src = sqlite3.connect(str(source))
    out = sqlite3.connect(str(dest))
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()


def run_backup(db_path: Path | str | None, folders: list[str], only_if_missing_today: bool = False):
    """Back up to every folder. Returns [(folder, saved_path or None, error or None)]."""
    source = Path(db_path or db.DB_PATH)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    results = []
    for folder in folders:
        try:
            if only_if_missing_today and backed_up_today(folder):
                continue
            target = Path(folder)
            target.mkdir(parents=True, exist_ok=True)
            dest = target / f"expenses-{stamp}.db"
            snapshot(source, dest)
            for old in list_backups(target)[KEEP:]:
                old.unlink(missing_ok=True)
            results.append((folder, dest, None))
        except (OSError, sqlite3.Error) as e:
            results.append((folder, None, str(e)))
    return results


def download_bytes(db_path: Path | str | None) -> tuple[bytes, str]:
    """A consistent copy of the database as bytes, plus a dated filename, for the browser to download."""
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "copy.db"
        snapshot(Path(db_path or db.DB_PATH), dest)
        return dest.read_bytes(), f"expenses-{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.db"


def list_restorable(folder: str | Path) -> list[Path]:
    """Backups and pre-restore safety copies in a folder, newest first."""
    p = Path(folder)
    if not p.is_dir():
        return []
    files = [f for f in p.iterdir() if NAME_RE.match(f.name) or SAFETY_RE.match(f.name)]
    return sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)


def inspect(path: Path | str) -> dict:
    """Check that `path` is a usable database and summarise it. Raises ValueError if it isn't."""
    try:
        conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    except sqlite3.Error as e:
        raise ValueError(f"The app can't open that file: {e}") from e
    try:
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("That file is damaged.")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"expenses", "categories"} <= tables:
            raise ValueError("That file isn't an expense tracker backup.")
        count, first, last = conn.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM expenses").fetchone()
        receipts = conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] if "receipts" in tables else 0
        return {"expenses": count, "first": first, "last": last, "receipts": receipts,
                "size": Path(path).stat().st_size}
    except sqlite3.Error as e:
        raise ValueError(f"That file isn't a usable backup: {e}") from e
    finally:
        conn.close()


def restore(db_path: Path | str | None, source: Path | str, safety_folder: Path | str | None = None) -> Path:
    """Replace the live database with `source`. The current data is saved first; returns that copy's path.

    Nothing is touched if `source` fails the check.
    """
    inspect(source)
    live = Path(db_path or db.DB_PATH)
    folder = Path(safety_folder) if safety_folder else live.parent
    folder.mkdir(parents=True, exist_ok=True)
    safety = folder / f"expenses-before-restore-{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.db"
    snapshot(live, safety)
    snapshot(source, live)
    db.connect(live).close()  # bring an older backup's schema up to date
    return safety
