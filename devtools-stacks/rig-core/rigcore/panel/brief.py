"""`rigcore.panel.brief` - the first message a dispatched room reads: the worker brief (task, DONE WHEN, files, steps, scout assumptions), the
skills inlined into it up to a cap, and the language it is written in.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). The text is byte-stable for
one task file (a prompt-cache prefix); review-server's own globals are reached lazily through `_legacy_panel`."""

import os
import re

from rigcore import outcome as _outcome
import rigcore.common.codewhere as _codewhere
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.measure as _measure
import rigcore.common.measurement as _measurement
import rigcore.common.prompts as _prompts
import rigcore.common.taskfile as _taskfile
import rigcore.panel.settings as _settings
import rigcore.panel.worktrees as _worktrees
from rigcore import _legacy_panel
import rigcore.review.carryblock as _carryblock


CANVAS_SKILLS_DIR = os.environ.get("CANVAS_SKILLS_DIR", "/root/.openhands-canvas/skills")
CONTAINER_SKILLS_DIR = "/home/openhands/.openhands/skills"
BRIEF_SKILLS_MAX = 2
BRIEF_SKILLS_CHARS = 4000
# rig-prompts-2026-10-04 (R1): FILES says where a needed extra file goes, DONE WHEN is the check as the
# ServerKit calls the gate runs, and nothing here asks for a new task file (a room-written task file is
# dispatched as a new task).
# Owner, 2026-11-20: a sub-agent run is ONE action of the room's budget (`actionbudget.counted_actions`) whatever it does inside, and its edits are
# outside the room's own count and review trail: sub-agents explore and run tests, the room edits (its runs and tokens are kept apart on the goal record).
WORKER_BRIEF = """TASK  %(task)s in %(project)s: %(title)s
TASK FILE  %(taskfile)s%(boxes)s%(taskfile_note)s
WORKDIR  %(workdir)s%(carried)s
FILES you may change: %(files)s. Need another file? Write its path and why under `## Out of scope` in the task file. Leave that file alone.%(where)s
%(done)s
%(steps_title)s
%(steps)s
RULES
%(first_rule)s
  - Nobody answers questions: decide, write why in the task file, continue.
  - No git writes, no package installs in the terminal: the rig commits; `install_deps` installs.
  - The same command twice with the same result: change the approach.
  - Stuck after 2 different attempts: report `blocked` with the exact error and options.
  - Sub-agents (`task` tool) read, search and run tests; you make every edit.
%(finish)s"""
WORKER_STEPS_FIRST = _prompts.WORKER_STEPS_FIRST          # the steps and the assumptions are `rigcore.common.prompts`' texts: one builder for the
WORKER_STEPS_DEFAULT = _prompts.WORKER_STEPS_DEFAULT      # first room's brief and every successor's task block
WORKER_STEPS_LAST = _prompts.WORKER_STEPS_LAST


def worker_profiles():
    """worker-tool-profiles.json as a dict, {} when absent or unreadable - which keeps the old choice."""
    return _fs.read_json(_legacy_panel.WORKER_TOOL_PROFILES, {}, dict)


def task_front(path):
    """(front matter dict, title) of a docs/TASKS file. ({}, "") when it cannot be read."""
    text = _fs.read_text(path, 40000, None)
    if text is None:
        return {}, ""
    meta, body = _taskfile.parse(text)
    title = re.search(r"^#\s+(.+)$", body, re.M)
    return meta, (title.group(1).strip() if title else "")


