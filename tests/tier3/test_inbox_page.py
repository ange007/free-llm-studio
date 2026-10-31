"""Tier 3: Потребує мене (`/inbox`), rendered by a real browser against the real review-server.

Measured the way docs/research/panel-redesign-2026-10-04/shots-v4/harness/check3.py measures the mocks: the page is no
wider than the SET width (390 / 360), as loaded and with every fold open; no text under WCAG AA; no text under 11 px; on a
phone no control under 44 px. Desk 1440, phone 390 and 360, light and dark.

The behaviour the owner asked for is walked with real taps: an answer reads "Надіслано" with an undo for ten seconds, the
badge drops at once, the tapped option shows as pressed (and not amber), undo puts everything back and sends nothing, and
when the window ends the answer is sent exactly once and the card leaves. A disabled action sends nothing, however it is
clicked. `PANEL_SHOTS=<dir>` also saves screenshots. Nothing is sent to a real room or a real chat: `/api/ask` is
intercepted in the browser, and the bridge's answer path has its own unit tests.
"""
import json
import os
import re
import time

import pytest

import conftest

# What the card of a task the rig gave up on says first (`r_owner_park`). An audit mark alone is no hold since "retry by cause, not by timer"
# (2026-10-15): the rig's own give-up is a park (rigcore.common.parked), and the card words it.
AUDIT_HOLD = "Rig зупинився на цій задачі й чекає тебе"
SHOTS = os.environ.get("PANEL_SHOTS", "")
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SHOT_PY = os.path.join(REPO, "docs", "research", "panel-redesign-2026-10-04", "shots-v3", "harness", "shot.py")
MEASURE = re.search(r'MEASURE = r"""(.*?)"""', open(_SHOT_PY, encoding="utf-8").read(), re.S).group(1)
OPEN_ALL = "() => { document.querySelectorAll('details').forEach(d => d.open = true); }"
SIZES = {"desk": (1440, 900, False), "p390": (390, 844, True), "p360": (360, 780, True)}
ASK = "aaaaaaaa-1111-2222-3333-444444444444"
CONFIRM = "cccccccc-1111-2222-3333-444444444444"
MERGE = "dddddddd-1111-2222-3333-444444444444"
FAILED = "eeeeeeee-1111-2222-3333-444444444444"


def iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _task(tmp_path, project, task_id, front="", body="- [ ] one\n- [ ] two\n"):
    root = tmp_path / "projects" / project / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (task_id + ".md")).write_text("---\nseverity: minor\n%s---\n\n# %s\n\n%s" % (front, task_id, body), encoding="utf-8")


def _room(cid, status, tags, ago):
    now = time.time()
    conftest.add_conversation(cid, status, tags=tags, created_at=iso(now - 3 * 3600), updated_at=iso(now - ago))


