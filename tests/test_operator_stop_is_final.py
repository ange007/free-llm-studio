"""A room the operator stopped or abandoned is never woken by anything automatic, and a nudge is a start like any other.

Measured 2026-10-13 on CT 109, rooms of one task (pie-js-30 s0):
  * 20:50:49 the operator released c574456b (the newer attempt); 20:50:53 stopped its reviewer ea55be67.
  * By 20:51:35 357e08fd - the finished ORIGINAL attempt, its fix round queued since 19:25 and refused only for `on_it` and full
    lanes - was running: the release had freed exactly the place and lane the queued round waited for.
  * 21:01:25 `verdict_nudge_once` sent the stopped reviewer ea55be67 a message with `run: true`: a start nobody asked the gate about.
    21:00:21 the dispatcher had resumed d6eb44ce through the gate (2 of 3 lanes), so the nudge made it "4 з 3".
Four causes, one test group each.
"""
import json
import os

import pytest

import conftest
from rigcore.common import places


# ---------------------------------------------------------------------------- 1 the mark itself (pure rule)

def test_an_operator_stop_is_rig_stopped_but_does_not_free_the_place():
    held = {places.OPERATOR_STOP: {"at": 1.0, "why": "panel stop"}}
    assert places.operator_stopped(held) and places.rig_stopped(held)
    assert not places.abandoned(held)             # the stopped room still belongs to its task: no second room on it
    assert not places.operator_stopped({}) and not places.operator_stopped(None)


# ---------------------------------------------------------------------------- 2 the goal records (mark, lift, siblings)

@pytest.fixture
def snap(tmp_path):
    conftest.load_bridge(tmp_path, free_project=False)            # puts rigcore on the path, points RIG_GOAL_DIR at tmp
    import rigcore.records as records
    d = tmp_path / "snaps"
    d.mkdir()

    def put(cid, **row):
        (d / ("%s.goal.json" % cid)).write_text(json.dumps(row), encoding="utf-8")

    def get(cid):
        return json.loads((d / ("%s.goal.json" % cid)).read_text(encoding="utf-8"))
    return records, str(d), put, get


def test_mark_and_lift_touch_only_an_existing_record(snap):
    records, d, put, get = snap
    put("a", task="t")
    assert records.mark_operator_stop("a", "panel stop", snap_dir=d)
    assert places.operator_stopped(get("a")) and get("a")["task"] == "t"
    assert not records.mark_operator_stop("ghost", snap_dir=d)                     # never makes a record
    assert not os.path.exists(os.path.join(d, "ghost.goal.json"))
    assert records.clear_operator_stop("a", snap_dir=d) is True
    assert not places.operator_stopped(get("a"))
    assert records.clear_operator_stop("a", snap_dir=d) is False


def test_abandoning_a_room_parks_its_finished_original_and_its_reviewer_only(snap):
    """357e08fd (finished original), ea55be67 (the abandoned room's reviewer): marked. A running sibling, a merged one, another
    task and another room's reviewer: left alone."""
    records, d, put, get = snap
    put("c574456b", task="pie-js-30")
    put("357e08fd", task="pie-js-30")
    put("ea55be67", review_of="c574456b", task="pie-js-30")
    put("running1", task="pie-js-30")
    put("merged1", task="pie-js-30", merged=True)
    put("other", task="pie-js-31")
    put("othersreviewer", review_of="other", task="pie-js-31")
    marked = records.park_siblings("c574456b", is_live=lambda cid: cid == "running1", snap_dir=d)
    assert sorted(marked) == ["357e08fd", "ea55be67"]
    for cid in ("357e08fd", "ea55be67"):
        assert places.operator_stopped(get(cid)), cid
    for cid in ("c574456b", "running1", "merged1", "other", "othersreviewer"):
        assert not places.operator_stopped(get(cid)), cid


# ---------------------------------------------------------------------------- 3 the gate refuses an automatic wake of a stopped room

@pytest.fixture
def gate(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.admission as admission
    world = {"status": "paused", "row": {}, "cleared": []}
    monkeypatch.setattr(admission._canvas, "oh_get", lambda path, **kw: {
        "id": "r", "execution_status": world["status"], "tags": {"project": "p", "task": "t"}})
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: dict(world["row"]))
    monkeypatch.setattr(admission._records, "clear_operator_stop", lambda cid, **kw: world["cleared"].append(cid))
    monkeypatch.setattr(admission, "may_start", lambda *a, **kw: (True, ""))
    return admission, world


