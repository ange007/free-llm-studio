"""`rigcore.telegram.callbacks` - what a pressed inline button does.

`handle_callback` acknowledges the press at once (a callback query expires in about fifteen seconds), checks that the chat and the
person may press it, and then looks the data up in two ordered tables: `CALLBACKS_ANY` (buttons that need no binding: the card
buttons, the project picker, the rig check) and `CALLBACKS_BOUND` (buttons that act on the conversation bound here: pause, retry,
profile, answers, confirmation). One function per button, `cb_<data>(tap)`; `Tap` carries what Telegram sent and the two ways to
answer it (`ack`, `toast`).

Layer 12, the Telegram package.
"""

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.mergecode as _code
import rigcore.common.places as _places
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import decide as _decide
from rigcore import dispatch as _dispatch
from rigcore import git as _git
import rigcore.merge.conflicts as _conflicts
import rigcore.merge.finish as _finish
import rigcore.merge.policy as _policy
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.review.watch as _revwatch
import rigcore.telegram.access as _access
import rigcore.telegram.ask as _ask
import rigcore.telegram.commands as _commands
import rigcore.telegram.topics as _topics
import rigcore.telegram.transport as _transport


CARD_BUTTONS = {"mrg": "merge", "nomrg": "park", "rvskip": "overrule", "rvfix": "fix", "rvtask": "task",
                "rvmin": "minors", "revsub": "reviewer", "pvup": "preview",
                "amstop": "automerge_stop", "amrevert": "revert", "rvbld": "buildfix", "mkmrg": "mark_merged",
                "paidok": "paid_yes", "paidno": "paid_no"}

# the catalogue id of each card button's toast (the text is looked up when the button is pressed, in the language then in effect)
CARD_TOASTS = {prefix: "tg.cb.toast_" + prefix for prefix in CARD_BUTTONS}


def inbound_thread(chat_id, thread):
    """A message or a button from an old topic of a task lands in the task's current topic when the old one has
    no binding of its own (the migration merged it into the task's topic). One with a binding is left alone."""
    if not thread or _records.chat_binding_exists(_text.bkey(chat_id, thread)):
        return thread
    try:
        return _notify.topic_alias(chat_id, thread)[1]
    except Exception:                                            # noqa: BLE001
        return thread


class Tap:
    """One pressed button: what Telegram sent, where it was pressed, and the two ways to answer it. The handlers of the buttons take this."""

    def __init__(self, cq):
        self.cq = cq
        self.data = cq.get("data") or ""
        self.msg = cq.get("message") or {}
        self.chat_id = str((self.msg.get("chat") or {}).get("id"))
        self.thread = inbound_thread(self.chat_id, self.msg.get("message_thread_id"))
        self.cq_id = cq.get("id")
        self.b = None          # the binding of this chat or topic, once read
        self.prefix = ""       # the word before the first colon of the data
        self.cid = None        # the conversation bound here, once known
        self._acked = False

    def ack(self):
        if self._acked:
            return
        self._acked = True
        _transport.tg("answerCallbackQuery", callback_query_id=self.cq_id)

    def toast(self, text, alert=False):
        if not text:
            return
        answer = _transport.tg("answerCallbackQuery", callback_query_id=self.cq_id, text=text[:180], show_alert=alert)
        # The popup is gone once the query has expired - and it always has, for the slow actions. Then the
        # only place the outcome can still be seen is the topic itself.
        if not (answer or {}).get("ok"):
            _notify.say2(self.chat_id, self.thread, text[:300])


def cb_card(tap):
    """The buttons of a card."""
    data, msg, chat_id, prefix, toast = tap.data, tap.msg, tap.chat_id, tap.prefix, tap.toast
    message_id = msg.get("message_id")
    if message_id and prefix != "revsub":
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    cid_act, row_act = _records.goal_row_by_short(data.split(":", 1)[1])
    if not row_act:
        toast(_i18n.t("tg.cb.task_not_found"), True)
        return
    toast(_i18n.t(CARD_TOASTS.get(prefix, "tg.cb.toast_card_default")))
    _decide.card_act(cid_act, CARD_BUTTONS[prefix], source="telegram", message_id=message_id)


