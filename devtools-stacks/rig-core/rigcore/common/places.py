"""`rigcore.common.places` - whether one more room may start or resume, against the rig's lanes and a project's places. No I/O.

Two limits, one function. `rooms.max_running` (the registry) caps the rooms spending a lane at once; a project allows
`limit` rooms at once (1-3, set on /tasks; more than one only when it is marked parallel-safe). The project's unit is a
PLACE, not a room: every attempt of one task (a paused room and its heir, a clean fix round and its parent) is one
place. `admit(rooms, ...)` is the whole rule, and EVERY path that starts or resumes a room calls it through
`rigcore.admission` (or, on the host, through review-server): the dispatch endpoint, rig-autodispatch, a fix round, an
escalation, the stale-`changes` sweep, goal-watch's redrive and its queue, a handover heir, the reviewer and conflict
rooms, the bridge's lane-retry and error-hold resumes, `inject` into a stopped room, the panel's `run` and `continue`,
canvas-lane-follow's and room-outcome-audit's resumes (which go through the panel). No caller counts anything itself.

`replaces=<cid>` is the one explicit continuation: a fix round, an escalation, a redrive, a handover heir or a resume of
that very room takes over the room it names, so that room is not counted against the new one - and when it is itself
spending a lane the new room takes that lane over (net zero). A continuation of a room that holds nothing needs a free
lane and a free place like any other start. A second room on a task that another room holds is refused (`on_it`)
unless the owner asked for it (`owner=True`). A reviewer or helper room is a lane too, unless the owner set
`rooms.count_reviewers` off; it holds no project place either way.

2026-10-04, 22:20: rig-autodispatch printed "lanes in use: 7 of 2". A lane hold had parked the rooms, and when the lane
came back canvas-lane-follow's `run` (through the panel) and the bridge's resumes put them all back to work at once, none
of them asking anyone; two of the seven worked the same task (pie-js-24-s15-add-image-object). A resume is a start.

What each status means to each reader (the sets below; the owner decided every row on 2026-11-10, docs/OPERATOR.md has the same table):

    status                    lane  working busy-now place        dispatch-hold  alive(rooms) live(state) failed resumable
    running                   yes   yes     yes      yes          yes            yes          yes         -      -
    starting                  -     -       -        yes          yes            yes          yes         -      -
    waiting_for_confirmation  -     -       -        yes          yes            yes          yes         -      -
    idle                      -     -       -        until stale  yes            yes          yes         -      yes
    paused                    -     -       -        until stale  yes            yes          yes         -      yes
    stuck                     -     -       -        released     -              -            -           yes    yes
    error                     -     -       -        -            machine only   -            -           yes    yes

`starting`, `waiting_for_confirmation` and `idle` hold the project place and are live everywhere, and none of them is "working right now" (the
work counters read `running` only; the regate, the merge pass and the action lockout still wait for a room that may be writing: `HANDS_ON`); `paused` holds its place until stale and is shown as live on the state pages;
`stuck` RELEASES its project place at once (it keeps its branch, record and tree, and is not reopened by this rule: `RESUMABLE_STATES`).
"""

import calendar
import os
import time

import rigcore.common.hoststop as _hoststop
import rigcore.common.ladder as _ladder
import rigcore.common.mergetruth as _mergetruth

