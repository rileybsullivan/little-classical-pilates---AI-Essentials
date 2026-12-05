import threading
import webbrowser

from .web import create_app

PORT = 5000


def main() -> None:
    app = create_app()
    app.config["AUTO_BACKUP"] = True
    threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    app.run(host="127.0.0.1", port=PORT)


if __name__ == "__main__":
    main()
