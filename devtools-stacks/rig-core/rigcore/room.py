"""`rigcore.room` - conversation-level acts (design section 3.1, step 10,
docs/research/2026-09-29-rig-core-module-design.md): `inject`, `resume_or_push`, `push_goal`,
`deliver_review`, `last_agent_text`, `conversation_calls`, `conversation_model`, `stop_conversation`,
`conversation_gone`, `fatal_stop`, `condense_now` and their small helpers. Registers itself as
`common.hooks`' `on_conversation_gone` handler at import time (the one non-Telegram upward edge the
design's section 3.2 measured, `canvas.fetch_events -> room.conversation_gone`) - `bridge.py` no
longer needs its own registration line for this once this module is imported."""
import json
import os
import re
import time

import requests

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.mailbox as _mailbox
import rigcore.common.scrub as _scrub
import rigcore.common.state as _state
from rigcore import findings as _findings
from rigcore import notify as _notify
import rigcore.topics as _registry
from rigcore import outcome as _outcome
from rigcore import records as _records


def conversation_gone(cid):
    """The conversation is gone: say so once in its topic — and release the binding.

    The branch is intact meanwhile, so the main thing in the message is its name: otherwise the work becomes
    invisible and the topic turns into a stream of "conversation not found".
    """
    cid = str(cid)
    _records.drop_room_entries(cid)       # a room watched without a topic is not asked about again (the canvas lists only 100, so nothing else lets it go)
    if cid in _GONE_TOLD:
        return
    _GONE_TOLD.add(cid)
    row = _records.recall_goal(cid) or {}
    branch = row.get("branch") or ""
    # rig-core-2026-09-29-step-10: through rigcore.records.bindings_matching(), not STATE["bindings"]
    # directly - only rigcore.records may (design 3.3, step 08).
    for key, bind in list(_records.bindings_matching(cid)):
        chat, _, thread = str(key).partition(":")
        if thread.lstrip("-").isdigit() and (bind or {}).get("topic_name") and str(chat).startswith("-"):
            try:
                _registry.grave_add(chat, thread, cid)       # the rig's own topic goes with its room (`telegram.topicgc`): no notice into it
                _state.forget_key(_state.STATE, "bindings", key)
                continue
            except Exception as e:                            # noqa: BLE001 - not queued: say it as before
                _common.log("gone:", "could not queue the topic %s: %s" % (key, str(e)[:80]))
        try:
            _notify.say(chat, _i18n.t("room.conversation_gone", cid=cid[:8], branch=branch or _i18n.t("room.branch_unknown")),
                thread=int(thread) if thread.isdigit() else None)
        except Exception as e:                                    # noqa: BLE001
            _common.log("gone:", "could not say in %s: %s" % (key, str(e)[:80]))
        # Not merely remove it, but remember that it was removed: two processes write the state, and whichever
        # saved second used to bring the binding back together with its older snapshot.
        _state.forget_key(_state.STATE, "bindings", key)
    _state.save_state(_state.STATE)
    _common.log("gone:", "%s is gone - released the binding, branch %s" % (cid[:8], branch or "?"))


def degenerate_answer(text):
    """True when the text carries no information — shape, not vocabulary."""
    body = (text or "").strip()
    if not body:
        return True
    if body.lower() in _DEGENERATE:
        return True
    # nothing but punctuation and whitespace
    return not any(ch.isalnum() for ch in body)


def report_sandbox(key, chat_id, thread, cid):
    """Announce the sandbox stopping or coming back, once per transition.

    This is the notice that matters: while it is down, anything typed here is dropped.
    """
    sandbox_id, status = _canvas.sandbox_state(cid)
    if not status:
        return
    with _state.LOCK:
        b = (_records._bindings_of(key) or {}).get(key) or {}
        was = b.get("sandbox_reported")
    if was == status:
        return
    with _state.LOCK:
        b = (_records._bindings_of(key) or {}).get(key)
        if b is None:
            return
        b["sandbox_reported"] = status
        _state.save_state(_state.STATE)
    if was is None:
        return          # first sighting is not a transition
    if status == "RUNNING":
        _notify.say(chat_id, _i18n.t("room.sandbox_running"), thread=thread)
    else:
        _notify.say(chat_id, _i18n.t("room.sandbox_stopped", status=status.lower()),
            thread=thread)


