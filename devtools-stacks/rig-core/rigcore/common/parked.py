"""`rigcore.common.parked` - when a task stops being given to rooms, and when it is the owner's turn instead. Host-safe, no model.

Measured 2026-10-06 over 48 h: 538M prompt tokens, 14k calls, no merge from the work done in the window. Three causes live
here, one rule each, shared by the bridge (which hands a branch from room to room) and rig-autodispatch (which opens rooms):

1. A failing branch was handed on by call count, whatever the progress. pie-js-24-s15 went through 11 heirs on one branch,
   every review said "restore sticker-object.ts / sticker-tool.ts to base", the red line "97 failed | 471 passed" repeated
   across the heirs, and nobody restored anything. `should_park(chain)`: the two last rooms of a task ended with the same red
   test line, or with the same open review blocker, or the task already had `MAX_HEIRS` handovers - the next heir would
   inherit the same damage, so the task is parked for the owner instead.
2. A task whose branch is green, review-approved and unmerged got more attempts (poster-gen-01: 6, foundation-test-12: 4,
   e2e-60: 2 approved on Sep 29, then 3 that made it worse). `ready_unmerged(rows, ...)`: that branch is waiting for the
   owner's merge; the dispatcher holds the task instead of opening another room.

A park is `task-parks.json` beside the goal records (the one directory bridge and dispatcher both read): `{"<project>/<task>":
{kind, why, cid, branch, at}}`. A task file's own `cleared_on: YYYY-MM-DD` dated on or after `at` lifts it (the convention the
dispatcher already honours for audit marks), so the owner edits the file they were already reading.
"""
import calendar
import hashlib
import os
import re
import subprocess
import time

import rigcore.common.budgets as _budgets
import rigcore.common.attempts as _attempts
import rigcore.common.checkplan as _plan
import rigcore.common.cause as _cause
import rigcore.common.editsig as _editsig
import rigcore.common.filestore as _fs
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.holds as _holds
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.common.measure as _measure
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.common.redgatedue as _redgatedue
import rigcore.common.roomburn as _roomburn
import rigcore.common.runverdict as _runverdict
import rigcore.common.taskfile as _taskfile

MAX_HEIRS = _budgets.MAX_HEIRS                          # handovers of one task in its lifetime; the 4th would be the 4th inheritor of one branch
FILE = "task-parks.json"
SPLIT_PERSON = "split_person"          # the park kind of a split that ended with a person: tied to the task file's version (`task_sig`)
# The park kind of a task whose check the dispatcher measured green on the base before any work (`onbase`: done already, or it tests nothing). The
# dispatcher holds such a task on every pass and no room, base or `cleared_on` changes that answer: only an edit of the file (a stricter check) or
# closing the task does. Unparked it read "queued" on every page while it waited for nobody (pie-js-40-s1, 2026-10-19..21, its stage 2 behind it).
CHECK_GREEN = "check_green_on_base"
READY = "ready_unmerged"                 # the hold of a task whose branch is green, approved and unmerged: it waits for the owner's merge (`ready_unmerged`)
FILE_KINDS = (SPLIT_PERSON, CHECK_GREEN)   # parks tied to the file's raw content (`task_sig`): held while the file is that version, whatever `cleared_on` says
# The holds a `cleared_on` does not lift: the panel's "clear" offers nothing for them (its run gate, `panel.rungates`, and the owner's card, `panel.inbox`)
NO_CLEAR = frozenset({"held", "carried", READY, "attempts", "file", "decision", "operator_stop"} | set(FILE_KINDS))
CHAIN_LIMIT = 30
FIX_HOLD_S = 3 * 3600                  # how long a verdict that asked for changes keeps its project for the round
# What differs between two runs of the same failure and is not the failure: clock times, dates, durations.
_PARKS_NOISE = re.compile(r"\d{4}-\d\d-\d\d[t ]?[\d:.]*z?|\b\d{1,2}:\d\d(?::\d\d)?(?:\.\d+)?\b|\b\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds|m)\b", re.I)


def red_signature(line):
    """The test line of a red run with the noise taken off (`97 failed | 471 passed` stays, `12.4s` and times go). "" for no line."""
    return " ".join(_PARKS_NOISE.sub(" ", str(line or "").lower()).split())[:160]


def blockers(findings):
    """`{(where, what)}` of the open findings that block: severity `blocker`, or no severity said at all."""
    out = set()
    for item in findings or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("severity") or "blocker").lower() != "blocker":
            continue
        where = " ".join(str(item.get("where") or item.get("file") or "").split())
        what = " ".join(str(item.get("what") or item.get("text") or "").lower().split())[:90]
        if where or what:
            out.add((where.split(":")[0], what))
    return out


def chain_of(cid, load):
    """The rooms of a task, oldest first, ending at `cid`: `load(cid)` is a goal record, `inherit_of` names its predecessor."""
    rows, seen, here = [], set(), str(cid or "")
    while here and here not in seen and len(rows) < CHAIN_LIMIT:
        seen.add(here)
        row = load(here)
        if not isinstance(row, dict) or not row:
            break
        rows.append(row)
        here = str(row.get("inherit_of") or "")
    return list(reversed(rows))


_PARKS_FAILED_FILES = re.compile(r"(\d+) test files? failed", re.I)


