"""Owner, 2026-11-20: every mechanism shipped 2026-11-19/20 leaves a measurable trail, so the before/after measurements (2026-11-23, 2026-11-27) can tell "did not
fire" from "not logged". When a mechanism fires, `rigcore.mechtrail.fire` stamps the room's goal record (`mech_<name>`: `{at, detail, n}`) and writes one line in
the panel's actions log, and changes nothing else. `devtools-stacks/host-scripts/rig-mech-report` (installed on CT 109 as `rig-mech-report`) counts both for a window.

Tier 1: fakes at the mechanism's own seam (the stamp is tested on a real record in a temp folder), and the report on fixture records, no host."""
import importlib.machinery
import importlib.util
import inspect
import json
import os
import time

import pytest

import conftest
from test_attempts_split_or_park import KEY, KEY2, WHOLE, repo, room
from test_done_is_proven_by_the_rigs_own_run import CHECK, HEAD, NOT_FOUND, _row
from test_stage_paid_consent_2026_11_20 import FIRST, first  # noqa: F401 - the fixture
from test_rejected_task_ladder import STAGE_ROW, go, stage_rot  # noqa: F401 - the fixture
from test_switch_before_close_2026_11_20 import _room, world  # noqa: F401 - the fixture

CID = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def trail(tmp_path, monkeypatch):
    """The bridge's rigcore loaded on `tmp_path`, and its `rigcore.mechtrail` with the panel sink replaced by a list: every line a firing writes is
    `(what, target, result)` in it. `(mechtrail, lines, the bridge module)`."""
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.mechtrail as M                                      # after the load: it purges and re-imports rigcore
    lines = []
    monkeypatch.setattr(M, "SINK", lambda what, target, result: lines.append((what, target, result)))
    return M, lines, module


def _fired(monkeypatch, module):
    """Replace `fire` on the module a mechanism calls it through, recording `(name, cid, detail, kwargs)`."""
    calls = []
    monkeypatch.setattr(module, "fire", lambda name, cid="", detail="", **kw: calls.append((name, cid, detail, kw)) or True)
    return calls


# ------------------------------------------------------------------------------------------------------------------------ the trail itself

def test_a_firing_stamps_the_record_and_writes_one_line(trail):
    M, lines, module = trail
    module.save_goal(CID, {"task": "t-1", "projects": ["demo"], "created": "2026-11-20T10:00:00Z"})
    assert M.fire(M.SAME_END, CID, "strong: two rooms ended on one head", now=1_800_000_000.0) is True
    stamp = module.recall_goal(CID)["mech_same_end"]
    assert stamp == {"at": "2027-01-15T08:00:00Z", "detail": "strong: two rooms ended on one head", "n": 1}
    assert lines == [("mech same_end", CID[:8], "strong: two rooms ended on one head")]
    M.fire(M.SAME_END, CID, "again")
    assert module.recall_goal(CID)["mech_same_end"]["n"] == 2 and len(lines) == 2, "a counter, not a flag"


def test_the_same_fact_read_again_is_one_firing(trail):
    M, lines, module = trail
    module.save_goal(CID, {"task": "t-1", "projects": ["demo"]})
    assert M.fire(M.READY_HELD, CID, "held at abc", once="abc") is True
    assert M.fire(M.READY_HELD, CID, "held at abc", once="abc") is False, "the hold is read every pass: neither a stamp nor a line again"
    assert M.fire(M.READY_HELD, CID, "held at def", once="def") is True, "a new head is a new fact"
    assert module.recall_goal(CID)["mech_ready_held"]["n"] == 2 and len(lines) == 2


def test_a_room_with_no_record_gets_its_line_and_no_record_is_made_for_it(trail):
    M, lines, module = trail
    assert M.stamp(CID, M.SAME_END, "x") is None and not os.path.exists(module.goal_path(CID)), "nothing is created for a room"
    assert M.fire(M.SAME_END, CID, "x") is True and lines == [("mech same_end", CID[:8], "x")]


