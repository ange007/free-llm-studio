"""rig-inbox-2026-10-19-a-carried-stage-zero-card-asks-the-owner-to-merge-what-must-not-be-merged.

pie-js-32-s0, 2026-10-19: the stage-0 room was approved and its red test is carried to the last stage (`carried_from:` of s4). Its merge was refused
for exactly that reason, `cause.gate` said `merge_refused_other`, and the inbox showed a `merge` button for 806 minutes: pressing it would have put a
test that is red by design on the base. A stage 0 named by an open task's `carried_from:` is `waiting` on that stage, with its name in the reason, is
no card, and is not in the owner's count. Everything the task files say is read from the rows; no project or task name is known here.
"""
import calendar
import time

import conftest  # noqa: F401
from rigcore.panel import inbox as ib
from rigcore.panel import stages as stages_mod
from rigcore.panel import states as st

NOW = calendar.timegm(time.strptime("2026-10-19 12:00:00", "%Y-%m-%d %H:%M:%S"))
S0, S2, S3, S4 = "demo-32-s0-make-the-check", "demo-32-s2-the-first-step", "demo-32-s3-the-second-step", "demo-32-s4-the-last-step"
REFUSED = {"gate": "merge_refused_other", "why": "Кімната етапу 0 схвалена, але окремо не зливається"}


def row(task_id, room=None, **fields):
    return dict({"id": task_id, "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 0.5},
                room=room or {}, **fields)


def s0_room(**extra):
    return dict({"room_id": "aaaaaaaa-1111-2222-3333-444444444444", "status": "finished", "merge_ok": False, "review_verdict": "ok",
                 "carried_ok": True, "updated": "2026-10-19T00:00:00Z", "merge_why": REFUSED["why"]}, **extra)


def the_split(s0=None, **s0_fields):
    """s0 approved and carried; s2..s4 open, s4 names s0 in `carried_from:`."""
    return {"demo": {"open": [
        row(S0, s0 or s0_room(), cause=dict(REFUSED), **s0_fields),
        row(S2, depends_on=S0), row(S3, depends_on=S2), row(S4, depends_on=S3, carried_from=S0)]}}


def test_a_carried_stage_zero_is_waiting_on_its_last_stage_and_asks_nothing_of_the_owner():
    out = ib.inbox_answer(the_split(), now=NOW)
    assert S0 not in {c["task"] for c in out["cards"]}, "no card, so no merge button"
    assert out["count"] == 0 and out["gaveup"] == 0, "it leaves the owner's count"
    [waiting] = [r for r in out["rig"] if r["task"] == S0]
    assert waiting["state"] == "waiting" and waiting["reason"] == {"code": "carried_by", "vars": {"stage": S4}}


def test_the_same_refusal_on_a_stage_nobody_carries_still_is_the_owners_card():
    """The control: take away `carried_ok` and the card is back, with its merge button on."""
    out = ib.inbox_answer(the_split(s0=s0_room(carried_ok=False)), now=NOW)
    [card] = [c for c in out["cards"] if c["task"] == S0]
    assert card["reason"]["code"] == "merge_refused" and card["kind"] == "merge"
    assert {a["key"]: a["on"] for a in card["actions"]}["merge"] is True and out["count"] == 1


def test_a_carried_stage_zero_nobody_names_yet_still_waits_without_a_stage_name():
    tasks = {"demo": {"open": [row(S0, s0_room(), cause=dict(REFUSED))]}}
    out = ib.inbox_answer(tasks, now=NOW)
    assert out["count"] == 0 and not out["cards"]
    assert [r["reason"]["code"] for r in out["rig"]] == ["carried"]


def test_the_stage_closes_with_the_last_stage_the_card_never_returns():
    """When s4 merges its file leaves the open rows, and so does s0's (the carried close): nothing is left to show."""
    tasks = the_split()
    tasks["demo"]["open"] = [r for r in tasks["demo"]["open"] if r["id"] not in (S0, S4)]
    out = ib.inbox_answer(tasks, now=NOW)
    assert S0 not in {r["task"] for r in out["rig"]} and not out["cards"]


def test_carriers_reads_the_task_files_own_field():
    rows = [{"id": S4, "carried_from": S0}, {"id": S3, "carried_from": ""}, {"id": S2}, {"carried_from": S0}]
    assert stages_mod.carriers(rows) == {S0: [S4]}
    assert st.task_state({"id": S0, "carried_by": [S4]}, s0_room(), [S0, S4])["reason"]["vars"] == {"stage": S4}
