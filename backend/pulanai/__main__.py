"""Run PulanAI:  python -m pulanai  [--reset] [--no-browser]"""
import argparse
import shutil
import threading
import webbrowser

import uvicorn

from . import db, seed
from .app import HOST, PORT, app
from .intake import OUTPUT_DIR


def main() -> None:
    ap = argparse.ArgumentParser(prog="pulanai")
    ap.add_argument("--reset", action="store_true", help="wipe the local database and the drafts in the demo folders, and start the demo again")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if a.reset:
        # drafts in the synthetic demo folders came from the database being wiped; a fresh demo starts at v1 again
        for out in db.DEMO_DATA.glob(f"*/{OUTPUT_DIR}"):
            shutil.rmtree(out)
    print("Starting the local PostgreSQL database...", flush=True)
    db.start(reset=a.reset)
    seed.ensure()
    url = f"http://{HOST}:{PORT}"
    print(f"PulanAI is running at {url} (this computer only). Press Ctrl+C to stop.", flush=True)
    if not a.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    # selector loop: on Windows the default proactor loop prints a ConnectionResetError traceback whenever a
    # browser drops a connection, which looks like a crash in the server window during a demo
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning", loop="asyncio:SelectorEventLoop")


if __name__ == "__main__":
    main()