def cb_drop(tap):
    """The button `drop:`."""
    data, msg, chat_id, thread, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    short = data.split(":", 1)[1]
    found = None
    try:
        items = _places.every_room(lambda params: _canvas.oh_get("/conversations/search", **params))     # the room a button names may be any room
        for item in items or []:
            if str(item.get("id") or "").startswith(short):
                found = str(item["id"])
    except Exception as e:                                   # noqa: BLE001
        _common.log("remove:", str(e)[:100])
    if not found:
        # The conversation is already gone — then a message about it is about nothing. We remove the line
        # rather than answering with an error to the only action a person can take here.
        if message_id:
            _transport.tg("deleteMessage", chat_id=chat_id, message_id=message_id)
        toast(_i18n.t("tg.cb.drop_gone"))
        return
    toast(_i18n.t("tg.cb.drop_removing"))
    # A line about a conversation goes together with the conversation: otherwise a mention of something that
    # no longer exists stays in General.
    if message_id:
        _transport.tg("deleteMessage", chat_id=chat_id, message_id=message_id)
    for path in ("/conversations/%s/goal/stop", "/conversations/%s/pause"):
        try:
            _canvas.oh_post(path % found, {})
        except Exception:                                    # noqa: BLE001
            pass
    _git.release_claims(found)
    try:
        _canvas.request("delete", "/conversations/" + found, timeout=40)
    except Exception as e:                                   # noqa: BLE001
        _common.log("remove:", str(e)[:100])
    _notify.say2(chat_id, thread, _i18n.t("tg.cb.drop_done", short=short))


def cb_cfapply_cfreject(tap):
    """The button `cfapply:`, `cfreject:`."""
    data, msg, chat_id, thread, cid, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.cid, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    short = data.split(":", 1)[1]
    cid, row = _records.goal_row_by_short(short)
    if not row:
        toast(_i18n.t("tg.cb.task_not_found"), True)
        return
    branch = row.get("branch")
    projects = _records.row_projects(row)
    title = row.get("title") or row.get("objective") or _i18n.t("tg.cb.task_fallback_title")
    conflicts = dict(row.get("conflicts") or {})
    pending = [p for p in projects if (conflicts.get(p) or {}).get("state") == "proposed"]
    if not pending or not branch:
        toast(_i18n.t("tg.cb.cf_no_proposal"), True)
        return
    if data.startswith("cfreject:"):
        toast(_i18n.t("tg.cb.cf_rejecting"))
        for project in pending:
            entry = dict(conflicts[project])
            entry["state"] = "rejected"
            conflicts[project] = entry
        row["conflicts"] = conflicts
        _records.save_goal(cid, row)
        # Exactly today's fallback, unchanged: git_finish_branch() re-attempts the merge, hits
        # the same conflict, sees this key already answered "rejected", and does not dispatch a
        # second resolver - it resets, keeps the branch, and says why, same as before this task.
        results = _finish.git_finish_branch(cid, projects, branch, " ".join(str(title).split())[:110], source="conflict-reject")
        stuck = [p for p, state, _h in results if not _code.landed(state)]
        if stuck:
            _notify.say2(chat_id, thread, _policy.merge_failure_text(results, branch))
        return
    toast(_i18n.t("tg.cb.cf_applying"))
    results = []
    for project in pending:
        entry = conflicts[project]
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        ok, detail, master_commit = _conflicts.apply_conflict_patch(cid, project, branch, entry, title)
        if ok:
            branch_head_then = (entry.get("key") or "").split(":", 1)[0]
            _conflicts._cleanup_merged_branch(cid, project, root, branch, branch_head_then, master_commit)
            entry = dict(entry)
            entry["state"] = "applied"
            results.append((project, _code.MERGED, master_commit))
            # rig-bridge-2026-09-28: apply_conflict_patch() now moves the task file to done/
            # itself, inside its own integration worktree, before the target ever advances - the
            # same design git_finish_branch() already uses. A second, direct move here would run
            # against the owner's tree again, exactly what this task removed.
        else:
            results.append((project, _code.PATCH_FAILED, detail))
        conflicts[project] = entry
    row["conflicts"] = conflicts
    merged = [r for r in results if r[1] == _code.MERGED]
    row["committed"] = True
    row["merged"] = bool(merged) or bool(row.get("merged"))
    _records.save_goal(cid, row)
    # Unconditional, same as git_finish_branch()'s own end: a project stays claimed by nobody
    # once its merge attempt (by whichever path) is done, success or failure alike.
    try:
        _git.release_claims(cid)
    except Exception as e:                                   # noqa: BLE001
        _common.log("claim:", "not released: %s" % str(e)[:100])
    if merged:
        _notify.say2(chat_id, thread, _i18n.t(
            "tg.cb.cf_merged", target=_git.merge_target(projects),
            merged=", ".join("%s %s" % (p, h) for p, s, h in results if s == _code.MERGED)))
    stuck = [r for r in results if r[1] != _code.MERGED]
    if stuck:
        _notify.say2(chat_id, thread, _policy.merge_failure_text(results, branch))


