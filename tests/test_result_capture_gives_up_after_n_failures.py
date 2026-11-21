"""rig-sweep-2026-11-19: a result capture that cannot succeed is not retried every minute.

Three rooms with no result tree were captured on every pass for three days (about 9,200 log lines). The agent-work sweep now counts the failures of a
room (`capture-failures.json` in the agent-work store), gives up after `rooms.result_capture_tries` with one note, and tries the room again only when
its status or updated time changes. A success clears the count. Tier 1, no network.
"""
import json
import types

import pytest

import rigcore.common.budgets as budgets
import rigcore.common.settings as settings
from rigcore.panel import agentwork as panelwork

CID = "12345678-1234-1234-1234-123456789abc"
OTHER = "22345678-1234-1234-1234-123456789abc"
LIMIT = 5
REASON = "no result tree available"


@pytest.fixture
def sweep(tmp_path, monkeypatch):
    store = tmp_path / "saved"
    store.mkdir()
    (store / "rooms.json").write_text(json.dumps({CID: dict(project="p", base=""), OTHER: dict(project="p", base="")}))
    state = dict(rows=[], calls=[], notes=[], fail={CID})
    notes = state["notes"]
    fake = types.SimpleNamespace(SNAP_DIR=str(tmp_path / "snap"), PROJECTS_ROOT=str(tmp_path / "root"),
                                 note_action=lambda what, target, result, caller=None: notes.append((what, target, result)))
    monkeypatch.setattr(panelwork, "panel", fake)
    monkeypatch.setattr(panelwork, "store", lambda: str(store))
    monkeypatch.setattr(panelwork, "agentwork_rows", lambda: state["rows"])
    monkeypatch.setattr(panelwork.work, "prune_results", lambda *a, **kw: None)
    monkeypatch.setattr(panelwork.work, "observe_active", lambda *a, **kw: None)

    def snapshot(cid, force=False):
        state["calls"].append(cid)
        if cid in state["fail"]:
            raise OSError(REASON)
        return {}

    monkeypatch.setattr(panelwork, "snapshot", snapshot)
    state["set_rows"] = lambda status="finished", updated="t1": state.update(
        rows=[dict(cid=c, status=status, updated=updated, project="p", projects="p", live=False) for c in (CID, OTHER)])
    state["set_rows"]()
    state["store"] = store
    return state


def passes(n):
    for _ in range(n):
        panelwork._sweep_agentwork()


def of(state, what, cid=CID):
    return [n for n in state["notes"] if n[0] == what and n[1] == cid]


def test_the_limit_is_a_registered_count_with_the_default_of_the_table():
    assert LIMIT == budgets.RESULT_CAPTURE_TRIES == settings.get("rooms.result_capture_tries")
    assert budgets.TABLE["RESULT_CAPTURE_TRIES"][0] == "count"


def test_a_room_that_cannot_be_captured_is_tried_n_times_then_given_up_with_one_note(sweep):
    passes(LIMIT + 7)
    assert sweep["calls"].count(CID) == LIMIT
    assert len(of(sweep, "room result capture failed")) == LIMIT
    gave_up = of(sweep, "room result capture given up")
    assert len(gave_up) == 1 and REASON in gave_up[0][2]
    assert sweep["notes"].index(gave_up[0]) > sweep["notes"].index(of(sweep, "room result capture failed")[-1])


def test_other_rooms_are_still_captured_while_one_is_given_up(sweep):
    passes(LIMIT + 3)
    assert sweep["calls"].count(OTHER) == LIMIT + 3
    assert of(sweep, "room result capture failed", OTHER) == []


def test_a_change_of_status_or_updated_time_tries_the_room_again(sweep):
    passes(LIMIT + 2)
    sweep["set_rows"](updated="t2")
    passes(LIMIT + 2)
    assert sweep["calls"].count(CID) == 2 * LIMIT
    assert len(of(sweep, "room result capture given up")) == 2
    sweep["set_rows"](status="error", updated="t2")
    passes(1)
    assert sweep["calls"].count(CID) == 2 * LIMIT + 1


def test_a_capture_that_succeeds_on_a_later_try_clears_the_count(sweep):
    passes(LIMIT - 1)
    sweep["fail"].clear()
    passes(1)
    assert CID not in json.loads((sweep["store"] / "capture-failures.json").read_text())
    sweep["fail"].add(CID)
    passes(LIMIT)
    assert sweep["calls"].count(CID) == (LIMIT - 1) + 1 + LIMIT, "the count started again from zero"
    assert len(of(sweep, "room result capture given up")) == 1


def test_the_failures_survive_a_restart_and_a_room_that_is_no_longer_tracked_drops_out(sweep):
    passes(2)
    saved = json.loads((sweep["store"] / "capture-failures.json").read_text())
    assert saved[CID]["n"] == 2 and saved[CID]["updated"] == "t1"
    (sweep["store"] / "rooms.json").write_text(json.dumps({OTHER: dict(project="p", base="")}))
    passes(1)
    assert json.loads((sweep["store"] / "capture-failures.json").read_text()) == {}


def test_a_room_that_has_not_ended_is_not_captured_or_counted(sweep):
    sweep["set_rows"](status="running")
    passes(3)
    assert sweep["calls"] == [] and sweep["notes"] == []
