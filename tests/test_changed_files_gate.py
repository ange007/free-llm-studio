"""The gate checks a branch's changed files before review (bridge.py), task
`rig-bridge-2026-09-29-changed-files-are-not-checked-before-review`.

Measured need: pie-js-12 (room 4be7d8c9) commit d9be877 deleted CommandLog's closing brace in
packages/core/src/history.ts - 4 review rounds and 2 fix rounds stayed red while the room's own
"Tests: 111 passed (111)" read green (28/38 test files had failed to even load). vicus-web-50's
App.vue imported a ScrollToTop.vue that does not exist - review said ok twice. `validate_code` on the
changed files alone answers both at once; a FAIL now blocks `merge_allowed()` the same way a red test
run does, reaches the fix round and the review bundle verbatim, and lint (the project's own configured
linter) rides beside it as a warning that never blocks.

These functions are new: against `origin/main` (before this task) every test below fails immediately
with `AttributeError` (`bridge.module.validate_gate_run` does not exist) - that is this suite's own
"fails first" for a feature that has no earlier, narrower implementation to diff against.
"""
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conftest  # noqa: E402


def _base_row(**extra):
    row = {"branch": "task/demo-branch", "projects": ["demo-project"], "review_ok": True,
           "review_rounds": 1, "worktree": "abcd1234"}
    row.update(extra)
    return row


def _no_head_lookup(bridge):
    """`branch_head()` shells out; every gate test below cares about the gate logic, not the head
    lookup, so it is pinned to a constant that never matches a cached `..._head` (forcing a fresh
    measurement) unless a test says otherwise."""
    bridge.module.branch_head = lambda cid, project, fresh=False: "deadbeef"


# ------------------------------------------------------------------ changed_code_file_paths (real git)
BASE_BRANCH = "master"
TASK_BRANCH = "task/gate-demo"


def _git(repo, *args):
    got = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True)
    assert got.returncode == 0, "git %s failed: %s" % (" ".join(args), got.stderr)
    return got.stdout


def _make_repo(tmp_path):
    repo = str(tmp_path / "demo-project")
    os.makedirs(repo)
    _git(repo, "init", "-q", "-b", BASE_BRANCH)
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
    with open(os.path.join(repo, "keep.md"), "w") as fh:
        fh.write("docs, unrelated to any checker\n")
    with open(os.path.join(repo, "gone.js"), "w") as fh:
        fh.write("var x = 1;\n")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "seed files")
    _git(repo, "checkout", "-q", "-b", TASK_BRANCH)
    os.remove(os.path.join(repo, "gone.js"))
    with open(os.path.join(repo, "src.ts"), "w") as fh:
        fh.write("export const x: number = 1;\n")
    with open(os.path.join(repo, "README.md"), "w") as fh:
        fh.write("more docs\n")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "branch work")
    return repo


def test_changed_code_file_paths_skips_deleted_and_docs(bridge, tmp_path):
    canvas_root = str(tmp_path / "canvas")
    os.makedirs(canvas_root)
    repo = _make_repo(tmp_path)
    os.rename(repo, os.path.join(canvas_root, "demo-project"))
    bridge.module.CANVAS_PROJECT_ROOT = canvas_root

    def run_bash(command, timeout=None):
        got = subprocess.run(conftest.bash_argv(command), capture_output=True, text=True,
                             timeout=timeout or 60)
        return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}

    bridge.module.oh_post = lambda path, body: run_bash(body["command"], body.get("timeout"))
    files = bridge.module.changed_code_file_paths("demo-project", TASK_BRANCH)
    # gone.js was deleted on the branch (--diff-filter=d drops it); keep.md/README.md are docs-only.
    assert files == ["src.ts"], files


# ------------------------------------------------------------------ rig-bridge-2026-09-29 (operator
# addendum, item 3a): a two-dot diff against "$BASE" counts the base's own commits made *after* the
# branch diverged as the branch's own. This repo shape is the measured live one: `vicus-prod-47`
# (479478ed) and `vicus-settings-59` (9a721b11) both reported almost the same, inflated size because
# `vicus` master gained two real commits (eae2c07, e0ed064) after both branches were cut.

