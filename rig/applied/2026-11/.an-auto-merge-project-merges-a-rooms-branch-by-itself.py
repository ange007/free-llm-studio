#!/usr/bin/env python3
"""A project at the "auto-merge" level merges a qualifying room's branch by itself, after a delay.

docs/TASKS/proposed/rig-panel-2026-09-26-a-project-can-be-set-to-review-and-merge-its-rooms-by-itself.md
- the "auto-merge" level (the companion review-server patch owns the per-project storage; this reads
the same file the fix-loop patch already reads, `project_policy()`).

All six condition groups the task file names, every one of them: the gate's own green+measured run
AND the review's approval (`merge_allowed`, unchanged) tightened for automation (not overruled, no
finding above minor); `git merge-tree` against the merge target; the main (canonical) checkout being
clean right now - `git_finish_branch` already refuses on this at merge time and forgives CRLF-only
drift there (rig-apphost-2026-09-27) - here it is a named condition up front, not only a refusal after
the delay already ran out; the diff's size and touched paths against a cap and a deny-list (migrations,
CI/deploy files, `.freellm/`, `compose.demo.yaml`, lock files); the key-shape scan against the branch's
own diff, in front of the one `commit_progress` already runs on every individual commit; and a built
preview for a project that has one.

A room that passes every condition gets a card naming them, a delay (`AUTOMERGE_DELAY_MINUTES`, default
30) and a "stop" button; due, unmoved and under the daily cap, it merges through `card_act(cid, "merge",
...)` - the exact path a manual press already runs, so the outcome, the teardown and the notes are
identical (crlf_only_dirt from 6265a36 keeps applying, untouched). A merged card gets a "revert" action
(a `git revert`, never a history rewrite) on both the manual and the automatic path alike.

Run on devtools as root: python3 this.py [/opt/stacks/oh-telegram/bridge.py]
Written in place (truncate + rewrite) - a single-file bind mount, see this task's own instructions.
Restart with `docker restart oh-telegram`; check `docker logs --since 2m oh-telegram`.

Depends on the fix-loop patch (`rig/.the-review-to-fix-loop-runs-by-itself.py`) for `project_policy()` -
independent of install order (this script's own anchors do not touch its edits), but both must be
applied before the container is restarted for `auto_merge_pass()` to resolve `project_policy` at import.
"""
import ast
import hashlib
import os
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "/opt/stacks/oh-telegram/bridge.py"
BAK = PATH + ".bak-an-auto-merge-project-merges-a-rooms-branch-by-itself"
MARK = "an-auto-merge-project-merges-a-rooms-branch-by-itself"

# ---------------------------------------------------------------------------------------------- 1
ANCHOR_CARD_CONST = '''CARD_ACTIONS = ("merge", "park", "overrule", "fix", "task", "minors", "reviewer", "preview")
CARD_BUTTONS = {"mrg": "merge", "nomrg": "park", "rvskip": "overrule", "rvfix": "fix", "rvtask": "task",
                "rvmin": "minors", "revsub": "reviewer", "pvup": "preview"}
CARD_TOASTS = {"mrg": "Перевіряю ворота й зливаю", "nomrg": "Лишаю гілку", "rvskip": "Записала",
               "rvfix": "Віддаю задачі", "rvtask": "Роблю задачу", "rvmin": "Віддаю дрібниці",
               "revsub": "Запускаю рев'ювера", "pvup": "Піднімаю прев'ю"}
# Whether the answer keeps the card's preview for the next card (an overruled verdict, a merge press).
CARD_KEEP = {"merge": True, "overrule": True, "park": False, "fix": False, "task": False, "minors": False}'''

