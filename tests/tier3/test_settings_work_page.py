"""Tier 3: the "Робота" group on /settings, at a desk (1440) and on a phone (390, 360), in the light and the dark theme.

rig-panel-2026-10-04-settings-s01/s02/s03. Against the tier-2 review-server and the registry's scratch store: the group renders
first with its two controls (a three-way switch for the autodispatch mode, a stepper for rooms at once), says in one Ukrainian
line what each does, keeps AA contrast, 11 px text and 44 px targets, never scrolls sideways, asks once before the two
things that spend something, keeps the previous value for undo, and writes nothing until it is told to. Screenshots go to
$PANEL_SHOTS when it is set (digits of six or more are masked first: a chat id must not land in the repo).
"""
import json
import os

import pytest

SHOTS = os.environ.get("PANEL_SHOTS", "")
TAP = 43.5
VIEWS = ((1440, 900, "desk"), (390, 844, "phone"), (360, 780, "phone"))
SCHEMES = ("light", "dark")

SMALL_TARGETS = """() => { const out = [];
  document.querySelectorAll('[data-card=work] button, [data-card=work] summary, [data-card=work] input:not([type=hidden])').forEach(el => {
    const own = el.type === 'checkbox' && el.closest('label') ? el.closest('label') : el;   // a switch's tap target is its whole label
    const r = own.getBoundingClientRect(), s = getComputedStyle(el);
    if(!r.width || !r.height || s.visibility === 'hidden') return;
    if(r.height < %s || r.width < %s) out.push(el.tagName + '.' + el.className + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
  }); return out; }""" % (TAP, TAP)

SMALL_TEXT = """() => { const out = [];
  document.querySelectorAll('[data-card=work] *').forEach(el => {
    const own = Array.prototype.some.call(el.childNodes, n => n.nodeType === 3 && n.textContent.trim());
    const r = el.getBoundingClientRect();
    if(!own || !r.width || !r.height) return;
    const size = parseFloat(getComputedStyle(el).fontSize);
    if(size < 11) out.push(el.tagName + '.' + el.className + ' ' + size);
  }); return out; }"""

LOW_CONTRAST = """() => { const out = [];
  const parse = c => { const p = c.match(/[\\d.]+/g).map(Number); return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1}; };
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
                     return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const bgOf = el => { for(let n = el; n; n = n.parentElement){ const c = parse(getComputedStyle(n).backgroundColor);
                       if(c.a >= 1) return c; } return {r: 255, g: 255, b: 255, a: 1}; };
  document.querySelectorAll('[data-card=work] *').forEach(el => {
    const own = Array.prototype.some.call(el.childNodes, n => n.nodeType === 3 && n.textContent.trim());
    const r = el.getBoundingClientRect();
    if(!own || !r.width || !r.height || el.disabled) return;
    const fg = parse(getComputedStyle(el).color), bg = bgOf(el);
    const a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    if(ratio < 4.5) out.push(el.tagName + '.' + el.className + ' ' + ratio.toFixed(2) + ' ' + getComputedStyle(el).color);
  }); return out; }"""

MASK = """() => { const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while(walker.nextNode()) walker.currentNode.textContent = walker.currentNode.textContent.replace(/\\d{6,}/g, '######');
  document.querySelectorAll('[placeholder]').forEach(el => el.setAttribute('placeholder', el.getAttribute('placeholder').replace(/\\d{6,}/g, '######'))); }"""


def _stored():
    import rigcore.common.settings as registry
    with open(registry.STORE, encoding="utf-8") as handle:
        return json.load(handle)


def _page(browser, review_server_live, width, height, scheme):
    base_url, _token, rs, tmp_path = review_server_live
    rs.BRIDGE_STATE = str(tmp_path / "bridge" / "state.json")
    os.makedirs(tmp_path / "bridge", exist_ok=True)
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1, color_scheme=scheme)
    page = context.new_page()
    page.goto(base_url + "/settings", wait_until="networkidle", timeout=15000)
    page.wait_for_selector("[data-card=work] .seg:has(+ [data-key='dispatch.mode'])")
    return context, page


