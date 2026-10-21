"""Tier 3: the IDE key block of /providers ("connect your IDE") in a real browser, in Ukrainian and English, on a desk and a phone.

The fixtures of the models table (tests/tier2/test_all_models_api.py) and an in-memory gateway (tests/idekey_gateway.py) wired in as `room_keys`.
What it holds the block to:
  - with no key it says so, offers a limit already filled in (the house 2.00) and one `create`; the master-key sentence is still there;
  - after `create` the key is a mask and the full value is nowhere in the page until `show`; `hide` takes it away again; `copy` puts the value
    on the clipboard without showing it;
  - the limit is edited and saved (the gateway gets it), the spend of the window and its reset are said in words, a used-up limit says so;
  - `reissue` asks first, says the old key stops at once, and the old key is dead at the gateway afterwards;
  - a key the gateway has but this host holds no value for says so and cannot be shown; a gateway that does not answer is said in words;
  - every target is 44 px and nothing scrolls sideways.
"""
import importlib.util
import os
import re
import types

import pytest

import idekey_gateway
import rigcore.panel.idekey as idekey

_API_TEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tier2", "test_all_models_api.py")
_spec = importlib.util.spec_from_file_location("rig_tests_tier2_all_models_for_ide", _API_TEST)
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

SIZES = {"desk": (1440, 900, False), "phone": (390, 844, True)}
WORDS = {
    "uk": {"head": "Ключ для IDE", "none": "ключа для IDE ще немає", "create": "створити ключ", "show": "показати", "hide": "сховати",
           "spent": "витрачено за цю добу: $1.25 з $3.50", "over": "вичерпано", "unkept": "не зберігає його значення", "master": "головний ключ шлюзу тут ніколи не показується",
           "ask": "Старий ключ перестане працювати одразу", "fail": "ключ для IDE:"},
    "en": {"head": "IDE key", "none": "there is no IDE key yet", "create": "create the key", "show": "show", "hide": "hide",
           "spent": "spent in this 24 h window: $1.25 of $3.50", "over": "used up", "unkept": "does not keep its value", "master": "master gateway key is never shown here",
           "ask": "The old key stops working at once", "fail": "IDE key:"},
}
DIALOG_YES = "dialog.ask[open] button[value=yes]"


def _text(locator):
    return re.sub(r"\s+", " ", locator.inner_text()).strip()


@pytest.fixture
def world(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    api.serve_models(rs, tmp_path)
    gateway = idekey_gateway.Gateway()
    rs.room_keys = types.SimpleNamespace(call=gateway.call, token=gateway.token)
    return base_url, rs, gateway


def _open(browser, base_url, lang, size="desk"):
    width, height, mobile = SIZES[size]
    context = browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark", is_mobile=mobile, has_touch=mobile)
    context.add_init_script("localStorage.setItem('reviewLang', '%s')" % lang)
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=20000)
    page.locator("#allm-sum").click()
    page.locator("[data-ide] .row").first.wait_for()
    return context, page, errors


def _settled(page):
    """The block has its status (not the loading line)."""
    page.wait_for_function("document.querySelector('[data-ide-none],[data-ide-key],[data-ide-unkept],[data-ide-err],.ide .err')")


def _fits(page, phone):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "nothing scrolls sideways"
    small = page.evaluate("""() => Array.from(document.querySelectorAll('[data-ide] button, [data-ide] input'))
                             .filter(n => n.offsetParent !== null && n.getBoundingClientRect().height < 43.5).map(n => n.outerHTML.slice(0, 60))""")
    assert small == [], small


@pytest.mark.parametrize("lang", ["uk", "en"])
@pytest.mark.parametrize("size", ["desk", "phone"])
def test_with_no_key_the_block_offers_a_filled_in_limit_and_one_create(browser, world, lang, size):
    base_url, rs, gateway = world
    context, page, errors = _open(browser, base_url, lang, size)
    _settled(page)
    block = _text(page.locator("[data-ide]"))
    words = WORDS[lang]
    assert words["head"] in block and words["none"] in block
    assert page.locator("[data-ide-limit]").input_value() == "2" and page.locator("[data-ide-rpm]").input_value() == "30"
    assert {"uk": "запитів на хвилину", "en": "requests per minute"}[lang] in block
    assert page.locator("[data-ide-create]").count() == 1 and words["create"] in _text(page.locator("[data-ide-create]"))
    assert page.locator("[data-ide-key], [data-ide-reissue], [data-ide-show]").count() == 0
    assert words["master"] in _text(page.locator("[data-conn]"))
    _fits(page, size == "phone")
    assert not errors, errors
    context.close()


