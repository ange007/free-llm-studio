"""rig-prompts-2026-10-04-fix-texts-order-git-writes-the-hook-refuses.

The rig's own fix messages told a room to run `git rm` (hygiene), `git checkout <base> -- <file>` (pre-review)
and `git merge --squash` (conflict brief); `deny-git-writes` refuses all three and then said "stop there".
Measured on 91 rooms: 16 git-write attempts and 12 refusals right after a hygiene message. And four texts asked
for a root `PLAN*.md`, which hygiene then sent back as junk (12 messages).

Every command a model-facing fix text or hook refusal shows in backticks is run through the real hook's own
`decide()`; none may be refused. The same check over the pre-fix texts (origin/main 3da4c7b) finds the refused
ones, so the test is known to bite.
"""
import importlib.machinery
import importlib.util
import itertools
import os
import re
import sys

import conftest

import rigcore.common.prompts as prompts

HOOKS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace")
SKILL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "oh-skills", "01-workspace.md.tmpl")
PRE_FIX = "3da4c7b"
TREE = "/workspace/.worktrees/8d7a5ef7-d7cf-431d-a7a5-5ecb77d351b4/vicus"
_counter = itertools.count()
PLACEHOLDERS = (("<base>", "main"), ("<path>", "src/a.ts"), ("<file>", "src/a.ts"), ("<symbol>", "foo"),
                ("<task>", "t-1"), ("<dir>", "src"), ("FILE", "src/a.ts"), ("<база>", "main"),
                ("<файл>", "src/a.ts"))


def _hook():
    name = "deny_git_writes_fixtexts_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, os.path.join(HOOKS, "deny-git-writes.py"))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def refused_commands(text, hook=None):
    """The backticked spans of `text` that the git hook refuses, placeholders filled in first."""
    hook = hook or _hook()
    out = []
    for span in re.findall(r"`([^`\n]+)`", str(text or "")):
        cmd = span
        for a, b in PLACEHOLDERS:
            cmd = cmd.replace(a, b)
        event = {"tool_name": "execute_bash", "working_dir": TREE, "tool_input": {"command": cmd}}
        if hook.decide(event):
            out.append(span)
    return out


def _model_fix_texts(m):
    """Every model-facing fix text the rig builds, rendered with representative inputs."""
    findings = [{"project": "vicus", "path": "PLAN.md", "kind": "root_file", "what": "x"},
                {"project": "vicus", "path": "debug.log", "kind": "junk", "what": "x"},
                {"project": "vicus", "path": "big.zip", "kind": "binary", "what": "x"},
                {"project": "vicus", "path": "tests", "kind": "mass_delete", "what": "x"}]
    blockers = [{"kind": "test_deleted", "path": "tests/Feature/ATest.php", "what": "x"},
                {"kind": "test_emptied", "path": "tests/Feature/BTest.php", "what": "x"},
                {"kind": "dep_not_locked", "path": "composer.json", "package": "acme/x", "what": "x"}]
    return {
        "hygiene": m.hygiene_fix_note(findings, base_of=lambda project: "main"),
        "pre_review": m.pre_review_fix_note(blockers, "main"),
        "done_refused": m.done_refusal_text({"test_green": False, "test_line": "Tests: 3 failed"}),
        "round_reset": __import__("rigcore.gate.rounds", fromlist=["x"])._revert_message(
            2, 0, ["more failing tests: 3 against 0"], "a" * 40),
        "conflict_brief": m.CONFLICT_BRIEF,
        "build_fix": m.build_fix_note("error TS2304"),
        "minors": m.minors_fix_note(["rename x"], ["a removed early return"]),
        "review_fix": m.review_fix_note({"review_findings": [{"severity": "major", "where": "a.ts:3", "what": "x"}]}),
        "gave_up": m.GAVE_UP_EARLY_RULE,
        # rig-merge-2026-10-24: the reconcile round used to say "Merge the base into your branch"; the rig starts that merge, the room resolves markers
        "review_fix_conflict": m.review_fix_note({"review_findings": [{"severity": "major", "where": "a.ts:3", "what": "x"}]},
                                                 conflict="conflicts in: src/a.ts"),
        "red_gate_base": __import__("rigcore.review.redgate", fromlist=["x"]).red_gate_note(
            [("base", "the base abc does not merge into your branch, it conflicts in: src/a.ts", "src/a.ts")]),
    }


def test_no_model_facing_fix_text_shows_a_command_the_hook_refuses(bridge):
    hook = _hook()
    for name, text in _model_fix_texts(bridge.module).items():
        assert not refused_commands(text, hook), (name, refused_commands(text, hook))


