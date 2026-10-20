#!/usr/bin/env python3
r"""The panel is where a room's card lives; Telegram only mirrors it.

The owner's rule (2026-09-23, through the coordinator): Telegram is optional on this rig. Everything a
card carries must be visible in the panel's review view, every action it offers must be a panel button
with the same effect, and with no Telegram nothing may fail or block.

Measured on LXC 109 against bridge.py e112937e / review-server 2c73ae6e before this script:
  * `main()` with no TG_BOT_TOKEN logs and sleeps forever: events_loop - take_reviews (the panel's own
    decisions), collect_reviewer_verdicts, drive_cards - never runs, so a panel "злити" on such a rig is
    "рішення передано містку" and nothing, ever.
  * send_card() returned before writing the card record when conv_target() found no chat, and the record
    kept no structured facts - only the rendered Telegram text; card_note() recorded a note only when
    Telegram accepted it, and only its first 160 characters.
  * Card actions with no panel equivalent: "віддати дефекти задачі" (rvfix), "дозволити злиття все одно"
    (rvskip), "взяти в роботу окремо" (rvtask), "спершу дрібниці" (rvmin), "підняти прев'ю" (pvup). The
    panel had merge, park, its own comments ("надіслати в задачу") and the independent reviewer (rooms
    page); the Telegram buttons ran their own inline code, not the panel's.

What changes.
bridge.py:
  * telegram_off(): no token, TELEGRAM_OFF=1, or the flag file /data/telegram.off makes tg() answer
    {"ok": false} at once and telegram_loop idle; main() runs events_loop without a token too.
  * card_act(cid, action, source): the one code path for merge, park, overrule, fix, task, minors,
    reviewer, preview. The Telegram buttons (mrg, nomrg, rvskip, rvfix, rvtask, rvmin, revsub, pvup) and
    the panel's decisions (reviews/<cid>.decision.json) both call it. Its outcome goes into the card
    record (`outcome`), into reviews/<cid>.decision.result for the panel's wait, and into a note.
  * the card record always exists and carries `facts` (branch, merge target, run, gate + why, verdict,
    findings, review note, smells), `actions`, `merge_check`, `teardown`, `outcome` and every note in
    full with `sent` true/false - whether or not Telegram took it.
review-server:
  * GET /api/card?cid= returns that record; /api/decide accepts every card action.
  * the review view draws the card above the comments - facts, preview link or build errors with the
    expiry, merge check, outcome, teardown, notes - with a button per action, and re-reads it when the
    bridge answers a decision.

Idempotent (the slug is the marker), exact anchors, exits non-zero on a miss, ast.parse before install,
temp + os.replace, mode preserved, `.bak-<slug>`, post-install assertions.

Usage:  python3 rig/.the-panel-is-where-a-card-lives.py [--bridge P] [--panel P]
"""
import ast
import os
import pathlib
import shutil
import sys
import tempfile

SLUG = "the-panel-is-where-a-card-lives"
MARK = SLUG

TOP = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks"
DEFAULTS = {"--bridge": TOP / "oh-telegram" / "bridge.py",
            "--panel": TOP / "host-scripts" / "review-server"}

TG_OFF = r'''# the-panel-is-where-a-card-lives: Telegram is optional. No token, TELEGRAM_OFF=1, or the flag file
# (for turning it off on a live rig without touching the token) - then nothing is sent and nothing waits.
TELEGRAM_OFF_FLAG = os.environ.get("TELEGRAM_OFF_FLAG", "/data/telegram.off")


def telegram_off():
    if not TOKEN or os.environ.get("TELEGRAM_OFF", "").strip().lower() in ("1", "on", "yes"):
        return True
    return os.path.exists(TELEGRAM_OFF_FLAG)


def tg(method, **params):
    if telegram_off():
        return {"ok": False, "description": "telegram is off on this rig"}
'''