def cb_ok_no(tap):
    """The button `ok:`, `no:`."""
    data, msg, chat_id, thread, b, cid, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.b, tap.cid, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    short = data.split(":", 1)[1]
    cid = (b or {}).get("conversation_id") or ""
    if not cid.startswith(short):
        found = _canvas.find_conversation(short) or {}
        cid = found.get("agent_cid") or found.get("id") or ""
    if not cid:
        toast(_i18n.t("tg.cb.conv_not_found"), True)
        return
    accept = data.startswith("ok:")
    try:
        _canvas.oh_post("/conversations/%s/events/respond_to_confirmation" % cid,
                {"accept": accept,
                 "reason": "" if accept else _i18n.t("tg.cb.deny_reason")})
    except Exception as e:
        toast(_i18n.t("tg.cb.failed", err=str(e)[:80]), True)
        return
    toast(_i18n.t("tg.cb.toast_allowed" if accept else "tg.cb.toast_denied"))
    _notify.say2(chat_id, thread,
         _i18n.t("tg.cb.say_allowed" if accept else "tg.cb.say_denied"))


def cb_heavy(tap):
    """The button `heavy:`."""
    data, msg, chat_id, thread, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.toast
    message_id = msg.get("message_id")
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    if data == "heavy:stay":
        toast(_i18n.t("tg.cb.heavy_stay"))
        return
    toast(_i18n.t("tg.cb.heavy_handover"))
    # `/next` already knows how to ask a conversation to hand over and open a new one — I do not duplicate that logic.
    _commands.handle(chat_id, "/next продовжити цю ж задачу з чистим контекстом", thread)


def cb_use(tap):
    """The button `use:`."""
    data, msg, chat_id, thread, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.toast
    # The same path as the /use command: find it, give it a topic, bind it. Two implementations of one action
    # would sooner or later diverge.
    message_id = msg.get("message_id")

    def drop_keyboard():
        # The offer is one-shot: while the button stayed in place, every repeated press created another topic —
        # `ensure_topic` without a thread makes a new one each time.
        if message_id:
            _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
               reply_markup={"inline_keyboard": []})

    found = _canvas.find_conversation(data[4:])
    if not found:
        drop_keyboard()
        toast(_i18n.t("tg.cb.use_not_found"), True)
        return
    already = None
    for key, row in _records.binding_rows():
        if (row or {}).get("conversation_id") != found["id"]:
            continue
        tail = key.split(":")[-1]
        other = int(tail) if tail.isdigit() else None
        # A binding to a deleted topic is not "already in progress" but litter: without this check the
        # conversation could never be bound anywhere again.
        if other and not _topics.topic_alive(chat_id, other):
            with _state.LOCK:
                if _records.discard_binding(key):
                    _state.save_state(_state.STATE)
            _common.log("binding removed - topic", other, "is gone")
            continue
        already = key
        break
    if already:
        drop_keyboard()
        toast(_i18n.t("tg.cb.use_elsewhere"))
        return
    if _revwatch.is_reviewer(found["id"]):
        drop_keyboard()
        toast(_i18n.t("tg.cb.use_reviewer"), True)
        return
    target = _topics.ensure_topic(chat_id, thread, _text.clean_title(found) or found["id"][:8])
    _topics.bind(chat_id, found["id"], thread=target, named=bool(_text.clean_title(found)))
    drop_keyboard()
    toast(_i18n.t("tg.cb.use_toast"))
    _notify.say2(chat_id, target, _i18n.t("tg.cb.use_say", title=_text.clean_title(found) or found["id"][:8]))
    # A binding broadcasts only what comes next, so the task the conversation started from has to be shown.
    _topics.bind_recap(chat_id, target, found["id"])


