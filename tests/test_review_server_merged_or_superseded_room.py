"""rig-autodispatch-2026-09-27-a-merged-or-superseded-room-still-reads-as-holding-it (review-server
half): `dispatch_room_holds()`/`dispatch_project_guard()` - the guard the panel's own dispatch button
already obeys - never looked at a room's `merged` tag or at which attempt of a task is recommended, so
pie-js-19 (room 0b043ca4, `tags.merged: "True"`) and pie-js-15 (room 0c6429f5, the legacy, broken-tree
attempt superseded by 902c23b8) both still refused a re-dispatch with "room X is already on it". Also
covers `close_task_on_verdict()`'s own extension: a room the bridge recorded as `merged` closes the
task file even when the merge gate itself said no (an owner's overrule), and `dash_tasks()`'s new
`merged`/`recommended_cid` fields on a task row.
"""
import subprocess
import time

import conftest


def _iso(seconds_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - seconds_ago))


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _init_project(projects_root, project="demo-proj"):
    root = projects_root / project
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")
    (root / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
    return root


def _write_task(root, task_id, acceptance="it works"):
    """Written *and committed* - the realistic shape (`add_task_write()` already commits every task
    file the moment it is filed) and the shape `close_task_on_verdict()` now needs: rig-panel-2026-09-28
    moves the file through a scratch integration worktree cut from HEAD, so an uncommitted file is not
    there to move at all."""
    path = root / "docs" / "TASKS" / (task_id + ".md")
    path.write_text(
        "---\nid: %s\nproject: demo-proj\nsource: owner\nseverity: minor\n"
        "acceptance: \"%s\"\ngenerated_by: test\nproposed_on: 2026-09-27\n---\n\n# %s\n"
        % (task_id, acceptance, task_id), encoding="utf-8")
    _git(root, "add", "docs/TASKS/%s.md" % task_id)
    _git(root, "commit", "-q", "-m", "task: %s" % task_id)
    return path


def _conversations(rows):
    return [{
        "id": row["cid"], "execution_status": row["status"],
        "tags": {"project": row.get("project", "demo-proj"), "task": row["task"],
                 "branch": row.get("branch", ""), "workdir": row.get("workdir", ""),
                 "merged": row.get("merged", ""), "source": "panel-dispatch"},
        "updated_at": row.get("updated_at", _iso(60)),
    } for row in rows]


# ───────────────────────────── dispatch_room_holds(): merged holds nothing ─────────────────────────

def test_dispatch_room_holds_merged_holds_nothing_whatever_the_status(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs.room_last_step = lambda cid, created="": time.time() - 5
    for status in ("running", "idle", "waiting_for_confirmation", "stuck", "finished"):
        assert rs.dispatch_room_holds(status, "cid1", _iso(5), merged=True) is False, status
    # Unchanged when not merged.
    assert rs.dispatch_room_holds("running", "cid1", _iso(5), merged=False) is True


# ───────────────────────────── dispatch_project_guard(): pie-js-19 and pie-js-15, replayed ─────────

def test_guard_a_merged_same_task_room_no_longer_blocks_pie_js_19(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs.canvas = lambda path, timeout=60: {"items": _conversations([
        {"cid": "0b043ca4xx", "status": "idle", "task": "pie-js-19", "merged": "True"},
    ])}
    refusal = rs.dispatch_project_guard("demo-proj", "pie-js-19")
    assert refusal is None, refusal


def test_guard_a_superseded_same_task_room_no_longer_blocks_pie_js_15(tmp_path):
    """0c6429f5 is `finished` already (dispatch_room_holds would already exclude it on status alone),
    so this proves the *recommended_cid* branch specifically: an *active* (idle) same-task room that
    is not the known recommended attempt must not block either."""
    rs = conftest.load_review_server(tmp_path)
    rs.canvas = lambda path, timeout=60: {"items": _conversations([
        {"cid": "0c6429f5xx", "status": "idle", "task": "pie-js-15"},
    ])}
    refusal = rs.dispatch_project_guard("demo-proj", "pie-js-15", recommended_cid="902c23b8")
    assert refusal is None, refusal
    # The recommended one itself still blocks.
    rs.canvas = lambda path, timeout=60: {"items": _conversations([
        {"cid": "902c23b8xx", "status": "idle", "task": "pie-js-15"},
    ])}
    refusal2 = rs.dispatch_project_guard("demo-proj", "pie-js-15", recommended_cid="902c23b8")
    assert refusal2 is not None
    assert "902c23b8" in refusal2["error"]


def test_guard_unchanged_when_no_recommendation_is_known(tmp_path):
    """recommended_cid="" (the default, and what dispatch_task() passes when tasks() itself failed to
    answer) must not change today's behaviour: any active same-task room still blocks."""
    rs = conftest.load_review_server(tmp_path)
    rs.canvas = lambda path, timeout=60: {"items": _conversations([
        {"cid": "aaaaaaaa11", "status": "running", "task": "demo-a"},
    ])}
    refusal = rs.dispatch_project_guard("demo-proj", "demo-a")
    assert refusal is not None
    assert "aaaaaaaa" in refusal["error"]


# ───────────────────────────── close_task_on_verdict(): merged closes even over a shut gate ────────

def test_close_task_on_verdict_merged_closes_even_when_mergeok_is_false(tmp_path):
    """pie-js-19: merged=True, mergeok=False (3 review rounds, no verdict, owner overruled)."""
    rs = conftest.load_review_server(tmp_path)
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_task(root, "pie-js-19")
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "pie-js-19",
            "merged": "True", "mergedcommit": _git(root, "rev-parse", "HEAD").strip(), "mergeok": "False", "mergewhy": "review завершилось без вердикту",
            "outcome": "done"}
    target = rs.close_task_on_verdict("0b043ca4", tags)
    assert target, "expected the file to move to done/"
    assert not (root / "docs" / "TASKS" / "pie-js-19.md").exists()
    assert (root / "docs" / "TASKS" / "done" / "pie-js-19.md").exists()


def _room_branch(root, name="task/demo-a-4301e134"):
    """A room branch with one commit of its own that nobody merged (the pie-js-12-s4 shape)."""
    _git(root, "checkout", "-q", "-b", name)
    (root / "feature.txt").write_text("work\n", encoding="utf-8")
    _git(root, "add", "feature.txt")
    _git(root, "commit", "-q", "-m", "room work")
    _git(root, "checkout", "-q", "master")
    return name


def test_close_task_on_verdict_done_plus_open_gate_but_unmerged_leaves_the_file(tmp_path):
    """4301e134: outcome done, gate open, branch never merged - not a close, whatever the room said."""
    rs = conftest.load_review_server(tmp_path)
    root = _init_project(tmp_path / "projects")
    _write_task(root, "demo-a")
    branch = _room_branch(root)
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "demo-a", "branch": branch,
            "outcome": "done", "mergeok": "True"}
    assert rs.close_task_on_verdict("4301e134", tags) == ""
    assert (root / "docs" / "TASKS" / "demo-a.md").exists()
    assert not (root / "docs" / "TASKS" / "done" / "demo-a.md").exists()


def test_close_task_on_verdict_merged_tag_but_branch_not_in_base_leaves_the_file(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    root = _init_project(tmp_path / "projects")
    _write_task(root, "demo-a")
    branch = _room_branch(root)
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "demo-a", "branch": branch,
            "merged": "True", "outcome": "done", "mergeok": "True"}
    assert rs.close_task_on_verdict("4301e134", tags) == ""
    assert (root / "docs" / "TASKS" / "demo-a.md").exists()


def test_close_task_on_verdict_merged_and_contained_moves_with_a_truthful_message(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    root = _init_project(tmp_path / "projects")
    _write_task(root, "demo-a")
    branch = _room_branch(root)
    _git(root, "merge", "-q", "--no-ff", "-m", "merge room", branch)
    tip = _git(root, "rev-parse", branch).strip()
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "demo-a", "branch": branch,
            "merged": "True"}
    assert rs.close_task_on_verdict("4301e134", tags)
    assert (root / "docs" / "TASKS" / "done" / "demo-a.md").exists()
    assert _git(root, "log", "-1", "--format=%s").strip() == "file: demo-a merged at %s, task moved to done/" % tip[:12]


def test_close_task_on_verdict_squash_merged_branch_is_proved_by_the_recorded_commit(tmp_path):
    """A squash merge never makes the branch head an ancestor; the bridge's `mergedcommit` is the proof."""
    rs = conftest.load_review_server(tmp_path)
    root = _init_project(tmp_path / "projects")
    _write_task(root, "demo-a")
    branch = _room_branch(root)
    _git(root, "merge", "-q", "--squash", branch)
    _git(root, "commit", "-q", "-m", "squash room")
    squash = _git(root, "rev-parse", "HEAD").strip()
    _git(root, "branch", "-q", "-D", branch)
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "demo-a", "branch": branch,
            "merged": "True", "mergedcommit": squash[:12]}
    assert rs.close_task_on_verdict("4301e134", tags)
    assert (root / "docs" / "TASKS" / "done" / "demo-a.md").exists()


