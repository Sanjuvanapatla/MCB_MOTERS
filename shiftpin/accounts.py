"""Employee access, enrollment reset, and store administration."""

import secrets
import sqlite3

from .core import Problem, now_ms
from .database import (
    SESSION_MS,
    TEMP_MS,
    active_shift,
    actor_for,
    audit,
    check_password,
    encode_password,
    fingerprint,
    store_for,
)


def password_rules(text, login):
    if not 12 <= len(text) <= 128 or len(text.strip()) < 12 or text.casefold() == login.casefold():
        raise Problem("weak_password", "Use a password of 12 to 128 characters, different from your ID.")


def provision_manager(db, login, name, password):
    password_rules(password, login)
    encoded = encode_password(password)
    with db.connection(write=True) as c:
        if c.execute("SELECT 1 FROM people WHERE role='manager'").fetchone():
            raise Problem("exists", "This installation already has a manager.")
        uid = c.execute(
            "INSERT INTO people(login,name,role,password) VALUES(?,?,'manager',?)",
            (login, name, encoded),
        ).lastrowid
        audit(c, uid, "manager_created")


def issue_session(conn, uid, old_sid, until=None):
    value = secrets.token_urlsafe(40)
    conn.execute("DELETE FROM sessions WHERE sid=?", (old_sid,))
    valid_until = min(until or now_ms() + SESSION_MS, now_ms() + SESSION_MS)
    conn.execute("INSERT INTO sessions VALUES(?,?,?)", (fingerprint(value), uid, valid_until))
    return value