def _shot(page, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.evaluate(MASK)
        page.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=True)


def _checked(page):
    return page.eval_on_selector("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) [aria-checked=true]", "e => e.dataset.v")


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("width,height,kind", VIEWS)
def test_the_work_group_is_first_readable_and_fits_the_screen(browser, review_server_live, width, height, kind, scheme):
    context, page = _page(browser, review_server_live, width, height, scheme)
    dark = page.evaluate("(() => { const c = getComputedStyle(document.body).backgroundColor.match(/\\d+/g).map(Number); return c[0] + c[1] + c[2] < 300; })()")
    assert dark is (scheme == "dark"), "the page follows the system theme"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "no sideways scroll"
    cards = page.eval_on_selector_all("[data-card]", "els => els.map(e => e.dataset.card)")
    assert cards[0] == "work"
    assert page.locator("[data-card=work] h2").inner_text().startswith("Робота")
    labels = page.eval_on_selector_all("[data-card=work] .field > label", "els => els.map(e => e.textContent.trim())")
    # the registry's work group in the registry's order (2dad2083b put the dead-queue knobs after the mode, 2026-11-20): the mode first, the room count still there
    assert labels == _section_labels("work") and labels[0] == "Автозапуск задач" and "Кімнат одночасно" in labels, "the registry's work group, the mode first, no test-infrastructure knob"
    hints = page.eval_on_selector_all("[data-card=work] .field > .hint", "els => els.map(e => e.textContent.trim())")
    assert len(hints) >= 2 and "«Пробно» лише пише" in hints[0] and any("більше пам'яті й квоти" in hint for hint in hints[1:])
    assert page.eval_on_selector_all("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) button", "els => els.map(e => e.textContent.trim())") == ["вимк", "пробно", "увімк"]
    assert _checked(page) == "dry" and page.inner_text("[data-card=work] .stepper:has(+ [data-key='rooms.max_running']) output") == "2"
    if kind == "phone":
        assert page.evaluate(SMALL_TARGETS) == [], "every target is 44 px under a thumb"
    assert page.evaluate(SMALL_TEXT) == [], "nothing under 11 px"
    assert page.evaluate(LOW_CONTRAST) == [], "AA contrast, 4.5:1"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    _shot(page, "settings-%s-%s-%d" % (kind, scheme, width))
    context.close()


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_group_keeps_its_contrast_and_targets_after_a_change_shows_the_history_line(browser, review_server_live, scheme):
    context, page = _page(browser, review_server_live, 390, 844, scheme)
    page.click("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) [data-v=off]")
    page.click("#save")
    page.wait_for_selector("[data-card=work] .hist [data-undo]")
    assert "змінено: Автозапуск задач: пробно → вимк" in page.inner_text("[data-card=work] .hist")
    assert "панель" in page.inner_text("[data-card=work] .hist")
    assert page.evaluate(SMALL_TARGETS) == [] and page.evaluate(SMALL_TEXT) == [] and page.evaluate(LOW_CONTRAST) == []
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    context.close()


# ------------------------------------------------------------------------------------------------ the mode

def test_picking_a_mode_changes_nothing_until_saved_and_dry_and_off_do_not_ask(browser, review_server_live):
    context, page = _page(browser, review_server_live, 390, 844, "dark")
    page.click("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) [data-v=off]")
    assert _checked(page) == "off" and "1" in page.inner_text("#dirtycount")
    assert not os.path.exists(_registry_path())
    page.click("#save")
    page.wait_for_function("document.getElementById('said').textContent.indexOf('збережено') >= 0")
    assert page.locator("dialog.ask").count() == 0 and _stored()["dispatch.mode"] == "off"
    page.click("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) [data-v=dry]")
    page.click("#save")
    page.wait_for_function("document.querySelectorAll('[data-card=work] .hist').length && document.querySelector('[data-card=work] .hist').textContent.indexOf('вимк → пробно') >= 0")
    assert page.locator("dialog.ask").count() == 0 and _stored()["dispatch.mode"] == "dry"
    context.close()


