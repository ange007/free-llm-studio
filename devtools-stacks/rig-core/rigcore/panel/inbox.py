"""`rigcore.panel.inbox` - what `GET /api/inbox` answers (docs/research/panel-redesign-2026-10-04/design.md, 1.3):
"Needs me", the items whose next actor is the owner, one card each.

Who acts next is `rigcore.panel.states`' answer and nothing here second-guesses it: a task is a card exactly when
`task_state(...)["next_actor"] == "owner"`, plus the questions the bridge holds open for rooms (`ask_open`, read from
its state file). The number on the badge is `count`, the length of this list, so a counter and the list cannot
disagree.

A card carries a reason as a code plus numbers (the page owns the wording in both languages) and its actions. An
action is `{key, style, on, off}`: the page maps a key to the request it sends, this table says which keys a kind
of card offers and whether each can be used right now. `off` says why not as a code - `later` for a button whose
endpoint is a later slice of the redesign (a disabled button sends nothing, so it can be drawn honestly today),
`no_room` / `room_busy` for a room that is not there or not in a state the action fits.

A question the bridge kept no text for, asked by a room that has stopped, is not a decision: the card would show
two buttons and no question. It is closed as stale and left to the page's info fold (`info`, kind `ask_stale`).

Every open task is in exactly one of four places, and this is the only place that says which (`task_answers` hands the same judgement to the Now page):

    cards    the owner acts next: a question, a decision, a merge, a task the rig gave up on - a park of any kind (attempts, rejected, the same red,
             a check green on the base, a split that ended with a person ...) is the owner's, and a room that says it runs and has been silent past the stuck
             limit does not speak for its task, so it does not hide the park behind it
    rig      the rig will act on it: queued for a room, running, in review, waiting for something the rig resolves, an auto-merge
    stopped  the rig will NOT act on it, and nobody has to: a project the rig opens no room in (its own repository: a person starts the room; a project the
             owner paused) or a task taken by hand (`states.STOP_CODES`). Not `queued`: the dispatcher never starts it
    info     what nobody waits for (the scout's assumptions, stale questions)

A stage (`parent`) is listed with its umbrella: the umbrella says which stages it waits for (`stages`, `s1, s2`) and is not a piece of work of its own.

The numbers are one function, `counts`: `count` is the decisions (the badge), `gaveup` the tasks the rig gave up on,
`open` every open task by state with those two folded in the same way. Every page that shows a count asks this answer.

A card is only as live as what it points at (2026-10-14: a question on a finished room whose task another room had merged
stayed in the list for two days, and the owner's answer went nowhere). The host hands over three questions as `gates` and the
rules ask them: `task_closed(project, task)` ("" or why - the task file is in done/ or gone), `room_run(cid)` (`("", "")` or
`(code, why)` - the room may not run: `no_tree` or `room_over`) and `dispatch_hold(project, task)` ("" or why - the rules the
dispatcher obeys: the file, a decision asked of a person, a park). A card whose task is closed is not shown (`closed` lists it
so the host can say so on the room's card); an action is `off` exactly when the endpoint it calls would refuse, with the
endpoint's own sentence in `why`.

Pure rules, no I/O: the host hands over the task rows, the bridge's open questions, the project policy and the gates.
"""
import time
from collections import Counter

import rigcore.common.attemptrank as _attemptrank
import rigcore.panel.ending as _ending
import rigcore.common.parked as _parked
import rigcore.common.projectmode as _projectmode
import rigcore.common.places as _places
import rigcore.common.scrub as _scrub
import rigcore.panel.stages as _stages
import rigcore.panel.working as _working
import rigcore.panel.states as _states

