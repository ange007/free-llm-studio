#!/usr/bin/env python3
"""Make the panel's room list something the owner can read at a glance: lane, verdict, cause of death.

The measurement that justifies this, taken on the devtools host on 2026-09-21 22:20-22:40 UTC:

  * `GET http://127.0.0.1:8099/api/dash/rooms` answered one row, and that row said, in full, what had
    become of the only conversation the rig holds:  `"status": "error"`.  Nothing else.  Not what killed
    it, not whether trying again could help, not whether anybody would ever come back to it.
  * The canvas *did* know.  The room's own last event, one request away:
        {"code": "MaxIterationsReached",
         "detail": "Agent reached maximum iterations limit (300).",
         "classification": {"kind": "agent_action", "retryable": false, "user_action": "none"}}
    `room-outcome-audit` reads exactly this and had already printed it at 22:24
    ("*A room's own error says trying again will not help.*").  The panel threw it on the floor.
  * `kind_of()` - the only thing the list said about what a room *is* - knows two things, reviewer and
    not-reviewer, from the `reviewof` tag.  So a `hookguard-probe` checkout, a reviewer and a dispatched
    task all rendered as the same kind of row.  Four such probe rooms sat in the list earlier the same
    day and the owner could not tell them from real work: "100500 зайвих незрозумілих кімнат".
  * At 21:07 the audit was reporting on eleven rooms (077ec99c, 7d1ba000, 79077a0c, 7a12e0da, b428503c,
    62b9d3f3, 9ef64ef8, 64f9ee49, ec726fc7, 751c5ec2, 21f5199c).  By 22:30 the canvas held one.  The
    list went from unreadably full to nearly empty without ever saying which of the two it was: the
    payload carried `rows` and no census, so a reader counting `rows` cannot tell "the canvas holds no
    conversations" from "the canvas could not be read".  Both answered `rows: []`.

What this installs, all of it derived from data the rig already writes - nothing is hidden, nothing is
deleted, and a failure becomes louder rather than quieter:

  server  `room_origin()`   who opened a room, from its own `source` tag, `reviewof`, or the
                            `projects`/`branch` pair `bridge.py`'s `tags_mirror` writes.
          `room_lane()`     which of four things a row is: machinery / work / loose / debris.
          `room_fail()`     the canvas's own verdict on a dead room - code, sentence, retryable.
          `room_verdict()`  what became of it, in one word, from fields the row already carried.
          `dash_rooms()`    carries all four per row, sorts the broken to the top, and returns a
                            `census`/`lanes`/`verdicts` block so an empty list can never read as an
                            unread one.
  page    three sections instead of one table.  Work is open.  Machinery and debris are folded behind a
          count that says how many and why they are folded.  A failed room is never in a fold - it is
          sorted to the top of the open section and carries the canvas's own error code beside it.

Idempotent: every edit is checked for before it is made, and the script is safe to run twice.
"""

import hashlib
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile

SLUG = "room-list-reads-at-a-glance"
LIVE = "/usr/local/bin/review-server"

# ─────────────────────────────── 1. the server half ───────────────────────────────

ANCHOR_HELPERS = """def dash_rooms():
    \"\"\"The conversations the server holds, with what they cost and how far they got.\"\"\"
"""

