"""Tier 3: the live-review-3 fixes, walked in a real browser against the real review-server.

Проєкти keeps the owner's place (Back from a task restores the open project and the scroll position; the task page's project link
opens that project; a page opened with `?plain=1` keeps it on every link). The phone diff scrolls a long line inside its box and says
so; the Review is one tap from the top of the task page. An umbrella is judged by its stages (no Review, no run, no "merge despite
review"); a check that verified nothing is not green; the headline never says all lanes are taken beside no live rooms.
Desk 1440, phone 390 and 360, light and dark. `PANEL_SHOTS=<dir>` saves the phone dark 390 shots of the four pages.
"""
import json
import os
import re
import time

import pytest

import conftest
import test_inbox_page as inbox_page
import test_now_page as now_page
import test_projects_page as projects_page
import test_task_page as task_page
from test_inbox_page import SIZES, _context, _shot

UNVERIFIED = "dddddddd-2222-2222-3333-444444444444"
SCHEMES = ["light", "dark"]


def _fleet(rs, tmp_path, filler=14):
    """The projects page's fleet, and a project with enough tasks that its page scrolls."""
    projects_page._serve_projects(rs, tmp_path)
    for i in range(filler):
        inbox_page._task(tmp_path, "demo", "demo-%02d-filler-task-number-%d" % (i, i))


def _scroll_y(page):
    return page.evaluate("window.scrollY")


# ------------------------------------------------------------------ Проєкти keeps the owner's place

