"""`rigcore.panel.taskrelations` - how a task file relates to rooms and to other tasks: the admission checks before a room starts or is
resumed, the task id of a branch, the facts of a task file, prerequisites, parents and the evidence paths a room may touch.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). Review-server's own globals are
reached lazily through `_legacy_panel`, inside a function body."""

import os
import re

import rigcore.common.filestore as _fs
import rigcore.common.taskfile as _taskfile
import rigcore.panel.rooms as _rooms
import rigcore.panel.taskclose as _taskclose
from rigcore import _legacy_panel


# rig-panel-2026-09-27: the review list said nothing about why a card waits or what its task is about,
# and drew no relation between tasks - clauses 01/02/05 of "the review list says where a task stands and
# how tasks relate". These helpers are the shared source both the review list and the tasks tree read:
# a task's own docs/TASKS file (its `parent:`/`depends_on:`/`blocked_on:` fields and its own first
# sentence), the id-suffix fallback when a file states no parent, and the one-line reason a card waits,
# read off the same taxonomy rig-room-analysis's `merge_why`/`verdict_why` already compute for /dash.
TASK_ID_SUFFIX = re.compile(r"^(.*-\d+)[a-z]$")


def resolve_task_file(project, title):
    """(slug, path, closed) when `title` is exactly a docs/TASKS file's slug in this project.

    Only a panel dispatch names its task this way (`task_file_of()`'s own finding, restated here for
    the review list): `dispatch_task()` tags the room with the task's own filename, so a title that
    matches a real file is trustworthy and a title that does not (a Telegram-origin room's free-text
    objective) is simply not a task file - never guessed at.
    """
    if not project or not title or "/" in title or ".." in title:
        return "", "", False
    base = os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS")
    open_path = os.path.join(base, title + ".md")
    if os.path.isfile(open_path):
        return title, open_path, False
    done_path = os.path.join(base, "done", title + ".md")
    if os.path.isfile(done_path):
        return title, done_path, True
    return "", "", False


def project_task_ids(project):
    """Every task id this project's docs/TASKS holds, open or done - the set a suffix-inferred parent
    is checked against, so `pie-js-15a` only nests under `pie-js-15` when that task really exists."""
    def produce():
        base = os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS")
        ids = set()
        for folder in (base, os.path.join(base, "done")):
            ids.update(name[:-3] for name in _fs.names(folder, ".md"))
        return ids
    return _legacy_panel.cached("project_task_ids:%s" % project, 120, produce)


def task_id_from_branch(project, branch):
    """The task id a `task/<project-slug>-<task-id>-<cid8>` branch names, when this project's own
    docs/TASKS actually holds a file that starts with it - "" for anything else, including a branch
    this rig did not name itself."""
    m = _legacy_panel.BRANCH_TASK_RE.match(str(branch or ""))
    if not m:
        return ""
    body = m.group(1)
    proj_slug = re.sub(r"[^a-z0-9]+", "-", str(project or "").lower()).strip("-")[:24]
    if proj_slug and body.startswith(proj_slug + "-"):
        body = body[len(proj_slug) + 1:]
    if not body:
        return ""
    ids = project_task_ids(project) or set()
    if body in ids:
        return body
    for candidate in sorted(ids):
        if candidate.startswith(body):
            return candidate
    return ""