HELPERS = '''# ────────────────────────── what a room is, and what became of it ──────────────────────────
#
# rig-panel-90.  The complaint this answers is the owner's own: "100500 зайвих незрозумілих кімнат в
# панелі і в ТГ" - heaps of pointless rooms nobody can tell apart.  Measured 2026-09-21: the row carried
# `execution_status` and nothing else about a room's fate, and `kind_of()` knew only reviewer-or-not, so
# a `hookguard-probe` checkout and a dispatched task rendered identically.
#
# Two derived fields answer it, and neither invents anything.  Both read tags the dispatchers already
# write and events the canvas already records.
#
# `lane` - which of four things this row is.  Read in this order, because a reviewer carries a `branch`
# too and would otherwise land in `work`:
#
#   machinery  `reviewof` in its tags, or a `parent_conversation_id` from the canvas.  A reviewer
#              (`bridge.py`'s `start_reviewer`) or a child room.  The rig opened it; nobody filed it.
#   work       any of `task`, `project`, `projects`, `branch`.  Every path in this rig that opens a room
#              for a reason writes at least one of those: `dispatch_task()` here and `rig-autodispatch`
#              write `task`+`project` under `source=panel-dispatch`, and `bridge.py`'s `tags_mirror()`
#              writes `projects` and `branch` off the goal row (TAG_FIELDS).
#   loose      none of those, and still going.  Deliberately **not** debris: it is spending money right
#              now and nothing on the row says on whose behalf.  That is worse than noise, so it renders
#              with the work, in the open.
#   debris     none of those, and stopped.  Nothing ties it to a task, a project or a branch, so there
#              is nothing to come back to.  A probe checkout is exactly this shape.
#
# `verdict` - what became of it, in one word.  The raw `execution_status` stays beside it, on the page
# and in the payload: this is a *reading* of the server's word and must never be mistaken for it.
ROOM_ALIVE = ("running", "idle", "paused")
ROOM_WORK_TAGS = ("task", "project", "projects", "branch")


def room_origin(tags, parent):
    """(origin, why): who opened this room, and which field says so."""
    tags = tags or {}
    said = str(tags.get("source") or "").strip()
    if said:
        return said, "its own `source` tag says so"
    if str(tags.get("reviewof") or "").strip() or str(parent or "").strip():
        return "reviewer", "bridge.py's start_reviewer writes `reviewof`, and the canvas gives a child " \\
                           "room a parent_conversation_id"
    if str(tags.get("projects") or "").strip() or str(tags.get("branch") or "").strip():
        return "bridge", "no `source` tag, but bridge.py's tags_mirror wrote `projects`/`branch` from " \\
                         "its goal row"
    return "unknown", "no tag says who opened it - and no dispatch path in this rig leaves a room " \\
                      "untagged, so something opened this one outside them"


def room_lane(tags, parent, status, held, gave_up):
    """(lane, why) for one room. The note above says what each lane is grounded in."""
    tags = tags or {}
    if str(tags.get("reviewof") or "").strip():
        return "machinery", "a reviewer: its `reviewof` tag names the room it is reading"
    if str(parent or "").strip():
        return "machinery", "a child room: the canvas gave it a parent_conversation_id"
    named = [name for name in ROOM_WORK_TAGS if str(tags.get(name) or "").strip()]
    if named:
        return "work", "tagged %s" % ", ".join(named)
    if held or gave_up or str(status or "") in ROOM_ALIVE:
        return "loose", ("nothing ties it to a task, a project or a branch, and it is still %s - "
                         "something opened it and the list cannot say on whose behalf"
                         % (status or "unstated"))
    return "debris", ("nothing ties it to a task, a project or a branch, and it has stopped - there is "
                      "nothing left to come back to")


# A dead room's last event does not change, so this is cached hard; five minutes is short enough that a
# resumed room that dies again is re-read within one page refresh cycle.
ROOM_FAIL_TTL = 300


def room_fail(cid):
    """What the canvas itself said killed a room: its code, its sentence, and its own classification.

    The same read `room-outcome-audit`'s `last_error_event()` makes, and on purpose the same rule: only
    the room's **most recent** event counts, because a later `ActionEvent` means the room moved past the
    error on its own and there is nothing left to report.

    Measured on 902c23b8 (2026-09-21 22:20:30) -
        {"code": "MaxIterationsReached",
         "detail": "Agent reached maximum iterations limit (300).",
         "classification": {"kind": "agent_action", "retryable": false, "user_action": "none"}}
    - which is the whole of what the owner asked to be able to read without opening the canvas, one
    request away, on a page that was printing `error` and stopping there.

    `{}` on any failure to read: a room whose cause of death could not be fetched must still render, and
    an empty answer is visibly different from a room that ended on no error at all.
    """
    def produce():
        try:
            got = canvas("/api/conversations/%s/events/search?limit=1&sort_order=TIMESTAMP_DESC" % cid,
                         timeout=25)
        except Exception:                                          # noqa: BLE001
            return {}
        items = got.get("items") if isinstance(got, dict) else got
        event = (items or [None])[0]
        if not isinstance(event, dict) or str(event.get("kind")) != "ConversationErrorEvent":
            return {}
        mark = event.get("classification")
        mark = mark if isinstance(mark, dict) else {}
        return {"code": str(event.get("code") or ""),
                "detail": " ".join(str(event.get("detail") or "").split())[:240],
                "kind": str(mark.get("kind") or ""),
                "retryable": mark.get("retryable"),
                "action": str(mark.get("user_action") or "")}
    return cached("room_fail:%s" % cid, ROOM_FAIL_TTL, produce)


def room_verdict(row):
    """(verdict, why): what became of a room, from the fields the row already carries.

    `merged` and `mergeable` are two different facts and the page had neither.  `merged` is the bridge's
    own record that the branch went in (`TAG_FIELDS` -> `merged`); `mergeable` is `merge_allowed()`'s
    answer published as `mergeok`, which says the gate is open, not that anybody walked through it.
    """
    status = str(row.get("status") or "")
    if row.get("held_gave_up"):
        return "stranded", ("room-outcome-audit stopped holding it - it passed %s attempts or %s h and "
                            "needs a person" % (row.get("held_limit"), row.get("held_max_age_h")))
    if row.get("held"):
        return "retrying", ("room-outcome-audit is holding it: attempt %s%s"
                            % (row.get("held_attempts") or 0,
                               (" on lane %s" % row["held_lane"]) if row.get("held_lane") else ""))
    if status in ("running", "idle"):
        return "alive", "the canvas says it is %s" % status
    if status == "paused":
        return "paused", "the canvas says it is paused"
    if status in ("error", "stuck"):
        said = str(row.get("fail_detail") or "").strip()
        code = str(row.get("fail_code") or "").strip()
        if said or code:
            tail = "" if row.get("fail_retryable") is None else (
                " - the canvas classifies it as %s"
                % ("worth another try" if row["fail_retryable"] else "not worth another try"))
            return "failed", ("%s%s%s" % (code, (": " + said) if said else "", tail)).strip()
        return "failed", ("the canvas says `%s` and left no error event to read" % status)
    if status == "finished":
        if str(row.get("merged") or "").strip().lower() in TRUE_TAGS:
            return "merged", "the bridge recorded this branch as merged"
        if row.get("merge_ok"):
            return "mergeable", (row.get("merge_why")
                                 or "the merge gate is open; nothing has merged it yet")
        if str(row.get("outcome") or "") == CLOSING_OUTCOME:
            return "done", ("the room reported `done`; the merge gate is shut: %s"
                            % (row.get("merge_why") or "no reason published"))
        if str(row.get("outcome") or "").strip():
            return "finished", "the room stopped and reported `%s`" % row["outcome"]
        return "finished", "the room stopped without reporting an outcome at all"
    return (status or "unknown"), ("the canvas says `%s`" % status if status
                                   else "the canvas gave this room no execution_status")


# What the owner needs to see first.  A broken room goes to the top of the list, not to the bottom of it
# and not into a fold: the whole risk in answering a "too many rooms" complaint is that a failure gets
# quietly tidied away, and this ordering is the guard against that.
VERDICT_ORDER = {"failed": 0, "stranded": 1, "retrying": 2, "alive": 3, "paused": 4,
                 "mergeable": 5, "done": 6, "merged": 7, "finished": 8}


''' + ANCHOR_HELPERS

