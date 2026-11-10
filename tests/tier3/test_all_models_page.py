"""Tier 3: the models table of `/providers`, in a real browser.

The fixtures of tests/tier2/test_all_models_api.py (invented providers: `acme` with 256 models of every kind, `beta` whose allowance is spent,
`gone` which is not enabled; `shared-model` listed by all three and `quant-model` by two), drawn at desk 1440 and phone 390 and 360, light and dark.
`PANEL_SHOTS=<dir>` saves screenshots. What it holds the page to: the table is a section of its own below the cards, under an h2 like the page's other
sections; nothing is fetched until the section comes near the screen, its heading is pressed or a `#models` link lands; then the page fetches the table
ONCE (good for a minute) and draws one chunk of rows, one row per MODEL, never 259; each provider that lists a model is a chip (● used from there,
○ available now, ◌ spent or held with its return, ✕ refused) and a hover (desktop) or a tap (phone) shows what the model is AT that provider, fetched
once per model; the default order is the owner's (available now first, then the coding rating) and every column sorts; the filters (providers,
active, in use, free / priced / unknown, available, tools, name, rating) and the sort act on the models held, ask the server for nothing and live in
the URL fragment, so a link reopens the same view; the "what to take now" box and the gateway address and lane names are there and no key is; the
old per-card fold is gone; and at every size nothing scrolls sideways, every target is 44 px tall on a phone and no text is under 11 px.
"""
import importlib.util
import json
import os
import re
import time

import pytest

_API_TEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tier2", "test_all_models_api.py")
_spec = importlib.util.spec_from_file_location("rig_tests_tier2_all_models", _API_TEST)
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

SHOTS = os.environ.get("PANEL_SHOTS", "")
SIZES = {"desk1440": (1440, 900, False), "phone390": (390, 844, True), "phone360": (360, 740, True)}
CHUNK = 60
DEFAULT_TOP = ["m-bench", "shared-model", "quant-model", "m-open", "m-refused"]
DEFAULT_ALL = DEFAULT_TOP + ["b-top", "b-two", "m-held", "m-paid-ok", "m-priced", "o-one", "m-unknown", "m-old", "m-inherited", "m-zero"]


def _context(browser, size, scheme, lang=None):
    width, height, mobile = SIZES[size]
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1,
                                  is_mobile=mobile, has_touch=mobile, color_scheme=scheme)
    if lang:
        context.add_init_script("localStorage.setItem('reviewLang', '%s')" % lang)
    return context, context.new_page()


def _text(locator):
    return re.sub(r"\s+", " ", locator.inner_text()).strip()


def _page(browser, base_url, size, scheme, fragment="", lang=None, far=False, slow_cards=False):
    """Open /providers. `far` puts 4000 px between the cards and the models section (the fixture has three providers, so the section is otherwise
    within the 300 px the page looks ahead); `slow_cards` holds the cards' answer back, so a link into the section has to wait for them."""
    context, page = _context(browser, size, scheme, lang)
    errors, fetched = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: fetched.append(request.url) if "/api/dash/models" in request.url else None)
    if far:
        def pad(route):
            response = route.fetch()
            route.fulfill(response=response, body=response.text().replace("<div id=results></div>", "<div id=results style='height:4000px'></div>"))
        page.route(re.compile(r"/providers$"), pad)
    if slow_cards:
        def slow(route):
            time.sleep(0.6)
            route.continue_()
        page.route("**/api/dash/providers", slow)
    page.goto(base_url + "/providers" + fragment, wait_until="networkidle", timeout=20000)
    return context, page, errors, fetched


def _top(page):
    """Where the models section starts, from the top of the window."""
    return page.evaluate("document.getElementById('allm').getBoundingClientRect().top")


def _tables(fetched):
    """The requests for the table itself (a popover asks for `?model=<k>`)."""
    return [url for url in fetched if "model=" not in url]


def _open(page):
    """Press the section's heading (it loads the table when the page has not already, because the section is near the screen) and wait for the rows."""
    page.locator("#allm-sum").click()
    page.locator("#allbox tr.mr").first.wait_for()


def _row(page, name):
    return page.locator("#allbox tr.mr").filter(has=page.locator(".mn", has_text=re.compile("^%s$" % re.escape(name))))


def _chip(page, name, provider):
    return _row(page, name).locator(".mchip").filter(has_text=provider)


def _names(page):
    return page.locator("#allbox tr.mr .mn").all_inner_texts()


def _pop(page, chip, size):
    """Look at a chip the way the size does it - a hover on a desk, a tap on a phone - and wait for its popover to be filled."""
    handle = chip.element_handle()
    chip.hover() if size == "desk1440" else chip.tap()
    page.wait_for_function("""el => { const p = document.getElementById('allm-pop');
                              return el.getAttribute('aria-expanded') === 'true' && !p.hidden && p.querySelector('.pone'); }""", arg=handle)
    return page.locator("#allm-pop")


def _shot(page, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, name), full_page=False)