NEW_CARD_CONST = '''CARD_ACTIONS = ("merge", "park", "overrule", "fix", "task", "minors", "reviewer", "preview",
                "automerge_stop", "revert")
CARD_BUTTONS = {"mrg": "merge", "nomrg": "park", "rvskip": "overrule", "rvfix": "fix", "rvtask": "task",
                "rvmin": "minors", "revsub": "reviewer", "pvup": "preview",
                "amstop": "automerge_stop", "amrevert": "revert"}
CARD_TOASTS = {"mrg": "Перевіряю ворота й зливаю", "nomrg": "Лишаю гілку", "rvskip": "Записала",
               "rvfix": "Віддаю задачі", "rvtask": "Роблю задачу", "rvmin": "Віддаю дрібниці",
               "revsub": "Запускаю рев'ювера", "pvup": "Піднімаю прев'ю",
               "amstop": "Зупиняю автозлиття", "amrevert": "Відкочую злиття"}
# Whether the answer keeps the card's preview for the next card (an overruled verdict, a merge press).
CARD_KEEP = {"merge": True, "overrule": True, "park": False, "fix": False, "task": False, "minors": False,
             "automerge_stop": True}'''

# ---------------------------------------------------------------------------------------------- 2
ANCHOR_CARD_ACTIONS_FN = '''def card_actions(kind, facts):
    if kind == "merge":
        acts = ["merge", "park", "reviewer"]
        if facts.get("smells") or [f for f in facts.get("findings") or [] if sev_key(f) == "minor"]:
            acts.append("minors")
        return acts
    acts = ["fix", "overrule"]'''

NEW_CARD_ACTIONS_FN = '''def card_actions(kind, facts):
    if kind == "merge":
        acts = ["merge", "park", "reviewer"]
        if facts.get("smells") or [f for f in facts.get("findings") or [] if sev_key(f) == "minor"]:
            acts.append("minors")
        return acts
    if kind == "automerge":
        return ["automerge_stop"]
    acts = ["fix", "overrule"]'''

# ---------------------------------------------------------------------------------------------- 3
ANCHOR_BEFORE_CARD_ACT = '''def card_act(cid, action, source="panel", payload=None, message_id=None):
    """Do what the card's button says. The same function behind Telegram and the panel."""'''

