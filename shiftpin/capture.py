"""Short-lived server challenges. Only encrypted enrollment vectors persist."""

import hmac
import secrets
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic

import numpy as np

from .core import Problem, check_location, now_ms
from .database import Database, active_shift, actor_for, audit, next_action, store_for
from .vision import Hint, Sample, similar, unit

TTL_SECONDS = 90
MAX_FRAMES = 48
# Initial operating points, to be evaluated on intended devices before rollout.
CENTER_MATCH = 0.47
TURN_MATCH = 0.38
CENTER_LIMIT = 0.14
TURN_DELTA = 0.145
MIN_STEP_SECONDS = 0.45


@dataclass
class Challenge:
    uid: int
    sid: str
    token: str
    action: str
    revision: tuple
    expires: float
    lock: Lock = field(default_factory=Lock)
    stage: str = "center"
    direction: int = 0
    first: Sample | None = None
    accepted: list = field(default_factory=list)
    frames: int = 0
    earliest: float = 0
    last_frame: float = -1
    turn_at: int = 0

    def status(self, hint=None):
        arrow = "left" if self.direction > 0 else "right"
        return {
            "stage": self.stage,
            "direction": arrow if self.stage == "turn" else None,
            "hint": hint,
        }


def expired():
    return Problem("expired", "This camera check has ended. Start a new one.", 409)


def validate(conn, sid, challenge=None):
    user = actor_for(conn, sid, "employee")
    store = store_for(conn, user["store_id"])
    revision = (user["revision"], store["id"], store["revision"])
    if challenge and (
        revision != challenge.revision
        or challenge.uid != user["id"]
        or challenge.action != next_action(conn, user)
    ):
        raise Problem("changed", "Your shift or store changed. Refresh and try again.", 409)
    return user, store, revision


