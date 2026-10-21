"""Tier 3: every panel page settles - the browser reaches network idle - however its calls end, and nothing on /providers polls.

The cause this guards (2026-10-22): every API answer became `Cache-Control: no-store` (the security review), and Chromium keeps a no-store
response open until somebody reads its body. `panel.js` `get()` threw on a failed answer (the models table with no gateway: a 500) WITHOUT
reading the body, so that request stayed in flight for good: `/providers` never reached network idle, and three top-nav tests that wait for
idle timed out. `get()` now drains a failed answer. What it holds the pages to:
  - with the fixture's failing calls (no gateway, no mirror) every page reaches idle inside the test's 15 s;
  - a failed call's request FINISHES (not only answers): the number of requests still in flight is zero a moment after load;
  - the IDE block asks the gateway once however slow it is, is drawn when it answers, and the page was idle before that: it loads on its own;
  - a gateway that does not answer at all leaves the page settled with the reason in words, and nothing is asked again by itself.
"""
import importlib.util
import os
import time
import types

import pytest

import idekey_gateway

PAGES = ["/", "/dash", "/inbox", "/projects", "/providers", "/settings", "/task"]


def _serve_models(rs, tmp_path):
    """The models table's fixtures (tests/tier2/test_all_models_api.py): the IDE block is drawn with that table."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tier2", "test_all_models_api.py")
    spec = importlib.util.spec_from_file_location("rig_tests_tier2_all_models_for_settle", path)
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    api.serve_models(rs, tmp_path)


def _watch(page):
    seen = {"asked": [], "open": set()}

    def asked(request):
        seen["asked"].append(request.url.split("/", 3)[-1])
        seen["open"].add(request)

    page.on("request", asked)
    page.on("requestfinished", lambda request: seen["open"].discard(request))
    page.on("requestfailed", lambda request: seen["open"].discard(request))
    return seen


@pytest.mark.parametrize("path", PAGES)
def test_a_page_settles_and_every_request_it_made_finishes(browser, review_server_live, path):
    base_url, _token, rs, tmp_path = review_server_live
    page = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
    seen = _watch(page)
    page.goto(base_url + path, wait_until="networkidle", timeout=15000)
    page.wait_for_timeout(700)
    assert not seen["open"], "requests that never finished: %s" % sorted(request.url for request in seen["open"])
    page.context.close()


def test_a_failed_answers_body_is_read_so_its_request_finishes(browser, review_server_live):
    """The fixture has no mirror, so /api/dash/models answers 500: the page must have read and dropped that answer."""
    base_url, _token, rs, tmp_path = review_server_live
    page = browser.new_context().new_page()
    statuses = []
    page.on("response", lambda response: statuses.append((response.status, response.url.split("/", 3)[-1])))
    seen = _watch(page)
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    page.wait_for_timeout(700)
    assert (500, "api/dash/models") in statuses, statuses
    assert not seen["open"]
    page.context.close()


@pytest.mark.parametrize("delay", [0.0, 2.5])
def test_the_ide_block_loads_on_its_own_however_slow_the_gateway_is_and_asks_once(browser, review_server_live, delay):
    base_url, _token, rs, tmp_path = review_server_live
    gateway = idekey_gateway.Gateway()

    def call(path, body=None, method=None, timeout=45, attempts=None):
        time.sleep(delay)
        return gateway.call(path, body, method, timeout, attempts)
    rs.room_keys = types.SimpleNamespace(call=call, token=gateway.token)
    _serve_models(rs, tmp_path)
    page = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
    seen = _watch(page)
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    page.locator("#allm-sum").click()
    page.wait_for_selector("[data-ide-none]", timeout=15000)
    page.wait_for_timeout(1500)
    assert [url for url in seen["asked"] if "ide-key" in url] == ["api/dash/ide-key"], "asked once, not on a loop: %s" % seen["asked"]
    assert not seen["open"]
    page.context.close()


def test_a_gateway_that_never_answers_leaves_the_page_settled_with_the_reason_and_asks_once(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live

    def call(path, body=None, method=None, timeout=45, attempts=None):
        raise RuntimeError("GET %s -> timed out" % path.split("?")[0])
    rs.room_keys = types.SimpleNamespace(call=call, token=lambda: "not-a-real-key")
    _serve_models(rs, tmp_path)
    page = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
    seen = _watch(page)
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    page.locator("#allm-sum").click()
    page.wait_for_selector("[data-ide] .err", timeout=15000)
    page.wait_for_timeout(1500)
    assert "timed out" in page.locator("[data-ide] .err").inner_text()
    assert [url for url in seen["asked"] if "ide-key" in url] == ["api/dash/ide-key"], seen["asked"]
    assert not seen["open"]
    page.context.close()