CARD_ACT = r'''# the-panel-is-where-a-card-lives: every action a card offers, one code path for the Telegram button and
# the panel button alike. Returns (state, text); the outcome is recorded in the card record, in
# reviews/<cid>.decision.result for the panel, and as a note under the card.
CARD_ACTIONS = ("merge", "park", "overrule", "fix", "task", "minors", "reviewer", "preview")
CARD_BUTTONS = {"mrg": "merge", "nomrg": "park", "rvskip": "overrule", "rvfix": "fix", "rvtask": "task",
                "rvmin": "minors", "revsub": "reviewer", "pvup": "preview"}
CARD_TOASTS = {"mrg": "Перевіряю ворота й зливаю", "nomrg": "Лишаю гілку", "rvskip": "Записала",
               "rvfix": "Віддаю задачі", "rvtask": "Роблю задачу", "rvmin": "Віддаю дрібниці",
               "revsub": "Запускаю рев'ювера", "pvup": "Піднімаю прев'ю"}
# Whether the answer keeps the card's preview for the next card (an overruled verdict, a merge press).
CARD_KEEP = {"merge": True, "overrule": True, "park": False, "fix": False, "task": False, "minors": False}


def card_facts(cid, row, projects):
    """What the panel shows about the card, as data rather than as the Telegram text."""
    facts = {"branch": row.get("branch") or "", "projects": list(projects or []),
             "title": " ".join(str(row.get("title") or row.get("objective") or "").split())[:160]}
    try:
        facts["into"] = merge_target(projects)
    except Exception:                                            # noqa: BLE001
        facts["into"] = ""
    facts["run"] = run_state_line(row)
    try:
        allowed, why = merge_allowed(cid)
        facts["gate"] = {"open": bool(allowed), "why": why}
    except Exception as e:                                       # noqa: BLE001
        facts["gate"] = {"open": False, "why": "не порахував: %s" % str(e)[:80]}
    facts["verdict"] = row.get("review_verdict") or ("ok" if row.get("review_ok") else "")
    facts["review_ok"] = bool(row.get("review_ok"))
    facts["overruled"] = bool(row.get("review_overruled"))
    facts["findings"] = list(row.get("review_findings") or [])[:20]
    facts["review_note"] = strip_machine_blocks(str(row.get("review_note") or ""))[:4000]
    facts["smells"] = list(row.get("merge_smells") or [])[:6]
    return facts


def card_actions(kind, facts):
    if kind == "merge":
        acts = ["merge", "park", "reviewer"]
        if facts.get("smells") or [f for f in facts.get("findings") or [] if sev_key(f) == "minor"]:
            acts.append("minors")
        return acts
    acts = ["fix", "overrule"]
    if facts.get("findings"):
        acts.append("task")
    return acts + ["reviewer", "park"]


def card_record_outcome(cid, action, state, text, source, payload=None):
    now = datetime.utcnow().isoformat() + "Z"

    def change(st):
        outcome = {"action": action, "state": state, "text": text, "at": now, "source": source,
                   "id": str((payload or {}).get("id") or "")}
        st["outcome"] = outcome
        past = st.get("outcomes") or []
        past.append(outcome)
        st["outcomes"] = past[-10:]
    card_update(cid, change)
    decision_result(cid, dict(payload or {}, action=action), state, text)


def card_teardown_record(cid, state, text):
    card_update(cid, lambda st: st.update({"teardown": {"state": state, "text": text,
                                                         "at": datetime.utcnow().isoformat() + "Z"}}))


def card_act(cid, action, source="panel", payload=None, message_id=None):
    """Do what the card's button says. The same function behind Telegram and the panel."""
    row = recall_goal(cid) or {}
    branch = row.get("branch")
    projects = row_projects(row)
    title = row.get("title") or row.get("objective") or "задача"
    if action in CARD_KEEP:
        try:
            card_resolved(cid, {"merge": "merge-pressed", "overrule": "overruled"}.get(action, action),
                          CARD_KEEP[action], message_id)
        except Exception as e:                                   # noqa: BLE001
            log("картка:", "відповідь не записав: %s" % str(e)[:100])
    state, text = "done", ""
    if action == "merge":
        state, text = card_merge(cid, row, projects, branch, title)
    elif action == "park":
        if not branch:
            state, text = "refused", "Гілки в цієї задачі немає - лишати нічого."
        else:
            done, freed = detach_branch(cid, projects)
            row = recall_goal(cid) or row
            row["parked"] = branch
            row.pop("branch", None)
            save_goal(cid, row)
            state = "parked"
            text = ("Гілку `%s` лишила як є — робота в ній збережена. Дерево на %s (%s), проект відпущено "
                    "(%s), тож наступні задачі можуть починати."
                    % (branch, merge_target(projects), ", ".join("%s -> %s" % p for p in done),
                       ", ".join(freed) or "нічого"))
    elif action == "overrule":
        row["review_ok"] = True
        row["review_overruled"] = True
        row["review_overruled_by"] = source
        save_goal(cid, row)
        text = "Записав: вердикт перекрито тобою, злиття розблоковано. Гілка `%s`." % (branch or "-")
    elif action == "fix":
        deliver_review(cid, branch, str(row.get("review_note") or ""))
        text = ("Віддав дефекти задачі. Вона працює над ними, і коли гілка зміниться - рев'ю буде знову "
                "(на ту саму голову двічі не ходимо).")
    elif action == "task":
        heir = findings_task(cid)
        if heir:
            text = ("Завів окрему задачу з знахідок рев'ю (%s). План ляже у файл, тож сторож рахуватиме "
                    "пункти як звичайну роботу." % str(heir)[:8])
        else:
            state = "refused"
            text = "Задачу не завів: або знахідок немає в памʼяті, або проект зайнятий - тоді вона в черзі."
    elif action == "minors":
        minors = review_minors(cid)
        smells = list(row.get("merge_smells") or [])
        lines = []
        if minors:
            lines += ["Рев'ю прийняло гілку, але лишило дрібні зауваження:", ""] + ["- %s" % m for m in minors]
        if smells:
            if lines:
                lines.append("")
            lines += ["Ознаки в дифі, які мусиш пояснити або виправити:", ""] + ["- %s" % s for s in smells]
        if not lines:
            lines = ["Питання по цій гілці: перевір ще раз місця, де прибрано умови або виходи, і скажи, "
                     "чому це безпечно."]
        lines += ["", "По кожному пункту: або виправ, або обґрунтуй, чому лишаєш. Потім прогін і звіт.",
                  "Нічого не комітити - коміт зроблю я."]
        deliver_review(cid, branch, NL.join(lines))
        row = recall_goal(cid) or row
        row["merge_asked"] = False
        row["merge_asked_key"] = ""
        save_goal(cid, row)
        text = ("Віддав задачі %d пункт(ів) на розбір. Питання про злиття повернеться, коли гілка "
                "зміниться." % (len(minors) + len(smells)))
    elif action == "reviewer":
        if not branch:
            state, text = "refused", "Гілки в цієї задачі немає - рев'ювати нічого."
        elif row.get("review_cid"):
            text = "Незалежний рев'ювер уже читає гілку `%s` (%s) - чекаю вердикт." % (
                branch, str(row.get("review_cid"))[:8])
        else:
            stop = review_refused(cid, projects, branch)
            rcid = None if stop else start_reviewer(cid, projects, branch, title)
            if rcid:
                row = recall_goal(cid) or row
                row["review_cid"] = str(rcid)
                save_goal(cid, row)
                text = ("Поставив незалежного рев'ювера на гілку `%s` - окрема розмова, читає дифф з нуля, "
                        "не та, що робила задачу. Вердикт повернеться сюди ж." % branch)
            else:
                state = "refused"
                text = "Рев'ювера не ставлю: %s." % (stop or "не вдалось запустити - спробуй ще раз пізніше")
    elif action == "preview":
        pv = card_load(cid).get("preview") or {}
        if not pv.get("stack"):
            state, text = "refused", "Для цієї кімнати прев'ю немає."
        elif pv.get("state") in ("wanted", "building"):
            text = "Прев'ю вже збирається - посилання прийде під карткою."
        else:
            head = ""
            try:
                head = str(branch_head(cid, pv.get("project")) or "")
            except Exception:                                    # noqa: BLE001
                head = ""

            def change(st):
                p = st.get("preview") or {}
                p.update({"state": "wanted", "head": head or p.get("head") or "", "forced": True})
                p.pop("keep", None)
                st["preview"] = p
            card_update(cid, change)
            _CARD_TICK[0] = 0.0
            text = "Піднімаю прев'ю - посилання прийде під карткою."
    else:
        state, text = "refused", "Невідома дія картки: %s." % action
    log("картка:", "%s: %s (%s) -> %s: %s" % (str(cid)[:8], action, source, state, " ".join(text.split())[:140]))
    card_record_outcome(cid, action, state, text, source, payload)
    if not card_note(cid, text):
        say_conv(cid, text)
    return state, text


def card_merge(cid, row, projects, branch, title):
    """The merge button: git_finish_branch()'s own results decide what is recorded and said."""
    if not branch:
        return "refused", "Гілки в цієї задачі немає - зливати нічого."
    allowed, why = merge_allowed(cid)
    if not allowed and "рев'ю" in why:
        # Unchanged from the Telegram button: a missing review is a step, not a dead end.
        rcid = row.get("review_cid")
        if not rcid:
            rcid = start_reviewer(cid, projects, branch, title)
            if rcid:
                row = recall_goal(cid) or row
                row["review_cid"] = str(rcid)
                save_goal(cid, row)
        if rcid:
            return "refused", ("Не зливаю: %s.\n\nПоставив незалежного рев'ювера на `%s` - він читає дифф з "
                               "нуля. Спитаю про злиття, коли буде вердикт." % (why, branch))
        return "refused", ("Не зливаю: %s.\n\nІ рев'ювера не ставлю: %s. Вердикту сам собою не буде - або дай "
                           "гілці коміт, або перекрий вердикт." % (why, review_refused(cid, projects, branch)
                                                                    or "не створився"))
    results = git_finish_branch(cid, projects, branch, " ".join(str(title).split())[:110])
    merged = [(p, d) for p, s, d in results if s == "злито"]
    already = [p for p, s, _d in results if s == "вже злито"]
    stuck = [(p, s, d) for p, s, d in results if s not in ("злито", "вже злито")]
    if stuck or not results:
        lines = ["Злиття НЕ відбулось - гілка `%s` лишилась як була, запис не позначено злитим; після "
                 "виправлення натисни «злити» ще раз." % branch, ""]
        lines += ["• " + merge_unblock(p, s, d) for p, s, d in stuck] or ["• у записі немає проектів - зливати нічого"]
        if merged:
            lines += ["", "Частково злито: %s." % ", ".join("%s %s" % pd for pd in merged)]
        return "refused", NL.join(lines)
    fresh = recall_goal(cid) or {}
    fresh["committed"] = True
    fresh["merged"] = True
    if already and not merged:
        fresh.pop("branch", None)
    save_goal(cid, fresh)
    try:
        card_resolved(cid, "merged")
    except Exception:                                            # noqa: BLE001
        pass
    return "merged", ("Злито в %s: %s. Гілку видалено, проект відпущено."
                      % (merge_target(projects), ", ".join("%s %s" % pd for pd in merged)
                         or "уже було злито раніше (%s)" % ", ".join(already)))


'''

