"""Real Chromium browser acceptance test; requires developer-only Playwright.

No mocked engine or API. The one injected transport failure deliberately
drops a successful real mutation response to test receipt recovery.
Run from the root with the pinned SLAI foundation importable:
    python -m tests.browser_solo
or
    python tests/browser_solo.py  # with repository root on PYTHONPATH
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path
import tempfile
from threading import Thread
from time import monotonic, sleep

from playwright.sync_api import expect, sync_playwright

from app.runtime import ParallaxApplication
from app.server import ParallaxServer
from core.scenario import load_scenario
from core.state import RULES_VERSION
from services.evaluation import POLICY_VERSION, evaluate, idle, reactive
from services.replay import restore_replay


def qualify_policy_in_browser(page, app, policy_id, policy, expected_outcome):
    """Drive every mutation through the UI; compare with the real headless run."""
    scenario = load_scenario("kappa-01")
    expected = evaluate(scenario, policy, policy_id=policy_id,
                        policy_version=POLICY_VERSION)
    assert expected.result.outcome == expected_outcome, expected.result
    page.locator("#scenario").select_option("kappa-01")
    page.locator("#create").click()
    expect(page.locator("#mission")).to_be_visible()
    expect(page.locator("#commit")).to_be_enabled()
    match_id = page.evaluate('key => JSON.parse(sessionStorage.getItem(key))', "parallax.active." + RULES_VERSION)
    assert isinstance(match_id, str)
    for _ in range(scenario.rounds):
        expect(page.locator("#sync")).to_be_enabled()
        if page.locator("#terminal").is_visible():
            break
        # The policy sees exactly the public observation used by the UI.
        # The application is queried read-only; no direct mutations are made.
        view = app.view(match_id)
        assert view.observation.phase == "planning" and not view.committed
        for action in policy(view.observation):
            index = view.legal_actions.index(action)
            page.locator("#operation").select_option(str(index))
            page.locator("#add").click()
        expect(page.locator("#commit")).to_be_enabled()
        page.locator("#commit").click()
        expect(page.locator("#resolve-next")).to_be_enabled()
        page.locator("#resolve-next").click()
    expect(page.locator("#terminal")).to_be_visible()
    expect(page.locator("#summary")).to_contain_text(expected_outcome)
    expect(page.locator("#sync")).to_be_enabled()
    with page.expect_download() as downloaded:
        page.locator("#replay").click()
    actual = Path(downloaded.value.path()).read_bytes()
    restored = restore_replay(actual)
    assert restored.outcome == expected_outcome
    assert actual == expected.replay, (
        f"{policy_id}: graphical and headless replays differ")
    page.locator("#home-button").click()
    expect(page.locator("#home")).to_be_visible()
    expect(page.locator("#create")).to_be_enabled()


def _serve_crash_target(data_dir, readiness):
    """Child process entry: use the actual persistent application and server."""
    with ParallaxApplication(data_dir=Path(data_dir)) as app:
        server = ParallaxServer(app, token=secrets.token_urlsafe(32))
        try:
            target = Path(readiness)
            temporary = target.with_suffix(".tmp")
            temporary.write_text(server.launch_url, encoding="utf-8")
            temporary.replace(target)
            server.serve_forever()
        finally:
            server.server_close()


@contextmanager
def _crash_target(root, name):
    """Bound startup and cleanup; isolate this private database from other tests."""
    readiness = root / (name + ".ready")
    log = root / (name + ".log")
    with log.open("wb") as stream:
        process = subprocess.Popen(
            [sys.executable, "-u", "-c",
             "from tests.browser_solo import _serve_crash_target; "
             "import sys; _serve_crash_target(*sys.argv[1:])",
             str(root / "crash-data"), str(readiness)],
            stdout=stream, stderr=subprocess.STDOUT,
        )
        try:
            deadline = monotonic() + 30
            while not readiness.exists():
                if process.poll() is not None:
                    raise AssertionError(f"Crash-test server exited: {process.returncode}")
                if monotonic() >= deadline:
                    raise AssertionError("Crash-test server did not start within 30 seconds")
                sleep(0.05)
            yield process, readiness.read_text(encoding="utf-8")
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)


def _public_snapshot(page, match_id):
    return page.evaluate("""async id => {
        const response = await fetch('/api/v1/matches/' + encodeURIComponent(id),
                                     {cache:'no-store', credentials:'same-origin'});
        const envelope = await response.json();
        if (!response.ok || envelope.ok !== true) throw new Error('Public snapshot failed');
        return envelope.data;
    }""", match_id)


def _commit_recorded_round(page, match_id, record):
    expect(page.locator("#commit")).to_be_enabled()
    view = _public_snapshot(page, match_id)
    assert view["observation"]["phase"] == "planning"
    assert view["observation"]["round"] == record["round"]
    assert not view["committed"]
    for action in record["actions"]:
        index = view["legal_actions"].index(action)
        page.locator("#operation").select_option(str(index))
        page.locator("#add").click()
    expect(page.locator("#commit")).to_be_enabled()
    page.locator("#commit").click()
    expect(page.locator("#resolve-next")).to_be_enabled()
    locked = _public_snapshot(page, match_id)
    assert locked["committed"]
    assert locked["committed_actions"] == record["actions"]
    return locked


def qualify_abrupt_server_recovery(browser, root):
    """Kill a real server after round-five commitment, then resume in a new UI."""
    expected = evaluate(load_scenario("kappa-01"), reactive, policy_id="reactive",
                        policy_version=POLICY_VERSION)
    assert expected.result.outcome == "victory"
    records = json.loads(expected.replay)["rounds"]
    assert len(records) >= 5 and records[4]["actions"], "Need a nonempty committed batch"
    errors = []
    with _crash_target(root, "first") as (process, launch_url):
        context = browser.new_context(accept_downloads=True)
        try:
            page = context.new_page()
            page.set_default_timeout(30000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(launch_url)
            expect(page.locator("#create")).to_be_enabled()
            page.locator("#scenario").select_option("kappa-01")
            page.locator("#create").click()
            expect(page.locator("#commit")).to_be_enabled()
            match_id = page.evaluate('key => JSON.parse(sessionStorage.getItem(key))', "parallax.active." + RULES_VERSION)
            for record in records[:4]:
                _commit_recorded_round(page, match_id, record)
                page.locator("#resolve-next").click()
            locked = _commit_recorded_round(page, match_id, records[4])
            # No graceful application close, and no resolve request before death.
            process.kill()
            process.wait(timeout=10)
        finally:
            context.close()

    with _crash_target(root, "second") as (_, launch_url):
        context = browser.new_context(accept_downloads=True)
        try:
            page = context.new_page()
            page.set_default_timeout(30000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(launch_url)
            expect(page.locator("#status")).to_contain_text("Connected")
            expect(page.locator("#matches").get_by_role("button", name="Open mission",
                                                       exact=True)).to_have_count(1)
            page.locator("#matches").get_by_role("button", name="Open mission",
                                                exact=True).click()
            expect(page.locator("#resolve-next")).to_be_enabled()
            restored = _public_snapshot(page, match_id)
            for field in ("match_id", "revision", "observation_token", "committed",
                          "committed_actions", "observation"):
                assert restored[field] == locked[field], field
            page.locator("#resolve-next").click()
            for record in records[5:]:
                _commit_recorded_round(page, match_id, record)
                page.locator("#resolve-next").click()
            expect(page.locator("#terminal")).to_be_visible()
            expect(page.locator("#summary")).to_contain_text("victory")
            expect(page.locator("#sync")).to_be_enabled()
            with page.expect_download() as downloaded:
                page.locator("#replay").click()
            raw = Path(downloaded.value.path()).read_bytes()
            assert restore_replay(raw).outcome == "victory"
            assert raw == expected.replay, "Crash recovery changed the canonical replay"
            assert not errors, errors
        finally:
            context.close()


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        with ParallaxApplication(data_dir=root / "data") as app:
            server = ParallaxServer(app, token="a" * 43)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as playwright:
                    # Allow a locally installed compatible Chromium/Chrome without
                    # changing the default CI browser.
                    executable = os.environ.get("PARALLAX_BROWSER_EXECUTABLE")
                    options = {"executable_path": executable} if executable else {}
                    browser = playwright.chromium.launch(headless=True, **options)
                    context = browser.new_context(accept_downloads=True)
                    page = context.new_page()
                    page.set_default_timeout(30000)
                    errors = []
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    page.goto(server.launch_url)
                    expect(page.locator("#status")).to_contain_text("Connected")
                    expect(page.locator("#create")).to_be_enabled()
                    # An old browser retry record must remain untouched and must
                    # not disable or trigger a new-version mission mutation.
                    page.evaluate("""() => sessionStorage.setItem(
                        'parallax.pending.v1', '{"legacy":true}')""")
                    page.reload()
                    expect(page.locator("#create")).to_be_enabled()
                    expect(page.locator("#recovery")).to_be_hidden()
                    assert page.evaluate("""() => sessionStorage.getItem(
                        'parallax.pending.v1')""") == '{"legacy":true}'
                    # Deliver the real POST to the server, but drop its response.
                    # Retrying the saved command must not create another mission.
                    posted = []
                    def lose_response(route):
                        payload = route.request.post_data_json
                        posted.append(payload)
                        response = route.fetch()
                        assert response.status == 201
                        route.abort()
                    page.route("**/api/v1/matches", lose_response, times=1)
                    page.locator("#create").click()
                    expect(page.locator("#retry")).to_be_enabled()
                    expect(page.locator("#error")).to_be_visible()
                    assert app.check_storage()["missions"] == 1
                    page.reload()
                    expect(page.locator("#retry")).to_be_enabled()
                    expect(page.locator("#create")).to_be_disabled()
                    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/v1/matches")) as retry:
                        page.locator("#retry").click()
                    assert retry.value.post_data_json == posted[0]
                    expect(page.locator("#mission")).to_be_visible()
                    expect(page.locator("#commit")).to_be_enabled()
                    assert app.check_storage()["missions"] == 1
                    expect(page.locator("#goals li")).to_have_count(4)
                    expect(page.locator("#goals")).to_contain_text("True stability")
                    expect(page.locator("#network .relay")).to_have_count(6)
                    expect(page.locator("#relays tbody tr")).to_have_count(6)
                    expect(page.locator("#trunks tbody tr")).to_have_count(6)
                    page.locator("#network .relay").first.focus()
                    page.keyboard.press("Enter")
                    expect(page.locator("#relay-detail")).to_contain_text("reported strain")
                    # Plan a real audit; the option index is a UI detail, so
                    # select by the visible label generated from the actual API.
                    option = page.locator("#operation option").filter(has_text=re.compile(r"^audit · C4 ·")).first
                    page.locator("#operation").select_option(value=option.get_attribute("value"))
                    expect(page.locator("#operation-help")).to_contain_text("verify")
                    expect(option).to_contain_text("bandwidth")
                    page.locator("#add").click()
                    expect(page.locator("#draft")).to_contain_text("audit · C4")
                    page.reload()
                    expect(page.locator("#draft")).to_contain_text("audit · C4")
                    expect(page.locator("#forecast")).to_be_enabled()
                    page.locator("#forecast").click()
                    expect(page.locator("#projection")).to_contain_text("hypotheses")
                    expect(page.locator("#commit")).to_be_enabled()
                    page.locator("#commit").click()
                    expect(page.locator("#resolve")).to_be_enabled()
                    expect(page.locator("#commit")).to_be_disabled()
                    page.reload()
                    expect(page.locator("#draft")).to_contain_text("audit · C4")
                    expect(page.locator("#resolve")).to_be_enabled()
                    page.locator("#resolve").click()
                    expect(page.locator("#review")).to_contain_text("audit · C4")
                    # Finish by legal passes; test the entire UI lifecycle,
                    # not a predetermined game outcome.
                    for _ in range(12):
                        expect(page.locator("#sync")).to_be_enabled()
                        if page.locator("#terminal").is_visible():
                            break
                        if page.locator("#advance").is_enabled():
                            page.locator("#advance").click()
                        expect(page.locator("#commit")).to_be_enabled()
                        page.locator("#commit").click()
                        expect(page.locator("#resolve-next")).to_be_enabled()
                        page.locator("#resolve-next").click()
                    expect(page.locator("#terminal")).to_be_visible()
                    expect(page.locator("#summary")).to_contain_text("true stability")
                    expect(page.locator("#summary")).to_contain_text("Stability streak:")
                    expect(page.locator("#summary")).to_contain_text("No service shortfall:")
                    expect(page.locator("#frames details").first).to_be_visible()
                    expect(page.locator("#sync")).to_be_enabled()
                    while page.locator("#more").is_enabled():
                        before = page.locator("#frames details").count()
                        page.locator("#more").click()
                        expect(page.locator("#frames details").nth(before)).to_be_visible()
                        expect(page.locator("#sync")).to_be_enabled()
                    with page.expect_download() as downloaded:
                        page.locator("#replay").click()
                    raw = Path(downloaded.value.path()).read_bytes()
                    state = restore_replay(raw)
                    assert state.phase == "terminal"
                    assert len(state.history) == page.locator("#frames details").count()
                    assert not errors, errors
                    # Deletion is an explicit confirmed UI action.
                    page.locator("details").filter(has_text="Mission administration").locator("summary").click()
                    page.once("dialog", lambda dialog: dialog.accept())
                    page.locator("#delete").click()
                    expect(page.locator("#home")).to_be_visible()
                    expect(page.locator("#matches")).to_contain_text("No saved missions")
                    assert app.check_storage()["missions"] == 0
                    qualify_policy_in_browser(page, app, "reactive", reactive, "victory")
                    qualify_policy_in_browser(page, app, "idle", idle, "collapse")
                    assert not errors, errors
                    context.close()
                    qualify_abrupt_server_recovery(browser, root)
                    browser.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    main()
