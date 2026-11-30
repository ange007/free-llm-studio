"""Tier 3: the controls on /projects (2026-10-19), driven in a real browser against the real review-server: Run, Edit, Pause and Resume on a task row,
Pause and Resume on a project, and "new project". The dialogs are walked with real clicks and taps; what is asserted is what reached the server and the
repository (the hold store, the task file, the new folder), the page's own words in either language, no script error, no sideways scroll, and a 44 px
control on a phone.
"""
import json
import os
import subprocess
import time

import pytest

import conftest
import rigconf
import test_inbox_page as inbox_page
from test_inbox_page import SIZES, _context, _press

FIRST, SECOND = "demo-1-first", "demo-2-second"
FILES = {
    "docs/TASKS/%s.md" % FIRST: "---\nid: %s\nproject: demo\nseverity: minor\nacceptance: \"it works\"\n---\n\n# First\n\nDo the first thing.\n\n- [ ] one\n" % FIRST,
    "docs/TASKS/%s.md" % SECOND: "---\nid: %s\nproject: demo\nseverity: major\nacceptance: \"second works\"\n---\n\n# Second\n\n- [ ] only\n" % (SECOND, ),
}
DIALOG = "dialog.ask[open]"


def _git(root, *args):
    done = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root)] + list(args), capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _world(rs, tmp_path):
    root = tmp_path / "projects" / "demo"
    for rel, text in FILES.items():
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
    rs._CACHE.clear()
    return root


