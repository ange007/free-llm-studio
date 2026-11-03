"""`rigcore.gate.refresh` - a task branch that went stale gets the base's repairs, so a defect the base already fixed stops holding the room.

Measured 2026-10-18 (room 3f81a39d, kontrl-e2e-61 s0): the branch was cut on 10-12 and still held `tests/Unit/Tariff/BenefitsFieldTest.php` with a
syntax error on line 96; the base repaired that file on 10-17. The task's check died loading it for six days, the room may not edit a file outside
its FILES, and nothing ever brought the base into the branch. `gate.basered` already tells this from a base that is still broken
(`same_on_base`: the file differs on the base head - the branch is STALE, there is nothing for the owner to fix).

Two entries, one effect (`refresh_branch`): the current base head is MERGED into the task branch, in the room's own tree, no rebase (the history stays).

 - `_run_check`: a red check that died loading a file outside the task's FILES, which differs on the base head (`stale_site`), refreshes the branch
   and measures the check once more on the new head;
 - `before_round`: before a red-gate fix round or a resume of a room whose branch is more than `BASE_REFRESH_BEHIND` commits behind the base and whose
   red check died in a file outside its FILES (the failure a room cannot fix; the head then moves, the check is measured again by the next gate pass).

The FULL SUITE run is not refreshed here: it judges the branch as it would land, merged with the target in a scratch tree (`gate.landing`), so what
the base repaired after the branch was cut is never charged to it and the room's branch is not touched for the run's sake (2026-10-24; this module's
`stale_run` path, which merged the base into the branch after a red run, is gone with it).

Only a clean merge lands: `git merge-tree` names the conflicts without touching the tree, and a merge that still fails is aborted - never a half-merge.
A conflict is told once (card note) and carried into the next fix round's brief (`cause.red_gate_reason`, source `base`), naming the files. The one place
a half-merge is left on purpose is `reconcile_branch`, right before that round: the room may not run `git merge`, so the rig starts it and the room only resolves the markers. Never for a
room that is working this moment (`REGATE_BUSY_STATES`, or a rig step other than the caller's own on its record): it waits, asked again after
`RETRY_S`. One attempt per (base head, branch head): the verdict is kept on the record (`base_refresh`).
"""
import shlex
import time

import rigcore.actions.result as _result
import rigcore.common.waits as _waits
import rigcore.common.config as _config
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.places as _places
import rigcore.common.taskconflict as _taskconflict
import rigcore.gate.basered as _basered
from rigcore import canvas as _canvas
from rigcore import common as _common
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import records as _records

