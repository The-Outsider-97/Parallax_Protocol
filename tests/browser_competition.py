"""Actual browser and HTTP host acceptance; optional genuine PvS run."""
import argparse
from pathlib import Path
import os
import secrets
import tempfile
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from app.runtime import ParallaxApplication
from app.server import ParallaxServer
from core.rules import compare_missions
from services.replay import restore_replay


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slai-checkout", type=Path)
    parser.add_argument("--slai-python", type=Path)
    args = parser.parse_args()
    if (args.slai_checkout is None) != (args.slai_python is None):
        parser.error("Supply both SLAI paths or neither.")
    with tempfile.TemporaryDirectory() as root:
        with ParallaxApplication(data_dir=Path(root), slai_checkout=args.slai_checkout,
                                 slai_python=args.slai_python) as app:
            server = ParallaxServer(app, token=secrets.token_urlsafe(32))
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as p:
                    launch = {"headless": True}
                    if os.environ.get("PARALLAX_BROWSER_EXECUTABLE"):
                        launch["executable_path"] = os.environ["PARALLAX_BROWSER_EXECUTABLE"]
                    browser = p.chromium.launch(**launch)
                    for mode in ("PvN", "PvS") if args.slai_checkout else ("PvN",):
                        context = browser.new_context(accept_downloads=True)
                        page = context.new_page()
                        errors = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.goto(server.launch_url)
                        page.get_by_role("link", name="Parallel Operations — PvN, PvS, NvS, SvS").click()
                        expect(page.locator("#create")).to_be_enabled()
                        page.locator("#scenario").select_option("kappa-01")
                        page.locator("#mode").select_option(mode)
                        page.locator("#create").click()
                        expect(page.locator("#mission")).to_be_visible(timeout=30000)
                        expect(page.locator("#step")).to_be_enabled()
                        mid = page.evaluate("sessionStorage.getItem('parallax.parallel.pp-parallel-1.active')")
                        assert mid
                        expect(page.locator("#result")).to_be_hidden()
                        page.locator("#forecast").click()
                        expect(page.locator("#projection")).to_contain_text("samples", timeout=30000)
                        expect(page.locator("#step")).to_be_enabled()
                        # A real successful HTTP mutation loses its response.
                        def drop(route):
                            response = route.fetch(timeout=300000)
                            assert response.ok
                            route.abort()
                        page.route("**/api/v1/competitions/*/step", drop, times=1)
                        page.locator("#step").click()
                        expect(page.locator("#pending")).to_be_visible(timeout=300000)
                        expect(page.locator("#retry")).to_be_enabled(timeout=300000)
                        assert app.competition_view(mid)["revision"] == 1
                        page.reload()
                        expect(page.locator("#retry")).to_be_enabled()
                        page.locator("#retry").click()
                        expect(page.locator("#pending")).to_be_hidden(timeout=300000)
                        expect(page.locator("#step")).to_be_enabled(timeout=300000)
                        assert app.competition_view(mid)["revision"] == 1
                        for _ in range(200):
                            if page.locator("#result").is_visible():
                                break
                            expect(page.locator("#step")).to_be_enabled(timeout=300000)
                            page.locator("#step").click()
                            expect(page.locator("#pending")).to_be_hidden(timeout=300000)
                            page.wait_for_function("() => !document.getElementById('step').disabled || !document.getElementById('result').hidden", timeout=300000)
                        expect(page.locator("#result")).to_be_visible(timeout=300000)
                        states = []
                        for side in ("left", "right"):
                            with page.expect_download() as downloaded:
                                page.locator("#replay-"+side).click()
                            raw = Path(downloaded.value.path()).read_bytes()
                            states.append(restore_replay(raw))
                            assert raw == app.competition_replay(mid, side)
                        expected = {1:"left", -1:"right", 0:"Exact tie"}[compare_missions(*states)]
                        expect(page.locator("#winner")).to_contain_text(expected)
                        assert not errors, errors
                        context.close()
                    browser.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
