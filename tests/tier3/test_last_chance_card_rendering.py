"""Tier 3: the last-chance mark on the provider card, and the queue's spend on the room row.

rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung, items 1 and 6. The card carries a
switch and a place in the queue, saved through the same request as everything else, with the gateway's
sentence on the status line; it also says what the queue spent through the provider, per room, with the rung.
The room row of /dash says how much of the room's cost went to the pay-as-you-go queue and why.
"""
import json
import os

import carried_registry_fixture as carried
import time

from conftest import add_conversation

REGISTRY = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "docs", "providers-registry.json")

CID = "cafe0123-1111-2222-3333-444455556666"


def _mirror(rs, tmp_path, policy="", last_chance=None):
    mirror = tmp_path / "mirror"
    mirror.mkdir(exist_ok=True)
    rs.MIRROR = str(mirror)
    if policy:
        (mirror / "providers.yaml").write_text(policy)
    snapshot = {"version": 2, "written": int(time.time()), "models": [], "totals": {}, "allowances": [],
                "limits": {}, "hour": {"rows": []}, "day": {"rows": []}}
    if last_chance:
        snapshot["last_chance"] = last_chance
    (mirror / "usage.json").write_text(json.dumps(snapshot))
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.merged.json")
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    os.makedirs(rs.REQUEST_DIR, exist_ok=True)


SPEND = {"queue": [{"provider": "openrouter", "order": 2}],
         "day": [{"room": CID, "provider": "openrouter", "rung": "code>strong>last-chance",
                  "calls": 12, "tok_in": 900000, "spend": 0.041}],
         "week": [{"room": CID, "provider": "openrouter", "rung": "code>strong>last-chance",
                   "calls": 40, "tok_in": 3000000, "spend": 0.2}]}


def _open(page, base_url):
    page.goto(base_url + "/providers", wait_until="networkidle", timeout=15000)
    page.evaluate("document.querySelectorAll('.group,.prov').forEach(el => el.classList.add('open'))")
    return page.locator(".prov[data-id='openrouter']")


def test_the_card_shows_the_mark_the_place_and_what_the_queue_spent(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _mirror(rs, tmp_path, policy="lanes:\n  openrouter: {free: all, paid: last, order: 2}\n", last_chance=SPEND)
    card = _open(page, base_url)
    assert card.count() == 1
    assert card.locator("select[data-lane=paid]").input_value() == "last" and card.locator("select[data-lane=free]").input_value() == "all"
    assert card.locator("input[data-laneorder]").input_value() == "2" and card.locator("[data-laneord]").is_visible()
    line = card.locator("[data-lcline]").inner_text()
    assert "2" in line                                   # the place, in either language
    assert "0.041" in line and "0.200" in line           # the day's and the week's money
    assert "cafe0123" in line and "code>strong>last-chance" in line   # which room, and the rung that sent it


def test_a_card_that_is_not_in_the_queue_has_no_place_box_and_no_line(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _mirror(rs, tmp_path, policy="paid:\n  openrouter: false\n")
    card = _open(page, base_url)
    assert card.locator("select[data-lane=paid]").input_value() == "off" and not card.locator("[data-laneord]").is_visible()
    assert card.locator("input[data-laneorder]").input_value() == ""
    assert card.locator("[data-lcline]").count() == 0


def test_save_sends_the_switch_and_the_place_with_the_rest_of_the_card(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _mirror(rs, tmp_path)
    sent = []

    def provider(route):
        sent.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps({"ok": True, "request": "openrouter-1790000000.json", "via": "relay"}))

    def status(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps({
            "ok": True, "stage": "done", "request": "openrouter-1790000000.json", "stalled": False,
            "result": {"ok": True, "did": ["last chance: ON for openrouter, place 3 in the queue"],
                       "route": {"state": "ok", "detail": "answered"}}}))

    page.route("**/api/dash/provider", provider)
    page.route("**/api/dash/provider-status*", status)
    card = _open(page, base_url)
    card.locator("select[data-lane=paid]").select_option("last")
    card.locator("input[data-laneorder]").fill("3")
    card.locator("button[data-do=save]").click()
    page.wait_for_function(
        "document.querySelector(\"[data-id='openrouter'] [data-said]\").textContent.indexOf('place 3') >= 0",
        timeout=20000)
    # only the class the reader changed travels, as theirs (no `lanes_owner`: the gateway's default is "a person chose it")
    assert sent and sent[0]["lanes"] == {"paid": "last"} and sent[0]["lanes_order"] == 3 and "lanes_owner" not in sent[0]
    assert not {"paid", "last_chance", "lead"} & set(sent[0]), "the three old switches are not sent any more"
    # A finished save patches the card and keeps what the reader set, and a change back to `off` is a change too: it is sent.
    page.wait_for_timeout(800)
    page.evaluate("document.querySelectorAll('.group,.prov').forEach(el => el.classList.add('open'))")
    card = page.locator(".prov[data-id='openrouter']")
    assert card.locator("select[data-lane=paid]").input_value() == "last"
    card.locator("select[data-lane=paid]").select_option("off")
    card.locator("button[data-do=save]").click()
    for _ in range(50):
        if len(sent) >= 2:
            break
        page.wait_for_timeout(100)
    assert len(sent) >= 2 and sent[-1]["lanes"] == {"paid": "off"} and "lanes_order" not in sent[-1]


def test_the_room_row_says_what_the_queue_spent_for_it_and_why(page, review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _mirror(rs, tmp_path, last_chance=SPEND)
    add_conversation(CID, execution_status="running", tags={"project": "demo-proj"})
    page.goto(base_url + "/dash", wait_until="networkidle", timeout=15000)
    page.wait_for_timeout(500)
    line = page.locator("#rooms [data-lc]").first
    assert line.count() == 1
    text = line.inner_text()
    assert "0.2000" in text and "40" in text and "code>strong>last-chance" in text and "openrouter" in text
