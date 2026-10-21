"""Tier 3: the panel's optional password in a real browser - the login page and the Access section of /settings, in Ukrainian and English.

Against the tier-2 review-server with scratch state; the loopback exemption is off (the browser is on loopback). What it holds the page to:
  - a page asked for without a sign-in lands on /login?next=<the page>, in the stored language, with one password box, nothing scrolling sideways
    and 44 px targets on a phone; a wrong password says so in words and leaves the box ready, a locked address says how long to wait;
  - the right password goes back to the page that was asked for, the cookie is HttpOnly and Lax, and the next page needs no sign-in;
  - /settings (no password set) says the panel is open, refuses two passwords that differ, sets one and shows this device in the list;
  - changing needs the current password and says when it is wrong; removing asks first and leaves the panel open again;
  - signing out everywhere sends this browser to /login.
"""
import re
from urllib.parse import urlparse

import pytest

import rigcore.panel.auth as auth

PASSWORD = "a long enough one"
NEW = "another long enough one"
SIZES = {"desk": (1440, 900), "phone": (390, 844)}
WORDS = {
    "uk": {"head": "Вхід у панель", "wrong": "пароль не підійшов", "locked": "зачекай", "off": "Пароль не заданий", "on": "Пароль заданий",
           "same": "паролі не збігаються", "this": "цей пристрій", "badcurrent": "поточний пароль не підійшов"},
    "en": {"head": "Sign in to the panel", "wrong": "wrong password", "locked": "wait", "off": "No password is set", "on": "A password is set",
           "same": "the passwords do not match", "this": "this device", "badcurrent": "the current password is wrong"},
}
DIALOG_YES = "dialog.ask[open] button[value=yes]"


def _text(locator):
    return re.sub(r"\s+", " ", locator.inner_text()).strip()


def _path(page):
    """The path the page is on, without the query: `/login?next=/dash` also ends with `/dash`."""
    return urlparse(page.url).path


def _open(browser, lang, size="desk"):
    width, height = SIZES[size]
    context = browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark", is_mobile=size == "phone", has_touch=size == "phone")
    context.add_init_script("localStorage.setItem('reviewLang', '%s')" % lang)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    return context, page, errors