class Captures:
    def __init__(self, db: Database, vision):
        self.db, self.vision = db, vision
        self._pool = {}
        self._guard = Lock()

    def purge(self):
        with self._guard:
            for token, row in list(self._pool.items()):
                if monotonic() >= row.expires:
                    del self._pool[token]

    def cancel(self, sid, token=None):
        with self._guard:
            for key, item in list(self._pool.items()):
                if item.sid == sid and (not token or key == token):
                    del self._pool[key]

    def invalidate(self, uid):
        with self._guard:
            self._forget_user(uid)

    def _forget_user(self, uid):
        for key, item in list(self._pool.items()):
            if item.uid == uid:
                del self._pool[key]

    def start(self, sid, request):
        with self.db.connection() as c:
            user, store, rev = validate(c, sid)
            if request.action != next_action(c, user):
                raise Problem("action", "This step isn't available. Refresh your attendance.", 409)
            if request.action == "enroll" and not request.consent:
                raise Problem("consent", "Review the face enrollment notice before continuing.", 400)
            uid = user["id"]
        self.db.limit(f"start/{uid}", 18, 300)
        details = check_location(store, request.position, now_ms())
        token = secrets.token_urlsafe(32)
        challenge = Challenge(uid, sid, token, request.action, rev, monotonic() + TTL_SECONDS)
        with self._guard:
            self._forget_user(uid)
            self._pool[token] = challenge
        return {**challenge.status(), "token": token, "ttl": TTL_SECONDS, **details}

    def _get(self, sid, token):
        with self._guard:
            row = self._pool.get(token)
            if not row or row.sid != sid or row.expires <= monotonic():
                raise expired()
            return row

    def process(self, sid, request):
        row = self._get(sid, request.token)
        if not row.lock.acquire(blocking=False):
            raise Problem("parallel", "A camera frame is still being processed.", 409)
        try:
            result = self._advance(row, request)
            if result.get("complete"):
                self.cancel(sid, row.token)
            return result
        except Problem as exc:
            self.cancel(sid, row.token)
            if exc.code in {"mismatch", "replayed", "outside", "uncertain", "attempts"}:
                with self.db.connection(write=True) as c:
                    audit(c, row.uid, "blocked_" + exc.code, row.uid, row.revision[1])
            raise
        finally:
            row.lock.release()

    def _advance(self, row, request):
        with self.db.connection() as c:
            user, store, _ = validate(c, row.sid, row)
            check_location(store, request.position, now_ms())
        now = monotonic()
        if now < row.earliest or now - row.last_frame < 0.23:
            return row.status()
        row.last_frame = now
        row.frames += 1
        if row.frames > MAX_FRAMES:
            raise Problem("attempts", "The movement check timed out. Start again in better light.", 409)
        try:
            sample = self.vision.measure(request.image)
        except Hint as issue:
            return row.status(str(issue))
        self._get(row.sid, row.token)
        # A frame used to pass a stage cannot be used to pass another stage.
        digest = hmac.digest(self.db.mac_key, str(row.uid).encode() + b"/" + sample.digest, "sha256")
        if digest in row.accepted:
            raise Problem("replayed", "The camera image is frozen. Restart with a live camera.", 409)
        with self.db.connection() as c:
            if c.execute(
                "SELECT 1 FROM seen_frames WHERE person=? AND fingerprint=? AND expires>?",
                (row.uid, digest, now_ms()),
            ).fetchone():
                raise Problem("replayed", "Use a new live camera capture.", 409)
        if row.stage == "center" and abs(sample.yaw) > CENTER_LIMIT:
            return row.status("Look straight at the camera to begin.")
        if row.stage == "turn" and (
            (sample.yaw - row.first.yaw) * row.direction < TURN_DELTA
            or sample.yaw * row.direction < 0.11
        ):
            return row.status("Follow the arrow with your nose. Keep both eyes visible.")
        if row.stage == "return":
            if abs(sample.yaw) > CENTER_LIMIT or abs(sample.yaw - row.first.yaw) > 0.105:
                return row.status("Look straight at the camera again.")
            if (
                request.position.measured_at <= row.turn_at
                or now_ms() - request.position.measured_at > 7500
            ):
                return {**row.status("Waiting for a fresh location reading."), "refresh_location": True}
        threshold = TURN_MATCH if row.stage == "turn" else CENTER_MATCH
        if user["face"] is not None:
            template = np.frombuffer(self.db.unseal(row.uid, user["face"]), dtype="<f4")
            similar(template, sample.vector, threshold)
        if row.first:
            similar(row.first.vector, sample.vector, threshold)
        row.accepted.append(digest)
        row.earliest = monotonic() + MIN_STEP_SECONDS
        if row.stage == "center":
            row.first = sample
            row.stage = "turn"
            row.direction = secrets.choice((-1, 1))
        elif row.stage == "turn":
            row.stage = "return"
            row.turn_at = request.position.measured_at
        else:
            return self._commit(row, sample, request.position)
        return row.status()

    def _commit(self, row, last, position):
        with self.db.connection(write=True) as c:
            _, store, _ = validate(c, row.sid, row)
            self._get(row.sid, row.token)
            when = now_ms()
            details = check_location(store, position, when)
            vector = unit(row.first.vector + last.vector) if row.action == "enroll" else None
            return record_verified(c, self.db, row, store, when, details, vector)


def record_verified(c, db, row, store, when, details, vector):
    """Commit only within the caller's validated write transaction."""
    uid, store_id = row.uid, store["id"]
    if row.action == "enroll":
        enc = db.seal(uid, vector.tobytes())
        c.execute(
            "UPDATE people SET face=?,enrolled_at=? WHERE id=? AND face IS NULL",
            (enc, when, uid),
        )
        event = "enrolled_managed_v1" if db.config.mode == "production" else "enrolled_consent_v1"
    elif row.action == "in":
        c.execute(
            """INSERT INTO shifts(person,store,store_name,started,in_distance,in_accuracy,in_radius)
                  VALUES(?,?,?,?,?,?,?)""",
            (
                uid,
                store_id,
                store["name"],
                when,
                details["distance"],
                details["accuracy"],
                store["radius"],
            ),
        )
        event = "checked_in"
    else:
        shift = active_shift(c, uid)
        if not shift or shift["store"] != store_id or shift["started"] > when:
            raise Problem("shift", "Check with your manager about your open shift.", 409)
        c.execute(
            "UPDATE shifts SET ended=?,out_distance=?,out_accuracy=?,out_radius=? WHERE id=?",
            (when, details["distance"], details["accuracy"], store["radius"], shift["id"]),
        )
        event = "checked_out"
    c.execute("UPDATE people SET revision=revision+1 WHERE id=?", (uid,))
    c.executemany(
        "INSERT INTO seen_frames VALUES(?,?,?) ON CONFLICT(person,fingerprint) DO UPDATE SET expires=excluded.expires",
        [(uid, digest, when + 86400000) for digest in row.accepted],
    )
    audit(c, uid, event, uid, store_id)
    return {"complete": True, "action": row.action, "at": when, **details}