def test_an_automatic_resume_of_an_operator_stopped_room_is_refused(gate):
    admission, world = gate
    world["row"] = {places.OPERATOR_STOP: {"at": 1.0}}
    assert admission.may_resume("r") == (False, admission.OPERATOR_STOPPED)
    world["row"] = {}
    assert admission.may_resume("r") == (True, "")


def test_the_operators_own_resume_passes_and_lifts_the_stop(gate):
    admission, world = gate
    world["row"] = {places.OPERATOR_STOP: {"at": 1.0}}
    assert admission.may_resume("r", operator=True) == (True, "")
    assert world["cleared"] == ["r"]
    world["cleared"].clear()
    admission.may_resume("r", operator=True, grant=False)         # a read-only question lifts nothing
    assert world["cleared"] == []


def test_a_running_room_needs_nothing_even_when_marked(gate):
    admission, world = gate
    world["status"], world["row"] = "running", {places.OPERATOR_STOP: {"at": 1.0}}
    assert admission.may_resume("r") == (True, "")


def test_the_bridge_asks_its_telegram_buttons_as_the_operator():
    here = os.path.dirname(__file__)
    src = open(os.path.join(here, "..", "devtools-stacks", "studio-bridge", "bridge.py"), encoding="utf-8").read()
    assert (src + conftest.rigcore_sources()).count("operator=True") >= 4 and "mark_operator_stop(" in src + conftest.rigcore_sources()
    assert "from rigcore.admission import may_resume, may_start" in src   # goal-watch's queue asks `b.may_start`: it must exist there


# ---------------------------------------------------------------------------- 4 the reviewer's nudge is a start

@pytest.fixture
def nudge(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.review.verdict as verdict
    world = {"row": {}, "sent": [], "saved": [], "may": (True, "")}
    monkeypatch.setattr(verdict._records, "recall_goal", lambda cid: dict(world["row"]))
    monkeypatch.setattr(verdict._records, "save_goal", lambda cid, row: world["saved"].append(dict(row)))
    monkeypatch.setattr(verdict._canvas, "send_message", lambda cid, text: world["sent"].append(cid))
    monkeypatch.setattr(verdict._admission, "may_resume", lambda cid, **kw: world["may"])
    return verdict, world


def test_a_stopped_reviewer_is_not_nudged(nudge):
    verdict, world = nudge
    world["row"] = {places.OPERATOR_STOP: {"at": 1.0}}
    assert verdict.verdict_nudge_once("ea55be67") is False       # falls through to `no_verdict`, never a message
    assert world["sent"] == [] and world["saved"] == []


def test_a_nudge_waits_for_a_lane_and_is_asked_again(nudge):
    verdict, world = nudge
    world["may"] = (False, "лейни зайняті: 3 з 3 (a, b, c)")
    assert verdict.verdict_nudge_once("ea55be67") is True        # "asked": the round is not spent, the verdict not landed
    assert world["sent"] == [] and world["saved"] == []           # and it is not marked nudged, so the next pass asks again
    world["may"] = (True, "")
    assert verdict.verdict_nudge_once("ea55be67") is True
    assert world["sent"] == ["ea55be67"] and world["saved"][0]["verdict_nudged"] is True


# ---------------------------------------------------------------------------- 5 the panel

def test_the_panel_refuses_a_rig_timer_for_a_stopped_room_and_only_a_person_lifts_it(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    snaps = tmp_path / "run-snapshots"
    (snaps / "r1.goal.json").write_text(json.dumps({"task": "t"}), encoding="utf-8")
    rs.SNAP_DIR = str(snaps)
    timer = {"ua": "rig-autodispatch/1 (+scheduled dispatch; free-llm)"}
    lane_follow = {"ua": "free-llm/1.0 (+https://github.com/free-llm; model routing gateway)"}
    person = {"ua": "curl/8.14.1"}
    assert rs._stopped_refusal("r1", timer) == ""                                    # not stopped yet
    assert rs._operator_mark("r1", "stop") == ["stop"]
    assert "operator" in rs._stopped_refusal("r1", timer) and rs._stopped_refusal("r1", lane_follow)
    assert rs._stopped_refusal("r1", person) == ""                                   # the operator may run it
    assert rs._operator_mark("r1", "resume", timer) == []                            # a timer's run lifts nothing
    assert places.operator_stopped(json.loads((snaps / "r1.goal.json").read_text(encoding="utf-8")))
    assert rs._operator_mark("r1", "resume", person) == ["lifted"]
    assert rs._stopped_refusal("r1", timer) == ""
