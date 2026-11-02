"""Junk a room committed is taken off its branch by the rig before the merge gate judges it
(owner, 2026-10-06: room 9a484c74 pie-js-12-s5 refused with "у гілці сміття (1)"; e2e-60 committed `test-results/`
and could not `git rm` it because the hook refuses git writes; pie-js-24-s15 carried `sticker-tool.ts.backup`).

Real, throwaway git repositories: a project repo on `master`, the room's own worktree on `task/room`. The only
seam is the shell the bridge runs commands through (`oh_post`), wired to a real bash. Each rule below fails on the
code before this change (nothing was removed, the finding stayed and blocked the merge)."""
import subprocess
import sys

import pytest

import conftest

BRANCH = "task/room"


def _git(root, *args):
    got = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(root)] + list(args),
                         capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, "git %s: %s" % (" ".join(args), got.stderr)
    return got.stdout


def _bash(command, timeout=None):
    got = subprocess.run(conftest.bash_argv(command), capture_output=True, text=True, timeout=timeout or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


class World:
    def __init__(self, tmp_path, monkeypatch, base_files=None):
        self.projects = tmp_path / "projects"
        self.repo = self.projects / "proj"
        self.tree = tmp_path / "trees" / "proj"
        self.repo.mkdir(parents=True)
        _git(self.repo, "init", "-q", "-b", "master")
        for k, v in (("user.email", "t@x"), ("user.name", "t"), ("commit.gpgsign", "false")):
            _git(self.repo, "config", k, v)
        for rel, text in dict({"README.md": "base\n", "src/app.py": "x = 1\n"}, **(base_files or {})).items():
            self.write(self.repo, rel, text)
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "base")
        _git(self.repo, "worktree", "add", "-q", "-b", BRANCH, str(self.tree), "master")
        self.bridge, _ = conftest.load_bridge(tmp_path, env={"CANVAS_PROJECT_ROOT": str(self.projects).replace("\\", "/"),
                                                              "CANON_ROOT": str(self.projects).replace("\\", "/"),
                                                              "RIG_GOAL_DIR": str(tmp_path / "snap")})
        self.policy, self.notes, self.row = {}, [], {"branch": BRANCH, "projects": ["proj"], "title": "t", "objective": "o"}
        self.root_for_room = str(self.tree).replace("\\", "/")
        r = sys.modules
        self.bridge.oh_post = lambda path, body: _bash(body.get("command", ""), body.get("timeout"))
        monkeypatch.setattr(r["rigcore.canvas"], "oh_post", self.bridge.oh_post)
        rec = r["rigcore.records"]
        monkeypatch.setattr(rec, "recall_goal", lambda cid: self.row)
        monkeypatch.setattr(rec, "save_goal", lambda cid, row: self.row.update(row))
        monkeypatch.setattr(rec, "card_update", lambda cid, change: None)
        monkeypatch.setattr(rec, "project_policy_all", lambda: self.policy)
        monkeypatch.setattr(rec, "task_root", lambda cid, project: self.root_for_room)
        monkeypatch.setattr(r["rigcore.notify"], "card_note", lambda cid, text, keyboard=None: self.notes.append(text))
        monkeypatch.setattr(r["rigcore.git"], "branch_head",
                            lambda cid, project, fresh=False: _git(self.repo, "rev-parse", BRANCH).strip())
        self.hyg = r["rigcore.gate.hygiene"]

    @staticmethod
    def write(root, rel, text):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit_on_branch(self, files):
        for rel, text in files.items():
            self.write(self.tree, rel, text)
        _git(self.tree, "add", "-A", "-f")
        _git(self.tree, "commit", "-q", "-m", "work")

    def branch_files(self):
        return set(_git(self.repo, "ls-tree", "-r", "--name-only", BRANCH).split())

    def branch_file(self, rel):
        return _git(self.repo, "show", "%s:%s" % (BRANCH, rel))

    def check(self):
        return self.hyg.hygiene_check("c" * 32)


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def test_committed_artefacts_are_removed_and_the_ignore_rule_travels_with_the_branch(world):
    """e2e-60 `test-results/` and s15 `sticker-tool.ts.backup`: gone from the branch in a rig commit, the rules in
    the branch's .gitignore, nothing left for the merge gate."""
    world.commit_on_branch({"src/app.py": "x = 2\n", "test-results/a/trace.zip": "z", "test-results/.last-run.json": "{}",
                            "src/sticker-tool.ts.backup": "old\n"})
    findings, line = world.check()
    assert findings == [], (findings, line)
    assert world.branch_files() == {"README.md", "src/app.py", ".gitignore"}
    assert world.branch_file("src/app.py") == "x = 2\n"                       # the real work stays
    ignore = world.branch_file(".gitignore").split()
    assert "test-results/" in ignore and "*.backup" in ignore
    assert _git(world.repo, "log", "-1", "--format=%s", BRANCH).strip() == "hygiene: remove junk"
    assert world.hyg.hygiene_gate("c" * 32, world.row)[0] is True


