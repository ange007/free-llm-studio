"""Tier 3: the models fold of a `/providers` card, in a real browser.

The fixtures of tests/tier2/test_provider_models_api.py (an invented provider `acme` with 250 models: priced, free, unknown-price,
inherited-tools, refused-tools, limit-0, two of them in a lane), drawn at desk 1440 and phone 390 and 360, light and dark.
`PANEL_SHOTS=<dir>` saves screenshots. What it holds the page to: the fold is collapsed by default and nothing is fetched until it is
opened; opening draws one chunk of rows, never 250; the three filters work; a tap opens a row's categories and learned limits; and at
every size nothing scrolls sideways, every target is 44 px tall and no text is under 11 px.
"""
import importlib.util
import json
import os
import re

import pytest

_API_TEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tier2", "test_provider_models_api.py")
_spec = importlib.util.spec_from_file_location("rig_tests_tier2_provider_models", _API_TEST)
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

SHOTS = os.environ.get("PANEL_SHOTS", "")
SIZES = {"desk1440": (1440, 900, False), "phone390": (390, 844, True), "phone360": (360, 740, True)}
CHUNK = 30


def _context(browser, size, scheme):
    width, height, mobile = SIZES[size]
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1,
                                  is_mobile=mobile, has_touch=mobile, color_scheme=scheme)
    return context, context.new_page()


def _text(locator):
    return re.sub(r"\s+", " ", locator.inner_text()).strip()


def _page(browser, base_url, size, scheme):
    context, page = _context(browser, size, scheme)
    errors, fetched = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: fetched.append(request.url) if "provider-models" in request.url else None)
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=20000)
    page.evaluate("document.querySelectorAll('.group,.prov').forEach(el => el.classList.add('open'))")
    return context, page, errors, fetched


def _row(fold, index):
    return fold.locator(".mrow[data-i='%d']" % index)


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", list(SIZES))
def test_the_fold_is_collapsed_lazy_filterable_and_fits_every_screen(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path, extra=244)
    context, page, errors, fetched = _page(browser, base_url, size, scheme)
    fold = page.locator(".prov[data-id='acme'] details[data-models]")
    assert page.locator(".prov[data-id='idle'] details[data-models]").count() == 0, "a card with no catalogue models has no fold"

    # collapsed by default, counted, and nothing fetched or drawn yet
    assert fold.evaluate("el => el.open") is False
    assert re.search(r"моделі \(250\)", _text(fold.locator("summary")))
    assert fetched == [] and fold.locator(".mrow").count() == 0

    # opening fetches once and draws ONE chunk, far below the 250 models
    fold.locator("summary").click()
    fold.locator(".mrow").first.wait_for()
    assert len(fetched) == 1
    assert fold.locator(".mrow").count() == CHUNK < 250

    # one row per model, best quality first, with what the rig knows
    names = [n.strip() for n in fold.locator(".mname").all_inner_texts()[:6]]
    assert names == [m["id"] for m in api.HAND]
    priced, free, unknown = (_text(_row(fold, i)) for i in (0, 1, 2))
    assert "80" in priced and "контекст 128" in priced and "інструменти ✓" in priced and "за 1M токенів" in priced
    assert "лейни: code" in priced and re.search(r"24 год: 10 викл\., провалів 2, p90 \d+", priced), priced
    assert "безкоштовна" in free and "інструменти ✓" in free and "лейни: plan" in free
    assert "ціна невідома" in unknown and "у жодному лейні: план обрав інші моделі" in unknown
    assert "інструменти ~ від elsewhere" in _text(_row(fold, 3))
    assert "інструменти ✗" in _text(_row(fold, 4)) and "не викликає інструменти" in _text(_row(fold, 4))
    assert "недоступна на цьому тарифі" in _text(_row(fold, 5))

    # a tap opens a row: categories, and the learned limits with where they came from
    assert not _row(fold, 0).locator(".mmore").is_visible()
    _row(fold, 0).locator(".mh").click()
    more = _text(_row(fold, 0).locator(".mmore"))
    assert "agentic 82" in more and "coding 60,5~" in more and "оцінка: arena" in more, more
    _row(fold, 5).locator(".mh").click()
    more = _text(_row(fold, 5).locator(".mmore"))
    assert "запитів / день: 0" in more and "з відповіді 429 провайдера" in more, more

    # nothing sideways, 44 px targets, no text under 11 px
    assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    over = page.evaluate("""el => Array.from(el.querySelectorAll('*')).filter(n => n.getBoundingClientRect().right > window.innerWidth + 1)
                            .map(n => n.className).slice(0, 5)""", fold.element_handle())
    assert over == []
    small = fold.evaluate("""el => Array.from(el.querySelectorAll('summary,.mh,.mtools .btn,.mshow'))
                             .filter(n => n.offsetParent !== null && n.getBoundingClientRect().height < 43.5).map(n => n.className)""")
    assert small == []
    tiny = fold.evaluate("""el => Array.from(el.querySelectorAll('*')).filter(n => n.offsetParent !== null &&
                            parseFloat(getComputedStyle(n).fontSize) < 11).map(n => n.className)""")
    assert tiny == []

    # the filters
    fold.locator("[data-mf='lane']").click()
    assert fold.locator(".mrow").count() == 2 and "у лейні (2)" in _text(fold.locator("[data-mf='lane']"))
    assert fold.locator("[data-mf='lane']").get_attribute("aria-pressed") == "true"
    fold.locator("[data-mf='usable']").click()
    assert fold.locator(".mrow").count() == CHUNK and "доступні (249)" in _text(fold.locator("[data-mf='usable']"))
    assert "недоступна на цьому тарифі" not in _text(fold.locator(".mlist")), "a model the plan does not give is not 'usable'"
    fold.locator("[data-mf='all']").click()
    assert fold.locator(".mrow").count() == CHUNK

    # the rest on demand, a chunk at a time
    assert "ще 220" in _text(fold.locator(".mshow"))
    fold.locator(".mshow").click()
    assert fold.locator(".mrow").count() == 2 * CHUNK

    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        fold.scroll_into_view_if_needed()
        page.screenshot(path=os.path.join(SHOTS, "provider-models-%s-%s.png" % (size, scheme)), full_page=False)
    assert errors == []
    context.close()


