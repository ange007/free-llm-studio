"""Tier 2: the confirm path end to end. The owner's choice saved on the panel (`rooms.auto_confirm_up_to`, through the
real review-server and the registry store) is what the bridge's `canvas.auto_confirm` obeys on its next read - a waiting
low-risk action inside the room's own worktree is answered at medium, and left alone once the owner saves `none`.
Nothing here touches a host: the canvas calls are answered in-process.
"""
import json
import urllib.request



from conftest import get_json, root_conftest

TREE = "/workspace/.worktrees/70993e8b-db84-48e1-82ee-5196279681f5/php-foundation"


def _save(base_url, token, value):
    request = urllib.request.Request(
        base_url + "/api/dash/settings", data=json.dumps({"values": {"rooms.auto_confirm_up_to": value}}).encode("utf-8"),
        method="POST", headers={"Content-Type": "application/json", "X-Panel-Token": token})
    with urllib.request.urlopen(request, timeout=20) as answer:
        return answer.status


def _waiting(monkeypatch, tmp_path, command):
    root_conftest.load_bridge(tmp_path, free_project=False)    # points the registry copy rigcore.canvas reads at this test's store
    import rigcore.canvas as canvas
    answered = []
    event = {"id": "ev-1", "kind": "ActionEvent", "tool_name": "terminal", "security_risk": "LOW",
             "action": {"command": command, "kind": "TerminalAction"}}
    monkeypatch.setattr(canvas, "fetch_events", lambda cid, **kw: [event])
    monkeypatch.setattr(canvas, "sandbox_for", lambda cid: {"raw_id": "raw"})
    monkeypatch.setattr(canvas, "sb_get", lambda sb, path: {"workspace": {"working_dir": TREE}})
    monkeypatch.setattr(canvas, "respond_confirmation", lambda cid, accept, reason="": answered.append(accept))
    canvas._AUTO.clear()
    return answered


def test_the_default_is_medium_and_the_panel_offers_it_with_a_ukrainian_label(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _, answer = get_json(base_url, "/api/dash/settings")
    item = next(entry for entry in answer["schema"] if entry["key"] == "rooms.auto_confirm_up_to")
    assert (item["section"], item["default"], answer["values"]["rooms.auto_confirm_up_to"]) == ("work", "medium", "medium")
    assert [choice["value"] for choice in item["choices"]] == ["none", "low", "medium"] and item["uk"]


def test_a_saved_none_stops_the_bridge_answering_and_medium_lets_it(review_server_live, monkeypatch):
    base_url, token, rs, tmp_path = review_server_live
    answered = _waiting(monkeypatch, tmp_path, "rm -rf " + TREE + "/vendor")
    import rigcore.canvas as canvas
    assert _save(base_url, token, "none") == 200
    assert canvas.auto_confirm("cid-1") == "" and answered == []
    assert _save(base_url, token, "medium") == 200
    assert "автоматично" in canvas.auto_confirm("cid-1") and answered == [True]


def test_a_path_outside_the_tree_waits_whatever_the_owner_saved(review_server_live, monkeypatch):
    base_url, token, rs, tmp_path = review_server_live
    answered = _waiting(monkeypatch, tmp_path, "rm -rf /workspace/libs/php-foundation/vendor")
    import rigcore.canvas as canvas
    assert _save(base_url, token, "medium") == 200
    assert canvas.auto_confirm("cid-1") == "" and answered == []
