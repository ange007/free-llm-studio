"""The review of the carried stage 0 (b19963f0): the holes it found, each proved shut.

1. a measurement stage 0 passes on a red base (it only has to run and report), and says so in its acceptance, its rule and its check_result;
5. a stage 0 is carried only while an open task file names it in `carried_from:` - a split made before the field existed merges its stage 0 as before;
8. the carried decision reads `check_expect` from the task file when the record has not got it yet;
3/4. the last stage is refused unless its branch holds the CURRENT approved stage-0 head, and records which head it held; a squash merge
   (the conflict resolver) still closes stage 0 on that record;
2. stage 0 is closed from the goal records, not from the newest-40 conversation listing;
6. a rig fault while merging the head in is retried, only a real conflict parks the task;
7. a measurement split's last stage carries nothing;
9. a dismissed blocker goes back to the arbiter once per head.
"""
import json
import os
import subprocess
import sys

import conftest
from test_a_closed_task_says_what_was_done import _git, _init_project
from test_owner_turn_not_another_room import _dispatcher, _task_file
from test_role_contracts_split import APP, _kontrl_repo, _stages, _zero
from test_scout import _model
from test_stage0_carried_to_the_last_stage import (RED, S0, S3, _advance_base, _canvas_shell, _goals_row, _mod, _names, _poster_repo, _room_tree,
                                                   _split_project)
from test_stage_check_gate import _mergeable

SHA = "a" * 40
NEW = "b" * 40


def _policy():
    return sys.modules["rigcore.merge.policy"]


def _said(key, **kw):
    """The sentence in the language the bridge speaks (the panel's own language), from the catalogue the bridge loaded."""
    return sys.modules["rigcore.common.i18n"].t(key, **kw)


# ------------------------------------------------------------------------------------------------ 1. a measurement stage 0 runs and reports

def test_a_measurement_stage_0_says_it_only_has_to_run_and_report():
    scout = _mod("rigcore.scout")
    prompts = _mod("rigcore.common.prompts")
    measurement = _mod("rigcore.common.measurement")
    stage0 = scout.make_stage0("/nonexistent", "kontrl", "t-1", {"files": [], "new_files": []},
                               "---\nacceptance: \"the e2e suite measures 61 passed / 18 skipped\"\n---\nRun `e2e kontrl`.\n")
    assert stage0["check_expect"] == measurement.EXPECT_MEASURES
    assert "runs and reports the current numbers" in stage0["acceptance"] and "is green" not in stage0["acceptance"]
    assert stage0["check_result"] == "61 passed, 18 skipped", "the whole task's line is kept: the dispatcher closes the task when the base already holds it"
    assert "red or green" in stage0["note"] and "may not hold it yet" in " ".join(stage0["steps"])
    assert "red or not" in prompts.MEASURE_RULE
    done = prompts.done_when("e2e kontrl", "x", "kontrl", "k", expect=measurement.EXPECT_MEASURES)
    assert "run and print their result" in done and "are green" not in done
    assert "runs and prints its result" in prompts.done_when("npm run whatever-it-is", "x", "kontrl", "k", expect=measurement.EXPECT_MEASURES)


def test_a_measurement_stage_0_is_an_ordinary_mergeable_stage_never_carried(bridge, monkeypatch):
    m = bridge.module
    _names(monkeypatch, {"demo-s0"})
    _mergeable(bridge, "ms-merge", check_expect="measures", task="demo-s0", **dict(RED, test_green=True, test_line="Tests: 9 passed"))
    verdict = m.merge_verdict("ms-merge")
    assert (verdict[0], verdict[2]) == (True, False), "it adds no red test: nothing to carry, it merges on its own"


# ------------------------------------------------------------------------------------------------ 5. who is carried

def test_a_stage_0_nobody_names_is_not_carried_and_merges_as_it_always_did(bridge, monkeypatch):
    m = bridge.module
    _names(monkeypatch, set())                                  # a split made before `carried_from:` existed
    _mergeable(bridge, "old-s0", check_expect="runs", task="demo-s0", **RED)
    allowed, why, carried = m.merge_verdict("old-s0")
    assert (allowed, carried) == (True, False), why
    assert m.publish_merge_gate("old-s0") is True and m.recall_goal("old-s0")["carried_ok"] is False


