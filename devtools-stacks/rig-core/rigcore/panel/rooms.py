"""`rigcore.panel.rooms` - whether the panel has a canvas at all (`PANEL_ROOMS`, decided from configuration, never from a probe), the
refusal a room-facing route answers with when it has none, and what the panel knows about one room: origin, lane, last failure,
pending question, the inputs of a fix round and the cause fields of a task.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). Review-server's own globals
(`canvas`, `cached`, `SNAP_DIR`, ...) are reached lazily through `_legacy_panel`, inside a function body."""

import html
import json
import os
import time

import rigcore.admission as _admission
import rigcore.common.cause as _cause
import rigcore.common.text as _text
import rigcore.common.config as _config
import rigcore.common.editsig as _editsig
import rigcore.common.endfacts as _endfacts
import rigcore.common.holds as _holds
import rigcore.common.laneroles as _laneroles
import rigcore.common.lastevent as _lastevent
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.projectmode as _projectmode
import rigcore.common.scrub as _scrub
import rigcore.panel.stores as _stores
from rigcore import _legacy_panel


# The canvas UI's own route for a conversation, from its manifest (`conversations/:conversationId`). The API
# is on :8000 behind the proxy; a person needs the host name, not the container port.
CANVAS_UI = os.environ.get("CANVAS_UI", "http://canvas.local/canvas/conversations/%s")
# The tiers the agents live on (`laneroles.lanes("panel_main")`: the rooms' loop lanes and the lanes a person's tool calls, as the core publishes
# them). Everything else the planner knows about is real but rarely looked at, and a table of twenty-two rows hides the few that matter.
MAIN_TIERS = _laneroles.FALLBACK["panel_main"]
# ────────────────────────── is the integration present ──────────────────────────
#
# rig-panel-70. One notion, one gate, one subsystem. The panel is a gateway half - providers,
# settings, the dashboard's route/queue/usage tables - and a rooms half, and only the second one
# needs the canvas. Until now the second was assumed: `canvas()` was a bare wrapper over `fetch()`
# and nothing in this file asked whether there was a canvas to wrap.
#
# Decided from **configuration**, never from a live probe. The difference matters and is the whole
# reason this is not a health check: a canvas whose container is restarting is down for ninety
# seconds, and a panel installed without an integration is configured that way for good. A probe
# answers the same for both, so a probe would make the room half flicker in and out on a working
# rig - which is how a gate like this earns a reputation for flakiness and gets ripped out.
#
# `CANVAS` cannot be the test. It is `rigconf.get("CANVAS_URL", "http://localhost:8000")`, so it
# is never empty, and a base install that was never given an integration would read as configured.
# What is read instead is whether anything *named* a canvas - the environment or /etc/rig.conf - or
# whether the bridge keeps state here, which only a rig with rooms does.
#
# `PANEL_ROOMS` is the switch, and it is deliberately the only one: one coarse gate over one
# subsystem, with the end state `rig-split-69` records. If a second gate ever looks necessary, that
# is the signal the real split is due - not that another flag is.
ROOMS_SWITCH = "PANEL_ROOMS"
ROOMS_YES = ("1", "on", "yes", "true")
ROOMS_NO = ("0", "off", "no", "false")
# The named status, so a caller can branch on something stable instead of matching prose.
ROOMS_STATUS = "integration-absent"
# The sentence, in both languages this panel speaks. The bar `rig-bridge-60` set for wording is that
# a person can predict the consequence from the words alone, so each of these says three things: what
# is missing, what still works, and the one edit that turns it on.
ROOMS_REFUSAL = {
    "en": "This panel is configured without the rooms integration, so it has no rooms, tasks, diffs "
          "or reviews to answer with. Everything gateway-facing - providers, settings and the "
          "dashboard - works here exactly as it always does. To switch the rooms half on, name the "
          "canvas in /etc/rig.conf as CANVAS_URL=http://<host>:8000, or set PANEL_ROOMS=on there if "
          "it is named already, then restart review-server.",
    "uk": "Цю панель налаштовано без інтеграції кімнат, тож їй нема чим відповісти: немає ні кімнат, "
          "ні задач, ні дифів, ні рев'ю. Усе, що стосується шлюзу - провайдери, налаштування й "
          "дашборд - працює тут точно так само, як завжди. Щоб увімкнути половину з кімнатами, "
          "вкажіть canvas у /etc/rig.conf як CANVAS_URL=http://<host>:8000 або, якщо його вже "
          "вказано, задайте там PANEL_ROOMS=on, і перезапустіть review-server.",
}


