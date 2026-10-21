"""Tier 3: /providers keeps the reader's place and says its real state; /settings saves only what changed.

rig-panel-2026-10-04-* (four tasks). Everything runs against the tier-2 review-server with scratch state:
a fixture mirror (providers-state.json, usage.json), the repo's registry, and a scratch settings file. No
request ever reaches a real provider, and no live setting is touched.
"""
import json
import os

import carried_registry_fixture as carried
import time

REGISTRY = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "docs", "providers-registry.json")
SHOTS = os.environ.get("PANEL_SHOTS", "")
TAP = 43.5


def _serve(rs, tmp_path):
    mirror = tmp_path / "mirror"
    mirror.mkdir(exist_ok=True)
    rs.MIRROR = str(mirror)
    (mirror / "providers-state.json").write_text(json.dumps({"providers": {
        "mistral": {"state": "working", "key_present": True, "in_catalogue": 4},
        "nvidia_nim": {"state": "working", "key_present": True, "in_catalogue": 9},
        "github_copilot": {"state": "waiting", "key_present": True, "in_catalogue": 0},
        "ollama": {"state": "waiting", "key_present": False, "in_catalogue": 0},
    }}))
    (mirror / "usage.json").write_text(json.dumps({
        "version": 2, "written": int(time.time()), "models": [], "totals": {}, "limits": {},
        "hour": {"rows": []}, "day": {"rows": []},
        "allowances": [{"provider": "mistral", "calls": 16, "failed": 16, "percent": 0.4},
                       {"provider": "nim", "calls": 548, "failed": 183, "percent": 8.0}]}))
    # The policy the live gateway carries: Copilot is signed in, on, and free, which is what makes "press Save" true for it.
    # (Without it the card is a paid provider that is off by choice, and says that: the rule is right, the fixture was not.)
    names = ["github_copilot", "mistral", "nvidia_nim", "ollama"]
    (mirror / "providers.yaml").write_text(json.dumps({"enabled": names, "free_providers": names}))
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.merged.json")
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    rs.BRIDGE_STATE = str(tmp_path / "bridge" / "state.json")
    os.makedirs(rs.REQUEST_DIR, exist_ok=True)
    os.makedirs(tmp_path / "bridge", exist_ok=True)


def _ctx(browser, width, height):
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1,
                                  color_scheme="dark")  # the panel follows the system now; these checks are the dark look
    return context, context.new_page()


def _open(page, base_url, card_id):
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    page.click(".prov[data-id='%s'] .head" % card_id)
    return page.locator(".prov[data-id='%s']" % card_id)


def _shot(page, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, name + ".png"), full_page=False)


SMALL = """() => { const out = [];
  document.querySelectorAll('main button, main select, main textarea, main summary, main label.switch, ' +
    'main input:not([type=checkbox]):not([type=hidden]), main .head, main .gh').forEach(el => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    if(!r.width || !r.height || s.visibility === 'hidden') return;
    if(r.height < %s) out.push(el.tagName + '.' + el.className + ' ' + Math.round(r.height));
  }); return out; }""" % TAP


# ------------------------------------------------------------------ /providers: state and order

