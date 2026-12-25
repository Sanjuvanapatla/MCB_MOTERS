"""Local-only verification of policy, enrollment, mobile session and shift invariants."""

import base64
import hashlib
import json
import secrets
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import cbor2
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from OpenSSL import crypto

from shiftpin.accounts import provision_manager
from shiftpin.api import create_app
from shiftpin.attestation import apple_assertion, apple_key
from shiftpin.core import Config, Problem, now_ms
from shiftpin.managed import Reading, precise_location
from shiftpin.providers import CHALLENGE, Policy, live_reference, sha256url, url64, verify_verdict
from shiftpin.vision import Vision

from .apple_sample import CHECKSUM, SAMPLE
from .media import available, encode, frames
from .test_service import client, position

POLICY = Policy(
    "com.shiftpin.attendance",
    url64(bytes(32)),
    10,
    "us-east-1",
    "unused",
    95,
    0.55,
    "1234567890.com.example.myapp",
)
STORE = {"lat": 17.43065, "lon": 78.40852, "name": "Store", "address": "Office", "radius": 50}


def verdict(digest):
    return {
        "tokenPayloadExternal": {
            "requestDetails": {
                "requestPackageName": POLICY.package,
                "requestHash": digest,
                "timestampMillis": str(now_ms()),
            },
            "appIntegrity": {
                "appRecognitionVerdict": "PLAY_RECOGNIZED",
                "packageName": POLICY.package,
                "versionCode": "10",
                "certificateSha256Digest": [POLICY.certificate],
            },
            "deviceIntegrity": {
                "deviceRecognitionVerdict": ["MEETS_STRONG_INTEGRITY", "MEETS_DEVICE_INTEGRITY"]
            },
            "accountDetails": {"appLicensingVerdict": "LICENSED"},
            "environmentDetails": {
                "playProtectVerdict": "NO_ISSUES",
                "appAccessRiskVerdict": {"appsDetected": ["KNOWN_INSTALLED"]},
            },
        }
    }


def aws(session, photo):
    return {
        "Status": "SUCCEEDED",
        "SessionId": session,
        "Confidence": 99.9,
        "ReferenceImage": {"Bytes": photo},
        "Challenge": {"Type": CHALLENGE, "Version": "2.0.0"},
    }


def signing_key():
    return ec.generate_private_key(ec.SECP256R1())


def public(key):
    return key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def assertion(key, payload, count):
    auth = hashlib.sha256(POLICY.apple_app_id.encode()).digest() + b"\x00" + count.to_bytes(4, "big")
    signature = key.sign(auth + hashlib.sha256(payload).digest(), ec.ECDSA(hashes.SHA256()))
    return url64(cbor2.dumps({"authenticatorData": auth, "signature": signature}))


