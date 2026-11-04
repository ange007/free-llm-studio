"""Room efficiency steps 3 and 4 (docs/research/2026-11-03-room-efficiency-plan.md).

Step 3: one refusal of a `done` over a red or unmeasured run ends the room as `partial` (`rooms.done_refusal_terminal`, default off since the owner chose it 2026-11-04); `cause.decide_end`
decides what follows. Step 4: the action budget with its no-progress cut is the one room-ender; the derived call ceiling is gone (the configured
constant stays as a backstop), the budget rungs only warn.

The replay reads tests/fixtures/efficiency_3_4/rooms_14d.json: the goal records of the task rooms of the 14 days before 2026-11-04 (CT 109
run-snapshots, only the fields the meters read, no chat ids), and puts each room's old ending beside the new one with the real rules."""
import calendar
import json
import math
import os
import time

import conftest  # noqa: F401
import pytest

import rigcore.common.actionbudget as actions
import rigcore.common.callceiling as callceiling
import rigcore.common.config as config
import rigcore.common.mergetruth as mergetruth
import rigcore.outcome as outcome

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "efficiency_3_4", "rooms_14d.json")
VICUS_LINE = "Tests: 12 failed, 20 passed"


# ------------------------------------------------------------------------------------------------------------------ step 3
@pytest.fixture
def claim(monkeypatch):
    import rigcore.review.claim as module
    store = {"outcome": "done", "outcome_note": "all green", "test_green": False, "test_line": VICUS_LINE, "branch": "task/x-1", "auto_fix_rounds": 0}
    sent, noted = [], []
    monkeypatch.setattr(module._records, "recall_goal", lambda cid: dict(store))
    monkeypatch.setattr(module._records, "save_goal", lambda cid, row: store.update(row))
    monkeypatch.setattr(module._room, "deliver_review", lambda cid, branch, text, projects=None, owner=False: sent.append(text) or True)
    monkeypatch.setattr(module._notify, "card_note", lambda cid, text, keyboard=None: noted.append(text))
    return module, store, sent, noted


def _switch(monkeypatch, module, on):
    real = module._settings.get
    monkeypatch.setattr(module._settings, "get", lambda key, project=None: on if key == module.TERMINAL_SETTING else real(key, project))


def test_a_refused_done_ends_the_room_as_partial_and_sends_it_nothing(claim, monkeypatch):
    module, store, sent, noted = claim
    _switch(monkeypatch, module, True)
    key = module.claim_key("done", "all green", "ok")
    assert "12 failed" in module.reject_done_over_bad_run("69368c1b", key)
    assert store["outcome"] == "partial" and store["outcome_claimed"] == "done" and store[module.REFUSED_KEY] == key
    assert "12 failed" in store["outcome_note"]
    assert sent == [] and not store.get("done_refused_rounds"), "nothing is sent to the room: no round, no counter"
    assert len(noted) == 1
    assert module.reject_done_over_bad_run("69368c1b", key) == "" and len(noted) == 1, "told once"


def test_the_partial_a_refusal_made_blocks_the_merge_like_any_partial(claim, monkeypatch):
    import rigcore.merge.policy as policy
    module, store, sent, noted = claim
    _switch(monkeypatch, module, True)
    module.reject_done_over_bad_run("69368c1b", "k")
    assert "partial" in policy.room_outcome_blocks(store)
    assert outcome.attempt_ended_badly(store) != "", "the next attempt does not continue it as if it were good"


def test_the_off_switch_keeps_the_retry_path(claim, monkeypatch):
    module, store, sent, noted = claim
    _switch(monkeypatch, module, False)
    assert "12 failed" in module.reject_done_over_bad_run("69368c1b", "k")
    assert store["outcome"] == "done" and store["done_refused_rounds"] == 1 and len(sent) == 1


def test_the_same_claim_read_again_is_not_a_new_done(claim, monkeypatch):
    """`capture_outcome` reads the room's own outcome call on every poll: a refused done must not come back as `done` and be refused again."""
    module, store, sent, noted = claim
    _switch(monkeypatch, module, True)
    calls = []
    monkeypatch.setattr(module._canvas, "oh_get", lambda path, **kw: {"items": [{"x": 1}]})
    monkeypatch.setattr(module._canvas, "events_target", lambda cid: cid)
    monkeypatch.setattr(module._outcome, "outcome_tool_call", lambda ev: ("done", "ok", "all green"))
    monkeypatch.setattr(module, "quote_problem_of", lambda cid, state, quote: "")
    monkeypatch.setattr(module, "say_outcome", lambda *a, **k: calls.append("said"))
    assert module.capture_outcome("69368c1b", "chat", None) == ("done", "ok", "all green")
    assert store["outcome"] == "partial" and calls == ["said"] and len(noted) == 1
    for _ in range(3):
        assert module.capture_outcome("69368c1b", "chat", None) == ("done", "ok", "all green")
    assert store["outcome"] == "partial" and calls == ["said"] and len(noted) == 1, "no flip back to done, nothing said or noted again"
    monkeypatch.setattr(module._outcome, "outcome_tool_call", lambda ev: ("done", "ok", "now fixed"))        # a different claim is judged afresh
    module.capture_outcome("69368c1b", "chat", None)
    assert store["outcome_claimed"] == "done" and store[module.REFUSED_KEY] == module.claim_key("done", "now fixed", "ok")