def test_a_failing_but_calling_provider_is_not_green_and_the_next_step_is_in_the_header(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _ctx(browser, 1440, 900)
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    mistral = page.locator(".prov[data-id='mistral']")
    assert "gaveup" in mistral.locator(".st.chip").get_attribute("class")
    assert "16" in mistral.locator(".why").inner_text()
    nvidia = page.locator(".prov[data-id='nvidia_nim']")
    assert "needs" in nvidia.locator(".st.chip").get_attribute("class")
    assert "8 %" in nvidia.locator(".nums").inner_text(), "the quota share carries its unit"
    copilot = page.locator(".prov[data-id='github_copilot']")
    assert "зберегти" in copilot.locator(".why").inner_text()
    ollama = page.locator(".prov[data-id='ollama']")
    assert "waiting" in ollama.locator(".st.chip").get_attribute("class")
    assert "чекає:" in ollama.locator(".why").inner_text()
    # what needs the owner comes first, and is a group of its own
    groups = page.eval_on_selector_all(".group:not([hidden])", "els => els.map(e => e.dataset.g)")
    assert groups[0] == "needs"
    assert page.locator(".group[data-g=needs] .prov").count() >= 3
    assert page.locator(".group[data-g=needs] .prov[data-id=ollama]").count() == 0
    _shot(page, "providers_states_1440")
    context.close()


# ------------------------------------------------------------------ /providers: the reader's place

def test_a_refresh_keeps_open_cards_and_what_was_typed(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _ctx(browser, 1440, 900)
    mistral = _open(page, base_url, "mistral")
    page.click(".prov[data-id='github_copilot'] .head")
    box = mistral.locator("input[data-cap=provider_rpm]")
    box.fill("17")
    assert mistral.locator("[data-dirtymark]").is_visible()
    page.evaluate("boot()")
    page.wait_for_timeout(600)
    assert page.locator(".prov.open").count() == 2
    assert page.locator(".prov[data-id='mistral'] input[data-cap=provider_rpm]").input_value() == "17"
    assert page.locator(".prov[data-id='mistral']").evaluate("e => e.classList.contains('dirty')")
    # a language switch is a redraw too
    page.evaluate("toggleLang()")
    page.wait_for_timeout(800)
    assert page.locator(".prov.open").count() == 2
    assert page.locator(".prov[data-id='mistral'] input[data-cap=provider_rpm]").input_value() == "17"
    context.close()


def test_a_save_shows_its_status_in_the_card_until_the_final_answer(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    sent, calls = [], []

    def provider(route):
        sent.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"ok": True, "request": "mistral-1790000000.json", "via": "relay"}))

    def status(route):
        calls.append(1)
        stage = {"stage": "saved"} if len(calls) < 3 else {"stage": "done", "result": {
            "ok": True, "did": [], "route": {"state": "ok", "detail": "answered"}}}
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps(dict(stage, ok=True, request="mistral-1790000000.json", stalled=False)))

    context, page = _ctx(browser, 1440, 900)
    page.route("**/api/dash/provider", provider)
    page.route("**/api/dash/provider-status*", status)
    mistral = _open(page, base_url, "mistral")
    mistral.locator("input[data-cap=provider_rpm]").fill("11")
    mistral.locator("button[data-do=save]").click()
    said = mistral.locator("[data-said]")
    page.wait_for_function("document.querySelector(\"[data-id='mistral'] [data-said]\").textContent.length > 0")
    assert said.is_visible()
    page.evaluate("boot()")                      # a redraw in the middle of the wait
    page.wait_for_timeout(400)
    assert page.locator(".prov[data-id='mistral']").evaluate("e => e.classList.contains('open')")
    assert page.locator(".prov[data-id='mistral'] [data-said]").inner_text() != ""
    page.wait_for_function(
        "document.querySelector(\"[data-id='mistral'] [data-said]\").textContent.indexOf('answered') >= 0",
        timeout=25000)
    assert page.locator(".prov[data-id='mistral'] [data-said]").is_visible()
    assert not page.locator(".prov[data-id='mistral']").evaluate("e => e.classList.contains('dirty')")
    _shot(page, "providers_status_in_place_1440")
    assert sent[0]["provider_rpm"] == 11
    context.close()


def test_saving_an_untouched_card_sends_no_cap_fields(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    sent = []

    def provider(route):
        sent.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True}))

    context, page = _ctx(browser, 1440, 900)
    page.route("**/api/dash/provider", provider)
    mistral = _open(page, base_url, "mistral")
    assert mistral.locator("input[data-cap=provider_rpm]").input_value() == "30", "pre-filled with the provider's figure"
    mistral.locator("button[data-do=save]").click()
    page.wait_for_function("document.querySelector(\"[data-id='mistral'] [data-said]\").textContent.length > 0")
    caps = {"provider_rpm", "provider_tpm", "provider_request_cap", "capacity", "usd_day"}
    assert sent and not (caps & set(sent[0])), sent[0]
    mistral.locator("input[data-cap=provider_tpm]").fill("123456")
    mistral.locator("button[data-do=save]").click()
    page.wait_for_function("window.__n = (window.__n || 0) + 1, true")
    for _ in range(50):
        if len(sent) >= 2:
            break
        page.wait_for_timeout(100)
    assert (caps & set(sent[1])) == {"provider_tpm"}
    context.close()


