"""After two dead rooms in a row on one task no room opens the same way (owner review of 2026-11-20/21).

Measured on CT 109: vbb-8 s6-s1 (1037 lines of usePageBuilderStore.ts to split) had three rooms in a row that changed no file (146 calls, "no file changed"), pie-js-87 s4
was re-parked at 206 actions against a budget of 187 with no green run. The attempts rule counted only rooms the review rejected, so rooms that ended with no findings
read "continue" until the plain backstop. A dead room (no file changed, or cut by a budget with no green run) now counts: after `lifecycle.dead_rooms_after` (2) of them
in a row a task that can be cut is cut again with a summary of what each room tried (`split`, the summary reaches the splitter in `ladder_split_extra`), any other is
parked for the owner with the same summary and a narrower brief to write (`park`, `burn_hold` -> the owner's turn).
"""
import conftest  # noqa: F401
from rigcore.common import attempts


def _room(cid, **extra):
    row = {"_cid": cid, "ceiling_cut": True, "actions": 146, "action_budget_cut": {"steps": 146, "budget": 187, "stalled": True, "no_change": True},
           "model_ladder": {"own": "strong"}}
    row.update(extra)
    return row


def _facts(*rows):
    return [attempts.facts(r) for r in rows]


def test_a_room_that_changed_no_file_or_was_cut_without_a_green_run_is_dead():
    assert attempts.dead_end(_room("aaaaaaaa"))
    cut = _room("bbbbbbbb", action_budget_cut={"steps": 206, "budget": 187, "stalled": False}, first_change_at_call=94, checkpoint_heads=["abc"])
    said = attempts.dead_end(cut)
    assert "206" in said and "187" in said and "94" in said
    assert attempts.dead_end(_room("cccccccc", check_cmd="npx vitest run x", check_green=True)) == "", "a green run of its own check is not dead"
    assert attempts.dead_end({"_cid": "dddddddd", "outcome": "done"}) == "", "a room that was not cut"


def test_two_dead_rooms_cut_the_task_again_when_it_can_be_cut():
    got = attempts.decide_attempts(_facts(_room("aaaaaaaa"), _room("bbbbbbbb")), can_cut=True)
    assert got["action"] == attempts.SPLIT and got["rule"] == attempts.DEAD_ROOMS
    assert "aaaaaaaa" in got["why"] and "bbbbbbbb" in got["why"] and "146" in got["why"], "each room's summary goes to the splitter"


def test_two_dead_rooms_park_a_task_that_cannot_be_cut_with_a_summary_and_a_narrower_brief():
    got = attempts.decide_attempts(_facts(_room("aaaaaaaa"), _room("bbbbbbbb")), can_cut=False)
    assert got["action"] == attempts.PARK and got["rule"] == attempts.DEAD_ROOMS
    for word in ("aaaaaaaa", "bbbbbbbb", "146", "`files:`"):      # the language in effect is the owner's: the room ids, the numbers and the field name
        assert word in got["why"], word
    import json
    import os
    for lang in ("en", "uk"):
        catalogue = json.load(open(os.path.join(conftest.REPO_ROOT, "devtools-stacks/rig-core/rigcore/i18n", lang + ".json"), encoding="utf-8"))
        for key in ("common.attempts.dead_no_change", "common.attempts.dead_cut", "common.attempts.split_dead", "common.attempts.park_dead"):
            assert catalogue.get(key), (lang, key)
    assert "narrower brief" in json.load(open(os.path.join(conftest.REPO_ROOT, "devtools-stacks/rig-core/rigcore/i18n/en.json"), encoding="utf-8"))["common.attempts.park_dead"]


def test_one_dead_room_or_a_live_one_between_opens_the_next_room():
    assert attempts.decide_attempts(_facts(_room("aaaaaaaa")), can_cut=True)["action"] == attempts.CONTINUE
    alive = {"_cid": "mmmmmmmm", "ceiling_cut": True, "action_budget_cut": {"steps": 90, "budget": 187}, "first_change_at_call": 5, "check_cmd": "x", "check_green": True,
             "review_findings": [], "model_ladder": {"own": "code"}}
    got = attempts.decide_attempts(_facts(_room("aaaaaaaa"), alive), can_cut=True)
    assert got["rule"] != attempts.DEAD_ROOMS, "the newest rooms must both be dead"


def test_zero_switches_the_guard_off(monkeypatch):
    monkeypatch.setattr(attempts, "dead_after", lambda: 0)
    got = attempts.decide_attempts(_facts(_room("aaaaaaaa"), _room("bbbbbbbb")), can_cut=True)
    assert got["rule"] != attempts.DEAD_ROOMS


def test_the_setting_is_registered_and_the_owner_hold_reads_the_park():
    import rigcore.common.settings as settings
    item = settings.BY_KEY["lifecycle.dead_rooms_after"]
    assert item.default == 2 and 0 in item.also
    from rigcore.common import parked
    rows = [dict(_room("aaaaaaaa"), task="t-s1", projects=["p"], created="2026-11-20T10:00:00Z", _cid="aaaaaaaa"),
            dict(_room("bbbbbbbb"), task="t-s1", projects=["p"], created="2026-11-20T12:00:00Z", _cid="bbbbbbbb")]
    decision = parked.attempt_decision(rows, "p", "t-s1", root="")
    assert decision["action"] == attempts.PARK and decision["rule"] == attempts.DEAD_ROOMS, "no root: the task cannot be shown cuttable"
    kind, why = parked.burn_hold(rows, "p", "t-s1", decision=decision)
    assert kind == "rejected" and "aaaaaaaa" in why and "bbbbbbbb" in why, (kind, why)
