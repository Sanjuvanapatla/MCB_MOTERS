"""Disposable loopback-only ShiftPin practice session. Excluded from deployment."""

import argparse
import json
import secrets
import tempfile
import threading
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from manage import open_local, wait_for_demo_stop
from shiftpin.api import create_app
from shiftpin.core import Config
from shiftpin.models import ROOT


def laptop_app(folder, port, stop_request, *, vision=None):
    # This dedicated local session owns a new database and an in-memory key.
    cfg = Config(folder, secrets.token_bytes(32), "demo", f"http://127.0.0.1:{port}")

    def stop():
        stop_request.write_bytes(secrets.token_bytes(16))

    return create_app(cfg, vision=vision, practice_end=stop)


def running(origin):
    try:
        with urllib.request.urlopen(origin + "/laptop-status", timeout=1) as result:
            return json.load(result) == {"mode": "laptop", "client": "flutter"}
    except (OSError, ValueError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8768)
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--open", action="store_true")
    flags.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose a port between 1024 and 65535.")
    origin = f"http://127.0.0.1:{args.port}"
    request = ROOT / "var" / "laptop" / f"stop-{args.port}"
    request.parent.mkdir(parents=True, exist_ok=True)
    if args.stop:
        request.write_bytes(secrets.token_bytes(16))
        return
    if args.open and running(origin):
        webbrowser.open_new_tab(origin)
        return
    original = request.read_bytes() if request.exists() else b""
    with tempfile.TemporaryDirectory(prefix="shiftpin-test-") as tmp:
        app = laptop_app(Path(tmp), args.port, request)
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=args.port,
                access_log=False,
                server_header=False,
                proxy_headers=False,
                ws="none",
                timeout_graceful_shutdown=5,
                limit_concurrency=64,
            )
        )
        threading.Thread(
            target=wait_for_demo_stop, args=(server, request, original), daemon=True
        ).start()
        if args.open:
            threading.Thread(target=open_local, args=(origin,), daemon=True).start()
        print(f"ShiftPin laptop test at {origin}. Ctrl+C ends this temporary test.", flush=True)
        server.run()


if __name__ == "__main__":
    main()
