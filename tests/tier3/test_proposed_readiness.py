"""Tier 3: the readiness check on the Proposals page (2026-10-23), in a real browser against the real review-server.

A proposed task a room could not carry out alone carries a "не готова" mark and each reason in the page's language (`rigcore.common.taskready`, served with the row
in both languages); a note (the size) is a line without the mark. A click on «у чергу» of such a task is refused by the server and the page asks once whether to queue
it anyway; the owner's yes is the one way past and the commit says what was open. A ready task has neither the mark nor a question.
"""
import pytest

import conftest  # noqa: F401
from test_inbox_page import _context, _press
from test_proposed_page import DIALOG, IDEA, _english, _git, _open, _row, _world

WEAK = "demo-9-weak"
WEAK_TEXT = ("---\nid: %s\nsource: agent\nseverity: minor\nevidence:\n  - \"docs/gone.md:3 is where it breaks\"\nacceptance: \"it works\"\nestimate_h: 24\nproposed_on: 2026-10-20\n---\n\n"
             "# A weak one\n\nMake it work.\n") % WEAK


def _with_weak(rs, tmp_path):
    projects = _world(rs, tmp_path)
    (projects / "demo" / "docs" / "TASKS" / "proposed" / (WEAK + ".md")).write_text(WEAK_TEXT, encoding="utf-8")
    _git(projects / "demo", "add", "-A")
    _git(projects / "demo", "commit", "-q", "-m", "a weak proposal")
    rs._CACHE.clear()
    return projects


@pytest.mark.parametrize("lang", ["uk", "en"])
@pytest.mark.parametrize("size", ["desk", "p390"])
def test_a_task_that_is_not_ready_has_the_mark_and_its_reasons_and_a_ready_one_has_neither(browser, review_server_live, size, lang):
    base_url, _token, rs, tmp_path = review_server_live
    _with_weak(rs, tmp_path)
    context, page = _context(browser, size, "light")
    if lang == "en":
        _english(context)
    errors = _open(page, base_url)
    mark = page.locator(_row(WEAK) + " [data-notready]")
    assert mark.count() == 1 and mark.inner_text() == ("не готова" if lang == "uk" else "not ready")
    reasons = {code: page.locator(_row(WEAK) + " li[data-ready=%s]" % code).inner_text() for code in ("evidence_missing", "no_check", "needs_split")}
    assert "docs/gone.md" in reasons["evidence_missing"]
    assert ("перевірки" if lang == "uk" else "names no check") in reasons["no_check"]
    assert "24" in reasons["needs_split"] and page.locator(_row(WEAK) + " li[data-ready=needs_split][data-note]").count() == 1, "the size is a line, not a refusal"
    assert page.locator(_row(IDEA) + " [data-notready]").count() == 0 and page.locator(_row(IDEA) + " .pwhy").count() == 0
    context.close()
    assert not errors, errors


@pytest.mark.parametrize("size", ["desk", "p390"])
def test_queueing_a_task_that_is_not_ready_asks_once_and_the_owners_yes_is_written_in_the_commit(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    projects = _with_weak(rs, tmp_path)
    context, page = _context(browser, size, "light")
    errors = _open(page, base_url)
    _press(page, _row(WEAK) + " [data-tc=queue]")
    page.wait_for_selector(DIALOG + " .what", timeout=15000)
    asked = page.inner_text(DIALOG + " .what")
    assert WEAK in asked and "не готова до черги" in asked and "docs/gone.md" in asked, asked
    page.locator(DIALOG + " button[value=no]").click()
    page.wait_for_selector(DIALOG, state="detached", timeout=15000)
    assert (projects / "demo" / "docs" / "TASKS" / "proposed" / (WEAK + ".md")).is_file() and page.locator(_row(WEAK)).count() == 1, "no is no"
    _press(page, _row(WEAK) + " [data-tc=queue]")
    page.wait_for_selector(DIALOG + " button.go", timeout=15000)
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(_row(WEAK), state="detached", timeout=15000)
    assert (projects / "demo" / "docs" / "TASKS" / (WEAK + ".md")).is_file()
    assert "(queued anyway: evidence_missing, no_check)" in _git(projects / "demo", "log", "-1", "--format=%s")
    _press(page, _row(IDEA) + " [data-tc=queue]")
    page.wait_for_selector(_row(IDEA), state="detached", timeout=15000)
    assert "queued anyway" not in _git(projects / "demo", "log", "-1", "--format=%s"), "a ready task is queued with no question"
    context.close()
    assert not errors, errors