def _open(page, base_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/projects", wait_until="networkidle", timeout=20000)
    page.wait_for_selector(".trow[data-id='%s']" % FIRST, state="attached", timeout=10000)
    page.evaluate(inbox_page.OPEN_ALL)
    return errors


def _row(task):
    return ".trow[data-id='%s']" % task


def _holds(base_url):
    return conftest.get_json(base_url, "/api/dash/task-holds")[1]["holds"]


def test_every_row_and_project_carries_the_controls_in_a_size_a_thumb_can_press(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    for size in ("desk", "p390"):
        context, page = _context(browser, size, "light")
        errors = _open(page, base_url)
        for task in (FIRST, SECOND):
            assert [page.locator(_row(task) + " [data-tc=%s]" % act).count() for act in ("run", "edit", "pause", "resume")] == [1, 1, 1, 0], task
        assert page.locator(".pctl [data-tc=pause]").count() == 1 and page.locator("#newp").is_visible()
        sizes = page.evaluate("Array.from(document.querySelectorAll('.tbtns .btn, .pctl .btn')).map(b => Math.round(b.getBoundingClientRect().height))")
        assert sizes and (min(sizes) >= 44 if SIZES[size][2] else min(sizes) >= 30), (size, sizes)
        assert page.evaluate("document.documentElement.scrollWidth") <= SIZES[size][0], "no sideways scroll"
        context.close()
        assert not errors, errors


def test_pause_until_i_resume_reaches_the_store_shows_on_the_row_and_resume_clears_it(browser, review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    _press(page, _row(FIRST) + " [data-tc=pause]")
    page.wait_for_selector(DIALOG + " [data-f=mode]")
    page.fill(DIALOG + " [data-f=why]", "fixing it myself")
    page.select_option(DIALOG + " [data-f=mode]", "open")
    assert page.locator(DIALOG + " [data-hours]").is_hidden(), "no hours for a pause with no end"
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(DIALOG, state="detached")
    held = _holds(base_url)
    assert [(h["task"], h["who"], h["why"], bool(h.get("indefinite"))) for h in held] == [(FIRST, "owner", "fixing it myself", True)]
    page.wait_for_selector(_row(FIRST) + " [data-held]", timeout=10000)
    line = page.locator(_row(FIRST) + " [data-held]").inner_text()
    assert "fixing it myself" in line and "owner" in line and ("без строку" in line or "no end" in line), line
    assert page.locator(_row(FIRST) + " [data-tc=resume]").count() == 1 and page.locator(_row(SECOND) + " [data-tc=resume]").count() == 0
    _press(page, _row(FIRST) + " [data-tc=resume]")
    page.wait_for_selector(DIALOG)
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(_row(FIRST) + " [data-tc=pause]", timeout=10000)
    assert _holds(base_url) == [] and not errors, errors
    context.close()


def test_pause_a_project_for_hours_and_the_pill_and_the_resume_button_follow(browser, review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    _press(page, ".pctl [data-tc=pause]")
    page.wait_for_selector(DIALOG + " [data-f=rooms]")
    page.fill(DIALOG + " [data-f=hours]", "2")
    page.check(DIALOG + " [data-f=rooms]")
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(DIALOG, state="detached")
    entry = _holds(base_url)[0]
    assert (entry["task"], entry["pause_rooms"], bool(entry.get("indefinite"))) == ("*", True, False) and abs(entry["until"] - entry["since"] - 7200) < 5
    page.wait_for_selector(".pctl [data-tc=resume]", timeout=10000)
    assert "UTC" in page.locator(".pctl [data-held]").inner_text(), "a timed pause says when it ends"
    context.close()
    assert not errors, errors


def test_a_new_project_is_previewed_then_confirmed_in_the_dialog(browser, review_server_live, monkeypatch):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    conf = tmp_path / "rig.conf"                       # a new project starts on the task store, and the store-projects setting goes through this one
    conf.write_text("", encoding="utf-8")
    monkeypatch.setenv("RIG_CONF", str(conf))
    monkeypatch.setattr(rigconf, "CONF", str(conf))
    import rigcore.common.taskfile as _taskfile
    for key in (_taskfile.STORE_PROJECTS_KEY, _taskfile.HISTORY_PROJECTS_KEY):
        monkeypatch.delenv(key, raising=False)
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    page.click("#newp")
    page.wait_for_selector(DIALOG + " [data-f=name]")
    page.fill(DIALOG + " [data-f=name]", "shop-api")
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(DIALOG + " ul.plan", timeout=10000)
    assert not (tmp_path / "projects" / "shop-api").exists(), "the preview wrote nothing"
    assert "README.md" in page.locator(DIALOG + " ul.plan").inner_text()
    page.fill(DIALOG + " [data-f=name]", "shop-api2")
    page.wait_for_selector(DIALOG + " ul.plan", state="detached")
    page.fill(DIALOG + " [data-f=name]", "demo")
    page.locator(DIALOG + " button.go").click()
    # An existing name is never created over: the form offers to take the folder in as it is (adopt, 2026-10-25). Waiting for the answer
    # itself, not for the "reading" line that comes first (that wait raced the adopt view and passed only when the view came late).
    page.wait_for_function("(document.querySelector('dialog.ask[open] [data-plan]') || {}).textContent.includes('demo')", timeout=10000)
    assert "уже є" in page.locator(DIALOG + " [data-plan]").inner_text(), "an existing name is offered to be taken in, never created over"
    page.fill(DIALOG + " [data-f=name]", "shop-api")
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(DIALOG + " ul.plan", timeout=10000)
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(DIALOG, state="detached", timeout=15000)
    assert (tmp_path / "projects" / "shop-api" / "README.md").is_file() and _git(tmp_path / "projects" / "shop-api", "log", "--format=%an").strip() == "owner"
    context.close()
    assert not errors, errors


def test_edit_saves_one_owner_commit_and_a_rejection_needs_its_reason(browser, review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    _press(page, _row(FIRST) + " [data-tc=edit]")
    page.wait_for_selector(DIALOG + " [data-f=goal]")
    assert "Do the first thing." in page.input_value(DIALOG + " [data-f=goal]") and page.input_value(DIALOG + " [data-f=title]") == "First"
    page.fill(DIALOG + " [data-f=title]", "First, renamed")
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(DIALOG, state="detached", timeout=15000)
    assert "# First, renamed\n\nDo the first thing." in (root / "docs" / "TASKS" / (FIRST + ".md")).read_text(encoding="utf-8")
    assert _git(root, "log", "-1", "--format=%an|%s").strip() == "owner|task: %s edited by the owner" % FIRST
    _press(page, _row(FIRST) + " [data-tc=edit]")
    page.wait_for_selector(DIALOG + " [data-f=to]")
    page.select_option(DIALOG + " [data-f=to]", "rejected")
    assert page.locator(DIALOG + " [data-note]").is_visible()
    page.locator(DIALOG + " button.go").click()
    page.wait_for_function("document.querySelector('dialog.ask[open] [data-said]').textContent.trim().length > 0")
    assert (root / "docs" / "TASKS" / (FIRST + ".md")).is_file(), "no reason, no rejection"
    page.fill(DIALOG + " [data-f=note]", "measured: not needed")
    page.locator(DIALOG + " button.go").click()
    page.wait_for_selector(DIALOG, state="detached", timeout=15000)
    assert (root / "docs" / "TASKS" / "rejected" / (FIRST + ".md")).is_file() and not (root / "docs" / "TASKS" / (FIRST + ".md")).exists()
    context.close()
    assert not errors, errors


def test_run_names_the_gate_that_refuses_and_offers_start_anyway_only_for_a_park(browser, review_server_live, monkeypatch):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    monkeypatch.setattr(rs, "_onbase", None)               # the check of a task is measured on the host, not here
    (tmp_path / "run-snapshots" / "task-parks.json").write_text(json.dumps({"demo/" + FIRST: {
        "kind": "empty", "why": "rooms aaaaaaaa, zzzzzzzz left nothing in the tree", "cid": "aaaaaaaa", "branch": "task/x", "at": time.time() - 600, "sig": "v0"}}), encoding="utf-8")
    rs._CACHE.clear()
    context, page = _context(browser, "desk", "light")
    errors = _open(page, base_url)
    _press(page, _row(FIRST) + " [data-tc=run]")
    page.wait_for_selector(DIALOG + " .gate", timeout=15000)
    assert "parked for the owner" in page.locator(DIALOG + " .gate").inner_text()
    assert page.locator(DIALOG + " button.danger").count() == 1 and page.locator(DIALOG + " button.go").count() == 0, "a park has the dispatcher's own override"
    page.locator(DIALOG + " button:not(.danger):not(.go)").first.click()
    page.wait_for_selector(DIALOG, state="detached")
    _press(page, _row(SECOND) + " [data-tc=run]")
    page.wait_for_selector(DIALOG + " button.go, " + DIALOG + " .gate", timeout=15000)
    assert page.locator(DIALOG + " .gate").count() == 0 and page.locator(DIALOG + " button.go").count() == 1, "nothing refuses: a plain run, no override on offer"
    assert page.locator(DIALOG + " [data-f=lane] option").count() >= 1, "the automatic lane is always the first choice"
    page.locator(DIALOG + " button:not(.go)").first.click()
    context.close()
    assert not errors, errors
