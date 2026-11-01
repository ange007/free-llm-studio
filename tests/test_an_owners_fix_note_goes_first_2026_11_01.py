"""An owner's fix round goes first to the next free lane, waits quietly, and the card says where it stands (owner report 2026-11-01).

2026-10-31 22:06-22:09: the presses worker took each of two owner fix notes every ~20 s, found no lane and put it back for 40 min ("taken
after 2334..2506 s") while the cards looked idle, and the dispatcher's own picks and the rig's own resumes could take a lane that freed first.
Now the note, refused for a full rig, is an entry of the one owner-start queue (`ownerstarts`, `for: fix`): the dispatcher serves it before
its own picks, the rig's own resumes (`admission.may_start`) go after the queue, the worker asks the note again on a lane-free signal or after
`NOTE_RETRY_S` and counts its wait from the last put-back, and the card says "fix accepted - waiting for a lane (N ahead of it)". Tier 1."""
import json
import os
import time

import conftest  # noqa: F401
import pytest

import rigcore.common.i18n as i18n
import rigcore.common.mailbox as mailbox
import rigcore.common.ownerstarts as ownerstarts
from rigcore import presses

from test_rigcore_dispatcher import _load

PERSON = {"ua": "owner-start (telegram)", "from": "10.0.0.2"}
FULL = ({"ok": False, "code": "full", "error": "the rig's lanes are full: 4 of 4 are working (a, b, c, d)"}, 409)
CID = "67e5b99d-1111-2222-3333-444444444444"


@pytest.fixture(autouse=True)
def _english(monkeypatch):
    monkeypatch.setattr(i18n, "lang", lambda: "en")      # the suite's default language is Ukrainian; the texts are asserted in English


def _fix(folder, cid=CID):
    return ownerstarts.door_answer(folder, "/api/dash/room", {"action": "run", "cid": cid, "for": "fix"}, PERSON, *FULL, automatic=False)


# ------------------------------------------------------------------------------------------------------------ the card

def test_the_card_says_fix_accepted_and_how_many_are_ahead_of_it(tmp_path):
    folder = str(tmp_path)
    ownerstarts.door_answer(folder, "/api/dash/task", {"action": "dispatch", "project": "p", "task": "t"}, PERSON, *FULL, automatic=False)
    body, status = _fix(folder)
    assert status == 202 and body["queued"] and body["position"] == 2
    shown = ownerstarts.by_target(folder)["room:" + CID[:8]]
    assert shown["state"] == "queued" and shown["kind"] == "fix" and shown["position"] == 2
    assert shown["text"] == "fix accepted - waiting for a lane (1 ahead of it)"


def test_the_place_is_live_it_moves_up_when_the_entry_ahead_is_served(tmp_path):
    folder = str(tmp_path)
    ownerstarts.door_answer(folder, "/api/dash/task", {"action": "dispatch", "project": "p", "task": "t"}, PERSON, *FULL, automatic=False)
    _fix(folder)
    first = ownerstarts.queued(folder)[0]
    ownerstarts.settle(folder, first["id"], {"ok": True}, 200)
    assert ownerstarts.by_target(folder)["room:" + CID[:8]]["text"] == "fix accepted - waiting for a lane (0 ahead of it)"


def test_the_card_text_comes_from_the_catalogue_in_both_languages(tmp_path, monkeypatch):
    folder = str(tmp_path)
    _fix(folder)
    monkeypatch.setattr(i18n, "lang", lambda: "uk")
    assert ownerstarts.by_target(folder)["room:" + CID[:8]]["text"] == i18n.catalogue("uk")["ownerstarts.fix_waiting"].format(ahead=0)
    assert "ownerstarts.fix_waiting" in i18n.catalogue("en") and "ownerstarts.fix_waiting" in i18n.catalogue("uk")
    source = open(ownerstarts.__file__, encoding="utf-8").read()
    assert not any("Ѐ" <= ch <= "ӿ" for ch in source), "no Cyrillic literal in code: the text is a catalogue id"


def test_a_plain_continue_of_the_same_room_keeps_its_card_text(tmp_path):
    folder = str(tmp_path)
    ownerstarts.door_answer(folder, "/api/dash/room", {"action": "continue", "cid": CID}, PERSON, *FULL, automatic=False)
    shown = ownerstarts.by_target(folder)["room:" + CID[:8]]
    assert shown["kind"] == "" and shown["text"] == ownerstarts.QUEUED_TEXT


# ------------------------------------------------------------------------------------- it goes before the dispatcher's own picks

