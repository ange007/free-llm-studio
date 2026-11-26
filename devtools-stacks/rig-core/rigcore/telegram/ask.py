"""`rigcore.telegram.ask` - the questions the chat puts to a person, and the keyboards they answer on.

An agent's question (a call of the ask tool, or a question guessed out of its last message: `extract_options`) becomes buttons
(`offer_asked`, `offer_answer`, `kb_options`, `kb_multi`), is answered from a button, from the panel (`panel_answers_ask`) or by
the agent's own default after a deadline (`ask_deadlines`), and is retired with `clear_ask`. The same shape serves the project
picker (`pick_offered`, `project_picker`), the permission prompt (`offer_confirmation`, `kb_confirm`), the retry offer
(`retry_offered`, `kb_retry`) and the action rows (`kb_actions`, `kb_profiles`). What was asked survives a restart in the
binding (`ask_open`).

Layer 12, the Telegram package. The modules below it reach `kb_retry`, `retry_offered` and `panel_answers_ask` through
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
from rigcore import dispatch as _dispatch
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.gate.tree as _tree
import rigcore.telegram.transport as _transport


def pick_offered(key, mid):
    """Remember the project picker so it can be retired: a live keyboard invites a second tap."""
    if not mid:
        return
    with _state.LOCK:
        _records.binding_for_update(key)["pick_msg"] = mid
        _state.save_state(_state.STATE)


def clear_pick(key, chat_id, outcome=None):
    """Take the picker keyboard away, leaving the choice that was made in its place."""
    mid = ((_records._bindings_of(key) or {}).get(key) or {}).get("pick_msg")
    with _state.LOCK:
        b = (_records._bindings_of(key) or {}).get(key)
        if b is not None and b.pop("pick_msg", None) is not None:
            _state.save_state(_state.STATE)
    if not mid:
        return
    if outcome:
        _transport.tg("editMessageText", chat_id=chat_id, message_id=mid, text=outcome)
    else:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=mid,
           reply_markup={"inline_keyboard": []})


def project_picker(container=None):
    """Buttons for choosing a project: leaves directly, container dirs as one step deeper."""
    known = _git.known_projects()
    rows = []
    if container:
        children = sorted(p for p in known if p.startswith(container + "/"))
        for path in children:
            rows.append([{"text": path.split("/", 1)[1], "callback_data": "np:" + path}])
        rows.append([{"text": _i18n.t("tg.ask.btn_back"), "callback_data": "ng:"}])
        return {"inline_keyboard": rows}

    leaves = sorted(p for p in known if "/" not in p)
    for i in range(0, len(leaves), 2):
        rows.append([{"text": n, "callback_data": "np:" + n} for n in leaves[i:i + 2]])
    groups = sorted({p.split("/", 1)[0] for p in known if "/" in p})
    group_row = []
    for g in groups:
        count = sum(1 for p in known if p.startswith(g + "/"))
        group_row.append({"text": "📁 %s (%d)" % (g, count), "callback_data": "ng:" + g})
        if len(group_row) == 2:
            rows.append(group_row)
            group_row = []
    if group_row:
        rows.append(group_row)
    rows.append([{"text": _i18n.t("tg.ask.btn_no_project"), "callback_data": "np:-"},
                 {"text": _i18n.t("tg.ask.btn_new_project"), "callback_data": "nn:"}])
    return {"inline_keyboard": rows}


def awaiting(key):
    return ((_records._bindings_of(key) or {}).get(key) or {}).get("awaiting")


def set_awaiting(key, what):
    with _state.LOCK:
        b = _records.binding_for_update(key)
        if what:
            b["awaiting"] = what
        else:
            b.pop("awaiting", None)
        _state.save_state(_state.STATE)


# rig-panel-confirm: `offer_confirmation()` is called for a room with no Telegram topic too (`say_kb`'s own ROOM_CHAT branch routes it
# through `room_say()`/`conv_target()` instead of a real `sendMessage`, so there is no message to edit later). `NO_MESSAGE` marks
# "already offered, nothing to take back" so `clear_pending()` can tell that apart from a real message id - `bool` is an `int`
# subclass in Python, so `True` would have passed the `isinstance(mid, int)` check there.
def offer_confirmation(key, chat_id, thread, cid, status=None, evs=None):
    """Show the prompt once while the agent waits, and only then.

    rig-panel-confirm: called for every supervised room now, not only one with a live Telegram
    topic (measured: `events_loop()` used to skip this for a `room:` key entirely, so a purely
    panel-dispatched room in `waiting_for_confirmation` got no Telegram prompt *and* no notice -
    the panel showed nothing, and the room would have waited forever, silently). `say_kb()` already
    routes a `room:` key's `chat_id` (the `ROOM_CHAT` sentinel) through `room_say()`, which finds a
    real destination for the notice - the room's own auto-created topic, or the panel's one notify
    chat - through `conv_target()`/`room_topic_target()`, the same fallback every other unbound-room
    message already uses. That destination is a real `tg()` call when one exists, so quiet hours
    and the `notify_rooms` switch apply exactly as they do to every other gated room message.
    """
    status = status or _canvas.conversation_status(cid)
    if status != "waiting_for_confirmation":
        if key in _canvas._PENDING:
            _canvas.clear_pending(key, chat_id, _i18n.t("tg.ask.confirm_stale"))
        return
    if key in _canvas._PENDING:
        # Already shown to the owner: an answer that never comes is refused after CONFIRM_WAIT_S (auto_confirm), so the room
        # does not hold its place for a day on a prompt nobody reads (pie-js-40, 2026-10-16).
        try:
            late = _canvas.auto_confirm(cid)
        except Exception as e:                                    # noqa: BLE001
            _common.log("auto-confirm:", str(e)[:120])
            late = ""
        if late:
            _canvas.clear_pending(key, chat_id, late)
            _notify.card_note(cid, late)
        return
    # An action the owner has no reason to look at is answered here (rooms.auto_confirm_up_to), and only recorded.
    try:
        done = _canvas.auto_confirm(cid)
    except Exception as e:                                        # noqa: BLE001
        _common.log("auto-confirm:", str(e)[:120])
        done = ""
    if done:
        _notify.card_note(cid, done)
        return
    what, risk = _canvas.pending_action(cid, evs)
    # rig-panel-confirm: the cid in the text (not only in the chat/thread binding) is what
    # notice_links() on the panel matches against known room ids - the same `[cid8]` shape
    # room_notice() already uses for a guard message with no binding of its own. Without it the
    # notice this message's own tg() call already produces (offer_confirmation is in GATE_ROOMS)
    # rendered with no "open room" link at all.
    text = _i18n.t("tg.ask.confirm_waiting", cid=str(cid)[:8])
    if what:
        text += _common.NL + _common.NL + what
    if risk:
        text += _common.NL + _common.NL + _i18n.t("tg.ask.confirm_risk", risk=risk)
    r = _notify.say_kb(chat_id, text, kb_confirm(), thread)
    mid = ((r.get("result") or {}).get("message_id"))
    _canvas._PENDING[key] = mid or _canvas.NO_MESSAGE


_ASKED = {}            # binding key -> {"msg": id, "options": [str, ...]}

_OPTION_LINE = re.compile(r"^\s*(?:\d+[).]|[-*•])\s+(.{2,120}?)\s*$")

_YESNO = re.compile(r"\b(так|ні|yes|no)\b[/,]?\s*\b(так|ні|yes|no)\b", re.I)

# words that make a question open: with one of these, "yes" is not an answer
_OPEN_QUESTION = re.compile(
    r"\b(що|чого|як|яка|який|яке|які|яким|де|куди|звідки|коли|чому|нащо|скільки|хто|кого|кому"
    r"|what|which|how|where|when|why|who)\b", re.I)


def last_sentence(text):
    """The final sentence, which is where a question lives — lines are paragraphs, not sentences."""
    text = (text or "").strip()
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return (parts[-1] if parts else text).strip()


def is_yesno_question(text):
    """Does this end in a question that one tap can answer?"""
    text = (text or "").strip()
    if not text.endswith("?"):
        return bool(_YESNO.search(text))
    question = last_sentence(text)
    if len(question) > 220:
        return False
    # «Open questions: …» (in either language) — a report listing them is not asking
    head, sep, _ = question.partition(":")
    if sep and _HEADING_WORDS.search(head):
        return False
    if _YESNO.search(question):
        return True
    if _OPEN_QUESTION.search(question):
        return False
    # «do A or B?» is a choice, and yes/no answers neither half of it
    return not _EITHER_OR.search(question)


# a line that announces choices — the question mark is optional when this is present
_OPTION_CUE = re.compile(r"(?i)\b(опці[їйі]\w*|варіант\w*|вибір|обери|вибери|питанн\w*"
                         r"|наступн\w+\s+крок\w*|options?|variants?|choices?|choose|pick|either"
                         r"|questions?|next\s+steps?)\b[^\n:]{0,40}:")

# a numbered item, whether it owns a line or sits inline after the previous one
_INLINE_OPTION = re.compile(r"(?:^|\s)(\d+)[).]\s+(.+?)(?=\s+\d+[).]\s|$)", re.S)

# «A or B?» — a choice spelled out in the question itself, which yes/no would answer wrongly
_EITHER_OR = re.compile(r"(?i)\S+\s+(?:чи|або|or)\s+\S+")

_HEADING_WORDS = re.compile(
    r"(?i)\b(питанн\w*|варіант\w*|опці\w*|нюанс\w*|деталі|questions?|options?|notes?"
    r"|details?|todo|open|remaining|pending)\b")


def either_or_options(text):
    """«A or B?» -> [A, B], when both halves fit on a button. Otherwise []."""
    question = last_sentence(text).rstrip("?").strip()
    separator = next((s for s in (" чи ", " або ", " or ") if s in question), None)
    if not question or not separator:
        return []
    left, _, right = question.partition(separator)
    out = []
    # «Open questions: is a chunk export needed?» — the left half is a heading, not an alternative
    # «Open questions: is a chunk export needed?» — the left half is a heading, not an alternative.
    # Both languages: the agent writes English as readily as Ukrainian.
    if (left.rstrip().endswith(":") or _OPTION_CUE.search(left)
            or _HEADING_WORDS.search(left)):
        return []
    for half in (left, right):
        half = re.sub(r"[*`_]", "", half).strip(" ,;—-")
        # a half that is a whole paragraph is not a button, and one word is usually a fragment
        if not (4 <= len(half) <= 70) or len(half.split()) < 2:
            return []
        out.append(half[0].upper() + half[1:])
    return out


def extract_options(text):
    """Options offered in an agent message, or [] if it is not that kind of question.

    Two rules keep a report from sprouting buttons. The question must be near the end — an agent that asks
    something asks it last, while a summary only mentions a question mark in passing. And options are taken
    only from what follows that question: the list above it is the work done, not a set of answers.
    """
    text = text or ""
    question_at = text.rfind("?")
    # a list of choices is a question even without a question mark: «Options to reduce:» is asking
    cue = None
    for m in _OPTION_CUE.finditer(text):
        cue = m.end()
    anchors = [a for a in (question_at, cue) if a is not None and a >= 0]
    if not anchors:
        return []
    # the question has to be the point of the message, not a line buried in the middle of a report
    anchors = [a for a in anchors if len(text) - a <= 400]
    if not anchors:
        return []
    where = max(anchors)

    def listed(after):
        found = [m.group(1) for line in after.splitlines()
                 for m in [_OPTION_LINE.match(line)] if m]
        # a long marked line is a real choice; a long one that ends like a sentence is prose
        found = [x for x in found if len(x) <= 70 or not x.rstrip().endswith((".", "!", "…"))]
        if len(found) < 2:
            # the same list, written inline: «1. Lazy-load … 2) Replace … 3. Split …»
            inline = [m.group(2) for m in _INLINE_OPTION.finditer(after)]
            if len(inline) >= 2:
                found = inline
        if len(found) < 2:
            # options as bare lines, no marker at all — what the agent actually writes:
            #   Should we start the implementation now?
            #   Start now
            #   Postpone
            # Prose fails every one of these tests: it is long, wordy, and ends in a full stop.
            plain = [ln.strip() for ln in after.splitlines() if ln.strip()]
            if (len(plain) >= 2
                    and all(len(x) <= 70 and len(x.split()) <= 8
                            and not x.endswith((".", "!", "…", ":")) for x in plain)):
                found = plain
        return found

    # both anchors are tried: a message can end in a question *and* hold its options above it
    candidates = []
    for anchor in sorted(set(anchors), reverse=True):
        candidates = listed(text[anchor + 1:])
        if len(candidates) >= 2:
            where = anchor
            break
    opts = []
    for value in candidates:
        value = re.sub(r"[*`_]", "", value).strip()
        # an option ends where its sentence does: the question that follows the list is not part of it
        value = re.split(r"\.\s+[А-ЯЇІЄA-Z]", value)[0].split("?")[0]
        value = value.strip().rstrip(",;.")
        # an answer is short, self-contained, and does not read like a changelog entry
        if (value and len(value) <= 120 and not value.endswith(":")
                and "→" not in value and not value.endswith(".php")):
            opts.append(value)
        elif value:
            # a list shown with one choice missing is worse than no buttons at all
            _common.log("option dropped:", value[:80])
    if len(opts) > 6:
        opts = opts[:6]
    if not opts:
        # a two-way choice deserves its own halves as buttons, not yes/no and not silence
        opts = either_or_options(text[:where + 1])
    if not opts and is_yesno_question(text[:where + 1]):
        opts = ["Так", "Ні"]
    return opts


# An explicit marker, not a guess: the agent says when several answers are allowed.
_MULTI_MARK = re.compile(r"(?i)\((?:можна|можеш)?\s*(?:кілька|декілька|кiлька|несколько|多)"
                         r"[^)]*\)|\(\s*(?:multiple|select all(?: that apply)?|choose any)[^)]*\)")


def wants_multi(text):
    """Does this question allow more than one answer?"""
    return bool(_MULTI_MARK.search(text or ""))


def kb_multi(options, chosen):
    """The same options as toggles, with a send button that counts what is ticked."""
    rows, row = [], []
    for i, opt in enumerate(options):
        mark = "✅" if i in chosen else "◻️"
        row.append({"text": ("%s %s" % (mark, opt))[:60], "callback_data": "m:%d" % i})
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([{"text": _i18n.t("tg.ask.btn_done", n=len(chosen)), "callback_data": "m:done"},
                 {"text": _i18n.t("tg.ask.btn_as_text"), "callback_data": "r:cancel"}])
    return {"inline_keyboard": rows}


def ask_state(key):
    """The open question for this topic, restored across a restart."""
    st = _ASKED.get(key)
    if st is not None:
        return st
    saved = ((_records._bindings_of(key) or {}).get(key) or {}).get("ask_open")
    if not saved:
        return None
    st = {"msg": saved.get("msg"), "options": list(saved.get("options") or []),
          "question": saved.get("question") or "",
          "multi": bool(saved.get("multi")), "chosen": set(saved.get("chosen") or []),
          "src": saved.get("src") or "prose",
          "default": saved.get("default") or "",
          "wait_minutes": int(saved.get("wait_minutes") or 0),
          "asked_at": float(saved.get("asked_at") or 0)}
    _ASKED[key] = st
    return st


def ask_save(key, st):
    with _state.LOCK:
        b = (_records._bindings_of(key) or {}).get(key)
        if b is not None:
            b["ask_open"] = {"msg": st.get("msg"), "options": st.get("options") or [],
                             "question": st.get("question") or "",
                             "multi": bool(st.get("multi")),
                             "chosen": sorted(st.get("chosen") or []),
                             "src": st.get("src") or "prose",
                             "default": st.get("default") or "",
                             "wait_minutes": int(st.get("wait_minutes") or 0),
                             "asked_at": st.get("asked_at") or time.time()}
            _state.save_state(_state.STATE)


def ask_tool_call(ev):
    """(question, options, multiple, default, wait_minutes) when this event is a question from the agent."""
    if (ev.get("tool_name") or "") not in _dispatch.ASK_TOOL_NAMES or ev.get("kind") != "ActionEvent":
        return None
    a = ev.get("action") or {}
    if not a.get("question"):
        try:
            a = json.loads((ev.get("tool_call") or {}).get("arguments") or "{}")
        except Exception:
            a = {}
    question = str(a.get("question") or "").strip()
    if not question:
        return None
    options = [str(o).strip() for o in (a.get("options") or []) if str(o).strip()][:6]
    fallback = str(a.get("default") or "").strip()
    try:
        minutes = int(a.get("wait_minutes") or 0)
    except (TypeError, ValueError):
        minutes = 0
    # A fallback answer makes sense only among the offered ones: otherwise we answer something the agent never
    # proposed, and the buttons say one thing while the conversation goes by another.
    if fallback and options and fallback not in options:
        _common.log("question:", "fallback answer %r is not among the options - ignoring" % fallback[:40])
        fallback = ""
    return question, options, bool(a.get("multiple")), fallback, minutes


def offer_asked(key, chat_id, thread, question, options, multi, fallback="", minutes=0):
    """Show a question the agent asked through the tool, with its own options as buttons."""
    if not options:
        _notify.say(chat_id, "❓ " + question, thread=thread)
        return
    open_ask = ask_state(key) or {}
    if open_ask.get("options") == options and open_ask.get("src") == "tool":
        return          # the same question again: the model re-asked because no answer arrived yet
    if open_ask.get("msg"):
        # a second live keyboard would answer a question that is no longer the one being asked
        clear_ask(key, chat_id)
    tail = _i18n.t("tg.ask.tail_multi" if multi else "tg.ask.tail_single")
    if fallback:
        # A person must see what happens without them — otherwise "it decided by itself" looks like arbitrariness.
        tail += _common.NL + _i18n.t("tg.ask.tail_fallback", minutes=minutes or _config.ASK_DEFAULT_WAIT, fallback=fallback)
    prompt = "❓ %s%s%s" % (question, _common.NL, tail)
    keyboard = kb_multi(options, set()) if multi else kb_options(options)
    r = _notify.say_kb(chat_id, prompt, keyboard, thread)
    mid = ((r or {}).get("result") or {}).get("message_id")
    if mid:
        _ASKED[key] = {"msg": mid, "options": options, "multi": multi, "chosen": set(),
                       "question": question[:600], "src": "tool", "default": fallback, "wait_minutes": minutes,
                       "asked_at": time.time()}
        ask_save(key, _ASKED[key])


def kb_options(options):
    rows, row = [], []
    for i, opt in enumerate(options):
        row.append({"text": opt[:60], "callback_data": "r:%d" % i})
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([{"text": _i18n.t("tg.ask.btn_reply_text"), "callback_data": "r:cancel"}])
    return {"inline_keyboard": rows}


def ask_due(entry, now=None):
    """Whether it is time to answer instead of the person. A pure function — it can be tested without a chat.

    The conditions are deliberately narrow: what is needed is a fallback answer the agent itself proposed and a
    non-zero deadline. A question without a fallback waits as long as it takes — which is how it should be for
    what is irreversible.
    """
    if not isinstance(entry, dict):
        return False
    fallback = str(entry.get("default") or "").strip()
    # If the agent named a recommended answer but did not say how long to wait — we wait ten minutes.
    # A recommendation without a deadline would otherwise mean "wait forever", i.e. the same standing still.
    minutes = int(entry.get("wait_minutes") or 0) or _config.ASK_DEFAULT_WAIT
    asked_at = float(entry.get("asked_at") or 0)
    if not fallback or asked_at <= 0:
        return False
    now = now if now is not None else time.time()
    return (now - asked_at) >= minutes * 60


def ask_deadlines():
    """Answer with what was proposed as the default where the person did not answer in time."""
    done = 0
    for key, entry in _records.binding_rows():
        pending = (entry or {}).get("ask_open") or {}
        if not ask_due(pending):
            continue
        cid = str((entry or {}).get("conversation_id") or "")
        if not cid:
            continue
        try:
            chat_id = int(str(key).split(":")[0])
        except (ValueError, IndexError):
            continue
        answer = str(pending.get("default"))
        try:
            _canvas.send_message(cid, _i18n.tr("deadline_default_taken", int(pending.get("wait_minutes") or 0), answer))
            _common.poll_now(key)
            clear_ask(key, chat_id, _i18n.t("tg.ask.deadline_taken", minutes=int(pending.get("wait_minutes") or 0), answer=answer))
            _common.log("question:", "%s: answered by default (%s)" % (cid[:8], answer[:40]))
            done += 1
        except Exception as e:                                    # noqa: BLE001
            _common.log("question:", "could not answer by default: %s" % str(e)[:80])
    return done


def ask_answer_text(options, picks):
    """The text a multiple-choice answer reaches the room as: `1) first; 3) third`."""
    return "; ".join("%d) %s" % (i + 1, options[i]) for i in picks)


def answer_ask(key, chat_id, cid, answer, outcome):
    """An answer to the open question, however it arrived (a Telegram button or the panel): it reaches the room as
    a user message, the question closes, and the Telegram message is edited to say who answered what."""
    _canvas.send_message(cid, answer)
    _common.poll_now(key)
    clear_ask(key, chat_id, outcome)


def panel_answers_ask(cid, payload):
    """The panel's answer to a room's question (`<cid>.ask.json`: the picked option indices, or a free text).
    Returns `(state, text)` for the panel. It goes through `answer_ask`, the code the Telegram buttons run, and
    the Telegram message is edited to `answered in the panel: <answer>` - its buttons gone."""
    key = _records.binding_key_for(cid)
    st = ask_state(key) if key else None
    if not st or not st.get("options"):
        return "refused", _i18n.t("tg.ask.panel_closed")
    may, why = _tree.room_may_run(cid)      # an answer resumes the room: a gone tree is a refusal the panel shows, not a silent no-op
    if not may:
        return "refused", "The room cannot take the answer: %s" % why[:200]
    options = st["options"]
    if payload.get("text"):
        answer = str(payload["text"])[:1000]
    else:
        picks = [i for i in (payload.get("choice") or []) if isinstance(i, int) and 0 <= i < len(options)]
        if not picks:
            return "refused", _i18n.t("tg.ask.panel_no_option")
        answer = ask_answer_text(options, picks) if st.get("multi") else options[picks[0]]
    chat_id, _thread = _text.split_bkey(key)
    try:
        chat_id = int(chat_id)
    except (TypeError, ValueError):
        pass
    answer_ask(key, chat_id, cid, answer, _i18n.t("tg.ask.panel_answered", answer=answer))
    return "answered", _i18n.t("tg.ask.panel_passed", answer=answer[:200])


def clear_ask(key, chat_id, outcome=None):
    with _state.LOCK:
        b = (_records._bindings_of(key) or {}).get(key)
        if b is not None and b.pop("ask_open", None) is not None:
            _state.save_state(_state.STATE)
    st = _ASKED.pop(key, None)
    if not st or not st.get("msg"):
        return
    if outcome:
        _transport.tg("editMessageText", chat_id=chat_id, message_id=st["msg"], text=outcome)
    else:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=st["msg"],
           reply_markup={"inline_keyboard": []})


def prose_question(text, limit=600):
    """The tail of the room's last message, from a word: the question is at its end, the summary above it is not."""
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else "…" + text[-limit:].split(" ", 1)[-1]