@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_back_from_a_task_restores_the_open_project_and_the_scroll_position(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _fleet(rs, tmp_path)
    context, page = _context(browser, size, scheme)
    projects_page._open(page, base_url)
    projects_page._tap(page, "details.proj[data-o='demo'] > summary")
    page.wait_for_selector("details.proj[data-o='demo'][open]")
    link = page.locator("details.proj[data-o='demo'] .tl .trow a.tid").nth(12)
    link.scroll_into_view_if_needed()
    page.evaluate("window.scrollBy(0, 24)")
    before = _scroll_y(page)
    assert before > 0, "the page is long enough to have a place to lose"
    link.tap() if SIZES[size][2] else link.click()
    page.wait_for_url("**/task?*", timeout=10000)
    page.go_back(wait_until="networkidle")
    page.wait_for_selector("details.proj[data-o='demo'][open]", timeout=10000)
    page.wait_for_timeout(300)
    assert page.evaluate("document.querySelectorAll('details.proj[open]').length") == 1, "the project the owner opened is open, and nothing else is"
    assert abs(_scroll_y(page) - before) <= 4, "the place is the same: %s then, %s now" % (before, _scroll_y(page))
    assert page.evaluate("location.hash") == "#demo", "and the project is named in the address"
    context.close()


def test_the_task_pages_project_link_opens_that_project_expanded_and_in_view(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fleet(rs, tmp_path)
    context, page = _context(browser, "p390", "dark")
    page.goto(base_url + "/task?project=libs/foundation&task=foundation-test-13-app-kernel-startup-crash", wait_until="networkidle")
    link = page.locator("#hero .hd a[href^='/projects#']")
    link.wait_for(timeout=10000)
    assert link.get_attribute("href") == "/projects#libs%2Ffoundation", "a project with a slash in its name"
    link.tap()
    page.wait_for_url("**/projects*", timeout=10000)
    page.wait_for_selector("details.proj[data-o='libs/foundation'][open]", timeout=10000)
    page.wait_for_timeout(300)
    rect = page.evaluate("() => { const r = document.querySelector(\"details.proj[data-o='libs/foundation']\").getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; }")
    assert rect[0] < rect[2] and rect[1] > 0, "the project is on screen, not at the top of a long list: %s" % rect
    assert page.locator("details.proj[open]").count() == 1
    context.close()


def test_a_project_with_nothing_open_and_nothing_closed_is_one_line_in_a_fold(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fleet(rs, tmp_path, filler=0)
    (tmp_path / "projects" / "empty-one" / "docs" / "TASKS").mkdir(parents=True)
    (tmp_path / "projects" / "empty-two" / "docs" / "TASKS").mkdir(parents=True)
    context, page = _context(browser, "p390", "light")
    projects_page._open(page, base_url)
    assert page.locator("#empties").is_visible() and "ще 2 без задач" in page.inner_text("#empties-h")
    assert page.locator("#list > details.proj").count() == 6 and page.locator("#empties-list details.proj").count() == 2
    assert "empty-one" not in page.inner_text("#list"), "the empty rows are not among the cards"
    context.close()


# ------------------------------------------------------------------ ?plain=1 stays on every link

def test_every_link_keeps_plain_when_the_page_was_opened_with_it(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fleet(rs, tmp_path)
    context, page = _context(browser, "p390", "dark")
    page.goto(base_url + "/projects?plain=1", wait_until="networkidle")
    page.wait_for_selector(".proj", timeout=10000)
    projects_page._tap(page, "details.proj[data-o='vicus'] > summary")
    link = page.locator("details.proj[data-o='vicus'] .tl .trow a.tid").first
    link.scroll_into_view_if_needed()
    link.tap()
    page.wait_for_url("**/task?*", timeout=10000)
    assert "plain=1" in page.url, "a task link: %s" % page.url
    page.wait_for_selector("#hero .hd a[href^='/projects#']", timeout=10000)
    page.locator("#hero .hd a[href^='/projects#']").tap()
    page.wait_for_url("**/projects*", timeout=10000)
    assert "plain=1" in page.url and "#" in page.url, "the project link: %s" % page.url
    page.locator("#tabbar a[href='/inbox']").tap()
    page.wait_for_url("**/inbox*", timeout=10000)
    assert "plain=1" in page.url, "the bottom bar: %s" % page.url
    context.close()


def test_a_page_opened_without_plain_does_not_gain_it(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fleet(rs, tmp_path, filler=0)
    context, page = _context(browser, "desk", "light")
    projects_page._open(page, base_url)
    assert page.locator("a[href*='plain=1']").count() == 0
    page.click("details.proj[data-o='vicus'] > summary")
    page.locator("details.proj[data-o='vicus'] .tl .trow a.tid").first.click()
    page.wait_for_url("**/task?*", timeout=10000)
    assert "plain" not in page.url
    context.close()


# ------------------------------------------------------------------ the phone diff and the way to it

@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_phone_diff_scrolls_a_long_line_inside_its_box_says_so_and_paints_the_whole_row(browser, review_server_live, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    task_page._serve(rs, tmp_path)
    context, page = _context(browser, "p390", scheme)
    task_page._open(page, base_url)
    task_page._open_review(page)
    page.wait_for_timeout(200)
    box = page.evaluate("""() => { const c = document.querySelector('.code'); const r = c.getBoundingClientRect();
        return {sw: c.scrollWidth, cw: c.clientWidth, right: r.right, page: document.documentElement.scrollWidth}; }""")
    assert box["page"] <= 390 and box["right"] <= 390, "the box is inside the page: %s" % box
    assert box["sw"] > box["cw"], "the long line goes on past the box's edge: %s" % box
    assert page.locator(".rv-cue").is_visible() and "гортаються" in page.inner_text(".rv-cue"), "and the page says so"
    edges = page.evaluate("() => [...document.querySelectorAll('.ln-row.a .c, .ln-row.d .c')].map(e => Math.round(e.getBoundingClientRect().right))")
    assert len(edges) >= 2 and max(edges) - min(edges) <= 1, "the highlight runs the width of the longest line, not each line's own: %s" % edges
    reach = page.evaluate("""() => { const c = document.querySelector('.code'); c.scrollLeft = c.scrollWidth;
        const long = [...c.querySelectorAll('.ln-row .c')].sort((a, b) => b.textContent.length - a.textContent.length)[0];
        return long.getBoundingClientRect().right - c.getBoundingClientRect().right; }""")
    assert reach <= 1, "scrolled to the end the whole line is reachable: %s" % reach
    _shot(page, "task_p390_%s_diff_scrolled" % scheme)
    task_page._press(page, ".rv-wrap")
    assert page.locator(".rv-cue").is_hidden(), "wrapped: nothing left to say"
    context.close()


@pytest.mark.parametrize("size", ["p390", "p360"])
def test_the_review_is_one_tap_from_the_top_of_the_task_page_on_a_phone(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    task_page._serve(rs, tmp_path)
    context, page = _context(browser, size, "dark")
    task_page._open(page, base_url)
    assert page.evaluate("document.getElementById('review').classList.contains('closed')"), "closed by default on a phone"
    page.evaluate("window.scrollTo(0, 0)")
    jump = page.locator("#hero a[data-to-review]")
    assert jump.is_visible()
    assert jump.bounding_box()["height"] >= 44 and jump.bounding_box()["y"] < 700, "a big target, near the top"
    jump.tap()
    page.wait_for_function("!document.getElementById('review').classList.contains('closed')", timeout=5000)
    page.wait_for_timeout(300)
    top = page.evaluate("document.getElementById('review').getBoundingClientRect().top")
    assert -2 <= top <= 160, "the Review is where the page now starts: %s" % top
    context.close()


def test_a_task_with_no_room_has_no_jump_and_no_empty_review(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    task_page._serve(rs, tmp_path)
    task_page._task(tmp_path, "demo-9-verdict-only")
    (tmp_path / "projects" / "demo" / "docs" / "TASKS" / "demo-9-verdict-only.md").write_text(
        "---\nseverity: minor\n---\n\n# demo-9-verdict-only\n\n- [x] one\n- [x] two\n- [x] three\n- [x] four\n", encoding="utf-8")
    context, page = _context(browser, "p390", "light")
    page.goto(base_url + "/task?project=demo&task=demo-9-verdict-only", wait_until="networkidle")
    page.wait_for_selector("#why .merge-line", timeout=10000)
    line = page.inner_text("#why .merge-line")
    assert "приймеш або повернеш" in line and "(4)" in line and ": ." not in line, "not an empty template: %s" % line
    assert page.locator("#hero a[data-to-review]").count() == 0 and page.locator("#review").is_hidden()
    context.close()


# ------------------------------------------------------------------ an umbrella is judged by its stages

def test_an_umbrella_with_no_parent_field_in_its_stages_shows_them_and_offers_nothing_to_run(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    task_page._serve(rs, tmp_path)
    task_page._task(tmp_path, "demo-5-big-thing", front="blocked_on: \"split into stages, see below - do not dispatch this file itself\"\n")
    task_page._task(tmp_path, "demo-5-s1-first")
    task_page._task(tmp_path, "demo-5-s2-second", front="depends_on: demo-5-s1-first\n")
    context, page = _context(browser, "desk", "light")
    task_page._mock(page, [])
    page.goto(base_url + "/task?project=demo&task=demo-5-big-thing", wait_until="networkidle")
    page.wait_for_selector(".a-stages", timeout=10000)
    assert "0 з 2 злито" in page.inner_text("#hero"), "not 'етапів: 0'"
    assert page.locator(".a-stages .stagelist li").count() == 2
    why = page.inner_text("#why .merge-line")
    assert "всі її етапи" in why and "0 з 2" in why, why
    text = page.inner_text("main")
    for word in ("злити попри рев'ю", "з чистої бази", "розбити", "скинути позначку"):
        assert word not in text, word
    assert page.locator("#review").is_hidden() and page.locator("[data-d]").count() == 0
    context.close()


def test_an_umbrella_row_in_the_projects_list_says_what_it_waits_for(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    projects_page._serve_projects(rs, tmp_path)
    inbox_page._task(tmp_path, "pie-js", "pie-js-30-the-big-umbrella", front="blocked_on: \"split into stages, see below - do not dispatch this file itself\"\n")
    inbox_page._task(tmp_path, "pie-js", "pie-js-30-s1-first")
    inbox_page._task(tmp_path, "pie-js", "pie-js-30-s2-second", front="depends_on: pie-js-30-s1-first\n")
    context, page = _context(browser, "p390", "light")
    projects_page._open(page, base_url)
    projects_page._tap(page, "details.proj[data-o='pie-js'] > summary")
    row = page.locator("details.proj[data-o='pie-js'] .trow", has_text="pie-js-30-the-big-umbrella")
    assert "парасолька, етапів: 2" in row.inner_text()
    assert "Парасолька: сама не запускається" in row.inner_text(), "what it waits for, in words"
    context.close()


# ------------------------------------------------------------------ a check that verified nothing is not green

def test_validate_that_checked_nothing_is_not_a_green_tick(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    task_page._serve(rs, tmp_path)
    task_page._task(tmp_path, "demo-6-unverified")
    task_page._room(tmp_path, UNVERIFIED, "demo-6-unverified", {"mergeok": "false", "mergewhy": "перевірка не виміряна", "reviewok": "true"},
                    {"review_ok": True, "review_rounds": 1, "test_green": True, "test_line": "301 passed"},
                    {"facts": {"gate": {"open": False, "why": "перевірка не виміряна"}}, "actions": ["merge", "park"],
                     "hygiene": {"ok": True, "line": "чисто"}, "validate": {"ok": True, "line": "0 ok | 5 не перевірено (demo/ajax.php, …)"}})
    context, page = _context(browser, "p390", "dark")
    task_page._open(page, base_url, cid=UNVERIFIED)
    row = page.locator("#why .checklist li", has_text="validate")
    assert row.locator(".na").count() == 1 and row.locator(".ok").count() == 0, "○, not ✓: %s" % row.inner_text()
    assert "нічого не перевірено" in row.inner_text()
    assert page.locator("#why .checklist li", has_text="гігієна").locator(".ok").count() == 1, "a check that did verify stays green"
    assert "validate справді щось перевірить" in page.inner_text("#why .merge-line"), "and the merge line still waits for it"
    context.close()


# ------------------------------------------------------------------ the headline is one snapshot

def test_the_headline_never_says_all_lanes_are_taken_beside_no_live_rooms(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    mirror, state = tmp_path / "mirror", tmp_path / "autodispatch"
    mirror.mkdir()
    state.mkdir()
    rs.MIRROR, rs.AUTODISPATCH_STATE, rs.STATE_DIR = str(mirror), str(state), str(tmp_path / "panel-state")
    (state / "last.json").write_text(json.dumps({"at": time.time() - 60, "decision": "refused", "code": "lanes_full", "active": 2, "max_active": 2,
                                                 "why": "every lane this may use is taken (2 of 2)"}))
    context, page = _context(browser, "p390", "dark")
    page.goto(base_url + "/", wait_until="networkidle")
    page.wait_for_function("document.getElementById('weather').textContent.length > 0", timeout=10000)
    weather = page.inner_text("#weather").replace(chr(0xa0), " ")   # the page keeps a label and its number together with a no-break space
    assert "Працюють: 0" in weather and "не відкриваються" not in weather and "зайняті" not in page.inner_text("main"), weather
    context.close()


# ------------------------------------------------------------------ the four pages on a phone in the dark, for the record

def test_the_four_pages_on_a_phone_in_the_dark_for_the_record(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    now_page._serve(rs, tmp_path)                                          # Зараз: the queue, the lanes, the rooms
    context, page = _context(browser, "p390", "dark")
    now_page._open(page, base_url)
    _shot(page, "now_p390_dark", full=True)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    context.close()


def test_the_inbox_and_the_task_page_on_a_phone_in_the_dark_for_the_record(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    inbox_page._serve(rs, tmp_path)
    context, page = _context(browser, "p390", "dark")
    inbox_page._open(page, base_url)
    _shot(page, "inbox_p390_dark", full=True)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    page.goto(base_url + "/task?cid=" + inbox_page.MERGE, wait_until="networkidle")
    page.wait_for_selector("#hero", timeout=10000)
    _shot(page, "task_p390_dark", full=True)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    context.close()


def test_projects_expanded_on_a_phone_in_the_dark_for_the_record(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fleet(rs, tmp_path, filler=4)
    context, page = _context(browser, "p390", "dark")
    projects_page._open(page, base_url)
    projects_page._tap(page, "details.proj[data-o='pie-js'] > summary")
    page.wait_for_selector("details.proj[data-o='pie-js'][open]")
    page.wait_for_timeout(200)
    _shot(page, "projects_p390_dark_expanded", full=True)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    context.close()
