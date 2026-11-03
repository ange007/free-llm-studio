"""`rigcore.gate.landing` - the gate judges a branch as it would land: merged with the current merge target, in a scratch tree.

Measured 2026-10-24 (pie-js-document-source-by-reference-s1, rooms 413ca6a2 and c6cffa54): both were refused "said done, but the run is red:
e2e 464 passed 12 failed". Six failures were the project's `.freellm/e2e-known-red`, the other six the `[wrappers]` project's "the playground
responds - run `npm run build` if this is a 404": the branch was cut before `packages/playground` was restored on `future` (0 files on the branch,
13 on the target). The run judged the old base, not the branch, and two rooms' work was blocked by what the target no longer had.

`build_landing` answers per project, in one canvas shell call; nothing is written to any ref, to the room's tree or to the canonical checkout:
 - `current`: the target head is already in the branch - the room's own tree is what would land and is measured as before, at no cost;
 - `made`: `git merge-tree --write-tree` merges cleanly, `git commit-tree` makes the merge commit (no ref names it) and a detached worktree of it
   stands at `.worktrees/_<cid7>/<leaf>`: the tree the gate's runs use (`key`) and the commit its manifests and `.freellm` lists are read from (`ref`);
 - `conflict`: the branch does not merge into the target - the run is not measured, and the conflict goes the merge's own way: `conflicts[project]`,
   in nobody's hand (`note_landing_conflict`), so `cause.open_merge_conflicts` gives the room its reconcile round;
 - `failed`/`skipped` (or no answer): the room's own tree is measured as before, and the log says why.

The scratch tree gets no node_modules: sk-run mounts the package's shared volume read-only, as for a room tree that links to it, so a merge costs no
install. Only when sk-run refuses because the tree's lock is not the one that volume was installed from (`NEEDS_INSTALL`) is `install_deps` run in the
scratch tree, once (`run_in_tree`; sk-run seeds it from its lock-keyed cache when it can). `release_landing` removes the tree after the gate's runs.

The key is `_` and the room id's first seven characters: eight characters, the length sk-run keys a tree's test database by (`kontrl_test__413ca6a`),
so two rooms never share one. `_` because no conversation id starts with it (sk-run takes a short room key as a prefix of the tree directories) and
because a tree whose key starts with `_` is the rig's own scratch tree, which no sweep takes for a room's (`panel.roomstops._room_of_tree`,
`rig-worktree-gc`, `rig-tree-skeletons`, `sk-worktree gc`).
"""
import shlex

import rigcore.actions.result as _result
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.taskconflict as _taskconflict
import rigcore.common.taskdone as _taskdone
import rigcore.gate.base as _base
from rigcore import canvas as _canvas
from rigcore import common as _common
from rigcore import git as _git
from rigcore import onbase as _onbase
from rigcore import records as _records
from rigcore import serverkit as _serverkit

KEY_PREFIX = "_"
NEEDS_INSTALL = "Run install_deps"          # sk-run's refusal of a tree whose lock is not the one its dependencies were installed from
INSTALL_TIMEOUT_S = 1500
BUSY_MIN = 120                              # a scratch tree younger than this is another gate pass's (one app's whole run is under 2 h): not taken from it
SCRIPT = r'''R=@R@; B=@B@; T=@T@; msg=@M@
@BASE@
@TASKS@
h=$(git -C "$R" rev-parse --verify -q "refs/heads/$B^{commit}") || { echo "RIG_LAND:skipped:no branch $B"; exit 0; }
t=$(git -C "$R" rev-parse --verify -q "refs/heads/$BASE^{commit}") || { echo "RIG_LAND:skipped:no target branch $BASE"; exit 0; }
echo "RIG_LAND_HEADS:$t:$(git -C "$R" rev-parse --short "$h"):$(git -C "$R" rev-parse --short "$t"):$BASE"
git -C "$R" merge-base --is-ancestor "$t" "$h" && { echo RIG_LAND:current; exit 0; }
out=$(git -C "$R" merge-tree --write-tree --name-only --no-messages "$h" "$t" 2>&1); rc=$?
tree=$(echo "$out" | head -n 1)
if [ $rc -eq 1 ]; then
  cf=$(echo "$out" | tail -n +2 | grep -v '^$')
  # only task files conflict (`common.taskconflict`): the target's copy of them, and the merge goes on
  if rig_tasks_only $cf && tree=$(rig_base_tree "$R" "$tree" "$t" $cf); then echo "$cf" | sed 's/^/RIG_LAND_TASKFILE:/'
  else echo "$cf" | sed 's/^/RIG_LAND_FILE:/'; echo RIG_LAND:conflict; exit 0; fi
elif [ $rc -ne 0 ]; then echo "RIG_LAND:failed:merge-tree: $(echo "$out" | tail -n 1)"; exit 0; fi
c=$(git -C "$R" -c user.name=agent -c user.email=agent@local commit-tree "$tree" -p "$h" -p "$t" -m "$msg") \
  || { echo "RIG_LAND:failed:commit-tree"; exit 0; }
if [ -e "$T" ]; then
  [ -n "$(find "$T/.git" -maxdepth 0 -mmin -@BUSY@ 2>/dev/null)" ] && { echo "RIG_LAND:busy:another gate pass measures in $T"; exit 0; }
  echo RIG_LAND:leftover; exit 0
fi
mkdir -p "$(dirname "$T")"
out=$(git -C "$R" worktree add -f --detach "$T" "$c" 2>&1) || { echo "RIG_LAND:failed:worktree add: $(echo "$out" | tail -n 1)"; exit 0; }
echo "RIG_LAND:made:$c"'''


