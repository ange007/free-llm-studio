"""Tier 3: the models table of `/providers`, in a real browser.

The fixtures of tests/tier2/test_all_models_api.py (invented providers: `acme` with 254 models of every kind, `beta` whose allowance is spent,
`gone` which is not enabled), drawn at desk 1440 and phone 390 and 360, light and dark. `PANEL_SHOTS=<dir>` saves screenshots. What it holds the
page to: the fold is closed by default and nothing is fetched until it is opened; opening draws ONE chunk of rows per group, never 254; the
"what to take now" box and the gateway address and lane names are there and no key is; the filters (providers, active, in use, free, available,
tools, name, rating) ask the server again and live in the URL fragment, so a link reopens the same view; a tap opens a row's categories and
limits; the old per-card fold is gone; and at every size nothing scrolls sideways, every target is 44 px tall and no text is under 11 px.
"""
import importlib.util
import json
import os
import re

import pytest

_API_TEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tier2", "test_all_models_api.py")
_spec = importlib.util.spec_from_file_location("rig_tests_tier2_all_models", _API_TEST)
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

SHOTS = os.environ.get("PANEL_SHOTS", "")
SIZES = {"desk1440": (1440, 900, False), "phone390": (390, 844, True), "phone360": (360, 740, True)}
CHUNK = 10


def _context(browser, size, scheme, lang=None):
    width, height, mobile = SIZES[size]
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2 if mobile else 1,
                                  is_mobile=mobile, has_touch=mobile, color_scheme=scheme)
    if lang:
        context.add_init_script("localStorage.setItem('reviewLang', '%s')" % lang)
    return context, context.new_page()


def _text(locator):
    return re.sub(r"\s+", " ", locator.inner_text()).strip()


def _page(browser, base_url, size, scheme, fragment="", lang=None):
    context, page = _context(browser, size, scheme, lang)
    errors, fetched = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: fetched.append(request.url) if "/api/dash/models" in request.url else None)
    page.goto(base_url + "/providers" + fragment, wait_until="networkidle", timeout=20000)
    return context, page, errors, fetched


def _group(page, provider):
    return page.locator("#allbox .agrp[data-id='%s']" % provider)


def _row(page, provider, name):
    return _group(page, provider).locator(".mrow").filter(has=page.locator(".mname", has_text=re.compile("^%s$" % re.escape(name))))