def test_open_task_files_name_the_carried_stages_and_a_closed_one_does_not(tmp_path):
    parked = _mod("rigcore.common.parked")
    _root, sha = _poster_repo(tmp_path)
    projects, project = str(tmp_path / "projects"), "components/poster-gen"
    assert parked.open_carry_names(projects, project) == set()
    _task_file(tmp_path, project, "demo-s3", "carried_from: demo-s0\n")
    folder = os.path.join(projects, project, "docs", "TASKS")
    os.utime(folder, ns=(1, 1))                                 # a folder change the clock may not resolve
    assert parked.open_carry_names(projects, project) == {"demo-s0"}
    os.makedirs(os.path.join(folder, "done"))
    os.replace(os.path.join(folder, "demo-s3.md"), os.path.join(folder, "done", "demo-s3.md"))
    os.utime(folder, ns=(2, 2))
    assert parked.open_carry_names(projects, project) == set(), "done/ is not open: the carry ended with the last stage"
    rows = [_goals_row(sha, _cid="c1")]
    assert parked.carried_room(rows, project, "demo-s0", projects) is None and parked.carried_branches(rows, project, projects) == set()


def test_the_open_task_list_is_read_once_per_folder_change_not_once_per_row(tmp_path, monkeypatch):
    parked = _mod("rigcore.common.parked")
    _root, sha = _poster_repo(tmp_path)
    projects, project = str(tmp_path / "projects"), "components/poster-gen"
    _task_file(tmp_path, project, "demo-s3", "carried_from: demo-s0\n")
    assert parked.open_carry_names(projects, project) == {"demo-s0"}
    monkeypatch.setattr(parked, "carried_from_names", lambda text: (_ for _ in ()).throw(AssertionError("the task files were read again")))
    for _ in range(50):
        assert parked.open_carry_names(projects, project) == {"demo-s0"}


def test_the_dispatcher_holds_a_stage_0_as_carried_only_while_a_last_stage_names_it(autodispatch, tmp_path):
    _root, sha = _poster_repo(tmp_path)
    ad = _dispatcher(autodispatch, tmp_path, _goals_row(sha))
    _task_file(tmp_path, "components/poster-gen", "demo-s0")
    assert ad.task_owner_hold("components/poster-gen", "demo-s0", {}) == "", "no open file names it: the old behaviour, nothing holds it here"
    _task_file(tmp_path, "components/poster-gen", "demo-s3", "carried_from: demo-s0\n")
    os.utime(os.path.join(ad.PROJECTS_ROOT, "components/poster-gen", "docs", "TASKS"), ns=(3, 3))
    assert "carried to the last stage" in ad.task_owner_hold("components/poster-gen", "demo-s0", {})


# ------------------------------------------------------------------------------------------------ 8. check_expect from the task file

def test_a_first_pass_with_no_check_expect_on_the_record_still_never_merges_stage_0_alone(bridge, monkeypatch):
    m = bridge.module
    _names(monkeypatch, {"demo-s0"})
    monkeypatch.setattr(sys.modules["rigcore.gate.check"], "task_facts",
                        lambda cid, row: {"task": "demo-s0", "check_expect": "runs", "carried_from": ""})
    _mergeable(bridge, "first-pass", task="demo-s0", **dict(RED, check_cmd="", check_green=None, test_green=True, test_line="Tests: 9 passed"))
    assert "check_expect" not in m.recall_goal("first-pass")
    allowed, _why, carried = m.merge_verdict("first-pass")
    assert (allowed, carried) == (False, True), "the file says `runs`: the record's silence is not permission"


# ------------------------------------------------------------------------------------------------ 3/4. the last stage holds the current head

S0_ROW = {"task": S0, "projects": ["vicus"], "branch": "task/s0-aa11", "check_expect": "runs", "carried_ok": True, "review_ok_head": SHA}


