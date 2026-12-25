"""ShiftPin API, browser boundary, and live updates for one application process."""

import asyncio
import sqlite3
from contextlib import asynccontextmanager, suppress
from datetime import date
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import core, managed, reports
from .accounts import Accounts
from .capture import Captures
from .database import SESSION_MS, Database, actor_for, fingerprint
from .providers import CloudVerification, Policy
from .vision import Vision


def error(code, message, status=400, **extra):
    return JSONResponse({"code": code, "message": message, **extra}, status_code=status)


class Updates:
    """Push invalidations only. Clients retrieve records using their own permissions."""

    def __init__(self):
        self.listeners = {}
        self.loop = None

    def publish(self, employee=None, store=None):
        if self.loop:
            self.loop.call_soon_threadsafe(self._deliver, employee, store)

    def _deliver(self, employee, store):
        for queue, (role, uid, branch) in list(self.listeners.items()):
            if (role == "manager" or uid == employee or branch == store) and queue.empty():
                queue.put_nowait(True)

    async def stream(self, db, sid, profile):
        queue = asyncio.Queue(maxsize=1)
        self.listeners[queue] = profile
        try:
            yield "retry: 3000\nevent: ready\ndata: live\n\n"
            while True:
                try:
                    await asyncio.wait_for(queue.get(), timeout=15)
                    event = "event: refresh\ndata: changed\n\n"
                except TimeoutError:
                    event = ": keepalive\n\n"
                if not await run_in_threadpool(still_active, db, sid):
                    yield "event: expired\ndata: expired\n\n"
                    break
                yield event
        finally:
            self.listeners.pop(queue, None)


def still_active(db, sid):
    with db.connection() as c:
        try:
            actor_for(c, sid)
            return True
        except core.Problem:
            return False


