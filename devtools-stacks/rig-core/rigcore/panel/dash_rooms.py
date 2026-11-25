"""`rigcore.panel.dash_rooms` - the dashboard's rooms table (`GET /api/dash/rooms`): one row per canvas conversation with its task,
status, lane, last step, cost, verdict and the actions the page may offer.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). Cached for a few seconds
through review-server's `cached` (reached through `_legacy_panel`); a dead upstream costs the block, not the page."""

from concurrent.futures import ThreadPoolExecutor
import time

import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.common.scrub as _scrub
import rigcore.panel.stores as _stores
import rigcore.panel.worktrees as _worktrees
from rigcore import _legacy_panel
import rigcore.panel.dash_tables as _dash_tables
import rigcore.panel.taskwrite as _taskwrite
import rigcore.panel.roomstops as _roomstops
import rigcore.panel.rooms as _rooms
import rigcore.panel.roomadmission as _roomadmission
import rigcore.panel.taskclose as _taskclose


LIVE_STATES = _places.LIVE_ON_PANEL
LIVE_TTL_S = 60
CANVAS_WAIT_S = 8     # how long the rooms table waits for the canvas's conversation list before it serves the last good rows (2026-11-25: a hung canvas held every page 60 s)
_ASKED_MAX = 1000
_LAST_GOOD = {"at": 0.0, "answer": None}    # the last whole rooms answer: what a canvas that stopped answering is replaced by, marked stale
_ASKED = {}      # cid -> (what the answer was read at, when, steps, did): the panel process's one memory of what each room did


def _room_counts(conv, mine):
    """`(steps, did)` of one room: the canvas's `/events/count` and, for a room with its own key, the gateway's `/user/daily/activity`
    (one request each; 2026-11-02: 1281 activity calls in 3 min, each a ~1 s spend query in the gateway's database). A room that is not
    live and whose `updated_at`, status and key are what they were when last read reuses that answer; a live room reuses it for
    `LIVE_TTL_S`. An answer that failed is not kept."""
    cid = str(conv["id"])
    token = mine.get("token") or ""
    seen = (str(conv.get("updated_at") or ""), str(conv.get("execution_status") or ""), token)
    now = time.time()
    hit = _ASKED.get(cid)
    if hit:
        live = seen[1] in LIVE_STATES
        if (live and now - hit[1] < LIVE_TTL_S and hit[0][2] == token) or (not live and hit[0] == seen):
            return hit[2], hit[3]
    steps, did, whole = 0, {}, True
    try:
        answer = _legacy_panel.canvas("/api/conversations/%s/events/count" % cid, timeout=30)
        steps = int(answer) if isinstance(answer, (int, float)) else int(answer.get("count") or 0)
    except Exception:                                             # noqa: BLE001
        whole = False
    # `/user/daily/activity` answers spend, tokens, successes and refusals together, where `/key/spend/report` and
    # `/global/spend/report` are both Enterprise-gated on this licence.
    if token and _legacy_panel.room_keys is not None:
        try:
            did = _legacy_panel.room_keys.activity(token)
        except Exception:                                         # noqa: BLE001 - a count is not worth failing the whole page for
            whole = False
    if whole:
        if len(_ASKED) >= _ASKED_MAX:                             # bounded: the canvas holds ~270, a deleted room's entry is the one to go
            _ASKED.pop(next(iter(_ASKED)), None)
        _ASKED[cid] = (seen, now, steps, did)
    return steps, did


def _canvas_silent(why):
    """The answer when the canvas did not answer within `CANVAS_WAIT_S`: the last good rows marked `stale` with their age in `age_s` and
    the reason in `error`; with no good rows yet, the error and no rows (at once, not after a minute)."""
    why = (why or "the canvas did not answer")[:120]
    good = _LAST_GOOD["answer"]
    if not good:
        return {"error": why, "rows": []}
    return dict(good, stale=True, age_s=int(max(0, time.time() - _LAST_GOOD["at"])), error=why)


