"""docs/research/2026-10-14-role-contracts.md P7 (b), the owner's choice: a stage-0 test (`check_expect: runs`, red on purpose) is never merged
into the project base on its own, and it is carried to the LAST stage of its split - the only stage whose check it is. (Carrying it into stage 1
was wrong: stage 1's suite then ran a test only the last stage can turn green - a unit test never let stage 1 merge, an e2e test merged red.)

Proved here: the merge gate refuses a stage 0 alone and publishes `carried_ok`; the split writes `carried_from:` and the stage-0 test file on the
last stage only, and the last stage depends on the stage before it and on stage 0; the stages between are cut from the base, never see the test and
merge as any stage does; the last stage's tree is the base plus the approved stage-0 head (`carried_base`, `merge_stage0_head`), whatever the start
(the base, a checkpoint, "from scratch"); an unknown or vanished head holds the task instead of looping and releases stage 0; a merge that conflicts
parks the task once with one notice; a carried stage-0 branch is never deleted; stage 0's task file closes as carried once the last stage has put its
approved head into the base, and not before.
"""
import importlib
import json
import os
import re
import subprocess
import sys

import conftest
from test_a_closed_task_says_what_was_done import _git, _init_project, _write_and_commit_task
from test_owner_turn_not_another_room import TASK_ROW, _dispatcher, _task_file
from test_role_contracts_split import APP, WHOLE, _kontrl_repo, _stages, _zero
from test_scout import _model
from test_stage_check_gate import _mergeable
from test_task_split import _stage

S0 = "demo-s0-make-the-check"
S1 = "demo-s1-the-first"
S2 = "demo-s2-the-second"
S3 = "demo-s3-the-last"
RED = {"test_green": False, "test_line": "Tests: 1 failed", "check_cmd": "npx vitest run a.spec.js", "check_state": "green",
       "check_green": True, "check_head": "h1", "check_line": "`x`: runs"}
FRONT = "---\nid: %s\nproject: demo-proj\nseverity: major\n%sacceptance: \"it works\"\n---\n\n# t\n"


def _names(monkeypatch, names):
    """The stage-0 ids the open task files of the project name in `carried_from:` (the bridge reads them through the canvas shell)."""
    monkeypatch.setattr(sys.modules["rigcore.merge.policy"], "_carry_names", lambda project: set(names))


def _mod(name):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module(name)


# ------------------------------------------------------------------------------------------------ the merge gate

def test_a_stage_0_room_that_passes_its_gate_is_carried_never_mergeable(bridge, monkeypatch):
    m = bridge.module
    _names(monkeypatch, {"demo-s0"})
    _mergeable(bridge, "s0-ok", check_expect="runs", task="demo-s0", **RED)
    allowed, why, carried = m.merge_verdict("s0-ok")
    assert (allowed, carried) == (False, True) and "етап 0" in why
    assert m.merge_allowed("s0-ok") == (False, why), "every path that asks (button, command, auto-merge) gets the same refusal"
    assert m.automerge_conditions("s0-ok")[0] is False
    assert m.merge_gate("s0-ok")[0] is True, "the old gate still approves it: that is what `carried_ok` is made of"


def test_a_stage_0_room_that_fails_its_gate_is_not_carried_and_an_ordinary_room_is_unchanged(bridge, monkeypatch):
    m = bridge.module
    _names(monkeypatch, {"demo-s0"})
    _mergeable(bridge, "s0-stale", check_expect="runs", task="demo-s0", **dict(RED, check_head="old"))
    verdict = m.merge_verdict("s0-stale")
    assert (verdict[0], verdict[2]) == (False, False)
    _mergeable(bridge, "plain")
    verdict = m.merge_verdict("plain")
    assert (verdict[0], verdict[2]) == (True, False), "a stage with a green run merges as before"