# reason code -> (card kind, group). The groups are the page's headings, in this order.
KIND_OF = {"ask": ("ask", "ask"), "confirm": ("confirm", "ask"), "paid_consent": ("paid_consent", "ask"),
           "merge_ok": ("merge", "merge"), "changes_returned": ("changes", "merge"),
           "merge_refused": ("merge", "merge"), "merge_conflict": ("conflict", "merge"), "split": ("split", "decide"), "contradiction": ("contradiction", "decide"),
           "verdict": ("verdict", "decide"), "decision": ("decision", "decide"),
           "dep_rejected": ("decision", "decide"),      # a task that waits for a rejected one: the owner edits its file or closes it (a room is never started on it)
           "pack_ready": ("pack", "decide")}            # a toolchain pack made from the panel's form came back green: admit it into the repository or not (panel.packforms)
GAVEUP = ("gaveup", "gaveup")                 # every code of the `gaveup` state
GROUPS = ("ask", "merge", "decide", "gaveup")
INFO = "info"                                 # what the owner may override and nobody is waiting for

# What each kind of card offers: (action key, style, what it needs). `needs`: "" nothing, "task" a project and a
# task id, "room" a room, "decide" a room the merge decision can name, "continue" a room that can be resumed,
# "answer" a room that takes an answer (it runs, or may be resumed), "dispatch" a task a new room may be started on, "later"
# an endpoint a later slice builds.
ACTIONS = {
    "ask": [("text", "", "answer")],
    "confirm": [("allow", "go", "room"), ("refuse", "warn", "room")],
    "paid_consent": [("paid_yes", "go", "room"), ("paid_no", "warn", "room")],     # `decide.card_paid_consent`: one paid attempt, or park the stage
    "merge": [("merge", "go", "decide"), ("park", "", "decide"), ("reviewer", "", "decide")],
    "changes": [("fix", "pri", "decide"), ("overrule", "", "decide"), ("park", "", "decide")],
    "conflict": [("merge", "go", "decide"), ("park", "", "decide"), ("scratch", "", "task")],     # the merge starts the conflict resolver
    "split": [("resplit", "pri", "task"), ("open", "", "task"), ("whole", "", "task")],
    "contradiction": [("clarify", "pri", "later"), ("open", "", "task")],
    "verdict": [("accept", "go", "task"), ("reopen", "", "task")],
    "decision": [("note", "pri", "task"), ("close", "warn", "task")],         # a decision is the owner's: a room is never started on it
    "gaveup": [("scratch", "pri", "task"), ("continue", "", "continue"), ("clear", "", "task"), ("split", "", "task"),
               ("open", "", "task"), ("close", "warn", "task")],
    "assumptions": [("override", "pri", "task"), ("open", "", "task")],
    # a question on a room that cannot run any more: nothing can be answered, so the card closes the task or starts a new room on it
    "ask_dead": [("close", "warn", "task"), ("newroom", "go", "dispatch")],
    # a candidate toolchain pack checked green on the app host: admit commits its folder into the rig repository (shipped like any change)
    "pack": [("admit_pack", "go", ""), ("discard_pack", "warn", "")],
    # a bisync unit with files changed on both sides (panel.projsync): which copy keeps the name; the other is kept in the backup dir
    "sync_conflict": [("keep_server", "", ""), ("keep_far", "", ""), ("keep_both", "go", "")],
}
MARK_MERGED = ("mark_merged", "", "decide")      # offered beside a merge or changes card whose branch the rig could not see (`merge_missing`)
# What can never work on this card, whatever happens next: there is no room, no task, the room's tree is gone or the room is over, the endpoint
# is not built, a `cleared_on` does not lift this park. Such an action is not offered at all (2026-10-25: given-up cards showed "continue" greyed
# out as "no room" / "its tree is gone" and the owner saw buttons that let him do nothing); a passing reason (a room works, a hold) stays a
# greyed-out button with its why.
NEVER = ("no_room", "no_task", "no_tree", "room_over", "later", "no_clear", "not_current")
# The actions whose door acts on the task's CURRENT attempt only (`decide.card_fix`, `admission.not_current_attempt`): on a card whose room is
# another attempt (a newer room asking, a ready branch, a newer room that failed - `states.task_room`) they are not offered (`not_current`).
CURRENT_ONLY = ("fix",)
# A card of an open task none of whose own actions can work (a merge card whose room is gone): start the task again from a clean base, edit it, close it.
WAY_OUT = (("scratch", "pri", "task"), ("open", "", "task"), ("close", "warn", "task"))
MISSING_KINDS = ("merge", "changes")
AUTOMERGE = "auto-merge"
WHY_LIMIT = 200
ROOM_ON = _places.AWAKE_STATES      # a room that can take an answer without being resumed
TRIED_SHOWN = 4                                                # the rooms a given-up card lists, newest first


