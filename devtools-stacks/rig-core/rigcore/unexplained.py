"""`rigcore.unexplained` - a room paused with no recorded reason is resumed once, then warned about, then closed. Never left forever.

rig-bridge-2026-09-30: room cef83df6 got an InterruptEvent, stayed paused about 1.5 h and blocked its project until a person resumed it;
no journal line named a caller. 2026-10-19: six of the twelve paused rooms on CT 109 were reviewers the goal-watch had reaped as hung
(its journal line says "hung reviewer, tidying it away"): it paused them and wrote nothing, so they stood for 14-74 h and the panel counted each as work.

Every pause the rig makes now records `paused_by` (`records.mark_pause`: `records.pause_and_note`, `records.note_pause`); `places.pause_why` reads it
together with the older marks (operator stop, ceiling cut, hand-over, park, stall give-up). A paused room that none of them explains, and
that has no successor (a newer attempt of its task, a newer reviewer of the same room, a reviewer whose room is over: the existing stale rules
end those), is handled by the same hourly pass that ends stale rooms (`room-superseded-close`):

  resume  silent for UNEXPLAINED_MIN minutes, not resumed by this pass within the last REPEAT_H hour: the panel's `run` (it is a start: lanes,
          places and the operator's stop all apply), one info notice "resumed a room paused by an unknown caller";
  warn    paused again within REPEAT_H of that resume: left paused, one warn notice per pause, no loop;
  close   still paused with no explanation after CLOSE_H hours: ended like any stale room (branch kept, card note, abandon).

Host-safe: panel rows (`/api/dash/rooms`), goal records and three injected calls, nothing else."""
import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.common.roomgc as _roomgc
import rigcore.records as _records

UNEXPLAINED_MIN = 15.0     # an unexplained pause is left this long before anyone acts (a person's quick pause in the canvas page is not undone at once)
REPEAT_H = 1.0             # a second unexplained pause of a room within this long after the pass resumed it is not resumed again
CLOSE_H = 24.0             # an unexplained pause nobody could resume ends here, like every stale room

RESUME, WARN, CLOSE = "resume", "warn", "close"


def _short_cid(cid):
    return str(cid or "").replace("-", "").strip()[:8]


def _has_successor(row, rows, goals):
    """Whether something else carries this room's work: a newer attempt of its task, a newer reviewer of the same room, or (a reviewer) a room
    that is gone or over. Such a room is the existing stale sweep's, not this pass's."""
    created = str(row.get("created") or "")
    parent = str(row.get("review_of") or "")
    if parent:
        subject = next((r for r in rows if _short_cid(r.get("cid")) == _short_cid(parent)), None)
        held = goals.get(_short_cid(parent)) or {}
        if subject is None or _places.subject_over_why(held, subject_exists=True) or _places.abandoned(held):
            return True
        return any(_short_cid(other.get("review_of")) == _short_cid(parent) and other.get("cid") != row.get("cid")
                   and str(other.get("created") or "") > created for other in rows)
    key = (str(row.get("project") or ""), str(row.get("task") or ""))
    return bool(key[1]) and any(
        (str(other.get("project") or ""), str(other.get("task") or "")) == key and not other.get("review_of")
        and other.get("cid") != row.get("cid") and str(other.get("created") or "") > created for other in rows)


def unexplained_candidates(rows, goals, now, minutes=UNEXPLAINED_MIN, close_h=CLOSE_H):
    """`[(row, action, silent_min)]`: the paused rows of `rows` (`/api/dash/rooms`) that nothing explains and nothing replaces, with what to do
    (RESUME, WARN or CLOSE). `goals` is `{short cid: goal record}`. A row with no `last_step` (age unknown) is left alone."""
    goals = {_short_cid(cid): held for cid, held in goals.items()}
    out = []
    for row in rows:
        if str(row.get("status") or "") != "paused":
            continue
        step = row.get("last_step")
        held = goals.get(_short_cid(row.get("cid"))) or {}
        if step is None or _places.pause_why(held, step, {"merged": _mergetruth.is_merged(row)}):
            continue
        silent = (now - float(step)) / 60.0
        if silent < minutes or _has_successor(row, rows, goals):
            continue
        note = held.get(_records.PAUSE_SWEEP) or {}
        recent = [t for t in note.get("resumed") or [] if now - float(t) < REPEAT_H * 3600]
        if silent >= close_h * 60:
            out.append((row, CLOSE, silent))
        elif recent:
            if float(note.get("warned") or 0) < float(step):
                out.append((row, WARN, silent))
        else:
            out.append((row, RESUME, silent))
    return out


def run_unexplained(rows, goals, now, resume, abandon, dirty, notify, apply=False, minutes=UNEXPLAINED_MIN, close_h=CLOSE_H, live=None):
    """`(done, skipped)`: lists of `(cid8, project, task, action, detail)` for what was done (what would be, without `apply`) and for what could not
    be (a refused resume: the next pass asks again; a tree with uncommitted work: not closed). `resume(cid)` is "" or why the panel refused,
    `abandon(cid)` ends the room, `dirty(row)` is True when its tree holds work, `notify(severity, kind, text)` tells the owner (one resumed
    notice per pass, one warn notice per room). `live(row)` answers "" or why a room about to be ended must stay (read from the canvas now)."""
    done, skipped, resumed = [], [], []
    goals = {_short_cid(cid): held for cid, held in goals.items()}                  # `unexplained_candidates` reads this map for the successor test too
    for row, action, silent in unexplained_candidates(rows, goals, now, minutes, close_h):
        cid = str(row.get("cid") or "")
        item = [cid[:8], str(row.get("project") or ""), str(row.get("task") or ""), action, "%d min" % silent]
        if action == CLOSE and dirty(row):
            skipped.append(tuple(item[:4] + ["uncommitted work"]))
            continue
        kept = live(row) if action == CLOSE and live else ""        # the canvas's status NOW (rig-room-2026-10-19): running, or its heir pending
        if kept:
            skipped.append(tuple(item[:4] + [kept[:100]]))
            continue
        if apply:
            if action == RESUME:
                refused = resume(cid)
                if refused:
                    skipped.append(tuple(item[:4] + [refused[:100]]))
                    continue
                _records.mark_pause_sweep(cid, "resumed", now)
                _records.card_record_outcome(cid, "pause_sweep", "resumed", _i18n.t("unexplained.card_resumed", minutes="%d" % silent), "bridge")
                resumed.append(cid[:8])
            elif action == WARN:
                _records.mark_pause_sweep(cid, "warned", now)
                notify("warn", "paused-again:%s" % cid[:8], _i18n.t("unexplained.warn", room=cid[:8], task=item[2], hours="%g" % REPEAT_H, close="%g" % close_h))
            else:
                try:
                    abandon(cid)                                  # first: a room kept at the last moment (`superseded.Kept`) gets no note saying it ended
                except _roomgc.Kept as why:
                    skipped.append(tuple(item[:4] + [str(why)[:100]]))
                    continue
                _records.card_record_outcome(cid, "stale_sweep", "abandoned",
                                             _i18n.t("stale_sweep.unexplained", hours="%g" % close_h, branch=str(row.get("branch") or "?")), "bridge")
        done.append(tuple(item))
    if resumed:                                                   # an ended room is not announced (one quiet line in the panel's log, a count in the daily summary)
        notify("info", "resumed-unexplained", _i18n.t("unexplained.resumed", rooms=", ".join(resumed)))
    return done, skipped
