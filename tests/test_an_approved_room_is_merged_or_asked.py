"""A green, review-approved room on an auto-merge project is merged by the auto-merge pass, or - when a condition keeps
refusing - the owner is asked. Live 2026-10-18: room 24bb6d41's preview was `refused` for good ("worktree id matches 0
trees"), `automerge_conditions` failed on it every pass, the task read "waits for the owner" and no card existed.
Also: a finished room the drop rule lets go of is not adopted again (the supervise/unsupervise flap every ~5 minutes).
"""
import time
from datetime import datetime, timedelta

import conftest  # noqa: F401
from rigcore.common import cause
from rigcore.merge import policy
from rigcore.panel import inbox as ib
from rigcore.panel import states as st

FAIL = [("прогін і рев'ю (ворота)", True, "ok"), ("прев'ю components/pie-js", False, "refused")]
GREEN = {"review_verdict": "ok", "merge_ok": True, "check_cmd": "", "branch": "task/x"}


def test_a_short_refusal_is_only_remembered_and_a_standing_one_is_blocked():
    row = {}
    assert policy.automerge_track_failure(row, "c16b71e:ok", FAIL, now=1000) is True
    assert "automerge_blocked" not in row and row["automerge_failing"]["since"] == 1000
    assert policy.automerge_track_failure(row, "c16b71e:ok", FAIL, now=1000 + 60) is False      # nothing new to save
    assert policy.automerge_track_failure(row, "c16b71e:ok", FAIL, now=1000 + policy.AUTOMERGE_BLOCK_AFTER_S) is True
    assert "прев'ю components/pie-js: refused" in row["automerge_blocked"]["why"]
    assert policy.automerge_track_failure(row, "c16b71e:ok", FAIL, now=1000 + 99999) is False    # already said, no rewrite


def test_a_moved_head_restarts_the_clock_and_a_pass_clears_the_marks():
    row = {}
    policy.automerge_track_failure(row, "aaaaaaa:ok", FAIL, now=0)
    policy.automerge_track_failure(row, "aaaaaaa:ok", FAIL, now=policy.AUTOMERGE_BLOCK_AFTER_S)
    assert row["automerge_blocked"]
    policy.automerge_track_failure(row, "bbbbbbb:ok", FAIL, now=policy.AUTOMERGE_BLOCK_AFTER_S + 5)
    assert "automerge_blocked" not in row and row["automerge_failing"]["key"] == "bbbbbbb:ok"
    assert policy.automerge_clear_failure(row) is True and "automerge_failing" not in row
    assert policy.automerge_clear_failure(row) is False


def test_a_standing_block_makes_the_gate_the_owners_and_only_for_that_head():
    row = dict(GREEN, automerge_blocked={"key": "c16b71e:ok", "why": "prev'iu: refused"})
    assert cause.gate_of(row) == cause.MERGE_REFUSED_OTHER
    assert cause.gate_of(row, head="c16b71e216fa08") == cause.MERGE_REFUSED_OTHER
    assert cause.gate_of(row, head="9999999999") == cause.OK, "the branch moved: the old refusal says nothing"
    assert cause.gate_of(dict(GREEN)) == cause.OK


def test_the_owner_gets_a_merge_card_for_a_blocked_room_on_an_auto_merge_project():
    task = {"id": "t", "owner_hold": None, "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "",
            "cause": {"gate": cause.MERGE_REFUSED_OTHER, "why": "preview: refused"}}
    room = {"status": "finished", "merge_ok": True, "review_verdict": "ok", "review_ok": True, "test_green": True, "merge_asked": True}
    answer = st.task_state(task, room, ["t"], automerge=True)
    assert answer["next_actor"] == "owner" and answer["reason"]["code"] == "merge_refused"
    out = ib.inbox_answer({"components/pie-js": {"open": [dict(task, room=room)]}}, automerge={"components/pie-js"})
    assert [c["kind"] for c in out["cards"]] == ["merge"] and out["count"] == 1
    # without the block the same room is the rig's (auto-merge will do it) - no card
    quiet = dict(task, cause={"gate": cause.OK, "why": ""})
    assert st.task_state(quiet, room, ["t"], automerge=True)["next_actor"] == "rig"