def _last_stage(bridge, monkeypatch, probe, stage0=S0_ROW):
    m = bridge.module
    pol = _policy()
    monkeypatch.setattr(sys.modules["rigcore.gate.check"], "task_facts", lambda cid, row: {"task": S3, "carried_from": S0, "check_expect": ""})
    monkeypatch.setattr(pol, "_carry_names", lambda project: set())
    seen = []
    monkeypatch.setattr(pol, "_carry_probe", lambda project, s0, sha, branch: seen.append((s0, sha, branch)) or (probe(sha) if callable(probe) else probe))
    _mergeable(bridge, "last", task=S3, branch="task/s3-dd44")
    if stage0 is not None:
        m.save_goal("room-s0", dict(stage0))
    return seen


def test_the_last_stage_merges_when_its_branch_holds_the_current_stage_0_head_and_records_it(bridge, monkeypatch):
    m = bridge.module
    seen = _last_stage(bridge, monkeypatch, {"open": True, "in": "1"})
    verdict = m.merge_verdict("last")
    assert (verdict[0], verdict[2]) == (True, False), verdict
    assert seen == [(S0, SHA, "task/s3-dd44")]
    row = m.recall_goal("last")
    assert row["carried_merged_sha"] == SHA and row["carried_merged_from"] == S0


def test_the_last_stage_is_refused_when_its_branch_does_not_hold_the_current_head(bridge, monkeypatch):
    """Stage 0 was redone since the branch took a head in: the branch holds the OLD head, the approved one is NEW."""
    m = bridge.module
    _last_stage(bridge, monkeypatch, lambda sha: {"open": True, "in": "1" if sha == SHA else "0"}, stage0=dict(S0_ROW, review_ok_head=NEW))
    allowed, why = m.merge_allowed("last")
    assert allowed is False and why == _said("merge.carry_stale", stage0=S0, sha=NEW[:12])
    assert "carried_merged_sha" not in m.recall_goal("last")
    assert m.merge_allowed("last") == (False, why), "every path that asks gets the same refusal"


def test_the_last_stage_is_refused_when_stage_0_has_no_approved_head_any_more(bridge, monkeypatch):
    m = bridge.module
    _last_stage(bridge, monkeypatch, {"open": True, "in": "1"}, stage0=None)
    allowed, why = m.merge_allowed("last")
    assert allowed is False and why == _said("merge.carry_missing", stage0=S0)
    _last_stage(bridge, monkeypatch, {"open": True, "in": "gone"})
    assert m.merge_allowed("last")[1] == _said("merge.carry_missing", stage0=S0), "a head git no longer knows is none"
    m.save_goal("room-s0", dict(S0_ROW, carried_ok=False))
    assert m.merge_allowed("last")[1] == _said("merge.carry_missing", stage0=S0), "an approval that was withdrawn is none"


def test_the_last_stage_is_refused_when_the_head_could_not_be_checked_and_free_when_stage_0_is_closed(bridge, monkeypatch):
    m = bridge.module
    _last_stage(bridge, monkeypatch, None)
    assert m.merge_allowed("last")[1] == _said("merge.carry_stale", stage0=S0, sha=SHA[:12]), "unknown is not green"
    _last_stage(bridge, monkeypatch, {"open": False, "in": "0"})
    assert m.merge_allowed("last")[0] is True, "stage 0 is closed: its test is in the base already"
    assert "carried_merged_sha" not in m.recall_goal("last")


def test_the_two_new_refusals_are_in_the_hold_table_the_catalogues_and_the_dispatchers_codes(autodispatch):
    holds = _mod("rigcore.panel.holds")
    i18n = _mod("rigcore.common.i18n")
    for code, needle in (("carry_missing", "has no approved head any more"), ("carry_stale", "does not contain the approved stage-0 head")):
        assert code in holds.HOLD and code in holds.UNBLOCK
        assert (needle, code) in autodispatch.HOLD_CODES
    en = json.load(open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "i18n", "en.json"), encoding="utf-8"))
    uk = json.load(open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "i18n", "uk.json"), encoding="utf-8"))
    for key in ("merge.carry_missing", "merge.carry_stale", "panel.holds.line.carry_missing", "panel.holds.line.carry_stale",
                "panel.holds.unblock.carry_missing", "panel.holds.unblock.carry_stale"):
        assert key in en and key in uk, key
    assert i18n.t("merge.carry_stale", stage0=S0, sha="abc") and i18n.t("merge.carry_missing", stage0=S0)


def _commit_all(root, message):
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)


