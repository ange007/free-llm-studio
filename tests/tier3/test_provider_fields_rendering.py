"""Tier 3: the Providers page renders one box per registry env name and follows a Save without a reload.

rig-panel-2026-09-30-a-provider-with-two-settings-has-one-box. Cloudflare lists two names; the account id is
`env_plain` (a text box, sent as typed) and the token is a secret (a password box, closed here because a
headless page on http has no WebCrypto). The page-level checks: two boxes of the right kinds, the newest
answer on the provider's own row, and the staged sentence after Save (saved -> picked up -> route result).
"""
import json
import os

import carried_registry_fixture as carried
import time

REGISTRY = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "docs", "providers-registry.json")


def _open_cloudflare(page, base_url):
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    page.evaluate("document.querySelectorAll('.group,.prov').forEach(el => el.classList.add('open'))")
    return page.locator(".prov[data-id='cloudflare']")


def _serve_registry(rs, tmp_path):
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.merged.json")
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    os.makedirs(rs.REQUEST_DIR, exist_ok=True)


def test_two_settings_get_two_boxes_of_the_right_kinds(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_registry(rs, tmp_path)
    card = _open_cloudflare(page, base_url)
    assert card.count() == 1
    plain = card.locator("input[data-plain='CLOUDFLARE_ACCOUNT_ID']")
    secret = card.locator("input[data-secret='CLOUDFLARE_API_KEY']")
    assert plain.count() == 1 and plain.get_attribute("type") == "text"
    assert secret.count() == 1 and secret.get_attribute("type") == "password"
    # a name is not both
    assert card.locator("input[data-secret='CLOUDFLARE_ACCOUNT_ID']").count() == 0
    assert card.locator("input[data-plain='CLOUDFLARE_API_KEY']").count() == 0


def test_the_newest_answer_is_on_the_providers_own_row(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_registry(rs, tmp_path)
    result = {"ok": True, "provider": "cloudflare", "action": "apply", "written": int(time.time()),
              "did": ["set CLOUDFLARE_API_KEY"],
              "route": {"state": "missing", "missing": ["CLOUDFLARE_ACCOUNT_ID"],
                        "detail": "not set: CLOUDFLARE_ACCOUNT_ID"}}
    with open(os.path.join(rs.REQUEST_DIR, "cloudflare-%d.result.json" % int(time.time())), "w") as handle:
        json.dump(result, handle)
    card = _open_cloudflare(page, base_url)
    text = card.inner_text()
    assert "CLOUDFLARE_ACCOUNT_ID" in text
    assert "not checked" in text.lower() or "не перевірено" in text.lower()
    assert card.locator(".head .pill.err").count() == 1


def test_save_follows_the_request_to_an_answer_without_a_reload(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_registry(rs, tmp_path)
    sent, calls = [], []
    stages = [{"stage": "saved"}, {"stage": "picked_up"},
              {"stage": "done", "result": {"ok": True, "did": [], "route": {
                  "state": "error", "detail": "HTTP 401: bad token ***"}}}]

    def provider(route):
        sent.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"ok": True, "request": "cloudflare-1790000000.json", "via": "relay"}))

    def status(route):
        calls.append(1)
        body = dict(stages[min(len(calls), len(stages)) - 1], ok=True, request="cloudflare-1790000000.json",
                    stalled=False)
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    page.route("**/api/dash/provider", provider)
    page.route("**/api/dash/provider-status*", status)
    card = _open_cloudflare(page, base_url)
    card.locator("input[data-plain='CLOUDFLARE_ACCOUNT_ID']").fill("acc0123456789")
    card.locator("button[data-do=save]").click()
    said = card.locator("[data-said]")
    page.wait_for_function("document.querySelector(\"[data-id='cloudflare'] [data-said]\").textContent.length > 0")
    # the account id went by its own name, in clear; no secret was typed, so none was sent
    assert sent and sent[0]["plain"] == {"CLOUDFLARE_ACCOUNT_ID": "acc0123456789"}
    assert "secrets_enc" not in sent[0] and "secret_enc" not in sent[0]
    # the last stage names the provider's own error, and the sentence is red
    page.wait_for_function(
        "document.querySelector(\"[data-id='cloudflare'] [data-said]\").textContent.indexOf('HTTP 401') >= 0",
        timeout=20000)
    assert "bad token ***" in said.inner_text()
    assert len(calls) >= 3


def test_a_provider_with_two_accounts_lists_them_with_a_remove_button_and_the_add_boxes(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _serve_registry(rs, tmp_path)
    state = {"cloudflare": {"state": "working", "key_present": True, "keys": [
        {"slot": 1, "name": "CLOUDFLARE_API_KEY", "invalid": False, "settings": ["CLOUDFLARE_API_KEY", "CLOUDFLARE_ACCOUNT_ID"]},
        {"slot": 2, "name": "CLOUDFLARE_API_KEY_2", "invalid": True, "code": 401, "error": "bad token",
         "settings": ["CLOUDFLARE_API_KEY_2", "CLOUDFLARE_ACCOUNT_ID_2"]}]}}
    os.makedirs(rs.MIRROR, exist_ok=True)
    with open(os.path.join(rs.MIRROR, "providers-state.json"), "w") as handle:
        json.dump({"providers": state}, handle)
    card = _open_cloudflare(page, base_url)
    # one box per setting the card already asks for: the key (encrypted like the first account's) and the account id (plain)
    assert card.locator("input[data-addsecret='CLOUDFLARE_API_KEY']").count() == 1
    assert card.locator("input[data-addplain='CLOUDFLARE_ACCOUNT_ID']").count() == 1
    assert card.locator("input[type=password][data-addplain]").count() == 0
    text = card.inner_text()
    assert "terms of use" in text or "умови використання" in text
    assert card.locator("[data-do='remove_key:1']").count() == 1 and card.locator("[data-do='remove_key:2']").count() == 1
    assert "CLOUDFLARE_API_KEY_2" in text and "CLOUDFLARE_ACCOUNT_ID_2" in text and "bad token" in text