def _parks_epoch(stamp):
    """An epoch from a number or an ISO stamp (`2026-10-04T13:28:51Z`); None when it is neither."""
    try:
        return float(stamp)
    except (TypeError, ValueError):
        pass
    try:
        return calendar.timegm(time.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def has_own_review(row):
    """True when the room was reviewed itself: a verdict of its own, or a review round recorded after the room was made. A clean-round
    heir is CARRIED the predecessor's findings and rounds (`handover.CARRY_KEYS`; its ladder is `ladder_history`), so before its own review they say nothing about it
    (live: 461f2e75, heir of 1b878ff1, review_verdict None, identical findings). An heir's bare verdict is the predecessor's too (pie-js-32-s2's
    ad90de1a: a carried `changes` started a fix round and spent the last-chance rung): only a round recorded after it was made is its own."""
    if row.get("review_verdict") and not row.get("inherit_of"):
        return True
    made = _parks_epoch(row.get("created"))
    rounds = row.get("review_rounds_history") or []
    at = _parks_epoch((rounds[-1] if rounds and isinstance(rounds[-1], dict) else {}).get("at"))
    return bool(made and at and at > made)


def failed_file_count(line):
    """N of "N test files failed to load" in a run's line; 0 when it says none."""
    found = _PARKS_FAILED_FILES.search(str(line or ""))
    return int(found.group(1)) if found else 0


def should_park(chain, base_red=None):
    """`(kind, why)` when the task must not get another heir, else None. `chain` is `chain_of` (the room about to hand over last);
    `base_red(row)` says whether a room's red run is what the BASE itself fails (`gate.basered.is_base_red`, which reads the per-head base-failures
    store; None: nothing is known of the base). Kinds: `same_red`, `same_blocker`, `heir_cap`. `why` is in the language in effect: it goes on the card.

    The same red line counts only when it is the ROOMS' line: not the base's own red result, and measured on the same branch head both
    times (a moved head is work, not a repeat). The same blocker counts only when the newest room has had its own review.
    (2026-11-03: this read `base-red.json`, a file nothing wrote any more, so a base's own failures were never subtracted.)"""
    if len(chain) >= 2:
        last, before = chain[-1], chain[-2]
        red = red_signature(last.get("test_line")) if last.get("test_green") is False else ""
        same_red = red and red == (red_signature(before.get("test_line")) if before.get("test_green") is False else "")
        head = str(last.get("test_head") or "")
        if same_red and head and head == str(before.get("test_head") or "") and not (base_red is not None and base_red(last)):
            return "same_red", _i18n.t("common.parked.same_red", red=red[:110])
        same = sorted(blockers(last.get("review_findings")) & blockers(before.get("review_findings"))) if has_own_review(last) else []
        if same:
            where, what = same[0]
            return "same_blocker", _i18n.t("common.parked.same_blocker", where=where or "?", what=what[:80])
    # `handovers` is carried from heir to heir, so the count survives a predecessor whose record was swept away.
    heirs = max(len(chain) - 1, int((chain[-1] if chain else {}).get("handovers") or 0))
    if heirs >= MAX_HEIRS:
        return "heir_cap", _i18n.t("common.parked.heir_cap", n=heirs, word=handovers_word(heirs))
    return None


# A task is many rooms: heirs of one branch, and fresh attempts the dispatcher opens on a branch of their own. Measured 2026-10-10
# (72 goal records, 4 days, 1 merge): pie-js-24-s18 had four attempts, and the newest (0255d9cf) was rejected for the very
# findings the review gave an earlier one (4c29a237: "backing-store cap 4096, the task fixes 8192", "no ResizeObserver") - a fresh
# attempt was told nothing of them; pie-js-24-s15 had eight rooms. The heir cap above sees one branch's chain, never the attempts.
MAX_REJECTED = _budgets.MAX_REJECTED                       # rooms of one task its own review rejected; the next would be a fourth try at the same work
REJECTED_VERDICTS = ("changes", "diagnosis")


def task_rooms(rows, project, task):
    """The task's own rooms (no reviewer), oldest first by `created`: heirs and fresh attempts alike."""
    mine = [r for r in rows or [] if isinstance(r, dict) and not r.get("review_of") and str(r.get("task") or "") == str(task or "")
            and project in _projects_of(r)]
    return sorted(mine, key=lambda r: _parks_epoch(r.get("created")) or 0.0)


def dispatch_base(rows, project, task):
    """The commit the task's newest room that names one was cut from (`start_head`), "" when no room of the task has one: the base the rig
    last judged the task dispatchable on. `onbase.dispatch_verdict` reads which test files existed THERE, so a same-path file another commit
    landed since is not taken for the task's own test already passing (47b80640, 2026-10-23)."""
    for row in reversed(task_rooms(rows, project, task)):
        if re.fullmatch(r"[0-9a-f]{7,40}", str(row.get("start_head") or "")):
            return str(row["start_head"])
    return ""


def approved_room(rows, project, task):
    """The newest room of `task` whose OWN review approved its branch and that is still live work - not merged, superseded, parked or handed over
    - else None. Its branch holds real commits the owner decides on (a merge, an overrule): a verdict about opening a NEW room on the task
    (`CHECK_GREEN`) is not that task's state."""
    for row in reversed(task_rooms(rows, project, task)):
        if (row.get("branch") and has_own_review(row) and str(row.get("review_verdict") or "") == "ok" and not _mergetruth.is_merged(row)
                and not (_places.superseded_why(row) or row.get("parked") or row.get("handed_over"))):
            return row
    return None


def rejected_by_review(row):
    """True when the room's OWN review (not findings carried to it) rejected its work."""
    return has_own_review(row) and str(row.get("review_verdict") or "") in REJECTED_VERDICTS


def _since_last_approval(rooms):
    """The reviewed rooms after the newest one its own review approved - an approval resets the count. A room the calls ceiling cut
    (`ceiling_cut`, stamped by the bridge) or the step limit (`steps_out`) counts as one: it was never reviewed, but its ladder rung is the task's state."""
    reviewed = [r for r in rooms if has_own_review(r) or _attempts.cut_short(r)]
    for index in range(len(reviewed) - 1, -1, -1):
        if str(reviewed[index].get("review_verdict") or "") == "ok":
            return reviewed[index + 1:]
    return reviewed


def newest_rejected(rows, project, task):
    """The task's newest room its own review rejected (or the calls ceiling cut) since the last approval, or None - the room whose
    ladder a new room starts from."""
    for row in reversed(_since_last_approval(task_rooms(rows, project, task))):
        if rejected_by_review(row) or _attempts.cut_short(row):
            return row
    return None


def rejected_hold(rows, project, task, since=None):
    """`(kind, why)` when the task's own reviews rejected `MAX_REJECTED` of its rooms since the last approval (and since `since`,
    the owner's `cleared_on` as an epoch) - the dispatcher then opens no new room on it, the owner decides; else None."""
    rooms = [r for r in task_rooms(rows, project, task) if since is None or (_parks_epoch(r.get("created")) or 0.0) > since]
    rejected = [r for r in _since_last_approval(rooms) if rejected_by_review(r)]
    limit = max(MAX_REJECTED, _attempts.backstop())          # a higher `rooms.decide_after` leaves room for the decision before the count parks
    if len(rejected) < limit:
        return None
    names = ", ".join(str(r.get("_cid") or "?")[:8] for r in rejected[-limit:])
    return "rejected", _i18n.t("common.parked.rejected", n=len(rejected), names=names)


def carried_findings(rows, project, task, since=None):
    """`(findings, row)`: the open findings of the task's newest room its own review rejected - what a new room of the task must
    read first, whatever branch it starts on; `([], None)` when there are none, or a later room's own review approved. Only the rooms made
    since `since` (the epoch the brief last changed: `brief_since`) speak: a room that worked an older brief judged scope the new one
    may have moved to later stages, and its findings would ask for it (pie-js-30-s3, cut to one helper at 20:05 and briefed with the
    findings against the wider brief at 20:08, 2026-10-21)."""
    rooms = _since_last_approval([r for r in task_rooms(rows, project, task) if since is None or (_parks_epoch(r.get("created")) or 0.0) > since])
    for row in reversed(rooms):
        found = [f for f in (row.get("review_findings") or []) if isinstance(f, dict) and str(f.get("what") or "").strip()]
        if rejected_by_review(row) and found:
            return found, row
    return [], None


def _own_rounds(row):
    """The review rounds a room was judged in itself: an heir is carried its predecessor's older ones (`has_own_review`)."""
    made = _parks_epoch(row.get("created"))
    return [h for h in row.get("review_rounds_history") or [] if isinstance(h, dict) and (not made or (_parks_epoch(h.get("at")) or 0.0) > made)]


def real_attempts(rows, project, task, since=None):
    """The task's rooms that WORKED on it since the last approval (and since `since`): not a reviewer, not a room made and removed again (a
    duplicate, an infrastructure fault) - the attempts a cap or a decision may count."""
    rooms = [r for r in task_rooms(rows, project, task) if since is None or (_parks_epoch(r.get("created")) or 0.0) > since]
    for index in range(len(rooms) - 1, -1, -1):
        if has_own_review(rooms[index]) and str(rooms[index].get("review_verdict") or "") == "ok":
            rooms = rooms[index + 1:]                 # an approval resets the count
            break
    return [r for r in rooms if _attempts.worked(r, has_own_review(r))]


def failed_attempts(rows, project, task, since=None):
    """The task's rooms that failed since the last approval (and since `since`): rejected by their own review, or cut short (the calls ceiling, the step
    limit). The one count of "how many rungs failed" - the ladder's attempt decision and the planner's once-per-rung refresh both read it."""
    return [r for r in real_attempts(rows, project, task, since) if rejected_by_review(r) or _attempts.cut_short(r)]


def cut_state(root, project, task):
    """Whether the splitter can cut `task`, read from its file under `root`: `yes`; `done` (it is already split: `blocked_on`, stage files open or
    done - its rooms were rejected by design); `no` (a stage of a stage - `ladder.cuttable` at its `stage_depth`, the bound of the re-split -, no file, `run_whole`, a
    `carried_from:` or a stage-0 check - `check_expect: runs` - whose cut would break the stage-0 carry, the splitter switched off with
    `AUTODISPATCH_SPLIT=off`). A stage whose rooms burned is cut once more (owner, 2026-10-24).

    A host that has no projects tree (the bridge's container: `root` is the canvas's `/workspace`) reads the file where the tree is
    (`hooks.task_file_read`, registered by the bridge); when that cannot be read either the answer is `unknown` - neither "cut it" nor "it cannot be cut".
    2026-10-26: the bridge read "no file" there for every stage, so every stage ladder that ended in `split` became the owner's `ladder` park
    (`lanes.end_ladder`, "the splitter cannot cut this stage's file") while the panel and the dispatcher, which read the file, said "cut it"; the
    owner's fix on efi-a11y-...-s2 (8a21936a) was accepted and then held by that park for good."""
    if not root or os.environ.get("AUTODISPATCH_SPLIT", "on").strip().lower() == "off":
        return "no"
    tasks_dir = os.path.join(root, project, "docs", "TASKS")
    if not os.path.isdir(tasks_dir):
        seen = _hooks.task_file_read(project, task)
        if seen is not None:
            text, staged = seen
            if text is None:
                return "no"
            return _cut_state_of(root, project, task, str(text), bool(staged))
        if _hooks.has_task_file_reader():
            return "unknown"
    try:
        with open(os.path.join(tasks_dir, task + ".md"), encoding="utf-8", errors="replace") as fh:
            text = fh.read(200000)
    except OSError:
        return "no"
    return _cut_state_of(root, project, task, text, _taskfile.has_stages(tasks_dir, task))


def _cut_state_of(root, project, task, text, has_stages):
    """`cut_state`'s answer from the task file's text and whether its stage files exist: `no` first for a stage of a stage (`stage_depth`)."""
    if not _ladder.cuttable(task, stage_depth(root, project, task, text)):
        return "no"
    if has_stages or _taskfile.says_split(text):
        return "done"
    if _taskfile.owner_runs_whole(text) or _taskfile.field(text, "carried_from").strip() or _taskfile.field(text, "check_expect").strip() == STAGE0_EXPECT:
        return "no"
    return "yes"


def cut_possible(root, project, task):
    """True when a SPLIT decision can happen: `cut_state` is `yes`."""
    return cut_state(root, project, task) == "yes"


def cleared_since(folder, root, project, task):
    """The epoch the task file's `cleared_on:` first reached the rig (`editsig.cleared_used`, read only), or None: only rooms made after it count
    in a decision. For the callers that have no dispatcher tick to hand it over (the bridge's end of a ladder, review-server's lane pick)."""
    try:
        with open(os.path.join(root, project, "docs", "TASKS", task + ".md"), encoding="utf-8", errors="replace") as fh:
            value = _taskfile.field(fh.read(200000), "cleared_on")
    except OSError:
        return None
    return _editsig.cleared_used(folder, project, task, value, write=False)


def brief_since(folder, project, task):
    """The epoch the owner last edited what the task's room is briefed with (`editsig`: a brief hash no rig writer registered), or None: the rooms a
    BURN decision reads - the ladder's end (`ladder_end`), the rooms' evidence (`attempt_decision`), the rejected count - are the rooms made since.
    A `cleared_on:` is not that edit (the brief hash leaves it out): it lifts a park, but the same brief its rooms burned is not opened again by it
    (owner, 2026-10-24: pie-js-30-s3, parked at 14:20, `cleared_on` at 22:13, three more rooms on the same brief). Edit the brief, or cut it."""
    at = float((_editsig.read_sig_store(folder).get(_editsig.sig_key(project, task)) or {}).get("owner_edit_at") or 0) if folder else 0.0
    return at or None


def attempt_decision(rows, project, task, since=None, after=None, root=""):
    """`attempts.decide_attempts` for the task's rooms its own review rejected since the last approval (and since `since`, the owner's `cleared_on`
    as an epoch): what the rooms have in common decides escalate, split or park once `rooms.decide_after` of them failed (`rigcore.common.attempts`).
    `root` (the projects root) is how it knows the task can be cut at all (`cut_possible`); without it the answer is never `split`."""
    failed = failed_attempts(rows, project, task, since)
    return _attempts.decide_attempts([_attempts.facts(r, _own_rounds(r), has_own_review(r)) for r in failed], after,
                                     lambda: cut_possible(root, project, task), strong=_ladder.STRONG_LANE)


def approved_after(rows, project, task, epoch):
    """True when a room of the task was approved by its OWN review after `epoch`: a park made on carried counts is not the task's any more."""
    for row in task_rooms(rows, project, task):
        rounds = [h for h in _own_rounds(row) if isinstance(h, dict)]
        if rounds and str(rounds[-1].get("verdict") or "") == "ok" and (_parks_epoch(rounds[-1].get("at")) or 0.0) > float(epoch or 0):
            return True
    return False


# ------------------------------------------------------------------------------------------- a burned stage of a stage re-cuts its parent once
#
# Owner, 2026-11-03: a depth-2 split stage (`ladder.PARENT_RECUT_DEPTH`; one cut is the bound since 2026-11-20) whose ladder ends (it burned its budget: 8 of 16 cards) is not the owner's card on its
# first end. The dispatcher cuts its PARENT once more (`split.run_split(recut=...)`), told what is done (the merged stages) and what the burned stage found;
# only when that re-cut fails, or a stage of the re-cut parent burns again, is it one owner card. At most one re-cut per (parent, parent's brief hash):
# the re-cut rewrites only the parent's `blocked_on:` line, which `taskfile.brief_sig` leaves out, so the same brief is never re-cut twice; an owner
# edit of the parent's brief allows one more.
RECUT_FILE = "parent-recuts.json"
RECUT_SETTING = "lifecycle.parent_recut"
RECUT_DUE, RECUT_USED = "due", "used"


def recut_on():
    """True while a burned depth-2 stage re-cuts its parent (setting `lifecycle.parent_recut`, default on) and the splitter is not switched off."""
    if os.environ.get("AUTODISPATCH_SPLIT", "on").strip().lower() == "off":
        return False
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(RECUT_SETTING))
    except Exception:                                             # noqa: BLE001 - the default is the new behaviour
        return True


