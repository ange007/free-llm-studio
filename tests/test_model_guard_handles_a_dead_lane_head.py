"""model-guard's own path for a lane head that answers rubbish, and the one it does not have (model-repair's evidence).

Measured 2026-10-18 on LXC 104 over the 14 days of journal (2026-10-04 .. 2026-10-18): `model-repair` found a broken tier
in 44 runs (21 a timeout, 7 a spent 429, 8 a proxy that was restarting, 8 other, the rest prose). In 2 of them did
`model-guard` take a deny / re-plan action naming one of those tiers within 30 minutes before or 10 after. The reasons are in
`main()` of model-guard: its full sweep asks `LANES = code, review, reasoning, plan` (not `fast`), and only a head that
answers `prose` or `garbage` is denied and re-planned with `--urgent`. A head that does not answer (`dead`: a timeout, a
429) is read as a spent allowance: with other lanes usable the guard does nothing about it.

So model-repair is not retired by this change. The two tests pin both halves against the real `main()` of model-guard, with
every collaborator but `broken()` and `usable()` stubbed: a prose head is denied and the planner is called with
`urgent={lane: head}` (the urgent path `litellm-reload --urgent` hangs on); a dead head among usable lanes is neither.
"""
import os
import sys

import conftest

MODEL_GUARD_PATH = os.path.join(conftest.REPO_ROOT, "core", "litellm", "model-guard")
LANES = ("code", "review", "reasoning", "plan")


class _Done(Exception):
    """Raised by the stubbed re-measure that follows a re-plan: everything the test is about has happened by then."""


def _rows(**verdicts):
    return {lane: {"verdict": verdicts.get(lane, "ok"), "seconds": 3.0, "served": "provider/%s-head" % lane,
                   "detail": "x", "checked": 1} for lane in LANES}


def _run_main(monkeypatch, tmp_path, rows, finish_after_replan):
    calls = {"deny": [], "replan": [], "write_state": []}

    class _Gate:
        @staticmethod
        def gate(cost, say=None):
            return {lane: (True, "") for lane, *_ in cost}

    def replan(dry_run, urgent=None):
        calls["replan"].append(urgent)
        return True

    def measure(token, confirm_bad=True):
        if finish_after_replan:
            raise _Done()
        return rows

    names = ["main", "usable", "broken", "LANES"]
    ns = conftest.load_symbols_from_script(MODEL_GUARD_PATH, names=names, extra_globals={
        "__doc__": "model-guard test\n", "LOCK": str(tmp_path / "guard.lock"), "say": lambda *a, **k: None,
        "key": lambda: "token", "load_state": lambda: {}, "check_served_lanes": lambda token: None,
        "budget_gate": _Gate, "served_now": lambda lane: rows[lane]["served"],
        "PROBE_TOKENS": 1000, "measure_guarded": lambda token: (rows, False), "measure": measure,
        "catalogue_key": lambda served: served, "replan": replan,
        "deny": lambda model, verdict, detail, dry_run: calls["deny"].append((model, verdict)) or True,
        "fit_usable": lambda r: True, "best_lane": lambda r: "code", "point_agent_alias": lambda best, r: False,
        "write_state": lambda *a, **k: calls["write_state"].append(a), "only_quota": lambda r: False,
        "AGENT_REQUEST_TOKENS": 1000, "floors": lambda: {}, "os": os, "sys": sys,
    })
    import argparse
    import filestore
    import io
    import time
    ns.update({"argparse": argparse, "fs": filestore, "io": io, "time": time})
    monkeypatch.setattr(sys, "argv", ["model-guard"])
    try:
        ns["main"]()
    except _Done:
        pass
    return calls


def test_a_head_that_answers_prose_is_denied_and_the_lane_is_replanned_urgently(monkeypatch, tmp_path):
    rows = _rows(code="prose")
    calls = _run_main(monkeypatch, tmp_path, rows, finish_after_replan=True)
    assert calls["deny"] == [("provider/code-head", "prose")], calls
    assert calls["replan"] == [{"code": "provider/code-head"}], (
        "the dead head is handed to the planner as an `urgent` one, which is what makes the reload skip its wait")


def test_a_head_that_does_not_answer_among_usable_lanes_is_left_to_model_repair(monkeypatch, tmp_path):
    """The gap model-repair covers (21 of its 44 episodes were a timeout): `dead` is a spent allowance to model-guard."""
    rows = _rows(code="dead")
    calls = _run_main(monkeypatch, tmp_path, rows, finish_after_replan=False)
    assert calls["deny"] == [] and calls["replan"] == [], calls
