"""Full Flutter-to-HTTPS rehearsal with test doubles for phone trust, GPS and AWS.

Only ever starts a disposable process on loopback. No test handler, credentials,
trust override or dependency injection switch exists in the distributed app.
"""

import argparse
import base64
import json
import secrets
import shutil
import subprocess
from contextlib import contextmanager
from unittest.mock import patch
from urllib.parse import urlsplit

from shiftpin.models import ROOT
from shiftpin.providers import live_reference, require_integrity
from shiftpin.vision import Vision

from .browser import OWNER, local_server
from .media import encode, frames
from .test_managed import POLICY, STORE, FixtureProvider, aws
from .test_service import client


class Rehearsal(FixtureProvider):
    def __init__(self, vision, marker):
        self.marker = marker
        self.opens = 0
        self.photos = {
            n: base64.b64decode(encode(pixels))
            for n, pixels in frames(vision).items()
            if n in {0, 306, 309, 312}
        }

    def verify(self, token, digest, after):
        require_integrity(token == self.marker)

    def reference(self, session):
        # Enrollment, low liveness, different subject, check-in, check-out.
        photo = self.photos[[306, 309, 0, 309, 312][self.opens - 1]]
        result = aws(session, photo)
        if self.opens == 2:
            result["Confidence"] = 5
        return live_reference(POLICY, result, session)


@contextmanager
def reverse(adb, serial, port):
    if not serial.startswith("emulator-"):
        raise ValueError("Use a disposable Android emulator for this test.")
    base = [adb, "-s", serial, "reverse"]
    endpoint = f"tcp:{port}"
    subprocess.run([*base, "--no-rebind", endpoint, endpoint], check=True)
    try:
        yield
    finally:
        subprocess.run([*base, "--remove", endpoint], check=True)


def provision(app):
    cfg = app.state.db.config

    def post(who, action, **values):
        result = who.post("/api/" + action, json=values)
        result.raise_for_status()
        return result.json()

    with client(app, cfg) as manager, client(app, cfg) as worker:
        post(manager, "login", login="MGR-01", password=OWNER)
        store = post(manager, "stores", **STORE)
        invite = post(manager, "employees", login="EMP1", name="Test employee", store_id=store["id"])
        post(worker, "login", login="EMP1", password=invite["temporary"])
        password = secrets.token_urlsafe(19)
        post(worker, "password", current=invite["temporary"], password=password)
        post(worker, "logout")
        code = post(manager, "managed/approve/" + str(invite["id"]), confirmed=True, current=OWNER)
        return password, code["code"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("serial", help="Disposable Android emulator serial")
    args = parser.parse_args()
    flutter, adb = shutil.which("flutter"), shutil.which("adb")
    if not (flutter and adb):
        raise RuntimeError("Add Flutter and Android platform-tools to PATH.")
    vision = Vision(1)
    marker = secrets.token_urlsafe(32)
    rehearsal = Rehearsal(vision, marker)

    def test_key(proof, payload, signature):
        require_integrity(proof.key == signature == marker)
        return b"isolated-test-installation"

    with (
        patch("shiftpin.api.Policy.from_env", return_value=None),
        patch("shiftpin.managed.android_key", side_effect=test_key),
        local_server(vision, mode="production") as (origin, app),
        reverse(adb, args.serial, urlsplit(origin).port),
    ):
        app.state.mobile.cloud = rehearsal
        password, code = provision(app)
        directory = app.state.db.config.folder
        cert = base64.b64encode((directory / "server.pem").read_bytes()).decode()
        settings = directory / "local-test.json"
        settings.write_text(
            json.dumps(
                {
                    "SHIFTPIN_ORIGIN": origin,
                    "TEST_PUBLIC_CERT": cert,
                    "TEST_PHONE": marker,
                    "TEST_PASSWORD": password,
                    "TEST_CODE": code,
                }
            ),
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                flutter,
                "test",
                "integration_test/managed_test.dart",
                "-d",
                args.serial,
                "--no-pub",
                "--reporter",
                "expanded",
                f"--dart-define-from-file={settings}",
            ],
            cwd=ROOT / "client",
            timeout=480,
            check=False,
        )
        if result.returncode:
            with app.state.db.connection() as conn:
                print(
                    "Events for disposable test",
                    [r[0] for r in conn.execute("SELECT event FROM audit ORDER BY id")],
                )
            raise SystemExit(result.returncode)
        with app.state.db.connection() as conn:
            assert rehearsal.opens == 5
            assert conn.execute("SELECT enabled FROM people WHERE login='EMP1'").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM shifts").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM shifts WHERE ended IS NOT NULL").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM enrollment_grants").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM device_bindings").fetchone()[0] == 1
            events = [r[0] for r in conn.execute("SELECT event FROM audit ORDER BY id")]
            assert all(
                x in events
                for x in [
                    "blocked_outside",
                    "blocked_liveness",
                    "blocked_mismatch",
                    "checked_in",
                    "checked_out",
                ]
            )
        print("Verified repeat login, active account and one completed shift. No live provider calls.")


if __name__ == "__main__":
    main()
