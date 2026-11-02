"""Tier 3: Пропозиції (`/proposed`), driven in a real browser against the real review-server.

The page lists every project's proposed tasks (drafts in `docs/TASKS/proposed/`), grouped by project, with a filter by project and by priority and a sort by
priority or age, all kept in the URL fragment. Each row has «у чергу», «відхилити» (asks why) and «відкрити»; a tick box per row and «у чергу (N)» move
several at once. Every move is the owner's commit through `POST /api/dash/task-edit`; what is asserted is what reached the repository, the page's own words
in Ukrainian and English, the top bar (one row, a quiet badge with the count) and, on a phone, no sideways scroll and a 44 px control.
"""
import json
import subprocess

import pytest

import conftest
from test_inbox_page import MEASURE, SIZES, _context, _press

IDEA, DRAFT, MINOR, NOTE, OLD = "demo-1-idea", "demo-2-draft", "demo-3-minor", "other-1-note", "other-2-old"
FILES = {
    "demo": {
        "docs/TASKS/demo-0-queued.md": "---\nid: demo-0-queued\nseverity: minor\nacceptance: \"queued already\"\n---\n\n# Queued already\n",
        "docs/TASKS/proposed/%s.md" % IDEA: "---\nid: %s\nsource: measurement\nseverity: major\npriority: P2\ndepends_on: [demo-0-queued]\nacceptance: \"the idea works: tests/test_idea.py::test_idea passes\"\n"
                                           "proposed_on: 2026-10-01\n---\n\n# The idea\n\nIt breaks **often**.\nSecond line.\n\nSecond paragraph.\n" % IDEA,
        "docs/TASKS/proposed/%s.md" % DRAFT: "---\nid: %s\nsource: owner\nseverity: bogus\nproposed_on: 2026-09-10\n---\n\n# A draft\n\nNo acceptance yet.\n" % DRAFT,
        "docs/TASKS/proposed/%s.md" % MINOR: "---\nid: %s\nsource: agent\nseverity: minor\nacceptance: \"it follows: tests/test_follow.py::test_it passes\"\nproposed_on: 2026-10-10\n---\n\n"
                                            "# Improvements after demo-1-idea\n\nA follow-up.\n" % MINOR,
    },
    "other": {
        "docs/TASKS/proposed/%s.md" % NOTE: "---\nid: %s\nsource: operator\nseverity: critical\nacceptance: \"it is noted: tests/test_note.py::test_it passes\"\nproposed_on: 2026-10-20\n---\n\n# A note\n\nUrgent.\n" % NOTE,
        "docs/TASKS/proposed/%s.md" % OLD: "---\nid: %s\nsource: audit\nseverity: low\nacceptance: \"it is old\"\nproposed_on: 2026-08-01\n---\n\n# An old one\n\nOld.\n" % OLD,
    },
}
TOTAL = 5
DIALOG = "dialog.ask[open]"


def _git(root, *args):
    done = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root)] + list(args), capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _world(rs, tmp_path):
    for project, files in FILES.items():
        root = tmp_path / "projects" / project
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        _git(root, "init", "-q", "-b", "main")
        _git(root, "config", "user.email", "t@example.com")
        _git(root, "config", "user.name", "t")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "init")
    snaps = tmp_path / "run-snapshots"
    snaps.mkdir(exist_ok=True)
    rs.SNAP_DIR = str(snaps)
    rs.MIRROR, rs.AUTODISPATCH_STATE = str(tmp_path / "mirror"), str(tmp_path / "autodispatch")
    rs.BRIDGE_STATE = str(tmp_path / "no-bridge-state.json")
    rs._CACHE.clear()
    return tmp_path / "projects"


def _open(page, base_url, fragment=""):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/proposed" + fragment, wait_until="networkidle", timeout=20000)
    page.wait_for_selector(".prow", timeout=10000)
    return errors


def _english(context):
    context.add_init_script("localStorage.setItem('reviewLang', 'en')")


def _row(task):
    return ".prow[data-id='%s']" % task


def _ids(page, project=None):
    return page.eval_on_selector_all((("details.proj[data-o='%s'] " % project) if project else "") + ".prow", "els => els.map(e => e.dataset.id)")


def _toast(page):
    page.wait_for_selector("#toast.show", timeout=10000)
    return page.inner_text("#toast")