# THE table of room statuses (the canvas's `execution_status`): every reader under rigcore/ imports its set from here and keeps its own name
# only as an alias (`tests/test_one_room_status_table_2026_11_10.py`). Each set keeps the members its readers had when they were written by
# hand; where two answer one question differently, both are kept and named for what they answer (the list is in the test's docstring).
#
# A room in one of these states holds its place; a paused one only while it is neither handed over nor stale.
HOLD_STATES = ("running", "starting", "idle", "waiting_for_confirmation")
# A room in one of these holds NO place and no project (owner, 2026-11-10: `stuck`), though its branch, record and tree stay: the one rule `released` and
# `holds_place` read. The tree keepers (`treekeep.HELD_STATES`, rig-worktree-gc) still keep its tree.
RELEASED_STATES = ("stuck",)
# A room in one of these is not working, and it stops holding once it is stale (handed over, parked, or silent past
# the hold hours - the caller judges). 2026-10-10: a `stuck` room silent for 27 h and an `idle` one silent for 36 h
# held the only places of @foundation and pie-js, and every fix round there waited on them. `stuck` is in it for the readers that fetch a silent
# room's last step; it never holds (RELEASED_STATES).
SILENT_STATES = ("paused", "idle", "stuck")
HOLD_ALWAYS = tuple(s for s in HOLD_STATES if s not in SILENT_STATES)     # holds its place with no staleness to judge: running, starting, waiting_for_confirmation
# A room in one of these is spending a lane (a model call is in flight or about to be). One waiting for a person's
# yes/no is not.
LANE_STATES = ("running",)
WORKING_STATES = ("running",)      # doing its task's work right now (owner, 2026-11-10: not `starting`, not a wait for a yes/no, not `idle`)
ON_PAUSE = ("paused",)          # live on the state pages (LIVE_ON_PANEL) but not running: the Now page, the lane count and the work counters leave it out
SAYS_RUNNING = ("running", "idle")             # says it runs: silence past the stuck limit makes it dead, the stall guard revives it (`panel.states`); not LIVE_ON_PANEL
# The dispatcher's project lock and the panel's "this agent has not stopped" (`dispatcher.knobs.BUSY_STATES`, `panel.roomadmission.ACTIVE_ROOM`).
BUSY_FOR_DISPATCH = ("running", "starting", "idle", "paused", "waiting_for_confirmation")
TROUBLED_FOR_DISPATCH = ("error",)              # ... and these hold a project for the machine only (`dispatcher.knobs.TROUBLED_STATES`)
ALIVE_ON_PANEL = ("running", "starting", "idle", "paused", "waiting_for_confirmation")    # the rooms page's "alive" verdict (`panel.rooms.ROOM_ALIVE`)
LIVE_ON_PANEL = ("running", "starting", "idle", "paused", "waiting_for_confirmation")     # polled as live, shown as live (`panel.states.LIVE_STATUSES`, `panel.dash_rooms.LIVE_STATES`)
AWAKE_STATES = ("running", "starting", "idle", "waiting_for_confirmation")    # has not stopped: speaks for its task, takes an answer unresumed (`states.ACTIVE_STATUSES`, `inbox.ROOM_ON`)
FAILED_STATES = ("error", "stuck")              # a newer attempt that failed still speaks for its task (`panel.states.FAILED_STATUSES`)
BUSY_NOW = ("running",)    # working this minute: the panel's "busy" (`panel.states.BUSY_STATUSES`: the task's speaking room)
HANDS_ON = ("running", "starting", "waiting_for_confirmation")    # a branch or tree something may still be writing, whatever it counts as: the regate, the merge pass, the panel's `continue` and its action lockout wait for it
SETTLED_STATES = ("finished", "error", "stuck", "deleting", "paused")    # nothing moves the room: the bridge polls it less (`loop.SETTLED_STATES`)
LEFT_RUNNING = ("finished", "error", "stuck", "paused")     # a room seen running and now in one of these freed its lane (`loop.LEFT_RUNNING`)
ENDED_STATES = ("finished", "deleted", "deleting")     # over: not a pending heir, not a place holder, not a room a sweep closes again
CLOSABLE_STATES = ("error", "paused")           # an older attempt a newer one replaced may be closed from these (`superseded.CLOSABLE`)
STALE_ENDABLE = ("paused", "idle", "finished", "error")     # a stale room may be ended from these (`superseded.STALE_ENDABLE`)
RESUMABLE_STATES = ("error", "stuck", "paused", "idle")     # a stopped room a resume may start again: canvas-lane-follow's resume after a lane hold
PARALLEL_MIN, PARALLEL_MAX, PARALLEL_DEFAULT = 1, 3, 1
ROOM_PAGE = 100                   # conversations per page of the canvas list (`every_room`)
ROOM_PAGES = 10                   # ... and the most pages read: past this a room is invisible to every reader alike
TRUE_TAGS = ("1", "true", "yes")
OVER_FLAGS = ("retired", "closed", "abandoned", "superseded_by", "handed_over", "task_parked")   # a goal-record mark that says the room's work is over (`state.roles` and the run budget read it)


def every_room(get_page, pages=ROOM_PAGES):
    """Every conversation the canvas lists, a page at a time: THE room list. `get_page(params)` answers the canvas's `conversations/search` with
    `params` (`{"limit": ROOM_PAGE}`, then `page_id`); it raises when the canvas does, and so does this. Every reader of "which rooms exist" reads it,
    so none sees a room another misses: 2026-10-27, the canvas held 126 rooms, the state model read them all, the task list read the newest 40 and
    admission 100, and 15 open tasks whose only attempt was an older paused room had no room on the pages (the rig-state shadow)."""
    items, page = [], ""
    for _n in range(pages):
        body = get_page(dict({"limit": ROOM_PAGE}, **({"page_id": page} if page else {}))) or {}
        items += [i for i in (body.get("items") or []) if isinstance(i, dict)]
        page = str(body.get("next_page_id") or "")
        if not page:
            break
    return items


def abandoned(held):
    """True when a room's goal record says nobody is coming back to it: handed over to an heir, parked for the owner, or
    given up on by the bridge's stall guard (`stall_gave_up`: interrupted and resumed twice, still no event - 2026-10-11,
    rooms 60c7b25c and 066654c0 sat `paused` after that and held their projects' only place for hours). THE one reading of
    those flags: admission, review-server and rig-autodispatch all judge a silent room's staleness through it."""
    held = held or {}
    return bool(held.get("handed_over") or held.get("task_parked") or held.get("stall_gave_up"))


OPERATOR_STOP = "operator_stopped"    # the goal-record key: `{"at": epoch, "why": ...}`, written by `records.mark_operator_stop`


