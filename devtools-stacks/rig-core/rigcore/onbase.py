"""`rigcore.onbase` - a task's check, asked of the BASE code before a room is spent on it. Host-safe, no model.

rig-gate-2026-10-04-a-check-is-measurable-before-dispatch-and-fail-to-pass-after. `dispatch_verdict` is the one answer
the dispatch guard (rig-autodispatch, review-server) gives for a task that declares `check:`:

1. `measure.unmeasurable` - can the line be measured at all (kind, sk-run verb, runner present)? No: the task is held
   before a room opens, with the reason.
2. `measure.base_class` - does it name a test file that already exists on the base? Then it must be RED there
   (`red_on_base`, one ServerKit run in the canonical checkout, which is the dispatch base): green proves nothing, so
   the task is held. A check that creates its own test passes; a bare suite or build is `regression` (green on base by
   nature): marked so the panel says it, and run ONCE on the base (`suite_on_base`): red there, before any work, is held
   (`check_base_unrunnable`) - no room can be measured against a base that does not run.

A run that cannot be made (ServerKit does not answer) holds nothing: it is the rig's own fault, and the answer is
cached only for the base commit and the line it was asked for (`cache`, a dict the caller keeps).
`run_steps` is also the gate's way to run a plan on a tree (`rigcore.gate.base`).

After the work, the gate asks the base too: `failures_on_base` (the tests failing on the base, once per base head) and
`red_only_where_base_is_red`, the one decision whether a red branch run has any failure the base does not.
"""
import hashlib
import os
import shutil
import subprocess
import time

import rigcore.common.endfacts as _endfacts
import rigcore.common.waits as _waits
import rigcore.common.checkplan as _plan
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.projectkind as _projectkind
import rigcore.common.measure as _measure
import rigcore.common.measurement as _measurement
import rigcore.common.measurejob as _job
import rigcore.actions.result as _result
from rigcore import serverkit as _serverkit

RED, GREEN, UNMEASURED, UNREACHABLE = _result.RED, _result.GREEN, _result.UNMEASURED, _result.UNREACHABLE
TREE_GIT_S = 600                   # a scratch tree is a checkout over NFS: 34 s idle, over 60 s under load (2026-11-11, pie-js 1282 files)
RED_JOB = "red"                    # a measure job's `kind`: the readiness run of a check that needs a tree (`run_job`)
STALE = "stale"                    # a job ran on a checkout whose head was no longer the base it was asked about: its answer is about another head
STEP_TIMEOUT_S = 1500
RETRY_S = _waits.MEASURE_AGAIN_S                      # a base run that did not give a verdict is asked again after this long
SUITE_TIMEOUT_S = 300              # a base SUITE run stays under rig-autodispatch.service TimeoutStartSec=420 (a 1500 s run timed it out 5 times in a day)
WHOLE_E2E_TIMEOUT_S = 1500         # a whole e2e suite takes 10-16 min: a measurement of one is given the step timeout, not the suite one
_SUITE_LEFT = [None]               # suite runs this process may still make; None = no limit (the dispatcher sets 1 a tick: `limit_suite_runs`)
BASE_KEEP = 40                     # (project, base head) answers `failures_on_base` keeps in its store


def app_of(project):
    """The name sk-run knows a project by: a package's own directory (`components/pie-js` -> `pie-js`), else the name."""
    return str(project).rstrip("/").split("/")[-1] if _plan.is_library(project) else project


