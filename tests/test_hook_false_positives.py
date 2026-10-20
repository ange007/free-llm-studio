"""docs/TASKS/rig-hooks-2026-10-13-hook-false-positives-refuse-8-percent-of-actions: obs-cap-guard and the recursive-grep
rule of deny-generated-reads refused 454 of 5,816 room actions (7.8 %), most of them for commands that run no runner
or walk no vendored tree.

`fixtures/hook_refusals_2026_10_13.json` is the live sample: the unique terminal commands those two guards refused,
read from the canvas conversations' own HookExecutionEvent files on CT 109 (`blocked: true`, the reason text names the
guard), anonymised (room ids -> zeros; commands with secret-looking words, non-ASCII text or over 450 characters left
out). `expect` is the label written next to each command by an independent, regex-based labeller - not by the hook:
  * obs-cap-guard: "deny" iff a pipeline segment starts with a real runner (vitest, jest, phpunit, pytest, sk-run, npm
    test ...), after `cd x &&`, `npx`, a bin directory, env assignments.
  * deny-generated-reads: "deny" iff a recursive grep names no --include/--exclude-dir and targets `.` or a project
    root directory. Neither the sandbox nor the fixture has the live trees, so the test materialises one: every project
    root (PROJECT_ROOTS) gets `vendor/` and `node_modules/`, every other path is a plain directory or file.
VARIANTS below add the true positives the live sample lacks and the near misses around them.
"""
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import posixpath
import re
import shlex
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK_DIR = os.path.join(ROOT, "devtools-stacks", "canvas-workspace")
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "hook_refusals_2026_10_13.json")
PROJECT_ROOTS = {"kontrl", "vicus", "php-foundation", "pie-js", "@foundation", "proj"}
_counter = itertools.count()

LIVE = json.load(open(FIXTURE, encoding="utf-8"))

# (hook, command, expect). Never seen refused live, or seen only as the false positive's neighbour.
VARIANTS = [(h, c, e) for h, rows in (
    ("obs-cap-guard", [(c, "deny") for c in [
        "vitest", "vitest run --coverage", "timeout 600 npx vitest run src/a.spec.ts", "./node_modules/.bin/vitest run",
        "../node_modules/.bin/vitest run --root .", "pnpm exec vitest run", "yarn test", "pnpm test",
        "npm run test:unit", "npm run test", "FOO=1 npm run test:e2e -- --reporter=dot", "cd pie-js && npx jest packages/core",
        "jest --ci", "phpunit --filter Foo", "vendor/bin/phpunit tests/Feature", "php vendor/bin/phpunit",
        "pytest -x tests/", "python3 -m pytest tests/ -q", "mocha test/", "go test ./...", "cargo test",
        "composer test", "composer install --no-dev", "sk-run tests vicus", "cd x && sk-run unit",
        "echo start && npx vitest run", "npx vitest run | cat", "sudo npm test", "time vitest run",
        "npx --yes vitest run a.spec.ts", "cd base-state; ../node_modules/.bin/vitest run"]] + [(c, "allow") for c in [
        "cat vitest.config.ts", "ls -F vitest.config.ts", "cp a/vitest.config.ts /tmp/x", "npm list vitest",
        "git diff -- vitest.config.ts", "ls phpunit.xml", "cat phpunit.xml.dist", "which sk-run",
        "echo run sk-run later", "npm run build", "npm run lint", "node -e \"require('vitest')\"",
        "npx tsc --noEmit vitest.config.ts", "rm vitest.config.ts", "sed -i s/a/b/ vitest.config.ts",
        "git log -- jest.config.js", "mkdir pytest-cache", "cat pytest.ini", "python3 -c 'import pytest'",
        "composer show", "npm run testimonials", "go build ./...", "cargo build", "find . -name 'vitest*'",
        "npm install vitest", "npm ci"]]),                      # install/ci: deny-npm-install's verbs, not this guard's
    ("deny-generated-reads", [(c, "deny") for c in [
        "grep -rn Foo .", "grep -R foo", "grep -rn foo .", "grep -rni foo ./", "grep -r foo /workspace/vicus",
        "grep -rn Foo /workspace/kontrl 2>/dev/null", "grep -rl bar . | head", "cd x && grep -rn foo .",
        "grep --recursive foo .", "grep -rn --exclude='*.min.js' foo .", "grep -rnE 'a|b' .", "grep -rn -A2 foo .",
        "egrep -r foo .", "grep -rn foo /workspace/php-foundation", "grep -rn x /workspace/pie-js"]] + [(c, "allow") for c in [
        "grep -rn Foo src/", "grep -rn Foo app/ tests/", "grep -rn Foo . --include='*.php'",
        "grep -rn Foo --include=*.ts .", "grep -rn Foo --exclude-dir=vendor .", "grep -rn Foo vite.config.ts",
        "grep -rn Foo /workspace/kontrl/vite.config.ts", "grep -rn Foo scripts/ 2>/dev/null",
        "grep -rn Foo /workspace/vicus/app", "grep -rn Foo resources/js/*.vue", "grep -rn Foo $dir",
        "grep -n Foo vite.config.ts", "grep -rn Foo packages/core/src | head", "grep -n Foo .",
        "grep -rn Foo nonexistent-dir/"]]),
) for c, e in rows]
CASES = [(r["hook"], r["cmd"], r["expect"]) for r in LIVE] + VARIANTS


