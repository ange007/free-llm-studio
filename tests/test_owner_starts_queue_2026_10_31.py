"""rig-panel-2026-10-31-an-approved-mergeable-attempt-is-a-merge-card-and-owner-starts-queue, clause 2.

2026-10-31 21:00-21:30Z: the owner's continue / scratch / whole answered "the rig's lanes are full: 4 of 4 are working" six times (again at
22:4x for fb221094) while `/api/decide fix` answered "queued, goes by itself"; owner: "rooms don't react to my actions". Every owner start now
goes through ONE door (`rigcore.common.ownerstarts.door_answer`): a full rig queues it (202), the dispatcher serves the queue in press order
before its own picks, and nothing of its own starts while an owner's start waits. The HTTP half is tests/tier2/test_owner_starts_queue_2026_10_31.py."""
import json

import conftest  # noqa: F401
import rigcore.common.ownerstarts as ownerstarts

from test_rigcore_dispatcher import _load

FULL = ({"ok": False, "code": "full", "error": "the rig's lanes are full: 4 of 4 are working (a, b, c, d)"}, 409)
PERSON = {"ua": "Mozilla/5.0", "from": "10.0.0.2"}


def test_a_persons_full_refusal_becomes_a_queued_answer(tmp_path):
    body, status = ownerstarts.door_answer(str(tmp_path), "/api/dash/room", {"action": "continue", "cid": "fb221094-x"}, PERSON, *FULL,
                                           automatic=False)
    assert status == 202 and body["queued"] and body["text"] == ownerstarts.QUEUED_TEXT and body["position"] == 1
    assert [e["cid"] for e in ownerstarts.queued(str(tmp_path))] == ["fb221094-x"]


def test_a_timer_and_a_refusal_that_is_not_full_pass_unchanged(tmp_path):
    folder = str(tmp_path)
    assert ownerstarts.door_answer(folder, "/api/dash/room", {"action": "run", "cid": "a"}, {"ua": "rig-autodispatch/1"}, *FULL, automatic=True) == FULL
    limit = ({"ok": False, "code": "limit", "error": "limit 1"}, 409)
    assert ownerstarts.door_answer(folder, "/api/dash/task", {"action": "dispatch", "project": "p", "task": "t"}, PERSON, *limit, automatic=False) == limit
    asked = ({"ok": False, "code": "full", "error": "full"}, 409)
    assert ownerstarts.door_answer(folder, "/api/dash/room", {"action": "admit", "cid": "a"}, PERSON, *asked, automatic=False) == asked
    assert ownerstarts.queued(folder) == []


def test_presses_wait_behind_earlier_ones_and_keep_their_place(tmp_path):
    folder = str(tmp_path)
    ownerstarts.door_answer(folder, "/api/dash/room", {"action": "continue", "cid": "first"}, PERSON, *FULL, automatic=False)
    body, status = ownerstarts.wait_behind(folder, "/api/dash/task", {"action": "dispatch", "project": "p", "task": "t"}, PERSON, False)
    assert status == 202 and body["position"] == 2
    assert ownerstarts.wait_behind(folder, "/api/dash/room", {"action": "run", "cid": "first"}, PERSON, False) is None, "pressed again: tried now"
    assert ownerstarts.wait_behind(folder, "/api/dash/room", {"action": "run", "cid": "x"}, {"ua": "free-llm/lane-follow"}, True) is None


def test_a_served_entry_is_judged_as_the_person_and_settled_by_the_door(tmp_path):
    folder = str(tmp_path)
    ownerstarts.door_answer(folder, "/api/dash/room", {"action": "continue", "cid": "fb221094-x"}, PERSON, *FULL, automatic=False)
    entry = ownerstarts.queued(folder)[0]
    served = dict(entry["body"], queued=entry["id"])
    caller = ownerstarts.door_caller(folder, "/api/dash/room", served, {"ua": "rig-autodispatch/1"})
    assert caller["ua"] == PERSON["ua"] and caller["served_by"] == "rig-autodispatch/1"
    body, status = ownerstarts.door_answer(folder, "/api/dash/room", served, caller, *FULL, automatic=False)
    assert status == 409 and body["queued"] is True and ownerstarts.queued(folder), "still full: it stays first"
    ownerstarts.door_answer(folder, "/api/dash/room", served, caller, {"ok": False, "error": "its card is over"}, 409, automatic=False)
    assert ownerstarts.queued(folder) == []
    shown = ownerstarts.by_target(folder)["room:fb221094"]
    assert shown["state"] == "refused" and shown["text"] == "its card is over", "a refusal at serve time stays on the card"


def test_the_dispatcher_serves_in_press_order_and_stops_at_the_first_still_full(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    entries = [{"id": "1", "path": "/api/dash/room", "body": {"action": "continue", "cid": "aaaa"}, "action": "continue", "cid": "aaaa"},
               {"id": "2", "path": "/api/dash/task", "body": {"action": "dispatch", "project": "p", "task": "t"}, "action": "dispatch",
                "project": "p", "task": "t"},
               {"id": "3", "path": "/api/dash/room", "body": {"action": "run", "cid": "cccc"}, "action": "run", "cid": "cccc"}]
    monkeypatch.setattr(panelio, "panel_get", lambda path, timeout=90: {"queued": entries})
    posted = []

    class Answer:
        def __init__(self, body):
            self.body, self.status = json.dumps(body).encode("utf-8"), 200

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def urlopen(request, timeout=None):
        body = json.loads(request.data.decode("utf-8"))
        posted.append(body)
        if body["queued"] == "2":
            raise panelio.urllib.error.HTTPError(request.full_url, 409, "full", {}, __import__("io").BytesIO(
                json.dumps({"ok": False, "queued": True, "code": "full"}).encode("utf-8")))
        return Answer({"ok": True})
    monkeypatch.setattr(panelio.urllib.request, "urlopen", urlopen)
    served, waiting, lines = panelio.serve_owner_starts("token")
    assert [p["queued"] for p in posted] == ["1", "2"], "press order; the third waits behind the one still full"
    assert posted[1]["override"] == "owner", "an owner's dispatch goes ahead of the fix rounds waiting for a lane"
    assert served == 1 and waiting == 2 and "every lane still taken" in lines[-1]
    assert panelio.serve_owner_starts("")[1] == 3, "no token: nothing is posted, they all wait"


def test_while_an_owner_start_waits_the_dispatcher_opens_nothing_of_its_own(tmp_path, monkeypatch):
    ad, _mods = _load(tmp_path)
    said = []
    monkeypatch.setattr(ad, "mode", lambda: ("on", "test"))
    monkeypatch.setattr(ad, "rig_onbase", None)
    monkeypatch.setattr(ad, "say_line", lambda text="": said.append(text))
    monkeypatch.setattr(ad, "serve_owner_starts", lambda token: (0, 2, ["owner start continue fb221094: every lane still taken - it is next (2 waiting)"]))

    def own_pick(*a, **k):
        raise AssertionError("the dispatcher read the lanes for a pick of its own while an owner's start waits")
    monkeypatch.setattr(ad, "lane_paused", own_pick)
    ad.write_state({})
    assert ad.run(False) == 0
    assert "refusing: 2 owner start(s) still wait for a free lane - they go first" in said
    monkeypatch.setattr(ad, "serve_owner_starts", lambda token: (_ for _ in ()).throw(AssertionError("a manual dry run serves nothing")))
    monkeypatch.setattr(ad, "lane_paused", lambda: (True, "test stop"))
    assert ad.run(True) == 0
