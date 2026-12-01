"""`rigcore.common.checkplan` - what a task file's `check:` line means, with no I/O at all.

A `check:` is one shell-looking command (`npx vitest run packages/core/src/__tests__/assets.test.ts && npm run
typecheck`, `php artisan test tests/Feature/Panel/TariffCheckoutContractTest.php`). Nothing here runs it. It
turns the line into the ServerKit calls that can measure it (`plan_check`); whether those calls can be measured for a
project is `rigcore.common.measure`. The gate (`rigcore.gate.check`) runs the calls; the splitter and the scout only
ask whether a model's line could ever be run. Both need the same answer, so it lives at the bottom.
"""
import contextlib
import contextvars
import os
import re
import shlex

import rigcore.common.packspec as _packspec
import rigcore.common.projectkind as _projectkind
import rigcore.common.taskfile as _taskfile

# The npm scripts a check may name (`packspec.NPM_CHECKS`: what sk-run's `npm` verb accepts, minus the ones that write). A script
# outside it would come back DENIED, so it is refused here with its own name instead of surfacing as a runner failure.
NPM_SCRIPTS = _packspec.NPM_CHECKS
_BAD_SYNTAX = re.compile(r"\|\||[|;<>`\n]|\$\(|\$\{")
_SPEC_OK = re.compile(r"^[A-Za-z0-9._/@-]+$")
MAX_STEPS = 6
# A Playwright project or spec that is made for a phone: the rig never runs those (an 8 MP fixture at 2.625 dpr has killed hosts). One word
# list for the check line, the measurability rule and sk-run's own project choice (the last is held equal by a test).
_MOBILE_WORDS = re.compile(r"mobile|phone|tablet", re.I)


# One front-matter field of a task's text, "" when absent: the task-file reader every module shares. A value is never
# evaluated: `check:` is read as text, run only after `plan_check`.
field = _taskfile.field

# A cold collection of reads serves every pack read from ONE snapshot of the installed packs. The caller that checks many
# tasks of one pass (`panel.proposed.read_all`, the Proposals list - the same "make it once and pass it" the tree list
# already gets, `taskready.project_tree`) opens `packs_snapshot()`; the manifests are then parsed once for the whole
# collection instead of once per check line. The snapshot is held in a `ContextVar` - reset when the block ends, one value
# per thread and one per collection - so two collections, or two threads, never share a copy and none goes stale; it is
# also lazy, made on the first read. Outside any collection a bare `packs is None` reads the live packs, exactly as before.
_COLLECTION_PACKS = contextvars.ContextVar("checkplan_collection_packs", default=None)


@contextlib.contextmanager
def packs_snapshot():
    """[blocks] Serve every pack read of this collection from one `packspec.installed()` copy - made lazily on the first read,
    dropped when the block ends. Read-only: the callers treat the packs as data."""
    box = [False, None]                                    # [made, {name: pack}]
    token = _COLLECTION_PACKS.set(box)
    try:
        yield
    finally:
        _COLLECTION_PACKS.reset(token)


def _collection_packs():
    """The frozen packs of the open collection (made once), or the live packs when no collection is open. The `made` flag is set
    only once the copy is held, so a read that fails leaves the box open to be made again rather than a made-but-empty one."""
    box = _COLLECTION_PACKS.get()
    if box is None:
        return _packspec.installed()
    if not box[0]:
        box[1] = _packspec.installed()
        box[0] = True
    return box[1]


def file_list(raw):
    """`files:` as a list - comma or space separated, the shape the split stage files already use."""
    return [p for p in re.split(r"[,\s]+", str(raw or "")) if p]


def _spec_ok(token):
    return bool(_SPEC_OK.match(token)) and ".." not in token and not token.startswith(("/", "-"))


def is_mobile_name(text):
    """True when a Playwright project name or spec path says it is for a phone or tablet (`mobile`, `phone`, `tablet`)."""
    return bool(_MOBILE_WORDS.search(str(text or "")))