def test_the_closing_commit_regex_reads_both_message_shapes(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    for subject in ("file: demo-a merged, task moved to done/", "file: demo-a merged at abc1234def56, task moved to done/"):
        assert rs._TP_DONE_COMMIT_RE.match(subject).group(1) == "demo-a"


def test_close_task_on_verdict_neither_signal_leaves_the_file_open(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_task(root, "demo-a")
    tags = {"source": "panel-dispatch", "project": "demo-proj", "task": "demo-a",
            "outcome": "", "mergeok": "False", "merged": "False"}
    target = rs.close_task_on_verdict("cid1", tags)
    assert target == ""
    assert (root / "docs" / "TASKS" / "demo-a.md").exists()


# ───────────────────────────── dash_tasks(): merged / recommended_cid on the task row ──────────────

def test_dash_tasks_row_carries_a_merged_field_and_a_recommended_cid_key(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_task(root, "demo-a")
    rs.canvas = lambda path, timeout=60: {"items": _conversations([
        {"cid": "aaaaaaaa1111222233334444", "status": "idle", "task": "demo-a"},
    ])}
    out = rs.dash_tasks()
    rows = (out.get("demo-proj") or {}).get("open") or []
    row = next(r for r in rows if r["id"] == "demo-a")
    assert row["room"].get("merged") is False           # tag absent -> False, never missing
    assert row["room"].get("cid") == "aaaaaaaa"
    assert "recommended_cid" in row                      # "" when tasks() cannot resolve one - never absent


def test_dash_tasks_closes_a_merged_tasks_file_automatically_pie_js_19(tmp_path):
    """A merged task whose file is still open gets moved to done/ through dash_tasks()'s own existing
    merge-bookkeeping pass (close_task_on_verdict()) - not left open for a person to notice by hand.
    pie-js-19, measured live: merged=True, mergeok=False (an owner's overrule), file still in
    docs/TASKS/."""
    rs = conftest.load_review_server(tmp_path)
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_task(root, "pie-js-19")
    branch = _room_branch(root, "task/pie-js-19-0b043ca4")
    _git(root, "merge", "-q", "--no-ff", "-m", "merge room", branch)
    rs.canvas = lambda path, timeout=60: {"items": _conversations([
        {"cid": "0b043ca40e2e486d98014e7ce3dd7f69", "status": "finished", "task": "pie-js-19", "branch": branch,
         "merged": "True"},
    ])}
    out = rs.dash_tasks()
    rows = (out.get("demo-proj") or {}).get("open") or []
    assert not any(r["id"] == "pie-js-19" for r in rows), "expected the merged task's file to have closed"
    assert (out.get("demo-proj") or {}).get("done") == 1
    assert (root / "docs" / "TASKS" / "done" / "pie-js-19.md").exists()