def landing_key(cid):
    """The sk-run tree key of room `cid`'s scratch tree: `_` and the id's first seven characters (module text: why eight, why `_`)."""
    return KEY_PREFIX + str(cid or "").replace("-", "")[:7]


def landing_path(cid, project):
    """Where the scratch tree of `project` stands: `<CANON_ROOT>/.worktrees/_<cid7>/<leaf>`, the layout every room tree has."""
    return _records.tree_checkout("%s/.worktrees/%s" % (_config.CANON_ROOT.rstrip("/"), landing_key(cid)), project)


def landing_script(repo, branch, tree, task=""):
    """Shell text that builds the merge of `branch` with the project's merge target (`git.base_branch_cmd`) as a detached tree at `tree`. It prints
    `RIG_LAND_HEADS:<target sha>:<branch short>:<target short>:<target name>`, then `RIG_LAND:<state>` (`current`, `made:<commit>`, `conflict` after
    `RIG_LAND_FILE:<path>` lines, `busy:<why>` when `tree` is younger than `BUSY_MIN` (another pass measures in it), `leftover` when an older one is
    still there, `failed:<why>`, `skipped:<why>`). A conflict only in task files (`common.taskconflict`, `task` the room's own) takes the target's
    copy of them and is `made` after `RIG_LAND_TASKFILE:<path>` lines."""
    q = shlex.quote
    msg = "rig: %s as it would land (the merge gate's scratch tree, no ref names this commit)" % branch
    body = SCRIPT.replace("@R@", q(repo)).replace("@B@", q(branch)).replace("@T@", q(tree)).replace("@M@", q(msg))
    return body.replace("@BUSY@", str(BUSY_MIN)).replace("@BASE@", _git.base_branch_cmd(repo)).replace("@TASKS@", _taskconflict.shell(task))


def read_landing(text):
    """`{state, detail, files, taskfiles, target, branch_short, target_short, target_name}` of a `landing_script` answer; `state` "" when it said nothing
    readable. `taskfiles`: the task files that conflicted and took the target's copy."""
    out = {"state": "", "detail": "", "files": [], "taskfiles": [], "target": "", "branch_short": "", "target_short": "", "target_name": ""}
    for line in str(text or "").splitlines():
        if line.startswith("RIG_LAND_FILE:") and line[14:].strip():
            out["files"].append(line[14:].strip())
        elif line.startswith("RIG_LAND_TASKFILE:") and line[18:].strip():
            out["taskfiles"].append(line[18:].strip())
        elif line.startswith("RIG_LAND_HEADS:"):
            parts = line[len("RIG_LAND_HEADS:"):].split(":")
            if len(parts) >= 4:
                out.update(target=parts[0].strip(), branch_short=parts[1].strip(), target_short=parts[2].strip(), target_name=":".join(parts[3:]).strip())
        elif line.startswith("RIG_LAND:"):
            state, _sep, detail = line[len("RIG_LAND:"):].partition(":")
            out["state"], out["detail"] = state.strip(), detail.strip()
    return out


def _land_bash(script):
    try:
        got = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 300}) or {}
    except Exception as e:                                        # noqa: BLE001
        return "RIG_LAND:failed:git did not answer: %s" % str(e)[:100]
    return str(got.get("stdout") or got.get("output") or "")


def build_landing(cid, row, project):
    """The tree the gate measures `project` of room `cid` in, as `{state, key, ref, target, files, why, ...}` (`read_landing`'s fields): `made` -
    `key` the scratch tree, `ref` the merge commit; `current`, `failed`, `skipped` or "" - `key` the room's own tree, `ref` the branch; `conflict` -
    no tree (`files` named). A scratch tree left by a run that died is removed first, once."""
    row = row or {}
    branch = str(row.get("branch") or "")
    own = {"key": str(cid)[:8], "ref": branch}
    if not branch or not row.get("worktree"):
        return dict(read_landing(""), state="skipped", why="no branch or no tree of its own", **own)
    repo, tree, task = _records.project_on_host(project), landing_path(cid, project), str(row.get("task") or "")
    got = read_landing(_land_bash(landing_script(repo, branch, tree, task)))
    if got["state"] == "leftover":
        release_landing(cid, project)
        got = read_landing(_land_bash(landing_script(repo, branch, tree, task)))
    if got["taskfiles"]:
        _common.log("run:", "%s/%s: the branch conflicts with its target only in task files - the target's copy is taken (%s)"
                    % (str(cid)[:8], project, ", ".join(got["taskfiles"])[:160]))
    if got["state"] == "made" and got["detail"]:
        return dict(got, key=landing_key(cid), ref=got["detail"], why="")
    if got["state"] == "conflict":
        return dict(got, key="", ref="", why="")
    why = "" if got["state"] == "current" else (got["detail"] or got["state"] or "no readable answer")
    if why:
        _common.log("run:", "%s/%s: measured in the room's own tree - the merged tree was not built (%s)" % (str(cid)[:8], project, why[:160]))
    return dict(got, why=why, **own)