def _fits(page, size):
    """Nothing scrolls sideways, no target is under 44 px on a phone (under 27 px on a desk), no text under 11 px - inside the open fold and the popover."""
    assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    over = page.evaluate("""() => Array.from(document.querySelectorAll('#allm *, #allm-pop:not([hidden]), #allm-pop:not([hidden]) *'))
                            .filter(n => n.offsetParent !== null || n.id === 'allm-pop').filter(n => n.getBoundingClientRect().right > window.innerWidth + 1)
                            .map(n => n.className).slice(0, 5)""")
    assert over == []
    floor = 43.5 if SIZES[size][2] else 27
    small = page.evaluate("""floor => Array.from(document.querySelectorAll('#allm-sum,#allm summary,#allm .fchip,#allm .btn,#allm select,#allm .mchip,#allm-pop .pclose'))
                             .filter(n => n.offsetParent !== null && n.getBoundingClientRect().height < (n.classList.contains('mchip') ? floor : 43.5))
                             .map(n => n.className + ':' + n.tagName)""", floor)
    assert small == []
    tiny = page.evaluate("""() => Array.from(document.querySelectorAll('#allm *, #allm-pop *')).filter(n => n.offsetParent !== null && n.childElementCount === 0 &&
                            n.textContent.trim() && parseFloat(getComputedStyle(n).fontSize) < 11).map(n => n.className)""")
    assert tiny == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", list(SIZES))
def test_the_table_is_collapsed_lazy_one_row_per_model_and_fits_every_screen(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path, extra=244)
    context, page, errors, fetched = _page(browser, base_url, size, scheme)

    # a section of its own below the cards with its own h2, no fold; the old per-card fold is gone
    assert page.evaluate("document.getElementById('allm-h').tagName") == "H2" and page.evaluate("document.getElementById('h-title').tagName") == "H1"
    assert page.evaluate("document.getElementById('allm').tagName") == "SECTION" and page.locator("details#allm, #allm details.mfold").count() == 0
    assert page.evaluate("""() => document.getElementById('allm').getBoundingClientRect().top >=
                            document.getElementById('providers').getBoundingClientRect().bottom - 1""")
    assert "Моделі" in _text(page.locator("#allm-sum")) and page.locator("details[data-models]").count() == 0

    # the heading loads the table (the section is near the screen on this short page, so it may be loaded already): ONE request, ONE chunk of
    # ONE-ROW-PER-MODEL rows, never 259
    _open(page)
    assert len(fetched) == 1 and "model=" not in fetched[0] and "?" not in fetched[0], "the table is asked for as it is: the page filters it"
    assert "Моделі: 259 · доступні зараз 249" in _text(page.locator("#allm-sum")), _text(page.locator("#allm-sum"))
    assert page.locator("#allbox tr.mr").count() == CHUNK < 259
    assert _names(page)[:5] == DEFAULT_TOP, "available now at one provider or more first, then the coding rating, descending"
    assert page.locator("[data-found]").inner_text() == "знайдено моделей: 259, провайдерів: 3"
    assert "використовується з цього провайдера" in _text(page.locator("[data-legend]")) and "▲ голова" in _text(page.locator("[data-legend]"))

    # what to take now, and how to reach the gateway: its address, no key, the lane names
    take = _text(page.locator("[data-take]"))
    assert "Що взяти зараз" in take and page.locator("[data-take-row]").count() == 1, "one lane a client is told to call; `plan` is not one"
    assert page.locator("[data-take-row]").nth(0).locator(".mcall").inner_text() == "code" and "веде зараз: m-bench" in take and "Acme" in take
    assert "рейтинг 70, код 66" in take and "код —" not in take, "a missing coding rating is left out, not drawn as a dash"
    assert re.search(r"-fb\d|plan|m-open", take) is None, "no link name, no lane that is not a client's, nothing the lane does not hold"
    conn = _text(page.locator("[data-conn]"))
    assert page.locator("[data-url]").inner_text() == "http://gateway.test:4000/v1"
    assert "ключ" in conn and "ніколи не показується" in conn and "назва лейна як model" in conn
    assert "code" in _text(page.locator("[data-conn] .lrow").first) and "ланок: 3" in conn and "голова m-priced" in conn
    html = page.locator("#allm").inner_html()
    for secret in (api.CANARY, "ACME_KEY", "os.environ", "api.acme.test"):
        assert secret not in html, secret

    # a row is a model: its two ratings, context, tool verdict, the lanes it holds and a chip per provider
    bench = _row(page, "m-bench")
    assert re.search(r"70$", _text(bench.locator(".mo"))) and re.search(r"66$", _text(bench.locator(".mc"))) and re.search(r"32k$", _text(bench.locator(".mx")))
    assert re.search(r"✓$", _text(bench.locator(".mt"))) and "code·1" in _text(bench.locator(".ml"))
    assert re.search(r"— *$", _text(_row(page, "m-open").locator(".mc"))) or _text(_row(page, "m-open").locator(".mc")).endswith("—")
    assert page.locator("#allbox th.so").count() == 7 or size != "desk1440"
    # the chips: ● used from there, ○ available, ◌ spent or held with its return, ✕ refused
    used = _chip(page, "m-bench", "Acme")
    assert used.locator(".ps").inner_text() == "●" and "w" in used.get_attribute("class").split() and "a" in used.get_attribute("class").split()
    unused = _row(page, "shared-model").locator(".mchip").first
    assert unused.locator(".ps").inner_text() == "○" and "w" not in unused.get_attribute("class").split() and "Acme" in _text(unused)
    shared = _row(page, "shared-model").locator(".mchip")
    assert shared.count() == 3 and [c.locator(".ps").inner_text() for c in shared.all()] == ["○", "◌", "✕"]
    assert "UTC" in _text(shared.nth(1)) and "UTC" not in _text(shared.nth(2)) and "Beta" in _text(shared.nth(1)) and "Gone" in _text(shared.nth(2))
    assert _row(page, "quant-model").locator(".mchip").count() == 2, "one model in two precisions is one row"

    # looking at a chip: the model AT that provider, fetched once per model
    pop = _pop(page, used, size)
    assert len(fetched) == 2 and fetched[1].endswith("/api/dash/models?model=m-bench")
    said = _text(pop)
    assert "m-bench" in said and "Acme" in said and "доступна" in said and "використовується звідси" in said
    assert "ціна: безкоштовна" in said and "сьогодні 40 із 100 (40 %) (ліміт з її 429)" in said and "доба провайдера 00:00 UTC, скидання" in said
    assert "rpm 20 · rpd 100 · tpm 90 000" in said and "з відповіді 429 від " + time.strftime("%Y-%m-%d", time.gmtime(api.NOW)) in said, said
    assert "p50 0.9 с · p95 2.0 с · перший токен p95 1.1 с" in said and "інструменти ✓ (через шлюз) · 100 % · 2026-10-20 04:48" in said
    assert "лейни: code·1" in said and "model: code-fb1 запасна ланка лейна code — краще викликати code" in said and "контекст 32 000" in said
    assert "ліміти: rpm 30 · 1 000/день" in said and "сьогодні: 60 викл., 6 % з 1 000" in said and "доба провайдера: 00:00 UTC, скидання" in said
    for secret in (api.CANARY, "ACME_KEY", "os.environ", "api.acme.test"):
        assert secret not in pop.inner_html(), secret
    _fits(page, size)
    _shot(page, "all-models-%s-%s.png" % (size, scheme))
    page.keyboard.press("Escape")
    assert page.locator("#allm-pop").is_hidden()
    # the same model's other chips: nothing more is asked
    beta = _pop(page, shared.nth(1), size)
    said = _text(beta)
    assert "shared-model:free" in said and "Beta" in said and "вичерпано до" in said and "квота вичерпана до" in said, said
    assert len(fetched) == 3
    gone = _pop(page, shared.nth(2), size)
    assert "vendor/Shared-Model-free" in _text(gone) and "відмовлено" in _text(gone) and len(fetched) == 3, "the same model: one request for all three chips"
    acme = _pop(page, shared.nth(0), size)
    assert "vendor/shared-model" in _text(acme) and "ціна: безкоштовна" in _text(acme) and len(fetched) == 3
    _fits(page, size)
    page.keyboard.press("Escape")

    # the next chunk is drawn from what is held
    page.locator(".mshow").click()
    assert page.locator("#allbox tr.mr").count() == 2 * CHUNK and len(fetched) == 3
    _fits(page, size)
    assert errors == []
    context.close()