class Policies(unittest.TestCase):
    def test_bad_integrity_results(self):
        start = now_ms()
        verify_verdict(POLICY, verdict("binding"), "binding", start, now_ms())
        for section, field, value in [
            ("requestDetails", "requestHash", "other"),
            ("requestDetails", "requestPackageName", "another"),
            ("requestDetails", "timestampMillis", start - 30_000),
            ("requestDetails", "timestampMillis", start + 30_000),
            ("appIntegrity", "appRecognitionVerdict", "UNRECOGNIZED_VERSION"),
            ("appIntegrity", "packageName", "another"),
            ("appIntegrity", "certificateSha256Digest", ["other"]),
            ("appIntegrity", "versionCode", "9"),
            ("deviceIntegrity", "deviceRecognitionVerdict", ["MEETS_DEVICE_INTEGRITY"]),
            ("deviceIntegrity", "deviceRecognitionVerdict", ["MEETS_VIRTUAL_INTEGRITY"]),
            ("accountDetails", "appLicensingVerdict", "UNLICENSED"),
            ("environmentDetails", "playProtectVerdict", "UNEVALUATED"),
            ("environmentDetails", "locationSpoofingRiskVerdict", ["HIGH_RISK_DEVICE"]),
            ("environmentDetails", "appAccessRiskVerdict", {"appsDetected": ["KNOWN_CONTROLLING"]}),
            ("environmentDetails", "appAccessRiskVerdict", {"appsDetected": ["UNKNOWN_CAPTURING"]}),
            ("environmentDetails", "appAccessRiskVerdict", {"appsDetected": ["KNOWN_OVERLAYS"]}),
            ("testingDetails", "isTestingResponse", True),
        ]:
            result = verdict("binding")
            result["tokenPayloadExternal"].setdefault(section, {})[field] = value
            with self.subTest(field=field), self.assertRaises(Problem):
                verify_verdict(POLICY, result, "binding", start, now_ms())
        for bad in [{}, None, {"tokenPayloadExternal": {}}]:
            with self.assertRaises(Problem):
                verify_verdict(POLICY, bad, "binding", start, now_ms())

    def test_liveness_requires_successful_matching_session_and_reference(self):
        result = aws("assigned", b"image")
        self.assertEqual(live_reference(POLICY, result, "assigned"), b"image")
        for change in [
            {"Confidence": 94.999},
            {"Confidence": float("nan")},
            {"Confidence": 105},
            {"Status": "IN_PROGRESS"},
            {"Status": "FAILED"},
            {"Status": "EXPIRED"},
            {"SessionId": "different"},
            {"ReferenceImage": {}},
            {"ReferenceImage": {"Bytes": b""}},
            {"Challenge": {"Type": "FaceMovementChallenge"}},
        ]:
            with self.subTest(case=change), self.assertRaises(Problem):
                live_reference(POLICY, {**result, **change}, "assigned")

    def test_motion_uncertainty_and_freshness(self):
        now = now_ms()

        def fix(meters, age, accuracy=3, mock=False):
            return Reading(**position(meters, measured_at=now - age, accuracy=accuracy, mock=mock))

        for radius in (50, 100):
            store = {**STORE, "radius": radius}
            precise_location(store, [fix(6, 1300), fix(7, 300)], now - 3000, now)
            for pair in [
                [fix(5, 1300), fix(5, 1300)],
                [fix(4, 1200), fix(4, 300, mock=True)],
                [fix(6, 1500), fix(32, 300)],
                [fix(8, 20000), fix(8, 19000)],
                [fix(radius - 4, 1300), fix(radius - 4, 300)],
                [fix(9, 1200, 21), fix(8, 300, 21)],
                [fix(radius + 1, 1300), fix(4, 300)],
            ]:
                with self.assertRaises(Problem):
                    precise_location(store, pair, now - 3000, now)

    @unittest.skipUnless(SAMPLE.exists(), "Fetch public Apple sample with python -m tests.apple_sample")
    def test_official_apple_vector(self):
        blob = SAMPLE.read_bytes()
        self.assertEqual(hashlib.sha256(blob).hexdigest(), CHECKSUM)
        key = url64(base64.b64decode("zgSY9YSD+7TaDXssY6WlOPVS1K3Lmk+pFhlcSWE+ZV0="))

        # Apple signed this published fixture with the literal challenge as clientDataHash.
        # Its leaf was valid for three days. No clock override exists in production.
        def historical():
            store = real_store()
            store.set_time(datetime(2026, 4, 21, 12, tzinfo=UTC))
            return store

        real_store = crypto.X509Store
        with patch("OpenSSL.crypto.X509Store", side_effect=historical):
            args = (url64(blob), b"example_server_challenge", key, POLICY.apple_app_id)
            self.assertEqual(len(apple_key(*args)), 91)
            for n, value in enumerate(("invalid", b"other", "wrong", "other")):
                params = list(args)
                params[n] = value
                with self.assertRaises(Problem):
                    apple_key(*params)

    def test_apple_assertion_binding_and_counter(self):
        key = signing_key()
        signed = assertion(key, b"payload", 7)
        args = (signed, hashlib.sha256(b"payload").digest(), public(key), POLICY.apple_app_id, 6)
        self.assertEqual(apple_assertion(*args), 7)
        for i, other in enumerate(("malformed", b"unrelated", public(signing_key()), "elsewhere", 7)):
            p = list(args)
            p[i] = other
            with self.assertRaises(Problem):
                apple_assertion(*p)


