"""git_finish_branch() resolves a conflict automatically when every conflicted path is a generated
file (bridge.py, rig-bridge-2026-09-28-a-regenerated-file-conflicts-on-every-merge).

Task: docs/TASKS/rig-bridge-2026-09-28-a-regenerated-file-conflicts-on-every-merge.md (design item 2).

Measured 2026-09-28: pie-js-18's merge into `future` conflicted only on `PROJECT-MAP.md` (the file
`project-map`, devtools-stacks/host-scripts/project-map, regenerates and self-commits as "project map:
regenerated" - `future` gets one of those "all the time") - and a resolver room (8b930ce0) was started
for it even though neither side's edit was one a person needed to arbitrate: the target's own copy was
always an acceptable answer.

The fix: inside the same scratch integration worktree `git_finish_branch()` already builds the merge
in, a conflict whose files are *all* in `generated_paths_for(project)` (`PROJECT-MAP.md` by default,
extended per project by `.freellm/generated`) is resolved by keeping the target's own version
(`git checkout --ours`) and committing - no resolver room, no abort. A conflict that touches even one
other file still falls through to the existing resolver-room path, unchanged.

Same end-to-end technique as `test_git_finish_branch_safe_merge.py`: a real `bash` runs the real
git_finish_branch commands against real, throwaway git repositories.
"""
import subprocess

import conftest
import rigcore.common.mergecode as mergecode


def _p(path):
    return str(path).replace("\\", "/")


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _real_bash(body):
    got = subprocess.run(conftest.bash_argv(body["command"]), capture_output=True,
                         encoding="utf-8", errors="replace", timeout=body.get("timeout") or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _write(path, text):
    path.write_bytes(text.encode("utf-8"))


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "core.autocrlf", "false")
    _write(root / "README.md", "hi\n")
    _write(root / "shared.txt", "shared one\nshared two\nshared three\n")
    _write(root / "PROJECT-MAP.md", "# demo-proj - the project's map\n\nmap v0\n")
    _git(root, "add", "README.md", "shared.txt", "PROJECT-MAP.md")
    _git(root, "commit", "-q", "-m", "init")


def _scratch(tmp_path, project="demo-proj", branch_suffix="aaaa1111"):
    projects_root = tmp_path / "projects"
    project_root = projects_root / project
    _init_repo(project_root)
    branch = "task/%s-fix-thing-%s" % (project, branch_suffix)

    room_root = tmp_path / "room-worktree"
    room_path = room_root / project
    _git(project_root, "worktree", "add", "-b", branch, str(room_path), "master")
    return {
        "projects_root": projects_root, "project_root": project_root, "project": project,
        "branch": branch, "room_root": room_root, "room_path": room_path,
    }


def _env(scratch):
    return {"CANON_ROOT": _p(scratch["projects_root"]), "CANVAS_PROJECT_ROOT": _p(scratch["projects_root"])}


def _wire(module, router, scratch, cid, resolver_calls=None):
    router.routes["oh_post:/bash/execute_bash_command"] = _real_bash
    router.routes["oh_get:/conversations/%s" % cid] = {"tags": {"task": "fixture-task"}}   # a task room is named by its tag or its record: a merge with neither is refused
    module.merge_allowed = lambda cid: (True, "green (test-forced)")

    def _start(text, title=None, projects=None, tools_profile=None, tier=None, force=False,
              needs_claim=True, parent=None, work_dir=None, extra_tools=None, no_topic=False,
              inherit_from=None, **kw):
        if resolver_calls is not None:
            resolver_calls.append(True)
        return {"id": "resolver-conv-1"}

    module.start_conversation = _start


def _base_row(scratch):
    return {"branch": scratch["branch"], "projects": [scratch["project"]],
            "review_ok": True, "review_rounds": 1, "test_green": True, "test_head": None,
            "test_scope": "повний", "worktree": _p(scratch["room_root"])}


def test_conflict_only_on_project_map_auto_resolves_no_resolver(tmp_path):
    """The branch and the owner's own tree each rewrote PROJECT-MAP.md - a genuine conflict, but on
    the one generated file the default list already covers. It must merge, keep the target's own
    version, and never start a resolver room."""
    scratch = _scratch(tmp_path)
    cid = "gen-conflict-only"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    resolver_calls = []
    _wire(module, router, scratch, cid, resolver_calls)
    module.save_goal(cid, _base_row(scratch))

    _write(scratch["room_path"] / "PROJECT-MAP.md", "# demo-proj - the project's map\n\nmap v1 (room)\n")
    _git(scratch["room_path"], "add", "PROJECT-MAP.md")
    _git(scratch["room_path"], "commit", "-q", "-m", "room work: touch PROJECT-MAP.md")

    _write(scratch["project_root"] / "PROJECT-MAP.md",
          "# demo-proj - the project's map\n\nmap v1 (owner, regenerated by the timer)\n")
    _git(scratch["project_root"], "add", "PROJECT-MAP.md")
    _git(scratch["project_root"], "commit", "-q", "-m", "project map: regenerated")
    master_target_content = (scratch["project_root"] / "PROJECT-MAP.md").read_text(encoding="utf-8")

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert len(results) == 1
    project, state, detail = results[0]
    assert state == mergecode.MERGED, results
    # the target's own version of the generated file was kept, not the branch's
    assert (scratch["project_root"] / "PROJECT-MAP.md").read_text(encoding="utf-8") == master_target_content
    # no resolver room was ever dispatched
    assert resolver_calls == []
    conflicts = (module.recall_goal(cid) or {}).get("conflicts") or {}
    assert scratch["project"] not in conflicts
    # the scratch integration worktree was cleaned up
    listing = _git(scratch["project_root"], "worktree", "list", "--porcelain")
    assert "_merge-" not in listing
    assert scratch["branch"] not in _git(scratch["project_root"], "branch", "--list", "task/*")