def _serve(rs, tmp_path):
    rs.MIRROR, rs.AUTODISPATCH_STATE = str(tmp_path / "mirror"), str(tmp_path / "autodispatch")
    rs.STATE_DIR = str(tmp_path / "panel-state")
    os.makedirs(rs.MIRROR, exist_ok=True)
    os.makedirs(rs.AUTODISPATCH_STATE, exist_ok=True)
    _task(tmp_path, "vicus", "vicus-prod-47-s1-manual-checkout-carries-hours")
    _task(tmp_path, "libs/php-foundation", "pf-03-auth-billing-tariff-have-almost-no-tests-and-a-very-long-name")
    _task(tmp_path, "libs/foundation", "foundation-test-13-app-kernel-startup-crash")
    _task(tmp_path, "pie-js", "pie-js-12-s2-document-is-template")
    _task(tmp_path, "pie-js", "pie-js-07-pack-licences", body="- [x] one\n- [x] two\n- [x] three\n- [x] four\n")
    _task(tmp_path, "pie-js", "pie-js-21-a-full-layer-stack", front="kind: decision\n")
    _task(tmp_path, "vicus", "vicus-arch-46-task-edit-split", front="blocked_on: \"wants a split by a person: stages overlap in Edit.vue\"\n")
    _task(tmp_path, "rig", "rig-model-63-a-lane-with-no-budget",
          front="blocked_on: \"needs a person: step 2 contradicts the acceptance clause\"\n")
    _task(tmp_path, "rig", "rig-scout-70-scouted", front="assumptions:\n  - \"manual driver -> wait for the admin to confirm\"\n")
    _task(tmp_path, "demo", "demo-plain")
    _room(ASK, "idle", {"task": "vicus-prod-47-s1-manual-checkout-carries-hours", "project": "vicus"}, 6 * 60)
    _room(CONFIRM, "waiting_for_confirmation",
          {"task": "pf-03-auth-billing-tariff-have-almost-no-tests-and-a-very-long-name", "project": "libs/php-foundation"}, 120)
    _room(MERGE, "finished", {"task": "foundation-test-13-app-kernel-startup-crash", "project": "libs/foundation",
                              "mergeok": "true", "mergewhy": "умови виконані", "branch": "task/foundation-13"}, 3 * 3600)
    _room(FAILED, "error", {"task": "pie-js-12-s2-document-is-template", "project": "pie-js"}, 4 * 24 * 3600)
    state = tmp_path / "bridge-state.json"
    state.write_text(json.dumps({"bindings": {"-1001:5": {"conversation_id": ASK, "ask_open": {
        "msg": 9, "question": "Для драйвера manual: після «Оплатити» тариф активувати одразу чи лишати замовлення очікувати?",
        "options": ["Чекати підтвердження адміністратора", "Активувати одразу", "Залежить від налаштування тарифу"],
        "multi": False, "chosen": [], "default": "Залежить від налаштування тарифу", "wait_minutes": 30,
        "asked_at": time.time() - 12 * 60}}}}), encoding="utf-8")
    rs.BRIDGE_STATE = str(state)


def _park(rs, tmp_path, project, task, cid="aaaa1111"):
    """The rig gave up on a task: a park in the goal-records folder, the owner's turn. Adds to the parks already there."""
    snaps = tmp_path / "run-snapshots"
    snaps.mkdir(exist_ok=True)
    rs.SNAP_DIR = str(snaps)
    path = snaps / "task-parks.json"
    parks = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    parks["%s/%s" % (project, task)] = {"kind": "empty", "why": "rooms %s, zzzz2222 left nothing in the tree" % cid[:8], "cid": cid[:8],
                                        "branch": "task/" + task, "at": time.time() - 600, "sig": "v0"}
    path.write_text(json.dumps(parks), encoding="utf-8")
    rs._CACHE.clear()


def _context(browser, size, scheme):
    width, height, mobile = SIZES[size]
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1,
                                  is_mobile=mobile, has_touch=mobile, color_scheme=scheme)
    return context, context.new_page()


def _open(page, base_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/inbox", wait_until="networkidle", timeout=20000)
    page.wait_for_selector(".pcard.kind-ask", timeout=10000)
    return errors


def _shot(page, name, full=False):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=full)


def _badge(page):
    return int(page.locator("[data-badge=inbox]:visible").first.inner_text())


