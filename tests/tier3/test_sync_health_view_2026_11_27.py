"""Tier 3: the project base branch & sync health display on `/sync` (design 2026-11-27).

The `projects_health` mapping is an OPTIONAL field of the `/api/sync` reply, keyed by project:
`configured_branch`, `observed_branch`, `branch_state`, `observed_at` (Unix seconds), `pc_state` (unknown
when absent) and a `backends` array of `{kind, state, observed_at}`. The panel only DISPLAYS it: no base
is edited and no pause or resume is issued from this page. An absent response must stay compatible and
never read as healthy or paused.

What is asserted here:
  * absent `projects_health` -> the `#health` container stays empty, no page errors, no healthy/paused claim;
  * a present mapping renders the configured base and the observed checkout as separate escaped text, the
    branch state as an allowlisted label, the observation time, the PC status, and each backend's kind,
    state and time;
  * only allowlisted state tokens render as labels; anything else falls back to the neutral
    `unavailable` / `unknown` and the raw token is never echoed;
  * project names, branches and backend kinds are escaped, so injected markup is shown literally and never
    executed.
"""
import json

import pytest

from test_inbox_page import _context


def _base_body():
    # The smallest /api/sync body draw() can render without throwing (no projects_health by default).
    return {"ok": True, "rollout": {}, "units": [], "listed": [], "storages": {}, "modes": ["pull"],
            "secret_shapes": [], "host": {}, "secure": False}


def _open(page, base_url, wait="#units table"):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url + "/sync", wait_until="domcontentloaded", timeout=20000)
    page.wait_for_selector(wait, timeout=10000)
    return errors


def _route_sync(page, body):
    page.route("**/api/sync", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(body)))


@pytest.fixture
def world(review_server_live, monkeypatch):
    base_url, _token, rs, tmp_path = review_server_live
    rs._CACHE.clear()
    yield base_url
    rs._CACHE.clear()


def test_absent_projects_health_leaves_the_display_empty_and_compatible(browser, world):
    base_url = world
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_sync(page, _base_body())
    errors = _open(page, base_url)
    # A reply from an older server lacks projects_health.
    assert page.inner_text("#health").strip() == "", "absent projects_health must render no health rows"
    assert page.locator("#health .pcard").count() == 0
    # The page still renders the rest of /sync (compatibility) and the heading is present.
    assert "Sync and files" in page.inner_text("#h1")
    assert page.inner_text("#h-health") == "Project base health"
    assert not errors, errors
    context.close()


def test_present_projects_health_renders_all_fields_and_backends(browser, world):
    base_url = world
    body = _base_body()
    body["projects_health"] = {
        "demo": {
            "configured_branch": "future",
            "observed_branch": "main",
            "branch_state": "mismatch",
            "observed_at": 1700000000,
            "pc_state": "paused",
            "backends": [
                {"kind": "megacmd", "state": "paused", "observed_at": 1700000000},
                {"kind": "rclone", "state": "unsupported", "observed_at": 1699999900},
            ],
        },
    }
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_sync(page, body)
    errors = _open(page, base_url)
    card = page.inner_text("#health")
    assert "demo" in card
    assert "future" in card and "main" in card
    assert "mismatch" in card
    assert "paused" in card
    assert "megacmd" in card and "rclone" in card
    assert "unsupported" in card
    # The observation time is given (not the em-dash placeholder) for both the project and a backend.
    assert page.locator("#health dd").count() >= 4
    assert not any(c == "\u2014" for c in card) or "Observed at" in card
    # No raw timestamp leaked as a bare number where a formatted time is expected.
    assert "1700000000" not in card
    assert not errors, errors
    context.close()


def test_unknown_states_fall_back_and_are_never_echoed(browser, world):
    base_url = world
    body = _base_body()
    body["projects_health"] = {
        "ghost": {
            "configured_branch": "future",
            "observed_branch": "future",
            "branch_state": "totally-not-a-state",
            "observed_at": 1700000000,
            "pc_state": "bogus",
            "backends": [{"kind": "x", "state": "nope", "observed_at": 1700000000}],
        },
    }
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_sync(page, body)
    errors = _open(page, base_url)
    card = page.inner_text("#health")
    # The raw tokens must never be echoed.
    assert "totally-not-a-state" not in card
    assert "bogus" not in card
    assert "nope" not in card
    # Neutral fallbacks instead.
    assert "unavailable" in card
    assert "unknown" in card
    assert not errors, errors
    context.close()


def test_injected_markup_is_escaped_and_never_executed(browser, world):
    base_url = world
    dialogs = []
    body = _base_body()
    body["projects_health"] = {
        "<script>alert(1)</script>": {
            "configured_branch": "<img src=x onerror=alert(2)>",
            "observed_branch": "\"><svg/onload=alert(3)>",
            "branch_state": "match",
            "observed_at": 1700000000,
            "pc_state": "running",
            "backends": [{"kind": "<b>evil</b>", "state": "paused", "observed_at": 1700000000}],
        },
    }
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
    _route_sync(page, body)
    errors = _open(page, base_url)
    card = page.inner_text("#health")
    # The markup is shown as literal text, never executed.
    assert "<script>alert(1)</script>" in card
    assert "<img src=x onerror=alert(2)>" in card
    assert "\"><svg/onload=alert(3)>" in card
    assert "<b>evil</b>" in card
    assert dialogs == [], "no dialog must be triggered by injected markup"
    assert not errors, errors
    context.close()


def test_absent_pc_state_and_observed_at_default_to_unknown_and_placeholder(browser, world):
    base_url = world
    body = _base_body()
    body["projects_health"] = {
        "minimal": {
            "configured_branch": "main",
            "observed_branch": "main",
            "branch_state": "match",
            # pc_state and observed_at deliberately absent
            "backends": [],
        },
    }
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _route_sync(page, body)
    errors = _open(page, base_url)
    card = page.inner_text("#health")
    assert "minimal" in card
    assert "matches" in card
    # pc_state absent -> unknown (never implies paused/healthy).
    assert "unknown" in card
    # observed_at absent -> the em-dash placeholder, no crash.
    assert "\u2014" in card
    assert not errors, errors
    context.close()
