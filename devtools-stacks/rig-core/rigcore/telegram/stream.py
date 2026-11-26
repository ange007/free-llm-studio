"""`rigcore.telegram.stream` - what an agent's events look like in the chat.

`render` turns one event into a labelled line; the answer being typed is a placeholder message (`stream_apply`, `stream_expire`,
`stream_finish`); the tool calls and thoughts of a stretch of work are one self-editing card (`tools_*`, `progress_*`) that
freezes when the agent speaks (`tools_clear`); the agent's task list is posted when it changes (`tasks_apply`).

Layer 12, the Telegram package. The modules below it reach `tools_apply`, `tools_forget` and `tools_clear` through
`rigcore.notify.transport()`.
"""
import json
import re
import time

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import notify as _notify
from rigcore import room as _room
import rigcore.telegram.transport as _transport


_STREAM = {}          # binding key -> {"msg": id, "text": str, "at": float}


def stream_apply(key, chat_id, thread, evs):
    """Show the answer as it is written. Returns the deltas consumed."""
    if not _config.STREAM:
        return 0
    deltas = [e for e in evs if e.get("kind") == "StreamingDeltaEvent"]
    if not deltas:
        return 0
    st = _STREAM.setdefault(key, {"msg": None, "text": "", "at": 0.0})
    for e in deltas:
        st["text"] += _canvas.delta_text(e)
    if len(st["text"]) > 20000:
        st["text"] = st["text"][-20000:]
    body = _i18n.t("tg.stream.typing") + _common.NL + _common.NL + st["text"][-3000:]
    now = time.time()
    if st["msg"] is None:
        params = dict(chat_id=chat_id, text=body, disable_notification=True)
        r = _transport.tg("sendMessage", thread=thread, **params)
        st["msg"] = ((r.get("result") or {}).get("message_id"))
        st["at"] = now
    elif now - st["at"] >= _config.STREAM_EDIT_SECONDS:
        # editing more often than this earns a rate limit and no benefit
        _transport.tg("editMessageText", chat_id=chat_id, message_id=st["msg"], text=body)
        st["at"] = now
    return len(deltas)


_TOOLS = {}           # binding key -> {"msg": id, "count": int, "last": str, "at": float}


def tools_state(key):
    """The current action card for this topic, restored across a restart.

    Kept in the state file rather than only in memory: a restart used to orphan the card and start a
    new one, which reads as noise — the card is supposed to rotate when the agent speaks, not when the
    bridge is restarted.
    """
    st = _TOOLS.get(key)
    if st is not None:
        return st
    saved = ((_state.STATE.get("tool_bubbles") or {}).get(key) or {}).copy()
    st = {"msg": saved.get("msg"), "count": saved.get("count") or 0,
          "trail": list(saved.get("trail") or []), "at": 0.0}
    _TOOLS[key] = st
    return st


def tools_save(key, st):
    with _state.LOCK:
        _state.STATE.setdefault("tool_bubbles", {})[key] = {
            "msg": st.get("msg"), "count": st.get("count") or 0,
            "trail": (st.get("trail") or [])[-40:]}
        _state.save_state(_state.STATE)


def tools_forget(key):
    with _state.LOCK:
        if (_state.STATE.get("tool_bubbles") or {}).pop(key, None) is not None:
            _state.save_state(_state.STATE)


def tools_apply(key, chat_id, thread, events, label=None):
    """Keep one bubble with a readable trail of what the agent did, not just a count."""
    label = label or _i18n.t("tg.stream.actions_label")
    # The time of each action is in the line itself: a card is edited, and Telegram forever shows its creation time.
    lines = []
    for event in events:
        summary = _canvas.tool_summary(event)
        if not summary:
            continue
        moment = _text.local_hm(event.get("timestamp"))
        lines.append(("%s %s" % (moment, summary)).strip() if moment else summary)
    if not lines:
        return 0
    st = tools_state(key)
    for line in lines:
        # a tool called twice in a row on the same thing is one fact, not two
        if st["trail"] and st["trail"][-1] == line:
            continue
        st["trail"].append(line)
    st["count"] += len(lines)
    shown = st["trail"][-_config.TOOL_TRAIL:]
    more = len(st["trail"]) - len(shown)
    body = (_i18n.t("tg.stream.tools_head", label=label, count=st["count"], time=_text.local_hm()) + _common.NL
            + _common.NL.join("• " + s for s in shown))
    if more > 0:
        body = body.replace("),", _i18n.t("tg.stream.earlier_inline", n=more), 1)
    now = time.time()
    if st["msg"] is None:
        params = dict(chat_id=chat_id, text=body, disable_notification=True)
        r = _transport.tg("sendMessage", thread=thread, **params)
        st["msg"] = ((r.get("result") or {}).get("message_id"))
        st["at"] = now
        tools_save(key, st)
    elif now - st["at"] >= _config.TOOL_EDIT_SECONDS:
        d = _transport.tg("editMessageText", chat_id=chat_id, message_id=st["msg"], text=body)
        st["at"] = now
        if not d.get("ok") and DEAD_MESSAGE.search(str(d.get("description") or "")):
            # the card was deleted in the chat: start a new one instead of editing a ghost
            st["msg"] = None
        tools_save(key, st)
    return len(lines)


