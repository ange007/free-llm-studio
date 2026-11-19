"""rig-bridge-2026-10-31-a-room-that-stops-without-finish-is-resumed-and-its-tree-committed.

fb221094 (components/vue-edit-form-inputs, efi-dx-no-served-playground) did the whole task - KitchenSink.vue, main.ts, index.html,
vite.config.ts, the spec, package.json, README - and it sat UNCOMMITTED in its tree for 3 days (the canvas said `stuck`) while the task parked
"attempts: 6 rooms". 4b895b9d ended on an agent message with a plan and no tool call (after three malformed calls) and was parked "empty on the
top rung"; 2020406d and ebb293cb went idle after the brief with one call.

(1) a room the rig declares stuck, gave up on or ended has its tree committed by `git.git_commit_task` BEFORE its record is marked;
(2) a room whose turn ended on an agent message without finish, or idle with <= 2 calls, is resumed ONCE with the finished-turn nudge on the
next link of its lane; (3) until then the `empty` park and the attempts cap skip it (`cause.classify_end` reads it `deferred`)."""
import os
import re
import subprocess
import time

import conftest
import rigcore.common.cause as cause

GOAL_WATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py")
OLD = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 3600)) + ".000Z"


def _git(cwd, *args):
    out = subprocess.run(("git", "-c", "user.name=t", "-c", "user.email=t@e", "-c", "core.hooksPath=/dev/null") + args, cwd=str(cwd),
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def _repo(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    _git(root, "init", "-q", "-b", "task/x")
    (root / "README.md").write_text("base\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return root


def _rigcore(root, monkeypatch, record):
    """rigcore's git and handover with the canvas shell running real commands in `root` (as the canvas runs them in a room's tree)."""
    conftest._purge_rigcore()
    monkeypatch.syspath_prepend(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core"))
    from rigcore import git as g
    from rigcore import handover as h

    def oh_post(path, body):
        out = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True, text=True, timeout=60)
        return {"stdout": out.stdout}
    monkeypatch.setattr(g._canvas, "oh_post", oh_post)
    monkeypatch.setattr(g._records, "task_root", lambda cid, project: str(root))
    monkeypatch.setattr(g._records, "recall_goal", lambda cid: dict(record))
    return g, h


# ------------------------------------------------------------------------------------------ (1) committed before the mark

def test_the_rigs_one_commit_path_commits_a_stopped_rooms_tree(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    record = {"branch": "task/x", "projects": ["p"]}
    g, _h = _rigcore(root, monkeypatch, record)
    (root / "KitchenSink.vue").write_text("<template/>\n", encoding="utf-8")
    heads = g.commit_before_mark("fb221094", record, "the canvas says stuck")
    assert heads and _git(root, "status", "--porcelain") == "", "the work is on the branch"
    assert "work before the mark: the canvas says stuck" in _git(root, "log", "-1", "--format=%B")
    assert g.commit_before_mark("fb221094", dict(record, review_of="x"), "") == [], "a reviewer's tree is never committed"
    assert g.commit_before_mark("fb221094", {"branch": "main", "projects": ["p"]}, "") == [], "only a task branch"


def test_a_parked_tasks_room_is_committed_before_its_record_is_marked(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    record = {"branch": "task/x", "projects": ["p"], "task": "efi-dx-no-served-playground"}
    g, h = _rigcore(root, monkeypatch, record)
    (root / "main.ts").write_text("export {}\n", encoding="utf-8")
    seen = []
    monkeypatch.setattr(h, "_stop_and_pause", lambda cid, **kw: seen.append("stop"))
    monkeypatch.setattr(h, "_stopped", lambda cid, tries=3: True)
    monkeypatch.setattr(h._records, "save_goal", lambda cid, row: seen.append(("mark", row.get("task_parked"), _git(root, "status", "--porcelain"))))
    monkeypatch.setattr(h._git, "release_claims", lambda cid: [])
    monkeypatch.setattr(h._parked, "park", lambda *a, **k: seen.append("park"))
    monkeypatch.setattr(h._notify, "card_note", lambda cid, text: None)
    monkeypatch.setattr(h._notify, "room_notice", lambda *a, **k: None)
    h._park_task("fb221094", dict(record), ["p"], "task/x", "attempts", "6 rooms")
    assert seen[0] == "stop" and seen[1] == ("mark", "attempts", ""), seen
    assert "main.ts" in _git(root, "show", "--stat", "--format=", "HEAD"), "the room's work is the branch's last commit"


def test_every_mark_of_an_ended_room_is_preceded_by_the_commit():
    """The other marks call the same helper before they write: the stall guard's give-up and the ladder's end (`_end_burned`)."""
    stall = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "supervise", "stall.py"), encoding="utf-8").read()
    assert re.search(r"commit_before_mark\(cid, why=\"the stall guard gave up\"\)[^\n]*\n\s*_mark_stall_gave_up\(cid, time.time\(\)\)", stall)
    handover = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "handover.py"), encoding="utf-8").read()
    burned = handover.split("def _end_burned", 1)[1].split("\ndef ", 1)[0]
    assert burned.index("commit_before_mark") < burned.index("row = _records.update_goal(cid, mark)")


# ------------------------------------------------------------------------------------------ (2) resumed once

def _events(*kinds, ago=600):
    """Newest first, as `stop_kind` reads them: each `(kind, source[, tool])`."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - ago)) + ".000Z"
    return [dict({"kind": k, "source": s, "timestamp": stamp}, **({"tool_name": rest[0]} if rest else {})) for k, s, *rest in kinds]


def test_an_agent_message_with_no_tool_call_and_no_finish_is_a_stop_without_finish():
    from rigcore.supervise import nofinish
    after_errors = _events(("MessageEvent", "agent"), ("AgentErrorEvent", "agent"), ("AgentErrorEvent", "agent"), ("ActionEvent", "agent", "terminal"))
    assert nofinish.stop_kind(after_errors, "finished") == nofinish.MESSAGE, "4b895b9d"
    assert nofinish.stop_kind(_events(("ActionEvent", "agent", "finish"), ("MessageEvent", "agent")), "finished") == ""
    assert nofinish.stop_kind(_events(("ActionEvent", "agent", "submit_task_outcome_v2")), "finished") == ""
    assert nofinish.stop_kind(after_errors, "running") == "", "a room at work is not stopped"
    assert nofinish.stop_kind(_events(("MessageEvent", "agent"), ago=30), "finished") == "", "a fresh stop is left to the turn nudges first"
    assert nofinish.stop_kind(_events(("MessageEvent", "agent"), ago=cause.LOOK_GRACE_S + 60), "finished") == "", \
        "an old stop is the audit's as it is: shipping this never wakes the fleet's old rooms"


def test_idle_after_the_brief_with_two_calls_or_fewer_is_a_stop_without_finish():
    from rigcore.supervise import nofinish
    brief = _events(("ObservationEvent", "environment"), ("ActionEvent", "agent", "terminal"), ("MessageEvent", "user"))
    assert nofinish.stop_kind(brief, "idle") == nofinish.IDLE_BRIEF, "2020406d, ebb293cb: one call"
    three = _events(("ObservationEvent", "environment"), ("ActionEvent", "agent"), ("ActionEvent", "agent"), ("ActionEvent", "agent"))
    assert nofinish.stop_kind(three, "idle") == ""


def test_who_is_resumed_once(monkeypatch):
    from rigcore.supervise import nofinish
    row = {"branch": "task/x", "task": "t"}
    assert nofinish.eligible(row)
    for extra in ({"review_of": "x"}, {"merged": True}, {"handed_over": "y"}, {"task_parked": "attempts"}, {"ceiling_cut": True},
                  {"operator_stopped": True}, {"merge_ok": True}, {nofinish.KEY: {"resumed": True}}, {"left_work_state": "clean"}):
        assert not nofinish.eligible(dict(row, **extra)), extra
    assert nofinish.next_link("strong", ["strong", "strong-fb1", "strong-fb2"]) == "strong-fb1"
    assert nofinish.next_link("strong-fb2", ["strong", "strong-fb1", "strong-fb2"]) == "strong-fb2"
    assert nofinish.next_link("code", ["code"]) == "code"


def _resume_world(monkeypatch, may=(True, "")):
    from rigcore.supervise import nofinish
    store, sent, switched = {"r1": {"branch": "task/x"}}, [], []

    def update(cid, fn, light=False):
        store[cid] = fn(dict(store.get(cid) or {})) or store[cid]
        return store[cid]
    monkeypatch.setattr(nofinish._records, "update_goal", update)
    monkeypatch.setattr(nofinish._admission, "may_resume", lambda cid, **kw: may)
    monkeypatch.setattr(nofinish._lanes, "lane_now", lambda cid, fallback="": "strong")
    monkeypatch.setattr(nofinish._lanes, "tier_chain", lambda alias: ["strong", "strong-fb1"])
    monkeypatch.setattr(nofinish._lanes, "switch_and_verify", lambda cid, name, **kw: switched.append(name) or True)
    monkeypatch.setattr(nofinish._canvas, "send_message", lambda cid, text: sent.append(text))
    return nofinish, store, sent, switched


def test_the_one_resume_goes_to_the_next_link_with_the_finished_turn_nudge(monkeypatch):
    nofinish, store, sent, switched = _resume_world(monkeypatch)
    said = nofinish.resume_once("r1", store["r1"], nofinish.MESSAGE)
    assert "resumed once on strong-fb1" in said and switched == ["strong-fb1"]
    assert len(sent) == 1 and "without finishing" in sent[0] and "called no tool" in sent[0]
    mark = store["r1"][nofinish.KEY]
    assert mark["resumed"] is True and mark["kind"] == nofinish.MESSAGE and mark["lane_from"] == "strong" and mark["lane_to"] == "strong-fb1"
    assert not nofinish.eligible(store["r1"]), "once: the next stop is judged like any other"


def test_a_full_rig_holds_the_resume_and_it_is_asked_again(monkeypatch):
    nofinish, store, sent, switched = _resume_world(monkeypatch, may=(False, "full"))
    assert "waits for a lane" in nofinish.resume_once("r1", store["r1"], nofinish.IDLE_BRIEF)
    assert sent == [] and switched == [] and store["r1"][nofinish.KEY]["resumed"] is False
    assert nofinish.eligible(store["r1"])


# ------------------------------------------------------------------------------------------ (3) not counted before its resume

def test_the_audit_does_not_judge_a_room_that_waits_for_its_one_resume():
    now = time.time()
    facts = {"now": now, "ended_at": now - 600, "pending": False, "branch_exists": True, "start_head": "abc", "commits": []}
    clean = {"left_work_state": "clean", "left_work_at": now}
    assert cause.classify_end({}, clean, facts)["kind"] == cause.EMPTY, "the ordinary empty room"
    waiting = dict(clean, nofinish={"kind": "message", "at": now - 60, "resumed": False})
    verdict = cause.classify_end({}, waiting, facts)
    assert verdict["kind"] == cause.DEFERRED, "neither the empty park nor the attempts cap counts it yet"
    assert cause.decide_end(verdict["kind"], cause.NO_GATE, {"empties": 9, "version_rooms": 99})["action"] == cause.WAIT_LOOK
    resumed = dict(clean, nofinish={"kind": "message", "at": now - 60, "resumed": True})
    assert cause.classify_end({}, resumed, facts)["kind"] == cause.EMPTY, "after its one resume it counts"
    stale = dict(clean, nofinish={"kind": "message", "at": now - cause.LOOK_GRACE_S - 1, "resumed": False})
    assert cause.classify_end({}, stale, facts)["kind"] == cause.EMPTY, "a resume that never came does not hold it forever"


# ------------------------------------------------------------------------------------------ goal-watch: resume before the look; stuck rooms committed

def _run_pass(module):
    src = open(GOAL_WATCH, encoding="utf-8").read()
    src = re.sub(r"loader = .*?loader\.exec_module\(b\)\n", "", src, flags=re.S)
    ns = {"b": module, "__name__": "goal_watch_under_test"}
    exec(compile(src, GOAL_WATCH, "exec"), ns)
    if ns.get("_lock") is not None:
        ns["_lock"].close()
    return ns


def _room(bridge, cid, status, events, looked=()):
    m = bridge.module
    m.save_goal(cid, {"objective": "do the thing", "projects": ["kontrl"], "branch": "task/x", "title": "x"})
    bridge.router.routes["oh_get:/conversations/%s" % cid] = {"execution_status": status, "updated_at": OLD}
    bridge.router.routes["oh_get:/conversations/%s/events/search" % cid] = {"items": events}
    m.tree_dirty = lambda c, projects: {"kontrl": 3}
    m.branch_head = lambda c, project: "base"
    m.branch_is_empty = lambda c, projects=None, branch=None, **k: True
    m.say_conv = lambda *a, **k: None
    m.task_home = lambda c, row=None: ""
    looked_list = list(looked)
    m.git_commit_task = lambda projects, title, cid=None, extra=None: looked_list.append(cid) or [("kontrl", "abc1234", None)]
    return m, looked_list


def test_goal_watch_resumes_a_turn_that_ended_without_finish_before_it_looks_at_the_tree(bridge, monkeypatch):
    import rigcore.supervise.nofinish as nofinish
    resumed = []
    monkeypatch.setattr(nofinish, "resume_once", lambda cid, row, kind, now=None: resumed.append((cid, kind)) or "resumed once on code-fb1")
    m, looked = _room(bridge, "nf-1", "finished", _events(("MessageEvent", "agent"), ("ActionEvent", "agent"))[::-1])
    _run_pass(m)
    assert resumed == [("nf-1", nofinish.MESSAGE)]
    assert looked == [] and "left_work_state" not in (m.recall_goal("nf-1") or {}), "no look, so the audit cannot call it empty yet"


def test_goal_watch_commits_a_stuck_rooms_tree(bridge):
    m, looked = _room(bridge, "fb221094", "stuck", [])
    _run_pass(m)
    assert looked and looked[0] == "fb221094", "fb221094's work goes onto its branch"
    assert (m.recall_goal("fb221094") or {}).get("left_work_state") == "committed"


def test_the_next_link_is_not_taken_when_the_run_budget_holds_a_paid_rung(monkeypatch):
    """4c: the next link of the chain may be a paid rung - `lanes.paid_switch_hold` decides first; the room resumes where it is."""
    nofinish, store, sent, switched = _resume_world(monkeypatch)
    asked = []
    monkeypatch.setattr(nofinish._lanes, "paid_switch_hold", lambda cid, name, rows=None: asked.append(name) or "run budget of $3.00 reached")
    said = nofinish.resume_once("r1", store["r1"], nofinish.MESSAGE)
    assert asked == ["strong-fb1"] and switched == []
    assert "resumed once on strong" in said and "strong-fb1" not in said
    assert len(sent) == 1 and store["r1"][nofinish.KEY]["lane_to"] == "strong"


def test_a_free_next_link_is_still_taken(monkeypatch):
    nofinish, store, sent, switched = _resume_world(monkeypatch)
    monkeypatch.setattr(nofinish._lanes, "paid_switch_hold", lambda cid, name, rows=None: "")
    assert "resumed once on strong-fb1" in nofinish.resume_once("r1", store["r1"], nofinish.MESSAGE)
    assert switched == ["strong-fb1"]