def asks_from_state(state):
    """`{conversation id: open question}` out of the bridge's state file: every binding that holds an `ask_open`
    with options to pick from. A question with no options is a free-text one and reaches the room as a message."""
    out = {}
    for binding in ((state or {}).get("bindings") or {}).values():
        ask = (binding or {}).get("ask_open") or {}
        cid = str((binding or {}).get("conversation_id") or "")
        if cid and ask.get("options"):
            out[cid] = {"cid": cid, "question": str(ask.get("question") or ""), "options": list(ask["options"]),
                        "multi": bool(ask.get("multi")), "default": str(ask.get("default") or ""),
                        "wait_minutes": int(ask.get("wait_minutes") or 0), "asked_at": float(ask.get("asked_at") or 0),
                        "chosen": sorted(ask.get("chosen") or [])}
    return out


def automerge_projects(policy):
    """The projects whose LEVEL is `auto-merge`, from the raw `project-policy.json` (a level string, or a dict with a `level`). A paused or held project is
    still listed here: what merges by itself right now is `common.projectmode.automerging` (this minus the paused ones), which is what the pages are given."""
    return _projectmode.at_level(policy, AUTOMERGE)


def _room_run(card, gates):
    """`(code, why)` when the card's room may not run (`gates["room_run"]`), else `("", "")`. A room that is working takes an
    answer as it is; any other is resumed by one, and the same predicate the resume endpoint asks says whether it can be."""
    if card["room_status"] in ROOM_ON or not card["room"] or not gates.get("room_run"):
        return "", ""
    return gates["room_run"](card["room"]) or ("", "")


def _off(needs, card, gates, key="", hold=""):
    """`(code, why)`: why an action cannot be used now, as a code and the endpoint's own sentence; `(None, "")` when it can. `hold` is the kind of the
    owner's hold on the task (`parked.owner_hold_detail`): "clear" writes a `cleared_on`, which lifts none of `parked.NO_CLEAR`."""
    room = card["room"]
    if needs == "later":
        return "later", ""
    if key == "clear" and hold in _parked.NO_CLEAR:
        return "no_clear", ""
    if needs == "task" and not (card["project"] and card["task"] and card["task_open"]):
        return "no_task", ""
    if needs in ("room", "decide", "continue", "answer") and not room:
        return "no_room", ""
    if key in CURRENT_ONLY and not _attemptrank.is_current(room, card.get("current")):
        return "not_current", ""
    if needs == "continue" and card["room_status"] in _states.HANDS_ON_STATUSES:     # a room that may still write its branch
        return "room_busy", ""
    if needs in ("continue", "answer"):
        code, why = _room_run(card, gates)
        if code:
            return code, why
    if needs == "dispatch":
        if not (card["project"] and card["task"] and card["task_open"]):
            return "no_task", ""
        why = gates["dispatch_hold"](card["project"], card["task"]) if gates.get("dispatch_hold") else ""
        if why:
            return "held", why
    return None, ""


