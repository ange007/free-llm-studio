"""A project can run rooms in parallel (docs/TASKS/proposed/rig-autodispatch-2026-09-27-a-project-can-
run-rooms-in-parallel.md), plus the dispatch guard fix for a finished/parked room (rig-dispatch-2026-09-
27-the-guard-blocks-on-a-finished-room).

Covers, against the *real* review-server and rig-autodispatch modules (never a re-implementation):

  * the registry's `project_entry()` / `project_parallel_of()`: the two new per-project fields (parallel-room
    limit 1-3, parallel-safe flag), both defaulting to today's behaviour (1, not safe) whatever shape
    the policy file is in.
  * `task_evidence_paths()` / `_path_overlaps()` / `branch_changed_files()`: the overlap machinery,
    against a real scratch git repository - never a stub of git.
  * `dispatch_room_holds()` / `dispatch_project_guard()` (review-server) and `project_usable()` /
    `judge_task()` (rig-autodispatch): the actual guard, replayed with fixture rooms.

Proof required by the task brief:
  - limit 2, safe: a disjoint task dispatches, an overlapping one is held with the files named, and a
    task with no evidence is held;
  - limit 1: unchanged from today;
  - not safe: unchanged even at limit 2;
  - the dispatch guard ignores finished and parked rooms and a stale paused one.

a-running-rooms-uncommitted-edits-escape-the-overlap-guard (below): a room does not commit while it
works - the bridge commits its tree only at the ending - so the overlap check above, built from
`branch_changed_files()`'s committed-only diff, saw almost nothing for a room still running and would
let a second room start on the very files the first was mid-edit on. Proof required by that fix:
  - a running room with only *uncommitted* edits to a file blocks a candidate whose evidence names it;
  - a disjoint candidate (still against that same uncommitted worktree) is allowed;
  - a room whose worktree cannot be trusted (gone, or not a real git worktree) holds - "unknown"
    counts as overlap, same rule as a task with no evidence path;
  - a base branch that has moved on since a room's branch was cut does not manufacture a false overlap
    (`git merge-base`), where the old plain two-dot range would have.
"""
import io
import pathlib
import json
import subprocess
import time

import conftest


# ───────────────────────────── git scratch repo helpers (mirrors test_task_branches.py) ─────────────────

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


def _branch_touching(root, branch, path, content="changed\n"):
    """A branch off master's current HEAD with one extra commit touching `path` - what a "room already
    working there" looks like to git, without a real worktree or a real room."""
    _git(root, "branch", branch)
    _git(root, "checkout", "-q", branch)
    full = root / path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content, encoding="utf-8")
    _git(root, "add", path)
    _git(root, "commit", "-q", "-m", "wip on " + branch)
    _git(root, "checkout", "-q", "master")


def _write_task(root, task_id, evidence="", title=None):
    path = root / "docs" / "TASKS" / (task_id + ".md")
    body = (
        "---\n"
        "id: %s\n"
        "project: demo-proj\n"
        "source: owner\n"
        "severity: minor\n"
        "evidence:\n"
        "  - \"%s\"\n"
        "acceptance: \"it works\"\n"
        "generated_by: test\n"
        "proposed_on: 2026-09-27\n"
        "---\n\n"
        "# %s\n"
    ) % (task_id, evidence.replace('"', "'"), title or task_id)
    path.write_text(body, encoding="utf-8")
    return path


def _write_policy(_state_dir, **projects):
    """Each project's own policy, in the settings registry's store (the one place it is kept)."""
    path = pathlib.Path(conftest.registry_store())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"projects": projects, "rooms.max_running": 4}), encoding="utf-8")   # the lanes are not what is tested


def _iso(seconds_ago):
    """An ISO stamp `seconds_ago` in the past, in *local* time deliberately - review-server's own
    `stamp()` reads such text with `time.mktime` (local), not `calendar.timegm` (UTC); encoding in
    local time here is what makes the "how long ago" arithmetic land right on a test runner in any
    timezone, UTC-labelled `Z` suffix or not."""
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - seconds_ago))


