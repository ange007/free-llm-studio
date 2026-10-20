"""rig-worktree-gc (devtools-stacks/host-scripts/rig-worktree-gc).

Measured 2026-09-28 under /opt/data/cloud/mega/Domains/.worktrees on 109: at least six directories
(0b043ca4, 0c6429f5, 27f165cf, 720bd730, 726380ef, daeb0119) belong to rooms merged, deleted or
abandoned long ago - some with `.git` as a plain, unlinked directory, some with a gitlink pointing at
a project that no longer exists (`components/pilot-proof01`, `components/pilot-supervise`, both
retired). None were held by a live conversation (four read `finished`, two 404). See
docs/TASKS/done/rig-worktree-gc-2026-09-28-leftover-room-worktrees.md.

These tests drive the real module end to end against real, throwaway git repositories - the same
technique test_git_finish_branch_safe_merge.py uses for the same reason (a stub would not exercise
the real risk: a real "not a git repository" failure, a real lock, a real tar). `conversation_status`
is the one network seam (`urllib.request` against the canvas) - monkeypatched per test, the way
conftest's own docstring for `load_bridge` describes ("free to monkeypatch a single function
afterwards for a scenario the router shape does not fit").
"""
import subprocess

import conftest


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("hi\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "init")


def _load(tmp_path, env=None):
    module = conftest.load_worktree_gc(tmp_path, env=env)
    # Every scenario below names its own room explicitly (module.conversation_status is stubbed
    # per test) - a call this module makes for a cid no test wired is a bug in the test, not
    # something that should quietly read as "gone".
    module.conversation_status = lambda cid: (_ for _ in ()).throw(
        AssertionError("no conversation_status stub wired for %r" % cid))
    return module


def _projects_root(tmp_path):
    return tmp_path / "projects"


def _worktrees_root(tmp_path):
    return _projects_root(tmp_path) / ".worktrees"


def _add_worktree(project_root, cid, leaf, branch, worktrees_root):
    dest = worktrees_root / cid / leaf
    dest.parent.mkdir(parents=True, exist_ok=True)
    _git(project_root, "worktree", "add", "-b", branch, str(dest), "master")
    return dest


# ------------------------------------------------------------------------------------- skip clauses

def test_merge_integration_dir_is_always_skipped(tmp_path):
    """`_merge-<cid8>`/`_cfapply-<cid8>` are the scratch integration worktrees git_finish_branch()/
    apply_conflict_patch() build a room's merge in - never touched, regardless of age or content,
    because there is no reliable way to tell "mid-flight" from "crashed before its own cleanup ran"."""
    module = _load(tmp_path)
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    for cid in ("_merge-abcd1234", "_cfapply-abcd1234"):
        d = _worktrees_root(tmp_path) / cid / "demo"
        d.mkdir(parents=True)
        (d / "leftover.txt").write_text("scratch\n", encoding="utf-8")

    rows = module.run(apply_=True)

    for row in rows:
        assert row["decision"] == "skip", row
        assert "merge" in row["why"] or "apply" in row["why"]
    for cid in ("_merge-abcd1234", "_cfapply-abcd1234"):
        assert (_worktrees_root(tmp_path) / cid / "demo").is_dir(), "must survive untouched"


def test_busy_room_is_skipped_and_untouched(tmp_path):
    """A room the canvas still reports `running` (or any working/holding state) is never touched,
    even if its worktree would otherwise look orphaned - the room might still be about to write it."""
    module = _load(tmp_path)
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    cid = "11111111-1111-1111-1111-111111111111"
    d = _add_worktree(project_root, cid, "demo", "task/demo-1", _worktrees_root(tmp_path))
    module.conversation_status = lambda c: "running" if c == cid else "finished"

    rows = module.run(apply_=True)

    assert len(rows) == 1
    assert rows[0]["decision"] == "skip"
    assert "running" in rows[0]["why"]
    assert d.is_dir()


def test_canvas_unreachable_is_treated_as_busy(tmp_path):
    """A canvas read that raises (network, timeout) must never read as "gone" - the unknown does not
    count as safe, the same rule owner_merge_overlap() (bridge.py) applies to an unread git status."""
    module = _load(tmp_path)
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    cid = "22222222-2222-2222-2222-222222222222"
    d = _add_worktree(project_root, cid, "demo", "task/demo-2", _worktrees_root(tmp_path))

    def _boom(c):
        raise OSError("connection refused")
    module.conversation_status = _boom

    rows = module.run(apply_=True)

    assert rows[0]["decision"] == "skip"
    assert "unreachable" in rows[0]["why"]
    assert d.is_dir()


def test_locked_worktree_is_skipped(tmp_path):
    """`git worktree lock` is the rig's own signal that an agent may still be standing in a tree -
    refused here the same way review-server's own _release_worktree refuses on the same signal."""
    module = _load(tmp_path)
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    cid = "33333333-3333-3333-3333-333333333333"
    d = _add_worktree(project_root, cid, "demo", "task/demo-3", _worktrees_root(tmp_path))
    _git(project_root, "worktree", "lock", str(d))
    module.conversation_status = lambda c: None                       # room gone - would otherwise be eligible

    rows = module.run(apply_=True)

    assert rows[0]["decision"] == "skip"
    assert "lock" in rows[0]["why"]
    assert d.is_dir()


# ------------------------------------------------------------------------------ salvage-remove path

def test_unregistered_orphan_is_salvaged_then_removed(tmp_path):
    """A `.git` directory that was never `git worktree add`ed against any project at all (the
    "canvas-created tree" shape from 6f09717) - not registered anywhere, salvaged (it holds more
    than node_modules) and removed."""
    module = _load(tmp_path)
    cid = "44444444-4444-4444-4444-444444444444"
    d = _worktrees_root(tmp_path) / cid / "orphan-proj"
    d.mkdir(parents=True)
    (d / ".git").mkdir()                                              # a plain dir, never linked
    (d / "src.js").write_text("console.log(1)\n", encoding="utf-8")
    (d / "node_modules").mkdir()
    (d / "node_modules" / "junk.txt").write_text("x\n", encoding="utf-8")
    module.conversation_status = lambda c: None

    rows = module.run(apply_=True)

    assert len(rows) == 1
    row = rows[0]
    assert row["decision"] == "salvage-remove"
    assert row["why"] == "not registered"
    assert row["removed"] is True
    assert not d.exists()
    archive = tmp_path / "salvage" / ("salvage-gc-%s-orphan-proj.tgz" % cid[:8])
    assert archive.is_file(), "the src.js content is worth saving - must be archived"
    listing = subprocess.run(["tar", "-tzf", str(archive)], capture_output=True, text=True)
    assert "src.js" in listing.stdout
    assert "node_modules" not in listing.stdout


def test_dangling_gitlink_to_a_deleted_project_is_salvaged_then_removed(tmp_path):
    """`gitdir:` pointing at a project directory that no longer exists at all - the
    `components/pilot-proof01` shape measured live. `git rev-parse` fails inside it ("not a git
    repository"), so this is "broken", not "not registered" (the admin pointer is readable, the
    target just is not there) - either way it is salvaged and removed."""
    module = _load(tmp_path)
    cid = "55555555-5555-5555-5555-555555555555"
    d = _worktrees_root(tmp_path) / cid / "gone-proj"
    d.mkdir(parents=True)
    (d / ".git").write_text("gitdir: ../../../gone-proj/.git/worktrees/gone-proj\n", encoding="utf-8")
    (d / "work.txt").write_text("uncommitted work\n", encoding="utf-8")
    module.conversation_status = lambda c: None

    rows = module.run(apply_=True)

    assert len(rows) == 1
    row = rows[0]
    assert row["decision"] == "salvage-remove"
    assert not d.exists()
    archive = tmp_path / "salvage" / ("salvage-gc-%s-gone-proj.tgz" % cid[:8])
    assert archive.is_file()


def test_only_node_modules_and_vendor_is_removed_without_a_salvage_file(tmp_path):
    """Nothing beyond node_modules/vendor is not worth a tarball on /root - just removed."""
    module = _load(tmp_path)
    cid = "66666666-6666-6666-6666-666666666666"
    d = _worktrees_root(tmp_path) / cid / "empty-proj"
    (d / "node_modules").mkdir(parents=True)
    (d / "node_modules" / "x.txt").write_text("x\n", encoding="utf-8")
    (d / "vendor").mkdir()
    module.conversation_status = lambda c: None

    rows = module.run(apply_=True)

    assert rows[0]["decision"] == "salvage-remove"
    assert rows[0]["salvage"] == ""
    assert not d.exists()
    assert not list((tmp_path / "salvage").glob("*666666*"))


def test_dry_run_touches_nothing(tmp_path):
    """Without --apply, every directory survives and the report says "would", never "did"."""
    module = _load(tmp_path)
    cid = "77777777-7777-7777-7777-777777777777"
    d = _worktrees_root(tmp_path) / cid / "orphan-proj"
    d.mkdir(parents=True)
    (d / ".git").mkdir()
    (d / "src.js").write_text("x\n", encoding="utf-8")
    module.conversation_status = lambda c: None

    rows = module.run(apply_=False)

    assert rows[0]["decision"] == "salvage-remove"
    assert d.is_dir(), "dry-run must not remove anything"
    assert not list((tmp_path / "salvage").glob("*")), "dry-run must not write a salvage archive"
    text = module.report(rows, False)
    assert "would" in text
    assert "did" not in text.replace("did not", "")


# ------------------------------------------------------------------------ registered-and-healthy path

def test_registered_healthy_room_gone_dirty_is_kept(tmp_path):
    """The room is gone, the worktree is perfectly healthy and registered, but its branch still has
    uncommitted work nobody has looked at - kept, not removed."""
    module = _load(tmp_path)
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    cid = "88888888-8888-8888-8888-888888888888"
    d = _add_worktree(project_root, cid, "demo", "task/demo-8", _worktrees_root(tmp_path))
    (d / "wip.txt").write_text("not committed\n", encoding="utf-8")
    module.conversation_status = lambda c: None

    rows = module.run(apply_=True)

    assert rows[0]["decision"] == "keep"
    assert "uncommitted" in rows[0]["why"]
    assert d.is_dir()
    assert "task/demo-8" in _git(project_root, "branch", "--list", "task/*")


def test_registered_healthy_room_gone_clean_removes_worktree_keeps_branch(tmp_path):
    """The room is gone and the branch is fully committed - the worktree (registration and
    directory) is removed, the branch itself is never deleted ("one branch per task")."""
    module = _load(tmp_path)
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    cid = "99999999-9999-9999-9999-999999999999"
    d = _add_worktree(project_root, cid, "demo", "task/demo-9", _worktrees_root(tmp_path))
    module.conversation_status = lambda c: "finished"

    rows = module.run(apply_=True)

    assert rows[0]["decision"] == "remove-registration"
    assert rows[0]["removed"] is True
    assert not d.exists()
    # the branch survives - only the worktree is gone
    assert "task/demo-9" in _git(project_root, "branch", "--list", "task/*")
    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert "demo-9" not in listing or str(d) not in listing


def test_a_leftover_node_modules_git_wont_clear_is_force_removed_anyway(tmp_path):
    """Live bug, 2026-09-28: `9a721b11/vicus` was healthy, registered, room-gone and fully
    committed - `judge()` already confirmed `git status --porcelain` clean before ever reaching
    `worktree_remove()` - yet `git worktree remove --force` still failed: `error: failed to delete
    '...': Directory not empty`. The likely shape: a gitignored `node_modules` package that ships
    its own nested `.git` (common for a git-installed npm dependency) - `git worktree remove`
    deliberately will not descend into what looks like a nested repository even under `--force`.
    Reproduced directly: a `node_modules/<pkg>/.git` directory left behind after the branch's own
    real content is otherwise clean. The tree must still end up gone - nothing here is real,
    reviewable work, the same reasoning EXCLUDE_DIRS already applies on the salvage path."""
    module = _load(tmp_path)
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    cid = "dddddddd-dddd-dddd-dddd-dddddddddddd"
    d = _add_worktree(project_root, cid, "demo", "task/demo-d", _worktrees_root(tmp_path))
    # node_modules must be ignored, not merely untracked - otherwise judge()'s own `git status
    # --porcelain` check reads it as real, uncommitted work and never reaches worktree_remove() at
    # all (correctly - see test_registered_healthy_room_gone_dirty_is_kept above).
    (d / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
    _git(d, "add", ".gitignore")
    _git(d, "commit", "-q", "-m", "ignore node_modules")
    nested_git = d / "node_modules" / "some-pkg" / ".git"
    nested_git.mkdir(parents=True)
    (nested_git / "HEAD").write_text("ref: refs/heads/master\n", encoding="utf-8")
    module.conversation_status = lambda c: "finished"

    rows = module.run(apply_=True)

    assert rows[0]["decision"] == "remove-registration", rows[0]
    assert rows[0]["removed"] is True, rows[0]
    assert not d.exists(), "the leftover node_modules must not block the tree from actually going away"
    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert "demo-d" not in listing
    # the branch survives - only the worktree is gone
    assert "task/demo-d" in _git(project_root, "branch", "--list", "task/*")


def test_registered_healthy_dry_run_removes_nothing(tmp_path):
    module = _load(tmp_path)
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    cid = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    d = _add_worktree(project_root, cid, "demo", "task/demo-a", _worktrees_root(tmp_path))
    module.conversation_status = lambda c: "finished"

    rows = module.run(apply_=False)

    assert rows[0]["decision"] == "remove-registration"
    assert d.is_dir()
    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert str(d).replace("\\", "/") in listing.replace("\\", "/")


# ------------------------------------------------------------------------------------ stale spelling

def test_worktree_key_strips_any_mount_prefix_down_to_the_shared_suffix(tmp_path):
    """Unit-level: `worktree_key()` on its own. Measured live on 109, 2026-09-28: the identical
    directory carries at least THREE spellings - bridge.py's own CANON_ROOT
    (`/opt/data/cloud/mega/Domains`, what `git worktree add` actually records, so what
    `git worktree list --porcelain` reports regardless of which mount it is asked from), this
    script's own `PROJECTS_ROOT` scan root (`/mnt/mega`), and the canvas container's own
    `/workspace` view. A first version of this script normalized only the /workspace pair
    (mirroring bridge.py's own `worktree_here()`/`worktree_on_host()`, rig-bridge-45) and, live,
    that read every properly-registered worktree as "not registered" - `git -C
    /mnt/mega/components/pie-js worktree list --porcelain` names a linked worktree
    `/opt/data/cloud/mega/Domains/.worktrees/4e2992e4.../pie-js`, a prefix that translation never
    touched. `worktree_key()` needs no prefix enumerated anywhere to agree these are the same
    worktree."""
    module = _load(tmp_path)
    cid = "4e2992e4-d084-4058-8490-6b18b37c63bc"
    suffix = "/.worktrees/%s/pie-js" % cid
    expected = ".worktrees/%s/pie-js" % cid
    for prefix in ("/opt/data/cloud/mega/Domains", "/mnt/mega", "/workspace",
                  "C:/Users/owner/Domains"):                          # a fourth, hypothetical spelling
        assert module.worktree_key(prefix + suffix) == expected, \
            "expected every mount spelling of the same worktree to key identically"
    # a path with no .worktrees/ segment at all (should not happen live, but must not explode)
    assert module.worktree_key("/some/other/place") == "/some/other/place"


def test_a_third_mount_spelling_of_a_registration_is_still_recognised(tmp_path):
    """End to end: the worktree physically sits under this run's own scan root (`_worktrees_root`),
    but the project's OWN admin bookkeeping remembers it under a THIRD, unrelated absolute prefix
    (`/opt/data/cloud/mega/Domains` - bridge.py's own CANON_ROOT, the literal live case) - neither
    the scan root nor any `/workspace` special-casing. Registry lookup by the scanned path must
    still find it, purely from the shared `.worktrees/<cid>/<leaf>` suffix."""
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    cid = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    d = _add_worktree(project_root, cid, "demo", "task/demo-b", _worktrees_root(tmp_path))

    leaf = "demo"
    admin_gitdir_file = project_root / ".git" / "worktrees" / leaf / "gitdir"
    assert admin_gitdir_file.is_file(), "expected git's own per-worktree admin file to exist"
    canon_prefix = str(_worktrees_root(tmp_path) / cid / "demo").replace("\\", "/")
    other_spelling = "/opt/data/cloud/mega/Domains/.worktrees/%s/demo" % cid
    original = admin_gitdir_file.read_text(encoding="utf-8")
    assert canon_prefix in original.replace("\\", "/")
    rewritten = original.replace("\\", "/").replace(canon_prefix, other_spelling)
    admin_gitdir_file.write_text(rewritten, encoding="utf-8")

    module = _load(tmp_path)
    module.conversation_status = lambda c: "finished"
    rows = module.run(apply_=False)

    assert len(rows) == 1, rows
    assert rows[0]["decision"] == "remove-registration", rows[0]
    assert d.is_dir(), "dry-run must not remove anything"


def test_removal_uses_gits_own_recorded_spelling_not_the_scanned_path(tmp_path):
    """The live bug this fixes, 2026-09-28: `--apply` correctly judged 13 healthy, room-gone,
    clean worktrees as removable, but 9 of the 13 `git worktree remove --force <scanned path>`
    calls failed outright - `fatal: '...' is not a working tree` - because git had recorded those
    particular entries under a different mount spelling than the one this run scanned under (the
    same three-spelling fact `worktree_key()` already reconciles for *lookup*; `git worktree
    remove` itself still needs the *exact* string git recorded, not a mount-independent identity).
    Proven here by spying on the module's own `_git()`: once the admin bookkeeping is rewritten to
    a different spelling (the same rewrite `test_a_third_mount_spelling...` above uses), the
    `worktree remove --force` call this run actually issues must carry that recorded spelling, not
    the path this run scanned the directory under."""
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)
    cid = "cccccccc-cccc-cccc-cccc-cccccccccccc"
    d = _add_worktree(project_root, cid, "demo", "task/demo-c", _worktrees_root(tmp_path))

    leaf = "demo"
    admin_gitdir_file = project_root / ".git" / "worktrees" / leaf / "gitdir"
    canon_prefix = str(_worktrees_root(tmp_path) / cid / "demo").replace("\\", "/")
    other_spelling = "/opt/data/cloud/mega/Domains/.worktrees/%s/demo" % cid
    original = admin_gitdir_file.read_text(encoding="utf-8")
    admin_gitdir_file.write_text(original.replace("\\", "/").replace(canon_prefix, other_spelling),
                                 encoding="utf-8")

    module = _load(tmp_path)
    module.conversation_status = lambda c: "finished"

    real_git = module._git
    seen_remove_args = []

    def spy(*args, **kwargs):
        if args[:2] == ("worktree", "remove"):
            seen_remove_args.append(args)
        return real_git(*args, **kwargs)
    module._git = spy

    rows = module.run(apply_=True)

    assert len(rows) == 1, rows
    assert rows[0]["decision"] == "remove-registration", rows[0]
    assert seen_remove_args, "expected a `git worktree remove` call"
    removed_path = seen_remove_args[0][-1]
    assert removed_path == other_spelling, (
        "must remove using git's own recorded spelling (%r), not the scanned path (%r)"
        % (other_spelling, removed_path))
    assert rows[0]["removed"] is True, rows[0]
    # the branch stays; nothing under demo.md.b's own registration should still list it
    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert other_spelling not in listing
    assert "task/demo-c" in _git(project_root, "branch", "--list", "task/*")


# --------------------------------------------------------------- worktree_prune() cross-view safety
#
# rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: `judge()`'s own
# per-directory decisions (above) already reconcile a registration across mount spellings via
# `worktree_key()`'s suffix match - these are not what broke. `worktree_prune()`, called once at the
# end of `run()` for every project this pass touched at all, used to be a bare `git worktree prune`:
# that trusts git's OWN existence check against whatever spelling a registration happens to hold,
# which is wrong exactly when that spelling is a view this process does not run under. Measured live
# 2026-09-29: room 5ef39913's still-running components/pie-js worktree, registered by the
# application host as `/opt/data/cloud/mega/Domains/.worktrees/5ef39913.../pie-js`, was deregistered
# by a prune that ran on the devtools host (view: /mnt/mega) during a *different* pie-js room's
# task-close, minutes before 5ef39913 itself finished - the directory was never gone in any view,
# only unreadable from the view that ran the prune.

def test_worktree_prune_never_deletes_a_live_registration_recorded_in_another_view(tmp_path):
    """One project, two worktrees. `orphan` is registered (a real `git worktree add` entry) but
    its OWN in-tree `.git` pointer is corrupted, so `git rev-parse` fails inside it - "broken", not
    "not registered" - and `judge()` salvage-removes it, which is what makes `run()` call
    `worktree_prune()` for this project at all. `busy` is a perfectly healthy, currently-running
    room whose admin `gitdir` file this test rewrites to a foreign absolute prefix nothing in this
    sandbox ever created (`/opt/data/cloud/mega/Domains/...`, the live incident's own recorded
    spelling) - simulating a registration written by a different host's path view. Before this fix,
    `git worktree prune`'s own existence check against that unresolvable prefix deleted `busy`'s
    registration as collateral damage from cleaning up `orphan`, even though `busy` is still
    running and its directory is fully intact under the view this process actually scans
    (`RIG_WORKTREE_GC_VIEW_ROOTS` names it, the same way production names every host's own mount).
    After this fix, `busy` must survive: registered, on its branch, directory untouched."""
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)

    busy_cid = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
    busy_dir = _add_worktree(project_root, busy_cid, "demo", "task/demo-busy", _worktrees_root(tmp_path))
    (busy_dir / "wip.txt").write_text("still being written\n", encoding="utf-8")
    busy_admin_gitdir = project_root / ".git" / "worktrees" / "demo" / "gitdir"
    assert busy_admin_gitdir.is_file()
    busy_foreign = "/opt/data/cloud/mega/Domains/.worktrees/%s/demo" % busy_cid
    busy_admin_gitdir.write_text(busy_foreign + "\n", encoding="utf-8")

    orphan_cid = "ffffffff-ffff-ffff-ffff-ffffffffffff"
    orphan_dir = _add_worktree(project_root, orphan_cid, "demo", "task/demo-orphan", _worktrees_root(tmp_path))
    (orphan_dir / ".git").write_text("gitdir: ../../../nowhere/.git/worktrees/demo\n", encoding="utf-8")

    module = _load(tmp_path, env={
        "RIG_WORKTREE_GC_VIEW_ROOTS": "%s /some/other/unrelated/view" % _projects_root(tmp_path),
    })

    def _status(cid):
        if cid == busy_cid:
            return "running"
        if cid == orphan_cid:
            return None
        raise AssertionError("unexpected cid %r" % cid)
    module.conversation_status = _status

    rows = module.run(apply_=True)

    by_cid = {row["cid"]: row for row in rows}
    assert by_cid[orphan_cid]["decision"] == "salvage-remove"
    assert by_cid[orphan_cid]["removed"] is True
    assert by_cid[busy_cid]["decision"] == "skip"
    assert "running" in by_cid[busy_cid]["why"]

    # The real assertion: worktree_prune() ran for this project (orphan triggered it) and must not
    # have swept busy's registration away as collateral damage.
    assert busy_dir.is_dir(), "busy's own directory must survive untouched"
    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert busy_foreign in listing, (
        "busy's registration must still exist after worktree_prune() - got:\n%s" % listing)
    assert "task/demo-busy" in _git(project_root, "branch", "--list", "task/*")
    # git itself must still be able to read the worktree - proof the admin link was not corrupted.
    assert _git(busy_dir, "rev-parse", "--abbrev-ref", "HEAD").strip() == "task/demo-busy"


