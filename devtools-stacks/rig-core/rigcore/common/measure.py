"""`rigcore.common.measure` - can a task's `check:` be measured at all, and what must it do on the base. No model.

rig-gate-2026-10-04-a-check-is-measurable-before-dispatch-and-fail-to-pass-after. A check nobody could ever run, or
one that is green before any work, proves nothing - and a room spent on it is a room lost (the merge blocker the
2026-10-04 review measured: unmeasurable checks). Three rules, all decided from the line, the project's kind and its
files, never from a project's name:

1. `unmeasurable(cmd, project, facts)` - THE one answer to "can this be measured": the line maps to ServerKit calls
   (`checkplan.plan_check`), the project's kind (`component`: a package with no compose stack, `application`) is given
   the sk-run verb each call becomes, and the runner it needs is in the checkout (`runner_facts`). The dispatch guard
   (rig-autodispatch, review-server), the scout's and the splitter's validation and the gate all ask it, so the four
   cannot disagree about the same line.
2. `base_class(cmd, files, exists)` - what the check must do on the base, from where its test file stands: `existing`
   (it must be red there: green proves nothing), `creates` (its own test, "file not found" is expected), `regression`
   (a bare suite or build, green on base by nature: marked so, exempt) or `unknown`.
3. the stage's NEW test must fail on the base code (fail-to-pass); that run needs a tree and is `rigcore.gate.base`.

Pure but for `runner_facts`, which reads a checkout's `package.json`, `composer.json` and `artisan`.
"""
import json
import os
import re

import rigcore.common.checkplan as _plan
import rigcore.common.taskfile as _taskfile
import rigcore.common.packspec as _packspec
import rigcore.common.projectkind as _projectkind

# serverkit-mcp/server.py: the sk-run verb each runner tool is sent as (tests/test_stage_check_gate.py pins it).
TOOL_VERB = {"run_unit_spec": "unit", "run_npm_script": "npm", "run_tests": "tests", "run_phpunit": "phpunit",
             "run_e2e": "e2e", "run_suite": "suite", "list_suites": "suites"}
# sk-run's own allow-list for a project kind with no compose stack (its `is_component` and standalone branches; pinned by the same test).
# A kind not named here is given every verb.
# `e2e` is for a component with its own Playwright config: sk-run runs its desktop projects only (`unmeasurable` below asks for the config).
# A standalone project (no stack, a declarative toolchain pack: kontrl-mobile) is run only through its packs' suites.
KIND_VERBS = {"component": ("npm", "install", "refresh-deps", "unit", "phpunit", "e2e", "init-demo", "tree-rm", "validate", "lint", "fix",
                            "suite", "suites"),
              "standalone": ("suite", "suites", "tree-rm")}

CLASS_EXISTING, CLASS_CREATES, CLASS_REGRESSION, CLASS_UNKNOWN = "existing", "creates", "regression", "unknown"
PW_CONFIG = re.compile(r"^playwright\.config\.[cm]?[jt]s$")
_PW_DEPTH = 3                          # a monorepo keeps the config in a package (`packages/element/playwright.config.ts`)


def kind_of(project):
    """`component` for a package (components/*, libs/*: no compose stack of its own), `standalone` for a top-level project the app host
    runs through its toolchain packs only, else `application` - the split sk-run's `apps` makes (`kind=`; read through
    `common.projectkind`, the one reader) and its verb allow-list is keyed by. Not known (the app host never said) is `application`."""
    return _projectkind.kind_of_project(project) or "application"


def _json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _has_pw_config(root):
    """True when the checkout holds a `playwright.config.*` at most `_PW_DEPTH` directories down (no `node_modules`, no dot directory)."""
    base = str(root).rstrip(os.sep).count(os.sep)
    for here, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d != "node_modules" and not d.startswith(".") and here.count(os.sep) - base < _PW_DEPTH]
        if any(PW_CONFIG.match(n) for n in names):
            return True
    return False


