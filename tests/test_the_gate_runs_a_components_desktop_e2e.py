"""The merge gate runs a component's desktop e2e (task `pie-js-e2e-gate-before-merge`, 2026-10-23).

A component's gate was its `npm test` and nothing else: pie-js's element has 444 Playwright tests and almost no unit coverage, and every agent
stage of October merged on jsdom only (three "repair the merge" commits followed). `rigcore.gate.e2e` is the one owner of what the gate asks of
`sk-run e2e <component> [spec,spec...] --in=<tree>` and how it reads the answer; `gate.tests._component_gate_run` runs it as one more part.
Tier 1: serverkit and the canvas's bash are stubbed at the module boundary, sk-run's argument check is run as bash on its own text.
"""
import importlib
import json
import re
import subprocess

import conftest
import skrun_src

PIE_SCRIPTS = {"test": "vitest run", "test:e2e": "npm run build && node packages/element/e2e/prepare.mjs && playwright test --config packages/element/playwright.config.ts"}
PACKAGE = json.dumps({"scripts": PIE_SCRIPTS})
UNIT_OK = {"exit_code": 0, "output": " Test Files  97 passed (97)\n      Tests  1078 passed | 1 skipped (1079)\n"}
UNIT_RED = {"exit_code": 1, "output": " FAIL  packages/core/src/a.test.ts > a\n Test Files  1 failed | 96 passed (97)\n      Tests  1 failed | 1077 passed (1078)\n"}
E2E_OK = {"exit_code": 0, "output": "e2e pie-js in /x\n  37 skipped\n  464 passed (7.5m)\n"}


def _failing(*names):
    lines = ["  %d) [desktop] › %s" % (i + 1, n) for i, n in enumerate(names)]
    listed = ["    [desktop] › %s" % n for n in names]
    return "\n".join(lines + ["", "  %d failed" % len(names)] + listed + ["  37 skipped", "  464 passed (7.5m)", ""])


BAR = "packages/element/e2e/bar-budget.spec.ts:318:3 › what each button says and shows › the colour popover rings the colour"
PLUGIN = "packages/element/e2e/plugin.spec.ts:392:3 › a third-party plugin › the operation can be removed"
FRESH = "packages/element/e2e/crop.spec.ts:40:3 › crop › a new break"


def _e2e():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module("rigcore.gate.e2e")


class Canvas:
    """The canvas's bash: manifests for the runner probe, a branch's files for `git show <branch>:<path>`."""

    def __init__(self, files=None, manifests=None):
        self.files, self.manifests, self.commands = files or {}, manifests, []

    def __call__(self, path, body):
        cmd = body["command"]
        self.commands.append(cmd)
        for name, text in self.files.items():
            if name in cmd:
                return {"stdout": "%s\n\n@@@END\n" % text}
        if "e2e-smoke" in cmd or "e2e-known-red" in cmd:
            return {"stdout": "\n\n@@@END\n"}
        if self.manifests is not None:
            return {"stdout": "@@@package.json\n%s\n@@@END\n" % self.manifests}
        return {"stdout": "no marker"}


class Sk:
    def __init__(self, **answers):
        self.answers, self.calls = answers, []

    def __call__(self, tool, args, timeout=1000):
        self.calls.append((tool, dict(args)))
        return self.answers[tool]

    @property
    def tools(self):
        return [t for t, _ in self.calls]


# ----------------------------------------------------------------------------------------------------- what a branch earns