def progress_body(st):
    """The card: what happened in this segment, in order, thoughts included."""
    trail = st.get("trail") or []
    shown = trail[-_config.TOOL_TRAIL:]
    more = len(trail) - len(shown)
    lines = [s if s.startswith("💭") else "• " + s for s in shown]
    if not lines:
        return ""
    # Telegram caps a message, and full narration lines can be long: drop from the top rather than
    # mangle the newest line, which is the one being read right now
    while len(lines) > 1 and sum(len(x) + 1 for x in lines) > _config.CARD_CHARS:
        lines.pop(0)
    head = _i18n.t("tg.stream.progress_head", count=st.get("count") or 0,
                   more="" if not more else _i18n.t("tg.stream.earlier", n=more), time=_text.local_hm())
    if not any(not s.startswith("💭") for s in shown):
        head = _i18n.t("tg.stream.thinking_head", time=_text.local_hm())   # nothing has been done in this segment yet
    return head + _common.NL + _common.NL.join(lines)


def tasks_view(evs):
    """The newest task list among these events, rendered, or None."""
    items = []
    for e in evs:
        items = _canvas.tasks_of_event(e) or items
    if not items:
        return None
    done = sum(1 for m, _ in items if m == "✅")
    head = _i18n.t("tg.stream.tasks_head", done=done, total=len(items))
    return head + _common.NL + _common.NL.join("%s %s" % (m, _text.trim_words(t, 140)) for m, t in items[:40])


def tasks_apply(key, chat_id, thread, evs):
    """Post the list when it changes; a repeat of the same list is not news."""
    view = tasks_view(evs)
    if not view:
        return
    if ((_state.STATE.get("task_views") or {}).get(key) or "") == view:
        return
    with _state.LOCK:
        _state.STATE.setdefault("task_views", {})[key] = view
        _state.save_state(_state.STATE)
    # the list closes the current card: it is a message, and order should hold
    tools_clear(key, chat_id)
    _notify.say(chat_id, view, thread=thread)


def progress_apply(key, chat_id, thread, evs, tool_events):
    """Keep one card with what the agent did and thought, in the order it happened.

    A single message is what makes the order truthful: two self-editing bubbles cannot interleave, so
    actions that happened after a thought used to land above it. Thoughts share the trail for the same
    reason — a thought belongs immediately before the actions it explains.
    """
    wanted = {id(e) for e in tool_events}
    entries, done = [], 0
    for ev in evs:
        thought, kind = _canvas.event_thought(ev, with_kind=True)
        thought = " ".join((thought or "").split())
        # The event's time is in the line itself: the bridge edits the card, and Telegram forever shows its
        # creation time, so without this there is no seeing when the agent did something and whether it still moves.
        moment = _text.local_hm(ev.get("timestamp"))
        if thought:
            # narration is written for the reader — it goes through whole; only the internal
            # monologue is capped, and the card's overall size is bounded in progress_body
            body = thought if kind == "narration" else _text.trim_words(thought, _config.THOUGHT_CHARS)
            entries.append("💭 %s %s" % (moment, body) if moment else "💭 " + body)
        if id(ev) in wanted:
            line = _canvas.tool_summary(ev)
            if line:
                entries.append("%s %s" % (moment, line) if moment else line)
                done += 1
    if not entries:
        return 0
    st = tools_state(key)
    for line in entries:
        # the same line twice in a row is one fact, not two
        if st["trail"] and st["trail"][-1] == line:
            continue
        st["trail"].append(line)
    st["count"] = (st.get("count") or 0) + done
    body = progress_body(st)
    now = time.time()
    if st.get("msg") is None:
        params = dict(chat_id=chat_id, text=body, disable_notification=True)
        r = _transport.tg("sendMessage", thread=thread, **params)
        st["msg"] = ((r.get("result") or {}).get("message_id"))
        st["at"] = now
        tools_save(key, st)
    elif now - st.get("at", 0) >= _config.TOOL_EDIT_SECONDS:
        d = _transport.tg("editMessageText", chat_id=chat_id, message_id=st["msg"], text=body)
        st["at"] = now
        if not d.get("ok") and DEAD_MESSAGE.search(str(d.get("description") or "")):
            st["msg"] = None          # deleted in the chat: next action starts a new card
        tools_save(key, st)
    return len(entries)