NEW_HELPERS = '''# an-auto-merge-project-merges-a-rooms-branch-by-itself: the conditions rig-panel-2026-09-26 names,
# all of them, before a room's branch is ever merged without a click. Every helper below reads the
# tree, changes nothing - the same discipline `card_merge_note`'s own `git merge-tree` already keeps.
AUTOMERGE_DELAY_MINUTES = int(os.environ.get("AUTOMERGE_DELAY_MINUTES", "30"))
AUTOMERGE_DAILY_CAP = int(os.environ.get("AUTOMERGE_DAILY_CAP", "3"))
AUTOMERGE_DIFF_FILE_CAP = int(os.environ.get("AUTOMERGE_DIFF_FILE_CAP", "20"))
AUTOMERGE_DIFF_LINE_CAP = int(os.environ.get("AUTOMERGE_DIFF_LINE_CAP", "400"))
AUTOMERGE_DENY_RE = re.compile(
    r"(^|/)migrations?/|(^|/)\\.github/|(^|/)\\.gitlab-ci|(^|/)Dockerfile|(^|/)docker-compose|"
    r"(^|/)deploy/|(^|/)\\.freellm/|(^|/)compose\\.demo\\.yaml$|"
    r"(^|/)(package-lock\\.json|yarn\\.lock|pnpm-lock\\.yaml|composer\\.lock)$", re.I)


def merge_tree_clean(projects, branch):
    """(clean?, detail) per `git merge-tree --write-tree`, which changes nothing - None: could not tell."""
    for project in (projects or []):
        root = "%s/%s" % (CANVAS_PROJECT_ROOT, project)
        command = base_branch_cmd(root) + (
            'OUT=$(git -C %s merge-tree --write-tree --name-only --no-messages "$BASE" %s 2>&1); '
            'echo "RC:$?"' % (root, branch))
        try:
            out = oh_post("/bash/execute_bash_command", {"command": command, "timeout": 120}) or {}
        except Exception as e:                                    # noqa: BLE001
            return None, "%s: не перевірив (%s)" % (project, str(e)[:80])
        rc = ""
        for line in str(out.get("stdout") or "").splitlines():
            if line.startswith("RC:"):
                rc = line.split(":", 1)[1].strip()
        if rc != "0":
            return False, "%s: злиття в базу дасть конфлікт" % project
    return True, "чисто (git merge-tree)"


def main_tree_clean(projects):
    """(clean?, detail): the canonical checkout - where the merge itself runs - has nothing uncommitted
    right now. `git_finish_branch` already refuses on this at merge time (and forgives CRLF-only drift
    there, rig-apphost-2026-09-27) - this names the same fact as its own condition, up front."""
    dirty = []
    for project in (projects or []):
        root = "%s/%s" % (CANVAS_PROJECT_ROOT, project)
        try:
            out = oh_post("/bash/execute_bash_command",
                          {"command": "git -C %s status --porcelain" % root, "timeout": 60}) or {}
        except Exception as e:                                    # noqa: BLE001
            return None, "%s: стан не прочитався (%s)" % (project, str(e)[:80])
        lines = [ln for ln in str(out.get("stdout") or "").splitlines() if ln.strip()]
        if lines:
            dirty.append("%s (%d)" % (project, len(lines)))
    if dirty:
        return False, "незакомічене: %s" % ", ".join(dirty)
    return True, "чисте"


def automerge_diff_check(projects, branch):
    """(ok?, detail): the diff's size against its cap, and whether it touches a denied path."""
    files, lines, denied = 0, 0, []
    for project in (projects or []):
        root = "%s/%s" % (CANVAS_PROJECT_ROOT, project)
        try:
            out = oh_post("/bash/execute_bash_command",
                          {"command": base_branch_cmd(root) +
                                      "git -C %s diff --numstat \\"$BASE\\"..%s 2>/dev/null"
                                      % (root, branch), "timeout": 120}) or {}
        except Exception as e:                                    # noqa: BLE001
            return False, "%s: дифф не прочитався (%s)" % (project, str(e)[:80])
        for line in str(out.get("stdout") or "").splitlines():
            parts = line.split("\\t")
            if len(parts) < 3:
                continue
            files += 1
            added = int(parts[0]) if parts[0].isdigit() else 0
            removed = int(parts[1]) if parts[1].isdigit() else 0
            lines += added + removed
            path = "%s/%s" % (project, parts[2])
            if AUTOMERGE_DENY_RE.search(path):
                denied.append(path)
    if denied:
        return False, "торкнулась заборонених шляхів: %s" % ", ".join(denied[:4])
    if files > AUTOMERGE_DIFF_FILE_CAP or lines > AUTOMERGE_DIFF_LINE_CAP:
        return False, ("дифф завеликий для автозлиття: %d файл(ів), %d рядків (ліміт %d/%d)"
                       % (files, lines, AUTOMERGE_DIFF_FILE_CAP, AUTOMERGE_DIFF_LINE_CAP))
    return True, "%d файл(ів), %d рядків - у межах" % (files, lines)


def automerge_key_shape_check(projects, branch):
    """(ok?, detail): the key-shape scan against the branch's whole diff - a defence in depth beside
    the one `commit_progress` already runs on every individual commit before it lands at all."""
    for project in (projects or []):
        root = "%s/%s" % (CANVAS_PROJECT_ROOT, project)
        try:
            out = oh_post("/bash/execute_bash_command",
                          {"command": base_branch_cmd(root) +
                                      "git -C %s diff -U0 \\"$BASE\\"..%s 2>/dev/null" % (root, branch),
                           "timeout": 120}) or {}
        except Exception as e:                                    # noqa: BLE001
            return None, "%s: не прочитав дифф (%s)" % (project, str(e)[:80])
        text = str(out.get("stdout") or "")
        for shape in SECRET_SHAPES:
            if re.search(shape, text):
                return False, "%s: у дифі щось у формі ключа" % project
    return True, "чисто"


def automerge_daily_path():
    return os.path.join(SNAP_DIR, "automerge-daily.json")


def automerge_daily_count(project, bump=False):
    """How many automatic merges `project` already had today (Europe/Kyiv) - and, with `bump`, one more."""
    path = automerge_daily_path()
    try:
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo("Europe/Kyiv")).strftime("%Y-%m-%d")
    except Exception:                                              # noqa: BLE001
        today = datetime.utcnow().strftime("%Y-%m-%d")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:                                              # noqa: BLE001
        data = {}
    entry = data.get(project) or {}
    if entry.get("date") != today:
        entry = {"date": today, "count": 0}
    if bump:
        entry["count"] = int(entry.get("count") or 0) + 1
        data[project] = entry
        try:
            os.makedirs(SNAP_DIR, exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False)
            os.replace(path + ".tmp", path)
        except OSError as e:                                       # noqa: BLE001
            log("автозлиття:", "лічильник не зберігся: %s" % str(e)[:100])
    return int(entry.get("count") or 0)


def automerge_capped(projects):
    return any(automerge_daily_count(p) >= AUTOMERGE_DAILY_CAP for p in (projects or []))


def automerge_bump(projects):
    for p in (projects or []):
        automerge_daily_count(p, bump=True)


def automerge_conditions(cid):
    """Every condition an automatic merge needs, all of them - (ok, [(name, passed, detail), ...]).

    `merge_allowed` already is the manual gate (green+measured run, review approved-or-overruled,
    scope-aware) - reused as a floor, never loosened. On top of it: not overruled, and no finding above
    minor, which `merge_allowed` alone does not check (an overruled verdict still reads `review_ok`).
    """
    row = recall_goal(cid) or {}
    projects = row_projects(row)
    branch = row.get("branch")
    checks = []
    allowed, why = merge_allowed(cid)
    checks.append(("прогін і рев'ю (ворота)", bool(allowed), why))
    findings = row.get("review_findings") or []
    has_major_plus = any(sev_key(f) in ("blocker", "major") for f in findings)
    strict_ok = (row.get("review_verdict") == VERDICT_OK and not row.get("review_overruled")
                 and not has_major_plus)
    checks.append(("вердикт для автозлиття", strict_ok,
                   "перекрито людиною" if row.get("review_overruled") else
                   ("знахідки вище дрібних" if has_major_plus else
                    ("ok, без знахідок вище дрібних" if strict_ok
                     else (row.get("review_verdict") or "немає")))))
    if not branch or not projects:
        checks.append(("гілка", False, "немає гілки чи проекту"))
        return False, checks
    tree_ok, tree_why = merge_tree_clean(projects, branch)
    checks.append(("git merge-tree", bool(tree_ok), tree_why))
    main_ok, main_why = main_tree_clean(projects)
    checks.append(("основне дерево", bool(main_ok), main_why))
    diff_ok, diff_why = automerge_diff_check(projects, branch)
    checks.append(("розмір і шляхи дифу", bool(diff_ok), diff_why))
    keys_ok, keys_why = automerge_key_shape_check(projects, branch)
    checks.append(("сканування ключів", bool(keys_ok), keys_why))
    for project in projects:
        demo = project_demo(project, row)
        if demo:
            pv = card_load(cid).get("preview") or {}
            built = pv.get("state") == "up"
            checks.append(("прев'ю %s" % project, built, pv.get("state") or "не збиралось"))
    ok = all(bool(passed) for _n, passed, _d in checks)
    return ok, checks


def auto_merge_pass():
    """Once per events-loop tick: schedule, execute or cancel an automatic merge, per room.

    Three states, kept in the goal record: not scheduled (evaluate fresh, schedule if every condition
    passes); scheduled and not due (the card already shows the countdown and its "stop" button -
    nothing to do); scheduled and due (evaluate once more against the same head - a room's branch or
    the gate can move during the delay - then merge through `card_act`'s own "merge", the exact path a
    manual press runs, or fall back to the normal card if a condition regressed).
    """
    try:
        names = os.listdir(SNAP_DIR)
    except OSError:
        return 0
    acted = 0
    now = time.time()
    for name in sorted(names):
        if not name.endswith(".goal.json"):
            continue
        cid = name[: -len(".goal.json")]
        row = recall_goal(cid) or {}
        if row.get("merged") or row.get("parked") or row.get("review_of"):
            continue
        projects = row_projects(row)
        if not projects or project_policy(projects) != "auto-merge":
            continue
        branch = row.get("branch")
        if not branch:
            continue
        title = row.get("title") or row.get("objective") or "задача"
        key = merge_ask_key(cid, projects, branch)
        if row.get("automerge_key") == key and row.get("automerge_at"):
            if row.get("automerge_stopped"):
                continue
            if now < float(row["automerge_at"]):
                continue
            if automerge_capped(projects):
                fresh = recall_goal(cid) or row
                fresh.pop("automerge_at", None)
                fresh.pop("automerge_key", None)
                save_goal(cid, fresh)
                ask_merge(cid, projects, branch, title)
                card_note(cid, "Автозлиття не відбулось: денний ліміт (%d на проект) вичерпано - "
                                "рішення тепер за тобою." % AUTOMERGE_DAILY_CAP)
                acted += 1
                continue
            ok, checks = automerge_conditions(cid)
            if not ok:
                fresh = recall_goal(cid) or row
                fresh.pop("automerge_at", None)
                fresh.pop("automerge_key", None)
                save_goal(cid, fresh)
                failed = next((n for n, p, _d in checks if not p), "невідома умова")
                ask_merge(cid, projects, branch, title)
                card_note(cid, "Автозлиття не відбулось: умова «%s» більше не проходить - рішення "
                                "тепер за тобою." % failed)
                acted += 1
                continue
            state, text = card_act(cid, "merge", source="auto")
            fresh = recall_goal(cid) or row
            fresh.pop("automerge_at", None)
            fresh.pop("automerge_key", None)
            if state == "merged":
                automerge_bump(projects)
                fresh["automerge_did"] = True
                save_goal(cid, fresh)
                card_note(cid, "Злито автоматично. Умови, які пройшли:" + NL +
                                NL.join("• %s: %s" % (n, d) for n, _p, d in checks))
            else:
                save_goal(cid, fresh)
                card_note(cid, "Автозлиття не відбулось під час самого злиття: %s" % text)
            acted += 1
            continue
        ok, checks = automerge_conditions(cid)
        if not ok:
            if row.get("automerge_key"):                          # the head moved from what we scheduled
                row.pop("automerge_at", None)
                row.pop("automerge_key", None)
                save_goal(cid, row)
            continue
        at = now + AUTOMERGE_DELAY_MINUTES * 60
        row["automerge_key"] = key
        row["automerge_at"] = at
        row["automerge_stopped"] = False
        save_goal(cid, row)
        when = time.strftime("%H:%M", time.gmtime(at))
        text = NL.join(["Умови автозлиття пройшли:", ""] +
                       ["• %s: %s" % (n, d) for n, _p, d in checks] +
                       ["", "Зливаю автоматично о %s UTC (за %d хв). «Зупинити» поверне звичайну картку."
                        % (when, AUTOMERGE_DELAY_MINUTES)])
        keyboard = {"inline_keyboard": [[{"text": "зупинити", "callback_data": "amstop:" + cid[:8]}]]}
        send_card(cid, "automerge", text, keyboard, projects)
        acted += 1
    return acted


''' + ANCHOR_BEFORE_CARD_ACT