def reported_finish(key):
    b = (_records._bindings_of(key) or {}).get(key) or {}
    return b.get("finish_reported")


def mark_finish(key, stamp):
    with _state.LOCK:
        b = (_records._bindings_of(key) or {}).get(key)
        if b is not None:
            b["finish_reported"] = stamp
            _state.save_state(_state.STATE)


# cid -> when the bridge last sent this room a model-facing message (a hint, loop advice, the commit guard, a
# fix-round goal). Kept beside the binding's `last_inject` so a room with no binding is still covered.
_SPOKEN = {}


def spoke_recently(key, cid, now=None):
    """Whether a model-facing message went to this room within `INJECT_COOLDOWN` seconds."""
    now = time.time() if now is None else now
    last = ((_records._bindings_of(key) or {}).get(key) or {}).get("last_inject") or 0 if key else 0
    last = max(float(last or 0), float(_SPOKEN.get(str(cid)) or 0))
    return now - last < _config.INJECT_COOLDOWN


def mark_spoken(key, cid, now=None):
    """Count a message sent outside `inject` (a fix-round goal) against the same cool-down."""
    now = time.time() if now is None else now
    _SPOKEN[str(cid)] = now
    if not key:
        return
    with _state.LOCK:
        b = (_records._bindings_of(key) or {}).get(key)
        if b is not None:
            b["last_inject"] = now
            _state.save_state(_state.STATE)


def inject(key, cid, text, via=None):
    """Send the agent a message on the bridge's own initiative, at most one per cool-down.

    Returns True if it went. This is the one door for model-facing hints: the tier ladder, the unfinished-task
    guard, loop advice, the commit guard and the silent-finish question all go through here (`via` is the
    sender when it is not a plain message, e.g. `ask_agent`), so two cannot land in one poll cycle.
    rig-prompts-2026-10-04-injected-hints-contradict-the-brief.
    """
    now = time.time()
    if spoke_recently(key, cid, now):
        return False
    if via is None:
        # `run: true` wakes a stopped room, so a plain message to one is a resume (Telegram's `/task` is one) and asks
        # the same gate; a message to a running room costs a status read. An answer to a room's own question (`via`)
        # goes to a room that already holds its place and is not gated.
        ok, why = _admission.may_resume(cid)
        if not ok:
            _common.log("inject:", "%s does not wake the room: %s" % (str(cid)[:8], why))
            return False
    try:
        got = (via or _canvas.send_message)(cid, text)
    except Exception as e:
        _common.log("inject:", str(e)[:140])
        return False
    if via is not None and got is False:
        return False
    mark_spoken(key, cid, now)
    if via is None:
        _rerun_if_interrupted(cid)
    _common.poll_now(key)
    return True


def tag_panel_lineage(cid):
    """Mark a heir of a panel task's room as one (`lineage=panel`), so the hints a panel room must not get stay
    off it too. Tags are written as a whole map, so the current ones are read and kept."""
    try:
        tags = dict((_canvas.oh_get("/conversations/" + str(cid)) or {}).get("tags") or {})
        if tags.get("lineage") == "panel":
            return True
        tags["lineage"] = "panel"
        _canvas.oh_patch("/conversations/" + str(cid), {"tags": tags})
        _common.cache_drop(_backend.cur_backend() + ":panelroom:" + str(cid))
        return True
    except Exception as e:                                        # noqa: BLE001
        _common.log("tags:", "%s: lineage was not recorded: %s" % (str(cid)[:8], str(e)[:90]))
        return False