@pytest.fixture
def closed_panel(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    rs.AUTH_LOOPBACK_EXEMPT = False
    auth.set_password(rs.STATE_DIR, PASSWORD)
    return base_url, rs


@pytest.mark.parametrize("lang", ["uk", "en"])
@pytest.mark.parametrize("size", ["desk", "phone"])
def test_the_login_page_in_both_languages_at_both_sizes(browser, closed_panel, lang, size):
    base_url, rs = closed_panel
    context, page, errors = _open(browser, lang, size)
    page.goto(base_url + "/dash", wait_until="networkidle", timeout=20000)
    assert page.url.endswith("/login?next=/dash"), page.url
    assert WORDS[lang]["head"] in _text(page.locator("h1"))
    assert page.locator("input[type=password]").count() == 1
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "nothing scrolls sideways"
    assert page.locator("#pw").bounding_box()["height"] >= 43.5 and page.locator("#go").bounding_box()["height"] >= 43.5
    assert "panel-token" not in page.content(), "the login page carries no token"
    page.fill("#pw", "not it")
    page.click("#go")
    page.wait_for_selector("#err:not([hidden])")
    assert WORDS[lang]["wrong"] in _text(page.locator("#err"))
    assert page.locator("#go").is_enabled()
    assert not errors, errors
    context.close()


def test_the_right_password_goes_back_to_the_page_and_the_next_page_needs_no_sign_in(browser, closed_panel):
    base_url, rs = closed_panel
    context, page, errors = _open(browser, "uk")
    page.goto(base_url + "/inbox", wait_until="networkidle", timeout=20000)
    assert "/login?next=/inbox" in page.url
    page.fill("#pw", PASSWORD)
    page.click("#go")
    page.wait_for_url(re.compile(r"^https?://[^/]+/inbox$"), timeout=20000)
    cookie = next(c for c in context.cookies() if c["name"] == "panel_device")
    assert cookie["httpOnly"] is True and cookie["sameSite"] == "Lax"
    assert page.evaluate("document.cookie") == "", "script cannot read the device cookie"
    page.goto(base_url + "/dash", wait_until="networkidle", timeout=20000)
    assert _path(page) == "/dash"
    page.goto(base_url + "/login?next=/inbox", wait_until="networkidle", timeout=20000)
    assert _path(page) == "/inbox", "signed in already: the login page goes on"
    assert not errors, errors
    context.close()


@pytest.mark.parametrize("lang", ["uk", "en"])
def test_a_locked_address_is_told_how_long_to_wait(browser, closed_panel, lang):
    base_url, rs = closed_panel
    for _ in range(8):
        rs._AUTH_THROTTLE.failed("127.0.0.1")
    context, page, errors = _open(browser, lang)
    page.goto(base_url + "/login", wait_until="networkidle", timeout=20000)
    page.fill("#pw", PASSWORD)
    page.click("#go")
    page.wait_for_selector("#err:not([hidden])")
    assert WORDS[lang]["locked"] in _text(page.locator("#err")) and re.search(r"\d+ [сs]", _text(page.locator("#err")))
    assert not errors, errors
    context.close()


@pytest.mark.parametrize("lang", ["uk", "en"])
def test_settings_sets_changes_and_removes_the_password(browser, review_server_live, lang):
    base_url, _token, rs, tmp_path = review_server_live
    rs.AUTH_LOOPBACK_EXEMPT = False
    words = WORDS[lang]
    context, page, errors = _open(browser, lang)
    page.goto(base_url + "/settings", wait_until="networkidle", timeout=20000)
    page.wait_for_selector("#acc-card [data-acc=off]")
    assert words["off"] in _text(page.locator("#acc-card"))
    page.fill("[data-acc-new]", PASSWORD)
    page.fill("[data-acc-new2]", NEW)
    page.click("[data-acc-set]")
    assert words["same"] in _text(page.locator("[data-acc-err]"))
    assert not auth.password_set(rs.STATE_DIR), "two passwords that differ set nothing"
    page.fill("[data-acc-new2]", PASSWORD)
    page.click("[data-acc-set]")
    page.wait_for_selector("#acc-card [data-acc=on]")
    assert auth.password_set(rs.STATE_DIR) and auth.check_password(rs.STATE_DIR, PASSWORD)
    assert words["on"] in _text(page.locator("#acc-card"))
    assert words["this"] in _text(page.locator("[data-dev]").first)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "nothing scrolls sideways at 390"
    page.set_viewport_size({"width": 1440, "height": 900})
    page.fill("[data-acc-current]", "wrong one here")
    page.fill("[data-acc-new]", NEW)
    page.click("[data-acc-change]")
    page.wait_for_selector("[data-acc-err]:not([hidden])")
    assert words["badcurrent"] in _text(page.locator("[data-acc-err]"))
    page.fill("[data-acc-current]", PASSWORD)
    page.click("[data-acc-change]")
    page.wait_for_function("document.querySelector('[data-acc-current]') && document.querySelector('[data-acc-current]').value === ''")
    assert auth.check_password(rs.STATE_DIR, NEW)
    page.fill("[data-acc-current]", NEW)
    page.click("[data-acc-remove]")
    page.click(DIALOG_YES)
    page.wait_for_selector("#acc-card [data-acc=off]")
    assert not auth.password_set(rs.STATE_DIR) and auth.devices(rs.STATE_DIR) == []
    assert not errors, errors
    context.close()


def test_signing_out_everywhere_sends_this_browser_to_the_login_page(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    rs.AUTH_LOOPBACK_EXEMPT = False
    context, page, errors = _open(browser, "en")
    page.goto(base_url + "/settings", wait_until="networkidle", timeout=20000)
    page.wait_for_selector("#acc-card [data-acc=off]")
    page.fill("[data-acc-new]", PASSWORD)
    page.fill("[data-acc-new2]", PASSWORD)
    page.click("[data-acc-set]")
    page.wait_for_selector("#acc-card [data-acc=on]")
    page.click("[data-signout-all]")
    page.click(DIALOG_YES)
    page.wait_for_url(re.compile(r"/login\?next="), timeout=20000)
    assert auth.devices(rs.STATE_DIR) == []
    assert not errors, errors
    context.close()