def runner_facts(root):
    """What runners a checkout has: `{scripts, package, vitest, playwright, artisan, phpunit}`, or None when `root` is
    not a directory here (nothing to read: the caller then asks nothing of the runner)."""
    if not root or not os.path.isdir(root):
        return None
    pkg = _json(os.path.join(root, "package.json"))
    have = lambda name: os.path.isfile(os.path.join(root, name))                   # noqa: E731
    text = json.dumps(pkg)
    composer = json.dumps(_json(os.path.join(root, "composer.json")))             # the scout reads both the same way
    try:
        packs = [name for name, _dir in _packspec.resolve_project(root)[0]]
    except ValueError:
        packs = []
    return {"package": have("package.json"), "pw_config": _has_pw_config(root), "scripts": set((pkg.get("scripts") or {}).keys()),
            "vitest": _packspec.test_runner(root) == "vitest",
            "playwright": "playwright" in text,
            "artisan": have("artisan"),
            "phpunit": "phpunit" in composer or have("phpunit.xml") or have("phpunit.xml.dist"),
            "packs": packs}


def _absent(step, facts):
    """What a step's runner lacks in the checkout, "" when it has it."""
    tool = step["tool"]
    if tool == "run_npm_script":
        if not facts["package"]:
            return "no package.json"
        if step["args"]["script"] not in facts["scripts"]:
            return "package.json has no `%s` script" % step["args"]["script"]
    elif tool == "run_unit_spec" and not (facts["package"] and facts["vitest"]):
        return "vitest is not a dependency of the project"
    elif tool == "run_e2e" and not facts["playwright"]:
        return "playwright is not a dependency of the project"
    elif tool == "run_tests" and not facts["artisan"]:
        return "no artisan file"
    elif tool == "run_phpunit" and not facts["phpunit"]:
        return "phpunit is not a dependency of the project"
    elif tool == "run_suite":
        pack, _colon, suite = step["args"]["suite"].rpartition(":")
        if pack and pack not in facts.get("packs", ()):
            return "the project does not resolve to the pack %s (its files or .freellm/toolchain)" % pack
        if not any(suite in _suites_of(name) for name in ([pack] if pack else facts.get("packs", ()))):
            return "no toolchain pack of the project has the suite %s (it resolves to: %s)" % (suite, ", ".join(facts.get("packs", ())) or "none")
    return ""


def _suites_of(name):
    pack = _packspec.pack_named(name)
    return set() if pack is None else set(pack["suite"]) | (set(pack["suites"]) if pack["runner"] else set())


# The runner tool each verb of a built-in pack's suite is (the verbs of packspec.BUILTIN_SUITES): a `run_suite` of node22 or php83 is measured
# as that call, because sk-run runs it as that verb (its `suite` rewrite).
_VERB_TOOL = {"npm": "run_npm_script", "e2e": "run_e2e", "tests": "run_tests", "phpunit": "run_phpunit"}


def as_runner_step(step, facts):
    """`step` as the runner call sk-run makes of it: a `run_suite` of a BUILT-IN pack's suite the project resolves to (`facts["packs"]`,
    a declarative pack of the same suite first, as sk-run picks) becomes `run_npm_script {script}` / `run_e2e {spec}` / `run_tests` /
    `run_phpunit {filter}`, so the kind's verbs and the runner facts are asked of what really runs. Any other step is returned as it is."""
    if step.get("tool") != "run_suite" or not facts:
        return step
    pack_name, _colon, suite = step["args"]["suite"].rpartition(":")
    names = [pack_name] if pack_name else list(facts.get("packs", ()))
    packs = [p for p in (_packspec.pack_named(n) for n in names) if p]
    if any(not p["runner"] and suite in p["suite"] for p in packs):
        return step
    pack = next((p for p in packs if p["runner"] and suite in p["suites"]), None)
    spec = _packspec.BUILTIN_SUITES.get((pack or {}).get("runner", ""), {}).get(suite, {})
    tool = _VERB_TOOL.get(spec.get("verb", ""))
    if not tool:
        return step
    arg = step["args"].get("arg", "")
    if tool == "run_npm_script":
        names = spec["arg"].split("|")
        args = {"script": arg if spec["arg"].startswith("@") else next((n for n in names if n in facts.get("scripts", ())), names[0])}
    else:
        args = {{"run_e2e": "spec", "run_tests": "filter", "run_phpunit": "filter"}[tool]: arg} if arg else {}
    return dict(step, tool=tool, args=args)


# The codes of `unmeasurable` that are the RIG's gap (it cannot run what the project needs), not the task's (no check, a bad
# line). A rig gap is told once to the rig topic and holds the task until the gap is closed; it is never "a person's split".
RIG_GAP_CODES = ("verb_refused",)


