"""The same-task cool-off moves on with the ladder (owner, 2026-10-22: "why do we still have 24 h pauses, what is the point when there are other models and stronger agents?").

The line was "dispatched 1.9 h ago (cool-off 24 h) - a machine does not re-send the same task the same day", on two stages (pie-js-30-s4, pie-js-40-s2) whose rooms had
finished and whose review was running. The cool-off predates the ladder (code -> strong -> split / last-chance / park, a plan refreshed per failed rung); with the ladder
the runaway guard is its own end plus the failure breaker and the per-task caps, and a clock only delays the next rung. Pinned here:

  1. an attempt that FAILED (cut at the step limit or the calls ceiling, or rejected by its own review) has no clock: the next attempt goes at once on its rung;
  2. the same rung on the same brief (an infra end that credited nothing, a room that made no commit) waits only `TASK_COOLOFF_SAME_RUNG_MIN`, not 24 h;
  3. an edited brief (a changed `files:` too) or a `cleared_on:` first seen after the dispatch goes at once;
  4. a finished room whose review runs reads "on review", an approved one "waiting for its merge" - never a cool-off sentence;
  5. a runaway is still stopped: by the ladder's end (a stage parked), the per-day cap and the failure breaker.
Tier 1, no network.
"""
import sys
import time

import conftest  # noqa: F401
from rigcore.common import cooloff as co, roomburn
from test_rigcore_dispatcher import _load

HOLD = dict(review_wait_h=6.0, same_rung_min=45.0)
PROJECT, TASK = "demo-proj", "t"
CREATED = "2026-10-22T10:00:00Z"
TEXT = "---\nid: %s\nproject: demo-proj\nsource: owner\nseverity: minor\nfiles: a.py\nacceptance: \"it works\"\n---\n# T\n\nDo it.\n"


def hold(room, ago, **kw):
    return co.cooloff_hold(room, ago, **dict(HOLD, **kw))


def room(cid="aaaaaaaa-1", task=TASK, **fields):
    return dict({"_cid": cid, "task": task, "project": PROJECT, "created": CREATED}, **fields)


def world(autodispatch, tmp_path, monkeypatch, rooms, task=TASK):
    """The dispatcher over goal records `rooms` (a list the test may change) and a task file; a room with nothing to show reads as ended badly."""
    ad = autodispatch
    monkeypatch.setattr(ad, "PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(ad, "GOAL_DIR", str(tmp_path / "goals"))
    (tmp_path / "goals").mkdir(exist_ok=True)
    monkeypatch.setattr(ad, "run_read", lambda what: rooms if what == "rows" else {})
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (True, "finished with 0 commits on its branch"))
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, name, row: "")
    path = tmp_path / "projects" / PROJECT / "docs" / "TASKS" / (task + ".md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(TEXT % task, encoding="utf-8")
    return ad, path


# ---------------------------------------------------------------------------- 1. a failed attempt has no clock

def test_a_failed_attempt_has_no_clock_and_the_same_room_without_a_credit_has_the_short_guard():
    cut = {"outcome": "partial", "steps_out": {"lane": "code"}}
    assert hold(cut, 0.1, bad_start=True, moved=True) == "", "the ladder credited its lane: the next attempt is on another rung"
    assert "cool-off 45 min" in hold(cut, 0.1, bad_start=True), "the same room read without the ladder's credit is the same attempt: the short guard"
    assert hold({"outcome": "partial"}, 0.1, moved=True) == "" and hold({"merged": ""}, 0.1, moved=True) == ""


def test_a_room_cut_at_its_step_limit_or_by_the_calls_ceiling_releases_the_task_at_once(autodispatch, tmp_path, monkeypatch):
    rooms = [room(steps_out={"lane": "code", "at": 1.0})]
    ad, _path = world(autodispatch, tmp_path, monkeypatch, rooms)
    assert ad.attempt_moved(rooms, PROJECT, TASK) is True
    assert ad.same_task_cooloff(PROJECT, TASK, 0.1, {}) == "", "it used to hold 24 h as 'no commit or barely started'"
    rooms[:] = [room(ceiling_cut=True)]
    assert ad.same_task_cooloff(PROJECT, TASK, 0.1, {}) == ""
    rooms[:] = [room(review_verdict="changes", review_rounds_history=[{"at": "2026-10-22T10:30:00Z", "verdict": "changes"}])]
    assert ad.same_task_cooloff(PROJECT, TASK, 0.1, {}) == "", "a rejection by the room's own review: unchanged, no clock"


def test_the_next_rung_goes_at_once_after_a_strong_attempt_of_a_stage_too(autodispatch, tmp_path, monkeypatch):
    """A stage that started on `strong` has its second free strong-class attempt next (`ladder.build_ladder`): no 24 h before it."""
    stage = "t-s1-the-stage-s1-a-part"          # a stage of a stage: its ended ladder is the owner's (a stage is cut once more instead)
    rooms = [room(task=stage, steps_out={"lane": "strong", "at": 1.0}, ladder_state={"rung": "strong", "lane": "reasoning", "why": "1 counted rejection(s)", "at": 1.0})]
    ad, _path = world(autodispatch, tmp_path, monkeypatch, rooms, task=stage)
    assert ad.same_task_cooloff(PROJECT, stage, 0.5, {}) == ""
    ok, why, _category = ad.judge_task(PROJECT, {"id": stage, "severity": "minor", "boxes": 0, "todo": 0, "words": 10}, {"marks": {}, "judged": {}}, {stage: 0.5}, {})
    assert "cool-off" not in why and "on review" not in why


def test_a_failure_that_credited_nothing_does_not_move_the_ladder(autodispatch, tmp_path, monkeypatch):
    infra = room(outcome="partial", steps_out_skipped=True)                 # an infra end (`common.infraend`): never credited
    rooms = [infra]
    ad, _path = world(autodispatch, tmp_path, monkeypatch, rooms)
    assert ad.attempt_moved(rooms, PROJECT, TASK) is False
    rooms[:] = [room("aaaaaaaa-1", steps_out={"lane": "code"}), room("bbbbbbbb-2", review_verdict="ok", review_rounds_history=[{"at": "2026-10-22T11:30:00Z", "verdict": "ok"}], created="2026-10-22T11:00:00Z")]
    assert ad.attempt_moved(rooms, PROJECT, TASK) is False, "an approval resets the count: nothing failed since"


# ---------------------------------------------------------------------------- 2. the same rung on the same brief

def test_the_same_rung_on_the_same_brief_waits_only_the_short_guard(autodispatch, tmp_path, monkeypatch):
    rooms = [room()]                                                         # a room that left no outcome and no commit: an infra end, nothing credited
    ad, _path = world(autodispatch, tmp_path, monkeypatch, rooms)
    why = ad.same_task_cooloff(PROJECT, TASK, 0.5, {})
    assert why == ("the room made no commit or barely started 30 min ago (cool-off 45 min) - the same rung on the same brief is not re-sent at once")
    assert ad.hold_code(why) == "cooloff" and "24" not in why
    assert ad.same_task_cooloff(PROJECT, TASK, 0.8, {}) == "", "past the guard: 48 min"
    rooms[:] = [room(outcome="partial")]
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (False, ""))
    assert ad.same_task_cooloff(PROJECT, TASK, 0.3, {}).startswith("partial work 18 min ago (cool-off 45 min)")
    assert ad.same_task_cooloff(PROJECT, TASK, 6.5, {}) == ""