class RoomsAbsent(Exception):
    """Raised by `canvas()` on a panel configured without the rooms integration.

    An exception and not a `None`: every caller in this file already wraps its canvas read in
    `except Exception` and degrades, so this reaches all of them without a single call site
    changing - it simply arrives in microseconds instead of after a timeout.
    """


def rooms_state():
    """Whether the rooms integration is configured here, and what said so. Cached, not per request."""
    def produce():
        said = _legacy_panel.rigconf.get(ROOMS_SWITCH, "").strip().lower()
        if said in ROOMS_NO:
            return {"present": False, "source": "%s=%s" % (ROOMS_SWITCH, said)}
        if said in ROOMS_YES:
            return {"present": True, "source": "%s=%s" % (ROOMS_SWITCH, said)}
        named = _legacy_panel.rigconf.get("CANVAS_URL", "").strip()
        if named:
            return {"present": True, "source": "CANVAS_URL names %s" % named}
        if os.path.exists(BRIDGE_STATE):
            return {"present": True, "source": "the bridge keeps state at %s" % BRIDGE_STATE}
        return {"present": False,
                "source": "nothing names a canvas (no CANVAS_URL in the environment or "
                          "/etc/rig.conf) and there is no bridge state at %s" % BRIDGE_STATE}
    # Five minutes. It answers from a file and two environment lookups, so the TTL is not about cost -
    # it is so that editing /etc/rig.conf is picked up without a restart, within a readable interval.
    return _legacy_panel.cached("rooms_state", 300, produce)


def rooms_present():
    return bool(rooms_state()["present"])


def rooms_refusal():
    """The body every refused room-facing route answers with."""
    return {"ok": False, "status": ROOMS_STATUS,
            # `error` is what the pages and the two host-side tools already read; the pair beside it
            # is there so a reader in either language gets the same sentence without a round-trip.
            "error": ROOMS_REFUSAL["en"],
            "message": {"uk": ROOMS_REFUSAL["uk"], "en": ROOMS_REFUSAL["en"]},
            "source": rooms_state()["source"],
            # Shape-compatible with the tables that read `.rows`, but never a silent empty list:
            # `status` and `error` are always beside it.
            "rows": []}


# The room half, path by path. Derived from the handler below rather than kept as a hand-written
# list: each of these cannot answer without a canvas, and together they are - by construction - the
# surface a later split has to expose. That is the argument that chose a gate over a split.
ROOM_PATHS = frozenset((
    "/",                                                     # the review page: one room's branch
    "/api/tasks", "/api/files", "/api/diff", "/api/comments",
    "/api/comment", "/api/comment/drop", "/api/viewed", "/api/send", "/api/decide",
    "/api/decide/result",                                   # a-panel-merge-says-what-happened
    "/api/card",                                            # the-panel-is-where-a-card-lives
    "/api/confirm",                                         # rig-panel-confirm
    "/api/dash/room", "/api/dash/task",
    # The two producers behind the /api/dash/ prefix that read the canvas. The other nine there -
    # providers, catalogue, policy, usage, groups, health, demos, accounts, queues - do not.
    "/api/dash/rooms", "/api/dash/tasks",
    "/review", "/api/now",                                  # `/review` only redirects now; Now reads rooms
    "/task", "/api/dash/task-page", "/api/dash/task-job",   # the task page with its Review section
    "/inbox", "/api/inbox", "/api/ask", "/api/answer/result",   # Потребує мене, and the answer to a room's question
    "/projects", "/api/projects",                           # Проєкти: the tasks of every project, by state
    "/proposed", "/api/dash/proposed",                      # Proposals: the drafts the owner moves to the queue, which only a room works
))


def rooms_page():
    """The same refusal as a page, for the one room-facing route that serves HTML."""
    return (_legacy_panel.page("rooms")
            .replace("__STATUS__", html.escape(ROOMS_STATUS))
            .replace("__UK__", html.escape(ROOMS_REFUSAL["uk"]))
            .replace("__EN__", html.escape(ROOMS_REFUSAL["en"]))
            .replace("__SOURCE__", html.escape(rooms_state()["source"]))
            .replace("__DASH__", "dashboard")
            .replace("__PROVIDERS__", "providers")
            .replace("__SETTINGS__", "settings")).encode()


