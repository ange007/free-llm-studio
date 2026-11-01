"""A fix note whose room cannot be read for two days is set aside, not re-taken forever.

Measured 2026-11-01 after the bridge restart: /data/reviews held 16 fix notes, all 2-7 days old, for rooms deleted from the canvas;
the presses worker took each again every pass ("taken after 647233 s") and `take_reviews` put it back with "the room cannot be read".
"""
import json
import os
import time

import conftest


def _note(module, cid, age_s):
    os.makedirs(module.REVIEW_DIR, exist_ok=True)
    path = os.path.join(module.REVIEW_DIR, "%s.json" % cid)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"cid": cid, "branch": "task/x", "title": "x", "comments": [{"text": "fix it"}]}, fh)
    when = time.time() - age_s
    os.utime(path, (when, when))
    return path


def _unreadable_room(monkeypatch):
    import rigcore.admission as admission
    import rigcore.decide as decide
    monkeypatch.setattr(decide._admission, "not_current_attempt", lambda *a, **k: False)
    monkeypatch.setattr(decide._tree, "room_tree_ready", lambda cid: (True, ""))
    monkeypatch.setattr(decide._admission, "may_resume", lambda cid, operator=False: (False, admission.UNREADABLE))
    return decide


def test_a_note_for_a_room_unreadable_past_the_limit_moves_to_failed(tmp_path, monkeypatch):
    module, _router = conftest.load_bridge(tmp_path)
    decide = _unreadable_room(monkeypatch)
    cid = "aaaa1111"
    path = _note(module, cid, decide.NOTE_GIVE_UP_S + 60)
    decide.take_reviews()
    assert not os.path.exists(path), "the note must leave the mailbox"
    assert os.path.exists(os.path.join(module.REVIEW_DIR, "failed", "%s.json" % cid))


def test_a_fresh_note_for_an_unreadable_room_still_waits(tmp_path, monkeypatch):
    module, _router = conftest.load_bridge(tmp_path)
    decide = _unreadable_room(monkeypatch)
    cid = "bbbb2222"
    path = _note(module, cid, 600)
    decide.take_reviews()
    assert os.path.exists(path), "a room unreadable for minutes may be back: the note waits"
    assert not os.path.exists(os.path.join(module.REVIEW_DIR, "failed", "%s.json" % cid))
