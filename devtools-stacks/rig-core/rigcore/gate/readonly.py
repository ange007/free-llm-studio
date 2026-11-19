"""`rigcore.gate.readonly` - the merge gate of a READ-ONLY room (a task with `writes: false`: kinds research, review, plan, or a debug that only diagnoses).

Such a room changes no code and hands in one report file (`rigcore.common.taxonomy.report_path`). Its check is built in, not a project test:

  * the branch's diff touches ONLY the report (the room's own notes in its task file and its plan file are the rig's bookkeeping and do not count);
    any other changed path fails the gate with the paths named - the room wrote code it was told not to;
  * the report exists in the branch and holds every section of its kind (`taxonomy.report_missing`).

A room that writes (`writes` true or unstated) is untouched: `readonly_gate` answers `(None, "")` and the usual gates decide. The answer's code is `OTHER` for
a stray path, `RED` for a missing report or section, `UNMEASURED` when the branch could not be read.
"""
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.mergecode as _code
import rigcore.common.prompts as _prompts
import rigcore.common.taxonomy as _taxonomy
import rigcore.gate.check as _check
from rigcore import canvas as _canvas
from rigcore import git as _git
from rigcore import records as _records

_MARK = "===REPORT==="


def read_only_task_kind(cid, row=None):
    """The kind of the room's task when its room is report-only (`writes: false`), else "". Only a room made for a task is asked. The task file is read FRESH
    at gate time (`gate.check.task_taxonomy`: `task_facts` is kept on the first read and goes stale when the author changes `writes:` after the room began);
    the kept facts answer only when the file cannot be read now (or the room has no readable task file)."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if not (str(row.get("task") or "").strip() or str(row.get("branch") or "").startswith("task/")):
        return ""
    fresh = _check.task_taxonomy(cid, row)
    if fresh is not None:
        return str(fresh[0]) if fresh[1] is False else ""
    facts = _check.task_facts(cid, row)
    return str(facts.get("kind") or "") if facts and facts.get("writes") is False else ""


def read_branch(project, branch, report):
    """`(changed paths, report text)` of the branch against its base from one call, or `(None, None)` when the branch could not be read. The report
    text is "" when the branch holds no such file."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    script = (_git.base_branch_cmd(root) +
              "git -C \"%s\" diff --no-renames --name-only %s 2>/dev/null || echo NEMAE; echo %s; git -C \"%s\" show \"%s:%s\" 2>/dev/null; true"
              % (root, _git.diff_range(branch), _MARK, root, branch, report))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 60}) or {}
    except Exception:                                             # noqa: BLE001
        return None, None
    said = str(out.get("stdout") or out.get("output") or "")
    names, sep, text = said.partition(_MARK)
    if "NEMAE" in names or not sep:
        return None, None
    return [ln.strip() for ln in names.splitlines() if ln.strip()], text.lstrip("\n")


def report_verdict(kind, task, paths, text):
    """`(ok, why, code)` from what `read_branch` read: the pure rule, testable with no canvas. `paths` None is an unreadable branch."""
    report = _taxonomy.report_path(task)
    if paths is None:
        return False, _i18n.t("gate.readonly.unread", kind=kind, path=report), _code.UNMEASURED
    stray = _taxonomy.outside_report(paths, task, also=(_prompts.plan_path(task),))
    if stray:
        shown = ", ".join(stray[:5]) + (" (+%d)" % (len(stray) - 5) if len(stray) > 5 else "")
        return False, _i18n.t("gate.readonly.stray", kind=kind, paths=shown, path=report), _code.OTHER
    if report not in paths or not str(text or "").strip():
        return False, _i18n.t("gate.readonly.no_report", kind=kind, path=report), _code.RED
    missing = _taxonomy.report_missing(text, kind)
    if missing:
        return False, _i18n.t("gate.readonly.sections", kind=kind, path=report, sections=", ".join(missing)), _code.RED
    return True, _i18n.t("gate.readonly.ok", kind=kind, path=report), _code.GATE_OK


def readonly_gate(cid, row=None):
    """`(None, "", "")` for a room that writes; for a report-only room `(ok, why, code)` (`report_verdict`): the diff holds only the report and the report holds
    its sections. EVERY project of the room is read (`records.row_projects`): a stray path in any of them fails, the report may be in any one."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    kind = read_only_task_kind(cid, row)
    if not kind:
        return None, "", ""
    task = str(row.get("task") or _check.task_facts(cid, row).get("task") or "")
    report = _taxonomy.report_path(task)
    projects = [p for p in (_records.row_projects(row) or []) if p]
    if not projects or not row.get("branch"):
        return report_verdict(kind, task, None, None)
    paths, text = [], ""
    for project in projects:
        got, said = read_branch(project, str(row.get("branch") or ""), report)
        if got is None:
            return report_verdict(kind, task, None, None)
        paths += got
        if report in got and str(said or "").strip():
            text = said
    return report_verdict(kind, task, paths, text)


__all__ = ["read_branch", "readonly_gate", "report_verdict", "read_only_task_kind"]
