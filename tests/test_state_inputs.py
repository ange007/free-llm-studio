"""The state model's inputs (`rigcore.state.inputs`, design 2026-10-22 step 1): one gather, every source stamped, a failed source keeps its last
value, nothing is written, nothing secret is kept. Tier 1: a real directory tree and a real git repository in tmp_path, a stub canvas."""
import json
import os
import subprocess
import time

import conftest  # noqa: F401  - puts this checkout's rigcore on the path
import rigcore.common.holds as holds
import rigcore.state.capture as capture
import rigcore.state.inputs as inputs

NOW = 1792657000.0
KEY = "sk-abcdefghijklmnopqrstuvwxyz0123456789"
PROJECT = "alpha"
OPEN = "alpha-1-open-task"
DONE = "alpha-0-done-task"
CID = "11111111-1111-4111-8111-111111111111"
REVIEWER = "22222222-2222-4222-8222-222222222222"
QUIET = "33333333-3333-4333-8333-333333333333"
BRANCH = "task/alpha-alpha-1-open-task-11111111"


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.test", "-c", "commit.gpgsign=false", *args],
                   check=True, capture_output=True)


def task_file(task_id, body="- [ ] one\n- [x] two\n", extra=""):
    return "---\nseverity: major\n%sdepends_on: alpha-0-done-task\n---\n# %s\n\nThe first sentence says what this is about. More words.\n\n%s" % (extra, task_id, body)