def _actions(kind, card, gates, hold=""):
    """The card's actions, each `{key, style, on, off, why}`: only those that can work (`NEVER` leaves the rest out)."""
    out = []
    if kind == "ask" and not card["ask"]["can_answer"]:
        kind = "ask_dead"
    entries = list(ACTIONS.get(kind, []))
    if card.get("merge_missing") and kind in MISSING_KINDS:          # a branch nothing could prove merged: the owner may say it was
        entries.append(MARK_MERGED)
    if not any(_off(needs, card, gates, key, hold)[0] not in NEVER for key, _style, needs in entries):
        entries = list(WAY_OUT)                  # nothing the card's kind offers can work (its room is gone): the task's own way out
    for key, style, needs in entries:
        off, why = _off(needs, card, gates, key, hold)
        if off in NEVER:
            continue
        if off is None and _working.working_key_off(key, card.get("working"), card.get("writing")):      # a room is working on the task: only a look, an answer or the brake (the merge: a room that can change the branch)
            off, why = _working.WORKING_OFF, _working.WORKING_WHY
        out.append({"key": key, "style": style, "on": off is None, "off": off, "why": why})
    return out


def actions_of_card(kind, card, gates=None):
    """The actions of a card another module builds (a toolchain pack's, `panel.packforms`), from this one table."""
    return _actions(kind, card, gates or {})


def _waiting_min(row, room, now):
    """Minutes the item has waited for the owner: the room's last event, else the task file's age."""
    silent = _states.silent_minutes(room, now) if room.get("updated") else None
    if silent is not None:
        return int(silent)
    return int(float(row.get("age") or 0) * 1440)


def _why(room):
    """The room's own words about where it stands, scrubbed, no markdown, cut at a word. Its failure is `error`."""
    for key in ("merge_why", "outcome_note", "base_note"):
        if room.get(key):
            return _scrub.plain(room[key], WHY_LIMIT)
    return ""


def _tried(rooms):
    """What was tried on a task the rig gave up on: `{rooms, list}`, the task's own rooms (`/api/dash/rooms` rows, a reviewer's is not one) newest first, with how each
    ended (its status, its outcome, the review's verdict and rounds) and its own words, scrubbed. The owner decides what to do next from this, not from a count."""
    rows = sorted((r for r in rooms or [] if not r.get("review_of")), key=lambda r: str(r.get("updated") or ""), reverse=True)
    return {"rooms": len(rows), "list": [{"cid": str(r.get("cid") or "")[:8], "room": str(r.get("cid") or ""), "status": str(r.get("status") or "").lower(),
                                          "outcome": str(r.get("outcome") or "").lower(), "verdict": str(r.get("review_verdict") or ""),
                                          "rounds": int(r.get("review_rounds") or 0),
                                          "note": _scrub.plain(r.get("outcome_note") or r.get("merge_why") or "", 160)} for r in rows[:TRIED_SHOWN]]}


def _ran_since(refusal, *rooms):
    """Whether a room moved on after the owner's start was refused (`refusal["at"]`): its `updated` stamp is later, so it ran or was acted on since and the
    refusal is no longer the news (a refused decision is not judged like this: its card key says when its card moved on). An unreadable stamp keeps it."""
    at = _places.epoch(refusal.get("at"))
    if at is None:
        return False
    return any(stamp is not None and stamp > at for stamp in (_places.epoch((room or {}).get("updated")) for room in rooms))