def test_worktree_prune_still_clears_a_registration_dead_in_every_view(tmp_path):
    """The flip side of the test above: a registration whose recorded spelling resolves under NONE
    of VIEW_ROOTS - because `judge()` already deleted its one real directory as part of salvaging
    it - is exactly what the old bare `git worktree prune` was there to clean up. The fix must not
    turn into "never prune anything": `dead`'s admin entry is rewritten to a foreign prefix
    (matching the live incident's own recorded spelling) that resolves nowhere once the directory
    is gone, and it must still be cleared."""
    project_root = _projects_root(tmp_path) / "demo"
    _init_repo(project_root)

    dead_cid = "12121212-1212-1212-1212-121212121212"
    dead_dir = _add_worktree(project_root, dead_cid, "demo", "task/demo-dead", _worktrees_root(tmp_path))
    (dead_dir / ".git").write_text("gitdir: ../../../nowhere/.git/worktrees/demo\n", encoding="utf-8")
    admin_gitdir_file = project_root / ".git" / "worktrees" / "demo" / "gitdir"
    foreign_spelling = "/opt/data/cloud/mega/Domains/.worktrees/%s/demo" % dead_cid
    admin_gitdir_file.write_text(foreign_spelling + "\n", encoding="utf-8")

    module = _load(tmp_path, env={
        "RIG_WORKTREE_GC_VIEW_ROOTS": "%s /some/other/unrelated/view" % _projects_root(tmp_path),
    })
    module.conversation_status = lambda c: None

    rows = module.run(apply_=True)
    assert rows[0]["decision"] == "salvage-remove"
    assert rows[0]["removed"] is True
    assert not dead_dir.exists()

    listing = _git(project_root, "worktree", "list", "--porcelain")
    assert "demo-dead" not in listing and foreign_spelling not in listing, (
        "a registration dead in every view must still be cleared - got:\n%s" % listing)
