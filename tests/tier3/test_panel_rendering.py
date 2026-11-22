"""Tier 3: rendering, local, headless browser.

Scoped to what a headless Chromium page can check quickly and reliably against the tier-2 server:
zero console errors, no raw i18n key visible in the rendered page, no horizontal overflow on the main
list, no NaN/garbage dates, and /dash's own summary cards matching the same numbers the APIs they are built from would give a caller directly. Run at both
1440x900 and 390x844 (the `page` fixture parametrizes both).
"""
import json
import os
import re
import time

from playwright.sync_api import expect

from conftest import READY_TIMEOUT_MS, add_conversation, get_json, goto_ready

RAW_I18N_KEY = re.compile(r"\b(?:p|bkt|a|k|o|c)_[A-Za-z][A-Za-z0-9_]*\b")


def _ready_for(url):
    """The element each page has drawn once its first data is in: /dash fills its summary cards from the APIs; the others have the shared top bar."""
    return "#cards .card" if url.split("?")[0].rstrip("/").endswith("/dash") else "nav.topbar"


def _load_and_collect_console_errors(page, url):
    errors = []
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    goto_ready(page, url, _ready_for(url))
    # Give any deferred fetch()-driven redraw a moment to finish before we inspect the DOM.
    page.wait_for_timeout(300)
    return errors