def _card(kind, group, row, room, project, answer, now, ask=None, last=None, gates=None, task_open=True, working=False, tried=None, writing=None,
          refused=None, queued=None):
    card = {"id": "%s:%s/%s" % (kind, project, row.get("id") or room.get("room_id") or ""), "kind": kind,
            "group": group, "state": answer["state"], "reason": answer["reason"], "project": project,
            "task": row.get("id") or "", "room": str(room.get("room_id") or ""),
            "room_status": str(room.get("status") or "").lower(), "waiting_min": _waiting_min(row, room, now),
            "why": _why(room), "blocked_on": _scrub.scrub(row.get("blocked_on"), WHY_LIMIT), "task_open": task_open,
            "working": bool(working), "writing": bool(working if writing is None else writing), "merge_missing": str(room.get("merge_missing") or ""),
            "current": str(row.get("recommended_cid") or "")}     # the task's current attempt (`taskrows.current_attempts`): what a CURRENT_ONLY action needs
    last = last or room                   # the task's newest room: how the last attempt ended is its fact, not the file's mark
    if last.get("fail_detail") or room.get("fail_detail"):
        card["error"] = _scrub.error(last.get("fail_detail") or room["fail_detail"])
    about = _scrub.plain(row.get("about"), 400)          # what the task was to do: its own file's summary, so the card says it without a trip to the task page
    if about:
        card["about"] = about
    if refused:                         # the owner's last action on this room was refused and the card has not moved on (`decisions.last_refusal`)
        card["refused"] = dict(refused, text=_scrub.scrub(refused.get("text"), 400))
    if queued and not (queued.get("state") == "refused" and _ran_since(queued, last, room)):
        card["queued"] = dict(queued, text=_scrub.scrub(queued.get("text"), 400))   # the owner's start that met a full rig waits for the next free lane, or the door refused it then (`ownerstarts`)
    if ask:
        card["ask"] = {key: ask[key] for key in ("question", "options", "multi", "default", "wait_minutes", "chosen")}
        # a question the bridge kept no text for (a prose one) is said to be missing, never shown as empty; a
        # question asked of a room that has since stopped is resumed by the answer, and the page says so
        card["ask"]["question"] = _scrub.scrub(ask["question"], 600)
        card["ask"]["missing"] = not card["ask"]["question"]
        card["ask"]["room_on"] = card["room_status"] in ROOM_ON
        run_code, run_why = _room_run(card, gates or {})
        card["ask"]["can_answer"] = bool(card["room"]) and not run_code
        card["ask"]["off"], card["ask"]["why"] = run_code or None, _scrub.scrub(run_why, WHY_LIMIT)
        card["ask"]["left_min"] = (max(0, int(ask["wait_minutes"] - (now - ask["asked_at"]) / 60.0))
                                   if ask["default"] and ask["wait_minutes"] and ask["asked_at"] else None)
        card["waiting_min"] = int(max(0, now - ask["asked_at"]) / 60) if ask["asked_at"] else card["waiting_min"]
    if kind == "confirm":
        card["pending"] = _scrub.scrub(room.get("pending_action"), WHY_LIMIT)
    if kind in ("gaveup", "merge", "changes", "conflict"):
        card["rounds"] = int(room.get("auto_fix_rounds") or 0)
    if kind == "gaveup":
        card["ended"] = _ending.ended(last, answer)
        card["tried"] = _tried(tried)
    card["actions"] = _actions(kind, card, gates or {}, str((row.get("owner_hold") or {}).get("kind") or ""))
    return card


def ask_is_stale(ask, status):
    """A question with no text, asked by a room that is not working now: nobody can answer what is not there."""
    return not _scrub.scrub(ask.get("question")) and str(status or "").lower() not in ROOM_ON


def _stale_ask(project, task, cid, ask):
    return {"id": "ask_stale:%s/%s" % (project, task or cid[:8]), "kind": "ask_stale", "group": INFO, "project": project,
            "task": task, "room": cid, "options": [_scrub.scrub(o, 80) for o in ask["options"][:4]]}


def _umbrellas(judged, rows):
    """An umbrella's answer carries its stages' standing (`stages.progress`): how many are open, which the rig gave up on, and which they are
    (`stages`: `s1, s2`). `judged` is the project's `(row, room, cid, ask, answer)` list; the answers of umbrellas are completed in place.
    Returns `{stage id: umbrella id}` (`stages.parents`), so a list can show each stage under its umbrella."""
    parent_of = _stages.parents(rows)
    kids = _stages.children(parent_of)
    by_id = {row.get("id"): answer for row, _room, _cid, _ask, answer in judged}
    for row, _room, _cid, _ask, answer in judged:
        if answer["reason"]["code"] == "umbrella":
            open_stages = [k for k in kids.get(row.get("id"), []) if k in by_id]
            code, vars_ = _stages.progress({k: by_id[k]["state"] for k in open_stages})
            answer["reason"] = {"code": code, "vars": dict(vars_, stages=_stages.labels(open_stages) or "-")}
    return parent_of