def test_a_stage_between_merges_on_its_own_check_and_never_asks_for_the_stage_0_test(bridge):
    """Stage 1 and stage 2 of a three-stage split: their own spec is green, no stage-0 test is in their tree, and the gate does not ask for it."""
    m = bridge.module
    for cid in ("mid-1", "mid-2"):
        _mergeable(bridge, cid, **dict(RED, test_green=True, test_line="Tests: 9 passed"))
        verdict = m.merge_verdict(cid)
        assert (verdict[0], verdict[2]) == (True, False), (cid, verdict)


def test_the_published_gate_carries_carried_ok_and_never_merge_ok_for_a_stage_0(bridge, monkeypatch):
    m = bridge.module
    _names(monkeypatch, {"demo-s0"})
    _mergeable(bridge, "s0-pub", check_expect="runs", task="demo-s0", **RED)
    assert m.publish_merge_gate("s0-pub") is False
    row = m.recall_goal("s0-pub")
    assert row["carried_ok"] is True and row["merge_ok"] is False
    _mergeable(bridge, "plain-pub")
    assert m.publish_merge_gate("plain-pub") is True
    assert m.recall_goal("plain-pub")["carried_ok"] is False


def test_carried_ok_and_the_approved_head_are_mirrored_into_the_rooms_tags():
    records = _mod("rigcore.records")
    assert ("carried_ok", "carriedok") in records.TAG_FIELDS and ("review_ok_head", "reviewokhead") in records.TAG_FIELDS


# ------------------------------------------------------------------------------------------------ the split

def _depends(text):
    return re.search(r"^depends_on: (.*)$", text, re.M).group(1) if re.search(r"^depends_on:", text, re.M) else ""


def test_a_three_stage_split_gives_the_carry_to_the_last_stage_only(tmp_path):
    sp = _mod("rigcore.split")
    root = _kontrl_repo(tmp_path)
    zero = dict(_zero(), new_files=["tests/e2e/zero.spec.ts"])
    own = _stages("npx playwright test tests/e2e/a.spec.ts", "npx playwright test tests/e2e/b.spec.ts", WHOLE)
    got = sp.run_split(str(root), APP, "small-1", _model(own), str(tmp_path / "projects"), force=True, min_stages=1, first_stage=zero,
                       date="2026-10-14")
    assert got["status"] == "split", got.get("why")
    files = got["files"]
    s0, s1, s2, s3 = (files["docs/TASKS/small-1-%s.md" % name] for name in ("s0-measure-it", "s1-a-spec", "s2-b-spec", "s3-c-spec"))
    for between in (s1, s2):
        assert "carried_from" not in between and "zero.spec.ts" not in between and "not merged alone" not in between
    assert "carried_from" not in s0 and "check_expect: runs" in s0
    assert "carried_from: small-1-s0-measure-it" in s3 and "tests/e2e/zero.spec.ts" in s3.split("files: ")[1].splitlines()[0]
    assert (_depends(s1), _depends(s2)) == ("small-1-s0-measure-it", "small-1-s1-a-spec"), "the stages between are ordered as before"
    assert _depends(s3) == "small-1-s2-b-spec, small-1-s0-measure-it", "the last stage waits for the one before it and for stage 0's approval"


def test_a_split_of_one_stage_after_stage_0_carries_into_that_stage_as_before(tmp_path):
    sp = _mod("rigcore.split")
    root = _kontrl_repo(tmp_path)
    zero = dict(_zero(), new_files=["tests/e2e/zero.spec.ts"])
    plan = {"stages": [_stage("a-spec", ["tests/e2e/a.spec.ts"], [], WHOLE)]}
    got = sp.run_split(str(root), APP, "small-1", _model(plan), str(tmp_path / "projects"), force=True, min_stages=1, first_stage=zero,
                       date="2026-10-14")
    assert got["status"] == "split", got.get("why")
    one = got["files"]["docs/TASKS/small-1-s1-a-spec.md"]
    assert "carried_from: small-1-s0-measure-it" in one and "zero.spec.ts" in one
    assert _depends(one) == "small-1-s0-measure-it", "the one dependency is not written twice"


