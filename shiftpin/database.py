"""Small single-host deployment with transactional shift state and encrypted templates."""

import hmac
import secrets
import sqlite3
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .core import Config, Problem, now_ms

PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
PASSWORD_SLOTS = BoundedSemaphore(3)
SESSION_MS = 12 * 60 * 60 * 1000
TEMP_MS = 60 * 60 * 1000


def encode_password(password):
    with PASSWORD_SLOTS:
        return PASSWORDS.hash(password)


def check_password(encoded, password):
    try:
        with PASSWORD_SLOTS:
            return PASSWORDS.verify(encoded, password)
    except (VerificationError, ValueError):
        return False


def fingerprint(value: str):
    return sha256(value.encode()).hexdigest()


def audit(conn, actor, event, employee=None, store=None):
    conn.execute(
        "INSERT INTO audit(actor,event,employee,store,created) VALUES(?,?,?,?,?)",
        (actor, event, employee, store, now_ms()),
    )


def actor_for(conn, sid, role=None, allow_temp=False):
    row = conn.execute(
        """SELECT p.* FROM sessions s JOIN people p ON p.id=s.person
        WHERE s.sid=? AND s.expires>? AND p.enabled=1""",
        (sid, now_ms()),
    ).fetchone()
    if not row or (row["temp_until"] is not None and row["temp_until"] <= now_ms()):
        raise Problem("unauthorized", "Sign in again to continue.", 401)
    if role and row["role"] != role:
        raise Problem("forbidden", "This action isn't available for your account.", 403)
    if row["temp_until"] and not allow_temp:
        raise Problem("change_password", "Set a private password before continuing.", 403)
    return row


def store_for(conn, store_id):
    row = conn.execute("SELECT * FROM stores WHERE id=?", (store_id,)).fetchone()
    if not row:
        raise Problem("missing_store", "Store not found.", 404)
    return row


def active_shift(conn, uid):
    return conn.execute("SELECT * FROM shifts WHERE person=? AND ended IS NULL", (uid,)).fetchone()


def next_action(conn, person):
    if person["face"] is None:
        return "enroll"
    return "out" if active_shift(conn, person["id"]) else "in"


class Database:
    def __init__(self, config: Config):
        self.config = config
        self.path = config.folder / "attendance.sqlite3"
        self.aes = AESGCM(config.key)
        self.mac_key = hmac.digest(config.key, b"shiftpin/audit/v1", "sha256")

    @contextmanager
    def connection(self, *, write=False):
        conn = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA secure_delete=ON")
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
            conn.commit()
        finally:
            conn.close()

    def initialize(self):
        self.config.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        check = hmac.digest(self.mac_key, b"db-identity", "sha256")
        conn = sqlite3.connect(self.path)
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise RuntimeError("Unsupported database version.")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(Path(__file__).with_name("schema.sql").read_text("utf-8"))
        finally:
            conn.close()
        with self.connection(write=True) as c:
            c.execute("INSERT OR IGNORE INTO meta VALUES(1,?,?)", (self.config.mode, check))
            row = c.execute("SELECT * FROM meta WHERE id=1").fetchone()
            if row["mode"] != self.config.mode or not hmac.compare_digest(row["key_check"], check):
                raise RuntimeError("Database mode or encryption key mismatch. Restore the original key.")
            if self.config.mode == "demo" and not c.execute("SELECT 1 FROM people").fetchone():
                c.execute(
                    "INSERT INTO stores(name,address,lat,lon,radius) VALUES(?,?,?,?,?)",
                    ("Jubilee Hills", "Road No. 36, Hyderabad", 17.43065, 78.40852, 100),
                )
                for login, name, role, store in [
                    ("EMP-101", "Ananya Rao", "employee", 1),
                    ("MANAGER", "Rohan Shah", "manager", None),
                ]:
                    c.execute(
                        "INSERT INTO people(login,name,role,password,store_id) VALUES(?,?,?,?,?)",
                        (login, name, role, encode_password(secrets.token_urlsafe(32)), store),
                    )

    def purgettl(self):
        with self.connection(write=True) as c:
            for table in ("limits", "sessions", "seen_frames", "enrollment_grants"):
                c.execute(f"DELETE FROM {table} WHERE expires<=?", (now_ms(),))
            c.execute("DELETE FROM audit WHERE created<?", (now_ms() - 90 * 86400000,))

    def limit(self, label, maximum, seconds):
        key = hmac.digest(self.mac_key, label.encode(), "sha256").hex()
        now = now_ms()
        with self.connection(write=True) as c:
            c.execute("DELETE FROM limits WHERE bucket=? AND expires<=?", (key, now))
            c.execute(
                """INSERT INTO limits VALUES(?,1,?) ON CONFLICT(bucket)
                       DO UPDATE SET count=count+1""",
                (key, now + seconds * 1000),
            )
            count = c.execute("SELECT count FROM limits WHERE bucket=?", (key,)).fetchone()[0]
        if count > maximum:
            raise Problem("rate_limit", "Too many attempts. Wait a few minutes and try again.", 429)
        return key

    def seal(self, uid, data):
        iv = secrets.token_bytes(12)
        return iv + self.aes.encrypt(iv, data, f"sface-v1/{uid}".encode())

    def unseal(self, uid, data):
        try:
            plaintext = self.aes.decrypt(data[:12], data[12:], f"sface-v1/{uid}".encode())
        except (InvalidTag, ValueError) as exc:
            raise Problem(
                "template", "Face verification is unavailable. Ask your manager for help.", 503
            ) from exc
        if len(plaintext) != 512:
            raise Problem(
                "template", "Face verification is unavailable. Ask your manager for help.", 503
            )
        return plaintext
