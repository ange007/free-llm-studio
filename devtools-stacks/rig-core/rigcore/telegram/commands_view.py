"""`rigcore.telegram.commands_view` - the commands that show something: `/status`, `/cost`, `/diff`, `/plan` and `/todo`, `/history`,
`/who`, `/shot`, `/subs`. Each is `cmd_<word>(chat_id, text, thread, cmd, rest)`, one function per command; `commands.COMMAND_HANDLERS`
maps the word to it.

Layer 12, the Telegram package.
"""
import re

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.text as _text
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.telegram.ask as _ask
import rigcore.telegram.commands_settings as _commands_settings
import rigcore.telegram.media as _media
import rigcore.telegram.stream as _stream
import rigcore.telegram.transport as _transport


def cmd_shot(chat_id, text, thread, cmd, rest):
    """The command `/shot`."""
    url = rest.strip()
    if not url:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.shot_need_url"))
        return
    if not re.match(r"^https?://", url):
        url = "http://" + url
    _notify.say2(chat_id, thread, _i18n.t("tg.view.shot_opening", url=url))
    try:
        shot, errors = _media.browser_shot(url)
    except Exception as e:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.shot_failed", error=str(e)[:300]))
        return
    if not shot:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.shot_no_image"))
        return
    _transport.send_photo(chat_id, shot, url, thread)
    if errors:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.shot_console_errors") + _common.NL + errors[:1200])


def cmd_subs(chat_id, text, thread, cmd, rest):
    """The command `/subs`."""
    rows = []
    for c in _canvas.sandbox_conversations():
        title = c.get("title") or ""
        if not title.startswith("\U0001f454"):
            continue
        rows.append((c.get("created_at") or "", c))
    rows.sort(reverse=True)
    if not rows:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.subs_none"))
        return
    out = []
    for ts, c in rows[:12]:
        out.append("/active %s   %-9s %s" % (c["id"][:8], c.get("execution_status") or "?",
                                            re.sub(r"\s+", " ", c.get("title") or "")[:40]))
    _notify.say2(chat_id, thread, _i18n.t("tg.view.subs_header") + "\n\n"
         + "\n".join(out))


def cmd_cost(chat_id, text, thread, cmd, rest):
    """The command `/cost`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.first_active_or_new"))
        return
    rows = _canvas.conversation_cost(b["conversation_id"]) or []
    if not rows:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.cost_none"))
        return
    out = []
    for r in rows:
        out.append(_i18n.t("tg.view.cost_row", who=r["who"], model=r.get("model") or "?",
                           cost="%.4f" % float(r.get("cost") or 0), prompt=r.get("prompt") or 0,
                           completion=r.get("completion") or 0, cache=r.get("cache_read") or 0))
    _notify.say2(chat_id, thread, "\n".join(out))


def cmd_diff(chat_id, text, thread, cmd, rest):
    """The command `/diff`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.first_active_or_new"))
        return
    cid = b["conversation_id"]
    target = rest.strip()
    if target in ("commits", "коміти"):
        try:
            rows = _git.git_commits(cid, limit=10)
        except Exception as e:                               # noqa: BLE001
            _notify.say2(chat_id, thread, _i18n.t("tg.view.diff_commits_failed", error=str(e)[:300]))
            return
        items = rows if isinstance(rows, list) else (rows.get("commits") or rows.get("items") or [])
        if not items:
            _notify.say2(chat_id, thread, _i18n.t("tg.view.diff_no_commits"))
            return
        lines = []
        for it in items[:10]:
            sha = str(it.get("sha") or it.get("id") or "")[:8]
            subject = " ".join(str(it.get("message") or it.get("subject") or "").split())[:70]
            touched = ""
            try:
                changed = _git.git_commit_changes(cid, sha)
                names = changed if isinstance(changed, list) else (changed.get("changes") or [])
                touched = _i18n.t("tg.view.diff_commit_files", count=len(names)) if names else ""
            except Exception:                                # noqa: BLE001
                pass
            lines.append("<code>%s</code> %s%s" % (sha, subject, touched))
        _notify.say2(chat_id, thread, "\n".join(lines))
        return
    if target:
        try:
            kind, patch = _git.git_diff(cid, target)
        except Exception as e:
            _notify.say2(chat_id, thread, _i18n.t("tg.view.diff_failed", error=str(e)[:300]))
            return
        if not patch:
            _notify.say2(chat_id, thread, _i18n.t("tg.view.diff_file_unchanged", kind=kind or "?"))
            return
        fence = chr(96) * 3
        _notify.say2(chat_id, thread, fence + "diff" + _common.NL + patch[:3000] + _common.NL + fence)
        return
    blocks = []
    for proj in _git.known_projects():
        try:
            ch = _git.git_changes(cid, proj)
        except Exception:
            continue
        items = ch if isinstance(ch, list) else (ch.get("changes") or ch.get("items") or [])
        if not items:
            continue
        names = []
        for it in items[:25]:
            if isinstance(it, dict):
                names.append("%s %s" % (str(it.get("type") or it.get("status") or "?")[:1],
                                        it.get("path") or it.get("file") or "?"))
            else:
                names.append(str(it))
        blocks.append(_i18n.t("tg.view.diff_project_block", project=proj, count=len(items), names="\n".join(names)))
    _notify.say2(chat_id, thread, ("\n\n".join(blocks)) if blocks else
         _i18n.t("tg.view.diff_no_changes"))