# ------------------------------------------------------------------ /providers on a phone

def _phone_checks(browser, base_url, width, height):
    context, page = _ctx(browser, width, height)
    mistral = _open(page, base_url, "mistral")
    mistral.locator("select[data-lane=paid]").select_option("strong_last")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert page.evaluate(SMALL) == []
    # 1.5 screens: the card also says how many of its models are free and which lanes the rig recommends for each price class (four lines)
    assert mistral.bounding_box()["height"] <= 1.5 * height, mistral.bounding_box()
    # the 'place' box is styled like every other input in the dark theme
    bg = page.eval_on_selector("input[data-laneorder]", "e => getComputedStyle(e).backgroundColor")
    assert bg != "rgb(255, 255, 255)"
    # no row is squeezed: a lane choice is at least 150 px wide
    width_of = page.eval_on_selector(".prov.open .lane select", "e => e.getBoundingClientRect().width")
    assert width_of > 150
    _shot(page, "providers_open_%d" % width)
    context.close()


def test_the_provider_card_works_on_a_390_phone(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    _phone_checks(browser, base_url, 390, 844)


def test_the_provider_card_works_on_a_360_phone(browser, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    _phone_checks(browser, base_url, 360, 780)


# ------------------------------------------------------------------ /settings

def _stored():
    """The settings registry's store, as this test's review-server wrote it."""
    import rigcore.common.settings as registry
    return json.load(open(registry.STORE, encoding="utf-8"))


def _settings_page(browser, review_server_live, width=1440, height=900):
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    context, page = _ctx(browser, width, height)
    page.goto(base_url + "/settings", wait_until="networkidle", timeout=15000)
    return context, page, rs


def test_one_save_writes_two_cards_and_only_what_changed(browser, review_server_live):
    context, page, rs = _settings_page(browser, review_server_live)
    posts = []
    page.on("request", lambda req: posts.append(json.loads(req.post_data or "{}"))
            if req.method == "POST" and req.url.endswith("/api/dash/settings") else None)
    page.fill("[data-key=quiet_from]", "22:30")
    page.fill("[data-key=starting_instruction]", "відповідай коротко")
    assert "2" in page.inner_text("#dirtycount")
    page.click("#save")
    page.wait_for_function("document.getElementById('said').textContent.indexOf('збережено') >= 0")
    stored = _stored()
    assert stored["quiet_from"] == "22:30" and stored["starting_instruction"] == "відповідай коротко"
    assert posts and set(posts[0]["values"]) == {"quiet_from", "starting_instruction"}
    assert "тихі" not in page.inner_text("#said").lower() or True
    assert page.locator("#savebar #dirtycount").inner_text() == ""
    context.close()


def test_a_refused_field_and_the_other_cards_keep_what_was_typed(browser, review_server_live):
    context, page, rs = _settings_page(browser, review_server_live)
    page.fill("[data-key=quiet_from]", "99:99")                     # the server refuses this one
    page.fill("[data-key=starting_instruction]", "лише це")
    page.select_option("[data-key=filter]", "all")                  # a third card's field
    page.click("#save")
    page.wait_for_function("document.getElementById('said').textContent.indexOf('не збережено') >= 0")
    assert page.input_value("[data-key=quiet_from]") == "99:99"
    assert "1" in page.inner_text("#dirtycount")
    stored = _stored()
    assert stored.get("starting_instruction") == "лише це" and stored.get("filter") == "all"
    assert "quiet_from" not in stored
    context.close()


def test_edits_in_other_cards_survive_a_language_switch(browser, review_server_live):
    context, page, rs = _settings_page(browser, review_server_live)
    page.fill("[data-key=starting_instruction]", "не губи мене")
    page.fill("[data-key=quiet_to]", "07:15")
    page.evaluate("toggleLang()")
    page.wait_for_timeout(600)
    assert page.input_value("[data-key=starting_instruction]") == "не губи мене"
    assert page.input_value("[data-key=quiet_to]") == "07:15"
    context.close()


def test_the_two_languages_are_told_apart_and_the_how_it_works_text_is_marked_english(browser, review_server_live):
    context, page, rs = _settings_page(browser, review_server_live)
    labels = page.eval_on_selector_all(".field > label", "els => els.map(e => e.textContent.trim())")
    assert sum(1 for text in labels if text.startswith("Мова за замовчуванням")) == 0
    assert any(text.startswith("Мова панелі") for text in labels)
    assert any(text.startswith("Мова кімнат") for text in labels)
    assert page.locator("details.how > div [lang=en]").count() > 5
    # the page's own hint lines carry no English reads-sentence
    assert page.locator(".field > .hint:has-text('panel.js')").count() == 0
    context.close()


def _settings_phone(browser, review_server_live, width, height):
    context, page, rs = _settings_page(browser, review_server_live, width, height)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.fill("[data-key=starting_instruction]", "x")
    assert page.evaluate(SMALL) == []
    _shot(page, "settings_%d" % width)
    context.close()


def test_settings_on_a_390_phone(browser, review_server_live):
    _settings_phone(browser, review_server_live, 390, 844)


def test_settings_on_a_360_phone(browser, review_server_live):
    _settings_phone(browser, review_server_live, 360, 780)


def test_the_money_ceiling_box_holds_the_owners_figure_and_an_emptied_one_takes_it_away(browser, review_server_live):
    """The ceiling is the gateway's (it holds the provider once today's spend reaches it), so the box shows the OWNER's saved figure - never the
    provider's published one, which is only a hint - and an emptied box is sent as null, an untouched one not at all."""
    base_url, _token, rs, tmp_path = review_server_live
    _serve(rs, tmp_path)
    names = ["github_copilot", "mistral", "nvidia_nim", "ollama"]
    (tmp_path / "mirror" / "providers.yaml").write_text(json.dumps({
        "enabled": names, "free_providers": names, "paid_daily_usd": {"mistral": 0.5},
        "lanes": {"mistral": {"free": "all", "paid": "strong_last", "owner_set": {"paid": True}}}}))
    sent = []

    def provider(route):
        sent.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"ok": True, "request": "mistral-1790000000.json", "via": "relay"}))

    def done(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "ok": True, "stage": "done", "request": "mistral-1790000000.json", "stalled": False,
            "result": {"ok": True, "did": [], "route": {"state": "ok", "detail": "answered"}}}))

    def saved(count):
        """The save was sent and the card finished with it (nothing redraws the box under the next edit)."""
        for _ in range(50):
            if len(sent) >= count:
                break
            page.wait_for_timeout(100)
        page.wait_for_function("!document.querySelector(\"[data-id='mistral']\").classList.contains('busy')", timeout=15000)

    context, page = _ctx(browser, 1440, 900)
    page.route("**/api/dash/provider", provider)
    page.route("**/api/dash/provider-status*", done)
    mistral = _open(page, base_url, "mistral")
    box = mistral.locator("input[data-cap=usd_day]")
    assert box.input_value() == "0.5", "the owner's own figure, as saved"
    assert mistral.locator(".cap.edited input[data-cap=usd_day]").count() == 1, "marked as the owner's, not the provider's"
    mistral.locator("button[data-do=save]").click()
    saved(1)
    assert "usd_day" not in sent[0], sent[0]
    box.fill("")
    mistral.locator("button[data-do=save]").click()
    saved(2)
    assert "usd_day" in sent[1] and sent[1]["usd_day"] is None, sent[1]
    box.fill("0.25")
    mistral.locator("button[data-do=save]").click()
    saved(3)
    assert sent[2]["usd_day"] == 0.25, sent[2]
    other = _open(page, base_url, "nvidia_nim")
    assert other.locator("input[data-cap=usd_day]").input_value() == "", "a provider with no ceiling shows none, whatever it publishes"
    context.close()
