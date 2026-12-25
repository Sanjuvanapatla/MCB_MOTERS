"""Role, storage, geofence, replay, attendance, and account lifecycle tests."""

import secrets
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import numpy as np
from fastapi.testclient import TestClient

from shiftpin.accounts import provision_manager
from shiftpin.api import create_app
from shiftpin.core import Config, Position, Problem, check_location, distance_m, now_ms
from shiftpin.database import Database
from shiftpin.vision import Hint, Sample


class MeasurementFixture:
    """Isolate orchestration from image recognition. No test route in the app."""

    def __init__(self):
        self.calls = 0

    def measure(self, encoded):
        self.calls += 1
        tag, pose, *_ = encoded.split("/")
        if pose == "dark":
            raise Hint("Find brighter light.")
        vector = np.zeros(128, dtype="<f4")
        vector[0 if tag == "account" else 1] = 1
        yaw = {"front": 0.015, "left": 0.28, "right": -0.28}[pose]
        return Sample(vector, yaw, sha256(encoded.encode()).digest())


def image(pose="front", who="account"):
    return f"{who}/{pose}/{secrets.token_hex(32)}"


def position(meters=0, **extra):
    return {
        "lat": 17.43065 + meters / 111195.08,
        "lon": 78.40852,
        "accuracy": 3.0,
        "measured_at": now_ms(),
        **extra,
    }


def client(app, config):
    return TestClient(
        app,
        base_url=config.origin,
        headers={"Origin": config.origin, "X-ShiftPin": "1"},
        client=("127.0.0.1", 12345),
    )