OLD_DECIDE_MERGE = r'''def decide_merge(cid, row, projects, branch, payload):
    """The panel's "злити": git_finish_branch()'s own results decide what is recorded and said."""
    results = git_finish_branch(cid, projects, branch, row.get("title") or "рев'ю погоджено")
    merged = [(p, d) for p, s, d in results if s == "злито"]
    already = [p for p, s, _d in results if s == "вже злито"]
    stuck = [(p, s, d) for p, s, d in results if s not in ("злито", "вже злито")]
    into = merge_target(projects)
    if stuck or not results:
        state = "refused"
        lines = ["Злиття з панелі НЕ відбулось - гілка `%s` лишилась як була, запис не позначено "
                 "злитим; після виправлення натисни «злити» ще раз." % branch, ""]
        lines += ["• " + merge_unblock(p, s, d) for p, s, d in stuck] or [
            "• у записі немає проектів - зливати нічого"]
        if merged:
            lines += ["", "Частково злито: %s." % ", ".join("%s %s" % pd for pd in merged)]
        text = NL.join(lines)
    else:
        state = "merged"
        fresh = recall_goal(cid) or {}
        fresh["committed"] = True
        fresh["merged"] = True
        save_goal(cid, fresh)
        text = ("Злито в %s з панелі: %s. Гілку видалено, проект відпущено."
                % (into, ", ".join("%s %s" % pd for pd in merged) or
                   "уже було злито раніше (%s)" % ", ".join(already)))
        try:
            card_resolved(cid, "merged")
        except Exception:                                        # noqa: BLE001
            pass
    log("рішення:", "%s: злиття з панелі - %s: %s" % (str(cid)[:8], state, " ".join(text.split())[:160]))
    decision_result(cid, payload, state, text, results)
    if not card_note(cid, text):
        say_conv(cid, text)
    return state


'''