RETRY_S = _waits.REFRESH_RETRY_S                                  # a refresh that waited (the room was working, the tree had edits) is asked again after this
WAITING = ("busy", "dirty")
FINAL = ("merged", "conflict", "marked", "failed")       # kept per (base head, branch head): not tried twice
SCRIPT = r'''t=@T@; b=@B@; h=@H@; msg=@M@; keep=@K@
@TASKS@
[ "$(git -C "$t" branch --show-current)" = "$b" ] || { echo "RIG_REFRESH:skipped:the tree does not stand on $b"; exit 0; }
git -C "$t" cat-file -e "$h^{commit}" 2>/dev/null || { echo "RIG_REFRESH:skipped:$h is not a commit of this repository"; exit 0; }
if [ "$keep" = 1 ] && git -C "$t" rev-parse -q --verify MERGE_HEAD >/dev/null 2>&1; then
  git -C "$t" -c core.quotepath=off diff --name-only --diff-filter=U | sed 's/^/RIG_REFRESH_FILE:/'; echo RIG_REFRESH:marked; exit 0   # the merge the rig started is still open
fi
git -C "$t" merge-base --is-ancestor "$h" HEAD && { echo RIG_REFRESH:current; exit 0; }
[ -z "$(git -C "$t" status --porcelain --untracked-files=no)" ] || { echo RIG_REFRESH:dirty; exit 0; }
out=$(git -C "$t" merge-tree --write-tree --name-only --no-messages HEAD "$h" 2>&1); rc=$?
if [ $rc -eq 1 ]; then
  cf=$(echo "$out" | tail -n +2 | grep -v '^$')
  if rig_tasks_only $cf; then   # only task files conflict (`common.taskconflict`): they take the base's copy and the merge is committed
    git -C "$t" -c user.name=agent -c user.email=agent@local merge --no-commit --no-ff "$h" >/dev/null 2>&1
    left=$(git -C "$t" -c core.quotepath=off diff --name-only --diff-filter=U)
    if [ -n "$left" ] && rig_tasks_only $left && rig_take_base "$t" "$h" $left \
       && git -C "$t" -c user.name=agent -c user.email=agent@local commit -q --no-edit -m "$msg (task files: the base's copy)" >/dev/null 2>&1; then
      echo "$left" | sed 's/^/RIG_REFRESH_TASKFILE:/'; echo "RIG_REFRESH:merged:$(git -C "$t" rev-parse HEAD)"; exit 0
    fi
    git -C "$t" merge --abort >/dev/null 2>&1
  fi
  if [ "$keep" = 1 ]; then   # the merge a room may not make (`deny-git-writes`): the rig starts it, the conflicted files stand marked in the tree
    git -C "$t" -c user.name=agent -c user.email=agent@local merge --no-commit --no-ff "$h" >/dev/null 2>&1
    files=$(git -C "$t" -c core.quotepath=off diff --name-only --diff-filter=U)
    if [ -n "$files" ]; then echo "$files" | sed 's/^/RIG_REFRESH_FILE:/'; echo RIG_REFRESH:marked; exit 0; fi
    git -C "$t" merge --abort >/dev/null 2>&1
  fi
  echo "$out" | tail -n +2 | grep -v '^$' | sed 's/^/RIG_REFRESH_FILE:/'; echo RIG_REFRESH:conflict; exit 0
fi
[ $rc -eq 0 ] || { echo "RIG_REFRESH:failed:merge-tree: $(echo "$out" | tail -n 1)"; exit 0; }
if out=$(git -C "$t" -c user.name=agent -c user.email=agent@local merge --no-edit -m "$msg" "$h" 2>&1); then
  echo "RIG_REFRESH:merged:$(git -C "$t" rev-parse HEAD)"
else
  git -C "$t" diff --name-only --diff-filter=U | sed 's/^/RIG_REFRESH_FILE:/'
  git -C "$t" merge --abort >/dev/null 2>&1
  [ -f "$(git -C "$t" rev-parse --git-path MERGE_HEAD)" ] && git -C "$t" reset -q --merge
  echo "RIG_REFRESH:failed:$(echo "$out" | tail -n 1)"
fi'''


def behind_max():
    return int(_config.rig_setting("BASE_REFRESH_BEHIND", "25"))


def refresh_script(root, branch, base_head, keep=False, task=""):
    """Shell text that merges `base_head` into `branch` in the tree `root` when that is clean; it prints `RIG_REFRESH:<verdict>` (`current`, `dirty`,
    `merged:<head>`, `conflict` after `RIG_REFRESH_FILE:<path>` lines, `failed:<why>`, `skipped:<why>`) and leaves no half-merge behind - except with
    `keep`: a conflict is then left in the tree as the merge the rig started (`git merge --no-commit`, the files marked), verdict `marked`. A conflict
    only in task files (`common.taskconflict`, `task` the room's own) takes the base's copy of them and is `merged` after `RIG_REFRESH_TASKFILE:` lines."""
    msg = "rig: merge the base %s into %s (the base repaired a file after this branch was cut)" % (str(base_head)[:12], branch)
    body = SCRIPT.replace("@T@", shlex.quote(root)).replace("@B@", shlex.quote(branch)).replace("@H@", shlex.quote(str(base_head)))
    return body.replace("@M@", shlex.quote(msg)).replace("@K@", "1" if keep else "0").replace("@TASKS@", _taskconflict.shell(task))