def _shot(page, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.locator("#allm").scroll_into_view_if_needed()
        page.screenshot(path=os.path.join(SHOTS, name), full_page=False)


def _fits(page):
    """Nothing scrolls sideways, no target is under 44 px, no text under 11 px - inside the open fold."""
    assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    over = page.evaluate("""() => Array.from(document.querySelectorAll('#allm *')).filter(n => n.getBoundingClientRect().right > window.innerWidth + 1)
                            .map(n => n.className).slice(0, 5)""")
    assert over == []
    small = page.evaluate("""() => Array.from(document.querySelectorAll('#allm summary,#allm .mh,#allm .fchip,#allm .btn,#allm select,#allm .mshow'))
                             .filter(n => n.offsetParent !== null && n.getBoundingClientRect().height < 43.5).map(n => n.className + ':' + n.tagName)""")
    assert small == []
    tiny = page.evaluate("""() => Array.from(document.querySelectorAll('#allm *')).filter(n => n.offsetParent !== null && n.childElementCount === 0 &&
                            n.textContent.trim() && parseFloat(getComputedStyle(n).fontSize) < 11).map(n => n.className)""")
    assert tiny == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", list(SIZES))
def test_the_table_is_collapsed_lazy_grouped_filterable_and_fits_every_screen(browser, review_server_live, size, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path, extra=244)
    context, page, errors, fetched = _page(browser, base_url, size, scheme)
    fold = page.locator("#allm")

    # closed by default, one 44 px line, nothing fetched or drawn yet; the old per-card fold is gone
    assert fold.evaluate("el => el.open") is False
    assert "Моделі" in _text(page.locator("#allm-sum"))
    assert fetched == [] and page.locator("#allbox .mrow").count() == 0
    assert page.locator("details[data-models]").count() == 0

    # opening fetches once and draws one chunk of the first group, never 254 rows
    page.locator("#allm-sum").click()
    page.locator("#allbox .mrow").first.wait_for()
    assert len(fetched) == 1
    assert "Моделі: 257 · доступні зараз 251" in _text(page.locator("#allm-sum")), _text(page.locator("#allm-sum"))
    assert page.locator("#allbox .agrp").count() == 3
    assert _group(page, "acme").evaluate("el => el.open") is True and _group(page, "gone").evaluate("el => el.open") is False
    assert _group(page, "acme").locator(".mrow").count() == CHUNK < 254

    # what to take now, and how to reach the gateway: its address, no key, the lane names
    take = _text(page.locator("[data-take]"))
    assert "Що взяти зараз" in take and page.locator("[data-take-row]").count() == 2
    assert page.locator("[data-take-row]").nth(0).locator(".mcall").inner_text() == "code-fb1" and "m-bench" in take and "Acme" in take
    assert "рейтинг 70, код 66" in take and "рейтинг 60 ·" in take and "код —" not in take, "a missing coding rating is left out, not drawn as a dash"
    assert "або лейн plan: ця модель там голова" in _text(page.locator("[data-take-row]").nth(1))
    conn = _text(page.locator("[data-conn]"))
    assert page.locator("[data-url]").inner_text() == "http://gateway.test:4000/v1"
    assert "ключ" in conn and "ніколи не показується" in conn and "назва лейна як model" in conn
    assert "code" in _text(page.locator("[data-conn] .lrow").first) and "ланок: 3" in conn and "голова m-priced" in conn
    html = page.locator("#allm").inner_html()
    for secret in (api.CANARY, "ACME_KEY", "os.environ", "api.acme.test"):
        assert secret not in html, secret

    # one row says everything: rating, status now, use against the limit, latency, tools, price, lanes, the name to send
    bench = _text(_row(page, "acme", "m-bench"))
    assert re.search(r"^m-bench 70 код 66", bench), bench
    assert "доступна" in bench and "сьогодні 40 із 100 (40 %)" in bench and "(ліміт з її 429)" in bench
    assert re.search(r"p50 0\.9 с · p95 2\.0 с · перший токен p95 1\.1 с", bench) and "інструменти ✓ (через шлюз)" in bench
    assert "безкоштовна" in bench and "лейни: code fb1" in bench and "model: code-fb1 одна ланка лейна" in bench
    assert "model: code лейн" in _text(_row(page, "acme", "m-priced")) and "$1.5 / $6" in _text(_row(page, "acme", "m-priced")).replace("1,5", "1.5")
    assert "не відкрита на шлюзі" in _text(_row(page, "acme", "m-unknown")) and "ціна невідома" in _text(_row(page, "acme", "m-unknown"))
    assert "утримується до" in _text(_row(page, "acme", "m-held"))
    assert "відмовлено: недоступна на цьому тарифі" in _text(_row(page, "acme", "m-zero"))
    assert "відмовлено: знята з підтримки 2020-01-01" in _text(_row(page, "acme", "m-old"))
    assert "model: pinned власна назва" in _text(_row(page, "acme", "m-free")) and "інструменти ✓ (проба)" in _text(_row(page, "acme", "m-free"))

    # a tap opens a row: categories, learned limits and the provider's day, built the first time
    assert not _row(page, "acme", "m-bench").locator(".mmore").is_visible()
    _row(page, "acme", "m-bench").locator(".mh").click()
    more = _text(_row(page, "acme", "m-bench").locator(".mmore"))
    assert "coding 66" in more and "rpm 20 · rpd 100 · tpm 90 000" in more.replace("90000", "90 000").replace(" ", " ").replace("\xa0", " ")
    assert "з відповіді 429 провайдера" in more and "доба провайдера 00:00 UTC, скидання" in more and "code fb1" in more
    _row(page, "acme", "m-priced").locator(".mh").click()
    assert "оцінка: arena" in _text(_row(page, "acme", "m-priced").locator(".mmore")) and "coding 60" in _text(_row(page, "acme", "m-priced").locator(".mmore"))

    # the group header: the provider's state and limits; the next chunk on demand
    head = _text(_group(page, "acme").locator(".agh")) + " " + _text(_group(page, "acme").locator(".agl"))
    assert "Acme" in head and "rpm 30" in head and "1 000/день" in head.replace("\xa0", " ").replace(" ", " ") and "сьогодні: 60 викл., 6 % з 1" in head
    assert "доба провайдера: 00:00 UTC, скидання" in head
    assert "показати ще 244" in _text(_group(page, "acme").locator(".mshow"))
    _group(page, "acme").locator(".mshow").click()
    page.wait_for_function("document.querySelectorAll('#allbox .agrp[data-id=acme] .mrow').length === 20")
    assert len(fetched) == 2 and "offset=10" in fetched[1] and "provider=acme" in fetched[1]
    _group(page, "beta").locator("summary").click()
    beta = _text(_group(page, "beta").locator(".agh")) + " " + _text(_group(page, "beta").locator(".agl"))
    assert "Beta" in beta and "квота вичерпана до" in beta and "вичерпано до" in _text(_group(page, "beta").locator(".mrow").first)
    _group(page, "gone").locator("summary").click()
    assert "відмовлено:" in _text(_group(page, "gone").locator(".mrow").first)
    _fits(page)
    _shot(page, "all-models-%s-%s.png" % (size, scheme))

    # the filters ask the server again and live in the URL fragment
    page.locator("[data-af='available']").click()
    page.wait_for_function("location.hash.indexOf('available=1') > 0 && document.querySelector('[data-found]').textContent.indexOf('251') > 0")
    assert page.locator("[data-af='available']").get_attribute("aria-pressed") == "true" and len(fetched) == 3 and "available=1" in fetched[2]
    assert "доступна" in _text(page.locator("#allbox .mrow").first) and "відмовлено" not in _text(page.locator("#allbox"))
    assert page.locator("#allbox .agrp").count() == 1 and page.locator("[data-found]").inner_text().startswith("знайдено моделей: 251")
    page.locator("[data-af='active']").click()
    page.locator("[data-ac='free']").click()
    page.locator("[data-af='tools']").click()
    page.locator("[data-af='alias']").click()
    page.locator("[data-af='inuse']").click()
    page.wait_for_function("location.hash.indexOf('cost=free') > 0 && location.hash.indexOf('tools=1') > 0 && location.hash.indexOf('inuse=1') > 0")
    page.wait_for_function("document.querySelectorAll('#allbox .mname').length === 2")
    assert sorted(page.locator("#allbox .mname").all_inner_texts()) == ["m-bench", "m-free"], "filters combine"
    page.locator("select[data-amin]").select_option("70")
    page.wait_for_function("document.querySelectorAll('#allbox .mname').length === 1")
    assert page.locator("#allbox .mname").inner_text() == "m-bench" and "min_rating=70" in page.evaluate("location.hash")
    page.locator("select[data-asort]").select_option("latency")
    page.wait_for_function("location.hash.indexOf('sort=latency') > 0")
    page.locator("[data-aclear]").click()
    page.wait_for_function("location.hash === '#models' && document.querySelectorAll('#allbox .agrp').length === 3")
    assert page.locator("[data-aclear]").count() == 0
    page.locator(".aprov summary").click()
    page.locator("[data-ap='beta']").click()
    page.wait_for_function("location.hash.indexOf('provider=beta') > 0 && document.querySelectorAll('#allbox .agrp').length === 1")
    assert _group(page, "beta").count() == 1
    page.locator("[data-ap='gone']").click()
    page.wait_for_function("document.querySelectorAll('#allbox .agrp').length === 2")
    assert [g.get_attribute("data-id") for g in page.locator("#allbox .agrp").all()] == ["gone", "beta"], "providers are a multi-select"
    _fits(page)
    assert errors == []
    context.close()


@pytest.mark.parametrize("size", ["desk1440", "phone360"])
def test_a_link_with_the_filters_in_its_fragment_reopens_the_same_view(browser, review_server_live, size):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path, extra=244)
    context, page, errors, fetched = _page(browser, base_url, size, "light", fragment="#models&provider=acme,beta&cost=free&tools=1&min_rating=60&sort=latency")
    page.locator("#allbox .mrow").first.wait_for()
    assert page.locator("#allm").evaluate("el => el.open") is True and len(fetched) == 1
    assert "provider=acme,beta" in fetched[0] and "cost=free" in fetched[0] and "tools=1" in fetched[0] and "sort=latency" in fetched[0]
    assert page.locator("[data-af='tools']").get_attribute("aria-pressed") == "true"
    assert page.locator("[data-ac='free']").get_attribute("aria-pressed") == "true"
    assert page.locator("select[data-amin]").input_value() == "60" and page.locator("select[data-asort]").input_value() == "latency"
    assert page.locator(".aprov").evaluate("el => el.open") is True and page.locator("[data-ap='beta']").get_attribute("aria-pressed") == "true"
    assert sorted(page.locator("#allbox .mname").all_text_contents()) == ["b-top", "m-bench", "m-free"]
    assert errors == []
    context.close()