def test_only_a_task_with_carried_from_gets_the_carried_test_line():
    prompts = _mod("rigcore.common.prompts")
    check = "npx vitest run src/__tests__/a.spec.js"
    assert prompts.CARRIED_TEST_RULE not in prompts.done_when(check, "x", "a", "k", carried="")
    assert prompts.CARRIED_TEST_RULE in prompts.done_when(check, "x", "a", "k", carried=S0)


# ------------------------------------------------------------------------------------------------ the dispatcher and the panel

def _goals_row(sha, **extra):
    return dict({"task": "demo-s0", "project": "components/poster-gen", "branch": "task/demo-s0-aa11", "check_expect": "runs", "carried_ok": True,
                 "merge_ok": False, "review_ok_head": sha}, **extra)


def _poster_repo(tmp_path):
    root = _init_project(tmp_path / "projects", "components/poster-gen")
    return root, _git(root, "rev-parse", "HEAD").strip()


def _names_stage_0(tmp_path):
    """An open last stage that names demo-s0 in `carried_from:`: what makes the stage-0 room a carried one."""
    _task_file(tmp_path, "components/poster-gen", "demo-s3", "carried_from: demo-s0\n")


def test_parked_carried_room_is_found_only_while_it_is_approved_unmerged_and_its_head_exists(tmp_path):
    parked = _mod("rigcore.common.parked")
    root, sha = _poster_repo(tmp_path)
    _names_stage_0(tmp_path)
    projects = str(tmp_path / "projects")
    rows = [_goals_row(sha, _cid="c1")]
    assert parked.carried_room(rows, "components/poster-gen", "demo-s0", projects)["_cid"] == "c1"
    assert parked.carried_room(rows, "other", "demo-s0", projects) is None and parked.carried_room(rows, "components/poster-gen", "x", projects) is None
    for change in ({"carried_ok": False}, {"merged": True}, {"parked": "b"}, {"superseded_by": "x"}, {"review_of": "x"}, {"handed_over": "h"},
                   {"task_parked": "r"}, {"branch": ""}, {"check_expect": ""}):
        assert parked.carried_room([_goals_row(sha, **change)], "components/poster-gen", "demo-s0", projects) is None, change
    assert parked.waits_for_merge(_goals_row(sha)) is False, "a carried room is not 'ready to merge'"
    assert parked.carried_branches(rows, "components/poster-gen", projects) == {"task/demo-s0-aa11"}


def test_a_stage_0_head_that_is_unknown_or_gone_is_no_carry(tmp_path):
    parked = _mod("rigcore.common.parked")
    root, sha = _poster_repo(tmp_path)
    _names_stage_0(tmp_path)
    projects = str(tmp_path / "projects")
    gone = "d" * 40
    for row in (_goals_row(gone), _goals_row(""), {k: v for k, v in _goals_row(sha).items() if k != "review_ok_head"}):
        assert parked.carried_room([row], "components/poster-gen", "demo-s0", projects) is None, row
    assert parked.carried_room([_goals_row(sha)], "components/poster-gen", "demo-s0", names={"demo-s0"}) is not None, "no folder given: only the recorded head is asked for"
    assert parked.carried_room([_goals_row(gone, _cid="old"), _goals_row(sha, _cid="new")], "components/poster-gen", "demo-s0", projects)["_cid"] == "new", \
        "the room whose head is gone does not shadow a new approved one"