def is_panel_room(cid):
    """Whether `cid` is a panel task's room: its own `source=panel-dispatch` tag, or the `lineage=panel` tag a
    heir of one carries. Cached ten minutes; a room that cannot be read is not one."""
    if not cid:
        return False

    def load():
        tags = (_canvas.oh_get("/conversations/" + str(cid)) or {}).get("tags") or {}
        return (str(tags.get("source") or "") == "panel-dispatch"
                or str(tags.get("lineage") or "") == "panel")
    try:
        return bool(_common.cached("panelroom:" + str(cid), 600, load))
    except Exception:                                             # noqa: BLE001
        return False


def _rerun_if_interrupted(cid, wait=3.5):
    """Start the room again when our own message stopped it.

    Measured 2026-09-30/10-01: a message posted to a running room (`run: true`) makes the agent server
    write an InterruptEvent and leaves the room `paused`; it does not resume. Six rooms (pie-js-04, -13,
    -24-s15, -25, -24-s18, vicus-prod-47) sat paused for hours after the re-read hint, each holding its
    project. Only a pause that follows our own message is undone here - any other pause has its own owner.
    """
    time.sleep(wait)
    try:
        status = str(_canvas.conversation_status(cid) or "").lower()   # cached 3 s, so wait past it
    except Exception:                                             # noqa: BLE001
        return False
    if status != "paused":
        return False
    try:
        _canvas.canvas_run(cid)
        _common.log("inject:", "%s: our message paused the room - started it again" % cid[:8])
        return True
    except Exception as e:                                        # noqa: BLE001
        _common.log("inject:", "%s: could not start it after the pause - %s" % (cid[:8], str(e)[:120]))
        return False


def own_interrupt_of(evs):
    """The InterruptEvent when the room's newest meaningful events are a user message and then that interrupt.

    That shape is a message posted to a running room (`run: true`): the agent server writes an InterruptEvent and
    leaves the room paused. A pause button writes a PauseEvent, and a server restart writes pause+interrupt with
    no message just before - neither is this shape. Server bookkeeping (ConversationStateUpdateEvent) is skipped.
    Returns the interrupt event dict, or None.
    """
    meaningful = [e for e in (evs or []) if str(e.get("kind")) != "ConversationStateUpdateEvent"]
    if len(meaningful) < 2:
        return None
    last, prev = meaningful[-1], meaningful[-2]
    if str(last.get("kind")) != "InterruptEvent":
        return None
    if str(prev.get("kind")) != "MessageEvent" or str(prev.get("source")) != "user":
        return None
    return last


def sweep_interrupted_pause(cid, min_age=120):
    """Run again a paused room that our own message left paused, once per interrupt, with a notice.

    `_rerun_if_interrupted` acts only seconds after an inject; a pause from before that fix (dc8598cc, de9f914d,
    0877cd56: 68 h on our own InterruptEvent) or one the 3.5 s wait missed was never looked at again. This is the
    sweeper: status `paused`, newest events = user message + InterruptEvent (`own_interrupt_of`), the interrupt
    at least `min_age` seconds old (a fresh one belongs to the inject that just made it), and not already
    re-run for that same interrupt (`interrupt_rerun` on the goal record). Returns True when it ran the room.
    """
    try:
        status = str(_canvas.conversation_status(cid) or "").lower()
    except Exception:                                             # noqa: BLE001
        return False
    if status != "paused":
        return False
    try:
        evs = _canvas.fetch_events(cid, limit=12) or []
    except Exception:                                             # noqa: BLE001
        return False
    interrupt = own_interrupt_of(evs)
    if not interrupt:
        return False
    stamp = str(interrupt.get("timestamp") or interrupt.get("id") or "")
    if not stamp:
        return False
    try:
        from datetime import datetime, timezone
        when = datetime.fromisoformat(stamp[:19]).replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - when).total_seconds() < min_age:
            return False
    except ValueError:
        pass                                  # an unparsable stamp is not a reason to leave a room paused
    row = _records.recall_goal(cid) or {}
    if str(row.get("interrupt_rerun") or "") == stamp:
        return False                          # this interrupt was already answered once; no loop
    ok, why = _admission.may_resume(cid)
    if not ok:
        _common.log("pause:", "%s: not starting after our own interrupt - %s" % (str(cid)[:8], why))
        return False
    try:
        _canvas.canvas_run(cid)
    except Exception as e:                                        # noqa: BLE001
        _common.log("pause:", "%s: could not start after our own interrupt - %s" % (str(cid)[:8], str(e)[:120]))
        return False
    _records.update_goal(cid, lambda fresh: fresh.update({"interrupt_rerun": stamp}) or fresh)
    _common.log("pause:", "%s: our message and interrupt left the room paused (%s) - started it" % (str(cid)[:8], stamp[:19]))
    try:
        _notify.room_say(cid, _i18n.t("room.paused_restarted", stamp=stamp[:19]))
    except Exception:                                             # noqa: BLE001
        pass
    return True