def run_steps(steps, app, worktree="", timeout=STEP_TIMEOUT_S):
    """(state, line, said) for a plan's steps run in order, stopping at the first non-zero exit. `state`: `green`,
    `red` (a step ran and failed), `unmeasured` (refused, errored or returned no exit code) or `unreachable` (no
    answer from serverkit at all - infrastructure, not a verdict)."""
    said = ""
    for step in steps:
        args = dict(step["args"], app=app, timeout=timeout)
        if worktree:
            args["worktree"] = worktree
        got = _result.interpret(_serverkit.sk_call(step["tool"], args, timeout=timeout + 100), step["text"], step["tool"])
        if got["state"] == UNMEASURED and _measure.tree_refusal(got["line"]):
            got["state"] = UNREACHABLE                        # refused for want of a tree: the rig asked wrongly, nothing was measured - asked again
        if got["state"] == UNREACHABLE:
            return UNREACHABLE, got["line"], said
        said = got["said"]
        if got["state"] != GREEN:
            return got["state"], got["line"], said
    return GREEN, "", said


def needs_tree(project, steps):
    """True when a plan cannot run in the canonical checkout: a component's e2e step builds and writes bundles into the tree it runs in, and sk-run
    refuses it there (`sk-run-e2e.sh` component_e2e). Such a plan runs in a scratch tree of the base (`run_in_scratch_tree`)."""
    return _measure.kind_of(project) == "component" and any(_plan.is_e2e_step(s) for s in steps or [])


def _projects_root(project, root):
    root, project = str(root or "").rstrip("/"), str(project or "").strip("/")
    return root[:-len(project)].rstrip("/") if project and root.endswith("/" + project) else ""


def run_in_scratch_tree(project, root, steps, timeout=STEP_TIMEOUT_S):
    """(state, line, said) of `steps` run in a scratch tree of the checkout `root` at its head - made under the trees root sk-run reads
    (`<projects root>/.worktrees/<key>/<leaf>`), its dependencies installed, and always removed afterwards (git's registration, then sk-run's
    `tree-rm`): the readiness run of a component's e2e check, the pattern of `gate.base.fail_to_pass`. A tree that cannot be made is `unreachable`."""
    base, top, app = checkout_head(root), _projects_root(project, root), app_of(project)
    if not base or not top:
        return UNREACHABLE, "no scratch tree: the checkout %s has no head or is not under a projects root" % root, ""
    key = "onbase-%s-%s" % (app[:24], base[:10])
    tree = os.path.join(top, ".worktrees", key, str(project).rstrip("/").split("/")[-1])
    try:
        _git_out(root, "worktree", "remove", "--force", "--force", tree, timeout=TREE_GIT_S)     # twice: a tree a killed add left locked goes too
        shutil.rmtree(os.path.dirname(tree), ignore_errors=True)
        os.makedirs(os.path.dirname(tree), exist_ok=True)
        if _git_out(root, "worktree", "add", "--detach", tree, base, timeout=TREE_GIT_S) is None:
            return UNREACHABLE, "no scratch tree: git worktree add %s failed" % tree, ""
        installed = _serverkit.sk_call("install_deps", {"app": app, "worktree": key, "timeout": STEP_TIMEOUT_S}, timeout=STEP_TIMEOUT_S + 100)
        if not isinstance(installed, dict) or installed.get("exit_code") != 0:
            return UNREACHABLE, "the scratch tree's dependencies were not installed", ""
        return run_steps(steps, app, key, timeout=timeout)
    finally:
        _git_out(root, "worktree", "remove", "--force", "--force", tree, timeout=TREE_GIT_S)     # twice: a tree a killed add left locked goes too
        _serverkit.sk_call("remove_room_tree", {"app": app, "worktree": key}, timeout=300)
        shutil.rmtree(os.path.dirname(tree), ignore_errors=True)
        _git_out(root, "worktree", "prune", timeout=TREE_GIT_S)