OLD_TAKE_DECISION = '''                if action == "merge" and branch:
                    # a-panel-merge-says-what-happened: the merge's own outcome decides; it used to be
                    # recorded as committed and announced as merged whatever git_finish_branch said.
                    decide_merge(cid, row, projects, branch, payload)
                elif action == "park" and branch:
                    done_park, _freed = detach_branch(cid, projects)
                    row = recall_goal(cid) or row
                    row["parked"] = branch
                    row.pop("branch", None)
                    save_goal(cid, row)
                    said = "Гілку %s лишила як є, проект відпущено (%s)." % (
                        branch, ", ".join("%s -> %s" % pair for pair in done_park) or "-")
                    decision_result(cid, payload, "parked", said)
                    try:
                        card_resolved(cid, "parked")
                    except Exception:                            # noqa: BLE001
                        pass
                    if not card_note(cid, said):
                        say_conv(cid, said)
                elif action in ("merge", "park"):
                    said = "Рішення з панелі (%s) не виконано: у записі кімнати немає гілки." % action
                    decision_result(cid, payload, "refused", said)
                    say_conv(cid, said)
'''

OLD_CARD_NOTE = '''    if not chat:
        chat, thread = conv_target(cid)
    if chat is None:
        return None
    body = text if thread else "[%s] %s" % (str(cid)[:8], text)
    card_seal(chat, thread, body)
    params = dict(chat_id=chat, text=body[:4096], link_preview_options={"is_disabled": True})
    if thread:
        params["message_thread_id"] = int(thread)
    if card.get("msg"):
        params["reply_parameters"] = {"message_id": int(card["msg"]), "allow_sending_without_reply": True}
    if keyboard:
        params["reply_markup"] = keyboard
    got = tg("sendMessage", **params) or {}
    note = (got.get("result") or {}).get("message_id")
    if note:
        def change(st):
            notes = st.get("notes") or []
            notes.append({"msg": note, "to": card.get("msg"), "at": datetime.utcnow().isoformat(),
                          "text": text[:160]})
            st["notes"] = notes[-12:]
        card_update(cid, change)
    return note
'''