def test_a_decision_with_no_room_is_logged_by_its_task_and_a_flag_that_has_its_own_stamp_adds_only_the_line(trail):
    M, lines, _module = trail
    assert M.fire(M.WHOLE_FIRST, target="demo/t-1", detail="whole first: five files") is True
    assert M.fire(M.STUCK_SWITCH, CID, "no_change 101: code -> strong", stamp_record=False) is True
    assert M.fire(M.WHOLE_FIRST, CID, "demo/t-1: whole first", log=False) is True
    assert lines == [("mech whole_first", "demo/t-1", "whole first: five files"), ("mech stuck_switch", CID[:8], "no_change 101: code -> strong")]
    with pytest.raises(ValueError):
        M.fire("not_a_mechanism", CID)


def test_without_the_panels_sink_the_door_is_asked_and_a_door_that_fails_leaves_a_journal_line(monkeypatch, capsys):
    import rigcore.mechtrail as M
    monkeypatch.setattr(M, "SINK", None)
    sent = []
    assert M.mech_line("same_end", CID[:8], "a  b\nc", post=sent.append) is True
    assert sent == [{"name": "same_end", "target": CID[:8], "detail": "a b c"}]
    assert M.mech_line("same_end", CID[:8], "x", post=lambda body: (_ for _ in ()).throw(OSError("no panel"))) is False
    assert "same_end %s -> x (the panel's actions log was not written: no panel)" % CID[:8] in capsys.readouterr().out
    with pytest.raises(OSError):
        M._mech_post({"name": "same_end"})                                    # a test run never reaches the live panel's log


def test_the_panels_door_takes_only_the_names_of_the_module_and_writes_its_own_line(review_server):
    import rigcore.mechtrail as M
    assert review_server._mechtrail.SINK is review_server.note_action, "the panel process writes its own line, not through its own door"
    import inspect
    import rigcore.panel.routes_settings as routes_settings          # the route moved out of do_POST (2026-11-21)
    door = inspect.getsource(routes_settings.post_mech)
    assert M.DOOR == "/api/dash/mech" and "not in panel._mechtrail.NAMES" in door and "panel.note_action(panel._mechtrail.WHAT_PREFIX + " in door


# ------------------------------------------------------------------------------------------------------------------------ the paid-consent card

def test_the_card_asked_unanswered_and_unsent_each_leave_a_trail(first, monkeypatch):    # noqa: F811
    L, store = first
    calls = _fired(monkeypatch, L._mech)
    go(L, store, 0)
    go(L, store, 1)
    assert [c[:2] for c in calls] == [("paid_consent_raised", "cid")] and FIRST in calls[0][2]
    go(L, store, 1)
    assert len(calls) == 1, "asked once: the sweep's next look fires nothing"
    import rigcore.common.waits as waits
    store["row"][L.CONSENT_KEY]["asked_at"] = time.time() - waits.PAID_CONSENT_WAIT_S - 1
    assert go(L, store, 1) == ("park", "")
    assert [c[0] for c in calls] == ["paid_consent_raised", "paid_consent_timeout"] and "12 h" in calls[1][2]
    del calls[:]
    store["row"] = dict(STAGE_ROW, task=FIRST, model_failures={"code": 1}, model_attributed=1, model_ladder={"own": "code", "lanes": ["code", "strong", "last-chance"]})
    store["model"], store["unsendable"], store["cards"] = "strong", True, []
    assert go(L, store, 1) == ("park", "")
    assert [c[0] for c in calls] == ["paid_consent_unsent"] and "no transport" in calls[0][2]


