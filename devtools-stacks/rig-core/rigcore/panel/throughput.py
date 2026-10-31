"""`rigcore.panel.throughput` - the dashboard's throughput and health readings (`GET /api/dash/throughput`, `/api/dash/health`).

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). Every figure is read from a
record something else already writes (decision results, room-audit.json, the dispatch journals, merge commit messages) and a figure
that cannot be measured reads as `None`, never a confident zero. Review-server's own globals (`ACTION_LOG`, `cached`, `git_in`, ...)
are reached lazily through `_legacy_panel`, always inside a function body."""

import calendar
import os
import re
import subprocess
import time

import rigcore.common.filestore as _fs
import rigcore.common.settings as rig_settings
import rigcore.common.taskfile as _taskfile
import rigcore.panel.stores as _stores
from rigcore import _legacy_panel
import rigcore.panel.dash_rooms as _dash_rooms
import rigcore.panel.dash_tables as _dash_tables
import rigcore.panel.rooms as _rooms


# ------------------------------------------------------------------------------- throughput (dash_throughput)
#
# rig-panel-2026-09-28-the-dashboard-shows-throughput: "Пропускна здатність" - honest throughput
# numbers for /dash, over the last 1/7/30 days. Every figure here is read from a record something else
# already writes for its own reason (a decision.result, room-outcome-audit's own room-audit.json, the
# two dispatch journals, a merge commit's own message, dash_rooms()'s own live rows) - nothing is
# invented, and a figure this file cannot measure reads as `None` (the JS shows "—" and the reason)
# rather than a confident zero.
THROUGHPUT_WINDOWS_DAYS = (1, 7, 30)
# rig-autodispatch.timer's own OnUnitActiveSec - the fallback gap credited to the last cycle in a
# window, which has no next cycle to measure a real gap against.
THROUGHPUT_CYCLE_SECONDS = 180
_TP_MERGE_TEXT_RE = re.compile(r"Злито в ([^:]+):\s*(.+?)\.\s*Гілку видалено", re.UNICODE)
_TP_JOURNAL_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})")
_TP_DISPATCHED_RE = re.compile(r"dispatched: room (\S+) on (\S+)")
_TP_LANES_RE = re.compile(r"^lanes in use: (\d+) of (\d+)")
_TP_ELIGIBLE_RE = re.compile(r"^eligible \((\d+)\), best first:")
_TP_DONE_COMMIT_RE = re.compile(r"^file: (.+?) merged(?: (?:at |\()([0-9a-f]{7,40})\)?)?, task moved to done/$")   # group 2: the merge it names
_TP_ACTIONS_DISPATCH_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) dispatch (\S+) ->")