def operator_stopped(held):
    """True when the operator stopped this room (the panel's `stop`, Telegram's stop button) or abandoned the task's other attempt
    and left this room as it was (`records.park_siblings`). The mark stays until the operator resumes the room themselves
    (`records.clear_operator_stop`): nothing automatic wakes it. 2026-10-13: a reviewer the operator stopped was woken by the
    verdict nudge within 10 minutes, and the finished original of an abandoned room was resumed by its own queued fix round."""
    return bool((held or {}).get(OPERATOR_STOP))


# The reasons the RIG writes into an operator stop (`gate.tree`: a tree it could not read; `review.parkhold`: its task was parked; `records.park_siblings`: the owner
# abandoned the task's other attempt). Every other reason ("stop", "panel stop", "telegram /stop", "telegram stop button") is
# a person pausing this very room.
SUPERSEDED_REVIEW_STOP = "superseded review: "                    # `gate.tree.end_superseded_reviewer` writes it, the sweeps read it (2026-11-20)
RIG_STOP_WHY = ("failed closed", "abandoned ", "parked ", SUPERSEDED_REVIEW_STOP)


TASK_MOVED_ON_WHY = ("abandoned ", "parked ")     # the rig's stops that say the room's task moved on: `records.park_siblings` (the owner abandoned the task's other attempt), `review.parkhold` (the task is parked for the owner)


def task_moved_on(held):
    """True when the RIG stopped this room because its task moved on (`TASK_MOVED_ON_WHY`): nobody is coming back to it, so it holds no place. A
    parked task's paused room was a place held for the whole silent window (`HOLD_SILENT_MIN`, 6 h): ef420d6f held one of pie-js's two places
    from the park at 00:35 on 2026-10-21 and no automatic path could ever wake it. A stop whose reason is unknown or a person's is not one."""
    stop = (held or {}).get(OPERATOR_STOP)
    return isinstance(stop, dict) and str(stop.get("why") or "").startswith(TASK_MOVED_ON_WHY)


def room_kind(tags, held):
    """`reviewer | resolver | attempt | service`: what a room is for its task, from its canvas tags and its goal record - THE reading the state model
    (`state.inputs`) and the task list (`panel.dash_tables`) share. A reviewer or a resolver is a helper: it never speaks for the task it is tagged with
    (2026-10-27: the task list named reviewer ac04d4c6 as efi-i18n's room, the canvas listing it after the attempt it reviewed)."""
    tags, held = tags or {}, held or {}
    if tags.get("reviewof") or held.get("review_of"):
        return "reviewer"
    if held.get("conflict_of"):
        return "resolver"
    return "attempt" if tags.get("task") else "service"


def parked_for_owner(held):
    """True when the rig stopped this room because its task was parked for the owner (`review.parkhold`, a "parked ..." stop) - not because the owner
    threw it away (`records.park_siblings`, "abandoned ...")."""
    stop = (held or {}).get(OPERATOR_STOP)
    return isinstance(stop, dict) and str(stop.get("why") or "").startswith("parked ")


def speaks_for_task(tags, held, current=False):
    """True when a room tagged with a task may be the room that task is judged by: an attempt (`room_kind`) the rig did not stop because its task moved
    on (`task_moved_on`: nobody comes back to it) - except the task's CURRENT attempt (`current`, `attemptrank.is_current`) parked for the owner
    (`parked_for_owner`): it speaks, so the owner's card names it and offers what its doors accept (owner decision 2026-10-31). An attempt the owner
    abandoned never speaks. The state model's holder rules and the task list's room both start from it."""
    if room_kind(tags, held) != "attempt":
        return False
    return not task_moved_on(held) or (bool(current) and parked_for_owner(held))


def stopped_by_hand(held):
    """True when a PERSON stopped this room (the panel's stop, Telegram's /stop or stop button): a sweep never ends it. A stop
    the rig wrote (`RIG_STOP_WHY`) is not one; a stop whose reason is unknown counts as a person's, the safe reading."""
    stop = (held or {}).get(OPERATOR_STOP)
    if not stop:
        return False
    why = str(stop.get("why") or "") if isinstance(stop, dict) else ""
    return not why.startswith(RIG_STOP_WHY)


def ended_reason(held, tags=None):
    """"" for a room whose work is still open, else why it is over: its goal record or its canvas tags say `merged`, `closed`
    or `retired`. THE reading of "this room is done" that every resume asks (`gate.tree.room_tree_ready`, the panel's
    `run`/`continue`): a merged room's tree is gone, and a conversation woken there works in whatever directory is left
    (2026-10-14: it wrote the canonical tree). A person's own explicit resume skips this reading, never the tree check."""
    held, tags = held or {}, tags or {}
    if _mergetruth.is_merged(held) or _mergetruth.tags_merged(tags):
        return "the room is merged: its work is over, nothing resumes it"
    for key in ("closed", "retired"):
        if str(held.get(key) or tags.get(key) or "").strip().lower() in TRUE_TAGS:
            return "the room is %s: its work is over, nothing resumes it" % key
    return ""


