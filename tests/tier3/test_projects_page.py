"""Tier 3: Проєкти (`/projects`), rendered by a real browser against the real review-server.

Measured the way docs/research/panel-redesign-2026-10-04/shots-v4/harness/check3.py measures the mocks: the page is no wider
than the SET width (390 / 360), as loaded and with every fold open; no text under WCAG AA; no text under 11 px; on a phone no
control under 44 px. Desk 1440, phone 390 and 360, light and dark.

The behaviour is walked with real taps and clicks: the desk is a compact table with one row per project whose numbers are the
inbox's; on a phone a project row expands to its tasks and a task opens its page; a redraw leaves open what the owner opened;
a project's automation is labelled and the parallel select waits for "safe"; the closed fold says how each task ended. The
task page carries what the old task modal alone showed: the file's acceptance and boxes, and the audit mark's "clear" while a
room runs. `PANEL_SHOTS=<dir>` also saves screenshots.
"""
import json
import os
import re
import subprocess
import time

import pytest

import conftest
import test_inbox_page as inbox_page
from test_inbox_page import MEASURE, OPEN_ALL, SIZES, _context, _serve, _shot

SHOTS = inbox_page.SHOTS


def _done(tmp_path, project, task_id, how="merged", sha="abc1234567", note="зроблено"):
    root = tmp_path / "projects" / project / "docs" / "TASKS" / "done"
    root.mkdir(parents=True, exist_ok=True)
    (root / (task_id + ".md")).write_text("# %s\n\n## Outcome (rig, %s)\n\n- how: %s\n- merged commit: `%s` into `master`\n\n%s\n" % (
        task_id, time.strftime("%Y-%m-%d"), how, sha, note), encoding="utf-8")


def _serve_projects(rs, tmp_path):
    """The inbox page's fleet, plus a room that works now and closed work."""
    _serve(rs, tmp_path)
    inbox_page._room("dddddddd-1111-2222-3333-444444444444", "running", {"task": "demo-plain", "project": "demo"}, 20)
    _done(tmp_path, "vicus", "vicus-prod-40-old-checkout")
    _done(tmp_path, "vicus", "vicus-prod-41-by-hand", how="closed by hand", sha="")
    _done(tmp_path, "pie-js", "pie-js-03-licences", note="Ліцензії додано до пакета.")


def _open(page, base_url, path="/projects", wait=".proj"):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + path, wait_until="networkidle", timeout=20000)
    page.wait_for_selector(wait, timeout=10000)
    return errors


def _tap(page, selector):
    inbox_page._press(page, selector)


# ------------------------------------------------------------------ the measured bar