@pytest.mark.parametrize("lang", ["uk", "en"])
def test_create_shows_a_mask_and_the_value_only_on_show_and_copy_does_not_show_it(browser, world, lang):
    base_url, rs, gateway = world
    words = WORDS[lang]
    context, page, errors = _open(browser, base_url, lang)
    _settled(page)
    page.fill("[data-ide-limit]", "3.5")
    page.fill("[data-ide-rpm]", "12")
    page.click("[data-ide-create]")
    page.wait_for_selector("[data-ide-key]")
    value = idekey.stored(rs.STATE_DIR)
    assert gateway.alias("rig-ide")["max_budget"] == 3.5 and gateway.alias("rig-ide")["rpm_limit"] == 12 and gateway.knows(value)
    mask = page.locator("[data-ide-key]").inner_text()
    assert re.fullmatch(r"sk-•{8}.{4}", mask) and mask.endswith(value[-4:])
    assert value not in page.content(), "the value is nowhere in the page before it is asked for"
    page.click("[data-ide-copy]")
    page.wait_for_function("navigator.clipboard.readText().then(t => t.startsWith('sk-'))")
    assert page.evaluate("navigator.clipboard.readText()") == value
    assert value not in page.content(), "copy does not show the key"
    page.click("[data-ide-show]")
    page.wait_for_function("document.querySelector('[data-ide-key]').textContent.startsWith('sk-') && !document.querySelector('[data-ide-key]').textContent.includes('•')")
    assert page.locator("[data-ide-key]").inner_text() == value and words["hide"] in _text(page.locator("[data-ide-show]"))
    page.click("[data-ide-show]")
    page.wait_for_function("document.querySelector('[data-ide-key]').textContent.includes('•')")
    assert value not in page.content() and words["show"] in _text(page.locator("[data-ide-show]"))
    assert not errors, errors
    context.close()


@pytest.mark.parametrize("lang", ["uk", "en"])
def test_the_limit_is_saved_and_the_spend_and_a_used_up_limit_are_said_in_words(browser, world, lang):
    base_url, rs, gateway = world
    words = WORDS[lang]
    gateway.add("rig-ide", spend=1.25, max_budget=2.0)
    context, page, errors = _open(browser, base_url, lang)
    _settled(page)
    assert words["unkept"] in _text(page.locator("[data-ide]")), "no value kept here: it cannot be shown"
    assert page.locator("[data-ide-show], [data-ide-copy]").count() == 0 and page.locator("[data-ide-reissue]").count() == 1
    page.fill("[data-ide-limit]", "3.5")
    page.fill("[data-ide-rpm]", "45")
    page.click("[data-ide-save]")
    page.wait_for_function("document.querySelector('[data-ide-spent]').textContent.includes('3.50')")
    assert gateway.alias("rig-ide")["max_budget"] == 3.5 and gateway.alias("rig-ide")["rpm_limit"] == 45
    assert words["spent"] in _text(page.locator("[data-ide-spent]")) and page.locator("[data-ide-rpm]").input_value() == "45"
    gateway.alias("rig-ide")["spend"] = 3.5
    page.reload(wait_until="networkidle")
    page.locator("#allm-sum").click()
    page.wait_for_selector("[data-ide-spent]")
    assert words["over"] in _text(page.locator("[data-ide-spent]"))
    assert not errors, errors
    context.close()


@pytest.mark.parametrize("lang", ["uk", "en"])
def test_reissue_asks_first_then_the_old_key_is_dead_and_the_new_one_is_masked(browser, world, lang):
    base_url, rs, gateway = world
    words = WORDS[lang]
    context, page, errors = _open(browser, base_url, lang)
    _settled(page)
    page.click("[data-ide-create]")
    page.wait_for_selector("[data-ide-reissue]")
    old = idekey.stored(rs.STATE_DIR)
    page.click("[data-ide-reissue]")
    page.wait_for_selector("dialog.ask[open]")
    assert words["ask"] in _text(page.locator("dialog.ask .what"))
    page.click("dialog.ask button[value=no]")
    page.wait_for_function("!document.querySelector('dialog.ask')")
    assert gateway.knows(old) and idekey.stored(rs.STATE_DIR) == old, "cancel changes nothing"
    page.click("[data-ide-reissue]")
    page.click(DIALOG_YES)
    page.wait_for_function("document.querySelector('[data-ide-key]') && !document.querySelector('dialog.ask')")
    page.wait_for_function("(old) => !document.querySelector('[data-ide-key]').textContent.endsWith(old)", arg=old[-4:])
    new = idekey.stored(rs.STATE_DIR)
    assert new != old and not gateway.knows(old) and gateway.knows(new)
    assert page.locator("[data-ide-key]").inner_text().endswith(new[-4:]) and new not in page.content()
    assert not errors, errors
    context.close()


@pytest.mark.parametrize("lang", ["uk", "en"])
def test_a_gateway_that_does_not_answer_is_said_in_words_and_nothing_breaks(browser, world, lang):
    base_url, rs, gateway = world
    gateway.refuse["/key/list"] = "GET /key/list -> connection refused"
    context, page, errors = _open(browser, base_url, lang)
    _settled(page)
    text = _text(page.locator("[data-ide]"))
    assert WORDS[lang]["fail"] in text and "connection refused" in text
    assert page.locator("#allbox tr.mr").count() > 0, "the models table beside it is untouched"
    _fits(page, False)
    assert not errors, errors
    context.close()