def test_review_server_puts_the_standing_reason_on_the_cause(tmp_path):
    import json
    rs = conftest.load_review_server(tmp_path)
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    rs.SNAP_DIR = str(snaps)
    root = tmp_path / "projects" / "demo-proj" / "docs" / "TASKS"
    root.mkdir(parents=True)
    (root / "t.md").write_text("---\nid: t\nseverity: minor\nacceptance: \"it works\"\n---\n# t\n\nDo it.\n", encoding="utf-8")
    rs.PROJECTS_ROOT = str(tmp_path / "projects")
    row = {"task": "t", "projects": ["demo-proj"], "created": "2026-10-14T10:00:00Z", "branch": "task/x", "review_verdict": "ok",
           "merge_ok": True, "merge_why": "green", "automerge_blocked": {"key": "abc:ok", "why": "preview: refused"}}
    (snaps / "aaaaaaaa-0000.goal.json").write_text(json.dumps(row), encoding="utf-8")
    rs._stores.room_audit = lambda: {}
    rs._CACHE.clear()
    _hold, got = rs.task_cause_fields("demo-proj", "t", "", {"status": "finished", "updated": "2026-10-14T10:05:00Z"})
    assert got["gate"] == "merge_refused_other" and got["why"] == "preview: refused"


def _preview_store(bridge, state, stack="pv-x"):
    store = {"preview": {"state": state, "head": "headnow", "stack": stack}}
    sets, builds = [], []
    bridge.module.save_goal("pv-r", {"branch": "task/x"})
    bridge.module.branch_head = lambda cid, project: "headnow"
    bridge.module.card_load = lambda cid: store

    def fake_set(cid, new, extra=None, drop=()):
        sets.append(new)
        store["preview"] = dict(store["preview"], state=new, **(extra or {}))

    def fake_build(cid):
        builds.append(store["preview"]["state"])
        store["preview"]["state"] = "refused"          # the tree is still gone

    bridge.module._preview_set = fake_set
    bridge.module.card_build_preview = fake_build
    return sets, builds


def test_a_refused_preview_is_raised_again_once_per_head_then_blocks(bridge):
    sets, builds = _preview_store(bridge, "refused")
    assert bridge.module.preview_merge_check("pv-r", "p")[0] is False
    assert builds == ["wanted"], "card_build_preview only builds a wanted preview"
    assert bridge.module.preview_merge_check("pv-r", "p")[0] is False
    assert builds == ["wanted"], "not hammered every pass"


def test_a_lost_preview_that_comes_up_on_the_retry_passes(bridge):
    _sets, _builds = _preview_store(bridge, "lost")

    def fake_build(cid):
        bridge.module.card_load(cid)["preview"]["state"] = "up"

    bridge.module.card_build_preview = fake_build
    ok, why = bridge.module.preview_merge_check("pv-r", "p")
    assert ok is True, why


def _wire_pass(bridge, row, checks_ok):
    m = bridge.module
    m.save_goal("cid-am", row)
    m.project_policy = lambda projects: "auto-merge"
    m.merge_ask_key = lambda cid, projects, branch: "abc1234:ok"
    m.automerge_conditions = lambda cid: (checks_ok, [] if checks_ok else FAIL)
    m.send_card = lambda *a, **k: None
    m.AUTOMERGE_PASS_BUDGET = 1000
    m._automerge_cursor = 0


def _am_row():
    return {"branch": "task/x", "projects": ["components/pie-js"], "merge_ok": True, "review_verdict": "ok"}


def test_the_pass_blocks_a_room_whose_refusal_stands_and_unblocks_it_when_it_clears(bridge):
    _wire_pass(bridge, _am_row(), False)
    m = bridge.module
    m.auto_merge_pass()
    row = m.recall_goal("cid-am")
    assert row["automerge_failing"]["key"] == "abc1234:ok" and "automerge_blocked" not in row
    row["automerge_failing"]["since"] = time.time() - policy.AUTOMERGE_BLOCK_AFTER_S - 5     # the refusal has stood
    m.save_goal("cid-am", row)
    m.auto_merge_pass()
    assert "preview" in m.recall_goal("cid-am")["automerge_blocked"]["why"] or "прев'ю" in m.recall_goal("cid-am")["automerge_blocked"]["why"]
    m.automerge_conditions = lambda cid: (True, [("x", True, "ok")])
    m.auto_merge_pass()
    row = m.recall_goal("cid-am")
    assert "automerge_blocked" not in row and "automerge_failing" not in row and row.get("automerge_at")


def test_a_finished_room_the_drop_rule_would_release_is_not_adopted_again(bridge):
    m = bridge.module
    long_ago = (datetime.utcnow() - timedelta(hours=33)).isoformat() + "Z"
    item = {"id": "24bb6d41-7b60-4c04-a247-03216dad8387", "execution_status": "finished", "tags": {"source": "panel-dispatch"},
            "created_at": long_ago, "updated_at": long_ago}
    m.oh_get = lambda *a, **k: {"items": [item]}
    m.bound_conversation_ids = lambda: set()
    m.recall_goal = lambda cid: {"objective": "x", "branch": "task/x", "projects": ["components/pie-js"]}
    m._ROOMS_BORN = 0.0                              # a bridge that has run for decades: every room is "born here"
    assert m.adopt_rooms() == 0
    assert not m.STATE.get("rooms")
