"""Browser layout regression: real HTML/CSS with simulated long settings.

Run in a development/CI environment with Playwright and Chromium installed.
No model, backend, database, or production dependency is required.
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
VIEWPORTS = ((1366, 768), (1280, 600), (1024, 400),
             (390, 844), (360, 480), (320, 360))


def run():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for width, height in VIEWPORTS:
                page = browser.new_page(viewport={"width": width, "height": height})
                try:
                    def serve(route):
                        url = route.request.url.split("?", 1)[0]
                        if url.endswith("/assets/style.css"):
                            route.fulfill(path=str(FRONTEND / "assets" / "style.css"),
                                          content_type="text/css; charset=utf-8")
                        elif url.endswith("/assets/alexia-logo.svg"):
                            route.fulfill(path=str(FRONTEND / "assets" / "alexia-logo.svg"),
                                          content_type="image/svg+xml")
                        elif url.endswith("/assets/app.js"):
                            # This is a layout test, not an API/session integration test.
                            route.fulfill(body="", content_type="application/javascript")
                        elif url == "http://alexia.test/":
                            route.fulfill(path=str(FRONTEND / "index.html"),
                                          content_type="text/html; charset=utf-8")
                        else:
                            route.abort()

                    page.route("**/*", serve)
                    page.goto("http://alexia.test/")
                    assert page.locator(".logo img, .welcome-mark img").count() == 2
                    page.wait_for_function("""() =>
                        [...document.querySelectorAll('.logo img, .welcome-mark img')]
                            .every(img => img.complete && img.naturalWidth > 0)
                    """)
                    assert page.locator('link[rel="icon"]').get_attribute("href") == "/assets/alexia-logo.svg"
                    page.evaluate("""() => {
                        const activity = document.createElement('div');
                        activity.className = 'activity-indicator';
                        const mark = document.createElement('span');
                        mark.className = 'activity-spinner';
                        activity.append(mark);
                        document.body.append(activity);
                    }""")
                    assert page.locator(".activity-spinner").evaluate(
                        "el => getComputedStyle(el).animationName") == "none"
                    page.locator(".activity-indicator").evaluate(
                        "el => el.classList.add('is-visible')")
                    assert page.locator(".activity-spinner").evaluate(
                        "el => getComputedStyle(el).animationName") == "alexia-brand-breathe"
                    page.emulate_media(reduced_motion="reduce")
                    assert page.locator(".activity-spinner").evaluate(
                        "el => getComputedStyle(el).animationName") == "none"
                    page.locator(".activity-indicator").evaluate("el => el.remove()")
                    page.evaluate("""() => {
                        document.getElementById('session-overlay').classList.add('hidden');
                        document.getElementById('settings-panel').classList.remove('hidden');
                        document.querySelectorAll('#settings-content details').forEach(d => d.open = true);
                        const list = document.getElementById('learning-lessons');
                        for (let i = 0; i < 20; i++) {
                            const item = document.createElement('li');
                            item.textContent = 'Orientação aprendida ' + i + ' — conteúdo adicional';
                            list.append(item);
                        }
                    }""")
                    state = page.evaluate("""() => {
                        const body = document.getElementById('settings-content');
                        const rect = id => {
                            const r = document.getElementById(id).getBoundingClientRect();
                            return {top:r.top, bottom:r.bottom, left:r.left, right:r.right};
                        };
                        const before = rect('save-settings');
                        const closeBefore = rect('close-settings');
                        body.scrollTop = body.scrollHeight;
                        return {before, closeBefore, after:rect('save-settings'),
                            closeAfter:rect('close-settings'), body:rect('settings-content'),
                            last:body.lastElementChild.getBoundingClientRect().bottom,
                            scrollTop:body.scrollTop, scrollHeight:body.scrollHeight,
                            clientHeight:body.clientHeight, scrollWidth:body.scrollWidth,
                            clientWidth:body.clientWidth};
                    }""")
                    label = f"{width}x{height}"
                    for key in ("before", "after", "closeBefore", "closeAfter"):
                        rect = state[key]
                        assert rect["top"] >= 0 and rect["bottom"] <= height, (label, key, state)
                        assert rect["left"] >= 0 and rect["right"] <= width, (label, key, state)
                    assert state["before"] == state["after"], (label, "save moved", state)
                    assert state["closeBefore"] == state["closeAfter"], (label, "close moved", state)
                    assert state["clientHeight"] > 0, (label, state)
                    assert state["scrollHeight"] > state["clientHeight"], (label, state)
                    assert state["scrollTop"] > 0, (label, state)
                    assert state["last"] <= state["body"]["bottom"] + 2, (label, state)
                    assert state["scrollWidth"] <= state["clientWidth"] + 1, (label, state)
                    page.locator("#save-settings").click(trial=True, timeout=3000)
                    page.locator("#close-settings").click(trial=True, timeout=3000)
                    print(f"PASS settings layout {label}: actions visible, content scrolls")
                finally:
                    page.close()
        finally:
            browser.close()


if __name__ == "__main__":
    run()