def cb_a_profiles(tap):
    """The button `a:profiles`."""
    chat_id, thread, toast = tap.chat_id, tap.thread, tap.toast
    _notify.say_kb(chat_id, _i18n.t("tg.cb.profile_prompt"), _ask.kb_profiles(), thread)
    toast(_i18n.t("tg.cb.profile_toast"))


def cb_a_back(tap):
    """The button `a:back`."""
    chat_id, thread, toast = tap.chat_id, tap.thread, tap.toast
    _notify.say_kb(chat_id, _i18n.t("tg.cb.manage_prompt"), _ask.kb_actions(), thread)
    toast("")


# the picker shows up on a topic with nothing bound yet, so all of its callbacks have to be
# handled before the "is this bound?" guard below
def cb_project_group(tap):
    """The button `ng:`."""
    data, msg, chat_id, thread, toast = tap.data, tap.msg, tap.chat_id, tap.thread, tap.toast
    container = data[3:]
    prompt = (_i18n.t("tg.cb.packages_in", container=container) if container else
              _i18n.t("tg.cb.which_project"))
    keyboard = _ask.project_picker(container or None)
    # edit in place: sending a new card would leave the previous one live, and both could still
    # create a conversation
    mid = (msg or {}).get("message_id")
    edited = False
    if mid:
        d = _transport.tg("editMessageText", chat_id=chat_id, message_id=mid, text=prompt,
               reply_markup=keyboard)
        edited = bool(d.get("ok"))
        if edited:
            _ask.pick_offered(_text.bkey(chat_id, thread), mid)
    if not edited:
        r = _notify.say_kb(chat_id, prompt, keyboard, thread)
        _ask.pick_offered(_text.bkey(chat_id, thread), ((r or {}).get("result") or {}).get("message_id"))
    toast(container or _i18n.t("tg.cb.all_projects"))


def cb_project_new(tap):
    """The button `nn:`."""
    chat_id, thread, toast = tap.chat_id, tap.thread, tap.toast
    key = _text.bkey(chat_id, thread)
    _ask.clear_pick(key, chat_id, _i18n.t("tg.cb.new_project_cleared"))
    _ask.set_awaiting(key, "new_project")
    _notify.say2(chat_id, thread, _i18n.t("tg.cb.new_project_ask", root=_config.CANVAS_PROJECT_ROOT))
    toast(_i18n.t("tg.cb.new_project_toast"))


def cb_project_pick(tap):
    """The button `np:`."""
    data, chat_id, thread, toast = tap.data, tap.chat_id, tap.thread, tap.toast
    name = data[3:]
    key = _text.bkey(chat_id, thread)
    # "-" is a deliberate no-project conversation, working dir /workspace
    if name != "-" and name not in _git.known_projects():
        toast(_i18n.t("tg.cb.no_such_project"), True)
        return
    # The choice is made in General while the work will happen in a topic — so it must be remembered on the
    # topic, otherwise the setting stays in a room where nobody works and governs the next task.
    if _topics.is_forum(chat_id) and not thread:
        thread = _topics.ensure_topic(chat_id, thread, ("🆕 " + name) if name != "-" else _i18n.t("tg.cb.topic_new_task"))
        tap.thread = thread              # toast() answers in the topic the work moves to
        key = _text.bkey(chat_id, thread)
    with _state.LOCK:
        _records.binding_for_update(key)
    _records.set_binding_projects(key, [] if name == "-" else [name])
    _ask.set_awaiting(key, "no_project" if name == "-" else None)
    toast(_i18n.t("tg.cb.no_project") if name == "-" else _i18n.t("tg.cb.project_toast", name=name))
    # The text of the task that was waiting for an answer travels with the command — otherwise choosing a
    # project would cost the user retyping the task.
    pending = ""
    with _state.LOCK:
        row = (_records._bindings_of(key) or {}).get(key) or {}
        pending = row.pop("pending_task", "") or ""
        if pending:
            _state.save_state(_state.STATE)
    _commands.handle(chat_id, ("/new " + pending) if pending else "/new", thread)