def test_the_card_has_a_link_into_the_table_and_no_fold_of_its_own(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    context, page, errors, fetched = _page(browser, base_url, "phone390", "dark")
    page.evaluate("document.querySelectorAll('.group,.prov').forEach(el => el.classList.add('open'))")
    assert page.locator("details[data-models]").count() == 0
    card = page.locator(".prov[data-id='acme']")
    assert re.search(r"моделі цього провайдера \(\d+\)", _text(card.locator(".mlink")))
    assert card.locator(".mlink").bounding_box()["height"] >= 43.5
    assert fetched == []
    card.locator(".mlink").click()
    page.locator("#allbox .mrow").first.wait_for()
    assert page.locator("#allm").evaluate("el => el.open") is True and "provider=acme" in fetched[0]
    assert page.locator("#allbox .agrp").count() == 1 and page.locator("[data-ap='acme']").get_attribute("aria-pressed") == "true"
    assert errors == []
    context.close()


def test_closing_and_reopening_the_fold_does_not_fetch_again_and_english_has_every_word(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    context, page, errors, fetched = _page(browser, base_url, "phone390", "dark", lang="en")
    page.locator("#allm-sum").click()
    page.locator("#allbox .mrow").first.wait_for()
    take = _text(page.locator("[data-take]"))
    assert "What to take now" in take and "m-bench" in take
    assert "Using the gateway from an IDE" in _text(page.locator("[data-conn]")) and "never shown here" in _text(page.locator("[data-conn]"))
    row = _text(_row(page, "acme", "m-bench"))
    assert "available" in row and "today 40 of 100 (40 %)" in row and "tools ✓ (through the gateway)" in row and "free" in row and "model: code-fb1" in row
    assert "not exposed on the gateway" in _text(_row(page, "acme", "m-unknown"))
    cyrillic = page.evaluate("Array.from(document.querySelectorAll('#allm *')).filter(n => n.childElementCount === 0 && /[а-яіїєґ]/i.test(n.textContent)).map(n => n.textContent)")
    assert cyrillic == [], "the English page carries no Ukrainian word of the table"
    page.locator("#allm-sum").click()
    assert page.locator("#allm").evaluate("el => el.open") is False
    page.locator("#allm-sum").click()
    assert page.locator("#allbox .mrow").count() >= 6 and len(fetched) == 1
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
    assert "безкоштовні моделі" in free and "252" in free, free             # 254 models, two of them (m-priced, m-paid-ok) priced
    assert "платні моделі" in paid and "вимкнено" in paid and paid.split(":")[1].strip().startswith("2 "), paid
    said_free, said_paid = _text(card.locator("[data-lanerec=free]")), _text(card.locator("[data-lanerec=paid]"))
    assert "рекомендовано" in said_free and "усі лінії" in said_free and "запасу вистачає" in said_free, said_free
    assert "лише остання надія" in said_paid and "серед найсильніших" in said_paid, said_paid
    assert page.evaluate("document.documentElement.scrollWidth") <= page.evaluate("window.innerWidth")
    assert errors == []
    context.close()