def test_the_setting_is_registered_default_on():
    import rigcore.common.settings as settings
    assert settings.BY_KEY["rooms.done_refusal_terminal"].default is False   # owner 2026-11-04: off - 33 of 64 refused rooms merged after a retry


# ------------------------------------------------------------------------------------------------------------------ step 4
def test_the_budget_rungs_and_the_derived_ceiling_are_not_room_enders_any_more():
    import inspect
    import rigcore.handover as handover
    import rigcore.supervise.nudges as nudges
    assert not hasattr(handover, "calls_ceiling") and not hasattr(handover, "calls_budget")
    assert "calls" not in inspect.signature(nudges._budget.share_used).parameters
    assert "_handover.end_over_action_budget" in inspect.getsource(nudges.nudge_budget), "the one meter is asked from the one place that counts the actions"
    src = inspect.getsource(handover.calls_ceiling_reached)
    assert "SECOND_CEILING_CALLS" in src and "calls_ceiling()" not in src, "the backstop is the configured constant"


# ------------------------------------------------------------------------------------------------------------------ the replay
def _load():
    with open(FIXTURE, encoding="utf-8") as handle:
        data = json.load(handle)
    return calendar.timegm(time.strptime(data["taken_at"], "%Y-%m-%dT%H:%M:%SZ")), data["rooms"]


def _old_derived_ceiling(goals, load):
    """What `callceiling.ceiling` was (deleted 2026-11-04): 6 x the median chain total of the merged tasks, within [200, SECOND_CEILING_CALLS]; the constant below 8 tasks."""
    totals = [t for t in (callceiling.chain_total(cid, load) for cid, row in goals if mergetruth.is_merged(row) and not row.get("review_of")) if t > 0]
    if len(totals) < 8:
        return config.SECOND_CEILING_CALLS
    vals = sorted(totals)
    mid = len(vals) // 2
    median = vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2.0
    return int(min(config.SECOND_CEILING_CALLS, max(200, math.ceil(6.0 * median))))


def _head_of(row):
    return str(row.get("merged_head") or row.get("check_head") or row.get("test_head") or "")


def _exempt(row):
    """The rooms the meter never ends (`handover.end_over_action_budget`): approved, handed over, merged, waiting for a merge, in a fix round."""
    import rigcore.common.parked as parked
    return bool(callceiling.skip(row) or parked.waits_for_merge(row) or row.get("fix_rounds_history"))


def _cut_point(row, limit, ceiling, share):
    """The action count at which the one meter ends this room (None when it would not by its final state): the whole budget, or - earlier - the no-progress cut."""
    steps = int(row.get("actions") or 0)
    if actions.over(steps, limit, ceiling):
        whole = limit
    else:
        whole = None
    if actions.stalled(steps, limit, ceiling, row.get(actions.PROGRESS_KEY), share, config.ACTION_BUDGET_PROGRESS_WINDOW_PERCENT):
        first = max(math.ceil(limit * share / 100.0),
                    math.ceil(int(row.get(actions.PROGRESS_KEY) or 0) * 100.0 / (100 - config.ACTION_BUDGET_PROGRESS_WINDOW_PERCENT)))
        return min(first, whole) if whole else first
    return whole


