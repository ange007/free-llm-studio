"""Tier 3: the task page (`/task`) with its Review section, rendered by a real browser against the real review-server.

Measured the way docs/research/panel-redesign-2026-10-04/shots-v4/harness/check3.py measures the mocks (the SET width,
390 / 360, not innerWidth; as loaded and with the Review section and every fold open): the page is no wider than the set
width, no text under WCAG AA, no text under 11 px, on a phone no control under 44 px. Desk 1440, phone 390 and 360, light
and dark.

The behaviour is walked with real taps and clicks: a finding jumps into the diff and outlines its line; the decision buttons
send what the owner chose and a disabled "merge" sends nothing however it is reached; the phone diff keeps its line numbers
on one line, scrolls a long line inside the code box and not the page, and has a wrap toggle; the note to the room takes the
full width; an assumption can be changed; the first card says why the task is not merged. `PANEL_SHOTS=<dir>` also saves
screenshots. Nothing reaches a real room: the git-backed diff endpoints and every write are answered by the browser.
"""
import json
import os
import re
import time

import pytest

import conftest

SHOTS = os.environ.get("PANEL_SHOTS", "")
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SHOT_PY = os.path.join(REPO, "docs", "research", "panel-redesign-2026-10-04", "shots-v3", "harness", "shot.py")
MEASURE = re.search(r'MEASURE = r"""(.*?)"""', open(_SHOT_PY, encoding="utf-8").read(), re.S).group(1)
OPEN_ALL = ("() => { document.querySelectorAll('details').forEach(d => d.open = true); "
            "const r = document.getElementById('review'); if(r){ r.classList.remove('closed'); } }")
SIZES = {"desk": (1440, 900, False), "p390": (390, 844, True), "p360": (360, 780, True)}
CID = "aaaaaaaa-1111-2222-3333-444444444444"
OLD = "bbbbbbbb-1111-2222-3333-444444444444"
READY = "cccccccc-1111-2222-3333-444444444444"
TASK = "vicus-prod-47-no-checkout"
READY_TASK = "demo-3-ready"
FILE_A = "app/Http/Controllers/Api/Panel/TariffOrdersController.php"
FILE_B = "lang/uk.json"
LONG = "        return $this->gateway($order)->checkout($order, ['status' => $order->status, 'driver' => $order->driver(), 'note' => 'a long line that must scroll inside the code box']);"


def iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _task(tmp_path, task_id, front=""):
    root = tmp_path / "projects" / "demo" / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (task_id + ".md")).write_text("---\nseverity: minor\n%s---\n\n# %s\n\n- [ ] one\n- [ ] two\n" % (front, task_id), encoding="utf-8")


def _room(tmp_path, cid, task, tags, goal, card, age=600, created=3 * 3600):
    now = time.time()
    conftest.add_conversation(cid, "finished", tags=dict({"task": task, "project": "demo", "branch": "task/x"}, **tags),
                              created_at=iso(now - created), updated_at=iso(now - age))
    snap = tmp_path / "run-snapshots"
    (snap / "cards").mkdir(parents=True, exist_ok=True)
    # `created` as the bridge writes it: which room continued the branch last (the task's current attempt) is read from it, not the file's ctime
    (snap / (cid + ".goal.json")).write_text(json.dumps(dict(goal, task=task, projects=["demo"], branch="task/x", created=iso(now - created))),
                                             encoding="utf-8")
    if card:
        (snap / "cards" / (cid + ".json")).write_text(json.dumps(card), encoding="utf-8")


FINDING = {"severity": "blocker", "where": FILE_A + ":188", "what": "change() sets ACTIVE before checkout and calls no gateway for manual"}
HISTORY = [{"round": 12, "model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", "author_model": "gemini/gemini-3.6-flash",
            "reviewer_model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", "same_model": False, "verdict": "changes", "findings": [FINDING]},
           {"round": 11, "model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", "author_model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b",
            "reviewer_model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", "same_model": True, "verdict": "changes", "findings": []}]