@pytest.mark.parametrize("size", list(SIZES))
def test_every_chip_state_is_told_apart_and_a_held_spent_or_refused_one_says_when_or_why(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    context, page, errors, fetched = _page(browser, base_url, size, "dark")
    _open(page)
    held = _chip(page, "m-held", "Acme")
    assert held.locator(".ps").inner_text() == "◌" and "UTC" in _text(held) and set(held.get_attribute("class").split()) >= {"h", "w"}, "held, and used from there"
    spent = _chip(page, "b-top", "Beta")
    assert spent.locator(".ps").inner_text() == "◌" and "UTC" in _text(spent) and "s" in spent.get_attribute("class").split()
    for name, provider in (("m-zero", "Acme"), ("m-old", "Acme"), ("o-one", "Gone")):
        chip = _chip(page, name, provider)
        assert chip.locator(".ps").inner_text() == "✕" and "UTC" not in _text(chip) and "r" in chip.get_attribute("class").split()
    assert "утримується до" in _text(_pop(page, held, size))
    page.keyboard.press("Escape")
    assert "відмовлено: недоступна на цьому тарифі" in _text(_pop(page, _chip(page, "m-zero", "Acme"), size))
    page.keyboard.press("Escape")
    assert "відмовлено: знята з підтримки 2020-01-01" in _text(_pop(page, _chip(page, "m-old", "Acme"), size))
    page.keyboard.press("Escape")
    assert "вичерпано до" in _text(_pop(page, spent, size)) and "використовується звідси" in _text(page.locator("#allm-pop"))
    _fits(page, size)
    page.keyboard.press("Escape")
    assert errors == []
    context.close()


@pytest.mark.parametrize("size", list(SIZES))
def test_a_priced_chip_is_a_dollar_where_the_paid_setting_is_off_and_marked_where_it_allows_it(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)                                    # acme's paid setting is off
    context, page, errors, fetched = _page(browser, base_url, size, "light")
    _open(page)
    estimate = _text(_row(page, "m-priced").locator(".mc"))
    assert estimate.endswith("60,5~") or estimate.endswith("60.5~"), "an estimated coding figure is marked"
    off = _chip(page, "m-paid-ok", "Acme")
    assert off.locator(".ps").inner_text() == "$" and "o" in off.get_attribute("class").split() and off.locator(".pm").count() == 0
    assert "платна, вимкнено" in off.get_attribute("aria-label")
    said = _text(_pop(page, off, size))
    assert "платна, вимкнено" in said and "рядок «платні моделі» цього провайдера вимкнено, шлюз її не візьме" in said and "$1" in said.replace(" ", ""), said
    page.keyboard.press("Escape")
    assert _names(page).index("m-paid-ok") > _names(page).index("m-held"), "the gateway cannot use it, however well it is rated: after the ones that return"
    flag = page.locator("[data-af='available']")
    flag.click()
    assert "m-paid-ok" not in _names(page) and "m-priced" not in _names(page) and "m-unknown" not in _names(page), "not available now"
    assert set(_names(page)) == {"m-bench", "m-open", "m-refused", "shared-model", "quant-model"}
    _fits(page, size)
    context.close()
    # allowed in the last-chance lane only: a $ after the name, usable, sorted among the usable
    api.serve_models(rs, tmp_path, policy=api.PAID_ON["last"])
    context, page, errors, fetched = _page(browser, base_url, size, "light")
    _open(page)
    on = _chip(page, "m-paid-ok", "Acme")
    assert on.locator(".ps").inner_text() == "●" and on.locator(".pm").inner_text() == "$" and "o" not in on.get_attribute("class").split()
    assert _names(page)[:6] == DEFAULT_TOP + ["m-paid-ok"], "usable only as a last resort: below every free one, whatever it is rated (88)"
    said = _text(_pop(page, on, size))
    assert "платна модель, дозволена цим провайдером: лише остання надія" in said and "платна, вимкнено" not in said and "доступна" in said, said
    page.keyboard.press("Escape")
    page.locator("[data-af='available']").click()
    assert {"m-paid-ok", "m-priced", "m-unknown", "m-inherited"} <= set(_names(page))
    _fits(page, size)
    assert errors == []
    context.close()


@pytest.mark.parametrize("size", list(SIZES))
def test_a_route_the_gateway_recorded_as_refused_is_a_cross_with_the_reason_and_a_later_success_clears_it(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path, policy=api.PAID_ON["all"])
    api.with_lanes(rs)
    api._write(rs, tmp_path, "bench-big.json", lambda d: d.setdefault("acme|m-open", {}).update(
        {"tools_direct_note": api.FREE_TIER_403, "tools_direct_when": api._day(1)}))
    context, page, errors, fetched = _page(browser, base_url, size, "dark")
    _open(page)
    chip = _chip(page, "m-open", "Acme")
    assert chip.locator(".ps").inner_text() == "✕" and "r" in chip.get_attribute("class").split() and chip.locator(".pm").count() == 0
    assert _names(page).index("m-open") > _names(page).index("m-held"), "not usable now, after the models that return"
    said = _text(_pop(page, chip, size))
    assert "відмовлено: записи шлюзу: маршрут відхилено — акаунту потрібен інший план (HTTP 403)" in said and "(перевірка шлюзу)" in said, said
    assert "Free tier users do not have access to this model" in said
    page.keyboard.press("Escape")
    page.locator("[data-af='available']").click()
    assert "m-open" not in _names(page)
    assert "m-open" not in _text(page.locator("[data-take]")), "what to take now agrees with the chip"
    _fits(page, size)
    context.close()
    # it answered through the gateway after the refusal: the chip is back
    api._write(rs, tmp_path, "bench-big.json", lambda d: d["acme|m-open"].update({"tools_ok": True, "tools_when": api._day(0)}))
    context, page, errors, fetched = _page(browser, base_url, size, "dark")
    _open(page)
    back = _chip(page, "m-open", "Acme")
    assert back.locator(".ps").inner_text() == "●" and "m-open" in _text(page.locator("[data-take]"))
    assert errors == []
    context.close()


@pytest.mark.parametrize("size", ["desk1440", "phone360"])
def test_what_to_take_now_names_the_lanes_to_call_with_the_model_leading_each_and_never_a_link(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    api.with_lanes(rs)
    context, page, errors, fetched = _page(browser, base_url, size, "light")
    _open(page)
    rows = page.locator("[data-take-row]")
    assert rows.count() == 2 and [rows.nth(i).locator(".mcall").first.inner_text() for i in range(2)] == ["code", "strong"], "the lanes a client calls, tool lanes first"
    code, strong = _text(rows.nth(0)), _text(rows.nth(1))
    assert "веде зараз: m-bench · Acme · рейтинг 70, код 66" in code and "далі: m-open (Acme)" in code, code
    assert "веде зараз: m-bench" in strong and "далі" not in strong, "its head is spent: the model behind it leads it now"
    assert re.search(r"-fb\d", _text(page.locator("[data-take]"))) is None and "bulk" not in _text(page.locator("[data-take]")) and "plan" not in _text(page.locator("[data-take]"))
    lanes = page.locator("[data-conn] .lrow")
    assert [_text(lanes.nth(i).locator(".mcall")) for i in range(lanes.count())] == ["code", "strong", "bulk", "plan"], "the lanes box lists a client's lanes first"
    assert "не для IDE" not in _text(lanes.nth(0)) and "не для IDE" in _text(lanes.nth(2)) and "не для IDE" in _text(lanes.nth(3))
    pop = _text(_pop(page, _chip(page, "m-bench", "Acme"), size))
    assert "model: code-fb1 запасна ланка лейна code — краще викликати code" in pop, pop
    _fits(page, size)
    assert errors == []
    context.close()
    context, page, errors, fetched = _page(browser, base_url, size, "dark", lang="en")
    _open(page)
    rows = page.locator("[data-take-row]")
    assert "leads now: m-bench" in _text(rows.nth(0)) and "then: m-open (Acme)" in _text(rows.nth(0))
    assert "not for an IDE" in _text(page.locator("[data-conn]")) and "call the lane" in _text(page.locator("[data-take]"))
    cyrillic = page.evaluate("Array.from(document.querySelectorAll('#allm *')).filter(n => n.childElementCount === 0 && /[а-яіїєґ]/i.test(n.textContent)).map(n => n.textContent)")
    assert cyrillic == []
    assert errors == []
    context.close()


def test_a_popover_follows_the_hand_hover_leaves_it_and_a_click_keeps_it(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    context, page, errors, fetched = _page(browser, base_url, "desk1440", "light")
    _open(page)
    chip = _chip(page, "m-bench", "Acme")
    pop = _pop(page, chip, "desk1440")
    assert chip.get_attribute("aria-expanded") == "true"
    box, mark = pop.bounding_box(), chip.bounding_box()
    assert box["y"] >= mark["y"] + mark["height"] - 1 or box["y"] + box["height"] <= mark["y"] + 1, "it does not cover the chip it speaks of"
    assert 0 <= box["x"] and box["x"] + box["width"] <= 1440
    page.mouse.move(5, 5)
    page.wait_for_function("document.getElementById('allm-pop').hidden", timeout=3000)
    assert chip.get_attribute("aria-expanded") == "false", "hovering away closes what a hover opened"
    _pop(page, chip, "desk1440")
    chip.click()                                                    # a click pins it
    page.mouse.move(5, 5)
    page.wait_for_timeout(600)
    assert page.locator("#allm-pop").is_visible(), "a pinned popover stays when the pointer leaves"
    page.keyboard.press("Escape")
    assert page.locator("#allm-pop").is_hidden()
    other = _chip(page, "m-open", "Acme")
    other.click()
    page.wait_for_function("document.querySelector('#allm-pop .pt b').textContent === 'm-open'")
    page.locator("h1").first.click()
    assert page.locator("#allm-pop").is_hidden(), "a click elsewhere closes it"
    assert errors == []
    context.close()


@pytest.mark.parametrize("size", ["desk1440", "phone390"])
def test_the_default_order_and_every_column_sorts_and_the_sort_lives_in_the_fragment(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    context, page, errors, fetched = _page(browser, base_url, size, "light")
    _open(page)
    assert _names(page) == DEFAULT_ALL and page.evaluate("location.hash") == "", "looking at the table does not touch the address"

    def sort(column, direction=None):
        if size == "desk1440":
            page.locator("th.so[data-sort='%s']" % column).click()
        else:
            page.locator("select[data-asort]").select_option(column)
        if direction and page.evaluate("location.hash").find("dir=" + direction) < 0:
            page.locator("[data-adir]").click() if size != "desk1440" else page.locator("th.so[data-sort='%s']" % column).click()
        assert page.evaluate("location.hash") == "#models&sort=%s&dir=%s" % (column, direction or "desc")

    sort("code", "desc")
    assert _names(page)[:6] == ["b-top", "m-paid-ok", "m-bench", "shared-model", "m-priced", "quant-model"], "by coding rating, whatever is available now"
    assert _names(page)[6:] == [n for n in DEFAULT_ALL if n not in _names(page)[:6]], "the unrated last, in the default order"
    sort("code", "asc")
    assert _names(page)[:6] == ["quant-model", "m-priced", "shared-model", "m-bench", "m-paid-ok", "b-top"]
    assert page.locator("th.so[data-sort=code]").get_attribute("aria-sort") == "ascending" if size == "desk1440" else True
    sort("overall", "desc")
    assert _names(page)[:7] == ["o-one", "b-top", "b-two", "m-paid-ok", "m-priced", "m-bench", "shared-model"]
    sort("name", "asc")
    assert _names(page) == sorted(DEFAULT_ALL), "the model's name, lower-case alphabetical"
    sort("ctx", "desc")
    assert _names(page)[:5] == ["m-priced", "shared-model", "m-paid-ok", "quant-model", "m-bench"], "128k, 100k, 64k, 50k, then 32k (a tie keeps the default order)"
    sort("tools", "desc")
    assert _names(page)[:4] == ["m-bench", "m-open", "b-top", "m-paid-ok"], "the measured ones first"
    sort("prov", "desc")
    assert _names(page)[:2] == ["shared-model", "quant-model"], "three providers, then two, then the rest in the default order"
    sort("lanes", "desc")
    assert _names(page)[:5] == ["m-bench", "m-open", "b-two", "m-held", "m-priced"]
    assert len(_tables(fetched)) == 1, "a sort asks the server for nothing"
    # a link with the sort in its fragment reopens it, and the clear button brings the default back
    context2, page2, errors2, fetched2 = _page(browser, base_url, size, "dark", fragment="#models&sort=code&dir=asc")
    page2.locator("#allbox tr.mr").first.wait_for()
    assert _names(page2)[:3] == ["quant-model", "m-priced", "shared-model"] and len(_tables(fetched2)) == 1
    assert page2.locator("select[data-asort]").input_value() == "code" and "↑" in _text(page2.locator("[data-adir]"))
    page2.locator("[data-aclear]").click()
    assert _names(page2) == DEFAULT_ALL and page2.evaluate("location.hash") == "#models" and page2.locator("[data-adir]").count() == 0
    assert errors == [] and errors2 == []
    context2.close()
    context.close()


@pytest.mark.parametrize("size", ["desk1440", "phone360"])
def test_each_filter_narrows_the_models_they_combine_and_a_chip_shows_which_provider_matched(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    context, page, errors, fetched = _page(browser, base_url, size, "light")
    _open(page)
    acme = {"m-paid-ok", "m-priced", "m-bench", "m-open", "m-held", "m-unknown", "m-old", "m-inherited", "m-refused", "m-zero", "shared-model", "quant-model"}
    used = {"m-paid-ok", "m-priced", "m-bench", "m-open", "m-held", "b-top", "b-two"}
    free = {"m-bench", "m-open", "m-held", "m-old", "m-refused", "shared-model", "quant-model", "b-top", "b-two", "o-one"}
    available = {"m-bench", "m-open", "m-refused", "shared-model", "quant-model"}

    def narrowed(*expected):
        assert set(_names(page)) == set(expected) and len(_names(page)) == len(expected)

    def clear():
        page.locator("[data-aclear]").click()
        assert set(_names(page)) == set(DEFAULT_ALL)

    def flag(name):
        page.locator("[data-af='%s']" % name).click()

    def cost(name):
        page.locator("[data-ac='%s']" % name).click()

    def provider(name):
        if not page.locator(".aprov").evaluate("el => el.open"):
            page.locator(".aprov summary").click()
        page.locator("[data-ap='%s']" % name).click()

    flag("available")
    narrowed(*available)
    assert page.locator("[data-found]").inner_text() == "знайдено моделей: 5, провайдерів: 1", "only the providers whose chip matched are counted"
    cost("free")
    narrowed("m-bench", "m-open", "m-refused", "shared-model", "quant-model")
    flag("tools")
    narrowed("m-bench", "m-open")
    flag("alias")
    narrowed("m-bench", "m-open")
    assert page.evaluate("location.hash") == "#models&cost=free&available=1&tools=1&alias=1"
    clear()
    flag("active")
    narrowed(*acme)
    clear()
    flag("inuse")
    narrowed(*used)
    clear()
    flag("alias")
    narrowed(*used)
    clear()
    flag("tools")
    narrowed("m-paid-ok", "m-bench", "m-open", "b-top")
    clear()
    cost("free")
    narrowed(*free)
    cost("priced")
    narrowed(*(free | {"m-priced", "m-paid-ok"}))
    cost("free")
    narrowed("m-priced", "m-paid-ok")
    cost("priced")
    cost("unknown")
    narrowed("m-unknown", "m-inherited", "m-zero")
    clear()
    provider("beta")
    narrowed("b-top", "b-two", "shared-model", "quant-model")
    assert page.evaluate("location.hash") == "#models&provider=beta"
    # the chips that matched are told from the ones that did not
    on, off = _chip(page, "shared-model", "Beta"), _chip(page, "shared-model", "Acme")
    assert "off" not in on.get_attribute("class").split() and "off" in off.get_attribute("class").split() and "off" in _chip(page, "shared-model", "Gone").get_attribute("class").split()
    pop = _pop(page, off, size)
    assert "не підходить під фільтри" in _text(pop)
    page.keyboard.press("Escape")
    pop = _pop(page, on, size)
    assert "підходить під фільтри" in _text(pop) and "не підходить" not in _text(pop)
    page.keyboard.press("Escape")
    provider("gone")
    narrowed("b-top", "b-two", "shared-model", "quant-model", "o-one")
    clear()
    page.locator("select[data-amin]").select_option("70")
    narrowed("m-paid-ok", "m-priced", "m-bench", "b-top", "b-two", "o-one")
    assert "min_rating=70" in page.evaluate("location.hash")
    clear()
    provider("acme")
    cost("free")
    flag("tools")
    flag("available")
    flag("alias")
    page.locator("select[data-amin]").select_option("60")
    narrowed("m-bench", "m-open")
    page.locator("select[data-amin]").select_option("80")
    assert _names(page) == [] and "за цими фільтрами моделей немає" in _text(page.locator("#allbox"))
    assert [a for a in ("provider=acme", "cost=free", "tools=1", "available=1", "alias=1", "min_rating=80") if a not in page.evaluate("location.hash")] == []
    assert len(_tables(fetched)) == 1, "no filter asked the server for the table again"
    assert errors == []
    context.close()


@pytest.mark.parametrize("size", ["desk1440", "phone360"])
def test_a_link_with_the_filters_in_its_fragment_reopens_the_same_view(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path, extra=244)
    context, page, errors, fetched = _page(browser, base_url, size, "light", far=True, slow_cards=True,
                                           fragment="#models&provider=acme,beta&cost=free&tools=1&min_rating=60&sort=code&dir=asc")
    page.locator("#allbox tr.mr").first.wait_for()
    assert len(fetched) == 1 and fetched[0].endswith("/api/dash/models")
    page.wait_for_function("(() => { const t = document.getElementById('allm').getBoundingClientRect().top; return t > -3 && t < 120; })()", timeout=10000)
    # the section is at the top of the screen even though the cards above it came late and pushed it down
    assert page.locator("[data-af='tools']").get_attribute("aria-pressed") == "true"
    assert page.locator("[data-ac='free']").get_attribute("aria-pressed") == "true"
    assert page.locator("select[data-amin]").input_value() == "60" and page.locator("select[data-asort]").input_value() == "code"
    assert page.locator(".aprov").evaluate("el => el.open") is True and page.locator("[data-ap='beta']").get_attribute("aria-pressed") == "true"
    assert _names(page) == ["m-bench", "b-top", "m-open"], "free and tool-checked at one provider, rated 60 or more, by coding rating ascending (the unrated last)"
    assert errors == []
    context.close()


@pytest.mark.parametrize("size", ["desk1440", "phone390"])
def test_the_section_loads_when_it_comes_near_the_screen_or_its_heading_is_pressed_and_not_before(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    # far below the cards: the page opened without asking for the table, and says when it will
    context, page, errors, fetched = _page(browser, base_url, size, "light", far=True)
    assert fetched == [] and page.locator("#allbox tr.mr").count() == 0
    assert "завантажиться" in _text(page.locator("[data-idle]")) and "Моделі" in _text(page.locator("#allm-sum"))
    assert _top(page) > page.evaluate("window.innerHeight") + 300, "further off than the 300 px the page looks ahead"
    # coming near the screen loads it, once
    page.evaluate("window.scrollTo(0, document.getElementById('allm').getBoundingClientRect().top + scrollY - window.innerHeight - 400)")
    page.wait_for_timeout(300)
    assert len(fetched) == 0, "400 px under the window: beyond the 300 px the page looks ahead"
    page.evaluate("window.scrollBy(0, 200)")
    page.locator("#allbox tr.mr").first.wait_for()
    assert len(fetched) == 1 and "Моделі: 15" in _text(page.locator("#allm-sum"))
    page.evaluate("window.scrollTo(0, 0)")
    page.evaluate("window.scrollTo(0, document.getElementById('allm').getBoundingClientRect().top + scrollY - 200)")
    page.wait_for_timeout(300)
    assert len(fetched) == 1, "the table is good for a minute: coming back asks for nothing"
    context.close()
    # the heading loads it wherever the section is
    context, page, errors, fetched = _page(browser, base_url, size, "dark", far=True)
    page.evaluate("document.getElementById('allm-sum').click()")
    page.locator("#allbox tr.mr").first.wait_for()
    assert len(fetched) == 1 and _top(page) > page.evaluate("window.innerHeight"), "pressed from a distance: loaded, and the page did not move"
    assert errors == []
    context.close()


def test_the_card_has_a_link_into_the_table_and_no_fold_of_its_own(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    context, page, errors, fetched = _page(browser, base_url, "phone390", "dark", far=True)
    page.evaluate("document.querySelectorAll('.group,.prov').forEach(el => el.classList.add('open'))")
    assert page.locator("details[data-models]").count() == 0
    card = page.locator(".prov[data-id='acme']")
    assert re.search(r"моделі цього провайдера \(\d+\)", _text(card.locator(".mlink")))
    assert card.locator(".mlink").bounding_box()["height"] >= 43.5
    assert fetched == [] and _top(page) > page.evaluate("window.innerHeight"), "the section is further down, and nothing is fetched yet"
    card.locator(".mlink").click()
    page.locator("#allbox tr.mr").first.wait_for()
    assert len(fetched) == 1 and -3 <= _top(page) <= 120, "the link scrolled down to the section"
    assert len(_names(page)) == 12 and page.locator("[data-ap='acme']").get_attribute("aria-pressed") == "true"
    assert "shared-model" in _names(page) and "b-top" not in _names(page), "the models acme lists, pre-filtered by provider"
    assert errors == []
    context.close()


def test_a_table_a_minute_old_is_asked_for_again_a_fresh_one_is_not_and_english_has_every_word(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    context, page, errors, fetched = _page(browser, base_url, "desk1440", "dark", lang="en")
    assert "Models" in _text(page.locator("#allm-sum"))
    page.locator("#allm-sum").click()
    page.locator("#allbox tr.mr").first.wait_for()
    take = _text(page.locator("[data-take]"))
    assert "What to take now" in take and "m-bench" in take
    assert "Using the gateway from an IDE" in _text(page.locator("[data-conn]")) and "never shown here" in _text(page.locator("[data-conn]"))
    assert [h.strip() for h in page.locator("#allbox th.so").all_inner_texts()] == ["Model", "Overall", "Code", "Context", "Tools", "Providers", "Lanes"]
    assert "used from this provider" in _text(page.locator("[data-legend]")) and "found" in _text(page.locator("[data-found]"))
    pop = _pop(page, _chip(page, "m-bench", "Acme"), "desk1440")
    said = _text(pop)
    assert "available" in said and "used from here" in said and "price: free" in said and "today 40 of 100 (40 %)" in said and "tools ✓ (through the gateway)" in said
    assert "model: code-fb1 a fallback link of lane code - better call code" in said and "lanes: code·1" in said and "limits: rpm 20 · rpd 100 · tpm 90,000" in said, said
    page.keyboard.press("Escape")
    held = _pop(page, _chip(page, "m-held", "Acme"), "desk1440")
    assert "held until" in _text(held)
    page.keyboard.press("Escape")
    cyrillic = page.evaluate("Array.from(document.querySelectorAll('#allm *, #allm-pop *')).filter(n => n.childElementCount === 0 && /[а-яіїєґ]/i.test(n.textContent)).map(n => n.textContent)")
    assert cyrillic == [], "the English page carries no Ukrainian word of the table"
    before = len(fetched)
    page.evaluate("window.scrollTo(0, 0)")
    page.locator("#allm-sum").click()
    assert page.locator("#allbox tr.mr").count() == 15 and len(fetched) == before, "a fresh table: pressing the heading asks for nothing"
    page.evaluate("ALLM.at = Date.now() - 61000")
    page.locator("#allm-sum").click()
    page.wait_for_function("ALLM.at > Date.now() - 5000")
    assert len(_tables(fetched)) == 2 and page.locator("#allbox tr.mr").count() == 15, "a table over a minute old is asked for again"
    assert errors == []
    context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", list(SIZES))
def test_the_card_says_which_models_are_free_and_whether_the_priced_ones_are_off(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path, extra=244, policy="enabled: [acme, beta]\nfree_providers: [acme]\npaid: {acme: false}\n")
    # the recommendation is the gateway's (`lane_policy.recommend_for`), published per provider in providers-state.json
    state_file = tmp_path / "mirror" / "providers-state.json"
    state = json.loads(state_file.read_text())
    state["providers"]["acme"]["recommended"] = {
        "free": "all", "paid": "last", "free_reason": {"code": "enough_allowance", "vars": {"best": 60.0}},
        "paid_reason": {"code": "priced_strong", "vars": {"best": 80.0}}}
    state_file.write_text(json.dumps(state))
    rs._CACHE.clear()
    context, page, errors, _fetched = _page(browser, base_url, size, scheme)
    page.evaluate("document.querySelectorAll('.group,.prov').forEach(el => el.classList.add('open'))")
    card = page.locator(".prov[data-id='acme']")
    free, paid = _text(card.locator("[data-splitfree]")), _text(card.locator("[data-splitpaid]"))
    assert "безкоштовні моделі" in free and "254" in free, free             # 256 models, two of them (m-priced, m-paid-ok) priced
    assert "платні моделі" in paid and "вимкнено" in paid and paid.split(":")[1].strip().startswith("2 "), paid
    said_free, said_paid = _text(card.locator("[data-lanerec=free]")), _text(card.locator("[data-lanerec=paid]"))
    assert "рекомендовано" in said_free and "усі лінії" in said_free and "запасу вистачає" in said_free, said_free
    assert "лише остання надія" in said_paid and "серед найсильніших" in said_paid, said_paid
    assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    assert errors == []
    context.close()


@pytest.mark.parametrize("size", list(SIZES))
def test_one_providers_two_ids_of_a_model_are_one_chip_the_usable_one_wins_and_the_popover_lists_both(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_dual(rs, tmp_path)                                  # beta: a subscription whose pace window is spent; the priced id waits, the vendor's free id does not
    context, page, errors, fetched = _page(browser, base_url, size, "light")
    _open(page)
    chip = _chip(page, "dual-model", "Beta")
    assert chip.count() == 1, "two ids, one chip"
    assert chip.locator(".ps").inner_text() == "●" and "a" in chip.get_attribute("class").split() and chip.locator(".pm").count() == 0, "usable and used, through its free id: no $"
    assert "платна" not in chip.get_attribute("aria-label") and "безкоштовна" in chip.get_attribute("title") and "UTC" not in _text(chip), "its tooltip says which price class it is"
    said = _text(_pop(page, chip, size))
    assert "dual-model" in said and "dual-model-free" in said, "the popover lists each id"
    assert said.index("dual-model-free") > said.index("dual-model "), said
    assert "пауза до" in said and "доступна" in said, "each id with its own state: the priced one waits for its window, the free one is available"
    assert "ціна: безкоштовна" in said and "ціна: передплачена" in said, "and its own price class"
    assert "dual-paid-name" in said and "dual-free-name" in said, "and the name to send for it"
    _fits(page, size)
    page.keyboard.press("Escape")
    assert errors == []
    context.close()


@pytest.mark.parametrize("lang,unknown,tools,source", [
    ("uk", "ліміт невідомий — не виміряно; шлюз вивчить його з першої відмови 429", "виклики інструментів: не виміряно", "реєстр"),
    ("en", "limit unknown - not measured; the gateway learns it from the first 429", "tool calls: not measured", "registry")])
def test_a_limit_nobody_measured_is_said_so_in_the_popover_and_the_tooltip_and_the_tools_too(browser, review_server_live, lang, unknown, tools, source):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    context, page, errors, fetched = _page(browser, base_url, "desk1440", "light", lang=lang)
    _open(page)
    # beta has no limit in the registry and none was learned for b-two: the line is not blank, it says so
    chip = _chip(page, "b-two", "Beta")
    assert unknown in chip.get_attribute("title"), chip.get_attribute("title")
    said = _text(_pop(page, chip, "desk1440"))
    assert unknown in said and (("ліміти: " if lang == "uk" else "limits: ") + unknown) in said, said
    page.keyboard.press("Escape")
    # acme's registry gives figures: they are said with where they came from; a learned one with the day it was learned
    registry = _pop(page, _chip(page, "m-open", "Acme"), "desk1440")
    assert "rpm 30" in _text(registry) and "(%s)" % source in _text(registry) and unknown not in _text(registry), _text(registry)
    page.keyboard.press("Escape")
    learned = _chip(page, "m-bench", "Acme")
    day = time.strftime("%Y-%m-%d", time.gmtime(api.NOW))
    assert "rpm 20 · rpd 100 · tpm 90" in learned.get_attribute("title") and day in learned.get_attribute("title") and unknown not in learned.get_attribute("title")
    # the tool-call verdict nobody measured is said, not left out
    nobody = _chip(page, "shared-model", "Acme")
    assert tools in nobody.get_attribute("title"), nobody.get_attribute("title")
    said = _text(_pop(page, nobody, "desk1440"))
    assert tools in said, said
    if lang == "en":
        cyrillic = page.evaluate("Array.from(document.querySelectorAll('#allm *, #allm-pop *')).filter(n => n.childElementCount === 0 && /[а-яіїєґ]/i.test(n.textContent)).map(n => n.textContent)")
        assert cyrillic == [] and not re.search(r"[а-яіїєґ]", chip.get_attribute("title"), re.I), "the English page carries no Ukrainian word"
    page.keyboard.press("Escape")
    assert errors == []
    context.close()