# ── the per-room computation, inside `one()` ──

ANCHOR_ONE = """            tags = conv.get("tags") or {}
            kind = kind_of({"review_of": tags.get("reviewof")})
            gate = room_gate(tags, conv["id"]) if kind == "task" else GATE_EMPTY
            return {
"""

ONE = """            tags = conv.get("tags") or {}
            kind = kind_of({"review_of": tags.get("reviewof")})
            gate = room_gate(tags, conv["id"]) if kind == "task" else GATE_EMPTY
            # rig-panel-90: provenance, lane and cause of death, in that order - the verdict below is
            # computed last because it reads the failure.  `room_fail()` is only called for a room the
            # canvas already says is broken, so a healthy list costs no extra request at all.
            parent = conv.get("parent_conversation_id") or ""
            origin, origin_why = room_origin(tags, parent)
            lane, lane_why = room_lane(tags, parent, conv.get("execution_status"),
                                       conv["id"] in held, conv["id"] in gave_up)
            fail = room_fail(conv["id"]) if conv.get("execution_status") in ("error", "stuck") else {}
            return {
"""

ANCHOR_TAIL = """                "held_gave_up": conv["id"] in gave_up,
            }
"""

TAIL = """                "held_gave_up": conv["id"] in gave_up,
                # rig-panel-90. Four answers the owner could not get off this list before:
                #   `origin`/`lane` - is this real work, or machinery, or debris nobody will return to;
                #   `fail_*`        - what killed it, in the canvas's own words, without opening it;
                #   `verdict`       - what became of it, in one word, with the sentence behind it.
                # `status` above is untouched and stays the authority: `verdict` is a reading of it.
                "parent": parent,
                "origin": origin,
                "origin_why": origin_why,
                "lane": lane,
                "lane_why": lane_why,
                "outcome": tags.get("outcome") or "",
                "outcome_note": tags.get("outcomenote") or "",
                "merged": tags.get("merged") or "",
                "fail_code": fail.get("code") or "",
                "fail_detail": fail.get("detail") or "",
                "fail_kind": fail.get("kind") or "",
                "fail_retryable": fail.get("retryable"),
                "fail_action": fail.get("action") or "",
            }
"""

ANCHOR_RETURN = """        rows.sort(key=lambda row: row["updated"], reverse=True)
        # A page that cannot reach the gateway shows the reason, not zeros in the money column.
        return {"error": "", "rows": rows, "keys_error": keys_why}
"""

RETURN = """        # rig-panel-90: the verdict is computed off the finished row, so it can read every field the
        # row carries (the gate, the hold, the failure) rather than a subset of them.
        for row in rows:
            row["verdict"], row["verdict_why"] = room_verdict(row)
        rows.sort(key=lambda row: row["updated"], reverse=True)
        # Stable, and second: newest-first inside each band, broken bands first.  A room that failed
        # must become *more* visible when the list is tidied, never less.
        rows.sort(key=lambda row: VERDICT_ORDER.get(row["verdict"], 9))
        lanes, verdicts = {}, {}
        for row in rows:
            lanes[row["lane"]] = lanes.get(row["lane"], 0) + 1
            verdicts[row["verdict"]] = verdicts.get(row["verdict"], 0) + 1
        # rig-panel-90: an empty list is a fact and must say which fact it is.  Until now `rows: []`
        # meant three different things - the integration is absent (501, with `status`), the canvas
        # could not be read (200, with `error`), or the canvas genuinely holds nothing (200, no error) -
        # and a reader counting `rows` could not tell them apart.  `census` is that sentence, always
        # present, so no caller has to infer it.
        census = ("the canvas holds %d conversation(s)%s" %
                  (len(rows), (": " + ", ".join("%d %s" % (count, name)
                                                for name, count in sorted(lanes.items())))
                   if lanes else " - nothing has been dispatched, or every room has been deleted"))
        # A page that cannot reach the gateway shows the reason, not zeros in the money column.
        return {"error": "", "rows": rows, "keys_error": keys_why,
                "lanes": lanes, "verdicts": verdicts, "census": census}
"""

# ─────────────────────────────── 2. the page half ───────────────────────────────

ANCHOR_JS_HEAD = """async function drawRooms(){
  const data = await get("/api/dash/rooms");
  if(data.error){ $("rooms").innerHTML = "<div class=err>" + esc(data.error) + "</div>"; return data; }
"""