def offer_answer(key, chat_id, thread, cid, status, evs):
    """If the agent asked something and is now waiting, offer the options as buttons."""
    if not _config.ASK_BUTTONS:
        return
    if status not in ("idle", "finished"):
        # a question asked through the tool stays open while the agent works: the SDK acknowledges the
        # call at once and the agent is told to finish its turn, so the answer is expected later. Only a
        # question guessed out of prose is stale once work resumed.
        if key in _ASKED and (_ASKED[key].get("src") or "prose") != "tool":
            clear_ask(key, chat_id)
        return
    # the question is as likely to be in the finish summary as in a message: that summary is what the user
    # reads as the answer, and a conversation can end without a single agent MessageEvent
    said = []
    for e in (evs or []):
        if e.get("kind") == "MessageEvent" and e.get("source") == "agent":
            said.append((e.get("timestamp") or "", _canvas.message_text(e)))
        elif (e.get("kind") == "ActionEvent"
              and (e.get("tool_name") or "").startswith("finish")):
            a = e.get("action") or {}
            said.append((e.get("timestamp") or "", str(a.get("message") or a.get("summary") or "")))
    said = [p for p in said if (p[1] or "").strip()]
    if not said:
        return
    text = sorted(said)[-1][1]
    options = extract_options(text)
    if not options:
        return
    if key in _ASKED and _ASKED[key].get("options") == options:
        return
    # a restart used to lose this and offer the same buttons again — three times, one evening
    sig = "|".join(options)
    if ((_records._bindings_of(key) or {}).get(key) or {}).get("ask_sig") == sig:
        return
    multi = wants_multi(text)
    prompt = _i18n.t("tg.ask.tail_multi" if multi else "tg.ask.tail_single")
    keyboard = kb_multi(options, set()) if multi else kb_options(options)
    r = _notify.say_kb(chat_id, prompt, keyboard, thread)
    mid = ((r.get("result") or {}).get("message_id"))
    if mid:
        # the room's last message is the question the buttons answer: the panel's inbox shows it (it was never kept, so
        # every card of a question guessed out of prose had two buttons and no question)
        _ASKED[key] = {"msg": mid, "options": options, "multi": multi, "chosen": set(),
                       "question": prose_question(text), "src": "prose", "asked_at": time.time()}
        ask_save(key, _ASKED[key])
        with _state.LOCK:
            b = (_records._bindings_of(key) or {}).get(key)
            if b is not None:
                b["ask_sig"] = sig
                _state.save_state(_state.STATE)