def topic_links():
    """conversation id -> a Telegram link to its topic, from the bridge's bindings.

    A binding key is `<chat>:<thread>`; Telegram's own deep link drops the `-100` prefix of a supergroup id.
    """
    def produce():
        out = {}
        state = _stores.bridge_state()
        for key, row in (state.get("bindings") or {}).items():
            if not isinstance(row, dict):
                continue
            cid = row.get("conversation_id") or row.get("conversation") or row.get("cid") or ""
            if not cid or ":" not in key:
                continue
            chat, thread = key.split(":", 1)
            if not thread.isdigit():
                continue
            out[cid] = "https://t.me/c/%s/%s" % (chat.lstrip("-").removeprefix("100"), thread)
        return out
    return _legacy_panel.cached("topic_links", 60, produce)


# ────────────────────────── what a room is, and what became of it ──────────────────────────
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
# rig-panel-confirm: `waiting_for_confirmation` added - a room paused on a decision and holding no
# work tag (measured: a scratch probe with no project) used to fall to `debris` below, the lane a
# folded-away, stopped room gets. It is neither stopped nor debris - it is spending money on hold.
ROOM_ALIVE = _places.ALIVE_ON_PANEL
ROOM_WORK_TAGS = ("task", "project", "projects", "branch")


def room_origin(tags, parent):
    """(origin, why): who opened this room, and which field says so."""
    tags = tags or {}
    said = str(tags.get("source") or "").strip()
    if said:
        return said, "its own `source` tag says so"
    if str(tags.get("reviewof") or "").strip() or str(parent or "").strip():
        return "reviewer", "bridge.py's start_reviewer writes `reviewof`, and the canvas gives a child " \
                           "room a parent_conversation_id"
    if str(tags.get("projects") or "").strip() or str(tags.get("branch") or "").strip():
        return "bridge", "no `source` tag, but bridge.py's tags_mirror wrote `projects`/`branch` from " \
                         "its goal row"
    return "unknown", "no tag says who opened it - and no dispatch path in this rig leaves a room " \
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

    The same rule `room-outcome-audit` and `infra_fault` use (`rigcore.common.lastevent`): only the room's **last
    meaningful** event counts, because a later `ActionEvent` means the room moved past the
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
    key = "room_fail:%s" % cid
    now = time.time()
    with _legacy_panel._CACHE_LOCK:
        hit = _legacy_panel._CACHE.get(key)
        if hit and now - hit[0] < ROOM_FAIL_TTL:
            return hit[1]
    try:
        got = _legacy_panel.canvas("/api/conversations/%s/events/search?limit=30&sort_order=TIMESTAMP_DESC" % cid,
                     timeout=25)
    except Exception as error:                                     # noqa: BLE001
        # Deliberately **not** cached, and deliberately not `{}`.  Measured 2026-09-21 23:29: a canvas
        # that was busy for one minute put `{}` in the cache for five, and for those five minutes the
        # only failed room in the rig rendered with no cause and no code - indistinguishable from a room
        # that had ended cleanly.  An unread cause is its own answer and is retried on the next load.
        return {"unread": str(error)[:120] or error.__class__.__name__}
    items = got.get("items") if isinstance(got, dict) else got
    event = _lastevent.last_event(items)                           # state noise skipped, a later `running` update ends it
    # The restart error is a tool's, not a conversation's: "A restart occurred while this tool was in progress" (AgentErrorEvent,
    # canvas classification internal, retryable false). It is the canvas's own restart, so it is read as retryable.
    restart = isinstance(event, dict) and str(event.get("kind")) == "AgentErrorEvent" \
        and _scrub.fail_kind(event.get("error")) == "restart"
    if not isinstance(event, dict) or (str(event.get("kind")) != "ConversationErrorEvent" and not restart):
        value = {}                                                 # it really did not end on an error
    else:
        mark = event.get("classification")
        mark = mark if isinstance(mark, dict) else {}
        value = {"code": str(event.get("code") or event.get("kind") or ""),
                 "detail": " ".join(str(event.get("detail") or event.get("error") or "").split())[:240],
                 "kind": str(mark.get("kind") or ""),
                 "retryable": True if restart else mark.get("retryable"),
                 "action": str(mark.get("user_action") or "")}
    with _legacy_panel._CACHE_LOCK:
        _legacy_panel._CACHE[key] = (now, value)
    return value


# rig-panel-confirm: a room in `waiting_for_confirmation` was Telegram-only - the panel showed
# nothing, and without Telegram the room waited forever, silently (measured on 61d5eee1,
# components/pie-js, 2026-09-27: its analyser flagged `rm -rf packs/* examples/* screenshot.png` at
# risk HIGH and only `bridge.py`'s own Telegram prompt could answer it). The action and its risk are
# read the same way `bridge.py`'s `pending_action()` does - the last ActionEvent - because this
# process has no other route to that record: it is not the bridge, so it cannot hold the sandbox
# session `respond_confirmation()` itself needs.
ROOM_PENDING_TTL = 15


