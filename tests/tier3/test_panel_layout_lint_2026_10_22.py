"""Tier 3: the panel's layout lint (rig/panel-layout-lint.js, the same file rig/panel-smoke runs on the live panel) on fixtures.

The owner's second pass of 2026-10-22: after the width/centring/type-scale fix, padding was still missing and sections still
did not separate INSIDE components. Three rules, in the desk (1440) and the phone (390), in the light and the dark theme, with
every <details> open:
  1  no box extends past what holds it (the viewport; an overflow:hidden parent), and a box that scrolls sideways says so
  2  two stacked card-like blocks are at least 8px apart (a fold after a card group included)
  3  a card on its parent's own surface has an inset: its border does not sit on the parent's padding edge
Rendered from fixtures: an inbox card with ALL its disclosures (the room's words, the task's words, what was tried, the error text),
the inbox's own cards and folds, an expanded project row (settings fold, pause button, task rows, closed fold) and /dash at the
phone's width (the totals, the rooms and the lanes as cards). A sanity test proves the lint is not vacuous: a hand-made page with
each defect gets each finding.
"""
import os

import conftest
import test_inbox_page as inbox_page
import test_projects_page as projects_page
from test_inbox_page import OPEN_ALL

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LINT_JS = open(os.path.join(REPO, "rig", "panel-layout-lint.js"), encoding="utf-8").read()


def lint(page):
    """The findings of the three rules in both themes, every <details> open: ["[theme] rule N: selector (-> other): why"]."""
    page.evaluate(OPEN_ALL)
    page.wait_for_timeout(150)
    out = []
    for theme in ("light", "dark"):
        page.evaluate("theme => { document.documentElement.dataset.theme = theme; }", theme)
        for item in page.evaluate(LINT_JS):
            out.append("[%s] rule %d: %s%s: %s" % (theme, item["rule"], item["a"], (" -> " + item["b"]) if item["b"] else "", item["why"]))
    return sorted(set(out))


# One card with everything a card can carry: a title, the sentence, the task's words, the room's words, what was tried, the room's
# error text and three actions. This is `rigcore.panel.inbox`'s shape for a task the rig gave up on.
FULL_CARD = {
    "id": "zz-full", "state": "gaveup", "kind": "gaveup", "project": "demo", "room": "abcdef12-0000-0000-0000-000000000000",
    "waiting_min": 90, "task": "demo-all-the-disclosures",
    "reason": {"code": "owner_park", "vars": {"reason": "rooms abcdef12, 12345678 left nothing in the tree", "what": "the task file's own words, quoted"}},
    "why": "the room's own last words, a few sentences long, so the fold has something to hold",
    "error": {"kind": "timeout", "raw": "Traceback (most recent call last): the provider did not answer"},
    "tried": {"rooms": 3, "list": [
        {"cid": "abcdef12", "room": "abcdef12-0000", "status": "finished", "outcome": "empty", "verdict": "changes", "rounds": 2, "note": "left nothing"},
        {"cid": "12345678", "room": "12345678-0000", "status": "error", "outcome": "", "verdict": "", "rounds": 0, "note": ""}]},
    "actions": [{"key": "scratch", "on": True, "style": "go"}, {"key": "continue", "on": True, "style": ""}, {"key": "close", "on": True, "style": ""}],
}


def _assert_clean(findings, where):
    assert findings == [], "%s: %d layout finding(s):\n  %s" % (where, len(findings), "\n  ".join(findings))


# ------------------------------------------------------------------ the lint itself

def test_the_lint_finds_each_defect_it_names_and_nothing_in_a_clean_page(browser):
    context = browser.new_context(viewport={"width": 800, "height": 600})
    page = context.new_page()
    bad = ("<body style='margin:0;background:#fff'>"
           "<div style='border:1px solid #000;height:40px;width:300px'></div>"                                          # a
           "<div style='border:1px solid #000;height:40px;width:300px;margin-top:2px'></div>"                           # b: 2px under a (rule 2)
           "<div style='border:1px solid #000;width:300px;background:#fff;margin-top:20px'>"                            # c
           "<div style='border:1px solid #000;height:30px'></div></div>"                                                # d: on c's surface, no inset (rule 3)
           "<div style='width:100px;overflow:hidden;margin-top:20px'><div style='width:300px;height:20px'></div></div>"  # e: cut off (rule 1)
           "<div style='width:2000px;height:10px'></div></body>")                                                       # the page scrolls sideways (rule 1)
    page.set_content(bad)
    found = page.evaluate(LINT_JS)
    assert {item["rule"] for item in found} == {1, 2, 3}, found
    page.set_content("<body style='margin:0;background:#fff'>"
                     "<div style='border:1px solid #000;height:40px;width:300px'></div>"
                     "<div style='border:1px solid #000;height:40px;width:300px;margin-top:12px;background:#eee;padding:12px'>"
                     "<div style='border:1px solid #000;height:30px;background:#fff'></div></div></body>")
    assert page.evaluate(LINT_JS) == []
    context.close()