def make_world(tmp_path):
    root = tmp_path / "projects"
    repo = root / PROJECT
    (repo / "docs" / "TASKS" / "done").mkdir(parents=True)
    (repo / "docs" / "TASKS" / (OPEN + ".md")).write_text(task_file(OPEN))
    (repo / "docs" / "TASKS" / "done" / (DONE + ".md")).write_text(task_file(DONE))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "branch", BRANCH)
    git(repo, "checkout", "-q", BRANCH)
    (repo / "work.txt").write_text("work\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "work")
    git(repo, "tag", "attempt/old-head")
    git(repo, "checkout", "-q", "main")
    snap, reviews, panel, dispatch = (tmp_path / n for n in ("snap", "reviews", "panel", "dispatch"))
    for folder in (snap / "cards", reviews, panel, dispatch):
        folder.mkdir(parents=True)
    goal = {"task": OPEN, "project": PROJECT, "projects": [PROJECT], "branch": BRANCH, "created": "2026-10-22T08:00:00.000000Z", "owner_started": True,
            "objective": "SECRET OBJECTIVE " + KEY, "review_verdict": "changes", "review_findings": [{"what": "x"}], "check_cmd": "pytest -q",
            "merge_records": [{"at": NOW - 100, "path": "panel"}], "automerge_blocked": {"why": "refused with " + KEY, "key": "abc"}}
    (snap / (CID + ".goal.json")).write_text(json.dumps(goal))
    (snap / "cards" / (CID + ".json")).write_text(json.dumps({"card": {"kind": "merge", "state": "open", "at": "2026-10-22T09:00:00.123456"}}))
    (dispatch / "last.json").write_text(json.dumps({"at": NOW - 30, "rc": 0, "mode": "on", "decision": "idle", "code": "nothing",
                                                     "verdicts": {"%s/%s" % (PROJECT, OPEN): ["held", "blocked"]}}))
    (dispatch / "state.json").write_text(json.dumps({"dispatched": [{"cid": QUIET, "task": OPEN}]}))
    holds.hold(str(snap), PROJECT, holds.PROJECT, "owner", "paused for the test", indefinite=True, now=NOW - 5)
    return root, snap, reviews, panel, dispatch


def conv(cid, status, **tags):
    return {"id": cid, "execution_status": status, "created_at": "2026-10-22T08:00:00.000000Z", "updated_at": "2026-10-22T09:00:00.000000Z",
            "tags": tags, "workspace": {"working_dir": "/workspace/.worktrees/x/alpha"}, "agent": {"llm": {"model": "litellm_proxy/code"}}}


class Canvas:
    def __init__(self, items, broken=False):
        self.items, self.broken, self.calls = items, broken, []

    def __call__(self, path, timeout=30):
        self.calls.append(path)
        if self.broken:
            raise OSError("the canvas does not answer")
        if "/events/" in path:
            return {"items": [{"kind": "ConversationErrorEvent", "code": "MaxIterationsReached", "detail": "limit " + KEY, "timestamp": "2026-10-22T08:30:00Z"}]}
        return {"items": self.items, "next_page_id": None}


def env_for(tmp_path, canvas):
    root, snap, reviews, panel, dispatch = make_world(tmp_path)
    return inputs.host_env(root=str(root), snap=str(snap), reviews=str(reviews), panel_state=str(panel), bridge_state=str(tmp_path / "state.json"),
                           dispatch_state=str(dispatch), mirror=str(tmp_path / "mirror"), canvas_get=canvas, now=lambda: NOW)


def items():
    return [conv(CID, "paused", task=OPEN, project=PROJECT, branch=BRANCH, source="panel-dispatch", outcomenote="did it " + KEY, mergeok="true"),
            conv(REVIEWER, "idle", reviewof=CID, project=PROJECT),
            conv(QUIET, "error", task=OPEN, project=PROJECT, source="panel-dispatch")]


def tree_stamp(*folders):
    return {os.path.join(d, n): os.stat(os.path.join(d, n)).st_mtime_ns for f in folders for d, _s, names in os.walk(str(f)) for n in names}


def test_one_gather_reads_every_source_and_stamps_it(tmp_path):
    bundle = inputs.gather_inputs(env_for(tmp_path, Canvas(items())))
    assert bundle["inputs_ok"] and bundle["version"] == 1
    assert set(bundle["inputs"]) >= {"canvas", "goal_records", "projects", "holds", "edits", "cards", "asks", "decisions", "policy", "dispatcher", "audit"}
    assert all(set(s) == {"at", "ok", "error", "n"} for s in bundle["inputs"].values())
    assert bundle["inputs"]["canvas"]["n"] == 3 and bundle["inputs"]["goal_records"]["n"] == 1


def test_a_room_row_carries_what_the_model_reads(tmp_path):
    rooms = {r["cid"]: r for r in inputs.gather_inputs(env_for(tmp_path, Canvas(items())))["rooms"]}
    mine = rooms[CID]
    assert (mine["kind"], mine["task"], mine["project"], mine["origin"], mine["status"], mine["merge_ok"], mine["has_goal"]) == (
        "attempt", OPEN, PROJECT, "owner", "paused", True, True)
    assert mine["last_step"] is not None and mine["queue"] == "code"          # a silent room's last step is read
    assert rooms[REVIEWER]["kind"] == "reviewer" and rooms[REVIEWER]["review_of"] == CID
    assert rooms[QUIET]["origin"] == "rig" and rooms[QUIET]["fail_code"] == "MaxIterationsReached"     # the dispatcher's ledger names it; the error is read


def test_open_task_files_and_the_projects_facts(tmp_path):
    entry = inputs.gather_inputs(env_for(tmp_path, Canvas(items())))["projects"][PROJECT]
    row, = entry["tasks"]
    assert (row["id"], row["severity"], row["todo"], row["boxes"], row["depends_on"]) == (OPEN, "major", 1, 2, DONE)
    assert row["about"].startswith("The first sentence") and entry["done_n"] == 1
    assert entry["stop"]["code"] == "project_paused" and entry["parallel"] == [1, False] and entry["automerge"] is False


def test_git_is_asked_once_per_project_and_answers_branches_files_and_tags(tmp_path):
    entry = inputs.gather_inputs(env_for(tmp_path, Canvas(items())))["projects"][PROJECT]["git"]
    assert entry["readable"] and entry["name"] == "main" and entry["on_base"] and not entry["staged"]
    assert entry["open"] == [OPEN] and entry["done"] == []                    # git answers for the tasks a file, a record or a room names: nothing names the done one
    assert entry["refs"]["ahead"][BRANCH] == 1 and entry["refs"]["heads"][BRANCH] != entry["sha"]
    assert list(entry["refs"]["attempts"]) == ["attempt/old-head"]
    assert entry["reopened"][OPEN] > 0                                         # the file entered the open folder with the first commit


def test_records_cards_and_the_dispatchers_verdicts_come_through(tmp_path):
    bundle = inputs.gather_inputs(env_for(tmp_path, Canvas(items())))
    view = bundle["goals"][CID]
    assert view["task"] == OPEN and view["merged_at"] == NOW - 100 and view["check_cmd"] is True and view["review_findings"] == 1
    assert "objective" not in view and "merge_records" not in view
    assert bundle["cards"][CID]["kind"] == "merge" and bundle["cards"][CID]["touched_at"] > 0
    assert bundle["dispatch"]["verdicts"] == {"%s/%s" % (PROJECT, OPEN): ["held", "blocked"]} and bundle["dispatch"]["ledger"] == [QUIET[:8]]


def test_a_failed_source_keeps_its_last_value_and_says_so(tmp_path):
    env = env_for(tmp_path, Canvas(items()))
    first = inputs.gather_inputs(env)
    env.canvas_get = Canvas([], broken=True)
    second = inputs.gather_inputs(env, prev=first)
    assert second["inputs"]["canvas"]["ok"] is False and "does not answer" in second["inputs"]["canvas"]["error"] and second["inputs_ok"] is False
    assert second["rooms"] == first["rooms"] and second["inputs"]["goal_records"]["ok"]


def test_the_gather_writes_nothing(tmp_path):
    env = env_for(tmp_path, Canvas(items()))
    before = tree_stamp(env.snap, env.reviews, env.panel_state, env.dispatch_state)
    names = sorted(before)
    inputs.gather_inputs(env)
    after = tree_stamp(env.snap, env.reviews, env.panel_state, env.dispatch_state)
    assert sorted(after) == names and after == before


def test_no_key_survives_the_bundle(tmp_path):
    bundle = inputs.gather_inputs(env_for(tmp_path, Canvas(items())))
    text = json.dumps(bundle)
    assert "abcdefghijklmnop" not in text and "SECRET OBJECTIVE" not in text


def test_a_capture_is_the_bundle_in_a_file_and_old_ones_are_pruned(tmp_path):
    bundle = inputs.gather_inputs(env_for(tmp_path, Canvas(items())))
    folder = str(tmp_path / "captures")
    path = capture.write_capture(bundle, folder, "first", now=NOW)
    assert json.load(open(path))["rooms"] == bundle["rooms"]
    old = capture.write_capture(bundle, folder, "old", now=NOW)
    os.utime(old, (NOW - 15 * 86400, NOW - 15 * 86400))
    assert capture.prune_captures(folder, now=NOW + 1) == ["old.json"] and os.path.exists(path)