def _panel_ok_calls(stamp=True):
    """`{cid: successful gateway calls}` for every keyed room the panel lists (`/api/dash/rooms`, `ok`: the key's own successful
    requests - not `calls`, which counts the refused ones too). Each room's number is stamped on its goal record as `ok_calls`, the
    sample the merged tasks' ceiling is made of - approved and merged rooms too (they ARE that sample); a stamp only ever rises, so a
    room whose key is later removed from the panel keeps the maximum seen. {} when there is no panel or it does not answer."""
    url = _config.PANEL_BASE_URL
    if not url:
        return {}
    try:
        token = open(_config.PANEL_TOKEN_FILE, encoding="utf-8").read().strip()
    except OSError:
        token = ""
    try:
        got = requests.get(url.rstrip("/") + "/api/dash/rooms", timeout=30, headers={"X-Panel-Token": token} if token else {})
        rows = ((got.json() or {}).get("rows") or []) if got.status_code < 300 else []
    except Exception as e:                                        # noqa: BLE001
        _common.log("calls:", "the panel gave no rooms: %s" % str(e)[:80])
        return {}
    out, served = {}, {}
    for r in rows:
        if isinstance(r, dict) and r.get("cid") and r.get("ok") is not None:
            out[str(r["cid"])] = int(r["ok"] or 0)
            if isinstance(r.get("served_models"), dict):
                served[str(r["cid"])] = {str(k): int(v or 0) for k, v in r["served_models"].items()}
    if stamp:
        stamp_ok_calls(out)
        stamp_served_models(served)
    return out


def stamp_served_models(counts):
    """Stamp `{cid: {model: successful calls}}` as `served_models` on each goal record that exists: which models answered the room (the gateway's
    own per-model count for the room's key, read with `ok_calls` from the panel's rows). A stamp only ever grows - it is replaced only by a count of
    more calls - so a room whose key is later removed keeps the most that was seen. Returns the cids stamped."""
    done = []
    for cid, models in counts.items():
        try:
            fresh = _records.recall_goal(cid) or {}
            have = fresh.get("served_models") if isinstance(fresh.get("served_models"), dict) else {}
            if fresh and models and sum(models.values()) > sum(int(v or 0) for v in have.values()):
                _records.update_goal(cid, lambda row, m=dict(models): row.update({"served_models": m}) or row, light=True)
                done.append(cid)
        except Exception:                                         # noqa: BLE001 - a count is not worth a failed pass
            pass
    return done


def stamp_ok_calls(counts):
    """Stamp `{cid: n}` as `ok_calls` on each goal record that exists and has fewer; returns the cids stamped."""
    done = []
    for cid, n in counts.items():
        try:
            fresh = _records.recall_goal(cid) or {}
            if fresh and n > int(fresh.get("ok_calls") or 0):
                _records.update_goal(cid, lambda row, n=n: row.update({"ok_calls": n}) or row, light=True)
                done.append(cid)
        except Exception:                                         # noqa: BLE001 - a count is not worth a failed pass
            pass
    return done


