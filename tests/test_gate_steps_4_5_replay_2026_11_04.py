"""Merge-gate plan steps 4 and 5 (docs/research/2026-11-03-merge-gate-review-plan.md), replayed from recorded data (2026-11-04).

Step 4 (`gate.on_read`): the gate is read by its code, a published refusal is asked again when its inputs move, and `blocked` is only a room that says
it did not solve its task - a `done` over a red run is `red`, a `done` no green run of this head backs is `no_run` (the rig measures it).
Step 5 (`review.green_suite`): no review starts on a head whose suite is red at that head (`gate.check.red_at_head`).

Fixtures (tests/fixtures/gate_steps_4_5/, read-only copies from CT 109 /opt/stacks/studio-bridge/data/run-snapshots, rooms created 2026-10-20..11-03,
reviewers left out; only gate fields, no task text, no chat ids, no keys):
  published.json  the 326 records with a published gate. `old_gate_of`, `old_outcome` (`room_outcome_blocks` at the branch head now, `head_now`, read
                  from the canonical tree) and `old_reasked` (the old `REMEASURABLE_REFUSALS` / `REMEASURABLE_CODES` rule) were computed by the INSTALLED
                  code at the copy; everything else is the record's own.
  rounds.json     the 352 rooms with review rounds (`review_rounds_history`: at most 5 per room, `at` and verdict, no head), their suite runs
                  (`test_history`: at, green) and check runs (`check_history`: at, green, head).
`replay_step4` / `replay_step5` answer the counts the report quotes; the tests pin them.
"""
import calendar
import collections
import importlib
import json
import os
import time

import pytest

import conftest  # noqa: F401

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "gate_steps_4_5")
PUBLISHED = json.load(open(os.path.join(HERE, "published.json"), encoding="utf-8"))["records"]
ROOMS = json.load(open(os.path.join(HERE, "rounds.json"), encoding="utf-8"))["rooms"]
QUOTE = "цитати приймання"        # the quote refusal's words, used only to rebuild the record as it stood when that refusal was published


def _m(name):
    return importlib.import_module("rigcore." + name)


def _republished_code(r, mc):
    """The code the NEW gate publishes for a refusal the old one wrote (the old records carry the old codes). Only to replay the words the old gate
    wrote; the gate itself never reads them."""
    why, code = str(r.get("merge_why") or ""), str(r.get("merge_code") or "")
    if code == mc.NEEDS_REVIEW and "потрібне нове рев" in why:
        return mc.REVIEW_STALE
    if code == mc.NEEDS_REVIEW and "голову гілки не прочитав" in why:
        return mc.UNMEASURED
    if code == mc.OTHER and why.startswith("validate") and r.get("validate_ok") is False:
        return mc.RED
    if code == mc.OTHER and "не перевірив перетин" in why:
        return mc.UNMEASURED
    if code == mc.OTHER and "злиття торкається файлів" in why:
        return mc.OWNER_TREE
    return code


def _as_published(r):
    """The record as it stood when its `blocked` refusal was written: the problem the sentence names was on it (a quote not found, a red run, the room's
    own state) - rebuilt from the sentence, only for the replay."""
    why, then = str(r.get("merge_why") or ""), dict(r)
    if QUOTE in why:
        then["outcome_quote_problem"] = why.split("але ", 1)[-1]
    elif "прогін червоний" in why:
        then["test_green"] = False
    elif why.startswith("кімната сама каже: "):
        then["outcome"] = why[len("кімната сама каже: "):].split(" ", 1)[0]
    return then