def tools_clear(key, chat_id, keep_summary=True):
    """The agent spoke: freeze the card as the record of how it got there.

    The thought goes: it was the agent's state a moment ago, and the answer supersedes it. The trail
    of actions stays, because that is what makes the answer checkable.
    """
    st = _TOOLS.pop(key, None)
    tools_forget(key)
    if not st or not st.get("msg"):
        return
    if keep_summary and st.get("count"):
        _transport.tg("editMessageText", chat_id=chat_id, message_id=st["msg"], text=progress_body(st))
    else:
        _transport.tg("deleteMessage", chat_id=chat_id, message_id=st["msg"])


def stream_expire(key, chat_id):
    """Retire a placeholder that stopped receiving deltas.

    Without this a half-typed answer stays on screen indefinitely whenever the final
    MessageEvent never arrives — a crash, an interrupt, a condensation.
    """
    st = _STREAM.get(key)
    if not st or not st.get("msg"):
        return
    if time.time() - st.get("at", 0) < _config.STREAM_STALE_SECONDS:
        return
    text = (st.get("text") or "").strip()
    if text:
        _transport.tg("editMessageText", chat_id=chat_id, message_id=st["msg"],
           text=_i18n.t("tg.stream.agent_head") + _common.NL + _common.NL + text[-3000:])
    else:
        _transport.tg("deleteMessage", chat_id=chat_id, message_id=st["msg"])
    _STREAM.pop(key, None)


def stream_finish(key, chat_id):
    """Drop the placeholder once the real message has been posted."""
    st = _STREAM.pop(key, None)
    if st and st.get("msg"):
        _transport.tg("deleteMessage", chat_id=chat_id, message_id=st["msg"])