JS_HELPERS = """// rig-panel-90. What a room's verdict looks like. `run`/`err`/`wait` are the three tints panel.css
// defines; anything else renders plain, which is the right weight for "it ended and nothing is owed".
// Named `ROOM_` and not `VERDICT_CLASS`: the lanes block above already owns that name for the gateway's
// own per-lane verdicts, and the two are different vocabularies on one page.
const ROOM_VERDICT_CLASS = {alive: "run", merged: "run", mergeable: "run", done: "",
                            retrying: "wait", paused: "wait", finished: "", debris: "",
                            failed: "err", stranded: "err"};

// The canvas's own word stays on the row next to the verdict. The verdict is this panel's reading of it
// and must never be mistaken for the server's answer - that is the difference between a dashboard and a
// story about one.
function verdictPill(r){
  const cls = ROOM_VERDICT_CLASS[r.verdict] === undefined ? "wait" : ROOM_VERDICT_CLASS[r.verdict];
  let out = "<span class='pill " + cls + "' title='" + esc(r.verdict_why || "") + "'>" +
            esc(t("verdict_" + r.verdict)) + "</span>";
  if(r.fail_code){
    out += " <span class='pill err' title='" + esc(r.fail_detail || "") + "'><code>" +
           esc(r.fail_code) + "</code></span>";
    if(r.fail_retryable === false)
      out += " <span class='pill err' title='" + esc(t("failFinalWhy")) + "'>" + t("failFinal") +
             "</span>";
    if(r.fail_retryable === true)
      out += " <span class='pill wait'>" + t("failRetry") + "</span>";
  }
  out += " <span class=sub title='" + esc(t("rawStatusWhy")) + "'>" + esc(r.status) + "</span>";
  return out;
}

const ORIGIN_KEY = {"panel-dispatch": "originDispatch", reviewer: "originReviewer",
                    bridge: "originBridge", unknown: "originUnknown"};

function originPill(r){
  if(!r.origin) return "";
  const key = ORIGIN_KEY[r.origin];
  const word = key ? t(key) : r.origin;
  const cls = r.origin === "unknown" ? "pill err" : "pill";
  return " <span class='" + cls + "' title='" + esc(r.origin_why || "") + "'>" + esc(word) + "</span>";
}

async function drawRooms(){
  const data = await get("/api/dash/rooms");
  if(data.error){ $("rooms").innerHTML = "<div class=err>" + esc(data.error) + "</div>"; return data; }
"""

ANCHOR_JS_TABLE_START = """  const roomTable = data.rows.length ? table(
    [t("colId"), t("colStatus"), t("colTask"), t("colQueue"), t("colModel"), t("colSteps"),
     t("colPrompt"), t("colCalls"), t("colSpend"), t("colFailures"),
     t("colStarted"), t("colFor"), t("colUpdated"), t("colOpen")],
    data.rows.map(r => [
      "<td><code>" + r.cid.slice(0, 8) + "</code></td>",
      // rig-panel-53: the gate pill, from the same renderer the overview row and the task modal
      // already use (`gateBits()`, unchanged) - only for a task row; a reviewer has no gate of its
      // own to show, so `finished` next to a shut gate does not read as done alone.
      "<td>" + statusPill(r.status) + (r.kind === "task" ? gateBits(r) : "") + heldBits(r) + "</td>",
      "<td>" + esc(r.task) + (r.project ? " <span class=pill>" + esc(r.project) + "</span>" : "") +"""

JS_TABLE_START = """  // rig-panel-90: one row builder, used by all three sections below, so a room that moves between
  // them keeps the same shape. Nothing is dropped from the list - the folded sections carry a count.
  const ROOM_HEAD = [t("colId"), t("colBecame"), t("colTask"), t("colQueue"), t("colModel"),
     t("colSteps"), t("colPrompt"), t("colCalls"), t("colSpend"), t("colFailures"),
     t("colStarted"), t("colFor"), t("colUpdated"), t("colOpen")];
  const roomCells = r => [
      "<td><code>" + r.cid.slice(0, 8) + "</code></td>",
      // rig-panel-53: the gate pill, from the same renderer the overview row and the task modal
      // already use (`gateBits()`, unchanged) - only for a task row; a reviewer has no gate of its
      // own to show, so `finished` next to a shut gate does not read as done alone.
      // rig-panel-90: `verdictPill()` replaces the bare `statusPill()` and keeps the raw status on
      // the row beside it - the reading and the server's own word, never one instead of the other.
      "<td>" + verdictPill(r) + (r.kind === "task" ? gateBits(r) : "") + heldBits(r) + "</td>",
      "<td>" + esc(r.task) + (r.project ? " <span class=pill>" + esc(r.project) + "</span>" : "") +
        originPill(r) +"""

ANCHOR_JS_TABLE_END = """        (r.status === "running"
          ? "" : " · <button class='pill btn' data-del='" + r.cid + "'>" + t("roomDelete") +
                 "</button>") + "</td>",
    ]), {name: "rooms", keys: [2, 1]}) : emptyNote("nothing", t("noRooms"));
"""