def _task_text(root, project, task):
    """The task file's text under `root` (`<root>/<project>/docs/TASKS/<task>.md`), else where the tree is (`hooks.task_file_read`); None when unread."""
    path = os.path.join(root or "", project, "docs", "TASKS", task + ".md")
    if root and os.path.isdir(os.path.dirname(path)):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read(200000)
        except OSError:
            return None
    seen = _hooks.task_file_read(project, task)
    return seen[0] if seen and seen[0] is not None else None


def stage_depth(root, project, task, text=None):
    """The cuts of the splitter above `task` (`ladder.cut_depth`), read on its task files' `parent:` chain - each file where it is: open, else under
    `done/` or `rejected/` (a parent merged whole, a stage a re-cut retired), under `root` or where the tree is (`hooks.task_file_read`). `text` is the
    task's own file when the caller has it. THE depth every decision of a cut reads (`cut_state`, `stage_parent`, `ladder_end`, the bridge's ladder):
    a file that cannot be read, or names no `parent:`, ends the chain and only there is an id's `-s<N>` counted."""
    def parent_named(name):
        found = text if (name == task and text is not None) else next(
            (got for got in (_task_text(root, project, where + name) for where in ("", "done/", "rejected/")) if got is not None), None)
        return _taskfile.field(found or "", "parent").strip().strip("\"'")
    return _ladder.cut_depth(task, parent_named)


def stage_parent(root, project, task, text=None):
    """The parent a stage of a stage (`stage_depth` at `ladder.PARENT_RECUT_DEPTH`, or at a deeper `ladder.cut_depth_max()`) was cut from: its file's
    `parent:`; for a stage file written before the splitter wrote one, its id up to its last `-s<N>-` cut. "" for anything else - a first-level stage
    too: under the one-cut bound (owner, 2026-11-20) its burned ladder parks, it never re-cuts the whole task."""
    text = _task_text(root, project, task) if text is None else text
    if stage_depth(root, project, task, text) < max(_ladder.PARENT_RECUT_DEPTH, _ladder.cut_depth_max()):
        return ""
    named = _taskfile.field(text or "", "parent").strip().strip("\"'")
    if named and named != task:
        return named
    cuts = list(re.finditer(r"-s\d+(?:-|$)", task))
    return task[:cuts[-1].start()] if cuts else ""


def read_recuts(folder):
    """`{"<project>/<parent>": {sig, stage, status, stages, at}}`: the parent re-cuts made (or tried and failed for good)."""
    return _parks_json(os.path.join(folder, RECUT_FILE)) if folder else {}


def note_recut(folder, project, parent, sig, stage, status, stages=(), why="", now=None):
    """Record the one re-cut of `parent` for its brief hash `sig`: `status` the splitter's (`split`, `person`, `rig_gap`, ...), the burned `stage` that
    asked for it and the new stage ids. Read by `recut_state`: the next burned stage of that parent (same brief) is the owner's card. A re-cut for a check
    that proved nothing (`note_proof_recut`) is kept beside it, never counted as this one."""
    entry = {"sig": str(sig), "stage": str(stage), "status": str(status), "stages": list(stages)[:20], "why": str(why)[:300], "at": now or time.time()}
    key = "%s/%s" % (project, parent)

    def put(store):
        store[key] = dict({k: v for k, v in (store.get(key) or {}).items() if k.startswith("proof")}, **entry)
        return True
    return _parks_update(folder, RECUT_FILE, put)


# ------------------------------------------------------------------------------------------- who fixes a hold (task lifecycle plan D1, D2)
#
# `hold_fix` is the one reading of who acts next on a hold (`cause.who_fixes`, from the evidence stored with it). D1 says it in shadow (the dispatcher's
# journal, the panel's count); D2 (`lifecycle.who_fixes`, default on) acts on the rig's own task files: green on the base -> closed as done, a check that
# proved nothing -> measured once per base head and its stage re-cut (`proof_recut_due`), a split refused for its form -> a wait for the next rig version.
FIXES_SETTING = "lifecycle.who_fixes"
_UNREADABLE_SPLIT = ("no usable plan", "no lane gave a readable plan", "the answer ")


def fixes_on():
    """True while the rig fixes the holds of its own task files (setting `lifecycle.who_fixes`, default on); off restores the owner's cards and parks."""
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(FIXES_SETTING))
    except Exception:                                             # noqa: BLE001 - the default is the new behaviour
        return True


def rig_version():
    """The installed rig's release sha (`rigcore.__version__`, "0" in a checkout): what a wait on the rig's own rules is keyed on."""
    import rigcore
    return str(getattr(rigcore, "__version__", "0") or "0")


def split_wait_key(text):
    """The key a split the rules refused for its form waits on: the brief hash of the task file `text` and the rig version. Either moving asks again."""
    return "%s@%s" % (_taskfile.brief_sig(text or ""), rig_version())


def proof_parent(root, project, task, text=None):
    """The split parent of `task` when the task is a stage the splitter wrote (`generated_by: split`) and its `parent:` file says it was split: the parent
    the splitter re-cuts when the stage's check proves nothing. "" otherwise (an owner's file, an improvement, a parent gone or not split)."""
    text = _task_text(root, project, task) if text is None else text
    if not text or _taskfile.field(text, "generated_by").strip().lower() != "split":
        return ""
    parent = _taskfile.field(text, "parent").strip().strip("\"'")
    if not parent or parent == task:
        return ""
    said = _task_text(root, project, parent)
    return parent if said and _taskfile.says_split(said) else ""


def proof_key(root, project, parent, base):
    """The key of a re-cut for a check that proved nothing: the parent's brief hash and the base head it was measured on."""
    return "%s@%s" % (_taskfile.brief_sig(_task_text(root, project, parent) or ""), str(base or "")[:12])


def proof_recut_due(folder, root, project, task, base):
    """The parent to re-cut once because the check of `task` (a stage the rig wrote) proved nothing on the base head `base`, else "": the rule on, the
    parent re-cuttable (`proof_parent`) and not yet re-cut for (its brief, that base head). The same head never asks twice; a new head may, once."""
    if not base or not fixes_on():
        return ""
    parent = proof_parent(root, project, task)
    if not parent:
        return ""
    entry = read_recuts(folder).get("%s/%s" % (project, parent)) or {}
    return "" if entry.get("proof") == proof_key(root, project, parent, base) else parent


def note_proof_recut(folder, project, parent, key, stage, status, stages=(), now=None):
    """Record the re-cut of `parent` made because the check of its stage `stage` proved nothing (`key`: `proof_key`). Kept beside the burned-stage re-cut
    (`note_recut`), which it never uses up."""
    name = "%s/%s" % (project, parent)

    def put(store):
        store[name] = dict(store.get(name) or {}, proof=str(key), proof_stage=str(stage), proof_status=str(status), proof_stages=list(stages)[:20],
                           proof_at=now or time.time())
        return True
    return _parks_update(folder, RECUT_FILE, put)


GATE_PROOF_FILE = "gate-proofs.json"


def gate_proof_kept(folder, root, project, task, line, base):
    """The gate's `check_unmeasurable` for a file the rig wrote (`lifecycle.who_fixes`): no owner card. The finding (`{base, line, at}`, the base head the
    dispatcher measures the re-cut on) is kept for `take_gate_proofs`, and the dispatcher re-cuts the parent through the one path of a check that proved
    nothing. Returns True when the rig took it (the file is the rig's, the rule on), False for an owner's file (its one card)."""
    if not fixes_on() or not _taskfile.is_rig_written(_task_text(root, project, task) or ""):
        return False

    def put(store):
        store["%s/%s" % (project, task)] = {"base": str(base or "")[:12], "line": str(line or "")[:300], "at": time.time()}
        return True
    _parks_update(folder, GATE_PROOF_FILE, put)
    return True


def take_gate_proofs(folder):
    """The findings `gate_proof_kept` left, `{"<project>/<task>": {base, line, at}}`, removed from the store: the dispatcher folds them into `state["proof"]`."""
    got = _parks_json(os.path.join(folder, GATE_PROOF_FILE)) if folder else {}
    if got:
        _parks_update(folder, GATE_PROOF_FILE, lambda store: bool(store) and not store.clear())
    return got


def hold_fix(kind, why, project, task, root="", folder="", base="", cid="", text=None):
    """`cause.who_fixes` for a hold of `kind` (sentence `why`) on `task`: the evidence gathered here - who wrote the file, its split parent, the burned-stage
    re-cut state, whether the same red gate is a base conflict, an unreadable split - and the keys' parts (the file's hash, `base`, the rig version, `cid`)."""
    if not kind:
        return _cause.who_fixes("")
    if text is None:                       # who wrote the file is read where it is: open, or closed since (a park outlives its task's move)
        text = next((t for t in (_task_text(root, project, task), _task_text(root, project, "done/" + task), _task_text(root, project, "rejected/" + task))
                     if t is not None), None) if root else _task_text(root, project, task)
    said = str(why or "")
    facts = {"rig": _taskfile.is_rig_written(text or ""), "stage": bool(text) and bool(proof_parent(root, project, task, text)),
             "recut": recut_state(folder, root, project, task) if kind == "ladder" or kind in _cause.ROOM_ENDS else "",
             "unreadable": kind == SPLIT_PERSON and any(n in said for n in _UNREADABLE_SPLIT),
             "conflict": "does not merge into" in said, "sig": task_sig(root, project, task) if root else "", "base": base,
             "version": rig_version(), "cid": cid}
    return _cause.who_fixes(kind, facts)


def recut_state(folder, root, project, task):
    """`RECUT_DUE` when `task` is a stage of a stage whose parent may be re-cut now (the rule on, the parent's file read, split, and not re-cut yet for
    its current brief hash), `RECUT_USED` when that one re-cut was made (or failed for good) for this brief, "" when the rule does not apply."""
    if not recut_on():
        return ""
    parent = stage_parent(root, project, task)                # "" for anything but a stage of a stage (`stage_depth`)
    text = _task_text(root, project, parent) if parent else None
    if not text or not _taskfile.says_split(text):
        return ""
    entry = read_recuts(folder).get("%s/%s" % (project, parent)) or {}
    return RECUT_USED if entry and entry.get("sig") == _taskfile.brief_sig(text) else RECUT_DUE


