"""Production attendance. Each transition consumes a short-lived, session-bound challenge."""

import hashlib
import hmac
import secrets
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic
from typing import Literal

import numpy as np
from pydantic import Field, ValidationError

from .attestation import android_key, apple_assertion, apple_key
from .capture import expired, record_verified, validate
from .core import Data, Position, Problem, check_location, distance_m, now_ms
from .database import actor_for, audit, next_action
from .providers import require_integrity, sha256url, unavailable
from .vision import similar

Action = Literal["enroll", "in", "out"]


class Approval(Data):
    current: str = Field(min_length=1, max_length=128)
    confirmed: bool


class Intent(Data):
    action: Action
    consent: bool
    code: str = Field(default="", max_length=8)


class Signed(Data):
    token: str = Field(min_length=40, max_length=60)
    payload: str = Field(min_length=80, max_length=2800)
    signature: str = Field(min_length=32, max_length=1800)
    integrity: str = Field(max_length=25000)


class Reading(Position):
    mock: bool


class Evidence(Data):
    domain: Literal["shiftpin.attendance.v1"]
    nonce: str = Field(pattern=r"^[a-zA-Z0-9_-]{43}$")
    phase: Literal["start", "finish"]
    action: Action
    platform: Literal["android", "ios"]
    key: str = Field(pattern=r"^[a-zA-Z0-9_-]{40,180}$")
    debugged: bool | None = None
    policy_restricted: bool | None = None
    physical_device: bool
    readings: list[Reading] = Field(min_length=2, max_length=2)


def precise_location(store, readings, after, now):
    """Require two recent samples, including the uncertainty margins, inside the radius."""
    first, last = readings
    if any(p.mock for p in readings):
        raise Problem("location_source", "Use the assigned phone's location sensor.", 403)
    if (
        first.measured_at <= after
        or not 500 <= last.measured_at - first.measured_at <= 6000
        or not -1500 <= now - last.measured_at <= 10000
    ):
        raise Problem("stale", "Wait for two fresh locations. Check automatic date and time.", 409)
    for p in readings:
        details = check_location(store, p, now)
        distance = distance_m(store["lat"], store["lon"], p.lat, p.lon)
        if p.accuracy > 20 or distance + 2 * p.accuracy > store["radius"]:
            raise Problem(
                "uncertain", "Move closer to the store and wait for a more precise location.", 409
            )
    if distance_m(first.lat, first.lon, last.lat, last.lon) > max(12, first.accuracy + last.accuracy):
        raise Problem(
            "unstable", "Location changed quickly. Stand still at your store and try again.", 409
        )
    return details


@dataclass
class Attempt:
    sid: str
    uid: int
    action: str
    revision: tuple
    permit: bytes
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    nonce: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    lock: Lock = field(default_factory=Lock)
    phase: str = "start"
    after: int = field(default_factory=now_ms)
    expires: float = field(default_factory=lambda: monotonic() + 40)
    platform: str = ""
    key_id: str = ""
    public: bytes = b""
    counter: int = 0
    session: str = ""
    vector: np.ndarray | None = None
    accepted: list = field(default_factory=list)

    def advance(self, phase, duration):
        self.phase = phase
        self.nonce = secrets.token_urlsafe(32)
        self.after = now_ms()
        self.expires = monotonic() + duration
        return self.challenge()

    def challenge(self):
        return {
            "token": self.token,
            "account": self.uid,
            "nonce": self.nonce,
            "after": self.after,
            "phase": self.phase,
            "action": self.action,
            "ttl": max(0, int(self.expires - monotonic())),
        }


