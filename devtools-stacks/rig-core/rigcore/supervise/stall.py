"""`rigcore.supervise.stall` - the watch over a running room: stall and loop detection, the revive and
recovery paths (`stall_watch`, `stuck_recover`, `commit_progress_recover`, `recover_conversation`), the
reviewer and host watches, and the finished-room report. Design section 3.1, step 15."""
import json
import re
import time

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.actionbudget as _actions
import rigcore.common.budgets as _budgets
import rigcore.common.backoff as _backoff
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.scrub as _scrub
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import dispatch as _dispatch
from rigcore import gateway as _gateway
from rigcore import git as _git
from rigcore import handover as _handover
from rigcore import lanes as _lanes
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.gate.tree as _tree
import rigcore.review.brief as _revbrief
import rigcore.review.watch as _revwatch
from rigcore import room as _room
from rigcore import serverkit as _serverkit
import rigcore.supervise.nudges as _nudges


def loop_evidence(cid, need=3, limit=24):
    """What the agent is repeating, how often, and what it got back each time.

    Returns None when there is no repetition. The observation matters as much as the action: an empty
    result and an identical result are different failures and need different advice.
    """
    try:
        evs = _canvas.fetch_events(cid, kinds=["ActionEvent", "ObservationEvent"], limit=limit)
    except Exception as e:
        _common.log("loop evidence:", str(e)[:120])
        return None
    acts, outputs = [], {}
    for e in evs:
        if e.get("kind") == "ObservationEvent":
            outputs[e.get("action_id")] = _room.observation_text(e)
        elif e.get("kind") == "ActionEvent" and not (e.get("tool_name") or "").startswith("finish"):
            acts.append(e)
    if len(acts) < need:
        return None
    def sig(ev):
        a = ev.get("action") or {}
        return "%s|%s|%s" % (ev.get("tool_name"), a.get("command"), a.get("path"))

    def target(ev):
        """What an action is aimed at, ignoring how: the file, or the last path in the command."""
        a = ev.get("action") or {}
        if a.get("path"):
            return str(a["path"])
        found = re.findall(r"[\w./@-]*/[\w./@-]+", str(a.get("command") or ""))
        return found[-1] if found else ""

    last = acts[-1]
    recent = acts[-need:]
    out = ""
    for e in reversed(recent):
        out = outputs.get(e.get("id")) or out
    base = {"what": _canvas.tool_summary(last) or "ту саму дію", "output": (out or "").strip(),
            "tool": last.get("tool_name") or ""}

    def classify(text, count, shape):
        klass = "empty" if not (text or "").strip() else (_room._looks_failed(text) or "same_output")
        return dict(base, count=count, klass=klass, shape=shape)

    # 1. the same action over and over
    same = [e for e in recent if sig(e) == sig(last)]
    if len(same) >= need:
        return classify(out, len(same), "identical")

    # 2. two actions taking turns — what the SDK's own detector watches for
    sigs = [sig(e) for e in acts[-4:]]
    if len(sigs) == 4 and sigs[0] == sigs[2] and sigs[1] == sigs[3] and sigs[0] != sigs[1]:
        return classify(out, 2, "alternating")

    # 3. the same target, the command mutated each time
    targets = [target(e) for e in acts[-4:]]
    if len(targets) == 4 and targets[0] and len(set(targets)) == 1 and len(set(sigs)) > 2:
        return dict(classify(out, 4, "variations"), what=_canvas.tool_summary(last) or targets[0])

    # 4. different commands, all failing
    fails = [t for t in (outputs.get(e.get("id")) for e in acts[-5:]) if _room._looks_failed(t or "")]
    if len(fails) >= 3:
        return dict(base, count=len(fails), klass="tool_error", shape="errors",
                    output=(fails[-1] or "").strip())
    return None


def loop_advice(ev, role=None):
    """One nudge, written for the kind of loop that actually happened. A reviewer (`role=nudges.ROLE_REVIEWER`) is closed with its own tail: it has no outcome tool, only the verdict."""
    if isinstance(ev, str):                     # old call style: no evidence, generic wording
        ev = {"what": ev, "count": 3, "output": "", "klass": "unknown", "tool": "", "shape": "identical"}
    what, out, klass = ev["what"], ev["output"], ev["klass"]
    shape = ev.get("shape") or "identical"
    head = {
        "identical": _i18n.tr("loop_head_identical", ev.get("count") or 3, what),
        "alternating": _i18n.tr("loop_head_alternating", what),
        "variations": _i18n.tr("loop_head_variations", ev.get("count") or 4, what),
        "errors": _i18n.tr("loop_head_errors", ev.get("count") or 3, what),
    }.get(shape, _i18n.tr("loop_head_default", what))

    if klass == "empty":
        body = _i18n.tr("loop_body_empty")
    elif klass == "no_command":
        body = _i18n.tr("loop_body_no_command")
    elif klass == "bad_args":
        body = _i18n.tr("loop_body_bad_args")
    elif klass == "no_replacement":
        body = _i18n.tr("loop_body_no_replacement")
    elif klass == "bad_path":
        body = _i18n.tr("loop_body_bad_path", _config.CANVAS_PROJECT_ROOT)
    elif klass == "denied":
        body = _i18n.tr("loop_body_denied")
    elif klass == "missing":
        body = _i18n.tr("loop_body_missing")
    elif klass == "tool_error":
        body = _i18n.tr("loop_body_tool_error", out[:500])
    elif klass == "same_output":
        body = _i18n.tr("loop_body_same_output", out[:600])
    else:
        body = _i18n.tr("loop_body_default")
        if out:
            body += _i18n.tr("loop_body_last_output", out[:400])

    extra = {
        "alternating": _i18n.tr("loop_extra_alternating"),
        "variations": _i18n.tr("loop_extra_variations"),
        "errors": _i18n.tr("loop_extra_errors"),
    }.get(shape, "")
    tail = _i18n.tr("loop_tail_reviewer", _revbrief.REVIEW_TOOL_NAME) if role == _nudges.ROLE_REVIEWER else _i18n.tr("loop_tail")
    return head + ".\n" + body + extra + tail