def ladder_end(rows, project, task, since=None, decision=None, root=""):
    """`(rung, why)` when the newest room of `task` that has a ladder ended it - `split` (every lane of the ladder rejected the task, or a stage whose
    rooms burned: it is cut into smaller stages) or `park` (the same for a stage of a stage: the owner decides) - and no later approval or `since`
    (the epoch the brief last changed: `brief_since`) supersedes it; else `("", "")`. The room's `ladder_state` is written by `lanes.rotate_worker` (or a
    room ending of `handover`) and kept for its heirs as `ladder_history`; `ladder.state_of` reads the task's view of it (and an older record the same
    way). Which of the two ends it is, is the CURRENT rule's (`ladder.end_rung` at the task's `stage_depth`, read under `root`): a stage parked before a
    stage could be cut again is cut now.

    The rooms' evidence (`attempt_decision`, or the one the caller already has) speaks too: findings spread over many files, or a finding that
    survived the stronger lane, are a `split` even when the ladder did not end, and a park says WHICH findings repeated instead of "every rung rejected"."""
    ended = ("", "")
    depth = stage_depth(root, project, task)
    for row in reversed(_since_last_approval(task_rooms(rows, project, task))):
        state = _ladder.state_of(row, depth=depth)  # a record from before `ladder_state` is read under the current rules
        if not state:
            continue
        if state["rung"] in ("split", "park") and (since is None or float(state.get("at") or 0) > since):
            ended = (_ladder.end_rung(task, depth), str(state.get("why") or ""))
        break
    decision = decision or attempt_decision(rows, project, task, since)
    if decision["action"] == _attempts.SPLIT and ended[0] != "split":
        return "split", decision["why"]
    if decision["action"] == _attempts.PARK and ended[0] == "park":
        return "park", decision["why"]
    return ended


def burn_hold(rows, project, task, since=None, root="", decision=None):
    """`(kind, sentence)` when the rooms of `task` burned it and the rig has no rung of its own left on it, else `("", "")`: `ladder` - its ladder ended
    in `park` (`ladder_end`: a stage of a stage), or in `split` for a stage whose file cannot be cut (`cut_state` "no": a stage-0 carry, `run_whole`,
    the splitter off); `rejected` - what its rejected rooms have in common says no other room helps (`attempt_decision` `park`), or `MAX_REJECTED` of them
    were rejected since the last approval (`rejected_hold`). A ladder that ended in `split` is cut by the dispatcher, never held. `since` is the epoch the
    brief last changed (`brief_since`). THE reading of "the rooms burned it" that the owner's hold (`owner_hold_detail`) and the dispatcher's parent re-cut
    (`dispatcher.taskstate.recut_due`) share: for a stage of a stage either kind re-cuts its parent once (`recut_state`) before it is anyone's card."""
    decision = decision or attempt_decision(rows, project, task, since=since, root=root)
    ended, ended_why = ladder_end(rows, project, task, since=since, decision=decision, root=root)
    if ended == "park":
        return "ladder", "parked for the owner (ladder): %s" % ended_why
    if ended == "split" and root and cut_state(root, project, task) == "no":
        if _ladder.is_stage(task):
            return "ladder", "parked for the owner (ladder): %s; %s" % (ended_why, _i18n.t("lanes.stage_not_cut"))
        ended = ""                       # a whole task the splitter cannot cut (run_whole, already split, splitter off): the plain count still guards
    if ended == "split":
        return "", ""
    # what the rejected rooms have in common says whether another room can help (`rigcore.common.attempts`); the plain count stays as the backstop
    rejected = ("rejected", decision["why"]) if decision["action"] == _attempts.PARK else rejected_hold(rows, project, task, since=since)
    return ("rejected", "parked for the owner (%s): %s" % rejected) if rejected else ("", "")


def handovers_word(n):
    """The word for "handovers" after the number `n` (the number stands before it): one form for 1, one for 2-4, one for the rest
    (Ukrainian declines it three ways; English uses two of them)."""
    n = abs(int(n))
    if n % 100 not in (11, 12, 13, 14) and n % 10 == 1:
        return _i18n.t("common.parked.handovers_one")
    if n % 100 not in (11, 12, 13, 14) and n % 10 in (2, 3, 4):
        return _i18n.t("common.parked.handovers_few")
    return _i18n.t("common.parked.handovers_many")


def _parks_file(folder):
    return os.path.join(folder, FILE)


CLOSED = "closed_at"                   # stamped on a park whose task is over (`rigcore.common.parkclose`): the entry stays as a record and holds nothing


def read_parks(folder, include_closed=False):
    """`{"<project>/<task>": entry}`; {} when there is no file or it is not readable. A park closed because its task is done or gone
    (`CLOSED`) is a record, not a hold: every reader that decides anything (the dispatcher, the bridge, the gates) gets only the open ones;
    `include_closed` is for the list and the sweep."""
    store = _parks_json(_parks_file(folder))
    if include_closed:
        return store
    return {key: entry for key, entry in store.items() if not (isinstance(entry, dict) and entry.get(CLOSED))}


_parks_update = _editsig.update_store               # one writer at a time for a store in the folder: parks come from the events loop and the review threads at once


def park(folder, project, task, kind, why, cid="", branch="", now=None, sig=""):
    """Record the park. The same room parking twice keeps its first time; ANOTHER room parking the same task replaces the entry with
    a new time, so a `cleared_on` the owner dated against the old park cannot lift the new one. `sig` (`task_sig`) ties the park to
    one version of the task file: it lifts as soon as the file differs (`owner_hold`), and a park of a new version replaces the old."""
    key = "%s/%s" % (project, task)
    def put(store):
        if key in store and not store[key].get(CLOSED) and store[key].get("cid") == str(cid)[:8] and store[key].get("sig", "") == sig:
            return False                              # (a closed park is a record: a new park of the task replaces it)
        entry = {"kind": kind, "why": str(why)[:400], "cid": str(cid)[:8], "branch": str(branch), "at": now or time.time()}
        store[key] = dict(entry, sig=sig) if sig else entry
        return True
    return _parks_update(folder, FILE, put)


BROKEN_FILE = "base-broken.json"


def note_base_broken(folder, project, head, line, runner="", now=None):
    """`project`'s base does not LOAD its suite (a parse or fatal error before any test: `onbase` measured it, `line` is
    `file:line message`). Kept per project until the base is green again; the dispatcher holds the project meanwhile
    (`read_base_broken`). True when this is news - a new base head or another failure - which is the one moment a person is told."""
    entry = {"head": str(head)[:40], "line": str(line)[:240], "runner": str(runner or ""), "at": now or time.time()}

    news = []

    def put(store):
        seen = store.get(project) or {}
        news.append(not (seen.get("head") == entry["head"] and seen.get("line") == entry["line"]))
        store[project] = entry if news[-1] else dict(seen, at=entry["at"], runner=entry["runner"])   # `at` is when it was last measured
        return True
    _parks_update(folder, BROKEN_FILE, put)
    return bool(news and news[0])


def read_base_broken(folder, project):
    """`{head, line, runner, at}` while `project`'s base is noted broken, else {}."""
    return _parks_json(os.path.join(folder, BROKEN_FILE)).get(project) or {}


def clear_base_broken(folder, project):
    """The base loads again: forget the note. True when there was one."""
    return _parks_update(folder, BROKEN_FILE, lambda store: store.pop(project, None) is not None)


def _parks_json(path):
    return _fs.read_status(path, {}, dict)[0]


def task_sig(root, project, task):
    """A hash of the task file's content ("" when it cannot be read): what a park of one version of the file is tied to."""
    try:
        with open(os.path.join(root, project, "docs", "TASKS", task + ".md"), "rb") as fh:
            return hashlib.sha1(fh.read()).hexdigest()[:16]
    except OSError:
        return _hooks.task_sig_read(project, task)      # a process with no projects tree (the bridge's container) asks where the tree is: the SAME hash


def lifted(entry, cleared_at):
    """True when the owner's `cleared_on` (an epoch, or None) is dated on or after the park."""
    return cleared_at is not None and cleared_at >= float((entry or {}).get("at") or 0)


def load_rows(folder):
    """Every goal record in `folder`, unreadable ones skipped."""
    return [dict(row, _cid=cid) for cid, row in _fs.iter_json(folder, ".goal.json")]


def _projects_of(row):
    return {str(p) for p in [row.get("project")] + list(row.get("projects") or []) if p}


def waits_for_merge(row):
    """The merge gate's own answer when it has given one (`merge_ok` True or False: False means junk files, no green run, the room says
    blocked - live 2026-10-06, all five tasks this would have held had it False), else the three facts it is made of.
    A task check recorded red after the gate was written outranks it: the fail-to-pass retry turns a green check red (its new test passes on the
    base) without the gate being computed again, and 7b8a776a's card said "auto-merge is on: the rig merges it itself" for a room the merge pass
    skipped as red (2026-11-01)."""
    if row.get("check_cmd") and row.get("check_green") is False and str(row.get("check_expect") or "") != STAGE0_EXPECT:
        return False                      # (a stage 0's test is red on purpose: its gate stands)
    if "merge_ok" in row and row["merge_ok"] is not None:
        return row["merge_ok"] is True
    return bool(row.get("test_green") and row.get("review_ok") and row.get("merge_asked"))


STAGE0_EXPECT = "runs"                # `check_expect: runs` (`gate.check.EXPECT_RUNS`): the stage-0 test, red on purpose


_CARRIED_FROM = re.compile(r"^carried_from: *([A-Za-z0-9][A-Za-z0-9._-]*) *$", re.M)
_names_cache = {}


def carried_from_names(text):
    """The stage-0 task ids the task-file lines in `text` name as `carried_from:` (the front matter, or `git grep` output of those lines)."""
    return set(_CARRIED_FROM.findall(str(text or "")))


def open_carry_names(root, project):
    """The stage-0 task ids some OPEN task file of `project` (`<root>/<project>/docs/TASKS/*.md`, not `done/`) names in `carried_from:`.
    One directory listing, kept until the folder's own mtime changes (a task file added, closed or moved changes it), so the rows of a whole
    pass cost one stat. A stage 0 nobody names is a plain stage: a split made before `carried_from:` existed merges its stage 0 as it always did."""
    folder = os.path.join(root, project, "docs", "TASKS")
    try:
        stamp = os.stat(folder).st_mtime_ns
        hit = _names_cache.get(folder)
        if hit and hit[0] == stamp:
            return hit[1]
        names = set()
        for name in os.listdir(folder):
            if name.endswith(".md"):
                with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as handle:
                    names |= carried_from_names(handle.read(4000))
    except OSError:
        return set()
    _names_cache[folder] = (stamp, names)
    return names


