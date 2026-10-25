"""`rigcore.gate.base` - fail-to-pass: what a stage's NEW test does on the BASE code.

rig-gate-2026-10-04-a-check-is-measurable-before-dispatch-and-fail-to-pass-after. No model call, only ServerKit runs.
The first half, red-on-base before dispatch, is `rigcore.onbase` (host-safe: the dispatch guard calls it). This is the
second half, after the attempt, for a stage that CREATED its test: the test is run once more on the base code plus the
head's test files (a scratch worktree at the merge-base, removed afterwards, also when the run fails); it must be red
with a test report. Green there means the test does not test the change.

A run that cannot be made is never a verdict: `unmeasured`, recorded and asked again later by the caller.
"""
import re
import shlex

from rigcore import common as _common
import rigcore.common.i18n as _i18n
import rigcore.actions.result as _result
import rigcore.common.checkplan as _plan
import rigcore.common.config as _config
import rigcore.common.measure as _measure
from rigcore import canvas as _canvas
from rigcore import git as _git
from rigcore import onbase as _onbase
from rigcore import records as _records
import rigcore.gate.rounds as _rounds
from rigcore import serverkit as _serverkit

RED, GREEN, UNMEASURED = _onbase.RED, _onbase.GREEN, _onbase.UNMEASURED
PASSES = "passes"                    # fail-to-pass: the new test is green on the base code - it tests nothing
_SHA = re.compile(r"^[0-9a-f]{7,40}$")


def _bash(script, timeout=180):
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": timeout}) or {}
    except Exception as exc:                                         # noqa: BLE001
        _common.log("check:", "git did not answer in the repository: %s" % str(exc)[:100])
        return None
    return str(out.get("stdout") or out.get("output") or "")


def _facts_script(repo, head, specs):
    q = shlex.quote
    probes = "".join('git -C %s cat-file -e "$MB:"%s 2>/dev/null && echo OLD:%s || echo NEW:%s\n'
                     % (q(repo), q(p), p, p) for p in specs)
    return (_git.base_branch_cmd(repo) + "MB=$(git -C %s merge-base \"$BASE\" %s) || exit 3\necho MB:$MB\n%s"
            "git -C %s diff --name-only --diff-filter=A \"$MB\" %s | sed 's/^/ADDED:/'\n"
            % (q(repo), q(head), probes, q(repo), q(head)))


def _build_script(repo, tree, base, head, overlay):
    q = shlex.quote
    copy = "".join('mkdir -p "$T/$(dirname %s)" && git -C "$R" show %s > "$T/"%s\n'
                   % (q(p), q("%s:%s" % (head, p)), q(p)) for p in overlay)
    return ("set -e\nR=%s; T=%s\n[ -e \"$T\" ] && { git -C \"$R\" worktree remove --force \"$T\" 2>/dev/null || true; "
            "rm -rf \"$T\"; }\nmkdir -p \"$(dirname \"$T\")\"\ngit -C \"$R\" worktree add --detach \"$T\" %s >/dev/null\n"
            "%secho RIG_F2P:built\n" % (q(repo), q(tree), q(base), copy))


def remove_scratch_tree(repo, tree, app, key):
    """Take a scratch tree away (this module's fail-to-pass tree, the gate's merged tree `gate.landing`): git's registration first, then sk-run's
    `tree-rm` (it also clears what a test run created as root, and refuses a tree that is still registered). True when no registration is left."""
    q = shlex.quote
    _bash("git -C %s worktree remove --force %s 2>&1 || true" % (q(repo), q(tree)))
    _serverkit.sk_call("remove_room_tree", {"app": app, "worktree": key}, timeout=300)
    left = _bash("git -C %s worktree list --porcelain | grep -c %s || true" % (q(repo), q("worktree " + tree)))
    gone = (left or "").strip() == "0"
    if not gone:
        _common.log("check:", "temporary tree %s was not removed" % tree)
    return gone


def fail_to_pass(cid, row, cmd, files, head):
    """(state, line): `red` when the test the stage created fails on the base code, `passes` when it is green there
    (the test does not test the change), `unmeasured` when it could not be run, and ("", "") when the stage created
    no test (a regression check, or a test that already existed: red-on-base covered it before dispatch)."""
    project = (_records.row_projects(row) or [""])[0]
    steps, _why = _plan.plan_check(cmd)
    specs = _measure.specs_of(cmd, list(files or []))
    if not steps or not specs or not project or not _SHA.match(str(head or "")):
        return "", ""
    repo = _records.project_on_host(project)
    seen = _bash(_facts_script(repo, head, specs))
    base = re.search(r"^MB:([0-9a-f]{7,40})$", seen or "", re.M)
    if not base:
        return UNMEASURED, _i18n.t("gate.base.no_merge_base")
    new = [ln[4:] for ln in seen.splitlines() if ln.startswith("NEW:")]
    if not new:
        return "", ""
    overlay = list(dict.fromkeys(new + [ln[6:] for ln in seen.splitlines()
                                        if ln.startswith("ADDED:") and _rounds.is_test_path(ln[6:])]))
    key = "f2p-%s" % str(cid)[:8]
    tree = _records.tree_checkout("%s/.worktrees/%s" % (_config.CANON_ROOT.rstrip("/"), key), project)
    app = _onbase.app_of(project)
    only_tests = [s for s in steps if s["tool"] == "run_unit_spec" or _plan.is_e2e_step(s) or s["args"].get("filter") or s["args"].get("arg")]
    try:
        built = _bash(_build_script(repo, tree, base.group(1), head, overlay), timeout=300)
        if built is None or "RIG_F2P:built" not in built:
            return UNMEASURED, _i18n.t("gate.base.tree_not_created")
        if _measure.kind_of(project) == "component":
            installed = _serverkit.sk_call("install_deps", {"app": app, "worktree": key,
                                                            "timeout": _onbase.STEP_TIMEOUT_S},
                                           timeout=_onbase.STEP_TIMEOUT_S + 100)
            if not isinstance(installed, dict) or installed.get("exit_code") != 0:
                return UNMEASURED, _i18n.t("gate.base.deps_not_installed")
        state, line, said = _onbase.run_steps(only_tests, app, key)
    finally:
        remove_scratch_tree(repo, tree, app, key)
    names = ", ".join(new[:3])
    if state == GREEN:
        return PASSES, _i18n.t("gate.base.passes_on_base", names=names)
    if state == RED and _result.shape(said)["counts"]["reported"]:
        return RED, _i18n.t("gate.base.red_on_base", names=names)
    return UNMEASURED, _i18n.t("gate.base.no_report_on_base", names=names, line=line)[:300]


__all__ = ['GREEN', 'PASSES', 'RED', 'UNMEASURED', 'fail_to_pass', 'remove_scratch_tree']
