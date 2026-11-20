"""`rigcore.supervise.nudges` - what the rig says to a running room: the `nudge_*` messages, the language
rule, the hints (batching, re-reading, announced-and-stopped) and the helpers that read a room's events
for them. `gate_caller()` files a notice under "rooms" by the `nudge_` prefix of the speaking function,
so none of these is renamed. Design section 3.1, step 15."""
import hashlib
import re
import time
from datetime import datetime

import requests

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.actionbudget as _actions
import rigcore.common.backend as _backend
import rigcore.common.budget as _budget
import rigcore.common.calltext as _calltext
import rigcore.common.config as _config
import rigcore.common.hoststop as _hoststop
import rigcore.common.i18n as _i18n
import rigcore.common.prompts as _prompts
import rigcore.common.state as _state
import rigcore.common.summarycheck as _summary
import rigcore.common.teststretch as _stretch
import rigcore.common.text as _text
import rigcore.gate.check as _check
import rigcore.review.brief as _revbrief
from rigcore import dispatch as _dispatch
from rigcore import git as _git
from rigcore import handover as _handover
from rigcore import lanes as _lanes
from rigcore import notify as _notify
from rigcore import records as _records
from rigcore import room as _room


def repeated_action(evs, need=3):
    """The action a stuck conversation keeps repeating, if it is repeating one.

    A "stuck" status on its own leaves the user guessing what to say; the repeated command is the one
    piece of information that makes the next message obvious.
    """
    lines = [_canvas.tool_summary(e) for e in (evs or [])
             if e.get("kind") == "ActionEvent"
             and not (e.get("tool_name") or "").startswith("finish")]
    lines = [x for x in lines if x]
    if len(lines) < need:
        return None
    last = lines[-1]
    return last if lines[-need:].count(last) >= need else None


def event_age(timestamp):
    """Seconds since an event timestamp, or None if it cannot be read - with the time the host was down taken out
    (`common.hoststop.quiet_age`): the stall guard and every nudge read silence through this, and down time is not silence.

    The server writes naive UTC, so it is compared against UTC — a local clock would put every event
    in the future here and make every conversation look freshly alive.
    """
    if not timestamp:
        return None
    try:
        ts = str(timestamp).replace("Z", "").split("+")[0]
        when = datetime.strptime(ts[:26], "%Y-%m-%dT%H:%M:%S.%f" if "." in ts else "%Y-%m-%dT%H:%M:%S")
    except Exception:
        return None
    age = max(0.0, (datetime.utcnow() - when).total_seconds())
    now = time.time()
    return _hoststop.quiet_age(now - age, now)


def stuck_nudges(key, window=None):
    """Recent automatic nudges for this topic, oldest first, older ones dropped."""
    window = window or _config.STUCK_WINDOW
    now = time.time()
    kept = [t for t in ((_state.STATE.get("stuck_nudges") or {}).get(key) or []) if now - t < window]
    return kept


def record_nudge(key, kept):
    with _state.LOCK:
        _state.STATE.setdefault("stuck_nudges", {})[key] = kept + [time.time()]
        _state.save_state(_state.STATE)


def note_progress(key, cid, chat_id, thread, evs):
    """A nudge that worked stops counting, and an escalated tier goes back to what it was."""
    had_nudges = bool((_state.STATE.get("stuck_nudges") or {}).get(key))
    pending_revert = (_state.STATE.get("escalations") or {}).get(key)
    if not had_nudges and not pending_revert:
        return
    spoke = False
    for e in evs:
        if e.get("kind") == "MessageEvent" and e.get("source") == "agent" and _canvas.message_text(e).strip():
            spoke = True
            break
        if e.get("kind") == "ActionEvent" and (e.get("tool_name") or "").startswith("finish"):
            spoke = True
            break
    distinct = len({s for s in (_canvas.tool_summary(e) for e in evs
                               if e.get("kind") == "ActionEvent") if s})
    if not (spoke or distinct >= 8):
        return
    if had_nudges:
        with _state.LOCK:
            (_state.STATE.get("stuck_nudges") or {}).pop(key, None)
            _state.save_state(_state.STATE)
        _common.log("вийшов з циклу —", key, "рахунок спроб скинуто")
    if pending_revert:
        revert_escalation(key, cid, chat_id, thread)


_READ_CMD = re.compile(r"^(cat|head|tail|sed -n|ls|wc|stat|file)\b")


def _lone_read(cmd):
    """A read that fetched exactly one thing, when it could have carried the rest along."""
    return bool(_READ_CMD.match(cmd)) and not any(s in cmd for s in ("&&", ";", "|"))


def batching_hint(key, cid, chat_id, thread, evs):
    """Say once, live, when reads keep going out one per call — 62k tokens each, measured.

    Density over a rolling window rather than a run: on the conversation that provoked this, the longest
    run of lone reads was 7 but 10 of 12 consecutive commands were lone reads. The window is kept in stage
    state because each poll cycle only brings the events that are new since the last one.
    """
    st = _records._stage(key)
    flags = str(st.get("read_flags") or "")
    for e in (evs or []):
        if e.get("kind") != "ActionEvent" or (e.get("tool_name") or "") != "terminal":
            continue
        cmd = " ".join(str((e.get("action") or {}).get("command") or "").split())
        if cmd:
            flags += "1" if _lone_read(cmd) else "0"
    flags = flags[-40:]
    if flags != str(st.get("read_flags") or ""):
        _records._set_stage(key, read_flags=flags)
    if not hint_due(key, cid, "batch_hinted"):
        return False
    window = flags[-_config.BATCH_WINDOW:]
    lone = window.count("1")
    if len(window) < _config.BATCH_WINDOW or lone < _config.BATCH_HINT_AT:
        return False
    if not _room.inject(key, cid, _i18n.tr("batch_hint", len(window), lone)):
        return False
    hint_spent(key, cid, "batch_hinted")
    _notify.say(chat_id, "📦 Підказав групувати читання — %d із %d останніх команд були одиночними."
        % (lone, len(window)), thread=thread)
    return True


# "Let me…", "I'll…", "Now I will…" — an intention stated to the user instead of a tool call.
_ANNOUNCED = re.compile(
    r"(?i)\b(let me\b|let\'s\b|i\'ll\b|i will\b|i\'m going to\b|now i\b|next,? i\b"
    r"|зараз я\b|далі я\b|я зараз\b|давай(те)? (я|додам|зробимо)\b|спробую\b)")
# a result, not a plan: these end a turn legitimately
_REPORTED = re.compile(
    r"(?i)(готово|зроблено|виправлено|усе на місці|підсумок|summary|done\b|fixed\b|completed\b|\?\s*$)")


