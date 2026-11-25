"""Tier 3: Синхронізація і файли (`/sync`) and Settings > Ігнор синхронізації, in a real browser against the real review-server (design 2026-10-25
project sources and sync, v1).

The app host is a recorder (`rigcore.panel.projsync.host_call`): it answers `status` with two units, files access on and no backup storage, and
records every other call. What is asserted: the page at desk and phone sizes, light and dark (no sideways scroll, no text under WCAG AA or 11 px,
a phone's controls 44 px); the units say their pair and .megaignore state; a unit whose file is due is written with one press (the app host is
asked `megaignore write <unit>`), a rig unit is shown only; a new pair is recorded and made by the app host; over plain http there is no box for a
storage and no "show" for the SFTP password (the https link instead; no panel password is needed); the global list is saved from Settings. English too.
"""
import importlib
import json

import pytest

from test_inbox_page import MEASURE, OPEN_ALL, SIZES, _context

PAIR = {"id": "a1", "local": "/opt/data/projects/kontrl", "remote": "/Domains/kontrl", "run_state": "Running", "status": "Synced", "error": ""}
STATUS = {"ok": True, "root": "/opt/data/projects", "mega": True, "rollout": {},
          "units": {"kontrl": {"pair": PAIR, "megaignore": "write_due"}, "free-llm-studio": {"pair": dict(PAIR, remote="/Domains/free-llm-studio"), "megaignore": "in_step"}},
          "access": {"enabled": True, "user": "projects", "port": 22, "mounts": [{"project": "shop", "mounted": True}]},
          "backup": {"configured": False, "enabled": False, "path": "", "keep_days": 14, "at": "03:30", "last": {}, "projects": {}}}


class Door:
    def __init__(self):
        self.calls = []

    def __call__(self, words, payload=None, **_kw):
        if words == ["status"]:
            return json.loads(json.dumps(STATUS)), ""
        self.calls.append(list(words))
        return {"ok": True, "problems": [], "lines": ["did   pair"]}, ""


@pytest.fixture
def world(review_server_live, monkeypatch):
    base_url, _token, rs, tmp_path = review_server_live
    for name in ("kontrl", "shop"):
        (tmp_path / "projects" / name).mkdir(parents=True, exist_ok=True)
    rs._CACHE.clear()
    sync = rs._rigcore_projsync
    assert sync is not None, rs.RIGCORE_PROJSYNC_WHY
    door = Door()
    monkeypatch.setattr(sync, "host_call", door)
    sync._CACHE.clear()
    yield base_url, door, sync
    sync._CACHE.clear()


def _open(page, base_url, path="/sync", wait="#units table"):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + path, wait_until="networkidle", timeout=20000)
    page.wait_for_selector(wait, timeout=10000)
    return errors


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390"])
def test_the_page_has_no_sideways_scroll_no_low_contrast_and_big_enough_controls(browser, world, size, scheme):
    base_url, _door, _sync = world
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    page.evaluate(OPEN_ALL)
    width, _height, mobile = SIZES[size]
    measured, scroll = page.evaluate(MEASURE), page.evaluate("document.documentElement.scrollWidth")
    context.close()
    assert not errors, errors
    assert scroll <= width, "page is %dpx wide at a set width of %d" % (scroll, width)
    assert not measured["low"], "text under WCAG AA: %s" % measured["low"][:6]
    assert not measured["small"], "text under 11px: %s" % measured["small"]
    if mobile:
        assert measured["taps"]["lt44"] == 0, "controls under 44px: %s" % measured["taps"]["list"][:6]


def test_a_unit_due_is_written_with_one_press_and_a_rig_unit_is_shown_only(browser, world):
    base_url, door, _sync = world
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    rows = page.inner_text("#units table")
    assert "kontrl" in rows and "Synced" in rows and "треба записати" in rows and "/Domains/kontrl" in rows
    assert page.locator("#topbar a[href='/projects'].on").count() == 1
    page.click("#units button[data-open='free-llm-studio']")
    assert "Юніт rig" in page.inner_text("#unit") and page.locator("#unit form").count() == 0
    page.click("#units button[data-open='kontrl']")
    assert page.locator("#unit input[data-f=env]").is_checked() is False             # today's .env exclusion, shown (owner Q4)
    page.click("#unit button[data-do=ignore-write]")
    page.wait_for_selector("#toast.show", timeout=5000)
    assert ["megaignore", "write", "kontrl"] in door.calls
    assert not errors, errors
    context.close()


def test_a_new_pair_is_made_by_the_app_host_and_nothing_secret_is_offered_over_plain_http(browser, world):
    base_url, door, sync = world
    context, page = _context(browser, "desk", "light")
    _open(page, base_url)
    options = page.eval_on_selector_all("#p-unit option", "els => els.map(e => e.value)")
    assert "shop" in options and "kontrl" not in options
    page.select_option("#p-unit", "shop")
    page.fill("#p-far", "/Develop/Shop")
    page.click("#p-go")
    page.wait_for_function("document.querySelector('#p-why').textContent.length > 0", timeout=10000)
    assert ["ensure", "--apply", "shop"] in door.calls
    assert sync.sync_registry()["units"]["shop"]["path"] == "/Develop/Shop"
    backup, access = page.inner_text("#backup"), page.inner_text("#access")
    assert "Сховище не задане" in backup and page.locator("#b-storage").count() == 0 and "https" in backup
    assert "Доступ увімкнено" in access and "sftp://projects@" in access and "shop" in access
    assert page.locator("#access button[data-a=show]").count() == 0 and "https" in access
    context.close()


def test_the_global_list_is_saved_from_settings(browser, world):
    base_url, _door, _sync = world
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url, "/settings", "#si-lines")
    assert "node_modules/" in page.input_value("#si-lines")
    page.fill("#si-lines", "node_modules/\n*.log\n")
    page.click("#si-card button[data-si=save]")
    page.wait_for_selector("#si-card button[data-si=reset]", timeout=10000)
    store = importlib.import_module("rigcore.common.settings").STORE
    assert json.load(open(store, encoding="utf-8"))["sync_ignore"] == ["node_modules/", "*.log"]
    assert not errors, errors
    context.close()


def test_the_page_speaks_english(browser, world):
    base_url, _door, _sync = world
    context, page = _context(browser, "desk", "light")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    _open(page, base_url)
    assert page.inner_text("#h1") == "Sync and files" and "write due" in page.inner_text("#units table")
    assert page.inner_text("#back") == "to the projects" and "No storage is set" in page.inner_text("#backup")
    context.close()
