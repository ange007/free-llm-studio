"""`rigcore.cards` - the room's card: what is sent to the owner about a finished room (verdict, merge
question, preview), its facts for the panel, its buttons, and the tick that keeps a card current.
Design section 3.1 (docs/research/2026-09-29-rig-core-module-design.md), step 14."""
import os
import threading
import time
from datetime import datetime

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.taskconflict as _taskconflict
from rigcore import findings as _findings
import rigcore.gate.hygiene as _hygiene
from rigcore import git as _git
import rigcore.merge.policy as _policy
from rigcore import notify as _notify
from rigcore import preview as _preview
from rigcore import records as _records


def card_facts(cid, row, projects):
    """What the panel shows about the card, as data rather than as the Telegram text."""
    facts = {"branch": row.get("branch") or "", "projects": list(projects or []),
             "title": " ".join(str(row.get("title") or row.get("objective") or "").split())[:160]}
    try:
        facts["into"] = _git.merge_target(projects)
    except Exception:                                            # noqa: BLE001
        facts["into"] = ""
    facts["run"] = run_state_line(row)
    try:
        allowed, why = _policy.merge_allowed(cid)
        facts["gate"] = {"open": bool(allowed), "why": why}
    except Exception as e:                                       # noqa: BLE001
        facts["gate"] = {"open": False, "why": "не порахував: %s" % str(e)[:80]}
    facts["verdict"] = row.get("review_verdict") or ("ok" if row.get("review_ok") else "")
    facts["review_ok"] = bool(row.get("review_ok"))
    facts["overruled"] = bool(row.get("review_overruled"))
    facts["findings"] = list(row.get("review_findings") or [])[:20]
    facts["review_note"] = _findings.strip_machine_blocks(str(row.get("review_note") or ""))[:4000]
    facts["smells"] = list(row.get("merge_smells") or [])[:6]
    return facts


def card_actions(kind, facts):
    # rig-panel-2026-09-27-no-dead-ends (owner rule): a card must never explain a problem with no
    # button beside it. Measured: pie-js-15 (902c23b8) showed "did not build ... send the defects to
    # the task" with no such button - `verdict` was not `changes`, so the ordinary `fix` path never
    # offered it, and the text said outright "тому кнопки немає" ("so there is no button"). A failed
    # preview gets its own action here, ahead of the per-kind branches below and regardless of what
    # they return, because the build failing is true independently of whatever the review verdict is.
    if kind == "merge":
        acts = ["merge", "park", "reviewer"]
        if facts.get("smells") or [f for f in facts.get("findings") or [] if _findings.sev_key(f) == "minor"]:
            acts.append("minors")
    elif kind == "automerge":
        acts = ["automerge_stop"]
    elif kind == "paid_consent":                     # a first-level stage's one paid attempt (`lanes.paid_consent_gate`): the owner's yes or no
        return ["paid_yes", "paid_no"]
    else:
        acts = ["fix", "overrule"]
        if facts.get("findings"):
            acts.append("task")
        acts = acts + ["reviewer", "park"]
    if facts.get("preview_failed") and "buildfix" not in acts:
        acts.append("buildfix")
    return acts


CARD_TICK_SECONDS = 20
_CARD_BUSY = {}


def run_state_line(row):
    """The bridge's own measurement of the room's suite, in one line for the card."""
    line = _findings.clean_test_line(row.get("test_line"))
    # a-project-without-a-test-suite-can-never-merge
    scope = str(row.get("test_scope") or "")
    tail = " (%s)" % scope if scope and scope not in ("повний", "частковий") else ""
    if row.get("test_green") is True:
        return "Прогін (міряв місток): зелений%s - %s" % (tail, line or "без подробиць")
    if row.get("test_green") is False:
        return "Прогін (міряв місток): ЧЕРВОНИЙ%s - %s" % (tail, line or "без подробиць")
    if row.get("test_unmeasured"):
        return "Прогін: не виміряно - %s" % str(row.get("test_unmeasured"))[:240]
    return "Прогін: ще не міряно"