def test_the_dispatcher_gives_a_carried_stage_0_no_new_room_and_the_stages_after_it_do_not_wait_for_its_merge(autodispatch, tmp_path):
    _root, sha = _poster_repo(tmp_path)
    ad = _dispatcher(autodispatch, tmp_path, _goals_row(sha))
    _task_file(tmp_path, "components/poster-gen", "demo-s0")
    _task_file(tmp_path, "components/poster-gen", "demo-s1", "depends_on: demo-s0\n")
    _names_stage_0(tmp_path)
    ok, why, _cat = ad.judge_task("components/poster-gen", dict(TASK_ROW, id="demo-s1"), {}, {}, {})
    assert ok is True, why
    ok, why, _cat = ad.judge_task("components/poster-gen", dict(TASK_ROW, id="demo-s0"), {}, {}, {})
    assert ok is False and "carried to the last stage" in why and ad.hold_code(why) == "stage0_carried"
    holds = _mod("rigcore.panel.holds")
    assert holds.line("stage0_carried", why) and "stage0_carried" in holds.UNBLOCK


def test_a_stage_that_depends_on_a_stage_0_that_is_not_carried_still_waits(autodispatch, tmp_path):
    _root, sha = _poster_repo(tmp_path)
    ad = _dispatcher(autodispatch, tmp_path, _goals_row(sha, carried_ok=False))
    _task_file(tmp_path, "components/poster-gen", "demo-s0")
    _task_file(tmp_path, "components/poster-gen", "demo-s1", "depends_on: demo-s0\n")
    ok, why, _cat = ad.judge_task("components/poster-gen", dict(TASK_ROW, id="demo-s1"), {}, {}, {})
    assert ok is False and "waits for demo-s0" in why


def test_a_vanished_stage_0_head_releases_stage_0_for_a_new_room_and_holds_the_last_stage(autodispatch, tmp_path):
    """Finding 5: no loop. Stage 0 is no longer held as carried (the rig redoes it); the last stage waits on it as on any open dependency."""
    _root, _sha = _poster_repo(tmp_path)
    ad = _dispatcher(autodispatch, tmp_path, _goals_row("d" * 40))
    _task_file(tmp_path, "components/poster-gen", "demo-s0")
    _task_file(tmp_path, "components/poster-gen", "demo-s3", "depends_on: demo-s0\ncarried_from: demo-s0\n")
    assert ad.task_owner_hold("components/poster-gen", "demo-s0", {}) == ""
    ok, why, _cat = ad.judge_task("components/poster-gen", dict(TASK_ROW, id="demo-s3"), {}, {}, {})
    assert ok is False and ad.hold_code(why) == "depends"


def test_the_panel_says_carried_for_stage_0_and_does_not_make_the_next_stage_wait_for_its_merge():
    states = _mod("rigcore.panel.states")
    s0 = states.task_state({"id": "demo-s0"}, {"status": "finished", "carried_ok": True, "merge_ok": False, "review_verdict": "ok"})
    assert (s0["state"], s0["next_actor"], s0["reason"]["code"]) == ("waiting", "rig", "carried")
    s1 = {"id": "demo-s1", "depends_on": "demo-s0"}
    assert states.task_state(s1, {}, ["demo-s0", "demo-s1"])["reason"]["code"] == "depends_on"
    assert states.task_state(dict(s1, carried_deps=["demo-s0"]), {}, ["demo-s0", "demo-s1"])["state"] == "queued"


# ------------------------------------------------------------------------------------------------ the last stage is cut from the base plus the approved head

def _split_project(rs, tmp_path, stages=(S1, S2, S3), carried=True):
    """A project whose stage-0 branch holds the red test; the stage files of the split; stage 0's approved record. Returns (root, head sha)."""
    root = _init_project(tmp_path / "projects")
    _write_and_commit_task(root, S0)
    _git(root, "checkout", "-q", "-b", "task/s0-aa11")
    (root / "spec.js").write_text("red test\n", encoding="utf-8")
    _git(root, "add", "spec.js")
    _git(root, "commit", "-q", "-m", "stage 0: the red test")
    sha = _git(root, "rev-parse", "HEAD").strip()
    _git(root, "checkout", "-q", "master")
    previous = S0
    for number, sid in enumerate(stages):
        last = number == len(stages) - 1
        extra = "depends_on: %s\n" % ((previous + ", " + S0) if last and previous != S0 else previous)
        extra += ("carried_from: %s\n" % S0) if last else ""
        (root / "docs" / "TASKS" / (sid + ".md")).write_text(FRONT % (sid, extra), encoding="utf-8")
        previous = sid
    _stage_0_row(rs, carried, sha)
    return root, sha