def test_the_card_gets_a_ukrainian_note_saying_what_and_why(world):
    world.commit_on_branch({"test-results/a.json": "{}"})
    world.check()
    assert len(world.notes) == 1
    assert "test-results/a.json" in world.notes[0] and "Гігієна гілки прибрала" in world.notes[0]
    assert "У .gitignore гілки дописано: test-results/" in world.notes[0]


def test_the_owners_main_checkout_is_never_touched(world):
    world.commit_on_branch({"test-results/a.json": "{}"})
    before = (_git(world.repo, "rev-parse", "master"), _git(world.repo, "status", "--porcelain"))
    world.check()
    assert (_git(world.repo, "rev-parse", "master"), _git(world.repo, "status", "--porcelain")) == before


def test_a_room_without_a_tree_of_its_own_is_not_cleaned_in_the_main_checkout(world):
    world.commit_on_branch({"test-results/a.json": "{}"})
    world.root_for_room = str(world.repo).replace("\\", "/")                   # the canonical checkout, on master
    findings, _line = world.check()
    assert [f["path"] for f in findings] == ["test-results/a.json"]
    assert "test-results/a.json" in world.branch_files()


def test_a_tracked_artefact_the_branch_only_edited_goes_back_to_the_base_content(tmp_path, monkeypatch):
    """9a484c74 (pie-js-12-s5): a tracked tsconfig.tsbuildinfo modified on the branch exists on the base, so it can not
    be removed - the old clean left it as the one finding that refused the merge; it is restored to the base content."""
    w = World(tmp_path, monkeypatch, base_files={"packages/core/tsconfig.tsbuildinfo": "{}\n"})
    w.commit_on_branch({"packages/core/tsconfig.tsbuildinfo": "{\"changed\": 1}\n"})
    findings, _line = w.check()
    assert findings == []
    assert w.branch_file("packages/core/tsconfig.tsbuildinfo") == "{}\n"


def test_a_file_the_projects_own_gitignore_names_is_removed_without_a_second_rule(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, base_files={".gitignore": "*.secret\n"})
    w.commit_on_branch({"keys/prod.secret": "k\n"})
    findings, _line = w.check()
    assert findings == []
    assert "keys/prod.secret" not in w.branch_files()
    assert w.branch_file(".gitignore") == "*.secret\n"                         # nothing appended: already ignored


def test_a_source_file_only_the_gitignore_names_is_reported_not_removed(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, base_files={".gitignore": "generated/\n"})
    w.commit_on_branch({"generated/api.ts": "export const a = 1\n", "generated/data.json": "{}"})
    findings, _line = w.check()
    assert [f["path"] for f in findings] == ["generated/api.ts"]
    assert "generated/data.json" not in w.branch_files()


def test_a_project_opts_out_in_the_settings(world):
    world.policy["proj"] = {"level": "auto-review", "hygiene_autoclean": False}
    world.commit_on_branch({"test-results/a.json": "{}"})
    findings, _line = world.check()
    assert [f["path"] for f in findings] == ["test-results/a.json"]
    assert world.notes == []


def test_a_project_can_opt_out_of_the_gitignore_rule_only(world):
    world.policy["proj"] = {"level": "auto-review", "hygiene_gitignore": False}
    world.commit_on_branch({"test-results/a.json": "{}"})
    findings, _line = world.check()
    assert findings == [] and ".gitignore" not in world.branch_files()


def test_the_project_adds_its_own_junk_patterns_in_the_settings(world):
    world.policy["proj"] = {"level": "auto-review", "hygiene_junk": ["*.scratch"]}
    world.commit_on_branch({"notes/idea.scratch": "x\n"})
    findings, _line = world.check()
    assert findings == [] and "notes/idea.scratch" not in world.branch_files()
    assert "*.scratch" in world.branch_file(".gitignore").split()


def test_a_branch_with_nothing_to_clean_gets_no_commit(world):
    world.commit_on_branch({"src/app.py": "x = 3\n"})
    before = _git(world.repo, "rev-parse", BRANCH)
    findings, _line = world.check()
    assert findings == [] and _git(world.repo, "rev-parse", BRANCH) == before and world.notes == []


def test_a_room_plan_file_is_never_junk_and_never_removed(world):
    world.commit_on_branch({"docs/plans/plan.bak": "steps\n"})
    world.check()
    assert "docs/plans/plan.bak" in world.branch_files()


def test_the_clean_up_commit_keeps_the_reviews_approval_of_the_head_before_it(world):
    """The rig's own commit only removes junk; without this a reviewed room would need a second review (9a484c74)."""
    world.commit_on_branch({"test-results/a.json": "{}"})
    before = _git(world.repo, "rev-parse", BRANCH).strip()
    world.row.update({"review_ok": True, "review_ok_head": before})
    world.check()
    after = _git(world.repo, "rev-parse", BRANCH).strip()
    assert after != before and world.row["review_ok_head"] == after