def _local_shell(monkeypatch, tmp_path):
    pol = _policy()
    monkeypatch.setattr(pol._config, "CANVAS_PROJECT_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(pol, "_canvas_say", lambda command, timeout=60: subprocess.run(["bash", "-c", command], capture_output=True, text=True).stdout)
    pol._carry_names_seen.clear()
    return pol


def test_the_bridge_reads_the_open_task_files_and_the_stage_0_head_through_the_shell_git_gives_it(bridge, monkeypatch, tmp_path):
    root = _init_project(tmp_path / "projects")
    (root / "docs" / "TASKS" / "done").mkdir()
    (root / "docs" / "TASKS" / (S3 + ".md")).write_text("---\nid: %s\ncarried_from: %s\n---\n" % (S3, S0), encoding="utf-8")
    (root / "docs" / "TASKS" / "done" / "old.md").write_text("---\nid: old\ncarried_from: closed-stage\n---\n", encoding="utf-8")
    (root / "docs" / "TASKS" / (S0 + ".md")).write_text("---\nid: %s\n---\n" % S0, encoding="utf-8")
    _commit_all(root, "tasks")
    _git(root, "checkout", "-q", "-b", "task/s0-aa11")
    (root / "spec.js").write_text("red\n", encoding="utf-8")
    _commit_all(root, "stage 0")
    head = _git(root, "rev-parse", "HEAD").strip()
    _git(root, "checkout", "-q", "master")
    _git(root, "checkout", "-q", "-b", "task/holds")
    _git(root, "merge", "-q", "--no-edit", head)
    _git(root, "checkout", "-q", "master")
    _git(root, "checkout", "-q", "-b", "task/lacks")
    pol = _local_shell(monkeypatch, tmp_path)
    assert pol._carry_names("demo-proj") == {S0}, "the open file names stage 0; the one in done/ is not read"
    assert pol._carry_probe("demo-proj", S0, head, "task/holds") == {"open": True, "in": "1"}
    assert pol._carry_probe("demo-proj", S0, head, "task/lacks") == {"open": True, "in": "0"}
    assert pol._carry_probe("demo-proj", S0, "d" * 40, "task/holds") == {"open": True, "in": "gone"}
    assert pol._carry_probe("demo-proj", "no-such-stage", head, "task/holds")["open"] is False
    assert pol._carry_probe("demo-proj", S0, "", "task/holds") == {"open": True, "in": ""}, "no approved head: still says whether stage 0 is open"
    assert pol._carry_probe("demo-proj", S0, "not a sha", "task/holds") is None and pol._carry_probe("demo-proj", S0, head, "x; rm -rf /") is None


def test_a_project_whose_task_files_cannot_be_read_never_merges_a_red_test_alone(bridge, monkeypatch):
    m = bridge.module
    monkeypatch.setattr(_policy(), "_canvas_say", lambda command, timeout=60: None)
    _policy()._carry_names_seen.clear()
    _mergeable(bridge, "unread", check_expect="runs", task="demo-s0", **RED)
    allowed, _why, carried = m.merge_verdict("unread")
    assert (allowed, carried) == (False, True)


# ------------------------------------------------------------------------------------------------ 2/3. stage 0 is closed from the records

def _last_stage_record(rs, sha, **extra):
    row = dict({"task": S3, "projects": ["demo-proj"], "branch": "task/s3-dd44", "merged": True, "carried_merged_sha": sha,
                "carried_merged_from": S0}, **extra)
    with open("%s/room-s3.goal.json" % rs.SNAP_DIR, "w", encoding="utf-8") as handle:
        json.dump(row, handle)


def _squash_the_last_stage(root):
    """What the conflict resolver lands: the change as ONE new commit on the base. The stage-0 head never becomes an ancestor of it."""
    (root / "spec.js").write_text("red test\n", encoding="utf-8")
    (root / "src.js").write_text("the change that turns it green\n", encoding="utf-8")
    _commit_all(root, "the last stage, squashed")
    return _git(root, "rev-parse", "HEAD").strip()


def _is_ancestor(root, sha):
    return subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", sha, "master"], capture_output=True).returncode == 0


def _no_canvas(*args, **kwargs):
    raise RuntimeError("the canvas listing is not asked")


def test_a_squashed_last_stage_closes_stage_0_on_its_recorded_head_with_no_canvas_listing(review_server, tmp_path):
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    merged = _squash_the_last_stage(root)
    assert not _is_ancestor(root, sha), "ancestry alone cannot see this merge"
    _last_stage_record(rs, sha, merged_commit=merged)
    rs.canvas = _no_canvas                                      # a room outside the newest 40 conversations is closed all the same
    assert rs.close_carried_stage0s_once() == 1
    text = (root / "docs" / "TASKS" / "done" / (S0 + ".md")).read_text(encoding="utf-8")
    assert "- how: carried" in text
    assert rs.close_carried_stage0s_once() == 0, "closed once"


def test_stage_0_stays_open_without_a_merged_last_stage_that_recorded_this_head(review_server, tmp_path):
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    merged = _squash_the_last_stage(root)
    assert rs.close_carried_stage0s_once() == 0, "no last-stage record at all"
    _last_stage_record(rs, "c" * 40, merged_commit=merged)      # it held another head: stage 0 was redone since
    assert rs.close_carried_stage0s_once() == 0
    _last_stage_record(rs, sha, merged_commit=merged, merged=False)   # recorded, but never merged
    assert rs.close_carried_stage0s_once() == 0
    assert (root / "docs" / "TASKS" / (S0 + ".md")).exists() and not (root / "docs" / "TASKS" / "done").exists()


def test_stage_0_is_closed_by_ancestry_when_its_head_reached_the_base_by_an_ordinary_merge(review_server, tmp_path):
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    _advance_base(root)
    _git(root, "merge", "-q", "--no-edit", sha)
    assert _is_ancestor(root, sha)
    rs.canvas = _no_canvas
    assert rs.close_carried_stage0s_once() == 1


def test_a_stage_0_room_that_is_not_approved_or_is_already_merged_is_left_to_the_sweep_untouched(review_server, tmp_path):
    rs = review_server
    root, sha = _split_project(rs, tmp_path, carried=False)
    _advance_base(root)
    _git(root, "merge", "-q", "--no-edit", sha)
    assert rs.close_carried_stage0s_once() == 0, "not approved to be carried: the ordinary merge-and-close path owns it"


def test_the_sweep_runs_on_its_own_thread_started_with_the_server():
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "review-server"), encoding="utf-8").read()
    assert 'threading.Thread(target=carried_close_loop, daemon=True, name="carried-close").start()' in source