def counts(cards, rig):
    """The one count every page shows: `{count, gaveup, open}`. `count` is the decisions (cards that are not the rig
    giving up), `gaveup` the given-up tasks, `open` every open task by state, with `needs` meaning exactly the
    decisions (a mergeable task the owner decides is one of them) and `gaveup` exactly the given-up ones. `rig` is every line that is not a card, the stopped
    ones too: a task the rig opens no room on is `paused`, never `queued`, so `queued` counts only what the dispatcher will pick up."""
    gaveup = sum(1 for c in cards if c["group"] == "gaveup")
    open_by_state = Counter(r["state"] for r in rig)
    open_by_state.update({"needs": len(cards) - gaveup, "gaveup": gaveup})
    return {"count": len(cards) - gaveup, "gaveup": gaveup, "open": {k: v for k, v in open_by_state.items() if v}}


def _line(project, row, answer, cid, parent_of, stages_of):
    """One line of `rig` or `stopped`: the task, its state and reason, and where it stands among the stages (`parent`, or `stages` for an umbrella)."""
    line = {"project": project, "task": row.get("id") or "", "state": answer["state"], "reason": answer["reason"],
            "next_actor": answer["next_actor"], "room": cid, "parent": parent_of.get(row.get("id"), "")}
    if stages_of.get(row.get("id")):
        line["stages"] = list(stages_of[row["id"]])
    return line


def starts_of(starts, project, task, cid):
    """The owner's start recorded for this task or its room (`ownerstarts.by_target`), else None."""
    starts = starts or {}
    return starts.get("task:%s/%s" % (project, task)) or (starts.get("room:" + str(cid)[:8]) if cid else None)


