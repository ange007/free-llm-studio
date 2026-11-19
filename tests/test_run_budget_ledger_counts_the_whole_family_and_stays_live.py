"""I2 round 2: the per-run budget is per ROOT task over its stages and re-cuts, counts every room that spent, fails CLOSED when it cannot prove the spend - and
stays LIVE (a long run's read can complete, so a paid rung under the ceiling is reachable).

Pinned here (offline, no gateway):
  * the dispatcher's own entry (`admit_run` with `root=`, no `text`) finds the root family
  * a stage that is DONE still counts in its root's spend on the bridge/panel path (`budget_hold_local` reads the finished file's own `parent:`)
  * a long family (3 stages x worker + reviewer + fix heir + reviewer) reads to completion: finished rooms' totals are kept in the run record, only live keys are
    re-read, the last-chance attempt is reachable under the ceiling and held over it; a finished room from before the run costs no read
  * a room with no key of its own makes the read incomplete (a paid rung is held, a free one goes on)
  * the deadline starts before the scope is discovered, task-file reads stop at it, no request is given time past it
  * `api` does not pull `api-server-x`; a cut family and an unreadable parent make the read incomplete; an unattributed rung row of another project does not
"""
import time

import pytest

import rigcore.admission as admission
import rigcore.budget as budget
import rigcore.common.runstate as runstate

TEXT = "---\ntitle: T\nlane: code\nscout: skip\n---\nbody\n"
PAID = lambda lane: False                                           # noqa: E731
FREE = lambda lane: True                                            # noqa: E731


@pytest.fixture
def world(tmp_path, monkeypatch):
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "1")
    monkeypatch.setattr(budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    monkeypatch.setattr(budget, "SETTLE_GRACE_S", 0)                  # (the grace before a finished room's total is kept has its own test)
    budget._TOLD.clear()
    return tmp_path


def _room(cid, task, n, **more):
    return dict({"_cid": cid, "task": task, "project": "P", "created": time.time() + n, "keyed": "room-%s-%s" % (cid, task)}, **more)


def _post(spends=None, default=0.0, seen=None, delay=0.0):
    def post(url, token, alias, since, timeout):
        if seen is not None:
            seen.append((alias, timeout))
        if delay:
            time.sleep(delay)
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[(spends or {}).get(alias, default), alias]]}, ""
    return post


def _files(world, root_text="---\ntitle: R\nblocked_on: split\n---\nbody\n", stages=3, parent="R"):
    tasks = world / "P" / "docs" / "TASKS"
    (tasks / "done").mkdir(parents=True, exist_ok=True)
    (tasks / "R.md").write_text(root_text, encoding="utf-8")
    for n in range(1, stages + 1):
        (tasks / ("R-s%d.md" % n)).write_text("---\ntitle: S%d\nparent: %s\nlane: code\n---\nbody\n" % (n, parent), encoding="utf-8")
    return tasks


# ---------------------------------------------------------------------------------------------- 1: the dispatcher's own entry

def test_the_dispatcher_entry_without_text_finds_the_root_family(world):
    tasks = _files(world)
    rows = [_room("c%d" % n, "R-s%d" % n, n) for n in (1, 2, 3)]
    spends = {"room-c1-R-s1": 0.4, "room-c2-R-s2": 0.4, "room-c3-R-s3": 0.4}
    runstate.ensure_run("P", "R-s3", (tasks / "R-s3.md").read_text(encoding="utf-8"))
    hold, why = budget.admit_run("P", "R-s3", rows, root=str(world / "P"), post=_post(spends), lane_free=PAID)      # as scouting.run_gate calls it: no `text`
    assert hold is True and "budget" in why


def test_admit_run_reads_the_task_through_read_task_when_it_has_no_text_and_no_root(world):
    tasks = _files(world)
    rows = [_room("c%d" % n, "R-s%d" % n, n) for n in (1, 2, 3)]
    spends = {"room-c1-R-s1": 0.4, "room-c2-R-s2": 0.4, "room-c3-R-s3": 0.4}
    read = lambda project, name: (tasks / (name + ".md")).read_text(encoding="utf-8") if (tasks / (name + ".md")).exists() else ""      # noqa: E731
    assert budget.admit_run("P", "R-s3", rows, read_task=read, post=_post(spends), lane_free=PAID)[0] is True


# ---------------------------------------------------------------------------------------------- 2: a finished stage counts