def test_a_box_that_scrolls_sideways_needs_its_edge_shadow(browser):
    context = browser.new_context(viewport={"width": 800, "height": 600})
    page = context.new_page()
    box = "<div style='width:200px;overflow-x:auto;%s'><div style='width:600px;height:20px'></div></div>"
    page.set_content("<body style='margin:0'>" + box % "")
    assert [item["rule"] for item in page.evaluate(LINT_JS)] == [1]
    page.set_content("<body style='margin:0'>" + box % "background:linear-gradient(red,red) local")
    assert page.evaluate(LINT_JS) == []
    context.close()


# ------------------------------------------------------------------ the pages

def test_an_inbox_card_with_every_disclosure_and_the_folds_after_the_card_group_are_laid_out(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    inbox_page._serve(rs, tmp_path)
    conftest.tier2.list_project("demo")
    for i in range(5):                                  # five given up: three cards, then the "ще 3" fold, then the hint fold
        inbox_page._task(tmp_path, "demo", "demo-held-%d" % i)
        inbox_page._park(rs, tmp_path, "demo", "demo-held-%d" % i, "9a721b1%d" % i)
    inbox_page._open(page, base_url)
    page.wait_for_selector("#g-gaveup .pcard", timeout=8000)
    page.evaluate("""card => document.getElementById('g-gaveup').insertAdjacentHTML('beforeend', Cards.html(card, '/task?cid=x'))""", FULL_CARD)
    card = page.locator(".pcard[data-id=zz-full]")
    assert card.locator("details").count() >= 4, "the room's words, the task's words, what was tried and the error text: " + card.inner_text()
    assert page.locator("#hint").is_visible(), "the fold after the card group is on the page"
    _assert_clean(lint(page), "/inbox at %spx" % page.viewport_size["width"])
    # the sections of the card are told apart: the header strip and the actions sit under a 1px rule
    rules = card.evaluate("""el => ({hd: getComputedStyle(el.querySelector(':scope > .hd')).borderBottomWidth,
                                     acts: getComputedStyle(el.querySelector(':scope > .acts')).borderTopWidth})""")
    assert rules == {"hd": "1px", "acts": "1px"}, rules


def test_an_expanded_project_row_has_its_parts_inset_and_apart(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    projects_page._serve_projects(rs, tmp_path)
    projects_page._open(page, base_url)
    page.evaluate(OPEN_ALL)
    assert page.locator("details.proj[open] details.fold[data-o$=':set']").count() >= 1, "the settings fold of an open project"
    assert page.locator("details.proj[open] .pctl").count() >= 1, "the pause button of an open project"
    _assert_clean(lint(page), "/projects at %spx" % page.viewport_size["width"])
    # nothing inside the card touches its edge: the body is inset, the settings fold is a raised panel of its own
    geometry = page.evaluate("""() => { const proj = document.querySelector('details.proj[open]'), fold = proj.querySelector('details.fold'), pause = proj.querySelector('.pctl');
      const p = proj.getBoundingClientRect(), f = fold.getBoundingClientRect(), b = pause.getBoundingClientRect();
      return {inset: Math.round(f.left - p.left), gap: Math.round(b.top - f.bottom), fold: getComputedStyle(fold).backgroundColor, card: getComputedStyle(proj).backgroundColor}; }""")
    assert geometry["inset"] >= 12 and geometry["gap"] >= 8 and geometry["fold"] != geometry["card"], geometry


def test_dash_at_the_phones_width_wraps_its_totals_and_cards_its_tables(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    conftest.add_conversation("lintroomA", execution_status="running", tags={"project": "demo-proj", "task": "open-one"})
    conftest.add_conversation("lintroomB", execution_status="finished", tags={"project": "demo-proj", "task": "open-two"})
    conftest.add_conversation("lintroomC", execution_status="running", tags={"project": "other-proj", "task": "open-three"})
    tasks = tmp_path / "projects" / "demo-proj" / "docs" / "TASKS"
    (tasks / "done").mkdir(parents=True, exist_ok=True)
    for name in ("open-one", "open-two", "open-three"):
        (tasks / (name + ".md")).write_text("# %s\n" % name, encoding="utf-8")
    page.goto(base_url + "/dash", wait_until="networkidle", timeout=20000)
    page.wait_for_selector("#cards .card", timeout=10000)
    page.wait_for_selector("#rooms details.grp", timeout=10000)
    width = page.viewport_size["width"]
    right = page.eval_on_selector_all("#cards .card", "els => Math.max(...els.map(e => Math.round(e.getBoundingClientRect().right)))")
    assert right <= width, "the totals run off the right edge: the last card ends at %s of %s" % (right, width)
    body = page.inner_text("#rooms")
    assert "conversation(s)" not in body and "canvas holds" not in body, "the census sentence is the page's own language: " + body[:200]
    assert "канва тримає розмов: 3" in body, body[:200]
    _assert_clean(lint(page), "/dash at %spx" % width)
