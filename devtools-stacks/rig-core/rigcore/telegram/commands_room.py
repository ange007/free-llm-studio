"""`rigcore.telegram.commands_room` - the commands that start, steer or end a room: `/new`, `/reload`, `/stop` `/pause` `/resume`,
`/clear`, `/task`, `/next`, `/sync`, `/use` and `/active`, `/merge` `/park` `/fix`, `/close` and `/delete`, `/unbind`, `/branch`,
`/orphans`. Each is `cmd_<word>(chat_id, text, thread, cmd, rest)`; `commands.COMMAND_HANDLERS` maps the word to it.

Layer 12, the Telegram package.
"""
import re
from datetime import datetime


from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.mergecode as _code
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.newproject as _newproject
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import dispatch as _dispatch
from rigcore import git as _git
from rigcore import lanes as _lanes
import rigcore.merge.finish as _finish
import rigcore.merge.policy as _policy
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.review.claim as _revclaim
import rigcore.review.fixround as _revfixround
import rigcore.review.watch as _revwatch
from rigcore import room as _room
import rigcore.supervise.nudges as _nudges
import rigcore.telegram.ask as _ask
import rigcore.telegram.stream as _stream
import rigcore.telegram.topics as _topics
import rigcore.telegram.transport as _transport
import rigcore.telegram.commands as _commands


NEW_PROJECT_RE = _newproject.NAME_RE          # the one name rule, shared with the panel form (rigcore.common.newproject)


