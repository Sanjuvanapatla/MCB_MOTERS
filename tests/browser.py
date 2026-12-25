"""Loopback HTTPS end-to-end check. No real employee data, camera, location or live database."""

import asyncio
import secrets
import socket
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from pathlib import Path

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from playwright.sync_api import expect, sync_playwright

from shiftpin.accounts import provision_manager
from shiftpin.api import create_app
from shiftpin.core import Config
from shiftpin.vision import Vision

from .media import FOLDER, encode, frames

PIN = {"latitude": 17.43065, "longitude": 78.40852, "accuracy": 4}
OUTSIDE = {**PIN, "latitude": 17.43265}
OWNER = secrets.token_urlsafe(16)
PASSWORD = secrets.token_urlsafe(16)


def test_tls(folder):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), False)
        .sign(key, hashes.SHA256())
    )
    private = folder / "server.key"
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    certificate = folder / "server.pem"
    certificate.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return str(private), str(certificate)


@contextmanager
def local_server(vision, *, mode="local", proxy_port=None):
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        folder = Path(tmp)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        scheme = "http" if mode == "demo" else "https"
        origin = f"{scheme}://127.0.0.1:{port}"
        # The regular browser camera is intentionally restricted to local trials.
        if proxy_port is not None and mode != "production":
            raise ValueError("Only production configuration uses the test proxy")
        public = f"https://127.0.0.1:{proxy_port}" if proxy_port else origin
        cfg = Config(folder, secrets.token_bytes(32), mode, public)
        app = create_app(cfg, vision=vision)
        if mode == "demo":
            key, certificate = None, None
        else:
            provision_manager(app.state.db, "MGR-01", "Test manager", OWNER)
            key, certificate = (None, None) if proxy_port else test_tls(folder)
        if proxy_port:
            origin = f"http://127.0.0.1:{port}"
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=port,
                access_log=False,
                log_level="warning",
                ssl_keyfile=key,
                ssl_certfile=certificate,
                ws="none",
                proxy_headers=proxy_port is not None,
                forwarded_allow_ips="127.0.0.1",
                timeout_graceful_shutdown=2,
            )
        )

        def serve():
            # A selector loop avoids Windows proactor TLS resets on browser teardown.
            with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                runner.run(server.serve(sockets=[sock]))

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            yield origin, app
        finally:
            server.should_exit = True
            thread.join(timeout=7)


def tag(page, name):
    return page.locator(f'[flt-semantics-identifier="{name}"]')


def body(page):
    return page.locator("body")


def click(page, name):
    tag(page, name).click()


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def wait_for_value(page, predicate, timeout=8000):
    # Firefox can reject Playwright's eval-based wait_for_function under our
    # production CSP. Read the same values without weakening browser policy.
    deadline = time.monotonic() + timeout / 1000
    while not page.evaluate(predicate):
        if time.monotonic() >= deadline:
            raise AssertionError(f"Timed out waiting for {predicate}")
        page.wait_for_timeout(60)


def field(page, name, value):
    tag(page, name).wait_for()
    # WebKit can dispatch keyboard events before the Flutter dialog animation finishes.
    if page.context.browser.browser_type.name == "webkit":
        page.wait_for_timeout(350)
    click(page, name)
    wait_for_value(
        page,
        """() => {
        let current=document.activeElement;
        while(current?.shadowRoot?.activeElement)current=current.shadowRoot.activeElement;
        return ["INPUT","TEXTAREA"].includes(current?.tagName);
    }""",
        timeout=4000,
    )
    if page.context.browser.browser_type.name == "webkit":
        page.wait_for_timeout(220)
        page.keyboard.press("Control+a")
        page.keyboard.type(value, delay=40)
        page.wait_for_timeout(150)
    else:
        page.keyboard.press("Control+a")
        page.keyboard.insert_text(value)
    page.keyboard.press("Tab")


def watch(page, errors):
    page.set_default_timeout(16000)
    page.on("pageerror", lambda exc: errors.append(str(exc)[:500]) if len(errors) < 6 else None)

    def log(msg):
        if (
            msg.type == "error"
            and not msg.text.startswith("Failed to load resource")
            and len(errors) < 6
        ):
            errors.append(msg.text[:500])

    page.on("console", log)


def login(page, origin, login_id, password):
    page.goto(origin)
    field(page, "login-id", login_id)
    expect(tag(page, "demo-employee")).to_have_count(0)
    field(page, "password", password)
    click(page, "sign-in")