def brief_skills(names, project, workdir):
    """The skills a worker room gets in its brief instead of by keyword: at most BRIEF_SKILLS_MAX, inlined
    while they fit in BRIEF_SKILLS_CHARS together, otherwise one line naming the file to read."""
    out, used = [], 0
    for name in list(dict.fromkeys(str(n).strip() for n in names if str(n).strip()))[:BRIEF_SKILLS_MAX]:
        candidates = [(os.path.join(_legacy_panel.PROJECTS_ROOT, project, ".agents", "skills", name, "SKILL.md"),
                       "%s/.agents/skills/%s/SKILL.md" % ((workdir or _config.canvas_project_path(project)).rstrip("/"), name)),
                      (os.path.join(CANVAS_SKILLS_DIR, name, "SKILL.md"),
                       "%s/%s/SKILL.md" % (CONTAINER_SKILLS_DIR, name))]
        for host_path, room_path in candidates:
            text = _fs.read_text(host_path, None, None)
            if text is None:
                continue
            text = _taskfile.split(text)[1].strip()          # a skill file has the same front matter as a task file
            if used + len(text) <= BRIEF_SKILLS_CHARS:
                out.append("SKILL %s" % name + _legacy_panel.NEWLINE + text)
                used += len(text)
            else:
                out.append("SKILL %s: read `%s` before the step it covers." % (name, room_path))
            break
    return (_legacy_panel.NEWLINE + _legacy_panel.NEWLINE).join(out)


def _brief_list(value):
    return _prompts.text_list(value)


