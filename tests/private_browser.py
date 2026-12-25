"""Production web bundle over local HTTPS with disposable users and no external calls."""

from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from shiftpin.vision import Vision

from .browser import (
    OWNER,
    PASSWORD,
    PIN,
    body,
    button,
    click,
    field,
    local_server,
    login,
    read_secret,
    setup_manager,
    tag,
    watch,
)
from .media import FOLDER
from .test_managed import FixtureProvider


def action(manager, op):
    manager.locator('[flt-semantics-identifier^="employee-"]').first.click()
    click(manager, "action-" + op)


def reauthenticate(manager):
    field(manager, "manager-password", OWNER)
    click(manager, "admin-save")


def verify(manager, page, origin, app):
    # The test fixture only declares availability. No real cloud is called.
    app.state.mobile.cloud = FixtureProvider()
    response = page.request.get(origin + "/")
    assert response.ok
    assert "camera=()" in response.headers["permissions-policy"]
    assert "max-age" in response.headers["strict-transport-security"]
    assert page.request.get(origin + "/laptop-status").status == 404
    temp = setup_manager(manager, origin)
    login(page, origin, "EMP-25", temp)
    field(page, "current", temp)
    field(page, "new", PASSWORD)
    field(page, "repeat", PASSWORD)
    click(page, "save-password")
    expect(body(page)).to_contain_text("Use the ShiftPin app", timeout=12000)
    expect(tag(page, "capture")).to_have_count(0)
    expect(tag(page, "test-inside")).to_have_count(0)
    expect(tag(page, "switch-role")).to_have_count(0)
    assert app.state.mobile.cloud.opens == 0
    print("OK: production HTTPS, onboarding, no demo, test controls or browser capture", flush=True)

    click(manager, "nav-1")
    action(manager, "approve")
    expect(button(manager, "Approve enrollment")).to_be_disabled()
    click(manager, "confirmed")
    reauthenticate(manager)
    code = read_secret(manager, code=True)
    assert code not in str(manager.request.get(origin + "/api/state").json())
    with app.state.db.connection() as db:
        grant = db.execute("SELECT * FROM enrollment_grants").fetchone()
        assert grant and len(grant["digest"]) == 32 and grant["digest"] != code.encode()
    print(
        "OK: in-person manager approval required, one-time code shown and kept out of state", flush=True
    )

    click(manager, "nav-2")
    click(manager, "edit-store-1")
    field(manager, "coordinate-pair", "17.430612, 78.408588")
    expect(body(manager)).to_contain_text("Coordinates copied")
    click(manager, "radius-100")
    reauthenticate(manager)
    expect(body(page)).to_contain_text("100 m radius", timeout=12000)
    saved = manager.request.get(origin + "/api/state").json()["stores"][0]
    assert saved["radius"] == 100 and abs(saved["lat"] - 17.430612) < 1e-7
    assert abs(saved["lon"] - 78.408588) < 1e-7
    click(manager, "add-store")
    field(manager, "store-name", "Second store")
    field(manager, "address", "A different address")
    field(manager, "coordinate-pair", "17.433333,78.409999")
    click(manager, "admin-save")
    expect(body(manager)).to_contain_text("Second store", timeout=12000)
    click(manager, "nav-1")
    field(manager, "search", "EMP-25")
    action(manager, "transfer")
    expect(body(manager)).to_contain_text("Second store")
    reauthenticate(manager)
    expect(tag(page, "login-id")).to_be_visible(timeout=16000)
    login(page, origin, "EMP-25", PASSWORD)
    expect(body(page)).to_contain_text("Second store", timeout=12000)
    print(
        "OK: map coordinate paste, reauthentication, changed radius delivered live, store reassignment",
        flush=True,
    )

    action(manager, "disable")
    reauthenticate(manager)
    expect(tag(page, "login-id")).to_be_visible(timeout=16000)
    action(manager, "restore")
    reauthenticate(manager)
    fresh = read_secret(manager)
    assert fresh != temp
    login(page, origin, "EMP-25", fresh)
    expect(tag(page, "current")).to_be_visible()
    assert app.state.mobile.cloud.opens == 0
    with app.state.db.connection() as db:
        for table in ("enrollment_grants", "device_bindings", "shifts"):
            assert db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0] == 0
    print("OK: disabling access revokes sessions, restore requires a fresh password", flush=True)


def main(server=local_server):
    errors = []
    with (
        patch("shiftpin.api.Policy.from_env", return_value=None),
        server(Vision(1), mode="production") as (origin, app),
        sync_playwright() as pw,
    ):
        browser = pw.chromium.launch()
        try:
            manager, page = [
                browser.new_page(
                    viewport={"width": w, "height": h},
                    ignore_https_errors=True,
                    permissions=["geolocation"],
                    geolocation=PIN,
                    locale="en-IN",
                    reduced_motion="reduce",
                )
                for w, h in [(1320, 1040), (390, 844)]
            ]
            for p in (manager, page):
                watch(p, errors)
                p.on(
                    "request",
                    lambda req: (
                        errors.append("Unexpected external request")
                        if req.url.startswith("http") and not req.url.startswith(origin + "/")
                        else None
                    ),
                )
            try:
                verify(manager, page, origin, app)
                assert not errors, errors
            except Exception:
                print("Browser errors", errors[:3], flush=True)
                for name, tab in [("manager", manager), ("staff", page)]:
                    if not tag(tab, "secret-value").count():
                        tab.screenshot(path=FOLDER / f"production-failure-{name}.png", timeout=5000)
                raise
        finally:
            browser.close()


if __name__ == "__main__":
    main()