def test_an_owner_fix_entry_is_served_in_press_order_and_the_dispatcher_opens_nothing_while_it_waits(tmp_path, monkeypatch):
    ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    folder = str(tmp_path / "queue")
    os.makedirs(folder)
    _fix(folder)
    entries = ownerstarts.queued(folder)
    assert entries[0]["for"] == "fix" and entries[0]["body"]["for"] == "fix"
    monkeypatch.setattr(panelio, "panel_get", lambda path, timeout=90: {"queued": entries})
    posted = []

    class Answer:
        status = 200

        def read(self):
            return b'{"ok": true}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(panelio.urllib.request, "urlopen", lambda request, timeout=None: posted.append(json.loads(request.data.decode("utf-8"))) or Answer())
    served, waiting, lines = panelio.serve_owner_starts("token")
    assert served == 1 and waiting == 0 and posted[0]["cid"] == CID and posted[0]["queued"] == entries[0]["id"] and posted[0]["action"] == "run"
    said = []
    monkeypatch.setattr(ad, "mode", lambda: ("on", "test"))
    monkeypatch.setattr(ad, "rig_onbase", None)
    monkeypatch.setattr(ad, "say_line", lambda text="": said.append(text))
    monkeypatch.setattr(ad, "serve_owner_starts", lambda token: (0, 1, ["owner start run 67e5b99d: every lane still taken - it is next (1 waiting)"]))
    monkeypatch.setattr(ad, "lane_paused", lambda: (_ for _ in ()).throw(AssertionError("the dispatcher read the lanes for its own pick")))
    ad.write_state({})
    assert ad.run(False) == 0 and "refusing: 1 owner start(s) still wait for a free lane - they go first" in said


