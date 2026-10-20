#!/usr/bin/env python3
r"""A room ends with a card the owner can open: a preview link, the real merge target, a message id to
thread under, and a gate that can measure a component.

Measured 2026-09-23 on LXC 109 (bridge.py md5 255f7c69, goal-watch.py 62e9d800) and VM 105 (sk-run
e16abd7d), for four task files:

  * docs/TASKS/proposed/rig-apphost-2026-09-23-the-merge-request-carries-no-preview-link.md - nothing at
    the end of a room called `serve_for(<project>, ref=<tree>)`; a failed demo build of a room's branch
    (pie-js-15 902c23b8, tsc "Cannot find name 'DrawMode'") was found only by running it by hand.
  * docs/TASKS/proposed/rig-bridge-2026-09-23-the-reviewer-is-told-to-diff-against-master.md - REVIEWER_BRIEF
    said `git diff master..<branch>` six times; pie-js has no master (future is its working branch).
    The merge / conflict / park messages said "master" as well.
  * the card stores no message id: say_verdict / ask_merge went through say_conv -> say_kb and threw
    the sendMessage result away, so nothing could reply under a card or edit it.
  * docs/TASKS/proposed/rig-bridge-2026-09-23-a-component-rooms-run-can-never-be-measured.md - gate_run
    passed `components/pie-js` to run_tests: "DENIED: bad app name", and with the leaf "'pie-js' is a
    component: it has no compose stack". Measured by hand the same day through the path this installs
    (sk-run `npm pie-js test --in=<key>`, tool_run): f7d54b0f -> Tests 4 failed | 439 passed (443),
    exit 1, 30 s; 902c23b8 -> Tests 8 failed | 435 passed (443), exit 1; 0c6429f5 and 00fee4fc ->
    exit 216 with no output (their trees' node_modules has no vitest); canonical future -> the same 4
    plugin-text failures (font metrics in node:22-slim).

What changes (bridge.py):
  * send_card(): the verdict card and the merge card are sent through one function that records the
    message id, chat, topic, text and keyboard in data/run-snapshots/cards/<cid>.json - its own file,
    because goal-watch rewrites the goal record from a copy it read before the card went out.
  * card_note(): later notes reply under the card (reply_parameters); card_refresh() edits the card's
    preview line in place, keeping its keyboard while it is open.
  * a room whose project has a demo (compose.demo.yaml in the tree or the project, or a legacy
    .freellm/deploy) gets `serve_for(<leaf>, ref=<tree id>, minutes=240)` from the bridge's events loop
    (drive_cards, one build at a time, off the goal-watch pass); the URLs, EXPIRES and an HTTP probe
    of the port URL go onto the card, a failed build goes there with its first error lines, a refusal
    verbatim. A merge-tree check ("applies cleanly to <base>") threads under the card too.
  * TTL 240 min (sk-run's ceiling), no timer renewal - each preview is an image and a 1 GB container on
    the host serving the live sites; rebuilt when a new card goes out for a new head, removed when the
    card is answered (fix / task / minors / park) or the branch is merged or gone, brought back by a
    `pvup:` button in a note under the card once it has expired.
  * REVIEWER_BRIEF and the merge / conflict / park messages name the room's merge target (the rule of
    c15d74f: .freellm/branch, else the checked-out branch, else master/main).
  * gate_run(): a components/* or libs/* project runs its own `npm test` in the room's tree through
    run_npm_script (sk-run tool_run) and is judged by the exit code once the runner printed its summary;
    a run with no summary or a refusal is "not measured" with the precise reason, kept on the record
    (test_unmeasured) so the card can say it. No tree -> not measured (the canonical checkout is never
    run for a room).
  * branch_summary(): a green run no longer also says "no run recorded", and a red one is shown even
    when there is history.
  * resend_card(cid): re-renders a room's current card from its record (used for re-sending the cards of
    existing rooms after install).

goal-watch.py: the two "злито в master" lines of its disabled merge branch name the target.

Idempotent (the slug is the marker), exact anchors, exits non-zero on a miss, ast.parse before install,
temp + os.replace, mode preserved, `.bak-<slug>` beside each file, post-install assertions.

Usage:  python3 rig/.a-room-ends-with-a-card-the-owner-can-open.py [--bridge P] [--goalwatch P]
        (no arguments: the two repository copies)
"""
import ast
import os
import pathlib
import shutil
import sys
import tempfile

SLUG = "a-room-ends-with-a-card-the-owner-can-open"
MARK = SLUG

TOP = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks"
DEFAULTS = {"--bridge": TOP / "oh-telegram" / "bridge.py",
            "--goalwatch": TOP / "oh-telegram" / "goal-watch.py"}