JS_TABLE_END = """        (r.status === "running"
          ? "" : " · <button class='pill btn' data-del='" + r.cid + "'>" + t("roomDelete") +
                 "</button>") + "</td>",
    ];

  // The three sections, and what each one is for.
  //
  //   work       what somebody asked for. Open, always. `loose` rooms - the ones no tag ties to any
  //              task - render here too and not in a fold: a room nobody can account for that is still
  //              spending is the loudest thing on this page, not the quietest.
  //   machinery  reviewers and child rooms. The rig opens these itself, one per room it reviews, and
  //              they doubled the length of the list for the owner while telling them nothing they had
  //              asked about. Folded, with a count, and one click from open.
  //   debris     rooms nothing will come back to: no task, no project, no branch, and stopped. Folded,
  //              with a count and the reason.
  //
  // Folded is not hidden. Every row is still in the payload, still in the DOM, still counted in the
  // summary line, and one click away. What is bought is that the first thing on the screen is the work.
  const of = lane => data.rows.filter(r => r.lane === lane);
  const section = (name, rows, open) => rows.length
    ? "<details" + (open ? " open" : "") + " style='margin:10px 0'>" +
      "<summary style='cursor:pointer;padding:5px 0;font-weight:600'>" + esc(t("lane_" + name)) +
      " <span class=sub>" + rows.length + " \\u00b7 " + esc(t("laneWhy_" + name)) + "</span></summary>" +
      table(ROOM_HEAD, rows.map(roomCells), {name: "rooms-" + name, keys: [2, 1]}) + "</details>"
    : "";
  const roomTable = data.rows.length
    ? "<div class=sub style='margin-bottom:6px'>" + esc(data.census || "") + "</div>" +
      section("work", of("work").concat(of("loose")), true) +
      section("machinery", of("machinery"), false) +
      section("debris", of("debris"), false)
    // An empty list says which kind of empty it is. It used to say "no rooms" whether the canvas held
    // nothing or could not be read, and those want different actions.
    : emptyNote("nothing", data.census || t("noRooms"));
"""

# ── the two dictionaries ──

ANCHOR_UK = """    updated: "оновлено", none: "—", noRooms: "кімнат немає", noData: "даних немає",
"""

UK = """    updated: "оновлено", none: "—", noRooms: "кімнат немає", noData: "даних немає",
    // rig-panel-90: що це за кімната і чим воно скінчилось.
    colBecame: "що сталося",
    verdict_alive: "працює", verdict_paused: "на паузі", verdict_retrying: "перезапускають",
    verdict_stranded: "застрягла — треба людина", verdict_failed: "впала",
    verdict_merged: "влита", verdict_mergeable: "готова до вливання", verdict_done: "зробила",
    verdict_finished: "скінчилась", verdict_unknown: "невідомо",
    failFinal: "повторювати марно", failRetry: "можна повторити",
    failFinalWhy: "канва сама позначила помилку як таку, що не минеться від повтору",
    rawStatusWhy: "слово канви, як є — решта в цій колонці це наше прочитання",
    lane_work: "Робота", lane_machinery: "Механіка", lane_debris: "Сміття",
    laneWhy_work: "кімнати, які хтось замовив: є задача, проект або гілка",
    laneWhy_machinery: "рев'юери й дочірні кімнати — їх відкриває сам ріг",
    laneWhy_debris: "ні задачі, ні проекту, ні гілки, і вже не працює — повертатись нема до чого",
    originDispatch: "з панелі", originReviewer: "рев'юер", originBridge: "з Телеграму",
    originUnknown: "невідомо ким",
"""

ANCHOR_EN = """    updated: "updated", none: "—", noRooms: "no rooms", noData: "no data",
"""

EN = """    updated: "updated", none: "—", noRooms: "no rooms", noData: "no data",
    // rig-panel-90: what a room is, and what became of it.
    colBecame: "what happened",
    verdict_alive: "alive", verdict_paused: "paused", verdict_retrying: "being retried",
    verdict_stranded: "stranded — needs a person", verdict_failed: "failed",
    verdict_merged: "merged", verdict_mergeable: "cleared to merge", verdict_done: "reported done",
    verdict_finished: "stopped", verdict_unknown: "unknown",
    failFinal: "retrying will not help", failRetry: "worth another try",
    failFinalWhy: "the canvas classified its own error as not retryable",
    rawStatusWhy: "the canvas's own word — everything else in this column is this panel reading it",
    lane_work: "Work", lane_machinery: "Machinery", lane_debris: "Debris",
    laneWhy_work: "rooms somebody asked for: a task, a project or a branch names them",
    laneWhy_machinery: "reviewers and child rooms — the rig opens these itself",
    laneWhy_debris: "no task, no project, no branch, and stopped — nothing to come back to",
    originDispatch: "panel dispatch", originReviewer: "reviewer", originBridge: "Telegram",
    originUnknown: "nobody knows",
"""

# ── a correction to the above, found by reading the installed build's own answer ──
#
# Measured on the live panel at 2026-09-21 23:08, minutes after the first install: 902c23b8 came back
#   "verdict": "retrying", "status": "error",
#   "fail_code": "MaxIterationsReached", "fail_retryable": false
# - room-outcome-audit had taken a hold on it, `room_verdict()` read the hold before the failure, and the
# one room in the whole rig that had died was filed on the page under "being retried".  That is exactly
# the mistake this change exists to prevent, reintroduced by this change.  A room whose own error the
# canvas classified `retryable: false` stays `failed`, and the hold on it becomes part of the sentence -
# because a hold on a room that cannot be helped by retrying is itself worth a person's attention.
#
# A separate edit rather than a rewrite of HELPERS above, so this script stays idempotent against the
# build already installed: it is applied after it on a fresh file and on its own on a patched one.
ANCHOR_DEAD_END = """    status = str(row.get("status") or "")
    if row.get("held_gave_up"):
        return "stranded", ("room-outcome-audit stopped holding it - it passed %s attempts or %s h and "
                            "needs a person" % (row.get("held_limit"), row.get("held_max_age_h")))
    if row.get("held"):
        return "retrying", ("room-outcome-audit is holding it: attempt %s%s"
                            % (row.get("held_attempts") or 0,
                               (" on lane %s" % row["held_lane"]) if row.get("held_lane") else ""))
"""