class Managed:
    def __init__(self, db, vision, cloud):
        self.db = db
        self.vision = vision
        self.cloud = cloud
        self.guard = Lock()
        self.pool = {}

    def purge(self):
        with self.guard:
            for key, row in list(self.pool.items()):
                if row.expires <= monotonic():
                    del self.pool[key]

    def cancel(self, sid, token=None):
        with self.guard:
            for key, row in list(self.pool.items()):
                if row.sid == sid and (not token or token == key):
                    del self.pool[key]

    def invalidate(self, uid):
        with self.guard:
            for key, row in list(self.pool.items()):
                if row.uid == uid:
                    del self.pool[key]

    def digest(self, uid, code):
        return hmac.digest(self.db.mac_key, f"enrollment/{uid}/{code}".encode(), "sha256")

    def approve(self, sid, uid, data, accounts):
        if not data.confirmed:
            raise Problem("approval", "Confirm the employee's identity in person first.", 400)
        accounts.manager_auth(sid, data.current)
        code = f"{secrets.randbelow(100_000_000):08d}"
        until = now_ms() + 300_000
        with self.db.connection(write=True) as c:
            manager = actor_for(c, sid, "manager")
            person = c.execute(
                "SELECT * FROM people WHERE role='employee' AND id=? AND enabled=1", (uid,)
            ).fetchone()
            if not person or person["face"] is not None or person["temp_until"] is not None:
                raise Problem(
                    "unavailable",
                    "The employee must set a private password and be awaiting enrollment.",
                    409,
                )
            c.execute(
                "INSERT OR REPLACE INTO enrollment_grants VALUES(?,?,?,?,?)",
                (uid, manager["id"], self.digest(uid, code), person["revision"], until),
            )
            audit(c, manager["id"], "enrollment_approved", uid, person["store_id"])
        self.invalidate(uid)
        return {"code": code, "expires": until}

    @staticmethod
    def _approval(c, user, digest):
        grant = c.execute(
            """SELECT * FROM enrollment_grants WHERE person=? AND expires>? AND revision=?""",
            (user["id"], now_ms(), user["revision"]),
        ).fetchone()
        if not grant or not hmac.compare_digest(grant["digest"], digest):
            raise Problem("approval", "Ask your manager for a valid in-person enrollment code.", 403)

    def intent(self, sid, request):
        with self.db.connection() as c:
            user, _, revision = validate(c, sid)
            uid = user["id"]
            if next_action(c, user) != request.action:
                raise Problem("action", "Refresh your attendance before starting.", 409)
        if not self.cloud:
            raise unavailable()
        if not request.consent:
            raise Problem("consent", "Confirm the camera and location notice before continuing.", 400)
        self.db.limit(f"verified/{uid}", 10, 300)
        digest = b""
        if request.action == "enroll":
            self.db.limit(f"approval/{uid}", 5, 300)
            digest = self.digest(uid, request.code)
            with self.db.connection() as c:
                self._approval(c, user, digest)
        row = Attempt(sid, uid, request.action, revision, digest)
        with self.guard:
            for k, v in list(self.pool.items()):
                if v.uid == uid:
                    del self.pool[k]
            self.pool[row.token] = row
        return row.challenge()

    def _current(self, row):
        with self.guard:
            if self.pool.get(row.token) is not row or monotonic() >= row.expires:
                raise expired()

    @contextmanager
    def step(self, sid, token, phase):
        with self.guard:
            row = self.pool.get(token)
            if not row or row.sid != sid or row.phase != phase or monotonic() >= row.expires:
                raise expired()
            if not row.lock.acquire(blocking=False):
                raise Problem("parallel", "This verification is already being processed.", 409)
        try:
            yield row
        except Exception as error:
            self.cancel(sid, token)
            code = error.code if isinstance(error, Problem) else "unavailable"
            with self.db.connection(write=True) as c:
                audit(c, row.uid, "blocked_" + code, row.uid, row.revision[1])
            raise
        finally:
            row.lock.release()

    def _validate(self, c, row):
        user, store, _ = validate(c, row.sid, row)
        if row.action == "enroll":
            self._approval(c, user, row.permit)
        return user, store

    def _proof(self, row, request):
        try:
            proof = Evidence.model_validate_json(request.payload)
        except ValidationError:
            raise Problem("proof", "This device response could not be validated.", 403) from None
        require_integrity(
            proof.phase == row.phase
            and proof.platform in self.cloud.policy.platforms
            and proof.action == row.action
            and proof.nonce == row.nonce
            and proof.physical_device
            and (
                proof.platform == "ios" or (proof.debugged is False and proof.policy_restricted is True)
            )
        )
        raw = request.payload.encode("utf-8")
        with self.db.connection() as c:
            _, store = self._validate(c, row)
            binding = c.execute("SELECT * FROM device_bindings WHERE person=?", (row.uid,)).fetchone()
        precise_location(store, proof.readings, row.after, now_ms())
        key_id = sha256url((proof.platform + "/" + proof.key).encode())
        registering = row.action == "enroll" and row.phase == "start"
        if row.phase == "start" and not registering:
            if not binding or binding["platform"] != proof.platform or binding["key_hash"] != key_id:
                raise Problem(
                    "device", "Use your enrolled phone. Ask a manager if your phone has changed.", 403
                )
            row.public = binding["public_key"]
            row.counter = binding["counter"]
        if row.phase == "finish":
            require_integrity(row.platform == proof.platform and row.key_id == key_id)
        if proof.platform == "android":
            public = android_key(proof, raw, request.signature)
            require_integrity(request.integrity and (registering or public == row.public))
            self.cloud.verify(request.integrity, sha256url(raw), row.after)
            row.public = public
        else:
            app_id = self.cloud.policy.apple_app_id
            require_integrity(bool(app_id))
            digest = hashlib.sha256(raw).digest()
            if registering:
                row.public = apple_key(request.integrity, digest, proof.key, app_id)
            else:
                require_integrity(not request.integrity)
            row.counter = apple_assertion(request.signature, digest, row.public, app_id, row.counter)
        row.key_id = key_id
        row.platform = proof.platform
        self._current(row)
        precise_location(store, proof.readings, row.after, now_ms())
        return proof.readings

    def open(self, sid, request):
        with self.step(sid, request.token, "start") as row:
            readings = self._proof(row, request)
            self.db.limit(f"liveness/{row.uid}", 5, 600)
            stream = self.cloud.open()
            self._current(row)
            with self.db.connection() as c:
                _, store = self._validate(c, row)
                precise_location(store, readings, row.after, now_ms())
            row.session = stream["session"]
            return {**row.advance("result", 120), "stream": stream}

    def result(self, sid, token):
        with self.step(sid, token, "result") as row:
            with self.db.connection() as c:
                user, _ = self._validate(c, row)
            reference = self.cloud.reference(row.session)
            sample = self.vision.reference(reference)
            if user["face"] is not None:
                template = np.frombuffer(self.db.unseal(row.uid, user["face"]), dtype="<f4")
                similar(template, sample.vector, self.cloud.policy.match_min)
            digest = hmac.digest(self.db.mac_key, str(row.uid).encode() + b"/" + sample.digest, "sha256")
            row.accepted = [digest]
            if row.action == "enroll":
                row.vector = sample.vector
            self._current(row)
            return row.advance("finish", 35)

    def finish(self, sid, request):
        with self.step(sid, request.token, "finish") as row:
            readings = self._proof(row, request)
            with self.db.connection(write=True) as c:
                user, store = self._validate(c, row)
                self._current(row)
                stamp = now_ms()
                details = precise_location(store, readings, row.after, stamp)
                if c.execute(
                    "SELECT 1 FROM seen_frames WHERE person=? AND fingerprint=? AND expires>?",
                    (row.uid, row.accepted[0], stamp),
                ).fetchone():
                    raise Problem("replayed", "A new live check is required.", 409)
                if row.action == "enroll":
                    try:
                        c.execute(
                            "INSERT INTO device_bindings(person,key_hash,platform,public_key,counter,enrolled_at) VALUES(?,?,?,?,?,?)",
                            (row.uid, row.key_id, row.platform, row.public, row.counter, stamp),
                        )
                    except sqlite3.IntegrityError:
                        raise Problem(
                            "device",
                            "This app installation is already linked. Contact your manager.",
                            409,
                        ) from None
                    c.execute("DELETE FROM enrollment_grants WHERE person=?", (row.uid,))
                else:
                    updated = c.execute(
                        """UPDATE device_bindings SET counter=? WHERE person=? AND key_hash=?
                        AND (platform='android' OR counter<?)""",
                        (row.counter, row.uid, row.key_id, row.counter),
                    )
                    require_integrity(updated.rowcount == 1)
                response = record_verified(c, self.db, row, store, stamp, details, row.vector)
                audit(c, user["id"], "verified_" + row.platform, row.uid, store["id"])
            self.cancel(sid, row.token)
            return response, row.uid