def is_carried(row, names):
    """A stage-0 room that is carried: `check_expect: runs` AND an open task file of its project names it in `carried_from:` (`names`, from
    `open_carry_names`, or the bridge's own read of the same files). Its red test is never merged into the project base on its own: it stays on
    the room's branch, and the LAST stage of its split takes the approved head in (docs/research/2026-10-14-role-contracts.md P7 (b)), so the
    test and the change that turns it green reach the base together. The stages between are cut from the base as usual and never see it."""
    row = row or {}
    return str(row.get("check_expect") or "") == STAGE0_EXPECT and str(row.get("task") or "") in names


def carried_sha(row):
    """The head the review approved for a stage-0 room (`review_ok_head`): the commit the last stage merges, never the branch name
    (the branch may move after the approval)."""
    return str((row or {}).get("review_ok_head") or "")


def commit_exists(root, sha):
    """True when `sha` names a commit in the repository at `root` (`git cat-file -e`)."""
    if not re.fullmatch(r"[0-9a-f]{7,40}", str(sha or "")):
        return False
    try:
        return subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "cat-file", "-e", sha + "^{commit}"],
                              capture_output=True, timeout=30).returncode == 0
    except Exception:                                              # noqa: BLE001 - a repository that cannot be asked has no proof
        return False


def _carried_rows(rows, project, names, task=None):
    """The stage-0 records the gate approved to be carried and that are still not in the base (a merged, parked, superseded or
    handed-over record is not one), of `task` or of every task of `project`. `names`: `is_carried`'s."""
    return [row for row in rows
            if (task is None or str(row.get("task") or "") == task) and project in _projects_of(row) and row.get("branch") and is_carried(row, names)
            and row.get("carried_ok") is True and not (_mergetruth.is_merged(row) or row.get("parked") or _places.superseded_why(row)
                                                       or row.get("review_of") or row.get("handed_over") or row.get("task_parked"))]


def carried_room(rows, project, task, root=None, names=None):
    """The record of `task`'s stage-0 room that the gate approved to be carried and whose approved head (`carried_sha`) is known and, when
    `root` (the projects folder) is given, still exists there, else None. The last stage merges that head; the newest record when there are
    several. A room whose head is gone is not it: the stage is released for a new room and the last stage waits for that one.
    `names` is `is_carried`'s; read from `root` when not given."""
    found = None
    names = names if names is not None else open_carry_names(root, project) if root else set()
    for row in _carried_rows(rows, project, names, task):
        sha = carried_sha(row)
        if sha and (root is None or commit_exists(os.path.join(root, project), sha)):
            found = row
    return found


def merged_carries(rows):
    """`{(project, stage-0 task, stage-0 head): the merge commit}` for every last stage that MERGED and recorded the stage-0 head it contained
    (`carried_merged_from`, `carried_merged_sha`, written at its merge verdict by `merge.policy.merge_verdict`). A squash patch (the conflict
    resolver) or a rebase never makes that head an ancestor of the base, so the record, not ancestry, says the test landed with it."""
    out = {}
    for row in rows:
        if _mergetruth.is_merged(row) and row.get("carried_merged_sha") and row.get("carried_merged_from"):
            for project in _projects_of(row):
                out[(project, str(row["carried_merged_from"]), str(row["carried_merged_sha"]))] = (
                    str(row.get("merged_commit") or row.get("merged_head") or row["carried_merged_sha"]))
    return out


def carried_branches(rows, project, root=None, names=None):
    """The branches of `project`'s approved, unmerged stage-0 rooms: nothing may delete them while a last stage depends on them.
    `names` is `is_carried`'s; read from `root` when not given."""
    names = names if names is not None else open_carry_names(root, project) if root else set()
    return {str(row.get("branch")) for row in _carried_rows(rows, project, names)}


def branch_tip(root, project, branch):
    """The head of `branch` in `project`'s checkout under `root` ("" when it cannot be read)."""
    if not root or not branch:
        return ""
    try:
        out = subprocess.run(["git", "-c", "safe.directory=*", "-C", os.path.join(root, project), "rev-parse", "--verify", "--quiet", "refs/heads/" + str(branch)],
                             capture_output=True, text=True, timeout=20)
    except Exception:                                            # noqa: BLE001
        return ""
    return (out.stdout or "").strip() if out.returncode == 0 else ""


def green_by_rig(row, tip=None):
    """True when the rig's OWN run of the task's check is green on the room's head and nothing the record says outweighs it: not a stage 0's red-on-purpose
    test, no `merge_ok: False` from the gate, no rejection by the room's own review, no outcome of the room saying it did not solve the task (`blocked`,
    `wrong-task`, a `partial` of its own accord - a `done` the rig refused over its quote is not that). `tip`: the branch's current head when the caller
    knows it ("" = could not be read: not green; None = not asked): a green measured at an older head vouches for nothing the room committed since.
    The rig's measurement is what proves a task done - not the room's quote, not its last word (`outcome.attempt_ended_badly`)."""
    row = row or {}
    said = str(row.get("outcome") or "").strip().lower()
    own_word = said in ("blocked", "wrong-task") or (said == "partial" and row.get("outcome_claimed") != "done")
    if tip is not None and not _runverdict.same_head(row.get("check_head"), tip):
        return False
    return bool(row.get("check_cmd") and row.get("check_green") is True and str(row.get("check_head") or "").strip()
                and str(row.get("check_expect") or "") != STAGE0_EXPECT and row.get("merge_ok") is not False
                and not rejected_by_review(row) and not own_word)


def ready_unmerged(rows, project, task, root=""):
    """The record of a branch of `task` that is green, review-approved and not merged - or None. A branch the owner declined
    (`parked`), a superseded one, a reviewer's own room, and a branch any record of which says merged, are not waiting.
    The loop guard: the task's NEWEST room whose head the rig's own check measured green (`green_by_rig`; with `root`, the branch's current head
    must still be the one measured) waits too, approved yet or not - it goes to review and merge, never to another room that would redo what is done."""
    merged = {r.get("branch") for r in rows if _mergetruth.is_merged(r) and r.get("branch")}
    mine = task_rooms(rows, project, task)
    newest = mine[-1] if mine else None
    for row in rows:
        branch = row.get("branch")
        if (str(row.get("task") or "") != task or project not in _projects_of(row) or not branch or branch in merged
                or _mergetruth.is_merged(row) or row.get("parked") or _places.superseded_why(row) or row.get("review_of")
                or row.get("handed_over") or row.get("task_parked")):
            continue
        if waits_for_merge(row) or (row is newest and green_by_rig(row) and (not root or green_by_rig(row, branch_tip(root, project, branch)))):
            return row
    return None


def awaiting_fix_round(rows, project, now=None):
    """The records of `project` whose review asked for changes within `FIX_HOLD_S` and whose first fix round has not gone out. The
    dispatcher counts each as holding its place: a round of an existing room outranks a new room of another task (880cacb2 waited
    1h24m behind two fresh dispatches). Bounded, so a round that can never be sent cannot shut the project for good."""
    now = time.time() if now is None else now
    out = []
    for row in rows:
        history = row.get("review_rounds_history") or [{}]
        at = float((history[-1] or {}).get("at") or 0)
        if (row.get("review_verdict") != "changes" or not row.get("review_findings") or not row.get("branch")
                or project not in _projects_of(row) or now - at > FIX_HOLD_S or _fixbudget.review_rounds(row)
                or _mergetruth.is_merged(row) or row.get("parked") or _places.superseded_why(row) or row.get("review_of")
                or row.get("handed_over") or row.get("task_parked")):
            continue
        out.append(row)
    return out


def auto_round_coming(row, startable=True):
    """True when the rig itself will run, or is about to run, the next round for `row` (a goal record whose review returned `changes`): a
    fix round while the review budget lasts, else the next rung of the ladder (`cause.decide_end`: `fix_round` or `next_rung`), or the
    dispatcher's split. False - the owner's turn - when the round cannot start (`startable`, from `admission.fix_round_startable`), the ladder
    parked the task, or the budget is spent and no ladder state names a rung left. The panel reads this as `cause.fix_pending`."""
    row = row or {}
    if row.get("review_verdict") != "changes" or _mergetruth.is_merged(row) or _places.superseded_why(row) or row.get("parked") or not startable:
        return False
    spent = _fixbudget.spent(row)
    step = _cause.decide_end(_cause.COMMITTED, _cause.REVIEW_CHANGES, {"fix_spent": spent})
    if step["action"] not in (_cause.FIX_ROUND, _cause.NEXT_RUNG):
        return False
    rung = _ladder.state_of(row).get("rung")
    if rung == "park":
        return False
    return not spent or rung in ("code", "strong", "split")


def red_gate_rounds_waiting(rows, now=None):
    """`[{"cid", "task", "projects", "red_gate": True}]`: the red-gate rounds that keep a lane now (`redgatedue.reserves`: the rig owes the round, the
    bridge confirmed it waiting within `RED_GATE_KEEP_S`, and once it found it a place, for that long after). A red gate under an ok or absent review
    has no `changes` verdict, so `awaiting_fix_round` never listed it and the lane that freed went to a new room (2026-11-21: the round waited 4.5 h
    behind full lanes, then three new rooms took the lanes that freed). A room whose work is over keeps nothing (`redgatedue.round_waits`)."""
    out = []
    for row in rows or ():
        if not isinstance(row, dict) or not _redgatedue.reserves(row, now):
            continue
        out.append({"cid": str(row.get("_cid") or ""), "task": str(row.get("task") or ""), "projects": sorted(_projects_of(row)), "red_gate": True})
    return out


def waiting_rounds(rows, now=None):
    """`[{"cid", "task", "projects"}]`: every record in any project whose fix round waits (`awaiting_fix_round`), one entry per
    record, then the red-gate rounds that keep a lane (`red_gate_rounds_waiting`, marked `red_gate`). The rows `places.admit(waiting=...)` reads:
    finishing reviewed or measured work comes before starting new work."""
    out, seen = [], set()
    for project in sorted({p for row in rows for p in _projects_of(row)}):
        for row in awaiting_fix_round(rows, project, now):
            cid = str(row.get("_cid") or "")
            if cid not in seen:
                seen.add(cid)
                out.append({"cid": cid, "task": str(row.get("task") or ""), "projects": sorted(_projects_of(row))})
    for entry in red_gate_rounds_waiting(rows, now):
        if entry["cid"] and entry["cid"] not in seen:
            seen.add(entry["cid"])
            out.append(entry)
    return out


CLEARED_ON_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def cleared_epoch(text):
    """The end of the day a `cleared_on:` field names, as an epoch (23:59:59 UTC), or None when it names no readable date.
    End of day: a mark from earlier the same day a person cleared it reads as cleared."""
    match = CLEARED_ON_RE.search(text or "")
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return calendar.timegm((year, month, day, 23, 59, 59, 0, 0, 0))
    except (ValueError, OverflowError):
        return None