def _press(page, selector):
    """A real tap on a phone, a click on a desk."""
    target = page.locator(selector).first
    target.scroll_into_view_if_needed()
    target.tap() if page.evaluate("matchMedia('(pointer:coarse)').matches") else target.click()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_inbox_has_no_sideways_scroll_no_low_contrast_and_big_enough_controls(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    width, _height, mobile = SIZES[size]
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    assert page.evaluate("document.documentElement.dataset.theme") == scheme
    measured = page.evaluate(MEASURE)
    scroll = [page.evaluate("document.documentElement.scrollWidth")]
    page.evaluate(OPEN_ALL)
    page.wait_for_timeout(150)
    after = page.evaluate(MEASURE)
    scroll.append(page.evaluate("document.documentElement.scrollWidth"))
    if SHOTS and (scheme == "dark" or size == "desk"):
        page.reload(wait_until="networkidle")
        page.wait_for_selector(".pcard.kind-ask")
        _shot(page, "inbox_%s_%s" % (size, scheme), full=mobile)
    context.close()
    assert not errors, errors
    assert max(scroll) - width <= 0, "page is %dpx wide at a set width of %d" % (max(scroll), width)
    low = list(dict.fromkeys(measured["low"] + after["low"]))
    assert not low, "text under WCAG AA: %s" % low[:6]
    assert not measured["small"] and not after["small"], "text under 11px: %s" % measured["small"]
    if mobile:
        assert after["taps"]["lt44"] == 0, "controls under 44px: %s" % after["taps"]["list"][:6]


def test_the_inbox_lists_the_owners_items_by_group_and_the_badge_is_their_number(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    kinds = page.eval_on_selector_all("#s-ask .pcard, #s-merge .pcard, #s-decide .pcard, #s-gaveup .pcard", "els => els.map(e => e.className.split(' ').find(c => c.startsWith('kind-')))")
    assert sorted(kinds) == sorted(["kind-ask", "kind-confirm", "kind-merge", "kind-verdict", "kind-decision", "kind-split",
                                    "kind-contradiction", "kind-gaveup"]), kinds
    assert _badge(page) == len(kinds) - 1 == 7, "the badge counts the decisions, the given-up task is apart"
    assert page.locator("#s-ask .pcard").count() == 2 and page.locator("#s-gaveup .pcard").count() == 1
    assert "Рішень: 7 · rig здався: 1" in page.inner_text("#sub")
    info = page.locator("#info")
    assert "Припущення scout" in info.inner_text() and "не рахується" not in info.inner_text()
    assert page.locator("#topbar a[href='/inbox'].on").inner_text().startswith("потребує мене")
    assert page.locator("#topbar a[href='/review']").count() == 0, "the old review list is gone from the bar"
    first = page.locator(".kind-ask")
    assert "Активувати одразу" in first.inner_text() and "за замовчуванням" in first.inner_text()
    assert re.search(r"без відповіді за 1[78] хв", first.inner_text()), "the default and its deadline are shown (30 min asked 12 ago)"
    context.close()


def test_the_phone_bar_points_potrebuie_mene_at_the_inbox_and_the_card_is_the_tap_target(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "p390", "dark")
    _open(page, base_url)
    bar = page.locator("#tabbar")
    assert bar.locator("a[href='/inbox'][aria-current=page]").count() == 1
    assert bar.locator(":scope > a[href='/review']").count() == 0 and bar.locator("a[href='/inbox'] .cnt").inner_text() == "7"
    # a tap on the card's text opens its detail; a tap on a button does the button's job and goes nowhere
    page.locator(".kind-verdict .rs").tap(force=True)       # the card's own link lies over its text: the tap is real
    page.wait_for_url("**/task?*", timeout=8000)             # a task link points at the task page
    page.go_back(wait_until="networkidle")
    page.wait_for_selector(".pcard.kind-verdict")
    page.locator(".kind-verdict button[data-a=accept]").tap()
    page.wait_for_selector("dialog.ask[open]")
    assert page.url.endswith("/inbox"), "a button inside the card never opens the card"
    page.locator("dialog.ask button[value=no]").tap()
    context.close()


def test_an_answer_reads_sent_with_undo_the_badge_drops_the_option_shows_pressed_and_undo_sends_nothing(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "p390", "dark")
    posts = []

    def intercept(route):
        posts.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "pending": "p1", "cid": ASK}))

    page.route("**/api/ask", intercept)
    _open(page, base_url)
    before = _badge(page)
    option = page.locator(".kind-ask .opts .btn").nth(1)
    option.scroll_into_view_if_needed()
    option.tap()
    card = page.locator(".kind-ask")
    assert option.get_attribute("aria-pressed") == "true"
    line = card.locator(".sentline").inner_text()
    assert "Надіслано" in line and "Активувати одразу" in line and "скасувати (" in line and " с)" in line
    assert "Telegram" in line, "it says the Telegram message follows"
    assert _badge(page) == before - 1, "the badge drops at once"
    others = card.locator(".opts .btn:not([aria-pressed=true])")
    assert all(others.nth(i).is_disabled() for i in range(others.count())), "no second answer while one is held"
    colours = page.evaluate("""() => {
        const b = document.querySelector('.kind-ask .opts .btn[aria-pressed=true]');
        const colourOf = name => { const probe = document.createElement('i'); probe.style.color = getComputedStyle(document.documentElement).getPropertyValue(name);
          document.body.appendChild(probe); const c = getComputedStyle(probe).color; probe.remove(); return c; };
        const s = getComputedStyle(b);
        return {bg: s.backgroundColor, border: s.borderTopColor, amber: colourOf('--st-needs'), sel: colourOf('--sel'), accent: colourOf('--accent')};
    }""")
    assert colours["bg"] != colours["amber"], "the pressed option is not left amber"
    # 2026-10-22 (review row 11): the panel has ONE "selected" look, the picked row's tint with an accent edge; it was a solid ink button
    assert colours["bg"] == colours["sel"] and colours["border"] == colours["accent"], "it reads as pressed: the panel's selected state"
    card.locator(".sentline").scroll_into_view_if_needed()
    _shot(page, "inbox_p390_dark_answer_held")
    assert posts == [], "nothing is sent while the undo window is open"
    card.locator("[data-undo]").tap()
    assert card.locator(".sentline").inner_text() == ""
    assert all(card.locator(".opts .btn").nth(i).get_attribute("aria-pressed") == "false" and card.locator(".opts .btn").nth(i).is_enabled()
               for i in range(card.locator(".opts .btn").count())), "undo restores every option"
    assert _badge(page) == before
    page.wait_for_timeout(1500)
    assert posts == [], "undone: nothing was ever sent"
    option.tap()
    assert _badge(page) == before - 1
    page.wait_for_selector(".kind-ask", state="detached", timeout=16000)
    assert posts == [{"cid": ASK, "choice": [1]}], "sent once, as the option the owner picked"
    assert _badge(page) == before - 1, "the badge stays down: the card is gone"
    context.close()