def setup_manager(manager, origin):
    login(manager, origin, "MGR-01", OWNER)
    expect(tag(manager, "live")).to_contain_text("Live", timeout=15000)
    click(manager, "add-store")
    field(manager, "store-name", "Jubilee Hills")
    field(manager, "address", "Road No. 36, Hyderabad")
    click(manager, "locate")
    expect(body(manager)).to_contain_text("Accuracy")
    click(manager, "radius-50")
    click(manager, "admin-save")
    click(manager, "add-employee")
    field(manager, "employee-name", "Demo Employee")
    field(manager, "employee-id", "EMP-25")
    click(manager, "admin-save")
    return read_secret(manager)


def read_secret(manager, *, code=False):
    secret = tag(manager, "secret-value")
    secret.wait_for()
    # Keep even these disposable passwords off the operating system clipboard.
    manager.evaluate("""() => {
        window.copied=null;
        Object.defineProperty(navigator, 'clipboard', {configurable:true, value:{
          writeText: async v=>{window.copied=v}
        }});
    }""")
    button(manager, "Copy").click()
    wait_for_value(manager, "() => window.copied !== null")
    temp = manager.evaluate(
        "() => {const v=window.copied;delete window.copied;delete navigator.clipboard;return v;}"
    )
    if code:
        assert temp and len(temp) == 8 and temp.isdigit(), "A valid enrollment code was not displayed"
    else:
        assert temp and 12 <= len(temp) <= 80, "Temporary password was not displayed"
    click(manager, "secret-done")
    return temp


# A test-only camera stream generated from an existing public tracking sample.
# The browser, HTTPS requests, face models and database all run without stubs.
CAMERA = """async samples=>{
    // Drive a continuous sensor update through the active watcher. Changing
    // Playwright's location override disconnects Chromium's sensor first.
    const geo=navigator.geolocation;
    const start=geo.watchPosition.bind(geo), stop=geo.clearWatch.bind(geo);
    const listeners=new Map();
    geo.watchPosition=(ok,error,options)=>{
        const id=start(ok,error,options);
        listeners.set(id,{ok,error});
        return id;
    };
    geo.clearWatch=id=>{listeners.delete(id);stop(id)};
    window.sendLocation=coords=>{
        if(listeners.size!==1)throw Error("Expected one active location watcher");
        for(const {ok,error} of listeners.values()){
            if(coords)ok({coords,timestamp:Date.now()});
            else error({code:2});
        }
    }
    window.sensorCount=()=>listeners.size;
    const sources={};
    for (const [id,jpeg] of Object.entries(samples)) {
        const img=new Image();
        img.src="data:image/jpeg;base64,"+jpeg;
        await img.decode();
        sources[id]=img;
    }
    window.calls=0;
    window.mode="blank";
    window.tracks=[];
    window.poses=[306,441,510];
    Object.defineProperty(navigator.mediaDevices,"getUserMedia",{configurable:true,value:async constraints=>{
        window.calls++;
        if(window.mode==="denied")throw new DOMException("Test denial","NotAllowedError");
        if(constraints.audio || constraints.video.facingMode.ideal!=="user")throw Error("Camera constraints");
        const target=document.createElement("canvas");
        target.width=target.height=480;
        const context=target.getContext("2d");
        const draw=()=>{
            if(window.mode==="blank") {context.fillRect(0,0,480,480);return;}
            const guide=document.querySelector('[flt-semantics-identifier^="guide-"]')?.getAttribute('flt-semantics-identifier');
            let sample=window.poses[0];
            if(window.mode==="other")sample=0;
            if(window.mode==="live" && guide==="guide-left")sample=-window.poses[1];
            if(window.mode==="live" && guide==="guide-right")sample=window.poses[1];
            if(window.mode==="live" && guide==="guide-return")sample=window.poses[2];
            context.drawImage(sources[sample],0,0);
        };
        draw();
        const stream=target.captureStream(15);
        const track=stream.getVideoTracks()[0];
        window.tracks.push(track);
        const tick=setInterval(()=>{if(track.readyState==="ended")clearInterval(tick);else draw();},60);
        return stream;
    }});
}"""


def begin(page, mode, setup=True, poses=None):
    page.evaluate("(v)=>{window.mode=v}", mode)
    if poses:
        page.evaluate("(p)=>{window.poses=p}", poses)
    click(page, "capture")
    if setup:
        expect(button(page, "Check location")).to_be_disabled()
        click(page, "consent")
        click(page, "continue")


def dialog(page, title):
    try:
        expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible(timeout=22000)
    except AssertionError:
        print("Unexpected screen", body(page).inner_text()[:500], flush=True)
        raise


def finish(page):
    dlg = page.get_by_role("dialog")
    if tag(page, "finish").count():
        click(page, "finish")
    elif tag(page, "close-error").count():
        click(page, "close-error")
    else:
        button(page, "Close").first.click()
    expect(dlg).to_have_count(0)
    wait_for_value(page, "() => window.tracks.every(t=>t.readyState==='ended')")
    assert page.evaluate("() => !window.sensorCount || window.sensorCount()===0")