SIG_KINDS = (_cause.PARK_EMPTY, _cause.PARK_CHECK_UNMEASURABLE, _cause.PARK_UNREAD)   # parks tied to the file's VERSION: an owner edit or a once-used `cleared_on` lifts them


def _way_out(kind):
    if kind == _cause.PARK_ATTEMPTS_DAY:
        return "write `cleared_on:` with today's date in the task file (clear it from the card)"
    if kind == _cause.PARK_ATTEMPTS:
        return "edit the task file: only a change of what the room is briefed with lifts it"
    return "edit the task file or write `cleared_on:` with today's date"


CAP_WAITS = (_cause.PARK_ATTEMPTS, _cause.PARK_ATTEMPTS_DAY)      # the caps of retry-by-cause: counters - the rig's wait, not an owner card (`caps_wait`)
CAPS_SETTING = "lifecycle.caps_are_waits"
WAIT_DIGEST_DAYS = 7                    # a rig-keyed wait older than this goes to the operator digest (`panel.inbox`), never to an owner card


def caps_wait():
    """True while a cap is a wait of the rig's, counted over the rooms that worked, and a park that no longer holds is not listed (setting
    `lifecycle.caps_are_waits`, default on; off: the caps are owner parks and every opened room counts)."""
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(CAPS_SETTING))
    except Exception:                                             # noqa: BLE001 - the default is the new behaviour
        return True


def worked_rooms(rows, project, task):
    """`{cid8}` of the task's rooms that did something on it (`attempts.worked`): the only rooms a cap counts - a room made and removed, or one that
    never ran, leaves none of the marks (2026-11-03: 3 caps of the 16 "gave up" cards were filled by dead rooms)."""
    return {str(r.get("_cid") or "")[:8] for r in task_rooms(rows, project, task) if _attempts.worked(r, has_own_review(r))}


def wait_since(rows, project, task):
    """When a cap wait of the task began: the newest room of the task that worked (`created`), 0.0 when none says."""
    worked = worked_rooms(rows, project, task)
    stamps = [_parks_epoch(r.get("created")) or 0.0 for r in task_rooms(rows, project, task) if str(r.get("_cid") or "")[:8] in worked]
    return max(stamps or [0.0])


def wait_fields(kind, rows, project, task, now=None):
    """The fields an `owner_hold` card row carries when its kind is a cap and caps are waits (`caps_wait`): `{wait: True, since, old}` - `panel.states`
    answers it `waiting` (next actor the rig), and `old` (a wait older than `WAIT_DIGEST_DAYS`) puts it in the operator digest (`panel.inbox`), never
    on a card. {} for any other hold. The one reading the panel's rows and the state model share."""
    if kind not in CAP_WAITS or not caps_wait():
        return {}
    now = time.time() if now is None else now
    since = wait_since(rows, project, task)
    return {"wait": True, "since": since, "old": bool(since) and now - since > WAIT_DIGEST_DAYS * 86400.0}


def _cap_hold(entry, project, task, cleared, folder, now, continuing="", rows=None):
    """`(kind, sentence)` when one of the caps of retry-by-cause (docs/research/2026-10-15) is reached, else ("", ""). All caps are counted HERE and nowhere
    else, so the dispatcher and the bridge (every heir, findings room and fix round) are held by the same count: rooms that left nothing for this
    version of the file (`EMPTIES_PER_SIG`), rooms opened for this version (`ATTEMPTS_PER_SIG`: lifted only by an edit of the brief) and rooms opened for
    the task in the last day (`ATTEMPTS_PER_DAY`: from the `roomburn` ledger, never lifted by an edit; a once-used `cleared_on` lifts it).
    With `caps_wait()` (and the goal records `rows`) only rooms that worked count (`worked_rooms`), and the two room caps are worded as the rig's wait."""
    empties = _editsig.empties_of(entry)
    if len(empties) >= _cause.EMPTIES_PER_SIG:
        return _cause.PARK_EMPTY, "parked for the owner (empty): %s; %s" % (_cause.empty_reason(empties), _way_out(_cause.PARK_EMPTY))
    waits = caps_wait() and rows is not None
    worked = worked_rooms(rows, project, task) if waits else None
    # the room being continued (its own fix round, its heir) is not an attempt against the cap it is continuing: it was counted when it opened
    ledger = _roomburn.read(folder)
    edit_at = float(entry.get("owner_edit_at") or 0)
    own = 1 if continuing and int(entry.get("rooms") or 0) and any(
        e.get("event") == "opened" and str(e.get("room") or "")[:8] == str(continuing)[:8] and float(e["at"]) > edit_at
        for e in ledger) else 0                  # only when it was counted under THIS version (an edit resets the count: a room from before it is not in it)
    version = int(entry.get("rooms") or 0) - own
    if waits:
        mine = [r for r in task_rooms(rows, project, task) if str(r.get("_cid") or "")[:8] in worked
                and (_parks_epoch(r.get("created")) or 0.0) > edit_at and not (continuing and str(r.get("_cid") or "")[:8] == str(continuing)[:8])]
        version = min(version, len(mine))
    if version >= _cause.ATTEMPTS_PER_SIG:
        if waits:
            return _cause.PARK_ATTEMPTS, ("waits (attempts): %d rooms that worked were opened for this version of the task file; the rig opens no more on "
                                          "it until the brief is edited" % _cause.ATTEMPTS_PER_SIG)
        return _cause.PARK_ATTEMPTS, ("parked for the owner (attempts): %d rooms were opened for this version of the task file; %s"
                                      % (_cause.ATTEMPTS_PER_SIG, _way_out(_cause.PARK_ATTEMPTS)))
    since = max(now - _roomburn.DAY, float(cleared or 0))
    events = _roomburn.opened_events(ledger, project, task, since, exclude=continuing, only=worked)
    if len(events) >= _cause.ATTEMPTS_PER_DAY:
        if waits:
            lifts = min(float(e["at"]) for e in events) + _roomburn.DAY
            return _cause.PARK_ATTEMPTS_DAY, ("waits (attempts_day): %d rooms that worked were opened for this task in the last day; the cap lifts by "
                                              "itself at %s UTC" % (_cause.ATTEMPTS_PER_DAY, time.strftime("%Y-%m-%d %H:%M", time.gmtime(lifts))))
        return _cause.PARK_ATTEMPTS_DAY, ("parked for the owner (attempts_day): %d rooms were opened for this task in the last day; %s"
                                          % (_cause.ATTEMPTS_PER_DAY, _way_out(_cause.PARK_ATTEMPTS_DAY)))
    return "", ""


# ------------------------------------------------------------------------------------ a park ends when the owner is no longer needed (2026-11-11)
#
# Owner, 2026-11-11 ("again 10 tasks the rig gave up - can this be fixed for good?"): 7 of the 10 cards held a task whose cause was gone - merged by
# hand, requeued, a red test the base deleted, a refusal of the rig's own measuring. `park_over` is THE reading of "this stored park no longer holds":
# `owner_hold_detail` asks its record rules on every read, `parkclose.close_dead_parks` asks all of them with the base's git facts and closes the park.
OVER_NEWER, OVER_MERGED, OVER_EDITED, OVER_REQUEUED = "newer_attempt", "merged", "owner_edit", "requeued"
OVER_NAMED, OVER_ADDED = "named_on_base", "files_on_base"
OVER_REFUSAL, OVER_RED_GONE, OVER_RED_MOVED = "rig_refusal", "red_test_gone", "red_test_changed"
LANDED = (OVER_MERGED, OVER_NAMED, OVER_ADDED)       # the work is on the base: the sweep's caller closes the task file as done too
_RED_ENDS = (OVER_RED_GONE, OVER_RED_MOVED)
# Every kind a park is written with, and the rules of its own cause beyond the common ones (a merged room, a newer attempt, an owner edit, a base
# commit that names the task). `tests/test_a_park_ends_with_its_cause_2026_11_11.py` fails when a `park(...)` call writes a kind that is not here.
PARK_ENDS = {
    "ladder": (), "rejected": (), "carry_conflict": (), "same_blocker": (), "heir_cap": (), "same_red": _RED_ENDS,
    "budget": (),
    _cause.PARK_BASE_MOVES: (), _cause.PARK_REVIEW_ROUNDS: (), _cause.PARK_UNREAD: (), _cause.PARK_ATTEMPTS: (), _cause.PARK_ATTEMPTS_DAY: (),
    SPLIT_PERSON: (), CHECK_GREEN: (), _cause.PARK_EMPTY: (OVER_ADDED,), _cause.PARK_CHECK_UNMEASURABLE: (OVER_REFUSAL,),
    _cause.PARK_RED_GATE_SAME: _RED_ENDS, _cause.PARK_BASE_RED: _RED_ENDS,
}
_TEST_PATH = re.compile(r"(?<![\w./-])((?:[\w@.-]+/)*[\w@.-]+(?:\.(?:spec|test)\.[cm]?[jt]sx?|Test\.php|_test\.(?:py|go)|\.test\.dart))(?![\w.-])")
_NUMBERED = re.compile(r"^([a-z][a-z0-9]*(?:-[a-z]+)*-\d+)(?:-|$)")


def red_test_paths(why):
    """The test files a red line names (`FAIL src/a.spec.ts > ...`), in order, each once: what a red park's cause is about."""
    return list(dict.fromkeys(m.group(1) for m in _TEST_PATH.finditer(str(why or ""))))


def names_task(subject, task):
    """True when a commit subject names `task`: it carries the task's slug (the rig's own `file: <slug> merged`, a hand commit that spells it), or, for
    a numbered task that is not a stage, it starts with the task's number id and a colon (`pie-js-67: the project gets a linter`)."""
    said, task = str(subject or "").strip().lower(), str(task or "").lower()
    if not said or not task:
        return False
    # the slug as a whole word: a stage's commit (`<task>-s1-...`) names the stage, never its parent (2026-11-11: pie-js-multi-page-documents)
    if re.search(r"(?<![a-z0-9-])%s(?![a-z0-9-])" % re.escape(task), said) or re.sub(r"[^a-z0-9]+", "-", said).strip("-") == task:
        return True
    short = _NUMBERED.match(task)
    return bool(short) and not _ladder.is_stage(task) and re.match(r"^%s\s*:" % re.escape(short.group(1)), said) is not None


