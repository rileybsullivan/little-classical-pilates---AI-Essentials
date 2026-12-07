"""Entry point for hosting the tool online as a demo (see HOSTING.md).

The hosted copy never holds real data. Every start rebuilds a database of made-up sample
charges, so anyone who opens the link (such as a grader) sees the same starting state.
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "demo"))

import run_demo  # noqa: E402  (builds the sample data used by the demo tour)

from pilates_tool.web import create_app  # noqa: E402

DATA_DIR = Path(tempfile.gettempdir()) / "pilates_tool_hosted"
DATA_DIR.mkdir(exist_ok=True)
run_demo.DB_PATH = DATA_DIR / "demo.db"
run_demo.BACKUP_DIR = DATA_DIR / "backups"
run_demo.build_tour_db()

app = create_app(run_demo.DB_PATH)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", app.config["SECRET_KEY"])
