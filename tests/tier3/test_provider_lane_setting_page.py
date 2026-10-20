"""Tier 3: the provider card's lane setting, its recommendation, and the spent / held provider's lane line
(rig-panel-2026-10-06: the panel reads and writes `lanes:`; a spent provider's lanes say they wait for the reset).

Drawn at desk 1440 and phone 390 and 360, light and dark. The fixture is the four of tests/tier2/test_providers_truthful_api.py with
the policy rewritten to `lanes:`: the owner's own case on the gateway (a provider set `strong_last` on both classes BY HAND, with
`owner_set` for both), a class nobody set, a provider read from the old blocks, a spent subscription and a provider with two models
held after a 429. `PANEL_SHOTS=<dir>` saves screenshots.
"""
import importlib.util
import json
import os
import re
import time

import pytest
import yaml

_API_TEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tier2", "test_providers_truthful_api.py")
_spec = importlib.util.spec_from_file_location("rig_tests_tier2_lane_setting", _API_TEST)
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

SHOTS = os.environ.get("PANEL_SHOTS", "")
SIZES = {"desk1440": (1440, 900, False), "phone390": (390, 844, True), "phone360": (360, 740, True)}
FOUR = ["безкоштовні моделі", "платні моделі"]
CHOICES = ["усі лінії", "сильна разова лінія і остання надія", "лише остання надія", "вимкнено"]


def _context(browser, size, scheme):
    width, height, mobile = SIZES[size]
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1,
                                  is_mobile=mobile, has_touch=mobile, color_scheme=scheme)
    return context, context.new_page()


def _text(locator):
    return re.sub(r"\s+", " ", locator.inner_text()).strip()


def _serve(rs, tmp_path):
    api.serve_four(rs, tmp_path)
    mirror = tmp_path / "mirror"
    now = int(time.time())
    # the owner's case: set strong_last for BOTH classes by hand (owner_set both); copilot: the free class set by hand, the other automatic
    (mirror / "providers.yaml").write_text(yaml.safe_dump({
        "enabled": ["opencode-go", "github_copilot", "mistral"], "free_providers": ["github_copilot", "mistral", "sambanova"],
        "lanes": {"modelscope": {"free": "strong_last", "paid": "strong_last", "owner_set": {"free": True, "paid": True}},
                  "github_copilot": {"free": "strong_last", "paid": "off", "order": 1, "owner_set": {"free": True, "paid": False}},
                  "opencode-go": {"free": "all", "paid": "all"}},
        "paid": {"mistral": True}}))
    # the recommendation is the gateway's (`lane_policy.recommend_for`), published per provider in providers-state.json
    state = json.loads((mirror / "providers-state.json").read_text())
    state["providers"].setdefault("github_copilot", {})["recommended"] = {
        "free": "all", "paid": "off", "free_reason": {"code": "enough_allowance", "vars": {"n": 3, "best": 80.0, "per_day": None}},
        "paid_reason": {"code": "no_priced_models", "vars": {}}}
    (mirror / "providers-state.json").write_text(json.dumps(state))
    held = [{"model": "m1", "provider": "mistral", "until": now + 900, "why": "a 429 held it", "kind": "held"},
            {"model": "m2", "provider": "mistral", "until": now + 7200, "why": "a 429 held it", "kind": "held"}]
    (mirror / "usage.json").write_text(json.dumps({
        "version": 2, "written": now, "models": [], "totals": {}, "limits": {}, "hour": {"rows": []}, "day": {"rows": []},
        "allowances": [], "cooldowns": {"known": True, "holds": {"known": True, "aliases": {"fast": held}}}}))
    rs._CACHE.pop("dash_providers", None)