def park_over(park, rows, project, task, sig_entry=None, facts=None):
    """`(code, sentence)` when the stored `park` of `task` no longer holds it, else ("", ""): a room of the task merged (`OVER_MERGED`); a newer attempt,
    a room opened fresh after the park (`OVER_NEWER`: no heir of the parked chain, none the park paused); the owner edited the file since (`OVER_EDITED`,
    `sig_entry` the `editsig` entry); a refusal of the rig's own measuring, not of the check (`OVER_REFUSAL`, `PARK_ENDS`). With `facts` (the base's
    git, `parkclose.BaseFacts`): a base commit after the park names the task (`OVER_NAMED`), the files an `empty` task was to create were added on the
    base since (`OVER_ADDED`), the red test of a red park is gone from the base (`OVER_RED_GONE`) or the base changed it since (`OVER_RED_MOVED`: the
    next room measures it). `LANDED` codes mean the work is on the base."""
    park = park if isinstance(park, dict) else {}
    at, own = float(park.get("at") or 0), str(park.get("cid") or "")[:8]
    rooms = task_rooms(rows, project, task)
    for row in rooms:
        cid, made = str(row.get("_cid") or "")[:8], _parks_epoch(row.get("created")) or 0.0
        if _mergetruth.is_merged(row) and (cid == own or made > at):
            return OVER_MERGED, "room %s of the task merged" % cid
    for row in rooms:
        cid, made = str(row.get("_cid") or "")[:8], _parks_epoch(row.get("created")) or 0.0
        if cid and cid != own and made > at and not row.get("inherit_of") and not row.get("park_paused"):
            return OVER_NEWER, "a newer attempt took its place: room %s, opened after the park" % cid
    if float((sig_entry or {}).get("owner_edit_at") or 0) > at:
        return OVER_EDITED, "the owner edited the task file after the park"
    ends, why = PARK_ENDS.get(str(park.get("kind") or ""), ()), str(park.get("why") or "")
    if OVER_REFUSAL in ends and _measure.tree_refusal(why):
        return OVER_REFUSAL, "its check was refused a tree by the rig's own measuring, it proved nothing about the check: measured again in a tree"
    if facts is None:
        return "", ""
    named = facts.named(task, at)
    if named:
        return OVER_NAMED, "the base carries %s %r, made after the park, naming the task" % (named[0][:8], named[1][:90])
    if OVER_ADDED in ends:
        new = _plan.file_list(_taskfile.field(facts.text(task) or "", "new_files"))
        added = facts.added_since(new, at) if new and all(facts.exists(p) for p in new) else ""
        if added:
            return OVER_ADDED, "the files the task was to create (%s) were added on the base after the park (%s)" % (", ".join(new)[:120], added[:8])
    paths = red_test_paths(why) if ends == _RED_ENDS else []
    if paths and all(not facts.exists(p) for p in paths):
        return OVER_RED_GONE, "the red test %s is gone from the base" % ", ".join(paths)[:160]
    moved = [p for p in paths if facts.changed_since(p, at)]
    if moved:
        return OVER_RED_MOVED, "the base changed the red test %s after the park: the next room measures it again" % ", ".join(moved)[:160]
    return "", ""


def close_park(folder, project, task, why, now=None):
    """Close the stored park of `task` (`CLOSED`, `closed_why`): it holds nobody from now on and stays as a record. True when one was open."""
    key = "%s/%s" % (project, task)

    def put(store):
        entry = store.get(key)
        if not isinstance(entry, dict) or entry.get(CLOSED):
            return False
        entry[CLOSED], entry["closed_why"] = now or time.time(), str(why)[:300]
        return True
    return _parks_update(folder, FILE, put)


# ------------------------------------------------------------------------------------ the final attempt before the owner card (2026-11-11)
#
# Owner, 2026-11-11: a burned task is the owner's card only when the rig has no move left. After the re-cut (`recut_state`) or where no cut is possible, ONE
# room on the strongest free lane whose head clears the rating floor of the task's size (`panel.attemptlane.final_lane`), per version of the task file
# (`editsig.version_tag`): the hard cap. Its rooms are the ones the burn decisions read from then on; when it burns too the card says what was tried.
FINAL_FILE = "final-attempts.json"
FINAL_SETTING = "lifecycle.final_attempt"
FINAL_DUE, FINAL_MADE, FINAL_NONE = "due", "made", "none"


def final_on():
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(FINAL_SETTING))
    except Exception:                                             # noqa: BLE001 - the default is the new behaviour
        return True


def read_finals(folder):
    return _parks_json(os.path.join(folder, FINAL_FILE)) if folder else {}


def final_entry(folder, project, task, version):
    """The final attempt recorded for this `version` of the task file, {} when none."""
    entry = read_finals(folder).get("%s/%s" % (project, task)) or {}
    return entry if entry.get("version") == str(version) else {}


def final_state(folder, project, task, version):
    """`FINAL_DUE` (none made for this version: the rig's next move), `FINAL_MADE` (a room was opened on its lane) or `FINAL_NONE` (no lane cleared the
    floor: the owner's card); "" when the setting is off or there is no folder."""
    if not folder or not final_on():
        return ""
    entry = final_entry(folder, project, task, version)
    if not entry:
        return FINAL_DUE
    return FINAL_MADE if entry.get("lane") else FINAL_NONE


def note_final(folder, project, task, version, lane, why, room="", tried="", now=None):
    """Record the one final attempt of `task` for `version`: its `lane` ("" = none cleared the floor), `why`, the room opened on it, what was tried before."""
    key = "%s/%s" % (project, task)
    entry = {"version": str(version), "lane": str(lane or ""), "why": str(why)[:300], "room": str(room or "")[:8], "tried": str(tried)[:300],
             "at": now or time.time()}

    def put(store):
        old = store.get(key) or {}
        if old.get("version") == entry["version"] and (old.get("room") or not entry["room"]) and old.get("lane") == entry["lane"]:
            return False
        store[key] = entry
        return True
    return _parks_update(folder, FINAL_FILE, put)


def task_version(folder, project, task):
    """The version tag of the task file as the rig counts it (`editsig.version_tag`: owner edits only): what a final attempt is counted per."""
    return _editsig.version_tag(_editsig.read_sig_store(folder).get(_editsig.sig_key(project, task)) if folder else None)


def final_due(rows, folder, root, project, task):
    """True when the task's rooms burned it for the owner (`burn_hold`, read since the brief last changed), its parent re-cut is not due, and its one
    final attempt is still due for this version: the reading `owner_hold_detail` answers "" for and `panel.attemptlane` opens the room on."""
    version = task_version(folder, project, task)
    if final_state(folder, project, task, version) != FINAL_DUE:
        return False
    kind, _why = burn_hold(rows, project, task, since=brief_since(folder, project, task), root=root)
    return bool(kind) and recut_state(folder, root, project, task) != RECUT_DUE


def tried_before(folder, root, project, task):
    """What the rig tried on a burned task before its final attempt, as a phrase for the owner card: the one re-cut of its parent, or a cut of it."""
    if recut_state(folder, root, project, task) == RECUT_USED:
        parent = stage_parent(root, project, task)
        entry = read_recuts(folder).get("%s/%s" % (project, parent)) or {}
        return "its parent %s was re-cut once (%s)" % (parent, ", ".join(entry.get("stages") or []) or entry.get("status") or "?")
    return "the ladder's rungs (%s)" % (cut_state(root, project, task) == "no" and "the stage cannot be cut" or "the cut")


def final_sentence(entry):
    """What the owner card says was tried, from the final attempt's record."""
    if not entry:
        return ""
    if not entry.get("lane"):
        return "; no final attempt: %s" % (entry.get("why") or "no lane cleared the floor")
    return "; tried: %sa final attempt on %s (room %s) - it burned too" % ((entry.get("tried") + ", ") if entry.get("tried") else "", entry["lane"],
                                                                       entry.get("room") or "?")