def replay_step4():
    """{"diffs": [(cid, old code, new code)] of the outcome stage, "blocked_red": (before, after), "blocked_done": (before, after),
    "stale": (before, after, [cids]), "gate_of": Counter((old, new))} over the published records."""
    policy, mc, cause, outcome = _m("merge.policy"), _m("common.mergecode"), _m("common.cause"), _m("outcome")
    diffs, gate_of = [], collections.Counter()
    blocked_red, blocked_done, stale_before, stale_after, approved = [0, 0], [0, 0], [], [], []
    for r in PUBLISHED:
        head = r.get("head_now") or ""
        new = policy.room_outcome_blocks(r, head)
        new_code = getattr(new, "code", "") if new else ""
        old_code = mc.BLOCKED if r.get("old_outcome") else ""
        if old_code != new_code:
            diffs.append((r["cid"], old_code, new_code))
        published_blocked = r.get("merge_ok") is False and r.get("merge_code") == mc.BLOCKED
        done = str(r.get("outcome") or "").strip().lower() == "done"
        if published_blocked and done:
            red_run = r.get("test_green") is False and not (r.get("check_expect") == "runs" and r.get("check_green") is True)
            blocked_done[0] += 1
            blocked_red[0] += red_run
            # as the new gate publishes it, on the record as it stands
            blocked_done[1] += new_code == mc.BLOCKED
            blocked_red[1] += red_run and new_code == mc.BLOCKED
        # a stale refusal: published blocked, the branch is still there, the outcome stage passes NOW (old rule at the head now), and the old rule
        # never asks it again (`old_reasked`) - nothing ever recomputes it
        if published_blocked and head and not r.get("merged") and not r.get("old_outcome"):
            if not r.get("old_reasked"):
                stale_before.append(r["cid"])
                if r.get("review_ok") and r.get("review_strength") == "strong":
                    approved.append(r["cid"])          # the review's own count: green at head and strongly approved
            then = _as_published(r)
            now = dict(r, merge_inputs=mc.inputs_key(then))
            asked = policy.refusal_due_again(now)
            if not asked or policy.room_outcome_blocks(now, head):
                stale_after.append(r["cid"])
        if r.get("merge_ok") is False:
            if published_blocked:
                code = new_code
            else:
                code = _republished_code(r, mc)
            if code:
                row = dict(r, merge_code=code)
                row["merge_inputs"] = mc.inputs_key(row)       # answered on the record as it stands: not stale
            else:                                            # the outcome stage passes now: the old refusal, answered on the inputs it had then
                row = dict(r, merge_inputs=mc.inputs_key(_as_published(r)))
            gate_of[(r.get("old_gate_of"), cause.gate_of(row))] += 1
    return {"diffs": diffs, "blocked_red": tuple(blocked_red), "blocked_done": tuple(blocked_done), "stale": (len(stale_before), len(stale_after), stale_before, approved),
            "gate_of": gate_of}


