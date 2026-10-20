"""A scrub of the core-bound files may change comments and docstrings, and nothing else.

docs/research/2026-10-18-core-as-a-dependency-design.md W10-W12 remove the rig's task ids from the files listed in
`rig/core-bound.txt`. Those files run live (the proxy imports some of them), so the proof is mechanical:

  * a Python file (`*.py`, or a script whose first line names python): the `ast.dump` of the old and the new text
    is equal once every docstring is dropped. A comment never reaches the AST; a changed string literal does;
  * any other text (bash, a systemd unit, a registry file): the text is equal once full-line comments (a `#` line
    other than the shebang) and a trailing ` # comment` after balanced quotes are dropped. A `.json` file has no
    comments, so there the parsed data must be equal except for the text of string values that held a task id
    (`rig/core-greps` pattern `task-id`), which may only lose that id.

`python3 tests/test_core_scrub_is_comment_only.py [BASE]` compares every core-bound file with its text in git
revision BASE (default `installed`), or in a directory of the old files: `--old-dir DIR` (repo-relative paths
below DIR, for a checkout without git history). The pytest test does the first and is skipped without git.
"""
import ast
import io
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
BOUND = os.path.join(REPO_ROOT, "rig", "core-bound.txt")
GREPS = os.path.join(REPO_ROOT, "rig", "core-greps")
DEFAULT_BASE = "installed"


def _read_lines(path):
    with io.open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if line and not line.startswith("#"):
                yield line


def bound_files():
    return list(_read_lines(BOUND))


def task_id_regex():
    for line in _read_lines(GREPS):
        name, _, regex = line.partition(" ")
        if name == "task-id":
            return re.compile(regex.strip())
    raise AssertionError("rig/core-greps has no task-id pattern")


def is_python(rel, text):
    first = text.split("\n", 1)[0]
    return rel.endswith(".py") or (first.startswith("#!") and "python" in first)


