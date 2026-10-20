"""Tier 3: the /providers card defects an independent audit measured on the live page (2026-10-05), drawn in the browser.

A subscription says its models are PREPAID and that the paid switch is the subscription (not "free, always available");
the switch's hint follows the switch; a card the plan routes says what turned it on; a keyless local runtime is filed where its
head says it is; a plan exclusion no quota explains is the card's reason; Save is not advised once discovery came back empty.
"""
import json
import time

import conftest  # noqa: F401
import test_provider_and_settings_pages as prov


def _world(tmp_path, paid_on):
    """OpenCode-like subscription with two models the catalogue stamps `free`, a local runtime the gateway calls not_added, a provider
    the plan excludes for want of a tool-calling model (its error is a monthly trial limit), and one whose discovery listed nothing."""
    mirror = tmp_path / "mirror"
    now = int(time.time())
    (mirror / "providers-state.json").write_text(json.dumps({"written": now, "providers": {
        "opencode": {"state": "working", "key_present": True, "in_catalogue": 2},
        "lmstudio": {"state": "not_added", "key_present": True, "in_catalogue": 0},
        "cohere": {"state": "failing", "key_present": True, "in_catalogue": 35, "calls": 0, "failed": 0,
                   "last_error": "HTTP 429 - You are using a Trial key, which is limited to 1000 API calls / month."},
        "sambanova": {"state": "waiting", "key_present": True, "in_catalogue": 0}}}))
    names = ["cohere", "sambanova"]
    (mirror / "providers.yaml").write_text(json.dumps({"enabled": names, "free_providers": names, "paid": {"opencode-go": paid_on}}))
    (mirror / "model-catalog.json").write_text(json.dumps({"models": {
        "opencode-go": [{"id": "a", "free": True}, {"id": "b", "free": True}]}}))
    lanes = {"plan": ["plan"]} if paid_on else {}
    (mirror / "plan-membership.json").write_text(json.dumps({"written": now, "providers": {
        "opencode-go": {"lanes": lanes, "why_none": None if lanes else {"code": "not_enabled", "vars": {}}},
        "cohere": {"lanes": {}, "why_none": {"code": "no_eligible_model", "vars": {"n": 35, "reason": "tool calling is not shown"}}}}}))
    (tmp_path / "requests" / "sambanova-1.result.json").write_text(json.dumps({
        "action": "apply", "provider": "sambanova", "ok": True, "did": ["route check: HTTP 200", "discovery: the endpoint lists no models"]}))


def _open(browser, review_server_live, paid_on):
    base_url, _token, rs, tmp_path = review_server_live
    prov._serve(rs, tmp_path)
    _world(tmp_path, paid_on)
    context, page = prov._ctx(browser, 1440, 900)
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    return context, page


def _text(locator):
    return " ".join((locator.text_content() or "").split())


def test_a_subscription_with_its_switch_on_says_prepaid_routed_and_why_it_is_on(browser, review_server_live):
    context, page = _open(browser, review_server_live, True)
    sub = page.locator(".prov[data-id='opencode']")
    assert "підписка" in _text(sub.locator("[data-lanerow=paid] label")), "the priced row is the subscription"
    assert sub.locator("select[data-lane=paid]").input_value() == "all"
    line = _text(sub.locator("[data-splitprepaid]"))
    assert "передплата" in line and "2 моделей входять у підписку" in line and "увімкнено" in line
    assert sub.locator("[data-splitfree]").count() == 0, "a subscription's models are not 'free, always available'"
    assert "«платні моделі»" in _text(sub.locator("[data-enabled]")), "on because the switch is on, and it says so"
    context.close()


def test_a_subscription_with_its_switch_off_says_so_and_a_free_claim_does_not_survive(browser, review_server_live):
    context, page = _open(browser, review_server_live, False)
    sub = page.locator(".prov[data-id='opencode']")
    assert sub.locator("select[data-lane=paid]").input_value() == "off"
    assert "зараз вимкнено" in _text(sub.locator("[data-splitprepaid]"))
    assert sub.locator("[data-splitfree]").count() == 0 and sub.locator("[data-enabled]").count() == 0
    context.close()


def test_a_keyless_runtime_is_filed_where_its_head_says_it_is(browser, review_server_live):
    context, page = _open(browser, review_server_live, True)
    assert "додано, вимкнено" in _text(page.locator(".prov[data-id='lmstudio'] .head"))
    assert page.locator(".group[data-g=notadded] .prov[data-id=lmstudio]").count() == 0
    assert page.locator(".group[data-g=added] .prov[data-id=lmstudio]").count() == 1
    context.close()


def test_the_plans_exclusion_is_the_reason_and_save_is_not_advised_after_an_empty_discovery(browser, review_server_live):
    context, page = _open(browser, review_server_live, True)
    cohere = page.locator(".prov[data-id='cohere']")
    assert "gaveup" in cohere.locator(".st.chip").get_attribute("class")
    why = _text(cohere.locator(".why"))
    assert "немає придатної моделі" in why and "скидання квоти цього не змінить" in why, why
    samba = page.locator(".prov[data-id='sambanova']")
    assert "waiting" in samba.locator(".st.chip").get_attribute("class")
    assert "нічого не додасть" in _text(samba.locator(".why")) and "натисни" not in _text(samba.locator(".why"))
    context.close()
