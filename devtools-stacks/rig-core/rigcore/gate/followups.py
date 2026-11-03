"""`rigcore.gate.followups` - a stage that leaves a named follow-up no task carries says so on the card (task rig-gate-2026-11-02-a-library-merges-with-a-build-that-does-not-build).

efi's stage s4 left `src/utils/index.ts` importing what it had deleted and named the debt in its own spec (`FOLLOW_UPS = ['utils/index.ts']`, "reports
TS2305 until the next stage edits it"); the next stage was never filed and the library stayed broken. A spec the branch changes that declares a
`FOLLOW_UPS = [...]` list is read; a file in it that no task file of the project (`docs/TASKS/*.md`, `docs/TASKS/proposed/*.md`) names is "unfiled".
The gate records the list on the goal record (`test_follow_ups`); the merge card says it (`merge.policy`). Reading only, and unknown is silent: a
probe that fails reports nothing.
"""
import re
import shlex

import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.taskfile as _taskfile
import rigcore.gate.rounds as _rounds
from rigcore import canvas as _canvas
from rigcore import common as _common
from rigcore import git as _git

_DECL = re.compile(r"FOLLOW_UPS\s*(?::[^=\n]+)?=\s*\[([^\]]*)\]")
_QUOTED = re.compile(r"""['"]([^'"\n]+)['"]""")
MARK = "@@@TASKS"
MAX_FILES = 40


def declared(text):
    """The file names in every `FOLLOW_UPS = [...]` of `text`, in order, once each."""
    found = []
    for block in _DECL.findall(str(text or "")):
        for name in _QUOTED.findall(block):
            if name.strip() and name.strip() not in found:
                found.append(name.strip())
    return found


def unfiled(files, task_text):
    """The `files` no task text names (the path as written, or the whole text carries it)."""
    return [f for f in files if f not in str(task_text or "")]


def unfiled_follow_ups(project, branch, changed, task=""):
    """The follow-up files the branch's changed specs declare that no open or proposed task of `project` names. The room's own task file (`task`)
    does not count: it is the stage that leaves them. [] when there are none, or when the probe fails."""
    specs = [p for p in changed or () if _rounds.is_test_path(p)][:MAX_FILES]
    if not specs or not branch:
        return []
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    # the task files are read as the project keeps them (`taskfile.rev_sh`: the base branch, or the store once cut over), never from a checkout
    probe = (_git.base_branch_cmd(root) + "R=%s; " % shlex.quote(root) + _taskfile.rev_sh(root)
             + 'git -C "$R" grep -h -E "FOLLOW_UPS" %s -- %s 2>/dev/null; echo %s; ' % (shlex.quote(str(branch)), " ".join(shlex.quote(p) for p in specs), MARK)
             + 'for p in $([ -n "$TREV_OK" ] && git -C "$R" ls-tree -r --name-only "$TREV" docs/TASKS/ 2>/dev/null | grep -E "^docs/TASKS/(proposed/)?[^/]+[.]md$"); do '
             + '[ "$(basename "$p" .md)" != %s ] && git -C "$R" show "$TREV:$p" 2>/dev/null; done' % shlex.quote(str(task or "-")))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": probe, "timeout": 60}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("followups:", "not read for %s: %s" % (project, str(e)[:80]))
        return []
    said = str(out.get("stdout") or out.get("output") or "")
    found_in, _sep, tasks = said.partition(MARK)
    if not _sep:
        return []
    return unfiled(declared(found_in), tasks)


def line_for(files):
    """The card's sentence for unfiled follow-ups ("" for none)."""
    return _i18n.t("gate.followups.unfiled", files=", ".join(files[:5])) if files else ""


__all__ = ["declared", "line_for", "unfiled", "unfiled_follow_ups"]