def _serve(rs, tmp_path):
    rs.MIRROR, rs.AUTODISPATCH_STATE = str(tmp_path / "mirror"), str(tmp_path / "autodispatch")
    rs.STATE_DIR = str(tmp_path / "panel-state")
    os.makedirs(rs.MIRROR, exist_ok=True)
    os.makedirs(rs.AUTODISPATCH_STATE, exist_ok=True)
    _task(tmp_path, TASK, front="about: \"No gateway call at all in vicus: a tariff order must pass payment.\"\nassumptions:\n"
                                "  - \"manual driver -> wait for the admin to confirm\"\n  - \"free tariff -> no payment step\"\n")
    _task(tmp_path, READY_TASK)
    now = time.time()
    _room(tmp_path, CID, TASK, {"mergeok": "false", "mergewhy": "останній прогін червоний: 3 failed / 446 passed", "reviewok": "false",
                                "reviewrounds": "12", "reviewverdict": "changes", "autofixrounds": "3", "basenote": "база: master. Рання кімната закінчила погано, тому кінець старої гілки не береться."},
          {"review_rounds": 12, "review_verdict": "changes", "review_findings": [FINDING], "review_rounds_history": HISTORY,
           "review_round_log": [[n, "changes", n in (3, 4, 11)] for n in range(1, 13)], "test_green": False,
           "test_line": "3 failed / 446 passed", "check_cmd": "php artisan test --filter=ManualCheckout", "check_state": "unmeasured",
           "check_line": "no tree", "model_switches": [{"at": now - 7200, "from": "reasoning", "to": "plan-paid", "why": "4 failed rounds"}],
           "clean_rounds": [{"at": now - 3600, "reason": "lane_switch", "events": 2663, "note_tokens": 315, "worker_lane": "strong"}],
           "round_regressions": [{"round": 3, "best_round": 2, "reasons": ["32 червоних проти 12"], "reasons_en": ["32 red vs 12"]}]},
          {"facts": {"gate": {"open": False, "why": "прогін червоний"}}, "actions": ["fix", "overrule", "reviewer", "task"],
           "hygiene": {"ok": True, "line": "чисто, нічого зайвого", "items": []}, "validate": {"ok": True, "line": "0 errors"},
           "preview": {"state": "failed", "errors": ["TS2304: cannot find name"]}})
    _room(tmp_path, OLD, TASK, {"outcome": "partial", "outcomenote": "done, але прогін червоний"}, {"review_rounds": 2}, None,
          age=3 * 24 * 3600, created=4 * 24 * 3600)
    _room(tmp_path, READY, READY_TASK, {"mergeok": "true", "mergewhy": "зелений прогін", "reviewok": "true"},
          {"review_ok": True, "review_rounds": 1, "test_green": True, "test_line": "301 passed"},
          {"facts": {"gate": {"open": True, "why": "зелений прогін"}}, "actions": ["merge", "park", "reviewer"],
           "hygiene": {"ok": True, "line": "чисто"}, "validate": {"ok": True, "line": "0 errors"}})
    # an umbrella with its stages
    _task(tmp_path, "demo-2-umbrella", front="blocked_on: \"split into demo-2-s1-one, demo-2-s2-two\"\n")
    _task(tmp_path, "demo-2-s1-one", front="parent: demo-2-umbrella\ncheck: \"php artisan test\"\n")
    _task(tmp_path, "demo-2-s2-two", front="parent: demo-2-umbrella\ndepends_on: demo-2-s1-one\n")


def _diff_rows(file):
    if file == FILE_B:
        return [{"kind": "meta", "text": "diff --git a/lang/uk.json b/lang/uk.json", "old": None, "new": None},
                {"kind": "hunk", "text": "@@ -10,3 +10,5 @@", "old": None, "new": None},
                {"kind": "ctx", "text": "  \"a\": \"b\",", "old": 10, "new": 10},
                {"kind": "add", "text": "  \"order.pending\": \"Очікує підтвердження\",", "old": None, "new": 11},
                {"kind": "ctx", "text": "}", "old": 11, "new": 12}]
    rows = [{"kind": "hunk", "text": "@@ -180,9 +182,21 @@ public function change(TariffOrderRequest $request)", "old": None, "new": None}]
    for n in range(182, 188):
        rows.append({"kind": "ctx", "text": "        $order = $this->orders->forUser($request->user());", "old": n - 2, "new": n})
    rows.append({"kind": "del", "text": "        return $this->checkout($order);", "old": 186, "new": None})
    rows.append({"kind": "add", "text": "        if ($order->driver() === 'manual') {", "old": None, "new": 188})
    rows.append({"kind": "add", "text": LONG, "old": None, "new": 189})
    rows.append({"kind": "ctx", "text": "    }", "old": 187, "new": 190})
    return rows