def is_rig_gap(code):
    """True when `code` (the first item `unmeasurable` returned) is a capability the rig lacks, not a fault of the task."""
    return code in RIG_GAP_CODES


def gap_of(cmd, project):
    """`{verb, kind, project}` of the first step of `cmd` that sk-run refuses for the project's kind, else None."""
    steps, _why = _plan.plan_check(cmd)
    kind = kind_of(project)
    allowed = KIND_VERBS.get(kind)
    for step in steps or ():
        verb = TOOL_VERB.get(step["tool"], step["tool"])
        if allowed and verb not in allowed:
            return {"verb": verb, "kind": kind, "project": project}
    return None


def npm_gap(cmd, project):
    """`{verb, kind, project, cmd}` when `cmd` is refused only for the runner's npm limit (`checkplan.npm_limit`: a script outside its
    allowlist, or arguments it does not pass on), naming the script in `verb`; else None. `cmd` is kept so `gap_open` can ask again."""
    limit = _plan.npm_limit(cmd)
    if not limit:
        return None
    return {"verb": "npm %s%s" % (limit[0], " with arguments" if limit[1] else ""), "kind": kind_of(project), "project": project,
            "cmd": " ".join(str(cmd).split())[:200]}


def gap_open(gap):
    """True while the gap still holds: the verb is still outside the kind's allow-list, or an npm gap's line is still refused for the
    runner's limit (asked again every pass, so a fixed rig clears it)."""
    if gap.get("cmd"):
        return _plan.npm_limit(gap["cmd"]) is not None
    allowed = KIND_VERBS.get(gap.get("kind"))
    return bool(allowed) and gap.get("verb") not in allowed


def gap_sentence(gap):
    """The one English sentence a rig gap is told and held with."""
    return "the rig cannot run %s for %s %s yet" % (gap["verb"], gap["kind"], gap["project"])


def unmeasurable(cmd, project, facts=None, expect=""):
    """None when `cmd` can be measured for `project`, else `(code, why)` - `why` English, for a model or a log.

    `no_runner`: the line maps to no ServerKit call. `verb_refused`: sk-run does not take that verb for the project's
    kind. `runner_absent`: the checkout lacks what the runner needs (`facts` = `runner_facts(root)`; None = unknown,
    not asked). `expect` = `runs` (stage 0 "make the check") builds the runner itself, so only the first two apply.
    """
    steps, why = _plan.plan_check(cmd)
    if not steps:
        return "no_runner", why
    kind = kind_of(project)
    allowed = KIND_VERBS.get(kind)
    steps = [as_runner_step(step, facts) for step in steps] if kind != "standalone" else steps
    for step in steps:
        verb = TOOL_VERB.get(step["tool"], step["tool"])
        if kind == "component" and step["tool"] == "run_e2e":
            # A component has Playwright desktop runs only: the mobile projects are never run, so a check that names one is no check here.
            if _plan.is_mobile_name(step["args"].get("spec", "")):
                return "no_runner", ("`%s` names a mobile spec: only the desktop projects of a component are run on this host"
                                     % step["text"][:60])
            if facts and expect != "runs" and not facts.get("pw_config"):
                return "runner_absent", "`%s` cannot run in %s: it has no Playwright config" % (step["text"][:60], project)
        if allowed and verb not in allowed:
            return "verb_refused", ("`%s` (%s) is sent to sk-run as `%s`, which it refuses for a %s (%s): a package "
                                    "without artisan, a compose stack or a browser"
                                    % (step["text"][:60], step["tool"], verb, kind, project))
    if facts and expect != "runs":
        for step in steps:
            lacks = _absent(step, facts)
            if lacks:
                return "runner_absent", "`%s` cannot run in %s: %s" % (step["text"][:60], project, lacks)
    return None


def unmeasurable_text(bad):
    """The one sentence an `unmeasurable` answer `(code, why)` is told with: the dispatcher's hold and the queue's door (`taskready` `check_unmeasurable`) say it alike."""
    return "its check cannot be measured (%s): %s" % (bad[0], bad[1])


