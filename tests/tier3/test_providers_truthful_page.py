"""Tier 3: every /providers card states the truth in Ukrainian - added or not, the lanes the plan really gave it, why it has
none, and the quota the provider itself reports.

The four fixtures of tests/tier2/test_providers_truthful_api.py (an OpenCode-like subscription at 100 % rate-limited with its
period end on 11 Oct, a scarce Copilot-like provider in lead and last chance, a provider with a key and models in no lane, a
provider truly not added), drawn at desk 1440 and phone 390 and 360, light and dark. `PANEL_SHOTS=<dir>` saves screenshots.
"""
import importlib.util
import os
import re

import pytest

_API_TEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tier2",
                         "test_providers_truthful_api.py")
_spec = importlib.util.spec_from_file_location("rig_tests_tier2_providers_truthful", _API_TEST)
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

SHOTS = os.environ.get("PANEL_SHOTS", "")
SIZES = {"desk1440": (1440, 900, False), "phone390": (390, 844, True), "phone360": (360, 740, True)}


def _context(browser, size, scheme):
    width, height, mobile = SIZES[size]
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1,
                                  is_mobile=mobile, has_touch=mobile, color_scheme=scheme)
    return context, context.new_page()


def _text(locator):
    """Inner text with every kind of space folded to one: the number format uses narrow no-break spaces."""
    return re.sub(r"\s+", " ", locator.inner_text()).strip()


def _open(page, base_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=20000)
    page.evaluate("document.querySelectorAll('.group,.prov,.sec').forEach(el => el.classList.add('open'))")
    return errors


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", list(SIZES))
def test_each_card_says_whether_it_is_added_its_lanes_why_not_and_its_quota(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_four(rs, tmp_path)
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)

    sub = page.locator(".prov[data-id='opencode']")
    head = _text(sub.locator(".head"))
    assert "не додано" not in head
    assert "додано, вимкнено" not in head, "paid switch on: not off by choice"
    assert "у жодному лейні" in _text(sub.locator("[data-lanes]"))
    assert "виключено до скидання" in _text(sub.locator("[data-excluded]"))
    lines = " | ".join(_text(l) for l in sub.locator("[data-qline]").all())
    assert "місяць: 100 % використано, скидання " + api.PERIOD_TEXT + ", статус: rate-limited" in lines
    assert re.search(r"день: 8 ?741 з 10 ?000 нейронів лишилось, скидання \d\d:\d\d UTC.*оцінка", lines), lines
    assert "підписка оплачена до " + api.PERIOD_TEXT in lines
    assert "квота вичерпана до " + api.PERIOD_TEXT in lines

    scarce = page.locator(".prov[data-id='github_copilot']")
    assert scarce.locator("select[data-lane=free]").input_value() == "strong_last", "marked lead and last chance: the strong lane and the queue"
    assert scarce.locator("[data-laneowner=auto]").count() >= 1, "nobody set it by hand: automatic"
    assert "lead 2, last-chance 1" in _text(scarce.locator("[data-lanes]"))
    assert scarce.locator("[data-excluded]").count() == 0
    assert "не додано" not in _text(scarce.locator(".head"))
    assert "14 з 50 запитів лишилось" in " | ".join(_text(l) for l in scarce.locator("[data-qline]").all())
    # a spent provider keeps its lanes as fallbacks: the line says they wait for the reset, with the date the chip uses
    assert "чекають скидання до" in _text(sub.locator("[data-lanes] b")), _text(sub.locator("[data-lanes]"))
    assert "чекають скидання" not in _text(scarce.locator("[data-lanes] b")), "a provider that is not spent says plain lanes"

    idle = page.locator(".prov[data-id='mistral']")
    assert "не додано" not in _text(idle.locator(".head"))
    assert "ключ є, у лейнах немає" in _text(idle.locator("[data-lanes]"))
    assert "немає придатної моделі (4: контекст замалий)" in _text(idle.locator("[data-excluded]"))

    gone = page.locator(".prov[data-id='sambanova']")
    assert "не додано" in _text(gone.locator(".head"))
    assert gone.locator("[data-lanes]").count() == 0 and gone.locator("[data-qline]").count() == 0
    # "не додано" is the chip of the truly not-added only
    said = [c.get_attribute("data-id") for c in page.locator(".prov").all()
            if "не додано" in _text(c.locator(".head .st.chip"))]
    keyed = {"opencode", "github_copilot", "mistral"}
    assert not keyed & set(said), said

    if size != "desk1440":
        assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, "providers-truthful-%s-%s.png" % (size, scheme)), full_page=False)
    assert errors == []
    context.close()


def test_without_the_plan_file_the_card_says_the_plan_has_not_published_its_lanes(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_four(rs, tmp_path, plan=False)
    context, page = _context(browser, "phone390", "dark")
    _open(page, base_url)
    for provider in ("opencode", "github_copilot", "mistral"):
        assert "план ще не опублікував лейни" in _text(page.locator(".prov[data-id='%s'] [data-lanes]" % provider))
    assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    context.close()


def test_an_old_plan_file_is_called_stale(browser, review_server_live):
    import time
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_four(rs, tmp_path, written=int(time.time()) - 7 * 3600)
    context, page = _context(browser, "desk1440", "light")
    _open(page, base_url)
    assert "застаріли" in _text(page.locator(".prov[data-id='github_copilot'] [data-lanes]"))
    context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", list(SIZES))
def test_providers_out_of_allowance_sit_in_one_group_that_asks_nothing_of_the_owner(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_three_spent(rs, tmp_path)
    context, page = _context(browser, size, scheme)
    errors = _open(page, base_url)
    spent = page.locator(".group[data-g='spent']")
    assert spent.is_visible() and "Квоту вичерпано" in _text(spent.locator("h2, .gh, summary").first)
    for provider in ("opencode", "mistral", "cohere"):
        card = spent.locator(".prov[data-id='%s']" % provider)
        assert card.count() == 1, provider
        assert page.locator(".group[data-g='needs'] .prov[data-id='%s']" % provider).count() == 0, "%s asks nothing of the owner" % provider
        said = _text(card.locator(".head"))
        assert "квоту вичерпано до " in said and "повернеться сама" in said and "не працює" not in said and "потребує тебе" not in said, said
    assert page.locator(".group[data-g='needs'] .prov[data-id='groq']").count() == 1, "a refused key stays the owner's"
    assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    assert errors == []
    context.close()


@pytest.mark.parametrize("size", ["desk1440", "phone390"])
def test_a_provider_paused_for_the_days_share_says_so_and_never_says_spent(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_paced(rs, tmp_path)
    context, page = _context(browser, size, "light")
    errors = _open(page, base_url)
    card = page.locator(".prov[data-id='opencode']")
    said = _text(card.locator(".head"))
    assert "денна частка використана: 3% з 3% — пауза до " in said and "місяць: 27%" in said and "скидання через" in said, said
    assert "вичерпано" not in said and "вичерпана" not in said
    assert page.locator(".group[data-g='spent'] .prov[data-id='opencode']").count() == 0, "it is not in the spent group"
    lines = " | ".join(_text(l) for l in card.locator("[data-qline]").all())
    assert "денна частка використана — пауза до" in lines and "сьогодні 3% з 3%" in lines and "квота вичерпана" not in lines, lines
    if size != "desk1440":
        assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    assert errors == []
    context.close()