def _php_steps(tokens, tool):
    steps, filters, paths = [], [], {}
    rest = list(tokens)
    while rest:
        item = rest.pop(0)
        if item.startswith("--filter="):
            filters.append(item.split("=", 1)[1])
        elif item == "--filter" and rest:
            filters.append(rest.pop(0))
        elif item.startswith("-"):
            return None, "unsupported flag %s" % item
        elif item.endswith(".php") or "/" in item:
            if not _spec_ok(item):
                return None, "unsafe path %s" % item[:60]
            filters.append(os.path.basename(item)[:-4] if item.endswith(".php") else os.path.basename(item))
            if item.endswith(".php"):
                paths[filters[-1]] = item                 # the check's own path: `measure.specs_of` finds the test from it, not only from `files:`
        else:
            filters.append(item)
    for flt in filters or [""]:
        if flt and not re.match(r"^[A-Za-z0-9_:.\\-]+$", flt):
            return None, "unsupported filter %s" % flt[:40]
        step = {"tool": tool, "args": {"filter": flt} if flt else {}, "php": True}
        if flt in paths:
            step["spec_path"] = paths[flt]                # never sent to sk-run: `args` is what it receives
        steps.append(step)
    return steps, ""


_APP = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*(?:/[A-Za-z0-9][A-Za-z0-9_.-]*)*$")      # a project is a path under the projects root: `components/pie-js`


def is_e2e_step(step):
    """True for a browser-suite step: `run_e2e`, or a pack's `e2e*` suite through `run_suite` (`proj-test <app> e2e-desktop`)."""
    return step["tool"] == "run_e2e" or (step["tool"] == "run_suite" and step["args"]["suite"].rpartition(":")[2].startswith("e2e"))


def suite_names(packs=None):
    """Every suite name a room can run through `run_suite`: the built-in runners' (packspec.BUILTIN_SUITES, without the slot-only ones:
    e2e-mobile) and every installed declarative pack's. `proj-test <project> <suite>` names one of them."""
    packs = _collection_packs() if packs is None else packs
    names = {s for table in _packspec.BUILTIN_SUITES.values() for s, spec in table.items() if spec["verb"]}
    return names | {s for p in packs.values() if not p.get("broken") and not p["runner"] for s in p["suite"]}


def _whole_suite_steps(tokens):
    """The whole-suite forms task files write in backticks: `[sk-run] e2e <app> [spec]`, `[sk-run] tests <app>` and
    `proj-test <project> <suite>` (a suite of the project's toolchain packs, `run_suite`: sk-run runs a built-in pack's as its own
    verb - `unit` is `npm test` - and a declarative pack's in its image). The runner adds the app itself (a task is measured in its own
    project), so the name given is only checked for shape. None when `tokens` is none of them."""
    if tokens[:1] == ["sk-run"]:
        tokens = tokens[1:]
    if len(tokens) == 3 and tokens[0] == "proj-test" and _APP.match(tokens[1]) and tokens[2] in suite_names():
        return [{"tool": "run_suite", "args": {"suite": tokens[2]}}]
    if tokens[:1] == ["tests"] and len(tokens) == 2 and _APP.match(tokens[1]):
        return [{"tool": "run_tests", "args": {}}]
    if tokens[:1] == ["e2e"] and 2 <= len(tokens) <= 3 and _APP.match(tokens[1]):
        if len(tokens) == 3 and not _spec_ok(tokens[2]):
            return None
        return [{"tool": "run_e2e", "args": {"spec": tokens[2]} if len(tokens) == 3 else {}}]
    return None


def pack_forms(packs=None):
    """[(form tokens, pack, suite, arg spec or None)] of the declarative toolchain packs' `check` forms (`flutter test` -> flutter344
    unit with its `spec` argument), longest form first. The pack manifests are the owner (rigcore.common.packspec)."""
    packs = _collection_packs() if packs is None else packs
    out = []
    for name, pack in sorted(packs.items()):
        if pack.get("broken") or pack["runner"]:
            continue
        for suite, spec in sorted(pack["suite"].items()):
            for form in spec["check"]:
                arg = spec["arg"] if form.get("arg") else None
                out.append((str(form.get("form", "")).split(), name, suite, arg))
    return sorted(out, key=lambda item: -len(item[0]))


_PYTEST_MODULE = (["python3", "-m", "pytest"], ["python", "-m", "pytest"])
_HARMLESS_PYTEST_FLAG = re.compile(r"^(?:-q+|-x|-v+|-s|--quiet|--verbose|--exitfirst|--tb=(?:auto|long|short|line|native|no))$")