def announced_and_stopped(evs):
    """The last word from the agent promises an action that never came. Returns the text, or ''."""
    last_msg, saw_finish = "", False
    for e in evs or []:
        kind = e.get("kind")
        if kind == "ActionEvent" and (e.get("tool_name") or "").startswith("finish"):
            saw_finish = True
        if kind == "MessageEvent" and e.get("source") == "agent":
            text = _canvas.message_text(e) or ""
            if text.strip():
                last_msg = text
                saw_finish = False        # a message after finish is the summary, not an announcement
    if not last_msg or saw_finish:
        return ""
    tail = " ".join(last_msg.split())[-400:]
    if _REPORTED.search(tail):
        return ""
    if _ANNOUNCED.search(tail):
        return tail
    # Cut off in the middle of a sentence: no closing punctuation, and the last token is a bare word or an
    # unclosed quote. A provider that ends a stream early leaves exactly this, and the SDK cannot tell it
    # from the agent choosing to speak, so the conversation closes on half a thought.
    stripped = tail.rstrip()
    if stripped and stripped[-1] not in ".!?…:»\"')]}" and len(stripped.split()) > 3:
        return "(обірвано) " + stripped[-160:]
    return ""


def interrupted_by_infra(evs):
    """True when the run ended at a pause or interrupt with no work after it.

    A server restart pauses and interrupts every running conversation, and the SDK marks both as coming from
    the user. So the shape is what identifies it: the last events are the stop itself, with no action, no
    message and no finish following.
    """
    tail = [e for e in (evs or [])[-8:]]
    if not tail:
        return False
    stopped_at = None
    for i, e in enumerate(tail):
        if str(e.get("kind")) in ("PauseEvent", "InterruptEvent"):
            stopped_at = i
    if stopped_at is None:
        return False
    for e in tail[stopped_at + 1:]:
        kind = str(e.get("kind"))
        if kind in ("ActionEvent", "MessageEvent"):
            return False          # something happened afterwards: it was not the end
    return True


def last_user_instruction(evs):
    """The newest thing the user actually asked for, with the bridge's own injections skipped.

    The bridge writes into conversations as well — plan reminders, stall nudges, context prefixes — and
    restating one of those as «the goal» would be worse than saying nothing.
    """
    for event in reversed(evs or []):
        if str(event.get("kind")) != "MessageEvent" or event.get("source") != "user":
            continue
        text = (_canvas.message_text(event) or "").strip()
        if not text:
            continue
        if text.startswith(("Твоя попередня відповідь", "План збережено", "Роботу перервано",
                            "Розмову перервав")):
            continue
        return text
    return ""


_CONTINUATION = ('так', 'ні', 'продовж', 'давай далі', 'а чому', 'а що', 'далі', 'ок', 'добре', 'зроби це', 'почни', 'починай', 'виправ це', 'перевір це', 'покажи', 'детальніше', 'чому', 'як')


def looks_like_new_task(key, text):
    """Whether this message reads as a new assignment rather than a reply about the current one."""
    body = (text or "").strip()
    if len(body) < 120:
        return False                                  # short messages are answers, corrections, nudges
    low = body.lower()
    if low.startswith(_CONTINUATION):
        return False
    stage = _records._stage(key)
    if not (stage.get("task_text") or "").strip():
        return False                                  # nothing declared, nothing to conflict with
    return stage.get("new_task_hinted") != low[:60]


# A new task on top of another task's history is how «the agent went back to old work» happens. Thirty thousand
# is half the compaction budget: below it there is room for both, above it the old task crowds out the new one.
NEW_TASK_CONDENSE_AT = 30000


def turn_tokens(cid):
    """Size of the most recent request, as the server counted it. 0 when unknown."""
    for c in _canvas.conversations(20):
        if (c.get("id") or "") != cid:
            continue
        metrics = ((c.get("stats") or {}).get("usage_to_metrics") or {}).get("default") or {}
        usage = metrics.get("accumulated_token_usage") or {}
        try:
            return int(usage.get("per_turn_token") or 0)
        except (TypeError, ValueError):
            return 0
    return 0


def condense_for_new_task(key, cid, chat_id, thread, text):
    """Compact before a new instruction, when the history is heavy and the conversation is not mid-step."""
    body = (text or "").strip().lower()
    if body.startswith(_CONTINUATION):
        return False
    status = str(_canvas.conversation_status(cid) or "").lower()
    if status in ("running", "working", "waiting_for_confirmation"):
        return False                                  # mid-step: the work in progress is what would be lost
    if status in ("error", "stuck"):
        # A broken history must not be condensed: conversation 7414fc57 died on a 429 with an unclosed tool
        # call, the condensation removed its result — and every attempt to continue failed with a KeyError on
        # the same id. To condense that is to make it unrecoverable.
        return False
    size = turn_tokens(cid)
    if size < NEW_TASK_CONDENSE_AT:
        return False
    try:
        r = requests.post(_backend.api_base() + "/conversations/%s/condense" % cid,
                          headers=_canvas.oh_headers(), timeout=120)
        if r.status_code >= 300:
            _common.log("auto-condense:", "%s %s" % (r.status_code, r.text[:120]))
            return False
    except Exception as e:                             # noqa: BLE001 - reported, never blocks the message
        _common.log("auto-condense:", str(e)[:120])
        return False
    _records._set_stage(key, reread_told="", goal_pin_at="", user_notes=[])
    _notify.say2(chat_id, thread,
         "Стиснув історію перед новою задачею: у запиті тягнулося %d токенів попередньої роботи, "
         "і вони коштували б грошей у кожному кроці." % size)
    return True


NOTES_MIN_CALLS = 15          # коротка задача нічого не дізнається — нема про що писати


def _edited_paths(evs):
    """Paths this conversation wrote to, from its own action events."""
    touched = []
    for event in evs or []:
        if str(event.get("kind")) != "ActionEvent":
            continue
        if "file_editor" not in str(event.get("tool_name") or ""):
            continue
        action = event.get("action") or {}
        command = str(action.get("command") or "")
        if command in ("view", "undo_edit"):
            continue
        path = str(action.get("path") or "")
        if path:
            touched.append(path)
    return touched


def _called_tool(evs, needle):
    for event in evs or []:
        if str(event.get("kind")) != "ActionEvent":
            continue
        if needle in str(event.get("tool_name") or ""):
            return True
    return False


def nudge_stale_build(key, cid, chat_id, thread, projects, evs):
    """Ask for a build when this conversation changed resources and the bundle is older. True when asked."""
    stage = _records._stage(key)
    if stage.get("build_asked"):
        return False
    touched = [p for p in _edited_paths(evs) if "/resources/" in p]
    if not touched:
        return False
    if _called_tool(evs, "run_npm_script"):
        return False                                  # збірку вже запускали в цій розмові
    stale = [(name, _records.published_facts(name)) for name in projects or []]
    behind = [(name, facts) for name, facts in stale if facts.get("build_stale")]
    if not behind:
        return False
    _records._set_stage(key, build_asked="1")
    name, facts = behind[0]
    text = _i18n.tr("stale_build", name, facts.get("newest_resource") or "?", facts.get("seconds_behind") or 0,
              _records.project_leaf(name), str(cid)[:8])
    return bool(_room.inject(key, cid, text))


