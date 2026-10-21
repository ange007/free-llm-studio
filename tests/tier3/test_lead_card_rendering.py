"""Tier 3: the strong single-shot lane on the provider card (rig-model-2026-10-04-a-presiding-service-for-planning-and-review),
now one value of the lane setting (rig-panel-2026-10-06): `strong_last` is the lane that used to be the lead mark.

The card carries the setting and a place among the strong lane's providers, saved through the same request as everything else with the
gateway's sentence on the status line; it says what the lane `lead` spent through the provider per caller kind (split, review, scout).
"""
import json
import os

import carried_registry_fixture as carried
import time

REGISTRY = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "docs", "providers-registry.json")

SPEND = {"queue": [{"provider": "opencode-go", "order": 1}],
         "day": [{"caller": "rig-autodispatch-split", "kind": "split", "provider": "opencode", "calls": 4,
                  "tok_in": 300000, "spend": 0.12},
                 {"caller": "lead-review", "kind": "review", "provider": "opencode", "calls": 2,
                  "tok_in": 100000, "spend": 0.3}],
         "week": [{"caller": "lead-review", "kind": "review", "provider": "opencode", "calls": 9,
                   "tok_in": 900000, "spend": 1.5}]}


def _mirror(rs, tmp_path, policy="", lead=None):
    mirror = tmp_path / "mirror"
    mirror.mkdir(exist_ok=True)
    rs.MIRROR = str(mirror)
    if policy:
        (mirror / "providers.yaml").write_text(policy)
    snapshot = {"version": 2, "written": int(time.time()), "models": [], "totals": {}, "allowances": [],
                "limits": {}, "hour": {"rows": []}, "day": {"rows": []}}
    if lead:
        snapshot["lead"] = lead
    (mirror / "usage.json").write_text(json.dumps(snapshot))
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.merged.json")
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    os.makedirs(rs.REQUEST_DIR, exist_ok=True)


def _open(page, base_url, provider="opencode"):
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    page.evaluate("document.querySelectorAll('.group,.prov').forEach(el => el.classList.add('open'))")
    return page.locator(".prov[data-id='%s']" % provider)


def test_the_card_shows_the_setting_the_place_and_what_the_lane_spent_per_caller_kind(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _mirror(rs, tmp_path, policy="lanes:\n  opencode-go: {free: strong_last, paid: strong_last, order: 1}\n", lead=SPEND)
    card = _open(page, base_url)
    assert card.count() == 1
    assert card.locator("select[data-lane=free]").input_value() == "strong_last"
    assert card.locator("select[data-lane=paid]").input_value() == "strong_last"
    assert card.locator("input[data-laneorder]").input_value() == "1"
    line = card.locator("[data-leadline]").inner_text()
    assert "0.120" in line and "0.300" in line and "1.500" in line      # the day's, the review's and the week's money
    assert "split" in line and "review" in line and "scout" in line     # the three caller kinds, scout still at 0
    assert card.locator("[data-leadwarn]").count() == 0, "strong_last already means the queue too: no warning to give"


def test_a_card_that_is_not_in_the_strong_lane_has_no_line_and_the_queue_value_is_its_own(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _mirror(rs, tmp_path, policy="last_chance:\n  opencode-go: 1\n")
    card = _open(page, base_url)
    assert card.locator("select[data-lane=free]").input_value() == "last", "an old last-chance mark reads as `last`"
    assert card.locator("[data-leadline]").count() == 0 and card.locator("[data-lcline]").count() == 1


def test_save_sends_the_strong_lane_and_the_place_with_the_rest_of_the_card(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _mirror(rs, tmp_path)
    sent = []

    def provider(route):
        sent.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"ok": True, "request": "opencode-1790000000.json", "via": "relay"}))

    def status(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "ok": True, "stage": "done", "request": "opencode-1790000000.json", "stalled": False,
            "result": {"ok": True, "did": ["lanes for opencode-go: free strong_last, paid off place 2"],
                       "route": {"state": "ok", "detail": "answered"}}}))

    page.route("**/api/dash/provider", provider)
    page.route("**/api/dash/provider-status*", status)
    card = _open(page, base_url)
    card.locator("select[data-lane=free]").select_option("strong_last")
    card.locator("input[data-laneorder]").fill("2")
    card.locator("button[data-do=save]").click()
    page.wait_for_function(
        "document.querySelector(\"[data-id='opencode'] [data-said]\").textContent.indexOf('place 2') >= 0",
        timeout=20000)
    assert sent and sent[0]["lanes"] == {"free": "strong_last"} and sent[0]["lanes_order"] == 2
    assert not {"lead", "lead_order", "paid", "last_chance"} & set(sent[0])
