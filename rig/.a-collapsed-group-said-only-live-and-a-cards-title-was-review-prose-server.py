#!/usr/bin/env python3
"""Companion to the panel.js patch of the same name: two bugs measured live on the review list.

(1) A collapsed group's summary said only "N живе" - review-server's own three groupByProject() call
sites (the review list, /tasks, /dash rooms) each counted a different, page-local vocabulary (raw
`state`, gate open/shut/not-started, the `verdict` enum). Switched to the one shared `reasonSummary()`
panel.js's companion patch adds, so all three read a card's actual reason the same short way.

(2) A fix-round room's card took its title from its own objective text - "--- Рев'ю подивилось цю
гілку й просить прав..." - because its goal record carries no `title` field at all once a review round
rewrote `objective` with its own boilerplate prefix (measured: pie-js-18's room 61d5eee1, goal record
`/opt/stacks/oh-telegram/data/run-snapshots/61d5eee1-*.goal.json` has no "title" and no "task" key,
only "branch": "task/components-pie-js-pie-js-18-switching-tool-aba-ea78bf37"). `title_of()` now tries
the room's own task tag, then the task id this rig's own branch shape names
(`task/<project-slug>-<task-id>-<cid8>`, reversed by a new `task_id_from_branch()` and checked - by
prefix, since both slugs were truncated when the branch was made - against a real docs/TASKS file the
same way `attach_task_relations()`/`resolve_task_file()` already do), before ever falling to the
objective's first sentence.

Run on devtools as root: python3 this.py [/usr/local/bin/review-server]
"""
import ast
import hashlib
import os
import sys
import tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/review-server"
BAK = PATH + ".bak-a-collapsed-group-said-only-live"
MARK = "def task_id_from_branch(project, branch):"

EDITS = [
    (
        """def title_of(row, cid):
    text = " ".join(str(row.get("title") or "").split())
    if text:
        return text[:90]
    if kind_of(row) and row.get("review_of") and (row.get("branch") or ""):""",
        """def title_of(row, cid, project=""):
    text = " ".join(str(row.get("title") or "").split())
    if text:
        return text[:90]
    # rig-panel-2026-09-27 follow-up: a continuation room's own goal record can carry no `title` at
    # all (measured: pie-js-18's fix-round room 61d5eee1) - only what dispatched it: a `task` tag when
    # the room has one, else the task id this rig's own branch shape already names
    # (`task_id_from_branch()`, below `rig_branch_name()`). Resolved and checked against a real
    # docs/TASKS file the same way `attach_task_relations()`/`resolve_task_file()` do, so a card falls
    # to its own objective text - a review round's own comment, in this case, never a task's title -
    # only when neither names a task at all.
    tagged = str(row.get("task") or "")
    if tagged and resolve_task_file(project, tagged)[0]:
        return tagged
    from_branch = task_id_from_branch(project, row.get("branch") or "")
    if from_branch:
        return from_branch
    if kind_of(row) and row.get("review_of") and (row.get("branch") or ""):""",
    ),
    (
        """        return ids
    return cached("project_task_ids:%s" % project, 120, produce)


def task_file_facts(path):""",
        """        return ids
    return cached("project_task_ids:%s" % project, 120, produce)


# rig-panel-2026-09-27 follow-up: the reverse of `rig_branch_name()` (below, `task/<project-slug>-
# <task-id>-<cid8>`), for a room whose own goal record carries no `title` at all - measured on
# pie-js-18's fix-round room 61d5eee1, whose card title fell all the way to the first sentence of its
# *objective*, which a review round had just prefixed with its own boilerplate ("--- Рев'ю подивилось
# цю гілку й просить правок."). Both slugs were truncated when the branch was made, so the match is a
# prefix against this project's real files, never an equality - `rig_branch_name` alone is not
# reversible, only checkable.
BRANCH_TASK_RE = re.compile(r"^task/(.+)-[0-9a-f]{8}$")


def task_id_from_branch(project, branch):
    \"\"\"The task id a `task/<project-slug>-<task-id>-<cid8>` branch names, when this project's own
    docs/TASKS actually holds a file that starts with it - "" for anything else, including a branch
    this rig did not name itself.\"\"\"
    m = BRANCH_TASK_RE.match(str(branch or ""))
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


def task_file_facts(path):""",
    ),
    (
        """        "title": title_of(row, cid),""",
        """        "title": title_of(row, cid, projects[0] if projects else ""),""",
    ),
    (
        """      const counts = bucketCounts(g.items.map(e => e.item), it => t(it.state));
      const summary = summaryText(counts, ["live", "working", "merged", "gone"].map(s => t(s)));""",
        """      const summary = reasonSummary(g.items.map(e => e.item));""",
    ),
    (
        """    const counts = bucketCounts(g.items.map(e => e.item),
      it => (it.room && it.room.status) ? (it.room.merge_ok ? t("gateOpen") : t("gateShut")) : t("notStarted"));
    const summary = summaryText(counts, [t("gateOpen"), t("gateShut"), t("notStarted")]);""",
        """    const summary = reasonSummary(g.items.map(e => e.item));""",
    ),
    (
        """        const counts = bucketCounts(g.items.map(e => e.item), it => t("verdict_" + it.verdict));
        const summary = summaryText(counts, Object.keys(counts));""",
        """        const summary = reasonSummary(g.items.map(e => e.item));""",
    ),
]


def main():
    text = open(PATH, encoding="utf-8").read()
    if MARK in text:
        print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest()[:8])
        return
    for old, new in EDITS:
        if text.count(old) != 1:
            sys.exit("anchor miss (%d matches): %r" % (text.count(old), old[:70]))
        text = text.replace(old, new, 1)
    ast.parse(text)
    if not os.path.exists(BAK):
        with open(PATH, encoding="utf-8") as src, open(BAK, "w", encoding="utf-8") as out:
            out.write(src.read())
    mode = os.stat(PATH).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(PATH), prefix=".review-server.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    check = open(PATH, encoding="utf-8").read()
    if check.count(MARK) != 1 or "bucketCounts(g.items.map" in check:
        sys.exit("post-install assertion failed")
    print("installed, md5 %s" % hashlib.md5(check.encode()).hexdigest()[:8])


if __name__ == "__main__":
    main()