def inbox_answer(tasks, asks=None, rooms=None, automerge=(), now=None, deciding=None, gates=None, limits=None, extra=(), refusals=None, starts=None):
    """`{cards, info, rig, stopped, closed, digest, fixes, count, gaveup, open, groups}` (`digest`: the rig lines whose wait is older than `parked.WAIT_DIGEST_DAYS`, for the operator;
    `fixes`: task lifecycle D1 in shadow - `by_actor`, who fixes each open task's hold (`owner_hold.fix`, `parked.hold_fix`), and `cards_off`, the owner
    cards whose hold another actor fixes; counted only, nothing acts on it).

    `tasks` is `/api/dash/tasks` (`{project: {open: [row...]}}`), `asks` the open questions
    (`asks_from_state`), `rooms` the `/api/dash/rooms` rows (to name a room whose task is not open any more, and to say
    how a task's last room ended), `automerge` the projects that merge green work themselves. `cards` are the items whose
    next actor is the owner, in the page's order; `info` are the scout's assumptions and the stale questions, which
    nobody waits for and are not counted; `rig` is the rest of the open tasks, the rig's own work, one line each
    (`project`, `task`, `state`, `reason`, `room`), never counted. `count`, `gaveup` and `open` are `counts`: the badge is `count`.
    A task is judged by the room running for it now when there is one (`states.task_room`), as the Now page does.
    `deciding` is `{room id: decision being carried out}` (`decisions.pending_all`): such a task is the rig's, not a card.
    `gates` are the host's three questions (see the module text); `closed` lists the cards not shown because their task is done or gone. `limits` are
    the rig's room limits (`states.room_limits`): past the stuck one, a room that says it runs does not speak for its task. `stopped` is the tasks the rig opens
    no room on by itself, a line each like `rig`'s (`states.STOP_CODES`, `stop` the code), and `rig` holds only the tasks the rig acts on.
    `extra` are cards of the owner's that are not a task's (a toolchain pack to admit, `panel.packforms.cards`): sorted and counted with the rest.
    `refusals` is `{room id: refusal}` (`decisions.refusals_all`): the owner's last action on that room was refused and the card has not moved on
    since - the card carries it as `refused` and says it in red. `starts` is `ownerstarts.by_target`: the owner's start that met a full rig waits
    for the next free lane - the card (or the rig's line) carries it as `queued`.
    """
    gates = gates or {}
    now = time.time() if now is None else now
    asks = dict(asks or {})
    names = {str(r.get("cid") or ""): (r.get("project") or "", r.get("task") or "") for r in rooms or []}
    status_of = {str(r.get("cid") or ""): str(r.get("status") or "") for r in rooms or []}
    cards, info, rig, stopped, closed = [], [], [], [], []
    fixes = {"by_actor": {}, "cards_off": 0}
    live = _states.speaking_rooms_by_task(rooms)
    busy = _working.working_tasks(rooms)                   # tasks a room works on now: their changing actions are off
    writing = _working.working_tasks(rooms, writers_only=True)       # ... and the merge, while a room that can change the branch does
    newest = _states.latest_rooms_by_task(rooms)
    tried = {}                                             # {(project, task): its rooms}: what a given-up card says was tried
    for r in rooms or []:
        if r.get("task") and not r.get("review_of"):
            tried.setdefault((r.get("project") or "", r.get("task")), []).append(r)
    for project, entry in sorted((tasks or {}).items()):
        rows = (entry or {}).get("open") or []
        ids = [row.get("id") for row in rows]
        carriers = _stages.carriers(rows)                   # a stage 0 carried to a later stage lands with it: nothing for the owner to merge
        rows = [row if row.get("carried_by") or row.get("id") not in carriers else dict(row, carried_by=carriers[row["id"]]) for row in rows]
        judged = []
        for row in rows:
            room = dict(_states.task_room(row, project, live, rooms))
            cid = str(room.get("room_id") or "")
            ask = asks.pop(cid, None) if cid else None
            room["deciding"] = (deciding or {}).get(cid)
            room["dead"] = _states.room_dead(room, now, limits)
            if ask and ask_is_stale(ask, room.get("status")):
                info.append(_stale_ask(project, row.get("id") or "", cid, ask))
                ask = None
            room["ask_open"] = bool(ask)
            judged.append((row, room, cid, ask, _states.task_state(row, room, ids, project in automerge)))
        parent_of = _umbrellas(judged, rows)
        stages_of = {}                                      # {umbrella id: its open stages}
        for stage in ids:                                   # in the order the project lists its tasks
            if parent_of.get(stage):
                stages_of.setdefault(parent_of[stage], []).append(stage)
        for row, room, cid, ask, answer in judged:
            fix = ((row.get("owner_hold") or {}).get("fix") or {}).get("actor")
            if fix:                                         # task lifecycle D1, shadow: who would fix each hold, and which owner cards it would take off
                fixes["by_actor"][fix] = fixes["by_actor"].get(fix, 0) + 1
                if answer["next_actor"] == "owner" and fix != "owner":
                    fixes["cards_off"] += 1
            if answer["next_actor"] == "owner":
                kind, group = GAVEUP if answer["state"] == "gaveup" else KIND_OF.get(
                    answer["reason"]["code"], ("merge", "merge"))
                cards.append(_card(kind, group, row, room, project, answer, now, ask, newest.get((project, row.get("id"))), gates,
                              working=(project, row.get("id") or "") in busy or _working.room_active(room),
                              writing=(project, row.get("id") or "") in writing or _working.room_writes(room),
                              tried=tried.get((project, row.get("id"))), refused=(refusals or {}).get(cid) if cid else None,
                              queued=starts_of(starts, project, row.get("id") or "", cid)))
            else:
                line = _line(project, row, answer, cid, parent_of, stages_of)
                queued = starts_of(starts, project, row.get("id") or "", cid)
                if queued:
                    line["queued"] = queued
                umbrella = answer["reason"]["code"] in ("umbrella", "umbrella_stuck")
                stop = _states.stop_of(row) if _states.is_stopped(answer) or umbrella else {}
                if stop:                                   # the rig does not act on it, and nobody has to: not the rig's work (an umbrella goes where its project goes)
                    stopped.append(dict(line, stop=stop["code"]))
                else:
                    rig.append(line)
                if row.get("assumptions") and not room.get("room_id"):
                    info.append(_card("assumptions", INFO, row, room, project, answer, now))
                    info[-1]["assumptions"] = list(row["assumptions"])
    for cid, ask in sorted(asks.items()):                  # a question whose task is closed or has no file
        project, task = names.get(cid, ("", ""))
        if ask_is_stale(ask, status_of.get(cid, "")):
            info.append(_stale_ask(project, task, cid, ask))
            continue
        gone = gates["task_closed"](project, task) if task and project and gates.get("task_closed") else ""
        if gone:                                           # its task is done or gone: nobody can act on the question
            closed.append({"room": cid, "project": project, "task": task, "kind": "ask", "why": gone})
            continue
        answer = {"state": "needs", "next_actor": "owner", "reason": {"code": "ask", "vars": {}}}
        card = _card("ask", "ask", {"id": task}, {"room_id": cid, "status": status_of.get(cid, "")}, project, answer, now, ask,
                     gates=gates, task_open=False, working=(project, task) in busy, writing=(project, task) in writing,
                     refused=(refusals or {}).get(cid))
        if not card["actions"]:                            # a room that cannot take the answer, on no open task: nothing to decide
            info.append(_stale_ask(project, task, cid, ask))
            continue
        cards.append(card)
    cards += [c for c in extra or () if c.get("group") in GROUPS]
    cards.sort(key=lambda c: (GROUPS.index(c["group"]), -c["waiting_min"], c["id"]))
    groups = {name: sum(1 for c in cards if c["group"] == name) for name in GROUPS}
    # the operator's digest: the rig's own waits older than `parked.WAIT_DIGEST_DAYS` (`states`, code `wait_old`) - listed for the operator, never a card
    digest = [line for line in rig if (line.get("reason") or {}).get("code") == "wait_old"]
    return dict({"cards": cards, "info": info, "rig": rig, "stopped": stopped, "closed": closed, "groups": groups, "digest": digest, "fixes": fixes},
                **counts(cards, rig + stopped))