def _strip_docstrings(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return tree


def python_dump(text):
    return ast.dump(_strip_docstrings(ast.parse(text)))


def _code_part(line):
    """The line without a trailing ` # comment` (only when the quotes before the `#` balance)."""
    pos = line.find(" #")
    while pos != -1:
        head = line[:pos]
        if head.count('"') % 2 == 0 and head.count("'") % 2 == 0 and head.strip():
            return head.rstrip()
        pos = line.find(" #", pos + 1)
    return line.rstrip()


def text_without_comments(text):
    out = []
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n")):
        if line.lstrip().startswith("#") and not (number == 0 and line.startswith("#!")):
            continue
        out.append(_code_part(line))
    return "\n".join(out)


def _json_same_but_ids(old, new, ids):
    """True when `new` is `old` with only the task ids gone from some string values."""
    if isinstance(old, dict) and isinstance(new, dict):
        return old.keys() == new.keys() and all(_json_same_but_ids(old[k], new[k], ids) for k in old)
    if isinstance(old, list) and isinstance(new, list):
        return len(old) == len(new) and all(_json_same_but_ids(a, b, ids) for a, b in zip(old, new))
    if isinstance(old, str) and isinstance(new, str):
        return old == new or (ids.search(old) is not None and ids.search(new) is None)
    return old == new


def comment_only_change(rel, old, new):
    """`None` when `new` differs from `old` in comments and docstrings only, else a reason."""
    if old == new:
        return None
    if rel.endswith(".json"):
        try:
            same = _json_same_but_ids(json.loads(old), json.loads(new), task_id_regex())
        except ValueError as exc:
            return "not valid json: %s" % exc
        return None if same else "json data changed beyond task ids in string values"
    if is_python(rel, old) or is_python(rel, new):
        try:
            same = python_dump(old) == python_dump(new)
        except SyntaxError as exc:
            return "does not parse: %s" % exc
        return None if same else "ast.dump differs with docstrings stripped"
    return None if text_without_comments(old) == text_without_comments(new) else "text differs beyond comment lines"


def _git(*args):
    return subprocess.run(("git",) + args, cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def old_text_from_git(base, rel):
    """The text of `rel` at git revision `base`, or None when it did not exist there."""
    proc = _git("show", "%s:%s" % (base, rel))
    return proc.stdout.decode("utf-8") if proc.returncode == 0 else None


def old_text_from_dir(directory, rel):
    path = os.path.join(directory, *rel.split("/"))
    if not os.path.isfile(path):
        return None
    with io.open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def new_text(rel):
    with io.open(os.path.join(REPO_ROOT, *rel.split("/")), encoding="utf-8", newline="") as fh:
        return fh.read()


def check_all(old_reader):
    """`(checked, changed, failures)`: failures is `[(rel, reason)]`; a file the old side lacks is not compared."""
    checked, changed, failures = 0, [], []
    for rel in bound_files():
        old = old_reader(rel)
        if old is None:
            continue
        checked += 1
        new = new_text(rel)
        if old == new:
            continue
        changed.append(rel)
        reason = comment_only_change(rel, old, new)
        if reason:
            failures.append((rel, reason))
    return checked, changed, failures


# --- the comparator itself (runs anywhere)

def test_a_docstring_and_comment_change_passes_and_a_code_change_fails():
    old = '"""one rig-x-1"""\ndef f():\n    """two rig-x-2"""\n    return 1  # why\n'
    assert comment_only_change("a.py", old, '"""one"""\ndef f():\n    """two"""\n    return 1\n') is None
    assert comment_only_change("a.py", old, old.replace("return 1", "return 2")) is not None
    assert comment_only_change("a.py", old, old.replace("# why", "# why!")) is None
    # a string that is not a docstring is code
    assert comment_only_change("a.py", "x = 'rig-x-1'\n", "x = ''\n") is not None


def test_a_comment_line_change_in_a_script_passes_and_a_command_change_fails():
    old = "#!/bin/sh\n# rig-host-1: why\nls /tmp  # rig-host-2\necho 'a # b'\n"
    assert comment_only_change("s", old, "#!/bin/sh\n# why\nls /tmp\necho 'a # b'\n") is None
    assert comment_only_change("s", old, "#!/bin/sh\n# rig-host-1: why\nls /var  # rig-host-2\necho 'a # b'\n") is not None
    assert comment_only_change("s", old, "#!/bin/sh\n# rig-host-1: why\nls /tmp  # rig-host-2\necho 'a'\n") is not None
    # the shebang is code
    assert comment_only_change("s", old, old.replace("#!/bin/sh", "#!/bin/bash")) is not None


def test_a_python_script_without_an_extension_is_compared_as_python():
    old = "#!/usr/bin/env python3\n\"\"\"rig-a-1\"\"\"\nprint(1)\n"
    assert comment_only_change("tool", old, old.replace("rig-a-1", "")) is None
    assert comment_only_change("tool", old, old.replace("print(1)", "print(2)")) is not None


def test_a_json_registry_may_only_lose_a_task_id_in_a_string():
    old = json.dumps({"a": ["x - rig-model-76", 1], "b": "keep"})
    assert comment_only_change("r.json", old, json.dumps({"a": ["x -", 1], "b": "keep"})) is None
    assert comment_only_change("r.json", old, json.dumps({"a": ["x -", 2], "b": "keep"})) is not None
    assert comment_only_change("r.json", old, json.dumps({"a": ["x -", 1], "b": "kept"})) is not None


# --- the real files, against the git base

def test_every_core_bound_file_changed_since_the_base_is_a_comment_only_change():
    import pytest
    base = os.environ.get("CORE_SCRUB_BASE", DEFAULT_BASE)
    if _git("rev-parse", "--verify", "--quiet", base + "^{commit}").returncode != 0:
        pytest.skip("no git revision %r here" % base)
    # Since the switch (design step 2) core/ changes only through a re-pin, and a re-pin carries reviewed behaviour
    # changes made in free-llm-core: the comment-only rule guards the scrub of the old copies, not a new pin.
    pin_then = _git("show", "%s:core.pin" % base).stdout.decode("utf-8", "replace")
    pin_now = open(os.path.join(REPO_ROOT, "core.pin"), encoding="utf-8").read() if os.path.exists(
        os.path.join(REPO_ROOT, "core.pin")) else ""
    if pin_then and pin_now and pin_then != pin_now:
        pytest.skip("core.pin moved since %s: a re-pin, reviewed in free-llm-core" % base)
    checked, changed, failures = check_all(lambda rel: old_text_from_git(base, rel))
    assert not failures, "files changed beyond comments and docstrings since %s:\n%s" % (
        base, "\n".join("  %s: %s" % row for row in failures))


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    if "--old-dir" in argv:
        directory = argv[argv.index("--old-dir") + 1]
        reader, label = (lambda rel: old_text_from_dir(directory, rel)), directory
    else:
        label = args[0] if args else DEFAULT_BASE
        reader = lambda rel: old_text_from_git(label, rel)
    checked, changed, failures = check_all(reader)
    for rel in changed:
        print("%s %s" % ("FAIL" if rel in dict(failures) else "ok  ", rel))
    for rel, reason in failures:
        print("  %s: %s" % (rel, reason))
    print("compared %d files against %s: %d changed, %d not comment-only" % (checked, label, len(changed), len(failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