PAUSE_RECORD = "paused_by"    # the goal-record key: `{"at": epoch, "by": caller, "why": reason}`, written by `records.mark_pause` for every pause the rig makes
PAUSE_SLACK_S = 1800           # a pause record may be this much older than the room's last activity: a step in flight lands after the stop


def pause_why(held, paused_at=None, tags=None):
    """Why a paused room is paused, as one phrase, from what the rig recorded in its goal record: "" when nothing explains it (an UNEXPLAINED
    pause: the canvas, a person in its page, or a caller that wrote no record). THE one reading of "is this pause explained": the panel's
    card and the sweep's `unexplained` pass both ask it (rig-bridge-2026-09-30: room cef83df6 stood paused 1.5 h and nothing in the rig's
    journal named who or why).

    Explained is: the operator's stop, a `paused_by` record (written by `records.pause_and_note` / `agent_control(by=..)` / `records.mark_pause`),
    the calls ceiling, a hand-over, a parked task, the stall guard giving up, a superseding room, or a room that is over (`ended_reason`).
    A `paused_by` record explains only the pause it was written for: with `paused_at` (epoch of the room's last activity) a record older than
    that by more than PAUSE_SLACK_S belongs to an earlier pause of a room that has run since."""
    held = held or {}
    stop = held.get(OPERATOR_STOP)
    if stop:
        said = str(stop.get("why") or "") if isinstance(stop, dict) else ""
        return "stopped: %s" % said if said else "stopped by the operator"
    note = held.get(PAUSE_RECORD)
    if isinstance(note, dict) and note.get("by"):
        try:
            fresh = paused_at is None or float(note.get("at") or 0) >= float(paused_at) - PAUSE_SLACK_S
        except (TypeError, ValueError):
            fresh = False
        if fresh:
            return "%s: %s" % (note["by"], note.get("why") or "paused")
    if held.get("ceiling_cut"):
        return "the calls ceiling cut it"
    if held.get("handed_over"):
        return "handed over to %s" % _short_id(held["handed_over"])
    if held.get("task_parked"):
        return "its task is parked for the owner (%s)" % held["task_parked"]
    if held.get("stall_gave_up"):
        return "the stall guard gave up on it"
    if held.get("abandoned"):
        return "the room was abandoned"
    return superseded_why(held) or ended_reason(held, tags)


def superseded_why(held):
    """"" unless another attempt of the task took this record's place (`superseded_by`, written by `superseded.close` and
    `merge.finish.supersede_sibling_attempts`), then "superseded by <id>". THE reading of "this attempt is over": it gets no review,
    autofix, hygiene commit or merge card, and goal-watch drives it no further (room 8597df74: 32 review rounds after it was replaced)."""
    by = (held or {}).get("superseded_by")
    return "superseded by %s" % _short_id(by) if by else ""


def _short_id(cid):
    return str(cid or "").replace("-", "").strip()[:8]


def _in_tree_of(path, tree):
    path, tree = str(path or "").rstrip("/"), str(tree or "").rstrip("/")
    return bool(path and tree) and (path == tree or path.startswith(tree + "/"))


def child_rooms(cid, conversations, tree=""):
    """The ids of the rooms in `conversations` (canvas conversation dicts: `id`, `tags`, `workspace.working_dir`,
    `parent_conversation_id`) that are children of room `cid`: a reviewer or resolver that names it (`reviewof` tag, the canvas's
    parent id), or any room whose working directory is inside `tree` (the room's own checkout; only a `/.worktrees/` path counts,
    never a project's canonical tree). THE one reading of "its child rooms": ending, stopping, deleting or removing the tree of a
    room ends these too (2026-10-14: the reviewer of an abandoned room went on 40 minutes and ran in the canonical tree)."""
    mine, out = _short_id(cid), []
    own_tree = tree if "/.worktrees/" in str(tree or "") else ""
    for conv in conversations or []:
        other = str(conv.get("id") or "")
        if not other or _short_id(other) == mine:
            continue
        tags = conv.get("tags") or {}
        where = ((conv.get("workspace") or {}).get("working_dir")) or tags.get("workdir")
        if mine in (_short_id(tags.get("reviewof")), _short_id(conv.get("parent_conversation_id"))) or _in_tree_of(where, own_tree):
            out.append(other)
    return out


def subject_over_why(subject_held, subject_exists=True, subject_tree_gone=False):
    """"" while the room a reviewer reads may still be reviewed, else why not: the subject is gone from the canvas (abandoned or
    deleted), its card is over (`ended_reason`: merged, closed, retired), the operator abandoned it (`abandoned` on its record), another attempt
    replaced it (`superseded_why`), or its tree is gone. A reviewer of such a subject may not
    run: it would read a tree that no longer is, and fall back to the canonical one."""
    if not subject_exists:
        return "the room it reviews is gone (abandoned or deleted)"
    why = ended_reason(subject_held)
    if why:
        return "the room it reviews is over: %s" % why
    if (subject_held or {}).get("abandoned"):
        return "the room it reviews was abandoned"
    if superseded_why(subject_held):
        return "the room it reviews was %s" % superseded_why(subject_held)
    if subject_tree_gone:
        return "the tree of the room it reviews is gone"
    return ""