def test_the_guard_is_data_and_the_window_the_actions_log_is_read_for_spans_it(autodispatch):
    ad = autodispatch
    assert ad.TASK_COOLOFF_SAME_RUNG_MIN == 45.0 and ad.TASK_REVIEW_WAIT_H == 6.0
    assert not hasattr(ad, "TASK_COOLOFF_H") and not hasattr(ad, "TASK_COOLOFF_PARTIAL_H"), "the 24 h and 6 h windows are gone"


# ---------------------------------------------------------------------------- 3. the task file changed

def test_an_edited_brief_or_widened_files_dispatches_at_once(autodispatch, tmp_path, monkeypatch):
    rooms = [room()]
    ad, path = world(autodispatch, tmp_path, monkeypatch, rooms)
    assert "cool-off 45 min" in ad.same_task_cooloff(PROJECT, TASK, 0.5, {}), "the first look takes the baseline: no edit yet"
    path.write_text((TEXT % TASK).replace("files: a.py", "files: a.py, b.py"), encoding="utf-8")        # FILES widened
    assert ad.same_task_cooloff(PROJECT, TASK, 0.5, {}) == ""
    path.write_text((TEXT % TASK).replace("Do it.", "Do it differently."), encoding="utf-8")            # the brief edited
    assert ad.same_task_cooloff(PROJECT, TASK, 0.5, {}) == ""


def test_a_cleared_on_first_seen_after_the_dispatch_dispatches_at_once_and_a_touched_file_does_not(autodispatch, tmp_path, monkeypatch):
    rooms = [room()]
    ad, path = world(autodispatch, tmp_path, monkeypatch, rooms)
    path.write_text(TEXT % TASK, encoding="utf-8")                                                       # touched, same content: a MEGA sync is no lever
    assert "cool-off 45 min" in ad.same_task_cooloff(PROJECT, TASK, 0.5, {})
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, name, row: "2999-01-01")
    assert ad.same_task_cooloff(PROJECT, TASK, 0.5, {}) == ""


# ---------------------------------------------------------------------------- 4. say what it waits for

