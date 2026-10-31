"""Tier 3: panel batch 5 (2026-10-04), rendered by a real browser against the real review-server.

* the decision status row: a stubbed, slow `/api/decide/result`. After a confirmed merge the row says the decision is received at once, «зливаю… 0:45» once the bridge took it; it is there at
  once, the buttons are disabled, a reload keeps it (it is read from the server, not from page memory), and it resolves in
  place to «злито» and to «відмовлено» (the decision row is back). Five minutes without an outcome is said in place, with
  "check again". Desk 1440, phone 390 and 360;
* a reviewer room's link opens the task it reviews with the Review section expanded and says where it came from; a room that
  belongs to no task says so in Ukrainian with a link, never a status line;
* /providers: a failing mark with no call behind it is not "gave up", the plan refusal says so plainly;
* every page is no wider than the set width, has no text under 11 px, and on a phone no control under 44 px, in light and dark.

`PANEL_SHOTS=<dir>` also saves screenshots. Nothing reaches a real room: every write is answered by the browser.
"""
import json
import os
import re
import time

import pytest

import conftest
import test_provider_and_settings_pages as prov
import test_task_page as tt

SHOTS = os.environ.get("PANEL_SHOTS", "")
SIZES = tt.SIZES
REV = "f2f056fd-76d9-4ccb-8956-2a00f8e4a5b3"
PHONES = ["p390", "p360"]


def _decision_stub(page, phase, calls):
    """`/api/decide` starts a decision that runs until the test says how it ended; `/api/decide/result` is the bridge's two files."""
    def decide(route):
        calls.append(json.loads(route.request.post_data or "{}"))
        phase.update(mode="running", t0=time.time())
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "pending": "p1"}))

    def result(route):
        mode = phase["mode"]
        phase["asked"] = phase.get("asked", 0) + 1
        out = {"ok": True, "result": None, "pending": None}
        if mode in ("running", "slow"):
            age = 301 if mode == "slow" else int(time.time() - phase["t0"]) + 45
            out["pending"] = {"id": "p1", "action": "merge", "since": 0, "age_s": age, "slow": mode == "slow", "taken": phase.get("taken", True)}
        elif mode == "merged":
            out["result"] = {"id": "p1", "action": "merge", "state": "merged", "text": "Злито в main: 4f2a9c1, гілку видалено.", "fresh": True, "age_s": 2}
        elif mode == "refused":
            out["result"] = {"id": "p1", "action": "merge", "state": "refused", "text": "Не злито: гілка не збирається, tsc знайшов 3 помилки.", "fresh": True, "age_s": 2}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(out))

    page.route(re.compile(r".*/api/decide(\?.*)?$"), decide)
    page.route(re.compile(r".*/api/decide/result(\?.*)?$"), result)


def _open_ready(browser, rs, tmp_path, base_url, size, scheme, mode="idle"):
    tt._serve(rs, tmp_path)
    context, page = tt._context(browser, size, scheme)
    phase, calls = {"mode": mode}, []
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    tt._mock(page, [])
    _decision_stub(page, phase, calls)                    # registered after the shared mock: it answers first
    page.goto(base_url + "/task?cid=" + tt.READY, wait_until="networkidle", timeout=20000)
    page.wait_for_selector("#review .rv-head", timeout=10000)
    return context, page, phase, calls, errors


def _merge(page):
    tt._press(page, "#review [data-d=merge]")
    tt._answer_dialog(page)


def _calm(page):
    """The toast of «рішення передано» fades for a moment: measure the page, not the animation."""
    page.evaluate("() => { const t = document.getElementById('toast'); if(t) t.remove(); }")
    page.wait_for_timeout(500)


def _row(page, kind):
    return page.locator("#review [data-dec] .rv-dec.%s" % kind)


