"""F4: the per-run usage ledger and the run's budget (`rigcore.budget`).

Offline: the ledger is attributed by the room's own gateway key (the `keyed` tag on the room's
goal record, the spend log's `key_alias` column, the narrow route's one request per alias), and
the ceiling is one USD knob (`AUTODISPATCH_RUNS_BUDGET_USD`): unset means unbounded and no read
at all (I10); over the ceiling parks the run (kind `budget`, the one park store) and no room
opens (I2). A read that does not stand is not evidence: the run parks only on spend the read
proved. What the check found lands in the run record, and the dispatcher's own resume line
(`runstate.say_once`) says it - the check returns the park flag only.

What is pinned:
  * the ledger total equals the spend-log lines of the run's keys (the fixture route answer)
  * a run at the ceiling parks (the park store's kind `budget`, the numbers in the reason) and its
    record says `parked`; the dispatcher's contract (`scouting.before_room`) says the room does not
    open (go False, no model call of the tick)
  * under the ceiling: no park, the ledger lands in the record
  * the knob unset: no read is made at all and no usage slot (today's behaviour, I10)
  * no route to the spend log: no park, the record's line says the budget is not checked
  * no run record (a task without a F2 commit point): no window, no read, no gate
  * a room with no key of its own (`keyed` empty or a `no: ...` refusal) is not attributed
  * a read that does not stand parks only a proven floor, else it is recorded, not enforced
  * the owner's `cleared_on` over this run's budget park lifts it for the run: no re-park; a park
    OLDER than the run's start is of an older run and parks anew
  * the record's report line carries the usage summary on the park / done line (F4.3)
  * a park made outside the rooms is unmarked by a refresh that sees no mark on a row
"""
import time

import pytest

import rigcore.budget as budget
import rigcore.common.parked as parked
import rigcore.common.runstate as runstate


@pytest.fixture
def world(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    runs.mkdir()
    goals = tmp_path / "goals"
    goals.mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(runs))
    monkeypatch.setenv("RIG_GOAL_DIR", str(goals))
    monkeypatch.delenv("AUTODISPATCH_RUNS_BUDGET_USD", raising=False)
    monkeypatch.delenv("AUTODISPATCH_SPEND_URL", raising=False)
    return tmp_path


def _route(monkeypatch, calls, answers):
    """The route for the check: named and answered, with every request recorded in `calls`.
    `answers`: alias -> [spend of its rows] (the spend log's lines of that key), or a string ->
    the read does not stand with that reason."""
    monkeypatch.setattr(budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))

    def post(url, token, alias, since, timeout):
        calls.append({"url": url, "token": token, "alias": alias, "since": since, "timeout": timeout})
        answer = answers.get(alias)
        if answer is None:
            return None, "the spend route answered 503"
        if isinstance(answer, str):
            return None, answer
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[s, alias] for s in answer]}, ""

    return post


def _row(alias, created=1000.0, project="P", task="T"):
    r = {"task": task, "project": project, "created": created}
    if alias:
        r["keyed"] = alias
    return r


def _run_record():
    """A run record with a start (`since`), the way `note_route` leaves one at the route commit."""
    text = "---\ntitle: T\n---\nbody\n"
    runstate.note_route("P", "T", text, lane="code")
    rec = runstate.read_run("P", "T")
    assert rec and rec["status"] == "running"
    return rec