def worker_brief(task, project, workdir, branch, task_path, profile_name="", boxes="", carried=""):
    """The first message of a dispatched room. Everything it says is read from the task file, the room's
    own tree and worker-tool-profiles.json, so the same inputs always give the same text."""
    carried = str(carried or "").strip()                   # what the branch already holds (`handover_note.branch_holds`), "" on an empty branch
    meta, title = task_front(task_path)
    shared = _config.canvas_project_path(project)
    leaf = str(project or "").rstrip("/").rsplit("/", 1)[-1]
    here = (workdir or shared).rstrip("/")
    mine = "%s/docs/TASKS/%s.md" % (here, task)
    taskfile, taskfile_note = mine, ""
    key = None
    if workdir and _worktrees.own_checkout(workdir, project):
        key = re.search(r"/\.worktrees/([0-9a-f]{8})", here)
        where = ("`%s` - your own checkout of `%s`%s. ServerKit: app `%s`, worktree/ref `%s`. Never "
                 "write to `%s`."
                 % (here, project, (" on branch `%s`" % branch) if branch else "", leaf,
                    key.group(1) if key else "?", shared))
        if not os.path.isfile(_config.canvas_to_host(mine, _legacy_panel.PROJECTS_ROOT)):
            taskfile = "%s/docs/TASKS/%s.md" % (shared, task)
            taskfile_note = (_legacy_panel.NEWLINE + "The task file is not in your branch yet: read it there, keep your "
                             "notes in `%s`." % mine)
    else:
        where = "`%s` - the shared checkout (no worktree was cut). Write only inside it." % here
    read_only = _prompts.read_only_kind(meta)               # a task that does not write: its room reads, and writes one report (`rigcore.common.taxonomy`)
    files = [_prompts.report_path(task)] if read_only else _brief_list(meta.get("files"))
    check = " ".join(str(meta.get("check") or "").split())
    acceptance = " ".join(str(meta.get("acceptance") or "").split())
    table = worker_profiles().get("profiles") or {}
    if _legacy_panel._prompts is not None:
        done = _legacy_panel._prompts.done_when(check, acceptance, app=leaf, worktree=key.group(1) if key else "",
                                  expect=str(meta.get("check_expect") or "").strip().lower(),
                                  carried=str(meta.get("carried_from") or "").strip())
        # A runner the room's profile does not carry is still the rig's check; say so instead of naming a
        # call the room cannot make.
        mine_tools = [t for row in table.values() if row.get("canvas_profile") == profile_name
                      for t in (row.get("serverkit") or [])]
        missing = [t for t in _legacy_panel._prompts.check_tools(check) if mine_tools and t not in mine_tools]
        if missing:
            done += _legacy_panel.NEWLINE + "  You have no %s here: the rig runs it after you stop." % ", ".join(missing)
        # the test files the check runs (a php filter found among files:/new_files:) that the room's own tree lacks and its steps do not already name: the room writes them.
        # Not for a measuring stage (it writes no test) nor for a stage the stage-0 test is carried to (that test is the stage-0 room's, merged in).
        writes_test = str(meta.get("check_expect") or "").strip().lower() != _measurement.EXPECT_MEASURES and not str(meta.get("carried_from") or "").strip()
        try:
            said = " ".join(_brief_list(meta.get("steps")))
            absent = [spec for spec in _measure.specs_of(check, files + _brief_list(meta.get("new_files")))
                      if os.path.basename(spec) not in said
                      and not os.path.isfile(_config.canvas_to_host("%s/%s" % (here, spec.lstrip("/")), _legacy_panel.PROJECTS_ROOT))] if check and not read_only and writes_test else []
        except Exception:                                      # noqa: BLE001 - an unread tree says nothing rather than something false
            absent = []
        if absent:
            done += _legacy_panel.NEWLINE + "  " + _prompts.new_test_rule(absent)
        # A library room (the `lib` profile, chosen by `dispatch.profile_for`) is not answerable for its consumers: the gate runs them.
        if profile_name and (table.get("lib") or {}).get("canvas_profile") == profile_name:
            done += _legacy_panel.NEWLINE + "  " + _legacy_panel._prompts.consumers_rule()
        outcome = _legacy_panel._prompts.OUTCOME_TOOL_NAME
    else:
        done = ("DONE WHEN: `%s` runs and reports; the new test is red by design, change no code outside it." % check
                if check and str(meta.get("check_expect") or "").strip().lower() == "runs"
                else "DONE WHEN: `%s` passes. Run it yourself before you stop." % check if check
                else "DONE WHEN: the acceptance line is met: \"%s\"" % acceptance if acceptance
                else "DONE WHEN: the task file's own acceptance section is met.")
        outcome = _outcome.OUTCOME_TOOL
    if read_only:
        done = _prompts.read_only_rule(read_only, task)
        named = _brief_list(meta.get("files"))
        if named:
            done += _legacy_panel.NEWLINE + "Files the task names (read them, do not change them): " + ", ".join("`%s`" % f for f in named)
    # the scout's defaults for what the task leaves open (`assumptions:` in the front matter; the owner may have edited
    # them): the room works to them and asks nobody
    assumed = _brief_list(meta.get("assumptions"))
    if assumed:
        done += _legacy_panel.NEWLINE + _prompts.assumptions_line(assumed)
    # the plan a strong completion wrote for this room before it started (`rigcore.roomplan`: `## Plan` in the task file), cut to a cap: the room
    # works to it and says in the task file where the code made it wrong
    # (the section `taskfile.plan_section` reads, spelled out here: tests slice this function with a bare namespace and an old `rigcore` may be loaded)
    found = re.search(r"^## Plan[ \t]*\n(.*?)(?=^## |\Z)", _fs.read_text(task_path, 40000, None) or "", re.M | re.S)
    plan = _prompts.runnable_text(found.group(1).strip()[:4200], key.group(1) if key else "") if found else ""
    if plan:
        done += (_legacy_panel.NEWLINE + ("PLAN OF THE WHOLE TASK (written by a stronger model before the first room; the branch already holds part of it, "
                                           "see above: do what it does not have, and where the code shows the plan wrong, say so in the task file and do what the code needs):"
                                           if carried else
                                           "PLAN (written for you by a stronger model before you started; follow it, and where the code shows it wrong, "
                                           "say so in the task file and do what the code needs):") + _legacy_panel.NEWLINE + plan)
    steps = _prompts.worker_steps(meta.get("steps"), bool(read_only), worktree=key.group(1) if key else "")
    # WHERE: the lines where the names this brief and its task file talk about are defined in the room's own tree, asked of code-index
    # once (`rigcore.common.codewhere`): a room searched for a name its brief had named in 1031 of 2113 searches (2026-10-23). The first
    # message survives every condensation, so the room can go back to a range instead of searching again. "" when the tool is not there.
    body = _taskfile.parse(_fs.read_text(task_path, 40000, None) or "")[1]
    located = _codewhere.block(_config.canvas_to_host(here, _legacy_panel.PROJECTS_ROOT), files,
                               [title, plan] + steps + ["; ".join(assumed), body],
                               _codewhere.binary_for(_legacy_panel.PROJECTS_ROOT, _config.rig_setting("CODE_INDEX_BIN", "")),
                               room_binary=_config.canvas_project_path() + "/.tools/code-index")
    brief = WORKER_BRIEF % {
        "task": task, "project": project, "title": title or task, "taskfile": taskfile, "boxes": boxes,
        "taskfile_note": taskfile_note, "workdir": where,
        "carried": (_legacy_panel.NEWLINE + carried) if carried else "",
        "steps_title": ("STEPS OF THE WHOLE TASK (the branch already holds part of them: check a step against the branch before you do it):"
                        if carried else "STEPS:"),
        "files": ", ".join("`%s`" % f for f in files) if files else "only those the task file names",
        "where": (_legacy_panel.NEWLINE + located) if located else "",
        "done": done, "first_rule": _prompts.worker_first_rule(bool(read_only)), "finish": _prompts.worker_finish(outcome, bool(read_only)),
        "steps": _legacy_panel.NEWLINE.join("  %d. %s" % (n, s) for n, s in enumerate(steps, 1))}
    profile_skills = [s for row in table.values() if row.get("canvas_profile") == profile_name
                      for s in (row.get("skills") or [])]
    skills = brief_skills(_brief_list(meta.get("skills")) + profile_skills, project, workdir)
    return brief + ((_legacy_panel.NEWLINE + _legacy_panel.NEWLINE + skills) if skills else "")