def cmd_new(chat_id, text, thread, cmd, rest):
    """The command `/new`."""
    placeholder_topic = None
    if rest and not _records.binding_projects(_text.bkey(chat_id, thread)):
        found = _git.mentioned_projects(rest)
        if found:
            key = _text.bkey(chat_id, thread)
            with _state.LOCK:
                _state.STATE.setdefault("bindings", {}).setdefault(key, {})
            _records.set_binding_projects(key, found)
    # A task with text but without a project: ask, and hold the text. Such a call used to open a conversation
    # in the /workspace root silently, and the agent began by working out where it was.
    # General in a forum is not a workplace: the conversation will move to a new topic anyway, so a project
    # remembered there would decide for a future topic. We always ask.
    general = _topics.is_forum(chat_id) and not thread
    remembered = [] if general else (_records.binding_projects(_text.bkey(chat_id, thread)) or [])
    if rest and not remembered \
            and _ask.awaiting(_text.bkey(chat_id, thread)) != "no_project" and _git.known_projects():
        key = _text.bkey(chat_id, thread)
        with _state.LOCK:
            _state.STATE.setdefault("bindings", {}).setdefault(key, {})["pending_task"] = rest
            _state.save_state(_state.STATE)
        r = _notify.say_kb(chat_id, _i18n.t("tg.room.new_pick_project_task"),
                   _ask.project_picker(), thread)
        _ask.pick_offered(key, ((r or {}).get("result") or {}).get("message_id"))
        return
    if not rest:
        projects = [] if (_topics.is_forum(chat_id) and not thread) else (_records.binding_projects(_text.bkey(chat_id, thread)) or [])
        # "no project" is a real choice, not a missing one: the GUI opens such conversations all the
        # time, and `canvas_working_dir([])` already points at /workspace, where every project is
        # visible. The picker just never offered it.
        chose_none = _ask.awaiting(_text.bkey(chat_id, thread)) == "no_project"
        if not projects and not chose_none:
            # no need to make the user run a setup command first: offer what is there
            if _git.known_projects():
                r = _notify.say_kb(chat_id, _i18n.t("tg.room.new_pick_project_open"),
                           _ask.project_picker(), thread)
                _ask.pick_offered(_text.bkey(chat_id, thread),
                             ((r or {}).get("result") or {}).get("message_id"))
            else:
                _notify.say2(chat_id, thread, _i18n.t("tg.room.new_no_projects"))
            return
        # read-only orientation, not an assumption of what the user actually wants: the topic name
        # comes from a neutral placeholder below, not from this, and the real title still arrives
        # on its own once the user says what the task is
        # nothing to report and nothing to do yet: the topic exists so a task can land in it
        if chose_none:
            _ask.set_awaiting(_text.bkey(chat_id, thread), None)
        rest = _i18n.tr("opened_ahead_of_time")
        placeholder_topic = _i18n.t("tg.room.new_task_topic")
    # in a forum, give the task its own topic instead of piling into General
    target = _topics.ensure_topic(chat_id, thread, placeholder_topic or rest)
    # the topic's own tier and project context apply to what it starts
    tier = _records.binding_tier(_text.bkey(chat_id, target)) or _records.binding_tier(_text.bkey(chat_id, thread))
    prefix = _commands.project_prefix(_text.bkey(chat_id, target)) or _commands.project_prefix(_text.bkey(chat_id, thread))
    if prefix:
        rest = prefix + rest
    _notify.say(chat_id, _i18n.t("tg.room.new_creating"), thread=target)
    try:
        # the topic's projects decide where a Canvas conversation starts;
        # on the app backend this argument is ignored
        c = _dispatch.start_conversation(rest, projects=(
            _records.binding_projects(_text.bkey(chat_id, target))
            or _records.binding_projects(_text.bkey(chat_id, thread))),
            tools_profile=_dispatch._profile_for(chat_id, target, thread, rest), topic_by_caller=True)
    except Exception as e:
        _notify.say(chat_id, _i18n.t("tg.room.new_create_failed", error=str(e)[:400]), thread=target)
        return
    if not c:
        _notify.say(chat_id, _i18n.t("tg.room.new_slow"),
            thread=target)
        return
    # `thread` here is still where the picker was tapped — with /new in General, `target` is a
    # freshly created topic whose binding never held `pick_msg`. And before bind(), which rebuilds
    # the entry and keeps only BINDING_PREFS, dropping that note.
    _ask.clear_pick(_text.bkey(chat_id, thread), chat_id,
               _i18n.t("tg.room.new_project_label",
                       projects=", ".join(projects) if projects else _i18n.t("tg.room.no_project")))
    thread = target
    # a placeholder topic is renamed from the user's own first real message (below), not from the
    # title Canvas generates out of "wait for instructions"
    _topics.bind(chat_id, c["id"], thread=thread, named=bool(placeholder_topic))
    note = ""
    # the pinned tier was computed above and then never used: a topic pinned to `code`
    # still started on whatever the settings default was
    if tier:
        try:
            r = _dispatch.switch_profile(c["id"], tier)
            note = _common.NL + _i18n.t("tg.room.new_tier_set", tier=(r or {}).get("model") or tier)
        except Exception as e:
            note = _common.NL + _i18n.t("tg.room.new_tier_failed", tier=tier, error=str(e)[:120])
    elif not placeholder_topic:
        # only guess a tier from a task the user actually described: the orientation wording for a
        # bare /new is ours, and reading it back would route on our own words
        moved = _lanes.auto_tier(_text.bkey(chat_id, thread), c["id"], rest)
        if moved:
            note = _common.NL + _i18n.t("tg.room.new_tier_auto", tier=str(moved).split("/")[-1])
    _notify.say2(chat_id, thread, _i18n.t("tg.room.new_bound", cid=c["id"][:8], title=_text.clean_title(c)[:80], note=note))
    try:
        gone = _dispatch.mcp_tools_missing(c["id"])
        if gone:
            _notify.say2(chat_id, thread,
                 _i18n.t("tg.room.new_tools_missing", tools=", ".join(gone)))
    except Exception as exc:                      # noqa: BLE001 - a check must not break creation
        _common.log("mcp check: %s" % exc)