def nudge_test_stretch(key, cid, chat_id, thread, fresh):
    """Ask a task room to run its check when it has edited and then taken as many actions without one as merged rooms needed (`common.teststretch`;
    the limit is `handover.stretch_limit`, read from the goal records). It counts the fresh events into the room's stretch (kept in its stage), stamps the
    longest stretch on the goal record (what the limit is read from), and when the current stretch reaches the limit says so once - naming the test tool of
    the room's own check (`prompts.check_tools`) - then again only after another limit's worth of actions. True when it asked. A nudge that could not speak
    (`room.inject`'s cool-down) is tried again on the next cycle."""
    before = _records._stage(key).get("stretch")
    state = _stretch.advance(before, fresh)
    if state != before:
        _records._set_stage(key, stretch=state)
        if state["longest"] != int((before or {}).get("longest") or 0):
            _records.update_goal(cid, lambda row: row.update({_stretch.KEY: state["longest"]}) or row, light=True)
    # the limit of the room's own class (`handover.room_class`): read only for a stretch with an edit in it, the one `due` can answer yes for
    if not state.get("edited") or not _stretch.due(state, _handover.stretch_limit(_handover.room_class(cid, _records.recall_goal(cid) or {}))):
        return False
    try:
        tools = _prompts.check_tools(_check.declared_check(cid))
    except Exception:                                            # noqa: BLE001 - a check that cannot be read is named by its DONE WHEN, not guessed
        tools = []
    text = _i18n.tr("test_stretch", state["gap"], ", ".join("`%s`" % t for t in tools) or "the DONE WHEN calls")
    if not _room.inject(key, cid, text):
        return False
    _records._set_stage(key, stretch=dict(state, told=state["told"] + 1))
    _common.log("test stretch:", "%s told at %d actions with no check run" % (str(cid)[:8], state["gap"]))
    return True


def average_step(cid):
    """Cached for 60 s: the average size of a step does not move that fast."""
    return _common.cached("avgstep:" + cid, 60, lambda: _average_step_uncached(cid))


def _average_step_uncached(cid):
    """How many tokens this conversation's request carries, or None when there is nothing to measure.

    This used to divide all input tokens by the number of cost records — and all our models are free, so that
    list is empty, the divisor zero, and the function always returned None. The warning about a heavy context
    fell silent with it: not because the conversations were light (one carried 176k per turn), but because we
    were measuring a field a free route does not fill in.

    `per_turn_token` in the same data is exactly that quantity. The division remains as a fallback.
    """
    try:
        d = _canvas.oh_get("/conversations/%s" % cid) or {}
    except Exception:                                        # noqa: BLE001
        return None
    buckets = ((d.get("stats") or {}).get("usage_to_metrics") or {})
    if not buckets and isinstance(d.get("metrics"), dict):
        # 1.15 moved the same numbers into `metrics` when `stats` is not filled in.
        buckets = {"default": d["metrics"]}
    stats = buckets.get("default") or {}
    usage = stats.get("accumulated_token_usage") or {}
    per_turn = usage.get("per_turn_token") or 0
    if per_turn:
        return float(per_turn)
    prompt = usage.get("prompt_tokens") or 0
    calls = len(stats.get("costs") or []) or int(usage.get("calls") or 0)
    if not calls or not prompt:
        return None
    return prompt / float(calls)


def ask_agent(cid, question):
    """Ask the conversation something without changing its goal.

    A message is a commission: under a goal it competes with the work and may be done instead of it.
    A question leaves the goal untouched.
    """
    # The endpoint answers when the agent answers, so the poller's loop must not wait on it.
    # A timeout here means "delivered, the answer will come as an event", not "it did not work".
    try:
        r = requests.post(_backend.api_base() + "/conversations/%s/ask_agent" % _canvas.events_target(cid),
                          headers=_canvas.oh_headers(), json={"question": question}, timeout=8)
        if r.status_code >= 400:
            _common.log("питання:", "%s %s" % (r.status_code, r.text[:120]))
            return False
        return True
    except requests.exceptions.Timeout:
        return True
    except Exception as e:                                        # noqa: BLE001
        _common.log("питання:", str(e)[:140])
        return False


def nudge_silent_finish(key, cid, chat_id, thread, evs):
    """Finished without a word: ask for the report instead of leaving the user to guess.

    Judged against the newest user message, so an old report does not count for a new task. Asked once per task: the flag
    carries the user-message stamp it was asked about.
    """
    asked_at = ""
    try:
        asked_at = _room.last_user_stamp(cid) or ""
    except Exception:                                        # noqa: BLE001
        return False
    if not asked_at:
        return False
    if _records._stage(key).get("silence_told") == asked_at:
        return False

    said = False
    for event in evs or []:
        if str(event.get("kind")) == "MessageEvent" and event.get("source") == "agent":
            if str(event.get("timestamp") or "") >= asked_at and (_canvas.message_text(event) or "").strip():
                said = True
                break
        # `finish` carries the summary in the action itself — that is a report too, not silence.
        tool = (event.get("tool_name") or (event.get("action") or {}).get("kind") or "").lower()
        if str(event.get("kind")) == "ActionEvent" and tool.startswith("finish"):
            action = event.get("action") or {}
            if str(action.get("message") or action.get("summary") or "").strip():
                said = True
                break
    if said:
        return False

    # As a question, not a commission: under a goal a commission competes with the work and may be done instead of it.
    # Through the one door (`inject`), so it never lands in the same cycle as another hint.
    if not _room.inject(key, cid, _i18n.tr("silent_finish"), via=ask_agent):
        return False
    _records._set_stage(key, silence_told=asked_at)
    return True


def nudge_heavy_context(key, cid, chat_id, thread):
    """Once per conversation, when it is idle: this history has grown expensive to carry.

    Not fired while the agent works — mid-step the user can do nothing about it, and the message would land between a
    tool call and its result. The button uses `/next`, which already knows how to hand the work over.
    """
    if _records._stage(key).get("heavy_told"):
        return False
    size = average_step(cid)
    if not size or size < _config.HEAVY_STEP_TOKENS:
        return False
    _records._set_stage(key, heavy_told="%d" % size)
    _notify.say_kb(chat_id,
           "Контекст цієї розмови важкий: середній запит уже %d тисяч токенів (у свіжої — близько 26).\n"
           "Квоти від цього не страждають, вони рахують запити, а от інструкції модель на такому обсязі "
           "тримає гірше — саме в таких розмовах зʼявлялась англійська й забуті правила.\n\n"
           "Можна передати справи новій розмові: конспект лишається у файлах, контекст починається з чистого."
           % int(size / 1000),
           {"inline_keyboard": [[{"text": "▶️ нова з передачею справ", "callback_data": "heavy:next"},
                                 {"text": "лишити тут", "callback_data": "heavy:stay"}]]},
           thread)
    return True


def nudge_project_notes(key, cid, chat_id, thread, projects):
    """One request for notes when a long task left the manual section untouched. True when asked."""
    stage = _records._stage(key)
    if stage.get("notes_asked"):
        return False
    # A panel task's room may change only its FILES; PROJECT-MAP.md is not one of them.
    if _room.is_panel_room(cid):
        return False
    before = stage.get("notes_at_start") or ""
    if not before or before == "-":
        return False
    if _room.conversation_calls(cid) < NOTES_MIN_CALLS:
        return False
    if _records.map_notes_state(projects) != before:
        return False                                  # уже записано — питати нема про що
    _records._set_stage(key, notes_asked="1")
    text = _i18n.tr("project_notes")
    return bool(_room.inject(key, cid, text))