def _open(page, base_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=20000)
    page.evaluate("document.querySelectorAll('.group,.prov,.sec').forEach(el => el.classList.add('open'))")
    return errors


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", list(SIZES))
def test_the_card_shows_two_rows_with_four_choices_who_chose_and_the_recommendation(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    width, height, mobile = SIZES[size]
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)

    # the owner's own setting on the gateway: both classes strong_last, set by a person - the card shows it as theirs
    ms = page.locator(".prov[data-id='modelscope']")
    assert [_text(l) for l in ms.locator(".lane label").all()] == FOUR
    assert ms.locator("select[data-lane=free]").input_value() == "strong_last" and ms.locator("select[data-lane=paid]").input_value() == "strong_last"
    assert ms.locator("[data-laneowner=own]").count() == 2 and ms.locator("[data-laneowner=auto]").count() == 0
    assert [_text(o) for o in ms.locator("select[data-lane=free] option").all()] == CHOICES
    assert ms.locator("[data-laneord]").is_visible(), "the place box is shown while a class is in the strong lane"

    # a class the owner set is shown beside the recommendation, which is only a tap away and never applied on its own
    cp = page.locator(".prov[data-id='github_copilot']")
    assert cp.locator("[data-laneowner=own]").count() == 1 and cp.locator("[data-laneowner=auto]").count() == 1
    assert cp.locator("select[data-lane=free]").input_value() == "strong_last"
    assert "рекомендовано" in _text(cp.locator("[data-lanerec=free]")), "the recommendation is on the card"
    assert cp.locator("button[data-do^='lane-apply:free:']").count() == 1 and cp.locator("input[data-laneorder]").input_value() == "1"

    # the three old switch rows are gone
    for old in ("input[data-paid]", "input[data-lc]", "input[data-lead]"):
        assert page.locator(old).count() == 0, old

    # a provider the policy does not name in `lanes:` is read from the old blocks, as automatic
    mi = page.locator(".prov[data-id='mistral']")
    assert mi.locator("select[data-lane=paid]").input_value() == "all" and mi.locator("[data-laneowner=own]").count() == 0

    if mobile:
        small = page.evaluate("() => [...document.querySelectorAll('.prov .lane select, .prov .lane .btn, .prov .lane-ord input')]"
                              ".filter(e => e.offsetParent !== null).map(e => Math.round(e.getBoundingClientRect().height)).filter(h => h < 44)")
        assert small == [], "controls under 44 px: %s" % small
    assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth"), "the page scrolls sideways"
    assert page.evaluate("() => [...document.querySelectorAll('.prov .lane')].every(e => e.scrollWidth <= e.clientWidth + 1)")
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        ms.scroll_into_view_if_needed()
        page.screenshot(path=os.path.join(SHOTS, "providers-lanes-%s-%s.png" % (size, scheme)), full_page=False)
    assert errors == []
    context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", list(SIZES))
def test_a_spent_providers_lanes_wait_for_the_reset_and_held_models_are_counted(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    sub = page.locator(".prov[data-id='opencode']")
    label = _text(sub.locator("[data-lanes] b"))
    assert label.startswith("лейни (чекають скидання до ") and api.PERIOD_TEXT[:5] in label, label
    plain = page.locator(".prov[data-id='github_copilot']")
    assert _text(plain.locator("[data-lanes] b")) == "лейни:", "a provider that is not spent says plain lanes"
    # some models held after a 429: how many, and the earliest and the latest release; the provider is not called spent
    held = page.locator(".prov[data-id='mistral'] [data-held]")
    text = _text(held)
    assert held.count() == 1 and "утримується" in text and "моделей: 2" in text and "найраніше" in text and "найпізніше" in text, text
    assert "квоту вичерпано" not in _text(page.locator(".prov[data-id='mistral'] .why"))
    if size != "desk1440":
        assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    assert errors == []
    context.close()


def test_the_recommendation_tap_sends_the_value_and_is_not_the_owners_choice(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    sent = []

    def provider(route):
        sent.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "via": "relay"}))

    context, page = _context(browser, "desk1440", "light")
    page.route("**/api/dash/provider", provider)
    _open(page, base_url)
    button = page.locator(".prov[data-id='github_copilot'] button[data-do^='lane-apply:free:']")
    value = button.get_attribute("data-do").split(":")[2]
    button.click()
    for _ in range(50):
        if sent:
            break
        page.wait_for_timeout(100)
    assert sent and sent[0]["lanes"] == {"free": value} and sent[0]["lanes_owner"] is False and sent[0]["provider"] == "github_copilot"
    assert not {"paid", "last_chance", "lead"} & set(sent[0])
    context.close()