# Above the binding guard on purpose: "is anything lying to me" is a question about the rig, not about
# this topic's conversation, and it has to work in a topic bound to nothing.
def cb_a_checknow(tap):
    """The button `a:checknow`."""
    msg, chat_id, thread, toast = tap.msg, tap.chat_id, tap.thread, tap.toast
    message_id = msg.get("message_id")
    # Take the button away first - the one-shot pattern this file already uses for retry. It is the
    # weakest of the guards (the real ones are the flock and the cooldown on 104) but it stops the
    # double-tap before it becomes an ssh call.
    if message_id:
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    toast(_i18n.t("tg.cb.check_started"))
    _commands.start_rig_check(chat_id, thread)


def cb_a_pause_resume_stop(tap):
    """The button `a:pause`, `a:resume`, `a:stop`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    action = data.split(":")[1]
    if action == "resume":
        ok, why = _admission.may_resume(cid, operator=True)         # a resume is a start: the one gate (a person's own: it lifts their stop)
        if not ok:
            toast(_admission.queue_owner_resume(cid, why) or _i18n.t("tg.cb.not_allowed", why=why[:150]))      # a full rig queues it (`common.ownerstarts`)
            return
    _canvas.agent_control(cid, action)
    if action != "resume":
        _records.note_pause(cid, "telegram button", "a person asked for it")
    if action == "stop":
        _records.mark_operator_stop(cid, "telegram stop button")  # nothing automatic wakes it again
    label = _i18n.t("tg.cb.label_" + action)
    toast(label)
    # a toast vanishes; stopping an agent is worth being able to scroll back to
    _notify.say(chat_id, _i18n.t("tg.cb.say_" + action), thread=thread)


def cb_a_retry(tap):
    """The button `a:retry`."""
    chat_id, thread, cid, toast = tap.chat_id, tap.thread, tap.cid, tap.toast
    previous = _commands.last_user_text(cid)
    key = _text.bkey(chat_id, thread)
    if previous:
        # take the button away first: a second tap would run the task twice
        ok, why = _admission.may_resume(cid, operator=True)
        if not ok:
            toast(_admission.queue_owner_resume(cid, why) or _i18n.t("tg.cb.not_allowed", why=why[:150]))
            return
        if not _ask.clear_retry(key, chat_id, _i18n.t("tg.cb.retried", text=previous[:300])):
            _notify.say(chat_id, _i18n.t("tg.cb.retried", text=previous[:200]), thread=thread)
        _canvas.send_message(cid, previous)
        _common.poll_now(key)
        toast(_i18n.t("tg.cb.sent_again"))
        return
    # No user message to repeat - every room the panel or `room-outcome-audit` dispatches is
    # like this (`dispatch_task` deliberately sends no opening message), and a Telegram room can
    # error before its first reply too. Resending has nothing to resend, so this falls back to
    # what review-server's own panel "run" button does instead: resume execution from wherever
    # the room stopped (`canvas_run`) - that needs no prior message at all.
    ok, why = _admission.may_resume(cid, operator=True)   # a resume is a start: the same gate as every other (a person's own)
    if not ok:
        toast(_admission.queue_owner_resume(cid, why) or _i18n.t("tg.cb.not_allowed", why=why[:150]))
        return
    _canvas.canvas_run(cid)
    if not _ask.clear_retry(key, chat_id, _i18n.t("tg.cb.resumed_silent")):
        _notify.say(chat_id, _i18n.t("tg.cb.resumed_silent_say"), thread=thread)
    _common.poll_now(key)
    toast(_i18n.t("tg.cb.resumed"))


def cb_a_diff(tap):
    """The button `a:diff`."""
    chat_id, thread, toast = tap.chat_id, tap.thread, tap.toast
    toast(_i18n.t("tg.cb.diff_toast"))
    _commands.handle(chat_id, "/diff", thread)


def cb_a_cost(tap):
    """The button `a:cost`."""
    chat_id, thread, toast = tap.chat_id, tap.thread, tap.toast
    toast(_i18n.t("tg.cb.cost_toast"))
    _commands.handle(chat_id, "/cost", thread)


def cb_profile_pick(tap):
    """The button `p:`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    name = data[2:]
    r = _dispatch.switch_profile(cid, name)
    toast(_i18n.t("tg.cb.profile_set_toast", model=r.get("model") or name))
    _notify.say(chat_id, _i18n.t("tg.cb.profile_set_say", name=r.get("name") or name, model=r.get("model") or "?"),
        thread=thread)


