"""`rigcore.gate.validate` - the validate/lint/autofix gate runs: which files a branch actually
touched (`changed_file_paths`/`changed_code_file_paths`), whether a run's failures are new against
the base (`_validate_new_errors_only`), and publishing each of the three onto the goal record's
card (design section 4.2)."""
import os
import re
import shlex
from datetime import datetime

from rigcore import common as _common
import rigcore.common.budgets as _budgets
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.places as _places
import rigcore.common.runverdict as _runverdict
from rigcore import canvas as _canvas
from rigcore import serverkit as _serverkit
from rigcore import records as _records
from rigcore import git as _git
import rigcore.gate.check as _check


def changed_file_paths(project, branch):
    """The branch's changed files against its base, as paths relative to the project.

    The same `git diff --name-only` command `diff_is_docs_only()` already runs, kept separate because
    that one only needs to know whether every path ends in a docs extension - this one hands the actual
    list to `validate_code`, which checks each file named.

    Three dots (rig-bridge-2026-09-29, operator addendum item 3a): this names the branch's *own*
    changed files - the base's own commits since the branch diverged are not this branch's changes,
    and a two-dot diff named them anyway (plausibly the same root cause behind the `libs/php-foundation`
    gitlink-mtime noise `VALIDATE_CHECKABLE_EXT` below was filtering out: a shared-package mount point
    bumping on the base's own new commits, not on anything the room touched).
    """
    if not branch:
        return []
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    # `-C` double-quoted (rig-bridge-2026-09-29): the same Windows-path trap `changed_code_file_paths()`
    # below was already fixed for - an unquoted root loses its backslashes to bash's own word-splitting.
    probe = (_git.base_branch_cmd(root) +
             "git -C \"%s\" diff --name-only %s 2>/dev/null || echo NEMAE" % (root, _git.diff_range(branch)))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": probe, "timeout": 60}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("diff:", "could not read the changed files: %s" % str(e)[:80])
        return []
    said = str(out.get("stdout") or out.get("output") or "")
    if "NEMAE" in said:
        return []
    return [line.strip() for line in said.splitlines() if line.strip()]


# `changed_file_paths()` itself, filtered for what the gate below actually wants to hand
# `validate_code`/`lint_code` - a deleted file has nothing left to check (`--diff-filter=d` drops it
# before it ever reaches us, the same way git itself would decide "no longer exists in the branch"),
# a docs-only extension (`DOCS_ONLY_EXT`, the same list `diff_is_docs_only()` already reads a whole
# branch by) cannot fail a syntax check, and anything outside `VALIDATE_CHECKABLE_EXT` (a dotfile, a
# lockfile, an image, a submodule/shared-package mount point with no extension at all) is not a file
# either `validate_code` or `lint_code` has ever had a checker for.
def changed_code_file_paths(project, branch):
    if not branch:
        return []
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    # `-C` is double-quoted, unlike the older `changed_file_paths()` above: a Windows-style root (a
    # test harness running on Windows produces one) loses its backslashes to bash's own word-splitting
    # when unquoted, and `-C` then silently opens nothing (`hygiene_scan_project`'s own docstring notes
    # the identical trap). Never seen live on this rig's own Linux hosts, whose paths have no
    # backslashes to strip - quoting costs nothing there and fixes it here.
    # Three dots (rig-bridge-2026-09-29, operator addendum item 3a): the branch's own changed files
    # only - see `changed_file_paths()` just above for the measured reason.
    probe = (_git.base_branch_cmd(root) +
             "git -C \"%s\" diff --diff-filter=d --name-only %s 2>/dev/null || echo NEMAE"
             % (root, _git.diff_range(branch)))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": probe, "timeout": 60}) or {}
    except Exception as e:                                         # noqa: BLE001
        _common.log("diff:", "could not read the changed files (validate/lint): %s" % str(e)[:80])
        return []
    said = str(out.get("stdout") or out.get("output") or "")
    if "NEMAE" in said:
        return []
    return [ln.strip() for ln in said.splitlines()
            if ln.strip() and not ln.strip().lower().endswith(DOCS_ONLY_EXT)
            and os.path.splitext(ln.strip())[1].lower() in VALIDATE_CHECKABLE_EXT]