def backfill_ok_calls(cids):
    """One-time backfill, run by the installer or an operator (never by a pass): stamp `ok_calls` from the panel's rows on the rooms
    in `cids` (the merged and approved rooms stamped before `ok_calls` was kept for them). Returns `{cid: n}` stamped; a room the panel
    does not list is left alone. Idempotent - a second run stamps nothing."""
    wanted = {str(c) for c in cids}
    counts = {c: n for c, n in _panel_ok_calls(stamp=False).items() if c in wanted}
    return {c: counts[c] for c in stamp_ok_calls(counts)}


def room_ok_calls(cid):
    """The successful calls of this room's own gateway key (read from the panel, at most every two minutes), or None when the
    room has no key or the panel does not know it."""
    return _common.cached("ok-calls", 120, _panel_ok_calls).get(str(cid))


def conversation_calls(cid):
    """How many model calls this conversation has made: the gateway's SUCCESSFUL calls on the room's own key when the panel has
    them (a keyed room loses its canvas-side counters when its key is installed, so the canvas answered 0 for every one), else
    the stats the server already reports."""
    kept = room_ok_calls(cid)
    if kept is not None:
        return kept
    for c in _canvas.conversations(20):
        if (c.get("id") or "") != cid:
            continue
        metrics = ((c.get("stats") or {}).get("usage_to_metrics") or {}).get("default") or {}
        return len(metrics.get("response_latencies") or [])
    return 0


def wrote_files(evs):
    return any((e.get("tool_name") or "") == "file_editor"
               and str((e.get("action") or {}).get("command") or "") in
               ("create", "str_replace", "insert")
               for e in (evs or []))


def last_agent_text(cid, evs=None):
    """The agent's last word. We ask the server, and only then assemble it ourselves.

    `agent_final_response` returns the text of a `FinishAction` or of the last message — that is, exactly what
    we used to reconstruct by walking the events. The walk stays for the case when the events are already in
    hand (then the request is redundant) and when the server no longer knows this conversation.
    """
    if evs is None:
        try:
            said = (_canvas.oh_get("/conversations/%s/agent_final_response" % cid) or {})
            got = str(said.get("response") or "").strip()
            if got:
                return got
        except Exception as e:                                    # noqa: BLE001
            _common.log("conversation:", "the final answer for %s was not given: %s" % (str(cid)[:8], str(e)[:70]))
    text = ""
    for e in (evs if evs is not None else _canvas.fetch_events(cid, kinds=["MessageEvent"], limit=30)):
        if e.get("kind") == "MessageEvent" and e.get("source") == "agent":
            text = (_canvas.message_text(e) or "").strip() or text
        if (e.get("tool_name") or "").startswith("finish"):
            text = ((e.get("action") or {}).get("message") or "").strip() or text
    return text


def last_user_stamp(cid):
    """When the user last said something. Cached: within one cycle the answer is the same."""
    return _common.cached("userstamp:" + cid, 30, lambda: _last_user_stamp_uncached(cid))


def _last_user_stamp_uncached(cid):
    """When the user last said something — the line dividing this request from earlier ones."""
    # Messages only, and only recent ones: this used to read six hundred events of every kind, and almost every
    # hint and budget calls it several times a cycle. Each such call is 4-7 requests to the API.
    newest = ""
    for e in _canvas.fetch_events(cid, kinds=["MessageEvent"], limit=60):
        if str(e.get("kind")) == "MessageEvent" and e.get("source") == "user":
            stamp = str(e.get("timestamp") or "")
            if stamp > newest:
                newest = stamp
    return newest


def _looks_failed(text):
    for pattern, name in LOOP_CLASSES:
        if re.search(pattern, text or ""):
            return name
    return None