BRIDGE = [
    # 1. Telegram is optional
    ('''def tg(method, **params):
    _tg_pace(params.get("chat_id"))
''', TG_OFF + '''    _tg_pace(params.get("chat_id"))
'''),
    ('''def telegram_loop():
    while True:
        try:
            offset = STATE.get("tg_offset", 0)
''', '''def telegram_loop():
    while True:
        # the-panel-is-where-a-card-lives: switched off on a live rig - idle, do not spin on refusals.
        if telegram_off():
            time.sleep(10)
            continue
        try:
            offset = STATE.get("tg_offset", 0)
'''),
    ('''        log("Вебхук усе одно слухає: канвас не платить ~20 с за кожну подію, поки токена немає.")
        while True:
            time.sleep(3600)
''', '''        log("Вебхук усе одно слухає: канвас не платить ~20 с за кожну подію, поки токена немає.")
        # the-panel-is-where-a-card-lives: the rooms' endings, the panel's decisions and the cards do not
        # need Telegram - only the messages do.
        log("Працюю без Telegram: картки, кнопки й результати - у панелі.")
        threading.Thread(target=events_loop, daemon=True).start()
        while True:
            time.sleep(3600)
'''),
    # 2. the card record always exists, with facts and actions
    ('''def send_card(cid, kind, text, keyboard, projects=None):
''', '''def send_card(cid, kind, text, keyboard, projects=None, facts=None):
'''),
    ('''    chat, thread = conv_target(cid)
    if chat is None:
        log("повідомлення:", "немає куди писати про %s" % str(cid)[:8])
        return False
    if thread is None:
        text = "[%s] %s" % (str(cid)[:8], text)
    line = preview_line(plan) if plan else ""
    body = text + (NL + NL + line if line else "")
    try:
        got = say_kb(chat, body[:4096], keyboard, thread) or {}
    except Exception as e:                                       # noqa: BLE001
        log("повідомлення:", str(e)[:120])
        return False
    msg = (got.get("result") or {}).get("message_id")
''', '''    # the-panel-is-where-a-card-lives: the record is written whether or not Telegram takes the card.
    chat, thread = conv_target(cid)
    if chat is not None and thread is None:
        text = "[%s] %s" % (str(cid)[:8], text)
    line = preview_line(plan) if plan else ""
    body = text + (NL + NL + line if line else "")
    got = {}
    if chat is not None and not telegram_off():
        try:
            got = say_kb(chat, body[:4096], keyboard, thread) or {}
        except Exception as e:                                   # noqa: BLE001
            log("повідомлення:", str(e)[:120])
            got = {}
    else:
        log("картка:", "%s: Telegram не налаштований або вимкнений - картка лише в панелі" % str(cid)[:8])
    msg = (got.get("result") or {}).get("message_id")
    facts_now = card_facts(cid, row, projects)
    facts_now.update(facts or {})
    actions_now = card_actions(kind, facts_now)
'''),
    ('''                         "kb": keyboard, "head": head, "at": now, "state": "open" if msg else "unsent"}
''', '''                         "kb": keyboard, "head": head, "at": now, "state": "open", "sent": bool(msg)}
        store["facts"] = facts_now
        store["actions"] = actions_now
        store.pop("outcome", None)
        store.pop("teardown", None)
        store.pop("merge_check", None)
'''),
    ('''        store["checks"] = {"merge": "wanted" if msg else "skip"}
''', '''        store["checks"] = {"merge": "wanted"}
'''),
    ('''        if (store.get("checks") or {}).get("merge") == "wanted" and card.get("msg"):
''', '''        if (store.get("checks") or {}).get("merge") == "wanted" and card:
'''),
    ('''    return send_card(cid, "verdict", body, keyboard)
''', '''    return send_card(cid, "verdict", body, keyboard,
                     facts={"verdict": verdict, "verdict_text": (text or "").strip()[:3000]})
'''),
    # 3. a note is recorded for the panel whether or not Telegram took it
    (OLD_CARD_NOTE, '''    if not chat:
        chat, thread = conv_target(cid)
    # the-panel-is-where-a-card-lives: recorded in full, for the panel; Telegram is a mirror.
    note = None
    if chat is not None and not telegram_off():
        body = text if thread else "[%s] %s" % (str(cid)[:8], text)
        card_seal(chat, thread, body)
        params = dict(chat_id=chat, text=body[:4096], link_preview_options={"is_disabled": True})
        if thread:
            params["message_thread_id"] = int(thread)
        if card.get("msg"):
            params["reply_parameters"] = {"message_id": int(card["msg"]), "allow_sending_without_reply": True}
        if keyboard:
            params["reply_markup"] = keyboard
        got = tg("sendMessage", **params) or {}
        note = (got.get("result") or {}).get("message_id")

    def change(st):
        notes = st.get("notes") or []
        notes.append({"msg": note, "to": card.get("msg"), "at": datetime.utcnow().isoformat(),
                      "text": text[:2000], "sent": bool(note)})
        st["notes"] = notes[-20:]
    card_update(cid, change)
    return note
'''),
    # 4. merge check and teardown into the record
    ('''    if lines:
        card_note(cid, NL.join(["Перевірка злиття (git merge-tree, нічого не змінює):"] + lines))
''', '''    if lines:
        card_update(cid, lambda st: st.update({"merge_check": lines}))
        card_note(cid, NL.join(["Перевірка злиття (git merge-tree, нічого не змінює):"] + lines))
'''),
    ('''        log("merge:", "%s: дерево %s прибране" % (project, checkout))
        return ""
''', '''        log("merge:", "%s: дерево %s прибране" % (project, checkout))
        card_teardown_record(cid, "gone", "дерево %s прибране" % checkout)
        return ""
'''),
    ('''        log("merge:", "%s: дерево прибрав app host: %s" % (project, said[:160]))
        return ""
''', '''        log("merge:", "%s: дерево прибрав app host: %s" % (project, said[:160]))
        card_teardown_record(cid, "removed by the app host", said[:300])
        return ""
'''),
    ('''    log("merge:", "%s: %s" % (project, text[:200]))
    try:
        if not card_note(cid, text):
''', '''    log("merge:", "%s: %s" % (project, text[:200]))
    card_teardown_record(cid, "left", text)
    try:
        if not card_note(cid, text):
'''),
    # 5. one code path for every card action
    (OLD_DECIDE_MERGE, CARD_ACT),
    (OLD_TAKE_DECISION, '''                # the-panel-is-where-a-card-lives: every card action the panel offers, through the same
                # card_act the Telegram buttons call.
                if action in CARD_ACTIONS:
                    card_act(cid, action, source="panel", payload=payload)
'''),
    ('''    # a-room-ends-with-a-card-the-owner-can-open: a button on the recorded card answers it (its preview
    # goes, unless the same head is likely to come back on the next card).
    try:
        card_answered(data, msg.get("message_id"))
    except Exception as e:                                       # noqa: BLE001
        log("картка:", "відповідь не записав: %s" % str(e)[:100])
    if data.startswith("pvup:"):
        preview_again(data.split(":", 1)[1], toast, chat_id, msg.get("message_id"))
        return
''', '''    # the-panel-is-where-a-card-lives: a card's button runs card_act - the code the panel's button runs.
    # The per-button branches further down are no longer reached for these prefixes.
    prefix = data.split(":", 1)[0]
    if prefix in CARD_BUTTONS:
        message_id = msg.get("message_id")
        if message_id and prefix != "revsub":
            tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
               reply_markup={"inline_keyboard": []})
        cid_act, row_act = goal_row_by_short(data.split(":", 1)[1])
        if not row_act:
            toast("Не знайшла цю задачу", True)
            return
        toast(CARD_TOASTS.get(prefix, "Роблю"))
        card_act(cid_act, CARD_BUTTONS[prefix], source="telegram", message_id=message_id)
        return
'''),
]
BRIDGE_ASSERT = ["def card_act(cid, action, source=\"panel\", payload=None, message_id=None):",
                 "def telegram_off():", "card_act(cid, action, source=\"panel\", payload=payload)",
                 "card_act(cid_act, CARD_BUTTONS[prefix], source=\"telegram\", message_id=message_id)",
                 'store["facts"] = facts_now', "threading.Thread(target=events_loop, daemon=True).start()\n        while True:"]
