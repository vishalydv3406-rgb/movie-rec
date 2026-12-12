"""Capture only the local guest screens in a clean, headless test profile."""

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


def capture(port: int):
    folder = Path("docs/screenshots")
    folder.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 940}, device_scale_factor=1)
        page.set_default_timeout(40000)
        # Exercise bundled fallback artwork and keep the snapshots offline.
        page.route("https://image.tmdb.org/**", lambda route: route.abort())
        for name, heading in [
            ("archive", "The film archive"),
            ("personal", "Which film do you love?"),
            ("planner", "Movie night"),
        ]:
            page.goto(f"http://127.0.0.1:{port}/?view={name}")
            page.get_by_text(heading, exact=True).first.wait_for()
            if name == "personal":
                page.get_by_role("button", name="♥ Love", exact=True).first.click()
                page.get_by_text("Mystery screening", exact=True).wait_for()
            if name == "planner":
                page.set_viewport_size({"width": 1360, "height": 1690})
                page.get_by_text("Optimized programme", exact=True).first.click()
                page.get_by_text("min to spare", exact=False).first.wait_for()
            page.wait_for_timeout(800)
            assert page.locator('[data-testid="stException"]').count() == 0
            page.screenshot(path=folder / f"{name}.png", animations="disabled")
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8501)
    capture(parser.parse_args().port)