class Geofence(unittest.TestCase):
    def test_boundary_and_dateline(self):
        self.assertAlmostEqual(distance_m(0, 179.9999, 0, -179.9999), 22.24, places=2)
        for radius in (50, 100):
            store = {"lat": 17.43065, "lon": 78.40852, "radius": radius}
            near = check_location(store, Position(**position(radius - 4)), now_ms())
            self.assertAlmostEqual(near["distance"], radius - 4, 1)
            for point, code in [
                (position(radius + 0.01), "outside"),
                (position(radius - 1), "uncertain"),
                (position(0, accuracy=40), "uncertain"),
                (position(measured_at=now_ms() - 16000), "stale"),
                (position(measured_at=now_ms() + 7000), "stale"),
            ]:
                with self.assertRaises(Problem) as raised:
                    check_location(store, Position(**point), now_ms())
                self.assertEqual(raised.exception.code, code)

    def test_production_requires_https_key_and_exact_origin(self):
        for origin in ["http://demo.test", "https://demo.test/sub", "https://user:pass@demo.test"]:
            with self.assertRaises(ValueError):
                Config(Path("."), secrets.token_bytes(32), "production", origin)
        with self.assertRaises(ValueError):
            Config(Path("."), b"short", "production", "https://demo.test")


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Config(Path(tmp.name), secrets.token_bytes(32), "demo", "http://127.0.0.1:8765")
        self.engine = MeasurementFixture()
        self.app = create_app(self.config, vision=self.engine)
        self.db = self.app.state.db
        self.captures = self.app.state.captures
        self.manager = client(self.app, self.config)
        self.employee = client(self.app, self.config)
        self.addCleanup(self.manager.close)
        self.addCleanup(self.employee.close)
        self.assertEqual(self.manager.post("/api/demo", json={"role": "manager"}).status_code, 200)
        self.assertEqual(self.employee.post("/api/demo", json={"role": "employee"}).status_code, 200)
        self.clock = 1000.0
        mock = patch("shiftpin.capture.monotonic", side_effect=lambda: self.clock)
        mock.start()
        self.addCleanup(mock.stop)

    def start(self, action="enroll", pos=None, consent=True, status=200):
        resp = self.employee.post(
            "/api/challenges", json={"action": action, "position": pos or position(), "consent": consent}
        )
        self.assertEqual(resp.status_code, status, resp.text)
        return resp.json()

    def send(self, token, picture=None, pos=None, status=200):
        self.clock += 1
        resp = self.employee.post(
            "/api/frame",
            json={"token": token, "image": picture or image(), "position": pos or position()},
        )
        self.assertEqual(resp.status_code, status, resp.text)
        return resp.json()

    def complete(self, action):
        token = self.start(action)["token"]
        first = self.send(token)
        self.assertEqual(first["stage"], "turn")
        self.assertEqual(self.send(token, image(first["direction"]))["stage"], "return")
        done = self.send(token)
        self.assertEqual(done["action"], action)
        self.assertTrue(done["complete"])
        self.assertEqual(self.send(token, status=409)["code"], "expired")

    def state(self):
        return self.employee.get("/api/state").json()

    def test_location_blocks_start_and_movement(self):
        for pos, code in [
            (position(120), 403),
            (position(99), 409),
            (position(accuracy=5000), 409),
            (position(measured_at=1), 409),
            (position(lat=100), 422),
            (position(accuracy=0), 422),
            (position(lat="17.4"), 422),
            (position(lon=False), 422),
            (position(extra_field=True), 422),
        ]:
            self.start(pos=pos, status=code)
        token = self.start()["token"]
        self.assertEqual(self.send(token, pos=position(130), status=403)["code"], "outside")
        self.send(token, status=409)
        self.assertEqual(self.engine.calls, 0)
        self.assertEqual(self.state()["next"], "enroll")

    def test_full_shift_wrong_face_replay_and_report(self):
        self.start(consent=False, status=400)
        self.start("in", status=409)
        self.complete("enroll")
        self.assertEqual(self.state()["next"], "in")
        self.assertFalse(self.state()["shifts"])
        self.start("enroll", status=409)
        bad = self.start("in")["token"]
        self.assertEqual(self.send(bad, image(who="other"), status=403)["code"], "mismatch")
        self.assertFalse(self.state()["shifts"])
        token = self.start("in")["token"]
        first = image()
        turn = self.send(token, first)["direction"]
        self.send(token, image(turn))
        self.assertEqual(self.send(token, pos=position(130), status=403)["code"], "outside")
        self.assertFalse(self.state()["shifts"])
        token = self.start("in")["token"]
        turn = self.send(token, first)["direction"]
        self.send(token, image(turn))
        self.send(token)
        self.assertEqual(self.state()["next"], "out")
        self.start("in", status=409)
        duplicate = self.start("out")["token"]
        self.assertEqual(self.send(duplicate, first, status=409)["code"], "replayed")
        self.complete("out")
        shifts = self.state()["shifts"]
        self.assertEqual(len(shifts), 1)
        self.assertGreaterEqual(shifts[0]["ended"], shifts[0]["started"])
        self.assertEqual(self.state()["next"], "in")
        day = datetime.fromtimestamp(shifts[0]["started"] / 1000, ZoneInfo(self.config.timezone)).date()
        self.assertEqual(self.employee.get(f"/api/report?day={day}").status_code, 403)
        reports = self.manager.get(f"/api/report?day={day}").json()
        self.assertEqual(reports["shifts"][0]["login"], "EMP-101")
        export = self.manager.get(f"/api/report?day={day}&download=true")
        self.assertIn("EMP-101", export.text)
        self.assertIn("text/csv", export.headers["content-type"])
        self.assertNotIn("face", export.text)
        self.assertNotIn("team", self.state())
        manager = self.manager.get("/api/state")
        self.assertNotIn('"password"', manager.text)
        self.assertNotIn('"face"', manager.text)
        self.assertEqual(
            [e["event"] for e in manager.json()["events"]],
            ["checked_out", "checked_in", "enrolled_consent_v1"],
        )

    def test_cancel_expiration_wrong_direction_and_photo(self):
        token = self.start()["token"]
        initial = self.send(token, image("dark"))
        self.assertIn("brighter", initial["hint"])
        self.assertEqual(self.send(token, image("left"))["stage"], "center")
        photo = image()
        response = self.send(token, photo)
        other = "left" if response["direction"] == "right" else "right"
        self.assertEqual(self.send(token, image(other))["stage"], "turn")
        self.assertEqual(self.send(token, status=200)["stage"], "turn")
        self.assertEqual(self.send(token, photo, status=409)["code"], "replayed")
        self.assertFalse(self.state()["user"]["enrolled_at"])
        token = self.start()["token"]
        self.employee.post("/api/cancel", json={"token": token})
        self.send(token, status=409)
        token = self.start()["token"]
        self.clock += 95
        self.captures.purge()
        self.send(token, status=409)
        self.assertFalse(self.captures._pool)

    def test_substitution_during_enrollment(self):
        token = self.start()["token"]
        result = self.send(token)
        self.send(token, image(result["direction"], "other"), status=403)
        token = self.start()["token"]
        result = self.send(token)
        self.send(token, image(result["direction"]))
        self.assertEqual(self.send(token, image(who="other"), status=403)["code"], "mismatch")
        self.assertEqual(self.state()["next"], "enroll")

    def test_fresh_location_is_required_after_head_turn(self):
        t = self.start()["token"]
        pose = self.send(t)["direction"]
        prior = position(measured_at=now_ms() - 4000)
        self.send(t, image(pose), pos=prior)
        stale = self.send(t, pos=prior)
        self.assertTrue(stale["refresh_location"])
        self.assertIsNone(self.state()["user"]["enrolled_at"])
        self.assertTrue(self.send(t)["complete"])

    def test_competing_captures_replace_only_the_same_employee(self):
        first = self.start()["token"]
        second = self.start()["token"]
        self.send(first, status=409)
        self.assertEqual(self.send(second)["stage"], "turn")
        self.assertFalse(self.state()["shifts"])

    def test_double_post_can_only_create_one_shift(self):
        self.complete("enroll")
        token = self.start("in")["token"]
        turn = self.send(token)["direction"]
        self.send(token, image(turn))
        self.clock += 1

        def post_frame(_):
            with_client = client(self.app, self.config)
            with_client.cookies.update(self.employee.cookies)
            try:
                return with_client.post(
                    "/api/frame", json={"token": token, "image": image(), "position": position()}
                ).status_code
            finally:
                with_client.close()

        with ThreadPoolExecutor(3) as pool:
            statuses = list(pool.map(post_frame, range(3)))
        self.assertEqual(sorted(statuses), [200, 409, 409])
        self.assertEqual(len(self.state()["shifts"]), 1)

    def test_store_change_and_session_binding(self):
        token = self.start()["token"]
        self.assertEqual(
            self.manager.post(
                "/api/frame", json={"token": token, "position": position(), "image": image()}
            ).status_code,
            409,
        )
        self.send(token)
        payload = {
            "name": "New shop",
            "address": "Hyderabad",
            "lat": 17.43065,
            "lon": 78.40852,
            "radius": 50,
        }
        self.assertEqual(self.employee.post("/api/stores/1", json=payload).status_code, 403)
        self.assertEqual(
            self.manager.post("/api/stores/1", json={**payload, "radius": 250}).status_code, 422
        )
        self.assertEqual(self.manager.post("/api/stores/1", json=payload).status_code, 200)
        self.assertEqual(self.send(token, status=409)["code"], "changed")
        self.start(pos=position(52), status=403)
        self.assertEqual(self.state()["store"]["radius"], 50)

    def test_privacy_key_check_and_revocation(self):
        self.complete("enroll")
        with self.db.connection() as c:
            encrypted = c.execute("SELECT face FROM people WHERE id=1").fetchone()[0]
            self.assertEqual(len(encrypted), 540)
            self.assertNotEqual(encrypted[:512], self.db.unseal(1, encrypted))
            self.assertEqual(len(self.db.unseal(1, encrypted)), 512)
            with self.assertRaises(Problem):
                self.db.unseal(2, encrypted)
            self.assertEqual(c.execute("SELECT count(*) FROM seen_frames").fetchone()[0], 3)
            self.assertNotIn("lat", [r["name"] for r in c.execute("PRAGMA table_info(shifts)")])
        wrong = Config(self.config.folder, secrets.token_bytes(32), "demo", self.config.origin)
        with self.assertRaises(RuntimeError):
            Database(wrong).initialize()
        self.assertEqual(
            self.employee.post("/api/employees/1", json={"operation": "reset_face"}).status_code, 403
        )
        self.assertEqual(
            self.manager.post("/api/employees/1", json={"operation": "reset_face"}).status_code, 200
        )
        self.assertIsNone(self.state()["user"])
        with self.db.connection() as c:
            self.assertIsNone(c.execute("SELECT face FROM people WHERE id=1").fetchone()[0])
            self.assertEqual(c.execute("SELECT count(*) FROM seen_frames").fetchone()[0], 0)

    def test_bad_requests_and_boundary(self):
        self.assertEqual(
            self.employee.post(
                "/api/logout", json={}, headers={"Origin": "https://other.test"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.employee.post("/api/logout", json={}, headers={"X-ShiftPin": ""}).status_code, 403
        )
        self.assertEqual(
            self.employee.get("/api/state", headers={"Host": "elsewhere.example"}).status_code, 400
        )
        self.assertEqual(
            self.employee.post("/api/login", json={"password": "a" * 9000}).status_code, 413
        )
        bad = self.employee.post("/api/login", json={"password": "SECRET_NOT_ECHOED"})
        self.assertEqual(bad.status_code, 422)
        self.assertNotIn("SECRET_NOT_ECHOED", bad.text)
        self.assertEqual(self.employee.get("/api/state").headers["cache-control"], "no-store")
        self.assertEqual(self.employee.get("/static/../shiftpin/schema.sql").status_code, 404)
        for _ in range(18):
            self.start()
        self.start(status=429)

    def test_session_logout_invalidates_challenge(self):
        token = self.start()["token"]
        self.employee.post("/api/logout", json={})
        self.assertIsNone(self.state()["user"])
        self.send(token, status=409)
        self.start(status=401)

    def test_store_transfer_requires_no_open_shift(self):
        new = self.manager.post(
            "/api/stores",
            json={
                "name": "Second location",
                "address": "Hyderabad",
                "lat": 17.43,
                "lon": 78.41,
                "radius": 50,
            },
        ).json()
        change = {"operation": "transfer", "store_id": new["id"]}
        self.complete("enroll")
        self.complete("in")
        self.assertEqual(self.manager.post("/api/employees/1", json=change).status_code, 409)
        self.complete("out")
        self.assertEqual(self.manager.post("/api/employees/1", json=change).status_code, 200)
        self.assertIsNone(self.state()["user"])
        self.employee.post("/api/demo", json={"role": "employee"})
        self.assertEqual(self.state()["store"]["name"], "Second location")
        self.assertEqual(self.state()["shifts"][0]["store_name"], "Jubilee Hills")
        self.start("in", status=403)


class RealAccounts(unittest.TestCase):
    def test_laptop_simulator_is_isolated(self):
        for mode in ("production", "local", "demo"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                origin = "https://sample.test" if mode == "production" else "http://127.0.0.1:8770"
                cfg = Config(Path(tmp), secrets.token_bytes(32), mode, origin)
                if mode != "demo":
                    with self.assertRaises(ValueError):
                        create_app(cfg, vision=MeasurementFixture(), practice_end=lambda: None)
                app = create_app(cfg, vision=MeasurementFixture())
                with client(app, cfg) as browser:
                    for path in ("/laptop-status", "/static/laptop.js", "/static/laptop.css"):
                        self.assertEqual(browser.get(path).status_code, 404)
                    self.assertEqual(browser.post("/api/laptop/end", json={}).status_code, 404)
                    self.assertFalse(browser.get("/api/state").json()["laptop"])
                    if mode == "production":
                        self.assertNotIn("Inside · 8 m", browser.get("/main.dart.js").text)

    def test_private_deployment(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(Path(tmp), secrets.token_bytes(32), "production", "https://example.test")
            app = create_app(cfg, vision=MeasurementFixture())
            db = app.state.db
            password = secrets.token_urlsafe(20)
            provision_manager(db, "OWNER", "Test manager", password)
            mgr = client(app, cfg)
            emp = client(app, cfg)
            try:
                self.assertEqual(emp.post("/api/demo", json={"role": "manager"}).status_code, 404)
                self.assertIsNone(emp.get("/api/state").json()["user"])
                login = mgr.post("/api/login", json={"login": "owner", "password": password})
                self.assertEqual(login.status_code, 200, login.text)
                for val in ["__Host-shiftpin", "HttpOnly", "Secure", "SameSite=strict"]:
                    self.assertIn(val, login.headers["set-cookie"])
                s = mgr.post(
                    "/api/stores",
                    json={
                        "name": "Outlet",
                        "address": "Area A",
                        "lat": 17.4,
                        "lon": 78.1,
                        "radius": 100,
                    },
                )
                self.assertEqual(s.status_code, 200, s.text)
                body = {"login": "staff1", "name": "Test employee", "store_id": s.json()["id"]}
                invite = mgr.post("/api/employees", json=body).json()
                self.assertEqual(mgr.post("/api/employees", json=body).status_code, 409)
                self.assertNotIn(invite["temporary"], mgr.get("/api/state").text)
                original = {"login": "staff1", "password": invite["temporary"]}
                self.assertEqual(emp.post("/api/login", json=original).status_code, 200)
                self.assertTrue(emp.get("/api/state").json()["change_password"])
                first = emp.post(
                    "/api/challenges", json={"action": "enroll", "consent": True, "position": position()}
                )
                self.assertEqual(first.json()["code"], "change_password")
                new = secrets.token_urlsafe(20)
                self.assertEqual(
                    emp.post(
                        "/api/password", json={"current": invite["temporary"], "password": new}
                    ).status_code,
                    200,
                )
                self.assertEqual(emp.get("/api/state").json()["next"], "enroll")
                self.assertEqual(emp.post("/api/login", json=original).status_code, 401)
                url = "/api/employees/" + str(invite["id"])
                self.assertEqual(
                    mgr.post(url, json={"operation": "disable", "current": "wrong"}).status_code, 403
                )
                self.assertEqual(
                    mgr.post(url, json={"operation": "disable", "current": password}).status_code, 200
                )
                self.assertIsNone(emp.get("/api/state").json()["user"])
                self.assertEqual(
                    emp.post("/api/login", json={"login": "staff1", "password": new}).status_code, 401
                )
                restored = mgr.post(url, json={"operation": "restore", "current": password}).json()
                self.assertIn("temporary", restored)
                with db.connection(write=True) as c:
                    c.execute("UPDATE people SET temp_until=1 WHERE role='employee'")
                self.assertEqual(
                    emp.post(
                        "/api/login", json={"login": "staff1", "password": restored["temporary"]}
                    ).status_code,
                    401,
                )
            finally:
                emp.close()
                mgr.close()