def _stage_0_row(rs, carried, sha):
    row = {"task": S0, "projects": ["demo-proj"], "branch": "task/s0-aa11", "check_expect": "runs", "carried_ok": carried, "review_ok_head": sha}
    with open("%s/room-s0.goal.json" % rs.SNAP_DIR, "w", encoding="utf-8") as handle:
        json.dump(row, handle)


def _canvas_shell(rs, monkeypatch, tmp_path):
    """The canvas's own shell, run here: `/workspace` is `tmp_path/ws`."""
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)

    def run(url, body, method="POST", timeout=60):
        done = subprocess.run(["bash", "-c", body["command"].replace("/workspace", str(ws))], capture_output=True, text=True, timeout=120)
        return {"stdout": done.stdout, "stderr": done.stderr}
    monkeypatch.setattr(rs, "post_json", run)
    return ws


def _room_tree(root, ws, branch, start="master"):
    _git(root, "worktree", "add", "-q", "-b", branch, str(ws / "room"), start)
    return ws / "room"


def _advance_base(root, name="earlier.js"):
    """An earlier stage merges: the base moves on."""
    (root / name).write_text("an earlier stage\n", encoding="utf-8")
    _git(root, "add", name)
    _git(root, "commit", "-q", "-m", "an earlier stage merged")


def test_the_stages_between_start_from_the_base_with_no_carry_and_only_the_last_stage_takes_stage_0_in(review_server, tmp_path):
    rs = review_server
    _split_project(rs, tmp_path)
    assert rs.carried_base("demo-proj", S0) is None and rs.carried_base("demo-proj", S1) is None and rs.carried_base("demo-proj", S2) is None
    got = rs.carried_base("demo-proj", S3)
    assert got["refusal"] == "" and got["sha"] and "task/s0-aa11" in got["line"] and got["sha"][:12] in got["line"]


def test_the_last_stage_is_cut_from_the_current_base_plus_the_approved_stage_0_head(review_server, tmp_path, monkeypatch):
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    _advance_base(root)                                                          # stages 1 and 2 merged meanwhile
    ws = _canvas_shell(rs, monkeypatch, tmp_path)
    tree = _room_tree(root, ws, "task/s3-dd44")
    got = rs.carried_base("demo-proj", S3)
    state, note = rs.merge_stage0_head("/workspace/room", got["sha"])
    assert state == "merged", note
    assert (tree / "spec.js").exists() and (tree / "earlier.js").exists(), "the red test and the merged earlier stages are both in the tree"
    _git(root, "merge-base", "--is-ancestor", sha, "task/s3-dd44")
    assert "spec.js" not in _git(root, "ls-files"), "the base itself never got the red test"
    assert rs.merge_stage0_head("/workspace/room", got["sha"])[0] == "in", "a second time it is already there"


def test_a_stage_0_that_moved_after_its_approval_is_carried_at_the_approved_head_not_the_branch_tip(review_server, tmp_path, monkeypatch):
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    _git(root, "checkout", "-q", "task/s0-aa11")
    (root / "later.js").write_text("unreviewed\n", encoding="utf-8")
    _git(root, "add", "later.js")
    _git(root, "commit", "-q", "-m", "moved after the approval")
    _git(root, "checkout", "-q", "master")
    ws = _canvas_shell(rs, monkeypatch, tmp_path)
    tree = _room_tree(root, ws, "task/s3-dd44")
    assert rs.merge_stage0_head("/workspace/room", rs.carried_base("demo-proj", S3)["sha"])[0] == "merged"
    assert (tree / "spec.js").exists() and not (tree / "later.js").exists()