def holds_nothing_why(held, tags=None, task_done=False, tree_gone=False):
    """"" while a room may still do something for its task (and so holds its project), else why it holds nothing: its card is
    over (merged, closed, retired, abandoned), its task file sits in `done/`, or its tree is gone. THE predicate the dispatcher's
    project lock and the panel's one-room-per-project admission both ask; a finished room whose branch awaits review, a fix round
    or a merge on an OPEN task is none of these and still holds (2026-10-15: e580220f and f7144cd6 held @foundation and kontrl
    over tasks long in `done/`)."""
    why = ended_reason(held, tags)
    if not why and (held or {}).get("abandoned"):
        why = "the room was abandoned"
    if not why and task_done:
        why = "its task file is under docs/TASKS/done/"
    if not why and tree_gone:
        why = "its tree is gone"
    return why


LADDER_ENDS = (_ladder.RUNG_SPLIT, _ladder.RUNG_PARK)      # the rungs that end a task's ladder: no room of it goes on


def ended_by_rig(held):
    """True when the rig ended this room on purpose and FINISHED that ending: the calls ceiling, the action budget or a repeat cut it
    (`ceiling_cut`), its ladder ended (`ladder_state` rung split or park) and the end was told (`told`: `lanes.end_ladder` ran after the
    room stopped, its work was committed and its claims freed). Its task goes on as smaller stages or as the owner's card, never in this
    room, so a silent such room holds nothing (`stale`). 2026-10-26: 689747e6, cut at 262 actions, held one of pie-js's two places
    paused - the split its own task needed and every other pie-js task waited on it. While the end is not finished (the stop not seen
    yet) the room still holds: its uncommitted work is not on the branch the stages are briefed from."""
    held = held or {}
    state = held.get("ladder_state") if isinstance(held.get("ladder_state"), dict) else {}
    return bool(held.get("ceiling_cut") and state.get("rung") in LADDER_ENDS and state.get("told"))


def rig_stopped(held):
    """True when the rig itself ended or stopped this room on purpose (`abandoned`, or the calls ceiling cut it: `ceiling_cut`), or the
    operator did (`operator_stopped`): never a room to resume on the strength of an outage, a nudge or a queued round. Unlike
    `abandoned` it does not free the room's place: a stopped room still belongs to its task - until the rig's own ending of it is finished
    (`ended_by_rig`): then its task goes on elsewhere and a silent such room holds nothing."""
    return abandoned(held) or bool((held or {}).get("ceiling_cut")) or operator_stopped(held)


HEIR_HOLD_H = 1.0    # an heir that sits silent holds its place no longer than this
HOLD_SILENT_MIN = float(os.environ.get("AUTODISPATCH_PAUSED_HOLD_H", "6")) * 60   # a silent room keeps its place this long after its last agent step
STEP_FLIGHT_S = 7200      # a rig step's stamp lasts this long unless its caller gives the step's own bound