def cmd_status(chat_id, text, thread, cmd, rest):
    """The command `/status`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.first_active_or_new"))
        return
    cid = b["conversation_id"]
    d = _canvas.conversation_details(cid)
    e = _canvas.event_summary(cid)
    alias = str(d.get("model") or "").split("/")[-1]
    role = _commands_settings.ROLE_OF_MODEL.get(alias, "")
    lines = ["**%s**" % (d.get("title") or cid[:8])]
    lines.append(_i18n.t("tg.view.status_conversation", cid=cid[:8], events=(d.get("agent_cid") or "?")[:8]))
    lines.append("")
    lines.append(_i18n.t("tg.view.status_model", model=alias or "?", role=(" — " + role) if role else ""))
    if d.get("profile"):
        lines.append(_i18n.t("tg.view.status_profile", profile=d["profile"]))
    lines.append(_i18n.t("tg.view.status_state",
                         status=d.get("agent_status") or d.get("execution_status") or "?",
                         sandbox=d.get("sandbox_status") or "?"))
    # rig-bridge-37: beside the status above, never instead of it. The line above is what the
    # canvas infers; this one is what the room itself claimed through `submit_task_outcome_v1`,
    # and the two disagree in exactly the case worth seeing - a `finished` room that reported
    # `blocked`. Absent when no room ever called the tool, which is the distinction this exists
    # to make visible: silence now reads as silence rather than as success.
    claim = _records.recall_goal(cid) or {}
    if claim.get("outcome"):
        lines.append(_i18n.t("tg.view.status_room_outcome", outcome=claim["outcome"],
                             note=(" — " + str(claim.get("outcome_note"))[:200]) if claim.get("outcome_note") else ""))
        if claim.get("outcome_quote"):
            lines.append(_i18n.t("tg.view.status_outcome_quote", quote=str(claim["outcome_quote"])[:200]))
    if d.get("workspace"):
        lines.append(_i18n.t("tg.view.status_workspace", path=d["workspace"]))
    projects = _records.binding_projects(_text.bkey(chat_id, thread))
    if projects:
        lines.append(_i18n.t("tg.view.status_projects", projects=", ".join(projects)))
    tier = _records.binding_tier(_text.bkey(chat_id, thread))
    if tier:
        lines.append(_i18n.t("tg.view.status_tier", tier=tier))
    lines.append(_i18n.t("tg.view.status_confirmation",
                         confirmation=d.get("confirmation") or "?", analyzer=d.get("security") or "—"))
    if d.get("skills"):
        lines.append(_i18n.t("tg.view.status_skills", skills=", ".join(d["skills"][:8])))
    lines.append("")
    lines.append(_i18n.t("tg.view.status_counts", messages=e["messages"], mine=e["mine"], agent=e["agent"],
                         tools=e["tools"], errors=e["errors"]))
    cost = _canvas.conversation_cost(cid) or []
    for r in cost:
        lines.append(_i18n.t("tg.view.status_cost_row", who=r["who"], cost="%.4f" % float(r.get("cost") or 0),
                             prompt=r.get("prompt") or 0, completion=r.get("completion") or 0,
                             cache=r.get("cache_read") or 0))
    if e["last"]:
        lines.append(_i18n.t("tg.view.status_last_event", time=e["last"][:19].replace("T", " ")))
    _notify.say2(chat_id, thread, _common.NL.join(lines))
    _notify.say_kb(chat_id, _i18n.t("tg.view.status_controls"), _ask.kb_actions(), thread)


def cmd_plan_todo(chat_id, text, thread, cmd, rest):
    """The command `/plan` / `/todo`."""
    b = _records.binding(chat_id, thread)
    if not b or not b.get("conversation_id"):
        _notify.say2(chat_id, thread, _i18n.t("tg.view.plan_first_active_or_new"))
        return
    cid = b["conversation_id"]
    key = _text.bkey(chat_id, thread)
    wanted = rest.strip()

    if cmd == "/todo":
        lines = _records.task_list(cid)
        if lines:
            _notify.say2(chat_id, thread, _i18n.t("tg.view.todo_header") + _common.NL + _common.NL.join(lines[:60]))
            return
        # no tracker list: a plan with checkboxes is the same thing by another name
        for path in _records.plan_paths(cid, key)[:12]:
            text, err = _records.read_file(cid, path)
            if not text:
                continue
            boxes = _records.checkbox_lines(text)
            if boxes:
                _notify.say2(chat_id, thread,
                     _i18n.t("tg.view.todo_list_in_file", path=path) + _common.NL + _common.NL.join(boxes[:60]))
                return
        # no tracker, no checkboxes — say what there is instead of just what there is not
        for path in _records.plan_paths(cid, key)[:12]:
            text, err = _records.read_file(cid, path)
            if text:
                _notify.say2(chat_id, thread,
                     _i18n.t("tg.view.todo_plan_only", path=path, size=max(1, len(text) // 1024)))
                return
        _notify.say2(chat_id, thread,
             _i18n.t("tg.view.todo_none"))
        return

    tried = _records.plan_paths(cid, key, wanted)
    if wanted.isdigit():
        docs = _records.written_docs(cid)
        n = int(wanted)
        tried = [docs[n - 1]] if 1 <= n <= len(docs) else tried
    for path in tried[:24]:
        text, err = _records.read_file(cid, path)
        if err:
            _notify.say2(chat_id, thread, _i18n.t("tg.view.plan_read_failed", path=path, error=err))
            return
        if text:
            body = text.strip()
            if len(body) > _notify.TG_LIMIT - 300:
                body = body[:_notify.TG_LIMIT - 400] + _common.NL + _i18n.t("tg.view.plan_truncated")
            head = "**%s**%s" % (path, _common.NL)
            docs = _records.written_docs(cid)
            tail = ""
            if len(docs) > 1:
                # numbers match /plan <n>, so they are taken from the full list
                tail = _common.NL + _i18n.t("tg.view.plan_also_wrote") + ", ".join(
                    "%d) %s" % (n + 1, d) for n, d in enumerate(docs) if d != path)[:400]
            _notify.say2(chat_id, thread, head + _text.FENCE + _common.NL + body + _common.NL + _text.FENCE + tail)
            return
    docs = _records.written_docs(cid)
    if docs:
        _notify.say2(chat_id, thread,
             _i18n.t("tg.view.plan_files_header") + _common.NL
             + _common.NL.join("%d) %s" % (n + 1, d) for n, d in enumerate(docs[:20])))
        return
    _notify.say2(chat_id, thread,
         _i18n.t("tg.view.plan_not_found", roots=", ".join(_records.plan_roots(cid, key)),
                 root=_config.CANVAS_PROJECT_ROOT))


def cmd_history(chat_id, text, thread, cmd, rest):
    """The command `/history`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.history_first_use_or_new"))
        return
    n = _config.HISTORY_DEFAULT
    if rest.isdigit():
        n = max(1, min(int(rest), 60))
    _stream.dump_history(chat_id, b["conversation_id"], n, thread)


def cmd_who(chat_id, text, thread, cmd, rest):
    """The command `/who`."""
    b = _records.binding(chat_id, thread)
    if not b:
        _notify.say2(chat_id, thread, _i18n.t("tg.view.who_unbound"))
        return
    c = _canvas.find_conversation(b["conversation_id"][:8]) or {}
    _notify.say2(chat_id, thread, _i18n.t("tg.view.who_card", cid=b["conversation_id"][:8],
                                          status=c.get("execution_status"), model=c.get("llm_model"),
                                          last=b.get("last_ts")))


__all__ = ['cmd_cost', 'cmd_diff', 'cmd_history', 'cmd_plan_todo', 'cmd_shot', 'cmd_status', 'cmd_subs', 'cmd_who']