def handoff_ready(key, cid, chat_id, thread, evs):
    """Start the next conversation once the current one has written its handover. True when it did."""
    stage = _records._stage(key)
    task = (stage.get("next_task") or "").strip()
    asked = str(stage.get("next_asked_at") or "")
    if not task or not asked:
        return False

    handoff = ""
    for event in reversed(evs or []):
        if str(event.get("timestamp") or "") <= asked:
            break
        if str(event.get("kind")) in ("MessageEvent", "ObservationEvent") and event.get("source") != "user":
            text = (_canvas.message_text(event) or "").strip()
            if len(text) > 120:                      # a real handover, not "ok" or a tool acknowledgement
                handoff = text
                break
    if not handoff:
        return False

    opening = _i18n.tr("handoff_opening", task, handoff[:4000])
    try:
        fresh = _dispatch.start_conversation(opening, title=task[:60],
                                   projects=_records.binding_projects(key) or None, topic_by_caller=True)
    except Exception as exc:                          # noqa: BLE001 - reported to the user, not raised
        _common.log("next: %s" % str(exc)[:140])
        return False
    if not fresh:
        return False

    new_thread = _notify.transport().create_topic(chat_id, task[:40]) or thread
    _notify.transport().bind(chat_id, fresh["id"], thread=new_thread, named=True)
    _records.set_binding_projects(_text.bkey(chat_id, new_thread), _records.binding_projects(key) or [])
    _records._set_stage(_text.bkey(chat_id, new_thread), task_text=task)
    _records._set_stage(key, next_task="", next_asked_at="")

    try:
        _canvas.agent_control(cid, "pause")
        _records.note_pause(cid, "next task", "the task moved to a new topic")
    except Exception:                                 # noqa: BLE001 - pausing is a courtesy, not the point
        pass

    _notify.say2(chat_id, thread, "Справи передано. Нове завдання — у топіку «%s», ця розмова на паузі."
         % task[:40])
    _notify.say2(chat_id, new_thread, "Розмова %s. Завдання оголошене, переказ попередньої додано в перше "
         "повідомлення." % fresh["id"][:8])
    return True


RE_READ_AT = 8          # opening the same file this many times is a loop, not thoroughness


def rereading(key, cid, chat_id, thread, evs):
    """Notice a file being opened over and over and say what to do instead. True when it said something."""
    counts = {}
    for event in evs or []:
        if str(event.get("kind")) != "ActionEvent":
            continue
        action = event.get("action") or {}
        if not isinstance(action, dict) or action.get("command") != "view":
            continue
        path = str(action.get("path") or "")
        if path:
            counts[path] = counts.get(path, 0) + 1

    worst = sorted(counts.items(), key=lambda kv: -kv[1])[:3]
    if not worst or worst[0][1] < RE_READ_AT:
        return False

    stage = _records._stage(key)
    told = set((stage.get("reread_told") or "").split("|"))
    fresh_paths = [(p, n) for p, n in worst if p not in told]
    if not fresh_paths:
        return False

    listing = "\n".join(_i18n.tr("reread_item", p, n) for p, n in fresh_paths)
    text = _i18n.tr("rereading_files", listing)
    if not _room.inject(key, cid, text):
        return False

    _records._set_stage(key, reread_told="|".join(list(told | {p for p, _ in fresh_paths})[-20:]))
    _notify.say2(chat_id, thread, "🔁 Розмова перечитувала ті самі файли — підказала винести висновки в план.")
    return True


BUDGET_PROBE_STEPS = 20          # the step limit is read from the canvas once a room has made this many steps, not before


def _step_limit(cid):
    """The room's own step limit (`max_iterations`, set when it was created), or 0 when the canvas cannot say."""
    try:
        return int((_canvas.conversation_details(cid) or {}).get("max_iterations") or 0)
    except Exception:                                            # noqa: BLE001 - an unread limit is "unknown", not a guess
        return 0


ROLE_REVIEWER = "reviewer"       # a reviewer room has no binding: what was said to it is kept on its own goal record, not in a stage


def stage_of(key, cid, role=None):
    """What has been said to this conversation: the binding's stage, or for a reviewer (`ROLE_REVIEWER`) its goal record."""
    return (_records.recall_goal(cid) or {}) if role == ROLE_REVIEWER else _records._stage(key)


def stage_set(key, cid, role=None, **kw):
    """Write what has been said (see `stage_of`)."""
    if role == ROLE_REVIEWER:
        _records.update_goal(cid, lambda row: row.update(kw) or row)
    else:
        _records._set_stage(key, **kw)


def _progress_stamp(cid, fresh, steps):
    """The goal-record stamp for a room's progress in this cycle (`actionbudget.stalled` reads it): `{progress_at: steps}` (and the tree's diff signature) when its
    fresh events hold a green test run of its own, or an edit after which the tree's diff against its base is not what it was at the last progress; `{}` otherwise.
    An unknown diff (`git.diff_signature` None) counts an edit as progress - an unread tree is not "no progress" (`git.room_progress`). The diff is read only in a cycle
    that holds an edit."""
    if _actions.green_run_in(fresh):
        return {_actions.PROGRESS_KEY: steps}
    row = _records.recall_goal(cid) or {}
    if _actions.PROGRESS_KEY not in row:
        # a room this rule sees for the first time (it started before the rule was installed) has no record of its progress: it gets a whole
        # window from now, never a cut on its first look for want of a stamp nobody could have written
        return {_actions.PROGRESS_KEY: steps}
    if not _actions.edit_in(fresh):
        return {}
    sig = _git.diff_signature(cid, _records.row_projects(row))
    if sig is not None and sig == row.get(_actions.PROGRESS_SIG_KEY):
        return {}
    stamp = {_actions.PROGRESS_KEY: steps, _actions.PROGRESS_SIG_KEY: sig}
    if sig is not None and _actions.FIRST_CHANGE_KEY not in row:
        # the room's tree changed for the first time (a diff read, not merely an edit call): the calls it took to get here, once - the commit guard's rungs
        # are read from this stamp over the merged rooms (`handover.no_change_limit`)
        stamp[_actions.FIRST_CHANGE_KEY] = int(steps)
    return stamp


def _subagent_stamp(key, cid, role, stage, fresh):
    """The goal-record stamp of what a task room's sub-agents cost (owner, 2026-11-20): `subagent_calls` - the `task` tool runs so far, kept in the stage
    beside `budget_steps` (each run is still ONE action of `actionbudget.counted_actions`) - and, in a cycle that holds a sub-agent's start or answer,
    `subagent_tokens` from the canvas's own usage of the conversation (`canvas.conversation_cost`: the `task:*` rows; rig-tools/canvas_ui_tool.py bills
    the same calls to the room's key). `{}` when nothing moved; a usage that cannot be read stamps no tokens (the next sub-agent event reads it again)."""
    out = {}
    runs = _actions.subagent_actions(fresh)
    if runs:
        calls = int(stage.get("subagent_calls") or 0) + runs
        stage_set(key, cid, role, subagent_calls=calls)
        out[_actions.SUBAGENT_CALLS_KEY] = calls
    if _actions.subagent_event_in(fresh):
        try:
            used = _actions.subagent_tokens(_canvas.conversation_cost(cid))
        except Exception:                                        # noqa: BLE001 - read again at the next sub-agent event
            used = None
        if used is not None:
            out[_actions.SUBAGENT_TOKENS_KEY] = int(used)
    return out


