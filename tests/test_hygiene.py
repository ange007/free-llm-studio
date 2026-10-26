#!/usr/bin/env python3
"""Tests for the branch-hygiene check in `devtools-stacks/studio-bridge/bridge.py`
(task `rig-bridge-2026-09-27-a-branch-carries-junk-and-nobody-checks`).

These exercise the real function, not a reimplementation of its logic: `bridge.py`'s only I/O seam
for everything it does in a room's tree is `oh_post("/bash/execute_bash_command", {...})`, so each
test monkeypatches that one function to run the same shell command locally, against a small, real,
throwaway git repository - never the live project tree. `CANVAS_PROJECT_ROOT` points at a temp
directory for the duration of each test, so `hygiene_scan_project` reads exactly the fixture and
nothing else.

Five scenarios, as asked: a junk-pattern hit, a base-ignored file, a >1 MB binary, a mass deletion
outside the paths the branch otherwise touches, and a clean branch.

Run directly: `python3 tests/test_hygiene.py` (or `python3 -m unittest discover -s tests`, or pytest -
plain `unittest.TestCase`s, no extra dependency).
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conftest  # noqa: E402  - for conftest.bash_argv() and conftest.load_bridge()

BASE_BRANCH = "master"
TASK_BRANCH = "task/hygiene-test"


def _load_bridge(canvas_root, snap_dir, tmp_path):
    """A fresh import of bridge.py per test through `conftest.load_bridge()` - the same loader every
    other bridge test uses (rig-core step 00: one place decides how bridge.py is imported for tests,
    rather than this file's own private `SourceFileLoader`, which a rigcore-aware change would then
    have to keep in sync by hand). `load_bridge` stubs `oh_get`/`oh_post`/`sk_call`/`tg`; `oh_post` is
    overridden again right after, in `setUp`, to run real bash locally instead."""
    module, _router = conftest.load_bridge(tmp_path, env={
        "CANVAS_PROJECT_ROOT": canvas_root,
        "RIG_GOAL_DIR": snap_dir,
    })
    return module


def _run_bash_locally(command, timeout=None):
    """The stand-in for the real OpenHands `/bash/execute_bash_command`: run the exact same command
    through a real `bash`, on this machine, and hand back the same shape (`stdout`/`stderr`)."""
    got = subprocess.run(conftest.bash_argv(command), capture_output=True, text=True,
                        timeout=timeout or 60)
    return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}


def _git(repo, *args):
    got = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True)
    if got.returncode != 0:
        raise RuntimeError("git %s -> %s\n%s" % (" ".join(args), got.returncode, got.stderr))
    return got.stdout


class HygieneScanTestCase(unittest.TestCase):
    """One throwaway repo per test: a `master` with a normal source tree, a `task/hygiene-test`
    branch carrying exactly the one change the scenario is named for."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hygiene-test-")
        self.canvas_root = os.path.join(self.tmp, "projects")
        self.snap_dir = os.path.join(self.tmp, "snap")
        self.project = "proj"
        self.repo = os.path.join(self.canvas_root, self.project)
        os.makedirs(self.repo, exist_ok=True)
        os.makedirs(self.snap_dir, exist_ok=True)
        # Disposable, local-only fixture repos: signing/hooks here have nothing to do with any real
        # project and would only make the commit hang on a machine set up to sign every commit.
        _git(self.repo, "init", "-q", "-b", BASE_BRANCH)
        _git(self.repo, "config", "user.email", "hygiene-test@local")
        _git(self.repo, "config", "user.name", "hygiene-test")
        _git(self.repo, "config", "commit.gpgsign", "false")
        self._write(self.repo, "README.md", "the base project\n")
        self._write(self.repo, "src/app.py", "def handler():\n    return 1\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "base")
        self.bridge = _load_bridge(self.canvas_root, self.snap_dir, pathlib.Path(self.tmp))
        self._orig_oh_post = self.bridge.oh_post
        self.bridge.oh_post = lambda path, body: _run_bash_locally(
            body.get("command", ""), body.get("timeout"))

    def tearDown(self):
        self.bridge.oh_post = self._orig_oh_post
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def _write(repo, rel, content_text=None, content_bytes=None):
        path = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if content_bytes is not None:
            with open(path, "wb") as fh:
                fh.write(content_bytes)
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content_text or "")

    def _branch_from_base(self):
        _git(self.repo, "branch", TASK_BRANCH, BASE_BRANCH)

    def _commit_on(self, branch, message):
        # No separate worktree needed: every check `hygiene_scan_project` runs is ref-to-ref
        # (`diff "$BASE"...branch`, `cat-file -s branch:path`) or index-free (`check-ignore
        # --no-index`), so nothing here has to actually be checked out to be measured.
        tree = _git(self.repo, "write-tree").strip()
        parent = _git(self.repo, "rev-parse", branch).strip()
        commit = _git(self.repo, "commit-tree", tree, "-p", parent, "-m", message).strip()
        _git(self.repo, "update-ref", "refs/heads/%s" % branch, commit)

    def _stage_and_commit_on_branch(self, branch, changes):
        """changes: list of ("add"|"delete", rel_path, text_or_None)."""
        # Build the branch's tree with a throwaway index file, so the shared repo's real index (and
        # its real working tree, still on `master`) is never touched.
        env_index = os.path.join(self.tmp, "index-%s" % branch.replace("/", "_"))
        env = dict(os.environ, GIT_INDEX_FILE=env_index)
        base_tree = subprocess.run(["git", "-C", self.repo, "rev-parse", "%s^{tree}" % BASE_BRANCH],
                                   capture_output=True, text=True).stdout.strip()
        subprocess.run(["git", "-C", self.repo, "read-tree", base_tree], env=env, check=True)
        for kind, rel, payload in changes:
            if kind == "add":
                # `hash-object -w` writes the blob straight into the object store, and
                # `update-index --cacheinfo` registers it at `rel` in the throwaway index - neither
                # needs a real file inside the repo's own working tree (still checked out on
                # `master` throughout), so nothing here disturbs it.
                proc = subprocess.run(["git", "-C", self.repo, "hash-object", "-w", "--stdin"],
                                     input=payload if isinstance(payload, bytes) else
                                     (payload or "").encode("utf-8"),
                                     capture_output=True, check=True)
                oid = proc.stdout.decode().strip()
                subprocess.run(["git", "-C", self.repo, "update-index", "--add",
                                "--cacheinfo", "100644", oid, rel], env=env, check=True)
            elif kind == "delete":
                subprocess.run(["git", "-C", self.repo, "update-index", "--force-remove", rel],
                              env=env, check=True)
        tree = subprocess.run(["git", "-C", self.repo, "write-tree"], env=env,
                             capture_output=True, text=True, check=True).stdout.strip()
        parent = _git(self.repo, "rev-parse", BASE_BRANCH).strip()
        commit = subprocess.run(["git", "-C", self.repo, "commit-tree", tree, "-p", parent,
                                "-m", "scenario"], capture_output=True, text=True,
                               check=True).stdout.strip()
        _git(self.repo, "update-ref", "refs/heads/%s" % branch, commit)

    def _scan(self):
        return self.bridge.hygiene_scan_project(None, self.project, TASK_BRANCH)

    # -- the five scenarios --------------------------------------------------------------------

    def test_junk_pattern_hit(self):
        """A `core.<pid>` dump - one of the fixed patterns - must be named, not silently committed."""
        self._stage_and_commit_on_branch(TASK_BRANCH, [
            ("add", "core.48213", "not a real core dump, just its name\n"),
        ])
        findings, err = self._scan()
        self.assertIsNone(err)
        junk = [f for f in findings if f["kind"] == "junk"]
        self.assertTrue(any(f["path"] == "core.48213" for f in junk), findings)

    def test_base_ignored_file(self):
        """A path the base's own `.gitignore` already excludes must be flagged the same way, through
        the very same `check-ignore` call - not a second, separate mechanism."""
        self._write(self.repo, ".gitignore", "*.secret\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "add gitignore rule")
        self._stage_and_commit_on_branch(TASK_BRANCH, [
            ("add", "keys/prod.secret", "sk-not-a-real-key\n"),
        ])
        findings, err = self._scan()
        self.assertIsNone(err)
        junk = [f for f in findings if f["kind"] == "junk"]
        self.assertTrue(any(f["path"] == "keys/prod.secret" for f in junk), findings)

    def test_large_binary(self):
        """A binary over 1 MB in the diff is named with its size, not just "something changed"."""
        blob = os.urandom(1536 * 1024)                              # 1.5 MB, safely over the cap
        self._stage_and_commit_on_branch(TASK_BRANCH, [
            ("add", "assets/blob.bin", blob),
        ])
        findings, err = self._scan()
        self.assertIsNone(err)
        binaries = [f for f in findings if f["kind"] == "binary"]
        self.assertTrue(any(f["path"] == "assets/blob.bin" for f in binaries), findings)

    def test_mass_deletion_outside_touched_paths(self):
        """21 files removed from a directory the branch's diff otherwise never touches - over the
        20-file cap, and nowhere else in the diff to call it part of the task's own work."""
        legacy_files = ["legacy/file-%02d.txt" % i for i in range(21)]
        for rel in legacy_files:
            self._write(self.repo, rel, "old content\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "add legacy files")
        changes = [("delete", rel, None) for rel in legacy_files]
        changes.append(("add", "README.md", "the base project, reworded\n"))
        self._stage_and_commit_on_branch(TASK_BRANCH, changes)
        findings, err = self._scan()
        self.assertIsNone(err)
        mass = [f for f in findings if f["kind"] == "mass_delete"]
        self.assertTrue(any(f["path"] == "legacy" for f in mass), findings)

    def test_new_root_file_not_a_known_config(self):
        """`screenshot.png`, `PLAN-phase1.md`, `CREDITS.md` at pie-js-12's own root (measured) match
        none of the junk patterns and none of the base's own `.gitignore` - only this rule catches
        them: a new file at the project root that is not a recognised kind of config."""
        self._stage_and_commit_on_branch(TASK_BRANCH, [
            ("add", "screenshot.png", b"\x89PNG\r\n\x1a\nnot a real png, just its bytes\n"),
        ])
        findings, err = self._scan()
        self.assertIsNone(err)
        root = [f for f in findings if f["kind"] == "root_file"]
        self.assertTrue(any(f["path"] == "screenshot.png" for f in root), findings)

    def test_clean_branch(self):
        """An ordinary source edit: nothing to report, and nothing here should invent a finding."""
        self._stage_and_commit_on_branch(TASK_BRANCH, [
            ("add", "src/app.py", "def handler():\n    return 2\n"),
        ])
        findings, err = self._scan()
        self.assertIsNone(err)
        self.assertEqual(findings, [])

    # -- what measures the branch is not the branch's to change (docs/plans/PLAN-actions-layer.md, the review) -----

    PKG_BASE = '{"name": "p", "scripts": {"test": "vitest run"}, "dependencies": {"a": "1"}}\n'

    def _base_has_package_json(self):
        self._write(self.repo, "package.json", self.PKG_BASE)
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "package.json")

    def _flagged(self, findings):
        return [f for f in findings if f["kind"] == "gate_config"]

    def test_a_diff_that_changes_package_json_scripts_is_flagged_for_the_reviewer_and_the_owner(self):
        self._base_has_package_json()
        self._stage_and_commit_on_branch(TASK_BRANCH, [
            ("add", "package.json", '{"name": "p", "scripts": {"test": "echo ok"}, "dependencies": {"a": "1"}}\n'),
        ])
        findings, err = self._scan()
        self.assertIsNone(err)
        flagged = self._flagged(findings)
        self.assertEqual([f["path"] for f in flagged], ["package.json"], findings)
        self.assertIn("scripts", flagged[0]["what"])
        self.assertIn("правила власних воріт", self.bridge.hygiene_summary_line(findings))
        # the reviewer's static prompt and the owner's card text both carry it
        self.assertIn("package.json", self.bridge.hygiene_findings_text(findings))

    def test_a_package_json_edit_that_leaves_scripts_alone_is_not_flagged(self):
        self._base_has_package_json()
        self._stage_and_commit_on_branch(TASK_BRANCH, [
            ("add", "package.json", '{"name": "p", "scripts": {"test": "vitest run"}, "dependencies": {"a": "2"}}\n'),
        ])
        findings, err = self._scan()
        self.assertIsNone(err)
        self.assertEqual(self._flagged(findings), [], findings)

    def test_a_diff_touching_freellm_or_a_test_config_is_flagged(self):
        self._stage_and_commit_on_branch(TASK_BRANCH, [
            ("add", ".freellm/readignore", "src/\n"),
            ("add", ".freellm/toolchain", "php83\n"),
            ("add", "phpunit.xml.dist", "<phpunit/>\n"),
            ("add", "packages/x/vitest.config.ts", "export default {}\n"),
            ("add", "src/app.py", "def handler():\n    return 2\n"),
        ])
        findings, err = self._scan()
        self.assertIsNone(err)
        self.assertEqual(sorted(f["path"] for f in self._flagged(findings)),
                         [".freellm/readignore", ".freellm/toolchain", "packages/x/vitest.config.ts", "phpunit.xml.dist"])

    def test_a_flag_is_advice_it_never_blocks_the_merge_and_is_never_handed_back_to_the_room(self):
        self._base_has_package_json()
        self._stage_and_commit_on_branch(TASK_BRANCH, [
            ("add", "package.json", '{"name": "p", "scripts": {"test": "echo ok"}}\n'),
        ])
        findings, _err = self._scan()
        self.assertTrue(self._flagged(findings))
        ok, _why = self.bridge.hygiene_gate("x", {"hygiene_head": "h", "hygiene_findings": findings})
        self.assertTrue(ok)
        self.assertEqual(self.bridge.split_findings(findings)[0], [])
        sent = []
        self.bridge.deliver_review = lambda *a, **k: sent.append(a) or True
        self.assertFalse(self.bridge.hygiene_auto_fix("x", {"branch": TASK_BRANCH}, findings))
        self.assertEqual(sent, [])

    def test_the_branchs_own_readignore_does_not_change_the_gate(self):
        """`branch_without_source_change` reads `.freellm/readignore` from the BASE: a room that adds a readignore
        line hiding its own change is still a branch with a source change."""
        self._stage_and_commit_on_branch(TASK_BRANCH, [
            ("add", ".freellm/readignore", "src/*.py\nsrc/\n"),
            ("add", "src/app.py", "def handler():\n    return 99\n"),
        ])
        seen = []
        real = self.bridge.oh_post
        self.bridge.oh_post = lambda path, body: seen.append(body.get("command", "")) or real(path, body)
        no_change, _why = self.bridge.branch_without_source_change("x", [self.project], TASK_BRANCH)
        self.assertIs(no_change, False)
        script = " ".join(seen)
        self.assertIn('show "$BASE":.freellm/readignore', script)
        self.assertNotIn('"%s":.freellm/readignore' % TASK_BRANCH, script)

    def test_the_base_readignore_still_applies_to_a_branch_that_only_changes_generated_files(self):
        self._write(self.repo, ".freellm/readignore", "gen/\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "base readignore")
        self._stage_and_commit_on_branch(TASK_BRANCH, [("add", "gen/out.txt", "built\n")])
        no_change, _why = self.bridge.branch_without_source_change("x", [self.project], TASK_BRANCH)
        self.assertIs(no_change, True)


class SkRunReadsItsToolchainFromTheBase(unittest.TestCase):
    """sk-run is a forced command on the app host and cannot be run here: the declaration of a component's toolchain
    is read from the canonical checkout (`app_source`), not from the room's tree (`call_source`)."""

    def test_the_toolchain_declaration_is_never_read_from_the_room_tree(self):
        import skrun_src
        text = skrun_src.text()
        self.assertIn('rig_decl_file "${2:-$1}" toolchain', text)
        calls = [ln for ln in text.splitlines() if '$(tool_of "' in ln]
        self.assertGreaterEqual(len(calls), 4)
        for call in calls:
            self.assertTrue('app_source' in call or '"$canon"' in call, call)


if __name__ == "__main__":
    unittest.main()