def cb_multi_toggle(tap):
    """The button `m:`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    key = _text.bkey(chat_id, thread)
    st = _ask.ask_state(key) or {}
    options = st.get("options") or []
    if not options:
        toast(_i18n.t("tg.cb.question_stale"), True)
        return
    arg = data[2:]
    if arg != "done":
        try:
            n = int(arg)
            options[n]
        except Exception:
            toast(_i18n.t("tg.cb.no_such_option"), True)
            return
        chosen = set(st.get("chosen") or ())
        chosen.symmetric_difference_update({n})     # tap toggles
        st["chosen"] = chosen
        _ask._ASKED[key] = st
        _ask.ask_save(key, st)
        _transport.tg("editMessageReplyMarkup", chat_id=chat_id, message_id=st.get("msg"),
           reply_markup=_ask.kb_multi(options, chosen))
        toast(_i18n.t("tg.cb.option_added" if n in chosen else "tg.cb.option_removed", option=options[n][:50]))
        return
    chosen = sorted(st.get("chosen") or ())
    if not chosen:
        toast(_i18n.t("tg.cb.pick_one"), True)
        return
    answer = _ask.ask_answer_text(options, chosen)
    _ask.answer_ask(key, chat_id, cid, answer, _i18n.t("tg.cb.you_answered", answer=answer))
    toast(_i18n.t("tg.cb.sent_n", n=len(chosen)))


def cb_reply_option(tap):
    """The button `r:`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    arg = data[2:]
    st = _ask.ask_state(_text.bkey(chat_id, thread)) or {}
    if arg == "cancel":
        _ask.clear_ask(_text.bkey(chat_id, thread), chat_id, _i18n.t("tg.cb.reply_as_text"))
        toast(_i18n.t("tg.cb.reply_wait_text"))
        return
    try:
        answer = (st.get("options") or [])[int(arg)]
    except Exception:
        toast(_i18n.t("tg.cb.option_stale"), True)
        return
    _ask.answer_ask(_text.bkey(chat_id, thread), chat_id, cid, answer, _i18n.t("tg.cb.you_answered", answer=answer))
    toast(_i18n.t("tg.cb.sent_answer", answer=answer[:60]))


def cb_confirmation(tap):
    """The button `c:`."""
    data, chat_id, thread, cid, toast = tap.data, tap.chat_id, tap.thread, tap.cid, tap.toast
    accept = data == "c:yes"
    _canvas.respond_confirmation(cid, accept)
    toast(_i18n.t("tg.cb.confirmed" if accept else "tg.cb.toast_denied"))
    _canvas.clear_pending(_text.bkey(chat_id, thread), chat_id,
                  _i18n.t("tg.cb.clear_allowed" if accept else "tg.cb.clear_denied"))