def red_on_base(project, cmd, root=""):
    """(state, line) of `cmd` on the dispatch base: `red` (failed AND reported a test: what a check of an existing
    test must do), `green` (it proves nothing), `unmeasured` (ran but proved nothing) or `unreachable` (no answer, or refused
    for want of a tree). A plan that needs a tree (`needs_tree`) runs in a scratch tree of `root` (`run_in_scratch_tree`); with no `root` it is
    `unreachable`, never a run sk-run refuses."""
    steps, why = _plan.plan_check(cmd)
    if not steps:
        return UNMEASURED, why
    if needs_tree(project, steps):
        if not root:
            return UNREACHABLE, "a component's e2e check runs in a tree and no checkout was named"
        state, line, said = run_in_scratch_tree(project, root, steps)
    else:
        state, line, said = run_steps(steps, app_of(project))
    if state == GREEN:
        counts = _result.shape(said)["counts"]
        if counts.get("skipped") and not counts.get("passed"):
            return UNMEASURED, _i18n.t("onbase.all_skipped", line=line)      # every test skipped (`markTestSkipped`): exit 0, nothing measured
        return GREEN, _i18n.t("onbase.green_on_base")
    if state == RED and not _result.shape(said)["counts"]["reported"]:
        return UNMEASURED, _i18n.t("onbase.no_test_report", line=line)
    return state, line


def limit_suite_runs(count):
    """Allow this process `count` more base-suite runs (None: no limit). The dispatcher is one process a tick and asks for one: a
    second full suite in the same tick would not fit its unit timeout."""
    _SUITE_LEFT[0] = count


def suite_on_base(project, cmd):
    """(state, line) of a bare suite or build on the dispatch base: `green`, `red` (its line names how many test files failed to
    load or run), `unmeasured` or `unreachable`. Unlike `red_on_base` a red run is a verdict here, not the expected answer."""
    steps, why = _plan.plan_check(cmd)
    if not steps:
        return UNMEASURED, why
    state, line, said = run_steps(steps, app_of(project), timeout=SUITE_TIMEOUT_S)
    if state == RED:
        count = _result.shape(said)["counts"]["files_failed"]
        line = "%s%s" % (line, " · %d test file%s failed to load or run" % (count, "" if count == 1 else "s") if count else "")
    return state, line


PHP = "php"                       # `runner` of a library whose suite is phpunit (a composer package), not `npm test`


def _suite_steps(project, package="", runner=""):
    """The suite the gate itself runs for `project` (`rigcore.gate.tests.gate_run`): a package's own `npm test` (or, for a
    library with `runner` php, its `vendor/bin/phpunit`), an application's `run_tests`. `package`: one package of a workspace
    library, run by itself."""
    if _projectkind.is_standalone(project):
        # a standalone project's tests are its toolchain pack's `unit` suite (sk-run picks the pack that has one); its other gate suites
        # (analyze) are compared by their own runs, not on the base
        return [{"tool": "run_suite", "args": {"suite": "unit"}, "text": "suite unit"}]
    if _plan.is_library(project) and runner == PHP:
        return [{"tool": "run_phpunit", "args": {}, "text": "phpunit"}]
    if _plan.is_library(project):
        args = {"script": "test", "package": package} if package else {"script": "test"}
        return [{"tool": "run_npm_script", "args": args, "text": "npm test" + (" (%s)" % package if package else "")}]
    return [{"tool": "run_tests", "args": {}, "text": "run_tests"}]