def task_answers(answer):
    """`{(project, task): {state, next_actor, reason}}` out of an `inbox_answer`: the one judgement of every open task, for a page that
    shows the same tasks another way (the Now page's room cards) and must not judge them a second time. A card is the owner's; a question
    card whose task is closed (`task_open` false) judges no task."""
    out = {}
    for row in ((answer or {}).get("rig") or []) + ((answer or {}).get("stopped") or []):
        out[(row["project"], row["task"])] = {"state": row["state"], "next_actor": row.get("next_actor") or "rig", "reason": row["reason"]}
    for card in (answer or {}).get("cards") or []:
        if card.get("task") and card.get("task_open", True):
            out.setdefault((card["project"], card["task"]), {"state": card["state"], "next_actor": "owner", "reason": card["reason"]})
    return out


def ask_request(asks, cid, choice=None, text=""):
    """`(request, error)` for an answer given in the panel. `request` is what the bridge's `*.ask.json` carries:
    the room, and either the picked options (indices into the question's own list) or free text. An answer is
    taken only for a question that is open, and only for options it offered - the page cannot invent either."""
    ask = asks.get(str(cid or ""))
    if not ask:
        return None, "no open question for this room"
    text = " ".join(str(text or "").split())[:1000]
    picks = sorted({int(i) for i in (choice or []) if str(i).lstrip("-").isdigit()})
    if text and picks:
        return None, "an option or a text, not both"
    if text:
        return {"cid": ask["cid"], "text": text}, ""
    if not picks:
        return None, "pick an option or write a text"
    if any(i < 0 or i >= len(ask["options"]) for i in picks):
        return None, "no such option"
    if len(picks) > 1 and not ask["multi"]:
        return None, "this question takes one answer"
    return {"cid": ask["cid"], "choice": picks}, ""