def cmd_reload_full(chat_id, text, thread, cmd, rest):
    """The command `/reload` / `/full`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.first_active_or_new"))
        return
    # no conversation_id: a real message, not a crash - set_topic_label() can leave a binding with a topic_name and no
    # conversation_id if whatever created the topic never finished binding a room to it.
    if "conversation_id" not in b:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.reload_no_conversation"))
        return
    cid = b["conversation_id"]
    n = None
    if rest.strip().isdigit():
        n = max(1, min(int(rest.strip()), 500))
    # recreating the topic is the only way a bot can clear one
    if thread and _topics.can_manage_topics(chat_id):
        conv = _canvas.find_conversation(cid[:8]) or {}
        name = _text.clean_title(conv) or cid[:8]
        _transport.tg("deleteForumTopic", chat_id=chat_id, thread=thread)
        _topics.unbind(chat_id, thread)
        _records.topic_forget(chat_id, thread)
        thread = _topics.create_topic(chat_id, name)
        _topics.bind(chat_id, cid, thread=thread, named=True)
        _notify.say(chat_id, _i18n.t("tg.room.reload_recreated"), thread=thread)
    else:
        _notify.say(chat_id, _i18n.t("tg.room.reload_no_clean"),
            thread=thread)
    sent = _stream.dump_history(chat_id, cid, n, thread)
    # start streaming from now, not from the beginning of the replay
    # Only the newest timestamp is needed — reading the whole history for it makes no sense.
    evs = _canvas.fetch_events(cid, limit=1)
    newest = max([e.get("timestamp") or "" for e in evs] or [""])
    if newest:
        with _state.LOCK:
            cur = (_records._bindings_of(_text.bkey(chat_id, thread)) or {}).get(_text.bkey(chat_id, thread))
            if cur:
                cur["last_ts"] = newest
                _state.save_state(_state.STATE)
    _notify.say(chat_id, _i18n.t("tg.room.reload_done", count=sent), thread=thread)


def cmd_stop_pause_resume(chat_id, text, thread, cmd, rest):
    """The command `/stop` / `/pause` / `/resume`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.first_active_or_new"))
        return
    action = cmd.strip("/")
    try:
        if action == "resume":
            ok, why = _admission.may_resume(b["conversation_id"], operator=True)   # a resume is a start: the one gate (a person's own: it lifts their stop)
            if not ok:
                _notify.say2(chat_id, thread, _admission.queue_owner_resume(b["conversation_id"], why) or _i18n.t("tg.room.resume_refused", why=why[:300]))
                return
        _canvas.agent_control(b["conversation_id"], action)
        if action != "resume":
            _records.note_pause(b["conversation_id"], "telegram /%s" % action, "a person asked for it")
        if action == "stop":
            _records.mark_operator_stop(b["conversation_id"], "telegram /stop")      # nothing automatic wakes it again
    except Exception as e:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.control_failed", error=str(e)[:300]))
        return
    _notify.say2(chat_id, thread, _i18n.t("tg.room.control_done_" + action))


def cmd_next(chat_id, text, thread, cmd, rest):
    """The command `/next`."""
    key = _text.bkey(chat_id, thread)
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.topic_unbound"))
        return
    want = rest.strip()
    if not want:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.next_usage"))
        return

    stamp = datetime.utcnow().isoformat()
    _records._set_stage(key, next_task=want, next_asked_at=stamp)
    if _room.inject(key, b["conversation_id"], _i18n.tr("handoff_request")):
        _notify.say2(chat_id, thread, _i18n.t("tg.room.next_asked"))
    else:
        _records._set_stage(key, next_task="", next_asked_at="")
        _notify.say2(chat_id, thread, _i18n.t("tg.room.next_send_failed"))


def cmd_branch_branches(chat_id, text, thread, cmd, rest):
    """The command `/branch` / `/branches`."""
    b = _records.binding(chat_id, thread)
    if cmd == "/branches":
        rows = _git.task_branches()
        if not rows:
            _notify.say2(chat_id, thread, _i18n.t("tg.room.branches_none"))
            return
        _notify.say2(chat_id, thread, _i18n.t("tg.room.branches_header") + _common.NL + _common.NL + _common.NL.join(
            _i18n.t("tg.room.branches_row", branch=branch, project=project, owner=owner)
            for project, branch, owner in rows))
        return
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.topic_unbound"))
        return
    cid = b["conversation_id"]
    projects = _git.conversation_projects(cid)
    want = rest.strip()
    if not want:
        row = _records.recall_goal(cid) or {}
        lines = []
        lines.append(_i18n.t("tg.room.branch_state_branch",
                             branch=row.get("branch") or _i18n.t("tg.room.branch_none")))
        lines.append(_i18n.t("tg.room.branch_state_projects", projects=", ".join(projects) or _i18n.t("tg.room.undetermined")))
        for project, head, dirty, commit in _git.branch_state(projects):
            lines.append(_i18n.t("tg.room.branch_state_row", project=project, head=head, dirty=dirty, commit=commit))
        held = [p for p in projects if (_git.claim_of(p)[0] or "") == cid]
        lines.append(_i18n.t("tg.room.branch_state_held", projects=", ".join(held) or _i18n.t("tg.room.none_held")))
        lines.append("")
        lines.append(_i18n.t("tg.room.branch_state_hint"))
        _notify.say2(chat_id, thread, _common.NL.join(lines))
        return
    if not projects:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.branch_no_project"))
        return
    if want in ("master", "none", "-"):
        done, freed = _git.detach_branch(cid, projects)
        _notify.say2(chat_id, thread,
             _i18n.t("tg.room.branch_detached", moved=", ".join("%s -> %s" % pair for pair in done),
                     freed=", ".join(freed) or _i18n.t("tg.room.nothing")))
        return
    if not re.match(r"^[A-Za-z0-9._/-]+$", want):
        _notify.say2(chat_id, thread, _i18n.t("tg.room.branch_bad_name"))
        return
    switched, busy = _git.attach_branch(cid, want, projects, title=_text.clean_title(b))
    if switched is None:
        _notify.say2(chat_id, thread,
             _i18n.t("tg.room.branch_busy", busy=", ".join("%s (%s)" % pair for pair in busy)))
        return
    _notify.say2(chat_id, thread,
         _i18n.t("tg.room.branch_attached", branch=want, moved=", ".join("%s -> %s" % pair for pair in switched)))