def test_the_fix_texts_give_the_commands_that_work_instead(bridge):
    texts = _model_fix_texts(bridge.module)
    assert "`rm PLAN.md`" in texts["hygiene"] and prompts.PLAN_DIR + "/" in texts["hygiene"]
    assert "`git show main:tests/Feature/ATest.php > tests/Feature/ATest.php`" in texts["pre_review"]
    assert "install_deps(app, worktree)" in texts["pre_review"]
    assert "The rig already squash-merged branch" in texts["conflict_brief"]
    assert "git diff --name-only --diff-filter=U" in texts["conflict_brief"]
    for name in ("review_fix_conflict", "red_gate_base"):                  # the rig made the merge: the room is not told to
        assert "rig has started the merge" in texts[name] and "Merge the base into your branch" not in texts[name], name
        assert "Run no git merge or commit" in texts[name], name
    for name in ("hygiene", "pre_review"):
        assert "подай знову" not in texts[name] and "submit again" not in texts[name].lower()


def test_every_hook_refusal_text_shows_only_allowed_commands_and_does_not_say_stop():
    hook = _hook()
    for cmd in ("git commit -m x", "git rm PLAN.md"):
        reason = hook.reason_git(cmd)
        assert refused_commands(reason, hook) == [cmd], reason   # only the echo of what was refused
        assert "Keep working." in reason and "stop there" not in reason
        assert "git write refused by hook" in reason            # what the refusal counts still match
    for name in ("big-read-guard.py", "dedupe-reads.py"):
        text = io_read(os.path.join(HOOKS, name))
        assert "say so out loud" not in text and "`PLAN-*.md`" not in text, name


def test_the_skill_shows_only_allowed_commands():
    assert not refused_commands(io_read(SKILL))


def test_every_injected_hint_shows_only_allowed_commands(bridge):
    hook = _hook()
    for key in bridge.module.MODEL_KEYS:
        text = bridge.module.MSG_EN.get(key) or ""
        assert not refused_commands(text, hook), (key, refused_commands(text, hook))


def test_the_pre_fix_texts_were_refused_so_this_test_bites():
    """The same check over origin/main before this change finds the refused orders the review measured."""
    hygiene = conftest.git_show("%s:devtools-stacks/rig-core/rigcore/gate/hygiene.py" % PRE_FIX)
    rounds = conftest.git_show("%s:devtools-stacks/rig-core/rigcore/gate/rounds.py" % PRE_FIX)
    conflicts = conftest.git_show("%s:devtools-stacks/rig-core/rigcore/merge/conflicts.py" % PRE_FIX)
    hook = _hook()
    assert "git rm" in " ".join(refused_commands(hygiene, hook))
    assert any("git checkout" in c for c in refused_commands(rounds, hook))
    assert any("git merge --squash" in c for c in refused_commands(conflicts, hook))


# ------------------------------------------------------------------------------------------ one plan path

def test_hygiene_never_flags_a_plan_where_the_skill_says(bridge):
    """The plan path moved with `prompts.PLAN_DIR` (bookkeeping design 2026-10-23, C1): `docs/plans/` -> `docs/TASKS/plans/`.
    Both are the room's own plan: a branch that kept the old path is not punished for it (`prompts.is_plan_dir`)."""
    m = bridge.module
    plan = prompts.PLAN_DIR + "/PLAN-vicus-prod-47.md"
    assert m.is_plan_path(plan)
    assert m.is_plan_path("docs/plans/PLAN-vicus-prod-47.md")
    assert not m.is_plan_path("PLAN.md") and not m.is_plan_path("docs/PLAN.md")
    assert not m.is_plan_path("docs/TASKS/done/x.md")
    stdout = ("===STATUS===\nA\t%s\nA\tPLAN.md\n"
              "===NUMSTAT===\nTXT\t3\t0\t%s\nTXT\t3\t0\tPLAN.md\n"
              "===IGNORED===\n%s\n===END===\n" % (plan, plan, plan))
    bridge.router.routes["oh_post:/bash/execute_bash_command"] = lambda body: {"stdout": stdout}
    m.hygiene_task_names_file = lambda cid, name: False
    findings, err = m.hygiene_scan_project("cid", "vicus", "task/x")
    paths = [f["path"] for f in findings]
    assert "PLAN.md" in paths                                   # a root plan is still junk
    assert not any(m.is_plan_path(p) for p in paths)           # the plan the skill asks for never is


def test_every_text_that_asks_for_a_plan_names_the_one_plan_path(bridge):
    """Not a literal: the guard asks the code where the plan goes (`prompts.PLAN_DIR`) and holds every model-facing
    text to it. It was written for a text naming a root `PLAN*.md`; it kept its bite when the path moved."""
    want = prompts.PLAN_DIR
    texts = [io_read(SKILL), io_read(os.path.join(HOOKS, "dedupe-reads.py"))]
    texts += [bridge.module.MSG_EN[k] for k in bridge.module.MODEL_KEYS if k in bridge.module.MSG_EN]
    for text in texts:
        for found in re.findall(r"[\w./<>-]*PLAN[\w.<>*-]*\.md", text):
            assert found.startswith(want + "/PLAN-"), (found, want)


def io_read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()