def task_file_facts(path):
    """(about, parent, depends_on, blocked_on, acceptance) read straight out of a docs/TASKS file: the
    frontmatter fields verbatim, and the body's own first sentence once the heading line is out of the
    way - the same "what is this about" a person reads first when they open the file themselves.

    rig-panel-2026-09-27 follow-up: this used to read `parent:`/`depends_on:`/`blocked_on:` with three
    single-line regexes, which is exactly what `acceptance:` never is - task files write it as a folded
    multi-line quoted string (`acceptance: "line one\\n  line two"`). `task_detail()` already parses the
    same frontmatter with `yaml.safe_load` for this reason; doing the same here, once, is what lets the
    card show an acceptance line at all instead of a regex silently returning "".
    """
    empty = {"about": "", "parent": "", "depends_on": "", "carried_from": "", "blocked_on": "", "kind": "", "acceptance": "",
             "severity": "", "assumptions": [],
             "boxes": 0, "todo": 0}
    text = _fs.read_text(path, 20000, None)
    if text is None:
        return empty
    meta, body = _taskfile.parse(text)
    body = re.sub(r"^#{1,6}\s.*$", "", body, flags=re.M)
    words = " ".join(body.split())
    about = (re.split(r"(?<=[.!?])\s+", words)[0] if words else "")[:600]      # the pages cut it at a word, never here mid-word
    flat = _taskfile.flat(meta)
    field = lambda key: flat.get(key, "").strip()
    # the scout's `assumptions:` (a list of "point -> default"); the panel shows them as `Припущення: ...`
    given = meta.get("assumptions")
    assumptions = [" ".join(str(a).split()) for a in given if str(a).strip()] if isinstance(given, list) \
        else ([" ".join(given.split())] if isinstance(given, str) and given.strip() else [])
    return {"about": about, "parent": field("parent"), "depends_on": field("depends_on"), "carried_from": field("carried_from"),
            "blocked_on": field("blocked_on"), "kind": field("kind"), "acceptance": field("acceptance"),
            "severity": field("severity"), "assumptions": assumptions,
            # rig-panel-2026-09-27-tasks-that-need-a-person: the same "a checklist with nothing left"
            # count `dash_tasks()` already computes off its own (longer) body read - added here too so
            # the review list's own cards (attach_task_relations(), which reads through this function,
            # not dash_tasks()'s) can classify "wants a verdict" the same way.
            "boxes": body.count("- ["), "todo": body.count("- [ ]")}


def unmerged_prereq(project, ref):
    """rig-panel-2026-09-27 clause 3: the task id a card's own `parent_task`/`depends_on` names,
    when docs/TASKS still holds it open - "" once it is merged (closed into `done/` - rig-panel-34
    moves a file there only on a recorded outcome plus a review verdict, so "closed" already means
    "landed") or it does not resolve to a real file at all. A card with this set says "зливати
    після <task>"; the merge button warns rather than refuses - the owner asked for a nudge, not a
    lock, so a real reason to go out of order (a hotfix) is never blocked by this."""
    if not ref:
        return ""
    slug, _path, closed = resolve_task_file(project, ref)
    return "" if (not slug or closed) else slug


def infer_parent(project, task_id):
    """The base task an id's own letter suffix names, when that base really has a file - drawn lighter
    than a stated `parent:`, never instead of asking for one."""
    m = TASK_ID_SUFFIX.match(task_id or "")
    if not m:
        return ""
    base = m.group(1)
    return base if base in project_task_ids(project) else ""


def attach_task_relations(card, project):
    """What clause 02/05 need on every card: its task file (if this room names a real one), the task's
    own words, and its place in the parent/child tree - stated or inferred, and which of the two."""
    slug, path, closed = resolve_task_file(project, card.get("title") or "")
    card["task"] = slug
    card["task_closed"] = closed
    card["project"] = project
    facts = task_file_facts(path) if slug else {}
    card["about"] = (facts.get("about") if slug else "") or card.get("summary") or ""
    stated_parent = facts.get("parent") or ""
    inferred_parent = "" if (not slug or stated_parent) else infer_parent(project, slug)
    card["parent_task"] = stated_parent or inferred_parent
    card["parent_inferred"] = bool(inferred_parent and not stated_parent)
    card["depends_on"] = facts.get("depends_on") or ""
    card["blocked_on"] = facts.get("blocked_on") or ""
    card["assumptions"] = facts.get("assumptions") or []
    # rig-panel-2026-09-27 follow-up: the review list's card showed the verdict and the findings but
    # never what the task was actually asking for - the operator had to hold the acceptance line in
    # their head from having read the task file separately, or not at all.
    card["acceptance"] = facts.get("acceptance") or ""
    # rig-panel-2026-09-27-tasks-that-need-a-person: the same two facts `dash_tasks()` already computes
    # for the /tasks page, read the same way here so `taskStatus()` (panel.js) classifies a card the
    # review list shows exactly the way a /tasks row does - "потребує тебе" must not depend on which
    # page happens to be open.
    card["boxes"] = int(facts.get("boxes") or 0)
    card["todo"] = int(facts.get("todo") or 0)
    card["owner_hold"] = _rooms.task_cause_fields(project, slug, (_taskclose.task_file_facts_raw_front_matter(project, slug)[0] or {}).get("cleared_on"), {})[0] if slug else None


__all__ = ['TASK_ID_SUFFIX', 'attach_task_relations', 'infer_parent', 'project_task_ids', 'resolve_task_file', 'task_file_facts', 'task_id_from_branch', 'unmerged_prereq']