def test_the_specs_a_diff_touches_are_the_e2e_spec_files_only():
    m = _e2e()
    changed = ["packages/element/e2e/crop.spec.ts", "packages/element/src/pie-editor.ts", "packages/element/e2e/helpers.ts",
               "packages/element/e2e/__tests__/pie-js-29-the-font-choice-test.spec.ts", "docs/TASKS/x.md",
               "packages/element/e2e/crop.spec.ts", "e2e/login.test.js", "packages/element/e2e/sub/deep.spec.ts", "../outside/e2e/x.spec.ts"]
    assert m.e2e_spec_paths(changed) == ["packages/element/e2e/crop.spec.ts", "e2e/login.test.js", "packages/element/e2e/sub/deep.spec.ts"]
    assert m.e2e_spec_paths(["e2e/has space.spec.ts", "-e2e/x.spec.ts"]) == []
    assert m.list_file_lines("# the smoke set\n\n packages/element/e2e/a.spec.ts \nb.spec.ts # not a comment mark\n") == [
        "packages/element/e2e/a.spec.ts", "b.spec.ts # not a comment mark"]


def test_a_branch_earns_its_touched_specs_plus_the_smoke_set_and_nothing_for_documentation(monkeypatch):
    m = _e2e()
    monkeypatch.setattr(m._canvas, "oh_post", Canvas({"e2e-smoke": "# smoke\npackages/element/e2e/a.spec.ts\npackages/element/e2e/b.spec.ts\n../x\n"}))
    runners = {"npm": True, "php": False, "e2e": True}
    code = ["packages/element/src/x.ts", "packages/element/e2e/b.spec.ts", "packages/element/e2e/c.spec.ts"]
    got = m.earned_specs("components/pie-js", "task/x", code, runners)
    assert got == {"specs": ["packages/element/e2e/b.spec.ts", "packages/element/e2e/c.spec.ts", "packages/element/e2e/a.spec.ts"], "touched": 2, "smoke": 2}
    assert m.earned_specs("components/pie-js", "task/x", ["docs/a.md", "README.md"], runners) is None, "a diff of documentation earns no run"
    assert m.earned_specs("components/pie-js", "task/x", [], runners) is None
    assert m.earned_specs("components/pie-js", "task/x", code, {"npm": True, "php": False, "e2e": False}) is None, "a project with no test:e2e has no browser gate"
    assert m.earned_specs("components/pie-js", "task/x", code, None) is None, "unreadable manifests are no suite"


def test_a_project_with_no_smoke_set_or_too_many_specs_runs_its_whole_desktop_suite(monkeypatch):
    m = _e2e()
    monkeypatch.setattr(m._canvas, "oh_post", Canvas())
    runners = {"npm": True, "php": False, "e2e": True}
    assert m.earned_specs("components/x", "t", ["src/a.ts"], runners) == {"specs": [], "touched": 0, "smoke": 0}
    many = ["e2e/s%02d.spec.ts" % i for i in range(m.MAX_SPECS + 1)]
    assert m.earned_specs("components/x", "t", many, runners)["specs"] == [], "more than one call takes: the whole suite, not a silent subset"
    assert len(m.earned_specs("components/x", "t", many[:m.MAX_SPECS], runners)["specs"]) == m.MAX_SPECS


def test_the_branch_files_are_read_with_git_show_on_the_branch(monkeypatch):
    m = _e2e()
    canvas = Canvas({".freellm/e2e-known-red": "a.spec.ts\nb.spec.ts > title\n"})
    monkeypatch.setattr(m._canvas, "oh_post", canvas)
    assert m.declared_known_red("components/pie-js", "task/x") == {"a.spec.ts", "b.spec.ts > title"}
    assert "show task/x:.freellm/e2e-known-red" in canvas.commands[0]
    monkeypatch.setattr(m._canvas, "oh_post", lambda path, body: {"stdout": "fatal: not a git repository"})
    assert m.read_branch_file("components/pie-js", "task/x", m.SMOKE_FILE) is None, "no answer is not an empty file"
    assert m.declared_smoke("components/pie-js", "task/x") == []


# ----------------------------------------------------------------------------------------------------- what a run says