def test_a_one_plus_one_split_is_cut_from_the_stage_0_head_as_before(review_server, tmp_path, monkeypatch):
    rs = review_server
    root, sha = _split_project(rs, tmp_path, stages=(S1,))
    assert rs.carried_base("demo-proj", S1)["sha"] == sha
    ws = _canvas_shell(rs, monkeypatch, tmp_path)
    tree = _room_tree(root, ws, "task/s1-bb22")
    assert rs.merge_stage0_head("/workspace/room", sha)[0] == "merged" and (tree / "spec.js").exists()


def test_a_redispatch_that_starts_from_the_base_keeps_stage_0(review_server, tmp_path, monkeypatch):
    """`redispatch_base` kind `target`: the tree goes back onto the base (no ref), which lacks the test; the carry then puts the head in."""
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    ws = _canvas_shell(rs, monkeypatch, tmp_path)
    tree = _room_tree(root, ws, "task/s3-dd44")
    (tree / "junk.js").write_text("x\n", encoding="utf-8")
    _git(tree, "add", "junk.js")
    _git(tree, "commit", "-q", "-m", "an earlier attempt that ended badly")
    assert "on master" in rs.repoint_to_working_branch("demo-proj", "/workspace/room", "cid", ref=None)
    assert not (tree / "junk.js").exists() and not (tree / "spec.js").exists(), "the base alone has no test"
    assert rs.merge_stage0_head("/workspace/room", rs.carried_base("demo-proj", S3)["sha"])[0] == "merged" and (tree / "spec.js").exists()
    # a checkpoint that already holds the head is left as it is
    _git(root, "branch", "best-1", "task/s0-aa11")
    assert rs.repoint_to_working_branch("demo-proj", "/workspace/room", "cid", ref="refs/heads/best-1").startswith("on ")
    assert rs.merge_stage0_head("/workspace/room", sha)[0] == "in"


def test_dispatch_puts_the_head_in_after_every_kind_of_start_and_never_before_the_tree_is_placed():
    """The wiring: one carry step, after the continued-branch / repoint choice, for every start - not a branch of its own."""
    source = conftest.read_source(conftest.REVIEW_SERVER_PATH)
    body = source[source.index("def _tag_and_brief("):]   # dispatch_task is cut into phases: the carry step is in this one
    body = body[:body.index("\ndef ", 10)]
    assert body.index("repoint_to_working_branch(") < body.index("merge_stage0_head(") < body.index("hold_stage0_carry(")
    assert 'kind") == "best"' in body
    # the whole family of dispatch_task (its entry plus every phase it calls), not only the one phase that holds the carry step
    dispatching = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel", "dispatching.py")
    family, names = conftest.function_family_source(dispatching, "dispatch_task")
    assert {"_preflight", "_open_room", "_tag_and_brief"} <= set(names), names
    assert '"carried"' not in family, "no stage-1 carry path is left in dispatch"


def test_a_from_scratch_reset_of_the_last_stage_goes_back_to_the_base_plus_stage_0(review_server, tmp_path):
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    _advance_base(root)
    _git(root, "branch", "task/s3-dd44", "master~1")
    rs.existing_task_branch = lambda project, task: ("task/s3-dd44", "room-s3")
    ok, note = rs.reset_task_branch("demo-proj", S3)
    assert ok, note
    _git(root, "merge-base", "--is-ancestor", sha, "task/s3-dd44")
    _git(root, "merge-base", "--is-ancestor", "master", "task/s3-dd44")
    assert _git(root, "show", "task/s3-dd44:spec.js") == "red test\n" and _git(root, "show", "task/s3-dd44:earlier.js")
    assert "spec.js" not in _git(root, "ls-files"), "the base is untouched"


def test_a_from_scratch_reset_of_a_one_plus_one_split_is_the_stage_0_head(review_server, tmp_path):
    rs = review_server
    root, sha = _split_project(rs, tmp_path, stages=(S1,))
    _git(root, "branch", "task/s1-bb22", "master")
    rs.existing_task_branch = lambda project, task: ("task/s1-bb22", "room-s1")
    ok, note = rs.reset_task_branch("demo-proj", S1)
    assert ok, note
    assert _git(root, "rev-parse", "task/s1-bb22").strip() == sha