def test_a_finished_room_with_a_review_running_reads_on_review_not_a_cooloff(autodispatch, tmp_path, monkeypatch):
    """The live shape of pie-js-30-s4, 2026-10-22 12:07: the room finished (`outcome: done`, check green), its reviewer room `a4a17dd0` runs, no verdict yet."""
    author = "d92c2ac7-3d3f-4d4b-ac31-5b25b24c8b6f"
    rooms = [room(author, outcome="done", check_state="green", check_green=True, review_cid="a4a17dd0-a3f0-46ca-88c4-7ef72dcb390f"),
             room("a4a17dd0-a3f0-46ca-88c4-7ef72dcb390f", review_of=author)]
    ad, _path = world(autodispatch, tmp_path, monkeypatch, rooms)
    why = ad.same_task_cooloff(PROJECT, TASK, 1.9, {})
    assert why.startswith("on review: room d92c2ac7 finished 1.9 h ago and its review is running") and "cool-off" not in why and "same day" not in why
    assert ad.hold_code(why) == "on_review"
    ok, said, category = ad.judge_task(PROJECT, {"id": TASK, "severity": "minor", "boxes": 0, "todo": 0, "words": 10}, {"marks": {}, "judged": {}}, {TASK: 1.9}, {})
    assert (ok, category, said) == (False, "held", why), "the dispatcher's held line names the real reason"
    assert ad.same_task_cooloff(PROJECT, TASK, 7.0, {}) == "", "a review that never came back does not hold a task for ever"


def test_an_approved_room_waits_for_its_merge_in_those_words(autodispatch, tmp_path, monkeypatch):
    rooms = [room(outcome="done", review_verdict="ok", review_rounds_history=[{"at": "2026-10-22T11:30:00Z", "verdict": "ok"}])]
    ad, _path = world(autodispatch, tmp_path, monkeypatch, rooms)
    why = ad.same_task_cooloff(PROJECT, TASK, 1.0, {})
    assert why.startswith("waiting for its merge: room aaaaaaaa was approved 1.0 h ago") and "cool-off" not in why
    assert ad.hold_code(why) == "merge_pending"


def test_the_panel_has_a_line_and_an_action_for_each_new_code_in_both_languages():
    from rigcore.panel import holds
    for code in ("on_review", "merge_pending", "cooloff"):
        assert holds.line(code, "x") and holds.UNBLOCK[code], code
    assert holds.line("on_review", "x") == "задача на рев'ю: кімната завершила роботу, нова спроба чекає на вердикт рев'ю"


# ---------------------------------------------------------------------------- 5. a runaway is still stopped

def test_the_end_of_a_stages_ladder_still_stops_it_whatever_the_clock_says(autodispatch, tmp_path, monkeypatch):
    stage = "t-s1-the-stage-s1-a-part"          # a stage of a stage: its ended ladder is the owner's (a stage is cut once more instead)
    ended = {"rung": "park", "lane": "", "why": "every rung rejected this stage (code=1, strong=1, last-chance=1): a stage is not split again", "at": 5.0}
    rooms = [room(task=stage, steps_out={"lane": "last-chance", "at": 5.0}, ladder_state=ended)]
    ad, _path = world(autodispatch, tmp_path, monkeypatch, rooms, task=stage)
    monkeypatch.setattr(sys.modules["rigcore.common.parked"], "final_on", lambda: False)   # the card path (2026-11-11: after the one final room)
    ok, why, category = ad.judge_task(PROJECT, {"id": stage, "severity": "minor", "boxes": 0, "todo": 0, "words": 10}, {"marks": {}, "judged": {}}, {stage: 0.1}, {})
    assert (ok, category) == (False, "other") and "parked for the owner (ladder)" in why, "no clock lets a fourth rung through"


def test_four_rooms_in_a_day_still_stop_a_task_whose_rooms_all_failed_with_no_clock_between_them(autodispatch, tmp_path, monkeypatch):
    rooms = [room(cid="room%d" % index, steps_out={"lane": "code", "at": 1.0}) for index in range(4)]      # rooms that worked count (2026-11-03)
    ad, _path = world(autodispatch, tmp_path, monkeypatch, rooms)
    for index in range(4):
        roomburn.note(str(tmp_path / "goals"), "opened", "room%d" % index, "", PROJECT, TASK, now=time.time() - 3600 + index)
    assert ad.same_task_cooloff(PROJECT, TASK, 0.1, {}) == ""
    ok, why, category = ad.judge_task(PROJECT, {"id": TASK, "severity": "minor", "boxes": 0, "todo": 0, "words": 10}, {"marks": {}, "judged": {}}, {TASK: 0.1}, {})
    assert (ok, category) == (False, "other") and "attempts_day" in why


def test_the_failure_breaker_still_counts_three_failed_tasks(tmp_path, monkeypatch):
    ad, mods = _load(tmp_path)
    monkeypatch.setattr(mods["branches"], "commits_ahead", lambda project, branch: 0)
    monkeypatch.setattr(mods["optional"], "infra_fault", None)
    dispatched = [{"cid": "a%d" % i, "project": "p", "task": "t-%d" % i, "at": 10 + i, "day": "2026-10-22"} for i in range(3)]
    rows = {"a%d" % i: {"cid": "a%d" % i, "task": "t-%d" % i, "project": "p", "status": "error", "merged": "", "calls": 300, "branch": "task/x"} for i in range(3)}
    assert ad.streak_all_bad(ad.scheduler_failure_streak(dispatched, rows)), "the breaker is untouched: three tasks, all ended badly"