def failures_on_base(project, base_head, store, run=True, package="", fresh=False, runner=""):
    """The tests failing on the dispatch base of `project` at commit `base_head`: `{"state", "ids", "line", "at",
    "head"}` - `state` as `run_steps` says it, `ids` `{identity: count}` (`actions.result.failing_ids`; `{}` for a
    green base, None when a red report cannot be read). One full suite in the canonical checkout, measured once per
    (project, base head) and kept in `store` (a JSON file written only through `filestore`); a run that gave no
    verdict is asked again after RETRY_S. None when it has not been measured and may not be now (`run` False, no
    head, or this process's base-suite budget spent: `limit_suite_runs`).

    A base whose suite dies while LOADING (a parse or fatal error: a non-zero exit and not one test reported) carries `broken`,
    `file:line message` (`result.load_failure`, else the run's own line): that is the base's fault, never a room's. `runner` php
    measures a library by its phpunit instead of `npm test` (its answers are kept under their own key).

    `package` keys the answer by one package of a workspace library (`project/package|head`) and runs that package alone.
    `fresh` measures again whatever is cached, once: the new answer carries `remeasured`, and a cached one that has it is
    never asked again (a cached green base can be stale - measured at a head whose red test was merged on purpose)."""
    key = "%s%s%s|%s" % (project, "/" + package if package else "", "#" + runner if runner else "", base_head)
    seen = (_fs.read_json(store, default={}, want=dict) or {}).get(key) or None
    if fresh and seen and seen.get("remeasured"):
        fresh = False
    if seen and not fresh and (seen.get("state") in (GREEN, RED) or time.time() - float(seen.get("at") or 0) <= RETRY_S):
        return seen
    if not run or not base_head or (_SUITE_LEFT[0] is not None and _SUITE_LEFT[0] <= 0):
        return seen
    if _SUITE_LEFT[0] is not None:
        _SUITE_LEFT[0] -= 1
    state, line, said = run_steps(_suite_steps(project, package, runner), app_of(project))
    ids = {} if state == GREEN else (_result.failing_ids(said) if state == RED else None)
    broken = _broken_of(state, line, said)
    if state == RED and ids is None:
        state, line = UNMEASURED, "%s - the report does not name every failing test" % line
    before, seen = seen, {"state": state, "ids": ids, "line": line[:200], "at": time.time(), "head": str(base_head)[:40]}
    if broken:
        seen["broken"] = broken[:240]
    if fresh:
        seen["remeasured"] = True
        if before and before.get("state") != state:
            seen["was"] = before.get("state")

    def put(data):
        data[key] = seen
        for old in sorted(data, key=lambda k: float((data[k] or {}).get("at") or 0))[:-BASE_KEEP]:
            data.pop(old, None)
    _fs.update_json(store, put, default={})
    return seen


def _broken_of(state, line, said):
    """`file:line message` when a run's `state`/`said` is a suite that did not LOAD (a non-zero exit with not one test reported: no
    test failed, none ran), else ""."""
    if state == RED and not _result.shape(said)["counts"]["reported"]:
        return _result.load_failure(said) or "%s - no test was reported" % line
    return ""


def recheck_broken(project, runner=""):
    """`(state, broken)` of one more suite run on `project`'s base, under the dispatcher's own timeout and run budget
    (`limit_suite_runs`): how the dispatcher finds out the base loads again. `state` None when no run may be made now; `broken` is
    `file:line message` while it still does not load, "" otherwise."""
    if _SUITE_LEFT[0] is not None:
        if _SUITE_LEFT[0] <= 0:
            return None, ""
        _SUITE_LEFT[0] -= 1
    state, line, said = run_steps(_suite_steps(project, "", runner), app_of(project), timeout=SUITE_TIMEOUT_S)
    return state, _broken_of(state, line, said)


def base_broken(project, base_head, store, run=True, runner=""):
    """`file:line message` while the base of `project` at `base_head` does not load its suite, else "" (green, red only in
    tests, not measured, or not measurable now). The answer is `failures_on_base`'s, so it costs one suite run per base head
    and is asked again after RETRY_S while the base stays unmeasured."""
    base = failures_on_base(project, base_head, store, run=run, runner=runner)
    return str((base or {}).get("broken") or "") if isinstance(base, dict) and base.get("state") != GREEN else ""


def red_only_where_base_is_red(said, base):
    """THE decision whether a red run is "no new failure": the sorted failing identities when every failure the red
    run `said` names is failing on the base too, at least as many times (`base` from `failures_on_base`, measured
    red and readable); None otherwise - a failure the base does not have, a file that loads on the base but not
    here, an unreadable report on either side, a green or unmeasured base."""
    if not isinstance(base, dict) or base.get("state") != RED or not isinstance(base.get("ids"), dict):
        return None
    mine = _result.failing_ids(said)
    if not mine:
        return None
    theirs = base["ids"]
    if any(count > int(theirs.get(name) or 0) for name, count in mine.items()):
        return None
    return sorted(mine)


