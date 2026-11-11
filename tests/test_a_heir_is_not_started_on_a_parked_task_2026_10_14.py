"""A heir, a findings room or a fix round is not opened on a task that may get no more rooms (2026-10-14).

Measured: task `foundation-test-15-base-state-runs-only-beside-kontrl` was parked for the owner (three rooms rejected by their own review),
and at 15:30 UTC the bridge still created a clean-round heir on it (room c7292616, parent ba8ed6fb). The dispatcher respected the park; the
bridge's creation paths did not. Now `admission.task_hold_refusal` is the one check (`dispatch.start_conversation` asks it for every heir,
clean round, findings room and fix round) and it reads the same `rigcore.common.parked` rule the dispatcher does. Tier 1.
"""
import json
import os
import time

import pytest

import conftest

PROJECT, TASK, PRED = "libs/@foundation", "foundation-test-15-base-state", "ba8ed6fb-0000-0000-0000-000000000000"
OPEN_FILE = "---\nseverity: low\nacceptance: it passes\n---\n# the task\n"
BLOCKED_FILE = "---\nseverity: low\nacceptance: it passes\nblocked_on: needs a person: two rules contradict\n---\n# the task\n"


@pytest.fixture
def gate(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.admission as A
    import rigcore.common.parked as P
    state = {"file": (OPEN_FILE, False), "told": [], "marked": [], "rooms": []}

    def read_file(project, task):
        text, in_done = state["file"]
        if in_done:
            return {}, "", True
        meta, _body = A._taskfile.parse(text)
        return A._taskfile.flat(meta), text, False
    monkeypatch.setattr(A, "task_file_state", read_file)
    monkeypatch.setattr(A._records, "recall_goal", lambda cid: state.get("pred") or {})
    monkeypatch.setattr(A._records, "update_goal", lambda cid, fn: state["marked"].append((cid, (lambda r: (fn(r), r)[1])({}))))
    monkeypatch.setattr(A._records, "card_record_outcome", lambda cid, action, st, text, source, payload=None: state["told"].append((cid, text)))
    monkeypatch.setattr(A._common, "log", lambda tag, text, *a, **k: state.setdefault("log", []).append(text))
    monkeypatch.setattr(P, "load_rows", lambda folder: state["rooms"])
    state["A"], state["P"] = A, P
    return state


def _park(state, at=None):
    state["P"].park(state["A"]._config.SNAP_DIR, PROJECT, TASK, "rejected", "the review rejected 3 rooms of the task", "391e548c", "task/x",
                    now=at or time.time())


def test_a_heir_on_a_parked_task_is_refused_and_its_predecessor_is_marked_ended(gate):
    os.makedirs(gate["A"]._config.SNAP_DIR, exist_ok=True)
    _park(gate)
    why = gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED)
    assert why.startswith("parked for the owner (rejected") and "391e548c" in why
    assert gate["marked"] == [(PRED, {"task_parked": "held"})], "the predecessor ends with the reason: no pass asks again"
    assert gate["told"] and "parked for the owner" in gate["told"][0][1]


def test_the_refusal_is_remembered_per_task_and_told_once_until_the_file_or_the_park_changes(gate):
    os.makedirs(gate["A"]._config.SNAP_DIR, exist_ok=True)
    _park(gate, at=1000.0)
    for _ in range(3):
        assert gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED)
    assert len(gate["marked"]) == 1 and len(gate["told"]) == 1 and len(gate["log"]) == 1
    gate["file"] = (OPEN_FILE + "an edit\n", False)                                  # the owner edited the file after the park
    assert not gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED), "2026-11-11: an owner edit after a park of any kind lifts it (parked.park_over)"
    gate["P"].park(gate["A"]._config.SNAP_DIR, PROJECT, TASK, "rejected", "again", "07de3cc8", "task/y", now=time.time() + 60)   # another room parked it
    assert gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED)
    assert len(gate["told"]) == 2