def _mock(page, calls, comments=None):
    """Answer the git-backed reads and every write in the browser: the page is real, the diff and the decisions are not."""
    files = [{"project": "demo", "path": FILE_A, "mark": "M", "state": "branch", "added": "64", "removed": "12"},
             {"project": "demo", "path": FILE_B, "mark": "M", "state": "branch", "added": "2", "removed": "0"},
             {"project": "demo", "path": "app/Console/Commands/TariffExpiryCheck.php", "mark": "A", "state": "branch", "added": "41", "removed": "0"},
             {"project": "demo", "path": "resources/js/Index.vue", "mark": "M", "state": "branch", "added": "6", "removed": "1"},
             {"project": "demo", "path": "lang/en.json", "mark": "M", "state": "branch", "added": "2", "removed": "0"},
             {"project": "demo", "path": "scripts/deploy.sh", "mark": "mode", "state": "branch", "added": "0", "removed": "0"}]
    mine = list(comments or [])

    def answer(route):
        request = route.request
        path = re.sub(r"^https?://[^/]+", "", request.url).split("?")[0]
        body = json.loads(request.post_data or "{}") if request.method == "POST" else {}
        if request.method != "GET":
            calls.append((path, body))
        out = {"ok": True}
        if path == "/api/files":
            out = files
        elif path == "/api/diff":
            out = _diff_rows(re.search(r"file=([^&]+)", request.url).group(1).replace("%2F", "/"))
        elif path == "/api/comments":
            out = {"comments": mine, "viewed": [], "note": ""}
        elif path == "/api/comment":
            mine.append(body)
        elif path == "/api/viewed":
            out = {"ok": True, "viewed": [body["file"]] if body.get("viewed") else []}
        elif path in ("/api/decide", "/api/send"):
            out = {"ok": True, "pending": "p1"}
        elif path == "/api/decide/result":
            out = {"ok": True, "result": None}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(out))

    page.route(re.compile(r".*/api/(files|diff|comments|comment|comment/drop|viewed|send|decide|decide/result)(\?.*)?$"), answer)
    page.route(re.compile(r".*/api/dash/task$"), answer)


def _context(browser, size, scheme):
    width, height, mobile = SIZES[size]
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1,
                                  is_mobile=mobile, has_touch=mobile, color_scheme=scheme)
    return context, context.new_page()


def _open(page, base_url, cid=CID, calls=None, comments=None):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    _mock(page, calls if calls is not None else [], comments)
    page.goto(base_url + "/task?cid=" + cid, wait_until="networkidle", timeout=20000)
    page.wait_for_selector("#review .rv-head", timeout=10000)
    return errors


def _shot(page, name, full=False):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=full)


def _press(page, selector):
    """A real tap on a phone, a click on a desk."""
    target = page.locator(selector).first
    target.scroll_into_view_if_needed()
    target.tap() if page.evaluate("matchMedia('(pointer:coarse)').matches") else target.click()


def _open_review(page):
    if page.evaluate("document.getElementById('review').classList.contains('closed')"):
        _press(page, "#review .rv-toggle")
    page.wait_for_selector("#review .ln-row", timeout=10000)


def _calls(page, calls, n, timeout=4000):
    """The writes the browser answered, once at least `n` have arrived (a fetch starts after its dialog closes)."""
    deadline = time.time() + timeout / 1000.0
    while len(calls) < n and time.time() < deadline:
        page.wait_for_timeout(50)
    return calls