class FixtureProvider:
    policy = POLICY
    opens = 0
    score = 99

    def verify(self, token, digest, after):
        verify_verdict(POLICY, verdict(token), digest, after, now_ms())

    def open(self):
        self.opens += 1
        return {"session": secrets.token_urlsafe(24), "region": self.policy.region}

    def reference(self, session):
        response = aws(session, self.photo)
        response["Confidence"] = self.score
        return live_reference(POLICY, response, session)


@unittest.skipUnless(available(), "Fetch public samples with python -m tests.media")
class Mobile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vision = Vision(1)
        cls.sample = {
            n: base64.b64decode(encode(p))
            for n, p in frames(cls.vision).items()
            if n in {0, 306, 309, 312, 315}
        }

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.key = signing_key()
        cfg = Config(Path(tmp.name), secrets.token_bytes(32), "production", "https://example.test")
        with patch("shiftpin.api.Policy.from_env", return_value=None):
            self.app = create_app(cfg, vision=self.vision)
        self.cloud = FixtureProvider()
        self.cloud.photo = self.sample[306]
        self.app.state.mobile.cloud = self.cloud
        self.admin = client(self.app, cfg)
        self.staff = client(self.app, cfg)
        self.addCleanup(self.admin.close)
        self.addCleanup(self.staff.close)
        self.password = secrets.token_urlsafe(18)
        provision_manager(self.app.state.db, "BOSS", "Manager", self.password)
        self.send(self.admin, "login", {"login": "BOSS", "password": self.password})
        store = self.send(self.admin, "stores", STORE)
        invitation = self.send(
            self.admin, "employees", {"name": "First Employee", "login": "C001", "store_id": store["id"]}
        )
        self.uid = invitation["id"]
        self.send(self.staff, "login", {"login": "C001", "password": invitation["temporary"]})
        self.send(
            self.staff,
            "password",
            {"current": invitation["temporary"], "password": secrets.token_urlsafe(16)},
        )
        self.path = f"managed/approve/{self.uid}"
        self.code = self.send(self.admin, self.path, {"current": self.password, "confirmed": True})[
            "code"
        ]

    def send(self, who, path, data, status=200):
        response = who.post("/api/" + path, json=data)
        self.assertEqual(response.status_code, status, (path, response.text[:200]))
        return response.json()

    def intent(self, action="enroll", status=200):
        return self.send(
            self.staff,
            "managed/intent",
            {"action": action, "code": self.code if action == "enroll" else "", "consent": True},
            status,
        )

    def signed(self, step, **updates):
        # Independent synthetic sensor timestamps, spaced within the allowed interval.
        origin = step["after"]
        request = {
            "domain": "shiftpin.attendance.v1",
            "platform": "android",
            "phase": step["phase"],
            "nonce": step["nonce"],
            "action": step["action"],
            "key": url64(public(self.key)),
            "debugged": False,
            "policy_restricted": True,
            "physical_device": True,
            "readings": [position(7, mock=False, measured_at=origin + i) for i in (1, 550)],
        }
        request.update(updates)
        raw = json.dumps(request, separators=(",", ":")).encode()
        return {
            "token": step["token"],
            "payload": raw.decode(),
            "signature": url64(self.key.sign(raw, ec.ECDSA(hashes.SHA256()))),
            "integrity": sha256url(raw),
        }

    def perform(self, action, sample, status=200):
        self.cloud.photo = self.sample[sample]
        start = self.intent(action)
        result = self.send(self.staff, "managed/open", self.signed(start))
        request = {"token": result["token"]}
        finish = self.send(self.staff, "managed/result", request, status)
        if status == 200:
            signed = self.signed(finish)
            response = self.send(self.staff, "managed/finish", signed)
            self.send(self.staff, "managed/finish", signed, 409)
            self.assertEqual(response["action"], action)
        return finish

    def test_face_device_live_checks_and_complete_shift(self):
        self.perform("enroll", 306)
        first_key = self.key
        self.key = signing_key()
        self.send(self.staff, "managed/open", self.signed(self.intent("in")), 403)
        self.key = first_key
        self.perform("in", 0, 403)
        self.cloud.score = 15
        self.perform("in", 309, 403)
        self.cloud.score = 99
        self.perform("in", 309)
        self.perform("out", 312)
        state = self.staff.get("/api/state").json()
        self.assertEqual(len(state["shifts"]), 1)
        self.assertIsNotNone(state["shifts"][0]["ended"])
        self.assertNotIn("key_hash", str(state))
        self.assertEqual(self.admin.get("/api/state").json()["events"][0]["event"], "checked_out")
        self.send(
            self.admin, f"employees/{self.uid}", {"current": self.password, "operation": "reset_face"}
        )
        with self.app.state.db.connection() as c:
            for table in ("device_bindings", "enrollment_grants"):
                self.assertEqual(c.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)

    def test_policy_wrong_signature_and_outside_never_create_liveness_session(self):
        for changes in [{"policy_restricted": False}, {"debugged": True}, {"physical_device": False}]:
            self.send(self.staff, "managed/open", self.signed(self.intent(), **changes), 403)
        start = self.intent()
        signed = self.signed(start)
        signed["signature"] = url64(bytes(72))
        self.send(self.staff, "managed/open", signed, 403)
        start = self.intent()
        other = self.signed(start)
        values = json.loads(other["payload"])
        values["readings"][0]["lat"] += 0.003
        self.send(self.staff, "managed/open", self.signed(start, readings=values["readings"]), 403)
        self.assertEqual(self.cloud.opens, 0)

    def test_device_restriction_lost_after_face_match_cannot_record_attendance(self):
        self.perform("enroll", 306)
        for flags in (
            {"policy_restricted": False},
            {"policy_restricted": None},
            {"debugged": True},
            {"debugged": None},
        ):
            with self.subTest(flags=flags):
                start = self.intent("in")
                session = self.send(self.staff, "managed/open", self.signed(start))
                finish = self.send(self.staff, "managed/result", {"token": session["token"]})
                self.send(self.staff, "managed/finish", self.signed(finish, **flags), 403)
                state = self.staff.get("/api/state").json()
                self.assertEqual(state["next"], "in")
                self.assertEqual(state["shifts"], [])

    def test_approval_required_and_wrong_browser_path_disabled(self):
        self.send(self.admin, self.path, {"confirmed": False, "current": self.password}, 400)
        self.send(
            self.staff, "challenges", {"action": "enroll", "consent": True, "position": position()}, 403
        )
        self.send(self.admin, "stores/1", {**STORE, "name": "Update"}, 403)
        self.send(self.admin, "stores/1", {**STORE, "name": "Update", "current": self.password})
        self.code = "invalid"
        self.intent(status=403)
        self.app.state.mobile.cloud = None
        self.intent(status=503)

    def test_cancel_store_change_and_late_failure_do_not_enroll(self):
        request = self.signed(self.intent())
        self.send(self.staff, "managed/open", request)
        self.send(self.staff, "cancel", {"token": request["token"]})
        self.send(self.staff, "managed/result", {"token": request["token"]}, 409)
        step = self.intent()
        self.send(self.staff, "managed/open", self.signed(step))
        finish = self.send(self.staff, "managed/result", {"token": step["token"]})
        signed = self.signed(finish)
        signed["integrity"] = "invalid"
        self.send(self.staff, "managed/finish", signed, 403)
        ready = self.intent()
        self.send(self.admin, "stores/1", {**STORE, "current": self.password})
        self.send(self.staff, "managed/open", self.signed(ready), 409)
        self.assertEqual(self.staff.get("/api/state").json()["next"], "enroll")

    def test_ios_enroll_checkin_checkout_and_monotonic_counters(self):
        # Only the device certificate issuance is replaced. Validation of
        # Apple's public certificate sample is covered in its own test.
        key_id = sha256url(
            self.key.public_key().public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
            )
        )

        def signed(step, count):
            data = self.signed(step, platform="ios", key=key_id)
            proof = json.loads(data["payload"])
            proof.pop("debugged")
            proof.pop("policy_restricted")
            raw = json.dumps(proof, separators=(",", ":"), sort_keys=True).encode()
            data.update(
                payload=raw.decode(),
                signature=assertion(self.key, raw, count),
                integrity="certificate" if count == 1 else "",
            )
            return data

        with patch("shiftpin.managed.apple_key", return_value=public(self.key)) as verifier:
            for count, action, photo in [(1, "enroll", 306), (3, "in", 309), (5, "out", 312)]:
                self.cloud.photo = self.sample[photo]
                start = self.intent(action)
                self.assertEqual(start["account"], self.uid)
                if count == 3:
                    self.send(self.staff, "managed/open", signed(start, count - 1), 403)
                    start = self.intent(action)
                current = signed(start, count)
                result = self.send(self.staff, "managed/open", current)
                if count == 1:
                    verifier.assert_called_once_with(
                        "certificate",
                        hashlib.sha256(current["payload"].encode()).digest(),
                        key_id,
                        POLICY.apple_app_id,
                    )
                finish = self.send(self.staff, "managed/result", {"token": result["token"]})
                response = self.send(self.staff, "managed/finish", signed(finish, count + 1))
                self.assertEqual(response["action"], action)
            self.assertEqual(verifier.call_count, 1)
        with self.app.state.db.connection() as db:
            self.assertEqual(
                db.execute("SELECT counter FROM device_bindings WHERE person=?", (self.uid,)).fetchone()[
                    0
                ],
                6,
            )
        self.assertIsNotNone(self.staff.get("/api/state").json()["shifts"][0]["ended"])

    def test_outside_at_finish_late_cancel_and_reuse_are_blocked(self):
        start = self.intent()
        self.send(self.staff, "managed/open", self.signed(start))
        finish = self.send(self.staff, "managed/result", {"token": start["token"]})
        readings = json.loads(self.signed(finish)["payload"])["readings"]
        readings[-1]["lat"] += 0.002
        blocked = self.send(self.staff, "managed/finish", self.signed(finish, readings=readings), 403)
        self.assertEqual(blocked["code"], "outside")
        self.send(self.staff, "managed/finish", self.signed(finish), 409)
        self.assertEqual(self.staff.get("/api/state").json()["next"], "enroll")
        self.perform("enroll", 306)
        start = self.intent("in")
        self.send(self.staff, "managed/open", self.signed(start))
        finish = self.send(self.staff, "managed/result", {"token": start["token"]})
        replay = self.send(self.staff, "managed/finish", self.signed(finish), 409)
        self.assertEqual(replay["code"], "replayed")
        self.assertEqual(self.staff.get("/api/state").json()["shifts"], [])

    def test_old_or_unapproved_device_challenges_never_start_a_stream(self):
        first = self.intent()
        second = self.intent()
        self.send(self.staff, "managed/open", self.signed(first), 409)
        self.send(self.admin, "managed/open", self.signed(second), 409)
        self.send(self.staff, "managed/open", self.signed(second, nonce=first["nonce"]), 403)
        final = self.intent()
        self.send(self.admin, self.path, {"current": self.password, "confirmed": True})
        self.send(self.staff, "managed/open", self.signed(final), 409)
        self.assertEqual(self.cloud.opens, 0)