def reload_open_shift(page, origin):
    # A full reload reinitializes Flutter and its accessibility tree. Check the
    # server result on that reload independently from the button's rendering.
    with page.expect_response(origin + "/api/state", timeout=20000) as refreshed:
        page.reload()
    assert refreshed.value.ok
    saved = refreshed.value.json()
    assert saved["next"] == "out"
    assert len(saved["shifts"]) == 1 and saved["shifts"][0]["ended"] is None
    expect(tag(page, "capture")).to_contain_text("Check out", timeout=15000)
    print("OK: reload returned one open shift and offered check-out", flush=True)


def final_reading(page, ctx):
    # Playwright emits a single location with a frozen timestamp. Deliver a second
    # sample at the end of the movement, like a phone with an active GPS sensor.
    dialog(page, "Face forward again")
    page.evaluate("p=>window.sendLocation(p)", {**PIN, "latitude": PIN["latitude"] + 0.000002})


def verify(page, manager, ctx, origin, app, samples):
    temp = setup_manager(manager, origin)
    login(page, origin, "EMP-25", temp)
    field(page, "current", temp)
    field(page, "new", PASSWORD)
    field(page, "repeat", PASSWORD)
    click(page, "save-password")
    expect(tag(page, "capture")).to_be_visible(timeout=11000)
    expect(body(page)).to_contain_text("50 m")
    has_camera = page.evaluate("typeof navigator.mediaDevices?.getUserMedia === 'function'")
    if has_camera:
        page.evaluate(CAMERA, samples)
    else:
        page.evaluate("window.calls=0;window.tracks=[]")
    print("OK: secure manager provisioning, GPS pin, password setup", flush=True)
    page.evaluate("""()=>{
        const g=navigator.geolocation;
        window.savedGPS=g.getCurrentPosition.bind(g);
        g.getCurrentPosition=(onOK,onErr)=>onErr({code:1});
    }""")
    begin(page, "blank")
    dialog(page, "Location access needed")
    assert page.evaluate("window.calls") == 0
    finish(page)
    page.evaluate("navigator.geolocation.getCurrentPosition=window.savedGPS;void 0")
    ctx.set_geolocation(OUTSIDE)
    begin(page, "blank")
    dialog(page, "Outside the store radius")
    assert page.evaluate("window.calls") == 0
    if page.context.browser.browser_type.name == "chromium":
        page.screenshot(path=FOLDER / "blocked.png")
    finish(page)
    ctx.set_geolocation({**PIN, "accuracy": 65})
    begin(page, "blank")
    dialog(page, "GPS needs a better fix")
    assert page.evaluate("window.calls") == 0
    finish(page)
    print("OK: rejected outside and inaccurate GPS before requesting camera", flush=True)
    ctx.set_geolocation(PIN)
    begin(page, "denied")
    if not has_camera:
        dialog(page, "Camera access needed")
        with app.state.db.connection() as c:
            assert c.execute("SELECT count(*) FROM shifts").fetchone()[0] == 0
            assert not c.execute("SELECT count(*) FROM people WHERE face IS NOT NULL").fetchone()[0]
        print(
            "OK: no media API in this browser build, access blocked. Camera stream checks unavailable.",
            flush=True,
        )
        return
    dialog(page, "Camera access needed")
    finish(page)
    ctx.set_geolocation(PIN)
    begin(page, "blank")
    expect(body(page)).to_contain_text("good light", timeout=9000)
    button(page, "Cancel").click()
    wait_for_value(page, "() => window.tracks.every(t=>t.readyState==='ended')")
    ctx.set_geolocation(PIN)
    begin(page, "blank")
    expect(body(page)).to_contain_text("good light", timeout=9000)
    page.evaluate("window.sendLocation(null)")
    dialog(page, "Location unavailable")
    finish(page)
    ctx.set_geolocation(PIN)
    begin(page, "blank")
    expect(body(page)).to_contain_text("good light", timeout=9000)
    page.evaluate("p=>window.sendLocation(p)", OUTSIDE)
    dialog(page, "Outside the store radius")
    finish(page)
    print("OK: camera denial, missing face, cancellation, movement outside during capture", flush=True)
    ctx.set_geolocation(PIN)
    begin(page, "still")
    dialog(page, "Live camera required")
    finish(page)
    ctx.set_geolocation(PIN)
    begin(page, "live", poses=[306, 441, 510])
    final_reading(page, ctx)
    dialog(page, "Face setup complete")
    finish(page)
    expect(body(manager)).to_contain_text("Face enrolled")
    expect(tag(page, "capture")).to_contain_text("Check in")
    print("OK: static image rejected, live sequence enrolled, manager updated", flush=True)
    ctx.set_geolocation(PIN)
    begin(page, "other", False)
    dialog(page, "Face didn’t match")
    finish(page)
    with app.state.db.connection() as c:
        assert c.execute("SELECT count(*) FROM shifts").fetchone()[0] == 0
    ctx.set_geolocation(PIN)
    begin(page, "live", False, [315, 438, 513])
    final_reading(page, ctx)
    dialog(page, "Checked in")
    finish(page)
    expect(body(manager)).to_contain_text("Checked in")
    expect(tag(page, "capture")).to_contain_text("Check out")
    reload_open_shift(page, origin)
    page.evaluate(CAMERA, samples)
    ctx.set_geolocation(PIN)
    begin(page, "live", False, [309, 483, 501])
    final_reading(page, ctx)
    dialog(page, "Checked out")
    finish(page)
    expect(body(manager)).to_contain_text("Checked out")
    print(
        "OK: mismatch rejected, matched check-in, reload, matched check-out and live updates", flush=True
    )
    click(manager, "nav-3")
    expect(body(manager)).to_contain_text("Demo Employee")
    with manager.expect_download() as pending:
        click(manager, "download")
    csv = pending.value.path().read_text(encoding="utf-8-sig")
    assert "EMP-25" in csv and "Demo Employee" in csv
    page.get_by_text("History", exact=False).last.click()
    expect(body(page)).to_contain_text("Shift history")
    expect(body(page)).to_contain_text("Jubilee Hills")
    click(manager, "nav-1")
    manager.locator('[flt-semantics-identifier^="employee-"]').first.click()
    click(manager, "action-reset_face")
    field(manager, "manager-password", OWNER)
    # This operation verifies the manager password and hashes a fresh
    # credential. Check the actual response before looking for the dialog.
    with manager.expect_response("**/api/employees/*", timeout=20000) as saved:
        click(manager, "admin-save")
    assert saved.value.status == 200, saved.value.status
    expect(tag(manager, "secret-value")).to_be_visible()
    expect(tag(page, "login-id")).to_be_visible(timeout=14000)
    with app.state.db.connection() as c:
        assert c.execute("SELECT face FROM people WHERE role='employee'").fetchone()[0] is None
        assert c.execute("SELECT count(*) FROM shifts WHERE ended IS NOT NULL").fetchone()[0] == 1
    print(
        "OK: history, CSV, manager reauthentication, enrollment deletion, live session revocation",
        flush=True,
    )