def test_ledger_total_equals_the_run_keys_spend_log(world, monkeypatch):
    calls = []
    answers = {"room-abc12345-T": [1.50, 0.25], "room-def67890-T": [2.00]}
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "10")
    cur = _run_record()
    rows = [_row("room-abc12345-T", 1000.0), _row("room-def67890-T", 2000.0)]
    is_parked, line = budget.over_budget("P", "T", rows, cur, post=_route(monkeypatch, calls, answers))
    assert is_parked is False and line == ""
    usage = runstate.read_run("P", "T")["usage"]
    assert usage["spend"] == pytest.approx(3.75)
    assert usage["calls"] == 3
    assert usage["complete"] is True and usage["why"] == ""
    assert usage["budget"] == 10.0
    assert sorted(usage["aliases"]) == ["room-abc12345-T", "room-def67890-T"]
    # one narrow read per alias, the route's own token, the window from the run's start (skewed)
    assert [c["alias"] for c in calls] == ["room-abc12345-T", "room-def67890-T"]
    assert all(c["token"] == "token" for c in calls)
    assert calls[0]["since"] <= cur["since"]
    assert all(c["since"] > 0 for c in calls)


def test_over_budget_parks_the_run(world, monkeypatch):
    calls = []
    answers = {"room-abc12345-T": [3.00, 1.00], "room-def67890-T": [9.00]}
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    cur = _run_record()
    rows = [_row("room-abc12345-T", 1000.0), _row("room-def67890-T", 2000.0)]
    is_parked, line = budget.over_budget("P", "T", rows, cur, post=_route(monkeypatch, calls, answers))
    assert is_parked is True and line == ""                     # the record's own line carries the fact
    # the park store: the one door, kind `budget`, the numbers in the reason
    entry = parked.read_parks(str(world / "goals"))["P/T"]
    assert entry["kind"] == "budget"
    assert "run budget of $3.00 reached" in entry["why"] and "$4.00 spent" in entry["why"]
    # the run record says parked, with the reason kept for the card
    rec = runstate.read_run("P", "T")
    assert rec["status"] == "parked"
    assert rec["parked_why"] == "budget"
    assert "run budget" in rec["parked_detail"]
    assert rec["usage"]["spend"] == pytest.approx(4.00)
    # a proven floor: the read stopped once the ceiling was reached (the second key was never asked)
    assert [c["alias"] for c in calls] == ["room-abc12345-T"]
    # and the report line says the park with the numbers (F4.3: the park card)
    assert "run parked" in runstate.report(rec) and "spent $4.00 in 2 call(s) of the $3.00 budget" in runstate.report(rec)


def test_under_budget_no_park(world, monkeypatch):
    calls = []
    answers = {"room-abc12345-T": [1.00]}
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "10")
    cur = _run_record()
    rows = [_row("room-abc12345-T", 1000.0)]
    is_parked, line = budget.over_budget("P", "T", rows, cur, post=_route(monkeypatch, calls, answers))
    assert is_parked is False and line == ""
    assert "P/T" not in parked.read_parks(str(world / "goals"))
    rec = runstate.read_run("P", "T")
    assert rec["status"] == "running"
    assert rec["usage"]["spend"] == pytest.approx(1.00)


def test_unset_budget_makes_no_read_at_all(world, monkeypatch):
    calls = []
    cur = _run_record()
    rows = [_row("room-abc12345-T", 1000.0)]
    assert budget.is_on() is False
    is_parked, line = budget.over_budget("P", "T", rows, cur, post=_route(monkeypatch, calls, {}))
    assert (is_parked, line) == (False, "")
    assert calls == []                                            # no read at all: today's behaviour (I10)
    assert runstate.read_run("P", "T")["usage"] == {}             # no usage slot: nothing new on the record


def test_no_route_says_not_checked_and_parks_nothing(world, monkeypatch):
    calls = []

    def post(url, token, alias, since, timeout):
        calls.append(alias)
        return None, "unreachable: the route was not named"

    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "5")
    monkeypatch.setattr(budget, "_spend_route", lambda: (None, None))
    cur = _run_record()
    rows = [_row("room-abc12345-T", 1000.0)]
    is_parked, line = budget.over_budget("P", "T", rows, cur, post=post)
    assert (is_parked, line) == (False, "")
    assert calls == []
    assert "P/T" not in parked.read_parks(str(world / "goals"))
    rec = runstate.read_run("P", "T")
    assert rec["usage"]["spend"] is None
    assert "no route" in rec["usage"]["why"]
    assert "the $5.00 run budget is not checked" in runstate.report(rec)