def _make_repo_with_base_drift(tmp_path, name="drift-project"):
    repo = str(tmp_path / name)
    os.makedirs(repo)
    _git(repo, "init", "-q", "-b", BASE_BRANCH)
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
    _git(repo, "checkout", "-q", "-b", TASK_BRANCH)
    with open(os.path.join(repo, "own.ts"), "w") as fh:
        fh.write("export const x: number = 1;\n")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "the branch's own work")
    _git(repo, "checkout", "-q", BASE_BRANCH)
    with open(os.path.join(repo, "unrelated.txt"), "w") as fh:
        fh.write("\n".join(["unrelated master line %d" % i for i in range(200)]) + "\n")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
         "-m", "unrelated master work after the branch diverged")
    _git(repo, "checkout", "-q", TASK_BRANCH)
    return repo


def _stub_real_git(bridge, canvas_root):
    def run_bash(command, timeout=None):
        got = subprocess.run(conftest.bash_argv(command), capture_output=True, text=True,
                             timeout=timeout or 60)
        return {"stdout": got.stdout, "stderr": got.stderr, "exit_code": got.returncode}
    bridge.module.CANVAS_PROJECT_ROOT = canvas_root
    bridge.module.oh_post = lambda path, body: run_bash(body["command"], body.get("timeout"))


def test_changed_code_file_paths_ignores_base_drift_after_divergence(bridge, tmp_path):
    canvas_root = str(tmp_path / "canvas")
    os.makedirs(canvas_root)
    repo = _make_repo_with_base_drift(tmp_path)
    os.rename(repo, os.path.join(canvas_root, "drift-project"))
    _stub_real_git(bridge, canvas_root)
    files = bridge.module.changed_code_file_paths("drift-project", TASK_BRANCH)
    assert files == ["own.ts"], files


def test_changed_file_paths_ignores_base_drift_after_divergence(bridge, tmp_path):
    canvas_root = str(tmp_path / "canvas")
    os.makedirs(canvas_root)
    repo = _make_repo_with_base_drift(tmp_path)
    os.rename(repo, os.path.join(canvas_root, "drift-project"))
    _stub_real_git(bridge, canvas_root)
    files = bridge.module.changed_file_paths("drift-project", TASK_BRANCH)
    assert files == ["own.ts"], files


def test_automerge_diff_check_ignores_base_drift_after_divergence(bridge, tmp_path):
    """The exact shape measured live 2026-09-29: without three dots this would count
    `unrelated.txt`'s 200 lines as the branch's own and (with a low enough cap) block automerge for
    work the branch never did."""
    canvas_root = str(tmp_path / "canvas")
    os.makedirs(canvas_root)
    repo = _make_repo_with_base_drift(tmp_path)
    os.rename(repo, os.path.join(canvas_root, "drift-project"))
    _stub_real_git(bridge, canvas_root)
    bridge.module.AUTOMERGE_DIFF_FILE_CAP = 20
    bridge.module.AUTOMERGE_DIFF_LINE_CAP = 50            # own.ts's 1 line passes; unrelated.txt's 200 would not
    ok, why = bridge.module.automerge_diff_check(["drift-project"], TASK_BRANCH)
    assert ok is True, why
    assert "1 файл" in why, why


# --------------------------------------------------------------------------------------------------
# rig-bridge-2026-09-29-auto-merge-counts-lines-instead-of-asking-whether-the-review-read-them: the
# 20/400 hard cap is now only a runaway ceiling (default 200/5000) - the actual condition is "did a
# reviewer see the whole diff" (`row["review_bundle_truncated"]`).

def test_automerge_diff_check_blocks_a_truncated_review(bridge, tmp_path):
    canvas_root = str(tmp_path / "canvas")
    os.makedirs(canvas_root)
    repo = _make_repo(tmp_path)
    os.rename(repo, os.path.join(canvas_root, "demo-project"))
    _stub_real_git(bridge, canvas_root)
    bridge.module.save_goal("trunc-1", {"review_bundle_truncated": True})
    ok, why = bridge.module.automerge_diff_check(["demo-project"], TASK_BRANCH, cid="trunc-1")
    assert ok is False
    assert "обрізаний" in why