def test_conflict_with_one_real_file_still_uses_the_resolver(tmp_path):
    """The same PROJECT-MAP.md conflict, but shared.txt (a real file, not generated) also conflicts -
    the mix must still fall through to the ordinary resolver-room path, unchanged."""
    scratch = _scratch(tmp_path)
    cid = "gen-conflict-mixed"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    resolver_calls = []
    _wire(module, router, scratch, cid, resolver_calls)
    module.save_goal(cid, _base_row(scratch))

    _write(scratch["room_path"] / "PROJECT-MAP.md", "# demo-proj - the project's map\n\nmap v1 (room)\n")
    _write(scratch["room_path"] / "shared.txt", "shared ONE CHANGED\nshared two\nshared three\n")
    _git(scratch["room_path"], "add", "PROJECT-MAP.md", "shared.txt")
    _git(scratch["room_path"], "commit", "-q", "-m", "room work: touch both files")

    _write(scratch["project_root"] / "PROJECT-MAP.md", "# demo-proj - the project's map\n\nmap v1 (owner)\n")
    _write(scratch["project_root"] / "shared.txt",
          "shared ONE CHANGED A DIFFERENT WAY BY THE OWNER\nshared two\nshared three\n")
    _git(scratch["project_root"], "add", "PROJECT-MAP.md", "shared.txt")
    _git(scratch["project_root"], "commit", "-q", "-m", "owner's own conflicting changes")
    master_after_owner_commit = _git(scratch["project_root"], "rev-parse", "master").strip()

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert len(results) == 1
    project, state, detail = results[0]
    assert state == mergecode.CONFLICT, results
    assert "shared.txt" in detail and "PROJECT-MAP.md" in detail
    assert _git(scratch["project_root"], "rev-parse", "master").strip() == master_after_owner_commit
    assert resolver_calls == [True]


def test_freellm_generated_extends_the_default_list(tmp_path):
    """A project's own `.freellm/generated` names an extra path - a conflict on that path alone also
    auto-resolves, the configurable half of design item 2."""
    scratch = _scratch(tmp_path)
    cid = "gen-conflict-custom"
    module, router = conftest.load_bridge(tmp_path, env=_env(scratch))
    resolver_calls = []
    _wire(module, router, scratch, cid, resolver_calls)
    module.save_goal(cid, _base_row(scratch))

    (scratch["project_root"] / "config").mkdir(parents=True, exist_ok=True)
    _write(scratch["project_root"] / "config" / "generated.json", "{\"v\": 0}\n")
    _git(scratch["project_root"], "add", "config/generated.json")
    _git(scratch["project_root"], "commit", "-q", "-m", "add a project-specific generated file")
    # The room branch was cut before this commit, so both sides now independently "add" the same
    # path with different content - still a real conflict (`git diff --diff-filter=U` still names it,
    # `git checkout --ours` still resolves from its own stage) without needing a rebase to set up.

    freellm_dir = scratch["project_root"] / ".freellm"
    freellm_dir.mkdir(parents=True, exist_ok=True)
    _write(freellm_dir / "generated", "config/generated.json\n")

    (scratch["room_path"] / "config").mkdir(parents=True, exist_ok=True)
    _write(scratch["room_path"] / "config" / "generated.json", "{\"v\": \"room\"}\n")
    _git(scratch["room_path"], "add", "config/generated.json")
    _git(scratch["room_path"], "commit", "-q", "-m", "room work: touch the custom generated file")

    _write(scratch["project_root"] / "config" / "generated.json", "{\"v\": \"owner-regenerated\"}\n")
    _git(scratch["project_root"], "add", "config/generated.json")
    _git(scratch["project_root"], "commit", "-q", "-m", "owner regenerates config/generated.json")
    master_target_content = (scratch["project_root"] / "config" / "generated.json").read_text(encoding="utf-8")

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert len(results) == 1
    project, state, detail = results[0]
    assert state == mergecode.MERGED, results
    assert (scratch["project_root"] / "config" / "generated.json").read_text(
        encoding="utf-8") == master_target_content
    assert resolver_calls == []