def _tp_parse_iso_z(stamp):
    """Epoch seconds for a `decision.result` `at` stamp ("...T...Z", optional fractional seconds) -
    the same read `dash_rooms()` already gives `conv["created_at"]`, isolated here so one bad stamp
    cannot take the whole section down."""
    try:
        base = str(stamp).split(".")[0]
        if base.endswith("Z"):
            base = base[:-1]
        return calendar.timegm(time.strptime(base, "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError, AttributeError):
        return None


def _tp_parse_journal_ts(line):
    """Epoch seconds off a `journalctl -o short-iso --utc` line's own leading timestamp, or None.
    `--utc` is passed by every caller below, so this never has to guess a host's local offset."""
    match = _TP_JOURNAL_TS_RE.match(line)
    if not match:
        return None
    try:
        return calendar.timegm(time.strptime(match.group(1) + "T" + match.group(2), "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def _tp_journal_message(line):
    """The text after `unit[pid]: ` on one `journalctl -o short-iso` line, or "" if the line does not
    have that shape (a wrapped continuation, say)."""
    match = re.match(r"^\S+\s+\S+\s+\S+\[\d+\]:\s?(.*)$", line)
    return match.group(1) if match else ""


def _tp_journalctl(unit, since_arg, timeout=25):
    """Raw `journalctl -u unit -o short-iso --utc --since <since_arg>` output, or None on any failure -
    a systemd/journald hiccup must read as "unmeasured", never as "zero rooms started"."""
    try:
        done = subprocess.run(["journalctl", "-u", unit, "--no-pager", "-o", "short-iso", "--utc",
                              "--since", since_arg], capture_output=True, text=True, timeout=timeout)
        if done.returncode != 0:
            return None
        return done.stdout
    except Exception:                                                  # noqa: BLE001
        return None


def throughput_merged_decisions():
    """Every `reviews/*.decision.result` recording a real merge: `[{"cid", "at" (epoch), "projects":
    [...], "branch", "text"}]`, or `None` if `REVIEW_DIR` could not be listed at all.

    Reads `decision_result()` (bridge.py) - `state == "merged"` is only ever written by
    `card_merge()`'s own success return, whose sentence ("Злито в %s: %s. Гілку видалено, проект
    відпущено.") is the only place a project name reaches this file: bridge.py's `results` argument to
    `decision_result()` is declared but never actually passed by either call site, so the `results`
    list on disk is always `[]` - the project has to be read out of the Ukrainian sentence instead."""
    if not os.path.isdir(_legacy_panel.REVIEW_DIR):
        return None
    out = []
    for name in _fs.names(_legacy_panel.REVIEW_DIR, ".decision.result"):
        body = _fs.read_json(os.path.join(_legacy_panel.REVIEW_DIR, name), None, dict)
        if not body or body.get("state") != "merged":
            continue
        at = _tp_parse_iso_z(body.get("at"))
        if at is None:
            continue
        text = str(body.get("text") or "")
        match = _TP_MERGE_TEXT_RE.search(text)
        projects = []
        if match:
            for chunk in match.group(2).split(", "):
                piece = chunk.strip().rsplit(" ", 1)
                if len(piece) == 2:
                    projects.append(piece[0].strip())
        out.append({"cid": str(body.get("cid") or ""), "at": at,
                   "branch": match.group(1).strip() if match else "", "projects": projects, "text": text})
    return out


def _tp_all_projects():
    """Every project directory this host tracks `docs/TASKS` for - the same two-depth walk
    `dash_tasks()` already uses (kept separate rather than shared: that one is a closure inside
    `dash_tasks()`, and duplicating a few lines here is cheaper than exporting it for one more caller).
    `None` only when `PROJECTS_ROOT` itself could not be listed - an empty list is a legitimate answer
    (this host tracks no projects), `None` is "could not check"."""
    if not os.path.isdir(_legacy_panel.PROJECTS_ROOT):
        return None
    return _stores.project_dirs()


def throughput_done_commits(days=30):
    """`[{"project", "at" (epoch), "sha", "slug"}]` for every "file: <slug> merged, task moved to
    done/" commit (`_close_task_file_after_merge()`, bridge.py) in the last `days` days, across every
    project - the direct evidence a task file actually moved, independent of whether a decision.result
    exists for it at all (an owner's `close_task_by_hand()` merge, or a commit from before this feature
    existed, leaves no decision record). `None` when the project list itself could not be read."""
    projects = _tp_all_projects()
    if projects is None:
        return None
    out = []
    for project in projects:
        root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
        # Which history: every ref but the task store (a replay of the base's closes would count each of them twice), or - once the project's
        # history is read from the store (`taskfile.history_rev`) - the store alone.
        history = _taskfile.history_rev(root, "")
        revs = [history] if _taskfile.uses_store(history) else ["--exclude=" + _taskfile.TASKS_REF, "--all"]
        text = _legacy_panel.git_in(root, "log", *revs, "--since=%d days ago" % (days + 1),
                      "--grep=task moved to done/", "--format=%x02%H%x01%ct%x01%B", timeout=20)
        base = _legacy_panel.base_branch(project)
        for record in text.split("\x02"):
            parts = record.split("\x01")
            if len(parts) != 3:
                continue
            sha, ct, body = parts[0].strip(), parts[1], parts[2]
            try:
                at = int(ct)
            except ValueError:
                continue
            # the close line is the subject of a close commit of its own, or a line of the body of a squashed merge (`merge.squash`)
            match = next((m for m in (_TP_DONE_COMMIT_RE.match(ln.strip()) for ln in body.splitlines()) if m), None)
            # `in_base`: a closing commit that is not contained in the base branch is a close nobody merged
            # (rig-review-2026-10-12) - reported by whoever reads this list, never reverted here.
            reached = bool(base) and _legacy_panel.git_ok_in(root, "merge-base", "--is-ancestor", sha, base)
            if not reached and base and match and match.group(2) and _taskfile.uses_store(history):
                # a close commit of the STORE is not on the base: the merge it names is (`file: <slug> merged (<sha12>), task moved to done/`)
                reached = _legacy_panel.git_ok_in(root, "merge-base", "--is-ancestor", match.group(2), base)
            out.append({"project": project, "at": at, "sha": sha,
                       "slug": match.group(1) if match else "",
                       "in_base": reached})
    return out


def throughput_journal_dispatches(days=30):
    """`[{"at" (epoch), "cid8", "project", "task"}]` for every "dispatched: room %s on %s/%s" line
    rig-autodispatch's own journal carries in the last `days` days, or `None` when the journal itself
    could not be read - a caller can then tell "no rooms started" from "no journal to ask"."""
    text = _tp_journalctl("rig-autodispatch", "%d days ago" % days)
    if text is None:
        return None
    out = []
    for line in text.splitlines():
        message = _tp_journal_message(line)
        match = _TP_DISPATCHED_RE.search(message)
        if not match:
            continue
        at = _tp_parse_journal_ts(line)
        if at is None:
            continue
        cid8, where = match.group(1), match.group(2)
        project, _, task = where.rpartition("/")
        out.append({"at": at, "cid8": cid8, "project": project or where, "task": task or where})
    return out


def _tp_parse_lane_cycles(text):
    """`[(at, active, max_lanes, eligible)]` - one entry per "lanes in use: N of M" line, paired with
    whatever "eligible (K), best first:" line (K > 0 only - the scheduler never prints "eligible (0)")
    follows it before the *next* "lanes in use" line; `eligible` reads 0 when no such line follows."""
    cycles = []
    pending = None
    for line in text.splitlines():
        message = _tp_journal_message(line)
        lanes_match = _TP_LANES_RE.match(message)
        if lanes_match:
            if pending is not None:
                cycles.append(tuple(pending))
            at = _tp_parse_journal_ts(line)
            pending = [at, int(lanes_match.group(1)), int(lanes_match.group(2)), 0] if at is not None else None
            continue
        if pending is None:
            continue
        eligible_match = _TP_ELIGIBLE_RE.match(message)
        if eligible_match:
            pending[3] = int(eligible_match.group(1))
    if pending is not None:
        cycles.append(tuple(pending))
    return cycles


def throughput_lane_idle_hours(hours=24):
    """`(hours_idle, cycles_seen)` for the last `hours`: hours where the scheduler logged fewer active
    lanes than `rooms.max_running` while eligible work waited ("eligible (N)" > 0) - the honest read
    of "the rig could have been doing more". `(None, reason)` when the journal itself could not be
    read or held no dispatch cycle in the window."""
    text = _tp_journalctl("rig-autodispatch", "%d hours ago" % hours)
    if text is None:
        return None, "journalctl -u rig-autodispatch не читається"
    cycles = _tp_parse_lane_cycles(text)
    if not cycles:
        return None, "жодного циклу диспетчера в журналі за цей час"
    now = time.time()
    idle_seconds = 0.0
    for i, (at, active, _max_lanes, eligible) in enumerate(cycles):
        end = cycles[i + 1][0] if i + 1 < len(cycles) else min(now, at + THROUGHPUT_CYCLE_SECONDS)
        if end <= at:
            continue
        if active < rig_settings.get("rooms.max_running") and eligible > 0:
            idle_seconds += (end - at)
    return round(idle_seconds / 3600.0, 2), len(cycles)


def _tp_actions_log_tail(max_bytes=1_500_000):
    """The tail of `actions.log`, decoded - large enough to cover 30 days at this rig's current dispatch
    rate (~200 dispatch lines/week, measured 2026-09-27) without reading a file that only grows. `None`
    when the file cannot be read at all."""
    return _fs.read_tail(_legacy_panel.ACTION_LOG, max_bytes) if os.path.isfile(_legacy_panel.ACTION_LOG) else None


def throughput_actions_log_dispatches(days=30):
    """`[{"at" (epoch), "project", "task"}]` for every actions.log dispatch line that actually created
    a room (`'ok': True` and a `'cid'` in the same dict - see rig-autodispatch's own
    `_dispatch_line_made_a_room()`, duplicated here rather than imported: `rig-autodispatch` is a
    script, not a module, and this file must not import bridge.py either) in the last `days` days.
    `None` when `actions.log` itself could not be read."""
    text = _tp_actions_log_tail()
    if text is None:
        return None
    cutoff = time.time() - days * 86400
    out = []
    for line in text.splitlines():
        if " dispatch " not in line:
            continue
        segment = line.split(" caller=", 1)[0]
        if "'ok': True" not in segment or "'cid':" not in segment:
            continue
        match = _TP_ACTIONS_DISPATCH_RE.match(line)
        if not match:
            continue
        try:
            at = calendar.timegm(time.strptime(match.group(1) + " " + match.group(2), "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue
        if at < cutoff:
            continue
        where = match.group(3)
        project, _, task = where.rpartition("/")
        out.append({"at": at, "project": project or where, "task": task or where})
    return out


def throughput_audit_marks():
    """`[{"field" (told/retried/replaced), "task", "cid", "at" (epoch), "kind"}]` off
    room-outcome-audit's own `room-audit.json` - the same three fields `audit_verdicts()`
    (rig-autodispatch) reads, flattened to one list rather than folded per task, so this file can
    filter by `"at"` and bucket by `"kind"` without re-deriving rig-autodispatch's own "latest mark
    wins" rule (which answers a different question: what a *dispatch* decision should read, not how
    many rooms ended each way inside a window). `None` when the state file could not be read at all."""
    data = _fs.read_json(os.path.join(_legacy_panel.STATE_DIR, "room-audit.json"), None, dict)
    if data is None:
        return None
    out = []
    for field in ("told", "retried", "replaced"):
        for task, value in (data.get(field) or {}).items():
            if not isinstance(value, dict):
                continue
            out.append({"field": field, "task": task, "cid": str(value.get("cid") or ""),
                       "at": float(value.get("at") or 0), "kind": value.get("kind")})
    return out


def _tp_task_project_index():
    """`{task slug: project}` for every `docs/TASKS` file this host can see, open or already in
    `done/` - what lets the outcome marks above (keyed by a bare task slug, no project) join to a
    project for the per-project breakdown. `{}` (not None) when the project list could not be read -
    the join then simply finds nothing, same as for a slug genuinely not on disk."""
    index = {}
    projects = _tp_all_projects() or []
    for project in projects:
        base = os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS")
        if not os.path.isdir(base):
            continue
        for sub in (base, os.path.join(base, "done")):
            for name in _fs.names(sub, ".md"):
                index.setdefault(name[:-3], project)
    return index


def _tp_median(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    n = len(values)
    mid = n // 2
    return values[mid] if n % 2 else (values[mid - 1] + values[mid]) / 2.0


def _tp_dispatch_before(dispatches, cid8, at_or_before):
    """The latest dispatch (by `at`) journaled for `cid8` at or before `at_or_before`, or None - a room
    can be dispatched more than once under the same cid (a retry), and the merge is the outcome of
    whichever dispatch actually ran last."""
    best = None
    for entry in dispatches or []:
        if entry.get("cid8") != cid8 or entry["at"] > at_or_before:
            continue
        if best is None or entry["at"] > best["at"]:
            best = entry
    return best


def throughput_dispatch_to_merge_minutes(merges, journal_dispatches):
    """`(median_minutes_or_None, matched, total)` across `merges` - matched only where the journal
    (full cid vs. the journal's own 8-char prefix) names a dispatch for that cid at or before the
    merge. `journal_dispatches=None` (the journal could not be read) matches nothing, same shape as
    "no dispatch found" - the caller distinguishes the two through `sources_unmeasured` instead."""
    deltas = []
    for merge in merges:
        cid8 = str(merge.get("cid") or "")[:8]
        dispatch = _tp_dispatch_before(journal_dispatches, cid8, merge["at"])
        if dispatch is None:
            continue
        deltas.append((merge["at"] - dispatch["at"]) / 60.0)
    return _tp_median(deltas), len(deltas), len(merges)


def throughput_fix_rounds_and_calls(merges, room_rows):
    """`(fix_rounds_median, calls_total_or_None, refusals_total_or_None, matched, total)` across
    `merges`, joined to `room_rows` (`dash_rooms()`'s own rows) by cid. The live room list is not the
    system of record for a merge (`decision.result` is) - it is one call to the canvas, 40 conversations
    wide, so a merge older than that window simply cannot be matched, and this reports exactly that
    (`matched < total`) rather than reading the unmatched share as zero."""
    by_cid = {row.get("cid"): row for row in (room_rows or [])}
    rounds, calls, refusals, matched = [], 0, 0, 0
    for merge in merges:
        row = by_cid.get(merge.get("cid"))
        if row is None:
            continue
        matched += 1
        rounds.append(int(row.get("auto_fix_rounds") or 0))
        calls += int(row.get("calls") or 0)
        refusals += int(row.get("refusals") or 0)
    return (_tp_median(rounds), (calls if matched else None), (refusals if matched else None),
           matched, len(merges))


def _tp_window(days, now, merges, done_commits, journal_dispatches, marks):
    """One window's worth of the shape `dash_throughput()` returns under `by_window`, for the whole
    rig (not one project - see `_tp_project_breakdown()` for that). `merges` is always a list (an
    unreadable REVIEW_DIR reads as "no merges at all", the harshest honest answer); `done_commits`,
    `journal_dispatches` and `marks` may each be `None`, which propagates as `None` in every figure
    that depends on them rather than as a zero."""
    since = now - days * 86400
    win_merges = [m for m in merges if since <= m["at"] <= now]
    win_done = None if done_commits is None else [d for d in done_commits if since <= d["at"] <= now]
    win_marks = None if marks is None else [m for m in marks if since <= m["at"] <= now]

    outcomes = None
    if win_marks is not None:
        outcomes = {"empty": 0, "committed_no_writeup": 0, "unknown": 0, "replaced": 0}
        for mark in win_marks:
            if mark["field"] == "replaced":
                outcomes["replaced"] += 1
                continue
            kind = mark.get("kind") or "unknown"
            outcomes[kind if kind in outcomes else "unknown"] += 1

    return {
        "merged": {"decisions": len(win_merges),
                  "done_commits": None if win_done is None else len(win_done)},
        "rooms_started": {
            "journal": None if journal_dispatches is None else
                      sum(1 for d in journal_dispatches if since <= d["at"] <= now),
        },
        "outcomes": outcomes,
        "n_merged": len(win_merges),
    }


def _tp_project_breakdown(now, merges, journal_dispatches, marks, task_project):
    """Per-project rows for the same three windows, rendered by the page under `groupByProject()`
    (panel.js): merges (attributed to every project a cross-project merge names), rooms started (the
    journal's own project field) and outcomes (joined through `task_project`, since room-outcome-
    audit's marks carry a bare task slug, no project)."""
    names = set()
    for merge in merges:
        names.update(p for p in (merge.get("projects") or []) if p)
    if journal_dispatches:
        names.update(d["project"] for d in journal_dispatches if d.get("project"))
    if marks:
        names.update(task_project[m["task"]] for m in marks if m["task"] in task_project)

    out = {}
    for project in sorted(names):
        proj_merges = [m for m in merges if project in (m.get("projects") or [])]
        proj_journal = ([d for d in journal_dispatches if d["project"] == project]
                        if journal_dispatches is not None else None)
        proj_marks = ([m for m in marks if task_project.get(m["task"]) == project]
                     if marks is not None else None)
        by_window = {}
        for days in THROUGHPUT_WINDOWS_DAYS:
            since = now - days * 86400
            win_merges = [m for m in proj_merges if since <= m["at"] <= now]
            win_journal = (sum(1 for d in proj_journal if since <= d["at"] <= now)
                          if proj_journal is not None else None)
            outcomes = None
            if proj_marks is not None:
                outcomes = {"empty": 0, "committed_no_writeup": 0, "unknown": 0, "replaced": 0}
                for mark in proj_marks:
                    if not (since <= mark["at"] <= now):
                        continue
                    if mark["field"] == "replaced":
                        outcomes["replaced"] += 1
                        continue
                    kind = mark.get("kind") or "unknown"
                    outcomes[kind if kind in outcomes else "unknown"] += 1
            by_window[str(days)] = {"merged_decisions": len(win_merges),
                                    "rooms_started_journal": win_journal, "outcomes": outcomes}
        out[project] = {"windows": by_window}
    return out


def dash_throughput():
    """"Пропускна здатність" for /dash: merges, dispatches, outcomes, dispatch-to-merge time, fix
    rounds and calls/refusals per merged task, over the last 1/7/30 days, plus lane idle hours for the
    last 24h. Every figure names its own window and source (the JS's `title=`); one this file cannot
    read is `None` here (the JS shows "—" and the reason) rather than a confident zero."""
    def produce():
        now = time.time()
        merges = throughput_merged_decisions()
        done_commits = throughput_done_commits(30)
        journal_dispatches = throughput_journal_dispatches(30)
        actions_dispatches = throughput_actions_log_dispatches(30)
        marks = throughput_audit_marks()
        task_project = _tp_task_project_index()
        try:
            room_rows = (_dash_rooms.dash_rooms() or {}).get("rows") or []
        except Exception:                                            # noqa: BLE001
            room_rows = []
        idle_hours, idle_detail = throughput_lane_idle_hours(24)

        safe_merges = merges or []
        by_window = {}
        for days in THROUGHPUT_WINDOWS_DAYS:
            row = _tp_window(days, now, safe_merges, done_commits, journal_dispatches, marks)
            since = now - days * 86400
            win_merges = [m for m in safe_merges if since <= m["at"] <= now]
            dispatch_median, dispatch_matched, dispatch_total = throughput_dispatch_to_merge_minutes(
                win_merges, journal_dispatches)
            fix_median, calls_total, refusals_total, cr_matched, cr_total = throughput_fix_rounds_and_calls(
                win_merges, room_rows)
            row["rooms_started"]["actions_log"] = (None if actions_dispatches is None else
                sum(1 for d in actions_dispatches if since <= d["at"] <= now))
            row["dispatch_to_merge_minutes"] = {"median": dispatch_median, "matched": dispatch_matched,
                                               "of": dispatch_total}
            row["fix_rounds"] = {"median": fix_median, "matched": cr_matched, "of": cr_total}
            row["calls_refusals"] = {"calls": calls_total, "refusals": refusals_total,
                                    "matched": cr_matched, "of": cr_total}
            by_window[str(days)] = row

        return {
            "generated": _legacy_panel._epoch_iso(now),
            "windows_days": list(THROUGHPUT_WINDOWS_DAYS),
            "max_active_lanes": rig_settings.get("rooms.max_running"),
            "by_window": by_window,
            "lanes_idle_hours_24h": idle_hours,
            "lanes_idle_reason": idle_detail if idle_hours is None else "",
            "lanes_idle_cycles": idle_detail if idle_hours is not None else 0,
            "sources_unmeasured": {
                "merged_decisions": merges is None,
                "done_commits": done_commits is None,
                "rooms_started_journal": journal_dispatches is None,
                "rooms_started_actions_log": actions_dispatches is None,
                "outcomes": marks is None,
            },
            "projects": _tp_project_breakdown(now, safe_merges, journal_dispatches, marks, task_project),
        }
    return _legacy_panel.cached("dash_throughput", 30, produce)


def dash_health():
    """Does every source this page depends on answer, and how fresh is what it cannot ask live.

    A dashboard that cannot say "the gateway is not answering" reports zeros as if they were facts.
    """
    def produce():
        out = {"canvas": {"ok": False, "error": ""}, "gateway": {"ok": False, "error": "", "db": ""},
               "snapshot_minutes": None, "mirror_minutes": None, "projects": 0}
        # rig-panel-70: "the canvas is not answering" and "this panel has no canvas" are different
        # readings and this block must not print the first when the second is true. `off` is the
        # second; drawHealth() leaves the row out rather than showing a permanent red.
        if not _rooms.rooms_present():
            out["canvas"] = {"ok": False, "off": True, "error": "", "why": _rooms.rooms_state()["source"]}
        else:
            try:
                _legacy_panel.canvas("/api/conversations/search?limit=1", timeout=15)
                out["canvas"]["ok"] = True
            except Exception as error:                            # noqa: BLE001
                out["canvas"]["error"] = str(error)[:60]
        try:
            ready = _legacy_panel.fetch(_legacy_panel.LITELLM + "/health/readiness", _legacy_panel.litellm_key(), timeout=15)
            out["gateway"]["ok"] = str(ready.get("status")) == "healthy"
            out["gateway"]["db"] = str(ready.get("db") or "")
        except Exception as error:                                # noqa: BLE001
            out["gateway"]["error"] = str(error)[:60]
        for key, name in (("snapshot_minutes", "usage.json"), ("mirror_minutes", "config.yaml")):
            try:
                out[key] = (time.time() - os.path.getmtime(os.path.join(_legacy_panel.MIRROR, name))) / 60.0
            except OSError:
                out[key] = None
        out["projects"] = len(_dash_tables.dash_tasks())
        # Why nothing can be resumed right now, in one place, so the page never has to guess.
        out["lane_pause"] = _legacy_panel.lane_pause()
        out["guard"] = _stores.mirror_json("guard.json", {})          # the guard may not have run yet
        return out
    return _legacy_panel.cached("dash_health", 30, produce)


__all__ = ['THROUGHPUT_CYCLE_SECONDS', 'THROUGHPUT_WINDOWS_DAYS', '_TP_ACTIONS_DISPATCH_RE', '_TP_DISPATCHED_RE', '_TP_DONE_COMMIT_RE', '_TP_ELIGIBLE_RE', '_TP_JOURNAL_TS_RE', '_TP_LANES_RE', '_TP_MERGE_TEXT_RE', '_tp_actions_log_tail', '_tp_all_projects', '_tp_dispatch_before', '_tp_journal_message', '_tp_journalctl', '_tp_median', '_tp_parse_iso_z', '_tp_parse_journal_ts', '_tp_parse_lane_cycles', '_tp_project_breakdown', '_tp_task_project_index', '_tp_window', 'dash_health', 'dash_throughput', 'throughput_actions_log_dispatches', 'throughput_audit_marks', 'throughput_dispatch_to_merge_minutes', 'throughput_done_commits', 'throughput_fix_rounds_and_calls', 'throughput_journal_dispatches', 'throughput_lane_idle_hours', 'throughput_merged_decisions']