class Accounts:
    def __init__(self, db):
        self.db = db
        self.fallback = encode_password(secrets.token_urlsafe(32))

    def login(self, body, ip, old_sid):
        login = body.login.strip().lower()
        self.db.limit("ip/" + ip, 90, 60)
        limiter = self.db.limit("signin/" + login, 9, 300)
        with self.db.connection() as c:
            user = c.execute("SELECT * FROM people WHERE login=? AND enabled=1", (login,)).fetchone()
        ok = check_password(user["password"] if user else self.fallback, body.password)
        if not user or not ok or (user["temp_until"] and user["temp_until"] <= now_ms()):
            raise Problem(
                "login",
                "Check your ID and password. Ask your manager if your temporary password expired.",
                401,
            )
        with self.db.connection(write=True) as c:
            if not c.execute(
                "SELECT 1 FROM people WHERE id=? AND password=? AND enabled=1",
                (user["id"], user["password"]),
            ).fetchone():
                raise Problem("login", "Account details changed. Please sign in again.", 401)
            c.execute("DELETE FROM limits WHERE bucket=?", (limiter,))
            audit(c, user["id"], "sign_in")
            return issue_session(c, user["id"], old_sid, user["temp_until"])

    def demo(self, role, old_sid):
        if self.db.config.mode != "demo":
            raise Problem("unavailable", "Unavailable.", 404)
        with self.db.connection(write=True) as c:
            login = "EMP-101" if role == "employee" else "MANAGER"
            user = c.execute("SELECT * FROM people WHERE login=? AND enabled=1", (login,)).fetchone()
            if not user:
                raise Problem(
                    "disabled", "This demo employee was disabled. Restore access as manager.", 409
                )
            return issue_session(c, user["id"], old_sid)

    def change_password(self, sid, body):
        with self.db.connection() as c:
            user = actor_for(c, sid, allow_temp=True)
        uid = user["id"]
        if self.db.config.mode == "demo" and user["login"] in ("EMP-101", "MANAGER"):
            raise Problem("demo_only", "The two local preview accounts use quick access.", 400)
        self.db.limit(f"password/{uid}", 8, 300)
        if not check_password(user["password"], body.current):
            raise Problem("password", "Your current password was incorrect.", 403)
        password_rules(body.password, user["login"])
        if body.password == body.current:
            raise Problem("unchanged", "Choose a different password.")
        encoded = encode_password(body.password)
        with self.db.connection(write=True) as c:
            actor_for(c, sid, allow_temp=True)
            c.execute(
                "UPDATE people SET password=?,temp_until=NULL,revision=revision+1 WHERE id=?",
                (encoded, uid),
            )
            c.execute("DELETE FROM sessions WHERE person=?", (uid,))
            audit(c, uid, "password_changed")
            return issue_session(c, uid, sid)

    def manager_auth(self, sid, password):
        with self.db.connection() as c:
            actor = actor_for(c, sid, "manager")
        if self.db.config.mode != "demo":
            limit = self.db.limit(f"reauth/{actor['id']}", 10, 300)
            if not check_password(actor["password"], password):
                raise Problem("password", "Enter your manager password to confirm.", 403)
            with self.db.connection(write=True) as c:
                c.execute("DELETE FROM limits WHERE bucket=?", (limit,))

    def save_store(self, sid, data, store_id=None):
        if self.db.config.mode == "production" and store_id is not None:
            self.manager_auth(sid, data.current)
        try:
            with self.db.connection(write=True) as c:
                actor = actor_for(c, sid, "manager")
                args = (data.name, data.address, data.lat, data.lon, data.radius)
                if store_id is None:
                    store_id = c.execute(
                        "INSERT INTO stores(name,address,lat,lon,radius) VALUES(?,?,?,?,?)", args
                    ).lastrowid
                    event = "store_created"
                else:
                    store_for(c, store_id)
                    c.execute(
                        """UPDATE stores SET name=?,address=?,lat=?,lon=?,radius=?,revision=revision+1
                              WHERE id=?""",
                        (*args, store_id),
                    )
                    event = "store_changed"
                audit(c, actor["id"], event, store=store_id)
        except sqlite3.IntegrityError as exc:
            raise Problem("duplicate_store", "Use a unique store name.", 409) from exc
        return {"id": store_id}

    def add_employee(self, sid, data):
        with self.db.connection() as c:
            actor_for(c, sid, "manager")
        temp = secrets.token_urlsafe(12)
        encoded = encode_password(temp)
        until = now_ms() + TEMP_MS
        try:
            with self.db.connection(write=True) as c:
                actor = actor_for(c, sid, "manager")
                store_for(c, data.store_id)
                uid = c.execute(
                    """INSERT INTO people(name,login,password,store_id,temp_until,role)
                                VALUES(?,?,?,?,?,'employee')""",
                    (data.name, data.login, encoded, data.store_id, until),
                ).lastrowid
                audit(c, actor["id"], "employee_added", uid, data.store_id)
        except sqlite3.IntegrityError as exc:
            raise Problem("duplicate_employee", "This employee ID is already in use.", 409) from exc
        return {"id": uid, "temporary": temp, "expires": until, "login": data.login}

    def update_employee(self, sid, uid, data):
        self.manager_auth(sid, data.current)
        op = data.operation
        temp = secrets.token_urlsafe(12) if op in ("password", "restore", "reset_face") else None
        encoded = encode_password(temp) if temp else None
        result = {"id": uid}
        with self.db.connection(write=True) as c:
            actor = actor_for(c, sid, "manager")
            target = c.execute("SELECT * FROM people WHERE id=? AND role='employee'", (uid,)).fetchone()
            if not target:
                raise Problem("missing", "Employee not found.", 404)
            if bool(target["enabled"]) == (op == "restore"):
                raise Problem("changed", "Employee status changed. Refresh the team.", 409)
            preview = self.db.config.mode == "demo" and target["login"] == "EMP-101"
            if op == "transfer":
                store_for(c, data.store_id)
                if active_shift(c, uid):
                    raise Problem(
                        "open", "Finish the current shift before transferring this employee.", 409
                    )
                c.execute("UPDATE people SET store_id=? WHERE id=?", (data.store_id, uid))
            if op in ("disable", "reset_face"):
                c.execute("UPDATE people SET face=NULL,enrolled_at=NULL WHERE id=?", (uid,))
                c.execute("DELETE FROM seen_frames WHERE person=?", (uid,))
                c.execute("DELETE FROM device_bindings WHERE person=?", (uid,))
            c.execute("DELETE FROM enrollment_grants WHERE person=?", (uid,))
            if op == "disable":
                c.execute("UPDATE people SET enabled=0 WHERE id=?", (uid,))
            if temp:
                until = None if preview else now_ms() + TEMP_MS
                c.execute(
                    "UPDATE people SET password=?,temp_until=?,enabled=1 WHERE id=?",
                    (encoded, until, uid),
                )
                if not preview:
                    result.update(temporary=temp, expires=until, login=target["login"])
            c.execute("UPDATE people SET revision=revision+1 WHERE id=?", (uid,))
            c.execute("DELETE FROM sessions WHERE person=?", (uid,))
            audit(
                c,
                actor["id"],
                "employee_" + op,
                uid,
                data.store_id if op == "transfer" else target["store_id"],
            )
        return result
