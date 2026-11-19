"""F3 step 1 (docs/plans/PLAN-fl-orchestrate-integration.md): the review-convergence data cut that decides the cap - keep
AUTO_FIX_ROUNDS_MAX at 2, lower it, or cap on "no NEW finding" instead of the count. The cut is `rig/review-convergence-report`,
run read-only on the host where the goal records are. These fixture tests pin what it measures, so the live numbers are read
against a known shape: a rejection (a non-void `changes` round) is counted per round, per head (the model that issued it), per
lane and per rung, and what follows it - ok, another changes (split into repeat_only / with_new / no_repeat_data from
`repeat_of`), or no next round - with the fix rounds sent in between and the `repeat_escalations` total.
"""
import importlib.machinery
import importlib.util
import json
import os
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(REPO, "rig", "review-convergence-report")

NOW = 1_797_000_000.0          # a fixed "now" so the window math is deterministic
H = 3600.0


def _mod():
    loader = importlib.machinery.SourceFileLoader("review_convergence_report", PATH)
    spec = importlib.util.spec_from_loader("review_convergence_report", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _room(cid, hist, ladder=None, fixes=(), repeat_escalations=0, review_of=None):
    row = {"task": "t-%s" % cid, "ladder_state": ladder or {},
           "fix_rounds_history": [{"at": t} for t in fixes], "repeat_esc": 0}
    row["review_rounds_history"] = hist
    row["repeat_escalations"] = repeat_escalations
    if review_of:
        row["review_of"] = review_of
    path = os.path.join(cid + ".goal.json")
    return path, row


def _write(snap, *rooms):
    for path, row in rooms:
        with open(os.path.join(snap, path), "w", encoding="utf-8") as handle:
            json.dump(row, handle)


def _round(n, verdict, model, at, findings=(), repeat_escalation=0, void=False):
    entry = {"round": n, "model": model, "verdict": verdict, "findings": list(findings), "at": at}
    if void:
        entry["void"] = True
    return entry


def _f(where, what, repeat_of=None):
    f = {"where": where, "what": what}
    if repeat_of is not None:
        f["repeat_of"] = repeat_of
    return f


def test_the_fixture_cut_counts_rejections_and_what_follows(tmp_path):
    snap = str(tmp_path / "snap")
    os.makedirs(snap)
    _write(snap,
           # A: rejected once (round 1, static), ok in round 2
           _room("aaa", [
               _round(1, "changes", "review-static", NOW - 6 * H, [_f("a.py:1", "broken")]),
               _round(2, "ok", "review-static", NOW - 5 * H)]),
           # B: approved in round 1, never rejected
           _room("bbb", [_round(1, "ok", "review-static", NOW - 6 * H)]),
           # C: rejected twice; the second rejection repeats the first's findings; a fix round ran in between;
           #   ok in round 3; the room is on the strong rung now
           _room("ccc", [
               _round(1, "changes", "gpt-x", NOW - 6 * H, [_f("a.py:1", "broken")]),
               _round(2, "changes", "gpt-x", NOW - 4 * H, [_f("a.py:1", "broken", repeat_of=1)]),
               _round(3, "ok", "gpt-x", NOW - 3 * H)],
               ladder={"lane": "strong", "rung": "strong"}, fixes=(NOW - 4.5 * H,), repeat_escalations=1),
           # D: rejected twice; the second rejection adds a NEW finding besides the repeat
           _room("ddd", [
               _round(1, "changes", "claude-y", NOW - 6 * H, [_f("a.py:1", "broken")]),
               _round(2, "changes", "claude-y", NOW - 4 * H, [_f("a.py:1", "broken", repeat_of=1), _f("b.py:2", "worse")])],
               ladder={"lane": "code", "rung": "code"}, repeat_escalations=1),
           # E: a reviewer room (review_of) - not a task room, not counted
           _room("eee", [_round(1, "changes", "gpt-x", NOW - 6 * H)], review_of="aaa"),
           # F: a void round is not a rejection; the ok stands at round 2
           _room("fff", [
               _round(1, "changes", "gpt-x", NOW - 6 * H, [], void=True),
               _round(2, "ok", "gpt-x", NOW - 5 * H)]),
           # G: retired room (.gone): rejected once, no next round
           _room("ggg", [_round(1, "changes", "gpt-x", NOW - 6 * H)], ladder={"lane": "code", "rung": "code"}))
    # the same room again, retired: load() reads *.goal.json.gone too, so G above counts once from the live name and once from .gone;
    # keep only the .gone copy to test the retired path on its own
    os.remove(os.path.join(snap, "ggg.goal.json"))
    with open(os.path.join(snap, "ggg.goal.json.gone"), "w", encoding="utf-8") as handle:
        json.dump(_room("ggg", [_round(1, "changes", "gpt-x", NOW - 6 * H)], ladder={"lane": "code", "rung": "code"})[1], handle)
    M = _mod()
    out = M.report(M.load(snap, 0.0), 0.0)

    assert out["rooms_reviewed"] == 6, out
    assert out["rejects_total"] == 6, out
    by_round = out["by_round"]
    assert by_round["1"] == {"rejects": 4, "to_ok": 1, "to_changes": 2, "to_end": 1}, by_round
    assert by_round["2"] == {"rejects": 2, "to_ok": 1, "to_end": 1}, by_round
    assert out["followed"] == {"ok": 2, "changes": 2, "end": 2, "changes_repeat_only": 1, "changes_with_new": 1}, out["followed"]
    assert out["fix_between"] == {"with_fix": 1, "no_fix": 5}, out
    assert out["repeat_escalations"] == 2, out
    assert out["rooms_first_ok_round"] == {"1": 1, "2": 1}, out          # B at round 1, F at round 2 (its round 1 was void)


def test_the_per_head_lane_and_rung_tables_split_the_same_rejections(tmp_path):
    snap = str(tmp_path / "snap")
    os.makedirs(snap)
    _write(snap,
           _room("aaa", [
               _round(1, "changes", "review-static", NOW - 6 * H),
               _round(2, "ok", "review-static", NOW - 5 * H)], ladder={"lane": "code", "rung": "base"}),
           _room("bbb", [
               _round(1, "changes", "gpt-x", NOW - 6 * H),
               _round(2, "changes", "gpt-x", NOW - 5 * H)], ladder={"lane": "strong", "rung": "strong"}))
    M = _mod()
    out = M.report(M.load(snap, 0.0), 0.0)
    assert out["by_model"]["review-static"] == {"rejects": 1, "to_ok": 1}, out["by_model"]
    assert out["by_model"]["gpt-x"] == {"rejects": 2, "to_changes": 1, "to_end": 1}, out["by_model"]
    assert out["by_kind"] == {"static": {"rejects": 1, "to_ok": 1},
                              "agent": {"rejects": 2, "to_changes": 1, "to_end": 1}}, out["by_kind"]
    assert out["by_lane"]["code"] == {"rejects": 1, "to_ok": 1}
    assert out["by_lane"]["strong"] == {"rejects": 2, "to_changes": 1, "to_end": 1}
    assert out["by_rung"]["base"] == {"rejects": 1, "to_ok": 1}
    assert out["by_rung"]["strong"] == {"rejects": 2, "to_changes": 1, "to_end": 1}


def test_the_decision_inputs_are_the_numbers_the_cap_decision_reads(tmp_path):
    snap = str(tmp_path / "snap")
    os.makedirs(snap)
    _write(snap,
           _room("ccc", [
               _round(1, "changes", "gpt-x", NOW - 6 * H),
               _round(2, "changes", "gpt-x", NOW - 5 * H, [_f("a.py:1", "broken", repeat_of=1)]),
               _round(3, "ok", "gpt-x", NOW - 4 * H)]),
           _room("ddd", [
               _round(1, "changes", "gpt-x", NOW - 6 * H),
               _round(2, "changes", "gpt-x", NOW - 5 * H)]))
    M = _mod()
    out = M.report(M.load(snap, 0.0), 0.0)
    d = out["decision_inputs"]
    assert d["rejects_from_round_2_on"] == 2, d
    assert d["of_those_to_ok"] == 1, d
    assert d["second_rejection_repeat_only"] == 1, d
    assert d["second_rejection_with_new_findings"] == 0, d
    # the note names the three options the plan gives
    for word in ("keep AUTO_FIX_ROUNDS_MAX at 2", "lower it", "no-NEW-finding"):
        assert word in d["note"], d["note"]


def test_a_room_outside_the_window_is_not_counted(tmp_path):
    snap = str(tmp_path / "snap")
    os.makedirs(snap)
    old = NOW - 90 * 24 * H                     # far outside any window
    _write(snap, _room("aaa", [_round(1, "changes", "gpt-x", old), _round(2, "ok", "gpt-x", old + H)]))
    M = _mod()
    out = M.report(M.load(snap, NOW - 30 * 24 * H), NOW - 30 * 24 * H)
    assert out["rooms_reviewed"] == 0 and out["rejects_total"] == 0, out


def test_main_prints_the_report_as_json(tmp_path, capsys):
    snap = str(tmp_path / "snap")
    os.makedirs(snap)
    _write(snap, _room("aaa", [_round(1, "changes", "review-static", NOW - 6 * H), _round(2, "ok", "review-static", NOW - 5 * H)]))
    M = _mod()
    import sys as _sys
    old = _sys.argv
    _sys.argv = ["review-convergence-report", "--days", "30", "--snap", snap]
    try:
        M.main()
    finally:
        _sys.argv = old
    out = json.loads(capsys.readouterr().out)
    assert out["days"] == 30 and out["rejects_total"] == 1, out