# ---------------------------------------------------------------------------------------------- 4
ANCHOR_ACT_TAIL = '''            text = "Піднімаю прев'ю - посилання прийде під карткою."
    else:
        state, text = "refused", "Невідома дія картки: %s." % action
    log("картка:", "%s: %s (%s) -> %s: %s" % (str(cid)[:8], action, source, state, " ".join(text.split())[:140]))
    card_record_outcome(cid, action, state, text, source, payload)
    if not card_note(cid, text):
        say_conv(cid, text)
    return state, text'''

NEW_ACT_TAIL = '''            text = "Піднімаю прев'ю - посилання прийде під карткою."
    elif action == "automerge_stop":
        row["automerge_stopped"] = True
        row.pop("automerge_at", None)
        row.pop("automerge_key", None)
        save_goal(cid, row)
        text = "Зупинив автозлиття."
        if branch:
            try:
                ask_merge(cid, projects, branch, title)
            except Exception as e:                                # noqa: BLE001
                log("автозлиття:", "звичайну картку не надіслав: %s" % str(e)[:100])
    elif action == "revert":
        if not row.get("merged"):
            state, text = "refused", "Ця задача ще не злита - відкочувати нічого."
        else:
            commits = dict(row.get("merged_commits") or {})
            if not commits and row.get("merged_commit"):
                commits = {(projects or ["?"])[0]: row.get("merged_commit")}
            results = []
            for project, sha in commits.items():
                if not sha:
                    results.append((project, False, "немає запису про коміт"))
                    continue
                root = "%s/%s" % (CANVAS_PROJECT_ROOT, project)
                # Exit code, not word-sniffing: piping the revert's own output through `tail` would
                # have handed `$?` tail's exit status instead (always 0), the same way a bad revision
                # ("fatal: bad revision") says neither "CONFLICT" nor "error" and would have read as
                # success under the wording check this replaces.
                script = (base_branch_cmd(root) +
                         'git -C %s checkout "$BASE" >/dev/null 2>&1; '
                         'git -C %s -c user.name=agent -c user.email=agent@local revert --no-edit %s; '
                         'echo REVERTRC:$?' % (root, root, sha))
                out = oh_post("/bash/execute_bash_command", {"command": script, "timeout": 180}) or {}
                said = str(out.get("stdout") or "") + str(out.get("stderr") or "")
                rc = re.search(r"REVERTRC:(\\d+)", said)
                ok_one = bool(rc and rc.group(1) == "0")
                results.append((project, ok_one, said[:400]))
            failed = [p for p, ok_one, _d in results if not ok_one]
            if failed or not results:
                state = "refused"
                text = ("Відкат не вдався для %s - подивись руками, конфлікт міг лишитись у дереві."
                        % (", ".join(failed) or "усіх проектів"))
            else:
                row["reverted"] = True
                save_goal(cid, row)
                text = ("Відкатив злиття в %s: додав revert-коміт(и), історію не переписав."
                        % merge_target(projects))
    else:
        state, text = "refused", "Невідома дія картки: %s." % action
    log("картка:", "%s: %s (%s) -> %s: %s" % (str(cid)[:8], action, source, state, " ".join(text.split())[:140]))
    card_record_outcome(cid, action, state, text, source, payload)
    note_kb = None
    if action == "merge" and state == "merged":
        note_kb = {"inline_keyboard": [[{"text": "скасувати злиття", "callback_data": "amrevert:" + cid[:8]}]]}
    if not card_note(cid, text, note_kb):
        say_conv(cid, text, note_kb)
    return state, text'''