def test_the_failing_tests_of_a_playwright_report_are_read_without_their_line_numbers():
    m = _e2e()
    ids = m.playwright_failures(_failing(BAR, PLUGIN))
    assert sorted(ids) == ["packages/element/e2e/bar-budget.spec.ts > what each button says and shows › the colour popover rings the colour",
                           "packages/element/e2e/plugin.spec.ts > a third-party plugin › the operation can be removed"]
    assert all(count == 2 for count in ids.values()), "the detail block and the summary list print each one"
    assert m.playwright_failures("  3 failed\n  10 passed (1m)\n") is None, "a report that names no test cannot be forgiven"
    short = "  1) [desktop] › a.spec.ts:1:1 › one\n  2 failed\n  5 passed (1m)\n"
    assert m.playwright_failures(short) is None, "fewer names than the runner's own failed count"
    assert m.is_known_red("a.spec.ts > one", {"a.spec.ts"}) and m.is_known_red("a.spec.ts > one", {"a.spec.ts > one"})
    assert not m.is_known_red("b.spec.ts > one", {"a.spec.ts"})


def _plan(specs=("packages/element/e2e/a.spec.ts",)):
    return {"specs": list(specs), "touched": 1, "smoke": 0}


def test_a_green_run_is_green_and_the_call_names_the_specs_the_tree_and_the_cap(monkeypatch):
    m = _e2e()
    sk = Sk(run_e2e=E2E_OK)
    monkeypatch.setattr(m._landing._serverkit, "sk_call", sk)
    ok, line, excerpt = m.run_planned("components/pie-js", "6fa7fc88", _plan(["packages/element/e2e/a.spec.ts", "packages/element/e2e/b.spec.ts"]))
    assert ok is True and "464 passed" in line and excerpt == ""
    assert sk.calls == [("run_e2e", {"app": "pie-js", "spec": "packages/element/e2e/a.spec.ts,packages/element/e2e/b.spec.ts",
                                     "worktree": "6fa7fc88", "timeout": m.STEP_TIMEOUT_S})]
    assert m.run_planned("components/pie-js", "", _plan())[0] is None, "no tree of its own: the canonical directory would measure another branch"
    sk = Sk(run_e2e=E2E_OK)
    monkeypatch.setattr(m._landing._serverkit, "sk_call", sk)
    m.run_planned("components/pie-js", "k", {"specs": [], "touched": 0, "smoke": 0})
    assert sk.calls[0][1]["spec"] == "", "the whole suite is no spec argument"


def test_a_red_run_is_red_by_its_new_failures_and_forgiven_only_where_the_project_says_the_base_fails(monkeypatch):
    m = _e2e()
    monkeypatch.setattr(m._landing._serverkit, "sk_call", Sk(run_e2e={"exit_code": 1, "output": _failing(BAR, PLUGIN, FRESH)}))
    known = {"packages/element/e2e/bar-budget.spec.ts", "packages/element/e2e/plugin.spec.ts"}
    ok, line, excerpt = m.run_planned("components/pie-js", "k", _plan(), known)
    assert ok is False and "crop.spec.ts" in line and "crop.spec.ts" in excerpt and "bar-budget" not in excerpt
    monkeypatch.setattr(m._landing._serverkit, "sk_call", Sk(run_e2e={"exit_code": 1, "output": _failing(BAR, PLUGIN)}))
    ok, line, _e = m.run_planned("components/pie-js", "k", _plan(), known)
    assert ok is True and ".freellm/e2e-known-red" in line and "2" in line
    ok, _line, _e = m.run_planned("components/pie-js", "k", _plan(), set())
    assert ok is False, "with no known-red list every failure is new"
    monkeypatch.setattr(m._landing._serverkit, "sk_call", Sk(run_e2e={"exit_code": 1, "output": "  4 failed\n  20 passed (1m)\n"}))
    ok, line, _e = m.run_planned("components/pie-js", "k", _plan(), {"a"})
    assert ok is False, "an unreadable report is red, never forgiven"