def _registry_path():
    import rigcore.common.settings as registry
    return registry.STORE


def test_switching_on_asks_once_in_one_sentence_and_cancel_leaves_it_unchanged(browser, review_server_live):
    context, page = _page(browser, review_server_live, 390, 844, "dark")
    page.click("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) [data-v=on]")
    page.click("#save")
    page.wait_for_selector("dialog.ask[open]")
    assert "Кімнати почнуть працювати й витрачати квоту. Увімкнути?" in page.inner_text("dialog.ask .what")
    assert page.evaluate("Array.from(document.querySelectorAll('dialog.ask button')).every(b => b.getBoundingClientRect().height >= 43.5)")
    _shot(page, "settings-ask-dark-390")
    page.click("dialog.ask button[value=no]")
    page.wait_for_function("!document.querySelector('dialog.ask')")
    assert _checked(page) == "dry" and not os.path.exists(_registry_path())
    # The count is redrawn after the dialog closes, not with it: wait for it (an instant read failed 2 runs in 4 on 109).
    page.wait_for_function("document.getElementById('dirtycount').textContent === ''", timeout=5000)
    page.click("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) [data-v=on]")
    page.click("#save")
    page.wait_for_selector("dialog.ask[open]")
    page.click("dialog.ask button[value=yes]")
    page.wait_for_function("document.getElementById('said').textContent.indexOf('збережено') >= 0")
    assert _stored()["dispatch.mode"] == "on" and _checked(page) == "on"
    context.close()


def test_the_history_line_names_who_and_when_and_one_tap_restores_the_previous_mode(browser, review_server_live):
    context, page = _page(browser, review_server_live, 390, 844, "light")
    page.click("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) [data-v=off]")
    page.click("#save")
    page.wait_for_selector("[data-card=work] .hist [data-undo]")
    line = page.inner_text("[data-card=work] .hist")
    assert "сьогодні" in line and "панель" in line and "повернути" in line
    page.click("[data-card=work] .hist [data-undo]")
    page.wait_for_function("document.querySelector('[data-card=work] .seg:has(+ [data-key=\"dispatch.mode\"]) [aria-checked=true]').dataset.v === 'dry'")
    assert _stored()["dispatch.mode"] == "dry" and [e["now"] for e in _stored()["history"]] == ["off", "dry"]
    assert "вимк → пробно" in page.inner_text("[data-card=work] .hist")
    context.close()


# ------------------------------------------------------------------------------------------------ the limit

def test_the_stepper_stays_in_one_to_four_and_asks_only_above_two(browser, review_server_live):
    context, page = _page(browser, review_server_live, 390, 844, "dark")
    plus, minus = "[data-card=work] .stepper:has(+ [data-key='rooms.max_running']) [data-step='1']", "[data-card=work] .stepper:has(+ [data-key='rooms.max_running']) [data-step='-1']"
    page.click(plus)
    page.click(plus)
    assert page.inner_text("[data-card=work] .stepper:has(+ [data-key='rooms.max_running']) output") == "4" and page.is_disabled(plus)
    page.click(minus)
    page.click("#save")
    page.wait_for_selector("dialog.ask[open]")
    assert "Дозволити 3?" in page.inner_text("dialog.ask .what") and "більше пам'яті на 109" in page.inner_text("dialog.ask .what")
    page.click("dialog.ask button[value=no]")
    page.wait_for_function("!document.querySelector('dialog.ask')")
    assert page.inner_text("[data-card=work] .stepper:has(+ [data-key='rooms.max_running']) output") == "2" and not os.path.exists(_registry_path())
    page.click(minus)
    assert page.inner_text("[data-card=work] .stepper:has(+ [data-key='rooms.max_running']) output") == "1" and page.is_disabled(minus)
    page.click("#save")
    page.wait_for_function("document.getElementById('said').textContent.indexOf('збережено') >= 0")
    assert page.locator("dialog.ask").count() == 0 and _stored()["rooms.max_running"] == 1
    context.close()


