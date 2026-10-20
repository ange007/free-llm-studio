"""`rigcore.audit.migrate` - One-time: map the old marks to causes (`room-outcome-audit --migrate-causes`).

Retry by cause, not by timer (docs/research/2026-10-15, section 9): every mark the old audit wrote (a 72 h pause for `empty`, `committed_no_writeup`, `unknown`) is mapped to
what the new rules say, DRY-RUN by default: it prints a table (task, old kind, new kind, action) and writes nothing. `--apply` backs the state file up to
`room-audit.json.bak-causes` first. It reads the mark store, not the room list. The rooms it meets have no `start_head` (none existed), so the evidence is read
conservatively: heads that survive only under an `attempt/` tag are `superseded`; heads on the live branch with an agent commit that changes a non-junk file are
`committed`; an `empty` mark whose task file was edited since is dropped; an `empty` mark with a clean look stays as empty #1 (the task is dispatchable at once, its retry
starts on the strong rung); anything unreadable is `unknown`."""
import glob
import io
import os
import re
import time

import rigcore.common.filestore as fs
import rigcore.audit.config as _config
import rigcore.audit.judge as _judge
import rigcore.audit.notices as _notices
import rigcore.audit.store as _store
import rigcore.audit.taskfacts as _taskfacts
import rigcore.audit.deps as _deps

CAUSE_WHY = _deps.CAUSE_WHY
_cause = _deps._cause
_editsig = _deps._editsig
_endfacts = _deps._endfacts
_ladder = _deps._ladder


EDIT_GRACE_S = 300          # a task file touched this soon after the mark is the mark's own bookkeeping, not an edit


def legacy_verdict(project, task, cid, value, row):
    """`(kind, why, facts)` for an old mark: what `cause.classify_end` says of the room it names, read with the evidence a room without a `start_head` has.
    The branch is the goal record's, else the naming rule's. `commits` are the branch's agent commits over the base, `heads` the recorded ones."""
    root = os.path.join(_config.PROJECTS, project)
    branches = [str(row.get("branch"))] if row.get("branch") else _taskfacts.branches_by_naming_rule(project, task, cid)
    branch = next((b for b in branches if _endfacts.resolve_commit(root, b)), branches[0] if branches else "")
    facts = _endfacts.gather_end_facts(root, branch, "", row, cid=cid, is_junk=_judge.junk_test(project), pending=False, ended_at=float(value.get("at") or 0),
                                       now=time.time())
    base = _endfacts.base_of(root)
    if facts["branch_exists"] and base and facts["commits"] is None:
        facts["commits"] = _endfacts.commits_in(root, "%s..%s" % (base, branch))      # legacy: everything the branch holds over the base, agent's only
    verdict = _cause.classify_end({}, row, facts)
    if verdict["kind"] == "empty" and not row:
        verdict = {"kind": "unknown", "why": "the goal record is gone, so no look at the tree is on record", "claim": "", "heads": []}
    return verdict["kind"], verdict["why"], dict(facts, branch=branch, claim=verdict["claim"])