def dash_rooms():
    """The conversations the server holds, with what they cost and how far they got."""
    def produce():
        try:
            items = _legacy_panel.canvas_rooms(timeout=CANVAS_WAIT_S)
        except Exception as error:                                # noqa: BLE001
            return _canvas_silent(str(error))

        links = _rooms.topic_links()

        # Which deployment answers a queue: from the snapshot, the served model with the most calls in the
        # last hour. `current_model_id` is null on this build, so the honest answer comes from what the
        # gateway actually did.
        served = {}
        try:
            for row in ((_dash_tables.dash_usage().get("hour") or {}).get("rows") or []):
                alias = str(row.get("alias") or "")
                if alias and row.get("calls", 0) > served.get(alias, (0, ""))[0]:
                    served[alias] = (row.get("calls", 0), str(row.get("served") or ""))
        except Exception:                                         # noqa: BLE001
            served = {}

        # rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung, item 6: what the
        # pay-as-you-go queue spent for each room and the rung that put the room on it, from the same
        # snapshot (`usage.json` `last_chance`). Keyed by the full conversation id the ladder's header
        # carries; a room the queue never served is simply absent.
        last_chance_by_room = {}
        try:
            for lc_row in ((_dash_tables.dash_usage().get("last_chance") or {}).get("week") or []):
                mine_lc = last_chance_by_room.setdefault(str(lc_row.get("room") or ""), {
                    "spend": 0.0, "calls": 0, "rung": "", "provider": ""})
                mine_lc["spend"] += float(lc_row.get("spend") or 0)
                mine_lc["calls"] += int(lc_row.get("calls") or 0)
                mine_lc["rung"] = mine_lc["rung"] or str(lc_row.get("rung") or "")
                mine_lc["provider"] = mine_lc["provider"] or str(lc_row.get("provider") or "")
        except Exception:                                         # noqa: BLE001
            last_chance_by_room = {}

        # What each room has spent, and how often the gateway refused it. One `/key/list` for the
        # spend of every room key; the refusals are counted per room inside the pool below, because
        # each is its own request and eight of them in series would be eight round trips on a page
        # that answers in milliseconds today.
        keys, keys_why = {}, ""  # a-room-speaks-with-its-own-voice-panel
        if _legacy_panel.room_keys is None:
            keys_why = _legacy_panel.ROOM_KEYS_WHY or "room_keys is not installed on this host"
        else:
            try:
                keys = _legacy_panel.room_keys.by_room()
            except Exception as error:                            # noqa: BLE001
                keys_why = str(error)[:200]

        # rig-panel-85: room-outcome-audit's own verdict on which rooms it is holding, so a held room
        # can render as held/retrying rather than as bare `error` below.
        held, gave_up = _legacy_panel.room_holds()
        bridge = _stores.bridge_state()                           # read once: the stall guard's tries of every room come from it (`stores.stall_of`)

        def one(conv):
            usage = (((conv.get("stats") or {}).get("usage_to_metrics") or {}).get("default") or {}) \
                .get("accumulated_token_usage") or {}
            # `/events/count` answers with a bare number, not an object - measured, after the first
            # version of this page showed every room at zero steps.
            # The queue is the alias the agent was pointed at: `litellm_proxy/reasoning` -> `reasoning`.
            asked = str((((conv.get("agent") or {}).get("llm") or {}).get("model")) or "")
            queue = asked.split("/", 1)[1] if asked.startswith("litellm_proxy/") else asked
            # How long it has been going: to now while it runs, to its last event once it has stopped.
            duration = None
            try:
                started = time.mktime(time.strptime(
                    str(conv.get("created_at") or "").replace("Z", "").split(".")[0], "%Y-%m-%dT%H:%M:%S"))
                ended = time.time()
                if conv.get("execution_status") not in ("running", "idle"):
                    stamp = str(conv.get("updated_at") or "").replace("Z", "").split(".")[0]
                    if stamp:
                        ended = time.mktime(time.strptime(stamp, "%Y-%m-%dT%H:%M:%S"))
                duration = max(0, int(ended - started))
            except Exception:                                     # noqa: BLE001
                duration = None
            # What the canvas and the gateway say a room did is asked once per change (`_room_counts`): a stopped room whose
            # `updated_at` has not moved costs no request on the next build, a live one at most one per `LIVE_TTL_S`.
            mine = keys.get(str(conv["id"]).replace("-", "")[:8]) or {}
            steps, did = _room_counts(conv, mine)
            # rig-panel-53: kind and the gate, from the same kind_of()/room_gate() the other two views use.
            # A reviewer's own tags carry `reviewof` (bridge.py's TAG_FIELDS mirrors the goal record's
            # `review_of` under that compacted name); a task room carries none - `kind_of()` itself is
            # unchanged, called here on a small adapter dict because this loop reads a live canvas
            # record's tags, not item_of()'s normalised row. `mergeok`/`mergewhy`/`reviewok` are written
            # straight into a room's own tags by bridge.py's `publish_merge_gate()`, so `room_gate()`
            # reads `tags` directly - no `record_outcome()` call, which is for `outcome`/`outcomenote`
            # only and would PATCH the room's own tags on every page load for no reason here.
            tags = conv.get("tags") or {}
            kind = _legacy_panel.kind_of({"review_of": tags.get("reviewof")})
            gate = _legacy_panel.room_gate(tags, conv["id"]) if kind == "task" else _taskwrite.GATE_EMPTY
            # rig-panel-90: provenance, lane and cause of death, in that order - the verdict below is
            # computed last because it reads the failure.  `room_fail()` is only called for a room the
            # canvas already says is broken, so a healthy list costs no extra request at all.
            parent = conv.get("parent_conversation_id") or ""
            origin, origin_why = _rooms.room_origin(tags, parent)
            lane, lane_why = _rooms.room_lane(tags, parent, conv.get("execution_status"),
                                       conv["id"] in held, conv["id"] in gave_up)
            # rig-bridge-2026-09-27: a hand-over's continuation carries no `parent_conversation_id` -
            # the canvas only accepts that field at creation, and bridge.py deliberately does not set
            # it (see `room_origin`/`room_lane` just above: a real API parent reads as `machinery`, and
            # a continuation of real task work is not that). `inheritof` is bridge.py's own tag for the
            # same fact (`TAG_FIELDS`'s mirror of the goal row's `inherit_of`), written by
            # `maybe_auto_handover` purely for display and grouping - `parent` itself, used above for
            # origin/lane, is untouched.
            shown_parent = parent or str(tags.get("inheritof") or "")
            step = (_roomadmission.room_last_step(conv["id"], conv.get("created_at") or "")
                    if conv.get("execution_status") in _places.SILENT_STATES + ("error",) else None)
            fail = _rooms.room_fail(conv["id"]) if conv.get("execution_status") in ("error", "stuck") else {}
            # rig-panel-confirm: only asked for a room the canvas already says is waiting, the same
            # discipline `fail` above already keeps for `room_fail()`.
            pending = (_rooms.room_pending(conv["id"])
                      if conv.get("execution_status") == "waiting_for_confirmation" else {})
            return {
                "cid": conv["id"],
                "kind": kind,
                "review_of": tags.get("reviewof") or "",
                "room_id": gate["room_id"],
                "merge_ok": gate["merge_ok"],
                "merge_why": gate["merge_why"],
                "merge_code": gate.get("merge_code") or "",
                "merge_missing": gate.get("merge_missing") or "",
                "reviewed": gate["reviewed"],
                "status": conv.get("execution_status") or "?",
                "task": (conv.get("tags") or {}).get("task") or (conv.get("title") or "")[:60],
                "project": (conv.get("tags") or {}).get("project") or "",
                "projects": (conv.get("tags") or {}).get("projects") or "",
                # Which directory this room is editing, and whether it is its own. A room in the shared
                # mirror and a room in a worktree are different risks, and the page could not tell them
                # apart: measured, four rooms in the shared mirror, two of them the same directory.
                "workdir": str(((conv.get("workspace") or {}).get("working_dir")) or ""),
                "branch": str((conv.get("tags") or {}).get("branch") or ""),
                "worktree": _worktrees.own_checkout(
                    str(((conv.get("workspace") or {}).get("working_dir")) or ""),
                    (conv.get("tags") or {}).get("project") or ""),
                "queue": queue,
                "model": conv.get("current_model_id") or served.get(queue, (0, ""))[1],
                "created": conv.get("created_at") or "",
                "duration_s": duration,
                "updated": conv.get("updated_at") or conv.get("created_at") or "",
                # The room's last agent step (epoch), the one clock `places.stale` and `stale.error_hold_left_h` judge a room that is
                # not working by: `updated` is bumped by the rig's own tag writes. Read only for such a room (one events call, 60 s).
                "last_step": step,
                # Why a paused room is paused, from the goal record (`places.pause_why`); "" on a paused room is a pause nobody can account for,
                # which the hourly sweep resumes once (`rigcore.unexplained`). Read for a paused room only.
                "pause_why": (_places.pause_why(_stores.goal(conv["id"]), step, tags)
                              if conv.get("execution_status") == "paused" else ""),
                # A silent room past the hold (`places.released`, the rule the dispatcher and the state model read): it holds no place, and the
                # task's card says the next room continues its branch (`states.task_state`, reason `released`).
                "released": (_places.released(conv.get("execution_status"), _stores.goal(conv["id"]), step)
                             if conv.get("execution_status") in _places.SILENT_STATES else False),
                # Tokens come from the gateway for a keyed room and from the canvas for one
                # without a key, and the reason is a regression this change caused and then repaired.
                # Installing a room's key means calling `switch_llm`, and a switched conversation
                # loses its canvas-side counters - measured on the first keyed room:
                # `usage_to_metrics` held `condenser` and no `default` at all, where an unswitched
                # room of the same age held `default prompt=5487387 completion=34109
                # cache_read=4615611`. The gateway counted the same traffic anyway and counts it per
                # key, so a keyed room reads from there. That is the better source in any case: what
                # the gateway billed, not what the agent server believes it asked for.
                "prompt_tokens": did.get("prompt_tokens", usage.get("prompt_tokens") or 0),
                "completion_tokens": did.get("completion_tokens",
                                             usage.get("completion_tokens") or 0),
                "cache_read": did.get("cache_read", usage.get("cache_read_tokens") or 0),
                "tokens_from": "gateway" if did else "canvas",
                "events": steps,
                "canvas_url": _rooms.CANVAS_UI % conv["id"],
                # What this room cost and what the gateway refused it, from the gateway. `keyed` is
                # the room's own tag, written at dispatch: it says whether the room could be traced
                # at all, so the page can tell "cost nothing" from "cost is unknown". Those are not
                # the same fact and a dashboard that shows both as `-` is the reason this task existed.
                "keyed": str((conv.get("tags") or {}).get("keyed") or ""),
                "key_alias": mine.get("alias") or "",
                "spend": did.get("spend", mine.get("spend")),
                # The pay-as-you-go queue's part of that spend, and why the room was on it (item 6).
                "last_chance_usd": round((last_chance_by_room.get(str(conv["id"])) or {}).get("spend", 0.0), 4)
                                   if str(conv["id"]) in last_chance_by_room else None,
                "last_chance_calls": (last_chance_by_room.get(str(conv["id"])) or {}).get("calls", 0),
                "last_chance_rung": (last_chance_by_room.get(str(conv["id"])) or {}).get("rung", ""),
                "last_chance_provider": (last_chance_by_room.get(str(conv["id"])) or {}).get("provider", ""),
                "budget": mine.get("max_budget"),
                "rpm": mine.get("rpm_limit"),
                "calls": did.get("requests", 0),
                "ok": did.get("ok") if did else None,
                "served_models": did.get("served") if did else None,      # {model: successful calls}: which models answered this room (its key's per-model breakdown)
                "refusals": did.get("refusals", 0),
                "topic_url": links.get(conv["id"], ""),
                # rig-panel-85: room-outcome-audit's own verdict, cross-referenced by cid - a held
                # room is being actively retried (not abandoned), a given-up one hit
                # HOLD_LIMIT/HOLD_MAX_AGE and needs a person. Both read false/0/"" for the ordinary
                # case of a room nothing is holding.
                "held": conv["id"] in held,
                "held_attempts": (held.get(conv["id"]) or {}).get("attempts", 0),
                "held_since": _legacy_panel._epoch_iso((held.get(conv["id"]) or {}).get("since")),
                "held_lane": (held.get(conv["id"]) or {}).get("lane", ""),
                "held_limit": _legacy_panel.HOLD_LIMIT_DISPLAY,
                "held_max_age_h": _legacy_panel.HOLD_MAX_AGE_H_DISPLAY,
                "held_gave_up": conv["id"] in gave_up,
                **_stores.stall_of(conv["id"], bridge),
                "paid_consent_open": _stores.paid_consent_open(conv["id"]),
                # rig-panel-90. Four answers the owner could not get off this list before:
                #   `origin`/`lane` - is this real work, or machinery, or debris nobody will return to;
                #   `fail_*`        - what killed it, in the canvas's own words, without opening it;
                #   `verdict`       - what became of it, in one word, with the sentence behind it.
                # `status` above is untouched and stays the authority: `verdict` is a reading of it.
                "parent": shown_parent,
                "origin": origin,
                "origin_why": origin_why,
                "lane": lane,
                "lane_why": lane_why,
                "outcome": tags.get("outcome") or "",
                "outcome_note": tags.get("outcomenote") or "",
                "base_note": tags.get("basenote") or "",
                # the merge step's own flag, or git's answer (`merge.seen.note_git_merge`: a merge made outside the merge step)
                "merged": "True" if _mergetruth.tags_merged(tags) else "",      # never a tag's own word ("false" is truthy on the page)
                "merged_via": tags.get("mergedvia") or "",
                "fail_code": fail.get("code") or "",
                "fail_detail": fail.get("detail") or "",
                # `common.scrub.fail_kind` of what the room said, not the canvas's own `kind` (`transient`, `internal`): the codes the
                # transient-error priority (`stale.TRANSIENT_KINDS`) names; "" for a room that ended on no error.
                "fail_kind": _scrub.fail_kind("%s %s" % (fail.get("code"), fail.get("detail"))) if fail.get("code") else "",
                "fail_retryable": fail.get("retryable"),
                # The rig itself stopped this room (handed over, parked, stall guard, calls ceiling): never resumed for an outage.
                "rig_stopped": bool(fail) and _places.rig_stopped(_stores.goal(conv["id"])),
                # Why the cause is missing, when it is: "" means the room ended on no error, and a
                # sentence means the canvas could not be asked. Never the same field as `fail_code`.
                "fail_unread": fail.get("unread") or "",
                "fail_action": fail.get("action") or "",
                # rig-panel-confirm: the same fields `room_verdict()` reads to build the `confirm`
                # verdict's own sentence, and what the row itself shows while it waits.
                "pending_action": pending.get("what") or "",
                "pending_risk": pending.get("risk") or "",
                "pending_unread": pending.get("unread") or "",
                # rig-panel-2026-09-27-each-task-says-who-acts-next: the review-to-fix loop's own
                # bookkeeping, mirrored into tags the same way `reviewok`/`reviewrounds` already are
                # (bridge.py's `TAG_FIELDS`/`tags_mirror`) - `taskStatus()` (panel.js) reads these to
                # tell a room the loop already sent findings back to from one still waiting on a
                # person to press "fix" by hand.
                "auto_fix_rounds": int(tags.get("autofixrounds") or 0)
                                   if str(tags.get("autofixrounds") or "").isdigit() else 0,
                "review_rounds": int(tags.get("reviewrounds") or 0)
                                 if str(tags.get("reviewrounds") or "").isdigit() else 0,
                "review_cid": tags.get("reviewcid") or "",
                "review_verdict": tags.get("reviewverdict") or "",
            }

        with ThreadPoolExecutor(max_workers=min(8, max(1, len(items)))) as pool:
            rows = list(pool.map(one, items))
        # rig-panel-90: the verdict is computed off the finished row, so it can read every field the
        # row carries (the gate, the hold, the failure) rather than a subset of them.
        for row in rows:
            row["verdict"], row["verdict_why"] = _taskclose.room_verdict(row)
        if _legacy_panel._rigcore_working is not None:                          # a room works on the row's task: the page turns its changing buttons off
            busy = _legacy_panel._rigcore_working.working_tasks(rows)
            for row in rows:
                row["working"] = (row["project"], row["task"]) in busy
        rows.sort(key=lambda row: row["updated"], reverse=True)
        # Stable, and second: newest-first inside each band, broken bands first.  A room that failed
        # must become *more* visible when the list is tidied, never less.
        rows.sort(key=lambda row: _roomstops.VERDICT_ORDER.get(row["verdict"], 10))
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
        answer = {"error": "", "rows": rows, "keys_error": keys_why,
                  "lanes": lanes, "verdicts": verdicts, "census": census}
        _LAST_GOOD["at"], _LAST_GOOD["answer"] = time.time(), answer
        return answer
    return _legacy_panel.cached("dash_rooms", 30, produce)


__all__ = ['dash_rooms']
