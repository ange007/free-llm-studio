"""Toolchain packs, step s0 (docs/design/2026-10-25-toolchain-packs.md): an EXISTING folder is taken in by the panel's adopt action.

2026-10-24 kontrl-mobile came in by hand (`git init`, `.dart_tool` in `.megaignore`); the owner's rule is that every such step is code. Adopt
adds only what is missing - a repository with a first commit, the regenerated directories in `.gitignore` and `.megaignore` - as one commit
the owner sees, changes nothing on a folder that has it all (kontrl-mobile today), and never pushes.
"""
import os
import subprocess

import conftest  # noqa: F401
import rigcore._legacy_panel as legacy_panel
import rigcore.common.newproject as newproject
import rigcore.panel.projectnew as projectnew

BOM = chr(0xFEFF)
# kontrl-mobile's two ignore files as they are on the projects root (read on VM 105, 2026-10-25): a BOM, MEGA's own defaults, the hand line.
KONTRL_MEGAIGNORE = BOM + "-:Thumbs.db\n-dnG:.git\n-dnG:build\n-dnG:node_modules\n-dpG:.claude/worktrees\n-dnG:.openhands\n-dnG:.dart_tool\n"
KONTRL_GITIGNORE = "# Flutter / Dart\n.dart_tool/\n.packages\nbuild/\n.flutter-plugins\npubspec.lock            # app; commit only if you pin exactly\n"


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          capture_output=True, text=True, check=True).stdout.rstrip()


def flutter_folder(root, name="kontrl-mobile", megaignore=None, gitignore=None):
    path = root / name
    (path / "lib").mkdir(parents=True)
    (path / "pubspec.yaml").write_text("name: x\ndependencies:\n  flutter:\n    sdk: flutter\n")
    (path / "lib" / "main.dart").write_text("void main() {}\n")
    (path / ".dart_tool").mkdir()
    (path / ".dart_tool" / "package_config.json").write_text("{}")
    if megaignore is not None:
        (path / ".megaignore").write_bytes(megaignore.encode("utf-8"))
    if gitignore is not None:
        (path / ".gitignore").write_text(gitignore)
    return path


def test_adopt_changes_nothing_on_a_project_that_has_it_all(tmp_path):
    """kontrl-mobile today: a repository at a commit, `.dart_tool` and `build` kept out of both git and MEGA, the owner's work uncommitted."""
    path = flutter_folder(tmp_path, megaignore=KONTRL_MEGAIGNORE, gitignore=KONTRL_GITIGNORE)
    git(path, "init", "-q", "-b", "main")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "first")
    (path / "lib" / "main.dart").write_text("void main() { print(1); }\n")         # the owner's uncommitted edit
    head, before = git(path, "rev-parse", "HEAD"), {f: (path / f).read_bytes() for f in newproject.IGNORE_FILES}
    shown = newproject.adopt_plan(str(tmp_path), "kontrl-mobile")
    assert shown["refused"] == "" and shown["nothing"] and shown["git"] == "present" and shown["add"] == {}
    made, why = newproject.adopt(str(tmp_path), "kontrl-mobile", shown["digest"])
    assert why == "" and made["commit"] == ""
    assert git(path, "rev-parse", "HEAD") == head and {f: (path / f).read_bytes() for f in newproject.IGNORE_FILES} == before
    assert git(path, "status", "--porcelain") == " M lib/main.dart"


def test_adopt_makes_the_repository_and_the_ignore_lines_of_a_bare_folder(tmp_path):
    path = flutter_folder(tmp_path, name="shop-app")
    shown = newproject.adopt_plan(str(tmp_path), "shop-app")
    assert shown["git"] == "init" and shown["add"] == {".gitignore": [".dart_tool/", "build/"], ".megaignore": ["-dnG:.dart_tool", "-dnG:build"]}
    made, why = newproject.adopt(str(tmp_path), "shop-app", shown["digest"])
    assert why == "" and len(made["commit"]) == 12 and made["branch"] == "main"
    files = git(path, "ls-files").split()
    assert {".gitignore", ".megaignore", "pubspec.yaml", "lib/main.dart"} <= set(files) and not any(f.startswith(".dart_tool") for f in files)
    assert git(path, "status", "--porcelain") == "" and git(path, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    again = newproject.adopt_plan(str(tmp_path), "shop-app")
    assert again["nothing"], "a second adopt has nothing left to do"


def test_adopt_commits_only_the_ignore_files_and_keeps_the_owners_lines(tmp_path):
    """A repository is there: the commit holds `.gitignore` and `.megaignore` only - another staged file and another edit stay as they were.
    A BOM and CRLF line ends of an ignore file are kept."""
    path = flutter_folder(tmp_path, megaignore=BOM + "-:Thumbs.db\r\n-dnG:.git", gitignore="build/\n")
    git(path, "init", "-q", "-b", "main")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "first")
    (path / "notes.txt").write_text("staged by the owner\n")
    git(path, "add", "notes.txt")
    (path / "lib" / "main.dart").write_text("// edited\n")
    shown = newproject.adopt_plan(str(tmp_path), "kontrl-mobile")
    assert shown["add"] == {".gitignore": [".dart_tool/"], ".megaignore": ["-dnG:.dart_tool", "-dnG:build"]}
    made, why = newproject.adopt(str(tmp_path), "kontrl-mobile", shown["digest"])
    assert why == "" and made["commit"]
    assert sorted(git(path, "show", "--name-only", "--format=", "HEAD").split()) == [".gitignore", ".megaignore"]
    assert sorted(git(path, "status", "--porcelain").splitlines()) == [" M lib/main.dart", "A  notes.txt"]
    assert (path / ".megaignore").read_bytes() == (BOM + "-:Thumbs.db\r\n-dnG:.git\r\n-dnG:.dart_tool\r\n-dnG:build\r\n").encode("utf-8")
    assert (path / ".gitignore").read_text() == "build/\n.dart_tool/\n"