def migrate_causes(apply=False):
    """Map the old marks to causes (see above). Returns 0; prints the table. `apply` writes: the state file (backed up first), the empties store, the
    parks, and the once-used `cleared_on` store seeded with every date already in the task files."""
    known = _store.load_known()
    if not known:
        _notices.say("nothing to migrate: %s reads empty or is not there" % _config.STATE)
        return 0
    if _cause is None:
        _notices.say("[!!] the cause rules did not import (%s) - nothing to migrate with" % CAUSE_WHY)
        return 1
    backup = "%s.bak-causes-%s" % (_config.STATE, time.strftime("%Y%m%dT%H%M%S", time.gmtime()))        # one per --apply: a second run never overwrites the first
    if apply:
        try:
            fs.write_json(backup, known, keep=False, ensure_ascii=False, indent=1)
        except OSError as error:
            _notices.say("[!!] could not back up %s to %s: %s - refusing to migrate" % (_config.STATE, backup, error))
            return 1
        _notices.say("backed up %s -> %s" % (_config.STATE, backup))
    told = known.setdefault("told", {})
    rows, parks, now_s = [], [], time.time()
    for task, value in sorted(list(told.items())):
        value = value if isinstance(value, dict) else {"cid": value, "at": 0, "kind": "(bare cid)"}
        old, cid, at = str(value.get("kind") or "(no kind)"), str(value.get("cid") or ""), float(value.get("at") or 0)
        project = _taskfacts.find_project_for_task(task)
        if not project:
            if not _taskfacts.project_tasks_listable():
                rows.append((task, old, "unknown", "kept: the projects root cannot be listed"))
            else:
                rows.append((task, old, "closed", "drop the mark (the task is %s)" % ("in done/" if _taskfacts.task_is_done(task) else "gone")))
                if apply:
                    told.pop(task, None)
                    (known.get("judged") or {}).pop(task, None)
            continue
        row = _judge.goal_row(cid)
        if not row:
            rows.append((task, old, "closed", "drop the mark (no goal record: nothing is left to read, so nothing can hold the task)"))
            if apply:
                told.pop(task, None)
            continue
        kind, why, facts = legacy_verdict(project, task, cid, value, row)
        path = os.path.join(_config.PROJECTS, project, "docs", "TASKS", task + ".md")
        try:
            edited = os.path.getmtime(path) > at + EDIT_GRACE_S if at else False
        except OSError:
            edited = False
        if kind in ("committed", "superseded"):
            what = "heads only under an attempt tag: the owner threw the work away" if kind == "superseded" else "agent commits that change real files: the bridge's gate decides"
            rows.append((task, old, kind, "drop the mark (%s)" % what))
            if apply:
                told.pop(task, None)
                _store.note_judged(known, task, cid, kind)
        elif kind == "empty" and edited:
            rows.append((task, old, "empty", "drop the mark (the task file was edited since: the owner's edit starts it fresh)"))
            if apply:
                told.pop(task, None)
                _store.note_judged(known, task, cid, "wrote")
        elif kind == "empty":
            lane = str(row.get("escalated_lane") or row.get("lane") or "")
            top = not _ladder.retry_lane(lane or _ladder.DEFAULT_WORK_LANE, empties=1)
            nxt = "owner" if top else "retry_rung"
            rows.append((task, old, "empty #1", ("park `empty` (the room ran on the top rung)" if top else "keep: dispatchable at once, the retry starts on the strong rung")))
            if apply:
                _editsig.observe(_config.GOAL_DIR, project, task, _editsig.file_sig(_config.PROJECTS, project, task))
                _editsig.note_empty(_config.GOAL_DIR, project, task, cid, facts.get("claim", ""), now=at or None, lane=lane or _ladder.DEFAULT_WORK_LANE)
                told[task] = {"cid": cid, "at": at, "kind": "empty", "lane": lane, "why": why[:200], "claim": facts.get("claim", "")[:200], "next": nxt}
                _store.note_judged(known, task, cid, "empty", nxt)
                if top:
                    entry = _editsig.read_sig_store(_config.GOAL_DIR).get(_editsig.sig_key(project, task)) or {}
                    _judge.park_owner(project, task, cid, str(facts.get("branch") or ""), {"park_kind": _cause.PARK_EMPTY, "why": "the room ran on the top rung and left nothing"},
                               entry, _editsig.empties_of(entry), quiet=True)
                    parks.append(task)
        else:
            rows.append((task, old, "unknown", "mark kept as unknown: re-read every pass, the owner is asked after 24 h (%s)" % why[:90]))
            if apply:
                told[task] = {"cid": cid, "at": now_s, "kind": "unknown", "ended": at, "why": why[:200], "lane": ""}      # its 24 h start NOW, not at an old date
                _store.note_judged(known, task, cid, "unknown")
    seeded = seed_cleared_dates(apply)
    _notices.say("%-52s %-22s %-10s %s" % ("task", "old kind", "new kind", "action"))
    for task, old, new, action in rows:
        _notices.say("%-52s %-22s %-10s %s" % (task[:52], old[:22], new, action))
    _notices.say("replaced/retried entries (history, no longer read as an exclusion): %d / %d" % (len(known.get("replaced") or {}), len(known.get("retried") or {})))
    _notices.say("cleared_on dates already in task files: %d (%s)" % (seeded, "seeded with the day each always had" if apply else "would be seeded with the day each always had"))
    if apply:
        _store.save(known)
        if parks:                                                    # ONE notice for the whole migration, not one per task
            _notices.tell("*The old audit marks were mapped to causes.* %d task(s) now wait for you (parked, with the reason on the card): %s." % (len(parks), ", ".join(parks[:12])),
                 kind="room-outcome-audit:migrate-causes", severity="warning")
        _notices.say("applied: %d mark(s) mapped" % len(rows))
    else:
        _notices.say("DRY RUN: nothing was written. Run again with --apply to apply.")
    return 0


def seed_cleared_dates(apply):
    """The `cleared_on:` dates the task files already carry keep the day they always had (the end of their named day) in the once-used store, so
    installing it lifts nothing new. Returns how many dates there are; writes only with `apply`."""
    found = 0
    for depth in (1, 2, 3):
        for path in glob.glob(os.path.join(_config.PROJECTS, *(["*"] * depth), "docs", "TASKS", "*.md")):
            project = os.path.relpath(os.path.dirname(os.path.dirname(os.path.dirname(path))), _config.PROJECTS)
            if project.split(os.sep, 1)[0] == ".worktrees" or _editsig is None:
                continue
            try:
                with io.open(path, encoding="utf-8", errors="replace") as fh:
                    head = fh.read(3000)
            except OSError:
                continue
            said = re.search(r"^cleared_on:\s*(.+)$", head, re.M)
            date = _editsig.CLEARED_ON_DATE.search(said.group(1)) if said else None
            if not date:
                continue
            found += 1
            if apply:
                y, m, d = (int(part) for part in date.group(1)[:10].split("-"))
                import calendar
                _editsig.seed_cleared(_config.GOAL_DIR, project, os.path.basename(path)[:-3], date.group(1), min(float(calendar.timegm((y, m, d, 23, 59, 59, 0, 0, 0))), time.time()))
    return found


__all__ = ['EDIT_GRACE_S', 'legacy_verdict', 'migrate_causes', 'seed_cleared_dates']