# ---------------------------------------------------------------------------------------------- 5
ANCHOR_MERGED_COMMIT = '''        try:
            done_row = recall_goal(cid) or {}
            done_row["merged"] = True
            done_row["merged_head"] = head_now or branch_head(cid, project)
            done_row["merged_commit"] = lines[-1] if lines else ""
            save_goal(cid, done_row)
        except Exception as e:                                    # noqa: BLE001
            log("merge:", "запис про злиття не зберігся: %s" % str(e)[:80])'''

NEW_MERGED_COMMIT = '''        try:
            done_row = recall_goal(cid) or {}
            done_row["merged"] = True
            done_row["merged_head"] = head_now or branch_head(cid, project)
            done_row["merged_commit"] = lines[-1] if lines else ""
            done_row.setdefault("merged_commits", {})[project] = (lines[-1] if lines else "")
            save_goal(cid, done_row)
        except Exception as e:                                    # noqa: BLE001
            log("merge:", "запис про злиття не зберігся: %s" % str(e)[:80])'''

# ---------------------------------------------------------------------------------------------- 6
ANCHOR_CARD_MERGED = '''    try:
        card_resolved(cid, "merged")
    except Exception:                                            # noqa: BLE001
        pass'''

NEW_CARD_MERGED = '''    try:
        card_resolved(cid, "merged")
        # an-auto-merge-project-merges-a-rooms-branch-by-itself: the panel's own button bar (`c.actions`)
        # is not recomputed once a card is only resolved, not re-sent - without this a merged card kept
        # showing "fix"/"overrule" from before the merge, and "revert" (manual or automatic alike) had
        # no button anywhere but a Telegram note.
        card_update(cid, lambda st: st.update({"actions": ["revert"]}))
    except Exception:                                            # noqa: BLE001
        pass'''