def test_the_work_group_survives_a_language_switch_with_an_unsaved_choice(browser, review_server_live):
    context, page = _page(browser, review_server_live, 390, 844, "dark")
    page.click("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) [data-v=off]")
    page.click("[data-card=work] .stepper:has(+ [data-key='rooms.max_running']) [data-step='-1']")
    page.evaluate("toggleLang()")
    page.wait_for_timeout(600)
    assert _checked(page) == "off" and page.inner_text("[data-card=work] .stepper:has(+ [data-key='rooms.max_running']) output") == "1"
    assert page.locator("[data-card=work] h2").inner_text().startswith("Work")
    assert page.eval_on_selector_all("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) button", "els => els.map(e => e.textContent.trim())") == ["off", "dry run", "on"]
    context.close()


def test_cancel_puts_both_controls_back(browser, review_server_live):
    context, page = _page(browser, review_server_live, 360, 780, "light")
    page.click("[data-card=work] .seg:has(+ [data-key='dispatch.mode']) [data-v=on]")
    page.click("[data-card=work] .stepper:has(+ [data-key='rooms.max_running']) [data-step='1']")
    page.click("#cancel")
    assert _checked(page) == "dry" and page.inner_text("[data-card=work] .stepper:has(+ [data-key='rooms.max_running']) output") == "2"
    assert page.inner_text("#dirtycount") == "" and not os.path.exists(_registry_path())
    context.close()


def test_the_link_from_the_now_page_opens_the_group(browser, review_server_live):
    """The Now page says where the switch is with a link to /settings#work, not a path to a file."""
    base_url, _token, rs, tmp_path = review_server_live
    context = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
    page = context.new_page()
    page.goto(base_url + "/settings#work", wait_until="networkidle", timeout=15000)
    page.wait_for_selector("[data-card=work] .seg:has(+ [data-key='dispatch.mode'])")
    assert page.evaluate("(() => { const r = document.querySelector('[data-card=work]').getBoundingClientRect(); return r.top >= 0 && r.top < 300; })()")
    context.close()


def _section_labels(section):
    import rigcore.common.settings as registry
    return [item.uk for item in registry.SETTINGS if item.page.get("section") == section]


def test_work_holds_what_the_owner_decides_and_the_test_slot_knobs_sit_in_their_own_operator_card(browser, review_server_live):
    """Settings are grouped by what the owner decides: test-infrastructure knobs are the operator's, never in "Робота"."""
    context, page = _page(browser, review_server_live, 390, 844, "light")
    work = page.eval_on_selector_all("[data-card=work] .field > label", "els => els.map(e => e.textContent.trim())")
    assert work == _section_labels("work") and work[0] == "Автозапуск задач" and "Кімнат одночасно" in work
    operator = page.eval_on_selector_all("[data-card=operator] .field > label", "els => els.map(e => e.textContent.trim())")
    assert operator == _section_labels("operator") and len(operator) >= 2
    assert page.locator("[data-card=operator] h2").inner_text().startswith("Оператор")
    cards = page.eval_on_selector_all("[data-card]", "els => els.map(e => e.dataset.card)")
    assert cards.index("operator") > cards.index("work"), "the owner's card comes first"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "no sideways scroll"
    small = page.evaluate(SMALL_TARGETS.replace("[data-card=work]", "[data-card=operator]"))
    assert small == [], "every operator target is 44 px under a thumb: %s" % small
    context.close()
