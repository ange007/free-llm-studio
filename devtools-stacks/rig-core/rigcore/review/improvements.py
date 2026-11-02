"""`rigcore.review.improvements` - what a reviewer notices that does not block the merge, kept and filed as ONE improvement task per reviewed task.

rig-review-2026-10-22-non-blocking-findings-become-improvement-tasks. The reviewer used to report only blocker and major, and `review.anchors` dropped the rest;
useful notes (a refactor, a missing test for behaviour that was already there, readability) were thrown away. Now a reviewer may add an `improvements` list
(`brief.IMPROVEMENT_RULE`), and the landing of every round (`review.landing`) collects them here:

* `improvements_of` picks them out of a round's raw findings (the tagged `minor` items a tool call or a static answer returns, and any other non-blocking
  finding), `screen_improvements` keeps the ones that name a changed file at a line and are not about a place a finding or the arbiter's dismissal already
  covers, `merge_pending_improvements` adds them to the task's pending list (`review_improvements` on its record) by `finding_hash`, so a later round updates
  an improvement and never repeats it. An improvement may carry its fix as a `patch` (the v5 tool, the static JSON): the round that saw it judges
  it like a finding's (`review.patchapply`; with the project's `project.review_fixes` on, a small clean one is applied in the rig's commit and the item is
  marked `applied`), then the patch text is dropped from the record;
* when the task MERGES, `panel.improvefile` files the pending list as one task in the project's `docs/TASKS/proposed/` (`render_improvement_task`), after
  dropping what an improvement task already proposed, queued or rejected says (`parse_improvement_items`, `fresh_improvements`), and updates that file, not
  a second one, when the task lands more (`combine_improvement_items`). An item the rig already applied is not filed (`findings.unapplied`).

Why at the merge and not at each round: a task that is abandoned, re-planned or split leaves no improvement task behind, and the improvements of a round
that the next fix round rewrote are not filed as if they still stood. The pending list is a record of what was seen, the file is written once the work is
real. The task is a PROPOSAL (`proposed/`): the dispatcher reads only the queue, so nothing here is ever dispatched until the owner moves it there.

Pure functions, no I/O.
"""
import re

from rigcore import findings as _findings
import rigcore.review.anchors as _anchors
import rigcore.review.arbiter as _arbiter
import rigcore.common.taskfile as _taskfile

MAX_PENDING = 20                      # improvements one task keeps; the newest win
SUFFIX = "-improvements"              # the id of the improvement task: the reviewed task's id and this
GENERATED_BY = "review-improvements"  # `generated_by:` of the file: how the rig tells its own improvement tasks from any other
TITLE = "Improvements after %s"       # `panel.proposed` reads the parent from this title too (and from `parent:`)
ID_MAX = 150                          # `panel.taskedit.ID_RE`: 151 characters in all
ACCEPTANCE = ("Every improvement listed below is applied, or struck out of the list with a one-line reason; behaviour does not change, and the "
              "project's own checks are as green as before.")
ITEM = re.compile(r"^\s*(?:\d+\.|[-*])\s+`(?P<where>[^`\s]+)`\s+\((?P<kind>[a-z]+)\)\s+-\s+(?P<what>.+?)\s*$")


def improvements_of(findings):
    """The improvements among a round's raw findings, as `{kind, where, what}` (and the reviewer's `patch` when it gave one): the items a reviewer's `improvements` list became (tagged with their
    `kind`) and any finding that is not blocking (a v2 reviewer's `minor`, a static reviewer's). A finding with no text is none."""
    out = []
    for item in (findings or []):
        if not isinstance(item, dict) or not str(item.get("what") or "").strip():
            continue
        if not item.get("kind") and _anchors.finding_severity(item) in _anchors.KEEP_SEVERITIES:
            continue
        kind = str(item.get("kind") or "").strip().lower()
        out.append(dict({"kind": kind if kind in _findings.IMPROVEMENT_KINDS else "other", "where": str(item.get("where") or "").strip(),
                         "what": " ".join(str(item["what"]).split())}, **{k: item[k] for k in ("patch", "edits") if item.get(k)}))
    return out


def screen_improvements(items, diff_paths, files, dismissed=(), blocking=()):
    """`(kept, dropped)`: the improvements that may be remembered. One must name a file at a line (`path:line`), the file one of the diff (`diff_paths`) or of
    the task's `files` (`anchors.in_scope`; with `diff_paths` None nothing is out of scope), and not be about what the arbiter already dismissed for
    this task (`dismissed`, its record) or what a blocking finding of this round already says (`blocking`): the same hash, or the same place with the same words."""
    kept, dropped = [], 0
    for item in (items or []):
        where = item.get("where")
        if not _anchors.names_a_line(where) or not _anchors.in_scope(where, diff_paths, files) \
                or _arbiter.is_dismissed(item, dismissed) or _arbiter.is_dismissed(item, blocking):
            dropped += 1
        else:
            kept.append(item)
    return kept, dropped