def observation_text(ev):
    """Whatever a tool actually returned, as plain text."""
    blob = ev.get("observation") or {}
    content = blob.get("content") or ev.get("extended_content") or ""
    if isinstance(content, list):
        return " ".join(str(c.get("text") or "") for c in content if isinstance(c, dict))
    return str(content or "")


def stop_conversation(cid, why=None):
    """Stop a conversation and say so in its topic. Returns whether it worked."""
    done = False
    _records.note_pause(cid, "stop_conversation", str(why or "stopped by the rig")[:160])
    for path in ("/conversations/%s/goal/stop", "/conversations/%s/pause"):
        try:
            _canvas.oh_post(path % cid, {})
            done = True
        except Exception as e:                                    # noqa: BLE001
            _common.log("conversation:", "%s: %s failed: %s" % (str(cid)[:8], path, str(e)[:70]))
    if why:
        try:
            _notify.say_conv(cid, why)
        except Exception:                                         # noqa: BLE001
            pass
    return done


def deliver_review(cid, branch, text, projects=None, owner=False):
    """Hand the defects to the task by the same path the review page hands them. `owner`: the owner's own act (a card's "fix"): the mailbox
    pass wakes the room with a person's authority (`admission.may_resume(operator=True)`), the same the decide door checked before it answered."""
    note = {"cid": cid, "branch": branch, "title": _i18n.t("room.review_note_title"),
            "comments": [], "note": _findings.strip_machine_blocks(text)[:6000]}
    if owner:
        note["owner"] = True
    try:
        _mailbox.post_note(_config.REVIEW_DIR, cid, note)
        return True
    except Exception as e:                                        # noqa: BLE001
        _common.log("review:", "the defects were not handed over: %s" % str(e)[:120])
        return False


def fatal_stop(evs):
    """The last error canvas itself marked as hopeless: `retryable: false`.

    Returns its text or None. Pushing such a conversation is pointless — every attempt is a model call and nothing more.
    """
    for ev in reversed(evs or []):
        kind = str(ev.get("kind"))
        if kind == "ActionEvent":
            return None                       # an action followed the error, so it is not fatal
        if kind != "ConversationErrorEvent":
            continue
        mark = ev.get("classification") or {}
        if mark.get("retryable") is False:
            return "%s: %s" % (ev.get("code") or _i18n.t("room.error"), str(ev.get("detail") or "")[:200])
        return None
    return None


def max_steps_stop(evs):
    """True when the newest thing a conversation did is hit its step limit: the last `ConversationErrorEvent` is `MaxIterationsReached`
    and no action followed it (a resumed room acted again, so it is not stopped there). `evs` is chronological.

    Reviewer 180df90e used 80 of 80 steps on tests and stopped here with no verdict; a message sent to it afterwards woke it for 39 more
    steps and still none (2026-10-18). The limit is not a hiccup a nudge cures, so the caller treats the round as one that gave no verdict.
    """
    for ev in reversed(evs or []):
        kind = str(ev.get("kind"))
        if kind == "ActionEvent":
            return False
        if kind != "ConversationErrorEvent":
            continue
        return _scrub.hit_step_limit(ev.get("code"), ev.get("detail"))      # the one reading of a step-limit end (`scrub.fail_kind`)
    return False


def push_goal(cid, objective, max_iterations=None):
    """Give the conversation a new goal. A goal is carried to the end, while a remark in the chat is only read.

    The budget is always sent. Without it the server applies its own default of **ten** iterations, and a
    ten-step goal is three files and a thought: the room dispatched for `vicus-billing-58` stopped at 244
    events in the middle of the sentence "I need to find where the TARIFF_LIFECYCLE section inputs are
    defined", and was reported as `finished`. `GOAL_ITERATIONS` (200) is what the commission path has been
    passing all along.
    """
    body = {"objective": objective, "max_iterations": int(max_iterations or _config.GOAL_ITERATIONS)}
    got = _canvas.oh_post("/conversations/%s/goal" % cid, body)
    _common.log("goal:", "%s received the objective (%d characters)" % (str(cid)[:8], len(objective)))
    return got