def test_closing_and_reopening_the_fold_does_not_fetch_again(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    context, page, errors, fetched = _page(browser, base_url, "phone390", "dark")
    fold = page.locator(".prov[data-id='acme'] details[data-models]")
    fold.locator("summary").click()
    fold.locator(".mrow").first.wait_for()
    fold.locator("summary").click()
    assert fold.evaluate("el => el.open") is False
    fold.locator("summary").click()
    assert fold.locator(".mrow").count() == 6 and len(fetched) == 1
    assert errors == []
    context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", list(SIZES))
def test_the_card_says_which_models_are_free_and_whether_the_priced_ones_are_off(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path, extra=244)
    (tmp_path / "mirror" / "providers.yaml").write_text("free_providers: [acme]\npaid: {acme: false}\n")
    # the recommendation is the gateway's (`lane_policy.recommend_for`), published per provider in providers-state.json
    state_file = tmp_path / "mirror" / "providers-state.json"
    state = json.loads(state_file.read_text())
    state["providers"]["acme"]["recommended"] = {
        "free": "all", "paid": "last", "free_reason": {"code": "enough_allowance", "vars": {"best": 60.0}},
        "paid_reason": {"code": "priced_strong", "vars": {"best": 80.0}}}
    state_file.write_text(json.dumps(state))
    rs._CACHE.clear()
    context, page, errors, _fetched = _page(browser, base_url, size, scheme)
    card = page.locator(".prov[data-id='acme']")
    free, paid = _text(card.locator("[data-splitfree]")), _text(card.locator("[data-splitpaid]"))
    assert "безкоштовні моделі" in free and "249" in free, free            # 250 models, one of them (m-priced) is priced
    assert "платні моделі" in paid and "вимкнено" in paid and paid.split(":")[1].strip().startswith("1 "), paid
    said_free, said_paid = _text(card.locator("[data-lanerec=free]")), _text(card.locator("[data-lanerec=paid]"))
    assert "рекомендовано" in said_free and "усі лінії" in said_free and "запасу вистачає" in said_free, said_free
    assert "лише остання надія" in said_paid and "серед найсильніших" in said_paid, said_paid
    assert "free tier" not in _text(card).lower()
    assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    assert errors == []
    context.close()