@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_projects_has_no_sideways_scroll_no_low_contrast_and_big_enough_controls(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    width, _height, mobile = SIZES[size]
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    assert page.evaluate("document.documentElement.dataset.theme") == scheme
    page.wait_for_selector(".pset", state="attached")
    measured = page.evaluate(MEASURE)
    scroll = [page.evaluate("document.documentElement.scrollWidth")]
    _shot(page, "projects_%s_%s%s" % (size, scheme, "_collapsed" if mobile else ""), full=mobile)
    page.evaluate(OPEN_ALL)
    page.wait_for_timeout(200)
    after = page.evaluate(MEASURE)
    scroll.append(page.evaluate("document.documentElement.scrollWidth"))
    context.close()
    assert not errors, errors
    assert max(scroll) - width <= 0, "page is %dpx wide at a set width of %d" % (max(scroll), width)
    low = list(dict.fromkeys(measured["low"] + after["low"]))
    assert not low, "text under WCAG AA: %s" % low[:6]
    assert not measured["small"] and not after["small"], "text under 11px: %s" % (measured["small"] or after["small"])
    if mobile:
        assert after["taps"]["lt44"] == 0, "controls under 44px: %s" % after["taps"]["list"][:6]


# ------------------------------------------------------------------ what the page says

def test_base_pin_preview_runs_only_on_explicit_request(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    requests = []

    def preview(route):
        requests.append(route.request.post_data_json)
        route.fulfill(content_type="application/json", body=json.dumps({"ok": False, "error": "Preview unavailable"}))

    page.route("**/api/base-pin", preview)
    errors = _open(page, base_url)
    fold = page.locator("details[data-o='demo:set']")
    page.locator("details.proj[data-o='demo'] > summary").click()
    fold.evaluate("""el => new Promise(resolve => {
        el.addEventListener('toggle', () => requestAnimationFrame(resolve), {once: true});
        el.querySelector('summary').click();
    })""")
    assert fold.get_attribute("open") is not None
    page.wait_for_load_state("networkidle")
    assert requests == [], "opening or restoring a fold must not start a preview"

    with page.expect_response("**/api/base-pin", timeout=5000):
        fold.locator("button[data-bb-load]").click(timeout=3000)
    assert requests == [{"action": "preview", "project": "demo", "ref": ""}]
    fold.locator("button[data-bb-load]").wait_for(timeout=5000)
    assert "Preview unavailable" in fold.inner_text(), (errors, fold.inner_text())
    page.wait_for_load_state("networkidle")
    assert requests == [{"action": "preview", "project": "demo", "ref": ""}]
    assert not errors, errors
    context.close()


def test_the_desk_is_a_compact_table_one_row_per_project_with_the_numbers_of_the_inbox(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    _open(page, base_url)
    status, inbox = conftest.get_json(base_url, "/api/inbox")
    assert status == 200
    rows = page.locator("details.proj")
    assert rows.count() == 6, "vicus, libs/php-foundation, libs/foundation, pie-js, rig, demo"
    heads = page.locator("#phead span").all_inner_texts()
    assert heads[:5] == ["Проєкт", "Відкриті задачі", "Зараз працює", "Останнє злиття", "Найдовше чекає на мене"]
    assert page.evaluate("document.querySelectorAll('details.proj[open]').length") == 0, "collapsed: a table of projects"
    heights = page.eval_on_selector_all("details.proj > summary", "els => els.map(e => Math.round(e.getBoundingClientRect().height))")
    assert max(heights) <= 90, "a compact row, got %s" % heights
    assert "потребує мене: %d · rig здався: %d" % (inbox["count"], inbox["gaveup"]) in page.inner_text("#sub")
    assert "Відкритих задач: %d" % sum(inbox["open"].values()) in page.inner_text("#sub")
    shown = {}
    for state in inbox["open"]:
        chips = page.locator("details.proj > summary .st.%s" % state)
        shown[state] = sum(int(chips.nth(i).inner_text().split()[-1]) for i in range(chips.count()))
    assert shown == inbox["open"], "the rows add up, state by state, to the inbox's own open count"
    vicus = page.locator("details.proj", has_text="vicus").first.locator(":scope > summary").inner_text()
    assert "vicus-prod-40-old-checkout" in vicus, "the last merge is named"
    assert "vicus-prod-41-by-hand" not in vicus, "closed by hand is not a merge"
    assert "vicus-prod-47-s1-manual-checkout-carries-hours" in vicus and "питання кімнати" in vicus, "the oldest wait for the owner, and what it is"
    demo = page.locator("details.proj", has_text="demo").first.locator(":scope > summary").inner_text()
    assert "demo-plain" in demo, "what runs now"
    assert page.locator("#topbar a[href='/projects'].on").inner_text().startswith("проєкти")
    assert page.locator("#topbar a[href='/tasks']").count() == 0
    context.close()


def test_the_phone_bar_marks_projects_and_a_row_expands_to_its_tasks_that_open_the_task_page(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    context, page = _context(browser, "p390", "dark")
    _open(page, base_url)
    assert page.locator("#tabbar a[href='/projects'][aria-current=page]").count() == 1
    row = page.locator("details.proj", has_text="vicus").first
    assert row.locator(".tl .trow").first.is_hidden(), "collapsed on a phone: the tasks are under the row"
    _tap(page, "details.proj:has-text('vicus') > summary")
    page.wait_for_function("document.querySelector('details.proj[open]')")
    link = row.locator(".tl .trow .tid", has_text="vicus-prod-47-s1")
    assert link.is_visible()
    text = row.locator(".tl").inner_text()
    assert "потребує мене" in text and "питання кімнати" in text, "the owner's tasks are marked and say what they are"
    assert "тобі" not in text, "the chip already says it: the row does not say it twice"
    _shot(page, "projects_p390_dark_expanded", full=True)
    link.scroll_into_view_if_needed()
    link.tap()
    page.wait_for_url("**/task?*", timeout=8000)
    assert "cid=" in page.url or "project=" in page.url
    page.wait_for_selector(".hero h1", timeout=10000)
    assert "vicus-prod-47-s1" in page.inner_text(".hero h1")
    context.close()


def test_a_tap_anywhere_on_a_task_row_opens_its_page_on_a_phone(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    context, page = _context(browser, "p360", "light")
    _open(page, base_url)
    _tap(page, "details.proj:has-text('pie-js') > summary")
    row = page.locator("details.proj[open] .trow", has_text="pie-js-07-pack-licences").first
    row.scroll_into_view_if_needed()
    box = row.bounding_box()
    assert box["height"] >= 44
    page.touchscreen.tap(box["x"] + box["width"] - 20, box["y"] + box["height"] / 2)
    page.wait_for_url("**/task?*", timeout=8000)
    context.close()


def test_a_redraw_leaves_open_what_the_owner_opened(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    page.click("details.proj:has-text('vicus') > summary")
    page.click("details.proj:has-text('vicus') .fold[data-o*=closed] > summary")
    assert page.evaluate("document.querySelectorAll('details.proj[open]').length") == 1
    for _ in range(2):
        page.evaluate("load()")
        page.wait_for_timeout(600)
    assert page.evaluate("document.querySelectorAll('details.proj[open]').length") == 1, "the row stays open"
    assert page.evaluate("document.querySelectorAll('details.proj[open] .fold[data-o*=closed][open]').length") == 1, "and so does its closed fold"
    page.evaluate("onLang()")
    assert page.evaluate("document.querySelectorAll('details.proj[open]').length") == 1
    context.close()


def test_the_closed_fold_says_how_each_task_ended_and_a_summary_has_no_markdown(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    page.click("details.proj:has-text('vicus') > summary")
    fold = page.locator("details.proj:has-text('vicus') .fold[data-o*=closed]")
    assert fold.locator(":scope > summary").inner_text() == "Закриті: 2 за 7 днів, усього 2"
    fold.locator(":scope > summary").click()
    merged = fold.locator(".trow", has_text="vicus-prod-40-old-checkout")
    assert "злито" in merged.inner_text() and "abc1234567" in merged.inner_text()
    assert "закрито вручну" in fold.locator(".trow", has_text="vicus-prod-41-by-hand").inner_text()
    merged.locator("details summary").click()
    assert "зроблено" in merged.inner_text() and "`" not in merged.inner_text()
    assert merged.locator(".tid").get_attribute("href") == "/task?project=vicus&task=vicus-prod-40-old-checkout"
    context.close()


def test_the_page_has_no_raw_keys_no_undefined_and_no_english_status_words(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    page.evaluate(OPEN_ALL)
    text = page.inner_text("body")
    assert not re.findall(r"\b(?:pj|pol|at|i_k|st|tr|r)_[A-Za-z]\w*", text), "a raw dictionary key is on the page"
    assert "undefined" not in text and "NaN" not in text and "[object" not in text
    for word in ("queued", "gaveup", "mergeable", "depends_on", "severity"):
        assert word not in text, word
    context.close()


# ------------------------------------------------------------------ a project's automation and a new task, kept from /tasks

def test_a_projects_automation_is_labelled_and_the_parallel_select_waits_for_safe(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    page.click("details.proj:has-text('demo') > summary")
    assert page.locator("details.proj[open] .pset").first.is_hidden(), "the automation is behind its own fold: reading a project cannot change its policy"
    page.click("details.proj[open] details.fold[data-o$=':set'] > summary")
    box = page.locator("details.proj[open] .pset").first
    labels = box.locator("label").all_inner_texts()
    assert len(labels) == 3 and "Автоматизація" in labels[0] and "Кімнат паралельно" in labels[1] and "Пріоритет" in labels[2], labels
    assert box.locator("button[data-pf=parallel_safe]").inner_text().strip() == "безпечно паралельно"
    assert box.locator("select[data-pf=parallel_rooms]").is_disabled(), "the default is parallel-unsafe"
    with page.expect_response(lambda r: "/api/dash/settings" in r.url and r.request.method == "POST", timeout=8000):
        box.locator("button[data-pf=parallel_safe]").click()
        page.locator("dialog.ask button.danger").click()
    page.wait_for_timeout(200)
    assert box.locator("button[data-pf=parallel_safe]").get_attribute("aria-pressed") == "true"
    assert box.locator("select[data-pf=parallel_rooms]").is_enabled()
    context.close()


def test_a_project_applies_its_reviewers_fixes_by_default_and_one_press_turns_it_off(browser, review_server_live):
    """rig-review-2026-11-02-a-project-applies-the-reviewers-own-fixes-by-default: the flag is on for a project nobody set, and off asks nothing."""
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    page.click("details.proj:has-text('demo') > summary")
    page.click("details.proj[open] details.fold[data-o$=':set'] > summary")
    flag = page.locator("details.proj[open] .pset button[data-pf=review_fixes]").first
    assert flag.get_attribute("aria-pressed") == "true" and flag.inner_text().strip() == "✓ правки рев'ювера одразу"
    with page.expect_response(lambda r: "/api/dash/settings" in r.url and r.request.method == "POST", timeout=8000) as answer:
        flag.click()
    assert "fixes__demo" in (answer.value.request.post_data or "")
    page.wait_for_timeout(200)
    assert flag.get_attribute("aria-pressed") == "false" and flag.inner_text().strip() == "правки рев'ювера одразу"
    assert page.locator("dialog.ask[open]").count() == 0, "turning it off is not a danger: no question"
    context.close()


def test_a_new_task_asks_for_what_it_needs_and_offers_the_projects_open_tasks_as_parents(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_projects(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    page.click("#add")
    dialog = page.locator("dialog.ask[open]")
    assert "Нова задача" in dialog.inner_text() and "Важливість" in dialog.inner_text()
    assert dialog.locator("#at-sev option").all_inner_texts() == ["дрібна", "помірна", "велика", "критична"]
    dialog.locator("button[type=submit]").click()
    assert dialog.locator("#at-said").inner_text() == "Потрібна назва."
    dialog.locator("#at-title").fill("нова-задача")
    dialog.locator("button[type=submit]").click()
    assert "Приймання" in dialog.locator("#at-said").inner_text()
    dialog.locator("#at-project").select_option("demo")
    assert dialog.locator("#at-parent option").all_inner_texts()[0] == "—" and "demo-plain" in dialog.locator("#at-parent").inner_text()
    dialog.locator("#at-cancel").click()
    page.wait_for_selector("dialog.ask", state="detached", timeout=3000)
    context.close()


# ------------------------------------------------------------------ what the old task modal did, now on the task page

def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)


def _committed_task(tmp_path, project, task_id, front=""):
    root = tmp_path / "projects" / project
    if not (root / ".git").exists():
        root.mkdir(parents=True, exist_ok=True)
        for args in (("init", "-q", "-b", "master"), ("config", "user.email", "t@example.com"), ("config", "user.name", "t")):
            _git(root, *args)
        (root / "README.md").write_text("hi\n", encoding="utf-8")
        _git(root, "add", "README.md")
        _git(root, "commit", "-q", "-m", "init")
    inbox_page._task(tmp_path, project, task_id, front=front)
    _git(root, "add", "docs/TASKS/%s.md" % task_id)
    _git(root, "commit", "-q", "-m", "task: " + task_id)


_park = inbox_page._park   # the rig gave up on a task: a park, not an audit mark (a mark alone is no hold since 2026-10-15)


def test_a_parked_task_is_closed_by_hand_from_its_task_page_and_the_file_moves(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    rs.MIRROR, rs.STATE_DIR = str(tmp_path / "mirror"), str(tmp_path / "panel-state")
    os.makedirs(rs.STATE_DIR, exist_ok=True)
    _committed_task(tmp_path, "demo-proj", "audit-task")
    _park(rs, tmp_path, "demo-proj", "audit-task")
    context, page = _context(browser, "desk", "light")
    _open(page, base_url, "/task?project=demo-proj&task=audit-task", ".pcard.kind-gaveup")
    card = page.locator(".pcard.kind-gaveup")
    assert card.locator("button", has_text="скинути позначку").count() == 1, "clear the mark: on the card"
    assert card.locator("button", has_text="закрити").count() == 1
    with page.expect_response(lambda r: "/api/dash/task-hold" in r.url and r.status == 200, timeout=12000):
        card.locator("button[data-a=close]").click()
        page.locator("dialog.ask button.danger").click()
    page.wait_for_timeout(200)
    root = tmp_path / "projects" / "demo-proj" / "docs" / "TASKS"
    assert not (root / "audit-task.md").exists() and (root / "done" / "audit-task.md").exists()
    context.close()


def test_the_clear_mark_button_is_on_the_task_page_while_a_room_runs_but_waits_for_the_room(browser, review_server_live):
    """The old modal offered it whatever the state; the inbox card only when the rig had given up. Every changing control of a task waits
    while a room works it (`off_working`): the button is there, disabled, and says why."""
    base_url, _token, rs, tmp_path = review_server_live
    rs.MIRROR, rs.STATE_DIR = str(tmp_path / "mirror"), str(tmp_path / "panel-state")
    os.makedirs(rs.STATE_DIR, exist_ok=True)
    inbox_page._task(tmp_path, "demo", "demo-held")
    inbox_page._room("eeeeeeee-1111-2222-3333-444444444444", "running", {"task": "demo-held", "project": "demo"}, 20)
    _park(rs, tmp_path, "demo", "demo-held")
    context, page = _context(browser, "desk", "light")
    _open(page, base_url, "/task?project=demo&task=demo-held", ".hero h1")
    assert page.locator(".pcard.kind-gaveup").count() == 0, "a room runs: the rig has not given up"
    clear = page.locator(".hero button[data-h=clear]")
    assert clear.count() == 1 and clear.inner_text() == "скинути позначку, спробувати ще раз"
    assert clear.is_disabled() and clear.get_attribute("title"), "a room works the task: the button waits and says why"
    context.close()


def test_the_task_page_shows_the_files_acceptance_boxes_and_evidence_the_old_modal_alone_showed(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    rs.MIRROR, rs.STATE_DIR = str(tmp_path / "mirror"), str(tmp_path / "panel-state")
    os.makedirs(rs.STATE_DIR, exist_ok=True)
    inbox_page._task(tmp_path, "demo", "demo-accept", front="acceptance: \"Сторінка відкривається за секунду\"\nevidence:\n  - \"виміряно 4 с\"\ndepends_on: demo-other\n",
                     body="- [x] перше\n- [ ] друге\n")
    inbox_page._task(tmp_path, "demo", "demo-other")
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url, "/task?project=demo&task=demo-accept", "#file:not([hidden])")
    text = page.inner_text("#file")
    assert "Сторінка відкривається за секунду" in text and "Пункти: 1 з 2" in text and "виміряно 4 с" in text
    assert "залежить від demo-other" in page.inner_text(".hero")
    assert page.locator(".hero a[href='/task?project=demo&task=demo-other']").count() == 1
    assert page.locator(".hero .hd a[href^='/projects']").count() == 1, "the project name goes to Projects"
    context.close()