def test_no_run_record_makes_no_read(world, monkeypatch):
    calls = []
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "5")
    rows = [_row("room-abc12345-T", 1000.0)]
    is_parked, line = budget.over_budget("P", "T", rows, {}, post=_route(monkeypatch, calls, {}))
    assert (is_parked, line) == (False, "")
    assert calls == []                                            # no record, no start: no window, no gate (F2's commit points)


def test_room_without_a_key_is_not_attributed(world, monkeypatch):
    calls = []
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "5")
    cur = _run_record()
    rows = [_row("no: no management token for the mint", 1000.0), _row("", 1100.0)]
    is_parked, line = budget.over_budget("P", "T", rows, cur, post=_route(monkeypatch, calls, {}))
    assert (is_parked, line) == (False, "")
    assert calls == []                                            # a shared key is nobody's run's spend


def test_failed_read_does_not_park_and_records_why(world, monkeypatch):
    calls = []
    answers = {"room-abc12345-T": "the spend route answered 503"}
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "1")
    cur = _run_record()
    rows = [_row("room-abc12345-T", 1000.0)]
    is_parked, line = budget.over_budget("P", "T", rows, cur, post=_route(monkeypatch, calls, answers))
    assert (is_parked, line) == (False, "")
    assert "P/T" not in parked.read_parks(str(world / "goals"))
    usage = runstate.read_run("P", "T")["usage"]
    assert usage["spend"] == 0.0                                  # the read's (absent) floor is recorded
    assert usage["complete"] is False
    assert "503" in usage["why"]
    assert "the spend route answered 503" in runstate.report(runstate.read_run("P", "T"))


def test_partial_read_under_the_ceiling_is_recorded_not_enforced(world, monkeypatch):
    calls = []
    answers = {"room-abc12345-T": [2.00], "room-def67890-T": "the spend route did not answer (timeout)"}
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    cur = _run_record()
    rows = [_row("room-abc12345-T", 1000.0), _row("room-def67890-T", 2000.0)]
    is_parked, line = budget.over_budget("P", "T", rows, cur, post=_route(monkeypatch, calls, answers))
    assert (is_parked, line) == (False, "")
    assert "P/T" not in parked.read_parks(str(world / "goals"))
    usage = runstate.read_run("P", "T")["usage"]
    assert usage["spend"] == pytest.approx(2.00)                   # the floor, not a verdict
    assert usage["complete"] is False
    assert len(calls) == 2                                         # the unread key was asked for, and said


def test_proven_floor_parks_before_the_unread_keys(world, monkeypatch):
    calls = []
    answers = {"room-abc12345-T": [5.00], "room-def67890-T": "the spend route answered 503"}
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    cur = _run_record()
    rows = [_row("room-abc12345-T", 1000.0), _row("room-def67890-T", 2000.0)]
    is_parked, line = budget.over_budget("P", "T", rows, cur, post=_route(monkeypatch, calls, answers))
    assert is_parked is True and line == ""
    entry = parked.read_parks(str(world / "goals"))["P/T"]
    assert entry["kind"] == "budget"
    assert entry["why"].startswith("run budget of $3.00 reached: $5.00 spent")
    assert "did not stand" not in entry["why"]                     # the read did not fail: it stopped proven
    assert [c["alias"] for c in calls] == ["room-abc12345-T"]      # the floor was proven: the rest was never asked