def _epoch(iso):
    try:
        return float(calendar.timegm(time.strptime(str(iso or "")[:19], "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return None


def replay_step5():
    """{"rounds", "red_suite", "still", "ok_red", "ok_red_unmerged", "kept": [(cid, round)]} over the recorded rounds: a round is on a red suite when
    the last suite run before it (by time: the history keeps no head) was red; it still starts under the new rule only for a stage 0 or a room
    stuck on RED_HEADS_BEFORE_REVIEW red check heads since its previous round (`red_heads_need_review`; suite heads were not recorded)."""
    check = _m("gate.check")
    total = red = ok_red = ok_red_unmerged = 0
    kept = []
    for room in ROOMS:
        tests = sorted((e, t) for t in room["tests"] for e in [_epoch(t["at"])] if e is not None)
        prev = 0.0
        for rnd in sorted(room["rounds"], key=lambda x: float(x.get("at") or 0)):
            at = float(rnd.get("at") or 0)
            total += 1
            before = [t for e, t in tests if e < at]
            if before and before[-1]["green"] is False:
                red += 1
                if rnd.get("verdict") == "ok":
                    ok_red += 1
                    ok_red_unmerged += not room["merged"]
                row = {"check_expect": room.get("check_expect"), "review_rounds_history": [{"at": prev}] if prev else [],
                       "check_history": [c for c in room["checks"] if (_epoch(c["at"]) or 0) < at]}
                if row["check_expect"] == check.EXPECT_RUNS or check.red_heads_need_review(row):
                    kept.append((room["cid"], rnd.get("round")))
            prev = at
    return {"rounds": total, "red_suite": red, "still": len(kept), "ok_red": ok_red, "ok_red_unmerged": ok_red_unmerged, "kept": kept}


# ---------------------------------------------------------------------------------------------------- step 4
def test_blocked_is_only_a_room_that_says_it_did_not_solve_its_task():
    policy, mc = _m("merge.policy"), _m("common.mergecode")
    for r in PUBLISHED:
        new = policy.room_outcome_blocks(r, r.get("head_now") or "")
        if new and new.code == mc.BLOCKED:
            assert str(r.get("outcome")).lower() != "done", r["cid"]
        if new and str(r.get("outcome")).lower() == "done":
            assert new.code in (mc.RED, mc.NO_RUN), r["cid"]


def test_the_outcome_stage_refuses_the_same_records_and_only_the_code_moves():
    got = replay_step4()
    assert all(old in ("blocked", "") and new in ("red", "no_run", "blocked") for _cid, old, new in got["diffs"]), got["diffs"]
    moved = collections.Counter((old, new) for _cid, old, new in got["diffs"])
    assert moved == collections.Counter({("blocked", "no_run"): 87, ("blocked", "red"): 43, ("", "no_run"): 20}), moved


def test_a_done_over_a_red_suite_is_red_not_blocked():
    got = replay_step4()
    before, after = got["blocked_red"]
    assert (before, after) == (40, 0), got["blocked_red"]
    assert got["blocked_done"] == (64, 0), "no published `done` refusal is `blocked` any more"


def test_the_stale_refusal_is_asked_again_and_lifts():
    before, after, cids, approved = replay_step4()["stale"]
    assert (before, after) == (5, 0), cids
    assert approved == ["030d9a39", "e7d53397"], approved          # e7d53397: "done, but the run is red", green at its head since


def test_the_inbox_reads_the_code_diffs_listed():
    moved = {k: v for k, v in replay_step4()["gate_of"].items() if k[0] != k[1]}
    # red -> rig_unmeasured: a `done` with no green run of its head (a quote not found) is the rig's to measure, not a fix round; red -> none: the
    # refusals that no longer hold, read as no answer until asked again; other -> rig_unmeasured: an approval whose branch head could not be read
    assert moved == {("red", "rig_unmeasured"): 11, ("red", "none"): 4, ("merge_refused_other", "rig_unmeasured"): 1}, moved


def test_off_a_refusal_is_asked_again_only_by_its_code(monkeypatch):
    settings, mc, policy = _m("common.settings"), _m("common.mergecode"), _m("merge.policy")
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key, project=None: False if key == "gate.on_read" else real(key, project))
    stale = next(r for r in PUBLISHED if r["cid"] == "030d9a39")
    assert mc.published_stale(stale) is False and policy.refusal_due_again(stale) is False


# ---------------------------------------------------------------------------------------------------- step 5
def test_reviews_on_a_red_suite_would_not_have_started():
    got = replay_step5()
    assert (got["rounds"], got["red_suite"]) == (638, 101), got
    assert got["still"] < 10, got["kept"]
    assert (got["ok_red"], got["ok_red_unmerged"]) == (66, 62), got


def test_red_at_head_refuses_a_red_suite_and_keeps_its_exemptions(monkeypatch):
    check, settings = _m("gate.check"), _m("common.settings")
    red = {"test_green": False, "test_head": "a" * 40, "test_line": "Tests: 3 failed | 300 passed"}
    assert "3 failed" in check.red_at_head(red, "a" * 40)
    assert check.red_at_head(red, "b" * 40) == "", "a run of another head says nothing about this one"
    assert check.red_at_head(dict(red, test_green=True, test_vs_base="red only where the base is red"), "a" * 40) == ""
    assert check.red_at_head(dict(red, check_cmd="npx vitest run t", check_expect="runs", check_green=True), "a" * 40) == "", "a stage 0 is red on purpose"
    stuck = dict(red, test_history=[{"at": "2026-11-0%dT10:00:00" % n, "green": False, "head": "h%d" % n} for n in (1, 2, 3)])
    assert check.red_heads_need_review(stuck) and check.red_at_head(stuck, "a" * 40) == "", "three red heads: a reader looks anyway"
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key, project=None: False if key == "review.green_suite" else real(key, project))
    assert check.red_at_head(red, "a" * 40) == "" and not check.red_heads_need_review(stuck), "off: the task check alone decides"


def test_a_green_check_over_a_red_suite_goes_back_to_the_room(monkeypatch):
    cause, settings = _m("common.cause"), _m("common.settings")
    row = {"review_verdict": "ok", "check_cmd": "npx vitest run t", "check_green": True, "test_green": False, "test_line": "3 failed",
           "test_fail_excerpt": "FAIL t"}
    assert [item[0] for item in cause.red_gate_reason(row)] == ["run"]
    assert cause.red_gate_reason(dict(row, check_expect="runs")) == [], "a stage 0"
    assert cause.red_gate_reason(dict(row, test_base_broken="x")) == [], "the base is broken: not the room's"
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key, project=None: False if key == "review.green_suite" else real(key, project))
    assert cause.red_gate_reason(row) == []