_RETRY = {}           # binding key -> message id of the open retry offer


def retry_offered(key, chat_id, mid):
    """Remember the retry offer so it can be retired: an offer that outlives its moment misfires."""
    _RETRY[key] = mid
    with _state.LOCK:
        b = (_records._bindings_of(key) or {}).get(key)
        if b is not None:
            b["retry_msg"] = mid
            _state.save_state(_state.STATE)


def clear_retry(key, chat_id, outcome=None):
    """Take the retry keyboard away, leaving what happened in its place."""
    mid = _RETRY.pop(key, None)
    if mid is None:
        mid = ((_records._bindings_of(key) or {}).get(key) or {}).get("retry_msg")
    with _state.LOCK:
        b = (_records._bindings_of(key) or {}).get(key)
        if b is not None and b.pop("retry_msg", None) is not None:
            _state.save_state(_state.STATE)
    if not mid:
        return False
    if outcome:
        _transport.tg("editMessageText", chat_id=chat_id, message_id=mid, text=outcome)
    else:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=mid,
           reply_markup={"inline_keyboard": []})
    return True


def kb_retry():
    return {"inline_keyboard": [[{"text": _i18n.t("tg.ask.btn_retry"), "callback_data": "a:retry"}]]}


def kb_actions():
    """The row that follows every bind: what you actually reach for on a phone."""
    return {"inline_keyboard": [
        [{"text": _i18n.t("tg.ask.btn_pause"), "callback_data": "a:pause"},
         {"text": _i18n.t("tg.ask.btn_resume"), "callback_data": "a:resume"},
         {"text": _i18n.t("tg.ask.btn_stop"), "callback_data": "a:stop"}],
        [{"text": _i18n.t("tg.ask.btn_diff"), "callback_data": "a:diff"},
         {"text": _i18n.t("tg.ask.btn_profile"), "callback_data": "a:profiles"},
         {"text": _i18n.t("tg.ask.btn_cost"), "callback_data": "a:cost"}],
        [{"text": _i18n.t("tg.ask.btn_check"), "callback_data": "a:checknow"}],
    ]}