def test_owner_cleared_on_lifts_the_run_budget_park(world, monkeypatch):
    calls = []
    answers = {"room-abc12345-T": [4.00]}
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    cur = _run_record()
    rows = [_row("room-abc12345-T", 1000.0)]
    # the run's own budget park, and the owner's `cleared_on` dated on or after it
    parked.park(str(world / "goals"), "P", "T", "budget", "run budget of $3.00 reached: $3.50 spent",
                now=time.time())
    tasks = world / "tree" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    (tasks / "T.md").write_text("---\ntitle: T\ncleared_on: 2099-01-01\n---\nbody\n", encoding="utf-8")
    is_parked, line = budget.over_budget("P", "T", rows, runstate.read_run("P", "T"),
                                   root=str(world / "tree"), post=_route(monkeypatch, calls, answers))
    assert (is_parked, line) == (False, "")                        # the owner's word stands for the run
    rec = runstate.read_run("P", "T")
    assert rec["status"] == "running"                              # note_park was not called: no re-park
    assert rec["usage"]["spend"] == pytest.approx(4.00)            # the ledger still lands
    assert "P/T" in parked.read_parks(str(world / "goals"))        # the entry stands as a record, stale for the hold


def test_a_park_older_than_the_run_parks_anew(world, monkeypatch):
    calls = []
    answers = {"room-abc12345-T": [4.00]}
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    cur = _run_record()
    rows = [_row("room-abc12345-T", 1000.0)]
    # a budget park of an OLDER run of the task (its task file edited since: a re-brief) - the
    # same `cleared_on` still names a day after it, and must not lift THIS run's ceiling
    parked.park(str(world / "goals"), "P", "T", "budget", "run budget of $3.00 reached (an older run)",
                now=1000.0)
    tasks = world / "tree" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    (tasks / "T.md").write_text("---\ntitle: T\ncleared_on: 2099-01-01\n---\nbody\n", encoding="utf-8")
    is_parked, line = budget.over_budget("P", "T", rows, runstate.read_run("P", "T"),
                                   root=str(world / "tree"), post=_route(monkeypatch, calls, answers))
    assert is_parked is True and line == ""                        # this run reached the ceiling and parks
    entry = parked.read_parks(str(world / "goals"))["P/T"]
    assert entry["at"] == 1000.0                                   # the same writer, the same key: the first entry stands


def test_report_line_carries_the_usage_summary(world):
    _run_record()
    runstate.note_usage("P", "T", {"at": 1.0, "spend": 3.75, "calls": 3, "budget": 10.0, "aliases": [], "why": ""})
    line = runstate.report(runstate.read_run("P", "T"))
    assert "spent $3.75 in 3 call(s) of the $10.00 budget" in line
    # a done run says the same on its done line (F4.3: the park / done card)
    runstate.refresh_run("P", "T", rows=[], root="", task_done=True)
    done = runstate.read_run("P", "T")
    assert done["status"] == "done"
    assert "spent $3.75 in 3 call(s) of the $10.00 budget" in runstate.report(done)


def test_note_park_marks_the_run_and_a_refresh_unmarks_it(world):
    _run_record()
    runstate.note_park("P", "T", "budget", "run budget of $1.00 reached: $1.50 spent")
    rec = runstate.read_run("P", "T")
    assert rec["status"] == "parked"
    assert rec["parked_why"] == "budget"
    assert rec["resume"] is None
    # the owner lifted the park: a refresh that sees no mark on a row puts the run back to running
    rec2 = runstate.refresh_run("P", "T", rows=[_row("room-abc12345-T", 1000.0)], root="", task_done=False)
    assert rec2["status"] == "running"


def test_budget_knob_parsing(monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "5")
    assert budget.budget_usd() == 5.0
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "0.25")
    assert budget.budget_usd() == 0.25
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "")
    assert budget.budget_usd() is None
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "abc")
    assert budget.budget_usd() is None
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "-2")
    assert budget.budget_usd() is None


