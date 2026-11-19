"""model-guard's final write of guard.json does not revert what `model-plan` wrote there during the pass.

`model-guard` loads guard.json at the start of a pass, may call `replan()` in the middle of it (the planner then writes `served` and
`degraded` (and, since 2026-10-21, `lane_floors`) into the file under the store's lock), and wrote its whole in-memory state at the end without the lock - restoring the old `served`
and `degraded`. `write_state` now re-reads the file under the lock and carries those keys as they are on disk; everything else is its own.
Fixtures only: a file under tmp_path, the real `write_state` sliced out of the script."""
import json
import os
import sys
import time

import conftest

LITELLM = conftest.GATEWAY_DIR
sys.path.insert(0, LITELLM)
import gateway_store                                                     # noqa: E402

MODEL_GUARD_PATH = os.path.join(LITELLM, "model-guard")


def _write_state(path):
    seen = []
    ns = conftest.load_symbols_from_script(MODEL_GUARD_PATH, names=["write_state", "PLANNER_KEYS"], extra_globals={
        "gateway_store": gateway_store, "OUT": str(path), "time": time, "LANES": ("code",),
        "usable": lambda rows: [lane for lane, row in rows.items() if row.get("verdict") == "ok"],
        "lane_is_unfit": lambda rows, lane: False, "floors": lambda: {"code": 60},
        "record_lane_verdicts": lambda rows: seen.append(rows)})
    return ns["write_state"], ns["PLANNER_KEYS"]


def _planner_writes(path, **keys):
    gateway_store.update_json(str(path), lambda data: data.update(keys), default=dict)


def test_the_planners_keys_written_mid_pass_survive_the_guards_final_write(tmp_path):
    path = tmp_path / "guard.json"
    path.write_text(json.dumps({"version": 1, "written": 1, "lanes": {}, "served": {"written": 1, "day": {"code": {"ok": 5}}},
                                "degraded": {"code": "before the pass"}, "lane_floors": {"version": 1, "written": 1, "lanes": {"review": {"floor": 50.0}}},
                                "lane_roles": {"version": 1, "written": 1, "lanes": {"review": {"client": "no"}}}}), encoding="utf-8")
    write_state, keys = _write_state(path)
    assert keys == ("served", "degraded", "lane_floors", "lane_roles", "lane_order", "lane_cards"), "core fa781282 adds the lane cards the planner publishes"
    state = json.loads(path.read_text(encoding="utf-8"))                 # the pass starts: load_state()
    _planner_writes(path, served={"written": 2, "day": {"code": {"ok": 99}}}, degraded={"strong": "after the replan"},
                    lane_floors={"version": 1, "written": 2, "lanes": {"review": {"floor": 57.0}}},
                    lane_roles={"version": 1, "written": 2, "lanes": {"review": {"client": "think"}}})   # replan(), mid-pass
    rows = {"code": {"verdict": "ok", "seconds": 1.0}}
    write_state(state, rows, [{"kind": "deny"}], 0, "", "code")
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk["served"] == {"written": 2, "day": {"code": {"ok": 99}}}, "the planner's figure, not the one the pass started with"
    assert on_disk["degraded"] == {"strong": "after the replan"}
    assert on_disk["lane_floors"]["lanes"]["review"]["floor"] == 57.0, "the floors the planner published, not the ones the pass started with"
    assert on_disk["lane_roles"]["lanes"]["review"]["client"] == "think", "the lane roles the planner published (what a client may call), not the ones the pass started with"
    assert on_disk["lanes"] == rows and on_disk["actions"] == [{"kind": "deny"}] and on_disk["recommended_lane"] == "code" and on_disk["floors"] == {"code": 60}
    assert state["served"] == on_disk["served"], "the in-memory state follows the file, so a later write of the same pass keeps them too"
    write_state(state, rows, [], 0, "", "code")
    assert json.loads(path.read_text(encoding="utf-8"))["degraded"] == {"strong": "after the replan"}


def test_a_key_the_planner_removed_is_not_brought_back_from_the_passs_memory(tmp_path):
    path = tmp_path / "guard.json"
    path.write_text(json.dumps({"version": 1, "served": {"written": 1}, "degraded": {"code": "x"}}), encoding="utf-8")
    write_state, _ = _write_state(path)
    state = json.loads(path.read_text(encoding="utf-8"))
    gateway_store.update_json(str(path), lambda data: data.pop("degraded") and None, default=dict)
    write_state(state, {}, [], 0, "", "")
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert "degraded" not in on_disk and "degraded" not in state and on_disk["served"] == {"written": 1}


def test_a_first_write_with_no_file_still_works(tmp_path):
    path = tmp_path / "fresh" / "guard.json"
    write_state, _ = _write_state(path)
    write_state({}, {"code": {"verdict": "ok"}}, [], 0, "", "code")
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk["usable_lanes"] == ["code"] and "served" not in on_disk