def render(ev):
    """One event -> a labelled line, or None to skip.

    The label matters: a conversation can be driven from the web UI and from Telegram at
    the same time, and without knowing who said what it reads as the agent talking to
    itself."""
    kind = ev.get("kind")
    src = ev.get("source")
    if kind == "StreamingDeltaEvent":
        return None      # handled by the streaming placeholder, not as a line

    if kind == "MessageEvent":
        text = _canvas.message_text(ev)
        msg = ev.get("llm_message") or {}
        think = (msg.get("reasoning_content") or "").strip()
        if src == "user":
            # We do not retell our own message: it is already in the chat above. Instead a short receipt, so that
            # it is visible the conversation took it. What was written in the web interface arrives in full —
            # otherwise there is nowhere to see it.
            if text and _canvas.is_own_echo(text):
                return _i18n.t("tg.stream.received")
            return (_i18n.t("tg.stream.you_at", time=_text.local_hm(ev.get("timestamp"))) + _common.NL + text) if text else None
        if src == "agent":
            parts = []
            if text and _room.degenerate_answer(text):
                # Ask for the summary rather than forwarding a non-answer; the work itself is already on disk.
                return (_i18n.t("tg.stream.empty_final", preview=repr(text.strip()[:20])) + _common.NL
                        + _i18n.t("tg.stream.empty_final_ask"))
            if text:
                crit = ev.get("critic_result")
                suffix = ""
                if isinstance(crit, dict) and crit.get("score") is not None:
                    suffix = _common.NL + _i18n.t("tg.stream.critic", score=crit.get("score"))
                parts.append(_i18n.t("tg.stream.agent_at", time=_text.local_hm(ev.get("timestamp"))) + _common.NL + text + suffix)
            elif think:
                # nothing said out loud, so the thinking is all there is to show
                parts.append(_i18n.t("tg.stream.thoughts", text=re.sub(r"\s+", " ", think)[:600]))
            return (_common.NL + _common.NL).join(parts) if parts else None
        return ("· %s: %s" % (src, text)) if text else None

    # the agent ends a task through the `finish` tool and its summary rides along in that action —
    # rendering it as a tool line hid the answer among progress noise
    tool = (ev.get("tool_name") or (ev.get("action") or {}).get("kind") or "").lower()
    if kind == "ActionEvent" and tool.startswith("finish"):
        action = ev.get("action") or {}
        text = (action.get("message") or action.get("final_thought")
                or action.get("summary") or "").strip()
        return (_i18n.t("tg.stream.agent_head") + _common.NL + text) if text else None
    if kind in ("ObservationEvent", "UserRejectObservation") and tool.startswith("finish"):
        return None      # the observation repeats the summary verbatim

    if kind == "ActionEvent":
        name = ev.get("tool_name") or (ev.get("action") or {}).get("kind") or _i18n.t("tg.stream.action_default")
        args = ev.get("arguments") or (ev.get("action") or {}) or {}
        brief = ""
        if isinstance(args, dict):
            for key in ("command", "path", "file_path", "url", "query", "content"):
                if args.get(key):
                    brief = str(args[key])
                    break
        brief = re.sub(r"\s+", " ", brief)[:220]
        return _i18n.t("tg.stream.tool_line", name=name, brief=(": " + brief) if brief else "")

    if kind in ("ObservationEvent", "UserRejectObservation"):
        # an explicit flag beats guessing; several tools set one
        flagged = bool(ev.get("error")) or ev.get("is_error") is True
        if ev.get("exit_code") not in (None, 0):
            flagged = True
        text = ""
        for key in ("content", "output", "text", "message", "stdout", "stderr"):
            v = ev.get(key)
            if isinstance(v, str) and v.strip():
                text = v
                break
        if not text:
            obs = ev.get("observation")
            if isinstance(obs, dict):
                for key in ("content", "output", "text", "stdout", "stderr"):
                    v = obs.get(key)
                    if isinstance(v, str) and v.strip():
                        text = v
                        break
        # match the message, not the field names around it
        if not flagged and text:
            flagged = bool(re.search(
                r"Traceback|DENIED|Permission denied|No such file|command not found|"
                r"FAILED|Fatal error|Uncaught|SyntaxError|ERROR:", text))
        if kind == "UserRejectObservation":
            flagged = True
            # A refusal carries its reason in `rejection_reason`; `content` stays empty, which is why this used
            # to render as "result: (no text)" while the agent was reading a full explanation.
            reason = ev.get("rejection_reason") or ""
            if not isinstance(reason, str):
                reason = str(reason)
            if reason.strip():
                who = ev.get("rejection_source") or "?"
                tool = ev.get("tool_name") or _i18n.t("tg.stream.tool_default")
                return _i18n.t("tg.stream.rejected", who=_i18n.t("tg.stream.hook") if who == "hook" else who, tool=tool,
                               reason=re.sub(r"\s+", " ", reason)[:700])
        if not flagged:
            return None      # successful tool output belongs in the web UI
        if not (text or "").strip():
            return None      # a flag without text says nothing - silence beats "(no text)"
        return _i18n.t("tg.stream.result", text=re.sub(r"\s+", " ", text)[:600])

    if kind in ("AgentErrorEvent", "ConversationErrorEvent", "ServerErrorEvent"):
        for key in ("error", "message", "detail", "content"):
            v = ev.get(key)
            if isinstance(v, str) and v.strip():
                return _i18n.t("tg.stream.error", kind=kind, text=v[:900])
        return _i18n.t("tg.stream.error", kind=kind, text=json.dumps(ev, ensure_ascii=False)[:900])

    if kind == "CondensationSummaryEvent":
        return _i18n.t("tg.stream.condensed")
    if kind == "PauseEvent":
        return _i18n.t("tg.stream.paused")
    if kind == "InterruptEvent":
        return _i18n.t("tg.stream.interrupted")
    return None


DEAD_MESSAGE = re.compile(r"message to edit not found|MESSAGE_ID_INVALID"
                          r"|message can't be edited", re.I)