@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_a_confirmed_merge_shows_a_lasting_status_row_at_once_it_survives_a_reload_and_resolves_to_merged(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    context, page, phase, calls, errors = _open_ready(browser, rs, tmp_path, base_url, size, "dark")
    assert page.locator("#review [data-d=merge]:not([disabled])").count() == 1 and _row(page, "run").count() == 0
    _merge(page)
    page.wait_for_selector("#review [data-dec] .rv-dec.run", timeout=1500)               # at once: not after a poll
    assert calls == [{"cid": tt.READY, "action": "merge"}]
    text = page.inner_text("#review [data-dec]")
    assert text.startswith("рішення прийнято, rig ще не взяв його…") and re.search(r"\d:\d\d", text), text      # posted, not taken yet
    page.wait_for_function("() => document.querySelector('#review [data-dec]').innerText.startsWith('зливаю…')", timeout=6000)   # the bridge took it
    assert page.locator("#review [data-d]:not([disabled])").count() == 0, "every decision is off while it is carried out"
    assert "рішення виконується" in (page.get_attribute("#review [data-d=merge]", "title") or "")
    # the same task on the page's own card says the same: one vocabulary
    hero = page.inner_text("#hero")
    assert tt.READY_TASK in hero
    if SHOTS and size == "p390":
        tt._shot(page, "task_decision_running_p390_dark", full=True)
    # a reload keeps it: the row is read from the server's own record, not remembered by the page
    page.reload(wait_until="networkidle")
    page.wait_for_selector("#review [data-dec] .rv-dec.run", timeout=4000)
    assert page.inner_text("#review [data-dec]").startswith("зливаю…") and page.locator("#review [data-d]:not([disabled])").count() == 0
    assert len(calls) == 1, "the reload sent no second decision"
    # the bridge finishes: the row is replaced in place by the outcome, the decision row is back or the task is closed
    phase["mode"] = "merged"
    page.wait_for_selector("#review [data-dec] .rv-dec.out.ok", timeout=9000)
    done = page.inner_text("#review [data-dec]")
    assert "злито" in done and "4f2a9c1" in done and _row(page, "run").count() == 0
    page.wait_for_timeout(600)
    assert _row(page, "out").count() == 1, "the page reloaded its data and the outcome stayed"
    context.close()
    assert not errors, errors


@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_a_refused_merge_says_why_in_place_and_the_decision_row_is_back(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    context, page, phase, calls, errors = _open_ready(browser, rs, tmp_path, base_url, size, "dark")
    _merge(page)
    page.wait_for_selector("#review [data-dec] .rv-dec.run", timeout=1500)
    phase["mode"] = "refused"
    page.wait_for_selector("#review [data-dec] .rv-dec.out.bad", timeout=9000)
    shown = page.inner_text("#review [data-dec]")
    assert "відмовлено" in shown and "гілка не збирається" in shown
    assert page.locator("#review [data-d=merge]:not([disabled])").count() == 1, "the owner can decide again"
    if SHOTS and size == "p390":
        tt._shot(page, "task_decision_refused_p390_dark", full=True)
    context.close()
    assert not errors, errors


def test_five_minutes_without_an_outcome_is_said_in_place_with_a_way_to_ask_again_and_is_not_lost(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    context, page, phase, calls, errors = _open_ready(browser, rs, tmp_path, base_url, "desk", "dark", mode="slow")
    page.wait_for_selector("#review [data-dec] .rv-dec.run.slow", timeout=4000)
    text = page.inner_text("#review [data-dec]")
    assert "понад 5 хв" in text and "не втрачено" in text, text
    asked = phase["asked"]
    page.click("#review [data-recheck]")
    deadline = time.time() + 4
    while phase["asked"] <= asked and time.time() < deadline:
        page.wait_for_timeout(50)
    assert phase["asked"] > asked, "check again asks the server again"
    assert page.locator("#review [data-d]:not([disabled])").count() == 0, "still pending: still no second decision"
    context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_the_status_row_and_the_outcome_fit_the_set_width_text_and_tap_size(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    width, _h, mobile = SIZES[size]
    context, page, phase, _calls, errors = _open_ready(browser, rs, tmp_path, base_url, size, scheme)
    _merge(page)
    page.wait_for_selector("#review [data-dec] .rv-dec.run", timeout=1500)
    seen = []
    for step in ("running", "merged"):
        if step == "merged":
            phase["mode"] = "merged"
            page.wait_for_selector("#review [data-dec] .rv-dec.out.ok", timeout=9000)
        _calm(page)
        measured = page.evaluate(tt.MEASURE)
        seen.append((page.evaluate("document.documentElement.scrollWidth"), measured))
    context.close()
    assert not errors, errors
    for scroll, measured in seen:
        assert scroll - width <= 0, "page is %dpx wide at a set width of %d" % (scroll, width)
        assert not measured["low"], "text under WCAG AA: %s" % measured["low"][:6]
        assert not measured["small"], "text under 11 px: %s" % measured["small"]
        if mobile:
            assert measured["taps"]["lt44"] == 0, "controls under 44 px: %s" % measured["taps"]["list"][:6]


# ------------------------------------------------------------------ a reviewer room's link

def _reviewer(tmp_path):
    now = time.time()
    conftest.add_conversation(REV, "running", tags={"reviewof": tt.CID}, created_at=tt.iso(now - 3600), updated_at=tt.iso(now - 30))
    (tmp_path / "run-snapshots" / (REV + ".goal.json")).write_text(json.dumps({"review_of": tt.CID, "projects": ["demo"]}), encoding="utf-8")


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_a_reviewer_rooms_link_opens_the_task_it_reviews_with_the_review_section_expanded(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    tt._serve(rs, tmp_path)
    _reviewer(tmp_path)
    width, _h, mobile = SIZES[size]
    context, page = tt._context(browser, size, scheme)
    errors = tt._open(page, base_url, cid=REV[:8])
    assert page.inner_text("#hero h1") == tt.TASK, "the task the reviewer reads, not a 400"
    assert "рев'ю-кімнати %s" % REV[:8] in page.inner_text("#hero"), "it says which reviewer room the owner came from"
    assert page.locator("#review.closed").count() == 0, "the Review section opens expanded, on a phone too"
    assert page.get_attribute("#review .rv-toggle", "aria-expanded") == "true"
    assert page.locator("#err:not([hidden])").count() == 0
    measured = page.evaluate(tt.MEASURE)
    scroll = page.evaluate("document.documentElement.scrollWidth")
    if SHOTS and scheme == "dark" and size == "p390":
        tt._shot(page, "reviewer_room_link_p390_dark", full=True)
    context.close()
    assert not errors, errors
    assert scroll - width <= 0 and not measured["low"] and not measured["small"], (scroll, measured["low"][:4], measured["small"])
    if mobile:
        assert measured["taps"]["lt44"] == 0, measured["taps"]["list"][:6]


@pytest.mark.parametrize("size", ["desk", "p390"])
def test_a_room_that_belongs_to_no_task_says_so_in_ukrainian_with_a_link_never_a_raw_status(browser, review_server_live, size, monkeypatch):
    monkeypatch.setenv("CANVAS_UI_URL", "http://canvas.example/canvas/")   # the link is drawn from configuration only
    base_url, _token, rs, tmp_path = review_server_live
    tt._serve(rs, tmp_path)
    context, page = tt._context(browser, size, "dark")
    page.goto(base_url + "/task?cid=dead0000", wait_until="networkidle", timeout=20000)
    page.wait_for_selector("#err:not([hidden])", timeout=6000)
    text = page.inner_text("#err")
    assert "dead0000" in text and "немає" in text and re.search(r"[а-яіїє]", text)
    assert "400" not in text and "404" not in text and "/api/" not in text, text
    assert page.locator("#err a").count() == 1
    page.goto(base_url + "/task?cid=not-a-room!", wait_until="networkidle", timeout=20000)
    page.wait_for_selector("#err:not([hidden])", timeout=6000)
    assert "не схоже на номер кімнати" in page.inner_text("#err")
    context.close()


# ------------------------------------------------------------------ /providers

def _providers_state(tmp_path):
    (tmp_path / "mirror" / "providers-state.json").write_text(json.dumps({"written": int(time.time()), "providers": {
        "cloudflare": {"state": "failing", "key_present": True, "in_catalogue": 3, "calls": 0, "failed": 0,
                       "last_error": "HTTP 403 - not available on this plan"},
        "cohere": {"state": "failing", "key_present": True, "in_catalogue": 35, "calls": 0, "failed": 0,
                   "last_error": "HTTP 429 - You are using a Trial key, which is limited to 1000 API calls / month."},
        "groq": {"state": "failing", "key_present": True, "in_catalogue": 6, "calls": 0, "failed": 0, "last_error": "HTTP 503"},
        "mistral": {"state": "working", "key_present": True, "in_catalogue": 4}}}))


def test_a_refused_plan_is_said_plainly_and_a_probe_with_no_calls_is_not_the_rig_giving_up(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    prov._serve(rs, tmp_path)
    _providers_state(tmp_path)
    context, page = prov._ctx(browser, 1440, 900)
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    cloudflare = page.locator(".prov[data-id='cloudflare']")
    assert "gaveup" in cloudflare.locator(".st.chip").get_attribute("class")
    assert "недоступно на його плані" in cloudflare.locator(".why").inner_text(), "the plan refusal, plainly"
    cohere = page.locator(".prov[data-id='cohere']")
    assert "waiting" in cohere.locator(".st.chip").get_attribute("class") and "Trial key" in cohere.locator(".why").inner_text()
    groq = page.locator(".prov[data-id='groq']")
    assert "waiting" in groq.locator(".st.chip").get_attribute("class"), "a 503 from a probe, with no call behind it"
    assert "лише проба" in groq.locator(".why").inner_text() and "HTTP 503" in groq.locator(".why").inner_text()
    assert page.locator(".group[data-g=needs] .prov[data-id=groq]").count() == 0, "a probe does not ask the owner for anything"
    context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_providers_fit_the_set_width_text_and_tap_size_with_the_new_reasons(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    prov._serve(rs, tmp_path)
    _providers_state(tmp_path)
    width, height, mobile = SIZES[size]
    context, page = tt._context(browser, size, scheme)
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    if SHOTS and scheme == "dark" and size == "p390":
        tt._shot(page, "providers_p390_dark", full=True)           # as the owner sees it, before the measure opens every fold
    page.evaluate("() => document.querySelectorAll('details').forEach(d => d.open = true)")
    measured = page.evaluate(tt.MEASURE)
    scroll = page.evaluate("document.documentElement.scrollWidth")
    context.close()
    assert scroll - width <= 0, "page is %dpx wide at a set width of %d" % (scroll, width)
    assert not measured["small"], "text under 11 px: %s" % measured["small"]
    if mobile:
        assert measured["taps"]["lt44"] == 0, "controls under 44 px: %s" % measured["taps"]["list"][:6]