def test_a_finished_stage_still_counts_on_the_bridge_path(world, monkeypatch):
    tasks = _files(world)
    (tasks / "R-s1.md").rename(tasks / "done" / "R-s1.md")
    (tasks / "R-s2.md").rename(tasks / "done" / "R-s2.md")
    shell = {}
    for name in ("R", "R-s1", "R-s2", "R-s3"):
        for sub, in_done in (("", False), ("done", True)):
            path = tasks / sub / (name + ".md") if sub else tasks / (name + ".md")
            if path.exists():
                text = path.read_text(encoding="utf-8")
                shell[name] = [{}, "", True, text] if in_done else [{"parent": "R"} if name != "R" else {}, text, False]
    monkeypatch.setattr(admission, "_read_task_file", lambda project, name: shell.get(name))
    monkeypatch.setattr(admission._diskcache, "disk_cached", lambda key, ttl, fn, fresh=False: fn())
    rows = [_room("c1", "R-s1", 1), _room("c2", "R-s2", 2), _room("c3", "R-s3", 3)]
    monkeypatch.setattr(admission._parked, "load_rows", lambda folder: rows)
    monkeypatch.setattr(budget, "_route_post", _post({"room-c1-R-s1": 0.4, "room-c2-R-s2": 0.4, "room-c3-R-s3": 0.3}))
    why = admission.budget_hold_local(["P"], "R-s3", lane_free=PAID, paid=True, lane="last-chance")
    assert "run budget of $1.00 reached" in why                      # 0.4 + 0.4 + 0.3: the done stages are in the root's family
    assert admission.task_text_any("P", "R-s1").startswith("---\ntitle: S1")


# ---------------------------------------------------------------------------------------------- 4: a long family stays readable

def _family_rooms(finished=("1", "2")):
    rows = []
    for stage in (1, 2, 3):
        task = "R-s%d" % stage
        flag = {"closed": "true"} if str(stage) in finished else {}
        rows += [_room("w%d" % stage, task, stage * 10, **flag),
                 _room("r%d" % stage, task, stage * 10 + 1, review_of="w%d" % stage, **flag),
                 _room("h%d" % stage, task, stage * 10 + 2, **flag),
                 _room("v%d" % stage, task, stage * 10 + 3, review_of="h%d" % stage, **flag)]
    return rows


def _stage3(world, rows, post, lane_free=PAID, **more):
    tasks = _files(world)
    text = (tasks / "R-s3.md").read_text(encoding="utf-8")
    runstate.ensure_run("P", "R-s3", text)
    return budget.admit_run("P", "R-s3", rows, root=str(world / "P"), post=post, lane_free=lane_free, **more)


def test_a_long_family_reads_to_completion_and_the_last_chance_attempt_is_reachable(world):
    rows = _family_rooms()
    first = []
    hold, why = _stage3(world, rows, _post(default=0.01, seen=first))
    assert hold is True and "more than" in why                       # 12 keys: the first read could not take them all, so a paid rung waits one ask
    second = []
    hold, why = _stage3(world, rows, _post(default=0.01, seen=second))
    assert (hold, why) == (False, "")                                # the finished rooms' totals are in the record; the rest were read
    usage = runstate.read_run("P", "R-s3")["usage"]
    assert usage["complete"] is True and len(usage["settled"]["keys"]) == 8 and usage["spend"] == pytest.approx(0.12)
    third = []
    assert _stage3(world, rows, _post(default=0.01, seen=third)) == (False, "")
    assert sorted(a for a, _t in third) == ["room-h3-R-s3", "room-r3-R-s3", "room-v3-R-s3", "room-w3-R-s3"]     # only the live keys are read again


def test_a_long_family_over_the_ceiling_is_still_held(world):
    rows = _family_rooms()
    spends = {"room-w1-R-s1": 0.7, "room-w2-R-s2": 0.7}
    _stage3(world, rows, _post(spends, default=0.01))
    hold, why = _stage3(world, rows, _post(spends, default=0.01))
    assert hold is True and "run budget of $1.00 reached" in why


def test_a_room_that_ended_before_the_run_began_costs_no_read(world):
    old = _room("old", "R-s3", -100000, closed="true", closed_at=time.time() - 100000)      # its record says when it ended
    seen = []
    assert _stage3(world, [old, _room("w3", "R-s3", 1)], _post(seen=seen)) == (False, "")
    assert [a for a, _t in seen] == ["room-w3-R-s3"]


# ---------------------------------------------------------------------------------------------- 6: a room with no key of its own

@pytest.mark.parametrize("keyed", ["no: the key request timed out"])
def test_a_room_without_its_own_key_makes_the_read_incomplete(world, keyed):
    rows = [_room("c1", "T", 1, keyed=keyed)]
    runstate.ensure_run("P", "T", TEXT)
    hold, why = budget.admit_run("P", "T", rows, text=TEXT, post=_post(), lane_free=PAID)
    assert hold is True and "could not be read" in why
    assert runstate.read_run("P", "T")["usage"]["complete"] is False
    assert budget.admit_run("P", "T", rows, text=TEXT, post=_post(), lane_free=FREE) == (False, "")     # a free rung goes on


# ---------------------------------------------------------------------------------------------- 7: the deadline starts before the scope