def specs_of(cmd, files):
    """The test files `cmd` names, as paths. A vitest or playwright spec is its argument; a phpunit `--filter` is a
    class name, found among `files` by its file stem (a method-name filter finds none: those are not returned)."""
    steps, _why = _plan.plan_check(cmd)
    out = []
    for step in steps:
        args = step["args"]
        if step["tool"] in ("run_unit_spec", "run_e2e") and args.get("spec"):
            out.append(args["spec"])
        elif step["tool"] == "run_suite" and _names_a_file(args.get("arg", "")):
            out.append(args["arg"])                       # a pack suite's file argument (flutter344 unit: test/x_test.dart)
        elif args.get("filter"):
            out += [f for f in files if os.path.splitext(os.path.basename(f))[0] == args["filter"]]
    return list(dict.fromkeys(out))


def _names_a_file(arg):
    """True when a pack suite's argument is a test FILE (flutter344 unit: `test/x_test.dart`), not a package set (go127: `./...`, `./cmd/x`)."""
    leaf = os.path.basename(str(arg or ""))
    return "/" in str(arg or "") and "." in leaf.strip(".") and not str(arg).endswith("...")


def base_class(cmd, files, exists, generated_by=""):
    """What `cmd` must do on the base: `regression` when it names no test file (a bare suite or build: green on base
    by nature, so exempt from red-on-base), `creates` when a test file it names is not there yet (red is expected),
    `existing` when every one is (it must be red: green proves nothing), `unknown` when a filter names no file we can
    find. `exists(path)` answers for the base."""
    steps, _why = _plan.plan_check(cmd)
    if not steps:
        return CLASS_UNKNOWN
    named = specs_of(cmd, files)
    wants_file = any(s["tool"] in ("run_unit_spec", "run_e2e") or s["args"].get("filter") or (s["tool"] == "run_suite" and _names_a_file(s["args"].get("arg", "")))
                     for s in steps)
    if not wants_file:
        return CLASS_REGRESSION
    if any(not exists(p) for p in named):
        return CLASS_CREATES
    if named and str(generated_by or "").strip().lower() == _taskfile.IMPROVEMENT_BY:
        return CLASS_REGRESSION                 # an improvement task ("behaviour does not change") is checked by tests that already pass: its check guards, it proves nothing red
    return CLASS_EXISTING if named else CLASS_UNKNOWN


RED_BY_DESIGN = ("red", "runs", "measures")     # `check_expect:` values that say the check is red on the base, or makes its own measurement


def existing_on_base(cmd, files, exists, expect="", generated_by=""):
    """The test files `cmd` names that all exist on the base (`base_class` `existing`) while the task does not say its check is red there
    (`check_expect:` one of `RED_BY_DESIGN`): such a check is green on the base before any work, and the dispatcher's measurement holds the
    task (`onbase.dispatch_verdict`, `check_green_on_base`). [] otherwise. The static half of that rule, for the doors a task comes in by."""
    if str(expect or "").strip().lower() in RED_BY_DESIGN:
        return []
    return specs_of(cmd, files) if base_class(cmd, files, exists, generated_by) == CLASS_EXISTING else []


# sk-run's refusals that say only that the run had no tree to run in (`sk-run-e2e.sh` component_e2e, `sk-run` a retired room's key): the rig's own
# measuring asked wrongly, nothing was learned about the check (rig-dispatch-2026-11-09-the-readiness-e2e-check-runs-in-a-tree-and-a-refusal-is-retried)
TREE_REFUSALS = ("pass --in=", "room retired")


def tree_refusal(line):
    """True when a run's line is sk-run refusing it for want of a tree (`TREE_REFUSALS`): could not measure - asked again, never "proved nothing"."""
    said = str(line or "")
    return any(words in said for words in TREE_REFUSALS)


__all__ = ['TREE_REFUSALS', 'tree_refusal', 'RED_BY_DESIGN', 'existing_on_base', 'RIG_GAP_CODES', 'as_runner_step', 'gap_of', 'gap_open', 'gap_sentence', 'is_rig_gap', 'npm_gap', 'CLASS_CREATES', 'CLASS_EXISTING', 'CLASS_REGRESSION', 'CLASS_UNKNOWN', 'KIND_VERBS', 'TOOL_VERB',
           'base_class', 'kind_of', 'runner_facts', 'specs_of', 'unmeasurable', 'unmeasurable_text']