BRIDGE_ABSENT = ["def decide_merge(", '"state": "open" if msg else "unsent"']

CARD_JS = r'''
// the-panel-is-where-a-card-lives: the room's card - the same record the bridge keeps and Telegram mirrors.
async function loadCard(){
  const box = $("card");
  if(!box) return;
  const cid = cur;
  let data = null;
  try { data = await get("/api/card?cid=" + encodeURIComponent(cid)); } catch(e){ box.innerHTML = ""; return; }
  if(cid !== cur) return;
  const c = data && data.card;
  if(!c || !c.card){ box.innerHTML = "<div class=cmt>" + esc(t("cNone")) + "</div>"; return; }
  const f = c.facts || {}, pv = c.preview || {};
  const line = (k, v) => v ? "<div><b>" + esc(t(k)) + ":</b> " + v + "</div>" : "";
  const nl = s => esc(s || "").replace(/\n/g, "<br>");
  let html = "<div class=cmt><div class=where>" + esc(t("cardTitle")) + " · " + esc(t("k_" + (c.card.kind || ""))) +
             " · " + esc(c.card.sent ? t("cTg") : t("cPanelOnly")) + "</div>";
  html += line("cInto", esc(f.into || ""));
  html += line("cRun", esc(f.run || ""));
  if(f.gate) html += line("cGate", esc((f.gate.open ? t("cOpen") : t("cShut")) + " - " + (f.gate.why || "")));
  if(f.verdict) html += line("cVerdict", esc(f.verdict + (f.overruled ? " (" + t("cOverruled") + ")" : "")));
  if((f.findings || []).length) html += line("cFindings", "<br>" + f.findings.map(x =>
      "• " + esc((x.severity || "") + " " + (x.where || "") + " — " + (x.what || ""))).join("<br>"));
  if((f.smells || []).length) html += line("cSmells", f.smells.map(esc).join("<br>"));
  html += line("cPreview", previewHtml(pv));
  if((c.merge_check || []).length) html += line("cCheck", c.merge_check.map(esc).join("<br>"));
  if(c.outcome) html += line("cOutcome", esc(t("o_" + c.outcome.state) + " · " + (c.outcome.at || "").slice(11, 16) +
                                               " UTC · " + c.outcome.source) + "<br>" + nl(c.outcome.text));
  if(c.teardown) html += line("cTeardown", esc(c.teardown.state) + " - " + nl(c.teardown.text));
  const acts = (c.actions || []).slice();
  if(pv.stack && ["expired", "gone", "failed", "lost", "removed", "refused"].indexOf(pv.state) >= 0) acts.push("preview");
  html += "<div class=bar>" + acts.map(a => "<button data-act='" + esc(a) + "'>" + esc(t("a_" + a)) + "</button>").join("") + "</div>";
  const notes = c.notes || [];
  if(notes.length) html += "<details><summary>" + esc(t("cNotes")) + " (" + notes.length + ")</summary>" +
    notes.map(n => "<div class=where>" + esc((n.at || "").slice(11, 16) + (n.sent ? "" : " · " + t("cPanelOnly"))) +
                   "</div><div>" + nl(n.text) + "</div>").join("") + "</details>";
  box.innerHTML = html + "</div>";
  box.querySelectorAll("[data-act]").forEach(b => { b.onclick = () => act(b.dataset.act); });
}

function previewHtml(pv){
  if(!pv || !pv.state) return "";
  if(pv.state === "up"){
    const urls = (pv.urls || []).filter(u => /\.local$|:\d+$/.test(u));
    return urls.map(u => "<a href='" + esc(u) + "' target=_blank rel=noopener>" + esc(u) + "</a>").join(" · ") +
           " (" + esc(t("cUntil")) + " " + esc((pv.expires || "").slice(11, 16)) + " UTC)";
  }
  if(pv.state === "failed") return esc(t("cBuildFailed")) + "<br>" + (pv.errors || []).map(esc).join("<br>");
  return esc(t("p_" + pv.state) + (pv.reason ? ": " + pv.reason : ""));
}

async function act(action){
  if(["merge", "park", "overrule"].indexOf(action) >= 0){
    const said = await ask({action: t("a_" + action), target: curBranch || t("nobranch"),
                            what: action === "merge" ? t("askMerge", {base: curBase || "?"})
                                 : (action === "park" ? t("askPark") : t("askOverrule"))});
    if(!said) return;
  }
  const cid = cur;
  const r = await post("/api/decide", {cid: cid, action: action});
  toast(r.ok ? t("decided") : t("failed", {e: r.error || "?"}), r.ok ? "" : "bad");
  if(r.ok && r.pending) waitDecision(cid, r.pending);
}
'''

