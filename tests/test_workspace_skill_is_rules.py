"""rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays: the always-on workspace skill is short,
numbered rules, carries none of the errors the 2026-10-03 review found, and agrees with the hooks that
enforce it. Replaces test_workspace_skill_sizing_rule.py, whose sizing section became rules 28-29.

Everything is read from the real files: the template oh-workspace-skill renders, the hooks under
devtools-stacks/canvas-workspace, the serverkit MCP server and rigcore's outcome tool.
"""
import ast
import io
import os
import re

import conftest

ROOT = conftest.REPO_ROOT
TEMPLATE = os.path.join(ROOT, "devtools-stacks", "oh-skills", "01-workspace.md.tmpl")
HOOKS = os.path.join(ROOT, "devtools-stacks", "canvas-workspace")
SERVERKIT = os.path.join(ROOT, "devtools-stacks", "serverkit-mcp", "server.py")
OUTCOME = os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore", "outcome.py")


def _read(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _text():
    return _read(TEMPLATE)


def _rules():
    return re.findall(r"^(\d+)\. (.+)$", _text(), re.M)


def test_the_skill_is_at_most_a_thousand_words():
    assert len(_text().split()) <= 1000


def test_the_rules_are_numbered_without_gaps():
    numbers = [int(n) for n, _ in _rules()]
    assert numbers == list(range(1, len(numbers) + 1))
    assert len(numbers) >= 30


def test_no_dated_incident_stories():
    text = _text()
    assert not re.search(r"\b20\d\d-\d\d-\d\d\b", text)
    assert not re.search(r"\bOn \d\d-\d\d\b|\b0[89]-\d\d\b|\b1[0-2]-\d\d\b", text)
    for story in ("Measured", "measured here", "One overnight", "A real case", "once cost", "pie-js-12"):
        assert story not in text, story


def test_none_of_the_five_errors_the_review_found():
    text = _text()
    assert "not installed" not in text                     # rg is mounted (agent-canvas/compose.yaml)
    assert "serverkit_run_tests" not in text and "serverkit_run_php" not in text
    assert "(person)" not in text and "Deferred:" not in text      # one plan-mark scheme
    assert "stop and ask" not in text and "ask which" not in text and "If you cannot move on without it, ask" not in text
    assert "Commits are forbidden" not in text
    assert "rg" in text and "Do not stop to ask" in text


def test_the_four_plan_marks_and_nothing_else():
    text = _text()
    for mark in ("`- [ ]`", "`- [x]`", "`- [-]`", "`- [@]`"):
        assert mark in text


def test_big_read_threshold_and_outline_path_match_the_hook():
    guard = _read(os.path.join(HOOKS, "big-read-guard.py"))
    limit = re.search(r'BIG_READ_MAX_LINES", "(\d+)"', guard).group(1)
    assert "A file over %s lines" % limit in _text()
    assert os.path.isfile(os.path.join(HOOKS, "outline.py"))
    dispatch = _read(os.path.join(HOOKS, "hooks-dispatch.py"))
    hook_dir = re.search(r'HOOK_DIR\s*=\s*.*?"(/home/openhands/[^"]+)"', dispatch).group(1)
    assert "python3 %s/outline.py <file>" % hook_dir.rstrip("/") in _text()


def test_generated_files_match_deny_generated_reads():
    names = conftest.load_symbols_from_script(os.path.join(HOOKS, "deny-generated-reads.py"),
                                              ["BUILTIN_NAMES", "BUILTIN_DIRS"])
    text = _text()
    for name in names["BUILTIN_NAMES"]:
        assert "`%s`" % name in text, name
    for directory in names["BUILTIN_DIRS"]:
        assert "`%s/`" % directory in text, directory


def test_second_identical_read_matches_dedupe_reads():
    names = conftest.load_symbols_from_script(os.path.join(HOOKS, "dedupe-reads.py"),
                                              ["VERIFIED_READS_BEFORE_REFUSING"])
    assert names["VERIFIED_READS_BEFORE_REFUSING"] == 1
    assert "second identical read is refused" in _text()


def test_every_git_verb_the_skill_forbids_is_refused_by_the_hook():
    hook = _read(os.path.join(HOOKS, "deny-git-writes.py"))
    always = conftest.load_symbols_from_script(os.path.join(HOOKS, "deny-git-writes.py"), ["ALWAYS"])["ALWAYS"]
    rule = [r for _, r in _rules() if r.startswith("Never write to git")][0]
    verbs = re.findall(r"`([a-z-]+)`", rule.split("The rig commits")[0])
    assert {"add", "commit", "push", "reset", "stash", "checkout"} <= set(verbs)
    for verb in verbs:
        assert verb in always or verb in hook, verb
    assert "The rig commits your files when the room ends" in hook   # the refusal agrees with the rule
    assert "The rig commits your work when the room ends" in rule
    assert "Keep working." in hook and "stop there" not in hook


def test_serverkit_tools_are_named_with_their_real_fields():
    tree = ast.parse(_read(SERVERKIT))
    real = {node.name: [a.arg for a in node.args.args] for node in tree.body if isinstance(node, ast.FunctionDef)}
    text = _text()
    for name, args in re.findall(r"`([a-z_]+)\(([a-z_, ]*)\)`", text):
        assert name in real, name
        assert [a.strip() for a in args.split(",") if a.strip()] == real[name], name


def test_npm_scripts_match_the_tool_docstring_and_checkplan():
    """rig-prompts-2026-10-04-done-when-names-a-check-the-room-cannot-run: the scripts a task's `check:` may name
    (`checkplan.NPM_SCRIPTS`, `typecheck` included) are the ones the tool's own description lists. The skill no
    longer repeats the list: the tool schema every room already carries says it."""
    tree = ast.parse(_read(SERVERKIT))
    doc = [ast.get_docstring(n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_npm_script"][0]
    allowed = [s.strip() for s in re.search(r"Allowed scripts: ([^.]+)\.", doc).group(1).split(",")]
    checkplan = conftest.load_symbols_from_script(
        os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore", "common", "checkplan.py"), ["NPM_SCRIPTS"])
    assert allowed == list(checkplan["NPM_SCRIPTS"])
    assert "typecheck" in allowed
    assert "vue3:readiness" not in _text(), "a tool's own description is not copied into the always-on skill"


def test_outcome_states_match_the_outcome_tool():
    states = conftest.load_symbols_from_script(OUTCOME, ["OUTCOME_STATES"])["OUTCOME_STATES"]
    rule = [r for _, r in _rules() if "submit_task_outcome_v2" in r and "state" in r][0]
    assert all("`%s`" % state in rule for state in states)


def test_the_room_no_longer_splits_its_own_task():
    """rig-prompts-2026-10-04-the-worker-texts-keep-five-loose-rules: `split.py` sizes and splits a task before
    dispatch, and a stage file a room wrote was a new task file the autodispatch picked up."""
    text = _text()
    assert "<task-id>-s1.md" not in text and "do stage 1 only" not in text and "stage files" not in text
    assert "depends_on:" not in text


def test_moved_sections_are_gone_from_the_always_on_skill():
    text = _text()
    for gone in ("outbox", "Telegram", "compose.demo.yaml", "https://", "scheduler"):
        assert gone not in text, gone
    demo = _read(os.path.join(ROOT, "devtools-stacks", "openhands-canvas", "skills", "ws-demo", "SKILL.md"))
    assert "compose.demo.yaml" in demo and "triggers:" in demo
