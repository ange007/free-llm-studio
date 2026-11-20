"""The owner's fix lands where the card says, a room the rig ended frees its place, a room can stop tracking a file (owner report 2026-10-27:
"I sent tasks to work from the 'needs me' page several times, but some keep coming back").

A. One current attempt per task (`taskrows.pick_recommended_attempt`, `admission.not_current_attempt`): an attempt a newer one replaced is
   not the task's (b2ed8f46, approved and red, stayed recommended over 859ef521 cut from its head and its heir 8a21936a). The owner's fix
   (`decide.card_fix`) acts on the card's room or refuses with the reason, and "done" only when the same gate the mailbox pass asks lets
   the room resume; a fix note for a room that is not the current attempt is moved aside, not held for ever. The bridge reads a task file
   it has no tree for through the canvas shell (`hooks.task_file_read`): its "no file" made every stage ladder end a `stage_not_cut` park.
B. A room the rig ended on purpose holds nothing once that ending is finished (`places.ended_by_rig`), and an ending whose stop came late is
   finished on the room's next poll (`handover.finish_end`): 689747e6 held a pie-js place and its claims after the action budget cut it.
C. The rig's commit takes a tracked file the branch's .gitignore newly ignores out of the index (`git.untrack_newly_ignored_cmd`), and the
   hook tells a room that asks `git rm --cached` how (0e114731, pie-js-untrack-example-bundles).
"""
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import subprocess
import sys

import conftest  # noqa: F401 - puts rigcore on the path
import pytest

import rigcore.common.hooks as hooks
import rigcore.common.parked as parked
import rigcore.common.places as places


@pytest.fixture(autouse=True)
def _two_cuts():
    """These tests hold the re-split of a stage: the depth bound of two cuts (`lifecycle.cut_depth_max` = 2). The default is one cut since 2026-11-20
    (tests/test_split_rules_2026_11_20.py)."""
    conftest.pin_setting("lifecycle.cut_depth_max", 2)

@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    """Every test reads this checkout's rigcore: a host script another test loaded can put the INSTALLED release first on the
    path, and a later `import rigcore.X` would then take that older copy (no `not_current_attempt`, no `started_of`)."""
    global hooks, parked, places
    conftest._purge_rigcore()
    import rigcore.common.hooks as hooks
    import rigcore.common.parked as parked
    import rigcore.common.places as places
    yield


ROOT = conftest.REPO_ROOT
B2ED ="b2ed8f46-6bb8-4405-99d6-c70501977f62"
H859 = "859ef521-ce0c-463b-8ce0-33e567e796fe"
H8A2 = "8a21936a-26f6-4107-aa59-86e50db1c296"
TASK = "efi-a11y-combobox-label-and-focus-s2-combobox-trigger-aria"
PROJECT = "components/vue-edit-form-inputs"


def _taskrows():
    import rigcore.common.attemptrank as taskrows      # the one ranking (moved out of panel.taskrows, 2026-10-27)
    return taskrows


# ----------------------------------------------------------------------------------------------------------- A: the current attempt

def _card(cid, started, **extra):
    return dict({"cid": cid, "execution_status": "finished", "review_verdict": "", "updated": 5, "started": started}, **extra)


def test_an_older_approved_but_red_attempt_is_not_the_current_one_once_a_newer_one_began():
    rows = _taskrows()
    old = _card(B2ED, rows.started_of({"created": "2026-10-24T23:29:15.916274Z"}), reviewed=True, review_ok=True, review_verdict="ok",
                test_green=False, updated=9, active=rows.started_of({"created": "2026-10-25T02:48:08Z"}))   # its goal file was rewritten last
    heir = _card(H8A2, rows.started_of({"created": "2026-10-26T00:27:44.941647Z"}), review_verdict="changes", test_green=False, updated=4,
                 active=rows.started_of({"created": "2026-10-26T12:38:49Z"}))
    assert rows.pick_recommended_attempt([old, heir]) is heir
    assert rows.replaced_by_newer(old, [old, heir]) and not rows.replaced_by_newer(heir, [old, heir])


def test_an_older_attempt_that_worked_again_after_the_newer_one_began_is_not_replaced():
    rows = _taskrows()
    at = lambda stamp: rows.started_of({"created": "2026-10-26T%sZ" % stamp})    # noqa: E731
    first = _card("0e114731", at("10:56:22"), active=at("18:26:26"), review_verdict="changes", test_green=None)    # blocked, then a fix round
    second = _card("26a4895e", at("11:45:01"), active=at("12:07:10"), test_green=None)                            # partial, ended at 12:07
    assert not rows.replaced_by_newer(first, [first, second]) and not rows.replaced_by_newer(second, [first, second])
    assert rows.pick_recommended_attempt([second, first]) is first