SECTION = r'''# ---------------------------------------------------------------------------------------------------
# a-room-ends-with-a-card-the-owner-can-open (2026-09-23). The card a room ends with - the review's
# verdict or the merge question - is the one message the owner acts on, and it was sent and forgotten:
# no message id was kept, so nothing could reply under it or update it; it carried no way to see the
# branch running; and a branch whose demo does not even build (pie-js-15 902c23b8: tsc "Cannot find
# name 'DrawMode'") was found only by somebody running the preview by hand.
#
# Every card is now recorded in its own small file, cards/<cid>.json beside the goal records - not in
# the goal record, because goal-watch writes that record back from a copy it read before the card went
# out, and the id would be lost the same second. Notes thread under the card by that id; the card's
# preview line is edited in place when the preview is ready, has failed, expired or was removed.
#
# The preview lives 240 minutes - sk-run's own ceiling for a temporary stack - and is not renewed on a
# timer. Each one is a built image plus a container with a 1 GB limit on VM 105, the host that also
# serves the live kontrl and vicus and has stalled on memory before (host_memory, the NFS reclaim
# deadlock). A card can wait for days (0c6429f5's did); a timer keeping its preview alive would hold
# that memory for nobody. So: built when the card goes out, rebuilt when a card goes out for a new head,
# removed when the card is answered or the branch is merged or gone, and brought back by one button
# under the card once it has expired.
CARD_PREVIEW_MINUTES = max(1, min(240, int(os.environ.get("CARD_PREVIEW_MINUTES", "240") or 240)))
CARD_DIR = os.path.join(SNAP_DIR, "cards")
CARD_TICK_SECONDS = 20
_CARD_LOCK = threading.Lock()
_CARD_BUSY = {}
_CARD_TICK = [0.0]
IP_URL = re.compile(r"^http://\d+\.\d+\.\d+\.\d+:\d+")


def card_path(cid):
    return os.path.join(CARD_DIR, "%s.json" % cid)


def card_load(cid):
    """The room's card record: {"card": {...}, "preview": {...}, "checks": {...}, "notes": [...]}."""
    try:
        with open(card_path(cid), encoding="utf-8") as fh:
            got = json.load(fh)
    except Exception:                                            # noqa: BLE001
        return {}
    return got if isinstance(got, dict) else {}


def card_update(cid, change):
    """Read, change, write back - under a file lock: the bridge and goal-watch are two processes."""
    import fcntl
    import tempfile
    os.makedirs(CARD_DIR, exist_ok=True)
    with _CARD_LOCK:
        with open(os.path.join(CARD_DIR, ".lock"), "a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                store = card_load(cid)
                change(store)
                fd, tmp = tempfile.mkstemp(dir=CARD_DIR, prefix=".%s." % str(cid)[:8])
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(store, fh, ensure_ascii=False)
                os.replace(tmp, card_path(cid))
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return store


def project_leaf(project):
    """`components/pie-js` -> `pie-js`: the only form of a package's name sk-run accepts."""
    return str(project or "").rstrip("/").split("/")[-1]


def is_library_project(project):
    """components/* and libs/*: packages with no compose stack of their own (sk-run's is_component)."""
    return str(project or "").startswith(("components/", "libs/"))


def room_tree_id(row):
    """The canvas's directory name of the room's tree - what sk-run `preview` and `--in=` are given."""
    return os.path.basename(str((row or {}).get("worktree") or "").rstrip("/"))


def preview_stack_name(project, tree_id):
    """sk-run's own name for a preview stack: <leaf, 9 chars>-pv-<first 8 of the tree id>."""
    leaf = re.sub(r"[^a-z0-9-]", "", project_leaf(project).lower())
    leaf = re.sub(r"^[^a-z]*", "", leaf)[:9]
    if leaf.endswith("-"):
        leaf = leaf[:-1]
    short = re.sub(r"[^a-z0-9]", "", str(tree_id or "").lower())[:8]
    return "%s-pv-%s" % (leaf, short) if leaf and short else ""


def project_demo(project, row=None):
    """What the app host would preview for this project: "compose", "legacy", "" (none), None (unknown).

    The same order as sk-run `preview`: the room tree's compose.demo.yaml, else the project's, else a
    legacy `.freellm/deploy` (`.rig/deploy`) of the project - read in the canvas, which sees both trees.
    """
    canon = "%s/%s" % (CANVAS_PROJECT_ROOT, project)
    home = str((row or {}).get("worktree") or "").rstrip("/")
    tree = "%s/%s" % (home, project_leaf(project)) if home else canon
    command = ("if [ -f %s/compose.demo.yaml ] || [ -f %s/compose.demo.yaml ]; then echo DEMO:compose; "
               "elif [ -r %s/.freellm/deploy ] || [ -r %s/.rig/deploy ]; then echo DEMO:legacy; "
               "else echo DEMO:-; fi" % (tree, canon, canon, canon))
    try:
        out = oh_post("/bash/execute_bash_command", {"command": command, "timeout": 60}) or {}
    except Exception as e:                                       # noqa: BLE001
        log("прев'ю:", "%s: не прочитав, чи є демо - %s" % (project, str(e)[:80]))
        return None
    for line in str(out.get("stdout") or "").splitlines():
        if line.startswith("DEMO:"):
            got = line.split(":", 1)[1].strip()
            return "" if got == "-" else got
    return None


def merge_target(projects):
    """The branch (or branches) a room's work is merged into, by name - base_branch_cmd's rule."""
    names = sorted(set(n for n in (base_branch_name(p) for p in (projects or [])) if n))
    return "/".join(names) or "master"


def run_state_line(row):
    """The bridge's own measurement of the room's suite, in one line for the card."""
    line = clean_test_line(row.get("test_line"))
    if row.get("test_green") is True:
        return "Прогін (міряв місток): зелений - %s" % (line or "без подробиць")
    if row.get("test_green") is False:
        return "Прогін (міряв місток): ЧЕРВОНИЙ - %s" % (line or "без подробиць")
    if row.get("test_unmeasured"):
        return "Прогін: не виміряно - %s" % str(row.get("test_unmeasured"))[:240]
    return "Прогін: ще не міряно"


def card_footer(cid):
    """Where the branch would go, what its run said and whether the gate is open."""
    row = recall_goal(cid) or {}
    lines = []
    try:
        lines.append("Ціль злиття: `%s`" % merge_target(row_projects(row)))
    except Exception as e:                                       # noqa: BLE001
        log("картка:", "ціль злиття не прочитав: %s" % str(e)[:80])
    lines.append(run_state_line(row))
    try:
        allowed, why = merge_allowed(cid)
        lines.append("Ворота злиття: %s - %s" % ("відкриті" if allowed else "зачинені", why))
    except Exception as e:                                       # noqa: BLE001
        log("картка:", "ворота не порахував: %s" % str(e)[:80])
    return NL.join(lines)


def preview_plan(row, projects, head):
    """Which of the room's projects the card previews, and as which stack. None: nothing to preview."""
    tree_id = room_tree_id(row)
    for project in (projects or []):
        demo = project_demo(project, row)
        if not demo:
            continue
        plan = {"project": project, "demo": demo, "head": head or ""}
        if not tree_id:
            plan["state"] = "notree"
            return plan
        plan.update({"tree": tree_id, "stack": preview_stack_name(project, tree_id), "state": "wanted"})
        return plan
    return None


def preview_expired(pv):
    """Whether the lifetime sk-run printed (`EXPIRES: 2026-09-23T21:44:46Z`) is over."""
    import calendar
    try:
        until = calendar.timegm(time.strptime(str((pv or {}).get("expires") or ""), "%Y-%m-%dT%H:%M:%SZ"))
    except Exception:                                            # noqa: BLE001
        return False
    return time.time() >= until


def _hhmm(stamp):
    stamp = str(stamp or "")
    return stamp[11:16] if len(stamp) >= 16 else (stamp or "?")


def preview_line(pv):
    """The card's preview line for the preview's current state. "" = the card says nothing about it."""
    pv = pv or {}
    state = pv.get("state")
    how = ("з її compose.demo.yaml" if pv.get("demo") == "compose"
           else "як є (legacy .freellm/deploy, без збирання)")
    if state in ("wanted", "building"):
        return "Прев'ю гілки: збираю на app host %s - посилання прийде відповіддю на цю картку." % how
    if state == "up":
        urls = pv.get("urls") or []
        shown = [u for u in urls if u.endswith(".local")] + [u for u in urls if IP_URL.match(u)]
        text = "Прев'ю гілки (до %s UTC): %s" % (_hhmm(pv.get("expires")), " · ".join(shown or urls))
        if pv.get("probe") and pv.get("probe") != "200":
            text += " - на перевірці відповіло: %s" % pv.get("probe")
        return text
    if state == "failed":
        head = "Прев'ю гілки НЕ зібралось (код %s) - це знахідка про саму гілку:" % pv.get("code")
        return NL.join([head] + ["  " + line for line in (pv.get("errors") or [])[:6]])
    if state == "refused":
        return "Прев'ю відмовлено: %s" % str(pv.get("reason") or "")[:400]
    if state == "lost":
        return "Прев'ю: відповіді не дочекався (%s)" % str(pv.get("reason") or "")[:200]
    if state == "expired":
        return ("Прев'ю вичерпалось о %s UTC (живе %d хв, щоб не тримати памʼять app host) - "
                "«підняти прев'ю» у нотатці під карткою." % (_hhmm(pv.get("expires")), CARD_PREVIEW_MINUTES))
    if state == "gone":
        return "Прев'ю вичерпалось о %s UTC." % _hhmm(pv.get("expires"))
    if state == "removed":
        return "Прев'ю прибрано: картку вирішено."
    if state == "notree":
        return "Прев'ю: у кімнати немає власного дерева - показати гілку нема з чого."
    return ""


def send_card(cid, kind, text, keyboard, projects=None):
    """Send a room's card (`verdict` or `merge`) and keep what is needed to thread under it and edit it."""
    row = recall_goal(cid) or {}
    projects = list(projects or row_projects(row))
    head = ""
    try:
        head = str(branch_head(cid, projects[0]) or "") if projects else ""
    except Exception:                                            # noqa: BLE001
        head = ""
    plan = None
    try:
        plan = preview_plan(row, projects, head)
    except Exception as e:                                       # noqa: BLE001
        log("прев'ю:", "%s: не вирішив, що показувати - %s" % (str(cid)[:8], str(e)[:80]))
    old = card_load(cid).get("preview") or {}
    # The same head is already served (a verdict overruled, then the merge card): show that one again
    # instead of building the same code twice.
    if (plan and plan.get("state") == "wanted" and head and old.get("state") == "up"
            and old.get("stack") == plan.get("stack") and old.get("head") == head
            and not preview_expired(old)):
        plan = dict(old)
        plan.pop("keep", None)
    chat, thread = conv_target(cid)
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
    now = datetime.utcnow().isoformat()

    def change(store):
        prev = store.get("card") or {}
        if prev.get("msg"):
            hist = store.get("history") or []
            hist.append({k: prev.get(k) for k in ("kind", "msg", "at", "state", "head")})
            store["history"] = hist[-8:]
        store["card"] = {"kind": kind, "chat": chat, "thread": thread, "msg": msg, "text": text,
                         "kb": keyboard, "head": head, "at": now, "state": "open" if msg else "unsent"}
        if plan:
            plan.setdefault("at", now)
            store["preview"] = plan
        store["checks"] = {"merge": "wanted" if msg else "skip"}
    try:
        card_update(cid, change)
    except Exception as e:                                       # noqa: BLE001
        log("картка:", "%s: запис картки не збережено - %s" % (str(cid)[:8], str(e)[:100]))
    if msg:
        log("картка:", "%s: %s -> повідомлення %s%s" % (str(cid)[:8], kind, msg,
                                                        (", прев'ю: %s" % plan.get("state")) if plan else ""))
        _CARD_TICK[0] = 0.0
    else:
        log("картка:", "%s: %s не надіслалась - %s" % (str(cid)[:8], kind,
                                                       str(got.get("description") or "")[:120]))
    return True


def card_refresh(cid):
    """Edit the card in place: its text with today's preview line, its keyboard while it is open."""
    store = card_load(cid)
    card = store.get("card") or {}
    if not card.get("msg") or not card.get("chat"):
        return False
    line = preview_line(store.get("preview"))
    text = str(card.get("text") or "") + (NL + NL + line if line else "")
    params = dict(chat_id=card["chat"], message_id=int(card["msg"]), text=text[:4096],
                  link_preview_options={"is_disabled": True})
    if card.get("state") == "open" and card.get("kb"):
        params["reply_markup"] = card["kb"]
    got = tg("editMessageText", **params) or {}
    if not got.get("ok") and "not modified" not in str(got.get("description") or ""):
        log("картка:", "%s: не оновилась - %s" % (str(cid)[:8], str(got.get("description") or "")[:100]))
    return bool(got.get("ok"))


def card_note(cid, text, keyboard=None):
    """A note that replies under the room's card - so what came later is read where the decision is."""
    store = card_load(cid)
    card = store.get("card") or {}
    chat, thread = card.get("chat"), card.get("thread")
    if not chat:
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
            if keep_preview:
                pv["keep"] = True
            elif pv.get("state") == "wanted":
                pv["state"] = "dropped"
            st["preview"] = pv
    card_update(cid, change)
    _CARD_TICK[0] = 0.0


# The buttons that answer a card. `keep`: the same head is likely to come back on the next card (an
# overruled verdict is followed by the merge question; a refused or conflicting merge by another), so
# its preview stays until that card, the merge or its own lifetime decides.
CARD_ANSWERS = (("rvfix:", "fix", False), ("rvtask:", "task", False), ("rvmin:", "minors", False),
                ("rvskip:", "overruled", True), ("nomrg:", "parked", False), ("mrg:", "merge-pressed", True))


def card_answered(data, message_id=None):
    for prefix, why, keep in CARD_ANSWERS:
        if str(data or "").startswith(prefix):
            cid, _row = goal_row_by_short(str(data).split(":", 1)[1])
            if cid:
                card_resolved(cid, why, keep, message_id)
            return


def preview_again(short, toast, chat_id, message_id):
    """The `pvup:` button: the expired preview of a still open card, built again."""
    cid, _row = goal_row_by_short(short)
    if not cid:
        toast("Не знайшла цю задачу", True)
        return
    pv = card_load(cid).get("preview") or {}
    if not pv.get("stack"):
        toast("Для цієї кімнати прев'ю немає", True)
        return
    if pv.get("state") in ("wanted", "building"):
        toast("Уже збираю")
        return
    head = ""
    try:
        head = str(branch_head(cid, pv.get("project")) or "")
    except Exception:                                            # noqa: BLE001
        head = ""

    def change(st):
        p = st.get("preview") or {}
        p.update({"state": "wanted", "head": head or p.get("head") or "", "forced": True})
        p.pop("keep", None)
        st["preview"] = p
    card_update(cid, change)
    if message_id:
        tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
           reply_markup={"inline_keyboard": []})
    toast("Піднімаю прев'ю - посилання прийде під карткою")
    _CARD_TICK[0] = 0.0


BUILD_ERROR = re.compile(r"(?i)(error TS\d+|\berror\b|ERR!|failed to solve|cannot find|not found|"
                         r"did not complete)")


def build_error_lines(out, limit=6):
    """The first error lines of a failed demo build, without buildkit's `#12 3.45` prefixes."""
    picked = []
    text = strip_ansi(out)
    for raw in text.splitlines():
        flat = re.sub(r"^#\d+\s+(\d+(\.\d+)?\s+)?", "", raw.strip()).strip()
        if not flat or flat.lower().startswith(("npm warn", "npm notice", "the demo did not build")):
            continue
        if not BUILD_ERROR.search(flat):
            continue
        if flat[:220] not in picked:
            picked.append(flat[:220])
        if len(picked) >= limit:
            break
    if not picked:
        tail = [line.strip() for line in text.splitlines() if line.strip()]
        picked = [line[:220] for line in tail[-4:]]
    return picked


def preview_result(got):
    """sk-run `preview`'s answer as a state: up (URLs, EXPIRES), failed, refused or lost."""
    if not isinstance(got, dict):
        return {"state": "lost", "reason": "serverkit не віддав результату"}
    out = strip_ansi(str(got.get("output") or ""))
    code = got.get("exit_code")
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    denied = [line for line in lines if line.startswith(("DENIED:", "REFUSED:"))]
    if denied:
        return {"state": "refused", "reason": " | ".join(denied[:3])[:400], "code": code}
    if got.get("error"):
        return {"state": "lost", "reason": str(got.get("error"))[:200], "code": code}
    urls = [line.split()[1] for line in lines if line.startswith("URL:") and len(line.split()) > 1]
    expires = next((line.split()[1] for line in lines
                    if line.startswith("EXPIRES:") and len(line.split()) > 1), "")
    if urls and code == 0:
        return {"state": "up", "urls": urls, "expires": expires, "code": code}
    if code not in (None, 0) or any("did not build or start" in line for line in lines):
        return {"state": "failed", "code": code, "errors": build_error_lines(out)}
    return {"state": "lost", "reason": (" ".join(lines[-3:]) or "без виводу")[:200], "code": code}


def _preview_set(cid, state, extra=None, drop=()):
    def change(st):
        p = st.get("preview") or {}
        for key in drop:
            p.pop(key, None)
        p["state"] = state
        p.update(extra or {})
        st["preview"] = p
    card_update(cid, change)


def card_build_preview(cid):
    """Serve the room's tree with the project's demo, then put the answer on the card and under it."""
    pv = card_load(cid).get("preview") or {}
    if pv.get("state") != "wanted" or not pv.get("stack"):
        return
    _preview_set(cid, "building", {"started": time.time()})
    args = {"name": project_leaf(pv.get("project")), "ref": pv.get("tree"), "minutes": CARD_PREVIEW_MINUTES}
    log("прев'ю:", "%s: збираю %s (голова %s)" % (str(cid)[:8], pv.get("stack"), str(pv.get("head"))[:8]))
    got = sk_call("serve_for", args, timeout=1000)
    if "already exists" in strip_ansi(str((got or {}).get("output") or "")):
        # The previous card's preview of an older head: it goes, and this head is built instead.
        sk_call("remove_app", {"name": pv.get("stack")}, timeout=400)
        got = sk_call("serve_for", args, timeout=1000)
    result = preview_result(got)
    if result.get("state") == "up":
        probe = ""
        for url in result.get("urls") or []:
            if IP_URL.match(url):
                try:
                    probe = str(requests.get(url, timeout=15).status_code)
                except Exception as e:                           # noqa: BLE001
                    probe = "не відповіло (%s)" % type(e).__name__
                break
        result["probe"] = probe
    result["built_at"] = datetime.utcnow().isoformat()
    _preview_set(cid, result["state"], result,
                 drop=("urls", "expires", "errors", "reason", "code", "probe", "forced"))
    log("прев'ю:", "%s: %s %s" % (str(cid)[:8], result["state"],
                                 " ".join(result.get("urls") or result.get("errors") or [str(result.get("reason") or "")])[:160]))
    card_refresh(cid)
    fresh = card_load(cid).get("preview") or {}
    card_note(cid, preview_line(fresh))


def card_drop_preview(cid):
    """Take the preview down: the card is answered, or the branch merged or gone."""
    pv = card_load(cid).get("preview") or {}
    if not pv.get("stack"):
        return
    got = sk_call("remove_app", {"name": pv["stack"]}, timeout=400)
    if got is None and int(pv.get("remove_tries") or 0) < 5:
        _preview_set(cid, "up", {"remove_tries": int(pv.get("remove_tries") or 0) + 1})
        return
    said = " ".join(strip_ansi(str((got or {}).get("output") or "")).split())
    log("прев'ю:", "%s: прибрав %s - %s" % (str(cid)[:8], pv["stack"], said[:120]))
    _preview_set(cid, "removed", {"removed_at": datetime.utcnow().isoformat()})
    card_refresh(cid)


def card_preview_expired(cid):
    """The app host has swept it. An open card says so and offers it again; a closed one just says so."""
    store = card_load(cid)
    card = store.get("card") or {}
    still_open = card.get("state") == "open"
    _preview_set(cid, "expired" if still_open else "gone")
    card_refresh(cid)
    if still_open:
        card_note(cid, "Прев'ю гілки вичерпалось (%d хв). Підняти ще раз?" % CARD_PREVIEW_MINUTES,
                  {"inline_keyboard": [[{"text": "підняти прев'ю",
                                         "callback_data": "pvup:" + str(cid)[:8]}]]})


def card_merge_note(cid):
    """Whether the branch lands cleanly on its merge target - `git merge-tree`, which changes nothing."""
    row = recall_goal(cid) or {}
    branch = row.get("branch")
    lines = []
    for project in (row_projects(row) if branch else []):
        root = "%s/%s" % (CANVAS_PROJECT_ROOT, project)
        command = base_branch_cmd(root) + (
            'echo "BASE:$BASE"; '
            'echo "BEHIND:$(git -C %s rev-list --count %s..$BASE 2>/dev/null)"; '
            'OUT=$(git -C %s merge-tree --write-tree --name-only --no-messages "$BASE" %s 2>&1); '
            'echo "RC:$?"; echo "$OUT" | sed -n 2,7p | sed s/^/F:/' % (root, branch, root, branch))
        try:
            out = oh_post("/bash/execute_bash_command", {"command": command, "timeout": 120}) or {}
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
        elif marks.get("RC") == "1":
            lines.append("• %s: злиття в `%s` дасть конфлікт - %s" % (project, base, ", ".join(files[:6]) or "?"))
        else:
            lines.append("• %s: не перевірив (%s)" % (project, " ".join(files[:2])[:120] or "git мовчить"))
    if lines:
        card_note(cid, NL.join(["Перевірка злиття (git merge-tree, нічого не змінює):"] + lines))

    def change(st):
        st.setdefault("checks", {})["merge"] = "done"
    card_update(cid, change)


def _card_work(cid, todo):
    try:
        if todo == "merge":
            card_merge_note(cid)
        elif todo == "build":
            card_build_preview(cid)
        elif todo == "remove":
            card_drop_preview(cid)
        elif todo == "expired":
            card_preview_expired(cid)
    except Exception as e:                                       # noqa: BLE001
        log("картка:", "%s: %s не вдалось - %s" % (str(cid)[:8], todo, str(e)[:120]))
        try:
            if todo == "merge":
                card_update(cid, lambda st: st.setdefault("checks", {}).update({"merge": "failed"}))
            elif todo == "build":
                _preview_set(cid, "lost", {"reason": str(e)[:160]})
                card_refresh(cid)
        except Exception:                                        # noqa: BLE001
            pass
    finally:
        _CARD_BUSY.pop(cid, None)


def drive_cards():
    """From the events loop: the work cards wait for - merge check, preview build, removal, expiry."""
    now = time.time()
    if now - _CARD_TICK[0] < CARD_TICK_SECONDS:
        return
    _CARD_TICK[0] = now
    try:
        names = sorted(os.listdir(CARD_DIR))
    except Exception:                                            # noqa: BLE001
        return
    for name in names:
        if name.startswith(".") or not name.endswith(".json"):
            continue
        cid = name[: -len(".json")]
        if cid in _CARD_BUSY:
            continue
        store = card_load(cid)
        card = store.get("card") or {}
        pv = store.get("preview") or {}
        state = pv.get("state")
        todo = ""
        if (store.get("checks") or {}).get("merge") == "wanted" and card.get("msg"):
            todo = "merge"
        elif state == "building" and now - float(pv.get("started") or 0) > 1800:
            # A build this process did not start (the bridge restarted under it): ask again.
            _preview_set(cid, "wanted")
            continue
        elif state == "wanted":
            if card.get("state") != "open" and not pv.get("forced"):
                _preview_set(cid, "dropped")
                continue
            # One build at a time: each is a heavy compose build on the host that serves the live sites.
            if "build" in _CARD_BUSY.values():
                continue
            todo = "build"
        elif state == "up":
            row = recall_goal(cid) or {}
            finished = bool(row.get("merged")) or not row.get("branch")
            if finished or (card.get("state") != "open" and not pv.get("keep")):
                todo = "remove"
            elif preview_expired(pv):
                todo = "expired"
        if not todo:
            continue
        _CARD_BUSY[cid] = todo
        threading.Thread(target=_card_work, args=(cid, todo), daemon=True).start()


def component_summary(said):
    """The summary a package's own runner printed (vitest, jest, mocha, node --test). "" = none."""
    tests, mocha, node = [], [], []
    for raw in strip_ansi(said).splitlines():
        flat = " ".join(raw.split())
        found = re.match(r"^Tests:? (.*\b\d+ (passed|failed|skipped|todo|total)\b.*)$", flat)
        if found:
            tests.append(found.group(1))
            continue
        found = re.match(r"^(\d+) (passing|failing|pending)\b", flat)
        if found:
            mocha.append("%s %s" % found.groups())
            continue
        found = re.match(r"^# (pass|fail) (\d+)$", flat)
        if found:
            node.append("%s %s" % (found.group(2), found.group(1)))
    if tests:
        return "Tests: %s" % " ; ".join(tests[:4])
    if mocha:
        return "Tests: %s" % ", ".join(mocha)
    if node:
        return "Tests: %s" % ", ".join(node)
    return ""


def component_gate_run(project, key):
    """A component's or library's own suite, in the room's tree: sk-run `npm <leaf> test --in=<key>`.

    ServerKit refuses a component for `tests` - it has no compose stack to run against - and the name
    the gate used to pass (`components/pie-js`) is not a name sk-run accepts at all. The package's own
    `npm test` through `tool_run` (run_npm_script) is what a room runs itself: a container chosen by the
    package's toolchain, the room's tree mounted over the canonical one. The exit code decides once the
    runner has printed its summary; without one nothing was measured. Returns (green|None, line, excerpt).
    """
    if not key:
        return None, "у кімнати немає власного дерева - канонічна тека міряла б не її гілку", ""
    got = sk_call("run_npm_script", {"app": project_leaf(project), "script": "test", "worktree": key,
                                     "timeout": 1500}, timeout=1600)
    if not isinstance(got, dict):
        return None, "serverkit не віддав результату", ""
    said = strip_ansi(str(got.get("output") or ""))
    code = got.get("exit_code")
    refusal = [line.strip() for line in said.splitlines() if line.strip().startswith("DENIED:")]
    if refusal:
        return None, "sk-run відмовив: %s" % refusal[0][len("DENIED:"):].strip()[:160], ""
    if got.get("error"):
        return None, "прогін не запустився: %s" % str(got.get("error"))[:160], ""
    summary = component_summary(said)
    if code is None:
        return None, "прогін не повернув коду виходу%s" % ((" (%s)" % summary) if summary else ""), ""
    if not summary:
        tail = [line.strip() for line in said.splitlines() if line.strip() and not line.strip().startswith(">")]
        return None, ("npm test вийшов з кодом %s і не надрукував підсумку тестів - набір не запустився (%s)"
                      % (code, " / ".join(tail[-3:])[:160] or "виводу немає")), ""
    green = int(code) == 0
    excerpt = ""
    if not green:
        picked = []
        for raw in said.splitlines():
            flat = raw.strip()
            if flat.startswith(("FAIL", "×", "✕", "⨯")) and flat[:200] not in picked:
                picked.append(flat[:200])
        excerpt = NL.join(picked[:12]) or said[-800:]
    return green, summary, excerpt


def resend_card(cid):
    """Send the room's card again from its record: today's merge target, gate, run and preview."""
    row = recall_goal(cid) or {}
    branch, projects = row.get("branch"), row_projects(row)
    if not branch or not projects or row.get("merged"):
        return "нічого - гілки немає або її злито"
    title = row.get("title") or row.get("objective") or "задача"
    if row.get("review_ok"):
        ask_merge(cid, projects, branch, title)
        return "merge"
    verdict = row.get("review_verdict")
    if verdict in (VERDICT_CHANGES, VERDICT_DIAGNOSIS):
        note = strip_machine_blocks(str(row.get("review_note") or "")).strip()
        if not note:
            note = findings_text(row.get("review_findings") or []) or (
                "Текст вердикту в записі не збережено (кіл рев'ю: %s)." % (row.get("review_rounds") or "?"))
        say_verdict(cid, branch, verdict, "Картку надіслано наново - з ціллю злиття, воротами й прев'ю.\n\n" + note)
        return "verdict"
    return "нічого - рев'ю ще не сказало свого"


'''