def main():
    engine = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    vision = Vision(2)
    samples = {str(n): encode(f) for n, f in frames(vision).items()}
    errors = []
    with local_server(vision) as (origin, app), sync_playwright() as playwright:
        browser = getattr(playwright, engine).launch(headless=True)
        try:

            def context(w, h):
                ctx = browser.new_context(
                    viewport={"width": w, "height": h},
                    ignore_https_errors=True,
                    permissions=["geolocation"],
                    geolocation=PIN,
                    locale="en-IN",
                    reduced_motion="reduce",
                )
                if engine in ("webkit", "firefox"):
                    # Playwright 1.58's Windows WebKit override uses microseconds.
                    # Its Firefox override reports the mocked point 24 hours ahead.
                    # Normalize those test-only sensor timestamps, never the app.
                    ctx.add_init_script("""(() => {
                      const geo=navigator.geolocation;
                      for (const name of ["watchPosition","getCurrentPosition"]) {
                        const orig=geo[name].bind(geo);
                        geo[name]=(cb,...rest)=>orig(p=>{
                          let stamp=p.timestamp>1e14?p.timestamp/1000:p.timestamp;
                          if(Math.abs(stamp-Date.now()-86400000)<120000)stamp-=86400000;
                          cb({coords:p.coords,timestamp:stamp});
                        },...rest);
                      }
                    })()""")
                return ctx

            ctx = context(390, 844)
            page = ctx.new_page()
            manager = context(1280, 920).new_page()
            for p in (page, manager):
                watch(p, errors)
            try:
                verify(page, manager, ctx, origin, app, samples)
            except Exception:
                for name, tab in [("manager", manager), ("worker", page)]:
                    if not tab.is_closed() and not tag(tab, "secret-value").count():
                        tab.screenshot(path=FOLDER / f"failure-{engine}-{name}.png", timeout=4000)
                print("Browser errors", errors[:3], flush=True)
                raise
            assert not errors, errors
        finally:
            for ctx in list(browser.contexts):
                for tab in ctx.pages:
                    if not tab.is_closed():
                        tab.goto("about:blank", wait_until="commit")
                ctx.close()
            browser.close()


if __name__ == "__main__":
    main()