# rig-bridge-2026-09-29, fixed same day (operator report): a REFUSED line - the checker never actually
# ran (path resolves outside the project, the tree could not be reached, bad characters) - used to be
# scored exactly like a FAIL (a real syntax/type error, with a file:line the checker itself produced).
# Measured live, kontrl-tariff-34 (16e641ba): the room's own tree was already broken (its test run had
# separately failed with "Could not open input file: artisan") - `validate_code` correctly reported
# every file REFUSED "no such file in the tree", and the pre-fix code below then blocked the merge on
# ten "FAILs" that were never real syntax errors, only a tree neither this gate nor the test gate could
# reach. "Unknown is not green" (this file's own long-standing rule for a *never-measured* branch) is
# not the same claim as "REFUSED is red" - the checker saying it could not even try is answered here as
# the same "not measured" a branch with no recorded run at all already gets, never as a found defect.
def _validate_fail_lines(said):
    """Only real FAIL lines - a REFUSED is not one of these; see `_validate_refused_lines`."""
    return [ln for ln in str(said or "").splitlines() if ln.startswith("FAIL")]


def _validate_refused_lines(said):
    """Lines the checker never ran at all - reported, but never counted toward a FAIL (see this
    module's own note above `_validate_fail_lines`)."""
    return [ln for ln in str(said or "").splitlines() if ln.startswith("REFUSED")]


def _validate_env_lines(said):
    """ENV lines: an import the checker could not resolve in the room's tree but the project's canonical tree does
    (a workspace package's build output the tree has not got, `sk_wsprep.is_environment`). Reported with their own
    verdict text and never counted as the room's errors, nor sent to the base comparison as candidates for "new"."""
    return [ln for ln in str(said or "").splitlines() if ln.startswith("ENV")]


def _fail_key(line):
    """A FAIL line, keyed by its path and message - not its line number, which can shift between the
    branch and the base version of the same file for reasons that have nothing to do with the error
    itself. Loose on purpose: the question is "was this complaint already true on base", not "at the
    exact same line"."""
    m = re.match(r"^(?:FAIL|REFUSED|ENV)\s+([^:]+):?\d*:?\d*:?\s*(.*)$", line.strip())
    if not m:
        return (line.strip(), "")
    path, msg = m.group(1), m.group(2)
    return (path.split(":")[0].strip(), re.sub(r"\d+", "#", msg).strip()[:160])


def _validate_new_errors_only(project, fail_lines, key):
    """Of `fail_lines` (already known red on the branch), the ones NOT also red on the project's
    canonical directory - the rig's own base for every branch (`branch_head`'s docstring: "the
    directory task_root resolved to was master's head"). Only TypeScript/Vue is compared this way
    (`tsc`/`vue-tsc` checkers): `php -l`/`node --check`/`python compile` fail on a real syntax error a
    base copy of the same file almost never already has, and re-running them on base for every red
    branch would double the gate's own cost for a comparison that rarely changes the answer. Returns
    (new_fail_lines, note) - `note` says how the comparison was made, for the task file and the bundle.
    """
    ts_paths = sorted({_fail_key(ln)[0] for ln in fail_lines if _fail_key(ln)[0].lower().endswith(TS_VUE_EXT)})
    if not ts_paths:
        return fail_lines, ""
    base_checked = _serverkit.sk_call("validate_code", {"project": _records.project_leaf(project), "paths": ts_paths[:VALIDATE_CAP],
                                             "ref": ""}, timeout=400)
    if not isinstance(base_checked, dict) or base_checked.get("exit_code") is None:
        return fail_lines, _i18n.t("gate.validate.base_compare_failed", why=str(
            (base_checked or {}).get("error") or _i18n.t("gate.validate.server_silent"))[:100])
    base_keys = {_fail_key(ln) for ln in _validate_fail_lines(base_checked.get("output"))}
    new_lines = [ln for ln in fail_lines
                if not (_fail_key(ln)[0].lower().endswith(TS_VUE_EXT) and _fail_key(ln) in base_keys)]
    dropped = len(fail_lines) - len(new_lines)
    note = (_i18n.t("gate.validate.base_compared_one", n=dropped) if dropped == 1
            else _i18n.t("gate.validate.base_compared_many", n=dropped)) if dropped else _i18n.t("gate.validate.base_compared_all_new")
    return new_lines, note