UK_KEYS = ('decideSlow:"місток ще не відповів - результат зʼявиться в картці цієї кімнати", '
           'cardTitle:"картка кімнати", k_verdict:"вердикт рев\'ю", k_merge:"питання про злиття", '
           'cTg:"є в Telegram", cPanelOnly:"лише тут (у Telegram не надіслано)", '
           'cNone:"картки ще немає - кімната не дійшла до кінця", cInto:"ціль злиття", cRun:"прогін", '
           'cGate:"ворота", cOpen:"відкриті", cShut:"зачинені", cVerdict:"рев\'ю", cOverruled:"перекрито", '
           'cFindings:"знахідки", cSmells:"ознаки в дифі", cPreview:"прев\'ю", cCheck:"перевірка злиття", '
           'cOutcome:"результат", cTeardown:"дерево кімнати", cNotes:"нотатки", cUntil:"до", '
           'cBuildFailed:"не зібралось - це знахідка про гілку:", askOverrule:"Перекрити вердикт і дозволити злиття?", '
           'a_merge:"злити", a_park:"лишити гілку", a_overrule:"дозволити злиття все одно", '
           'a_fix:"віддати дефекти задачі", a_task:"знахідки окремою задачею", a_minors:"спершу дрібниці", '
           'a_reviewer:"незалежний рев\'ювер", a_preview:"підняти прев\'ю", '
           'o_merged:"злито", o_refused:"відмовлено", o_parked:"гілку лишено", o_done:"зроблено", '
           'p_wanted:"збираю", p_building:"збираю", p_refused:"відмовлено", p_lost:"без відповіді", '
           'p_expired:"вичерпалось", p_gone:"вичерпалось", p_removed:"прибрано", p_dropped:"не збиралось", '
           'p_notree:"у кімнати немає власного дерева",')
EN_KEYS = ('decideSlow:"the bridge has not answered yet - the outcome will appear in this room\'s card", '
           'cardTitle:"room card", k_verdict:"review verdict", k_merge:"merge question", '
           'cTg:"also in Telegram", cPanelOnly:"here only (not sent to Telegram)", '
           'cNone:"no card yet - the room has not reached its ending", cInto:"merge target", cRun:"run", '
           'cGate:"gate", cOpen:"open", cShut:"shut", cVerdict:"review", cOverruled:"overruled", '
           'cFindings:"findings", cSmells:"signs in the diff", cPreview:"preview", cCheck:"merge check", '
           'cOutcome:"outcome", cTeardown:"room tree", cNotes:"notes", cUntil:"until", '
           'cBuildFailed:"did not build - a finding about the branch:", askOverrule:"Overrule the verdict and allow the merge?", '
           'a_merge:"merge", a_park:"keep the branch", a_overrule:"allow the merge anyway", '
           'a_fix:"send the defects to the task", a_task:"findings as a separate task", a_minors:"minors first", '
           'a_reviewer:"independent reviewer", a_preview:"raise the preview", '
           'o_merged:"merged", o_refused:"refused", o_parked:"branch kept", o_done:"done", '
           'p_wanted:"building", p_building:"building", p_refused:"refused", p_lost:"no answer", '
           'p_expired:"expired", p_gone:"expired", p_removed:"removed", p_dropped:"not built", '
           'p_notree:"the room has no tree of its own",')