def _load(name):
    path = os.path.join(HOOK_DIR, name)
    mod_name = "fp_%s_%d" % (re.sub(r"\W", "_", name), next(_counter))
    loader = importlib.machinery.SourceFileLoader(mod_name, path)
    spec = importlib.util.spec_from_loader(mod_name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _run(mod, event):
    saved_in, saved_out = sys.stdin, sys.stdout
    sys.stdin = io.StringIO(json.dumps(event))
    captured = io.StringIO()
    sys.stdout = captured
    try:
        code = mod.main()
    finally:
        sys.stdin, sys.stdout = saved_in, saved_out
    return code


@pytest.fixture(autouse=True)
def _posix_paths(monkeypatch):
    monkeypatch.setattr(os.path, "normpath", posixpath.normpath)


def _materialise(root, cwd, command):
    """The command with /workspace etc. moved under `root`, and every path it names created there."""
    mapped = command
    for src, dst in (("/opt/data/cloud/mega/Domains", "domains"), ("/projects", "projects"), ("/workspace", "workspace")):
        mapped = re.sub(r"(?<![\w.])%s(?=/|\s|$|[\"'])" % re.escape(src), "%s/%s" % (root, dst), mapped)
    try:
        tokens = shlex.split(mapped)
    except ValueError:
        tokens = []
    for token in tokens:
        if not re.match(r"^[\w@./+-]+$", token) or token in (".", ".."):
            continue
        if token.startswith("/"):
            if not token.startswith(root):
                continue
            path = token
        elif "/" in token:
            path = posixpath.join(cwd, token)
        else:
            continue
        if re.search(r"\.\w+$", posixpath.basename(path.rstrip("/"))):
            os.makedirs(posixpath.dirname(path), exist_ok=True)
            open(path, "a").close()
        else:
            os.makedirs(path, exist_ok=True)
            if posixpath.basename(path.rstrip("/")) in PROJECT_ROOTS:
                for held in ("vendor", "node_modules"):
                    os.makedirs(posixpath.join(path, held), exist_ok=True)
    return mapped


def _decide(hook, command, tmp_path):
    root = str(tmp_path).replace("\\", "/")
    cwd = root + "/workspace/proj"
    for held in ("vendor", "node_modules"):
        os.makedirs("%s/%s" % (cwd, held), exist_ok=True)
    mapped = _materialise(root, cwd, command)
    mod = _load(hook + ".py")
    if hook == "obs-cap-guard":
        mod.STATE_DIR = root + "/hooks-state"
        mod.SETTINGS_FILE = root + "/settings.json"
    event = {"tool_name": "terminal", "session_id": "room0001", "working_dir": cwd,
             "tool_input": {"command": mapped}}
    return "deny" if _run(mod, event) == 2 else "allow"


@pytest.mark.parametrize("hook,command,expect", CASES,
                         ids=["%s-%d" % (c[0][:3], i) for i, c in enumerate(CASES)])
def test_each_refused_command_is_judged_by_what_it_runs_not_what_it_names(hook, command, expect, tmp_path):
    assert _decide(hook, command, tmp_path) == expect, command


def test_the_fixture_is_the_size_and_shape_the_task_asked_for():
    live = [r for r in LIVE]
    assert len(live) >= 100
    assert sum(1 for r in live if r["expect"] == "allow") >= 90          # the false positives
    assert sum(1 for r in CASES if r[2] == "deny") >= 50                  # the true positives that stay refused
    assert not any(re.search(r"key|token|secret|passw", r["cmd"], re.I) for r in live)
    assert not any(re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", r["cmd"])
                   and "00000000-0000-0000-0000-000000000000" not in r["cmd"] for r in live)