def test_a_from_scratch_reset_with_no_known_stage_0_head_is_refused_and_changes_nothing(review_server, tmp_path):
    rs = review_server
    root, _sha = _split_project(rs, tmp_path)
    _stage_0_row(rs, True, "d" * 40)
    _git(root, "branch", "task/s3-dd44", "master")
    rs.existing_task_branch = lambda project, task: ("task/s3-dd44", "room-s3")
    ok, note = rs.reset_task_branch("demo-proj", S3)
    assert ok is False and "no approved room whose head still exists" in note
    assert _git(root, "tag", "-l", "attempt/*").strip() == "", "refused before the old head was tagged"


def test_a_last_stage_without_a_known_stage_0_head_is_refused_before_any_room_exists(review_server, tmp_path, monkeypatch):
    """Finding 5: the dispatcher cannot loop on it - no room is made, and nothing is dropped."""
    import rigcore.panel.dispatching as D
    rs = review_server
    _split_project(rs, tmp_path)
    _stage_0_row(rs, True, "d" * 40)
    got = rs.carried_base("demo-proj", S3)
    assert got["sha"] == "" and "waits for a new stage 0" in got["refusal"]
    made = []
    rs.lane_pause = lambda: None
    rs._onbase = None
    rs.dash_tasks = lambda: {"demo-proj": {"open": [{"id": S3, "boxes": 0, "todo": 0}]}}
    rs.drop_unguarded_room = lambda *a, **k: made.append(a) or ""
    # The base pin gate's store read (the settings store these tests never create reads UNREADABLE - a refusal):
    # confirmed unpinned, the legacy base resolution these tests have always meant.
    monkeypatch.setattr(D._basepinstore, "read_pin", lambda project: (D._basepinstore.UNPINNED, {"project": project, "revision": 0}))
    answer, status = rs.dispatch_task(S3, "demo-proj")
    assert status == 409 and "waits for a new stage 0" in answer["error"] and made == []


def test_a_stage_that_is_not_the_last_is_not_refused_for_a_missing_stage_0_head(review_server, tmp_path):
    rs = review_server
    _split_project(rs, tmp_path)
    _stage_0_row(rs, True, "d" * 40)
    assert rs.carried_base("demo-proj", S1) is None and rs.carried_base("demo-proj", S2) is None


def test_a_stage_0_branch_that_is_gone_is_not_continued_by_the_next_room_on_stage_0(review_server, tmp_path):
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    rs.canvas = lambda *a, **k: {"items": []}
    _git(root, "branch", "-D", "task/s0-aa11")
    assert rs.existing_task_branch("demo-proj", S0) == ("", "")