def test_a_written_answer_is_held_the_same_way_and_leaving_the_page_delivers_it_at_once(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    posts = []
    page.route("**/api/ask", lambda route: (posts.append(json.loads(route.request.post_data or "{}")),
                                            route.fulfill(status=200, content_type="application/json",
                                                          body=json.dumps({"ok": True, "pending": "p2"})))[1])
    _open(page, base_url)
    page.fill(".kind-ask [data-text]", "лишити як є")
    page.click(".kind-ask [data-a=text]")
    assert "Надіслано" in page.inner_text(".kind-ask .sentline") and posts == []
    page.evaluate("Object.defineProperty(document, 'hidden', {value: true, configurable: true}); document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_selector(".kind-ask", state="detached", timeout=5000)
    assert posts == [{"cid": ASK, "text": "лишити як є"}], "an answer is never lost to the undo window"
    context.close()


def test_a_refused_delivery_puts_the_card_back_and_says_why(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    page.route("**/api/ask", lambda route: route.fulfill(status=409, content_type="application/json",
                                                         body=json.dumps({"ok": False, "error": "no open question for this room"})))
    _open(page, base_url)
    before = _badge(page)
    page.click(".kind-ask .opts .btn >> nth=0")
    page.locator(".kind-ask [data-undo]").wait_for()
    page.evaluate("HELD.forEach(h => h.flush())")
    page.wait_for_function("() => document.querySelector('#toast.bad')")
    assert "no open question" in page.inner_text("#toast")
    assert page.locator(".kind-ask").count() == 1 and page.locator(".kind-ask .opts .btn").first.is_enabled()
    assert _badge(page) == before
    context.close()


def test_a_disabled_action_is_a_real_disabled_button_and_sends_nothing_however_it_is_clicked(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    writes = []
    page.on("request", lambda request: writes.append(request.method + " " + request.url) if request.method != "GET" else None)
    _open(page, base_url)
    page.evaluate(OPEN_ALL)
    off = page.locator("button[data-a][disabled]")
    keys = page.eval_on_selector_all("button[data-a][disabled]", "els => els.map(e => e.closest('.pcard').className.split(' ').find(c => c.startsWith('kind-')) + ':' + e.dataset.a)")
    # an action that is not built yet (the scout's clarify) is not drawn; the ones the task page built are enabled
    assert page.locator("button[data-a=clarify]").count() == 0, "clarify is not built: not drawn"
    assert set(keys).isdisjoint({"kind-split:resplit", "kind-split:whole", "kind-decision:note", "kind-verdict:reopen",
                                 "kind-gaveup:split", "kind-assumptions:override"}), keys
    assert off.count() == len(keys) and all(off.nth(i).evaluate("b => b.tagName === 'BUTTON' && b.disabled") for i in range(off.count()))
    assert all(off.nth(i).evaluate("b => b.getAttribute('aria-disabled') === 'true' && b.title.length > 3") for i in range(off.count())),         "every disabled button carries its reason as a title and aria-disabled"
    assert page.locator("button[data-a][disabled] + .woff").count() == 0, "a reason is never printed beside its own button"
    assert all(row.evaluate("r => [...r.children].filter(c => c.tagName === 'SMALL' && c.className === 'woff').length <= 1")
               for row in [page.locator(".pcard .acts").nth(i) for i in range(page.locator(".pcard .acts").count())]), "one reason line per row"
    for i in range(off.count()):
        button = off.nth(i)
        button.click(force=True)
        button.evaluate("b => b.click()")
        button.dispatch_event("click")
    page.press("body", "Enter")
    page.wait_for_timeout(500)
    assert writes == [], "a disabled action sends nothing: %s" % writes
    assert page.locator("dialog.ask[open]").count() == 0
    context.close()


def test_every_action_the_card_offers_has_a_request_behind_it_or_is_disabled(browser, review_server_live):
    """The page's own table (`SEND`) names every key the server may mark as enabled, so no enabled button is a dead end."""
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    dead = page.evaluate("""() => [...document.querySelectorAll('button[data-a]:not([disabled])')].map(b => b.dataset.a)
        .filter(k => !['text', 'open'].includes(k) && !(k in Cards.SEND) && !Cards.HOLD[k])""")
    assert dead == [], "enabled with nothing behind them: %s" % dead
    context.close()


def test_the_gave_up_group_shows_three_folds_the_rest_and_says_the_reason_in_ukrainian(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    conftest.tier2.list_project("demo")  # the rig's own list holds only a project it takes; an unlisted one reads `off` (F9)
    for i in range(5):
        _task(tmp_path, "demo", "demo-held-%d" % i)
        _park(rs, tmp_path, "demo", "demo-held-%d" % i, "9a721b1%d" % i)
    context, page = _context(browser, "p390", "dark")
    _open(page, base_url)
    page.wait_for_selector("#s-gaveup .pcard")
    assert page.locator("#g-gaveup > .pcard").count() == 3 and page.locator("#g-gaveup-more > .pcard").count() == 3
    assert page.locator("#more").is_visible() and "ще 3" in page.inner_text("#more summary")
    text = page.inner_text("#s-gaveup")
    assert AUDIT_HOLD in text and "told as" not in text and "retried as" not in text
    assert "{" not in text, "no placeholder of the sentence is left unfilled"
    rig = page.locator("#rig")
    assert rig.is_visible() and "У роботі rig" in rig.locator("summary").inner_text() and "demo-plain" in rig.text_content()
    assert rig.get_attribute("open") is None, "collapsed"
    if SHOTS:
        _shot(page, "inbox_p390_dark_gaveup_fold", full=True)
    context.close()


# ------------------------------------------------------------------ the 2026-10-04 live review 2

FINISHED = "ffffffff-1111-2222-3333-444444444444"


PARKED, PREDECESSOR = "5b803737-1111-2222-3333-444444444444", "58150580-1111-2222-3333-444444444444"


def test_a_parked_tasks_card_names_its_current_attempt_and_continue_goes_to_it(browser, review_server_live):
    # owner decision 2026-10-31 (vbb-dx-...-s1): the card named 58150580, the predecessor its heir 5b803737 superseded; the heir, parked for
    # the owner, is the task's current attempt and the card's room, and "continue" acts on it
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    _task(tmp_path, "demo", "demo-parked")
    now, branch = time.time(), "task/demo-parked-58150580"
    tags = {"task": "demo-parked", "project": "demo", "branch": branch}
    conftest.add_conversation(PREDECESSOR, "paused", tags=tags, created_at=iso(now - 5 * 3600), updated_at=iso(now - 60))
    conftest.add_conversation(PARKED, "paused", tags=dict(tags, inheritof=PREDECESSOR[:8]), created_at=iso(now - 3 * 3600), updated_at=iso(now - 3600))
    _park(rs, tmp_path, "demo", "demo-parked", PARKED)
    snaps = tmp_path / "run-snapshots"
    for cid, goal in ((PREDECESSOR, {"superseded_by": PARKED[:8], "created": iso(now - 5 * 3600)}),
                      (PARKED, {"inherit_of": PREDECESSOR, "created": iso(now - 3 * 3600),
                                "operator_stopped": {"at": now - 3600, "why": "parked attempts_day"}})):
        (snaps / (cid + ".goal.json")).write_text(json.dumps(dict(goal, task="demo-parked", projects=["demo"], branch=branch)), encoding="utf-8")
    rs._CACHE.clear()
    calls = []
    context, page = _context(browser, "desk", "light")
    page.route(re.compile(r".*/api/dash/room$"), lambda route: calls.append(json.loads(route.request.post_data or "{}")) or
               route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True})))
    _open(page, base_url)
    card = page.locator(".pcard.kind-gaveup", has_text="demo-parked")
    card.wait_for(timeout=8000)
    named = page.evaluate("async () => (await (await fetch('/api/inbox')).json()).cards.filter(c => c.task === 'demo-parked').map(c => c.room)")
    assert named == [PARKED], named
    assert card.locator("[data-a=continue]").is_enabled()
    page.on("dialog", lambda dialog: dialog.accept("150"))
    card.locator("[data-a=continue]").click()
    if page.locator("dialog.ask[open]").count():
        page.click("dialog.ask button[value=yes]")
    deadline = time.time() + 4
    while not calls and time.time() < deadline:
        page.wait_for_timeout(50)
    assert calls and calls[0].get("cid") == PARKED and calls[0].get("action") == "continue", calls
    context.close()


@pytest.mark.parametrize("size", ["desk", "p390"])
def test_a_given_up_card_of_a_finished_room_can_be_continued_and_keeps_the_rooms_own_words_folded_without_markdown(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    _task(tmp_path, "demo", "demo-fin")
    _room(FINISHED, "finished", {"task": "demo-fin", "project": "demo", "outcomenote": "partial - **Fixed** the `document.title` only"}, 3600)
    _park(rs, tmp_path, "demo", "demo-fin", FINISHED)
    context, page = _context(browser, size, "dark")
    _open(page, base_url)
    card = page.locator(".pcard.kind-gaveup", has_text="demo-fin")
    card.wait_for(timeout=8000)
    assert card.locator("[data-a=continue]").is_enabled(), "the room finished: 'continue' is not busy"
    assert card.locator("[data-a=continue] + .woff").count() == 0, "no reason is printed on an enabled button"
    assert AUDIT_HOLD in card.inner_text(), "the audit judged this very room empty: the stock sentence is true here"
    says = card.locator("details.says")
    assert says.count() == 1 and says.get_attribute("open") is None, "the room's words are folded"
    text = says.text_content()
    assert "Fixed the document.title only" in text and "**" not in text and "`" not in text
    if size != "desk":
        assert says.locator("summary").evaluate("e => e.getBoundingClientRect().height") >= 44
    context.close()
