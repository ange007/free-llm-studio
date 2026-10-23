"""`rigcore.common.taskdone` - the one rule for "this task is already done (or rejected) on the project's base branch".

A task is done when its file sits under `docs/TASKS/done/` on the base branch, or when its open file
(`docs/TASKS/<slug>.md`, or the `proposed/` one) was on the base branch once and is gone from it now. A task whose file sits under
`docs/TASKS/rejected/` (or says `status: rejected` / `superseded`) is REJECTED: nothing was done, no room is started or continued on it, and what
depends on it is not released - it used to read as "gone", that is DONE, and 72 rejected tasks said "already done on the base branch". A task with
a copy in the queue AND a copy in `done/` or `rejected/` was re-opened and is OPEN (a stale proposal beside a closed copy changes nothing). These are the rules of `taskfile.place_of`, in shell
form here because the base branch is read through git, not through the working tree. The base branch
is the project's own working branch - `git.base_branch_cmd`'s rule (`.freellm/branch`, else what the main tree stands
on, else master/main), passed in as `base_cmd` so this module stays at level 0 and never names a project.

rig-autodispatch-2026-10-11: three rooms worked and paused on a pie-js task whose file had already moved to `done/` on
`future`, and rooms kept running on a task after it was closed - every path that starts or continues a room (dispatch,
fix round, heir, resume, clean round) and the hourly sweep (`rigcore.superseded`) ask this one rule instead of
each judging the task file in its own way.

One probe, one script: `task_probe_script` is run by whoever can reach the project's repository (the canvas shell in the
bridge, a local shell on a host) and `task_verdict` reads its output. `task_done_state` does both.

The room that closed the task is never "obsolete" before its own merge finishes: pass its `branch` and a branch already
contained in the base answers OWN, which every caller treats as "not done for this room".
"""
import re
import shlex

import rigcore.common.taskfile as _taskfile

DONE, OPEN, OWN, UNKNOWN, REJECTED = "done", "open", "own", "unknown", _taskfile.REJECTED
CLOSED = (DONE, REJECTED)            # the states that end a room's business on the task: nothing is started or continued on it
_BRANCH_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,200}$")
# The front-matter lines of a file on the base (between its `---` lines), and the status that closes without doing (`taskfile.CLOSING_STATUSES`).
_STATUS_CLOSES = r'sed -n "2,/^---$/p" | grep -qiE "^status:[[:space:]]*.?(%s)"' % "|".join(_taskfile.CLOSING_STATUSES)


def is_task_slug(task):
    """Whether `task` names a task file (a room with no task file carries its title, which is never judged)."""
    return _taskfile.is_task_id(task)


def task_probe_script(base_cmd, root, slug, branch=""):
    """The shell script that prints `TASKFILE:done|rejected|both|gone|open|unknown` (and `BRANCH:merged` for a `branch` the base
    contains). `base_cmd` is `git.base_branch_cmd(root)`: it leaves the base branch in `$BASE`. The task files are read at `taskfile.place_rev`
    (`$TREV`: the base until the project is cut over, then the store) and their history at `taskfile.history_rev` (`$HREV`); a revision that does
    not resolve is UNKNOWN, never open and never done. `gone` while the STORE holds the file open is UNKNOWN plus `NOTICE:gone-while-open`: a reader
    that still asks the base after the cut-over (the transition's failure mode), which stops nothing and closes nothing."""
    r, s = shlex.quote(str(root)), shlex.quote(str(slug))
    lines = [base_cmd, "R=%s; S=%s" % (r, s), _taskfile.rev_sh(root, "TREV", "place") + _taskfile.rev_sh(root, "HREV", "history"),
             'has() { git -C "$R" cat-file -e "$TREV:docs/TASKS/$1" 2>/dev/null; }',
             'closes() { git -C "$R" show "$TREV:docs/TASKS/$1" 2>/dev/null | ' + _STATUS_CLOSES + '; }',
             'in_store() { git -C "$R" cat-file -e "%s:docs/TASKS/$1" 2>/dev/null; }' % _taskfile.TASKS_REF,
             # no `exit`: the canvas may run this in a shell that must stay open
             'if [ -z "$TREV_OK" ]; then echo TASKFILE:unknown',
             'elif has "$S.md" && { has "done/$S.md" || has "rejected/$S.md"; }; then echo TASKFILE:both',
             'elif has "$S.md"; then if closes "$S.md"; then echo TASKFILE:rejected; else echo TASKFILE:open; fi',
             'elif has "done/$S.md"; then if closes "done/$S.md"; then echo TASKFILE:rejected; else echo TASKFILE:done; fi',
             'elif has "rejected/$S.md"; then echo TASKFILE:rejected',
             'elif has "proposed/$S.md"; then if closes "proposed/$S.md"; then echo TASKFILE:rejected; else echo TASKFILE:open; fi',
             'elif [ -z "$HREV_OK" ]; then echo TASKFILE:unknown',
             'elif [ -n "$(git -C "$R" log "$HREV" -1 --format=%H -- "docs/TASKS/$S.md" "docs/TASKS/proposed/$S.md" 2>/dev/null)" ]; '
             'then if [ "$TREV" != "' + _taskfile.TASKS_REF + '" ] && { in_store "$S.md" || in_store "proposed/$S.md"; }; '
             'then echo TASKFILE:unknown; echo NOTICE:gone-while-open; else echo TASKFILE:gone; fi',
             'else echo TASKFILE:open; fi']
    if branch and _BRANCH_OK.match(str(branch)):
        lines.append('git -C "$R" merge-base --is-ancestor %s "$BASE" 2>/dev/null && echo BRANCH:merged' % shlex.quote(str(branch)))
    return "\n".join(lines) + "\n"