def nudge_budget(key, cid, chat_id, thread, fresh, role=None):
    """Warn a working room where it stands against its step limit, once at each rung of `BUDGET_RUNGS` (a warning only: the room-ender is the action budget below). True when
    it said something.

    A reviewer (`role=ROLE_REVIEWER`, from `supervise.reviewpace`) is told the same way with its own wording: it has no chain of calls
    and no plan to wrap up, only a verdict to submit with the steps it has left (reviewer 180df90e used 80 of 80 on tests, 2026-10-18).

    Room 902c23b8 ran its 300 steps reading and planning and died at the cap with no source change: nothing in its context carried a
    number. The message is a user message appended at the end of the history (`inject`, the one door), so the prompt prefix the gateway
    caches is untouched; a hook could not do it (the SDK drops what a pre-tool hook prints, and a post-tool hook cannot rewrite an
    observation). Steps are the room's own action events, counted here as they arrive and kept in the stage; the share used is
    of steps/limit. A rung that could not speak (cool-down) is tried again
    on the next cycle; a room that is already past several rungs hears only the highest."""
    rungs = _budget.parse_rungs(_config.BUDGET_RUNGS)          # no rungs (`off`) switches the warnings off, not the action budget below
    reviewer = role == ROLE_REVIEWER
    stage = stage_of(key, cid, role)
    before = int(stage.get("budget_steps") or 0)
    steps = before + _actions.counted_actions(fresh)
    if steps != before:
        stage_set(key, cid, role, budget_steps=steps)
        if not reviewer:
            # The actions are stamped on the goal record (`common.actionbudget` reads them from the merged rooms), and a room past the budget
            # merged rooms needed, with no green run of its head, is ended and its stage handed back to the re-split instead of running to the step limit.
            stamp = {_actions.KEY: steps, **_progress_stamp(cid, fresh, steps)}
            stamp.update(_subagent_stamp(key, cid, role, stage, fresh))
            _records.update_goal(cid, lambda row: row.update(stamp) or row, light=True)
            ended = _handover.end_over_action_budget(cid, _records.recall_goal(cid) or {}, steps)
            if ended:
                _common.log("budget:", "%s %s at %d actions, over the action budget" % (str(cid)[:8], "moved up its ladder" if ended == _handover.SWITCHED else "ended", steps))
                return True
    limit = int(stage.get("budget_limit") or 0)
    if not limit and steps >= BUDGET_PROBE_STEPS:
        limit = _step_limit(cid) or (_config.REVIEW_ITERATIONS if reviewer else 0)
        if limit:
            stage_set(key, cid, role, budget_limit=limit)
    reached = _budget.rung_reached(_budget.share_used(steps, limit), rungs)
    if reached <= int(stage.get("budget_told") or 0):
        return False
    parts = [_i18n.tr("budget_steps", min(steps, limit), limit, max(limit - steps, 0))] if limit else []
    text = _i18n.tr("budget_hint_reviewer", "; ".join(parts), _revbrief.REVIEW_TOOL_NAME) if reviewer \
        else _i18n.tr("budget_hint", "; ".join(parts))
    if not _room.inject(key, cid, text):
        return False
    stage_set(key, cid, role, budget_told=reached)
    # The room was told; the owner is not (2026-10-22, owner: Telegram carries only what needs the owner - "told the reviewer it has
    # used 50% of its steps" asked nothing of them). One log line keeps the trace.
    _common.log("budget:", "%s %s told at %d%% of its steps" % (role or "room", str(cid)[:8], int(100 * rungs[reached - 1])))
    return True


def remember_instruction(key, text):
    """Keep the user's message where compaction cannot reach it — the bridge's own state.

    Five entries, trimmed. The point is to restore the thread of what was asked, not to replay the chat.
    """
    body = " ".join((text or "").split())
    if len(body) < 12:
        return                                     # "так", "ок", "далі" — carry no instruction on their own
    notes = list((_records._stage(key).get("user_notes") or []))
    notes.append(body[:300])
    _records._set_stage(key, user_notes=notes[-5:])


def _plan_items_on_disk(cid, row, task):
    """The open `- [ ]` items of the room's own plan file, [] when there is none or it cannot be read."""
    project = next(iter(_records.row_projects(row) or []), "")
    if not (task and project):
        return []
    path = "%s/%s" % (_records.task_root(cid, project).rstrip("/"), _prompts.plan_path(task))
    text, _err = _records.read_file(cid, path)
    return _summary.open_lines(text)


def condense_gaps(key, cid, evs, last_mark, goal):
    """What the condenser's summary dropped, as the text that gives it back; "" when it dropped nothing.

    The facts come from the room's own records (the task block the rig wrote, its branch, its tracker and plan file),
    never from the summary. What the message already says in `goal` is not said twice. Fails open: a summary that
    cannot be judged is left alone.
    """
    try:
        row = _records.recall_goal(cid) or {}
        block = _check.task_block_for(cid, row)
        items = list(dict.fromkeys(_summary.tracker_items(evs[:last_mark]) + _plan_items_on_disk(cid, row, row.get("task"))))
        facts = _summary.block_facts(block, row.get("branch"), items)
        gone = _summary.lost((evs[last_mark] or {}).get("summary"), facts)
        gone = {k: [v for v in values if v not in goal] for k, values in gone.items()}
        gone = {k: v for k, v in gone.items() if v}
        if not gone:
            return ""
        return _i18n.tr("condense_gaps", _summary.lost_names(gone), _summary.restore_text(gone))
    except Exception as e:                                        # noqa: BLE001 - the reminder goes out without the check
        _common.log("condense gaps:", str(e)[:140])
        return ""


def goal_after_condense(key, cid, evs):
    """Restate the goal when a compaction has left it behind, with whatever the summary lost of the task record
    (id, DONE WHEN, branch, open plan items) in the same message. True when something was sent."""
    marks = [i for i, e in enumerate(evs or [])
             if "condens" in str(e.get("kind", "")).lower()]
    if not marks:
        return False
    last_mark = marks[-1]

    stage = _records._stage(key)
    seen = str(stage.get("goal_pin_at") or "")
    stamp = str((evs[last_mark] or {}).get("timestamp") or "")
    if not stamp or stamp == seen:
        return False

    # Only if the user has not spoken since the compaction: if they have, the model already has it.
    for event in evs[last_mark + 1:]:
        if str(event.get("kind")) == "MessageEvent" and event.get("source") == "user":
            _records._set_stage(key, goal_pin_at=stamp)
            return False

    # A declared task outranks a guessed one: `/task` is the user saying it outright.
    goal = (_records._stage(key).get("task_text") or "").strip() or last_user_instruction(evs[:last_mark])
    if not goal:
        _records._set_stage(key, goal_pin_at=stamp)
        return False

    notes = [n for n in (_records._stage(key).get("user_notes") or []) if n]
    history = ""
    if len(notes) > 1:
        # Compaction deletes the user's messages outright — this is the part of the context that cannot be
        # reconstructed from a summary, so it goes back verbatim.
        history = (_i18n.tr("condense_history_header")
                   + "\n".join("%d. %s" % (i, n) for i, n in enumerate(notes, 1)))
    goal = goal[:1200]
    text = _i18n.tr("condense_reminder", goal, history + condense_gaps(key, cid, evs, last_mark, goal))
    if not _room.inject(key, cid, text):
        return False
    _records._set_stage(key, goal_pin_at=stamp)
    return True