def epoch(text):
    """Seconds since 1970 of a canvas stamp (`2026-10-04T16:16:21.275Z`, with or without the Z), None when unreadable."""
    try:
        return float(calendar.timegm(time.strptime(str(text or "").replace("Z", "").split(".")[0], "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return None


# `ConversationStateUpdateEvent` keys written to a room from outside its own work: not the room's activity. Measured 2026-10-13
# on CT 109, events after a room's last action or message: tags 400, execution_status 63, goal 23, stats 6, agent 5 (the rig's
# model switch), blocked_actions 5. `execution_status` stays activity (a resume or an error is the room's own state change).
RIG_WRITES = ("tags", "title", "goal", "agent", "stats", "hook_config", "security_analyzer", "confirmation_policy")


def is_activity(event):
    """True for an event that is the room's own doing or happening to it: an action, a message, an observation, an error. The rig's
    own tag and title writes (a `ConversationStateUpdateEvent` with key `tags`) are not: they bump the canvas `updated_at` and pile
    up on top of a silent room (2026-10-12: 12 in 5 h kept a room that had made no step for a day on its project)."""
    if not isinstance(event, dict) or not event.get("kind"):
        return False
    return not (event.get("kind") == "ConversationStateUpdateEvent" and str(event.get("key") or "") in RIG_WRITES)


def last_step(events, created=None):
    """Epoch of the room's last activity (`is_activity`) in `events`, a canvas event page of any order. With none in the page: the
    OLDEST timestamp the page holds (every activity is older than the page, so it is a safe upper bound on the age, and far better
    than the room's creation), else `created`; None when there is nothing to go on."""
    stamps = [(epoch(e.get("timestamp")), is_activity(e)) for e in events or [] if isinstance(e, dict)]
    stamps = [(t, act) for t, act in stamps if t is not None]
    acts = [t for t, act in stamps if act]
    if acts:
        return max(acts)
    if stamps:
        return min(t for t, _ in stamps)
    return epoch(created) if created else None


def step_in_flight(held, now=None):
    """True while a rig step on this room's branch (a measurement, a merge) is running: its goal record carries
    `rig_step = {kind: {"at", "until"}}` (`records.stepping` stamps a kind and clears just that kind when the step ends). A stamp
    past its own `until` is a step that died with its process. A review is not stamped: a reviewer room is itself a room
    (`room_row`, `places_of`)."""
    now = time.time() if now is None else now
    steps = (held or {}).get("rig_step")
    for stamp in (steps.values() if isinstance(steps, dict) else ()):
        try:
            if float(stamp["until"]) > now:
                return True
        except (TypeError, KeyError, ValueError):
            continue
    return False


def stale(held, step_at, now=None):
    """THE hold rule for a silent room (SILENT_STATES, or an errored one): True when it holds nothing. It holds its place only
    while (a) its last activity (`step_at`, epoch: `last_step`) is younger than HOLD_SILENT_MIN (HEIR_HOLD_H at most for an heir,
    whose goal record has `inherit_of`: 2026-10-11 two clean-round heirs sat paused for 10-13 h) or (b) a rig step on its branch
    is in flight (`step_in_flight`). Handed over, parked or given up on holds nothing. `step_at` may be a function, called only
    when the answer needs it (a read of the canvas); None is a room whose age is unknown: it holds. The same call for admission,
    review-server and rig-autodispatch."""
    held = held or {}
    if abandoned(held) or task_moved_on(held) or ended_by_rig(held):
        return True
    if step_in_flight(held, now):
        return False
    if callable(step_at):
        step_at = step_at()
    if step_at is None:
        return False
    limit = min(HOLD_SILENT_MIN, HEIR_HOLD_H * 60) if held.get("inherit_of") else HOLD_SILENT_MIN
    return _hoststop.quiet_age(step_at, now) > limit * 60          # down time is not silence (`common.hoststop`)



def released(status, held, step_at, now=None):
    """True when a silent room (`SILENT_STATES`) is `stale`: it holds no place and no file claim, however it ranks among its task's attempts.
    Its task is dispatchable again, and the next room continues its branch. THE answer the dispatcher (`holds_place`), the state model
    (`roles.holds_a_place`) and the pages' card (`states.task_state`, reason `released`) all give for a paused holder past `HOLD_SILENT_MIN`
    (2026-10-27: the model kept 15 tasks' places for paused rooms silent 30-100 h while the dispatcher had let them go after 6 h)."""
    status = str(status or "").lower()
    return status in RELEASED_STATES or (status in SILENT_STATES and stale(held, step_at, now))


def holds_place(status, held, step_at, now=None):
    """Whether a room of an open task holds its project's place (and its file claims): a working room does; a silent one only until it is
    `released` (a `stuck` one at once); any other state (error, finished) does not. `step_at` as for `stale` (an epoch, a function, or None for an unknown age)."""
    status = str(status or "").lower()
    if status in HOLD_ALWAYS:
        return True
    return status in SILENT_STATES and not released(status, held, step_at, now)


def _row_projects(row):
    """The projects of a room row: `room_row`'s list, or the panel row's `project` and comma-separated `projects`."""
    projects = row.get("projects")
    if isinstance(projects, (list, tuple, set)):
        return sorted(str(p) for p in projects if p)
    return room_projects(row.get("project"), projects)


def superseded_by_merge(rows):
    """The cids of the rooms that hold no place because their task MERGED through a later room: not working, not merged themselves, and another
    room of the same task and project that is merged was created at or after them (the heir that finished what its predecessor errored on or
    left paused: d362cf9b ended `error`, 655f8303 merged the task at 02:34). `rows` are `room_row` shapes or the panel's room rows (`cid`, `task`,
    `status`, `merged`, `created`, `projects` or `project`). A room with no readable creation time is never released by this, and a task reopened
    after its merge starts again: its new rooms are younger than the merged one."""
    merged_at = {}
    for row in rows:
        when = epoch(row.get("created"))
        if when is not None and row.get("task") and _mergetruth.is_merged(row):
            for project in _row_projects(row):
                merged_at[(project, row["task"])] = max(when, merged_at.get((project, row["task"]), 0.0))
    out = set()
    for row in rows:
        mine = epoch(row.get("created"))
        if mine is None or not row.get("task") or _mergetruth.is_merged(row) or row.get("reviewer") or str(row.get("status") or "") in HOLD_ALWAYS:
            continue
        if any(merged_at.get((project, row["task"]), -1.0) >= mine for project in _row_projects(row)):
            out.add(str(row.get("cid") or ""))
    return out


def room_holds(status, merged=False, stale=False):
    """Whether a room in this state still holds its place. A merged room holds nothing, whatever it still says; a
    silent one (SILENT_STATES) holds nothing once `stale`, a `stuck` one never holds."""
    if merged or status in RELEASED_STATES or (stale and status in SILENT_STATES):
        return False
    return status in HOLD_STATES or status == "paused"


def parallel_of(raw):
    """(room limit 1-3, parallel-safe flag) out of one project's policy entry - (1, False) when none is recorded."""
    if isinstance(raw, dict):
        try:
            rooms = int(raw.get("parallel_rooms") or PARALLEL_DEFAULT)
        except (TypeError, ValueError):
            rooms = PARALLEL_DEFAULT
        return min(PARALLEL_MAX, max(PARALLEL_MIN, rooms)), bool(raw.get("parallel_safe"))
    return PARALLEL_DEFAULT, False


def priority_of(raw):
    """The development priority of one project's policy entry: an integer, higher first, 0 when none is recorded (the bare level string)."""
    try:
        return int(raw.get("priority") or 0) if isinstance(raw, dict) else 0
    except (TypeError, ValueError):
        return 0


def places_of(holding):
    """{task: first room entry}: the rooms of one task are one place (a room with no task is its own)."""
    places = {}
    for entry in holding or []:
        places.setdefault(entry.get("task") or entry["cid"], entry)
    return places


def room_projects(project, projects):
    """The projects a room works in: its `project` tag and its comma-separated `projects` tag, the one reading for admission and the dispatcher."""
    found = set(p for p in str(projects or "").split(",") if p)
    if project:
        found.add(str(project))
    return sorted(found)


def room_row(conv, stale=False, task=None):
    """The one shape `admit` reads, out of a canvas conversation (its status and tags). `stale`: the caller's
    judgement of a silent room (handed over, parked, or silent too long). `task`: when the tags do not carry it."""
    tags = conv.get("tags") or {}
    status = str(conv.get("execution_status") or "").lower()
    merged = _mergetruth.tags_merged(tags)                      # the merge step's flag or git's answer (`mergedgit`)
    projects = set(room_projects(tags.get("project"), tags.get("projects")))
    reviewer = bool(tags.get("reviewof"))
    return {"cid": str(conv.get("id") or ""), "task": str(task if task is not None else tags.get("task") or ""),
            "projects": sorted(projects), "reviewer": reviewer, "status": status,
            "review_of": str(tags.get("reviewof") or ""),
            "merged": merged, "created": str(conv.get("created_at") or ""),        # `superseded_by_merge` reads them
            "holds": room_holds(status, merged, stale),
            "lane": status in LANE_STATES}


def lanes_of(rooms, count_reviewers=True, skip=""):
    """The rooms spending a lane right now - the number `rooms.max_running` is compared with."""
    return [r for r in rooms if r.get("lane") and r["cid"] != skip and (count_reviewers or not r.get("reviewer"))]


def _project_refusal(holding, task, limit, safe, owner):
    places = places_of(holding)
    if task and task in places:
        return None if owner else {"code": "on_it", "rooms": [places[task]], "limit": limit}
    if not places:
        return None
    rooms = list(places.values())
    if len(places) >= limit:
        return {"code": "limit", "rooms": rooms, "limit": limit}
    if not safe:
        return {"code": "unsafe", "rooms": rooms, "limit": limit}
    return None


def admit(rooms, projects, task, policy, max_running, count_reviewers=True, replaces="", reviewer=False, owner=False,
          waiting=()):
    """None when a room may start or resume, else `{"code": "full"|"on_it"|"limit"|"unsafe", "rooms": [...],
    "limit": n, "project": p}` (`project` is "" for `full`). THE gate.

    `rooms` is every room the canvas lists, as `room_row` shapes. `policy` is `{project: entry}` for `parallel_of`.
    `replaces` is the room this one continues (see the module docstring); `reviewer` marks a reviewer or helper room;
    `owner` is the owner's explicit wish for a second room on a task that is already held. `max_running=None` asks only
    about the projects (a dispatcher filtering candidates, which counts the lanes itself with `lanes_of`). File overlap
    between parallel rooms stays with the caller that can read the branches.

    `waiting` is the fix rounds that have a verdict and no lane yet (`{"cid", "task"}`). Finishing reviewed work beats
    starting new work (2026-10-10: 30 rounds skipped for full lanes while new tasks took every lane that freed): a NEW
    room - not a continuation (`replaces`), not a reviewer, not the owner's own wish, not a round's own task - is refused
    (`fix_first`) when the lanes still free would all be needed by the rounds waiting. `rooms` then names those rounds.
    """
    mine = next((r for r in rooms if replaces and r["cid"] == replaces), None)
    if max_running is not None and not (reviewer and not count_reviewers) and not (mine and mine.get("lane")):
        busy = lanes_of(rooms, count_reviewers, skip=replaces)
        if len(busy) >= max_running:
            return {"code": "full", "rooms": busy, "limit": max_running, "project": ""}
    if reviewer:
        return None
    if max_running is not None and not replaces and not owner:
        ahead = [w for w in (waiting or ()) if not (task and w.get("task") == task)]
        if ahead and max_running - len(lanes_of(rooms, count_reviewers)) <= len(ahead):
            return {"code": "fix_first", "rooms": ahead, "limit": max_running, "project": ""}
    over = superseded_by_merge(rooms)                       # a room whose task merged through a later one holds nothing (it is not working)
    for project in [p for p in (projects or []) if p]:
        # a reviewer writes nothing: it holds no place and counts toward no project limit (2026-10-17: two reviewers filled pie-js's 3 places)
        holding = [r for r in rooms if r.get("holds") and not r.get("reviewer") and r["cid"] != replaces and r["cid"] not in over
                   and project in r.get("projects", ())]
        refusal = _project_refusal(holding, task, *parallel_of((policy or {}).get(project)), owner)
        if refusal:
            refusal["project"] = project
            return refusal
    return None


def still_waited_for(waiting, rooms_by_cid, held_of, now=None):
    """`waiting` (`admit`'s fix rounds and transient resumes, `{"cid", ...}`) without the entries whose room cannot use a lane:
    one that is `stuck`, `error` or `paused` and has made no agent step for longer than the hold limit (`stale`, the very rule
    that stops it holding its place). 2026-10-13: a `stuck` room with no step for hours kept every free lane refused
    (`fix_first`). `rooms_by_cid`: the panel's room rows (status, `last_step`); `held_of(cid)`: its goal record. A room the
    rows do not know stays waited for."""
    out = []
    for entry in waiting or ():
        room = rooms_by_cid.get(str(entry.get("cid") or "")) or {}
        if str(room.get("status") or "") in SILENT_STATES + ("error",) and stale(held_of(str(entry["cid"])), room.get("last_step"), now):
            continue
        out.append(entry)
    return out


def reserving(waiting, rows, step_of, limit_h, now=None):
    """`waiting` (`admit`'s fix rounds, `{"cid", ...}`) without the rounds of a room that has been idle for more than `limit_h` hours
    (setting `rooms.fix_hold_idle_h`; 0 = no limit): such a round runs when a lane frees, as every round does, but it does not KEEP a lane
    while new tasks wait. Measured 2026-11-20: room 5d73fba7 sat paused (a handover) for 13 h with its review asking for changes, and
    for hours every pass said "fix_first" with 50 tasks eligible. A room that is working (`LANE_STATES`) or in a rig step reserves; so does
    one whose age cannot be read (`step_of(cid)` -> epoch or None: the age is unknown, the room keeps its lane, as in `stale`).
    `rows`: `room_row` shapes (cid, status). A red-gate round (`red_gate` on the entry, `parked.red_gate_rounds_waiting`) is not judged by this limit:
    its room ended when its gate was measured red, so it is idle by nature (2026-11-21: 4.5 h behind full lanes), and its own bound is shorter
    (`redgatedue.reserves`: `RED_GATE_KEEP_S` after the bridge first found it a place)."""
    if not limit_h or limit_h <= 0:
        return list(waiting or ())
    by_cid = {str(r.get("cid") or ""): r for r in rows or ()}
    out = []
    for entry in waiting or ():
        row = by_cid.get(str(entry.get("cid") or ""))
        if entry.get("red_gate") or row is None or row.get("lane") or str(row.get("status") or "").lower() in LANE_STATES:
            out.append(entry)
            continue
        at = step_of(str(entry["cid"]))
        quiet = _hoststop.quiet_age(at, now)
        if quiet is None or quiet <= limit_h * 3600:
            out.append(entry)
    return out


def named(refusal):
    """The short ids of the rooms a refusal names, one per place - the way every hold line words it."""
    return ", ".join(str(entry["cid"])[:8] for entry in refusal["rooms"])


__all__ = ['ended_by_rig', 'released', 'holds_place', 'LADDER_ENDS', 'superseded_by_merge', 'superseded_why', 'task_moved_on', 'TASK_MOVED_ON_WHY', 'WORKING_STATES', 'child_rooms', 'pause_why', 'PAUSE_RECORD', 'PAUSE_SLACK_S', 'subject_over_why', 'holds_nothing_why', 'abandoned', 'ended_reason', 'operator_stopped', 'stopped_by_hand', 'RIG_STOP_WHY', 'SUPERSEDED_REVIEW_STOP', 'OPERATOR_STOP', 'rig_stopped', 'epoch', 'HEIR_HOLD_H', 'HOLD_SILENT_MIN', 'HOLD_STATES', 'RELEASED_STATES', 'HOLD_ALWAYS', 'SAYS_RUNNING', 'ON_PAUSE', 'HANDS_ON', 'last_step', 'stale', 'step_in_flight', 'STEP_FLIGHT_S', 'is_activity', 'RIG_WRITES', 'LANE_STATES', 'PARALLEL_DEFAULT', 'PARALLEL_MAX', 'PARALLEL_MIN', 'TRUE_TAGS', 'admit',
           'lanes_of', 'named', 'reserving', 'still_waited_for', 'parallel_of', 'priority_of', 'places_of', 'room_holds', 'room_projects', 'room_row', 'ROOM_PAGE', 'ROOM_PAGES', 'every_room', 'room_kind', 'speaks_for_task', 'parked_for_owner', 'SILENT_STATES']