PANEL = [
    ('''    "/api/decide/result",                                   # a-panel-merge-says-what-happened
''', '''    "/api/decide/result",                                   # a-panel-merge-says-what-happened
    "/api/card",                                            # the-panel-is-where-a-card-lives
'''),
    ('''            if action not in ("merge", "park"):
                return self._json({"ok": False, "error": "unknown action"})
''', '''            # the-panel-is-where-a-card-lives: every action a room's card offers.
            if action not in ("merge", "park", "overrule", "fix", "task", "minors", "reviewer", "preview"):
                return self._json({"ok": False, "error": "unknown action"})
'''),
    ('''        # a-panel-merge-says-what-happened: what the bridge did with the last decision, once it has.
        if parts.path == "/api/decide/result":
''', '''        # the-panel-is-where-a-card-lives: the room's card record, as the bridge keeps it.
        if parts.path == "/api/card":
            if not task:
                return self._json({"ok": False, "error": "no such task"}, 400)
            try:
                with open(os.path.join(SNAP_DIR, "cards", "%s.json" % task["cid"]), encoding="utf-8") as handle:
                    return self._json({"ok": True, "card": json.load(handle)})
            except FileNotFoundError:
                return self._json({"ok": True, "card": None})
            except Exception as error:                                 # noqa: BLE001
                return self._json({"ok": False, "error": str(error)[:120]})
        # a-panel-merge-says-what-happened: what the bridge did with the last decision, once it has.
        if parts.path == "/api/decide/result":
'''),
    ('''    <div id=comments></div>
''', '''    <div id=card></div>
    <div id=comments></div>
'''),
    ('''  try { FILES = await get("/api/files?cid=" + cur); } catch(e){ fail(e); return; }
  await loadComments();
  drawFiles();
}
''', '''  try { FILES = await get("/api/files?cid=" + cur); } catch(e){ fail(e); return; }
  await loadComments();
  drawFiles();
  loadCard();
}
'''),
    ('''    toast(res.text, res.state === "refused" ? "bad" : "");
    return;
  }
  toast(t("decideSlow"), "bad");
}
''', '''    toast(res.text, res.state === "refused" ? "bad" : "");
    if(cid === cur) loadCard();
    return;
  }
  toast(t("decideSlow"), "bad");
}
''' + CARD_JS),
    ('''decideSlow:"місток ще не відповів - результат прийде в Telegram",''', UK_KEYS),
    ('''decideSlow:"the bridge has not answered yet - the outcome will come in Telegram",''', EN_KEYS),
]
PANEL_ASSERT = ['if parts.path == "/api/card":', "async function loadCard(){", "<div id=card></div>",
                "a_overrule:", '"overrule", "fix", "task", "minors", "reviewer", "preview"']


def patch(path, pairs, must, absent=()):
    path = pathlib.Path(path)
    text = path.read_text(encoding="utf-8")
    if MARK in text:
        print("%s: already patched - nothing changed" % path.name)
    else:
        for old, _new in pairs:
            if text.count(old) != 1:
                print("%s: anchor found %d times (want 1):\n%s" % (path.name, text.count(old), old[:240]))
                sys.exit(2)
        for old, new in pairs:
            # Re-counted after the previous replacements, so two anchors that overlap fail loudly.
            if text.count(old) != 1:
                print("%s: anchor overlaps an earlier one:\n%s" % (path.name, old[:240]))
                sys.exit(2)
            text = text.replace(old, new, 1)
        ast.parse(text, filename=str(path))
        mode = os.stat(path).st_mode & 0o7777
        bak = path.with_name(path.name + ".bak-" + SLUG)
        if not bak.exists():
            shutil.copy2(path, bak)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        print("%s: patched (%d anchors), backup %s" % (path.name, len(pairs), bak.name))
    text = path.read_text(encoding="utf-8")
    ast.parse(text, filename=str(path))
    for needle in must:
        if needle not in text:
            print("post-install check failed: %s lacks %r" % (path.name, needle))
            sys.exit(3)
    for needle in absent:
        if needle in text:
            print("post-install check failed: %s still has %r" % (path.name, needle))
            sys.exit(3)


def main(argv):
    chosen = {}
    it = iter(argv)
    for flag in it:
        if flag not in DEFAULTS:
            sys.exit("unknown argument %s (want --bridge / --panel PATH)" % flag)
        chosen[flag] = pathlib.Path(next(it))
    if not argv:
        chosen = dict(DEFAULTS)
    if "--bridge" in chosen:
        patch(chosen["--bridge"], BRIDGE, BRIDGE_ASSERT, BRIDGE_ABSENT)
    if "--panel" in chosen:
        patch(chosen["--panel"], PANEL, PANEL_ASSERT)
    print("ok")


main(sys.argv[1:])
