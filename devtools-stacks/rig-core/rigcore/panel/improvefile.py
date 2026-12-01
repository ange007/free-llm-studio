"""`rigcore.panel.improvefile` - files a merged task's improvements as ONE task in the project's `docs/TASKS/proposed/`.

rig-review-2026-10-22-non-blocking-findings-become-improvement-tasks. The landing of a review round keeps what the reviewer noticed that does not block the
merge on the task's goal record (`review_improvements`, `rigcore.review.improvements`). Here, once the task has MERGED, that list becomes the project's task
`<task>-improvements` ("Improvements after <task>", `parent: <task>`), through the commit path the owner's panel edits, the scout and the splitter use
(`rigcore.split.commit_files`: a commit built with a scratch index, `merge --ff-only`, the owner's checkout never written by hand).

* Once the task merges, never before: a task that is abandoned, split or re-planned leaves nothing behind, and an improvement of a round the fix round rewrote
  is not filed as if it still stood. The check is the merge's own (`mergetruth.is_merged`: the merge step's flag or git's answer), over every room of the task.
* Deduplicated before it is written: against every improvement task the project has proposed, queued or REJECTED (a rejection is the owner's dismissal; an
  improvement the reviewer repeats about the same place with the same words is not asked of the owner twice) - the comparison is the arbiter's own memory of
  dismissals (`arbiter.is_dismissed`: the same hash, or the same place and words). The reviewing round already dropped what the arbiter dismissed for the task.
* Updated, not duplicated: when the task's improvement task is still proposed, the new items replace the old wording of the same improvement and are added
  to the rest, in the same file. When the owner has queued it, done it or rejected it, nothing is added: the owner has decided.
* A PROPOSAL: it is written to `proposed/`, which the dispatcher never reads (it works the queue), so nothing here is dispatched until the owner moves it
  to the queue on the Proposals page. No message goes out: the page's count says there is something to read.

The sweep (`file_improvements_once`) reads the goal records alone, like the carried-close sweep beside it, and marks each room's record
(`improvements_filed`) so a task is filed once however many times it is looked at; a refusal (the checkout is on another branch, a file has uncommitted
edits) is tried again after `RETRY_S`.
"""
import os
import time

import rigcore.common.filestore as _fs
import rigcore.common.mergetruth as _mergetruth
import rigcore.panel.improvecheck as _improvecheck
import rigcore.common.parked as _parked
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskready as _taskready
import rigcore.common.taskstore as _taskstore
from rigcore import _legacy_panel
from rigcore import records as _records
from rigcore import split as _split
import rigcore.panel.taskedit as _taskedit


class _Improvements:
    """`rigcore.review.improvements`, imported when the sweep first uses it and not when the panel loads: it brings the arbiter and the static reviewer with
    it (the gateway, the canvas, the whole review), which no other panel module needs - the panel stays light, and a host on an older release that lacks
    the module still serves its pages (the loop says why it files nothing)."""

    def __getattr__(self, name):
        import rigcore.review.improvements as module
        return getattr(module, name)


_improve = _Improvements()

AUTHOR = ("rig-review", "rig-review@rig")
EVERY = 120                    # seconds between two sweeps
RETRY_S = 600                  # a task whose filing was refused is tried again after this
SCAN_LIMIT = 400               # task files read for what is already proposed
_TRIED = {}                    # (project, task) -> when its filing was last refused


def _rel(state, task):
    return "%s/%s.md" % (_taskedit.FOLDER[state], task)


def known_improvements(root, own):
    """The parsed improvements of every improvement task the project has proposed, queued or rejected, but the file `own` (the task's own, which is updated
    in place): what the owner has not yet decided on, has queued, or has turned down."""
    found = []
    for state in (_taskedit.PROPOSED, _taskedit.REJECTED, _taskedit.QUEUE):
        folder = os.path.join(root, *_taskedit.FOLDER[state].split("/"))
        for name in _fs.names(folder, ".md")[:SCAN_LIMIT]:
            if name[:-3] != own:
                found += _improve.parse_improvement_items(_taskfile.read_task(os.path.join(folder, name), 60000)[1])
    return found