# ---------------------------------------------------------------------------------------------- 7
ANCHOR_EVENTS_LOOP = '''        # a-room-ends-with-a-card-the-owner-can-open: merge check, preview build / removal / expiry.
        try:
            drive_cards()
        except Exception as e:                                    # noqa: BLE001
            log("картка:", str(e)[:120])'''

NEW_EVENTS_LOOP = '''        # a-room-ends-with-a-card-the-owner-can-open: merge check, preview build / removal / expiry.
        try:
            drive_cards()
        except Exception as e:                                    # noqa: BLE001
            log("картка:", str(e)[:120])
        # an-auto-merge-project-merges-a-rooms-branch-by-itself: schedule, run or cancel an automatic
        # merge for whichever rooms belong to a project at that level - off everywhere else.
        try:
            auto_merge_pass()
        except Exception as e:                                    # noqa: BLE001
            log("автозлиття:", str(e)[:120])'''

EDITS = [
    (ANCHOR_CARD_CONST, NEW_CARD_CONST),
    (ANCHOR_CARD_ACTIONS_FN, NEW_CARD_ACTIONS_FN),
    (ANCHOR_BEFORE_CARD_ACT, NEW_HELPERS),
    (ANCHOR_ACT_TAIL, NEW_ACT_TAIL),
    (ANCHOR_MERGED_COMMIT, NEW_MERGED_COMMIT),
    (ANCHOR_CARD_MERGED, NEW_CARD_MERGED),
    (ANCHOR_EVENTS_LOOP, NEW_EVENTS_LOOP),
]


def main():
    text = open(PATH, encoding="utf-8").read()
    if MARK in text:
        print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest()[:8])
        return
    for old, new in EDITS:
        count = text.count(old)
        if count != 1:
            sys.exit("anchor miss (%d matches): %r" % (count, old[:80]))
        text = text.replace(old, new, 1)
    ast.parse(text)
    if not os.path.exists(BAK):
        with open(PATH, encoding="utf-8") as src, open(BAK, "w", encoding="utf-8") as out:
            out.write(src.read())
    # Single-file bind mount: written in place (truncate + rewrite), never replaced by a new inode.
    with open(PATH, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    check = open(PATH, encoding="utf-8").read()
    if (check.count(MARK) < 3 or "def auto_merge_pass" not in check
            or "def automerge_conditions" not in check or "amrevert" not in check):
        sys.exit("post-install assertion failed")
    ast.parse(check)
    print("installed, md5 %s" % hashlib.md5(check.encode()).hexdigest()[:8])


if __name__ == "__main__":
    main()