def cmd_clear(chat_id, text, thread, cmd, rest):
    """The command `/clear`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.topic_unbound"))
        return
    key = _text.bkey(chat_id, thread)
    cid = b["conversation_id"]
    want = rest.strip()

    try:
        r = _canvas.request("post", "/conversations/%s/condense" % cid, timeout=120)
        ok = r.status_code < 300
    except Exception as e:                        # noqa: BLE001 - reported, not raised
        _notify.say2(chat_id, thread, _i18n.t("tg.room.clear_failed", error=str(e)[:200]))
        return
    if not ok:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.clear_refused", status=r.status_code, body=r.text[:150]))
        return

    # The bridge's own notes belong to the task that just ended: the files it warned about re-reading, the
    # pinned goal, the log of instructions. Carrying them into the next task is how old work comes back.
    _records._set_stage(key, reread_told="", goal_pin_at="", user_notes=[], task_text=want or "")

    if want:
        text = _i18n.tr("compact_new_task", want)
        sent = _room.inject(key, cid, text)
        _notify.say2(chat_id, thread, _i18n.t("tg.room.clear_done_task",
                                              note="" if sent else _i18n.t("tg.room.clear_not_delivered")))
    else:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.clear_done"))


def cmd_task(chat_id, text, thread, cmd, rest):
    """The command `/task`."""
    key = _text.bkey(chat_id, thread)
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.topic_unbound"))
        return
    want = rest.strip()
    if not want:
        current = (_records._stage(key).get("task_text") or "").strip()
        _notify.say2(chat_id, thread, (_i18n.t("tg.room.task_current") + _common.NL + current) if current else
             _i18n.t("tg.room.task_none"))
        return
    if want == "-":
        _records._set_stage(key, task_text="", goal_pin_at="")
        _notify.say2(chat_id, thread, _i18n.t("tg.room.task_cleared"))
        return

    _records._set_stage(key, task_text=want, goal_pin_at="")
    try:
        # `/task <text>` is the person speaking too — the same sample of their language
        _nudges.remember_user_prose(key, want)
    except Exception as e:                        # noqa: BLE001 - bookkeeping must not block a task
        _common.log("language:", str(e)[:120])
    text = _i18n.tr("new_task_announced", _common.NL, _common.NL, want, _common.NL)
    if _room.inject(key, b["conversation_id"], text):
        _notify.say2(chat_id, thread, _i18n.t("tg.room.task_announced"))
    else:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.task_send_failed"))


def cmd_orphans(chat_id, text, thread, cmd, rest):
    """The command `/orphans`."""
    rows = []
    for c in _canvas.orphan_conversations()[:15]:
        rows.append("/active %s   %-9s %s" % (c["id"][:8], c.get("execution_status") or "?",
                                              re.sub(r"\s+", " ", c.get("title") or "")[:38]))
    _notify.say2(chat_id, thread,
         (_i18n.t("tg.room.orphans_header") + "\n\n" + "\n".join(rows))
         if rows else _i18n.t("tg.room.orphans_none"))


def cmd_sync(chat_id, text, thread, cmd, rest):
    """The command `/sync`."""
    n = 5
    force = "force" in rest.lower() or "all" in rest.lower()
    digits = [w for w in rest.split() if w.isdigit()]
    if digits:
        n = max(1, min(int(digits[0]), 15))
    # a topic deleted in Telegram leaves its binding behind, which otherwise makes
    # /sync report that there is nothing to do
    gone = _topics.prune_dead_topics(chat_id)
    if gone:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.sync_pruned", count=gone))
    here = _backend.cur_backend()
    already = {} if force else _topics.bound_conversations(chat_id, backend=here)
    todo = [c for c in _canvas.all_conversations(25) if c.get("id") not in already][:n]
    if not todo:
        _notify.say2(chat_id, thread,
             _i18n.t("tg.room.sync_nothing_new", backend=here))
        return
    _notify.say2(chat_id, thread, _i18n.t("tg.room.sync_pulling", count=len(todo), backend=here,
         suffix=_i18n.t("tg.room.sync_own_topics") if _topics.is_forum(chat_id) else ""))
    done = []
    for c in todo:
        title = _text.clean_title(c) or c["id"][:8]
        # a conversation that already has a topic here gets that topic back, not a twin
        t = _topics.topic_for_conversation(chat_id, c["id"])
        if t and not _topics.topic_alive(chat_id, t):
            _topics.unbind(chat_id, t)
            t = None
        reused = bool(t)
        # A reviewer speaks in its task's topic, so a room of its own would stay empty —
        # two such rooms hung in the group today.
        if not t and _revwatch.is_reviewer(c["id"]):
            _common.log("topic:", "%s - a reviewer, no room given" % str(c["id"])[:8])
            continue
        # A merged task does not need a room either: there is no branch, the history is closed, and a new room
        # only adds a place to look at. That is exactly how a "continuation of the task" appeared for work
        # merged that morning.
        if not t and _mergetruth.is_merged(_records.recall_goal(c["id"])):
            _common.log("topic:", "%s is already merged - no room given" % str(c["id"])[:8])
            continue
        if not t:
            t = _topics.task_topic_or_new(chat_id, c["id"], title)
        _topics.bind(chat_id, c["id"], thread=t, named=bool(_text.clean_title(c)))
        _notify.say(chat_id, _i18n.t("tg.room.bound_line", cid=c["id"][:8], title=title[:60],
                                     status=c.get("execution_status")), thread=t)
        _stream.dump_history(chat_id, c["id"], _config.SYNC_HISTORY, t)
        done.append("%s%s" % (c["id"][:8], _i18n.t("tg.room.sync_row_topic", thread=t,
                                                   same=_i18n.t("tg.room.sync_same_topic") if reused else "")
                              if t else ""))
    tail = ""
    left = _topics.idle_topics(chat_id)
    if left:
        tail = _common.NL + _i18n.t("tg.room.sync_idle_topics", count=len(left))
    _notify.say2(chat_id, thread, _i18n.t("tg.room.sync_done") + "\n" + "\n".join(done) + tail)


def cmd_use_active(chat_id, text, thread, cmd, rest):
    """The command `/use` / `/active`."""
    if not rest:
        # no id given: offer ready-to-tap commands instead of making the user
        # find one somewhere else
        rows = []
        for c in _canvas.all_conversations(12):
            # rig-bridge-37: what the room said about itself, from the tags the listing already
            # carries. `execution_status` cannot tell "did the work" from "produced a closing
            # sentence"; this can, when the room bothered to say.
            claimed = str((c.get("tags") or {}).get("outcome") or "")
            rows.append("/active %s   %-9s %s%s" % (
                (c.get("id") or "")[:8], c.get("execution_status") or "?",
                _text.clean_title(c)[:38],
                _i18n.t("tg.room.use_says", mark=_revclaim.OUTCOME_MARKS.get(claimed, ""), claimed=claimed) if claimed else ""))
        body = ("\n\n".join(rows)) or _i18n.t("tg.room.use_no_conversations")
        _notify.say2(chat_id, thread, _i18n.t("tg.room.use_pick") + "\n\n" + body)
        return
    c = _canvas.find_conversation(rest.strip())
    if not c:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.use_not_found"))
        return
    # an existing conversation deserves its own topic as much as a new one does - unless it is a
    # reviewer, which speaks in its task's room and would leave this one empty
    if _revwatch.is_reviewer(c["id"]):
        _notify.say2(chat_id, thread, _i18n.t("tg.room.use_is_reviewer"))
        return
    thread = thread or _topics.task_topic_or_new(chat_id, c["id"], _text.clean_title(c) or c["id"][:8])
    thread = _topics.ensure_topic(chat_id, thread, _text.clean_title(c) or c["id"][:8])
    _topics.bind(chat_id, c["id"], thread=thread, named=bool(_text.clean_title(c)))
    _notify.say(chat_id, _i18n.t("tg.room.bound_line", cid=c["id"][:8], title=_text.clean_title(c)[:60],
                                 status=c.get("execution_status")), thread=thread)
    _stream.dump_history(chat_id, c["id"], _config.HISTORY_DEFAULT, thread)
    _notify.say_kb(chat_id, _i18n.t("tg.room.controls"), _ask.kb_actions(), thread)


def cmd_merge_park_fix(chat_id, text, thread, cmd, rest):
    """The command `/merge` / `/park` / `/fix`."""
    # The text path to the same decision: a button is convenient, a command is reliable. The gate is the same —
    # the command bypasses neither the green run nor the review's approval.
    short = (rest or "").strip()[:8]
    if not short:
        ready = []
        for other, orow in _records.iter_goals():
            if orow.get("review_of") or not orow.get("branch"):
                continue
            allowed, _why = _policy.merge_allowed(other)
            ready.append("%s %s %s" % (other[:8], _i18n.t("tg.room.merge_ready" if allowed else "tg.room.merge_not_ready"),
                                       str(orow.get("title") or "")[:40]))
        _notify.say2(chat_id, thread, _i18n.t("tg.room.merge_whom", cmd=cmd) + _common.NL + _common.NL.join(ready))
        return
    cid, row = _records.goal_row_by_short(short)
    if not row:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.merge_task_not_found", short=short))
        return
    branch = row.get("branch")
    projects = row.get("projects") or []
    if not branch:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.merge_no_branch"))
        return
    if cmd == "/fix":
        minors = _revfixround.review_minors(cid)
        smells = list(row.get("merge_smells") or [])
        _room.deliver_review(cid, branch, _revfixround.minors_fix_note(minors, smells))
        row["merge_asked"] = False
        row["merge_asked_key"] = ""
        _records.save_goal(cid, row)
        _notify.say2(chat_id, thread, _i18n.t("tg.room.fix_handed", short=short))
        return
    if cmd == "/park":
        done, freed = _git.detach_branch(cid, projects)
        row["parked"] = branch
        row.pop("branch", None)
        _records.save_goal(cid, row)
        _notify.say2(chat_id, thread, _i18n.t("tg.room.park_done", branch=branch,
                                              freed=", ".join(freed) or _i18n.t("tg.room.nothing")))
        return
    allowed, why = _policy.owner_merge_allowed(cid, "telegram-command")      # the owner's `/merge` on a weak approval is the owner's word on it
    if not allowed:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.merge_refused", why=why))
        return
    results = _finish.git_finish_branch(cid, projects, branch, " ".join(str(row.get("title") or "робота").split())[:110], source="telegram-command")
    row = _records.recall_goal(cid) or row                # the merge wrote to the record (merged, merge_missing ...): save over THAT, not the row read before it
    merged = ["%s %s" % (p, h) for p, state, h in results if state == _code.MERGED]
    # "Already merged" is done, not stuck. Otherwise the button reports forever the failure of something that
    # happened earlier, and the record is never closed.
    already = [p for p, state, _h in results if state == _code.ALREADY]
    stuck = [p for p, state, _h in results if not _code.landed(state)]
    row["committed"] = True
    row["merged"] = bool(merged) or bool(already and not stuck) or bool(row.get("merged"))      # never False over the merge step's own True
    _records.save_goal(cid, row)
    if merged:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.merge_done", target=_git.merge_target(projects),
                                              merged=", ".join(merged)))
    if stuck:
        _notify.say2(chat_id, thread, _policy.merge_failure_text(results, branch))


def cmd_close_delete(chat_id, text, thread, cmd, rest):
    """The command `/close` / `/delete`."""
    if not thread:
        _notify.say2(chat_id, thread, _i18n.t("tg.room.close_in_topic"))
        return
    if not _topics.can_manage_topics(chat_id):
        _notify.say2(chat_id, thread, _i18n.t("tg.room.close_need_rights"))
        return
    _topics.unbind(chat_id, thread)
    if cmd == "/close":
        _transport.tg("closeForumTopic", chat_id=chat_id, thread=thread)
    else:
        _transport.tg("deleteForumTopic", chat_id=chat_id, thread=thread)


def cmd_unbind(chat_id, text, thread, cmd, rest):
    """The command `/unbind`."""
    _topics.unbind(chat_id, thread)
    _notify.say2(chat_id, thread, _i18n.t("tg.room.unbound"))


__all__ = ['NEW_PROJECT_RE', 'cmd_branch_branches', 'cmd_clear', 'cmd_close_delete', 'cmd_merge_park_fix', 'cmd_new', 'cmd_next', 'cmd_orphans', 'cmd_reload_full', 'cmd_stop_pause_resume', 'cmd_sync', 'cmd_task', 'cmd_unbind', 'cmd_use_active']