class NoPlace(RuntimeError):
    """The gate refused a resume: the rig's lanes or the project's places are taken."""


def done_then_interrupted(evs):
    """True when the room's last word is `done` and its goal loop or run ended (`interrupted`, execution `error`) after it. `evs` is chronological.

    The SDK's `/goal` judge can fail after the room has called `submit_task_outcome_v2 state=done` (2026-10-20, room
    e13dab9e: the judge call died on its 295k-token prompt and the goal went `interrupted`). That is the judge's end, not an
    unfinished room: it is read as finished and goes on to review. A user message after the `done` (a fix round) or a newer
    `running` mark makes the room live again, so this is False.
    """
    said = said_at = user_at = live_at = ended_at = -1
    for index, ev in enumerate(evs or []):
        kind = str(ev.get("kind"))
        if kind == "ActionEvent":
            call = _outcome.outcome_tool_call(ev)
            if call:
                said, said_at = call[0], index
        elif kind == "MessageEvent":
            if ev.get("source") == "user":
                user_at = index
        elif kind == "ConversationStateUpdateEvent":
            value = ev.get("value")
            if ev.get("key") == "goal" and isinstance(value, dict):
                value = value.get("status")
            elif ev.get("key") != "execution_status":
                continue
            if value == "running":
                live_at = index
            elif value in ("interrupted", "error"):
                ended_at = index
    return said == "done" and user_at < said_at and ended_at > said_at and ended_at > live_at


def resume_or_push(cid, restore=False):
    """Continue the work: a resume first, and if the goal is already gone, a short commission.

    A resume is a start, so it asks `rigcore.admission.may_resume` (raises `NoPlace` when refused; every caller already
    treats a failed resume as "try later"). `restore=True` is only for undoing our own pause of a room that was
    working a moment ago (a failed handover): it takes back the lane it held and is not asked.
    A room that said `done` and whose goal then ended `interrupted` is not started again (`done_then_interrupted`): returns False.
    """
    try:
        ended = done_then_interrupted(_canvas.fetch_events(cid, limit=80))
    except Exception:                                             # noqa: BLE001 - unreadable: the old behaviour
        ended = False
    if ended:
        _common.log("recovery:", "%s said done and its goal ended interrupted - finished for review, not resumed" % str(cid)[:8])
        return False
    if not restore:
        ok, why = _admission.may_resume(cid)
        if not ok:
            raise NoPlace(why)
        _hooks.before_resume(cid, _records.recall_goal(cid) or {})      # a branch far behind the base, red in a file the room may not edit: the base comes in first
    try:
        _canvas.agent_control(cid, "resume")
        return True
    except Exception as e:                                    # noqa: BLE001
        if "no_resumable_goal" not in str(e):
            raise
    _common.log("recovery:", "no goal to resume, setting a new one")
    # With a goal, not a remark: a remark is answered by the conversation, a goal is carried out. Three tasks in a
    # row answered with a paragraph about continuing and finished without changing a single file.
    goal = _i18n.tr("continue_where_stopped_full")
    try:
        push_goal(cid, goal)
        return True
    except Exception as e:                                        # noqa: BLE001
        _common.log("recovery:", "the goal did not take: %s" % str(e)[:120])
    _canvas.send_message(cid, _i18n.tr("continue_where_stopped_short"))
    return True


def last_error_detail(evs):
    """The text of the last fatal error: it is what says what to do next."""
    for ev in reversed(evs or []):
        if ev.get("kind") not in ("ConversationErrorEvent", "ServerErrorEvent"):
            continue
        for field in ("detail", "error", "message", "content"):
            value = ev.get(field)
            if isinstance(value, str) and value.strip():
                return value
    return ""