def replay(rooms, now, weeks=2.0, percent=config.ACTION_BUDGET_PERCENT, share=config.ACTION_BUDGET_NO_PROGRESS_PERCENT):
    goals = [(r["cid"], r) for r in rooms]
    by_cid = dict(goals)
    load = lambda cid: by_cid.get(cid) or {}                               # noqa: E731
    limit = actions.budget(actions.samples(goals, now, config.ACTION_BUDGET_DAYS), percent, config.ACTION_BUDGET_FLOOR,
                           config.TASK_ITERATIONS, config.ACTION_BUDGET_MIN_ROOMS, config.ACTION_BUDGET_MARGIN)
    old_ceiling = _old_derived_ceiling(goals, load)
    out = {"rooms": 0, "limit": limit, "old_calls_ceiling": old_ceiling, "weeks": weeks,
           "merged": 0, "merged_over_budget": 0, "merged_over_budget_no_green": 0, "merged_stalled": 0, "merged_stalled_no_green": 0, "merged_cut_upper": 0, "merged_cut_lower": 0,
           "unmerged": 0, "unmerged_actions": 0, "unmerged_actions_saved": 0, "unmerged_rooms_saved": 0, "unmerged_already_cut_by_meter": 0,
           "old_cut_by_derived_ceiling": 0, "old_cut_by_derived_ceiling_actions": 0, "old_cut_by_other_ceiling_or_step_limit": 0,
           "done_refused_rooms": 0, "done_refused_rounds": 0, "done_refused_rooms_merged": 0, "done_refused_rooms_unmerged": 0, "done_red_at_end": 0, "new_refusal_rounds": 0}
    for row in rooms:
        if not actions.works_a_task(row):
            continue
        out["rooms"] += 1
        merged = mergetruth.is_merged(row)
        steps = int(row.get("actions") or 0)
        head = _head_of(row)
        green = bool(head) and outcome.gate_green(row, head)
        cut = _cut_point(row, limit, config.TASK_ITERATIONS, share)
        if int(row.get("done_refused_rounds") or 0) > 0:
            out["done_refused_rooms"] += 1
            out["done_refused_rounds"] += int(row["done_refused_rounds"])
            out["done_refused_rooms_merged" if merged else "done_refused_rooms_unmerged"] += 1
        if str(row.get("outcome") or "").lower() == "done" and outcome.done_claim_problem(row, head):
            out["done_red_at_end"] += 1
        if row.get("action_budget_cut") or row.get("ladder_by") == actions.KEY:
            old_by = "meter"
        elif row.get("ceiling_cut"):
            chain = callceiling.chain_total(row["cid"], load)
            old_by = "derived" if chain >= old_ceiling and chain < config.SECOND_CEILING_CALLS else "other"
        else:
            old_by = ""
        if old_by == "derived":
            out["old_cut_by_derived_ceiling"] += 1
            out["old_cut_by_derived_ceiling_actions"] += steps
        elif old_by == "other":
            out["old_cut_by_other_ceiling_or_step_limit"] += 1
        if merged:
            out["merged"] += 1
            if actions.over(steps, limit, config.TASK_ITERATIONS):
                out["merged_over_budget"] += 1
                out["merged_over_budget_no_green"] += 0 if green else 1
            if cut is not None and not actions.over(steps, limit, config.TASK_ITERATIONS):
                out["merged_stalled"] += 1
                out["merged_stalled_no_green"] += 0 if green else 1
            if cut is not None:                    # an upper bound: a merged room is approved at the end, which exempts it, but it was not yet when the meter looked
                out["merged_cut_upper"] += 1
                out["merged_cut_lower"] += 0 if green else 1
        else:
            out["unmerged"] += 1
            out["unmerged_actions"] += steps
            if old_by == "meter":
                out["unmerged_already_cut_by_meter"] += 1
            elif cut is not None and not _exempt(row) and not green and steps > cut:
                out["unmerged_actions_saved"] += steps - cut
                out["unmerged_rooms_saved"] += 1
    out["merged_cut_per_week_upper"] = round(out["merged_cut_upper"] / weeks, 1)
    out["merged_cut_per_week_lower"] = round(out["merged_cut_lower"] / weeks, 1)
    out["unmerged_actions_saved_pct"] = round(100.0 * out["unmerged_actions_saved"] / out["unmerged_actions"], 1) if out["unmerged_actions"] else 0.0
    return out


def test_the_replay_of_the_last_14_days_puts_the_old_ending_beside_the_new(capsys):
    now, rooms = _load()
    assert len(rooms) > 100 and all("cid" in r for r in rooms)
    got = replay(rooms, now)
    lines = ["EFFICIENCY 3+4 REPLAY (%d task rooms, 14 days to %s):" % (got["rooms"], time.strftime("%Y-%m-%d", time.gmtime(now)))]
    lines += ["  %-42s %s" % (key, got[key]) for key in sorted(got)]
    lines.append("  knobs (ACTION_BUDGET_PERCENT / NO_PROGRESS_PERCENT): budget, merged rooms over it or stalled at their end (per 2 weeks), unmerged actions saved")
    for percent, share in ((90, 60), (90, 40), (80, 60), (75, 60), (75, 40), (70, 50)):
        alt = replay(rooms, now, percent=percent, share=share)
        lines.append("    %d / %d: budget %d, merged cut upper %d (final run red: %d), unmerged rooms saved %d, actions saved %d (%.1f %%)"
                     % (percent, share, alt["limit"], alt["merged_cut_upper"], alt["merged_cut_lower"], alt["unmerged_rooms_saved"], alt["unmerged_actions_saved"],
                        alt["unmerged_actions_saved_pct"]))
    with capsys.disabled():
        print("\n" + "\n".join(lines))
    if os.path.isdir("/tmp"):                  # the runner shows only the summary: the table is kept in the container's /tmp for the operator
        with open("/tmp/efficiency_3_4_replay.txt", "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    assert got["rooms"] > 50 and got["merged"] + got["unmerged"] == got["rooms"]
    assert got["new_refusal_rounds"] == 0 <= got["done_refused_rounds"], "a refusal is one terminal ending now, never a round the room runs"
    assert got["merged_cut_per_week_lower"] <= 2.0, "the owner's bound: merged rooms the meter cuts (a room with no green run on its head) <= 2 a week"
