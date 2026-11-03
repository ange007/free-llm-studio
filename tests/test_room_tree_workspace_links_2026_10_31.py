"""A room's tree resolves workspace packages to its own sources, not the canonical tree
(docs/TASKS/done/rig-sandbox-2026-10-31-a-room-tree-resolves-workspace-packages-to-the-canonical-tree.md).

Measured on pie-js room 91e32427: its tree's `node_modules` was one link to the canonical `node_modules`, in which `@pie-js/core` is the relative
link `../../packages/core`; resolved through that link it names the CANONICAL package, whose older build output has no `locales`, and validate said
TS2353. `sk-worktree repair` (link_deps) now gives a project whose `node_modules` holds workspace links a per-tree directory of relative links in
which those entries name the tree's own packages. Runs the real script against a throwaway repo, as test_sk_worktree_gc_dry_run does.
"""
import os
import subprocess

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-worktree")


def _git(cwd, *args):
    out = subprocess.run(("git",) + args, cwd=str(cwd), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _monorepo(tmp_path, workspace_links=True):
    canon = tmp_path / "Domains"
    proj = canon / "pie-js"
    (proj / "packages" / "core").mkdir(parents=True)
    (proj / "packages" / "core" / "plugin.d.ts").write_text("canonical: no locales\n")
    (proj / "packages" / "core" / "package.json").write_text('{"name": "@pie-js/core"}')
    nm = proj / "node_modules"
    (nm / "@pie-js").mkdir(parents=True)
    (nm / "vite").mkdir()
    (nm / "vite" / "index.js").write_text("vite\n")
    (nm / ".bin").mkdir()
    if workspace_links:
        os.symlink("../../packages/core", str(nm / "@pie-js" / "core"))
    _git(proj, "init", "-q", "-b", "master")
    _git(proj, "config", "user.email", "t@example.com")
    _git(proj, "config", "user.name", "t")
    _git(proj, "add", "packages")
    _git(proj, "commit", "-q", "-m", "init")
    tree = canon / ".worktrees" / "aaaa1111" / "pie-js"
    tree.parent.mkdir(parents=True)
    _git(proj, "worktree", "add", "-q", "-b", "room-aaaa1111", str(tree), "master")
    (tree / "packages" / "core" / "plugin.d.ts").write_text("room: has locales\n")      # the room's own change, built in its own tree
    return canon, proj, tree


def _repair(tmp_path, canon):
    stacks = tmp_path / "stacks" / "pie-js"
    stacks.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({"SK_ROOT": str(canon / ".worktrees"), "SK_CANON": str(canon), "SK_STACKS": str(tmp_path / "stacks"),
                "SK_KEPT": str(canon / ".worktrees" / ".kept-trees"), "WORKTREE_PATH_ALIASES": str(tmp_path / "noalias"),
                "SK_LIB": os.path.dirname(SCRIPT)})
    out = subprocess.run(conftest.bash_argv("bash %s repair pie-js" % SCRIPT.replace("\\", "/")), env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    return out


def test_a_workspace_package_link_in_a_room_tree_names_the_rooms_own_package(tmp_path):
    canon, proj, tree = _monorepo(tmp_path)
    _repair(tmp_path, canon)
    nm = tree / "node_modules"
    assert not os.path.islink(str(nm)), "one link to the canonical directory resolves the workspace packages there (the TS2353 case)"
    core = nm / "@pie-js" / "core"
    assert os.path.realpath(str(core)) == os.path.realpath(str(tree / "packages" / "core")), "the room's own package"
    assert (core / "plugin.d.ts").read_text() == "room: has locales\n"
    assert (nm / "vite" / "index.js").read_text() == "vite\n", "everything else is still the shared install"
    assert os.path.realpath(str(nm / "vite")) == os.path.realpath(str(proj / "node_modules" / "vite"))
    assert (proj / "packages" / "core" / "plugin.d.ts").read_text() == "canonical: no locales\n", "the canonical tree is untouched"


def test_the_overlay_is_idempotent_and_a_rooms_own_install_is_left_alone(tmp_path):
    canon, proj, tree = _monorepo(tmp_path)
    _repair(tmp_path, canon)
    marker = tree / "node_modules" / ".rig-links"
    first = marker.read_text()
    again = _repair(tmp_path, canon)
    assert marker.read_text() == first and "per-tree links" not in again.stdout, "an overlay that is current is not rebuilt"
    os.remove(str(marker))                                       # no marker: the directory is a room's own install now
    (tree / "node_modules" / "mine.txt").write_text("room's own\n")
    _repair(tmp_path, canon)
    assert (tree / "node_modules" / "mine.txt").exists() and not (tree / "node_modules" / ".rig-links").exists()


def test_a_project_without_workspace_links_keeps_the_one_link(tmp_path):
    canon, proj, tree = _monorepo(tmp_path, workspace_links=False)
    _repair(tmp_path, canon)
    nm = tree / "node_modules"
    assert os.path.islink(str(nm)) and os.path.realpath(str(nm)) == os.path.realpath(str(proj / "node_modules"))