def _total(page):
    return page.evaluate("document.querySelectorAll('.prow').length")


# ------------------------------------------------------------------ the page at both sizes and in both schemes

@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390"])
def test_the_page_has_no_sideways_scroll_no_low_contrast_and_big_enough_controls(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    width, _height, mobile = SIZES[size]
    assert page.evaluate("document.documentElement.dataset.theme") == scheme
    measured = page.evaluate(MEASURE)
    scroll = page.evaluate("document.documentElement.scrollWidth")
    context.close()
    assert not errors, errors
    assert scroll <= width, "page is %dpx wide at a set width of %d" % (scroll, width)
    assert not measured["low"], "text under WCAG AA: %s" % measured["low"][:6]
    assert not measured["small"], "text under 11px: %s" % measured["small"]
    if mobile:
        assert measured["taps"]["lt44"] == 0, "controls under 44px: %s" % measured["taps"]["list"][:6]


def test_the_top_bar_names_the_page_keeps_one_row_and_carries_a_quiet_count(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    _open(page, base_url)
    assert page.locator("#topbar a[href='/proposed'].on").inner_text().startswith("пропозиції")
    page.wait_for_selector("#topbar [data-badge=proposed]:not([hidden])")
    assert page.inner_text("#topbar [data-badge=proposed]") == str(TOTAL)
    shape = page.evaluate("""() => { const bar = document.querySelector('.topbar'), kids = Array.from(bar.children);
      return {bar: bar.getBoundingClientRect().height, tallest: Math.max(...kids.map(el => el.getBoundingClientRect().height)),
              chip: document.querySelector('#topbar [data-badge=proposed]').getBoundingClientRect().height}; }""")
    assert shape["bar"] <= shape["tallest"] * 1.8, "the bar did not wrap: %s" % shape
    assert shape["chip"] < 26, "a small chip beside the word, not a banner: %s" % shape
    page.goto(base_url + "/projects", wait_until="networkidle")
    page.wait_for_selector("#topbar [data-badge=proposed]:not([hidden])", timeout=10000)
    assert page.inner_text("#topbar [data-badge=proposed]") == str(TOTAL), "the count follows the owner to every page"
    context.close()


def test_on_a_phone_the_page_is_in_the_more_sheet_with_its_count(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, "p390", "light")
    _open(page, base_url)
    link = page.locator("#tabbar .sheet a[href='/proposed']")
    assert link.count() == 1 and link.text_content().startswith("пропозиції"), "the sheet is closed: its text is read, not looked at"
    page.locator("#tabbar details > summary").click()
    assert link.is_visible() and link.bounding_box()["height"] >= 44
    page.wait_for_function("document.querySelector('#tabbar .sheet [data-badge=proposed]').textContent === '%d'" % TOTAL)
    context.close()


# ------------------------------------------------------------------ what a row says

@pytest.mark.parametrize("lang", ["uk", "en"])
@pytest.mark.parametrize("size", ["desk", "p390"])
def test_a_row_says_what_the_owner_decides_by_in_either_language(browser, review_server_live, size, lang):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, size, "light")
    if lang == "en":
        _english(context)
    errors = _open(page, base_url)
    sub, h1 = page.inner_text("#sub"), page.inner_text("#h1")
    assert h1 == ("Пропозиції" if lang == "uk" else "Proposals")
    assert (("Запропонованих задач: %d" if lang == "uk" else "Proposed tasks: %d") % TOTAL) in sub
    assert page.locator("details.proj").count() == 2 and _ids(page, "demo") == [IDEA, MINOR, DRAFT] and _ids(page, "other") == [NOTE, OLD], "grouped by project, most urgent first"
    idea = page.inner_text(_row(IDEA))
    assert "The idea" in idea and "It breaks often. Second line." in idea and "Second paragraph" not in idea, "the first paragraph, no markdown"
    assert "measurement" in idea and "2026-10-01" in idea and "demo-0-queued" in idea and "P2" in idea
    assert ("велика" if lang == "uk" else "major") in idea and ("чекає на" if lang == "uk" else "waits for") in idea
    assert ("після" if lang == "uk" else "after") in page.inner_text(_row(MINOR)) and "demo-1-idea" in page.inner_text(_row(MINOR)), "an improvement names its parent"
    draft = page.inner_text(_row(DRAFT))
    assert ("немає приймання" if lang == "uk" else "no acceptance") in draft and ("немає пріоритету" if lang == "uk" else "no priority") in draft
    assert page.locator(_row(IDEA) + " [data-missing]").count() == 0
    buttons = page.locator(_row(IDEA) + " .tbtns .btn").all_inner_texts()
    assert buttons == (["у чергу", "відхилити", "відкрити"] if lang == "uk" else ["queue it", "reject", "open"]), buttons
    href = page.get_attribute(_row(IDEA) + " a[data-open]", "href")
    assert href == "/task?project=demo&task=" + IDEA
    context.close()
    assert not errors, errors


# ------------------------------------------------------------------ filters and sort, kept in the URL fragment

def test_the_filters_and_the_sort_narrow_the_rows_and_live_in_the_fragment(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    assert page.locator("#pf-project option").all_inner_texts() == ["усі проєкти (5)", "demo (3)", "other (2)"]
    page.select_option("#pf-project", "other")
    assert page.url.endswith("#project=other") and _ids(page) == [NOTE, OLD] and page.locator("details.proj").count() == 1
    assert "Показано 2 із 5" in page.inner_text("#sub")
    page.click("button[data-sev=critical]")
    assert page.url.endswith("#project=other&sev=critical") and _ids(page) == [NOTE]
    page.click("button[data-sev=critical]")
    page.select_option("#pf-project", "")
    assert page.url.endswith("/proposed") and _total(page) == TOTAL, "no filter, no fragment"
    page.click("button[data-sort=age]")
    assert page.url.endswith("#sort=age") and _ids(page, "demo") == [DRAFT, IDEA, MINOR] and _ids(page, "other") == [OLD, NOTE], "the oldest first"
    page.click("button[data-sort=age]")
    assert page.url.endswith("#sort=age&rev=1") and _ids(page, "demo") == [MINOR, IDEA, DRAFT], "the same button turns it round"
    page.click("button[data-sort=priority]")
    assert page.url.endswith("/proposed") and _ids(page, "demo") == [IDEA, MINOR, DRAFT]
    page.click("button[data-sev=none]")
    assert _ids(page) == [DRAFT] and page.locator("button[data-sev=none]").get_attribute("aria-pressed") == "true"
    context.close()
    assert not errors, errors


def test_a_link_with_a_fragment_opens_the_page_already_filtered(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, "p390", "light")
    errors = _open(page, base_url, "#project=demo&sev=major,none&sort=age")
    assert _ids(page) == [DRAFT, IDEA] and page.input_value("#pf-project") == "demo"
    assert page.locator("button[data-sort=age]").get_attribute("aria-pressed") == "true"
    assert page.locator("button[data-sev=major]").get_attribute("aria-pressed") == "true" and page.locator("button[data-sev=minor]").get_attribute("aria-pressed") == "false"
    page.goto(base_url + "/proposed#project=nowhere", wait_until="networkidle")
    page.wait_for_selector("#empty:not([hidden])")
    assert "немає" in page.inner_text("#empty")
    context.close()
    assert not errors, errors


def test_the_projects_page_links_each_project_to_its_proposals(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    page.goto(base_url + "/projects", wait_until="networkidle")
    page.wait_for_selector("details.proj", timeout=10000)
    link = page.locator("details.proj[data-o='demo'] > summary a.pprop")
    assert link.inner_text() == "пропозицій: 3" and page.locator("details.proj[data-o='other'] > summary a.pprop").inner_text() == "пропозицій: 2"
    assert page.locator("details.proj[data-o='demo']").count() == 1 and page.locator("details.proj[data-o='other']").count() == 1, "a project with only proposals is a card, not a one-line leftover"
    link.click()
    page.wait_for_selector(".prow")
    assert page.url.endswith("/proposed#project=demo") and _ids(page) == [IDEA, MINOR, DRAFT]
    context.close()


# ------------------------------------------------------------------ the moves

@pytest.mark.parametrize("lang", ["uk", "en"])
@pytest.mark.parametrize("size", ["desk", "p390"])
def test_queue_is_one_owner_commit_the_row_leaves_and_a_not_ready_draft_offers_a_fix_instead(browser, review_server_live, size, lang):
    base_url, _token, rs, tmp_path = review_server_live
    projects = _world(rs, tmp_path)
    context, page = _context(browser, size, "light")
    if lang == "en":
        _english(context)
    errors = _open(page, base_url)
    _press(page, _row(IDEA) + " [data-tc=queue]")
    page.wait_for_selector(_row(IDEA), state="detached", timeout=15000)
    assert (projects / "demo" / "docs" / "TASKS" / (IDEA + ".md")).is_file() and not (projects / "demo" / "docs" / "TASKS" / "proposed" / (IDEA + ".md")).exists()
    assert _git(projects / "demo", "log", "-1", "--format=%an|%s").strip() == "owner|task: %s moved proposed -> queue by the owner" % IDEA
    assert (IDEA + (": у черзі." if lang == "uk" else ": queued.")) in _toast(page)
    assert _total(page) == TOTAL - 1 and page.text_content("#topbar [data-badge=proposed]" if size == "desk" else "#tabbar .sheet [data-badge=proposed]") == str(TOTAL - 1)
    # A draft the readiness check refuses (no acceptance, so no check) has no queue (the owner, 2026-11-02): "suggest a fix", "reject", "open".
    buttons = page.locator(_row(DRAFT) + " .tbtns .btn").all_inner_texts()
    assert buttons == (["запропонувати виправлення", "відхилити", "відкрити"] if lang == "uk" else ["suggest a fix", "reject", "open"]), buttons
    assert page.locator(_row(DRAFT) + " .pick").count() == 0 and page.locator(_row(DRAFT) + " [data-notready]").count() == 1
    assert (projects / "demo" / "docs" / "TASKS" / "proposed" / (DRAFT + ".md")).is_file()
    context.close()
    assert not errors, errors


@pytest.mark.parametrize("size", ["desk", "p390"])
def test_reject_asks_for_its_reason_and_writes_it_with_the_move(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    projects = _world(rs, tmp_path)
    context, page = _context(browser, size, "light")
    errors = _open(page, base_url)
    _press(page, _row(OLD) + " [data-tc=reject]")
    page.wait_for_selector(DIALOG + " [data-f=note]")
    page.locator(DIALOG + " button.danger").click()
    page.wait_for_function("document.querySelector('dialog.ask[open] [data-said]').textContent.trim().length > 0")
    assert "потрібна причина" in page.inner_text(DIALOG + " [data-said]") and (projects / "other" / "docs" / "TASKS" / "proposed" / (OLD + ".md")).is_file(), "no reason, no rejection"
    page.fill(DIALOG + " [data-f=note]", "measured: not needed")
    page.locator(DIALOG + " button.danger").click()
    page.wait_for_selector(DIALOG, state="detached", timeout=15000)
    page.wait_for_selector(_row(OLD), state="detached", timeout=15000)
    moved = projects / "other" / "docs" / "TASKS" / "rejected" / (OLD + ".md")
    assert moved.is_file() and "measured: not needed" in moved.read_text(encoding="utf-8") and "status: rejected" in moved.read_text(encoding="utf-8")
    assert _git(projects / "other", "log", "-1", "--format=%an|%s").strip() == "owner|task: %s moved proposed -> rejected by the owner" % OLD
    assert _ids(page, "other") == [NOTE]
    context.close()
    assert not errors, errors


@pytest.mark.parametrize("size", ["desk", "p390"])
def test_several_ticked_rows_are_queued_together_after_one_question_and_a_not_ready_one_cannot_be_ticked(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    projects = _world(rs, tmp_path)
    context, page = _context(browser, size, "light")
    errors = _open(page, base_url)
    assert page.is_disabled("#pbulkq") and "(0)" in page.inner_text("#pbulkq")
    assert page.locator(_row(DRAFT) + " .pick").count() == 0 and page.locator(_row(OLD) + " .pick").count() == 0, "a not-ready draft has no tick box"
    for task in (IDEA, MINOR):
        _press(page, _row(task) + " .pick")
    assert page.inner_text("#pbulkq") == "у чергу (2)" and not page.is_disabled("#pbulkq")
    _press(page, "#pbulkq")
    page.wait_for_selector(DIALOG + " button.go")
    assert "2" in page.inner_text(DIALOG)
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(DIALOG, state="detached")
    assert "2 із 2" in _toast(page)
    for task in (IDEA, MINOR):
        assert (projects / "demo" / "docs" / "TASKS" / (task + ".md")).is_file(), task
    assert (projects / "demo" / "docs" / "TASKS" / "proposed" / (DRAFT + ".md")).is_file()
    assert _git(projects / "demo", "log", "--format=%an", "-3").split() == ["owner", "owner", "t"], "one owner commit each"
    page.wait_for_selector(_row(IDEA), state="detached")
    assert _ids(page, "demo") == [DRAFT] and page.inner_text("#pbulkq") == "у чергу (0)", "the moved ones are not counted"
    context.close()
    assert not errors, errors


def test_select_all_ticks_what_is_shown_and_nothing_else(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url, "#project=other")
    page.locator("label.pick:has(#pall)").click()                 # `other`: NOTE is ready, OLD is not (no check) and cannot be ticked
    assert page.inner_text("#pbulkq") == "у чергу (1)" and page.locator("input[data-pick]:checked").count() == 1
    page.select_option("#pf-project", "")
    assert page.inner_text("#pbulkq") == "у чергу (1)" and page.locator("input[data-pick]:checked").count() == 1 and not page.is_checked("#pall"), "one of the three ready"
    page.locator("label.pick:has(#pall)").click()
    assert page.inner_text("#pbulkq") == "у чергу (3)" and page.is_checked("#pall")
    page.locator("label.pick:has(#pall)").click()
    assert page.inner_text("#pbulkq") == "у чергу (0)" and page.locator("input[data-pick]:checked").count() == 0 and page.is_disabled("#pbulkq")
    context.close()
    assert not errors, errors


def test_the_language_switch_redraws_the_page_and_the_bar_keeps_its_count(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    page.click("#lang")
    page.wait_for_function("document.querySelector('#h1').textContent === 'Proposals'")
    assert page.inner_text("#pbulkq") == "queue (0)" and page.locator("#pf-project option").first.inner_text() == "all projects (5)"
    assert page.locator("#topbar a[href='/proposed']").inner_text().startswith("proposals"), json.dumps(page.locator("#topbar a[href='/proposed']").inner_text())
    assert page.inner_text("#topbar [data-badge=proposed]") == str(TOTAL), "the badge survives a redraw of the bar"
    context.close()
    assert not errors, errors


# ------------------------------------------------------------------ "suggest a fix" on a not-ready draft (2026-11-02)

def test_a_not_ready_draft_offers_a_fix_shows_its_diff_and_apply_is_one_owner_commit(browser, review_server_live, monkeypatch):
    base_url, _token, rs, tmp_path = review_server_live
    projects = _world(rs, tmp_path)
    fixed = "it is old: tests/test_old.py::test_it fails before the change and passes after it"
    monkeypatch.setattr(rs._rigcore_taskfix, "ask_lead", lambda system, user, task="", deadline=None: json.dumps({"acceptance": fixed}))
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    assert page.locator(_row(OLD) + " [data-notready]").count() == 1 and page.locator(_row(OLD) + " [data-tc=suggest]").inner_text() == "запропонувати виправлення"
    assert page.locator(_row(IDEA) + " [data-tc=suggest]").count() == 0, "a ready draft is queued, not fixed"
    head = _git(projects / "other", "rev-parse", "HEAD")
    _press(page, _row(OLD) + " [data-tc=suggest]")
    page.wait_for_selector(DIALOG + " pre.diff ins", timeout=15000)
    assert fixed in page.inner_text(DIALOG + " pre.diff") and page.locator(DIALOG + " [data-fx-ready]").count() == 1
    assert _git(projects / "other", "rev-parse", "HEAD") == head, "a suggestion writes nothing"
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(DIALOG, state="detached", timeout=15000)
    assert "застосовано" in _toast(page)
    assert _git(projects / "other", "log", "-1", "--format=%an|%s").strip() == "owner|task: %s edited by the owner" % OLD
    assert fixed in (projects / "other" / "docs" / "TASKS" / "proposed" / (OLD + ".md")).read_text(encoding="utf-8")
    page.wait_for_selector(_row(OLD) + " [data-tc=queue]", timeout=25000)
    assert page.locator(_row(OLD) + " [data-notready]").count() == 0, "ready now: the queue button is back"
    context.close()
    assert not errors, errors