def card_footer(cid):
    """Where the branch would go, what its run said and whether the gate is open."""
    row = _records.recall_goal(cid) or {}
    lines = []
    try:
        lines.append("Ціль злиття: `%s`" % _git.merge_target(_records.row_projects(row)))
    except Exception as e:                                       # noqa: BLE001
        _common.log("картка:", "ціль злиття не прочитав: %s" % str(e)[:80])
    lines.append(run_state_line(row))
    # a-branch-carries-junk-and-nobody-checks: "сміття в гілці" - shown here for Telegram; the same
    # data reaches the browser card through `hygiene_card_publish`'s own `hygiene` key (`/api/card`
    # already forwards the whole card record as-is, no extra wiring needed there).
    if row.get("hygiene_head"):
        findings, flagged = _hygiene.split_findings(row.get("hygiene_findings"))
        lines.append("Сміття в гілці: %s" % (
            _hygiene.hygiene_summary_line(findings) if findings else "чисто"))
        if findings:
            lines.append(_hygiene.hygiene_findings_text(findings))
        big = [f for f in flagged if f.get("kind") == "big_file"]
        litter = [f for f in flagged if f.get("kind") == "main_litter"]
        flagged = [f for f in flagged if f.get("kind") not in ("big_file", "main_litter")]
        if litter:                       # report only: files that appeared in the project's main checkout while the room ran
            lines.append(_i18n.t("cards.main_litter_head"))
            lines.append(_hygiene.hygiene_findings_text(litter))
        if flagged:                     # the branch edits what measures it: for the owner's eyes, never a block
            lines.append("Увага - гілка міняє те, чим міряють її саму:")
            lines.append(_hygiene.hygiene_findings_text(flagged))
        if big:                          # a warning only (hygiene.big_file_lines)
            lines.append(_hygiene.big_file_note(big))
    try:
        allowed, why = _policy.merge_allowed(cid)
        lines.append("Ворота злиття: %s - %s" % ("відкриті" if allowed else "зачинені", why))
    except Exception as e:                                       # noqa: BLE001
        _common.log("картка:", "ворота не порахував: %s" % str(e)[:80])
    return _common.NL.join(lines)


