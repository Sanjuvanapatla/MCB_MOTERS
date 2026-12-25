"""Role-specific, explicit projections. Never serialize password or template fields."""

import csv
from datetime import date, datetime, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

from .core import Problem, now_ms
from .database import actor_for, next_action, store_for


def public_user(row):
    return {k: row[k] for k in ("id", "name", "login", "role", "store_id", "enrolled_at")}


def state(db, sid):
    result = {"mode": db.config.mode, "timezone": db.config.timezone, "time": now_ms(), "user": None}
    with db.connection() as c:
        try:
            row = actor_for(c, sid, allow_temp=True)
        except Problem as exc:
            if exc.status == 401:
                return result
            raise
        result["user"] = public_user(row)
        result["change_password"] = bool(row["temp_until"])
        if row["temp_until"]:
            return result
        if row["role"] == "employee":
            result["store"] = dict(store_for(c, row["store_id"]))
            result["next"] = next_action(c, row)
            result["shifts"] = [
                dict(s)
                for s in c.execute(
                    "SELECT * FROM shifts WHERE person=? ORDER BY id DESC LIMIT 90", (row["id"],)
                )
            ]
        else:
            result["stores"] = [dict(s) for s in c.execute("SELECT * FROM stores ORDER BY name")]
            result["team"] = [
                dict(p)
                for p in c.execute("""
                SELECT p.id,p.login,p.name,p.store_id,p.enabled,p.enrolled_at,p.temp_until,
                     (SELECT started FROM shifts s WHERE s.person=p.id AND ended IS NULL) AS on_since
                FROM people p WHERE p.role='employee' ORDER BY p.name COLLATE NOCASE""")
            ]
            result["events"] = [
                dict(event)
                for event in c.execute("""
                SELECT a.id,a.event,a.created,a.store,p.name,p.login,s.name AS store_name
                FROM audit a LEFT JOIN people p ON a.employee=p.id LEFT JOIN stores s ON a.store=s.id
                WHERE a.event IN ('enrolled_consent_v1','enrolled_managed_v1','checked_in','checked_out')
                ORDER BY a.id DESC LIMIT 60""")
            ]
    return result


def day_report(db, sid, day: date):
    if not 1970 <= day.year <= 9998:
        raise Problem("date", "Enter a valid date.")
    zone = ZoneInfo(db.config.timezone)
    start = datetime.combine(day, datetime.min.time(), zone)
    end = start + timedelta(days=1)
    with db.connection() as c:
        actor_for(c, sid, "manager")
        rows = c.execute(
            """SELECT s.*, p.login, p.name FROM shifts s JOIN people p ON s.person=p.id
                        WHERE s.started>=? AND s.started<? ORDER BY s.started DESC""",
            (int(start.timestamp() * 1000), int(end.timestamp() * 1000)),
        )
        return [dict(item) for item in rows]


def report_csv(rows, timezone):
    target = StringIO(newline="")
    writer = csv.writer(target)
    writer.writerow(
        [
            "Employee ID",
            "Employee",
            "Store",
            f"Check-in ({timezone})",
            f"Check-out ({timezone})",
            "Minutes",
            "In distance (m)",
            "Out distance (m)",
        ]
    )
    zone = ZoneInfo(timezone)

    def safe(s):
        return "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s

    def stamp(t):
        return datetime.fromtimestamp(t / 1000, zone).isoformat(timespec="seconds") if t else ""

    for row in rows:
        start, end = row["started"], row["ended"]
        writer.writerow(
            [
                safe(row["login"]),
                safe(row["name"]),
                safe(row["store_name"]),
                stamp(start),
                stamp(end),
                int((end - start) / 60000) if end else "",
                row["in_distance"],
                row["out_distance"],
            ]
        )
    return "\ufeff" + target.getvalue()