def file_improvement_task(project, task, items, date="", patch_log=()):
    """`(status, detail)` of filing `items` (the pending list of `task`) in `project`: `filed` or `updated` (detail: the commit), `exists` (the owner has
    already queued, done or rejected the task's improvement task: nothing is added), `nothing_new` (every item is already said by an improvement task of the
    project), `unchanged`, or `refused` (detail: why the commit did not go)."""
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    tid = _improve.improvement_task_id(task)
    where = _taskedit.where(root, tid)
    if any(state != _taskedit.PROPOSED for state, _path in where):
        return "exists", ", ".join(state for state, _path in where)
    own_path = os.path.join(root, *_rel(_taskedit.PROPOSED, tid).split("/"))
    own = _improve.parse_improvement_items(_taskfile.read_task(own_path, 200000)[1]) if where else []
    fresh = _improve.fresh_improvements(_improve.without_applied(items, patch_log), known_improvements(root, tid))     # what the reviewer's applied edit made is not asked of anyone
    if not fresh:
        return "nothing_new", ""
    combined = _improve.combine_improvement_items(own, fresh)
    shape = lambda items: sorted((i["hash"], i["where"], i["kind"], i["what"]) for i in items)     # noqa: E731 - the same items in another order are no change
    if own and shape(combined) == shape(own):
        return "unchanged", ""
    made = _improvecheck.improvement_check_plan(root, project, tid, _improve.without_applied(combined, patch_log))      # a test the rig can run: the files' own, or a new one - never the whole suite
    text = _improve.render_improvement_task(project, task, combined, date or time.strftime("%Y-%m-%d", time.gmtime()),
                                            made.get("check", ""), patch_log, made.get("new_files", ()))
    message = "task: %s %s by the review of %s" % (tid, "updated" if own else "proposed", task)
    open_findings = _taskready.refusals(_taskready.check_ready_text(root, text))          # the one door of the queue: a proposal is written either way, the page and the commit say what is open
    if open_findings:
        message += " (not ready for the queue: %s)" % ", ".join(item["code"] for item in open_findings)
    where_rel = _rel(_taskedit.PROPOSED, tid)
    if _taskfile.cut_over(root):                              # design C1/W1: the store is the one writer of a cut-over project
        blob = _taskstore.store_read(root, where_rel)[0]
        sha, why = _taskstore.commit_copy(root, {where_rel: (blob or _taskstore.NEW, text)}, message, rig=True, project=project)
    else:
        sha, why = _split.commit_files(root, _legacy_panel.PROJECTS_ROOT, "improvements-" + tid, {where_rel: text}, message, author=AUTHOR)
    _legacy_panel._CACHE.pop("dash_proposed", None)             # `panel.proposed.CACHE_KEY`: the Proposals page and its badge read the folder this changed
    _legacy_panel._CACHE.pop("panel_now", None)                 # `/api/now` carries the badge (`pageactions.panel_now`, 15 s warm): it must not show the count from before this
    return ("updated" if own else "filed", sha[:12]) if sha else ("refused", why[:200])


def improvements_due(rows):
    """`{(project, task): {"items", "cids"}}`: the tasks whose rooms hold unfiled improvements and of which one room has MERGED. The items of an older room come
    first, so the newest wording of an improvement wins (`combine_improvement_items`); a reviewer's room (`review_of`) holds no task."""
    groups = {}
    for row in sorted((r for r in rows or [] if isinstance(r, dict) and not r.get("review_of")), key=lambda r: str(r.get("created") or "")):
        task = str(row.get("task") or "")
        project = str(row.get("project") or (row.get("projects") or [""])[0] or "")
        if not task or not project:
            continue
        group = groups.setdefault((project, task), {"merged": False, "items": [], "cids": [], "log": []})
        group["merged"] = group["merged"] or _mergetruth.is_merged(row)
        group["log"] += list(row.get("review_patch_log") or [])
        pending = _improve.to_file(row.get("review_improvements"), row.get("review_patch_log")) if row.get("review_improvements") else []      # what the rig applied is done
        if pending and not row.get("improvements_filed"):
            group["items"] = _improve.combine_improvement_items(group["items"], pending)
            group["cids"].append(str(row.get("_cid") or ""))
    return {key: group for key, group in groups.items() if group["merged"] and group["items"]}


def file_improvements_once(now=None):
    """File what is due, from the goal records alone. Returns `{(project, task): status}` for the tasks looked at this time."""
    now = time.time() if now is None else now
    looked = {}
    for (project, task), group in improvements_due(_parked.load_rows(_legacy_panel.SNAP_DIR)).items():
        if now - _TRIED.get((project, task), 0.0) < RETRY_S:
            continue
        try:
            status, detail = file_improvement_task(project, task, group["items"], patch_log=group["log"])
        except Exception as error:                              # noqa: BLE001 - one task's trouble is not the sweep's
            status, detail = "refused", str(error)[:160]
        looked[(project, task)] = status
        if status == "refused":
            _TRIED[(project, task)] = now
            print("improvements: %s/%s: not filed: %s" % (project, task, detail), flush=True)
            continue
        _TRIED.pop((project, task), None)
        mark = {"at": now, "task": _improve.improvement_task_id(task), "status": status, "count": len(group["items"])}
        for cid in group["cids"]:
            _records.update_goal(cid, lambda row, mark=mark: row.update(improvements_filed=mark) or row, light=True)
        if status in ("filed", "updated"):
            _legacy_panel.note_action("improvement task " + status, group["cids"][-1][:8], "%s -> %s (%d improvements, commit %s)" % (
                task, mark["task"], len(group["items"]), detail))
    return looked


def improvements_loop():
    """Daemon thread, started from `review-server`'s `__main__` beside the carried-close sweep."""
    try:
        _improve.MAX_PENDING
    except Exception as error:                                  # noqa: BLE001 - a release without the review half: say so once and file nothing
        print("improvement tasks are not filed: %s" % str(error)[:160], flush=True)
        return
    while True:
        try:
            file_improvements_once()
        except Exception as error:                              # noqa: BLE001
            print("improvements: %s" % str(error)[:160], flush=True)
        time.sleep(EVERY)


__all__ = ["AUTHOR", "EVERY", "RETRY_S", "file_improvement_task", "file_improvements_once", "improvements_due", "improvements_loop", "known_improvements"]