def pytest_tokens(tokens):
    """A pytest line in the pack form's own words: `python3 -m pytest [flags] <spec>` is `pytest <spec>`, and the flags that change only how much is printed or
    whether the first failure stops (`-q`, `-x`, `-v`, `-s`, `--tb=short`...) are dropped - the pack's `unit` suite sets its own, and a flag that selects or
    changes what runs (`-k`, `-m`, `-p`, `--lf`...) is kept, so the line is refused as before. Any other line is returned as it came."""
    if tokens[:3] in _PYTEST_MODULE:
        tokens = ["pytest"] + list(tokens[3:])
    if tokens[:1] == ["pytest"]:
        return ["pytest"] + [token for token in tokens[1:] if not _HARMLESS_PYTEST_FLAG.match(token)]
    return tokens


def _pack_steps(tokens, packs=None):
    """A check written in a pack's own words (`flutter test test/a_test.dart`, `flutter analyze`) -> its `run_suite` step, or None
    when no pack's form starts the line; (None, why) when one does but its argument is not the suite's. `proj-test <p> <pack>:<suite>`
    names a pack's suite outright."""
    packs = _collection_packs() if packs is None else packs
    tokens = pytest_tokens(tokens)
    if len(tokens) == 3 and tokens[0] == "proj-test" and re.match(r"^[a-z][a-z0-9]{1,15}:[a-z0-9-]+$", tokens[2]) and _APP.match(tokens[1]):
        pack, suite = tokens[2].split(":")
        have = {} if pack not in packs or packs[pack].get("broken") else packs[pack]
        runner = _packspec.BUILTIN_SUITES.get(have.get("runner", ""), {})
        if suite in have.get("suite", {}) or (suite in have.get("suites", ()) and runner.get(suite, {}).get("verb")):
            return [{"tool": "run_suite", "args": {"suite": tokens[2]}}], ""
        return None, "no pack suite %s" % tokens[2]
    for form, pack, suite, arg in pack_forms(packs):
        if tokens[:len(form)] != form:
            continue
        rest = tokens[len(form):]
        if not rest:
            return [{"tool": "run_suite", "args": {"suite": "%s:%s" % (pack, suite)}}], ""
        if not arg or len(rest) != 1 or not re.fullmatch(arg["pattern"], rest[0]) or ".." in rest[0].split("/"):   # `./...` (go: every package) is no step up
            return None, "`%s` takes %s" % (" ".join(form), "no argument" if not arg else "one %s matching %s" % (arg["name"], arg["pattern"]))
        return [{"tool": "run_suite", "args": {"suite": "%s:%s" % (pack, suite), "arg": rest[0]}}], ""
    return None


def npm_call(tokens):
    """`(script, args)` of an `npm test` / `npm run <script> [args]` line, None for any other npm command."""
    if tokens[1] in ("test", "t"):
        return "test", tokens[2:]
    if tokens[1] in ("run", "run-script") and len(tokens) >= 3:
        return tokens[2], tokens[3:]
    return None


def npm_limit(cmd):
    """`(script, args)` when the first step of `cmd` that cannot be planned is an `npm` one refused only for the runner's own limit (a script
    outside NPM_SCRIPTS, or arguments it does not pass on), else None: that line is the rig's gap, not a fault of the plan."""
    cmd = " ".join(str(cmd or "").split())
    if not cmd or _BAD_SYNTAX.search(cmd):
        return None
    for seg in re.split(r"\s*&&\s*", cmd):
        if _segment_steps(seg)[0] is not None:
            continue
        try:
            tokens = shlex.split(seg)
        except ValueError:
            return None
        call = npm_call(tokens) if tokens[:1] == ["npm"] and len(tokens) >= 2 else None
        args = [t for t in call[1] if t != "--silent"] if call else []
        return (call[0], args) if call and (args or call[0] not in NPM_SCRIPTS) else None
    return None


_PLAIN_RUNNER = re.compile(r"^(?:(vitest)(?: run)?|(playwright) test)$")


def direct_check(cmd, scripts):
    """`cmd` with every `npm run <script> -- <spec>` step written as the runner's direct form (`npx vitest run <spec>`,
    `npx playwright test <spec>`) when `scripts` (a package.json's `scripts`) says <script> is a plain `vitest` / `playwright test` command
    and the direct form can be planned; every other step is kept. Nothing is run: this only rewrites the line."""
    out, segs = [], re.split(r"\s*&&\s*", " ".join(str(cmd or "").split()))
    for seg in segs:
        try:
            tokens = shlex.split(seg)
        except ValueError:
            tokens = []
        call = npm_call(tokens) if tokens[:1] == ["npm"] and len(tokens) >= 2 else None
        args = [t for t in call[1] if t != "--silent"] if call else []
        if args[:1] == ["--"]:
            args = args[1:]
        plain = _PLAIN_RUNNER.match(" ".join(str(scripts.get(call[0]) or "").split())) if call else None
        direct = ("npx vitest run " if plain and plain.group(1) else "npx playwright test ") + " ".join(shlex.quote(a) for a in args) if plain and args else ""
        out.append(direct if direct and plan_check(direct)[0] else seg)
    return " && ".join(out) if out != segs else cmd