def test_automerge_diff_check_passes_a_fully_read_772_line_diff(bridge, tmp_path):
    """kontrl-tariff-34's own measured shape (16e641ba): 15 files, 772 lines - blocked by the old
    20/400 cap; must pass now that a reviewer is recorded as having read the whole thing, since 772
    lines is still well inside the new 200-file/5000-line runaway ceiling."""
    canvas_root = str(tmp_path / "canvas")
    os.makedirs(canvas_root)
    repo = _make_repo(tmp_path)
    os.rename(repo, os.path.join(canvas_root, "demo-project"))
    _stub_real_git(bridge, canvas_root)
    bridge.module.save_goal("full-read-1", {"review_bundle_truncated": False})
    ok, why = bridge.module.automerge_diff_check(["demo-project"], TASK_BRANCH, cid="full-read-1")
    assert ok is True, why


def test_automerge_diff_check_no_review_yet_is_not_read_as_truncated(bridge, tmp_path):
    """A branch nothing has reviewed yet has no opinion recorded either way - that is a different
    condition's problem (`merge_allowed`'s own `review_ok` requirement), not this one's to refuse."""
    canvas_root = str(tmp_path / "canvas")
    os.makedirs(canvas_root)
    repo = _make_repo(tmp_path)
    os.rename(repo, os.path.join(canvas_root, "demo-project"))
    _stub_real_git(bridge, canvas_root)
    bridge.module.save_goal("never-reviewed-1", {})
    ok, why = bridge.module.automerge_diff_check(["demo-project"], TASK_BRANCH, cid="never-reviewed-1")
    assert ok is True, why


def test_automerge_diff_check_runaway_cap_blocks_even_a_fully_read_diff(bridge, tmp_path):
    canvas_root = str(tmp_path / "canvas")
    os.makedirs(canvas_root)
    repo = _make_repo(tmp_path)
    os.rename(repo, os.path.join(canvas_root, "demo-project"))
    _stub_real_git(bridge, canvas_root)
    bridge.module.AUTOMERGE_DIFF_LINE_CAP = 1     # the demo repo's diff is well over 1 line
    bridge.module.save_goal("runaway-1", {"review_bundle_truncated": False})
    ok, why = bridge.module.automerge_diff_check(["demo-project"], TASK_BRANCH, cid="runaway-1")
    assert ok is False
    assert "стельовий" in why


def test_automerge_runaway_cap_defaults_to_200_5000(bridge):
    bridge.module.project_policy_all = lambda: {}
    assert bridge.module.automerge_runaway_cap(["demo-project"]) == (200, 5000)


def test_automerge_runaway_cap_uses_the_strictest_per_project_override(bridge):
    bridge.module.project_policy_all = lambda: {
        "demo-project": {"level": "auto-merge", "automerge_file_cap": 50, "automerge_line_cap": 900},
        "other-project": {"level": "auto-merge"},
    }
    assert bridge.module.automerge_runaway_cap(["demo-project", "other-project"]) == (50, 900)


def test_automerge_key_shape_check_ignores_base_drift_after_divergence(bridge, tmp_path):
    canvas_root = str(tmp_path / "canvas")
    os.makedirs(canvas_root)
    repo = _make_repo_with_base_drift(tmp_path, name="drift-keys")
    # a secret-shaped string, but only on the BASE side after the branch already cut away from it -
    # never part of this branch's own diff.
    _git(repo, "checkout", "-q", BASE_BRANCH)
    with open(os.path.join(repo, "unrelated.txt"), "a") as fh:
        fh.write("sk-abcdefghijklmnopqrstuvwxyz0123\n")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--amend", "--no-edit")
    _git(repo, "checkout", "-q", TASK_BRANCH)
    os.rename(repo, os.path.join(canvas_root, "drift-keys"))
    _stub_real_git(bridge, canvas_root)
    ok, why = bridge.module.automerge_key_shape_check(["drift-keys"], TASK_BRANCH)
    assert ok is True, why