def room_pending(cid):
    """What a room in `waiting_for_confirmation` is stuck on: (what, risk), or `{}` unread.

    Cached briefly, not hard like `room_fail()`: a live confirmation is exactly the moment an
    operator is looking at this row, and 300 s of a stale answer is the wrong trade here.
    """
    key = "room_pending:%s" % cid
    now = time.time()
    with _legacy_panel._CACHE_LOCK:
        hit = _legacy_panel._CACHE.get(key)
        if hit and now - hit[0] < ROOM_PENDING_TTL:
            return hit[1]
    try:
        # rig-panel-confirm: measured live - `kind__eq` on this endpoint is a no-op (a scratch probe's
        # search for `kind__eq=ActionEvent&limit=1` came back with the newest event of *any* kind, a
        # `ConversationStateUpdateEvent`). `bridge.py`'s own `fetch_events()` never trusted this filter
        # alone either - it re-filters client-side - so this reads a window and does the same, rather
        # than believing a `limit=1` answer the server did not actually narrow.
        got = _legacy_panel.canvas("/api/conversations/%s/events/search?limit=25&sort_order=TIMESTAMP_DESC"
                     "&kind__eq=ActionEvent" % cid, timeout=25)
    except Exception as error:                                     # noqa: BLE001
        return {"unread": str(error)[:120] or error.__class__.__name__}
    items = got.get("items") if isinstance(got, dict) else got
    actions = [e for e in (items or []) if isinstance(e, dict) and e.get("kind") == "ActionEvent"]
    event = actions[0] if actions else None
    value = {}
    if isinstance(event, dict):
        action = event.get("action") if isinstance(event.get("action"), dict) else {}
        name = event.get("tool_name") or action.get("kind") or ""
        # rig-panel-confirm: measured live (a scratch probe, `rm -rf /tmp/rig-confirm-probe-*`) -
        # this build's own ActionEvent carries `arguments` as a JSON *string*, not a dict, so
        # `isinstance(args, dict)` failed silently and this always came back empty. `action` already
        # holds the same fields as a proper dict (`action.command` in that event) and is tried first.
        args = event.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except (TypeError, ValueError):
                args = {}
        if not isinstance(args, dict):
            args = {}
        brief = ""
        for field in ("command", "path", "file_path", "url", "query", "content"):
            val = action.get(field) or args.get(field)
            if val:
                brief = " ".join(str(val).split())[:300]
                break
        value = {"what": ("%s%s" % (name, (": " + brief) if brief else "")),
                 "risk": str(event.get("security_risk") or "")}
    with _legacy_panel._CACHE_LOCK:
        _legacy_panel._CACHE[key] = (now, value)
    return value


# retry-by-cause-not-by-timer (docs/research/2026-10-15) section 8: what the owner sees of a task comes from what the rig decided, not from a mark's
# sentence. Two facts go on the dashboard row, both computed by the rules the dispatcher and the bridge share:
#   `owner_hold` - `{"kind", "reason"}` of `parked.owner_hold_detail` (a park of any kind, a cap, the ladder, rejected rooms), or None: the task is the
#                  owner's turn; the card says why and the way out;
#   `cause`      - the newest room's gate (`cause.gate_of`: from the `check_*` fields), what the audit read it to have left (`judged`: kind and what
#                  happens next) and whether the bridge's look at its tree is still pending - `panel.states.task_state` turns it into the card's words.
def cause_stores():
    """`(goal records, park store, the audit's state)`, read once per 5 s: what `task_cause_fields` is given for every task of a listing."""
    now = time.time()
    with _legacy_panel._CACHE_LOCK:
        got = _legacy_panel._CACHE.get("cause_stores")
    if got and now - got[0] < 5:
        return got[1]
    value = (_parked.load_rows(_legacy_panel.SNAP_DIR), _parked.read_parks(_legacy_panel.SNAP_DIR), _stores.room_audit() or {})
    with _legacy_panel._CACHE_LOCK:
        _legacy_panel._CACHE["cause_stores"] = (now, value)
    return value


FIX_INPUTS_TTL = 45
_FIX_INPUTS = {}                                                   # {request kind: (when, {project: {task: recommended cid}})}; guarded by _CACHE_LOCK