def test_a_findings_room_on_a_blocked_on_task_is_refused_until_a_cleared_on_dated_today_or_later(gate):
    gate["file"] = (BLOCKED_FILE, False)
    assert "blocked_on: needs a person" in gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED)
    gate["file"] = (BLOCKED_FILE.replace("blocked_on", "cleared_on: 2020-01-01\nblocked_on", 1), False)
    assert gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED), "an old date is a mark's clearing, not an answer to the block"
    today = time.strftime("%Y-%m-%d", time.gmtime())
    gate["file"] = (BLOCKED_FILE.replace("blocked_on", "cleared_on: %s\nblocked_on" % today, 1), False)
    assert gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED) == ""


def test_a_task_in_done_is_refused(gate):
    gate["file"] = ("", True)
    assert "docs/TASKS/done/" in gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED)


def test_an_operator_stop_on_the_predecessor_is_refused(gate):
    gate["pred"] = {"operator_stopped": {"at": 1.0, "why": "stopped"}}
    assert "operator stop" in gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED)


def test_a_person_may_override_and_a_reviewer_serves_a_merge_and_an_open_task_is_free(gate):
    os.makedirs(gate["A"]._config.SNAP_DIR, exist_ok=True)
    _park(gate)
    assert gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED, operator=True) == ""
    assert gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED, reviewer=True) == ""
    assert gate["A"].task_hold_refusal([PROJECT], "", replaces=PRED) == "", "a room with no task file is not judged"
    gate["P"]._fs.discard(os.path.join(gate["A"]._config.SNAP_DIR, gate["P"].FILE))
    assert gate["A"].task_hold_refusal([PROJECT], TASK, replaces=PRED) == ""


def test_start_conversation_asks_the_check_for_a_heir_and_a_person_overrides_it(gate, monkeypatch):
    import rigcore.dispatch as D
    os.makedirs(gate["A"]._config.SNAP_DIR, exist_ok=True)
    _park(gate)
    monkeypatch.setattr(D._admission, "task_done_refusal", lambda *a, **k: "")
    monkeypatch.setattr(D, "projects_taken", lambda projects: [])
    asked = []
    real = D._admission.task_hold_refusal
    monkeypatch.setattr(D._admission, "task_hold_refusal", lambda *a, **k: asked.append(k) or real(*a, **k))
    assert D.start_conversation("go on", projects=[PROJECT], inherit_from=PRED, role="heir", task=TASK) is None
    assert asked[0]["operator"] is False and asked[0]["replaces"] == PRED
    monkeypatch.setattr(D._admission, "may_start", lambda *a, **k: (False, "no place"))   # past the hold: stops at the place gate instead
    assert D.start_conversation("go on", projects=[PROJECT], inherit_from=PRED, role="heir", task=TASK, owner=True) is None
    assert asked[1]["operator"] is True and len(gate["told"]) == 1, "the override was not refused (no second refusal told)"


def test_there_is_one_implementation_the_dispatcher_imports(gate):
    import rigcore.common.parked as P
    source = conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-autodispatch"))
    # `owner_hold_detail` since 2026-11-04: the dispatcher reads the hold's kind too (who fixes it, `eligibility.fix_shadow`) - the same one rule
    assert "_parked.owner_hold_detail(" in source and "_parked.file_hold(" in source and "_editsig.cleared_used(" in source
    for gone in ("def parse_cleared_on", "CLEARED_ON_RE = ", "_parked.ladder_end(run_read(\"rows\"), project, task, since=cleared)\n    if ended == \"park\""):
        assert gone not in source, "the dispatcher keeps no copy of the rule"
    assert "_parked.owner_hold_detail(" in open(gate["A"].__file__, encoding="utf-8").read(), "the bridge's gate asks the same rule, with its kind (`task_hold_detail`)"
    assert P.owner_hold and P.file_hold and P.cleared_epoch