# ------------------------------------------------------------------ validate_gate_run / validate_gate
def test_validate_fail_blocks_merge_the_same_way_a_red_test_run_does(bridge):
    cid = "gate-validate-fail"
    row = _base_row(test_green=True, test_scope="повний")
    bridge.module.save_goal(cid, row)
    _no_head_lookup(bridge)
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/history.ts"]
    bridge.module.hygiene_gate = lambda cid, row=None: (True, "чисто")
    bridge.module.owner_merge_overlap = lambda projects, branch: (True, "no overlap")

    def sk_call_stub(tool, args, timeout=1000):
        assert tool == "validate_code"
        if args.get("ref") == "":
            # the base/canonical comparison for the .ts FAIL: clean there, so the branch's own FAIL
            # is a NEW error, not a pre-existing one.
            return {"exit_code": 0, "output": "OK src/history.ts  [tsc]"}
        return {"exit_code": 1,
                "output": "FAIL src/history.ts:187:1: Expected identifier  [tsc]\nSUMMARY files=1 ok=0 fail=1"}

    bridge.module.sk_call = sk_call_stub
    ok, line = bridge.module.validate_gate_run(cid)
    assert ok is False
    assert "history.ts" in line

    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is False
    assert "validate" in why.lower()


def test_validate_ok_does_not_block_merge(bridge):
    cid = "gate-validate-ok"
    row = _base_row(test_green=True, test_head="deadbeef", test_scope="повний")
    bridge.module.save_goal(cid, row)
    _no_head_lookup(bridge)
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.php"]
    bridge.module.hygiene_gate = lambda cid, row=None: (True, "чисто")
    bridge.module.owner_merge_overlap = lambda projects, branch: (True, "no overlap")
    bridge.module.sk_call = lambda tool, args, timeout=1000: {"exit_code": 0, "output": "OK src/a.php  [php -l]"}
    ok, line = bridge.module.validate_gate_run(cid)
    assert ok is True
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is True, why


def test_validate_not_yet_measured_passes_but_is_not_read_as_ok(bridge):
    """Unknown is not green, but it also must not be a permanent refusal for a branch nothing has
    checked yet - validate_gate itself passes on `None` (`hygiene_gate`'s own precedent)."""
    cid = "gate-validate-unmeasured"
    row = _base_row()
    bridge.module.save_goal(cid, row)
    ok, why = bridge.module.validate_gate(cid, row)
    assert ok is True
    assert "не міряно" in why


def test_new_errors_only_a_preexisting_base_failure_is_not_counted(bridge):
    """vicus-web-50-shaped case, inverted: an error already true on the canonical (base) copy of a
    .ts/.vue file is not "the branch broke this" - only a NEW error blocks the merge."""
    cid = "gate-validate-preexisting"
    row = _base_row(test_green=True, test_scope="повний")
    bridge.module.save_goal(cid, row)
    _no_head_lookup(bridge)
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/App.vue"]
    bridge.module.hygiene_gate = lambda cid, row=None: (True, "чисто")
    bridge.module.owner_merge_overlap = lambda projects, branch: (True, "no overlap")

    calls = []

    def sk_call_stub(tool, args, timeout=1000):
        calls.append(args.get("ref"))
        if args.get("ref") == "":     # the base/canonical check
            return {"exit_code": 1, "output": "FAIL src/App.vue:3:1: pre-existing complaint  [vue-tsc]"}
        return {"exit_code": 1, "output": "FAIL src/App.vue:3:1: pre-existing complaint  [vue-tsc]"}

    bridge.module.sk_call = sk_call_stub
    ok, line = bridge.module.validate_gate_run(cid)
    assert ok is True, line
    assert "" in calls, "must have compared against the canonical (base) directory (ref='')"


def test_changed_code_file_paths_skips_extensionless_and_submodule_paths(bridge):
    """Operator report, 2026-09-29 (live, vicus-prod-47/479478ed): `libs/php-foundation` - a shared
    package mounted into vicus, not a file inside it - showed up in vicus's own `git diff --name-only`
    and was handed to `validate_code` as if it were one of vicus's own files, coming back `REFUSED:
    resolves outside vicus` and counted as a FAIL among 13 otherwise-clean files. Neither it nor a
    plain dotfile like `.gitattributes` has an extension `validate_code`/`lint_code` has ever had a
    checker for - filtered out before the call now, not sent at all."""
    cid = "gate-changed-files-no-ext"
    bridge.module.save_goal(cid, _base_row())

    def run_bash(command, timeout=None):
        assert "diff --diff-filter=d" in command
        return {"stdout": "app/Http/Controllers/TariffsController.php\n.gitattributes\nlibs/php-foundation\n"
                          "composer.json\n"}

    bridge.module.oh_post = lambda path, body: run_bash(body["command"], body.get("timeout"))
    files = bridge.module.changed_code_file_paths("vicus", "task/demo")
    assert files == ["app/Http/Controllers/TariffsController.php", "composer.json"], files