def test_adopt_never_pushes(tmp_path):
    bare = tmp_path / "mirror.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    root = tmp_path / "root"
    path = flutter_folder(root, gitignore="x\n")
    git(path, "init", "-q", "-b", "main")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "first")
    git(path, "remote", "add", "origin", str(bare))
    git(path, "push", "-q", "origin", "main")
    pushed = git(bare, "rev-parse", "main")
    shown = newproject.adopt_plan(str(root), "kontrl-mobile")
    assert newproject.adopt(str(root), "kontrl-mobile", shown["digest"])[1] == ""
    assert git(bare, "rev-parse", "main") == pushed and git(path, "rev-parse", "HEAD") != pushed


def test_adopt_refuses_what_it_must_not_touch_and_undoes_a_failed_step(tmp_path, monkeypatch):
    flutter_folder(tmp_path)
    assert newproject.adopt_refusal(str(tmp_path), "nothing-here") == newproject.MISSING
    assert newproject.adopt_refusal(str(tmp_path), "../etc") == newproject.INVALID
    assert newproject.adopt_refusal(str(tmp_path), "libs") == newproject.RESERVED_NAME
    assert newproject.adopt_refusal(str(tmp_path / "nowhere"), "kontrl-mobile") == newproject.NO_ROOT
    os.symlink(str(tmp_path / "kontrl-mobile"), str(tmp_path / "linked"))
    assert newproject.adopt_refusal(str(tmp_path), "linked") == newproject.MISSING, "never through a link"
    assert newproject.adopt(str(tmp_path), "kontrl-mobile", "0000") == (None, newproject.STALE)
    shown = newproject.adopt_plan(str(tmp_path), "kontrl-mobile")
    monkeypatch.setattr(newproject, "_run_git", lambda path, *args: (1, "boom"))
    assert newproject.adopt(str(tmp_path), "kontrl-mobile", shown["digest"]) == (None, newproject.FAILED)
    folder = tmp_path / "kontrl-mobile"
    assert not (folder / ".gitignore").exists() and not (folder / ".megaignore").exists() and not (folder / ".git").exists()


def test_the_panel_offers_adopt_for_an_existing_folder(tmp_path):
    flutter_folder(tmp_path, name="shop-app")
    saved = legacy_panel._BOUND
    legacy_panel.bind({"PROJECTS_ROOT": str(tmp_path), "known_projects": lambda: [], "_CACHE": {}})
    try:
        body, status = projectnew.new_project({"action": "preview", "name": "shop-app"})
        assert status == 409 and body["code"] == "exists", "the create door still refuses an existing name"
        body, status = projectnew.new_project({"action": "adopt-preview", "name": "shop-app"})
        assert status == 200 and body["plan"]["git"] == "init"
        body, status = projectnew.new_project({"action": "adopt", "name": "shop-app", "confirm": body["plan"]["digest"]})
        assert status == 200 and body["ok"] and body["commit"] and "shop-app" in body["sentence"]
        body, status = projectnew.new_project({"action": "adopt-preview", "name": "absent"})
        assert status == 404 and body["code"] == "missing"
    finally:
        legacy_panel._BOUND = saved
    js = open(os.path.join(os.path.dirname(conftest.__file__), "..", "devtools-stacks", "review-panel", "taskctl.js"), encoding="utf-8").read()
    assert 'reply.code === "exists") return adopt()' in js and 'call("adopt", {confirm: plan.digest})' in js