def remember_fix_inputs(kind, by_project):
    """Keep `{project: {task: cid}}` (the recommended attempt per task, which the request that built the task list already computed) for `FIX_INPUTS_TTL` s, so
    concurrent page loads and the rows of a listing share it: `task_cause_fields` never measures it itself."""
    with _legacy_panel._CACHE_LOCK:
        _FIX_INPUTS[kind] = (time.time(), by_project)
    return by_project


def fix_inputs_of(project, kind="tasks"):
    """`{task: cid}` of `project` from the last `remember_fix_inputs(kind)` still fresh; {} when none (nothing known disqualifies nothing)."""
    with _legacy_panel._CACHE_LOCK:
        got = _FIX_INPUTS.get(kind)
    return dict((got[1] or {}).get(project) or {}) if got and time.time() - got[0] < FIX_INPUTS_TTL else {}


def task_cause_fields(project, task, cleared_on, room, now=None, recommended=None):
    """`(owner_hold, cause)` for one open task of `project` (see above). `cleared_on` is the task file's own `cleared_on:` value, `room` the dashboard
    row's room dict. `recommended` is `{task: cid}` of the project, built once per request; no canvas or network call is made per row here."""
    now = time.time() if now is None else now
    goal_rows, parks, audit = cause_stores()
    try:
        cleared = _editsig.cleared_used(_legacy_panel.SNAP_DIR, project, task, cleared_on, now)
        kind, why = _parked.owner_hold_detail(goal_rows, parks, project, task, cleared, _legacy_panel.PROJECTS_ROOT, folder=_legacy_panel.SNAP_DIR, now=now)
    except Exception:                                              # noqa: BLE001 - a store that cannot be read puts no hold on the card
        kind, why = "", ""
    owner_hold = {"kind": kind, "reason": why[:300]} if kind else None
    if owner_hold:
        owner_hold.update(_parked.wait_fields(kind, goal_rows, project, task, now))     # a cap is the rig's wait, never an owner card
        try:                                                       # task lifecycle D1, shadow: who fixes it (the inbox counts it, nothing acts on it)
            fix = _parked.hold_fix(kind, why, project, task, _legacy_panel.PROJECTS_ROOT, _legacy_panel.SNAP_DIR)
            owner_hold["fix"] = {"actor": fix["actor"], "key": fix["key"]}
        except Exception:                                          # noqa: BLE001 - a shadow that cannot read puts nothing on the card
            pass
    rooms = _parked.task_rooms(goal_rows, project, task)
    # the cause is the record of the room the row speaks for (`room`, as the state model reads its holder's), the newest record only when the row
    # names no room with one: 2026-10-27, pie-js-untrack-example-bundles read 26a4895e's (newer, another branch) and said "changes returned, yours"
    # while its room 0e114731 had its fix round coming
    spoken = str((room or {}).get("room_id") or "")
    newest = next((r for r in rooms if spoken and str(r.get("_cid") or "") == spoken), None) or (rooms[-1] if rooms else {})
    ready = _parked.ready_unmerged(goal_rows, project, task) if kind == _parked.READY else None
    if ready:                                                      # the task waits on THAT branch: its room is judged (`states.task_room`), its gate is the cause
        owner_hold["cid"] = str(ready.get("_cid") or "")
        newest = ready
    judged = ((audit or {}).get("judged") or {}).get(task) or {}
    own = bool(newest) and str(judged.get("cid") or "")[:8] == str(newest.get("_cid") or "")[:8]
    ended = _places.epoch((room or {}).get("updated"))
    pending = False
    if newest and not own and str((room or {}).get("status") or "") == "finished" and _legacy_panel._rigcore_records is not None:
        pending = bool(_legacy_panel._rigcore_records.work_pending(newest, branch=str(newest.get("branch") or ""), ended_at=ended, grace=_cause.LOOK_GRACE_S, now=now))
    mark = ((audit or {}).get("told") or {}).get(task) or {}
    gate = _cause.gate_of(newest) if newest else ""
    standing = (newest.get("automerge_blocked") or {}).get("why") if gate == _cause.MERGE_REFUSED_OTHER else ""
    cause = {"gate": gate, "why": _text.trim_words(standing or newest.get("merge_why") or newest.get("check_line") or "", _cause.WHY_SHOWN),
             "kind": str(judged.get("kind") or "") if own else (str(mark.get("kind") or "") if str(mark.get("cid") or "")[:8] == str(newest.get("_cid") or "")[:8] else ""),
             "next": str(judged.get("next") or "") if own else "", "claim": str(mark.get("claim") or "") if own else "", "pending": pending}
    cause.update(cause_voided(project, task, newest, gate))
    conflicts = _cause.open_merge_conflicts(newest) if newest else []
    if conflicts:                                                  # the merge found a conflict nobody has in hand: the room's reconcile round, if the rig sends it
        cause["conflict"] = sorted({str(f) for _project, entry in conflicts for f in entry.get("files") or ()})[:20]
        cause["reconcile_due"] = reconcile_due(newest)
    if gate == _cause.REVIEW_CHANGES:                             # the one rule the sweep and the dispatcher use: will the rig send the round itself?
        try:
            # `projects` is left empty: the task-done probe is a shell call per row, and a row of the open-task list is not done on the base by definition
            startable = _admission.fix_round_startable({"cid": str(newest.get("_cid") or ""), "task": task, "projects": []},
                                                       fix_inputs_of(project) if recommended is None else recommended)[0]
        except Exception:                                          # noqa: BLE001 - unknown is not "the rig will do it"
            startable = False
        cause["fix_pending"] = _parked.auto_round_coming(newest, startable)
    return owner_hold, cause


