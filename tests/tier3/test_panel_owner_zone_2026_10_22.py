"""Tier 3: the panel reads every clock time and every calendar day in the OWNER's zone, not the browser's and not a fixed offset (audit F4, step 1).

The server writes the zone name (`RIG_TZ`, else the host's own) into the document with the other defaults (`panel_defaults()["tz"]`); `panel.js` formats with
`Intl.DateTimeFormat({timeZone})`. Kyiv leaves summer time on 2026-10-25 at 01:00 UTC, so a fixed +3 would show every time after that an hour late. The browser
below is deliberately set to another zone (Auckland) to show the page does not follow it.
"""
import pytest

import conftest  # noqa: F401  (tier 3's own conftest: the fixtures)

EXPRESSIONS = {
    "zone": "TZ",
    "summer": "fmtAt('2026-10-24T20:00:00Z', TIME_HM)",
    "last minute of summer time": "fmtAt('2026-10-25T00:59:00Z', TIME_HM)",
    "the clock goes back": "fmtAt('2026-10-25T01:00:00Z', TIME_HM)",
    "winter": "fmtAt('2026-10-25T09:00:00Z', TIME_HM)",
    "at() of a stamp": "at('2026-10-25T09:00:00Z')",
    "at() of nothing": "at('')",
    "a bad stamp": "fmtAt('not a time', TIME_HM)",
    "day before midnight": "ownerDay('2026-10-24T20:59:59Z')",
    "day after midnight": "ownerDay('2026-10-24T21:00:00Z')",
    "the 25th lasts until": "ownerDay('2026-10-25T21:59:59Z')",
    "the 26th starts": "ownerDay('2026-10-25T22:00:00Z')",
    "a settings change, winter": "whenOf('2026-03-28T20:30:00Z')",
    "a settings change, summer": "whenOf('2026-03-29T01:30:00Z')",
}
EXPECTED = {
    "zone": "Europe/Kyiv",
    "summer": "23:00",
    "last minute of summer time": "03:59",
    "the clock goes back": "03:00",
    "winter": "11:00",
    "at() of a stamp": "11:00",
    "at() of nothing": "—",
    "a bad stamp": "",
    "day before midnight": "2026-10-24",
    "day after midnight": "2026-10-25",
    "the 25th lasts until": "2026-10-25",
    "the 26th starts": "2026-10-26",
    "a settings change, winter": "28.03 22:30",
    "a settings change, summer": "29.03 04:30",
}


def _context(browser, browser_zone):
    """A browser in `browser_zone` that reads the panel in English (the dates below are asserted in en-GB words)."""
    context = browser.new_context(timezone_id=browser_zone, locale="en-GB")
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")
    return context


def _read(page):
    return {name: page.evaluate("() => { try { return String(%s); } catch (e) { return 'ERR ' + e.message; } }" % expression)
            for name, expression in EXPRESSIONS.items()}


def test_the_settings_page_shows_times_in_the_owners_zone_not_the_browsers(browser, review_server_live, monkeypatch):
    monkeypatch.setenv("RIG_TZ", "Europe/Kyiv")
    base_url, _token, _rs, _tmp = review_server_live
    context = _context(browser, "Pacific/Auckland")
    page = context.new_page()
    page.goto(base_url + "/settings", wait_until="networkidle", timeout=15000)
    assert page.evaluate("() => Intl.DateTimeFormat().resolvedOptions().timeZone") == "Pacific/Auckland"
    seen = _read(page)
    for name, want in EXPECTED.items():
        assert seen[name] == want, "%s: %r, wanted %r" % (name, seen[name], want)
    context.close()


def test_the_projects_page_formats_a_calendar_date_without_moving_it_to_a_neighbouring_day(browser, review_server_live, monkeypatch):
    monkeypatch.setenv("RIG_TZ", "Europe/Kyiv")
    base_url, _token, _rs, _tmp = review_server_live
    context = _context(browser, "Pacific/Honolulu")     # UTC-10: local noon is already 22:00 UTC
    page = context.new_page()
    page.goto(base_url + "/projects", wait_until="networkidle", timeout=15000)
    assert page.evaluate("() => fmtDate('2026-10-25')") == "25 Oct"
    context.close()


def test_a_server_with_another_zone_tells_the_page_that_zone(browser, review_server_live, monkeypatch):
    monkeypatch.setenv("RIG_TZ", "America/New_York")
    base_url, _token, _rs, _tmp = review_server_live
    context = _context(browser, "Europe/Kyiv")
    page = context.new_page()
    page.goto(base_url + "/settings", wait_until="networkidle", timeout=15000)
    assert page.evaluate("() => TZ") == "America/New_York"
    assert page.evaluate("() => fmtAt('2026-10-25T09:00:00Z', TIME_HM)") == "05:00"    # New York is still on summer time until 2026-11-01
    context.close()