def test_the_scope_reads_stop_at_the_deadline_and_the_read_is_incomplete(world):
    tasks = _files(world)
    text = (tasks / "R-s3.md").read_text(encoding="utf-8")
    runstate.ensure_run("P", "R-s3", text)
    reads = []

    def slow(project, name):
        reads.append(name)
        time.sleep(0.3)
        return (tasks / (name + ".md")).read_text(encoding="utf-8")
    rows = [_room("c1", "R-s1", 1), _room("c2", "R-s2", 2), _room("c3", "R-s3", 3)]
    started = time.time()
    hold, why = budget.admit_run("P", "R-s3", rows, text=text, read_task=slow, post=_post(), lane_free=PAID, deadline=started + 0.4, margin_s=0)
    assert hold is True and "deadline" in why
    assert len(reads) < 3 and time.time() - started < 1.2


def test_no_request_is_given_time_past_the_deadline(world):
    rows = [_room("c1", "T", 1), _room("c2", "T", 2), _room("c3", "T", 3)]
    runstate.ensure_run("P", "T", TEXT)
    seen = []
    deadline = time.time() + 0.3
    hold, why = budget.admit_run("P", "T", rows, text=TEXT, post=_post(seen=seen, delay=0.35), lane_free=PAID, deadline=deadline, margin_s=0)
    assert hold is True and len(seen) == 1                           # the first request overran, the second never started
    assert all(timeout <= 0.3 for _a, timeout in seen)               # no 0.5 s floor


# ---------------------------------------------------------------------------------------------- 8, 9: the family, truncation, unreadable parents

def test_a_task_that_only_starts_with_the_root_name_is_not_its_stage(world):
    tasks = world / "P" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    texts = {"api": "---\ntitle: api\n---\n", "api-s1-x": "---\nparent: api\n---\n", "api-server-x": "---\ntitle: other\n---\n"}
    read = lambda project, name: texts.get(name, "")                 # noqa: E731
    rows = [_room("c1", "api-s1-x", 1), _room("c2", "api-server-x", 2)]
    scope = budget.run_budget_scope("P", "api-s1-x", rows, texts["api-s1-x"], read)
    assert scope["root"] == "api" and scope["tasks"] == {"api", "api-s1-x"} and scope["incomplete"] == ""
    texts["api-s2"] = "---\nparent: api\n---\n"
    assert "api-s2" in budget.run_budget_scope("P", "api-s1-x", rows + [_room("c3", "api-s2", 3)], texts["api-s1-x"], read)["tasks"]


def test_a_cut_family_and_an_unreadable_parent_make_the_scope_incomplete(world):
    texts = {"R": "---\ntitle: R\n---\n"}
    for n in range(budget.FAMILY_MAX + 3):
        texts["R-s%d" % n] = "---\nparent: R\n---\n"
    read = lambda project, name: texts.get(name, "")                 # noqa: E731
    rows = [_room("c%d" % n, "R-s%d" % n, n) for n in range(budget.FAMILY_MAX + 3)]
    assert "more than" in budget.run_budget_scope("P", "R-s0", rows, texts["R-s0"], read)["incomplete"]
    scope = budget.run_budget_scope("P", "S1", [], "---\nparent: GONE\n---\n", read)
    assert scope["root"] == "S1" and "cannot be read" in scope["incomplete"]


def test_an_unreadable_parent_holds_a_paid_rung_and_not_a_free_one(world):
    text = "---\ntitle: S\nparent: GONE\n---\n"
    runstate.ensure_run("P", "S", text)
    rows = [_room("c1", "S", 1)]
    assert budget.admit_run("P", "S", rows, text=text, read_task=lambda p, n: "", post=_post(), lane_free=PAID)[0] is True
    assert budget.admit_run("P", "S", rows, text=text, read_task=lambda p, n: "", post=_post(), lane_free=FREE, lane="code") == (False, "")


def _rung_doc(rows):
    return {"columns": ["spend", "key_alias", "spend_logs_metadata"], "rows": [[s, budget.RUNG_ALIAS, m] for s, m in rows]}


def test_an_unattributed_rung_row_of_another_project_does_not_make_this_run_incomplete():
    doc = _rung_doc([(0.5, {"caller": "x", "project": "OTHER"}), (0.2, {"room": "c1"})])
    assert budget._rung_spend_of(doc, {"c1"}, "P", {"T"}) == (pytest.approx(0.2), 1, True)
    assert budget._rung_spend_of(_rung_doc([(0.5, {"caller": "x"})]), {"c1"}, "P", {"T"})[2] is False       # names nothing: could be this run's
    assert budget._rung_spend_of(_rung_doc([(0.5, {"caller": "x", "project": "P", "task": "ELSE"})]), {"c1"}, "P", {"T"})[2] is True