def test_an_older_green_or_mergeable_attempt_still_beats_a_newer_red_one():
    rows = _taskrows()
    green = _card("96a5463c", 100.0, test_green=True)
    red = _card("a4f8069b", 200.0, test_green=False)
    assert rows.pick_recommended_attempt([red, green]) is green
    mergeable = _card("bbb2fe7b", 100.0, merge_ok=True)
    assert rows.pick_recommended_attempt([red, mergeable]) is mergeable


def test_a_dead_newer_attempt_replaces_nothing_and_an_unknown_start_changes_nothing():
    rows = _taskrows()
    reviewed = _card("60c7b25c", 100.0, review_verdict="changes")
    dead = _card("4eafa5e6", 200.0, execution_status="error")
    assert rows.pick_recommended_attempt([dead, reviewed]) is reviewed
    a, b = _card("a", 0, review_verdict="changes", updated=1), _card("b", 0, execution_status="running", updated=9)
    assert rows.pick_recommended_attempt([b, a]) is a                # no start known: the old ranking, as before


def test_started_of_reads_the_records_created_and_nothing_else():
    rows = _taskrows()
    assert rows.started_of({"created": "2026-10-26T00:27:44.941647Z"}) > rows.started_of({"created": "2026-10-24T23:29:15Z"}) > 0
    assert rows.started_of({"created": 1793000000}) == 1793000000.0
    assert rows.started_of({}) == 0 and rows.started_of({"created": "garbage"}) == 0


def test_the_sweep_the_door_and_the_mailbox_ask_one_predicate():
    import rigcore.admission as admission
    rec = {TASK: H8A2}
    assert admission.not_current_attempt(H859, TASK, rec).startswith("not the recommended attempt")
    assert admission.not_current_attempt(H8A2, TASK, rec) == ""
    assert admission.not_current_attempt(H859, TASK, {}) == ""      # nothing known disqualifies nothing
    assert admission.fix_round_startable({"cid": H859, "task": TASK, "projects": []}, rec)[1] == admission.not_current_attempt(H859, TASK, rec)
    for path in ("rigcore/decide.py",):
        text = conftest.read_source(os.path.join(ROOT, "devtools-stacks", "rig-core", path))
        assert text.count("_admission.not_current_attempt(") >= 2, "the door and the mailbox pass ask the one predicate"


@pytest.fixture()
def door(monkeypatch):
    from rigcore import decide
    calls = {"notes": [], "resume": []}
    monkeypatch.setattr(decide._sweeps, "recommended_attempt_cids_cached", lambda: {TASK: H8A2})
    monkeypatch.setattr(decide._sweeps, "recommended_attempt_cids_fresh", lambda: {})      # the panel does not answer: the cached reading stands
    monkeypatch.setattr(decide._admission, "task_done_refusal", lambda *a, **k: "")
    monkeypatch.setattr(decide._revfixround, "review_fix_note", lambda row: "fix these")
    monkeypatch.setattr(decide._room, "deliver_review", lambda cid, branch, text, owner=False: calls["notes"].append((cid, owner)) or True)
    monkeypatch.setattr(decide._admission, "parked_hold", lambda projects, task, continuing="": ("", ""))
    monkeypatch.setattr(decide._admission, "may_resume", lambda cid, grant=True, operator=False: calls["resume"].append((grant, operator)) or (True, ""))
    return decide, calls


def test_the_owner_fix_on_a_room_that_is_not_the_current_attempt_is_refused_and_says_which_is(door):
    decide, calls = door
    state, text = decide.card_fix(H859, {"task": TASK}, [PROJECT], "task/x-859ef521")
    assert state == "refused" and "8a21936a" in text and "859ef521" in text
    assert calls["notes"] == []                                       # nothing is posted that no pass would send


def test_the_owner_fix_says_done_only_when_the_pass_would_wake_the_room_now(door, monkeypatch):
    decide, calls = door
    state, _text = decide.card_fix(H8A2, {"task": TASK}, [PROJECT], "task/x-859ef521")
    assert state == "done" and calls["notes"] == [(H8A2, True)] and calls["resume"] == [(False, True)]
    monkeypatch.setattr(decide._admission, "may_resume", lambda cid, grant=True, operator=False: (False, "лейни зайняті: 4 з 4"))
    state, text = decide.card_fix(H8A2, {"task": TASK}, [PROJECT], "task/x-859ef521")
    assert state == "queued" and "лейни зайняті" in text


def test_the_owner_fix_on_a_parked_task_goes_with_his_authority_and_says_the_park_stays(door, monkeypatch):
    decide, _calls = door
    monkeypatch.setattr(decide._admission, "parked_hold", lambda projects, task, continuing="": ("ladder", "parked for the owner (ladder): x"))
    state, text = decide.card_fix(H8A2, {"task": TASK}, [PROJECT], "task/x-859ef521")
    assert state == "done" and "parked for the owner (ladder): x" in text