BRIDGE = [
    # 1. the section, before say_verdict
    ('''

def say_verdict(cid, branch, verdict, text):
''', '''

''' + SECTION + '''def say_verdict(cid, branch, verdict, text):
'''),
    # 2. the verdict card: footer and send_card
    ('''    body = NL.join([
        "**%s** — гілка `%s`" % (head, branch or "без гілки"),
        "",
        (text or "").strip()[:3200],
    ])
''', '''    body = NL.join([
        "**%s** — гілка `%s`" % (head, branch or "без гілки"),
        "",
        (text or "").strip()[:3000],
    ])
    # a-room-ends-with-a-card-the-owner-can-open: where it would go, what the run said, the gate.
    footer = card_footer(cid)
    if footer:
        body += NL + NL + footer
'''),
    ('''    keyboard = {"inline_keyboard": rows}
    return say_conv(cid, body, keyboard)
''', '''    keyboard = {"inline_keyboard": rows}
    return send_card(cid, "verdict", body, keyboard)
'''),
    # 3. the merge card: the gate's own answer, and send_card
    ('''    parts.append("Злити в %s і видалити гілку?" % into)
    text = NL.join(parts)
''', '''    # a-room-ends-with-a-card-the-owner-can-open: the gate's answer on the card, not only behind the button.
    try:
        allowed, why = merge_allowed(cid)
        parts.append("Ворота злиття: %s - %s" % ("відкриті" if allowed else "зачинені", why))
    except Exception as e:                                       # noqa: BLE001
        log("картка:", "ворота не порахував: %s" % str(e)[:80])
    parts.append("Злити в %s і видалити гілку?" % into)
    text = NL.join(parts)
'''),
    ('''    return say_conv(cid, text, {"inline_keyboard": keyboard})
''', '''    return send_card(cid, "merge", text, {"inline_keyboard": keyboard}, projects)
'''),
    # 4. branch_summary: green is not also "no run", red shows with history, "not measured" says why
    ('''        if row.get("test_green") is True:
            lines.append("• прогін зелений: %s" % (line or "без подробиць"))
        history = [h for h in (row.get("test_history") or []) if h.get("line")]
        if len(history) > 1:
            marks = ["%s %s" % ("✓" if h.get("green") else "✗", h["line"][:60])
                     for h in history[-3:]]
            lines.append("• прогони до цього: %s" % " | ".join(marks[:-1]))
        elif row.get("test_green") is False:
            lines.append("• прогін ЧЕРВОНИЙ: %s" % (line or "без подробиць"))
        else:
            lines.append("• прогону не зафіксовано - злиття буде відмовлено")
''', '''        # a-room-ends-with-a-card-the-owner-can-open: a green run used to be followed by "no run
        # recorded", and a red one vanished as soon as there was history.
        if row.get("test_green") is True:
            lines.append("• прогін зелений: %s" % (line or "без подробиць"))
        elif row.get("test_green") is False:
            lines.append("• прогін ЧЕРВОНИЙ: %s" % (line or "без подробиць"))
        elif row.get("test_unmeasured"):
            lines.append("• прогін не виміряно: %s - злиття буде відмовлено"
                         % str(row.get("test_unmeasured"))[:200])
        else:
            lines.append("• прогону не зафіксовано - злиття буде відмовлено")
        history = [h for h in (row.get("test_history") or []) if h.get("line")]
        if len(history) > 1:
            marks = ["%s %s" % ("✓" if h.get("green") else "✗", h["line"][:60])
                     for h in history[-3:]]
            lines.append("• прогони до цього: %s" % " | ".join(marks[:-1]))
'''),
    # 5. gate_run: a component measures its own suite
    ('''    lines, verdicts, excerpts = [], [], []
    for app in apps:
        log("прогін:", "міряю сам: %s у дереві %s" % (app, key))
        args = {"app": app}
''', '''    lines, verdicts, excerpts = [], [], []
    # a-room-ends-with-a-card-the-owner-can-open: a package's "not measured" is kept per head for an
    # hour, so a tree whose runner cannot start is not re-run on every goal-watch pass.
    if (head_now and all(is_library_project(a) for a in apps)
            and row.get("test_unmeasured_head") == head_now
            and time.time() - float(row.get("test_unmeasured_ts") or 0) < 3600):
        return None, str(row.get("test_unmeasured") or "")
    for app in apps:
        log("прогін:", "міряю сам: %s у дереві %s" % (app, key))
        if is_library_project(app):
            ok, said_line, excerpt = component_gate_run(app, key if row.get("worktree") else "")
            verdicts.append(ok)
            lines.append("%s: %s" % (app, said_line))
            if ok is False:
                excerpts.append("%s%s%s" % (app, NL, excerpt))
            log("прогін:", "%s/%s: %s" % (key, app, said_line[:120]))
            continue
        args = {"app": app}
'''),
    ('''    summary = " | ".join(lines)[:300]
    if any(v is None for v in verdicts):
        return None, summary
''', '''    summary = " | ".join(lines)[:300]
    if any(v is None for v in verdicts):
        # a-room-ends-with-a-card-the-owner-can-open: why it was not measured, for the card to say.
        row = recall_goal(cid) or {}
        if row.get("test_unmeasured") != summary or row.get("test_unmeasured_head") != head_now:
            row["test_unmeasured"] = summary
            row["test_unmeasured_head"] = head_now or ""
            row["test_unmeasured_ts"] = time.time()
            save_goal(cid, row)
        return None, summary
'''),
    ('''    row["test_by"] = "місток"
    row["test_apps"] = ",".join(apps)
''', '''    row["test_by"] = "місток"
    row["test_apps"] = ",".join(apps)
    for stale in ("test_unmeasured", "test_unmeasured_head", "test_unmeasured_ts"):
        row.pop(stale, None)
'''),
    # 6. the reviewer is told the room's merge target, not master
    ('''    "You are reading somebody else's work before it is merged into master. You did not write it, you are",
''', '''    "You are reading somebody else's work before it is merged into %(base)s. You did not write it, you are",
'''),
    ('''    "If it says anything else (`master`, say) or git does not answer, you are not standing in the task's",
''', '''    "If it says anything else (`%(base)s`, say) or git does not answer, you are not standing in the task's",
'''),
    ('''    "`<project>/...`). The canonical directory `/workspace/<project>` stands on master: a `cat` from there",
''', '''    "`<project>/...`). The canonical directory `/workspace/<project>` stands on %(base)s: a `cat` from there",
'''),
    ('''    "are shared: `git diff master..%(branch)s`, `git log master..%(branch)s`. What the task asked for:",
''', '''    "are shared: `git diff %(base)s..%(branch)s`, `git log %(base)s..%(branch)s`. What the task asked for:",
'''),
    ('''    "   already existed in master, then this branch did not make the item. The evidence can be true and the",
    "   attribution false: check with `git diff master..branch` whether the diff creates what the item",
''', '''    "   already existed in %(base)s, then this branch did not make the item. The evidence can be true and the",
    "   attribution false: check with `git diff %(base)s..%(branch)s` whether the diff creates what the item",
'''),
    ('''    brief = REVIEWER_BRIEF % {
        "branch": branch,
''', '''    # a-room-ends-with-a-card-the-owner-can-open: the branch this room merges into, by the same rule as
    # the merge card (c15d74f) - pie-js has no master at all, so `git diff master..` was "unknown revision".
    bases = [(p, base_branch_name(p)) for p in (projects or [])]
    base = next((n for _p, n in bases if n), "") or "master"
    brief = REVIEWER_BRIEF % {
        "base": base,
        "branch": branch,
'''),
    ('''    } + extra_scope + extra_duty
''', '''    } + extra_scope + extra_duty
    if len(set(n for _p, n in bases if n)) > 1:
        brief += (NL + NL + "The projects merge into different branches: %s - in each project's git "
                  "commands use its own." % ", ".join("%s -> %s" % (p, n or "?") for p, n in bases))
'''),
    # 7. the messages
    ('''                say2(chat_id, thread, "Злито в master: %s. Гілку видалено, проект відпущено."
                     % ", ".join(merged))
''', '''                say2(chat_id, thread, "Злито в %s: %s. Гілку видалено, проект відпущено."
                     % (merge_target(projects), ", ".join(merged)))
'''),
    ('''            say2(chat_id, thread, "Злито в master: %s. Гілку видалено, проект відпущено." % ", ".join(merged))
''', '''            say2(chat_id, thread, "Злито в %s: %s. Гілку видалено, проект відпущено."
                 % (merge_target(projects), ", ".join(merged)))
'''),
    ('''            say2(chat_id, thread, "Злито в master розв'язанням конфлікту: %s. Гілку видалено, проект відпущено."
                 % ", ".join("%s %s" % (p, h) for p, s, h in results if s == "злито"))
''', '''            say2(chat_id, thread, "Злито в %s розв'язанням конфлікту: %s. Гілку видалено, проект відпущено."
                 % (merge_target(projects), ", ".join("%s %s" % (p, h) for p, s, h in results if s == "злито")))
'''),
    ('''             "Гілку `%s` лишила як є — робота в ній збережена. Дерево на master (%s), проект відпущено (%s), тож наступні задачі можуть починати." % (branch, ", ".join("%s -> %s" % p for p in done),
''', '''             "Гілку `%s` лишила як є — робота в ній збережена. Дерево на %s (%s), проект відпущено (%s), тож наступні задачі можуть починати." % (branch, merge_target(projects), ", ".join("%s -> %s" % p for p in done),
'''),
    ('''    if branch_head_then and branch_head_now and branch_head_then != branch_head_now:
        return False, ("гілка зрушила з %s на %s відколи розв'язувач це читав - натисни «злити в "
                       "master» ще раз, це перевірить конфлікт заново" % (branch_head_then, branch_head_now)), None
    if master_head_then and master_head_now and master_head_then != master_head_now:
        return False, ("master зрушив з %s на %s відколи розв'язувач це читав - натисни «злити в "
                       "master» ще раз, це перевірить конфлікт заново" % (master_head_then, master_head_now)), None
''', '''    # a-room-ends-with-a-card-the-owner-can-open: the button is labelled with the merge target.
    if branch_head_then and branch_head_now and branch_head_then != branch_head_now:
        into = base_branch_name(project) or "master"
        return False, ("гілка зрушила з %s на %s відколи розв'язувач це читав - натисни «злити в "
                       "%s» ще раз, це перевірить конфлікт заново" % (branch_head_then, branch_head_now, into)), None
    if master_head_then and master_head_now and master_head_then != master_head_now:
        into = base_branch_name(project) or "master"
        return False, ("%s зрушив з %s на %s відколи розв'язувач це читав - натисни «злити в "
                       "%s» ще раз, це перевірить конфлікт заново" % (into, master_head_then, master_head_now, into)), None
'''),
    # 8. the buttons: an answered card, and the preview brought back
    ('''    b = binding(chat_id, thread)
    if data.startswith("drop:"):
''', '''    b = binding(chat_id, thread)
    # a-room-ends-with-a-card-the-owner-can-open: a button on the recorded card answers it (its preview
    # goes, unless the same head is likely to come back on the next card).
    try:
        card_answered(data, msg.get("message_id"))
    except Exception as e:                                       # noqa: BLE001
        log("картка:", "відповідь не записав: %s" % str(e)[:100])
    if data.startswith("pvup:"):
        preview_again(data.split(":", 1)[1], toast, chat_id, msg.get("message_id"))
        return
    if data.startswith("drop:"):
'''),
    # 9. the events loop drives what cards wait for
    ('''        try:
            collect_conflict_resolutions()
        except Exception as e:                                    # noqa: BLE001
            log("конфлікт:", "пропозицію не зібрав: %s" % str(e)[:100])
''', '''        try:
            collect_conflict_resolutions()
        except Exception as e:                                    # noqa: BLE001
            log("конфлікт:", "пропозицію не зібрав: %s" % str(e)[:100])
        # a-room-ends-with-a-card-the-owner-can-open: merge check, preview build / removal / expiry.
        try:
            drive_cards()
        except Exception as e:                                    # noqa: BLE001
            log("картка:", str(e)[:120])
'''),
]
BRIDGE_ASSERT = [
    "def send_card(cid, kind, text, keyboard, projects=None):",
    "def drive_cards():",
    "def component_gate_run(project, key):",
    "def resend_card(cid):",
    'return send_card(cid, "verdict", body, keyboard)',
    'return send_card(cid, "merge", text, {"inline_keyboard": keyboard}, projects)',
    '"base": base,',
    "`git diff %(base)s..%(branch)s`",
    "drive_cards()",
    'if data.startswith("pvup:"):',
]
BRIDGE_ABSENT = [
    "git diff master..%(branch)s",
    "stands on master: a `cat`",
    '"Злито в master: %s.',
    "Дерево на master (%s)",
    "return say_conv(cid, body, keyboard)",
]