def outcome_marks(task_path):
    """What a task file says about the work, to be kept on the goal record of the room that does it, next to its outcome: `complexity`, its
    one-sentence `complexity_why` and whether it was `planned` (`rigcore.roomplan`), so the ratings can be checked against what the rooms achieved
    later. `{}` when the file says nothing of it or cannot be read."""
    text = _fs.read_text(task_path, 40000, None)
    if text is None:
        return {}
    marks = {"complexity": _taskfile.field(text, "complexity").lower(), "complexity_why": _taskfile.field(text, "complexity_why")[:240],
             "planned": bool(_taskfile.plan_section(text) and _taskfile.field(text, "planned"))}
    return {key: value for key, value in marks.items() if value}


def brief_language():
    """The language line a dispatched brief carries, or "" when this rig has not named one.

    `DEFAULT_LANG` in /etc/rig.conf, used only where nobody writes into the room; a person who does is
    answered in their own language. Appended after the brief's %-substitution, never inside it: a `%` in
    the value would otherwise be read as a format code.
    """
    want = _settings.rig_conf_get("DEFAULT_LANG").strip()
    if not want:
        return ""
    heading = " The heading `## Потрібно більше даних` also counts." if want.lower() == "uk" else ""
    return (_legacy_panel.NEWLINE + _legacy_panel.NEWLINE + "LANGUAGE: notes in " + want + "; answer a person in their own language."
            + heading + _legacy_panel.NEWLINE)


def carried_acceptance(source):
    """The paragraph a dispatched room reads after the findings carried from the earlier attempt `source`: the one concrete
    blocker that attempt left open, and the command that proves it on this head (`review.carryblock.acceptance_note`).

    studio-room-check-evidence (the room audit of 2026-11-29): an overlay retry was dispatched over broad green checks while
    the required caller a finding named had never been changed on any head - the retry was told the findings, and nothing of
    what closing them was measured by. "" when the source record names no blocker, or no check that could prove it: no command
    is invented where the record names none.
    """
    note = _carryblock.acceptance_note(source or {})
    return "\n\n" + note if note else ""


__all__ = ['BRIEF_SKILLS_CHARS', 'BRIEF_SKILLS_MAX', 'CANVAS_SKILLS_DIR', 'CONTAINER_SKILLS_DIR', 'WORKER_BRIEF', 'WORKER_STEPS_DEFAULT', 'WORKER_STEPS_FIRST', 'WORKER_STEPS_LAST', '_brief_list', 'brief_language', 'brief_skills', 'carried_acceptance', 'outcome_marks', 'task_front', 'worker_brief', 'worker_profiles']