CALLBACKS_ANY = (
    (lambda data, prefix: prefix in CARD_BUTTONS, cb_card),
    (lambda data, prefix: data.startswith("drop:"), cb_drop),
    (lambda data, prefix: data.startswith("cfapply:") or data.startswith("cfreject:"), cb_cfapply_cfreject),
    (lambda data, prefix: data.startswith("ok:") or data.startswith("no:"), cb_ok_no),
    (lambda data, prefix: data.startswith("heavy:"), cb_heavy),
    (lambda data, prefix: data.startswith("use:"), cb_use),
    (lambda data, prefix: data == "a:profiles", cb_a_profiles),
    (lambda data, prefix: data == "a:back", cb_a_back),
    (lambda data, prefix: data.startswith("ng:"), cb_project_group),
    (lambda data, prefix: data == "nn:", cb_project_new),
    (lambda data, prefix: data.startswith("np:"), cb_project_pick),
    (lambda data, prefix: data == "a:checknow", cb_a_checknow),
)

CALLBACKS_BOUND = (
    (lambda data, prefix: data in ("a:pause", "a:resume", "a:stop"), cb_a_pause_resume_stop),
    (lambda data, prefix: data == "a:retry", cb_a_retry),
    (lambda data, prefix: data == "a:diff", cb_a_diff),
    (lambda data, prefix: data == "a:cost", cb_a_cost),
    (lambda data, prefix: data.startswith("p:"), cb_profile_pick),
    (lambda data, prefix: data.startswith("m:"), cb_multi_toggle),
    (lambda data, prefix: data.startswith("r:"), cb_reply_option),
    (lambda data, prefix: data.startswith("c:"), cb_confirmation),
)


def handle_callback(cq):
    """Inline buttons. Same actions as the commands, minus the typing."""
    tap = Tap(cq)
    data, chat_id, thread, toast = tap.data, tap.chat_id, tap.thread, tap.toast

    # Acknowledged before anything slow happens: a callback query expires in about fifteen seconds, and
    # these actions can take a minute. Without this the button spins, the answer is refused as "query is too
    # old", and the tap looks ignored (measured 2026-09-07, three taps in a row).
    tap.ack()

    _records.binding(chat_id, thread)               # selects that topic's backend (or the default) as it reads the binding

    # We compare as strings: the id comes from Telegram as a number, and in the list it may be stored any way.
    # One type mismatch disabled every button while the text commands kept working — and that is exactly why it
    # hid for hours.
    if str(chat_id) not in {str(c) for c in _notify.allowed_chats()}:
        toast(_i18n.t("tg.cb.no_access"), True)
        return

    # The chat may press; this decides whether *this member of it* may press this particular button.
    # Read-only buttons never reach the allowlist, so an empty TG_ALLOWED_USERS changes nothing here.
    if not _access.actor_may(cq, not _access.callback_is_open(data)):
        toast(_access.DENIED_TEXT, True)
        return

    b = _records.binding(chat_id, thread)
    # the-panel-is-where-a-card-lives: a card's button runs card_act - the code the panel's button runs.
    # Every prefix of `CARD_BUTTONS` is `cb_card`'s alone (the per-button copies of merge, park, overrule, fix, task, minors and reviewer are
    # deleted, 2026-10-26: unreachable behind `cb_card`, and a second copy of the merge and overrule rules).
    prefix = data.split(":", 1)[0]
    tap.b, tap.prefix = b, prefix

    for matches, handler in CALLBACKS_ANY:
        if matches(data, prefix):
            handler(tap)
            return

    if not b:
        toast(_i18n.t("tg.cb.unbound"), True)
        return
    cid = b["conversation_id"]
    tap.cid = cid

    try:
        for matches, handler in CALLBACKS_BOUND:
            if matches(data, prefix):
                handler(tap)
                return
    except Exception as e:
        toast(str(e)[:150], True)
        return
    toast("")


__all__ = ['CALLBACKS_ANY', 'CALLBACKS_BOUND', 'CARD_BUTTONS', 'CARD_TOASTS', 'Tap', 'cb_a_back', 'cb_a_checknow', 'cb_a_cost', 'cb_a_diff', 'cb_a_pause_resume_stop', 'cb_a_profiles', 'cb_a_retry', 'cb_card', 'cb_cfapply_cfreject', 'cb_confirmation', 'cb_drop', 'cb_heavy', 'cb_multi_toggle', 'cb_ok_no', 'cb_profile_pick', 'cb_project_group', 'cb_project_new', 'cb_project_pick', 'cb_reply_option', 'cb_use', 'handle_callback', 'inbound_thread']