def nudge_announced(key, cid, chat_id, thread, evs):
    """Ask it to carry on when it stopped mid-thought or at "now I will do it" without doing it.

    Unlike the advice nudges, this one may repeat: a stall is an event, not a lesson. It fires only when the
    conversation has produced something since the last attempt, and no more than `NUDGE_LIMIT` times — past
    that, nudging is not what is missing.
    """
    said = announced_and_stopped(evs)
    stopped = interrupted_by_infra(evs)
    if not said and not stopped:
        return False
    st = _records._stage(key)
    last_seen = ""
    for e in evs or []:
        ts = e.get("timestamp") or ""
        if ts > last_seen:
            last_seen = ts
    if st.get("nudge_at") == last_seen:
        return False                      # nothing has happened since we last asked
    if int(st.get("nudge_count") or 0) >= _config.NUDGE_LIMIT:
        return False
    cut = bool(said) and said.startswith("(обірвано)")
    if stopped and not said:
        text = _i18n.tr("interrupted_external")
        if not _room.inject(key, cid, text):
            return False
        _records._set_stage(key, nudge_at=last_seen, nudge_count=int(st.get("nudge_count") or 0) + 1)
        _notify.say(chat_id, "↩️ Розмову перервав перезапуск сервера — попросив продовжити.", thread=thread)
        return True
    text = _i18n.tr("reply_cut_off") if cut else _i18n.tr("no_tool_call_stopped")
    if not _room.inject(key, cid, text):
        return False
    _records._set_stage(key, nudge_at=last_seen, nudge_count=int(st.get("nudge_count") or 0) + 1)
    _notify.say(chat_id, "↩️ Розмова спинилась %s — попросив продовжити."
        % ("на обірваній відповіді" if cut else "на оголошенні дії"), thread=thread)
    return True


def tool_validation_errors(evs):
    """Tool calls the model could not form correctly — a capability failure, not a wording one."""
    return [e for e in (evs or [])
            if e.get("kind") == "AgentErrorEvent"
            and "validating tool" in str(e.get("error") or "")]


def escalate_broken_tools(key, cid, chat_id, thread, evs):
    """A model that cannot satisfy a tool's required fields needs a better model, not advice."""
    broken = tool_validation_errors(evs)
    # Three broken calls out of fifty is a model that cannot hold a schema, not a coincidence.
    if len(broken) < 3 or _records.binding_tier(key):
        return False
    if not hint_due(key, cid, "tools_escalated"):
        return False
    target = _lanes.next_rung(_room.conversation_model(cid))
    if not target:
        return False
    held = _lanes.paid_switch_hold(cid, target)
    if held:                                                     # the next rung may be a paid lane: the run's budget decides first; asked again on the next poll
        _common.log("tool escalate:", "%s: %s" % (str(cid)[:8], _i18n.t("lanes.escalation_held", lane=target, held=held)))
        return False
    try:
        r = _dispatch.switch_profile(cid, target)
        moved = str((r or {}).get("model") or target).split("/")[-1]
    except Exception as e:
        _common.log("tool escalate:", str(e)[:140])
        return False
    hint_spent(key, cid, "tools_escalated")
    sample = str(broken[-1].get("error") or "")[:160]
    _room.inject(key, cid, _i18n.tr("tools_rejected_schema", len(broken), sample))
    _notify.say(chat_id, "🔧 %d виклики інструментів не пройшли валідацію — перемкнув на **%s**."
        % (len(broken), moved), thread=thread)
    return True


_CODEISH = re.compile(r"```.*?```|`[^`]*`|https?://\S+|\S*[/\\]\S*|\S*(?:::|_)\S*", re.S)


def own_prose(text):
    """Somebody's own running words: code-like tokens, quoted output, tables and machine lines dropped.

    Identifiers and paths are Latin in every language, and so is the terminal output an agent pastes back;
    counting either answers a question about language with the vocabulary of a keyboard.

    The machine-line rule used to fire only for a line *without Cyrillic*, which quietly made it a rule
    about one alphabet. A line that is mostly punctuation is machine output in any script (rig-i18n-28).
    """
    body = _CODEISH.sub(" ", str(text or ""))
    kept = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if len(stripped) > 3 and stripped[0] in ">|$#+":
            continue                                   # цитата, таблиця, дифф або команда
        if line.startswith(("    ", "\t")):
            continue                                   # вивід із відступом
        if not any(ch.isalpha() for ch in stripped):
            continue
        punct = sum(1 for ch in stripped if not ch.isalnum() and ch != " ")
        if punct > len(stripped) * 0.2:
            continue                                   # рясний на розділювачі — машинний вивід
        kept.append(stripped)
    return " ".join(kept)


# Letter ranges by script. Deliberately not a list of languages: the rig must not carry one, and the only
# language question it is allowed to ask is "is this written the way the person here writes?" (rig-i18n-28).
_SCRIPTS = (
    ("latin", ((0x0041, 0x005a), (0x0061, 0x007a), (0x00c0, 0x024f), (0x1e00, 0x1eff))),
    ("cyrillic", ((0x0400, 0x052f),)),
    ("greek", ((0x0370, 0x03ff), (0x1f00, 0x1fff))),
    ("armenian", ((0x0530, 0x058f),)),
    ("hebrew", ((0x0590, 0x05ff),)),
    ("arabic", ((0x0600, 0x06ff), (0x0750, 0x077f), (0x08a0, 0x08ff))),
    ("devanagari", ((0x0900, 0x097f),)),
    ("bengali", ((0x0980, 0x09ff),)),
    ("thai", ((0x0e00, 0x0e7f),)),
    ("georgian", ((0x10a0, 0x10ff), (0x1c90, 0x1cbf))),
    ("hangul", ((0x1100, 0x11ff), (0x3130, 0x318f), (0xac00, 0xd7af))),
    ("kana", ((0x3040, 0x30ff),)),
    ("han", ((0x3400, 0x4dbf), (0x4e00, 0x9fff))),
)


def letter_script(ch):
    """Which script one letter belongs to — None for digits, punctuation and anything unlisted."""
    code = ord(ch)
    for name, ranges in _SCRIPTS:
        for low, high in ranges:
            if low <= code <= high:
                return name
    return None


def script_profile(text):
    """How many letters of each script this text is made of."""
    counts = {}
    for ch in str(text or ""):
        name = letter_script(ch)
        if name:
            counts[name] = counts.get(name, 0) + 1
    return counts


def prose_script(text, floor=40):
    """The script this prose is written in — None when there is too little of it, or it is a mixture.

    None is the answer that keeps the rig quiet, and that is the point: a language instruction sent on a
    guess is worse than no instruction at all.
    """
    counts = script_profile(text)
    total = sum(counts.values())
    if total < floor:
        return None
    name = max(counts, key=lambda k: counts[k])
    return name if counts[name] * 5 >= total * 3 else None      # менше 60% — це суміш, а не мова


