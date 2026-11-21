"""The final attempt skips a lane whose head model already failed the task (rig-ladder-2026-11-19).

The final room of a burned task (`attemptlane.final_attempt_lane`) took the strongest free lane over the floor, avoiding only the model families the
review-fix rotation had written (`model_failed_families`). Rooms that burned the task another way - blocked, empty, a done over a red run, cut at the step
limit - wrote none, so the final room could open on the very model that failed (pie-js-64 s6 and pie-js-53 s2, 2026-11-18/19: the same head on
`strong`/`code` and on `reasoning`). Now every failed room's served model counts.
Tier 1: fake rows, tiers, ratings and gateway; no panel, no model.
"""
import importlib

import pytest

import conftest

PROJECT = "components/pie-js"
TASK = "pie-js-53-image-processors-reach-the-image-menu-s2-acceptance-menu-spec"
TEXT = "---\nid: x\n---\n"


def _tier(alias, model, paid=False, price="free"):
    return {"alias": alias, "model": model, "paid": paid, "price_class": price, "state": "ok", "weight": 1}


TIERS = [_tier("strong", "m/qwen"), _tier("reasoning", "m/step"), _tier("code", "m/beam"), _tier("plan", "m/paidone", True, "priced"),
         _tier("review", "m/gem")]
INDEX = {"m/qwen": {"coding": 70.0}, "m/step": {"coding": 75.0}, "m/beam": {"coding": 30.0}, "m/paidone": {"coding": 99.0}, "m/gem": {"coding": 72.1}}
GUARD = {"lane_floors": {"lanes": {"code": {"floor": 39.9, "category": "coding"}}}}


@pytest.fixture()
def lane(monkeypatch, tmp_path):
    """`final_attempt_lane` over fake goal records: `run(rooms, guard=GUARD, empties=())` -> (lane, why, notes written)."""
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    conftest._point_registry()
    legacy = importlib.import_module("rigcore._legacy_panel")
    ladder = importlib.import_module("rigcore.common.ladder")
    monkeypatch.setattr(legacy, "_ladder", ladder, raising=False)
    monkeypatch.setattr(legacy, "litellm_key", lambda: "k", raising=False)
    for name, value in (("SNAP_DIR", str(tmp_path / "goals")), ("PROJECTS_ROOT", str(tmp_path / "projects")), ("LITELLM", "http://gateway.invalid")):
        monkeypatch.setattr(legacy, name, value, raising=False)
    attemptlane = importlib.import_module("rigcore.panel.attemptlane")
    real = {"canonical": attemptlane._ind.canonical, "served": attemptlane._gateway.room_served_family}
    monkeypatch.setattr(attemptlane._gateway, "litellm_tiers", lambda *a, **k: TIERS)
    monkeypatch.setattr(attemptlane._gateway, "room_served_family", lambda counts, *a, **k: max(counts, key=counts.get) if counts else "")
    monkeypatch.setattr(attemptlane._ind, "rating_of", lambda model, idx, fields=("agentic", "overall"): next(
        (float(idx[model][f]) for f in fields if f in idx.get(model, {})), None))
    monkeypatch.setattr(attemptlane._ind, "canonical", lambda model, idx: model)
    monkeypatch.setattr(attemptlane._ind, "load_ratings", lambda *a, **k: INDEX)
    monkeypatch.setattr(attemptlane._parked, "final_due", lambda *a, **k: True)
    notes = []
    monkeypatch.setattr(attemptlane._parked, "note_final", lambda *a, **k: notes.append(a))
    monkeypatch.setattr(attemptlane._parked, "task_version", lambda *a, **k: "v0")

    def run(rooms, guard=GUARD, empties=()):
        monkeypatch.setattr(attemptlane._parked, "load_rows", lambda folder: rooms)
        monkeypatch.setattr(attemptlane._ind, "load_guard", lambda *a, **k: guard)
        store = {attemptlane._editsig.sig_key(PROJECT, TASK): {"empties": [{"cid": c, "at": 1.0} for c in empties]}} if empties else {}
        monkeypatch.setattr(attemptlane._editsig, "read_sig_store", lambda *a, **k: store)
        got_lane, why = attemptlane.final_attempt_lane(PROJECT, TASK, TEXT)
        return got_lane, why, list(notes)
    run.attemptlane = attemptlane
    run.real = real
    run.monkeypatch = monkeypatch
    return run


def _room(cid, served="m/step", **extra):
    row = {"_cid": cid, "task": TASK, "project": PROJECT, "projects": [PROJECT], "created": "2026-11-18T10:00:00.000000Z"}
    if served:
        row["served_models"] = {served: 40, "m/other": 2}
    row.update(extra)
    return row


FAILED_ENDINGS = {
    "blocked": {"outcome": "blocked"},
    "partial": {"outcome": "partial"},
    "done over a red run": {"outcome": "done", "test_green": False, "test_line": "Tests: 2 failed, 40 passed"},
    "done whose quote is in no output": {"outcome": "done", "outcome_quote_problem": "the acceptance quote is in no output of the room's calls"},
    "cut at the step limit": {"steps_out": {"at": 1.0}},
    "cut with no file changed": {"action_budget_cut": {"no_change": True, "steps": 120, "budget": 120}},
}


