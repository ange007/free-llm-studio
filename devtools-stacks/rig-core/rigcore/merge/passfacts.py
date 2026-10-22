"""`rigcore.merge.passfacts` - what one auto-merge pass needs to know about a project's branches, read in ONE shell call per
project instead of one per room (a call costs 1-4 s on a busy canvas; 24-27 head reads plus the rows that could never merge
used the pass's whole 120 s budget, 2026-10-18).

Pure: it builds the probe script, reads its output, and holds the pass-scoped head cache. The caller makes the call (the bridge's
own `oh_post`) so a test can stub the one place the canvas is reached. The cache is thread-local and exists only between
`begin_pass()` and `end_pass()`: another thread, or any later moment, reads the branch live."""
import shlex
import threading

import rigcore.common.places as _places
import rigcore.common.taskdone as _taskdone
from rigcore import git as _git

_pass = threading.local()
HEADS_END = "@@HEADS_END"


def row_over_why(row):
    """"" while a room's record leaves an automatic merge possible, else why not: its card is over (merged, closed, retired),
    it was parked or abandoned, it reviews another room, or it has no branch. Records only: no call."""
    row = row or {}
    why = _places.ended_reason(row)
    if why:
        return why
    for key in ("parked", "abandoned", "review_of"):
        if row.get(key):
            return "the room is %s" % key
    if not row.get("branch"):
        return "the room has no branch"
    return ""


def branches_probe(project_root, items):
    """The shell script for one project: every local branch with its short head (`@@HEADS` ... `@@HEADS_END`, one `name sha`
    per line), then, per `(task slug, branch)` in `items`, `@@T<n>` and the same `TASKFILE:`/`BRANCH:merged` lines
    `common.taskdone` reads. `git for-each-ref` abbreviates as `rev-parse --short` does, so a head read here is the head
    `merge_ask_key` would have read."""
    lines = ["git -C %s for-each-ref --format='%%(refname:short) %%(objectname:short)' refs/heads/ 2>/dev/null | sed 's/^/@@H /'"
             % shlex.quote(project_root), "echo %s" % HEADS_END]
    base = _git.base_branch_cmd(project_root)
    for n, (slug, branch) in enumerate(items):
        lines.append("echo @@T%d" % n)
        lines.append(_taskdone.task_probe_script(base, project_root, slug, branch))
    return "\n".join(lines) + "\n"


def parse_probe(out, items):
    """`(heads, dead)` from a probe's output. `heads` is `{branch: short sha}`, or None when the listing did not complete (the
    caller then reads each branch live). `dead` is `{index into items: why}` for the rooms whose task file is under
    docs/TASKS/done/ (or gone from docs/TASKS/) on the base branch, or whose branch the base already contains."""
    heads, section, said, finished = {}, None, {}, False
    for line in str(out or "").splitlines():
        line = line.strip()
        if line.startswith("@@H "):
            parts = line[4:].split()
            if len(parts) == 2:
                heads[parts[0]] = parts[1]
        elif line == HEADS_END:
            finished = True
        elif line.startswith("@@T") and line[3:].isdigit():
            section = int(line[3:])
            said[section] = ""
        elif section is not None:
            said[section] += line + "\n"
    dead = {}
    for n in range(len(items)):
        state, why = _taskdone.task_verdict(said.get(n, ""))
        if state in _taskdone.CLOSED + (_taskdone.OWN,):
            dead[n] = why
    return (heads if finished else None), dead


def begin_pass():
    _pass.heads = {}


def end_pass():
    _pass.heads = None


def remember(project, heads):
    """Keep `{branch: sha}` for `project` for the rest of this pass (None, or no pass running: nothing is kept)."""
    if heads is not None and getattr(_pass, "heads", None) is not None:
        _pass.heads[project] = dict(heads)


def cached_head(project, branch):
    """The head read this pass for `branch` of `project`: a short sha, "" for a branch the listing does not hold, None when
    nothing was read for the project (no pass running, or its probe failed) - the caller reads it live."""
    known = (getattr(_pass, "heads", None) or {}).get(project)
    if known is None:
        return None
    return known.get(branch, "")