def foreign_to(text, script, floor=40):
    """Whether this prose is written in something other than `script`, judged by its own letters.

    Not "is this English": the comparison is against whatever the person actually writes, so no alphabet is
    named here and there is nothing for a rig owned by somebody else to change (rig-i18n-28). A quarter of
    the letters in their script is enough to count as theirs — prose in any language carries some foreign
    terms, and those are not a language change.
    """
    if not script:
        return False
    counts = script_profile(text)
    total = sum(counts.values())
    if total < floor:
        return False                                   # закоротко, щоб судити
    return counts.get(script, 0) * 4 < total


# How many of the person's own messages are kept per topic as the sample of the language they write in.
USER_PROSE_KEPT = 5


def remember_user_prose(key, text):
    """Keep the person's own words — the only honest sample of the language they are writing in.

    Not read back out of the conversation's events: everything the bridge sends on their behalf (`inject`,
    a restated task, every nudge) lands there as a `user` message too, so a language learned from that
    stream would be the bridge's own. Kept on the binding and not in `_stage`, which `clear_stage` empties
    with every new task — a person's language does not change when the task does.
    """
    body = " ".join(str(text or "").split())
    if len(body) < 12:
        return                                         # "ок", "далі" — не зразок мови
    with _state.LOCK:
        b = (_records._bindings_of(key) or {}).get(key)
        if b is None:
            return
        kept = [x for x in (b.get("user_prose") or []) if x]
        kept.append(body[:300])
        b["user_prose"] = kept[-USER_PROSE_KEPT:]
        _state.save_state(_state.STATE)


def user_script(key):
    """The script the person writes to this topic in, or None while too little of it has been seen."""
    kept = ((_records._bindings_of(key) or {}).get(key) or {}).get("user_prose") or []
    return prose_script(own_prose(" ".join(kept)), floor=20)


def user_prose_sample(key):
    """The person's latest message, verbatim — what carries their language into the prompt.

    The instruction itself cannot be written in their language, because the bridge does not know it. So it
    names no language and shows one instead: the sample is the rule.
    """
    kept = ((_records._bindings_of(key) or {}).get(key) or {}).get("user_prose") or []
    return kept[-1] if kept else ""


def nudge_language(key, cid, chat_id, thread, evs):
    """Say once per model when the text the person actually reads arrives in another language.

    "Another language" means other than the one they themselves write in, measured against their own
    messages in this topic — not against an alphabet named in this file. Until rig-i18n-28 this function
    injected a literal "from now on write these in <one named language>" into a live conversation, which
    overrode the neutral rule in `system-suffix.md`; and because the detector was a ratio between two
    alphabets, it fired on every correct utterance for anybody writing in the other one.

    Two triggers, unchanged: several thoughts in the wrong language (the progress card is built from
    these), or a `finish` message in it (the answer itself). The measurement behind the nudge is real —
    18 of 300 thoughts drifted off the language they were asked in — so the nudge stays; only what it
    compares against has changed.
    """
    if not hint_due(key, cid, "lang_nudged"):
        return False
    mine = user_script(key)
    if not mine:
        return False               # не знаємо, якою пише людина — тоді нема з чим порівнювати
    thoughts, finished, answers = 0, False, 0
    for e in (evs or []):
        # The answer to the user is what they read; it weighs more than the thinking.
        if e.get("kind") == "MessageEvent" and e.get("source") == "agent":
            # We judge only by the agent's own words: quoted logs and tables are Latin in any language.
            if foreign_to(own_prose(_canvas.message_text(e) or ""), mine, floor=60):
                answers += 1
            continue
        if e.get("kind") != "ActionEvent":
            continue
        tool = (e.get("tool_name") or "")
        if tool.startswith("finish"):
            a = e.get("action") or {}
            if foreign_to(own_prose(a.get("message") or a.get("summary") or ""), mine, floor=120):
                finished = True
        th = _canvas.event_thought(e)
        if isinstance(th, tuple):
            th = th[0]
        if th and foreign_to(own_prose(th), mine):
            thoughts += 1
    if not finished and thoughts < 3 and answers < 1:
        return False
    sample = user_prose_sample(key)
    if not sample:
        return False               # без зразка вказівка мусила б назвати мову — краще змовчати
    what = ("The summary you passed to `finish`" if finished
            else "Your reply in the chat" if answers
            else "The narration in your `thought` lines before each action")
    if not _room.inject(key, cid,
                  "%s is arriving in a different language from the one I write to you in — and that text "
                  "is what I read: every action's `thought` is forwarded to me as a message, and the text "
                  "you pass to `finish` is your answer to me. Write them in my language — the language of "
                  "the message quoted below, whatever it is — a short line saying what you are doing and "
                  "why. Leave identifiers, paths, commands and error text exactly as they are; those are "
                  "not to be translated. If your last summary was in the other language, restate it in "
                  "mine in one message, without redoing the work.%s%sMy own most recent message, verbatim, "
                  "as the sample of that language:%s%s" % (what, _common.NL, _common.NL, _common.NL, sample)):
        return False
    hint_spent(key, cid, "lang_nudged")
    _notify.say(chat_id, "🗣 Попросив писати `thought` і підсумок моєю мовою.", thread=thread)
    return True


def hint_due(key, cid, flag):
    """Has this advice already been given to the model that is working right now?

    Advice is per model: the prompt a conversation was created with never changes, so a switched-in model
    has not read anything newer, and the previous model's nudge should not count against it.
    """
    seen = _records._stage(key).get(flag)
    if seen is None:
        return True
    model = _room.conversation_model(cid) or ""
    if not model:
        return False          # cannot tell them apart: fall back to once per conversation
    return str(seen) != model


def hint_spent(key, cid, flag):
    """Record who the advice was given to, so the next model still gets one."""
    _records._set_stage(key, **{flag: _room.conversation_model(cid) or True})


def push_unfinished(key, cid, chat_id, thread):
    """A task that ends with open tracker items is not finished — ask the agent to carry on.

    Watched on a real run: the conversation reached `finished` with one item in progress and one
    untouched, and nothing noticed. Capped at three pushes, after which it is the user's call: a model
    that will not close its own list is not going to be argued into it.
    """
    items, tracker_stamp = [], ""
    try:
        items, tracker_stamp = _records.tasks_of_last_tracker(cid, with_stamp=True)
        asked_at = _room.last_user_stamp(cid)
    except Exception as e:
        _common.log("unfinished read:", str(e)[:120])
        return False
    if not items:
        return False
    # A list last touched before the user's newest instruction is about previous work. Pushing it would both
    # report the wrong thing and send the agent back to it — which is exactly what happened.
    if not asked_at:
        # Compaction folds `MessageEvent`s into summaries, so in a long conversation the user's last message is
        # simply gone from the stream. Unknown is not permission: pushing an old list here is how the agent got
        # sent back to finished work.
        _common.log("unfinished: не знаю, коли була остання вказівка (стиснуто) — не штовхаю")
        return False
    if tracker_stamp and tracker_stamp < asked_at:
        _common.log("unfinished: трекер від %s старіший за вказівку від %s — не штовхаю"
            % (tracker_stamp[11:19], asked_at[11:19]))
        return False
    open_items = [t for m, t in items if m in ("◻️", "⏳")]
    st = (_state.STATE.get("finish_pushes") or {}).get(key) or {}
    if not open_items:
        if st:
            with _state.LOCK:
                (_state.STATE.get("finish_pushes") or {}).pop(key, None)
                _state.save_state(_state.STATE)
        return False
    sig = "|".join(sorted(open_items))
    count = int(st.get("count") or 0) if st.get("sig") == sig else 0
    if st.get("sig") == sig and count >= 3:
        return False
    if count >= 3:
        return False
    listing = _common.NL.join("- " + t for t in open_items[:12])
    if count < 3:
        if not _room.inject(key, cid, _i18n.tr("unfinished_tracker", _common.NL, listing, _common.NL)):
            return False
    with _state.LOCK:
        _state.STATE.setdefault("finish_pushes", {})[key] = {"sig": sig, "count": count + 1}
        _state.save_state(_state.STATE)
    if count + 1 >= 3:
        _notify.say(chat_id, "Розмова завершується, а в трекері досі %d незакритих пунктів — я тричі просив "
                     "продовжити, далі твоє рішення:%s%s" % (len(open_items), _common.NL, listing), thread=thread)
    else:
        _notify.say(chat_id, "Завершилось із %d незакритими пунктами (трекер оновлено %s) — попросив "
                     "продовжити (спроба %d з 3):%s%s"
                     % (len(open_items), tracker_stamp[11:16] or "?", count + 1, _common.NL, listing), thread=thread)
    return True