DEAD_END = """    status = str(row.get("status") or "")
    # `retryable: false` is the canvas's own word that another run cannot help. It outranks a hold:
    # measured 2026-09-21 23:08, the only broken room in the rig read as "being retried" because the
    # hold was tested first, which is the failure-goes-quiet mistake this whole change exists to stop.
    dead_end = row.get("fail_retryable") is False
    if row.get("held_gave_up"):
        return "stranded", ("room-outcome-audit stopped holding it - it passed %s attempts or %s h and "
                            "needs a person" % (row.get("held_limit"), row.get("held_max_age_h")))
    if row.get("held") and not dead_end:
        return "retrying", ("room-outcome-audit is holding it: attempt %s%s"
                            % (row.get("held_attempts") or 0,
                               (" on lane %s" % row["held_lane"]) if row.get("held_lane") else ""))
"""

ANCHOR_DEAD_END_WHY = """            return "failed", ("%s%s%s" % (code, (": " + said) if said else "", tail)).strip()
"""

DEAD_END_WHY = """            if row.get("held"):
                tail += (" - and room-outcome-audit is holding it anyway, which is worth a look on "
                         "its own")
            return "failed", ("%s%s%s" % (code, (": " + said) if said else "", tail)).strip()
"""

# (name, marker, anchor, replacement).  `marker` and not `replacement` is what "is this already
# installed?" is decided on, because two of these edits rewrite text an earlier one inserted: testing for
# the whole replacement would report the first edit as missing after the fifth had amended it, and - far
# worse - would then re-apply it, since its anchor survives inside its own replacement.  A marker is a
# short string that exists only after its own edit and is never touched by another.
# ── a second correction, and the same fault as the first one in a different place ──
#
# Measured on the live page at 2026-09-21 23:29, while the host was recovering from an I/O storm (load
# 25, `/mnt/mega` not answering): the one broken room rendered as "перезапускають" with no error code at
# all.  `room_fail()` had failed to reach the canvas, returned `{}`, and `cached()` stored that `{}` for
# five minutes - after which the page could not tell "this room ended on no error" from "I could not
# find out".  A failure that goes quiet because the thing that reads it had a bad minute is precisely
# what this task said must not happen.
#
# So: a failed read is never cached, and it is never `{}`.  It comes back marked, the row carries the
# mark, and the page says the cause could not be read and offers the canvas.
ANCHOR_UNREAD = """    def produce():
        try:
            got = canvas("/api/conversations/%s/events/search?limit=1&sort_order=TIMESTAMP_DESC" % cid,
                         timeout=25)
        except Exception:                                          # noqa: BLE001
            return {}
        items = got.get("items") if isinstance(got, dict) else got
        event = (items or [None])[0]
        if not isinstance(event, dict) or str(event.get("kind")) != "ConversationErrorEvent":
            return {}
        mark = event.get("classification")
        mark = mark if isinstance(mark, dict) else {}
        return {"code": str(event.get("code") or ""),
                "detail": " ".join(str(event.get("detail") or "").split())[:240],
                "kind": str(mark.get("kind") or ""),
                "retryable": mark.get("retryable"),
                "action": str(mark.get("user_action") or "")}
    return cached("room_fail:%s" % cid, ROOM_FAIL_TTL, produce)
"""

UNREAD = '''    key = "room_fail:%s" % cid
    now = time.time()
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and now - hit[0] < ROOM_FAIL_TTL:
            return hit[1]
    try:
        got = canvas("/api/conversations/%s/events/search?limit=1&sort_order=TIMESTAMP_DESC" % cid,
                     timeout=25)
    except Exception as error:                                     # noqa: BLE001
        # Deliberately **not** cached, and deliberately not `{}`.  Measured 2026-09-21 23:29: a canvas
        # that was busy for one minute put `{}` in the cache for five, and for those five minutes the
        # only failed room in the rig rendered with no cause and no code - indistinguishable from a room
        # that had ended cleanly.  An unread cause is its own answer and is retried on the next load.
        return {"unread": str(error)[:120] or error.__class__.__name__}
    items = got.get("items") if isinstance(got, dict) else got
    event = (items or [None])[0]
    if not isinstance(event, dict) or str(event.get("kind")) != "ConversationErrorEvent":
        value = {}                                                 # it really did not end on an error
    else:
        mark = event.get("classification")
        mark = mark if isinstance(mark, dict) else {}
        value = {"code": str(event.get("code") or ""),
                 "detail": " ".join(str(event.get("detail") or "").split())[:240],
                 "kind": str(mark.get("kind") or ""),
                 "retryable": mark.get("retryable"),
                 "action": str(mark.get("user_action") or "")}
    with _CACHE_LOCK:
        _CACHE[key] = (now, value)
    return value
'''

ANCHOR_UNREAD_ROW = """                "fail_retryable": fail.get("retryable"),
"""

UNREAD_ROW = """                "fail_retryable": fail.get("retryable"),
                # Why the cause is missing, when it is: "" means the room ended on no error, and a
                # sentence means the canvas could not be asked. Never the same field as `fail_code`.
                "fail_unread": fail.get("unread") or "",
"""

ANCHOR_UNREAD_VERDICT = """        return "failed", ("the canvas says `%s` and left no error event to read" % status)
"""

UNREAD_VERDICT = """        if row.get("fail_unread"):
            return "failed", ("the canvas says `%s`; its own reason for it could not be read (%s) - "
                              "open the room" % (status, row["fail_unread"]))
        return "failed", ("the canvas says `%s` and left no error event to read" % status)
"""

ANCHOR_UNREAD_PILL = """  if(r.fail_code){
"""