def test_dash_page_loads_with_no_console_errors_and_no_raw_i18n_keys(page, review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    errors = _load_and_collect_console_errors(page, base_url + "/dash")
    assert errors == [], "console errors on /dash: %r" % errors

    body_text = page.inner_text("body")
    leaked = sorted(set(RAW_I18N_KEY.findall(body_text)))
    assert not leaked, "raw i18n key(s) visible on /dash instead of a translated label: %r" % leaked


def test_projects_page_loads_with_no_console_errors(page, review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    errors = _load_and_collect_console_errors(page, base_url + "/projects")
    assert errors == [], "console errors on /projects: %r" % errors


def test_dash_page_has_no_horizontal_overflow(page, review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _load_and_collect_console_errors(page, base_url + "/dash")
    overflow = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 1, "the dash page scrolls horizontally by %spx" % overflow


def test_dash_page_dates_render_sanely_no_nan_no_future(page, review_server_live):
    """Loose but real: any rendered date-shaped text must not read literally as NaN, and no rendered
    ISO-8601 date/time must fall further in the future than a small clock-skew allowance."""
    base_url, token, rs, tmp_path = review_server_live
    _load_and_collect_console_errors(page, base_url + "/dash")
    body_text = page.inner_text("body")
    assert "NaN" not in body_text, "a date/number rendered as NaN somewhere on /dash"

    from datetime import datetime, timedelta, timezone
    iso_dates = re.findall(r"\b(20\d\d-\d\d-\d\d)\b", body_text)
    today_ceiling = (datetime.now(timezone.utc) + timedelta(days=1)).date()
    for text in iso_dates:
        year, month, day = (int(part) for part in text.split("-"))
        assert datetime(year, month, day).date() <= today_ceiling, (
            "a rendered date (%s) is in the future" % text)


def test_dash_summary_cards_match_the_apis_they_are_built_from(page, review_server_live):
    """The `card()` numbers under /dash's "Разом" heading (review-server's `drawCards()`) are meant to
    be plain reads of /api/dash/rooms and /api/dash/tasks, not a second count of the same thing - a
    fixture with a known number of rooms/tasks proves the two agree. Scoped to the four unformatted
    integers (cardRunning/cardRooms/cardOpen/cardDone); cardTokens/cardRoomShare go through mtok()/a
    percentage and cardCalls/cardFailed need a full usage.json snapshot, none of which this fixture
    needs to prove the pass-through itself."""
    base_url, token, rs, tmp_path = review_server_live

    add_conversation("dashroomA", execution_status="running")
    add_conversation("dashroomB", execution_status="running")
    add_conversation("dashroomC", execution_status="finished")

    projects_root = tmp_path / "projects"
    tasks_dir = projects_root / "demo-proj" / "docs" / "TASKS"
    done_dir = tasks_dir / "done"
    done_dir.mkdir(parents=True, exist_ok=True)
    (tasks_dir / "open-one.md").write_text("# open one\n", encoding="utf-8")
    (tasks_dir / "open-two.md").write_text("# open two\n", encoding="utf-8")
    (tasks_dir / "open-three.md").write_text("# open three\n", encoding="utf-8")
    (done_dir / "done-one.md").write_text("# done one\n", encoding="utf-8")

    errors = _load_and_collect_console_errors(page, base_url + "/dash")
    assert errors == [], "console errors on /dash: %r" % errors
    page.wait_for_timeout(300)

    def card_value(label_text):
        card = page.locator("#cards .card", has_text=label_text)
        assert card.count() == 1, "expected exactly one card labelled %r, found %d" % (
            label_text, card.count())
        return card.locator("b").inner_text().strip()

    # uk labels, review-server's own DICT (dash's addDict): cardRunning/cardRooms/cardOpen/cardDone.
    assert card_value("кімнат у роботі") == "2", "2 of 3 fixture rooms are running"
    assert card_value("кімнат на сервері") == "3", "/api/dash/rooms carries all 3 fixture rooms"
    assert card_value("відкритих задач") == "3", "3 open docs/TASKS/*.md files were fixtured"
    assert card_value("закритих") == "1", "1 docs/TASKS/done/*.md file was fixtured"


# rig-panel-2026-09-28-the-dashboard-shows-throughput: drawThroughput() (review-server) must render
# exactly what /api/dash/throughput computed - the same "no second, disagreeing count" rule the summary
# cards test above already proves for /api/dash/rooms and /api/dash/tasks.
def test_dash_throughput_table_matches_the_api(page, review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    now = time.time()
    (tmp_path / "reviews").mkdir(exist_ok=True, parents=True)
    (tmp_path / "reviews" / "aaaa1111-0000-0000-0000-000000000001.decision.result").write_text(
        json.dumps({
            "cid": "aaaa1111-0000-0000-0000-000000000001", "id": "", "action": "merge",
            "state": "merged",
            "text": "Злито в t: demo-proj abc1234. Гілку видалено, проект відпущено.",
            "at": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - 3600)) + ".000000Z",
            "results": [],
        }), encoding="utf-8")
    rs._tp_journalctl = lambda unit, since_arg, timeout=25: None

    status, api_body = get_json(base_url, "/api/dash/throughput", token)
    assert status == 200

    errors = _load_and_collect_console_errors(page, base_url + "/dash")
    assert errors == [], "console errors on /dash: %r" % errors
    page.wait_for_timeout(300)

    row = page.locator("table[data-name=throughput] tbody tr").first
    assert row.count() == 1, "expected the throughput table's first row (tasks merged) to render"
    cells = row.locator("td")
    for i, window in enumerate(("1", "7", "30")):
        rendered = cells.nth(i + 1).inner_text().strip()
        expected = str(api_body["by_window"][window]["merged"]["decisions"])
        assert rendered == expected, (
            "throughput table's merged-decisions cell for the %s-day window reads %r, /api/dash/"
            "throughput says %r" % (window, rendered, expected))


def test_top_nav_is_a_single_row_on_every_page(page, review_server_live):
    """panel.css's own comment names the bug: wrapping put the tabs on one line and the outside
    links + language button on a second - fine until "провайдери" and "налаштування" pushed the tab
    row itself past one line too (measured on a live 390x844 screenshot: 3 rows total). The bar
    scrolls sideways now instead; every direct child must sit on the same line, at every width this
    panel is used at, not only the one the bug was measured on."""
    base_url, token, rs, tmp_path = review_server_live
    for path in ("/", "/projects", "/proposed", "/dash", "/providers", "/settings"):
        _load_and_collect_console_errors(page, base_url + path)
        # `align-items:center` puts a button and a link (different heights) at different `top`
        # offsets on the very same line, so a per-child `top` comparison is not what "one row" means
        # here - the bar's *own* box is: tall enough for wrapped rows only if it actually wrapped.
        # `overflow-x:auto` (panel.css, <=640px) means a wrap would show up as height, never width.
        metrics = page.evaluate("""() => {
          const bar = document.querySelector('.topbar');
          const kids = Array.from(bar.children);
          const tallestChild = Math.max(...kids.map(el => el.getBoundingClientRect().height));
          return {barHeight: bar.getBoundingClientRect().height, tallestChild: tallestChild};
        }""")
        assert metrics["tallestChild"] > 0, "the top bar on %s has no children at all" % path
        assert metrics["barHeight"] <= metrics["tallestChild"] * 1.8, (
            "the top bar on %s is %.0fpx tall against a %.0fpx tallest child - it has wrapped to "
            "more than one row" % (path, metrics["barHeight"], metrics["tallestChild"]))


# rig-panel-2026-09-29 UX audit - four findings, one test group each. Evidence:
# docs/research/2026-09-29-panel-ux-audit.md, docs/TASKS/proposed/rig-panel-2026-09-29-*.md.

# ---------------------------------------------------------------- finding 1: mobile nav collapse
def test_top_nav_links_are_all_tappable_at_390x844_on_every_page(page, review_server_live):
    """rig-panel-2026-09-29-mobile-nav-disappears-on-the-review-page: measured live, `/`'s own
    `nav.topbar` rendered at 0.8px tall at 390x844 - present in the DOM, invisible and untappable -
    while every other page showed it at a normal ~39px. Every direct child of the bar (the brand link,
    each tab, each external link, the EN/UK button) must have a real, non-zero box whose own centre
    point hit-tests back to itself, on every one of the five pages, not only the ones that happened to
    avoid the bug."""
    viewport = page.viewport_size or {}
    if viewport.get("width", 0) > 500:
        import pytest as _pytest
        _pytest.skip("the review page's nav collapse was a 390px-width bug; the desktop layout never "
                     "showed it")
    base_url, token, rs, tmp_path = review_server_live
    heights = {}
    for path in ("/", "/projects", "/proposed", "/dash", "/providers", "/settings"):
        goto_ready(page, base_url + path)
        page.wait_for_timeout(200)
        result = page.evaluate("""() => {
          const bar = document.querySelector('nav.topbar');
          if(!bar) return null;
          const barRect = bar.getBoundingClientRect();
          // panel.css's own design for a narrow viewport is a bar that scrolls sideways instead of
          // wrapping (`overflow-x:auto`, confirmed elsewhere by `test_top_nav_is_a_single_row_on_
          // every_page`) - exactly like a real thumb would, each link is scrolled into view before
          // its own centre point is hit-tested, rather than measured at whatever `scrollLeft` the bar
          // happened to start at.
          // On a phone the redesign moves the page links to the sticky bottom bar (`.tabbar`, tested on the
          // Now page) and the top bar keeps the brand and the two switches: a link that is `display:none`
          // here is not a link that collapsed to 0.8px, which is what this test exists to catch.
          // `.gap` (panel.css) is a plain flex spacer with no content and no click meaning of its own -
          // real nav items are the brand link, every `a`, and the EN/UK `button`.
          const kids = Array.from(bar.children).filter(el => el.tagName !== "SPAN" && getComputedStyle(el).display !== "none").map(el => {
            el.scrollIntoView({inline: 'nearest', block: 'nearest'});
            const r = el.getBoundingClientRect();
            const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
            const hit = document.elementFromPoint(cx, cy);
            return {tag: el.tagName, text: (el.textContent || '').slice(0, 24),
                    height: r.height, hit: hit === el || el.contains(hit),
                    hitTag: hit ? hit.tagName : null, hitCls: hit ? hit.className : null,
                    rectTop: r.top, rectLeft: r.left, cx: cx, cy: cy};
          });
          return {barHeight: barRect.height, barTop: barRect.top, kids: kids};
        }""")
        assert result is not None, "no nav.topbar rendered on %s" % path
        heights[path] = result["barHeight"]
        assert len(result["kids"]) > 0, "nav.topbar has no children on %s" % path
        for item in result["kids"]:
            assert item["height"] >= 20, (
                "%s: %s %r is only %.1fpx tall - effectively invisible (measured live at 0.8px "
                "before the fix)" % (path, item["tag"], item["text"], item["height"]))
            assert item["hit"], (
                "%s: %s %r's own centre point (%.1f,%.1f, rect top=%.1f left=%.1f) does not "
                "hit-test back to it (got %s.%s instead) - not tappable, barTop=%.1f"
                % (path, item["tag"], item["text"], item["cx"], item["cy"], item["rectTop"],
                   item["rectLeft"], item["hitTag"], item["hitCls"], result["barTop"]))
    # The exact comparison the finding itself measured (0.8px vs 39.15px before the fix).
    assert abs(heights["/"] - heights["/projects"]) <= 2, (
        "/'s nav.topbar is %.1fpx tall against /projects's %.1fpx - still not the same bar"
        % (heights["/"], heights["/projects"]))


# ---------------------------------------------------------------- finding 2: nested clickable rows
def _write_notice(rs, nid, text, severity="warning", host="h1", category="rooms", at=None):
    """One line in the notices inbox rig-notify writes - review-server reads every `*.jsonl` file
    under NOTICE_DIR (`notice_paths()`), so a fixture only has to write one there. Default severity
    is "warning", not "info": rig-host-2026-09-29-the-notice-feed-repeats-itself made the unread
    badge (and so the "mark all read" button this file's own tests need to render) count only
    warn/action-tier severities - an info-tier notice is still listed, just not what shows as unread."""
    os.makedirs(rs.NOTICE_DIR, exist_ok=True)
    row = {"id": nid, "at": at if at is not None else time.time(), "text": text,
           "severity": severity, "host": host, "category": category,
           "iso": "2026-09-29T00:00:00Z"}
    with open(os.path.join(rs.NOTICE_DIR, "fixture.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def test_dash_notices_row_click_toggles_expand_without_marking_read(page, review_server_live):
    """rig-panel-2026-09-29-nested-clickable-rows-trigger-the-wrong-action: "mark all read" used to
    sit inline inside the same clickable div that expands/collapses the notices block - live, on the
    real panel, an expand-click landed on it instead and read-marked ~212 real notices, with no way
    back (no "mark unread" exists). The button must now be spatially separate from the toggle's own
    box, and a click aimed at the toggle's own text must expand it without touching the unread count."""
    base_url, token, rs, tmp_path = review_server_live
    _write_notice(rs, "notice1", "something happened")
    _write_notice(rs, "notice2", "something else happened")
    _load_and_collect_console_errors(page, base_url + "/dash")
    page.wait_for_timeout(300)

    toggle = page.locator("#noticesToggle")
    assert toggle.count() == 1
    mark_btn = page.locator("#noticesMark")
    assert mark_btn.count() == 1, "expected the mark-all-read button to render with unread notices"

    t_box, b_box = toggle.bounding_box(), mark_btn.bounding_box()
    assert t_box and b_box
    overlap = not (b_box["x"] >= t_box["x"] + t_box["width"] - 1 or
                  t_box["x"] >= b_box["x"] + b_box["width"] - 1 or
                  b_box["y"] >= t_box["y"] + t_box["height"] - 1 or
                  t_box["y"] >= b_box["y"] + b_box["height"] - 1)
    assert not overlap, "the mark-all-read button's own box overlaps the toggle row's own box"

    before = toggle.inner_text()
    assert before.startswith("▸"), "expected the notices block to start folded"
    toggle.click(position={"x": 5, "y": 5})
    page.wait_for_timeout(200)
    after = page.locator("#noticesToggle").inner_text()
    assert after.startswith("▾"), "clicking the row's own text must still expand it"
    assert page.locator("#noticesMark").count() == 1, (
        "the notices must still be unread after an expand-only click")


def test_dash_notices_mark_all_read_asks_before_acting(page, review_server_live):
    """The button that just proved it can fire by accident, with no undo, now asks first - the same
    `ask()` dialog every other real action on the panel already uses."""
    base_url, token, rs, tmp_path = review_server_live
    _write_notice(rs, "noticeA", "one notice")
    _load_and_collect_console_errors(page, base_url + "/dash")
    page.wait_for_timeout(300)

    page.locator("#noticesMark").click()
    page.wait_for_timeout(150)
    dialog = page.locator("dialog.ask")
    assert dialog.count() == 1, "expected a confirm dialog before marking every notice read"
    dialog.locator("button[value=no]").click()
    page.wait_for_timeout(150)
    assert page.locator("#noticesMark").count() == 1, (
        "cancelling the confirm dialog must leave the notices unread")

    page.locator("#noticesMark").click()
    page.wait_for_timeout(150)
    page.locator("dialog.ask button.danger").click()
    # the redraw after the POST, awaited rather than slept for
    expect(page.locator("#noticesMark")).to_have_count(0, timeout=READY_TIMEOUT_MS)


def test_dash_rooms_group_header_carries_a_unit(page, review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    add_conversation("roomcount1", execution_status="running", tags={"project": "demo-proj"})
    _load_and_collect_console_errors(page, base_url + "/dash")
    page.wait_for_timeout(300)

    header = page.locator(
        "#rooms details.grp[data-page=dash-rooms][data-proj='demo-proj'] > summary").first
    assert header.count() == 1
    text = header.inner_text()
    assert "кімнат" in text or "room" in text.lower(), (
        "expected /dash's rooms-block project count to carry a unit, got %r" % text)