def merge_pending_improvements(pending, items, round_no):
    """The task's pending list with `items` added, each with its `hash` (`findings.finding_hash`) and the round that saw it: an improvement seen again
    replaces the earlier one (the newest wording, its round), so a later round updates and never duplicates. At most `MAX_PENDING`, newest last."""
    by_hash = {}
    for old in (pending or []):
        if isinstance(old, dict) and old.get("hash"):
            by_hash[old["hash"]] = dict(old)
    for item in (items or []):
        digest = _findings.finding_hash(item)
        by_hash.pop(digest, None)                      # moved to the end: the newest sighting is the last
        by_hash[digest] = dict({"hash": digest, "kind": item.get("kind") or "other", "where": item.get("where") or "", "what": item.get("what") or "",
                                "round": int(round_no)}, **{k: item[k] for k in ("patch", "edits") if item.get(k)})
    return list(by_hash.values())[-MAX_PENDING:]


def to_file(pending):
    """The pending improvements an improvement task lists: every one whose patch the rig has not applied (`findings.unapplied`, `review.patchapply`)."""
    return _findings.unapplied(pending)


# ------------------------------------------------------------------------------------------------------ the task file
def improvement_task_id(parent):
    """The id of the one improvement task of the reviewed task `parent`."""
    return str(parent or "").strip()[:ID_MAX - len(SUFFIX)] + SUFFIX


def parse_improvement_items(text):
    """`[{hash, kind, where, what}]` of an improvement task's list (`render_improvement_task` writes one numbered line each); [] for a text with none."""
    out = []
    for line in str(text or "").splitlines():
        found = ITEM.match(line)
        if found:
            item = {"kind": found.group("kind"), "where": found.group("where"), "what": found.group("what")}
            out.append(dict(item, hash=_findings.finding_hash(item)))
    return out


def fresh_improvements(items, known):
    """`items` without those a task already says: `known` is the parsed list of every improvement task the project has proposed, queued or rejected (a
    rejection is a dismissal the owner made), compared as the arbiter compares a finding with its dismissals (`arbiter.is_dismissed`)."""
    return [item for item in (items or []) if not _arbiter.is_dismissed(item, known)]


def combine_improvement_items(own, fresh):
    """The list of a task's own improvement file followed by what is `fresh`: an item the file already has (the same `finding_hash`, or the same place with
    the same words, as `arbiter.is_dismissed` reads it) is replaced by the newer wording and goes last, so one improvement is one line however often it is seen."""
    out = [dict(item, hash=item.get("hash") or _findings.finding_hash(item)) for item in (own or [])]
    for item in (fresh or []):
        out = [old for old in out if not _arbiter.is_dismissed(item, [old])]
        out.append(dict(item, hash=_findings.finding_hash(item)))
    return out[-MAX_PENDING:]


def render_improvement_task(project, parent, items, date, check=""):
    """The text of the improvement task of `parent` in `project`: front matter (`parent:`, `source: review`, `severity: minor`, `generated_by:`, the files
    the improvements name, an acceptance, and `check:` - the project's own whole-suite command when the caller knows it, which is what lets the readiness
    check queue the task), the title `Improvements after <parent>`, and one numbered line per improvement: `where` (kind) - the weak spot -> the exact change."""
    files = list(dict.fromkeys(_anchors.parse_where(item.get("where"))[0] for item in items if _anchors.parse_where(item.get("where"))[0]))
    fields = [("id", improvement_task_id(parent)), ("project", project), ("source", "review"), ("severity", "minor"), ("parent", parent),
              ("files", ", ".join(files)), ("acceptance", ACCEPTANCE)] + ([("check", check)] if check else []) + [
              ("generated_by", GENERATED_BY), ("proposed_on", date)]
    body = [TITLE % parent, "",
            "%d improvement%s the reviewer of `%s` noted while it read the diff. None of them blocked the merge; this is a proposal, and the owner "
            "decides which are worth a room." % (len(items), "" if len(items) == 1 else "s", parent), "",
            "## Improvements", ""]
    body += ["%d. `%s` (%s) - %s" % (n, item.get("where") or "?", item.get("kind") or "other", " ".join(str(item.get("what") or "").split()))
             for n, item in enumerate(items, 1)]
    body += ["", "Touch only the files above, change no behaviour, and leave an item as it is when the code has moved on since the review."]
    return _taskfile.render_task(fields, "# " + "\n".join(body) + "\n")


__all__ = ["ACCEPTANCE", "GENERATED_BY", "MAX_PENDING", "SUFFIX", "TITLE", "combine_improvement_items", "to_file", "fresh_improvements", "improvement_task_id",
           "improvements_of", "merge_pending_improvements", "parse_improvement_items", "render_improvement_task", "screen_improvements"]