UNREAD_PILL = """  if(r.fail_unread){
    out += " <span class='pill err' title='" + esc(r.fail_unread) + "'>" + t("failUnread") + "</span>";
  }
  if(r.fail_code){
"""

# ── a third correction: a hold must not silence an unreadable failure either ──
#
# Measured 2026-09-21 23:32.  The canvas answers **500** on every per-conversation event route for
# 902c23b8 - `events/search` and `events/count` alike -
#     PermissionError: [Errno 13] Permission denied: '/workspace/.worktrees'
# because the room's worktree `/workspace/.worktrees/902c23b8-…/pie-js` has been deleted and the agent
# server tries to `mkdir` it before it will load the room's event service.  So `fail_code` is blank not
# because the room ended cleanly but because nothing can be read about it at all - and the same blindness
# is why `room-outcome-audit` has a hold on a room it had itself classified `retryable: false` at 22:24.
# The row therefore reads `retrying`, and without this the sentence behind that word would mention only
# the hold.  It now names the unread cause too, so the one word and the tooltip do not disagree.
ANCHOR_HELD_UNREAD = """        return "retrying", ("room-outcome-audit is holding it: attempt %s%s"
                            % (row.get("held_attempts") or 0,
                               (" on lane %s" % row["held_lane"]) if row.get("held_lane") else ""))
"""

HELD_UNREAD = """        return "retrying", ("room-outcome-audit is holding it: attempt %s%s%s"
                            % (row.get("held_attempts") or 0,
                               (" on lane %s" % row["held_lane"]) if row.get("held_lane") else "",
                               ("; the canvas says `%s` and its own reason could not be read (%s), so "
                                "nothing here knows whether retrying can help"
                                % (status, row["fail_unread"])) if row.get("fail_unread") else ""))
"""

# ── failUnread, as its own edit ──
#
# It belongs in the two dictionaries above, and that is where it was first written - which is why it did
# not reach the live panel.  The dictionary edits had already been installed by the time the word was
# added to them, so their markers matched, they were skipped, and the pill rendered the literal key
# "failUnread" on the page (measured 2026-09-21 23:37).  A word added after its block is installed needs
# an edit of its own; the two below are anchored on the line the dictionary edits themselves wrote.
ANCHOR_UNREAD_UK = """    failFinal: "повторювати марно", failRetry: "можна повторити",
"""

UNREAD_UK = """    failFinal: "повторювати марно", failRetry: "можна повторити",
    failUnread: "причину не прочитати",
"""

ANCHOR_UNREAD_EN = """    failFinal: "retrying will not help", failRetry: "worth another try",
"""

UNREAD_EN = """    failFinal: "retrying will not help", failRetry: "worth another try",
    failUnread: "cause could not be read",
"""

# ── a fold must declare the failures inside it ──
#
# Found by rendering the three sections with a seven-room payload through the real renderer
# (2026-09-21 23:40): a `hookguard-probe` that had died `AgentStuck` sorted into Debris, and Debris is
# folded, so the count on the summary said "2" and the failure said nothing.  Folding is only honest if
# the fold itself states what is being folded away.
#
# The alternative - hoisting every failed room into the open section whatever its lane - was rejected:
# it puts probe wreckage back in front of the owner, which is the complaint this task started from.  A
# failure in Debris is genuinely not work; it is still a fact the summary has to carry.
ANCHOR_FOLD_COUNT = """  const section = (name, rows, open) => rows.length
    ? "<details" + (open ? " open" : "") + " style='margin:10px 0'>" +
      "<summary style='cursor:pointer;padding:5px 0;font-weight:600'>" + esc(t("lane_" + name)) +
      " <span class=sub>" + rows.length + " \\u00b7 " + esc(t("laneWhy_" + name)) + "</span></summary>" +
"""

FOLD_COUNT = """  const BROKEN = ["failed", "stranded"];
  const section = (name, rows, open) => rows.length
    ? "<details" + (open ? " open" : "") + " style='margin:10px 0'>" +
      "<summary style='cursor:pointer;padding:5px 0;font-weight:600'>" + esc(t("lane_" + name)) +
      " <span class=sub>" + rows.length + " \\u00b7 " + esc(t("laneWhy_" + name)) + "</span>" +
      // A fold states its own broken count, so nothing that failed can be concealed by being folded.
      (rows.filter(r => BROKEN.indexOf(r.verdict) >= 0).length
        ? " <span class='pill err'>" +
          esc(t("laneBroken", {n: rows.filter(r => BROKEN.indexOf(r.verdict) >= 0).length})) +
          "</span>"
        : "") + "</summary>" +
"""

ANCHOR_BROKEN_UK = """    lane_work: "Робота", lane_machinery: "Механіка", lane_debris: "Сміття",
"""

BROKEN_UK = """    lane_work: "Робота", lane_machinery: "Механіка", lane_debris: "Сміття",
    laneBroken: "з них впало {n}",
"""

ANCHOR_BROKEN_EN = """    lane_work: "Work", lane_machinery: "Machinery", lane_debris: "Debris",
"""

BROKEN_EN = """    lane_work: "Work", lane_machinery: "Machinery", lane_debris: "Debris",
    laneBroken: "{n} of them failed",
"""