def read_verdict(text):
    """`(state, detail, files)` of a `refresh_script` answer; state "" when it said nothing readable."""
    state, detail, files = "", "", []
    for line in str(text or "").splitlines():
        if line.startswith("RIG_REFRESH_FILE:") and line[17:].strip():
            files.append(line[17:].strip())
        elif line.startswith("RIG_REFRESH:"):
            state, _sep, detail = line[len("RIG_REFRESH:"):].partition(":")
    return state, detail.strip(), files


def stale_site(project, said, files, branch):
    """The `load_site` of a red run that died loading a file OUTSIDE the task's `files` whose copy on the base head differs from the branch's (the base
    moved on: `same_on_base` False; a base that has the very same file, or git not answering, is not this), else None."""
    site = _result.load_site(said)
    if not site or not files or _basered.path_in_files(site["file"], files):
        return None
    base_head = _git.branch_head(None, project) or ""
    return site if _basered.same_on_base(project, branch, base_head, site["file"]) is False else None



def behind(project, branch, base_head):
    """How many commits the base head has that `branch` lacks; None when git could not answer."""
    if not (project and branch and base_head):
        return None
    cmd = "git -C %s rev-list --count %s..%s" % (shlex.quote(_records.project_on_host(project)), shlex.quote(branch), shlex.quote(str(base_head)))
    try:
        said = str((_canvas.oh_post("/bash/execute_bash_command", {"command": cmd, "timeout": 60}) or {}).get("stdout") or "").split()
    except Exception:                                             # noqa: BLE001
        return None
    return int(said[0]) if said and said[0].isdigit() else None


def working_now(cid, row, own=()):
    """True when the room must not be touched: its conversation is running (the rig's own busy states) or a rig step other than `own` is stamped on
    its record (a merge, a validate...), or its state could not be read."""
    try:
        if _canvas.conversation_status(cid) in _config.REGATE_BUSY_STATES:
            return True
    except Exception:                                             # noqa: BLE001
        return True
    steps = (row or {}).get("rig_step")
    others = {k: v for k, v in steps.items() if k not in own} if isinstance(steps, dict) else {}
    return _places.step_in_flight({"rig_step": others})


def refresh_due(row):
    """True when an earlier refresh waited (`busy`, `dirty`) and is due again: the gate asks before it trusts the check cached for the head."""
    mark = (row or {}).get("base_refresh")
    return isinstance(mark, dict) and mark.get("state") in WAITING and time.time() - float(mark.get("at") or 0) >= RETRY_S


def _keep(cid, mark):
    _records.update_goal(cid, lambda fresh: fresh.update(base_refresh=mark) or fresh)


def _told(prior, mark):
    return isinstance(prior, dict) and (prior.get("state"), prior.get("base_head")) == (mark["state"], mark["base_head"])


def refresh_branch(cid, row, site=None, own=(), keep=False):
    """Merge the current base head into the room's branch. Returns the verdict record `{state, base_head, head, files, file, why, at}` - `state` is
    `merged`, `conflict`, `marked` (`keep`: the conflict stands in the tree as an open merge), `current` (the base is already in), `busy`/`dirty`
    (not now), `failed` or `skipped`; "" when there is nothing to do it with.
    `site`: the file the check died in (named in the notes), `own`: rig-step kinds on the record that belong to the caller."""
    row = row or {}
    project, branch = (_records.row_projects(row) or [""])[0], str(row.get("branch") or "")
    base_head = _git.branch_head(None, project) or ""
    head = _git.branch_head(cid, project) or ""
    if not (project and branch and base_head and head and row.get("worktree")):
        return {"state": ""}
    prior = row.get("base_refresh") if isinstance(row.get("base_refresh"), dict) else {}
    if prior.get("state") in FINAL and prior.get("base_head") == base_head and prior.get("head") == head and not (keep and prior["state"] == "conflict"):
        return prior                                              # one attempt per (base head, branch head); a told conflict is still to be marked
    mark = {"state": "busy", "base_head": base_head, "head": head, "files": [], "file": (site or {}).get("file", ""), "why": "", "at": time.time()}
    if working_now(cid, row, own):
        mark["why"] = "the room is working"
        _keep(cid, mark)
        return mark
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": refresh_script(_records.task_root(cid, project), branch, base_head, keep, str(row.get("task") or "")),
                                                                "timeout": 300}) or {}
        state, detail, files = read_verdict(out.get("stdout"))
    except Exception as e:                                        # noqa: BLE001
        state, detail, files = "failed", "git did not answer: %s" % str(e)[:100], []
    if state not in ("merged", "conflict", "marked", "current", "dirty", "skipped"):
        state, detail = "failed", detail or "no readable answer"
    mark.update(state=state, why="" if state == "merged" else detail[:200], files=files[:20], at=time.time())
    if state == "merged" and detail:
        mark["head"] = detail                                     # the branch head now: the merge's own commit
    if state not in ("current", "skipped"):
        _keep(cid, mark)
    _tell(cid, prior, mark, site)
    _common.log("base:", "%s: the base %s into the branch: %s%s" % (str(cid)[:8], base_head[:12], mark["state"],
                                                                    " (%s)" % ", ".join(files[:5]) if files else ""))
    return mark