def release_landing(cid, project):
    """Take room `cid`'s scratch tree of `project` away (git's registration, then sk-run's `tree-rm` for what a run wrote as root). True when no
    registration is left."""
    return _base.remove_scratch_tree(_records.project_on_host(project), landing_path(cid, project), _onbase.app_of(project), landing_key(cid))


def is_landing_key(key):
    return str(key or "").startswith(KEY_PREFIX)


def run_in_tree(tool, args, timeout=1000):
    """`serverkit.sk_call(tool, args)` - and for a scratch tree (`args["worktree"]`) that sk-run refused because its lock is not the one the shared
    dependencies were installed from, `install_deps` in that tree once and the call again. A room's own tree is called as it is."""
    got = _serverkit.sk_call(tool, args, timeout=timeout)
    key = str(args.get("worktree") or "")
    said = str(got.get("output") or "") if isinstance(got, dict) else ""
    if not is_landing_key(key) or not any(NEEDS_INSTALL in line for line in _result.denied_lines(said)):
        return got
    _common.log("run:", "%s: the merged tree's lock is not the shared install's - installing it there once" % key)
    installed = _serverkit.sk_call("install_deps", {"app": args.get("app"), "worktree": key, "timeout": INSTALL_TIMEOUT_S},
                                   timeout=INSTALL_TIMEOUT_S + 100)
    if not isinstance(installed, dict) or installed.get("exit_code") != 0:
        return got
    return _serverkit.sk_call(tool, args, timeout=timeout)


def conflict_state(row, project, files, default="unstarted"):
    """The state a new conflict entry of `files` starts in: `taskconflict.TASK_DONE_STATE` when one of them is the task's own `done/` file and the
    task-done probe (`git.task_done_check`, the room's branch passed) confirms the task is done on the base - nothing to resolve, the task-done sweep
    closes the room -, else `default`."""
    task = str((row or {}).get("task") or "")
    if _taskconflict.kind(files, task) == _taskconflict.DONE:
        state, _why = _git.task_done_check(project, task, str((row or {}).get("branch") or ""))
        if state == _taskdone.DONE:
            return _taskconflict.TASK_DONE_STATE
    return default


def note_landing_conflict(cid, project, land):
    """The branch does not merge into its target: record it the way the merge does (`conflicts[project]`, keyed `<branch short>:<target short>` like
    `merge.conflicts.conflict_dispatch_key`), in nobody's hand (`unstarted`; `task_done` for a task done on the base: `conflict_state`) unless the merge
    already holds this very conflict. Returns the line the run carries."""
    key = "%s:%s" % (land.get("branch_short") or "?", land.get("target_short") or "?")
    files = list(land.get("files") or [])[:20]
    state = conflict_state(_records.recall_goal(cid) or {}, project, files)

    def put(fresh):
        conflicts = dict(fresh.get("conflicts") or {})
        if (conflicts.get(project) or {}).get("key") != key:
            conflicts[project] = {"key": key, "files": files, "state": state}
            fresh["conflicts"] = conflicts
        return fresh
    _records.update_goal(cid, put)
    return _i18n.t("gate.landing.conflict", target=land.get("target_name") or "?", base=str(land.get("target") or "")[:12],
                   files=", ".join(files)[:300] or "?")


def target_moved(row, project):
    """True when the run on the record was measured against a merge target head (`test_target`) that is no longer the target's head: a red verdict
    is then measured again, since what the target gained may be what the run missed. False when the record names none or git does not answer."""
    then = str((row or {}).get("test_target") or "")
    if not then or not project:
        return False
    repo = _records.project_on_host(project)
    said = _land_bash(_git.base_branch_cmd(repo) + 'echo "RIG_TARGET:$(git -C %s rev-parse --verify -q "refs/heads/$BASE")"' % shlex.quote(repo))
    now = next((line[len("RIG_TARGET:"):].strip() for line in said.splitlines() if line.startswith("RIG_TARGET:")), "")
    return bool(now) and now != then


__all__ = ["INSTALL_TIMEOUT_S", "KEY_PREFIX", "NEEDS_INSTALL", "build_landing", "conflict_state", "is_landing_key", "landing_key", "landing_path", "landing_script",
           "note_landing_conflict", "read_landing", "release_landing", "run_in_tree", "target_moved"]
