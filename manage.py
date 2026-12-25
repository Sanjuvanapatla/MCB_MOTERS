"""Command line entry point. The test workspace and the real database never share a key."""

import argparse
import base64
import os
import re
import secrets
import threading
import time
import urllib.request
import webbrowser
from getpass import getpass
from pathlib import Path

import uvicorn

from shiftpin.accounts import provision_manager
from shiftpin.api import create_app
from shiftpin.core import Config, Problem, clean_name
from shiftpin.database import Database
from shiftpin.models import ROOT


def settings(mode, port):
    folder = Path(os.environ.get("SHIFTPIN_DATA", ROOT / "var")) / mode
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    origin = f"http://127.0.0.1:{port}"
    if mode == "production":
        origin = os.environ.get("SHIFTPIN_ORIGIN", "").lower().rstrip("/")
        path = os.environ.get("SHIFTPIN_KEY_FILE")
        if not path:
            raise SystemExit("Mount a private key and set SHIFTPIN_KEY_FILE first.")
        key_path = Path(path)
    else:
        key_path = folder / "local.key"
        if not key_path.exists() and not (folder / "attendance.sqlite3").exists():
            new_key(key_path)
    key = base64.b64decode(key_path.read_bytes().strip(), validate=True)
    return Config(folder, key, mode, origin, os.getenv("SHIFTPIN_TIMEZONE", "Asia/Kolkata"))


def new_key(path):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as file:
        file.write(base64.b64encode(secrets.token_bytes(32)))


def open_local(origin):
    for _ in range(50):
        try:
            with urllib.request.urlopen(origin + "/healthz", timeout=1) as response:
                if response.status == 200:
                    webbrowser.open_new_tab(origin)
                    return
        except OSError:
            time.sleep(0.2)


def wait_for_demo_stop(server, path, original):
    """The local launcher can request graceful shutdown without killing an unknown process."""
    while not server.should_exit:
        time.sleep(0.5)
        if path.exists() and path.read_bytes() != original:
            server.should_exit = True
            return


def main():
    parser = argparse.ArgumentParser(description="ShiftPin attendance server")
    parser.add_argument("command", choices=["serve", "init", "keygen", "backup", "stop-demo"])
    parser.add_argument("--mode", choices=["demo", "local", "production"], default="local")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--path", type=Path)
    parser.add_argument(
        "--open", action="store_true", help="Open the local app in a browser after starting."
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Invalid port")
    if args.command == "stop-demo":
        folder = Path(os.environ.get("SHIFTPIN_DATA", ROOT / "var")) / "demo"
        if folder.is_dir():
            (folder / f"stop-{args.port}").write_bytes(secrets.token_bytes(16))
        print("Requested local demo shutdown. Saved demo data is preserved.")
        return
    if args.command == "keygen":
        if not args.path:
            parser.error("Provide a private destination with --path.")
        new_key(args.path)
        print("Created a new key. Keep a separate backup.")
        return
    config = settings(args.mode, args.port)
    if args.command == "init":
        if args.mode == "demo":
            parser.error("The demo already has isolated example accounts.")
        db = Database(config)
        db.initialize()
        login = input("Manager ID: ").strip()
        name = clean_name(input("Manager name: "))
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,31}", login):
            raise SystemExit("Choose a 3 to 32 character login ID.")
        password = getpass("Manager password (at least 12 characters): ")
        if password != getpass("Repeat password: "):
            raise SystemExit("Passwords didn't match.")
        provision_manager(db, login, name, password)
        print("Manager created. Start the server and add a store.")
    elif args.command == "backup":
        import sqlite3

        if not args.path or args.path.exists():
            parser.error("Use --path to specify a new backup file.")
        db = Database(config)
        if not db.path.is_file():
            raise SystemExit("No installation found.")
        db.initialize()
        fd = os.open(args.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        target = sqlite3.connect(args.path)
        try:
            with db.connection() as source:
                source.backup(target)
            # Restoring a backup must never resurrect sessions or temporary invitations.
            target.execute("DELETE FROM sessions")
            target.execute("DELETE FROM enrollment_grants")
            target.execute("UPDATE people SET temp_until=1 WHERE temp_until IS NOT NULL")
            target.commit()
            if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise SystemExit("Backup integrity check failed.")
        finally:
            target.close()
        print("Database backup verified. Store the encryption key separately.")
    else:
        app = create_app(config)
        with app.state.db.connection() as c:
            if not c.execute("SELECT 1 FROM people WHERE role='manager'").fetchone():
                raise SystemExit(f"Run python manage.py init --mode {args.mode} first.")
        production = args.mode == "production"
        host = "0.0.0.0" if production and os.environ.get("SHIFTPIN_CONTAINER") == "1" else "127.0.0.1"
        print("ShiftPin", args.mode, config.origin, flush=True)
        if args.open and not production:
            threading.Thread(target=open_local, args=(config.origin,), daemon=True).start()
        runtime = uvicorn.Config(
            app,
            host=host,
            port=args.port,
            workers=1,
            access_log=False,
            server_header=False,
            proxy_headers=production,
            forwarded_allow_ips=os.getenv("SHIFTPIN_PROXY_IP", "127.0.0.1"),
            limit_concurrency=256,
            timeout_graceful_shutdown=5,
            ws="none",
        )
        server = uvicorn.Server(runtime)
        if args.mode == "demo":
            request = config.folder / f"stop-{args.port}"
            original = request.read_bytes() if request.exists() else b""
            threading.Thread(
                target=wait_for_demo_stop, args=(server, request, original), daemon=True
            ).start()
        server.run()


if __name__ == "__main__":
    try:
        main()
    except (Problem, ValueError) as err:
        raise SystemExit(str(err)) from err