def _tell(cid, prior, mark, site):
    """One card note per verdict that changes something: the merge landed, or it conflicts (never twice for the same base head)."""
    if mark["state"] not in ("merged", "conflict") or _told(prior, mark):
        return
    where = mark.get("file") or (site or {}).get("file") or "-"
    key = "gate.refresh.merged" if mark["state"] == "merged" else "gate.refresh.conflict"
    try:
        _notify.card_note(cid, _i18n.t(key, file=where, base=str(mark["base_head"])[:12], files=", ".join(mark["files"])[:300]))
    except Exception:                                             # noqa: BLE001
        pass


def reconcile_branch(cid, row):
    """The merge a reconcile round answers, started by the rig: `refresh_branch(keep=True)` leaves the base head merging into the room's branch in the
    room's own tree (`git merge --no-commit`), the conflicted files marked. A room cannot make that merge itself (`deny-git-writes` refuses `git merge`),
    and editing its own side never clears a three-way conflict (`git merge-tree` still conflicts). The rig's commit of the room's work makes the merge
    commit only when no marker is left (`git.git_commit_task`). Returns the verdict record: `marked` (the round goes, naming `files`), `merged` (the base
    came in clean and the rig committed it: the head moved), anything else - the round waits (`busy`, `dirty`, `failed`, `skipped`: asked again by the sweep).
    A tree that holds the room's finished work, uncommitted, is committed first, as at every ending."""
    mark = refresh_branch(cid, row, keep=True)
    if mark.get("state") == "dirty":
        project = (_records.row_projects(row) or [""])[0]
        _git.git_commit_task([project], "work before reconciling with the base", cid=cid)
        mark = refresh_branch(cid, _records.recall_goal(cid) or row, keep=True)
    return mark


def before_round(cid, row):
    """The state `refresh_branch` reached ("" when nothing was tried) for a room that is about to get a fix round or a resume, when its branch is
    more than `behind_max()` commits behind the base and its red check died loading a file outside its task's FILES. On `merged` the head has moved:
    the caller sends nothing now - the check is measured again on the new head by the next gate pass."""
    row = row or {}
    files = _basered.task_files_of(row)
    site = _result.load_site(row.get("check_excerpt") or "") if row.get("check_green") is False else None
    if not site or not files or _basered.path_in_files(site["file"], files):
        return ""
    project, branch = (_records.row_projects(row) or [""])[0], str(row.get("branch") or "")
    far = behind(project, branch, _git.branch_head(None, project) or "")
    if far is None or far <= behind_max():
        return ""
    return str(refresh_branch(cid, row, site).get("state") or "")


_hooks.set_before_resume(before_round)             # `room.resume_or_push` (a lower layer) asks it through the hook


__all__ = ["before_round", "behind", "reconcile_branch", "refresh_due", "read_verdict", "refresh_branch", "refresh_script", "stale_site", "working_now"]
