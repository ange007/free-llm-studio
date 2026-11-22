"""rig-bridge-2026-09-30-a-re-dispatched-task-inherits-the-broken-branch.

Fixtures shaped like the two measured rooms:
  * 69368c1b (vicus-prod-47): re-dispatched onto task/...-decbf9ea of failed room 8d7a5ef7, reported `done`
    while the measured run stayed "vicus: Tests: 12 failed, 290 passed (657 assertions)";
  * bae59ec2 (foundation-test-12): continued ada09bb7's branch, reported `done`, the task's own package run
    was never reached ("theme-core: не дійшов прогін (зупинився раніше на іншому пакеті)").

The host half (`redispatch_base`) runs against a real scratch git repository, the rules are the real
`rigcore.outcome`, the gate is the real `rigcore.merge.policy.room_outcome_blocks`."""
import io
import json
import os
import subprocess

import conftest

import rigcore.outcome as outcome

VICUS_LINE = "vicus: Tests: 12 failed, 290 passed (657 assertions)"
THEME_LINE = "theme-core: не дійшов прогін (зупинився раніше на іншому пакеті)"
OLD_CID = "8d7a5ef7-0000-4000-8000-000000000001"
THEME_CID = "ada09bb7-0000-4000-8000-000000000002"


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout.strip()


def _project(tmp_path, branch):
    """A repo with master and `branch` one commit ahead of it; returns (projects_root, root, tip sha)."""
    projects = tmp_path / "projects"
    root = projects / "demo-proj"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "a.txt").write_text("one\n", encoding="utf-8")
    _git(root, "add", "a.txt")
    _git(root, "commit", "-q", "-m", "init")
    _git(root, "checkout", "-q", "-b", branch)
    (root / "a.txt").write_text("broken\n", encoding="utf-8")
    _git(root, "commit", "-q", "-am", "broken work")
    tip = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "master")
    return projects, root, tip


def _goal(tmp_path, cid, **fields):
    (tmp_path / "run-snapshots").mkdir(exist_ok=True)
    with io.open(str(tmp_path / "run-snapshots" / (cid + ".goal.json")), "w", encoding="utf-8") as fh:
        json.dump(fields, fh)


def _server(tmp_path, projects, failures=None):
    path = tmp_path / "room-failures.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in (failures or [])), encoding="utf-8")
    return conftest.load_review_server(
        tmp_path, env={"PROJECTS_ROOT": str(projects), "ROOM_FAILURES_OUT": str(path)})


def _vicus_row(branch, tip, **extra):
    # the red-gate rounds of this red run are spent (`check_fix_rounds`): while one is still owed the work is unverified, not rejected, and the branch
    # is continued (2026-11-22, tests/test_red_gate_waits_for_a_place_2026_11_22.py) - the new room these tests judge comes after the rounds
    row = {"branch": branch, "task": "vicus-prod-47", "projects": ["demo-proj"], "last_try": 100,
           "outcome": "done", "test_green": False, "test_line": VICUS_LINE, "test_head": tip, "check_fix_rounds": 2, "rounds_split": 1}
    row.update(extra)
    return row


# ---------------------------------------------------------------- the pure rules

def test_done_over_a_red_run_is_not_accepted_and_names_the_run():
    assert "12 failed" in outcome.done_claim_problem({"outcome": "done", "test_green": False, "test_line": VICUS_LINE})


def test_done_over_an_unreached_package_is_not_accepted():
    problem = outcome.done_claim_problem({"outcome": "done", "test_green": None, "test_line": THEME_LINE})
    assert problem and "не виміряно" in problem


def test_done_over_a_green_run_or_no_run_is_left_alone():
    assert outcome.done_claim_problem({"outcome": "done", "test_green": True, "test_line": "Tests: 9 passed"}) == ""
    assert outcome.done_claim_problem({"outcome": "done"}) == ""          # docs-only: merge_allowed decides
    assert outcome.done_claim_problem({"outcome": "partial", "test_green": False}) == ""