def test_validate_refused_is_not_measured_not_a_fail(bridge):
    """Operator report, 2026-09-29 (live, kontrl-tariff-34/16e641ba): the room's own tree was already
    broken (its test run separately failed with "Could not open input file: artisan") - every file
    `validate_code` was asked about came back `REFUSED: no such file in the tree`, and the pre-fix code
    read all ten as FAILs and blocked the merge on them. A REFUSED means the checker never ran at all
    (path resolution failed, tree unreachable) - "not measured", the same as a branch with no recorded
    run at all, never a found defect; only a real FAIL (the checker ran and produced a file:line)
    blocks."""
    cid = "gate-validate-refused-not-fail"
    row = _base_row(test_green=True, test_scope="повний")
    bridge.module.save_goal(cid, row)
    _no_head_lookup(bridge)
    bridge.module.changed_code_file_paths = lambda project, branch: ["app/Models/User.php", ".gitattributes"]
    bridge.module.hygiene_gate = lambda cid, row=None: (True, "чисто")
    bridge.module.owner_merge_overlap = lambda projects, branch: (True, "no overlap")
    bridge.module.sk_call = lambda tool, args, timeout=1000: {
        "exit_code": 1,
        "output": ("REFUSED app/Models/User.php: no such file in the tree abcd1234\n"
                  "REFUSED .gitattributes: no such file in the tree abcd1234\nSUMMARY files=2 ok=0 fail=0 refused=2")}
    ok, line = bridge.module.validate_gate_run(cid)
    # 2026-10-12 (kontrl-tariff-34 merged a test file with a parse error on exactly this answer): a refusal is still no defect, but
    # when EVERY file was refused because the tree has none of them the check looked at nothing - it is not "ok", it is not measured
    # and the merge waits until it can look (never cached, asked again next pass)
    assert ok is None, line
    assert "не перевірено" in line
    row = bridge.module.recall_goal(cid)
    assert row["validate_unchecked"] is True and not row.get("validate_head")
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is False and "невідоме не є зеленим" in why, why


def test_lint_findings_never_block_a_merge(bridge):
    cid = "gate-lint-warns"
    row = _base_row(test_green=True, test_head="deadbeef", test_scope="повний", validate_ok=True, validate_line="validate: 1 ok",
                    validate_head="deadbeef")
    bridge.module.save_goal(cid, row)
    _no_head_lookup(bridge)
    bridge.module.hygiene_gate = lambda cid, row=None: (True, "чисто")
    bridge.module.owner_merge_overlap = lambda projects, branch: (True, "no overlap")
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.js"]
    bridge.module.sk_call = lambda tool, args, timeout=1000: (
        {"exit_code": 0, "output": "WARN src/a.js:1:1: no-unused-vars  [eslint]\nSUMMARY"} if tool == "lint_code"
        else pytest.fail("unexpected tool %r" % tool))
    line, findings = bridge.module.lint_gate_run(cid)
    assert findings and findings[0]["path"] == "src/a.js"
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is True, why


# ------------------------------------------------------------------ review bundle / fix-round message
def test_review_bundle_carries_the_validate_fail_verbatim(bridge):
    cid = "gate-bundle"
    row = _base_row(validate_ok=False,
                    validate_line="validate: 0 ok, 1 FAIL (src/history.ts)",
                    validate_excerpt="FAIL src/history.ts:187:1: Expected identifier  [tsc]")
    bridge.module.save_goal(cid, row)
    bridge.module._bundle_task_file_text = lambda cid, projects: ""
    bridge.module._branch_diff_and_files = lambda cid, project, branch, **kw: ("", [])
    bundle, over_cap = bridge.module.build_review_bundle(cid, row)
    assert "history.ts:187" in bundle
    assert "Expected identifier" in bundle


def test_fix_round_message_includes_validate_excerpt(bridge):
    row = _base_row(validate_ok=False, validate_line="validate: 0 ok, 1 FAIL (src/App.vue)",
                    validate_excerpt="FAIL src/App.vue:3:1: TS2307: Cannot find module\n  './ScrollToTop.vue'")
    note = bridge.module.review_fix_note(row, "")
    assert "TS2307" in note
    assert "validate" in note.lower()