def test_the_owners_answer_on_the_card_leaves_a_trail(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.decide as D
    import rigcore.lanes as L
    calls = _fired(monkeypatch, D._mech)
    row = {"task": FIRST, L.CONSENT_KEY: {"asked_at": 1.0}}
    monkeypatch.setattr(D._records, "update_goal", lambda cid, fn, light=False: row.update(fn(json.loads(json.dumps(row)))) or row)
    assert D.card_paid_consent("c1", dict(row), True, "telegram")[0] == "done"
    assert calls and calls[0][:2] == ("paid_consent_yes", "c1") and "telegram" in calls[0][2]
    row[L.CONSENT_KEY] = {"asked_at": 1.0}
    assert D.card_paid_consent("c1", json.loads(json.dumps(row)), False, "panel")[0] == "done"
    assert calls[1][:2] == ("paid_consent_no", "c1")
    assert D.card_paid_consent("c1", json.loads(json.dumps(row)), True, "panel")[0] == "refused" and len(calls) == 2, "a second press changes nothing and fires nothing"


# ------------------------------------------------------------------------------------------------------------------------ same end, whole first

def test_the_loop_guard_that_raised_a_rooms_first_rung_is_written_on_that_room(review_server, tmp_path, monkeypatch):
    rs = review_server
    import rigcore.panel.attemptlane as AL
    import rigcore.panel.dispatching as DP
    task = tmp_path / "small.md"
    task.write_text("Fix the label on the checkout page.", encoding="utf-8")
    monkeypatch.setattr(rs, "SNAP_DIR", str(tmp_path))
    monkeypatch.setattr(rs, "PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(rs, "litellm_key", lambda: "k")
    monkeypatch.setattr(rs._gateway, "litellm_tiers", lambda url=None, key=None: [{"alias": "code"}, {"alias": "strong"}])
    own = {"own": "code", "lanes": ["code"]}
    rows = [dict(room(c, d, [KEY]), project="demo", projects=["demo"], model_ladder=own, model_failures={}) for c, d in (("a", "2026-10-01T00:00:00Z"), ("b", "2026-10-02T00:00:00Z"))]
    monkeypatch.setattr(rs._parked, "load_rows", lambda folder: rows)
    assert AL.attempt_lane_rule("demo", "t-1", str(task))[2] == "", "the same finding twice escalates by the repeated-finding rule, not the loop guard"
    guard = {"action": "escalate", "lane": "strong", "why": "two rooms ended on one head with one red run", "rule": "same_end", "findings": []}
    monkeypatch.setattr(rs._parked, "attempt_decision", lambda *a, **k: guard)
    lane, why, rule = AL.attempt_lane_rule("demo", "t-1", str(task))
    assert (lane, rule) == ("strong", "same_end") and AL.attempt_lane("demo", "t-1", str(task)) == (lane, why), "the two-value reading is the same answer"
    calls = _fired(monkeypatch, DP._mechtrail)
    DP.note_mechanisms_of_start(CID, "demo", "t-1", lane, why, rule)
    assert [c[:2] for c in calls] == [("same_end", CID)] and "two rooms ended on one head" in calls[0][2]
    del calls[:]
    DP.note_mechanisms_of_start(CID, "demo", "t-1", "code", "the first rung", "")
    assert calls == [], "an ordinary start fires nothing"


def test_a_room_that_opens_on_a_whole_first_decision_says_so_and_the_decision_is_logged_where_it_is_made(review_server, tmp_path, monkeypatch):
    import rigcore.mechtrail as M
    import rigcore.panel.dispatching as DP
    plans = tmp_path / "plans"
    plans.mkdir()
    monkeypatch.setenv("AUTODISPATCH_PLAN_DIR", str(plans))
    (plans / "t-1.plan.json").write_text(json.dumps({"task": "t-1", "status": "whole_first", "why": "whole first: only mid-size reasons"}), encoding="utf-8")
    (plans / "t-2.plan.json").write_text(json.dumps({"task": "t-2", "status": "scouted", "why": "2 files, about 60 lines; whole first: estimate_h 8 h"}), encoding="utf-8")
    (plans / "t-3.plan.json").write_text(json.dumps({"task": "t-3", "status": "split", "why": "five stages"}), encoding="utf-8")
    assert M.plan_says_whole_first(str(plans), "t-1").startswith("whole first") and "estimate_h" in M.plan_says_whole_first(str(plans), "t-2")
    assert M.plan_says_whole_first(str(plans), "t-3") == "" and M.plan_says_whole_first(str(plans), "t-none") == ""
    calls = _fired(monkeypatch, DP._mechtrail)
    DP.note_mechanisms_of_start(CID, "demo", "t-1", "strong", "why", "")
    assert [(c[0], c[1], c[3]) for c in calls] == [("whole_first", CID, {"log": False})], "the line was written when the dispatcher decided"
    del calls[:]
    DP.note_mechanisms_of_start(CID, "demo", "t-3", "code", "why", "")
    assert calls == []


def test_the_dispatcher_logs_a_whole_first_decision_once_where_it_makes_it():
    import rigcore.dispatcher.picking as PK
    import rigcore.dispatcher.scouting as SG
    pick = inspect.getsource(PK.pick_after_split)
    gate = pick[pick.index('kept.get(task, {}).get("status") != "whole_first"'):]
    assert "_mechtrail.fire(_mechtrail.WHOLE_FIRST, target=" in gate.split("_eligibility.check_on_base")[0], "inside the once-per-task block"
    scout = inspect.getsource(SG.scout_step)
    assert '"whole first:" in str(res.get("why") or "")' in scout and "_mechtrail.fire(_mechtrail.WHOLE_FIRST, target=" in scout


# ------------------------------------------------------------------------------------------------------------------------ the hold for merge

def _green(cid, head="abc1234def5678", **extra):
    row = {"_cid": cid, "task": "t-1", "project": "demo", "projects": ["demo"], "branch": "task/demo-" + cid[:4], "created": "2026-11-20T10:00:00Z",
           "check_cmd": "npx vitest run a.test.ts", "check_green": True, "check_head": head, "check_expect": "green"}
    row.update(extra)
    return row


def test_the_rig_green_newest_room_held_for_merge_is_traced_once_per_head(autodispatch, monkeypatch):
    import rigcore.common.parked as parked
    import rigcore.dispatcher.eligibility as EL
    calls = _fired(monkeypatch, EL._mechtrail)
    rows = [_green(CID)]
    monkeypatch.setattr(EL._taskstate, "run_read", lambda what: rows)
    EL.note_ready_held("demo", "t-1", parked.READY)
    assert [(c[0], c[1], c[3]) for c in calls] == [("ready_held", CID, {"once": "abc1234def5678"})] and "task/demo-0123" in calls[0][2]
    del calls[:]
    EL.note_ready_held("demo", "t-1", "held")
    assert calls == [], "another kind of hold is not this mechanism"
    rows[:] = [_green(CID, merge_ok=True, review_verdict="ok")]
    assert parked.waits_for_merge(rows[0]), "the fixture is the approved case: held by review, not by the rig's own green"
    EL.note_ready_held("demo", "t-1", parked.READY)
    assert calls == [], "a branch the merge gate approved waits for the owner's merge as before: not the loop guard"
    monkeypatch.setitem(EL._taskstate._DRY, "on", True)
    rows[:] = [_green(CID)]
    EL.note_ready_held("demo", "t-1", parked.READY)
    assert calls == [], "a dry run writes nothing"


def test_the_judge_traces_the_hold_it_refuses_on(autodispatch):
    import rigcore.dispatcher.eligibility as EL
    source = inspect.getsource(EL.judge_task)
    assert source.index("fix_shadow(state, project, task, kind, owner)") < source.index("note_ready_held(project, task, kind)") < source.index('return False, owner, "other"')


# ------------------------------------------------------------------------------------------------------------------------ the front matter commit, the park

def test_the_rigs_commit_of_a_front_matter_edit_is_written_on_the_room(tmp_path, monkeypatch):
    from test_task_file_front_matter_edit_does_not_block_the_merge import FRONT_ONLY, REL, TASK, _with_task_file
    from test_git_finish_branch_safe_merge import _write
    cid = "fm-trail"
    scratch, module, dirt, root = _with_task_file(tmp_path, cid)
    import rigcore.mechtrail as M                                      # after the load: it purges and re-imports rigcore
    lines = []
    monkeypatch.setattr(dirt._mech, "SINK", lambda what, target, result: lines.append((what, target, result)))
    _write(root / "docs" / "TASKS" / (TASK + ".md"), FRONT_ONLY)
    assert dirt.commit_task_file_edit(scratch["project"], str(root).replace("\\", "/"), cid, REL) is True
    stamp = module.recall_goal(cid)[M.mech_field(M.FRONT_MATTER_COMMIT)]
    assert stamp["n"] == 1 and REL in stamp["detail"] and "master" in stamp["detail"]
    assert [(w, t) for w, t, _r in lines] == [("mech front_matter_commit", cid[:8])] and REL in lines[0][2]


def test_a_front_matter_commit_that_git_refused_leaves_no_trail(tmp_path, monkeypatch):
    from test_task_file_front_matter_edit_does_not_block_the_merge import FRONT_ONLY, REL, TASK, _with_task_file
    from test_git_finish_branch_safe_merge import _write
    cid = "fm-trail-none"
    scratch, _module, dirt, root = _with_task_file(tmp_path, cid)
    calls = _fired(monkeypatch, dirt._mech)
    _write(root / "docs" / "TASKS" / (TASK + ".md"), FRONT_ONLY)
    monkeypatch.setattr(dirt._canvas, "oh_post", lambda *a, **k: (_ for _ in ()).throw(OSError("the canvas does not answer")))
    assert dirt.commit_task_file_edit(scratch["project"], str(root).replace("\\", "/"), cid, REL) is False
    assert calls == []


def test_a_stage_that_parks_under_the_one_cut_bound_leaves_a_trail_and_a_stage_that_is_cut_does_not(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.lanes as L
    monkeypatch.setattr(L._parked, "final_on", lambda: False)
    calls = _fired(monkeypatch, L._mech)
    for task, status, parked_by_bound in (("t-1-s2-the-step", "park", True), ("t-1", "split", False)):
        rows = [dict(r, task=task, project="libs/x", projects=["libs/x"], branch="task/b")
                for r in (room("a", "2026-10-01T00:00:00Z", [KEY]), room("b", "2026-10-02T00:00:00Z", [KEY2], lane="strong"))]
        monkeypatch.setattr(L._config, "CANVAS_PROJECT_ROOT", repo(tmp_path / task, WHOLE, task=task))
        store = {"row": dict(rows[1], ladder_state={"rung": status, "lane": "", "why": "every rung rejected this stage", "rejections": 3, "at": 1.0})}
        folder = tmp_path / ("snap-" + task)
        folder.mkdir()
        monkeypatch.setattr(L._config, "SNAP_DIR", str(folder))
        monkeypatch.setattr(L._records, "recall_goal", lambda cid, store=store: json.loads(json.dumps(store["row"])))
        monkeypatch.setattr(L._records, "save_goal", lambda cid, r, store=store: store.__setitem__("row", r))
        monkeypatch.setattr(L._notify, "card_note", lambda cid, text: None)
        monkeypatch.setattr(L._parked, "load_rows", lambda f, rows=rows: rows)
        del calls[:]
        assert L.end_ladder("cid", dict(store["row"]), status) is True
        assert [c[0] for c in calls] == (["cut_depth_park"] if parked_by_bound else []), task
        if parked_by_bound:
            assert calls[0][1] == "cid" and "cut depth 1, max 1" in calls[0][2]


# ------------------------------------------------------------------------------------------------------------------------ the two that keep their own stamp

def test_the_stuck_switch_adds_its_line_and_keeps_its_own_stamp(world, monkeypatch):      # noqa: F811
    H, store, notes, said, switched, lane, state, settings = world
    calls = _fired(monkeypatch, H._mech)
    _room(store, "r1")
    assert H.end_over_no_change("r1", store["r1"], 101) == H.SWITCHED
    assert store["r1"][H.SWITCH_KEY]["to"] == "strong", "the record's own stamp stays the measurement"
    assert [(c[0], c[1], c[3]) for c in calls] == [("stuck_switch", "r1", {"stamp_record": False})] and "code -> strong" in calls[0][2]


def test_a_done_kept_on_the_rigs_own_check_adds_its_line_and_keeps_its_own_stamp(monkeypatch):
    import rigcore.common.i18n as i18n
    import rigcore.review.claim as claim
    store = _row(branch="task/x-1")
    calls = _fired(monkeypatch, claim._mech)
    monkeypatch.setattr(claim._records, "recall_goal", lambda cid: dict(store))
    monkeypatch.setattr(claim._records, "save_goal", lambda cid, row: store.update(row))
    monkeypatch.setattr(claim._git, "row_head", lambda cid, row: HEAD)
    monkeypatch.setattr(claim._check, "declared_check", lambda cid, row=None: CHECK)
    monkeypatch.setattr(claim._check, "measure_in_background", lambda cid, head: "pending")
    assert claim.reject_done_over_bad_run("2953e9b4") == ""
    assert store["outcome_quote_deferred"].startswith(i18n.t("review.reviewer.quote_deferred", problem=NOT_FOUND)[:30])
    assert [(c[0], c[1], c[3]) for c in calls] == [("evidence_done", "2953e9b4", {"stamp_record": False})]


def test_the_trail_never_changes_the_mechanism_it_follows(tmp_path, monkeypatch):
    """A panel that does not answer, a stamp that cannot be written, a name the module does not know: the mechanism's own answer is the same."""
    import rigcore.mechtrail as M
    conftest.load_bridge(tmp_path)
    monkeypatch.setattr(M, "SINK", lambda *a: (_ for _ in ()).throw(RuntimeError("panel down")))
    monkeypatch.setattr(M._records, "update_goal", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk full")))
    assert M.stamp(CID, M.SAME_END, "x") is None
    assert M.fire(M.SAME_END, CID, "x") is True


# ------------------------------------------------------------------------------------------------------------------------ the report

REPORT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-mech-report")
NOW = 1_795_176_000.0                                                  # 2026-11-20T12:00:00Z


def _report_module():
    loader = importlib.machinery.SourceFileLoader("rig_mech_report", REPORT)
    spec = importlib.util.spec_from_loader("rig_mech_report", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _world(tmp_path):
    goals, projects, state = tmp_path / "goals", tmp_path / "projects", tmp_path / "state"
    for folder in (goals, state / "plans", projects / "demo" / "docs" / "TASKS" / "done"):
        folder.mkdir(parents=True)
    merged = {"merged": True, "merge_records": [{"at": "2026-11-20T09:00:00Z"}]}

    def put(cid, task, created, name=None, **extra):
        row = {"task": task, "projects": ["demo"], "created": created, "branch": "task/" + task}
        row.update(extra)
        (goals / (cid + (".goal.json" if not name else name))).write_text(json.dumps(row), encoding="utf-8")
    put("a" * 32, "t-1", "2026-11-18T10:00:00Z", paid_consent={"asked_at": 5.0, "answer": "yes"}, **merged)
    put("b" * 32, "t-2", "2026-11-19T10:00:00Z", mech_same_end={"at": "2026-11-19T10:00:05Z", "detail": "strong", "n": 2}, **merged)
    put("c" * 32, "t-3", "2026-11-19T11:00:00Z", mech_ready_held={"at": "2026-11-19T11:30:00Z", "detail": "held", "n": 1})
    put("d" * 32, "t-4", "2026-11-19T12:00:00Z", stuck_switch={"at": 1.0, "kind": "no_change"}, outcome_quote_deferred="kept", **merged)
    put("e" * 32, "t-5", "2026-11-19T13:01:00Z", **merged)
    put("f" * 32, "t-6-s2-x", "2026-11-19T14:00:00Z", task_parked="ladder", paid_consent={"asked_at": 5.0, "answer": "none", "why": "unsent: no transport"})
    put("1" * 32, "t-7", "2026-11-19T15:00:00Z", name=".goal.json.gone", mech_front_matter_commit={"at": "2026-11-19T15:10:00Z", "detail": "x", "n": 1}, **merged)
    put("2" * 32, "t-8", "2026-11-19T16:00:00Z", review_of="a" * 32)
    put("3" * 32, "t-0", "2026-09-01T00:00:00Z", paid_consent={"asked_at": 5.0, "answer": "no"})
    (state / "actions.log").write_text("\n".join([
        "2026-11-19 13:00:00 mech whole_first demo/t-5 -> whole first: five named source files",
        "2026-11-19 13:00:01 mech whole_first demo/t-9 -> whole first: nothing opened on it",
        "2026-11-19 11:00:00 mech same_end %s -> strong: two rooms ended on one head" % ("b" * 8),
        "2026-11-19 10:00:00 loop guard: identical red twice - one rung up demo/t-2 -> two rooms",
        "2026-11-17 10:00:00 mech same_end %s -> too old for the window" % ("b" * 8),
        "2026-11-19 12:00:00 room lane aaaaaaaa -> not a mechanism line"]) + "\n", encoding="utf-8")
    (state / "plans" / "t-10.plan.json").write_text(json.dumps({"task": "t-10", "project": "demo", "status": "whole_first", "at": 1_795_100_000.0}), encoding="utf-8")
    put("4" * 32, "t-10", "2026-11-19T17:00:00Z")
    (projects / "demo" / "docs" / "TASKS" / "done" / "t-2.md").write_text("done", encoding="utf-8")
    return goals, projects, state


def test_the_report_counts_each_mechanisms_firings_and_what_became_of_its_rooms(tmp_path):
    R = _report_module()
    goals, projects, state = _world(tmp_path)
    got = R.report(str(goals), str(projects), str(state), 8, NOW, date="2026-11-19")
    before, after = got["periods"]["before"], got["periods"]["after"]
    assert before["all_rooms"] == {"rooms": 1, "merged": 1, "merged_share": 1.0, "done": 0}
    assert before["mechanisms"]["paid_consent_raised"]["rooms"] == 1 and before["mechanisms"]["paid_consent_yes"]["rooms"] == 1
    assert after["all_rooms"]["rooms"] == 7 and after["all_rooms"]["merged"] == 4 and after["all_rooms"]["done"] == 1, "a reviewer's record is no room; t-0 is outside the window"
    m = after["mechanisms"]
    assert (m["same_end"]["fired"], m["same_end"]["rooms"], m["same_end"]["merged"], m["same_end"]["done"], m["same_end"]["stamped"]) == (2, 1, 1, 1, 1), \
        "the stamp's n=2 counts once the log line of the same room is recognised; the old loop-guard line joins the task's room already counted"
    assert (m["ready_held"]["rooms"], m["ready_held"]["merged"], m["ready_held"]["merged_share"]) == (1, 0, 0.0)
    assert (m["stuck_switch"]["rooms"], m["stuck_switch"]["merged"], m["stuck_switch"]["old"]) == (1, 1, 1)
    assert m["evidence_done"]["rooms"] == 1 and m["front_matter_commit"]["rooms"] == 1 and m["front_matter_commit"]["stamped"] == 1
    assert (m["paid_consent_unsent"]["rooms"], m["paid_consent_timeout"]["rooms"], m["cut_depth_park"]["rooms"]) == (1, 0, 1)
    assert (m["whole_first"]["rooms"], m["whole_first"]["unmatched"], m["whole_first"]["merged"]) == (2, 1, 1), \
        "t-5 by its logged decision, t-10 by its old plan record; t-9 opened no room (a line that names no room)"
    assert m["paid_consent_raised"]["rooms"] == 1 and m["paid_consent_yes"]["rooms"] == 0, "the unsent card was asked and not answered"


def test_the_report_with_no_date_is_one_period_and_a_silent_mechanism_shows_zero(tmp_path):
    R = _report_module()
    goals, projects, state = _world(tmp_path)
    got = R.report(str(goals), str(projects), str(state), 8, NOW)
    assert list(got["periods"]) == ["all"] and got["periods"]["all"]["all_rooms"]["rooms"] == 8
    assert got["periods"]["all"]["mechanisms"]["paid_consent_no"]["fired"] == 0
    assert R.report(str(goals), str(projects), str(tmp_path / "nowhere"), 2, NOW)["periods"]["all"]["mechanisms"]["same_end"]["fired"] == 2, "no actions log: the record's own count (n=2) stands"


def test_the_report_text_and_json_carry_the_same_numbers(tmp_path, capsys):
    R = _report_module()
    goals, projects, state = _world(tmp_path)
    args = ["--days", "8", "--date", "2026-11-19", "--goals", str(goals), "--projects", str(projects), "--state", str(state), "--now", str(NOW)]
    assert R.main(args) == 0
    out = capsys.readouterr().out
    assert "== before: 1 rooms" in out and "== after: 7 rooms" in out and "same_end" in out and "whole_first" in out
    assert R.main(args + ["--json"]) == 0
    assert json.loads(capsys.readouterr().out)["periods"]["after"]["mechanisms"]["whole_first"]["rooms"] == 2
    assert [name for name in R.MECHS] == list(__import__("rigcore.mechtrail", fromlist=["NAMES"]).NAMES), "the report counts exactly the names the trail writes"


def test_the_report_is_installed_on_ct_109_by_the_ship():
    import re
    ship = open(os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"), encoding="utf-8").read()
    row = ship[ship.index('"109": """ai baked-files'):ship.index('"104": """envfile.py rig-failed-units')]
    assert re.search(r"\brig-mech-report\b", row), "devtools-stacks/host-scripts/rig-mech-report -> CT 109"
    assert '("host-scripts", "109", "rig-mech-report"): "/usr/bin"' in ship, "in a directory of `pct exec`'s PATH, so `remote.py run pve/ct:109 \"rig-mech-report ...\"` finds it"
    first = open(REPORT, encoding="utf-8").readline()
    assert first.startswith("#!") and "python3" in first and " -I" in first