def create_app(config: core.Config, *, vision=None, practice_end=None):
    if config.mode != "demo" and practice_end is not None:
        raise ValueError("Laptop practice is only available in demo mode.")
    web_root = core.RELEASE if config.mode == "production" else core.STATIC
    db = Database(config)
    db.initialize()
    accounts = Accounts(db)
    captures = Captures(db, vision or Vision())
    policy = Policy.from_env() if config.mode == "production" else None
    mobile = managed.Managed(db, captures.vision, CloudVerification(policy) if policy else None)
    updates = Updates()
    allowed_hosts = {urlsplit(o).netloc for o in config.origins}
    secure = config.mode == "production"

    async def cleanup():
        tick = 0
        while True:
            captures.purge()
            mobile.purge()
            if tick % 12 == 0:
                with suppress(sqlite3.OperationalError):
                    await run_in_threadpool(db.purgettl)
            tick += 1
            await asyncio.sleep(5)

    @asynccontextmanager
    async def lifespan(app):
        updates.loop = asyncio.get_running_loop()
        job = asyncio.create_task(cleanup())
        try:
            yield
        finally:
            updates.loop = None
            job.cancel()
            with suppress(asyncio.CancelledError):
                await job

    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.db, app.state.captures = db, captures
    app.state.mobile = mobile

    def sid(req):
        return fingerprint(req.cookies.get(config.cookie, ""))

    def set_cookie(response, cookie):
        response.set_cookie(
            config.cookie,
            cookie,
            max_age=SESSION_MS // 1000,
            path="/",
            secure=config.origin.startswith("https:"),
            httponly=True,
            samesite="strict",
        )
        return {"ok": True}

    @app.middleware("http")
    async def guard(req: Request, call_next):
        if req.headers.get("host", "").lower() not in allowed_hosts:
            return error("host", "Invalid server address.", 400)
        if not secure and (not req.client or req.client.host not in {"127.0.0.1", "::1"}):
            return error("local", "Local access only.", 403)
        if req.method not in ("GET", "HEAD"):
            if (
                req.headers.get("origin") not in config.origins
                or req.headers.get("x-shiftpin") != "1"
                or req.headers.get("sec-fetch-site", "same-origin") != "same-origin"
            ):
                return error("origin", "Use the app at its configured address.", 403)
            if req.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                return error("format", "JSON content required.", 415)
            limit = 500000 if req.url.path == "/api/frame" else 8192
            if req.url.path in ("/api/managed/open", "/api/managed/finish"):
                limit = 35000
            size = req.headers.get("content-length", "")
            if (
                not size.isascii()
                or not size.isdigit()
                or len(size) > 7
                or int(size) > limit
                or "transfer-encoding" in req.headers
            ):
                return error("size", "Request too large or missing length.", 413)
        response = await call_next(req)
        response.headers.update(
            {
                "Content-Security-Policy": "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self' blob:; font-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'",
                "Permissions-Policy": "geolocation=(self), camera="
                + ("()" if secure else "(self)")
                + ", microphone=(), payment=()",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Cross-Origin-Resource-Policy": "same-origin",
                "Cache-Control": "no-store" if req.url.path.startswith("/api/") else "no-cache",
            }
        )
        if secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.exception_handler(core.Problem)
    async def problem(req, exc):
        return error(exc.code, exc.message, exc.status, **exc.extra)

    @app.exception_handler(RequestValidationError)
    async def invalid(req, exc):
        # Do not echo any submitted credentials, photos or coordinates.
        return error("invalid", "Check the information you entered and try again.", 422)

    @app.exception_handler(sqlite3.OperationalError)
    async def unavailable(req, exc):
        return error(
            "storage", "Storage is temporarily unavailable. Check your shift before retrying.", 503
        )

    @app.get("/")
    def index():
        if not (web_root / "index.html").is_file():
            return error("frontend", "Build the Flutter web client before opening ShiftPin.", 503)
        return FileResponse(web_root / "index.html")

    @app.get("/healthz")
    def health():
        with db.connection() as c:
            c.execute("SELECT id FROM meta").fetchone()
        return {"ok": True}

    @app.get("/api/state")
    def state(req: Request):
        result = reports.state(db, sid(req))
        result["attendance"] = "managed" if secure else "trial"
        result["laptop"] = practice_end is not None
        result["platforms"] = mobile.cloud.policy.platforms if mobile.cloud else []
        return result

    @app.post("/api/login")
    def login(body: core.Login, req: Request, response: Response):
        cookie = accounts.login(body, req.client.host if req.client else "local", sid(req))
        captures.cancel(sid(req))
        mobile.cancel(sid(req))
        return set_cookie(response, cookie)

    if config.mode == "demo":

        @app.post("/api/demo")
        def preview(body: core.Demo, req: Request, response: Response):
            cookie = accounts.demo(body.role, sid(req))
            captures.cancel(sid(req))
            return set_cookie(response, cookie)

    @app.post("/api/logout")
    def logout(req: Request, response: Response):
        with db.connection(write=True) as c:
            c.execute("DELETE FROM sessions WHERE sid=?", (sid(req),))
        captures.cancel(sid(req))
        mobile.cancel(sid(req))
        response.delete_cookie(config.cookie, path="/", secure=secure, httponly=True, samesite="strict")
        return {"ok": True}

    @app.post("/api/password")
    def password(req: Request, body: core.NewPassword, response: Response):
        cookie = accounts.change_password(sid(req), body)
        captures.cancel(sid(req))
        mobile.cancel(sid(req))
        updates.publish()
        return set_cookie(response, cookie)

    @app.get("/api/live")
    def live(req: Request):
        session = sid(req)
        with db.connection() as c:
            user = actor_for(c, session)
            profile = user["role"], user["id"], user["store_id"]
        return StreamingResponse(
            updates.stream(db, session, profile),
            media_type="text/event-stream",
            headers={"X-Accel-Buffering": "no"},
        )

    @app.post("/api/challenges")
    def start_check(req: Request, body: core.Start):
        if secure:
            with db.connection() as c:
                actor_for(c, sid(req), "employee")
            raise core.Problem(
                "mobile_required", "Use the approved ShiftPin app on your enrolled phone.", 403
            )
        return captures.start(sid(req), body)

    @app.post("/api/cancel")
    def cancel(req: Request, body: core.CaptureID):
        captures.cancel(sid(req), body.token)
        mobile.cancel(sid(req), body.token)
        return {"ok": True}

    @app.post("/api/frame")
    def frame(req: Request, body: core.Frame):
        if secure:
            raise core.Problem(
                "mobile_required", "Use the approved ShiftPin app on your enrolled phone.", 403
            )
        session = sid(req)
        result = captures.process(session, body)
        if result.get("complete"):
            with db.connection() as c:
                user = actor_for(c, session)
            updates.publish(employee=user["id"])
        return result

    if secure:

        @app.post("/api/managed/approve/{uid}")
        def approve(req: Request, uid: int, body: managed.Approval):
            if not 1 <= uid <= 2_147_483_647:
                raise core.Problem("missing", "Employee not found.", 404)
            return mobile.approve(sid(req), uid, body, accounts)

        @app.post("/api/managed/intent")
        def intent(req: Request, body: managed.Intent):
            return mobile.intent(sid(req), body)

        @app.post("/api/managed/open")
        def open_mobile(req: Request, body: managed.Signed):
            return mobile.open(sid(req), body)

        @app.post("/api/managed/result")
        def result_mobile(req: Request, body: core.CaptureID):
            return mobile.result(sid(req), body.token)

        @app.post("/api/managed/finish")
        def finish_mobile(req: Request, body: managed.Signed):
            result, uid = mobile.finish(sid(req), body)
            updates.publish(employee=uid)
            return result

    @app.post("/api/stores")
    def add_store(req: Request, body: core.StoreData):
        result = accounts.save_store(sid(req), body)
        updates.publish()
        return result

    @app.post("/api/stores/{store_id}")
    def edit_store(req: Request, store_id: int, body: core.StoreData):
        if not 1 <= store_id <= 2_147_483_647:
            raise core.Problem("missing_store", "Store not found.", 404)
        result = accounts.save_store(sid(req), body, store_id)
        updates.publish(store=store_id)
        return result

    @app.post("/api/employees")
    def add_employee(req: Request, body: core.Employee):
        result = accounts.add_employee(sid(req), body)
        updates.publish()
        return result

    @app.post("/api/employees/{uid}")
    def change_employee(req: Request, uid: int, body: core.EmployeeChange):
        if not 1 <= uid <= 2_147_483_647:
            raise core.Problem("missing", "Employee not found.", 404)
        result = accounts.update_employee(sid(req), uid, body)
        captures.invalidate(uid)
        mobile.invalidate(uid)
        updates.publish(employee=uid)
        return result

    @app.get("/api/report")
    def report(req: Request, day: date, download: bool = False):
        rows = reports.day_report(db, sid(req), day)
        if download:
            return Response(
                reports.report_csv(rows, config.timezone),
                media_type="text/csv",
                headers={"Content-Disposition": f'attachment; filename="shifts-{day}.csv"'},
            )
        return {"shifts": rows}

    if practice_end is not None:

        @app.get("/laptop-status")
        def laptop_status():
            return {"mode": "laptop", "client": "flutter"}

        @app.post("/api/laptop/end")
        def end_test():
            practice_end()
            return {"ok": True}

    # Keep missing or disabled API endpoints distinct from the static file mount.
    @app.api_route("/api/{path:path}", methods=["GET", "POST", "HEAD"])
    def unknown_api(path: str):
        return error("missing", "Unknown operation.", 404)

    if web_root.is_dir():
        app.mount("/", StaticFiles(directory=web_root), name="flutter")
    return app