def test_the_owner_fix_with_no_branch_or_a_done_task_is_refused(door, monkeypatch):
    decide, calls = door
    assert decide.card_fix(H8A2, {"task": TASK}, [PROJECT], "")[0] == "refused"
    monkeypatch.setattr(decide._admission, "task_done_refusal", lambda *a, **k: "the base has it")
    assert decide.card_fix(H8A2, {"task": TASK}, [PROJECT], "task/x")[0] == "refused"
    assert calls["notes"] == []


def test_a_note_of_the_owner_keeps_his_authority_when_another_note_joins_it():
    import rigcore.common.mailbox as mailbox
    merged = mailbox._combine({"note": "a", "owner": True}, {"note": "b"})
    assert merged["owner"] is True and merged["note"] == "a\n\nb"
    assert "owner" not in mailbox._combine({"note": "a"}, {"note": "b"})


def test_the_mailbox_pass_resumes_with_the_owners_authority_and_retires_a_note_for_a_replaced_attempt():
    text = conftest.read_source(os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore", "decide.py"))
    assert "_admission.may_resume(cid, operator=bool(payload.get(\"owner\")))" in text
    assert "into=os.path.join(_config.REVIEW_DIR, \"failed\")" in text.split("def take_reviews", 1)[1].split("_tree.room_tree_ready", 1)[0]


# ------------------------------------------------------------------------------- A: the bridge reads a task file it has no tree for

STAGE_TEXT = "---\nid: %s\nfiles: src/a.ts\n---\n# s2\n" % TASK


def _reader(monkeypatch, answer):
    monkeypatch.setattr(hooks, "_task_file_reader", answer)


def test_a_host_with_no_tree_reads_the_task_file_through_its_reader(monkeypatch, tmp_path):
    missing = str(tmp_path / "no-tree-here")
    assert parked.cut_state(missing, PROJECT, TASK) == "no"            # no reader (a test, a host with its tree): as before
    _reader(monkeypatch, lambda project, task: (STAGE_TEXT, False))
    assert parked.cut_state(missing, PROJECT, TASK) == "yes"
    _reader(monkeypatch, lambda project, task: (STAGE_TEXT, True))
    assert parked.cut_state(missing, PROJECT, TASK) == "done"
    _reader(monkeypatch, lambda project, task: (None, False))
    assert parked.cut_state(missing, PROJECT, TASK) == "no"            # the file is not there: that IS "no file"

    def broken(project, task):
        raise RuntimeError("canvas down")
    _reader(monkeypatch, broken)
    assert parked.cut_state(missing, PROJECT, TASK) == "unknown"       # unread is neither "cut it" nor "it cannot be cut"


def test_a_stored_stage_not_cut_park_lifts_in_the_bridge_once_it_can_read_the_file(monkeypatch, tmp_path):
    key = "%s/%s" % (PROJECT, TASK)
    parks = {key: {"kind": "ladder", "why": "every rung rejected this stage; the splitter cannot cut", "cid": "8a21936a", "branch": "task/x", "at": 1.0}}
    root = str(tmp_path / "workspace")                                 # the bridge's /workspace: not on this host
    assert parked.owner_hold_detail([], parks, PROJECT, TASK, None, root, write=False)[0] == "ladder"
    _reader(monkeypatch, lambda project, task: (STAGE_TEXT, False))
    assert parked.owner_hold_detail([], parks, PROJECT, TASK, None, root, write=False) == ("", "")


def test_the_bridge_registers_the_reader_and_the_hook_never_registers_at_import():
    loop = conftest.read_source(os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore", "loop.py"))
    watch = conftest.read_source(os.path.join(ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py"))
    assert "_hooks.set_task_file_reader(_admission.task_file_remote)" in loop.split("def main", 1)[1]
    assert "_hooks.set_task_file_reader(_admission.task_file_remote)" in watch


# ------------------------------------------------------------------------- B: a room the rig ended holds nothing once the end is done

def _cut(told=True, rung="split"):
    return {"ceiling_cut": True, "ladder_state": {"rung": rung, "by": "actions", "told": told}, "task": "pie-js-collaboration-op-stream"}


def test_a_silent_room_whose_ending_finished_holds_nothing_and_one_whose_end_is_unfinished_still_holds():
    now = 1_000_000.0
    assert places.stale(_cut(told=True), now - 60, now=now)            # ended and told: its task goes on elsewhere
    assert not places.stale(_cut(told=False), now - 60, now=now)       # the stop came late: its work and claims are still in it
    assert not places.stale({"ceiling_cut": True, "ladder_state": {"rung": "strong"}}, now - 60, now=now)   # a cut with an heir to come
    row = places.room_row({"id": "689747e6", "execution_status": "paused", "tags": {"project": "components/pie-js", "task": "t"}},
                          stale=places.stale(_cut(), now - 60, now=now))
    assert row["holds"] is False
    assert places.admit([row], ["components/pie-js"], "other-task", {"components/pie-js": {"parallel_rooms": 1}}, None) is None


def test_an_ending_whose_stop_came_late_is_finished_on_the_rooms_next_poll(monkeypatch):
    from rigcore import handover
    row = dict(_cut(told=False), objective="x", projects=["components/pie-js"], branch="task/b")
    ended = []
    monkeypatch.setattr(handover._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(handover, "task_branch_of", lambda cid, r, projects: "task/b")
    monkeypatch.setattr(handover, "_end_over_ceiling", lambda cid, r, projects, branch, rung, why, stop_why=None, stop=True:
                        ended.append((cid, rung, stop)) or True)
    assert handover.end_unfinished(row) and not handover.end_unfinished(dict(row, handed_over="heir"))
    assert not handover.end_unfinished(dict(row, ladder_state={"rung": "split", "told": True}))
    assert handover.maybe_auto_handover("room:k", "689747e6", None, None, status="paused") is None
    assert ended == [("689747e6", "split", False)]                    # not paused a second time: it is stopped already


# ------------------------------------------------------------------------------------------------- C: a room can stop tracking a file

def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null"] + list(args), cwd=cwd,
                          capture_output=True, text=True, check=True).stdout


def test_the_rig_commit_untracks_what_the_branch_newly_ignores_and_nothing_the_base_already_ignored(tmp_path):
    from rigcore import git as rgit
    repo = str(tmp_path / "pie-js")
    os.makedirs(os.path.join(repo, "examples"))
    os.makedirs(os.path.join(repo, "dist"))
    _git(str(tmp_path), "init", "-q", "-b", "master", repo)
    for name, body in (("examples/pie-a.js", "a"), ("examples/pie-b.js", "b"), ("examples/index.html", "h"), ("dist/kept.js", "k"),
                       (".gitignore", "dist/\n")):
        with open(os.path.join(repo, name), "w") as fh:
            fh.write(body)
    _git(repo, "add", "-f", ".")                                       # dist/kept.js is tracked AND ignored on the base on purpose
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "task/components-pie-js-untrack")
    with open(os.path.join(repo, ".gitignore"), "a") as fh:
        fh.write("examples/pie-*.js\n")
    _git(repo, "add", "-A")
    out = subprocess.run(["bash", "-c", rgit.untrack_newly_ignored_cmd(repo)], capture_output=True, text=True).stdout
    assert sorted(line for line in out.splitlines() if line.startswith("UNTRACKED:")) == ["UNTRACKED:examples/pie-a.js", "UNTRACKED:examples/pie-b.js"]
    tracked = _git(repo, "ls-files").split()
    assert "examples/pie-a.js" not in tracked and "examples/index.html" in tracked and "dist/kept.js" in tracked
    assert os.path.isfile(os.path.join(repo, "examples", "pie-a.js"))  # off the index, still on disk
    again = subprocess.run(["bash", "-c", rgit.untrack_newly_ignored_cmd(repo)], capture_output=True, text=True).stdout
    assert "UNTRACKED:" not in again


def test_the_commit_runs_the_untrack_step_after_the_junk_reset():
    text = conftest.read_source(os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore", "git.py"))
    body = text.split("def git_commit_task", 1)[1]
    assert body.index("junk_pathspecs(") < body.index("untrack_newly_ignored_cmd(root)") < body.index("diff --cached --numstat")


_counter = itertools.count()


def _hook(command):
    name = "deny_git_writes_untrack_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, os.path.join(ROOT, "devtools-stacks", "canvas-workspace", "deny-git-writes.py"))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    event = {"tool_name": "execute_bash", "working_dir": "/workspace/.worktrees/0e114731/pie-js", "tool_input": {"command": command}}
    saved_in, saved_out = sys.stdin, sys.stdout
    sys.stdin, sys.stdout = io.StringIO(json.dumps(event)), io.StringIO()
    try:
        code = module.main()
        out = sys.stdout.getvalue().strip()
    finally:
        sys.stdin, sys.stdout = saved_in, saved_out
    return code, (json.loads(out) if out else None)


def test_the_hook_still_refuses_git_rm_cached_and_says_the_gitignore_is_the_way():
    code, body = _hook("git rm --cached examples/pie-a.js examples/pie-b.js")
    assert code == 2 and body["decision"] == "deny"
    assert body["reason"].startswith("git write refused by hook:") and ".gitignore" in body["reason"]
    code, body = _hook("git rm examples/pie-a.js")
    assert code == 2 and ".gitignore" not in body["reason"]            # a plain rm keeps the plain answer