def _before_room_world(world, monkeypatch, rows, budget_knob, answers):
    """scouting.before_room on its F2/F4 block only: the scout is off (no plan step, no model call),
    the rows are the fixture's, the spend route is the fixture's, the run record is in the world."""
    import rigcore.dispatcher.scouting as scouting
    root = world / "tree"
    tasks = root / "docs" / "TASKS"
    tasks.mkdir(parents=True, exist_ok=True)
    (tasks / "T.md").write_text("---\ntitle: T\n---\nbody\n", encoding="utf-8")
    said = []
    monkeypatch.setattr(scouting._taskstate, "run_read", lambda what: rows if what == "rows" else {})
    monkeypatch.setattr(scouting._parked, "stage_depth", lambda root, project, task, text=None: None)
    monkeypatch.setattr(scouting, "triage_ready", lambda: False)          # no scout: the F2/F4 block, then out
    monkeypatch.setattr(scouting._knobs, "RUNS_MODE", "on")
    monkeypatch.setattr(scouting._explain, "say_line", said.append)
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", budget_knob)
    # The module instance THIS scouting holds, not whatever a fresh `import` would give: other tests in
    # the suite purge and re-import the rigcore modules, and a fresh import would then be a different
    # object than the one before_room's budget check runs in - the patch would not land (the F2 test's
    # same rule as for runstate's filestore).
    held_budget = scouting._budget
    assert held_budget is not None, "rigcore.budget did not import on this host"
    if answers is not None:
        monkeypatch.setattr(held_budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
        monkeypatch.setattr(held_budget, "_route_post", _route_post(answers))
    runstate._LAST_SAYED.clear()
    if scouting._runstate is not runstate:
        scouting._runstate._LAST_SAYED.clear()    # the say_once that must say the line runs in the held instance
    text = "---\ntitle: T\n---\nbody\n"
    runstate.note_route("P", "T", text, lane="code")
    return scouting, root, said


def _route_post(answers):
    def post(url, token, alias, since, timeout):
        answer = answers.get(alias)
        if answer is None:
            return None, "the spend route answered 503"
        if isinstance(answer, str):
            return None, answer
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[s, alias] for s in answer]}, ""
    return post


def test_before_room_parks_the_over_budget_run_and_opens_no_room(world, monkeypatch):
    rows = [_row("room-abc12345-T", 1000.0)]
    answers = {"room-abc12345-T": [4.00]}
    scouting, root, said = _before_room_world(world, monkeypatch, rows, "3", answers)
    go, used = scouting.before_room("P", "T", str(root), {}, True, False)
    assert (go, used) == (False, False)      # the task is skipped: no room opens, and no model call of the tick was made
    entry = parked.read_parks(str(world / "goals"))["P/T"]
    assert entry["kind"] == "budget" and "run budget of $3.00 reached" in entry["why"]
    assert any("parked (budget)" in line and "spent $4.00" in line for line in said)
    assert runstate.read_run("P", "T")["status"] == "parked"


def test_before_room_under_budget_opens_the_room_and_keeps_the_ledger(world, monkeypatch):
    rows = [_row("room-abc12345-T", 1000.0)]
    answers = {"room-abc12345-T": [1.00]}
    scouting, root, said = _before_room_world(world, monkeypatch, rows, "3", answers)
    go, used = scouting.before_room("P", "T", str(root), {}, True, False)
    assert (go, used) == (True, False)        # the room opens as before; the ledger landed in the record
    assert "P/T" not in parked.read_parks(str(world / "goals"))
    rec = runstate.read_run("P", "T")
    assert rec["status"] == "running"
    assert rec["usage"]["spend"] == pytest.approx(1.00)


def test_before_room_unset_budget_is_today_behaviour(world, monkeypatch):
    rows = [_row("room-abc12345-T", 1000.0)]
    scouting, root, said = _before_room_world(world, monkeypatch, rows, "", None)   # no route at all: nothing may be read
    go, used = scouting.before_room("P", "T", str(root), {}, True, False)
    assert (go, used) == (True, False)
    assert runstate.read_run("P", "T")["usage"] == {}
    assert "P/T" not in parked.read_parks(str(world / "goals"))
