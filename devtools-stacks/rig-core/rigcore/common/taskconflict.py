"""`rigcore.common.taskconflict` - a merge conflict that is only task files is not a conflict a person or a room resolves (owner, 2026-11-03).

Measured 2026-11-03 on CT 109: of 24 conflict entries on the goal records, 8 conflicted ONLY on `docs/TASKS/<task>.md` (the rig and the room both
edited the task file: a `route:` or `## Plan` commit on the base, the room's own notes on the branch) and 3 named `docs/TASKS/done/<task>.md` (the
task was already done on the base). Every one of them went to a reconcile round, and a base that moved twice on the same file parked the task
`red_gate_same` for the owner.

The one rule, in two forms (Python for the readers of a recorded conflict, shell for the three scripts that merge):

    kind(files, task)   `TASK_FILES` when every conflicting path is under `docs/TASKS/` and none is the task's own `done/` file: the merge takes the
                        BASE's copy of those files and goes on (the gate's landing tree, the squash, the refresh of a room's branch);
                        `DONE` when one is `docs/TASKS/done/<task>.md`: the task is done on the base (confirmed by `taskdone` before anything is
                        closed) - the branch is closed by the task-done sweep, never a round or a resolver; "" for any other conflict.
    shell(task)         the shell functions `rig_task_path <path>` and `rig_tasks_only <paths...>` - the same rule, for the merge scripts.

`on()` is the switch (`lifecycle.task_file_conflicts`, default on; off restores the old behaviour: every conflict goes to a round). Pure but for
the one settings read; HOST_SAFE.
"""
import shlex

TASKS_DIR = "docs/TASKS/"
DONE_DIR = TASKS_DIR + "done/"
TASK_FILES, DONE = "task_files", "done"
SETTING = "lifecycle.task_file_conflicts"
TASK_DONE_STATE = "task_done"            # `conflicts[project].state` of a conflict on a task already done on the base: nobody's, nothing to resolve


def on():
    """True while the rule is in force (the setting; a store that cannot be read reads the default, on)."""
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(SETTING))
    except Exception:                                             # noqa: BLE001 - the default is the new behaviour
        return True


def _path_norm(path):
    text = str(path or "").replace("\\", "/").strip()
    return text[2:] if text.startswith("./") else text


def done_path(task):
    return "%s%s.md" % (DONE_DIR, task) if task else ""


def kind(files, task="", enabled=None):
    """`DONE`, `TASK_FILES` or "" for a conflict on `files` of task `task` (see the module text). "" while the rule is off (`enabled`, else `on()`).
    A caller that cannot name the task gets the careful answer: a path under `done/` is never `TASK_FILES` (it may be the task's own)."""
    paths = [p for p in (_path_norm(f) for f in files or []) if p]
    if not paths or not (on() if enabled is None else enabled):
        return ""
    if task and done_path(task) in paths:
        return DONE
    if not task and any(p.startswith(DONE_DIR) for p in paths):
        return ""
    return TASK_FILES if all(p.startswith(TASKS_DIR) for p in paths) else ""


def mechanical(entry, task="", enabled=None):
    """True when a recorded conflict (`conflicts[project]`) is nobody's to resolve: only task files (the merge takes the base's copy), or marked done
    on the base (`TASK_DONE_STATE`)."""
    entry = entry if isinstance(entry, dict) else {}
    if entry.get("state") == TASK_DONE_STATE:
        return True
    return kind(entry.get("files"), task, enabled) == TASK_FILES


# `rig_base_tree REPO TREE BASE PATHS...`: TREE (a merge-tree result) with each path at BASE's copy (removed when BASE has none), printed as a new tree
# id - a scratch index, nothing checked out. `rig_take_base TREE_DIR BASE PATHS...`: the same in a work tree whose merge is open (`git merge --no-commit`).
_COPIES = r'''rig_base_tree() {
  local _r=$1 _t=$2 _b=$3 _ix _e _p _rc; shift 3
  _ix=$(mktemp) || return 1
  GIT_INDEX_FILE=$_ix git -C "$_r" read-tree "$_t" || { rm -f "$_ix"; return 1; }
  for _p in "$@"; do
    _e=$(git -C "$_r" ls-tree "$_b" -- "$_p")
    if [ -n "$_e" ]; then printf '%s\n' "$_e" | GIT_INDEX_FILE=$_ix git -C "$_r" update-index --index-info || { rm -f "$_ix"; return 1; }
    else GIT_INDEX_FILE=$_ix git -C "$_r" update-index --force-remove -- "$_p" || { rm -f "$_ix"; return 1; }; fi
  done
  GIT_INDEX_FILE=$_ix git -C "$_r" write-tree; _rc=$?; rm -f "$_ix"; return $_rc
}
rig_take_base() {
  local _w=$1 _b=$2 _p; shift 2
  for _p in "$@"; do
    if git -C "$_w" cat-file -e "$_b:$_p" 2>/dev/null; then git -C "$_w" checkout -q "$_b" -- "$_p" || return 1
    else git -C "$_w" rm -q -f -- "$_p" >/dev/null || return 1; fi
  done
}'''


def shell(task="", enabled=None):
    """The shell functions of the rule: `rig_task_path P` is true for a path whose base copy the merge takes, `rig_tasks_only P...` for a non-empty
    list of only such paths (with the rule off both are false), and the two that take the base's copies (`rig_base_tree`, `rig_take_base`)."""
    if not (on() if enabled is None else enabled):
        return "rig_task_path() { return 1; }\nrig_tasks_only() { return 1; }\n" + _COPIES
    done = shlex.quote(done_path(task)) if task else DONE_DIR + "*"         # no task named: every done/ path is the careful "no" (`kind`)
    return ('rig_task_path() { case "$1" in %s) return 1;; %s*) return 0;; *) return 1;; esac; }\n'
            'rig_tasks_only() { [ $# -gt 0 ] || return 1; for p in "$@"; do rig_task_path "$p" || return 1; done; return 0; }\n') % (done, TASKS_DIR) + _COPIES


__all__ = ["DONE", "DONE_DIR", "SETTING", "TASKS_DIR", "TASK_DONE_STATE", "TASK_FILES", "done_path", "kind", "mechanical", "on", "shell"]
