"""`model-outcomes` skips git questions goal-watch already answered.

Measured 2026-11-02 on CT 109: `merged_from_git` took 307 s (marking 0), so every run of the 296-room pass hit the unit's 20 min timeout and
model-outcomes.json stopped being written. (Its private cache of the rooms' spend rows went on 2026-11-04: the rows come from one read of the one
spend library, tests/test_rig_spend_readers_narrow_2026_11_04.py.)
"""
import conftest

CID = "aaaaaaaa-0000-0000-0000-000000000000"


def _module(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    module.spend_time = lambda r: r["t"]
    return module


def test_git_is_not_asked_again_for_heads_goal_watch_already_answered(tmp_path, monkeypatch):
    module = _module(tmp_path)
    asked = []
    monkeypatch.setattr(module._seen, "ask", lambda cid, row, root: asked.append(cid) or (False, ""))
    known = {"branch": "b", "merged_git_key": "set below"}
    known["merged_git_key"] = module._seen.check_key(known)
    rows = {CID: known, "bbbbbbbb-0000-0000-0000-000000000000": {"branch": "c"}}
    module.merged_from_git(rows)
    assert asked == ["bbbbbbbb-0000-0000-0000-000000000000"]