def test_the_checkpoint_is_taken_only_when_measured_and_strictly_better():
    best = lambda failed: {"ref": "refs/rig/best/x", "sha": "a" * 40, "failed": failed}     # noqa: E731
    assert outcome.choose_base("master", {"failed": 12}, best(3), "why")["kind"] == "best"
    assert outcome.choose_base("master", {"failed": 12}, best(12), "why")["kind"] == "target"
    assert outcome.choose_base("master", {"failed": 3}, best(12), "why")["kind"] == "target"
    assert outcome.choose_base("master", {"failed": 12}, best(None), "why")["kind"] == "target"
    assert outcome.choose_base("master", {"failed": None}, best(5), "why")["kind"] == "best"
    assert outcome.choose_base("master", {"failed": 12}, None, "why")["ref"] == "master"
    assert outcome.choose_base("master", {"failed": 12}, None, "why")["line"].startswith("база: master - why")


# ---------------------------------------------------------------- the merge gate

def test_the_gate_blocks_done_over_red_and_unmeasured_but_not_over_green():
    import rigcore.merge.policy as policy
    blocks = policy.room_outcome_blocks
    assert "done" in blocks({"outcome": "done", "test_green": False, "test_line": VICUS_LINE})
    assert THEME_LINE[:20] in blocks({"outcome": "done", "test_green": None, "test_line": THEME_LINE})
    assert blocks({"outcome": "done", "test_green": True, "test_line": "Tests: 9 passed"}) == ""
    assert blocks({"outcome": "done"}) == ""
    assert "blocked" in blocks({"outcome": "blocked"})


def test_merge_allowed_says_why_for_done_over_red(monkeypatch):
    import rigcore.merge.policy as policy
    monkeypatch.setattr(policy._records, "recall_goal", lambda cid: {
        "outcome": "done", "test_green": False, "test_line": VICUS_LINE, "review_ok": True})
    may, why = policy.merge_allowed("69368c1b")
    assert may is False and "12 failed" in why


# ---------------------------------------------------------------- the round is told once and counts as failed

def test_a_rejected_done_tells_the_room_once_and_counts_its_own_round(monkeypatch):
    import rigcore.review.claim as claim
    store = {"outcome": "done", "test_green": False, "test_line": VICUS_LINE, "branch": "task/x-1",
             "auto_fix_rounds": 0}
    sent = []
    monkeypatch.setattr(claim._records, "recall_goal", lambda cid: dict(store))
    monkeypatch.setattr(claim._records, "save_goal", lambda cid, row: store.update(row))
    monkeypatch.setattr(claim._room, "deliver_review", lambda cid, branch, text, projects=None: sent.append(text) or True)
    monkeypatch.setattr(claim._notify, "card_note", lambda cid, text, keyboard=None: None)
    real = claim._settings.get
    monkeypatch.setattr(claim._settings, "get", lambda key, project=None: False if key == claim.TERMINAL_SETTING else real(key, project))   # the retry path, switched off
    assert "12 failed" in claim.reject_done_over_bad_run("69368c1b")
    assert store["done_refused_rounds"] == 1 and store["auto_fix_rounds"] == 0   # not a review round
    assert len(sent) == 1 and "Your `done` was refused: the last run is red" in sent[0]
    assert claim.reject_done_over_bad_run("69368c1b") == ""          # said once
    assert len(sent) == 1 and store["done_refused_rounds"] == 1


# ---------------------------------------------------------------- the package that never ran is named

def test_an_unreached_package_names_where_the_loop_stopped():
    import rigcore.gate.tests as gate
    green, line, _excerpt, _scope = gate.verdict_for_touched_packages(
        1, ["theme-core"], {"app-kernel": "Tests  3 passed (3)"})
    assert green is None
    assert outcome.NOT_REACHED in line and "app-kernel" in line


# ---------------------------------------------------------------- the base choice on a real repository

def test_69368c1b_shape_starts_from_the_working_branch_not_the_failed_tip(tmp_path):
    branch = "task/demo-proj-vicus-prod-47-decbf9ea"
    projects, root, tip = _project(tmp_path, branch)
    _git(root, "update-ref", "refs/rig/best/" + OLD_CID, tip)
    _goal(tmp_path, OLD_CID, **_vicus_row(branch, tip, round_snapshots=[{"head": tip, "failed": 12}]))
    rs = _server(tmp_path, projects)
    got = rs.redispatch_base("demo-proj", "vicus-prod-47")
    assert got["kind"] == "target" and got["ref"] == "master" and got["refusal"] == ""
    assert got["line"].startswith("база: master - ") and "8d7a5ef7" in got["line"]
    assert _git(root, "rev-parse", "--verify", "refs/heads/" + branch) == tip      # the old branch is kept