# ------------------------------------------------------------------ autofix (owner addendum, 2026-09-29)
def _stub_task_root(bridge, path):
    bridge.module.task_root = lambda cid, project: path


def test_autofix_commits_on_change(bridge, tmp_path):
    cid = "gate-autofix-commit"
    row = _base_row()
    bridge.module.save_goal(cid, row)
    _no_head_lookup(bridge)
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.js"]
    _stub_task_root(bridge, "/tree/demo-project")
    calls = []

    def sk_call_stub(tool, args, timeout=1000):
        assert tool == "autofix_code"
        return {"exit_code": 0, "output": "TIMING eslint --fix: 1 file(s) 0.10s\nSUMMARY"}

    bridge.module.sk_call = sk_call_stub

    def oh_post_stub(path, body):
        cmd = body["command"]
        calls.append(cmd)
        if "diff --numstat" in cmd:
            return {"stdout": "3\t1\tsrc/a.js\n"}
        if "commit -q" in cmd:
            assert "rig <rig@free-llm.local>" in cmd
            assert "lint: autofix eslint on 1 file(s)" in cmd
            return {"stdout": "abc1234"}
        if "--grep='^lint: autofix'" in cmd:
            return {"stdout": "RIG_RC:0\n"}                     # no earlier autofix commit on the branch (`autofix_repeats`)
        pytest.fail("unexpected command: %s" % cmd)

    bridge.module.oh_post = oh_post_stub
    line, committed = bridge.module.autofix_gate_run(cid)
    assert committed is True
    assert "закомітив" in line
    assert any("commit -q" in c for c in calls)


def test_autofix_is_a_noop_when_nothing_changed(bridge):
    cid = "gate-autofix-noop"
    row = _base_row()
    bridge.module.save_goal(cid, row)
    _no_head_lookup(bridge)
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.js"]
    _stub_task_root(bridge, "/tree/demo-project")
    bridge.module.sk_call = lambda tool, args, timeout=1000: {"exit_code": 0, "output": "SUMMARY"}
    bridge.module.oh_post = lambda path, body: {"stdout": ""}   # empty numstat: nothing touched
    line, committed = bridge.module.autofix_gate_run(cid)
    assert committed is False
    assert "нічого не змінив" in line


def test_autofix_reverts_past_the_line_cap_instead_of_committing(bridge):
    cid = "gate-autofix-cap"
    row = _base_row()
    bridge.module.save_goal(cid, row)
    _no_head_lookup(bridge)
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.js"]
    _stub_task_root(bridge, "/tree/demo-project")
    bridge.module.sk_call = lambda tool, args, timeout=1000: {
        "exit_code": 0, "output": "TIMING eslint --fix: 1 file(s) 0.10s\nSUMMARY"}
    calls = []

    def oh_post_stub(path, body):
        cmd = body["command"]
        calls.append(cmd)
        if "diff --numstat" in cmd:
            return {"stdout": "150\t150\tsrc/a.js\n"}          # 300 changed lines > the 200 cap
        if "checkout --" in cmd:
            return {"stdout": ""}
        pytest.fail("must not commit past the cap: %s" % cmd)

    bridge.module.oh_post = oh_post_stub
    line, committed = bridge.module.autofix_gate_run(cid)
    assert committed is False
    assert "відкотив" in line
    assert any("checkout --" in c for c in calls)


def test_autofix_skipped_when_the_project_configures_no_linter(bridge):
    """No config -> `lint_code`/`autofix_code` runs nothing and writes nothing - `sk-validate.py`'s own
    `SUMMARY`/`NOTE` lines carry no `TIMING ... --fix` at all, and the numstat diff is empty."""
    cid = "gate-autofix-unconfigured"
    row = _base_row()
    bridge.module.save_goal(cid, row)
    _no_head_lookup(bridge)
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.py"]
    _stub_task_root(bridge, "/tree/demo-project")
    bridge.module.sk_call = lambda tool, args, timeout=1000: {
        "exit_code": 0, "output": "NOTE ruff: не налаштовано (немає ruff.toml і немає [tool.ruff])\nSUMMARY"}
    bridge.module.oh_post = lambda path, body: {"stdout": ""}
    line, committed = bridge.module.autofix_gate_run(cid)
    assert committed is False
    assert "не налаштований" in line or "нічого не змінив" in line


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