def stuck_recover(key, chat_id, thread, cid, loop, idle):
    """Two automatic attempts, then the user. Returns text to append to their notice."""
    kept = _nudges.stuck_nudges(key)
    evidence = loop_evidence(cid) or {"what": loop or "ту саму дію", "count": 3,
                                      "output": "", "klass": "same_output", "tool": ""}
    what = evidence["what"]

    if not kept:
        # Through the one door: another hint this cycle means this one waits for the next stuck notice.
        if not _room.inject(key, cid, loop_advice(evidence)):
            return _common.NL + "Підказку відкладено: цього циклу кімнаті вже щось сказано."
        _nudges.record_nudge(key, kept)
        return _common.NL + "Спроба 1: сказав змінити підхід, модель та сама."

    if len(kept) == 1:
        # the advice was already given and did not take: treat it as the model, not the wording
        pinned = _records.binding_tier(key)
        moved, switched = "", False
        if pinned:
            moved = "рівень закріплений (%s), лишаю його" % pinned
        else:
            before = _room.conversation_model(cid)
            target = _lanes.next_rung(before)
            held = _lanes.paid_switch_hold(cid, target) if target else ""
            if held:                                              # the next rung may be a paid lane: the run's budget decides first; the room stays where it is
                moved = _i18n.t("lanes.escalation_held", lane=target, held=held)
                _common.log("stuck escalate:", "%s: %s" % (str(cid)[:8], moved))
            elif target:
                try:
                    r = _dispatch.switch_profile(cid, target)
                    moved = "перемкнув на **%s**" % str((r or {}).get("model") or target).split("/")[-1]
                    switched = True
                    if before:
                        with _state.LOCK:
                            _state.STATE.setdefault("escalations", {})[key] = before
                            _state.save_state(_state.STATE)
                except Exception as e:
                    _common.log("stuck escalate:", str(e)[:140])
                    moved = "перемкнути не вдалось (%s)" % str(e)[:80]
        # "the model was switched" only when it was: a move the budget held, a pinned lane or a failed switch leaves the room on the same model
        if not _room.inject(key, cid, loop_advice(evidence) + (_i18n.tr("loop_model_switched") if switched else "")):
            return _common.NL + "Спроба 2: %s; підказку відкладено - цього циклу кімнаті вже щось сказано." % moved
        _nudges.record_nudge(key, kept)
        return _common.NL + "Спроба 2: %s і попросив продовжити." % moved

    stopped = ""
    try:
        _canvas.agent_control(cid, "stop")
        _records.note_pause(cid, "stuck guard", "two automatic attempts did not unstick it; it waits for a person")
        stopped = "Зупинив агента."
    except Exception as e:
        _common.log("stuck stop:", str(e)[:140])
        stopped = "Зупинити не вдалось: %s" % str(e)[:100]
    _nudges.record_nudge(key, kept)
    return (_common.NL + "%s Дві автоматичні спроби не допомогли (%d-й цикл за %d хв) — далі лише твоя команда.%s"
            "Напиши «далі» щоб продовжити як є, або інший шлях / пропустити цей крок / зупинити задачу."
            % (stopped, len(kept) + 1, int(_config.STUCK_WINDOW // 60), _common.NL))


def _commit_guard_state(cid):
    return dict((_state.STATE.get("commit_guard") or {}).get(cid) or {"calls": 0, "rung": 0})


def _save_commit_guard(cid, state):
    with _state.LOCK:
        _state.STATE.setdefault("commit_guard", {})[cid] = state
        _state.save_state(_state.STATE)


def _clear_commit_guard(cid):
    with _state.LOCK:
        if (_state.STATE.get("commit_guard") or {}).pop(cid, None) is not None:
            _state.save_state(_state.STATE)


def commit_progress_recover(key, cid, chat_id, thread, fresh, projects):
    """Notice a `running` room that has made a call count worth caring about and has changed nothing
    (no commit on its branch and no changed file in its tree), and act on it - a nudge, then a
    condense-and-nudge, then a stop-and-surface. Returns True if it acted this cycle (so callers can
    skip other work that would otherwise double up).

    The one invariant that must hold: a room that *is* changing files is never nudged by this. The check is
    `room_progress` ("a commit, or a changed file"), not "is progress slower than expected" - the latter is a
    judgement call this function deliberately does not make, per the plan's own "what not to do". The
    nudges never ask for a commit: the room cannot make one.
    """
    st = _commit_guard_state(cid)
    st["calls"] = st.get("calls", 0) + sum(
        1 for e in (fresh or []) if e.get("kind") == "ActionEvent"
        and not (e.get("tool_name") or "").startswith("finish"))
    calls = st["calls"]

    # 2026-11-20 (owner): a task room's first two rungs are read from the merged rooms (`handover.no_change_rungs`: the calls they took before their first changed
    # file, between the owner's floor and ceiling); a room with no task keeps the fixed ones - the rooms the rungs are read from are task rooms
    # (owner, 2026-11-20) read from the merged rooms of the room's own class (`handover.room_class`: whole task, first-level stage, deeper stage); under the
    # smallest first rung of any class nothing is asked, and no goal record is read
    if calls < min(_handover.no_change_first_rung_min(), _config.NO_COMMIT_RUNG1):
        _save_commit_guard(cid, st)
        return False
    goal = _records.recall_goal(cid) or {}
    cls = None
    if _actions.works_a_task(goal):
        cls = _handover.room_class(cid, goal)
        rung1, rung2 = _handover.no_change_rungs(cls)
    else:
        rung1, rung2 = _config.NO_COMMIT_RUNG1, _config.NO_COMMIT_RUNG2
    if calls < rung1:
        _save_commit_guard(cid, st)
        return False

    target = 3 if calls >= _config.NO_COMMIT_RUNG3 else (2 if calls >= rung2 else 1)
    if target <= st.get("rung", 0):
        _save_commit_guard(cid, st)
        return False                              # already acted at this rung - the next one waits for more calls

    # rig-bridge-2026-10-03: progress is a commit OR a changed file in the room's own tree. The room cannot
    # commit (deny-git-writes), so "no commit" alone stopped rooms that were working (10 at rung 3).
    progress = _git.room_progress(cid, projects)
    if progress is True:
        _clear_commit_guard(cid)                  # it has changed something - the count starts over
        return False
    if progress is None:
        _save_commit_guard(cid, st)                # unread this cycle - report-don't-guess, try again next time
        return False

    cost = _canvas.conversation_cost(cid) or []
    tokens = sum(int(r.get("prompt") or 0) for r in cost)
    elapsed = _canvas.turn_seconds(key) or 0

    # rig-prompts-2026-10-04-injected-hints-contradict-the-brief: the nudges go through `inject`, the one door, so
    # they never land in the same cycle as another hint; a rung that could not speak waits for the next cycle.
    if target == 1 and _room.spoke_recently(key, cid):
        _save_commit_guard(cid, st)
        return False
    if target == 2:
        # rig-ops-2026-11-19: 564483f5 made 101 calls without changing a file; this rung condensed (the condense timed out) and asked again, and the
        # room went on. A hundred calls with nothing changed now end the room the way the action budget does (`handover.end_over_no_change`: stopped,
        # committed, its task cut into stages); a room with no task has no ladder to end through and is stopped and surfaced like rung 3.
        # 2026-11-20 (owner): the first time it is moved one rung up its ladder instead (`SWITCHED`): the guard then counts again from the fresh budget short
        # of this rung, so the same rung asks again - and ends the room - when the new model has changed no file either
        if _actions.works_a_task(goal):
            ended = _handover.end_over_no_change(cid, goal, calls)
            if ended == _handover.SWITCHED:
                st["calls"], st["rung"] = max(0, rung2 - _handover.switch_fresh_calls(cls)), 1
                _save_commit_guard(cid, st)
                return True
            if not ended:
                _save_commit_guard(cid, st)                       # not stopped yet (asked again next cycle), or reporting a green run: rung 3 stands behind it
                return False
            _notify.say2(chat_id, thread, _i18n.tr("commit_guard_end_op", calls))
            st["rung"] = target
            _save_commit_guard(cid, st)
            return True
        target = 3
    if target == 1:
        _room.inject(key, cid, _i18n.tr("commit_guard_rung1", calls))
        _notify.say2(chat_id, thread, _i18n.tr("commit_guard_rung1_op", calls))
    else:
        try:
            _canvas.agent_control(cid, "stop")
            _records.note_pause(cid, "commit guard", "too many calls without a commit")
            stopped = _i18n.tr("commit_guard_stopped")
        except Exception as e:                                    # noqa: BLE001
            _common.log("commit guard stop:", str(e)[:140])
            stopped = _i18n.tr("commit_guard_stop_failed", str(e)[:100])
        _notify.say2(chat_id, thread, _i18n.tr("commit_guard_stop_op", stopped, calls, int(elapsed // 60), tokens))

    st["rung"] = target
    _save_commit_guard(cid, st)
    return True


# Events that mean the room did something, as opposed to events our own revive writes (PauseEvent,
# InterruptEvent) or bookkeeping the server writes about itself (ConversationStateUpdateEvent).
STALL_PROGRESS_KINDS = ("MessageEvent", "ActionEvent", "ObservationEvent", "AgentErrorEvent",
                        "CondensationSummaryEvent", "UserRejectObservation")
STALL_ERROR_KINDS = ("ConversationErrorEvent", "ServerErrorEvent")


def _stall_state(cid):
    return dict((_state.STATE.get("stall_guard") or {}).get(str(cid)) or {})


def _save_stall_state(cid, row):
    with _state.LOCK:
        _state.STATE.setdefault("stall_guard", {})[str(cid)] = row
        _state.save_state(_state.STATE)


def _clear_stall_state(cid):
    with _state.LOCK:
        if (_state.STATE.get("stall_guard") or {}).pop(str(cid), None) is not None:
            _state.save_state(_state.STATE)


def _mark_stall_gave_up(cid, when):
    """Set (epoch) or clear (None) `stall_gave_up` on the room's goal record. A room with no record gets none made."""
    row = _records.recall_goal(cid)
    if not row:
        return
    if when is None:
        row.pop("stall_gave_up", None)
    else:
        row["stall_gave_up"] = when
    _records.save_goal(cid, row)


def room_silence(cid):
    """(seconds since the newest event, seconds since the newest *progress* event, the newest event, a tool call in flight).

    `None` for the first element means "cannot tell", and a guard must not act on "cannot tell" - the
    same rule `claim_stale()` keeps for a conversation whose state could not be read. A failed read,
    a room with no events at all and a timestamp that will not parse are all unknown here.
    """
    try:
        evs = _canvas.fetch_events(cid, limit=40) or []
    except Exception as e:                                        # noqa: BLE001
        _common.log("stall:", "%s: подій не прочитав, не чіпаю - %s" % (str(cid)[:8], str(e)[:90]))
        return None, None, None, False
    if not evs:
        return None, None, None, False
    newest = evs[-1]
    age_any = _nudges.event_age(newest.get("timestamp"))
    if age_any is None:
        return None, None, None, False
    done = [e for e in evs if e.get("kind") in STALL_PROGRESS_KINDS]
    age_progress = _nudges.event_age(done[-1].get("timestamp")) if done else None
    # A tool call in flight: the newest progress event is an ActionEvent, its ObservationEvent not written yet. That
    # room is busy (an e2e run, a build), not silent - measured 2026-10-11, room 4301e134 `running` with a
    # TerminalAction 32 min old and no observation. It gets the longer STALL_TOOL_SECONDS rung, not the 45 min one.
    tool_busy = bool(done and done[-1].get("kind") == "ActionEvent")
    return age_any, age_progress, newest, tool_busy


def stall_say(cid, text):
    """Into the room's own topic when it has one, else where `conv_target` puts a room with none (the rig topic, named by its id).

    This is the `rig-notify` of a process that already owns the chat: `rig-notify` hands its text to
    this very bot (see `rig_check_now`'s note about `rig-run`), and this container has no
    /usr/local/bin mount to call the script with. Same reader, one hop fewer, and a room with a topic
    gets told where its own work is being read.
    """
    for key, _bind in _records.bindings_matching(cid):
        chat, thread = _text.split_bkey(key)
        try:
            _notify.say2(chat, thread, text)
            return
        except Exception as e:                                    # noqa: BLE001
            _common.log("stall:", "у топік не сказав: %s" % str(e)[:90])
    chat, thread = _notify.conv_target(cid)                   # its task's topic, else the rig topic - named by its id there
    if chat:
        _notify.say2(chat, thread, text if thread and not _notify.is_rig_place(chat, thread) else "[%s] %s" % (str(cid)[:8], text))


def revive_room(cid):
    """`interrupt`, confirm the room really left `running`, then `run`. Returns (ok, what happened).

    The order is measured, not assumed (see the block comment above): `run` refuses with 409 while the
    run task is alive, and `pause` does not end it - only `interrupt` does. The status is re-read
    uncached, because `conversation_status` memoises for a poll interval and this decision is made
    inside one.
    """
    may, why = _tree.room_may_run(cid)                  # a merged room or a gone tree is not revived: it would only run in the wrong directory
    if not may:
        return False, why
    try:
        _canvas.agent_control(cid, "interrupt")
    except Exception as e:                                        # noqa: BLE001
        return False, "interrupt failed: %s" % str(e)[:110]
    left, deadline = "running", time.time() + _config.STALL_SETTLE_SECONDS
    while time.time() < deadline:
        time.sleep(2)
        left = _canvas._conversation_status_uncached(cid)
        if left != "running":
            break
    if left == "running":
        return False, "interrupt did not move it out of `running`"
    if left in ("finished", "error", "stuck"):
        # It was not wedged after all, or the interrupt let the failure surface: either way it is out
        # of `running`, which is all this guard is owed. Leave the rest to the ladders that own those
        # states - `recover_conversation`, `report_finished`, `maybe_redrive_goal`.
        return True, "it settled into `%s` on its own" % left
    try:
        _canvas.canvas_run(cid)
    except Exception as e:                                        # noqa: BLE001
        _common.log("stall:", "%s: run не пішов (%s), пробую resume" % (str(cid)[:8], str(e)[:90]))
        try:
            _room.resume_or_push(cid, restore=True)                     # it was running a moment ago: its own lane back
        except Exception as second:                               # noqa: BLE001
            return False, ("interrupt reached `%s`, neither run nor resume took: %s"
                           % (left, str(second)[:90]))
    time.sleep(3)
    return True, "interrupt -> `%s` -> run -> `%s`" % (left, _canvas._conversation_status_uncached(cid))


def stall_watch():
    """Notice a room that still claims `running` while producing nothing, and get it back.

    Walks every room the canvas lists, not only the ones a topic is bound to: the room this was
    written for was dispatched by the panel and had no binding at all, so a per-binding check would
    have missed exactly the case that cost the hour.
    """
    try:
        rooms = _canvas.all_conversations(30) or []
    except Exception as e:                                        # noqa: BLE001
        _common.log("stall:", "список кімнат не прочитав, пропускаю прохід: %s" % str(e)[:100])
        return
    seen = set()
    for room in rooms:
        cid = str(room.get("id") or "")
        if not cid:
            continue
        seen.add(cid)
        row = _stall_state(cid)
        if room.get("execution_status") != "running":
            # Out of `running` by whatever means: there is nothing here left to watch, and a room
            # that comes back later starts its ladder from zero rather than from an old tally.
            if row:
                _clear_stall_state(cid)
            continue
        if row.get("gave_up"):
            continue                       # said once, for a person; not repeated every sweep
        age_any, age_progress, newest, tool_busy = room_silence(cid)
        if age_any is None:
            continue                       # unknown is not stalled
        # A room the guard once gave up on that is working again (a progress event after the stop) is no longer
        # abandoned: its place counts again (places.abandoned reads this flag).
        gave = (_records.recall_goal(cid) or {}).get("stall_gave_up")
        if gave and age_progress is not None and age_progress < time.time() - float(gave):
            _mark_stall_gave_up(cid, None)

        waited = float(row.get("revived_at") or 0)
        if waited:
            since_revive = time.time() - waited
            if age_progress is not None and age_progress < since_revive:
                _clear_stall_state(cid)    # it has done something since we touched it: it took
                continue
            if since_revive < _config.STALL_PROOF_SECONDS:
                continue                   # too early to call that attempt a failure
            reason = str(row.get("reason") or "silent")
        else:
            if newest.get("kind") in STALL_ERROR_KINDS and age_any > _config.STALL_ERROR_SECONDS:
                reason = "after-error"
            elif tool_busy and age_any <= _config.STALL_TOOL_SECONDS:
                continue                   # busy in a tool call, not silent
            elif age_any > _config.STALL_SILENT_SECONDS:
                reason = "tool" if tool_busy else "silent"
            else:
                continue

        tries = int(row.get("tries") or 0)
        title = _text.clean_title(room) or "без назви"
        # What to put in the notice: the age of the newest event the *room* produced, not of the
        # newest event of any kind. By the second rung the newest of any kind is the InterruptEvent
        # this guard wrote itself, which would report a wedged room as silent for zero minutes.
        quiet = int((age_progress if age_progress is not None else age_any) // 60)
        if tries < _config.STALL_REVIVE_TRIES:
            ok, note = revive_room(cid)
            row.update({"tries": tries + 1, "reason": reason, "revived_at": time.time(),
                        "since": row.get("since") or time.time()})
            _save_stall_state(cid, row)
            _common.log("stall:", "%s %s, спроба %d/%d: %s"
                % (cid[:8], reason, tries + 1, _config.STALL_REVIVE_TRIES, note))
            stall_say(cid, _i18n.tr("stall_revived", cid[:8], title, quiet, reason,
                              tries + 1, _config.STALL_REVIVE_TRIES, note))
            continue

        # Out of attempts. Stop the room - interrupt plus goal/stop, so its own loop cannot put it
        # back into `running` - and only then let go of what it was holding.
        failed = ""
        try:
            _canvas.agent_control(cid, "stop")
            _records.note_pause(cid, "stall guard", "gave up after the revive attempts")
        except Exception as e:                                    # noqa: BLE001
            failed = _i18n.tr("stall_stop_failed", str(e)[:100])
        time.sleep(3)
        final = _canvas._conversation_status_uncached(cid)
        # Only once it is demonstrably out of `running`: releasing a project while its room might
        # still be editing the tree is how two rooms end up on one branch.
        released = _git.release_claims(cid) if final != "running" else []
        freed = _i18n.tr("stall_freed", ", ".join(released)) if released else ""
        row.update({"gave_up": True, "reason": reason, "stopped_at": time.time()})
        # The room stays `paused` after this, and a paused room holds its project's place for PAUSED_HOLD_H (6 h):
        # 60c7b25c and 066654c0 (2026-10-11) kept libs/@foundation and pie-js full while fix rounds were skipped "місця
        # немає" every hour. The flag lets admission, review-server and rig-autodispatch call it stale at once, so the
        # waiting round or a fresh attempt of its task (which continues the branch) can run.
        if final != "running":
            _git.commit_before_mark(cid, why="the stall guard gave up")       # its work is on the branch before anything reads it as given up
            _mark_stall_gave_up(cid, time.time())
        _save_stall_state(cid, row)
        _common.log("stall:", "%s здаюсь після %d спроб (%s), стан тепер %s%s"
            % (cid[:8], tries, reason, final,
               (" - звільнив %s" % ", ".join(released)) if freed else ""))
        stall_say(cid, _i18n.tr("stall_gave_up", cid[:8], title, quiet, tries, failed, freed, _common.NL))

    # A room the canvas no longer lists cannot be watched; its tally would only grow stale.
    for cid in [c for c in list((_state.STATE.get("stall_guard") or {})) if c not in seen]:
        _clear_stall_state(cid)


_REVIEWER_WATCH_DUE = [0.0]


def reviewer_watch():
    """Give a live reviewer the one protection `stall_watch` does not: lane-wait, quota tier-switch and
    condense, through the same `recover_conversation` a bound task room gets."""
    now = time.time()
    if now < _REVIEWER_WATCH_DUE[0]:
        return
    _REVIEWER_WATCH_DUE[0] = now + _config.REVIEWER_WATCH_EVERY
    for cid, parent, chat_id, thread in _revwatch.live_reviewer_conversations():
        key = "reviewer:" + cid
        try:
            evs = _canvas.fetch_events(cid, kinds=list(_canvas.INTERESTING), limit=40)
        except Exception as e:                                    # noqa: BLE001
            _common.log("рев'ю нагляд:", "%s: подій не прочитав: %s" % (cid[:8], str(e)[:100]))
            continue
        try:
            lifted = recover_conversation(key, cid, chat_id, thread, evs, "error")
        except Exception as e:                                    # noqa: BLE001
            _common.log("рев'ю нагляд:", "%s: %s" % (cid[:8], str(e)[:120]))
            continue
        if lifted:
            _common.log("рев'ю нагляд:", "%s (рев'ю %s) піднято" % (cid[:8], parent[:8]))


def report_finished(key, chat_id, thread, cid, title, evs=None, status=None):
    """Say so once per completion, and only for this binding.

    The marker is the conversation's last event timestamp rather than a flag: it survives a
    restart, and a status that leaves `finished` and comes back without new events is not a
    new completion.
    """
    status = status or _canvas.conversation_status(cid)
    # `finished` is reached after every ordinary turn, so it is not news: the answer itself is
    # already in the chat. What deserves an interruption is a failure, or the sandbox stopping
    # (reported separately by report_sandbox).
    if status not in ("error", "stuck"):
        _canvas._RUN_SINCE.pop(key, None)
        return
    # the caller already has the events; fetching them again cost ten requests a cycle
    if evs is None:
        evs = _canvas.fetch_events(cid, kinds=list(_canvas.INTERESTING), limit=200)
    newest = max([e.get("timestamp") or "" for e in evs] or [""])
    idle = _nudges.event_age(newest)
    # Canvas keeps `stuck` set after a loop warning even when the agent carries on, so a notice sent
    # on the status alone lands while work is still happening. Silence is the honest signal.
    if status == "stuck" and idle is not None and idle < _config.STUCK_QUIET:
        return
    stamp = "%s@%s" % (status, newest)
    if _room.reported_finish(key) == stamp:
        return
    _room.mark_finish(key, stamp)

    spent = _canvas.turn_seconds(key)
    _canvas._RUN_SINCE.pop(key, None)
    mark = {"error": "❌ Розмова впала", "stuck": "🌀 Агент стоїть — виявлено цикл"}[status]
    if status == "stuck" and idle:
        mark += " (без нових подій %d хв)" % max(1, int(idle) // 60)
    elif spent and spent >= 60:
        mark += " після %d хв роботи" % (int(spent) // 60)
    cost = _canvas.conversation_cost(cid) or []
    spent = sum(float(r.get("cost") or 0) for r in cost)
    tokens = sum(int(r.get("prompt") or 0) for r in cost)
    text = "%s — %s" % (mark, title or cid[:8])
    if tokens:
        text += _common.NL + "витрати $%.4f, вхідних токенів %d" % (spent, tokens)
    if status == "stuck":
        # the caller's events are one poll's worth — a loop needs more history than that
        try:
            loop = _nudges.repeated_action(_canvas.fetch_events(cid, kinds=["ActionEvent"], limit=12))
        except Exception:
            loop = _nudges.repeated_action(evs)
        if loop:
            text += _common.NL + "крутиться на одному: %s" % loop
        text += stuck_recover(key, chat_id, thread, cid, loop, idle)
    others = _notify.other_bindings(cid, key)
    if others:
        text += _common.NL + "ця ж розмова також у: %s (/unbind, якщо дубль не потрібен)" % ", ".join(others)
    if status in ("error", "stuck"):
        r = _notify.say_kb(chat_id, text, _notify.transport().kb_retry(), thread)
        mid = ((r or {}).get("result") or {}).get("message_id")
        if mid:
            _notify.transport().offer_retry(key, chat_id, mid)
    else:
        _notify.say(chat_id, text, thread=thread)
    if _config.AUTO_CLOSE_TOPIC and thread and status == "finished" and _notify.transport().can_manage_topics(chat_id):
        _notify.transport().api("closeForumTopic", chat_id=chat_id, thread=thread)


# How many times per assignment we are willing to change the model ourselves. The chain has six links, so a
# fifth refusal in a row is no longer a provider's coincidence but something of ours, and a person should see it.
RECOVERY_LIMIT = _budgets.RECOVERY_LIMIT
# What to do about a room's error is read off `scrub.fail_kind`, the one code table (`recovery_for`); the marks below are only what the
# kinds cannot say. Another model answers a spent or rate-limited allowance (somebody else's quota is not cured by our hands), and also
# these two texts: a provider's "resource exhausted" and the router's "no deployments available" cooldown (an LLMRateLimitError that can
# run for days).
SWITCH_KINDS = ("quota", "rate_limit")
SWITCH_MARKS = ("resource exhausted", "resource_exhausted", "no deployments available for selected model")
# Errors whose answer is to condense the history: another model would carry the same oversized context.
LONG_MARKS = _scrub.CONTEXT_MARKS
# Errors in the shape of the request: perhaps our own rewrite of the history has already fixed it, so it is worth another try.
SHAPE_MARKS = ("thought_signature", "extra_forbidden", "validation error", "invalid_argument",
               "tool_use", "function call", "bad request")
# The gateway was not there for a moment (it restarts: 149 times in 72 h, ~30 s down each time), answered 5xx or timed out (the kinds
# `provider_down`, `timeout`). The model did nothing wrong and nothing about the room is broken: resume it, do not change its model or
# spend a redrive.
RESUME_KINDS = ("provider_down", "timeout")
# A bare "503" also matches "line 503" or a test count: the kinds read a bare 50x as a status, so here it counts only next to what says
# it is one.
_BARE_STATUS = re.compile(r"\b50[0-4]\b")
CONNECTION_STATUS_RE = re.compile(r"(?i)\b(?:http|status(?: code)?|error code|code)[\s:=\"']*50[0234]\b|\b50[0234]\s+"
                                  r"(?:server error|service unavailable|bad gateway|gateway time-?out|internal server error)")


def recovery_for(detail, gone=False):
    """What a room's error asks for: `switch` (another model), `condense`, `shape` (one more try of a request the proxy may have
    mended), `resume`, or "" (nothing the rig can cure). `gone`: the lane's model was removed upstream (`gateway.lane_gone`)."""
    low = str(detail or "").lower()
    kind = _scrub.fail_kind(low)
    if gone or kind in SWITCH_KINDS or any(mark in low for mark in SWITCH_MARKS):
        return "switch"
    if any(mark in low for mark in LONG_MARKS):
        return "condense"
    if any(mark in low for mark in SHAPE_MARKS):
        return "shape"
    if kind in RESUME_KINDS and (_scrub.fail_kind(_BARE_STATUS.sub(" ", low)) in RESUME_KINDS or CONNECTION_STATUS_RE.search(low)):
        return "resume"
    return ""


_REDRIVE_WAIT = _backoff.Backoff(base=60.0, cap=600.0)    # room -> when a goal that could not be returned is looked at again (a refusal that stands is not asked every poll)


def maybe_redrive_goal(key, cid, chat_id, thread):
    """Bring the goal back if the conversation stopped while the plan still has open items.

    A room whose goal cannot be returned for a reason that stands (the canvas calls it hopeless, the operator stopped it, it cannot be read) is looked at again
    after a growing wait and the refusal is logged when its reason changes, not on every poll: 430 "goal not returned" lines and a 4-page read of the room's
    events each time, for the same few rooms, in 24 h (2026-10-21)."""
    row = _records.recall_goal(cid)
    if not row:
        return False
    if not _REDRIVE_WAIT.due(cid):
        return False
    # If canvas said there is no sense in retrying, there is no sense in retrying. Otherwise the watchdog and a
    # broken conversation spin each other: 57 errors, 57 messages and not one action across 400 events.
    fatal = _room.fatal_stop(_canvas.fetch_events(cid, limit=40))
    if fatal:
        if not _records._stage(key).get("fatal_told"):
            _records._set_stage(key, fatal_told=fatal[:60])
            _notify.say2(chat_id, thread,
                 "Розмова зламалась так, що продовжувати нічим: %s" % fatal + chr(10) + chr(10)
                 + "Ціль більше не повертаю. Тут потрібна нова розмова або гілка від місця до поломки.")
        _REDRIVE_WAIT.miss(cid, "fatal")
        if _REDRIVE_WAIT.changed("said:" + cid, "fatal"):
            _common.log("ціль не вертаю:", "%s безнадійна: %s" % (cid[:8], fatal[:80]))
        return False
    names = _records.plan_names(row.get("objective"))
    left = _records.open_plan_items(row.get("projects"), names)
    if not left:
        # Distinct from every other `False` this function returns (no row, a fatal stop, cooldown,
        # redrives exhausted, a busy outcome): those are "not now", and the plan closing is the one
        # outcome the poll loop below acts on further - offering a merge, guarded by the branch's own
        # state (rig-canvas-19 / a-closed-plan-is-not-a-question-yet).
        return "plan_closed"
    # A pause between attempts: without it the poller pushes the goal every cycle.
    since = time.time() - float(row.get("last_try") or 0)
    if since < _config.GOAL_COOLDOWN:
        return False
    # We count only fruitless attempts: if the number of open items went down, the goal is working and the budget of
    # attempts starts over. Otherwise the limit would punish exactly the runs that are moving.
    seen_left = row.get("last_left")
    if seen_left is not None and left < int(seen_left):
        row["redrives"] = 0
        _common.log("ціль просувається:", "%s, було %s пунктів, лишилось %d" % (cid[:8], seen_left, left))
    row["last_left"] = left
    used = int(row.get("redrives") or 0)
    if used >= _config.GOAL_REDRIVES:
        if used == _config.GOAL_REDRIVES:
            _records.bump_goal(cid, row)
            _notify.say2(chat_id, thread,
                 "Розмова стала, а в плані лишається %d пунктів, і останні %d цілей нічого не змінили - далі дивись сам."
                 % (left, _config.GOAL_REDRIVES))
        return False
    note = _i18n.tr("unclosed_items_note", _records.task_objective(row) or "", chr(10) + chr(10), left)
    place_ok, place_why = _admission.may_resume(cid)               # a redrive wakes the room: the one gate
    if not place_ok:
        if place_why in (_admission.OPERATOR_STOPPED, _admission.UNREADABLE):
            _REDRIVE_WAIT.miss(cid, place_why)                 # a refusal that stands until a person or the canvas changes: a longer wait each time
        if _REDRIVE_WAIT.changed("said:" + cid, place_why):
            _common.log("ціль не вертаю:", "%s: %s" % (cid[:8], place_why[:140]))
        return False
    _REDRIVE_WAIT.clear(cid)
    outcome = _records.set_goal(cid, note)
    row["last_try"] = time.time()
    if outcome == "busy":
        # The goal loop is already running: the conversation is working, its turn simply ended. We do not move the counter.
        _records.save_goal(cid, row)
        return False
    if outcome:
        _records.bump_goal(cid, row)
        _common.log("ціль повернено:", "%s, лишилось %d пунктів (спроба %d)" % (cid[:8], left, used + 1))
        return True
    _records.save_goal(cid, row)
    return False


def recover_conversation(key, cid, chat_id, thread, evs, status):
    """Try to lift the conversation by ourselves. Returns True if we carry on."""
    detail = _room.last_error_detail(evs)
    if not detail:
        return False
    # Before `fatal_stop`, and before the switch budget: see the block above `wait_for_lane` for why
    # this one class is neither a verdict nor a reason to change the model.
    if _gateway.lane_missing(detail):
        return _lanes.wait_for_lane(key, cid, chat_id, thread, detail)
    # A KeyError on a tool_call_id whose action and observation are both on disk is the SDK's stale cached view, not a
    # broken conversation: re-deriving the view is the cure. It is marked `retryable: false`, so it goes before fatal_stop.
    if _canvas.orphan_observation_id(evs):
        stamp, used = _lanes.recovery_budget(key, cid)
        if used >= RECOVERY_LIMIT or not _canvas.rebuild_view(cid, evs):
            return False
        _room.resume_or_push(cid)
        _records._set_stage(key, recovery="%s|%d" % (stamp, used + 1))
        _notify.say2(chat_id, thread, "SDK загубив відповідь на підтвердження: перебудував його вигляд історії і продовжую.")
        return True
    # The same rule for recovery: changing the model does not cure a broken conversation state.
    # A removed model (a gateway 404 naming its model group) is marked `retryable: false` by canvas, yet it is the lane's fault and
    # another lane cures it - so it goes before `fatal_stop`, into the same switch as a spent quota (room c951260b, 2026-10-11).
    gone = _gateway.lane_gone(detail)
    if not gone and _room.fatal_stop(evs):
        return False
    cure = recovery_for(detail, gone)
    stamp, used = _lanes.recovery_budget(key, cid)
    if used >= RECOVERY_LIMIT:
        _common.log("recovery:", "ліміт замін вичерпано (%d)" % used)
        return False

    if cure == "switch":
        nxt = _lanes.next_tier_link(cid)
        if not nxt:
            _common.log("recovery:", "ланцюг скінчився, далі нікуди")
            return False
        was = str(_room.conversation_model(cid) or "?").split("/")[-1]
        took, heir = _lanes.switch_for_outage(cid, nxt, "quota on %s" % was)
        if not took:
            # Did not take - see switch_and_verify's own docstring. Do not spend a recovery attempt on
            # a switch that never happened, and do not say "moved to X" about a room that stayed put.
            _common.log("recovery:", "%s: switch_llm %s -> %s не приліпилось - не рахую спробу"
                % (cid[:8], was, nxt))
            return False
        if not heir:                       # a clean round already started the heir on the new lane
            _room.resume_or_push(cid)
        _records._set_stage(key, recovery="%s|%d" % (stamp, used + 1))
        _notify.say2(chat_id, thread,
             "Квота на %s: перемкнув на %s і продовжую з того ж місця." % (was, nxt))
        return True

    if cure == "condense":
        _room.condense_now(cid)
        _room.resume_or_push(cid)
        _records._set_stage(key, recovery="%s|%d" % (stamp, used + 1))
        _notify.say2(chat_id, thread, "Контекст не вміщався: стиснув історію і продовжую.")
        return True

    if cure == "shape":
        if not _nudges.hint_due(key, cid, "shape_retry"):
            return False
        _room.resume_or_push(cid)
        _nudges.hint_spent(key, cid, "shape_retry")
        _records._set_stage(key, recovery="%s|%d" % (stamp, used + 1))
        _notify.say2(chat_id, thread, "Запит був неправильної форми: виправлено на проксі, пробую ще раз.")
        return True

    if cure == "resume":
        _room.resume_or_push(cid)
        _records._set_stage(key, recovery="%s|%d" % (stamp, used + 1))
        _notify.say2(chat_id, thread, "Шлюз на мить не відповідав: кімната не винна, продовжую з того ж місця.")
        return True

    return False


_HOST_DUE = [0.0]


def host_line(state):
    """One line about the host: memory and the root disk, each named as what it is (the verdict says which one is short, and
    that one leads), the biggest memory consumer and what the collector has already returned."""
    total = int(state.get("total_mb") or 0)
    avail = int(state.get("available_mb") or 0)
    swap = int(state.get("swap_used_mb") or 0)
    disk = int(state.get("disk_free_mb") or 0)
    disk_total = int(state.get("disk_total_mb") or 0)               # absent until the host's collector is the one that reports it
    verdict = str(state.get("verdict") or "")
    head = {
        "critical": "🔴 Хост застосунків: памʼять на межі",
        "tight": "⚠️ Хост застосунків: памʼяті мало",
        "disk_tight": "⚠️ Хост застосунків: мало місця на диску",
        "ok": "✅ Хост застосунків: памʼять у нормі",
    }.get(verdict, "Хост застосунків: %s" % verdict)
    memory = "памʼять: вільно %d МБ із %d" % (avail, total) + (", своп %d МБ" % swap if swap else "")
    root_disk = "диск (/): вільно %d МБ" % disk + (" із %d" % disk_total if disk_total else "")
    said = "%s - %s" % (head, "; ".join([root_disk, memory] if verdict == "disk_tight" else [memory, root_disk]))
    biggest = (state.get("containers") or [{}])[0]
    if biggest.get("name"):
        said += "; найбільший за памʼяттю: %s %d МБ" % (biggest["name"], int(biggest.get("mb") or 0))
    last = state.get("last_reclaim") or {}
    if last.get("freed_mb") or last.get("disk_freed_mb"):
        said += "%sЗбирач віддав %d МБ памʼяті й %d МБ диска (%s)." % (
            _common.NL, int(last.get("freed_mb") or 0), int(last.get("disk_freed_mb") or 0),
            ", ".join(s.get("step", "") for s in (last.get("steps") or [])[:3]) or "рівень %s" % last.get("level"))
    oom = (state.get("oom_24h") or {}).get("count") or 0
    if oom:
        said += "%sЗа добу ядро вбивало через памʼять %d раз(и) - це вже втрата, а не ризик." % (_common.NL, oom)
    if verdict in ("tight", "critical"):
        said += "%sВажкі прогони нижче порога не стартують: задача стоятиме, доки памʼять не звільниться." % _common.NL
    return said


def host_watch():
    """Ask the host about memory and tell people when the answer has changed.

    Silence while the state is the same: a warning that arrives every five minutes stops being read exactly
    before the time it is really needed.
    """
    now = time.time()
    if now < _HOST_DUE[0]:
        return
    _HOST_DUE[0] = now + _config.HOST_WATCH_EVERY
    try:
        got = _serverkit.sk_call("host_memory", {}, timeout=120) or {}
        if got.get("exit_code") != 0:
            return
        state = json.loads(got.get("output") or "{}")
    except Exception as e:                                        # noqa: BLE001
        _common.log("памʼять:", "не спитав хост: %s" % str(e)[:100])
        return
    verdict = str(state.get("verdict") or "")
    if not verdict:
        return
    seen = _state.STATE.get("host_health") or {}
    was = str(seen.get("verdict") or "ok")
    told_at = float(seen.get("told_at") or 0)

    worse = verdict != "ok" and verdict != was
    again = verdict in ("tight", "critical") and now - told_at > _config.HOST_REPEAT_AFTER
    better = verdict == "ok" and was != "ok"
    if not (worse or again or better):
        _state.STATE["host_health"] = {"verdict": verdict, "told_at": told_at}
        return

    text = host_line(state)
    for chat_id in _notify.allowed_chats() or set():
        try:
            _notify.say(chat_id, text)
        except Exception as e:                                    # noqa: BLE001
            _common.log("памʼять:", "не сказав у %s: %s" % (chat_id, str(e)[:80]))
    _state.STATE["host_health"] = {"verdict": verdict, "told_at": now}
    _state.save_state(_state.STATE)
    _common.log("памʼять:", "%s (було %s), доступно %s МБ" % (verdict, was, state.get("available_mb")))


__all__ = ['CONNECTION_STATUS_RE', 'LONG_MARKS', 'RECOVERY_LIMIT', 'RESUME_KINDS', 'SHAPE_MARKS', 'SWITCH_KINDS', 'SWITCH_MARKS', 'recovery_for', 'STALL_ERROR_KINDS', 'STALL_PROGRESS_KINDS', '_HOST_DUE', '_REVIEWER_WATCH_DUE', '_clear_commit_guard', '_clear_stall_state', '_commit_guard_state', '_mark_stall_gave_up', '_save_commit_guard', '_save_stall_state', '_stall_state', 'commit_progress_recover', 'host_line', 'host_watch', 'loop_advice', 'loop_evidence', 'maybe_redrive_goal', 'recover_conversation', 'report_finished', 'reviewer_watch', 'revive_room', 'room_silence', 'stall_say', 'stall_watch', 'stuck_recover']