def test_a_better_measured_checkpoint_is_the_base(tmp_path):
    branch = "task/demo-proj-vicus-prod-47-decbf9ea"
    projects, root, tip = _project(tmp_path, branch)
    mid = _git(root, "rev-parse", "master")
    _git(root, "update-ref", "refs/rig/best/" + OLD_CID, mid)
    _goal(tmp_path, OLD_CID, **_vicus_row(branch, tip, round_snapshots=[{"head": mid, "failed": 2}]))
    got = _server(tmp_path, projects).redispatch_base("demo-proj", "vicus-prod-47")
    assert got["kind"] == "best" and got["ref"] == "refs/rig/best/" + OLD_CID
    assert got["line"].startswith("база: " + mid[:12])


def test_bae59ec2_shape_an_unmeasured_done_is_not_continued(tmp_path):
    branch = "task/libs-foundation-foundation-test-12-theme-cor-ada09bb7"
    projects, root, tip = _project(tmp_path, branch)
    _goal(tmp_path, THEME_CID, branch=branch, task="foundation-test-12", projects=["demo-proj"],
          last_try=100, outcome="done", test_green=None, test_line=THEME_LINE, test_head=tip)
    got = _server(tmp_path, projects).redispatch_base("demo-proj", "foundation-test-12")
    assert got["kind"] == "target" and got["ref"] == "master"


def test_an_open_room_failures_record_also_means_a_fresh_base(tmp_path):
    branch = "task/demo-proj-fix-thing-aaaa1111"
    projects, root, tip = _project(tmp_path, branch)
    _goal(tmp_path, "aaaa1111-0000-4000-8000-000000000003", branch=branch, task="fix-thing",
          projects=["demo-proj"], last_try=100)
    failure = {"cid8": "aaaa1111", "key": "aaaa1111:gave-up-early", "reasons": ["gave-up-early"]}
    assert _server(tmp_path, projects, [failure]).redispatch_base("demo-proj", "fix-thing")["kind"] == "target"
    resolved = [failure, {"cid8": "aaaa1111", "resolved": True}]
    assert _server(tmp_path, projects, resolved).redispatch_base("demo-proj", "fix-thing") is None


def test_a_good_earlier_attempt_is_still_continued(tmp_path):
    branch = "task/demo-proj-fix-thing-bbbb2222"
    projects, root, tip = _project(tmp_path, branch)
    _goal(tmp_path, "bbbb2222-0000-4000-8000-000000000004", branch=branch, task="fix-thing",
          projects=["demo-proj"], last_try=100, outcome="done", test_green=True, test_line="Tests: 9 passed")
    assert _server(tmp_path, projects).redispatch_base("demo-proj", "fix-thing") is None
    assert _server(tmp_path, projects).redispatch_base("demo-proj", "never-dispatched") is None


def test_the_tree_is_put_on_the_checkpoint_ref_when_one_is_chosen(tmp_path):
    projects, root, tip = _project(tmp_path, "task/demo-proj-x-cccc3333")
    rs = _server(tmp_path, projects)
    seen = {}

    def fake_post(url, body, **kw):
        seen["script"] = body["command"]
        return {"stdout": "HEAD:" + tip}
    rs.post_json = fake_post
    rs.repoint_to_working_branch("demo-proj", "/workspace/demo-proj", "newroom", ref="refs/rig/best/" + OLD_CID)
    assert "reset -q --hard refs/rig/best/" + OLD_CID in seen["script"]
    rs.repoint_to_working_branch("demo-proj", "/workspace/demo-proj", "newroom")
    assert "reset -q --hard refs/heads/master" in seen["script"]


def test_done_with_only_an_unmeasured_note_ended_badly():
    # Room bae59ec2 (2026-09-30): `done`, no test_line, the bridge's note under test_unmeasured.
    row = {"outcome": "done", "test_line": "",
           "test_unmeasured": "libs/@foundation: theme-core: не дійшов прогін (зупинився раніше на іншому пакеті)"}
    assert "не виміряно" in outcome.run_problem(row)
    assert outcome.attempt_ended_badly(row)


def test_an_unmeasured_note_does_not_override_a_measured_green_run():
    row = {"outcome": "done", "test_green": True, "test_line": "Tests: 12 passed",
           "test_unmeasured": "x: не дійшов прогін"}
    assert outcome.run_problem(row) == ""