def _trail_block(lines, limit=None, began=None, ended=None):
    """A run of tool calls as one readable block: what was done, oldest first, and when.

    Without a time such a block reads as "just now" even a day later — and that is exactly the form in which it
    is seen in the history sync.
    """
    limit = limit or _config.TOOL_TRAIL
    shown = lines[-limit:]
    span = ""
    if began:
        span = ", %s" % _text.local_hm(began)
        if ended and _text.local_hm(ended) != _text.local_hm(began):
            span += "-%s" % _text.local_hm(ended)
    head = _i18n.t("tg.stream.trail_head", count=len(lines), span=span,
                   last="" if len(shown) == len(lines) else _i18n.t("tg.stream.trail_last", n=len(shown)))
    return head + _common.NL + _common.NL.join("• " + s for s in shown)


def history_lines(cid, count=None):
    """Rendered transcript, oldest first. count=None means everything available.

    Includes the `finish` actions: that is where this agent puts its result, so a transcript without them
    shows a task with no answer. Runs of tool calls between messages are collapsed into one line — a
    transcript is for reading.
    """
    out = []
    pending_tools = []
    pending_from = pending_to = None
    for e in _canvas.fetch_events(cid, kinds=["MessageEvent", "ActionEvent"]):
        kind = e.get("kind")
        tool = (e.get("tool_name") or (e.get("action") or {}).get("kind") or "").lower()
        if kind == "ActionEvent":
            if tool.startswith("finish"):
                action = e.get("action") or {}
                text = (action.get("message") or action.get("final_thought")
                        or action.get("summary") or "").strip()
                if pending_tools:
                    out.append(_trail_block(pending_tools, began=pending_from,
                                            ended=pending_to))
                    pending_tools = []
                    pending_from = pending_to = None
                if text:
                    out.append(_i18n.t("tg.stream.agent_at", time=_text.local_hm(e.get("timestamp"))) + _common.NL + text)
            else:
                summary = _canvas.tool_summary(e)
                if summary and (not pending_tools or pending_tools[-1] != summary):
                    pending_tools.append(summary)
                    if not pending_from:
                        pending_from = e.get("timestamp")
                    pending_to = e.get("timestamp")
            continue
        text = _canvas.message_text(e)
        if not text:
            continue
        if pending_tools:
            out.append(_trail_block(pending_tools, began=pending_from, ended=pending_to))
            pending_tools = []
            pending_from = pending_to = None
        who = {"agent": _i18n.t("tg.stream.who_agent"), "user": _i18n.t("tg.stream.who_user")}.get(
            e.get("source"), "· " + str(e.get("source")))
        out.append("%s:%s%s" % (who, _common.NL, text))
    if pending_tools:
        out.append(_trail_block(pending_tools, began=pending_from, ended=pending_to))
    if count:
        out = out[-count:]
    return out


def dump_history(chat_id, cid, count, thread=None):
    """Send the transcript in as few messages as possible.

    One Telegram message per entry hits the group rate limit on any real conversation,
    so entries are glued together up to the size limit instead."""
    lines = history_lines(cid, count)
    if not lines:
        _notify.say(chat_id, _i18n.t("tg.stream.no_messages"), thread=thread)
        return 0
    total = len(history_lines(cid))
    header = _i18n.t("tg.stream.history_header", last="" if len(lines) == total else _i18n.t("tg.stream.history_last", n=len(lines)), total=total)
    blocks, cur = [], header
    for line in lines:
        candidate = cur + _common.NL + _common.NL + line if cur else line
        if len(candidate) > _notify.TG_LIMIT - 200:
            blocks.append(cur)
            cur = line
        else:
            cur = candidate
    if cur:
        blocks.append(cur)
    for i, b in enumerate(blocks):
        _notify.say(chat_id, b, quiet=True, thread=thread)
        if i < len(blocks) - 1:
            time.sleep(1.2)      # stay under the group rate limit
    return len(lines)


__all__ = ['DEAD_MESSAGE', '_STREAM', '_TOOLS', '_trail_block', 'dump_history', 'history_lines', 'progress_apply', 'progress_body', 'render', 'stream_apply', 'stream_expire', 'stream_finish', 'tasks_apply', 'tasks_view', 'tools_apply', 'tools_clear', 'tools_forget', 'tools_save', 'tools_state']