def condense_now(cid):
    """Condense the history by hand: the same thing the button in the interface does."""
    r = requests.post(_backend.api_base() + "/conversations/%s/condense" % cid,
                      headers=_canvas.oh_headers(), json={}, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError("%s %s" % (r.status_code, r.text[:120]))
    return True


def guard_missing(cid):
    """"" when the room carries a pre_tool_use guard (or cannot be read - the hand-off itself fails then), else why not.

    The canvas takes `hook_config` only in the create body, and a room made without it has no
    `deny-shared-checkout-writes` and no `deny-git-writes`: its file editor can write straight into the project's main
    tree. `GET /conversations/<id>` answers the room's live state, which is filled from the first message on - every
    room a hand-off goes to has had one (measured 2026-10-04: running and paused guarded rooms answer a 370-character
    config, decbf9ea answers None). decbf9ea was made on 2026-09-22, before the panel's dispatch sent a guard, and on
    2026-09-29 a review round written into it landed in vicus's main tree and blocked three rooms' merges for five days.
    """
    if not _backend.is_canvas():
        return ""
    try:
        state = _canvas.oh_get("/conversations/%s" % cid) or {}
    except Exception:                                             # noqa: BLE001 - gone or unreachable: not this check's case
        return ""
    config = state.get("hook_config")
    if isinstance(config, dict) and config.get("pre_tool_use"):
        return ""
    return _i18n.t("room.guard_missing")


def conversation_model(cid):
    path = "/conversations/%s" % cid
    try:
        llm = ((_canvas.oh_get(path) or {}).get("agent") or {}).get("llm") or {}
    except Exception as e:
        _common.log("model read:", str(e)[:120])
        return ""
    return str(llm.get("model") or "").split("/")[-1]


# rig-core-2026-09-29-step-10: this module now owns `conversation_gone` outright, so it registers
# itself as `common.hooks`' `on_conversation_gone` handler at import time - `bridge.py`'s own
# registration line (step 07) is deleted in the same commit, since a second registration here would
# just overwrite it with the identical function every time both happen to import in one process.
_hooks.set_on_conversation_gone(conversation_gone)


# Conversations that no longer exist: so as not to ask for their events forever and write about it every minute.
_GONE_TOLD = set()


# -- tables and state this module reads, moved here from bridge.py
_DEGENERATE = {"{}", "[]", "{ }", "[ ]", "null", "none", "{}.", "()"}
LOOP_CLASSES = (
    (r"command not found", "no_command"),
    (r"Extra inputs are not permitted|validation error|Error validating tool", "bad_args"),
    (r"No replacement was performed", "no_replacement"),
    (r"Invalid `path` parameter|Invalid path parameter", "bad_path"),
    (r"Permission denied", "denied"),
    (r"No such file or directory", "missing"),
    # anything that reads like a failure but matches no class above: better a general answer about
    # tools failing than the wrong specific one about identical output
    (r"(?i)\b(error|failed|failure|timed? ?out|timeout|refused|unavailable|exception|traceback"
     r"|not permitted|cannot|could not|unable to)\b", "tool_error"),
)
__all__ = ['_SPOKEN', 'max_steps_stop', 'is_panel_room', 'tag_panel_lineage', 'mark_spoken', 'spoke_recently', '_GONE_TOLD', '_last_user_stamp_uncached', '_looks_failed', 'condense_now', 'own_interrupt_of', 'sweep_interrupted_pause', 'conversation_calls', 'room_ok_calls', 'stamp_ok_calls', 'stamp_served_models', 'backfill_ok_calls', 'conversation_gone', 'conversation_model', 'degenerate_answer', 'deliver_review', 'done_then_interrupted', 'fatal_stop', 'inject', 'last_agent_text', 'last_error_detail', 'last_user_stamp', 'mark_finish', 'observation_text', 'push_goal', 'report_sandbox', 'reported_finish', 'resume_or_push', 'stop_conversation', 'wrote_files', '_DEGENERATE', 'LOOP_CLASSES']