def _segment_steps(seg):
    try:
        tokens = shlex.split(seg)
    except ValueError as exc:
        return None, "cannot read `%s` (%s)" % (seg[:60], exc)
    if not tokens:
        return None, "an empty step"
    head = tokens[0]
    suite = _whole_suite_steps(tokens)
    if suite:
        return suite, ""
    packed = _pack_steps(tokens)
    if packed is not None:
        return packed
    if tokens[:3] == ["php", "artisan", "test"]:
        return _php_steps(tokens[3:], "run_tests")
    if head in ("vendor/bin/phpunit", "./vendor/bin/phpunit"):
        return _php_steps(tokens[1:], "run_phpunit")
    if head == "npm" and len(tokens) >= 2:
        call = npm_call(tokens)
        if call is None:
            return None, "no runner for `%s`" % seg[:60]
        script, tail = call
        if [t for t in tail if t != "--silent"]:
            return None, "npm arguments are not passed on (`%s`) - name a spec with `npx vitest run <file>`" % seg[:60]
        if script not in NPM_SCRIPTS:
            return None, "npm script `%s` is not one the runner allows (%s)" % (script, ", ".join(NPM_SCRIPTS[:6]))
        return [{"tool": "run_npm_script", "args": {"script": script}}], ""
    rest = None
    if tokens[:3] == ["npx", "vitest", "run"]:
        rest = tokens[3:]
    elif tokens[:2] == ["vitest", "run"]:
        rest = tokens[2:]
    if rest is not None:
        if not rest:
            return None, "`vitest run` with no spec - name the file, or use `npm test`"
        steps = []
        for spec in rest:
            if not _spec_ok(spec):
                return None, "unsupported vitest argument %s" % spec[:60]
            steps.append({"tool": "run_unit_spec", "args": {"spec": spec}})
        return steps, ""
    if tokens[:3] == ["npx", "playwright", "test"]:
        rest = []
        flags = iter(tokens[3:])
        for token in flags:
            if token.startswith("--project"):
                name = token.split("=", 1)[1] if "=" in token else next(flags, "")
                if is_mobile_name(name):
                    return None, "playwright: the mobile project is not run on this host (%s)" % name[:40]
            else:
                rest.append(token)             # the desktop projects are the only ones sk-run runs: naming one narrows nothing
        if len(rest) != 1 or not _spec_ok(rest[0]):
            return None, "playwright: name exactly one spec file"
        return [{"tool": "run_e2e", "args": {"spec": rest[0]}}], ""
    return None, "no runner for `%s`" % seg[:60]


def plan_check(cmd):
    """(steps, why): the ServerKit calls that measure `cmd`, in order, or ([], the reason it cannot be run).

    A step is `{"tool": ..., "args": {...}}` (`app`, `worktree` and `timeout` are added by the runner). `&&` is
    the only operator; anything else a shell would act on is refused, because nothing here is run by a shell.
    """
    cmd = " ".join(str(cmd or "").split())
    if not cmd:
        return [], "no command"
    if _BAD_SYNTAX.search(cmd):
        return [], "only `&&` between steps is understood (no pipes, `;`, redirects or substitutions)"
    steps = []
    for seg in [s for s in re.split(r"\s*&&\s*", cmd)]:
        got, why = _segment_steps(seg)
        if got is None:
            return [], why
        for step in got:
            step = dict(step)
            step["text"] = seg
            steps.append(step)
    if len(steps) > MAX_STEPS:
        return [], "more than %d runner calls (%d)" % (MAX_STEPS, len(steps))
    return steps, ""


def is_library(project):
    return _projectkind.in_library_tree(project)


def is_library_room(project, tools=""):
    """True for a room that gets the `lib` worker profile (`dispatch.profile_for`): its main project is a library and its task file does not
    ask for another worker profile. The one rule for the task block and the reviewer's brief."""
    return is_library(project) and (str(tools or "").strip() or "lib") == "lib"