def gone_while_open(out):
    """True when a probe's output says the base lost a task file the store still holds open (`NOTICE:gone-while-open`)."""
    return "NOTICE:gone-while-open" in str(out or "")


def task_verdict(out):
    """`(state, why)` from a probe's output: DONE, REJECTED, OPEN (a re-opened task is open), OWN (the room's own branch is in the base) or
    UNKNOWN (the probe said nothing usable: never a reason to stop anything)."""
    said = str(out or "")
    if "TASKFILE:done" in said:
        state, why = DONE, "the task file is under docs/TASKS/done/ on the base branch"
    elif "TASKFILE:rejected" in said:
        state, why = REJECTED, "the task was rejected: its file is under docs/TASKS/rejected/ (or says so) on the base branch"
    elif "TASKFILE:gone" in said:
        state, why = DONE, "the task file is gone from docs/TASKS/ on the base branch"
    elif "TASKFILE:open" in said or "TASKFILE:both" in said:
        return OPEN, ""
    else:
        return UNKNOWN, ""
    if "BRANCH:merged" in said:
        return OWN, "the room's own branch is already in the base"
    return state, why


_NOTED = set()                    # the projects a gone-while-open notice was already said for, in this process


def gone_notice(root, slug):
    """The one notice for a task file the base lost while the store holds it open: once per project and process, on stderr until a notifier is
    wired at the cut-over (step 9). It names the project; it stops nothing."""
    if root not in _NOTED:
        _NOTED.add(root)
        import sys
        print("taskdone: the base branch of %s has lost task %s that the task store holds open: a reader still asks the base (UNKNOWN, nothing is stopped)"
              % (root, slug), file=sys.stderr)


def task_done_state(root, slug, run, base_cmd, branch="", notice=None):
    """`(state, why)` for task `slug` in the repository at `root`. `run(script)` returns the script's stdout, or None
    when it could not be run. A name that is not a task slug, or a probe that failed, is UNKNOWN. `notice(root, slug)` (default `gone_notice`)
    is called when the base lost the file while the store holds it open."""
    if not is_task_slug(slug) or not root:
        return UNKNOWN, ""
    try:
        said = run(task_probe_script(base_cmd, root, slug, branch))
        if gone_while_open(said):
            (notice or gone_notice)(str(root), slug)
        return task_verdict(said)
    except Exception:                                            # noqa: BLE001 - a probe that fails stops nothing
        return UNKNOWN, ""


def task_sentence(project, task, why, state=DONE):
    """The one refusal text every start/resume path gives."""
    if state == REJECTED:
        return "task %s was rejected on the base branch of %s (%s): no room is started or continued on it" % (task, project, why)
    return "task %s is already done on the base branch of %s (%s): no room is started or continued on it" % (task, project, why)


__all__ = ["CLOSED", "DONE", "OPEN", "OWN", "REJECTED", "UNKNOWN", "gone_notice", "gone_while_open", "is_task_slug", "task_probe_script", "task_sentence", "task_done_state", "task_verdict"]