def send_card(cid, kind, text, keyboard, projects=None, facts=None):
    """Send a room's card (`verdict` or `merge`) and keep what is needed to thread under it and edit it."""
    row = _records.recall_goal(cid) or {}
    projects = list(projects or _records.row_projects(row))
    head = ""
    try:
        head = str(_git.branch_head(cid, projects[0]) or "") if projects else ""
    except Exception:                                            # noqa: BLE001
        head = ""
    plan = None
    try:
        plan = _preview.preview_plan(row, projects, head)
    except Exception as e:                                       # noqa: BLE001
        _common.log("прев'ю:", "%s: не вирішив, що показувати - %s" % (str(cid)[:8], str(e)[:80]))
    old = _records.card_load(cid).get("preview") or {}
    # The same head is already served (a verdict overruled, then the merge card): show that one again
    # instead of building the same code twice.
    # Not by stack NAME: a preview built from the head (the room's tree gone) is named from the head, the plan's name from the
    # tree id, and the same code under two names is still the same code (live 2026-10-18: the name check threw an `up` preview
    # away on the auto-merge card, the rebuild hit "already exists" and the merge never ran).
    if (plan and plan.get("state") == "wanted" and head and old.get("state") == "up" and old.get("stack")
            and old.get("head") == head and not _preview.preview_expired(old)):
        plan = dict(old)
        plan.pop("keep", None)
    # the-panel-is-where-a-card-lives: the record is written whether or not Telegram takes the card.
    chat, thread = _notify.conv_target(cid)
    if chat is not None and thread is None:
        text = "[%s] %s" % (str(cid)[:8], text)
    line = _preview.preview_line(plan) if plan else ""
    body = text + (_common.NL + _common.NL + line if line else "")
    got = {}
    if chat is not None and not _notify.telegram_off():
        try:
            with _notify.notice_as("send_card:" + kind):         # the rule table: a card that asks for a decision rings, one that only announces does not
                got = _notify.say_kb(chat, body[:4096], keyboard, thread) or {}
        except Exception as e:                                   # noqa: BLE001
            _common.log("повідомлення:", str(e)[:120])
            got = {}
    else:
        _common.log("картка:", "%s: Telegram не налаштований або вимкнений - картка лише в панелі" % str(cid)[:8])
    msg = (got.get("result") or {}).get("message_id")
    facts_now = card_facts(cid, row, projects)
    facts_now.update(facts or {})
    # rig-panel-2026-09-27-no-dead-ends: `plan` above is this same card's preview - `card_actions()`
    # reads this to offer "buildfix" whenever the build itself is what is broken, independent of `kind`
    # or the review verdict.
    facts_now["preview_failed"] = bool(plan and plan.get("state") == "failed")
    actions_now = card_actions(kind, facts_now)
    now = datetime.utcnow().isoformat()

    def change(store):
        prev = store.get("card") or {}
        if prev.get("msg"):
            hist = store.get("history") or []
            hist.append({k: prev.get(k) for k in ("kind", "msg", "at", "state", "head")})
            store["history"] = hist[-8:]
        store["card"] = {"kind": kind, "chat": chat, "thread": thread, "msg": msg, "text": text,
                         "kb": keyboard, "head": head, "at": now, "state": "open", "sent": bool(msg)}
        store["facts"] = facts_now
        store["actions"] = actions_now
        store.pop("outcome", None)
        store.pop("teardown", None)
        store.pop("merge_check", None)
        if plan:
            plan.setdefault("at", now)
            store["preview"] = plan
        store["checks"] = {"merge": "wanted"}
    try:
        _records.card_update(cid, change)
    except Exception as e:                                       # noqa: BLE001
        _common.log("картка:", "%s: запис картки не збережено - %s" % (str(cid)[:8], str(e)[:100]))
    if msg:
        _common.log("картка:", "%s: %s -> повідомлення %s%s" % (str(cid)[:8], kind, msg,
                                                        (", прев'ю: %s" % plan.get("state")) if plan else ""))
        _preview._CARD_TICK[0] = 0.0
    elif chat is not None and str(chat) == str(_config.ROOM_CHAT) and not _notify.telegram_off():
        # `say_kb` into the rooms chat speaks through `room_say` and hands back no message id by design: said, not lost
        _common.log("card:", "%s: %s said in the rooms chat (no message id by design), the card record is saved" % (str(cid)[:8], kind))
    elif any(got.get(k) for k in _notify.GATE_ANSWERS):
        # The notice gate answered, not Telegram (2026-11-19: two automerge cards of identical words were folded into the one already in the
        # topic, "repeat x2", and were logged as "no answer from Telegram" when Telegram had not been asked). The record is saved.
        _common.log("card:", "%s: %s not sent - the notice gate kept it back: %s; the card record is saved" % (
            str(cid)[:8], kind, ", ".join("%s=%s" % (k, got[k]) for k in _notify.GATE_ANSWERS if got.get(k))))
    else:
        _common.log("картка:", "%s: %s не надіслалась - %s" % (str(cid)[:8], kind,
                                                       str(got.get("description") or got.get("error") or "no answer from Telegram")[:120]))
    return True


def card_resolved(cid, why, keep_preview=False, message_id=None):
    """The owner answered the card. Only the recorded card: a button on an older one changes nothing."""
    def change(st):
        card = st.get("card") or {}
        if not card:
            return
        if message_id and card.get("msg") and int(card["msg"]) != int(message_id):
            return
        card["state"] = why
        card["resolved_at"] = datetime.utcnow().isoformat()
        st["card"] = card
        pv = st.get("preview") or {}
        if pv:
            # a-room-ends-with-a-card-the-owner-can-open-keep: the last answer decides - an earlier
            # "keep" (an overruled verdict) must not outlive a later "park".
            pv["keep"] = bool(keep_preview)
            if not keep_preview and pv.get("state") == "wanted":
                pv["state"] = "dropped"
            st["preview"] = pv
    _records.card_update(cid, change)
    _preview._CARD_TICK[0] = 0.0