def reconcile_due(row):
    """Whether the rig itself sends room `row` (a goal record) its round for the merge conflict on it (`review.redgate.round_due`, the sweep's own
    reading). Imported when asked: the panel loads without the review layer, and unknown is "no" - the owner's merge card, which starts the resolver."""
    try:
        import rigcore.review.redgate as redgate                  # noqa: PLC0415 - lazy: the panel must load without it
        return bool(redgate.round_due(row))
    except Exception:                                              # noqa: BLE001
        return False


def project_stop(project, now=None):
    """`{"code", "who", "why"}` when the rig starts no room in `project` by itself, else None - the third fact on a dashboard row, beside `owner_hold` and
    `cause`: `own_repo` (the rig's own repository, `holds.never_dispatched`: a person starts a room there), `project_paused` (the owner stopped the project
    until they resume it), `project_held` (stopped until a time) or `project_off` (nobody listed the project, or its level is off: what the dispatcher
    says too). `panel.states` turns it into "this is nobody's work for the rig", never "queued". The one answer is `common.projectmode.why_no_room`."""
    return _projectmode.why_no_room(project, _legacy_panel.SNAP_DIR, now=now)


def cause_voided(project, task, newest, gate):
    """`{"superseded", "stale_brief"}`: the two reasons a room's gate is not the task's gate any more, so no card is raised for it. `stale_brief`: the owner edited what
    the room was briefed with after the room started (`editsig.owner_edit_at`: the file changed, the task starts fresh). `superseded`: the head the review approved lives
    only under an `attempt/` tag - the owner reset the task from scratch and threw that work away."""
    out = {"superseded": False, "stale_brief": False}
    if not newest:
        return out
    try:
        edited = float((_editsig.read_sig_store(_legacy_panel.SNAP_DIR).get(_editsig.sig_key(project, task)) or {}).get("owner_edit_at") or 0)
        started = _places.epoch(newest.get("created")) or 0
        out["stale_brief"] = bool(edited and started and edited > started)
        approved = str(newest.get("review_ok_head") or "")
        if gate == "review_stale" and approved:
            out["superseded"] = bool(_endfacts.only_under_attempt_tag(os.path.join(_legacy_panel.PROJECTS_ROOT, project), approved))
    except Exception:                                              # noqa: BLE001 - a store or a repo that cannot be read voids nothing
        pass
    return out


BRIDGE_STATE = os.environ.get("BRIDGE_STATE") or _config.bridge_dir("data", "state.json")
__all__ = ['reconcile_due', 'BRIDGE_STATE', 'CANVAS_UI', 'FIX_INPUTS_TTL', 'MAIN_TIERS', 'ROOMS_NO', 'ROOMS_REFUSAL', 'ROOMS_STATUS', 'ROOMS_SWITCH', 'ROOMS_YES', 'ROOM_ALIVE', 'ROOM_FAIL_TTL', 'ROOM_PATHS', 'ROOM_PENDING_TTL', 'ROOM_WORK_TAGS', 'RoomsAbsent', '_FIX_INPUTS', 'cause_stores', 'cause_voided', 'fix_inputs_of', 'remember_fix_inputs', 'room_fail', 'room_lane', 'room_origin', 'room_pending', 'rooms_page', 'rooms_present', 'rooms_refusal', 'rooms_state', 'task_cause_fields', 'topic_links']
