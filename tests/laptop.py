"""End-to-end rehearsal on a disposable process. No laptop hardware is accessed."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from laptop import running
from shiftpin.models import ROOT
from shiftpin.vision import Vision

from .browser import (
    CAMERA,
    OUTSIDE,
    begin,
    body,
    button,
    click,
    dialog,
    finish,
    reload_open_shift,
    tag,
    watch,
)
from .media import FOLDER, encode, frames


@contextmanager
def practice():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    marker = ROOT / "var" / "laptop" / f"stop-{port}"
    assert not marker.exists()
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp, SHIFTPIN_DATA=str(Path(tmp) / "operator"))
        cmd = [sys.executable, "laptop.py", "--port", str(port)]
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env)
        try:
            for _ in range(90):
                assert proc.poll() is None
                if running(origin):
                    break
                time.sleep(0.08)
            else:
                raise RuntimeError("Test server did not start")
            assert len(list(Path(tmp).glob("shiftpin-test-*/attendance.sqlite3"))) == 1
            assert not (Path(tmp) / "operator").exists()
            assert not list(Path(tmp).rglob("*.key"))
            yield origin
            assert proc.wait(timeout=15) == 0
            assert not list(Path(tmp).glob("shiftpin-test-*"))
            print("OK: clean exit removed the disposable database and all temporary assets", flush=True)
        finally:
            if proc.poll() is None:
                subprocess.run([*cmd, "--stop"], cwd=ROOT, check=True)
                proc.wait(timeout=15)
            marker.unlink(missing_ok=True)


def verify(page, manager, origin, samples):
    page.goto(origin)
    expect(tag(page, "capture")).to_contain_text("Set up my face")
    expect(body(page)).to_contain_text("Simulated location")
    page.evaluate(CAMERA, samples)
    page.screenshot(path=FOLDER / "laptop-home.png")
    for width in (1280, 1024, 941, 820, 390, 320):
        page.set_viewport_size({"width": width, "height": 740})
        page.wait_for_timeout(250)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
    page.set_viewport_size({"width": 1366, "height": 768})
    tag(page, "capture").click()
    expect(body(page)).to_contain_text("simulated distance")
    expect(button(page, "Check location")).to_be_disabled()
    page.screenshot(path=FOLDER / "laptop-setup.png")
    finish(page)
    for mode, expected, status, distance in (
        ("outside", "Outside the store radius", 403, 150),
        ("weak", "GPS needs a better fix", 409, 8),
        ("device", "Outside the store radius", 403, 222.4),
    ):
        click(page, f"test-{mode}")
        if mode == "device":
            page.context.set_geolocation(OUTSIDE)
        with page.expect_response("**/api/challenges") as response:
            begin(page, "blank")
        assert response.value.status == status, (
            mode,
            response.value.status,
            response.value.json().get("code"),
        )
        assert response.value.json()["distance"] == distance
        dialog(page, expected)
        assert page.evaluate("window.calls") == 0
        if mode == "outside":
            page.screenshot(path=FOLDER / "laptop-out.png")
        finish(page)
    print(
        "OK: outside, inaccurate and separately supplied device readings blocked before camera",
        flush=True,
    )
    click(page, "test-inside")
    begin(page, "denied")
    dialog(page, "Camera access needed")
    finish(page)
    manager.goto(origin)
    manager.get_by_role("button", name="Manager demo", exact=True).click()
    expect(tag(manager, "live")).to_contain_text("Live")
    begin(page, "live", poses=[306, 441, 510])
    dialog(page, "Face setup complete")
    finish(page)
    expect(body(manager)).to_contain_text("Face enrolled")
    begin(page, "other", False)
    dialog(page, "Face didn’t match")
    finish(page)
    assert page.request.get(origin + "/api/state").json()["shifts"] == []
    begin(page, "live", False, [315, 438, 513])
    dialog(page, "Checked in")
    finish(page)
    expect(body(manager)).to_contain_text("Checked in")
    reload_open_shift(page, origin)
    page.evaluate(CAMERA, samples)
    click(page, "test-outside")
    begin(page, "blank", False)
    dialog(page, "Outside the store radius")
    finish(page)
    assert page.evaluate("window.calls") == 0
    click(page, "test-inside")
    begin(page, "live", False, [309, 483, 501])
    dialog(page, "Checked out")
    finish(page)
    expect(body(manager)).to_contain_text("Checked out")
    shifts = page.request.get(origin + "/api/state").json()["shifts"]
    assert len(shifts) == 1 and shifts[0]["in_distance"] == shifts[0]["out_distance"] == 8
    print("OK: denial, enrollment, mismatch, matched check-in and check-out, live updates", flush=True)
    manager.close()
    click(page, "end-test")
    button(page, "Cancel").click()
    expect(tag(page, "capture")).to_be_visible()
    click(page, "end-test")
    button(page, "End test").click()
    page.wait_for_url("about:blank")


def main():
    samples = {str(n): encode(f) for n, f in frames(Vision(1)).items()}
    with practice() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(
                viewport={"width": 1366, "height": 768},
                permissions=["geolocation"],
                geolocation=OUTSIDE,
                reduced_motion="reduce",
            )
            manager = browser.new_page(reduced_motion="reduce")
            errors = []
            for tab in (page, manager):
                watch(tab, errors)
            try:
                verify(page, manager, origin, samples)
            except Exception:
                print("Browser errors", errors[:3], flush=True)
                if not page.is_closed() and page.url.startswith(origin):
                    page.screenshot(path=FOLDER / "laptop-failure.png", timeout=4000)
                raise
            assert not errors, errors
        finally:
            browser.close()


if __name__ == "__main__":
    main()