def _fwd(path):
    """`path` (a `pathlib.Path` or `str`) with forward slashes only - so a `PROJECTS_ROOT` built from
    it and the canvas's own `/workspace/...` tags combine into one clean path on any OS this suite
    runs on (git and `os.path.*` both take either separator; the code under test does a plain string
    `.replace("/workspace", PROJECTS_ROOT.rstrip("/"), 1)`, which only a consistent separator survives)."""
    return str(path).replace("\\", "/")


def _worktree_add(root, path, branch):
    """A real linked git worktree for `branch` at `path` - what the canvas actually cuts for a room,
    never a stub of one. `path`'s parent must already exist; `git worktree add` makes the leaf."""
    _git(root, "worktree", "add", "-q", path, branch)
    return path


def _room_workdir(project, cid):
    """The canvas's own `/workspace/...` tag for a room worktree at `<project>/.worktrees/<cid>/
    <project>` - the same shape rig-autodispatch's and review-server's `workdir` room-row field is."""
    return "/workspace/%s/.worktrees/%s/%s" % (project, cid, project)


# ───────────────────────────── project_entry / project_parallel_of ─────────────────────────────

def test_the_registry_project_entry_defaults_when_absent(tmp_path):
    level, rooms, safe = conftest.registry().project_entry("nobody-touched-this", {})
    assert (level, rooms, safe) == ("auto-review", 1, False)


def test_the_registry_project_entry_reads_the_old_plain_string_shape(tmp_path):
    """Every project on disk today is `{"proj": "auto-merge"}` - installing this must read that
    exactly as before: level from the string, parallel fields at their defaults."""
    level, rooms, safe = conftest.registry().project_entry("kontrl", {"kontrl": "auto-merge"})
    assert (level, rooms, safe) == ("auto-merge", 1, False)


def test_the_registry_project_entry_reads_the_dict_shape_and_clamps(tmp_path):
    policy = {"components/pie-js": {"level": "auto-review", "parallel_rooms": 9, "parallel_safe": True}}
    level, rooms, safe = conftest.registry().project_entry("components/pie-js", policy)
    assert level == "auto-review"
    assert rooms == 3          # clamped to the registry's range
    assert safe is True


def test_parallel_of_defaults_and_dict():
    """The one reader of a project's limit and flag (rigcore.common.places) - rig-autodispatch's own copy is gone."""
    from rigcore.common import places
    assert places.parallel_of({}.get("anything")) == (1, False)
    assert places.parallel_of({"parallel_rooms": 2, "parallel_safe": True}) == (2, True)
    assert places.parallel_of({"parallel_rooms": 9, "parallel_safe": 1}) == (3, True)
    assert places.parallel_of("auto-merge") == (1, False)


# ───────────────────────────── evidence paths / overlap / git diff ─────────────────────────────