def test_the_merged_last_stages_name_the_stage_0_heads_they_contained():
    parked = _mod("rigcore.common.parked")
    rows = [{"merged": True, "carried_merged_sha": SHA, "carried_merged_from": S0, "projects": ["p"], "merged_commit": "m1"},
            {"merged": False, "carried_merged_sha": NEW, "carried_merged_from": S0, "projects": ["p"]},
            {"merged": True, "projects": ["p"]}]
    assert parked.merged_carries(rows) == {("p", S0, SHA): "m1"}


# ------------------------------------------------------------------------------------------------ 6. conflict or fault

def test_a_rig_fault_while_merging_the_head_in_is_not_a_conflict(review_server, tmp_path, monkeypatch):
    rs = review_server
    root, sha = _split_project(rs, tmp_path)
    _advance_base(root)                                         # a real merge, not a fast-forward, so the hook below runs
    ws = _canvas_shell(rs, monkeypatch, tmp_path)
    tree = _room_tree(root, ws, "task/s3-dd44")
    hook = root / ".git" / "hooks" / "pre-merge-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    before = _git(tree, "rev-parse", "HEAD").strip()
    state, note = rs.merge_stage0_head("/workspace/room", sha)
    assert state == "fault" and "no conflict" in note
    assert _git(tree, "rev-parse", "HEAD").strip() == before and _git(tree, "status", "--porcelain").strip() == "", "the merge was aborted"
    assert rs.merge_stage0_head("/workspace/room", "not a sha")[0] == "fault"
    assert rs.merge_stage0_head("", sha)[0] == "fault"

    def refuse(*args, **kwargs):
        raise OSError("canvas down")
    monkeypatch.setattr(rs, "post_json", refuse)
    assert rs.merge_stage0_head("/workspace/room", sha)[0] == "fault"