def validate_card_publish(cid, ok, line, excerpt):
    """The room's card record, the way the panel already reads it (`/api/card`) - a `validate` key
    beside `hygiene`/`preview`, the same shape `hygiene_card_publish` already writes one of."""
    def change(store):
        store["validate"] = {"ok": ok, "line": line, "excerpt": (excerpt or "")[:1500]}
    try:
        _records.card_update(cid, change)
    except Exception as e:                                        # noqa: BLE001
        _common.log("validate:", "%s: could not update the card: %s" % (str(cid)[:8], str(e)[:80]))


def validate_gate_run(cid, row=None, _retry=False):
    """The branch's changed code files, checked once per head with `validate_code` (php -l, node
    --check, tsc/vue-tsc, python compile, bash -n, json/yaml) - cached the same way `gate_run`/
    `hygiene_check` cache their own per-head measurement, so a steady branch is not re-checked every
    poll. Returns (ok|None, line) - None is "not measured", never read as green.

    Measured need (rig-bridge-2026-09-29): pie-js-12 (room 4be7d8c9), commit d9be877 deleted
    CommandLog's closing brace in packages/core/src/history.ts - 4 review rounds and 2 fix rounds
    stayed red while the room's own "Tests: 111 passed (111)" read green (28/38 test files had failed
    to even load). vicus-web-50: resources/js/src/App.vue imported a ScrollToTop.vue that does not
    exist - review said ok twice. `validate_code` on the changed files alone would have said so at
    once, in both cases, without waiting for a review round to notice.
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    projects = _records.row_projects(row)
    branch = row.get("branch")
    if not projects or not branch:
        return None, ""
    project = projects[0]
    head_now = str(_git.branch_head(cid, project) or "")
    if head_now and row.get("validate_head") == head_now and row.get("validate_rules") == VALIDATE_RULES:
        return row.get("validate_ok"), str(row.get("validate_line") or "")
    files = changed_code_file_paths(project, branch)
    row = _records.recall_goal(cid) or row
    if not files:
        row["validate_ok"], row["validate_line"] = True, _i18n.t("gate.validate.no_code")
        row.pop("validate_excerpt", None)
        row["validate_head"], row["validate_rules"] = head_now, VALIDATE_RULES
        _records.save_goal(cid, row)
        validate_card_publish(cid, True, row["validate_line"], "")
        return True, row["validate_line"]
    capped = files[:VALIDATE_CAP]
    key = str(cid)[:8] if row.get("worktree") else ""
    with _records.stepping(cid, "validate", 600):          # one sk-run call, bounded by its 400 s: the room holds its place meanwhile
        checked = _serverkit.sk_call("validate_code", {"project": _records.project_leaf(project), "paths": capped, "ref": key}, timeout=400)
    if not isinstance(checked, dict):
        return None, _i18n.t("gate.validate.no_result")
    code = checked.get("exit_code")
    said = str(checked.get("output") or checked.get("error") or "")
    if code is None:
        return None, _i18n.t("gate.validate.no_exit", said=said[:160])
    # A run killed by its own time limit prints nothing at all: a non-zero exit with no verdict line of any kind
    # is a check that did not finish, never a green one - not measured, and not cached (asked again next pass).
    if code != 0 and not any(ln.startswith(("FAIL", "ENV", "OK", "SKIP", "REFUSED")) for ln in said.splitlines()):
        return None, _i18n.t("gate.validate.no_verdict", code=code, said=said[:120])
    fail_lines = _validate_fail_lines(said)
    refused_lines = _validate_refused_lines(said)
    env_lines = _validate_env_lines(said)
    note = ""
    if fail_lines:
        fail_lines, note = _validate_new_errors_only(project, fail_lines, key)
    fail_files = sorted({_fail_key(ln)[0] for ln in fail_lines})
    refused_files = sorted({_fail_key(ln)[0] for ln in refused_lines})
    env_files = sorted({_fail_key(ln)[0] for ln in env_lines})
    # rig-bridge-2026-09-29, fixed same day: `ok` reads only real FAILs now - REFUSED never flips it
    # (see the note above `_validate_fail_lines`). A refusal is still worth a person's attention, so it
    # rides in the line and the excerpt as its own, clearly-labelled, non-blocking note.
    ok = not fail_files
    line = ("validate: %d ok, %d FAIL (%s)" % (len(capped) - len(fail_files) - len(refused_files), len(fail_files),
                                               ", ".join(fail_files[:3]) + ("..." if len(fail_files) > 3 else ""))
           if not ok else "validate: %d ok" % (len(capped) - len(refused_files)))
    if refused_files:
        line += _i18n.t("gate.validate.unchecked", n=len(refused_files),
                        files=", ".join(refused_files[:3]) + ("..." if len(refused_files) > 3 else ""))
    if env_lines:
        line += _i18n.t("gate.validate.environment", n=len(env_lines),
                        files=", ".join(env_files[:3]) + ("..." if len(env_files) > 3 else ""))
    if note:
        line += " - %s" % note
    excerpt = _common.NL.join((fail_lines + refused_lines + env_lines)[:20])
    # Every file refused because the tree it was asked in no longer has it (a retired room tree: `no such file in the tree`) is a
    # check that could not look, not a check that passed. kontrl-tariff-34 merged a test file with a parse error on "validate: 0 ok
    # | 9 not checked" read as ok (2026-09-29). Not measured, and not cached: the next pass asks again once the tree is back.
    unseen = [ln for ln in refused_lines if "no such file in the tree" in ln]
    if ok and capped and len(unseen) >= len(capped):
        row["validate_ok"], row["validate_line"], row["validate_unchecked"] = None, line, True
        row.pop("validate_head", None)
        row["validate_excerpt"] = excerpt
        _records.save_goal(cid, row)
        _common.log("validate:", "%s: saw none of the files - not measured: %s" % (str(cid)[:8], line[:120]))
        # the tree was released: bring it back (once per head, as the test gate does) and look again - once
        try:
            back = not _retry and not _check.restore_retired_tree(cid, _records.recall_goal(cid) or row, head_now)
        except Exception as e:                                    # noqa: BLE001
            _common.log("validate:", "%s: could not bring the tree back: %s" % (str(cid)[:8], str(e)[:80]))
            back = False
        if back:
            return validate_gate_run(cid, None, _retry=True)
        return None, line
    row.pop("validate_unchecked", None)
    row["validate_ok"], row["validate_line"] = ok, line
    if excerpt:
        row["validate_excerpt"] = excerpt
    else:
        row.pop("validate_excerpt", None)
    row["validate_head"], row["validate_rules"] = head_now, VALIDATE_RULES
    row["validate_files"] = ",".join(capped)
    row["validate_at"] = datetime.utcnow().isoformat()
    _records.save_goal(cid, row)
    validate_card_publish(cid, ok, line, excerpt)
    _common.log("validate:", "%s: %s" % (str(cid)[:8], line[:160]))
    return ok, line


def fail_under_old_rules(row):
    """True for a validate FAIL measured under rules older than `VALIDATE_RULES` and not overruled: its verdict may be one
    today's validator no longer gives, so it is measured again before it keeps refusing a merge."""
    return (row.get("validate_ok") is False and not row.get("validate_overruled")
            and row.get("validate_rules") != VALIDATE_RULES)