@pytest.mark.parametrize("ending", sorted(FAILED_ENDINGS))
def test_a_room_that_failed_the_task_any_way_keeps_its_model_from_the_final_room(lane, ending):
    got, why, notes = lane([_room("aaaa0001", **FAILED_ENDINGS[ending])])
    assert got == "review", "%s: the reasoning lane's head (m/step) served the failed room; the next strongest free head is taken" % ending
    assert "m/gem" in why and "failed the task before" not in why
    assert notes == []


def test_an_empty_room_counted_by_editsig_keeps_its_model_from_the_final_room(lane):
    got, _why, _notes = lane([_room("aaaa0002")], empties=["aaaa0002"])
    assert got == "review", "the room left nothing (editsig's count of this version): its model failed the task"


def test_with_no_other_lane_over_the_floor_the_failed_models_lane_is_taken_and_named(lane):
    high = {"lane_floors": {"lanes": {"code": {"floor": 74.0, "category": "coding"}}}}
    got, why, notes = lane([_room("aaaa0003", outcome="blocked")], guard=high)
    assert got == "reasoning", "only m/step clears the floor: the final room still opens, on it"
    assert "(its model m/step failed the task before: no other lane clears the floor)" in why
    assert notes == []


def test_a_task_with_no_failed_room_gets_the_strongest_lane_as_before(lane):
    rooms = [_room("aaaa0004", outcome="done", review_ok=True, outcome_quote_problem="quote not found"),  # its own review approved it
             _room("aaaa0005", merged=True, outcome="blocked"),                                           # merged: not the model's failure
             _room("aaaa0006", operator_stopped=True, outcome="partial"),                                 # the operator stopped it
             _room("aaaa0007", steps_out_skipped={"at": 1.0}, steps_out={"at": 1.0}),                     # an infrastructure end
             _room("aaaa0008")]                                                                           # no evidence of any ending
    got, why, _notes = lane(rooms)
    assert got == "reasoning" and "failed the task before" not in why


def test_the_rotations_own_record_still_counts(lane):
    got, _why, _notes = lane([_room("aaaa0009", served="", model_failed_families=["m/step"])])
    assert got == "review", "a family the review-fix rotation wrote is avoided as before"


def test_a_failed_room_that_names_no_served_model_adds_nothing_and_is_said(lane):
    got, why, _notes = lane([_room("aaaa0010", served="", outcome="blocked")])
    assert got == "reasoning", "no evidence of the model: the strongest lane, as before"
    assert "1 failed room(s) name no served model" in why


def test_no_lane_over_the_floor_is_still_recorded_for_the_owner_card(lane):
    none = {"lane_floors": {"lanes": {"code": {"floor": 99.5, "category": "coding"}}}}
    got, why, notes = lane([_room("aaaa0011", outcome="blocked")], guard=none)
    assert got == "" and "clears" in why and len(notes) == 1




def test_a_head_and_a_room_on_two_providers_are_one_model_through_the_gateways_own_table(lane):
    """Real `independence.canonical` and real `gateway.room_served_family`: the room was served by the model at one provider, the lane head is the same
    weights at another, and the rating-index spelling of the head (`modnv`: canonical drops `fp4` but not `nv`) differs from the family the gateway's
    `served` table names both by. The table is what decides, so the failed model is still recognised."""
    al, mp = lane.attemptlane, lane.monkeypatch
    mp.setattr(al._ind, "canonical", lane.real["canonical"])
    mp.setattr(al._gateway, "room_served_family", lane.real["served"])
    table = {"min_share": 0.5, "families": {"nvidia_nim/x/mod-nvfp4": "modfam", "openrouter/x/mod-nvfp4:free": "modfam"}}
    mp.setattr(al._gateway, "_served_section", lambda *a, **k: table)
    tiers = [_tier("strong", "m/qwen"), _tier("reasoning", "nvidia_nim/x/mod-nvfp4"), _tier("review", "m/gem")]
    mp.setattr(al._gateway, "litellm_tiers", lambda *a, **k: tiers)
    mp.setattr(al._ind, "load_ratings", lambda *a, **k: dict(INDEX, **{"nvidia_nim/x/mod-nvfp4": {"coding": 75.0}}))
    room = _room("aaaa0012", served="", outcome="blocked", served_models={"openrouter/x/mod-nvfp4:free": 40})
    got, why, _notes = lane([room])
    assert got == "review", "the head is the model the room failed on, named by the gateway's own table"
    assert "nvidia_nim/x/mod-nvfp4" not in why


def test_a_room_merged_by_git_is_not_a_failure(lane):
    got, _why, _notes = lane([_room("aaaa0013", outcome="blocked", merged_git=True)])
    assert got == "reasoning", "merged_git is a merge (mergetruth.is_merged)"