def kb_profiles():
    lst, _ = _dispatch.profiles()
    rows, row = [], []
    for x in lst:
        row.append({"text": x.get("name"), "callback_data": "p:" + str(x.get("name"))[:50]})
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([{"text": _i18n.t("tg.ask.btn_back_arrow"), "callback_data": "a:back"}])
    return {"inline_keyboard": rows}


def kb_confirm():
    return {"inline_keyboard": [[
        {"text": _i18n.t("tg.ask.btn_allow"), "callback_data": "c:yes"},
        {"text": _i18n.t("tg.ask.btn_deny"), "callback_data": "c:no"},
    ]]}


__all__ = ['_ASKED', '_EITHER_OR', '_HEADING_WORDS', '_INLINE_OPTION', '_MULTI_MARK', '_OPEN_QUESTION', '_OPTION_CUE', '_OPTION_LINE', '_RETRY', '_YESNO', 'answer_ask', 'ask_answer_text', 'ask_deadlines', 'ask_due', 'ask_save', 'ask_state', 'ask_tool_call', 'awaiting', 'clear_ask', 'clear_pick', 'clear_retry', 'either_or_options', 'extract_options', 'is_yesno_question', 'kb_actions', 'kb_confirm', 'kb_multi', 'kb_options', 'kb_profiles', 'kb_retry', 'last_sentence', 'offer_answer', 'offer_asked', 'offer_confirmation', 'panel_answers_ask', 'pick_offered', 'project_picker', 'prose_question', 'retry_offered', 'set_awaiting', 'wants_multi']