EDITS = [
    ("server: lane/verdict/failure helpers",
     "# ────────────────────────── what a room is, and what became of it ──────────────────────────",
     ANCHOR_HELPERS, HELPERS),
    ("server: compute them per room",
     "origin, origin_why = room_origin(tags, parent)", ANCHOR_ONE, ONE),
    ("server: carry them on the row",
     '"fail_retryable": fail.get("retryable"),', ANCHOR_TAIL, TAIL),
    ("server: order the broken first, and a census",
     '"lanes": lanes, "verdicts": verdicts, "census": census', ANCHOR_RETURN, RETURN),
    ("server: a dead end outranks a hold",
     'dead_end = row.get("fail_retryable") is False', ANCHOR_DEAD_END, DEAD_END),
    ("server: say the hold on a dead end",
     "and room-outcome-audit is holding it anyway", ANCHOR_DEAD_END_WHY, DEAD_END_WHY),
    ("page: verdict and origin pills",
     "const ROOM_VERDICT_CLASS = {", ANCHOR_JS_HEAD, JS_HELPERS),
    ("page: one row builder",
     "const roomCells = r => [", ANCHOR_JS_TABLE_START, JS_TABLE_START),
    ("page: three sections",
     'section("machinery", of("machinery"), false)', ANCHOR_JS_TABLE_END, JS_TABLE_END),
    ("page: Ukrainian words", 'lane_debris: "Сміття"', ANCHOR_UK, UK),
    ("page: English words", 'lane_debris: "Debris"', ANCHOR_EN, EN),
    ("server: an unread cause is not a cached blank", '{"unread": str(error)[:120]',
     ANCHOR_UNREAD, UNREAD),
    ("server: carry the unread mark", '"fail_unread": fail.get("unread") or "",',
     ANCHOR_UNREAD_ROW, UNREAD_ROW),
    ("server: say so in the verdict", 'its own reason for it could not be read',
     ANCHOR_UNREAD_VERDICT, UNREAD_VERDICT),
    ("page: an unread cause is a pill of its own", "if(r.fail_unread){",
     ANCHOR_UNREAD_PILL, UNREAD_PILL),
    ("server: a hold does not silence an unread failure",
     "nothing here knows whether retrying can help", ANCHOR_HELD_UNREAD, HELD_UNREAD),
    ("page: the Ukrainian word for an unread cause", 'failUnread: "причину не прочитати"',
     ANCHOR_UNREAD_UK, UNREAD_UK),
    ("page: the English word for an unread cause", 'failUnread: "cause could not be read"',
     ANCHOR_UNREAD_EN, UNREAD_EN),
    ("page: a fold declares its failures", 'const BROKEN = ["failed", "stranded"];',
     ANCHOR_FOLD_COUNT, FOLD_COUNT),
    ("page: the Ukrainian words for that count", 'laneBroken: "з них впало {n}"',
     ANCHOR_BROKEN_UK, BROKEN_UK),
    ("page: the English words for that count", 'laneBroken: "{n} of them failed"',
     ANCHOR_BROKEN_EN, BROKEN_EN),
]


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else LIVE
    if not os.path.isfile(target):
        sys.exit("no %s here" % target)
    text = original = open(target, encoding="utf-8").read()
    before = md5(target)

    done, already = [], []
    for name, marker, anchor, replacement in EDITS:
        if marker in text:
            already.append(name)
            continue
        if text.count(anchor) != 1:
            sys.exit("anchor for %r appears %d times, expected 1 - refusing to guess"
                     % (name, text.count(anchor)))
        text = text.replace(anchor, replacement, 1)
        assert marker in text, "edit %r did not leave its own marker behind" % name
        done.append(name)

    if not done:
        print("already installed (%d edit(s) present); %s md5 %s" % (len(already), target, before))
        return

    # Syntax first, on a copy, and never on the live path: a panel that will not start is worse than a
    # panel whose room list is hard to read.
    handle, tmp = tempfile.mkstemp(suffix=".py")
    os.close(handle)
    open(tmp, "w", encoding="utf-8").write(text)
    try:
        py_compile.compile(tmp, cfile=tmp + "c", doraise=True)
    except py_compile.PyCompileError as error:
        sys.exit("the patched file does not compile, nothing was installed:\n%s" % error)
    finally:
        for path in (tmp, tmp + "c"):
            if os.path.exists(path):
                os.unlink(path)

    # The backup is kept pointing at the file as it was **before this change existed**, not before this
    # run: a second run that installs a later edit of the same change must not overwrite it, or the way
    # back would land on a half-installed build.  So it is only asserted against `before` when this run
    # is the one that made it - which is the fault that fired on the live host at 23:14 and stopped the
    # restart after a correct install.
    backup = "%s.bak-%s" % (target, SLUG)
    made_backup = not os.path.exists(backup)
    if made_backup:
        shutil.copy2(target, backup)
    mode = os.stat(target).st_mode
    open(target, "w", encoding="utf-8").write(text)
    os.chmod(target, mode)

    after = md5(target)
    assert after != before, "the live file did not change"
    if made_backup:
        assert md5(backup) == before, "the backup is not the file that was there"
    assert md5(backup) != after, "the backup is the patched file - there is no way back from it"
    live = open(target, encoding="utf-8").read()
    for name, marker, _, _ in EDITS:
        assert marker in live, "installed file is missing %r" % name
    assert original != live

    print("installed %d edit(s): %s" % (len(done), "; ".join(done)))
    if already:
        print("already present: %s" % "; ".join(already))
    print("%s md5 %s -> %s  (backup %s)" % (target, before, after, backup))
    if target == LIVE:
        print(subprocess.run(["systemctl", "restart", "review-server"],
                             capture_output=True, text=True).stderr.strip() or "review-server restarted")


if __name__ == "__main__":
    main()