def test_a_run_that_reported_no_test_or_never_answered_is_not_measured(monkeypatch):
    m = _e2e()
    for answer in ({"exit_code": 1, "output": "Error: browserType.launch: Executable doesn't exist\n"},
                   {"exit_code": 0, "output": "No tests found\n"},
                   {"exit_code": None, "output": ""},
                   {"output": "DENIED: bad spec path"},
                   {"error": "timed out after 960s", "output": ""}):
        monkeypatch.setattr(m._landing._serverkit, "sk_call", Sk(run_e2e=answer))
        assert m.run_planned("components/pie-js", "k", _plan())[0] is None, answer
    monkeypatch.setattr(m._landing._serverkit, "sk_call", lambda *a, **k: None)
    assert m.run_planned("components/pie-js", "k", _plan())[0] is None


# ----------------------------------------------------------------------------------------------- in the component's gate run

def _gate(bridge, monkeypatch, sk, files=None, changed=("packages/element/src/x.ts",), scripts=PACKAGE):
    m = bridge.module
    m.oh_post = Canvas(files, scripts)
    m.sk_call = sk
    m.package_roots = lambda p: []
    m.changed_file_paths = lambda p, b: list(changed)
    m.changed_code_file_paths = lambda p, b: list(changed)
    return m


def test_the_unit_and_the_browser_run_are_one_verdict_with_one_line(bridge, monkeypatch):
    sk = Sk(run_npm_script=UNIT_OK, run_e2e=E2E_OK)
    m = _gate(bridge, monkeypatch, sk, {".freellm/e2e-smoke": "packages/element/e2e/a.spec.ts\n"})
    report = {}
    ok, line, excerpt, scope = m.component_gate_run("components/pie-js", "6fa7fc88", branch="task/x", report=report)
    assert ok is True and scope == "повний" and excerpt == ""
    assert sk.tools == ["run_npm_script", "run_e2e"], "the unit suite first, then the browser"
    assert line.startswith("npm:") and "| e2e:" in line and "464 passed" in line, line
    assert sk.calls[1][1]["spec"] == "packages/element/e2e/a.spec.ts" and sk.calls[1][1]["worktree"] == "6fa7fc88"
    assert "said" in report, "a green browser run leaves the unit output for the base comparison"


def test_a_red_browser_run_makes_the_gate_red_and_takes_the_unit_output_away_from_the_base_comparison(bridge, monkeypatch):
    red = {"exit_code": 1, "output": _failing(FRESH)}
    sk = Sk(run_npm_script=UNIT_OK, run_e2e=red)
    m = _gate(bridge, monkeypatch, sk)
    report = {}
    ok, line, excerpt, _s = m.component_gate_run("components/pie-js", "k", branch="task/x", report=report)
    assert ok is False and "crop.spec.ts" in line + excerpt
    assert "said" not in report, "the base comparison forgives by the unit output; it must not forgive the browser's red"
    unmeasured = Sk(run_npm_script=UNIT_OK, run_e2e={"exit_code": None, "output": ""})
    m = _gate(bridge, monkeypatch, unmeasured)
    assert m.component_gate_run("components/pie-js", "k", branch="task/x")[0] is None, "an e2e run that did not finish is not green"


def test_a_red_unit_run_is_not_followed_by_a_browser_run_and_documentation_earns_none(bridge, monkeypatch):
    sk = Sk(run_npm_script=UNIT_RED, run_e2e=E2E_OK)
    m = _gate(bridge, monkeypatch, sk)
    assert m.component_gate_run("components/pie-js", "k", branch="task/x")[0] is False
    assert sk.tools == ["run_npm_script"], "a red head is run again on the next one: no ten minutes of browser for it"
    sk = Sk(run_npm_script=UNIT_OK, run_e2e=E2E_OK)
    m = _gate(bridge, monkeypatch, sk, changed=("docs/TASKS/x.md",))
    ok, line, _e, _s = m.component_gate_run("components/pie-js", "k", branch="task/x")
    assert ok is True and sk.tools == ["run_npm_script"] and "e2e" not in line