# The signs of a tool call written as text. Every such appearance is a **lost step**: the agent meant to act, the
# harness saw prose. It was measured that the model can call properly (5/5 briefly, 8/8 under pressure), so this is
# not "cannot" but imitation of its own spoiled output from the history.
# One reading, shared with the dispatcher (`rigcore.common.calltext`, which also knows `(tool_use) name=`, the shape bf193345 wrote).
# Bound here, not redefined: the name stays this module's for `moves.json` and the bridge, the rule lives in one place.
CALL_AS_TEXT = _calltext.CALL_AS_TEXT
call_leaked = _calltext.call_leaked


def nudge_lost_call(key, cid, chat_id, thread, text):
    """Say that a step was lost and ask for the call to be repeated as a call.

    Once per conversation: repeating it every step is noise, not help. If it happened three times, the wording is
    not the problem, and we move the conversation onto the measured fallback tier, because a step that gets lost
    costs more than any speed.
    """
    if not call_leaked(text):
        return False
    row = _records.recall_goal(cid) or {}
    # The same text stays last in the history, so without a memory of it the condition fires forever: 3023 times
    # in one evening, each with a model switch and a message into the topic.
    sig = hashlib.sha1(str(text)[-4000:].encode("utf-8", "replace")).hexdigest()[:12]
    if row.get("call_leak_sig") == sig:
        return False
    row["call_leak_sig"] = sig
    seen = int(row.get("call_leaks") or 0) + 1
    row["call_leaks"] = seen
    _records.save_goal(cid, row)
    _common.log("виклик текстом:", "%s, разів: %d" % (cid[:8], seen))
    if seen >= 3 and not row.get("call_leak_moved"):
        # We change the tier once — and never over one that was deliberately pinned.
        if row.get("profile_pin"):
            _common.log("виклик текстом:", "%s: рівень закріплено (%s), не чіпаю"
                % (cid[:8], row.get("profile_pin")))
            return False
        held = _lanes.paid_switch_hold(cid, "code-was")
        if held:                                                 # the reserve lane may be a paid one: the run's budget decides first (not marked moved: asked again)
            _common.log("call leak:", "%s: %s" % (cid[:8], _i18n.t("lanes.escalation_held", lane="code-was", held=held)))
            return False
        row["call_leak_moved"] = True
        _records.save_goal(cid, row)
        try:
            _dispatch.switch_profile(cid, "code-was")
            _notify.say_conv(cid,
                     "Тричі виклик інструмента приходив текстом, тобто крок губився. Перевів цю розмову "
                     "на запасний рівень (`code-was`) - він зміряний і викликає інструменти надійно. "
                     "Продовжуй з того місця, де стало.")
            _common.log("виклик текстом:", "%s переведено на code-was" % cid[:8])
        except Exception as e:                                   # noqa: BLE001
            _common.log("виклик текстом:", "рівень не перемкнувся: %s" % str(e)[:100])
        return True
    if seen == 1:
        try:
            _canvas.send_message(cid, _i18n.tr("lost_tool_call"))
        except Exception as e:                                   # noqa: BLE001
            _common.log("виклик текстом:", str(e)[:100])
        return True
    return False


def revert_escalation(key, cid, chat_id, thread, status=None):
    """Put a room back on the tier an escalation moved it from - BETWEEN rounds only.

    A model swap in the middle of a round changes who answers half-way through a step the first model began
    (rig-bridge-2026-10-06-review-calibration). A room whose status is `running`, or unknown, keeps the escalated tier
    and the record of it; the next poll that finds it between rounds (finished, idle, paused) reverts it. An
    escalation itself (stronger tier on a stuck room) is the one swap that is allowed mid-round. True when the
    tier was put back."""
    pending_revert = (_state.STATE.get("escalations") or {}).get(key)
    if not pending_revert:
        return False
    if status is None:
        status = _canvas.conversation_status(cid)
    if str(status or "").lower() in ("running", ""):
        return False
    if not _records.binding_tier(key):
        try:
            r = _dispatch.switch_profile(cid, pending_revert)
            back = str((r or {}).get("model") or pending_revert).split("/")[-1]
            _notify.say(chat_id, "Знову працює як слід — повернув рівень на **%s**." % back, thread=thread)
        except Exception as e:
            _common.log("tier revert:", str(e)[:140])
    with _state.LOCK:
        (_state.STATE.get("escalations") or {}).pop(key, None)
        _state.save_state(_state.STATE)
    return True


__all__ = ['BUDGET_PROBE_STEPS', 'ROLE_REVIEWER', 'stage_of', 'stage_set', 'CALL_AS_TEXT', 'NEW_TASK_CONDENSE_AT', 'NOTES_MIN_CALLS', 'RE_READ_AT', 'USER_PROSE_KEPT', '_ANNOUNCED', '_CODEISH', '_CONTINUATION', '_READ_CMD', '_REPORTED', '_SCRIPTS', '_average_step_uncached', '_called_tool', '_edited_paths', '_lone_read', '_step_limit','announced_and_stopped', 'ask_agent', 'average_step', 'batching_hint', 'call_leaked', 'condense_for_new_task', 'escalate_broken_tools', 'event_age', 'foreign_to', 'goal_after_condense', 'handoff_ready', 'hint_due', 'hint_spent', 'interrupted_by_infra', 'last_user_instruction', 'letter_script', 'looks_like_new_task', 'note_progress', 'nudge_announced', 'nudge_budget','nudge_heavy_context', 'nudge_language', 'nudge_lost_call', 'nudge_test_stretch', 'nudge_project_notes', 'nudge_silent_finish', 'nudge_stale_build', 'own_prose', 'prose_script', 'push_unfinished', 'record_nudge', 'remember_instruction', 'remember_user_prose', 'repeated_action', 'rereading', 'revert_escalation', 'script_profile', 'stuck_nudges', 'tool_validation_errors', 'turn_tokens', 'user_prose_sample', 'user_script']