def _answer_dialog(page, yes=True):
    page.wait_for_selector("dialog.ask[open]")
    page.click("dialog.ask button[value=%s]" % ("yes" if yes else "no"))
    page.wait_for_selector("dialog.ask", state="detached")


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_the_task_page_has_no_sideways_scroll_no_low_contrast_and_big_enough_controls(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    width, _height, mobile = SIZES[size]
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    assert page.evaluate("document.documentElement.dataset.theme") == scheme
    measured = page.evaluate(MEASURE)
    scroll = [page.evaluate("document.documentElement.scrollWidth")]
    _open_review(page)                                   # the diff is loaded by opening the section, as a person does
    page.evaluate(OPEN_ALL)
    page.wait_for_timeout(150)
    after = page.evaluate(MEASURE)
    scroll.append(page.evaluate("document.documentElement.scrollWidth"))
    if SHOTS and (scheme == "dark" or size == "desk"):
        page.reload(wait_until="networkidle")
        page.wait_for_selector("#review .rv-head")
        _shot(page, "task_%s_%s" % (size, scheme), full=mobile)
    context.close()
    assert not errors, errors
    assert max(scroll) - width <= 0, "page is %dpx wide at a set width of %d" % (max(scroll), width)
    low = list(dict.fromkeys(measured["low"] + after["low"]))
    assert not low, "text under WCAG AA: %s" % low[:6]
    assert not measured["small"] and not after["small"], "text under 11 px: %s" % (measured["small"] + after["small"])
    if mobile:
        assert after["taps"]["lt44"] == 0, "controls under 44 px: %s" % after["taps"]["list"][:6]


def test_the_page_opens_with_why_the_task_is_not_merged_then_stages_attempts_check_assumptions_and_the_review(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    order = page.eval_on_selector_all("main > *:not([hidden]):not(#next:empty)", "els => els.map(e => e.id || e.className.split(' ')[0])")
    assert order.index("why") < order.index("tgrid") < order.index("review"), order
    why = page.inner_text("#why")
    assert "Чому %s ще не злито" % TASK in why
    for word in ("рев'ю", "прогін", "перевірка", "гігієна", "validate", "ворота", "автозлиття"):
        assert word in why, (word, why)
    assert "останній прогін червоний" in why and "3 failed / 446 passed" in why and "php artisan test" in why
    assert "Попередня спроба" in why and "База:" in why, "the previous attempt's ending and the base note"
    rows = page.locator("#why .checklist li")
    assert rows.count() == 7 and page.locator("#why .checklist .no").count() >= 3
    attempts = page.inner_text(".a-attempts")
    assert "reasoning · " in attempts or "nemotron" in attempts or "plan-paid" in attempts
    assert "reasoning → plan-paid" in attempts and "чистий раунд" in attempts and "коло 3 гірше за коло 2" in attempts
    assert "Припущення" in page.inner_text(".a-assume") and page.locator(".a-assume button").count() == 2
    assert "Перевірка" in page.inner_text(".a-check") and "не виміряна" in page.inner_text(".a-check")
    assert page.locator(".a-spend").count() == 0, "spend only when something was paid"
    rounds = page.inner_text("#review .rv-rounds")
    assert "gemini/gemini-3.6-flash" in rounds and "та сама модель" in rounds, "author, reviewer and the same-model flag"
    assert page.locator("#review.closed").count() == 0, "open by default on a desk"
    context.close()


def test_an_umbrella_shows_its_stage_bar_and_the_stages_with_their_own_states(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    conftest.tier2.list_project("demo")  # a stage is `в черзі` only in a project the rig takes; an unlisted one reads `off` (F9)
    context, page = _context(browser, "desk", "light")
    page.on("pageerror", lambda error: pytest.fail(str(error)))
    _mock(page, [])
    page.goto(base_url + "/task?project=demo&task=demo-2-umbrella", wait_until="networkidle")
    page.wait_for_selector(".a-stages")
    assert page.locator("#hero .stages i").count() == 2 and "0 з 2 злито" in page.inner_text("#hero")
    stages = page.locator(".a-stages .stagelist li")
    assert stages.count() == 2 and stages.nth(0).inner_text().startswith("в черзі") and stages.nth(1).inner_text().startswith("чекає")
    assert page.locator(".a-stages a[href*='demo-2-s1-one']").count() == 1, "a stage links to its own page"
    assert page.locator("#review").is_hidden() and page.locator("[data-d]").count() == 0, "an umbrella is judged by its stages: no Review, no decision"
    assert "злити попри рев'ю" not in page.inner_text("main") and "з чистої бази" not in page.inner_text("main")
    context.close()


@pytest.mark.parametrize("size", ["desk", "p360"])
def test_a_finding_jumps_into_the_diff_opens_the_section_and_outlines_its_line(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, size, "dark")
    _open(page, base_url)
    if size != "desk":
        assert page.evaluate("document.getElementById('review').classList.contains('closed')"), "closed by default on a phone"
        assert page.locator("#review .ln-row").count() == 0, "nothing loaded until it is opened"
        assert page.locator("#review .rv-head .sub").inner_text().count("знахід") == 1, "the closed head still counts the open findings"
    _open_review(page)                                   # on a phone the section is opened first, then the finding is tapped
    _press(page, "#review .rv-rounds a[data-jump$='|188']")
    page.wait_for_selector("#review .ln-row.hit", timeout=8000)
    assert page.evaluate("document.getElementById('review').classList.contains('closed')") is False
    assert page.evaluate("() => { const r = document.querySelector('.ln-row.hit'); const b = r.getBoundingClientRect(); return b.top >= 0 && b.bottom <= innerHeight; }")
    assert page.locator(".ln-row.hit .n").inner_text() == "188"
    assert page.locator(".code .note.finding").count() == 1 and "ACTIVE before checkout" in page.inner_text(".code .note.finding")
    assert page.locator(".rv-files a[aria-current=true]").get_attribute("title") == FILE_A
    if size != "desk":
        _shot(page, "task_p360_dark_finding_jump")
    context.close()


def test_the_phone_diff_keeps_line_numbers_on_one_line_scrolls_a_long_line_inside_the_code_box_and_wraps_on_request(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "p360", "dark")
    _open(page, base_url)
    _open_review(page)
    page.wait_for_timeout(200)
    assert page.evaluate("document.documentElement.scrollWidth") <= 360, "the page itself never scrolls sideways"
    assert page.evaluate("() => [...document.querySelectorAll('.code .n')].every(e => e.getBoundingClientRect().height < 24)"), "line numbers never wrap"
    assert page.evaluate("() => getComputedStyle(document.querySelector('.code .o')).display") == "none", "the old-line column is dropped on a phone"
    box = page.evaluate("() => { const c = document.querySelector('.code'); return {sw: c.scrollWidth, cw: c.clientWidth, ox: getComputedStyle(c).overflowX}; }")
    assert box["ox"] == "auto" and box["sw"] > box["cw"], "the long line scrolls inside the code box: %s" % box
    width = page.evaluate("() => document.querySelector('.code').getBoundingClientRect().width")
    assert width >= 300, "the code takes the full width of the section: %s" % width
    _press(page, ".rv-wrap")
    assert page.evaluate("() => document.getElementById('review').classList.contains('wrap-lines')")
    assert page.evaluate("() => { const c = document.querySelector('.code'); return c.scrollWidth <= c.clientWidth + 1; }"), "wrapped: nothing left to scroll"
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    _shot(page, "task_p360_dark_wrap_on")
    note = page.evaluate("() => document.querySelector('.rv-decide textarea').getBoundingClientRect().width")
    assert note >= 300, "the room note is full width: %s" % note
    context.close()


def test_the_decision_buttons_send_what_was_chosen_and_a_disabled_merge_sends_nothing(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    calls = []
    _open(page, base_url, calls=calls)
    _open_review(page)
    assert page.locator("#review .rv-headacts [data-d]").count() == 4 and page.locator("#review .rv-decide [data-d]").count() == 0, "each decision once"
    assert page.locator("#review .rv-headacts button.rv-toggle").count() == 0, "the buttons sit beside the toggle, not inside it"
    assert page.locator("#review summary [data-d], #review .rv-toggle [data-d]").count() == 0
    for merge in page.locator("#review [data-d=merge]").all():
        assert merge.is_disabled() and "прогін" in (merge.get_attribute("title") or "") + page.inner_text(".rv-decide .why")
        merge.click(force=True)
        merge.evaluate("b => b.click()")
        merge.dispatch_event("click")
    page.wait_for_timeout(400)
    assert calls == [] and page.locator("dialog.ask[open]").count() == 0, "a disabled merge sends nothing: %s" % calls
    _shot(page, "task_desk_dark_decide")
    # overrule: asks first, then is recorded as overruled by the bridge
    page.click(".rv-headacts [data-d=overrule]")
    _answer_dialog(page)
    assert _calls(page, calls, 1)[-1] == ("/api/decide", {"cid": CID, "action": "overrule"})
    page.click(".rv-headacts [data-d=park]")
    _answer_dialog(page, yes=False)
    page.wait_for_timeout(300)
    assert len(calls) == 1, "a refused confirmation sends nothing"
    page.click(".rv-headacts [data-d=park]")
    _answer_dialog(page)
    assert _calls(page, calls, 2)[-1] == ("/api/decide", {"cid": CID, "action": "park"})
    # send back: the note and the comments go first, then the decision
    page.fill(".rv-decide textarea", "Please make manual wait for the admin.")
    page.click(".rv-headacts [data-d=fix]")
    _calls(page, calls, 4)
    assert [c[0] for c in calls[2:]] == ["/api/send", "/api/decide"], calls
    assert calls[2][1] == {"cid": CID, "note": "Please make manual wait for the admin."} and calls[3][1] == {"cid": CID, "action": "fix"}
    # the card's own extra actions are there too
    assert page.locator(".rv-menu button[data-x=reviewer]").count() == 1 and page.locator(".rv-menu button[data-x=buildfix]").count() == 1
    context.close()


def test_a_page_about_an_older_attempt_offers_no_fix_and_says_which_attempt_takes_it(browser, review_server_live):
    # 2026-10-31: the door refuses a fix on a room that is not the task's current attempt; the page never offers what it refuses
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    calls = []
    _open(page, base_url, cid=OLD, calls=calls)
    _open_review(page)
    fix = page.locator(".rv-headacts [data-d=fix]")
    assert fix.is_disabled() and CID[:8] in (fix.get_attribute("title") or "")
    fix.click(force=True)
    fix.evaluate("b => b.click()")
    page.wait_for_timeout(400)
    assert calls == [], "a disabled fix sends nothing: %s" % calls
    assert page.locator(".rv-headacts [data-d=park]").is_enabled(), "only the fix's door wants the current attempt"
    context.close()


def test_when_the_gate_is_open_merge_works_after_one_confirmation(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "light")
    calls = []
    _open(page, base_url, cid=READY, calls=calls)
    _open_review(page)
    merge, overrule = page.locator(".rv-headacts [data-d=merge]"), page.locator(".rv-headacts [data-d=overrule]")
    assert merge.is_enabled() and overrule.is_disabled(), "nothing to overrule when review did not refuse"
    merge.click()
    _answer_dialog(page)
    assert _calls(page, calls, 1) == [("/api/decide", {"cid": READY, "action": "merge"})]
    context.close()


def test_the_phone_decision_buttons_are_big_a_disabled_merge_taps_to_nothing_and_comments_are_added_by_a_button(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "p360", "dark")
    calls = []
    _open(page, base_url, calls=calls)
    heads = page.locator("#review .rv-headacts [data-d]")
    assert heads.count() == 4 and page.evaluate("document.getElementById('review').classList.contains('closed')")
    assert all(heads.nth(i).evaluate("b => Math.min(b.getBoundingClientRect().width, b.getBoundingClientRect().height) >= 44") for i in range(4)), "the head buttons stay visible and big"
    heads.first.tap(force=True)
    page.wait_for_timeout(300)
    assert calls == [] and page.locator("dialog.ask[open]").count() == 0
    _open_review(page)
    assert page.locator(".rv-add [data-add]").is_disabled(), "no line picked yet"
    page.locator(".ln-row:not(.d)").nth(3).tap()
    assert page.locator(".rv-add [data-add]").is_enabled()
    page.locator(".rv-add [data-add]").tap()
    page.fill(".compose textarea", "Manual must wait.")
    page.locator(".compose [data-csave]").tap()
    page.wait_for_selector(".note.mine")
    _calls(page, calls, 1)
    assert calls[-1][0] == "/api/comment" and calls[-1][1]["text"] == "Manual must wait." and calls[-1][1]["file"] == FILE_A and calls[-1][1]["cid"] == CID
    _shot(page, "task_p360_dark_comment")
    page.locator("[data-viewed]").tap()
    _calls(page, calls, 2)
    assert calls[-1] == ("/api/viewed", {"cid": CID, "file": FILE_A, "viewed": True})
    page.wait_for_selector("[data-viewed][aria-pressed=true]")
    context.close()


def test_an_assumption_is_changed_through_the_task_files_endpoint_and_a_cancelled_dialog_sends_nothing(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    calls = []
    _open(page, base_url, calls=calls)
    page.locator(".a-assume button[data-assume='1']").click()
    page.wait_for_selector("dialog.ask[open] textarea")
    assert page.input_value("dialog.ask textarea") == "free tariff -> no payment step", "the dialog starts from the current text"
    page.click("dialog.ask button[value=no]")
    page.wait_for_selector("dialog.ask", state="detached")
    assert calls == []
    page.locator(".a-assume button[data-assume='1']").click()
    page.fill("dialog.ask textarea", "free tariff -> activate at once")
    page.click("dialog.ask button[value=yes]")
    _calls(page, calls, 1)
    assert calls == [("/api/dash/task", {"project": "demo", "task": TASK, "action": "assume", "index": 1,
                                         "text": "free tariff -> activate at once"})]
    context.close()


# ------------------------------------------------------------------ the 2026-10-04 live review 2

FIND = "eeeeeeee-1111-2222-3333-444444444444"
FIND_TASK = "demo-4-findings"
LONG_FINDING = ("Undoing the fix that closed vicus-billing-12: the e2e scenario for the tariff change now passes only because the "
                "assertion on the gateway call was removed, which is exactly the bug the earlier round reported and this round hides again.")
LINELESS = [{"severity": "blocker", "where": "", "what": LONG_FINDING}] * 5


def _findings_room(tmp_path):
    _task(tmp_path, FIND_TASK)
    history = [{"round": 2, "author_model": "gemini/gemini-3.6-flash", "reviewer_model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b",
                "same_model": False, "verdict": "changes", "findings": LINELESS}]
    _room(tmp_path, FIND, FIND_TASK, {"mergeok": "false", "reviewverdict": "changes", "reviewrounds": "2"},
          {"review_rounds": 2, "review_verdict": "changes", "review_findings": LINELESS, "review_rounds_history": history,
           "review_cid": "dddddddd-9999-0000-0000-000000000000"},
          {"facts": {"gate": {"open": False, "why": "review asked for changes"}}, "actions": ["fix", "overrule"],
           "hygiene": {"ok": True, "line": "clean"}, "validate": {"ok": True, "line": "ok"}})


@pytest.mark.parametrize("size", ["desk", "p390"])
def test_findings_are_cut_at_a_word_with_the_whole_text_one_tap_away_a_lineless_finding_opens_no_file_and_the_labels_are_ukrainian(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    _findings_room(tmp_path)
    context, page = _context(browser, size, "dark")
    _open(page, base_url, cid=FIND)
    if page.evaluate("document.getElementById('review').classList.contains('closed')"):
        _press(page, "#review .rv-toggle")
    page.wait_for_selector("#review .rv-rounds .rv-find", timeout=8000)
    page.wait_for_timeout(300)
    assert page.locator("#review .ln-row").count() == 0, "no finding names a file: no unrelated file is opened"
    assert "Знахідки без рядка" in page.inner_text("#review .rv-code")
    shown = page.locator("#review .rv-rounds span[lang=en]").first.inner_text()
    cut = shown.rstrip("…")
    assert shown.endswith("…") and LONG_FINDING.startswith(cut) and LONG_FINDING[len(cut):len(cut) + 1] in (" ", ",", ":", ";", "."), "cut at a word: %r" % shown
    sev = page.locator("#review .rv-rounds .sev").first.inner_text()
    assert sev == "блокер", "the label around the English text is ours: %r" % sev
    assert "без рядка" in page.inner_text("#review .rv-rounds")
    if size != "desk":
        height = page.locator("#review .rv-rounds .rv-find summary").first.evaluate("e => e.getBoundingClientRect().height")
        assert height >= 44, "the fold is a tap target: %s" % height
    page.locator("#review .rv-rounds .rv-find summary").first.click()
    assert LONG_FINDING in page.locator("#review .rv-rounds details.rv-find[open]").first.inner_text(), "the full text on expand"
    _shot(page, "task_findings_%s_dark" % size, full=size != "desk")
    context.close()


def test_the_task_page_offers_each_decision_once_in_one_set_of_words(browser, review_server_live):
    """The top card, the header and both ends of Review each offered the decisions, in two vocabularies."""
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    os.makedirs(rs.STATE_DIR, exist_ok=True)
    context, page = _context(browser, "desk", "light")
    _open(page, base_url)
    labels = page.eval_on_selector_all("main button, main summary", "els => els.map(e => e.textContent.trim().replace(/\\s+/g, ' '))")
    decisions = ["злити", "повернути на виправлення", "злити попри рев'ю", "відкласти", "з чистої бази", "продовжити", "закрити", "розбити",
                 "відкрити файл", "незалежний рев'юер"]
    twice = {w: labels.count(w) for w in decisions if labels.count(w) > 1}
    assert not twice, "offered more than once: %s (all: %s)" % (twice, labels)
    for old in ("повернути дефекти", "залишити гілку", "повернути на виправлення (", "розбити інакше"):
        assert not [x for x in labels if x.startswith(old)], "the old word %r is gone" % old
    assert page.locator("main [data-d]").count() == 4 and page.locator("#next [data-a=merge], #next [data-a=fix], #next [data-a=overrule]").count() == 0
    context.close()


def test_the_checklist_agrees_with_the_review_and_one_line_says_what_would_merge_the_task(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    _findings_room(tmp_path)
    context, page = _context(browser, "desk", "light")
    _open(page, base_url, cid=FIND)
    first = page.locator("#why .checklist li").first.inner_text()
    assert "правки" in first and "блокерів 5" in first and "рев'ю йде" not in first, first
    line = page.inner_text("#why .merge-line")
    assert line.startswith("Зіллється, коли:") and "рев'ю схвалить правки" in line and "злиття вирішуєш ти" in line, line
    assert "зіллється само" not in page.inner_text("#why"), "no 'merges itself' beside a shut gate"
    auto = [li for li in page.locator("#why .checklist li").all() if "автозлиття" in li.inner_text()][0]
    assert "ввімкнене" not in auto.inner_text() and auto.locator(".ok").count() == 0, "never a green tick while the gate is shut"
    pills = page.evaluate("() => Math.min(...[...document.querySelectorAll('.pill.route')].map(e => parseFloat(getComputedStyle(e).fontSize)).concat([99]))")
    assert pills >= 11, "route pills are at least 11 px: %s" % pills
    context.close()


# ------------------------------------------------------------------ the file list: a tree again, and a click never reorders it
# rig-panel-2026-10-06-the-review-file-list-lost-its-tree-and-reorders-on-click

ORDER = ("() => [...document.querySelectorAll('.rv-files [data-f], .rv-files [data-dir]')].filter(e => !e.closest('details[data-noise]'))"
         ".map(e => e.dataset.f || 'dir:' + e.dataset.dir)")
FLAT = [FILE_A, FILE_B, "app/Console/Commands/TariffExpiryCheck.php", "resources/js/Index.vue", "lang/en.json"]


def _row_heights(page):
    return page.evaluate("() => [...document.querySelectorAll('.rv-files a, .rv-files .dir, .rv-files .h .rv-tool, .rv-files summary')]"
                         ".filter(e => e.offsetParent !== null).map(e => Math.round(e.getBoundingClientRect().height))")


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_the_file_list_is_a_tree_that_collapses_sums_and_keeps_its_order_on_a_click(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    width, _height, mobile = SIZES[size]
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    _open_review(page)
    # the tree groups by folder; a single-child chain is ONE row; a folder row carries its files' summed counts
    dirs = page.eval_on_selector_all(".rv-files .dir", "els => els.map(e => e.dataset.dir)")
    assert "app/Http/Controllers/Api/Panel" in dirs and "resources/js" in dirs and "app/Console/Commands" in dirs, dirs
    assert not any(d.endswith("/Http") or d == "app/Http" for d in dirs), "the chain is not split into rows"
    lang = page.locator(".rv-files .dir[data-dir='lang']").inner_text()
    assert "+4" in lang and "−0" in lang, "uk.json 2 + en.json 2: %s" % lang
    assert page.locator(".rv-files [data-tree]").inner_text() == "списком"
    before = page.evaluate(ORDER)
    # a click selects in place: the order does not change, the row is highlighted where it stands, the diff is the file's
    target = "lang/uk.json"
    _press(page, ".rv-files a[data-f='%s']" % target)
    page.wait_for_selector(".rv-files a[data-f='%s'][aria-current=true]" % target)
    assert page.evaluate(ORDER) == before, "the list reordered on a click"
    assert page.locator(".rv-files a[aria-current=true]").count() == 1
    assert page.locator(".fh code").inner_text() == target
    assert page.evaluate("() => { const b = document.querySelector('[data-code]').getBoundingClientRect(); return b.bottom > 0 && b.top < innerHeight; }"), \
        "the diff is brought into view"
    _press(page, ".rv-files a[data-f='%s']" % FILE_A)
    page.wait_for_selector(".rv-files a[data-f='%s'][aria-current=true]" % FILE_A)
    assert page.evaluate(ORDER) == before
    # a folder collapses and opens again, the rest keeps its place
    _press(page, ".rv-files .dir[data-dir='lang']")
    assert page.locator(".rv-files a[data-f='lang/en.json']").count() == 0
    assert page.locator(".rv-files .dir[data-dir='lang']").get_attribute("aria-expanded") == "false"
    assert [x for x in before if not x.startswith("lang/")] == page.evaluate(ORDER)
    _press(page, ".rv-files .dir[data-dir='lang']")
    assert page.evaluate(ORDER) == before
    # the quiet group: a permission-only file is not among the real changes
    assert "scripts/deploy.sh" not in before
    quiet = page.locator(".rv-files details[data-noise]")
    assert quiet.count() == 1 and "без реальних змін" in quiet.locator("summary").inner_text()
    page.evaluate("document.querySelector('.rv-files details[data-noise]').open = true")
    assert page.locator(".rv-files details[data-noise] a[data-f='scripts/deploy.sh']").count() == 1
    assert "тільки права" in page.locator(".rv-files details[data-noise] a").first.inner_text()
    # flat: the API's own order, remembered across a reload
    _press(page, ".rv-files [data-tree]")
    assert page.locator(".rv-files .dir").count() == 0
    assert [x for x in page.evaluate(ORDER)] == FLAT
    flat = page.evaluate(ORDER)
    page.evaluate("document.querySelectorAll('.rv-files details.fold-m').forEach(d => d.open = true)")     # a phone folds a flat list after three
    _press(page, ".rv-files a[data-f='lang/en.json']")
    page.wait_for_selector(".rv-files a[data-f='lang/en.json'][aria-current=true]")
    assert page.evaluate(ORDER) == flat, "the flat list keeps its order too"
    assert page.evaluate("localStorage.getItem('reviewTree')") == "flat"
    page.reload(wait_until="networkidle")
    page.wait_for_selector("#review .rv-head")
    _open_review(page)
    assert page.locator(".rv-files .dir").count() == 0 and page.locator(".rv-files [data-tree]").inner_text() == "дерево"
    _press(page, ".rv-files [data-tree]")
    assert page.locator(".rv-files .dir").count() >= 3, "back to the tree"
    # nothing scrolls sideways, and on a phone every row and control is 44 px
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    assert page.evaluate("() => { const f = document.querySelector('.rv-files'); return f.scrollWidth <= f.clientWidth + 1; }"), "the list itself does not scroll sideways"
    if mobile:
        assert min(_row_heights(page)) >= 44, _row_heights(page)
    _shot(page, "task_files_%s_%s" % (size, scheme))
    context.close()
    assert not errors, errors