def _git_out(root, *args, timeout=60):
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root] + list(args), capture_output=True,
                              text=True, timeout=timeout)
        return done.stdout if done.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def checkout_head(root):
    """The commit the checkout `root` stands on (the dispatch base), "" when git cannot say: what a base answer is keyed by."""
    return (_git_out(root, "rev-parse", "HEAD") or "").strip()


def _whole_e2e(steps):
    """A whole browser suite (no spec named): `run_e2e`, or a pack's `e2e*` suite through `run_suite` (`proj-test <app> e2e-desktop`)."""
    return any(_plan.is_e2e_step(s) and not (s["args"].get("spec") or s["args"].get("arg")) for s in steps)


def _measure_now(project, steps, want, base, cmd):
    """The answer of one measurement run, as the cache keeps it: `{state, line, holds, at, base, cmd}`. THE one run, inline or in a job."""
    state, line, said = run_steps(steps, app_of(project), timeout=WHOLE_E2E_TIMEOUT_S if _whole_e2e(steps) else SUITE_TIMEOUT_S)
    shaped = _result.shape(said)
    # a red run holds only when the acceptance itself names failures (`3 failed`); "green" and counts need a green run
    held = bool((state == GREEN or (state == RED and _measurement.expected(want).get("failed"))) and _measurement.holds(want, shaped["counts"]))
    return {"state": state, "line": (shaped["line"] or line)[:200], "holds": held, "at": time.time(), "base": base[:12], "cmd": cmd[:160]}


def _needs_run(seen):
    """No answer yet, or one the rig could not give (unmeasured / unreachable) and that is older than RETRY_S."""
    return not seen.get("state") or (seen["state"] in (UNMEASURED, UNREACHABLE, STALE) and time.time() - seen.get("at", 0) > RETRY_S)