def test_a_fault_drops_the_room_and_retries_while_a_conflict_parks_the_task(review_server, tmp_path):
    rs = review_server
    parked = _mod("rigcore.common.parked")
    said, dropped = [], []
    rs.rig_notify_rooms = lambda text, room="": said.append(text)
    rs.drop_unguarded_room = lambda *a, **k: dropped.append(a) or "room deleted"
    answer, status = rs.hold_stage0_carry("demo-proj", S3, "abcd1234ef", "/workspace/room", ["task/s3-dd44"], True, "canvas shell refused", fault=True)
    assert status == 503 and len(dropped) == 1 and said == [], "a transient refusal: the dispatcher tries again, nobody is told"
    assert parked.read_parks(rs.SNAP_DIR).get("demo-proj/" + S3) is None, "nothing is parked"
    answer, status = rs.hold_stage0_carry("demo-proj", S3, "abcd1234ef", "/workspace/room", ["task/s3-dd44"], True, "conflicts with the base")
    assert status == 409 and len(said) == 1 and parked.read_parks(rs.SNAP_DIR)["demo-proj/" + S3]["kind"] == "carry_conflict"


def test_the_dispatch_treats_a_fault_and_a_missing_tree_as_faults_and_only_a_conflict_as_a_conflict():
    source = conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "review-server"))
    assert 'if state in ("conflict", "fault"):' in source and 'fault=state == "fault")' in source
    assert "has no tree of its own to merge the stage-0 test into\" % task, fault=True)" in source


# ------------------------------------------------------------------------------------------------ 7. a measurement split carries nothing

def test_a_measurement_split_gives_its_last_stage_no_carry(tmp_path):
    sp = _mod("rigcore.split")
    prompts = _mod("rigcore.common.prompts")
    root = _kontrl_repo(tmp_path)
    zero = dict(_zero(), check_expect="measures")
    own = _stages("npx playwright test tests/e2e/a.spec.ts", "npx playwright test tests/e2e/b.spec.ts", "e2e kontrl")
    got = sp.run_split(str(root), APP, "small-1", _model(own), str(tmp_path / "projects"), force=True, min_stages=1, first_stage=zero, date="2026-10-14")
    assert got["status"] == "split", got.get("why")
    files = got["files"]
    s0, s3 = files["docs/TASKS/small-1-s0-measure-it.md"], files["docs/TASKS/small-1-s3-c-spec.md"]
    assert "check_expect: measures" in s0
    assert "carried_from" not in s3 and "red on purpose" not in s3 and "not merged alone" not in s3
    assert "depends_on: small-1-s2-b-spec\n" in s3, "it waits for the stage before it only"
    assert prompts.CARRIED_TEST_RULE not in prompts.done_when("e2e kontrl", "x", "kontrl", "k", carried="")


# ------------------------------------------------------------------------------------------------ 9. the arbiter's revival cap

def test_a_dismissed_blocker_goes_back_to_the_arbiter_once_per_head():
    arbiter = _mod("rigcore.review.arbiter")
    blocker = {"where": "src/a.js:10", "what": "the guard is missing", "severity": "blocker"}
    other = {"where": "src/b.js:3", "what": "an unchecked null", "severity": "blocker"}
    fresh, seen = arbiter.revive_once([blocker], [], "h1")
    assert fresh == [blocker]
    again, seen = arbiter.revive_once([blocker, other], seen, "h1")
    assert again == [other], "the same blocker on the same head is a finding, not another ruling"
    later, seen = arbiter.revive_once([blocker], seen, "h2")
    assert later == [blocker], "a new head is a new question"
    for number in range(60):
        _f, seen = arbiter.revive_once([{"where": "x.js:1", "what": "w%d" % number}], seen, "h3")
    assert len(seen) == arbiter.DISMISSED_KEEP


def test_the_reviewer_asks_the_arbiter_only_about_the_blockers_not_yet_revived_on_this_head():
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "review", "landing.py"), encoding="utf-8").read()
    assert "revived, asked = _arbiter.revive_once(blockers, prow.get(\"review_revived\"), judged_head)" in source
    assert "findings = findings + blockers" in source and "disputed += [f for f in revived if f not in disputed]" in source