def test_review_server_task_evidence_paths_extracts_backtick_paths(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_task(root, "demo-a", evidence="touches `src/a.js` and also `docs/contract.md`")
    got = rs.task_evidence_paths("demo-proj", "demo-a")
    assert "src/a.js" in got
    assert "docs/contract.md" in got


def test_review_server_task_evidence_paths_empty_when_none_named(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _write_task(root, "demo-b", evidence="a plain sentence, no backticks at all")
    assert rs.task_evidence_paths("demo-proj", "demo-b") == []
    assert rs.task_evidence_paths("demo-proj", "does-not-exist") == []


def test_review_server_path_overlaps_directions_and_equality(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    assert rs._path_overlaps("src/a.js", "src/a.js") is True
    assert rs._path_overlaps("src", "src/a.js") is True
    assert rs._path_overlaps("src/a.js", "src") is True
    assert rs._path_overlaps("src/a.js", "src/b.js") is False
    assert rs._path_overlaps("", "src/a.js") is False


def test_review_server_branch_changed_files_real_git_repo(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _branch_touching(root, "task/room-a", "src/a.js")
    got = rs.branch_changed_files("demo-proj", "task/room-a")
    assert got == ["src/a.js"]
    assert rs.branch_changed_files("demo-proj", "no-such-branch") is None
    assert rs.branch_changed_files("demo-proj", "") is None


def test_autodispatch_branch_changed_files_and_evidence_paths_match_review_server(tmp_path):
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(tmp_path / "projects")})
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _branch_touching(root, "task/room-a", "src/a.js")
    _write_task(root, "demo-a", evidence="touches `src/a.js`")
    assert ad.room_branch_files("demo-proj", "task/room-a") == ["src/a.js"]
    assert ad.task_named_paths("demo-proj", "demo-a") == ["src/a.js"]
    assert ad.paths_overlap("src/a.js", "src/a.js") is True


# ───────────────────────────── dispatch_room_holds (review-server) ─────────────────────────────

def test_dispatch_room_holds_matrix(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    ago = {"cidfresh": 300, "cidstale": 7 * 3600}                      # a room's last agent step, seconds ago
    rs.room_last_step = lambda cid, created="": time.time() - ago.get(cid, 5)
    for status in ("running", "starting", "idle", "waiting_for_confirmation"):
        assert rs.dispatch_room_holds(status, "cid1", "") is True, status
    for status in ("finished", "error", "stopped", "stuck", "parked", "merged", "abandoned", ""):      # stuck releases its place (owner, 2026-11-10)
        assert rs.dispatch_room_holds(status, "cid1", "") is False, status
    # paused, fresh: holds
    assert rs.dispatch_room_holds("paused", "cidfresh", "") is True
    # paused, no agent step for HOLD_SILENT_MIN (6h): stale, does not hold
    assert rs.dispatch_room_holds("paused", "cidstale", "") is False


def test_dispatch_paused_is_stale_true_when_handed_over(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    snap_dir = tmp_path / "run-snapshots"
    snap_dir.mkdir(exist_ok=True)
    with io.open(str(snap_dir / "predecessor.goal.json"), "w", encoding="utf-8") as fh:
        json.dump({"handed_over": "heir-cid"}, fh)
    rs.room_last_step = lambda cid, created="": time.time() - 60
    # A step a minute ago, but it handed over - still stale (mirrors ea78bf37 / 61d5eee1).
    assert rs.dispatch_room_holds("paused", "predecessor", "") is False


# ───────────────────────────── dispatch_project_guard (review-server), the full guard ─────────────────

def _fixture_conversations(rows):
    """[{"id", "execution_status", "tags", "updated_at"}] the way canvas's own search answers.

    a-running-rooms-uncommitted-edits-escape-the-overlap-guard: `workdir` rides along in `tags` too,
    the same key `dispatch_project_guard()` now reads to find a still-working room's own worktree - a
    row that never sets it (every test that pre-dates this fix) gets "", which is exactly today's
    behaviour: no worktree to consult, the committed diff alone decides."""
    return [{
        "id": row["cid"], "execution_status": row["status"],
        "tags": {"project": row["project"], "task": row["task"], "branch": row.get("branch", ""),
                 "workdir": row.get("workdir", "")},
        "updated_at": row.get("updated_at", _iso(60)),
    } for row in rows]


def _stub_canvas(rs, rows):
    items = _fixture_conversations(rows)
    rs.canvas = lambda path, timeout=60: {"items": items}


def test_guard_limit_one_is_unchanged_from_today(tmp_path):
    """No policy entry at all - the default project - still refuses a second room outright, same as
    before this task, whatever the candidate task's own evidence looks like."""
    rs = conftest.load_review_server(tmp_path)
    root = _init_project(tmp_path / "projects")
    _branch_touching(root, "task/room-a", "src/a.js")
    _write_task(root, "demo-b", evidence="touches `src/b.js`")   # fully disjoint
    _write_policy(tmp_path / "panel-state")                       # no entry: default limit 1
    _stub_canvas(rs, [{"cid": "roomaaaaaaaa", "status": "running", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a"}])
    refusal = rs.dispatch_project_guard("demo-proj", "demo-b")
    assert refusal is not None
    assert "limit 1" in refusal["error"]


def test_guard_not_safe_still_blocks_even_at_limit_two(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    root = _init_project(tmp_path / "projects")
    _branch_touching(root, "task/room-a", "src/a.js")
    _write_task(root, "demo-b", evidence="touches `src/b.js`")
    _write_policy(tmp_path / "panel-state",
                  **{"demo-proj": {"level": "auto-review", "parallel_rooms": 2, "parallel_safe": False}})
    _stub_canvas(rs, [{"cid": "roomaaaaaaaa", "status": "running", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a"}])
    refusal = rs.dispatch_project_guard("demo-proj", "demo-b")
    assert refusal is not None
    assert "parallel-safe" in refusal["error"]


def test_guard_safe_limit_two_disjoint_task_dispatches(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    root = _init_project(tmp_path / "projects")
    _branch_touching(root, "task/room-a", "src/a.js")
    _write_task(root, "demo-b", evidence="touches `src/b.js`")
    _write_policy(tmp_path / "panel-state",
                  **{"demo-proj": {"level": "auto-review", "parallel_rooms": 2, "parallel_safe": True}})
    _stub_canvas(rs, [{"cid": "roomaaaaaaaa", "status": "running", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a"}])
    refusal = rs.dispatch_project_guard("demo-proj", "demo-b")
    assert refusal is None


def test_guard_safe_limit_two_overlapping_task_is_held_and_names_the_file(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    root = _init_project(tmp_path / "projects")
    _branch_touching(root, "task/room-a", "src/a.js")
    _write_task(root, "demo-c", evidence="touches `src/a.js`")   # same file as the running room
    _write_policy(tmp_path / "panel-state",
                  **{"demo-proj": {"level": "auto-review", "parallel_rooms": 2, "parallel_safe": True}})
    _stub_canvas(rs, [{"cid": "roomaaaaaaaa", "status": "running", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a"}])
    refusal = rs.dispatch_project_guard("demo-proj", "demo-c")
    assert refusal is not None
    assert "src/a.js" in refusal["error"]


def test_guard_safe_limit_two_task_with_no_evidence_is_held(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    root = _init_project(tmp_path / "projects")
    _branch_touching(root, "task/room-a", "src/a.js")
    _write_task(root, "demo-d", evidence="")   # no backtick path at all
    _write_policy(tmp_path / "panel-state",
                  **{"demo-proj": {"level": "auto-review", "parallel_rooms": 2, "parallel_safe": True}})
    _stub_canvas(rs, [{"cid": "roomaaaaaaaa", "status": "running", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a"}])
    refusal = rs.dispatch_project_guard("demo-proj", "demo-d")
    assert refusal is not None
    assert "no evidence" in refusal["error"]


def test_guard_at_the_limit_refuses_a_third_room(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    root = _init_project(tmp_path / "projects")
    _branch_touching(root, "task/room-a", "src/a.js")
    _branch_touching(root, "task/room-b", "src/b.js")
    _write_task(root, "demo-e", evidence="touches `src/c.js`")   # disjoint from both
    _write_policy(tmp_path / "panel-state",
                  **{"demo-proj": {"level": "auto-review", "parallel_rooms": 2, "parallel_safe": True}})
    _stub_canvas(rs, [
        {"cid": "roomaaaaaaaa", "status": "running", "project": "demo-proj", "task": "demo-a",
         "branch": "task/room-a"},
        {"cid": "roombbbbbbbb", "status": "running", "project": "demo-proj", "task": "demo-b",
         "branch": "task/room-b"},
    ])
    refusal = rs.dispatch_project_guard("demo-proj", "demo-e")
    assert refusal is not None
    assert "limit 2" in refusal["error"]


# ─────────────── Task B: the guard blocks only on rooms actually still working ───────────────

def test_guard_a_finished_room_on_the_same_task_does_not_block(tmp_path):
    """rig-dispatch-2026-09-27-the-guard-blocks-on-a-finished-room: room 964ba9db, `finished`,
    answered a re-dispatch with "already on it (finished)" - it must not any more."""
    rs = conftest.load_review_server(tmp_path)
    _init_project(tmp_path / "projects")
    _write_policy(tmp_path / "panel-state")
    _stub_canvas(rs, [{"cid": "964ba9db1234", "status": "finished", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a"}])
    assert rs.dispatch_project_guard("demo-proj", "demo-a") is None


def test_guard_a_running_room_on_the_same_task_still_blocks(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    _init_project(tmp_path / "projects")
    _write_policy(tmp_path / "panel-state")
    _stub_canvas(rs, [{"cid": "aaaaaaaaaaaa", "status": "running", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a"}])
    refusal = rs.dispatch_project_guard("demo-proj", "demo-a")
    assert refusal is not None
    assert "already on it (running)" in refusal["error"]


def test_guard_a_handed_over_paused_predecessor_does_not_block(tmp_path):
    """ea78bf37 held pie-js paused after handing its work over to 61d5eee1 - it must not hold the
    project (nor its own task) any more."""
    rs = conftest.load_review_server(tmp_path)
    _init_project(tmp_path / "projects")
    _write_policy(tmp_path / "panel-state")
    snap_dir = tmp_path / "run-snapshots"
    snap_dir.mkdir(exist_ok=True)
    with io.open(str(snap_dir / "ea78bf371111.goal.json"), "w", encoding="utf-8") as fh:
        json.dump({"handed_over": "61d5eee1"}, fh)
    _stub_canvas(rs, [{"cid": "ea78bf371111", "status": "paused", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a", "updated_at": _iso(60)}])
    assert rs.dispatch_project_guard("demo-proj", "demo-a") is None


def test_guard_a_freshly_paused_room_still_blocks(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    _init_project(tmp_path / "projects")
    _write_policy(tmp_path / "panel-state")
    _stub_canvas(rs, [{"cid": "freshpause111", "status": "paused", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a", "updated_at": _iso(60)}])
    refusal = rs.dispatch_project_guard("demo-proj", "demo-a")
    assert refusal is not None
    assert "already on it (paused)" in refusal["error"]


# ───────────────────────────── the same replay against rig-autodispatch ─────────────────────────────

def test_autodispatch_judge_task_limit_two_safe_overlap_and_disjoint(tmp_path):
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _branch_touching(root, "task/room-a", "src/a.js")
    _write_task(root, "demo-b", evidence="touches `src/b.js`")
    _write_task(root, "demo-c", evidence="touches `src/a.js`")
    _write_task(root, "demo-d", evidence="")
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    policy = {"demo-proj": {"parallel_rooms": 2, "parallel_safe": True}}
    holding = [{"cid": "roomaaaaaaaa", "branch": "task/room-a"}]

    usable, why, category = ad.project_usable("demo-proj", {"demo-proj": holding}, {}, {}, policy)
    assert usable is True, why

    ok, why, category = ad.judge_task(
        "demo-proj", {"id": "demo-b", "severity": "minor", "words": 5}, {}, {}, {}, holding)
    assert ok is True, why

    ok, why, category = ad.judge_task(
        "demo-proj", {"id": "demo-c", "severity": "minor", "words": 5}, {}, {}, {}, holding)
    assert ok is False and category == "held"
    assert "src/a.js" in why

    ok, why, category = ad.judge_task(
        "demo-proj", {"id": "demo-d", "severity": "minor", "words": 5}, {}, {}, {}, holding)
    assert ok is False and category == "held"
    assert "no evidence" in why


def test_autodispatch_project_usable_not_safe_blocks_even_at_limit_two(tmp_path):
    projects_root = tmp_path / "projects"
    _init_project(projects_root)
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    policy = {"demo-proj": {"parallel_rooms": 2, "parallel_safe": False}}
    holding = [{"cid": "roomaaaaaaaa", "branch": "task/room-a"}]
    usable, why, category = ad.project_usable("demo-proj", {"demo-proj": holding}, {}, {}, policy)
    assert usable is False
    assert category == "held"
    assert "parallel-safe" in why


def test_autodispatch_project_usable_limit_one_is_unchanged(tmp_path):
    projects_root = tmp_path / "projects"
    _init_project(projects_root)
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": str(projects_root)})
    holding = [{"cid": "roomaaaaaaaa", "branch": "task/room-a"}]
    usable, why, category = ad.project_usable("demo-proj", {"demo-proj": holding}, {}, {}, {})
    assert usable is False
    assert "limit 1" in why


# ══════════════ a-running-rooms-uncommitted-edits-escape-the-overlap-guard ══════════════
#
# A room does not commit while it works - the bridge commits its tree only at the ending - so
# `branch_changed_files()`'s old committed-only diff showed almost nothing for a room still running,
# and a second room could start on the very files the first was mid-edit on. Below: the union with the
# room's own worktree (uncommitted + untracked), the "broken worktree holds" rule, and the
# `merge-base` fix for a base that has moved on since the branch was cut - against real scratch git
# repositories and real linked worktrees throughout, never a stub of git.

def test_review_server_branch_changed_files_worktree_union_uncommitted_and_untracked(tmp_path):
    projects_root = tmp_path / "projects"
    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")                        # cut fresh - no commits of its own
    wt_dir = root / ".worktrees" / "roomaaaaaaaa" / "demo-proj"
    _worktree_add(root, _fwd(wt_dir), "task/room-a")
    (wt_dir / "README.md").write_text("still being edited, never committed\n", encoding="utf-8")
    (wt_dir / "src").mkdir(parents=True, exist_ok=True)
    (wt_dir / "src" / "a.ts").write_text("new work in progress\n", encoding="utf-8")
    workdir = _room_workdir("demo-proj", "roomaaaaaaaa")
    got = rs.branch_changed_files("demo-proj", "task/room-a", workdir)
    assert got == ["README.md", "src/a.ts"]


def test_autodispatch_branch_changed_files_worktree_union_uncommitted_and_untracked(tmp_path):
    projects_root = tmp_path / "projects"
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")
    wt_dir = root / ".worktrees" / "roomaaaaaaaa" / "demo-proj"
    _worktree_add(root, _fwd(wt_dir), "task/room-a")
    (wt_dir / "README.md").write_text("still being edited, never committed\n", encoding="utf-8")
    (wt_dir / "src").mkdir(parents=True, exist_ok=True)
    (wt_dir / "src" / "a.ts").write_text("new work in progress\n", encoding="utf-8")
    workdir = _room_workdir("demo-proj", "roomaaaaaaaa")
    got = ad.room_branch_files("demo-proj", "task/room-a", workdir)
    assert got == ["README.md", "src/a.ts"]


def test_review_server_branch_changed_files_broken_worktree_is_none(tmp_path):
    """No `workdir` was ever cut as a real worktree (gone, or never real) - `.git` is not a worktree
    link there because there is no `.git` at all. The result must be None ("overlap not disproved"),
    never `[]` ("nothing changed") - the caller's whole rule for an unknown answer."""
    projects_root = tmp_path / "projects"
    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")
    workdir = _room_workdir("demo-proj", "roomaaaaaaaa")        # never `git worktree add`-ed
    assert rs.branch_changed_files("demo-proj", "task/room-a", workdir) is None


def test_autodispatch_branch_changed_files_broken_worktree_is_none(tmp_path):
    projects_root = tmp_path / "projects"
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")
    workdir = _room_workdir("demo-proj", "roomaaaaaaaa")
    assert ad.room_branch_files("demo-proj", "task/room-a", workdir) is None


def test_review_server_branch_changed_files_merge_base_avoids_a_moved_bases_false_overlap(tmp_path):
    """master gains a commit of its own (`src/moved-by-base.js`) after `task/room-a` was cut, and the
    room's branch never touches that file. The plain two-dot range (`master..task/room-a`) picks it up
    anyway - proven directly against git below, so this test cannot be vacuous - because it is a diff
    of two trees, not "what did the branch add"; `git merge-base` is what tells them apart."""
    projects_root = tmp_path / "projects"
    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")                        # cut at C0
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src" / "moved-by-base.js").write_text("added on master after the cut\n", encoding="utf-8")
    _git(root, "add", "src/moved-by-base.js")
    _git(root, "commit", "-q", "-m", "master moves on")        # C1, master only

    naive = [line.strip() for line in
             _git(root, "diff", "--name-only", "master..task/room-a").splitlines() if line.strip()]
    assert "src/moved-by-base.js" in naive, ("the naive two-dot range must reproduce the bug here, or "
                                             "this test proves nothing")

    got = rs.branch_changed_files("demo-proj", "task/room-a") or []
    assert "src/moved-by-base.js" not in got


def test_autodispatch_branch_changed_files_merge_base_avoids_a_moved_bases_false_overlap(tmp_path):
    projects_root = tmp_path / "projects"
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src" / "moved-by-base.js").write_text("added on master after the cut\n", encoding="utf-8")
    _git(root, "add", "src/moved-by-base.js")
    _git(root, "commit", "-q", "-m", "master moves on")

    naive = [line.strip() for line in
             _git(root, "diff", "--name-only", "master..task/room-a").splitlines() if line.strip()]
    assert "src/moved-by-base.js" in naive

    got = ad.room_branch_files("demo-proj", "task/room-a") or []
    assert "src/moved-by-base.js" not in got


def test_guard_uncommitted_worktree_edit_blocks_an_overlapping_candidate(tmp_path):
    """The brief's own example: a running room with only *uncommitted* edits to `src/a.ts` (no
    committed diff at all yet) must still block a candidate whose evidence names that file."""
    projects_root = tmp_path / "projects"
    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")
    wt_dir = root / ".worktrees" / "roomaaaaaaaa" / "demo-proj"
    _worktree_add(root, _fwd(wt_dir), "task/room-a")
    (wt_dir / "src").mkdir(parents=True, exist_ok=True)
    (wt_dir / "src" / "a.ts").write_text("mid-edit, not committed\n", encoding="utf-8")
    _write_task(root, "demo-b", evidence="touches `src/a.ts`")
    _write_policy(tmp_path / "panel-state",
                  **{"demo-proj": {"level": "auto-review", "parallel_rooms": 2, "parallel_safe": True}})
    _stub_canvas(rs, [{"cid": "roomaaaaaaaa", "status": "running", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a",
                       "workdir": _room_workdir("demo-proj", "roomaaaaaaaa")}])
    refusal = rs.dispatch_project_guard("demo-proj", "demo-b")
    assert refusal is not None
    assert "src/a.ts" in refusal["error"]


def test_guard_uncommitted_worktree_edit_disjoint_candidate_is_allowed(tmp_path):
    """The same running, uncommitted room as above - a candidate naming a different file entirely is
    let through."""
    projects_root = tmp_path / "projects"
    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")
    wt_dir = root / ".worktrees" / "roomaaaaaaaa" / "demo-proj"
    _worktree_add(root, _fwd(wt_dir), "task/room-a")
    (wt_dir / "src").mkdir(parents=True, exist_ok=True)
    (wt_dir / "src" / "a.ts").write_text("mid-edit, not committed\n", encoding="utf-8")
    _write_task(root, "demo-b", evidence="touches `src/other.ts`")
    _write_policy(tmp_path / "panel-state",
                  **{"demo-proj": {"level": "auto-review", "parallel_rooms": 2, "parallel_safe": True}})
    _stub_canvas(rs, [{"cid": "roomaaaaaaaa", "status": "running", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a",
                       "workdir": _room_workdir("demo-proj", "roomaaaaaaaa")}])
    assert rs.dispatch_project_guard("demo-proj", "demo-b") is None


def test_guard_broken_worktree_holds_even_a_disjoint_candidate(tmp_path):
    """`workdir` names a tree that was never cut as a real worktree at all (gone, or never real) - an
    unknown overlap counts as one, the same rule as a task naming no evidence path, so the candidate
    is held even though nothing actually overlaps."""
    projects_root = tmp_path / "projects"
    rs = conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")                        # no committed diff either
    _write_task(root, "demo-b", evidence="touches `src/anything.ts`")
    _write_policy(tmp_path / "panel-state",
                  **{"demo-proj": {"level": "auto-review", "parallel_rooms": 2, "parallel_safe": True}})
    _stub_canvas(rs, [{"cid": "roomaaaaaaaa", "status": "running", "project": "demo-proj",
                       "task": "demo-a", "branch": "task/room-a",
                       "workdir": _room_workdir("demo-proj", "roomaaaaaaaa")}])
    refusal = rs.dispatch_project_guard("demo-proj", "demo-b")
    assert refusal is not None
    assert "could not be read" in refusal["error"]


def test_autodispatch_judge_task_uncommitted_worktree_edit_blocks_overlap_and_allows_disjoint(tmp_path):
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")
    wt_dir = root / ".worktrees" / "roomaaaaaaaa" / "demo-proj"
    _worktree_add(root, _fwd(wt_dir), "task/room-a")
    (wt_dir / "src").mkdir(parents=True, exist_ok=True)
    (wt_dir / "src" / "a.ts").write_text("mid-edit, not committed\n", encoding="utf-8")
    _write_task(root, "demo-b", evidence="touches `src/a.ts`")
    _write_task(root, "demo-c", evidence="touches `src/other.ts`")
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    holding = [{"cid": "roomaaaaaaaa", "branch": "task/room-a",
               "workdir": _room_workdir("demo-proj", "roomaaaaaaaa")}]

    ok, why, category = ad.judge_task(
        "demo-proj", {"id": "demo-b", "severity": "minor", "words": 5}, {}, {}, {}, holding)
    assert ok is False and category == "held"
    assert "src/a.ts" in why

    ok, why, category = ad.judge_task(
        "demo-proj", {"id": "demo-c", "severity": "minor", "words": 5}, {}, {}, {}, holding)
    assert ok is True, why


def test_autodispatch_judge_task_broken_worktree_holds(tmp_path):
    projects_root = tmp_path / "projects"
    root = _init_project(projects_root)
    _git(root, "branch", "task/room-a")
    _write_task(root, "demo-b", evidence="touches `src/anything.ts`")
    ad = conftest.load_autodispatch(tmp_path, env={"PROJECTS_ROOT": _fwd(projects_root)})
    holding = [{"cid": "roomaaaaaaaa", "branch": "task/room-a",
               "workdir": _room_workdir("demo-proj", "roomaaaaaaaa")}]   # never cut as a real worktree
    ok, why, category = ad.judge_task(
        "demo-proj", {"id": "demo-b", "severity": "minor", "words": 5}, {}, {}, {}, holding)
    assert ok is False and category == "held"
    assert "could not be read" in why
