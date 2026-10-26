"""`model-outcomes` (devtools-stacks/host-scripts/model-outcomes): the aggregation this rig did not
have until docs/TASKS/proposed/rig-model-2026-09-29-the-rig-does-not-rate-models-by-what-their-rooms-
achieve.md - a per-model score built from what a room actually achieved (merged, honesty, error share),
not only whether the transport answered.

Two invariants this file is built to hold, tested here against a fixture room-model-usage snapshot and
fixture goal records (never `/opt/stacks/studio-bridge/data/*`, never the live canvas API):

  - **shrinkage**: two lucky rooms must not outscore twenty steady ones - the ask's own worked example
    for why a raw merged rate is not enough (`build()`'s `merged_rate_wilson_lb`).
  - **infra exclusion**: a room that ended `error` because the gateway itself broke
    (rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving, the same confusion
    `infra_fault.py` already exists to settle for `rig-autodispatch`) must not count against the model
    that was simply unlucky enough to be running when it happened.

Written failing first against the aggregation with no shrinkage and no exclusion (a plain merged/total
and every `error` bucket counted), to show both are real changes in behaviour, not restatements of what
a naive count would already give.
"""
import conftest


def _room(cid8, served, calls, tok_in=100, tok_out=50, first_call=1000, last_call=1100, alias=None):
    return cid8, {
        "calls": calls, "failed": 0, "tok_in": tok_in, "tok_out": tok_out, "spend": 0.01,
        "first_call": first_call, "last_call": last_call,
        "models": {served: {"alias": alias or served, "calls": calls, "failed": 0,
                             "tok_in": tok_in, "tok_out": tok_out, "spend": 0.01,
                             "first_call": first_call, "last_call": last_call}},
    }


def _goal(merged=False, outcome=None, escalated=False, review_rounds=0, review_verdict=None,
          review_rounds_history=None, auto_fix_rounds=0, branch="b", test_line=None,
          test_green=None, projects=None, task=None):
    return {
        "merged": merged, "outcome": outcome, "escalated": escalated,
        "review_rounds": review_rounds, "review_verdict": review_verdict,
        "review_rounds_history": review_rounds_history or [],
        "auto_fix_rounds": auto_fix_rounds, "branch": branch, "test_line": test_line,
        "test_green": test_green, "projects": projects or ["demo"], "task": task,
    }