GOALWATCH = [
    ('''                print("   злито в master:", merged)
''', '''                # a-room-ends-with-a-card-the-owner-can-open: the merge target, not "master".
                print("   злито в %s:" % b.merge_target(row.get("projects")), merged)
'''),
    ('''                    b.say_conv(cid, "Задача закрила план: гілку %s злито в master (%s). Нічого не надіслано." % (branch, ", ".join("%s %s" % (p, h) for p, h in merged)))
''', '''                    b.say_conv(cid, "Задача закрила план: гілку %s злито в %s (%s). Нічого не надіслано." % (branch, b.merge_target(row.get("projects")), ", ".join("%s %s" % (p, h) for p, h in merged)))
'''),
]
GOALWATCH_ASSERT = ['b.merge_target(row.get("projects"))']
GOALWATCH_ABSENT = ["злито в master"]


def patch(path, pairs, must, absent):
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
            sys.exit("unknown argument %s (want --bridge / --goalwatch PATH)" % flag)
        chosen[flag] = pathlib.Path(next(it))
    if not argv:
        chosen = dict(DEFAULTS)
    if "--bridge" in chosen:
        patch(chosen["--bridge"], BRIDGE, BRIDGE_ASSERT, BRIDGE_ABSENT)
    if "--goalwatch" in chosen:
        patch(chosen["--goalwatch"], GOALWATCH, GOALWATCH_ASSERT, GOALWATCH_ABSENT)
    print("ok")


main(sys.argv[1:])