def validate_gate(cid, row=None):
    """(ok, reason): whether the branch's `validate_code` result blocks a merge - read exactly like a
    red test run in `merge_allowed()`, not a softer warning (see `validate_gate_run`'s own docstring for
    why: a green test run said nothing about either measured case). Never-measured passes, the same as
    `hygiene_gate`: `validate_gate_run` runs in the same ending pass, before a merge question is live.
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if row.get("validate_overruled"):
        return True, _i18n.t("gate.validate.overruled")
    if row.get("validate_ok") is None and row.get("validate_unchecked"):
        return False, _i18n.t("gate.validate.no_files_seen")
    if row.get("validate_ok") is None:
        return True, _i18n.t("gate.validate.not_measured")
    if row.get("validate_ok"):
        return True, _i18n.t("gate.validate.clean")
    return False, row.get("validate_line") or _i18n.t("gate.validate.has_errors")


def lint_card_publish(cid, line, findings):
    """The room's card record - a `lint` key beside `validate`/`hygiene`. Never a merge condition:
    lint findings are warnings (`lint_gate_run`'s own docstring)."""
    def change(store):
        store["lint"] = {"line": line, "items": (findings or [])[:60]}
    try:
        _records.card_update(cid, change)
    except Exception as e:                                        # noqa: BLE001
        _common.log("lint:", "%s: could not update the card: %s" % (str(cid)[:8], str(e)[:80]))


# The tags sk-validate puts on a finding of a linter the rig runs for a project with none of its own (app-host-scripts/sk_riglint.py):
# the project never agreed to those rules, so only what the branch added is shown (rig-gate-2026-10-31-php-without-its-own-linter-gets-no-lint).
RIG_DEFAULT_TAGS = ("phpstan(rig):", "eslint(rig):")


def _lint_key(path, what):
    """A finding without its line and its `[checker]` suffix: the same complaint on the canonical tree reads the same."""
    return str(path).strip(), str(what).split("  [", 1)[0].strip()


def _keep_new_default_findings(project, findings):
    """`findings` without the rig-default ones the canonical tree already has for the same file - one more `lint_code` there, only
    when there is such a finding. No answer from it keeps every finding: unknown is not clean."""
    tagged = [f for f in findings if str(f.get("what") or "").startswith(RIG_DEFAULT_TAGS)]
    if not tagged:
        return findings
    paths = sorted({f["path"] for f in tagged})[:VALIDATE_CAP]
    got = _serverkit.sk_call("lint_code", {"project": _records.project_leaf(project), "paths": paths, "ref": ""}, timeout=400)
    if not isinstance(got, dict):
        return findings
    base = set()
    for ln in str(got.get("output") or "").splitlines():
        m = re.match(r"^WARN\s+([^:]+):?(\d*):?\d*:\s*(.*)$", ln.strip())
        if m:
            base.add(_lint_key(m.group(1), m.group(3).strip()[:300]))
    return [f for f in findings if f not in tagged or _lint_key(f["path"], f["what"]) not in base]


def lint_gate_run(cid, row=None):
    """The branch's changed files, run through the project's OWN linter where it configures one
    (eslint/phpstan/phpcs/ruff) - never invented here. Warnings only: this never blocks a merge and
    never feeds `merge_allowed()`, only the review bundle and the card, the same cadence as
    `validate_gate_run` (cached per branch head). Returns (line, findings) - findings is a list of
    {"path": ..., "what": ...} pulled out of `lint_code`'s WARN lines.
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    projects = _records.row_projects(row)
    branch = row.get("branch")
    if not projects or not branch:
        return "", []
    project = projects[0]
    head_now = str(_git.branch_head(cid, project) or "")
    if head_now and row.get("lint_head") == head_now:
        return str(row.get("lint_line") or ""), row.get("lint_findings") or []
    files = changed_code_file_paths(project, branch)
    row = _records.recall_goal(cid) or row
    if not files:
        row["lint_line"], row["lint_findings"], row["lint_head"] = _i18n.t("gate.validate.lint_no_files"), [], head_now
        _records.save_goal(cid, row)
        return row["lint_line"], []
    capped = files[:VALIDATE_CAP]
    key = str(cid)[:8] if row.get("worktree") else ""
    with _records.stepping(cid, "lint", 600):          # one sk-run call, bounded by its 400 s: the room holds its place meanwhile
        got = _serverkit.sk_call("lint_code", {"project": _records.project_leaf(project), "paths": capped, "ref": key}, timeout=400)
    if not isinstance(got, dict):
        return _i18n.t("gate.validate.lint_no_result"), []
    said = str(got.get("output") or got.get("error") or "")
    findings = []
    for ln in said.splitlines():
        if not ln.startswith("WARN"):
            continue
        m = re.match(r"^WARN\s+([^:]+):?(\d*):?\d*:\s*(.*)$", ln.strip())
        if m:
            # the line is kept for the review packet (`review.packet.checks_section`): a lint note names the place it is about
            findings.append(dict({"path": m.group(1).strip(), "what": m.group(3).strip()[:300]}, **({"line": int(m.group(2))} if m.group(2) else {})))
    findings = _keep_new_default_findings(project, findings)
    configured = [ln[5:].strip() for ln in said.splitlines() if ln.startswith("NOTE") and "не налаштовано" in ln]
    if findings:
        by_file = len({f["path"] for f in findings})
        line = _i18n.t("gate.validate.lint_findings", n=len(findings), files=by_file)
    elif configured:
        line = "lint: " + "; ".join(configured[:4])
    else:
        line = _i18n.t("gate.validate.lint_clean")
    row["lint_line"], row["lint_findings"], row["lint_head"] = line, findings[:60], head_now
    row["lint_at"] = datetime.utcnow().isoformat()
    _records.save_goal(cid, row)
    lint_card_publish(cid, line, findings[:60])
    _common.log("lint:", "%s: %s" % (str(cid)[:8], line[:160]))
    return line, findings[:60]


def autofix_card_publish(cid, line, tools, files, total_lines, committed):
    def change(store):
        store["autofix"] = {"line": line, "tools": tools or [], "files": files or [],
                            "lines": total_lines, "committed": bool(committed)}
    try:
        _records.card_update(cid, change)
    except Exception as e:                                        # noqa: BLE001
        _common.log("autofix:", "%s: could not update the card: %s" % (str(cid)[:8], str(e)[:80]))


def autofix_gate_run(cid, row=None):
    """Run the project's OWN linter's fixer (eslint --fix, phpcbf, ruff check --fix + ruff format,
    prettier --write - only whichever the project already configures, never invented here) on the
    branch's changed files, once per head, only in the room's own tree (never canonical - `sk-run`'s
    `fix` verb already refuses that on its own side; `row.get("worktree")` is this side's independent
    check), and only here: this function is never called while a room is still working its own tree,
    the same rule `git_commit_task`'s own callers already keep for a commit made on the room's behalf.

    Safety: a fixer that touches a file outside the branch's own changed set, or more than
    `AUTOFIX_MAX_LINES` changed lines in total, is reverted (`git checkout --`) and reported as a
    warning - nothing of it is committed. Otherwise the fixer's own changes are committed on the task
    branch as one commit, authored by the rig itself (`rig <rig@free-llm.local>`, never the room's own
    identity), message `lint: autofix <tools> on N file(s)`. Returns (line, committed: bool).
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    projects = _records.row_projects(row)
    branch = row.get("branch")
    if not projects or not branch or not row.get("worktree") or _places.superseded_why(row):
        return "", False
    project = projects[0]
    head_now = str(_git.branch_head(cid, project) or "")
    if head_now and row.get("autofix_head") == head_now:
        return str(row.get("autofix_line") or ""), False
    files = changed_code_file_paths(project, branch)
    row = _records.recall_goal(cid) or row
    if not files:
        row["autofix_line"], row["autofix_head"] = _i18n.t("gate.validate.autofix_no_files"), head_now
        _records.save_goal(cid, row)
        return row["autofix_line"], False
    capped = files[:VALIDATE_CAP]
    key = str(cid)[:8]
    with _records.stepping(cid, "autofix", 600):          # one sk-run call, bounded by its 400 s: the room holds its place meanwhile
        got = _serverkit.sk_call("autofix_code", {"project": _records.project_leaf(project), "paths": capped, "ref": key}, timeout=400)
    if not isinstance(got, dict):
        return _i18n.t("gate.validate.autofix_no_result"), False
    said = str(got.get("output") or got.get("error") or "")
    tools_used = sorted({ln[len("TIMING "):].split(":", 1)[0].strip().replace(" --fix", "")
                         for ln in said.splitlines()
                         if ln.startswith("TIMING") and ("--fix" in ln or ln.startswith("TIMING phpcbf"))}
                        | ({"prettier"} if any("prettier --write" in ln for ln in said.splitlines()) else set()))
    root = _records.task_root(cid, project)
    if not root:
        row["autofix_line"] = _i18n.t("gate.validate.autofix_no_tree", tools=", ".join(tools_used) or _i18n.t("gate.validate.tool_linter"))
        row["autofix_head"] = head_now
        _records.save_goal(cid, row)
        return row["autofix_line"], False
    diff_out = _canvas.oh_post("/bash/execute_bash_command",
                       {"command": "git -C %s diff --numstat" % root, "timeout": 90}) or {}
    touched, total_lines = [], 0
    for ln in str(diff_out.get("stdout") or "").splitlines():
        bits = ln.split("\t")
        if len(bits) != 3:
            continue
        a, r, path = bits
        touched.append(path)
        total_lines += (int(a) if a.isdigit() else 0) + (int(r) if r.isdigit() else 0)
    if not touched:
        row["autofix_line"] = _i18n.t("gate.validate.autofix_nothing", tools=", ".join(tools_used) or _i18n.t("gate.validate.tool_none"))
        row["autofix_head"] = head_now
        _records.save_goal(cid, row)
        autofix_card_publish(cid, row["autofix_line"], tools_used, [], 0, False)
        return row["autofix_line"], False
    outside = sorted(set(touched) - set(capped))
    if outside or total_lines > AUTOFIX_MAX_LINES:
        _canvas.oh_post("/bash/execute_bash_command",
               {"command": "git -C %s checkout -- %s" % (root, " ".join(shlex.quote(p) for p in touched)),
                "timeout": 90})
        why = []
        if outside:
            why.append(_i18n.t("gate.validate.autofix_outside", files=", ".join(outside[:3])))
        if total_lines > AUTOFIX_MAX_LINES:
            why.append(_i18n.t("gate.validate.autofix_too_long", n=total_lines, limit=AUTOFIX_MAX_LINES))
        row["autofix_line"] = _i18n.t("gate.validate.autofix_reverted", tools=", ".join(tools_used) or _i18n.t("gate.validate.tool_linter"), why="; ".join(why))
        row["autofix_head"] = head_now
        _records.save_goal(cid, row)
        autofix_card_publish(cid, row["autofix_line"], tools_used, [], 0, False)
        _common.log("autofix:", "%s: %s" % (str(cid)[:8], row["autofix_line"][:160]))
        return row["autofix_line"], False
    flapping = autofix_repeats(root, project, touched)
    if flapping:
        _canvas.oh_post("/bash/execute_bash_command",
               {"command": "git -C %s checkout -- %s" % (root, " ".join(shlex.quote(p) for p in touched)), "timeout": 90})
        row["autofix_line"] = _i18n.t("gate.validate.autofix_flaps", tools=", ".join(tools_used) or _i18n.t("gate.validate.tool_linter"),
                                      n=AUTOFIX_SAME_FILE_MAX, file=flapping)
        row["autofix_head"] = head_now
        _records.save_goal(cid, row)
        autofix_card_publish(cid, row["autofix_line"], tools_used, [], 0, False)
        _common.log("autofix:", "%s: %s" % (str(cid)[:8], row["autofix_line"][:160]))
        return row["autofix_line"], False
    msg = ("lint: autofix %s on %d file(s)" % (", ".join(tools_used) or "linter", len(touched))).replace('"', "'")
    commit_cmd = ('git -C %s add -- %s && git -C %s -c user.name=rig -c user.email=rig@free-llm.local '
                 'commit -q --author "rig <rig@free-llm.local>" -m "%s" && git -C %s rev-parse --short HEAD'
                 % (root, " ".join(shlex.quote(p) for p in touched), root, msg, root))
    done = _canvas.oh_post("/bash/execute_bash_command", {"command": commit_cmd, "timeout": 180}) or {}
    head_sha = " ".join(str(done.get("stdout") or "").split())
    row["autofix_line"] = _i18n.t("gate.validate.autofix_committed", tools=", ".join(tools_used) or _i18n.t("gate.validate.tool_linter"),
                                 files=len(touched), n=total_lines, sha=head_sha or "?")
    row["autofix_files"] = ",".join(touched)
    row["autofix_committed"] = True
    row["autofix_head"] = str(_git.branch_head(cid, project, fresh=True) or head_now)  # the commit moved the head on
    _records.save_goal(cid, row)
    autofix_card_publish(cid, row["autofix_line"], tools_used, touched, total_lines, True)
    _common.log("autofix:", "%s: %s" % (str(cid)[:8], row["autofix_line"][:160]))
    return row["autofix_line"], True


def autofix_repeats(root, project, touched):
    """The file of `touched` that each of the branch's last `AUTOFIX_SAME_FILE_MAX` autofix commits already changed, else "": the fixer and the
    room undo each other on it (8597df74: 113 autofix commits put one unused constant in and out), so a third change is not the fixer's to make.
    Only the branch's own commits over its base count. Unread (the canvas or git failed) is "": the cap never stops a fixer on a guess."""
    if AUTOFIX_SAME_FILE_MAX <= 0 or not touched:
        return ""
    cmd = (_git.base_branch_cmd("%s/%s" % (_config.CANVAS_PROJECT_ROOT, project))
           + 'RANGE=HEAD; [ -n "$BASE" ] && RANGE="$BASE..HEAD"; git -C %s log -n %d --author=%s --grep=%s --format=%%x1e --name-only "$RANGE"; echo "RIG_RC:$?"'
           % (shlex.quote(root), AUTOFIX_SAME_FILE_MAX, shlex.quote(AUTOFIX_AUTHOR), shlex.quote("^lint: autofix")))
    try:
        out = str((_canvas.oh_post("/bash/execute_bash_command", {"command": cmd, "timeout": 90}) or {}).get("stdout") or "")
    except Exception:                                             # noqa: BLE001
        return ""
    if "RIG_RC:0" not in out:
        return ""
    blocks = [set(ln.strip() for ln in block.splitlines() if ln.strip() and not ln.startswith("RIG_RC:")) for block in out.split("\x1e")[1:]]
    if len(blocks) < AUTOFIX_SAME_FILE_MAX:
        return ""
    common = set(touched)
    for block in blocks:
        common &= block
    return sorted(common)[0] if common else ""


# The extensions that cannot break a test suite: text, not behaviour.
DOCS_ONLY_EXT = _runverdict.DOC_EXT                 # one list (`common.runverdict`: what is documentation; every other file is code)
# rig-bridge-2026-09-29-changed-files-are-not-checked-before-review (fixed same day, operator report:
# false FAILs blocking real merges): `validate_code`'s own CHECKABLE set (sk-validate.py) - mirrored
# here so a path this gate would never get a real answer for is never sent at all. Measured live,
# vicus-prod-47 (479478ed): `libs/php-foundation` - a shared package mounted into vicus, not a file
# inside it - showed up in vicus's own `git diff --name-only` (its mount point's mtime/gitlink moved)
# and, handed to `validate_code` as if it were one of vicus's own files, came back "REFUSED: resolves
# outside vicus" - one bare, extension-less name among 13 real, correctly-checked files, counted as a
# FAIL by the (pre-fix) code below regardless. A path with no recognised extension is never something
# `validate_code` can check in the first place (it would fall out the other side as SKIP even if it
# did resolve) - filtering it out here, before the call, is the same answer without the wasted call
# or the REFUSED noise.
VALIDATE_CHECKABLE_EXT = (".php", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".vue", ".jsx",
                          ".py", ".sh", ".bash", ".json", ".jsonc", ".yaml", ".yml")
# sk-run's own hard ceiling (`sk-run:520`, `[ $# -le 40 ]`) - one call to `validate_code`/`lint_code`
# never takes more than this many paths; a branch with more changed files than that is capped, not
# refused (the brief's own "cap ~60 files" rounds down to sk-run's real limit).
VALIDATE_CAP = 40
# A validate result is reused only for the same head AND the same rules: bump this when what counts as
# a FAIL changes, or every head measured under the old rules keeps its stale verdict.
VALIDATE_RULES = 2
TS_VUE_EXT = (".ts", ".tsx", ".mts", ".cts", ".vue")
# rig-bridge-2026-09-29-changed-files-are-not-checked-before-review (owner addendum, "some linters can
# fix validation problems themselves"): the fixer side of `lint_gate_run` - never called from anywhere
# a room is still turning; only from the ending pass in goal-watch.py, the same moment
# `git_commit_task` already runs at, after the room's own plan is closed.
AUTOFIX_MAX_LINES = 200
AUTOFIX_SAME_FILE_MAX = _budgets.AUTOFIX_SAME_FILE_MAX       # autofix commits in a row that may change one file (`autofix_repeats`)
AUTOFIX_AUTHOR = "rig@free-llm.local"                    # the e-mail of the identity the fixer commits under (below)

__all__ = ['AUTOFIX_AUTHOR', 'AUTOFIX_MAX_LINES', 'AUTOFIX_SAME_FILE_MAX', 'autofix_repeats', 'DOCS_ONLY_EXT', 'RIG_DEFAULT_TAGS', 'TS_VUE_EXT', 'VALIDATE_CAP', 'VALIDATE_CHECKABLE_EXT', '_fail_key', '_keep_new_default_findings', '_lint_key', '_validate_fail_lines', '_validate_new_errors_only', '_validate_refused_lines', 'VALIDATE_RULES', 'autofix_card_publish', 'fail_under_old_rules', 'autofix_gate_run', 'changed_code_file_paths', 'changed_file_paths', 'lint_card_publish', 'lint_gate_run', 'validate_card_publish', 'validate_gate', 'validate_gate_run']
