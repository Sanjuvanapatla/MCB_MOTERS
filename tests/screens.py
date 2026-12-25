"""Check the compiled Flutter app in clean, disposable browser sessions."""

import sys

from playwright.sync_api import expect, sync_playwright

from shiftpin.vision import Vision

from .browser import body, button, click, local_server, tag, watch
from .media import FOLDER


def save(page, engine, name):
    page.wait_for_timeout(440)
    # Flutter's invisible accessibility paragraphs can extend past the body.
    # Assert the actual scrolling viewport and every visible control instead.
    assert page.evaluate("document.scrollingElement.scrollWidth <= innerWidth"), name
    assert page.locator("flutter-view").evaluate("v=>v.getBoundingClientRect().width <= innerWidth+1")
    clipped = page.locator("[flt-semantics-identifier]").evaluate_all("""els=>els.filter(e=>{
        const r=e.getBoundingClientRect();
        return r.width>0 && r.top<innerHeight && r.bottom>0 && (r.left < -1 || r.right>innerWidth+1)
    }).map(e=>e.getAttribute("flt-semantics-identifier"))""")
    assert not clipped, (name, clipped)
    if name.startswith("today"):
        box = tag(page, "capture").bounding_box()
        assert (
            box
            and box["y"] >= 0
            and box["x"] >= 0
            and box["x"] + box["width"] <= page.viewport_size["width"] + 1
        ), (name, box)
    page.screenshot(path=FOLDER / f"{engine}-{name}.png", caret="initial")


def exercise(page, origin, width, engine):
    page.goto(origin)
    expect(tag(page, "demo-employee")).to_be_visible(timeout=20000)
    save(page, engine, f"login-{width}")
    click(page, "demo-employee")
    expect(tag(page, "capture")).to_be_visible()
    expect(body(page)).to_contain_text("Set up face verification")
    save(page, engine, f"today-{width}")
    click(page, "capture")
    expect(tag(page, "consent")).to_be_visible()
    expect(button(page, "Check location")).to_be_disabled()
    save(page, engine, f"consent-{width}")
    button(page, "Close").click()
    expect(tag(page, "capture")).to_be_visible()
    click(page, "switch-role")
    expect(tag(page, "live")).to_contain_text("Live", timeout=12000)
    save(page, engine, f"manager-{width}")
    for index, name, ready in [
        (3, "Reports", "download"),
        (1, "Team", "search"),
        (2, "Stores", "add-store"),
    ]:
        if width > 855:
            click(page, f"nav-{index}")
        else:
            page.get_by_role("tab", name=name, exact=True).click()
        expect(tag(page, ready)).to_be_visible()
        save(page, engine, f"{name.lower()}-{width}")
    button(page, "Edit store").first.click()
    expect(tag(page, "coordinate-pair")).to_be_visible()
    save(page, engine, f"pin-{width}")


def main():
    engine = sys.argv[1] if len(sys.argv) > 1 else "chromium"
    errors = []
    FOLDER.mkdir(exist_ok=True)
    with local_server(Vision(1), mode="demo") as (origin, _), sync_playwright() as p:
        browser = getattr(p, engine).launch()
        try:
            for width, height in [(1366, 860), (390, 844), (320, 675), (820, 1100)]:
                context = browser.new_context(
                    viewport={"width": width, "height": height},
                    locale="en-IN",
                    reduced_motion="reduce",
                    color_scheme="light",
                )
                page = context.new_page()
                watch(page, errors)
                try:
                    exercise(page, origin, width, engine)
                    assert not errors, errors
                except Exception:
                    if not page.is_closed():
                        page.screenshot(
                            path=FOLDER / f"layout-failure-{engine}-{width}.png", timeout=4000
                        )
                    raise
                finally:
                    context.close()
                print(f"{engine} passed eight views at {width} x {height}", flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