def measure_on_base(project, root, cmd, want, cache=None, jobs=None, launch=None):
    """`(line, pending, failed)` of the measurement `cmd` against the expectation `want` on the dispatch base. `line` is the measured line
    when it holds, else "". `pending` is a sentence while the measurement is still being made, else "". `failed` is a sentence when its job
    was launched twice and left no usable result (`measurejob.job_ensure` `failed`): the task is then held for that reason, not measuring.

    A whole e2e suite takes 10-16 minutes and the dispatcher's tick ends at 420 s, so with `jobs` (a directory, `measurejob`) it is never run
    here: the first tick starts a job for (project, base head, command, expectation), later ticks read its result into `cache` (the answer is
    then kept per base head like every other), and until it arrives `pending` says so and the task is held. Every other measurement is a count
    that fits the tick and runs inline, within the per-tick budget (`limit_suite_runs`). Without `jobs` everything runs inline."""
    base = checkout_head(root)
    steps, _why = _plan.plan_check(cmd)
    if not base or not steps or not _measurement.expected(want):
        return "", "", ""
    key = _job.job_key(project, base, cmd, want)
    seen = (cache or {}).get(key) or {}
    if _needs_run(seen):
        if jobs and _whole_e2e(steps):
            state, record = _job.job_ensure(jobs, key, {"project": project, "cmd": cmd, "want": want, "base": base, "root": root},
                                        launch=launch or _job.job_start_unit, usable=lambda result: not _needs_run(result))
            if state == "done":
                seen = record["result"]
                if cache is not None:
                    cache[key] = seen
            elif state in ("running", "started"):
                age = int(time.time() - float(record.get("started") or time.time()))
                return "", ("its measurement is running on the base (started %d min ago, `%s`): the task waits for the result, no room is opened"
                                % (max(0, age // 60), " ".join(cmd.split())[:100])), ""
            elif state == "failed":
                return "", "", "base measurement failed twice: %s" % _job.job_why_failed(record)
            else:
                return "", "", ""                              # the unit could not be started: the rig's fault, holds nothing
        else:
            if _SUITE_LEFT[0] is not None:
                if _SUITE_LEFT[0] <= 0:
                    return "", "", ""
                _SUITE_LEFT[0] -= 1
            seen = _measure_now(project, steps, want, base, cmd)
            if cache is not None:
                cache[key] = seen
    return (seen["line"] if seen.get("holds") else ""), "", ""


def measured_line_on_base(project, root, cmd, want, cache=None):
    """The measured line when the measurement `cmd` already gives `want` (`measurement.holds`) on the dispatch base, else "". One
    run in the canonical checkout, cached per base commit and line like the suite runs (and within their per-tick budget); a run that
    gave no verdict is asked again after RETRY_S, and holds nothing. Always inline: the dispatcher asks `measure_on_base` with a jobs dir."""
    return measure_on_base(project, root, cmd, want, cache)[0]


def run_job(key, jobs=None):
    """The body of `rig-measure-job@<key>.service`: run the measurement the job file names and write its result. The answer: a one-line summary."""
    jobs = jobs or _job.JOBS_DIR
    spec = _job.job_read(jobs, key).get("spec") or {}
    steps, why = _plan.plan_check(spec.get("cmd") or "")
    head = checkout_head(spec["root"]) if spec.get("root") else ""
    if spec.get("kind") == RED_JOB:
        # the readiness run of a check that needs a tree (`needs_tree`): `red_on_base` in a scratch tree, kept like an inline answer
        state, line = red_on_base(spec.get("project") or "", spec.get("cmd") or "", spec.get("root") or "")
        seen = {"state": state, "line": str(line)[:200], "holds": False, "at": time.time(), "base": (head or str(spec.get("base") or ""))[:12],
                "cmd": str(spec.get("cmd") or "")[:160]}
    elif steps and head and spec.get("base") and head != spec["base"]:
        # The run measures the checkout, not a commit: the base moved since the tick asked. Its answer would be about another head,
        # so it is stored as `stale` and keyed to the head the checkout is on; the next tick asks about that head under its own key.
        seen = {"state": STALE, "line": "the checkout moved from %s to %s before the measurement ran" % (str(spec["base"])[:8], head[:8]),
                "holds": False, "at": time.time(), "base": head[:12], "cmd": str(spec.get("cmd") or "")[:160]}
    elif not steps:
        seen = {"state": UNMEASURED, "line": why, "holds": False, "at": time.time(), "base": str(spec.get("base") or "")[:12],
                "cmd": str(spec.get("cmd") or "")[:160]}
    else:
        seen = _measure_now(spec.get("project") or "", steps, spec.get("want") or "", spec.get("base") or "", spec.get("cmd") or "")
    _job.job_finish(jobs, key, seen)
    return "%s: %s (holds: %s)" % (key, seen["line"], seen["holds"])


def base_reachable_head(root, head):
    """`head` when it is the base checkout's head or one of its ancestors, else "" (= the base itself). A room's `start_head` can sit on the
    task's own branch (a task resumed on an earlier branch), where files exist that the base lacks: read there, a test the base does not have looked
    present and its run died "No test files found" (pie-js-remove-source-text-assertion-tests, room 06e812e0, start_head 6dba33f9)."""
    head = str(head or "")
    if not head or not _endfacts.is_ancestor(root, head, "HEAD"):
        return ""
    return head


def _tracked_at(root, base):
    """The files git tracks at commit `base` of the checkout `root` (`git ls-tree`), or None when `base` is not given or not a commit there."""
    if not base:
        return None
    return _git_out(root, "ls-tree", "-r", "--name-only", base)


def dispatch_verdict(project, root, text, cache=None, run=True, jobs=None, launch=None, base="", once=False):
    """`(code, why, mark)` for the task file `text` of `project` (checkout `root`): `code` is "" when the task may go,
    else one of `check_no_runner`, `check_verb_refused`, `check_runner_absent` (the line cannot be measured),
    `check_green_on_base` (the test exists and already passes), `check_base_unmeasured` (it ran on the base and proved
    nothing); `why` is an English sentence that starts the way the dispatcher's hold codes expect. `mark` is `regression` for a bare suite or build (not held, shown as regression only),
    `existing` for a check whose test exists and was seen red on base, `creates` for one that makes its own test, else "".
    `run` False (a dry run) asks no ServerKit run: a check that would need one answers mark `existing`.
    `jobs` (a directory): a whole-e2e measurement runs as a job outside the caller's tick (`measure_on_base`); until its result is there the
    answer is `check_measuring_on_base` (the task is held, nothing is spent).
    `once`: an `unmeasured` answer stands for its base head (the cache key holds the head and the command): measured once per head, never every RETRY_S.

    `base`: the commit a room of this task was already dispatched from (`parked.dispatch_base`). Whether the check names a test that EXISTS is
    read there, not on today's checkout: a task whose test file did not exist when its room was cut creates that test, and a file of the same
    path that another commit landed since does not make it "green before any work". Room 47b80640 (vbb-history-undo-orphans-selected-element,
    2026-10-23) was cut from 03bef1f6, where `history-state.spec.ts` did not exist; an outside commit then landed a spec of that path with none of
    the task's tests, the dispatcher ran it green on master and parked the task - while the room's reviewed fix sat on its branch."""
    cmd = _plan.field(text, "check")
    if not cmd:
        return "", "", ""
    expect = _plan.field(text, "check_expect").strip().lower()
    # `check_expect: red` - the task's job is to fix the red base (or the check is red now by design): a red base is its start, not a
    # reason to hold it. `runs` is the stage-0 "make the check" task, handled below.
    red_now = expect == "red"
    measures = expect == _measurement.EXPECT_MEASURES      # stage 0 of a measurement task: its runner must exist, like any check's
    expect = "runs" if expect == "runs" else ""
    bad = _measure.unmeasurable(cmd, project, _measure.runner_facts(root), expect)
    if bad:
        return "check_" + bad[0], _measure.unmeasurable_text(bad), ""
    want = _plan.field(text, "check_result")
    if want and run:
        # a measurement task (`check_result:` = the expected counts): when the base already measures so, there is nothing to dispatch
        line, pending, failed = measure_on_base(project, root, cmd, want, cache, jobs=jobs, launch=launch)
        if failed:
            return "check_measure_failed", failed, ""
        if pending:
            return "check_measuring_on_base", pending, ""
        if line:
            return "check_holds_on_base", "its measurement already holds on the base before any work (%s)" % line[:140], ""
    if expect or measures:
        return "", "", "creates"
    tracked = _tracked_at(root, base_reachable_head(root, base))
    tracked = _git_out(root, "ls-files") if tracked is None else tracked
    have = set((tracked or "").splitlines())
    kind = _measure.base_class(cmd, _plan.file_list(_plan.field(text, "files")), lambda path: path in have, _plan.field(text, "generated_by"))   # an improvement task's existing test is a regression check
    if kind in (_measure.CLASS_CREATES, _measure.CLASS_UNKNOWN):
        return "", "", "" if kind == _measure.CLASS_UNKNOWN else kind
    suite = kind == _measure.CLASS_REGRESSION
    if suite and red_now:
        return "", "", kind
    base = checkout_head(root)
    key = hashlib.sha1(("%s|%s|%s|%s" % (project, base, cmd, kind)).encode("utf-8")).hexdigest()[:16]
    seen = (cache or {}).get(key) or {}
    # `once` (`lifecycle.who_fixes`): a check that ran and proved nothing (`unmeasured`) is not run again on the same base head and command - 2,336 base runs
    # a week went to ~30 dead stages re-measured every RETRY_S; only an unreachable ServerKit is asked again
    retry = (UNREACHABLE,) if once and not suite else (UNMEASURED, UNREACHABLE)
    if seen.get("state") == UNMEASURED and _measure.tree_refusal(seen.get("line")):
        seen = {}                                          # a refusal for want of a tree kept by an older rig: nothing was measured, ask again
    if not seen.get("state") or (seen["state"] in retry and time.time() - seen.get("at", 0) > RETRY_S):
        if not run or not base or (suite and _SUITE_LEFT[0] is not None and _SUITE_LEFT[0] <= 0):
            return "", "", kind
        if not suite and jobs and needs_tree(project, _plan.plan_check(cmd)[0]):
            # a component's e2e check runs in a scratch tree: build, bundles and a browser do not fit the dispatcher's tick - it runs as a job
            # (`measurejob`), the task waits as "measuring", and a later tick reads the answer into the cache under the same key
            jstate, record = _job.job_ensure(jobs, _job.job_key(project, base, cmd, RED_JOB), {"kind": RED_JOB, "project": project, "cmd": cmd,
                                             "base": base, "root": root}, launch=launch or _job.job_start_unit, usable=lambda result: not _needs_run(result))
            if jstate in ("running", "started"):
                age = int(time.time() - float(record.get("started") or time.time()))
                return "check_measuring_on_base", ("its check is being run on the base in a scratch tree (started %d min ago, `%s`): the task waits "
                                                   "for the result, no room is opened" % (max(0, age // 60), " ".join(cmd.split())[:100])), ""
            if jstate != "done":
                return "", "", kind                        # the job could not run or left nothing twice: the rig's fault, holds nothing
            got = record.get("result") or {}
            seen = {"state": got.get("state") or UNREACHABLE, "line": str(got.get("line") or ""), "at": float(got.get("at") or time.time()),
                    "base": base[:12], "cmd": cmd[:160]}
        else:
            if suite and _SUITE_LEFT[0] is not None:
                _SUITE_LEFT[0] -= 1
            state, line = suite_on_base(project, cmd) if suite else red_on_base(project, cmd, root)
            seen = {"state": state, "line": line, "at": time.time(), "base": base[:12], "cmd": cmd[:160]}
        if cache is not None:
            cache[key] = seen
    if suite:
        # A base that is red before any work cannot measure the task's own change: every room measured against it ends "run not
        # measured" (libs/@foundation, 2026-10-06: "3 test files failed to load" on the base, rooms spent anyway). A run the rig
        # could not make (UNMEASURED, UNREACHABLE) holds nothing: that is the rig's own fault, asked again after RETRY_S.
        if seen["state"] == RED:
            return "check_base_unrunnable", "its check cannot run on the base: red there before any work (%s)" % seen["line"][:140], ""
        return "", "", kind
    if seen["state"] == GREEN:
        return "check_green_on_base", ("its check is green on the base before any work - done already, or it tests nothing (%s)"
                                       % seen["line"][:120]), ""
    if seen["state"] == UNMEASURED:
        return "check_base_unmeasured", "its check ran on the base and proved nothing (%s)" % seen["line"][:140], ""
    return "", "", _measure.CLASS_EXISTING


__all__ = ['RED_JOB', 'needs_tree', 'run_in_scratch_tree', 'GREEN', 'PHP', 'RED', 'UNMEASURED', 'UNREACHABLE', 'app_of', 'checkout_head', 'base_broken', 'recheck_broken', 'dispatch_verdict', 'failures_on_base', 'red_on_base',
           'red_only_where_base_is_red', 'limit_suite_runs', 'measure_on_base', 'measured_line_on_base', 'run_job', 'run_steps', 'suite_on_base']