def test_a_merge_that_conflicts_is_aborted_and_holds_the_task_once_with_one_notice(review_server, autodispatch, tmp_path, monkeypatch):
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    (root / "spec.js").write_text("a different spec.js on the base\n", encoding="utf-8")     # the base grew a file stage 0 also added
    _git(root, "add", "spec.js")
    _git(root, "commit", "-q", "-m", "the base has its own spec.js")
    ws = _canvas_shell(rs, monkeypatch, tmp_path)
    tree = _room_tree(root, ws, "task/s3-dd44")
    head_before = _git(tree, "rev-parse", "HEAD").strip()
    state, note = rs.merge_stage0_head("/workspace/room", sha)
    assert state == "conflict" and "aborted" in note
    assert _git(tree, "rev-parse", "HEAD").strip() == head_before and _git(tree, "status", "--porcelain").strip() == "", "the merge was aborted"
    said, dropped = [], []
    rs.rig_notify_rooms = lambda text, room="": said.append(text)
    rs.drop_unguarded_room = lambda *a, **k: dropped.append(a) or "room deleted"
    answer, status = rs.hold_stage0_carry("demo-proj", S3, "abcd1234ef", "/workspace/room", ["task/s3-dd44"], True, "the approved stage-0 test " + note)
    assert status == 409 and len(said) == 1 and len(dropped) == 1
    park = _mod("rigcore.common.parked").read_parks(rs.SNAP_DIR)["demo-proj/" + S3]
    assert park["kind"] == "carry_conflict"
    # the dispatcher then holds it: the code is in the panel's table, and nothing opens a room on the next tick
    ad = autodispatch
    ad.PROJECTS_ROOT = str(tmp_path / "projects")
    ad.GOAL_DIR = rs.SNAP_DIR
    ad._RUN_READ.clear()
    why = ad.task_owner_hold("demo-proj", S3, {})
    assert why.startswith("parked for the owner (carry_conflict,") and ad.hold_code(why) == "carry_conflict"
    holds = _mod("rigcore.panel.holds")
    assert holds.line("carry_conflict", why) and "carry_conflict" in holds.UNBLOCK


def test_a_room_that_is_deleted_never_takes_a_carried_stage_0_branch_with_it(review_server, tmp_path, monkeypatch):
    rs = review_server
    _split_project(rs, tmp_path)
    scripts = []
    rs.own_checkout = lambda workdir, project: True
    rs.post_json = lambda url, body, method="POST", timeout=60: scripts.append(body["command"]) or {"stdout": "TREE:gone", "stderr": ""}
    monkeypatch.setattr(rs.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("no canvas")))
    said = rs.drop_unguarded_room("cid12345", "demo-proj", "/workspace/demo-proj/.worktrees/cid12345/x", ["task/s0-aa11", "task/s3-dd44"], False)
    script = "\n".join(scripts)
    assert "branch -D openhands/cid12345" in script and "branch -D task/s3-dd44" in script
    assert "task/s0-aa11" not in script, said


# ------------------------------------------------------------------------------------------------ the last stage lands with stage 0, or nothing lands

def _s0_tags(**extra):
    return dict({"source": "panel-dispatch", "project": "demo-proj", "task": S0, "carriedok": "True", "branch": "task/s0-aa11"}, **extra)


def test_stage_0s_file_stays_open_while_the_last_stage_has_not_landed(review_server, tmp_path):
    """The last stage failed the ladder (or is still in a room): the stage-0 head is not in the base, so nothing closes and nothing is said."""
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    assert rs.close_task_on_verdict("room-s0", _s0_tags(reviewokhead=sha)) == ""
    assert (root / "docs" / "TASKS" / (S0 + ".md")).exists() and not (root / "docs" / "TASKS" / "done").exists()
    assert "spec.js" not in _git(root, "ls-files"), "the red test never reached the base"


def test_the_last_stage_merging_brings_stage_0_in_and_closes_its_file_as_carried(review_server, tmp_path):
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    _advance_base(root)
    _git(root, "checkout", "-q", "-b", "task/s3-dd44", "master")
    _git(root, "merge", "-q", "--no-edit", sha)
    (root / "src.js").write_text("the change that turns it green\n", encoding="utf-8")
    _git(root, "add", "src.js")
    _git(root, "commit", "-q", "-m", "the last stage")
    _git(root, "checkout", "-q", "master")
    _git(root, "merge", "-q", "--ff-only", "task/s3-dd44")
    _git(root, "branch", "-D", "task/s0-aa11")                                   # the branch is gone: the recorded head is the proof
    target = rs.close_task_on_verdict("room-s0", _s0_tags(reviewokhead=sha))
    assert target, "the approved head is in the base now: carried"
    text = (root / "docs" / "TASKS" / "done" / (S0 + ".md")).read_text(encoding="utf-8")
    assert "- how: carried" in text
    assert {"spec.js", "src.js", "earlier.js"} <= set(_git(root, "ls-files").split()), "the test and the change landed together"