def test_a_project_without_a_test_e2e_script_is_gated_as_before(bridge, monkeypatch):
    sk = Sk(run_npm_script=UNIT_OK)
    m = _gate(bridge, monkeypatch, sk, scripts=json.dumps({"scripts": {"test": "vitest run"}}))
    ok, line, _e, _s = m.component_gate_run("components/other", "k", branch="task/x")
    assert ok is True and sk.tools == ["run_npm_script"] and "e2e" not in line


def test_the_manifest_probe_tells_a_browser_suite_from_none(bridge):
    m = bridge.module
    m.oh_post = lambda path, body: {"stdout": "@@@package.json\n%s\n@@@END\n" % PACKAGE}
    assert m.project_runners("components/pie-js", "task/x") == {"npm": True, "php": False, "e2e": True, "typecheck": False, "build": False}
    m.oh_post = lambda path, body: {"stdout": "@@@package.json\n%s\n@@@END\n" % json.dumps({"scripts": {"test": "x"}})}
    assert m.project_runners("components/x", "task/x")["e2e"] is False


# ----------------------------------------------------------------------------------------------- sk-run's side of the call

def _check_arg():
    """The argument check of `component_e2e` as bash, run on a candidate: the same text sk-run runs."""
    body = skrun_src.lib("e2e")
    start = body.index("component_e2e() {")
    seg = body[start:body.index("  e2e_cfg=", start)]
    case = re.search(r'(  case "\$arg" in\n.*?\n  esac\n)', seg, re.S).group(1)
    limit = re.search(r"(  \[ \"\$\(printf '%s' \"\$arg\" \| tr ',' '\\n' \| grep -c \.\)\" -le \"\$E2E_MAX_SPECS\" \] \|\| deny [^\n]*\n)", seg).group(1)
    return 'deny() { echo "DENIED: $*"; exit 2; }\nE2E_MAX_SPECS=%s\narg="$1"; arg2=""\n%s%s' \
           'e2e_specs="$(printf \'%%s\' "$arg" | tr \',\' \' \')"\necho "SPECS: $e2e_specs"\n' % (
               re.search(r"^E2E_MAX_SPECS=(\d+)", body, re.M).group(1), case, limit)


def _run_check(arg):
    done = subprocess.run(["bash", "-c", _check_arg(), "bash", arg], capture_output=True, text=True, timeout=30)
    return done.stdout.strip()


def test_sk_run_takes_one_spec_or_a_comma_separated_list_and_nothing_that_could_be_a_flag():
    assert _run_check("") == "SPECS:"
    assert _run_check("packages/element/e2e/a.spec.ts") == "SPECS: packages/element/e2e/a.spec.ts"
    assert _run_check("a/e2e/x.spec.ts,b/e2e/y.spec.ts") == "SPECS: a/e2e/x.spec.ts b/e2e/y.spec.ts"
    for bad in ("../x.spec.ts", "/etc/passwd", "-g=foo", "a.spec.ts,-g", "a.spec.ts,,b.spec.ts", ",a.spec.ts", "a.spec.ts,", "a.spec.ts,/b",
                "a.spec.ts;rm -rf x", "a b.spec.ts", "a.spec.ts,$(x)", "a'.spec.ts"):
        assert _run_check(bad).startswith("DENIED:"), bad
    many = ",".join("e2e/s%d.spec.ts" % i for i in range(31))
    assert "at most 30" in _run_check(many) and _run_check(",".join("e2e/s%d.spec.ts" % i for i in range(30))).startswith("SPECS:")
    body = skrun_src.lib("e2e")
    assert '${e2e_specs:-}' in body and '${arg:-}' not in body[body.index("component_e2e() {"):body.index("verb_e2e() {")]
