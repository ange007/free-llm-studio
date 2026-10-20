"""Tier 3: the Зараз page, the panel's first page, rendered by a real browser against the real review-server.

Measured the way docs/research/panel-redesign-2026-10-04/shots-v4/harness/check3.py measures the mocks: the page is
no wider than the SET width (390 / 360 - a phone's `innerWidth` stretches to fit its content, so it cannot be the
yardstick), as loaded and with every fold open; no text is under WCAG AA contrast; no text under 11 px; on a phone
no control under 44 px. Desk 1440, phone 390 and 360, in light and dark. The theme follows the system and the
toggle overrides it; the sticky bar is on a phone only.

The fixtures: a scratch mirror (usage.json for the routes, quota files), a scratch rig-autodispatch state
directory (`last.json`), and rooms on the stub canvas. `PANEL_SHOTS=<dir>` also saves screenshots.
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
OPEN_ALL = "() => { document.querySelectorAll('details').forEach(d => d.open = true); }"
SIZES = {"desk": (1440, 900, False), "p390": (390, 844, True), "p360": (360, 780, True)}
ROUTE = "nvidia_nim/nvidia/nemotron-3-super-120b-a12b"


def iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _room(cid, status, tags, ago, queue="reasoning"):
    now = time.time()
    conftest.add_conversation(cid, status, tags=tags, created_at=iso(now - 3 * 3600), updated_at=iso(now - ago))
    conftest.tier2._StubCanvasHandler.conversations[-1]["agent"] = {"llm": {"model": "litellm_proxy/" + queue}}


def _serve(rs, tmp_path):
    now = time.time()
    mirror, state = tmp_path / "mirror", tmp_path / "autodispatch"
    mirror.mkdir()
    state.mkdir()
    rs.MIRROR, rs.AUTODISPATCH_STATE = str(mirror), str(state)
    rs.STATE_DIR = str(tmp_path / "panel-state")
    (mirror / "usage.json").write_text(json.dumps({
        "version": 2, "written": int(now), "models": [], "totals": {}, "limits": {}, "allowances": [],
        "hour": {"rows": [{"alias": "reasoning", "calls": 120, "served": ROUTE},
                          {"alias": "code", "calls": 40, "served": "openrouter/openrouter/free"}]}, "day": {"rows": []}}))
    (mirror / "quota-state.json").write_text(json.dumps({"baskets": {
        "openrouter": {"windows": [
            {"kind": "free band", "unit": "requests", "left": 263, "limit": 1000, "reset": now + 23 * 3600},
            {"kind": "credit", "unit": "usd", "left": -0.2, "floor_usd": 1.0, "hold": False}]},
        "cloudflare": {"windows": [{"kind": "day", "unit": "neurons", "left": 8891.4, "limit": 10000, "percent": 11.09, "reset": now + 23 * 3600}]},
        "github_copilot": {"windows": [{"kind": "monthly", "unit": "requests", "left": 200, "limit": 200, "percent": 0.0, "reset": now + 5 * 86400}]},
        # a spent subscription: the monthly window binds it, the rolling and the weekly one are not a reserve
        "opencode-go": {"windows": [
            {"kind": "rolling", "unit": "percent", "percent": 0.0, "reset": now + 3 * 3600},
            {"kind": "weekly", "unit": "percent", "percent": 0.0, "reset": now + 3 * 86400},
            {"kind": "monthly", "unit": "percent", "percent": 100.0, "reset": now + 5 * 86400, "status": "rate-limited"}]},
        # a subscription paused for the day's share of its month (27 % of the month used): paused, NOT spent; and one inside its share
        "zpaced": {"windows": [{"kind": "monthly", "unit": "percent", "percent": 27.0, "reset": now + 24 * 86400, "day_used": 3.0, "day_budget": 3.0,
                                "hold": True, "hold_until": int(now) + 5 * 3600, "hold_kind": "pace", "hold_why": "today's pace: 3 of 3 percent used"}]},
        "zwithin": {"windows": [{"kind": "monthly", "unit": "percent", "percent": 10.0, "reset": now + 24 * 86400, "day_used": 1.0, "day_budget": 3.0}]}}}))
    # the gateway's own verdicts: a subscription spent until its reset, and a provider held out with NO window of its own (a 402)
    (mirror / "providers-state.json").write_text(json.dumps({"providers": {
        "opencode": {"basket": "opencode-go", "quota": {"spent": True, "spent_until": now + 5 * 86400, "spent_why": "monthly: the provider says rate-limited (opencode-go)"}},
        "zpaced": {"basket": "zpaced", "quota": {"spent": True, "spent_until": int(now) + 5 * 3600, "spent_kind": "paced",
                                                 "spent_why": "today's pace: 3 of 3 percent used (zpaced)"}},
        "mistral": {"basket": "mistral", "quota": {"spent": True, "spent_until": now + 25 * 86400,
                                                   "spent_why": "HTTP 402, an allowance spent (the monthly allowance renews on the 1st (UTC))", "windows": []}}}}))
    (mirror / "units-gateway.txt").write_text("litellm-snapshot.service\nmodel-repair.service\n")
    # one lane that is short of fallbacks (three of its four links through one provider, with a long name): the row that
    # once did not wrap and pushed the page, and the fixed bottom bar with it, past the phone's edge
    (mirror / "config.yaml").write_text(
        "model_list:\n- model_name: reasoning\n  litellm_params:\n    model: a-very-long-provider-name-that-cannot-break/x\n"
        "router_settings:\n  fallbacks:\n  - reasoning:\n    - a-very-long-provider-name-that-cannot-break/y\n"
        "    - a-very-long-provider-name-that-cannot-break/z\n    - openrouter/c\n")
    (state / "last.json").write_text(json.dumps({
        "at": now - 60, "decision": "refused", "code": "lanes_full", "active": 3, "max_active": 2,
        "why": "every lane this may use is taken (3 of 2)",
        "pool": {"open": 40, "projects": 7, "eligible": 2, "held": 31, "audit": 7, "other": 5},
        "eligible": [{"project": "pie-js", "task": "pie-js-24-s18"}, {"project": "vicus", "task": "vicus-prod-47-s2"}],
        "held": [{"project": "pie-js", "why": "room(s) 4fa9bb5f, 9a484c74 working there (limit 2)", "category": "held", "count": 25, "tasks": [], "code": "project_busy"},
                 {"project": "kontrl", "why": "room cef83df6 there ended in error and nothing has resolved it yet", "category": "held", "count": 3, "tasks": [], "code": "project_error"},
                 {"project": "free-llm", "why": "this rig's own repository - a room here rewrites the rig, which a person starts", "category": "other", "count": 3, "tasks": [], "code": "own_repo"},
                 {"project": "vicus", "why": "the bridge's look at its tree is not recorded for room c0c54265", "category": "audit", "count": 7, "tasks": [], "code": "audit_unknown"}]}))
    _room("a1a1a1a1-0000-0000-0000-000000000001", "running", {"task": "pie-js-24-s15-s1", "project": "pie-js"}, 8)
    _room("b2b2b2b2-0000-0000-0000-000000000002", "running", {"task": "poster-gen-01", "project": "poster-gen"}, 11 * 60, "code")
    _room("c3c3c3c3-0000-0000-0000-000000000003", "waiting_for_confirmation",
          {"task": "pf-03-auth-billing-and-an-exceptionally-long-task-name-that-must-wrap", "project": "pf"}, 120)
    _room("d4d4d4d4-0000-0000-0000-000000000004", "running", {"reviewof": "a1a1a1a1", "task": "review"}, 38 * 60)
    _room("e5e5e5e5-0000-0000-0000-000000000005", "running", {"reviewof": "b2b2b2b2", "task": "review"}, 30)
    _room("f6f6f6f6-0000-0000-0000-000000000006", "paused", {"task": "pie-js-24-s18", "project": "pie-js"}, 600)


def _context(browser, size, scheme):
    width, height, mobile = SIZES[size]
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1,
                                  is_mobile=mobile, has_touch=mobile, color_scheme=scheme)
    return context, context.new_page()


def _open(page, base_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/", wait_until="networkidle", timeout=20000)
    page.wait_for_selector(".pcard.room", timeout=10000)
    return errors


def _shot(page, name, full=False):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=full)


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_now_has_no_sideways_scroll_no_low_contrast_and_big_enough_controls(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    width, _height, mobile = SIZES[size]
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    assert page.evaluate("document.documentElement.dataset.theme") == scheme, "the theme follows the system"
    measured = page.evaluate(MEASURE)
    scroll = [page.evaluate("document.documentElement.scrollWidth")]
    page.evaluate(OPEN_ALL)
    page.wait_for_timeout(150)
    after = page.evaluate(MEASURE)
    scroll.append(page.evaluate("document.documentElement.scrollWidth"))
    # shots last: a full-page capture resizes the emulated viewport and would disturb a measurement
    if SHOTS and (scheme == "dark" or size == "desk"):
        page.reload(wait_until="networkidle")        # a fresh page: nothing opened by the measurement above
        page.wait_for_selector(".pcard.room")
        _shot(page, "now_%s_%s" % (size, scheme), full=mobile)
    context.close()
    assert not errors, errors
    assert max(scroll) - width <= 0, "page is %dpx wide at a set width of %d" % (max(scroll), width)
    low = list(dict.fromkeys(measured["low"] + after["low"]))
    assert not low, "text under WCAG AA: %s" % low[:5]
    assert not measured["small"] and not after["small"], "text under 11px: %s" % measured["small"]
    if mobile:
        assert after["taps"]["lt44"] == 0, "controls under 44px: %s" % after["taps"]["list"][:6]


def test_now_shows_the_rooms_by_state_and_hides_healthy_rig_owned_ones(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    cards = page.locator(".pcard.room")
    states = [cards.nth(i).get_attribute("class") for i in range(cards.count())]
    # asks the owner, stuck (the 38-minute reviewer is rig-owned but stuck, so shown), quiet, paused, alive
    # live rooms first (asks the owner, stuck, quiet, alive), then the paused one in its own folded line
    assert [next(s for s in c.split() if s in ("needs", "gaveup", "waiting", "paused", "working")) for c in states] == [
        "needs", "gaveup", "waiting", "working", "paused"]
    assert page.locator("#rooms .pcard.room").count() == 4 and page.locator("#other .pcard.room").count() == 1
    assert "ще 1: пауза 1" in page.inner_text("#other summary")
    assert page.locator("#h-rooms").inner_text().startswith("Кімнати") and "4 живі" in page.inner_text("#h-rooms")
    assert "Працюють:" in page.inner_text("#weather") and page.locator("[data-badge=live]:visible").first.inner_text() == "4"
    first = cards.nth(0)
    assert "чекає тебе" in first.inner_text() and first.locator("a.btn.ok").count() == 1
    alive = cards.nth(3)
    assert ROUTE in alive.inner_text() and "reasoning" in alive.inner_text(), "the full route is on the card"
    assert alive.locator(".ring").count() == 0 and "/300" not in alive.inner_text(), "no step count of this run: no ring, no false /300"
    note = page.inner_text("#roomnote")
    assert "2 хв" in note and "15 хв" in note and "службові" in note.lower()
    toggle = page.locator("#showall")
    assert toggle.get_attribute("aria-pressed") == "false"
    toggle.click()
    assert page.locator(".pcard.room").count() == 6, "show all: the healthy reviewer joins"
    assert page.locator("#showall").get_attribute("aria-pressed") == "true"
    context.close()


def test_now_says_why_nothing_moves_and_splits_the_queue_into_ready_and_held(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    why = page.inner_text("#why")
    assert "Нові кімнати не відкриваються" in why and "3 з 2" in why
    assert "не відкриваються" in page.inner_text("#weather")
    queue = page.inner_text("#queue")
    assert "Готові" in queue and "pie-js-24-s18" in queue and "Тримаються" in queue and "×25" in queue
    assert page.locator("#queue a[href='/inbox']").count() == 1, "an audit group points at the owner's list"
    quotas = page.inner_text("#quotas")
    assert "лишилось 263 з 1" in quotas and "скидання о" in quotas, "what is left and when it comes back"
    assert "−$0.20" in quotas and "last-chance" in quotas
    assert "litellm-snapshot.service" in quotas, "the gateway's failed units"
    context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", ["desk", "p390", "p360"])
def test_the_quota_block_shows_real_units_leads_with_the_binding_window_and_lists_every_spent_provider(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    width = SIZES[size][0]
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    page.wait_for_selector("#quotas .qprov")
    block = lambda name: page.locator("#quotas .qprov[data-qprov='%s']" % name)           # noqa: E731
    text = lambda loc: re.sub(r"\s+", " ", loc.inner_text()).strip()                      # noqa: E731
    # real units: neurons are neurons and requests are requests, not a share of 100
    neurons = text(block("cloudflare"))
    assert "8 891" in neurons and "нейронів" in neurons and "88,91" not in neurons, neurons
    requests = text(block("github_copilot"))
    assert "лишилось 200 з 200 запитів" in requests, requests
    # a negative balance says so
    assert "баланс вичерпано (−$0.20)" in text(block("openrouter"))
    # a spent subscription: when it comes back first, then the window that binds it, its other windows dimmed and not green
    sub = block("opencode-go")
    assert "вичерпано до" in text(sub.locator("[data-spent]")) and "rate-limited" in text(sub.locator("[data-spent]"))
    kinds = sub.locator(".gauge[data-window]")
    assert [kinds.nth(i).get_attribute("data-window") for i in range(kinds.count())][0] == "monthly", "the binding window leads"
    assert sub.locator(".gauge.binding").count() == 1 and sub.locator(".gauge.dim").count() == 3, "the binding line (dim too) and the two others"
    assert sub.locator(".meter:not(.dim):not(.out)").count() == 0, "never a green reserve under a spent provider"
    assert "%" in text(sub.locator(".gauge.dim:not(.binding)").first), "a percent-only window says %"
    # a provider held out with no window of its own is listed, with its reason and its return time, and the spent ones come first
    held = block("mistral")
    assert "потрібна оплата" in text(held.locator("[data-spent]")) and "402" in text(held) and held.locator(".gauge[data-window]").count() == 0
    order = page.eval_on_selector_all("#quotas .qprov", "els => els.map(e => e.dataset.qprov)")
    assert order[:2] == ["mistral", "opencode-go"], order
    # a pause for the day's share is not "spent": the day's figures, the pause, and the month beside it - never "вичерпано"
    paced = text(block("zpaced"))
    assert "денна частка використана: 3% з 3% — пауза до" in paced and "місяць: 27%" in paced and "скидання через" in paced, paced
    assert "вичерпано" not in paced and block("zpaced").locator("[data-paced]").count() == 1
    assert "сьогодні 1% з 3%" in text(block("zwithin")), "the day's share is shown while it is not used up too"
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    _shot(page, "now_quotas_%s_%s" % (size, scheme), full=size != "desk")
    context.close()
    assert not errors, errors


def test_the_theme_follows_the_system_and_the_toggle_pins_flips_and_returns(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    theme = lambda: page.evaluate("[document.documentElement.dataset.theme, document.documentElement.dataset.themePref]")
    assert theme() == ["dark", "system"]
    page.click("#theme")
    assert theme() == ["dark", "dark"], "the first tap pins the look already shown: a dark room never flashes light"
    page.click("#theme")
    assert theme() == ["light", "light"]
    page.click("#theme")
    assert theme() == ["dark", "system"], "the third tap gives the choice back to the system"
    context.close()


def test_the_sticky_bar_is_on_a_phone_only_and_stays_under_the_thumb(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "p390", "dark")
    _open(page, base_url)
    bar = page.locator("#tabbar")
    assert bar.is_visible()
    labels = bar.locator(":scope > a, :scope > details > summary").all_inner_texts()
    assert len(labels) == 4 and all(word in label for word, label in zip(
        ("Зараз", "Потребує мене", "Проєкти", "ще"), labels)), labels
    page.evaluate("window.scrollTo(0, 5000)")
    fixed = page.evaluate("() => { const r = document.querySelector('#tabbar').getBoundingClientRect(); "
                          "return getComputedStyle(document.querySelector('#tabbar')).position === 'fixed' && "
                          "Math.round(r.bottom) === innerHeight; }")
    assert fixed
    assert page.locator("#tabbar a[aria-current=page]").inner_text().strip().startswith("◉")
    page.locator("#tabbar summary").tap()
    assert page.locator("#tabbar .sheet a[href='/dash']").is_visible()
    context.close()
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    assert not page.locator("#tabbar").is_visible(), "the desk has the top bar instead"
    assert page.locator("#topbar a.on").inner_text().startswith("зараз")
    context.close()


def test_a_lane_with_two_independent_providers_is_not_warned_about(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    (tmp_path / "mirror" / "config.yaml").write_text(
        "model_list:\n- model_name: code\n  litellm_params:\n    model: nvidia_nim/x\n"
        "router_settings:\n  fallbacks:\n  - code:\n    - openrouter/y\n")
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    # the fixture's other gauges (a provider's paced day) may warn; a LANE gauge reads "lane <name>"
    assert page.locator("#quotas .gauge", has_text=re.compile(r"^lane ")).count() == 0 and "усі lane мають запас" in page.inner_text("#quotas")
    context.close()


@pytest.mark.parametrize("size", ["p390", "p360"])
def test_more_is_tapped_at_both_phone_widths_and_the_page_is_no_wider_than_the_screen(browser, review_server_live, size):
    """The bug: a lane line that did not wrap made the page wider than the screen, Chrome laid the fixed bar out at that
    width, and the fourth item, "ще", sat past the edge where a tap timed out."""
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    width = SIZES[size][0]
    context, page = _context(browser, size, "dark")
    _open(page, base_url)
    assert page.locator("#quotas .gauge .hl.warn").count() >= 1, "the fixture has the long lane line that overflowed"
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    summary = page.locator("#tabbar summary")
    box = summary.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width, "the bar's last item is on the screen: %s" % box
    summary.tap(timeout=5000)
    assert page.locator("#tabbar .sheet a[href='/dash']").is_visible()
    if SHOTS:
        page.keyboard.press("Escape")
    context.close()


def test_when_the_switch_is_off_the_weather_the_why_card_and_the_pill_say_it_once_in_ukrainian(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    now = time.time()
    (tmp_path / "autodispatch" / "last.json").write_text(json.dumps({
        "at": now - 60, "decision": "refused", "code": "switch_off", "why": "refusing: the switch is off. Nothing else was read.",
        "pool": {"open": 0, "eligible": 0}}))
    context, page = _context(browser, "desk", "dark")
    _open(page, base_url)
    assert "Автозапуск вимкнено" in page.inner_text("#weather") and "Rig працює" not in page.inner_text("#weather")
    assert "Автозапуск вимкнено" in page.inner_text("#why") and "Nothing else was read" not in page.inner_text("#why")
    assert "/etc/" not in page.inner_text("#why") and "rig-autodispatch.conf" not in page.inner_text("#why")
    assert page.locator("#why a[href='/settings#work']").count() == 1, "the switch is a link to the control, not a path to a file"
    assert "вимкнено" in page.inner_text("#health") and "відмовляє" not in page.inner_text("#health")
    queue = page.inner_text("#queue")
    assert "не рахується" in queue and "порожньо" not in queue
    context.close()


def test_a_stuck_rooms_task_is_a_link_in_the_headline_and_a_tap_target(browser, review_server_live):
    """Two reviewer rooms stuck for hours were only 'stuck 2' in a grey line, with nothing to tap."""
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "p390", "dark")
    _open(page, base_url)
    link = page.locator("#weather a[href^='/task?cid=d4d4d4d4']")
    assert link.count() == 1 and "застрягли" in page.inner_text("#weather")
    assert link.evaluate("e => Math.min(e.getBoundingClientRect().width, e.getBoundingClientRect().height)") >= 44
    context.close()


def test_the_queue_block_at_390_says_every_reason_in_ukrainian_and_folds_the_dispatchers_english(browser, review_server_live):
    """The filed task rig-panel-2026-10-04-queue-hold-reasons-in-ukrainian: no sentence of the queue's held group is written only in
    Latin script; the dispatcher's own sentence is one fold away, in its own language."""
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, "p390", "dark")
    _open(page, base_url)
    rows = page.locator("#queue .prow")
    assert rows.count() >= 5
    held = page.locator("#queue .prow:has(.says)")
    assert held.count() == 4, "each held group is one line and a fold"
    for i in range(held.count()):
        visible = held.nth(i).evaluate("""el => [...el.querySelector('span:last-child').childNodes]
            .filter(n => n.nodeType === 3).map(n => n.textContent).join(' ')""")
        assert re.search("[Ѐ-ӿ]{3,}", visible), "a held reason with no Ukrainian in it: %r" % visible
    assert "у проєкті зайнято місць: 2 при ліміті 2" in page.inner_text("#queue") and "working there" not in page.inner_text("#queue"), "the raw sentence is folded"
    page.locator("#queue .says summary").first.tap()
    assert "working there" in page.inner_text("#queue"), "and one tap shows what the dispatcher said"
    _shot(page, "now_p390_dark_queue", full=True)
    context.close()