def test_the_rigs_own_resume_waits_behind_the_owners_queue_but_a_persons_resume_does_not(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.admission as admission
    monkeypatch.setattr(admission._i18n, "lang", lambda: "en")      # load_bridge re-imports rigcore: this is not the module the fixture patched
    monkeypatch.setattr(admission, "owner_waiting", lambda now=None: [{"id": "1", "cid": CID, "for": "fix"}])
    monkeypatch.setattr(admission, "task_done_refusal", lambda *a, **k: "")
    ok, why = admission.may_start(["p"], "t", replaces="c" * 8, grant=False)
    assert not ok and getattr(why, "code", "") == "owner_first" and "1 ahead" in why
    for kw in ({"operator": True}, {"owner": True}, {"reviewer": True}):
        monkeypatch.setattr(admission, "_canvas_rows", lambda: (_ for _ in ()).throw(RuntimeError("past the owner-first rule")))
        ok, why = admission.may_start(["p"], "t", replaces="c" * 8, grant=False, **kw)
        assert not ok and getattr(why, "code", "") != "owner_first", kw


def test_the_owner_queue_unread_holds_nothing_back(monkeypatch):
    import rigcore.admission as admission
    monkeypatch.setattr(admission._config, "PANEL_BASE_URL", "")
    admission._OWNER_QUEUE.update(at=0.0, rows=[])
    assert admission.owner_waiting() == []


def test_an_owner_start_nobody_serves_stops_holding_the_rig_after_its_age_limit():
    import rigcore.admission as admission
    now = 10_000_000.0
    fresh = {"id": "1", "cid": "a" * 8, "at": now - 60}
    old = {"id": "2", "cid": "b" * 8, "at": now - admission.OWNER_FIRST_MAX_S - 1}
    admission._OWNER_QUEUE.update(at=now, rows=[fresh, old])
    try:
        assert admission.owner_waiting(now=now) == [fresh]
    finally:
        admission._OWNER_QUEUE.update(at=0.0, rows=[])


# ---------------------------------------------------------------------- the mailbox pass: a full rig queues the owner's note

@pytest.fixture()
def note_pass(tmp_path, monkeypatch):
    from rigcore import decide
    folder = str(tmp_path / "reviews")
    os.makedirs(folder)
    monkeypatch.setattr(decide._config, "REVIEW_DIR", folder)
    monkeypatch.setattr(decide._records, "recall_goal", lambda cid: {"task": "t", "projects": ["p"]})
    monkeypatch.setattr(decide, "fix_door_attempts", lambda cid, task: {})
    monkeypatch.setattr(decide._tree, "room_tree_ready", lambda cid: (True, ""))
    asked = []
    full = decide._admission._coded("lanes full: 4 of 4", "full")
    monkeypatch.setattr(decide._admission, "may_resume", lambda cid, operator=False, **k: (False, full))
    monkeypatch.setattr(decide._admission, "queue_owner_resume", lambda cid, why, fix=False: asked.append((cid, fix)) or "queued")
    return decide, folder, asked


def test_an_owner_note_meeting_a_full_rig_joins_the_owner_queue_and_stays_in_the_mailbox(note_pass):
    decide, folder, asked = note_pass
    mailbox.post_note(folder, CID, {"cid": CID, "branch": "task/x", "comments": [], "note": "fix these", "owner": True})
    assert decide.take_reviews() == 0
    assert asked == [(CID, True)], "the owner's fix is queued with the owner's starts, for a fix"
    assert os.path.exists(os.path.join(folder, CID + ".json")), "the note is put back, it goes out once the room runs"


def test_a_note_that_is_not_the_owners_does_not_use_the_owner_queue(note_pass):
    decide, folder, asked = note_pass
    mailbox.post_note(folder, CID, {"cid": CID, "branch": "task/x", "comments": [], "note": "review defects"})
    assert decide.take_reviews() == 0 and asked == []


# ------------------------------------------------------------------------------- the worker: quiet waiting, a signal, an honest log

class Noop:
    def __init__(self, folder):
        self.folder, self.taken = folder, []

    def take(self, name):
        mailbox.take(self.folder, name)
        self.taken.append(name)
        mailbox.put_back(self.folder, name)


def _wait_idle(lanes):
    deadline = time.time() + 5
    while lanes.busy:
        assert time.time() < deadline
        time.sleep(0.005)


def test_a_note_waiting_for_a_lane_is_not_retaken_until_the_lane_free_signal_or_the_recheck(tmp_path):
    folder, now, signal = str(tmp_path), [10000.0], {"free": False, "asked": []}
    mailbox.post_note(folder, CID, {"cid": CID, "comments": [], "note": "n", "owner": True})
    old = time.time() - 2400                                          # posted 40 min ago, as on 2026-10-31
    os.utime(os.path.join(folder, CID + ".json"), (old, old))
    rec = Noop(folder)

    def lane_free(cids):
        signal["asked"].append(set(cids))
        return signal["free"]
    lanes = presses.Lanes(folder, take=rec.take, clock=lambda: now[0], lane_free=lane_free, keys=lambda n: {"room:" + n.split(".")[0]})
    assert lanes.pump() == [CID + ".json"]
    _wait_idle(lanes)
    taken = len(rec.taken)
    for _ in range(2):                                              # the old 20 s rhythm: nothing is retaken
        now[0] += 20
        assert lanes.pump() == [] and len(rec.taken) == taken
    assert signal["asked"] and all(asked == {CID} for asked in signal["asked"]), "the signal is read for the waiting note's room"
    assert len(signal["asked"]) <= 3, "read every FREE_PROBE_S, not every scan"
    signal["free"] = True
    now[0] += presses.FREE_PROBE_S
    assert lanes.pump() == [CID + ".json"], "a lane is free: the note is asked again at once, not after the recheck"
    _wait_idle(lanes)
    signal["free"] = False
    now[0] += presses.NOTE_RETRY_S + 1
    assert lanes.pump() == [CID + ".json"], "no signal: the recheck after NOTE_RETRY_S"
    _wait_idle(lanes)


def test_taken_after_counts_from_the_last_put_back_not_from_the_file_time(tmp_path, monkeypatch):
    folder, now = str(tmp_path), [10000.0]
    mailbox.post_note(folder, CID, {"cid": CID, "comments": [], "note": "n", "owner": True})
    old = time.time() - 2400
    os.utime(os.path.join(folder, CID + ".json"), (old, old))
    said = []
    monkeypatch.setattr(presses._common, "log", lambda tag, text="": said.append(text))
    rec = Noop(folder)
    lanes = presses.Lanes(folder, take=rec.take, clock=lambda: now[0], lane_free=lambda cids: False, keys=lambda n: {"room:" + n.split(".")[0]})
    now[0] = old + 2400
    lanes.pump()
    _wait_idle(lanes)
    assert "taken after 2400 s" in said[-1], "the first take counts from the file: nobody had it before"
    now[0] += presses.NOTE_RETRY_S + 5
    lanes.pump()
    _wait_idle(lanes)
    assert "taken after %d s" % (presses.NOTE_RETRY_S + 5) in said[-1], said[-1]


def test_a_press_keeps_the_short_retry_and_only_a_note_waits_for_a_lane(tmp_path):
    folder, now = str(tmp_path), [10000.0]
    mailbox.post(folder, CID + ".decision.json", {"cid": CID, "id": "d", "action": "merge"})
    rec = Noop(folder)
    lanes = presses.Lanes(folder, take=rec.take, clock=lambda: now[0], lane_free=lambda cids: False, keys=lambda n: {"room:" + n.split(".")[0]})
    assert lanes.pump() == [CID + ".decision.json"]
    _wait_idle(lanes)
    now[0] += presses.RETRY_S + 1
    assert lanes.pump() == [CID + ".decision.json"]
    _wait_idle(lanes)