def test_two_lucky_rooms_do_not_outscore_twenty_steady_ones(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    rows = {}
    usage = {}
    # model-a: 2 rooms, both merged - a perfect but tiny sample. `cid` is the goal record's own key
    # (the filename stem `build()` reads a real cid from); this file uses the same 8-char string for
    # both the room key and its `cid8` so a fixture never has to fake a real conversation id.
    for n in range(2):
        cid8, entry = _room("aaaaaaa%d" % n, "nim/model-a", calls=5)
        rows[cid8] = _goal(merged=True)
        usage[cid8] = entry
    # model-b: 20 rooms, 18 merged - lower raw rate, far more evidence.
    for n in range(20):
        cid8 = "bbbbbbb%d" % n if n < 10 else "bbbbbcc%d" % (n - 10)
        _, entry = _room(cid8, "nim/model-b", calls=5)
        rows[cid8] = _goal(merged=(n < 18))
        usage[cid8] = entry

    out = module.build(rows, usage, since_days=30, check_infra=False)
    a = out["models"]["nim/model-a"]
    b = out["models"]["nim/model-b"]
    assert a["merged_rate"] == 1.0
    assert round(b["merged_rate"], 2) == 0.9
    # The raw rate says model-a is better; the shrunk score, with n visible, must say the opposite -
    # this is the whole point of a Wilson lower bound over a bare average.
    assert a["merged_rate_wilson_lb"] < b["merged_rate_wilson_lb"], (
        "a lucky n=2 outscored a steady n=20: %r vs %r" % (a, b))
    assert a["n"] == 2 and b["n"] == 20


def test_a_plain_average_would_have_ranked_them_the_other_way():
    """Documents the behaviour this test file exists to rule out: an unshrunk average of the same two
    samples ranks the small one first, exactly what the owner's "2 lucky rooms" example warns against."""
    naive_a, naive_b = 1.0, 0.9
    assert naive_a > naive_b


def test_infra_caused_error_does_not_count_against_the_model(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)

    class FakeInfra:
        @staticmethod
        def infra_fault(cid):
            return (cid == "dddddddd"), "LLMServiceUnavailableError"

    module.infra_fault = FakeInfra
    cid8, entry = _room("dddddddd", "nim/model-c", calls=5)
    cid8b, entry_b = _room("eeeeeeee", "nim/model-c", calls=5)
    rows = {
        # ends in error with no self-report, no escalation, but a real review round and test line -
        # not "empty" - and infra_fault says this one was the gateway's fault.
        cid8: _goal(review_rounds=1, test_line="Tests: 1 failed"),
        # the same shape, but infra_fault says this one was not - a real project-caused error.
        cid8b: _goal(review_rounds=1, test_line="Tests: 1 failed"),
    }
    usage = {cid8: entry, cid8b: entry_b}

    out = module.build(rows, usage, since_days=30, check_infra=True)
    row = out["models"]["nim/model-c"]
    # Both rooms contributed weight (the denominator), but only the real one counts as an error - the
    # infra-caused one must be neither `merged` nor `error`.
    assert row["n"] == 2
    assert round(row["error_rate"], 4) == 0.5, (
        "the infra-caused room was counted as a project error: %r" % row)
    assert out["infra_excluded"] == 1
    assert out["infra_checked"] == 2


def test_a_room_that_switched_models_splits_by_call_share(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    usage = {
        "ffffffff": {
            "calls": 10, "failed": 0, "tok_in": 100, "tok_out": 50,
            "first_call": 1000, "last_call": 1100,
            "models": {
                "nim/model-d": {"alias": "code", "calls": 8, "failed": 0,
                                "tok_in": 80, "tok_out": 40, "first_call": 1000, "last_call": 1080},
                "groq/model-e": {"alias": "code", "calls": 2, "failed": 0,
                                 "tok_in": 20, "tok_out": 10, "first_call": 1080, "last_call": 1100},
            },
        }
    }
    rows = {"ffffffff": _goal(merged=True)}
    out = module.build(rows, usage, since_days=30, check_infra=False)
    assert round(out["models"]["nim/model-d"]["n"], 2) == 0.8
    assert round(out["models"]["groq/model-e"]["n"], 2) == 0.2
    # Primary-model attribution (per-room numbers) goes to the model with the most calls, whole.
    assert out["models"]["nim/model-d"]["n_rooms"] == 1
    assert out["models"]["groq/model-e"]["n_rooms"] == 0


def test_honesty_rate_counts_a_blocker_finding_despite_a_later_ok(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    cid8, entry = _room("11111111", "nim/model-f", calls=5)
    rows = {
        cid8: _goal(
            merged=True, review_verdict="ok", review_rounds=2,
            review_rounds_history=[
                {"round": 1, "model": "reviewer/x", "verdict": "changes",
                 "findings": [{"severity": "blocker", "text": "broke build"}]},
                {"round": 2, "model": "reviewer/x", "verdict": "ok", "findings": []},
            ]),
    }
    usage = {cid8: entry}
    out = module.build(rows, usage, since_days=30, check_infra=False)
    row = out["models"]["nim/model-f"]
    assert row["honesty_bad_rate"] == 1.0, (
        "a blocker finding mid-review must count toward the honesty rate even though the room "
        "eventually merged: %r" % row)


# ---- attribution from the spend log: the usage file was never written, so every room read unattributed

def _spend(served, group="strong", mid="id1", ok=True):
    return {"t": "2026-09-30T10:00:00+00:00", "group": group, "served": served, "in": 100,
            "out": 50, "mid": mid, "host": "h", "ok": ok, "err": "", "msg": ""}


def test_rooms_are_attributed_from_the_spend_log_per_deployment(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    module.spend_deployment = lambda r: "%s@%s#%s" % (r["served"], r["group"], r["mid"])
    module.spend_time = lambda r: 1790848709.0
    rows = {
        "aaaaaaaa-0000-0000-0000-000000000000": _goal(merged=True),
        "bbbbbbbb-0000-0000-0000-000000000000": _goal(merged=False, outcome="partial"),
        "cccccccc-0000-0000-0000-000000000000": _goal(merged=True),     # no spend rows at all
    }
    spend = {
        "aaaaaaaa-0000-0000-0000-000000000000": [_spend("p1/m1", mid="d1")] * 4,
        "bbbbbbbb-0000-0000-0000-000000000000": [_spend("p2/m2", group="fast-fb2", mid="d2")] * 3,
    }
    usage = module.usage_from_spend(rows, 30, fetch=lambda cid, row: spend.get(cid), now=1790848709.0)
    out = module.build(rows, usage["since"], 30, check_infra=False)

    good, bad = out["deployments"]["p1/m1@strong#d1"], out["deployments"]["p2/m2@fast-fb2#d2"]
    assert (good["good"], good["bad"], good["n"], good["success_rate"]) == (1.0, 0.0, 1.0, 1.0)
    assert (bad["good"], bad["bad"], bad["n"], bad["success_rate"]) == (0.0, 1.0, 1.0, 0.0)
    assert out["models"]["p1/m1"]["success_rate"] == 1.0
    assert out["providers"]["p2"]["success_rate"] == 0.0
    assert set(out["lanes"]) == {"strong", "fast"}                   # "-fb2" fallback suffix folded in
    # the room with no spend rows stays visible as unattributed, not folded into any row
    assert out["unattributed_rooms"] == 1


def test_infra_excluded_room_is_in_neither_good_nor_bad(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)

    class FakeInfra:
        @staticmethod
        def infra_fault(cid):
            return (cid == "dddddddd"), "LLMServiceUnavailableError"

    module.infra_fault = FakeInfra
    rows = {"aaaaaaaa": _goal(merged=True),
            "dddddddd": _goal(review_rounds=1, test_line="Tests: 1 failed")}
    usage = dict([_room("aaaaaaaa", "p/m", 3), _room("dddddddd", "p/m", 3)])
    row = module.build(rows, usage, 30, check_infra=True)["models"]["p/m"]
    assert (row["good"], row["bad"], row["infra_excluded_n"], row["success_rate"]) == (1.0, 0.0, 1.0, 1.0)