def owner_hold_detail(rows, parks, project, task, cleared, root="", folder="", sig="", now=None, write=True, continuing="", tip_check=False):
    """`(kind, sentence)` that holds `task` for the owner, `("", "")` when nothing does. THE one reading of "no further room on this task" that the
    dispatcher (`rig-autodispatch.judge_task`) and the bridge (`admission.task_hold_refusal`: every heir, findings room and fix round) share, and the
    panel's card words (`kind`: a park kind, `ladder`, `rejected`, `carried`, `ready_unmerged`).
    `rows` are the goal records (`load_rows`), `parks` the park store (`read_parks`), `cleared` the epoch the task file's `cleared_on` FIRST reached the rig
    (`editsig.cleared_used`: a value is used once), `root` the projects root (the stage-0 carry, the file's brief hash) and `folder` the goal-records
    folder, which holds the stores of the file's version and the rooms ledger (`sig`: the brief hash when the caller has the text but not the file).
    Causes: a park (lifted by a once-used `cleared_on`; the kinds tied to the file's version also by an owner edit, a `ladder` one by an edit
    too), the caps, a ladder that ended in `park` (or in `split` for a stage the splitter cannot cut), `MAX_REJECTED` rooms rejected by their own review
    since the last approval - these burn decisions count the rooms since the brief last changed (`brief_since`), so a `cleared_on` alone never reopens
    a brief its rooms burned. Before them, the work that waits for the owner: a stage-0 branch carried to the last stage, and a branch that is
    green, approved and unmerged; before all of them, a hold by a person or an agent that took the task by hand (`common.holds`, kind `held`)."""
    now = time.time() if now is None else now
    key = "%s/%s" % (project, task)
    taken = _holds.active(folder, project, task, now)
    if taken:                            # somebody took the task by hand (`common.holds`): first of all, and no `cleared_on` lifts it - only its end or a release
        return _holds.HELD, _holds.sentence(taken, now)
    entry = {}
    if folder:
        sig = sig or (_editsig.file_sig(root, project, task) if root else "")
        entry = _editsig.observe(folder, project, task, sig, now, write=write) if sig else (_editsig.read_sig_store(folder).get(key) or {})
    # a piece of work that waits for the owner outranks every park and cap: a counted failure does not undo a branch that works
    # (vbb-ux-delete-confirm-to-undo-toast, 2026-10-26: room cbb5cab3 green, approved, mergeable - shown as given up on the attempts cap)
    carried = carried_room(rows, project, task, root or None)
    if carried:                          # a stage 0 that passed its gate is never merged alone, and another room on it would only redo it
        # (a stage 0 whose approved head is gone is no carry: it is released here and gets a new room; the last stage waits on it)
        return "carried", ("room %s's stage-0 branch %s is approved and carried to the last stage: it is not merged on its own and gets no new room"
                           % (str(carried.get("_cid") or "?")[:8], carried.get("branch")))
    ready = ready_unmerged(rows, project, task, (root or "") if tip_check else "")   # `tip_check`: the dispatch decisions read the branch head; a listing of rows does not (one git call per row)
    if ready:
        if not waits_for_merge(ready):
            return READY, ("room %s's branch %s is green by the rig's own measurement of its head and not merged - it goes to review and merge, "
                           "not to another room that would redo it" % (str(ready.get("_cid") or "?")[:8], ready.get("branch")))
        return READY, ("room %s's branch %s is green and review-approved but not merged - the task waits for the owner's merge, "
                                  "not another attempt" % (str(ready.get("_cid") or "?")[:8], ready.get("branch")))
    park = (parks or {}).get(key)
    if park and park_over(park, rows, project, task, entry)[0]:
        park = None                       # its cause is gone (`park_over`): a merged room, a newer attempt, an owner edit, the rig's own refusal
    version = _editsig.version_tag(entry)
    final = final_state(folder, project, task, version)
    if park and park.get("kind") == "ladder" and final == FINAL_DUE:
        park = None                       # a ladder park made before the final attempt: the burn decisions below give the task that attempt first
    if park and park.get("kind") in CAP_WAITS and caps_wait():
        park = None                       # a cap is a counter (`_cap_hold` below reads it now), never an owner park a dead room once filled
    if entry.get("_new") and park and park.get("kind") in SIG_KINDS and str(park.get("sig") or "").startswith("v") and write:
        # the store has no entry for the task (lost, or never written): that is "version unknown", never an edit - the park's own version stands
        _editsig.adopt_version(folder, project, task, park["sig"])
        entry = dict(entry, version=int(str(park["sig"])[1:] or 0))
    elif entry.get("_new") and park and park.get("kind") in SIG_KINDS:
        entry = dict(entry, version=int(str(park.get("sig") or "v0")[1:] or 0))
    if park and park.get("kind") in FILE_KINDS:
        # the split ended with a person, or the check is green on the base: held while the file is the version that ended so, whatever `cleared_on` says
        now_sig = task_sig(root, project, task) if root else ""
        if (now_sig and now_sig != park.get("sig")) or (not now_sig and lifted(park, cleared)):
            park = None
        elif park["kind"] == CHECK_GREEN and (continuing or approved_room(rows, project, task)):
            # "green on the base before any work" is about opening a NEW room. A room being continued (its heir, its fix round) carries its own
            # work and its own check result, and a branch its review approved is the owner's merge decision, not "nothing to do": 47b80640's
            # heir was refused by this park, the room marked `task_parked`, and its reviewed fix showed as a given-up task (2026-10-23)
            park = None
        elif fixes_on() and (park["kind"] == SPLIT_PERSON or _taskfile.is_rig_written(_task_text(root, project, task) or "")):
            # (`lifecycle.who_fixes`) the rig's own file green on the base is closed as done by the dispatcher's next measurement (`eligibility.check_on_base`),
            # and a split the rules refused for its form is the splitter's to cut again (`picking`): neither is the owner's card
            park = None
        elif park["kind"] == CHECK_GREEN:
            return CHECK_GREEN, "%s: not dispatched again until the task file changes" % (park.get("why") or "its check is green on the base before any work")
        else:
            return SPLIT_PERSON, "the split of the task ended with a person (%s): not asked again until the task file changes" % (park.get("why") or "no reason kept")
    elif park and park.get("kind") in SIG_KINDS and entry and _editsig.version_tag(entry) != park.get("sig"):
        park = None                                             # the brief was edited by the owner since: the park is of the old version
    if park and park.get("kind") in ("ladder", "rejected") and approved_after(rows, project, task, park.get("at")):
        park = None                                             # made on the ladder's counts (carried ones too): a room's own review approved since
    edited = float(entry.get("owner_edit_at") or 0) if entry else 0.0
    if park and park.get("kind") == "ladder" and edited > float(park.get("at") or 0):
        park = None                                             # the owner rewrote the brief its rooms burned: the burn decisions below read the new one
    if park and park.get("kind") == "ladder" and root and cut_state(root, project, task) == "yes":
        park = None                                             # a stage parked before a stage could be cut again: the decisions below cut it now
    if park and park.get("kind") == "ladder" and recut_state(folder, root, project, task) == RECUT_DUE:
        park = None                                             # a stage of a stage parked before its parent could be re-cut: the decisions below re-cut it now
    if park and not lifted(park, cleared):
        return str(park.get("kind") or "parked"), "parked for the owner (%s, room %s, %s): %s" % (
            park.get("kind") or "?", park.get("cid") or "?", park.get("branch") or "no branch", park.get("why") or "")
    if entry:
        capped = _cap_hold(entry, project, task, cleared, folder, now, continuing, rows=rows)
        if capped[0]:
            return capped
    # the burn decisions read the rooms made since the brief last changed (`brief_since`), never since a `cleared_on`: clearing a park does not
    # reopen the brief its rooms burned (owner, 2026-10-24)
    burned = edited or None              # `brief_since`, from the entry this reading already has
    made = final_entry(folder, project, task, version) if final in (FINAL_MADE, FINAL_NONE) else {}
    if final == FINAL_MADE:              # the final attempt's rooms are the ones a burn decision reads from then on
        burned = max(float(burned or 0), float(made.get("at") or 0)) or None
    kind, why = burn_hold(rows, project, task, since=burned, root=root)
    if not kind:                         # (a task whose ladder ended in `split` is cut into stages by pick_after_split, not held)
        return "", ""
    recut = recut_state(folder, root, project, task)
    if recut == RECUT_DUE:               # a stage of a stage its rooms burned (its ladder, or its rejected rooms): its PARENT is re-cut once by the
        return "", ""                    # dispatcher (`dispatcher.picking`) - the rig's step, nobody's card
    if final == FINAL_DUE:               # the rig's last move before the card: one room on the strongest lane over the floor (`attemptlane.final_lane`)
        return "", ""
    return kind, why + ("; its parent was re-cut once already and its stage burned again" if recut == RECUT_USED else "") + final_sentence(made)


def owner_hold(rows, parks, project, task, cleared, root="", folder="", sig="", now=None, write=True, continuing=""):
    """The sentence of `owner_hold_detail`, "" when nothing holds the task for the owner."""
    return owner_hold_detail(rows, parks, project, task, cleared, root, folder, sig, now, write, continuing)[1]


def file_hold(fields, in_done=False, now=None, parent_done=""):
    """The sentence when the task FILE itself says no room: it sits in `docs/TASKS/done/`, or it says `blocked_on:` and no
    `cleared_on:` dated today or later clears it (an older date is a mark's clearing, not the owner's answer to the block). `parent_done` is the id of the stage's parent
    when that parent is under `done/` (`taskfile.parent_in_done`): a parent merged whole leaves its stages pointless."""
    if in_done:
        return "the task file is under docs/TASKS/done/"
    if parent_done:
        return "its parent %s is under docs/TASKS/done/: it merged whole, so this stage has nothing left to do" % parent_done
    said = str((fields or {}).get("blocked_on") or "").strip()
    if not said:
        return ""
    cleared = cleared_epoch((fields or {}).get("cleared_on"))
    if cleared is not None and cleared >= (now if now is not None else time.time()):
        return ""
    return "%s: blocked_on: %s" % (BLOCKED_SAYS, said[:90])


BLOCKED_SAYS = "the file says it is blocked"      # what `file_hold` says of a `blocked_on:`; an umbrella's is worded by `umbrella_wait` instead
STAGES_SHOWN = 6


def umbrella_wait(task, blocked, fields, stages):
    """The sentence for an UMBRELLA - a split parent whose `blocked_on:` is "split into <its stages> ..." - instead of `file_hold`'s `blocked` ("the file says
    it is blocked": the advice to remove `blocked_on:` is wrong for it, nothing is to be done, it closes itself when its stages merge); "" for any other
    `blocked` sentence or any other `blocked_on:` (a person, an external fact: the plain sentence stands). `stages`: the ids of its stages still open
    (`taskfile.umbrella_stages`), shown as `s4, s5`."""
    if not blocked.startswith(BLOCKED_SAYS) or not str((fields or {}).get("blocked_on") or "").strip().startswith(_taskfile.SPLIT_INTO):
        return ""
    labels = [_taskfile.stage_label(task, stage) for stage in stages or []]
    if not labels:
        return "waits for its stages (closes itself when they merge)"
    more = len(labels) - STAGES_SHOWN
    return "waits for its stages: %s (closes itself when they merge)" % (", ".join(labels[:STAGES_SHOWN]) + (", +%d" % more if more > 0 else ""))


__all__ = ["OVER_NEWER", "OVER_MERGED", "OVER_EDITED", "OVER_REQUEUED", "OVER_NAMED", "OVER_ADDED", "OVER_REFUSAL", "OVER_RED_GONE", "OVER_RED_MOVED", "LANDED", "PARK_ENDS", "red_test_paths", "names_task", "park_over", "close_park",
           "FINAL_FILE", "FINAL_SETTING", "FINAL_DUE", "FINAL_MADE", "FINAL_NONE", "final_on", "read_finals", "final_entry", "final_state", "note_final", "task_version", "final_due", "tried_before", "final_sentence",
           "GATE_PROOF_FILE", "gate_proof_kept", "take_gate_proofs", "RECUT_DUE", "RECUT_FILE", "RECUT_SETTING", "RECUT_USED", "note_recut", "read_recuts", "recut_on", "recut_state", "stage_parent",
           "stage_depth", "burn_hold", "CAP_WAITS", "CAPS_SETTING", "WAIT_DIGEST_DAYS", "caps_wait", "wait_fields", "wait_since", "worked_rooms", "approved_after", "approved_room", "dispatch_base", "NO_CLEAR", "READY", "attempt_decision", "brief_since", "cleared_since", "cut_possible", "cut_state", "real_attempts", "auto_round_coming", "cleared_epoch", "owner_hold", "owner_hold_detail", "SIG_KINDS", "task_sig", "SPLIT_PERSON", "CHECK_GREEN", "FILE_KINDS", "file_hold", "BROKEN_FILE", "clear_base_broken", "note_base_broken", "read_base_broken", "FILE", "CLOSED", "FIX_HOLD_S", "MAX_HEIRS", "MAX_REJECTED", "awaiting_fix_round", "red_gate_rounds_waiting", "waiting_rounds", "blockers", "carried_findings", "chain_of", "failed_file_count", "handovers_word", "ladder_end",
           "has_own_review", "lifted", "load_rows", "newest_rejected", "park", "read_parks",
           "ready_unmerged", "STAGE0_EXPECT", "carried_branches", "carried_from_names", "merged_carries", "open_carry_names", "carried_room", "carried_sha", "commit_exists", "is_carried", "red_signature", "rejected_by_review", "rejected_hold", "should_park", "task_rooms", "umbrella_wait", "BLOCKED_SAYS", "waits_for_merge"]