def card_merge_note(cid):
    """Whether the branch lands cleanly on its merge target - `git merge-tree`, which changes nothing."""
    row = _records.recall_goal(cid) or {}
    branch = row.get("branch")
    lines = []
    for project in (_records.row_projects(row) if branch else []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        command = _git.base_branch_cmd(root) + (
            'echo "BASE:$BASE"; '
            'echo "BEHIND:$(git -C %s rev-list --count %s..$BASE 2>/dev/null)"; '
            'OUT=$(git -C %s merge-tree --write-tree --name-only --no-messages "$BASE" %s 2>&1); '
            'echo "RC:$?"; echo "$OUT" | sed -n 2,41p | sed s/^/F:/' % (root, branch, root, branch))
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": command, "timeout": 120}) or {}
        except Exception as e:                                   # noqa: BLE001
            lines.append("• %s: не перевірив (%s)" % (project, str(e)[:80]))
            continue
        marks, files = {}, []
        for line in str(out.get("stdout") or "").splitlines():
            if line.startswith("F:"):
                if line[2:].strip():
                    files.append(line[2:].strip())
            elif ":" in line and line.split(":", 1)[0] in ("BASE", "BEHIND", "RC"):
                marks[line.split(":", 1)[0]] = line.split(":", 1)[1].strip()
        base = marks.get("BASE") or "?"
        behind = marks.get("BEHIND") or ""
        if marks.get("RC") == "0":
            text = "• %s: чисто лягає на `%s`" % (project, base)
            if behind.isdigit() and int(behind) > 0:
                text += " (відтоді, як гілку відгалужено, `%s` пішла вперед на %s коміт(ів))" % (base, behind)
            lines.append(text)
        elif marks.get("RC") == "1" and _taskconflict.kind(files, str(row.get("task") or "")) == _taskconflict.TASK_FILES:
            lines.append(_i18n.t("merge.merge_check_tasks_only", project=project, base=base, files=", ".join(files[:6])))
        elif marks.get("RC") == "1":
            lines.append("• %s: злиття в `%s` дасть конфлікт - %s" % (project, base, ", ".join(files[:6]) or "?"))
        else:
            lines.append("• %s: не перевірив (%s)" % (project, " ".join(files[:2])[:120] or "git мовчить"))
    if lines:
        _records.card_update(cid, lambda st: st.update({"merge_check": lines}))
        _notify.card_note(cid, _common.NL.join(["Перевірка злиття (git merge-tree, нічого не змінює):"] + lines))

    def change(st):
        st.setdefault("checks", {})["merge"] = "done"
    _records.card_update(cid, change)


def _card_work(cid, todo):
    try:
        if todo == "merge":
            card_merge_note(cid)
        elif todo == "build":
            _preview.card_build_preview(cid)
        elif todo == "remove":
            _preview.card_drop_preview(cid)
        elif todo == "expired":
            _preview.card_preview_expired(cid)
    except Exception as e:                                       # noqa: BLE001
        _common.log("картка:", "%s: %s не вдалось - %s" % (str(cid)[:8], todo, str(e)[:120]))
        try:
            if todo == "merge":
                _records.card_update(cid, lambda st: st.setdefault("checks", {}).update({"merge": "failed"}))
            elif todo == "build":
                _preview._preview_set(cid, "lost", {"reason": str(e)[:160]})
                _preview.card_refresh(cid)
        except Exception:                                        # noqa: BLE001
            pass
    finally:
        _CARD_BUSY.pop(cid, None)


def drive_cards():
    """From the events loop: the work cards wait for - merge check, preview build, removal, expiry."""
    now = time.time()
    if now - _preview._CARD_TICK[0] < CARD_TICK_SECONDS:
        return
    _preview._CARD_TICK[0] = now
    try:
        names = sorted(os.listdir(_records.CARD_DIR))
    except Exception:                                            # noqa: BLE001
        return
    for name in names:
        if name.startswith(".") or not name.endswith(".json"):
            continue
        cid = name[: -len(".json")]
        if cid in _CARD_BUSY:
            continue
        store = _records.card_load(cid)
        card = store.get("card") or {}
        pv = store.get("preview") or {}
        state = pv.get("state")
        todo = ""
        if (store.get("checks") or {}).get("merge") == "wanted" and card:
            todo = "merge"
        elif state == "building" and now - float(pv.get("started") or 0) > 1800:
            # A build this process did not start (the bridge restarted under it): ask again.
            _preview._preview_set(cid, "wanted")
            continue
        elif state == "wanted":
            if card.get("state") != "open" and not pv.get("forced"):
                _preview._preview_set(cid, "dropped")
                continue
            # One build at a time: each is a heavy compose build on the host that serves the live sites.
            if "build" in _CARD_BUSY.values():
                continue
            todo = "build"
        elif state == "up":
            if _preview.preview_finished(cid, store):
                todo = "remove"
            elif _preview.preview_expired(pv):
                todo = "expired"
        if not todo:
            continue
        _CARD_BUSY[cid] = todo
        threading.Thread(target=_card_work, args=(cid, todo), daemon=True).start()


def say_verdict(cid, branch, verdict, text):
    """Show the review's verdict with buttons: hand it to the task, disagree, look at the diff.

    Without buttons a verdict is a wall of text that does not show what to do next: the pipeline knew the answer
    ("the defects go to the task"), but the watchdog knew it, not the one reading the message.
    """
    head = {_findings.VERDICT_CHANGES: "рев'ю просить правок",
            _findings.VERDICT_DIAGNOSIS: "рев'ю: дифф і задача - про різне",
            _findings.VERDICT_OK: "рев'ю приймає"}.get(verdict,
                                             "рев'ю: %s" % VERDICT_HUMAN.get(verdict, verdict))
    body = _common.NL.join([
        "**%s** — гілка `%s`" % (head, branch or "без гілки"),
        "",
        (text or "").strip()[:3000],
    ])
    # a-room-ends-with-a-card-the-owner-can-open: where it would go, what the run said, the gate.
    footer = card_footer(cid)
    if footer:
        body += _common.NL + _common.NL + footer
    # The review button only when there is a review page to send somebody to. Telegram rejects an
    # inline button whose `url` is not absolute (`BUTTON_URL_INVALID`) and refuses the *whole* message
    # with it, so an empty `REVIEW_URL` has to drop the button rather than be formatted into one.
    rows = []
    if _config.REVIEW_URL:
        rows.append([{"text": "переглянути зміни",
                      "url": "%s/?cid=%s" % (_config.REVIEW_URL.rstrip("/"), cid[:8])}])
    rows.append([{"text": "віддати дефекти задачі", "callback_data": "rvfix:" + cid[:8]},
                 {"text": "дозволити злиття все одно", "callback_data": "rvskip:" + cid[:8]}])
    # A separate task out of the findings: when there are many, finishing them in the same conversation costs more
    # than starting a new one with a plan — and then the watchdog can see the plan.
    if (_records.recall_goal(cid) or {}).get("review_findings"):
        rows.insert(1, [{"text": "взяти в роботу окремо", "callback_data": "rvtask:" + cid[:8]}])
    keyboard = {"inline_keyboard": rows}
    return send_card(cid, "verdict", body, keyboard,
                     facts={"verdict": verdict, "verdict_text": (text or "").strip()[:3000]})


# What a person sees. One dictionary, one place of translation.
VERDICT_HUMAN = {
    _findings.VERDICT_OK: "приймаю",
    _findings.VERDICT_CHANGES: "потрібні правки",
    _findings.VERDICT_DIAGNOSIS: "не той діагноз",
    _findings.VERDICT_NONE: "без вердикту",
}

_hooks.set_card_sender(lambda *args, **kwargs: send_card(*args, **kwargs))        # `lanes.ask_paid_consent` (a lower layer) sends its card through `common.hooks.request_card`

__all__ = ['CARD_TICK_SECONDS', 'VERDICT_HUMAN', '_CARD_BUSY', '_card_work', 'card_actions', 'card_facts', 'card_footer', 'card_merge_note', 'card_resolved', 'drive_cards', 'run_state_line', 'say_verdict', 'send_card']
