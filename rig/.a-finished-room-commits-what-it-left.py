#!/usr/bin/env python3
r"""A finished room's uncommitted work is committed by the bridge, and the ending then runs on it.

Measured 2026-09-23/24 on LXC 109 (oh-telegram, agent-canvas) and VM 105 (the room trees under
/opt/data/cloud/mega/Domains/.worktrees):

  * Of 20 room trees, 6 held uncommitted work with **0 commits** over their base; four of them are real
    task work: pie-js-15 twice (902c23b8: 376+/25- in pie-editor.ts + overlays.ts + a plan file;
    0c6429f5: overlays.ts + a new preview.ts), kontrl-e2e-61 (ae2ee82f: the task doc), vicus-prod-47
    (decbf9ea: 8 files, 75+/2-).  No commit, no review, no merge card for any of them.
  * The overseer's ending (`goal-watch.py`) asked `branch_is_empty()` - commits on the branch - and on
    True printed "гілка ще нічого не несе - кінцівки не роблю" and moved on.  The only commit in that
    path (`git_commit_task`) sat **after** that test.  The agent cannot commit (deny-git-writes), so the
    branch of a room that did real work never carries a commit, and the ending that would make one is
    never reached.  A chicken-and-egg, not a missing feature.
  * Panel-dispatched rooms (`tags.source = panel-dispatch`) write no goal record by design, and the
    overseer walks goal records only.  pie-js-15/17/18 had no record at all until something happened to
    call `recall_goal()` on them - they were invisible to the ending.  The records that did exist had
    been rebuilt from tags with three fields and **no `worktree`**, so `task_root()` resolved to the
    canonical checkout (pie-js stands on `future` there) and `git_commit_task` would have refused
    ("стоїть на future, а не на task/...") even if it had been reached.  `gate_run()` for the same
    reason passed no `worktree` key and would have measured the canonical tree.
  * `task_root()` also built `<tree>/<project>` - `.../<id>/components/pie-js`, a directory that does
    not exist - where rig-bridge-43's `tree_checkout()` rule is `<tree>/<leaf>`.
  * Panel rooms have no objective, so no plan names; `open_plan_items()` answers None and the overseer
    reads that as "plan closed".  pie-js-15/prod-47 therefore never had a plan that could close: the
    ending was reached on every pass and stopped by the empty-branch test.  (902c23b8 did write
    docs/TASKS/PLAN-pie-js-15.md, untracked, inside its own tree; `open_plan_items()` searches the
    canonical checkout, so it could not have been counted either way.)
  * The log line `наглядач: прохід за подією (<room> finished): decbf9ea гілка ще нічого не несе` named
    decbf9ea for every other room's event: `wake_watcher()` logged the last two lines of the **whole**
    pass, and decbf9ea was the last record the pass printed about.  A display bug, not a wrong
    evaluation - but it hid that the triggering room had no record at all.
  * Found on the way, and live at the time: 964ba9db (jqfsm-01) had **325** reviewer rounds, one new
    reviewer every ~5 minutes for a day.  `collect_reviewer_verdicts()` in the bridge takes a verdict
    first, bumps `review_rounds` and drops `review_cid`, but records no `review_head` - and
    `review_head == head` is the overseer's only brake on a second reader of an unchanged branch.  Any
    room the fix above brings to the ending would have entered the same loop.

What changes:

  bridge.py
    1. `task_root()`: a record without `worktree` takes the conversation's own `working_dir` when it is
       a room tree for this project; the tree path is `<tree>/<leaf>` (tree_checkout), not
       `<tree>/<project>`.
    2. `tags_recall()`: a panel room's `workdir` tag becomes the record's `worktree` (its parent).
    3. `LEFT_WORK_JUNK` + `tree_dirty()`: uncommitted paths in the room's **own** tree, junk
       (`*.timestamp-*.mjs` from vitest/vite, `*.orig`, `*.rej`, `.DS_Store`) not counted; None when
       the answer is unknown or the path is not a room tree - a canonical checkout is never counted.
    4. `git_commit_task()`: junk is unstaged after `git add -A`; the key-shape scan stays as it was.
    5. `collect_reviewer_verdicts()`: a non-ok verdict records the branch head it judged
       (`review_head`); a second no-verdict on one head sets `review_stop`.
    6. `wake_watcher()`: logs the pass's lines about the room that triggered it.

  goal-watch.py
    7. finished panel-dispatched rooms with a branch get a goal record (from tags, with `worktree` and
       `title`); existing records without `worktree` get it from the tags.
    8. the ending commits what a finished room left in its tree **before** the empty-branch test, then
       runs as before (own run, independent reviewer, merge card).  The same salvage commit runs when a
       room has used up its redrives or stopped fatally, so nothing is left stranded there either.
    9. a room whose conversation is confirmed gone (two 404s, 10 min apart) but whose branch now
       carries commits goes through the ending instead of "не чіпаю".
   10. the head compared against `review_head` is the branch ref (`branch_head`), not the HEAD of
       whatever directory task_root resolved to; at most `REVIEWS_PER_PASS` (default 1) new reviewers
       per pass.

Never pushes, never merges, never lets the agent commit: every commit goes through `git_commit_task`
(the bridge's own path, key scan included), which also refuses a tree that does not stand on the
room's branch.

Idempotent: every replacement asserts its exact current text; a file already patched is reported and
left alone; any missing anchor exits non-zero before anything is written.  The result is ast-parsed
before it replaces the file (temp + os.replace, original mode kept, `.bak-<slug>` written first).

Usage:  python3 rig/.a-finished-room-commits-what-it-left.py [bridge.py] [goal-watch.py]
Defaults are the repo mirrors devtools-stacks/oh-telegram/{bridge.py,goal-watch.py}.
"""
import ast
import os
import pathlib
import shutil
import sys
import tempfile

SLUG = "a-finished-room-commits-what-it-left"
MARK = "a-finished-room-commits-what-it-left"

HERE = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks" / "oh-telegram"
BRIDGE = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "bridge.py"
WATCH = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "goal-watch.py"

# ------------------------------------------------------------------------------------------ bridge
B = []

# 1. task_root: panel rooms without `worktree`, and the leaf rule.
B.append((
    '''    home = worktree_here(home) if home else home
    if not home:
        return "%s/%s" % (CANVAS_PROJECT_ROOT, project)
    # A record is an intention, and a conversation's working directory is a fact.''',
    '''    home = worktree_here(home) if home else home
    if not home:
        # a-finished-room-commits-what-it-left: a panel-dispatched room's record is rebuilt from its
        # tags and carried no `worktree`, so this answered "the canonical checkout" for a room that
        # works in its own tree - and every git write for it was refused there or, worse, aimed at the
        # shared tree. The conversation's own working_dir is the fact; it is used only when it is a
        # room tree and its last segment is this project's.
        seen = _WORKDIR_SEEN.get(str(cid)) if cid else ""
        if seen is None and cid:
            try:
                info = oh_get("/conversations/" + str(cid)) or {}
                seen = str(((info.get("workspace") or {}).get("working_dir")) or "")
            except Exception:                                    # noqa: BLE001
                seen = ""
            _WORKDIR_SEEN[str(cid)] = seen
        seen = worktree_here(seen or "").rstrip("/")
        if (seen.startswith(WORKTREE_ROOT.rstrip("/") + "/")
                and seen.rsplit("/", 1)[-1] == tree_leaf(project)):
            return seen
        return "%s/%s" % (CANVAS_PROJECT_ROOT, project)
    # A record is an intention, and a conversation's working directory is a fact.''',
))
B.append((
    '''    seen = worktree_here(seen)
    if seen and not seen.startswith(str(home).rstrip(chr(47))):
        return "%s/%s" % (CANVAS_PROJECT_ROOT, project)
    return "%s/%s" % (str(home).rstrip("/"), project)
''',
    '''    seen = worktree_here(seen)
    if seen and not seen.startswith(str(home).rstrip(chr(47))):
        return "%s/%s" % (CANVAS_PROJECT_ROOT, project)
    # rig-bridge-43's rule, which this function still broke: `<tree>/<leaf>`, never `<tree>/<project>`
    # (`.../<id>/components/pie-js` does not exist; `.../<id>/pie-js` does).
    return tree_checkout(home, project)
''',
))

# 2. tags_recall: a panel room's `workdir` tag is its tree.
B.append((
    '''    said = tags.get("projects")
    if said:
        row["projects"] = [p for p in str(said).split(",") if p]
    return row
''',
    '''    said = tags.get("projects")
    if said:
        row["projects"] = [p for p in str(said).split(",") if p]
    # a-finished-room-commits-what-it-left: a panel room names its directory as `workdir`
    # (`<tree>/<leaf>`); the record keeps the tree's root, as save_goal does for the bridge's own rooms.
    workdir = str(tags.get("workdir") or "").rstrip("/")
    if not row.get("worktree") and workdir.startswith(WORKTREE_ROOT.rstrip("/") + "/"):
        row["worktree"] = workdir.rsplit("/", 1)[0]
    if not row.get("title") and tags.get("task"):
        row["title"] = str(tags.get("task"))
    return row
''',
))

# 3 + 4. junk list, tree_dirty, and the unstage in git_commit_task.
B.append((
    '''def git_commit_task(projects, title, cid=None, extra=None):
    """A local commit per project. It sends nothing: origin is not mentioned here at all.
''',
    '''# a-finished-room-commits-what-it-left: what a room's tree holds that is nobody's work. vitest/vite
# write `<config>.timestamp-<ms>-<hash>.mjs` next to their config on every run and leave it behind when
# the run is killed - measured in room 0c6429f5's tree beside its real work. Never counted as work,
# never committed.
# `node_modules`: sk-worktree links the project's own into every tree (a symlink, which a
# `/node_modules/`-style ignore rule does not match), and nobody's work lives under it.
LEFT_WORK_JUNK = ("**/*.timestamp-*.mjs", "**/*.timestamp-*.js", "**/*.orig", "**/*.rej",
                  "**/.DS_Store", "**/node_modules", "**/node_modules/**")


def junk_pathspecs(exclude=False):
    """LEFT_WORK_JUNK as git pathspecs, quoted for the shell."""
    magic = ":(exclude,glob)" if exclude else ":(glob)"
    return " ".join("'%s%s'" % (magic, pattern) for pattern in LEFT_WORK_JUNK)


def tree_dirty(cid, projects):
    """Uncommitted paths in the room's OWN tree, per project, junk not counted. None means unknown.

    Only a room tree is ever asked: when `task_root` resolves to the canonical checkout the answer is
    None, because nothing in this rig may commit into the shared tree on a room's behalf.
    """
    counts = {}
    for project in (projects or []):
        root = task_root(cid, project)
        if not root or root == "%s/%s" % (CANVAS_PROJECT_ROOT, project):
            return None
        try:
            out = oh_post("/bash/execute_bash_command",
                          {"command": "git -C %s status --porcelain -- . %s | wc -l"
                                      % (root, junk_pathspecs(exclude=True)),
                           "timeout": 120}) or {}
        except Exception as e:                                    # noqa: BLE001
            log("дерево:", "%s: стан не прочитався: %s" % (str(cid)[:8], str(e)[:80]))
            return None
        said = str(out.get("stdout") or "").split()
        if not said or not said[-1].isdigit():
            return None
        counts[project] = int(said[-1])
    return counts


def git_commit_task(projects, title, cid=None, extra=None):
    """A local commit per project. It sends nothing: origin is not mentioned here at all.
''',
))
B.append((
    '''            oh_post("/bash/execute_bash_command",
                    {"command": "git -C %s add -A" % root, "timeout": 180})
            staged = oh_post("/bash/execute_bash_command",''',
    '''            oh_post("/bash/execute_bash_command",
                    {"command": "git -C %s add -A" % root, "timeout": 180})
            # a-finished-room-commits-what-it-left: a run's leftovers are not the room's work.
            oh_post("/bash/execute_bash_command",
                    {"command": "git -C %s reset -q -- %s" % (root, junk_pathspecs()),
                     "timeout": 90})
            staged = oh_post("/bash/execute_bash_command",''',
))

# 4b. drop_empty_branch: `worktree remove --force` over uncommitted work is a deletion of it.
B.append((
    '''    empty = branch_is_empty(cid, apps, branch)
    if empty is not True:
        return "не прибираю: %s" % ("не порахував коміти" if empty is None else "гілка щось тримає")
    done = []
    tree = "%s/%s" % (WORKTREE_ROOT, cid)
''',
    '''    empty = branch_is_empty(cid, apps, branch)
    if empty is not True:
        return "не прибираю: %s" % ("не порахував коміти" if empty is None else "гілка щось тримає")
    done = []
    tree = "%s/%s" % (WORKTREE_ROOT, cid)
    # a-finished-room-commits-what-it-left: an empty branch says nothing about the tree. The removal
    # below is `worktree remove --force`, which deletes uncommitted work without a word - 902c23b8's
    # 376 lines were exactly that shape (conversation gone, branch empty, tree dirty). Unknown refuses.
    for app in apps:
        here = tree_checkout(tree, app)
        try:
            out = oh_post("/bash/execute_bash_command",
                          {"command": "if [ -e %s/.git ]; then git -C %s status --porcelain -- . %s"
                                      " | wc -l; else echo 0; fi"
                                      % (here, here, junk_pathspecs(exclude=True)),
                           "timeout": 120}) or {}
            said = str(out.get("stdout") or "").split()
        except Exception:                                        # noqa: BLE001
            said = []
        if not said or not said[-1].isdigit() or int(said[-1]) > 0:
            return "не прибираю: у дереві %s незакомічена робота (%s)" % (
                here, said[-1] if said else "не прочитав")
''',
))

# 5. collect_reviewer_verdicts: remember which head was judged.
B.append((
    '''        prow["review_verdict"] = verdict
        # Free to ask for a fresh reviewer once this one has answered - both the mrg: fallback
        # and the revsub: button check this same field before starting another.
        prow.pop("review_cid", None)
        save_goal(parent, prow)
''',
    '''        prow["review_verdict"] = verdict
        # Free to ask for a fresh reviewer once this one has answered - both the mrg: fallback
        # and the revsub: button check this same field before starting another.
        prow.pop("review_cid", None)
        # a-finished-room-commits-what-it-left: the head this verdict judged. The overseer starts a
        # new reader only when `review_head` differs from the branch's head; this function takes the
        # verdict before the overseer sees it and never wrote the field, so an unchanged branch got a
        # new reviewer on every pass - 325 rounds on 964ba9db in a day. A no-verdict is allowed one
        # more reader on the same head, as the overseer's own rule says; the second one stops it.
        try:
            judged = branch_head(parent, (row_projects(prow) or [None])[0])
        except Exception:                                        # noqa: BLE001
            judged = None
        if judged and verdict in (VERDICT_CHANGES, VERDICT_DIAGNOSIS):
            prow["review_head"] = judged
        elif judged and verdict == VERDICT_NONE:
            void = int(prow.get("review_void") or 0) + 1
            prow["review_void"] = void
            if void >= 2:
                prow["review_head"] = judged
                prow["review_stop"] = judged
        save_goal(parent, prow)
''',
))

# 6. wake_watcher: say what the pass said about the room that woke it.
B.append((
    '''            tail = [l for l in (done.stdout or "").splitlines() if l.strip()][-2:]
            log("наглядач:", "прохід за подією (%s): %s" % (why, " | ".join(tail)[:160]))''',
    '''            lines = [l for l in (done.stdout or "").splitlines() if l.strip()]
            # a-finished-room-commits-what-it-left: the last two lines of the whole pass named whichever
            # record was printed last (decbf9ea for every pie-js room's event) - the room that woke the
            # pass is what this line is about, so its own lines are shown, and their absence says so.
            who = str(why or "").split()[0] if why else ""
            mine, keep = [], False
            for line in lines:
                if who and line.startswith(who):
                    keep = True
                    mine.append(line.strip())
                elif keep and line.startswith(" "):
                    mine.append(line.strip())
                else:
                    keep = False
            if not mine and who:
                mine = ["%s: у проході про неї нічого (немає запису цілі?)" % who]
            tail = mine[:3] + lines[-1:]
            log("наглядач:", "прохід за подією (%s): %s" % (why, " | ".join(tail)[:240]))''',
))

# ------------------------------------------------------------------------------------------ watcher
W = []

# 7. adopt finished panel rooms; commit helper; per-pass reviewer cap.
W.append((
    '''# Один прохід за раз. Сторожа запускають двоє: таймер і межа ходу - і вони вже бігли одночасно, тож''',
    '''# a-finished-room-commits-what-it-left -------------------------------------------------------------
# A panel-dispatched room writes no goal record, and this pass walks records only: pie-js-15/17/18 finished
# and nothing here ever looked at them. A finished one with a branch gets a record now (from its tags, with
# its tree), so its ending runs like any other room's.
REVIEWS_PER_PASS = int(os.environ.get("GOAL_WATCH_REVIEWS_PER_PASS", "1"))
_reviews_started = [0]


def adopt_panel_rooms():
    try:
        found = b.oh_get("/conversations/search", limit=100) or {}
    except Exception as e:                                         # noqa: BLE001
        print("кімнати панелі не прочитались: %s" % str(e)[:80])
        return
    for item in (found.get("items") or []):
        cid = str(item.get("id") or "")
        tags = item.get("tags") or {}
        if not cid or not isinstance(tags, dict):
            continue
        if tags.get("source") != "panel-dispatch" or not tags.get("branch"):
            continue
        path = os.path.join(b.SNAP_DIR, cid + ".goal.json")
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    row = json.load(fh)
            except Exception:                                      # noqa: BLE001
                continue
            if row.get("worktree") and row.get("title"):
                continue
            got = b.tags_recall(cid) or {}
            added = [k for k in ("worktree", "title") if got.get(k) and not row.get(k)]
            if added:
                for k in added:
                    row[k] = got[k]
                save_row(path, row)
                print("%s запис доповнено з теґів: %s" % (cid[:8], ", ".join(added)))
            continue
        if item.get("execution_status") != "finished":
            continue
        got = b.tags_recall(cid) or {}
        if not got.get("branch"):
            continue
        save_row(path, got)
        print("%s кімната панелі без запису - взяв під нагляд (%s)" % (cid[:8], got.get("branch")))


def commit_left_work(cid, row, why):
    """Commit what a finished room left uncommitted in its own tree. Returns the new heads.

    The agent cannot commit (deny-git-writes) and must not; the bridge does, through its one path
    (`git_commit_task`: key-shape scan, junk unstaged, refused unless the tree stands on the room's
    branch). Local only - nothing is pushed.
    """
    projects = b.row_projects(row)
    dirty = b.tree_dirty(cid, projects)
    if not dirty or not any(dirty.values()):
        return []
    title = " ".join(str(row.get("title") or row.get("objective") or "задача").split())[:110]
    made = b.git_commit_task(projects, title, cid=cid,
                             extra="Кімната скінчила (%s), а робота лишилась незакоміченою в її дереві: "
                                   "%s. Закомітив місток - агентові коміт заборонено. Нічого не надіслано."
                                   % (why, ", ".join("%s %d" % (p, n) for p, n in dirty.items() if n)))
    heads = [h for _p, h, _l in made if h]
    leaked = [(p, l) for p, h, l in made if l]
    if heads:
        print("   лишену роботу закомічено: %s" % ", ".join(heads))
        b.say_conv(cid, "Кімната скінчила, а її робота лежала незакоміченою в дереві (%s). Закомітив "
                        "у гілку `%s` локально: %s. Агент комітити не може - це робить місток; нічого "
                        "не надіслано. Далі - власний прогін, незалежне рев'ю, потім питання про злиття."
                        % (", ".join("%s: %d" % (p, n) for p, n in dirty.items() if n),
                           row.get("branch") or "?", ", ".join(heads)))
    for project, leak in leaked:
        print("   %s не закомічено: схоже на ключі %s" % (project, leak[:3]))
        if row.get("leak_told") != project:
            row["leak_told"] = project
            b.say_conv(cid, "Лишену роботу в %s НЕ закомітив: у диффі щось схоже на ключ (%s). "
                            "Потрібні руки." % (project, ", ".join(x[:6] + "…" for x in leak[:3])))
    return heads


# Один прохід за раз. Сторожа запускають двоє: таймер і межа ходу - і вони вже бігли одночасно, тож''',
))
W.append((
    '''acted = 0

for path in sorted(glob.glob(os.path.join(b.SNAP_DIR, "*.goal.json"))):''',
    '''acted = 0

try:
    adopt_panel_rooms()
except Exception as e:                                             # noqa: BLE001
    print("кімнати панелі:", str(e)[:120])

for path in sorted(glob.glob(os.path.join(b.SNAP_DIR, "*.goal.json"))):''',
))

# 9. a confirmed-gone conversation whose tree or branch holds work goes through the ending.
W.append((
    '''        elif gone:
            # «Тримає гілку» мусить означати «тримає коміти». Порожня гілка - це назва, і запис
            # про неї інакше живе вічно: саме так моя перевірка нативного дерева лишилась у
            # списку назавжди, а сторож щопроходу писав про неї той самий рядок.
            empty = b.branch_is_empty(cid)''',
    '''        elif gone:
            # a-finished-room-commits-what-it-left: a conversation deleted with its work still
            # uncommitted in its tree (902c23b8) - salvage it onto its branch first, but only once the
            # 404 is confirmed (two answers, ten minutes apart): a canvas restart answers 404 too.
            confirmed = float(row.get("gone_since") or 0) and \\
                time.time() - float(row.get("gone_since") or 0) > 600
            if confirmed and not row.get("review_of"):
                commit_left_work(cid, row, "розмови вже немає")
            # «Тримає гілку» мусить означати «тримає коміти». Порожня гілка - це назва, і запис
            # про неї інакше живе вічно: саме так моя перевірка нативного дерева лишилась у
            # списку назавжди, а сторож щопроходу писав про неї той самий рядок.
            empty = b.branch_is_empty(cid)''',
))
W.append((
    '''            else:
                if not float(row.get("gone_since") or 0):
                    row["gone_since"] = time.time()
                    save_row(path, row)
                print("%s не відповідає, тримає гілку (%s) - не чіпаю"
                      % (cid[:8], "порожню, чекаю підтвердження" if empty is True
                         else ("коміти" if empty is False else "не порахував")))
        else:
            print("%s не читається: %s" % (cid[:8], str(e)[:60]))
        continue
    if row.pop("gone_since", None):
        save_row(path, row)                        # відповіла - позначку знімаємо''',
    '''            else:
                if not float(row.get("gone_since") or 0):
                    row["gone_since"] = time.time()
                    save_row(path, row)
                print("%s не відповідає, тримає гілку (%s) - не чіпаю"
                      % (cid[:8], "порожню, чекаю підтвердження" if empty is True
                         else ("коміти" if empty is False else "не порахував")))
            # a-finished-room-commits-what-it-left: a branch with work and no conversation still owes
            # its owner a review and a merge question - nobody else will ever ask.
            if empty is False and confirmed and not row.get("review_of"):
                gone_room = True
                status = "finished"
                print("%s розмови немає, гілка несе роботу - веду до кінцівки" % cid[:8])
        else:
            print("%s не читається: %s" % (cid[:8], str(e)[:60]))
        if not gone_room:
            continue
    if not gone_room and row.pop("gone_since", None):
        save_row(path, row)                        # відповіла - позначку знімаємо''',
))
W.append((
    '''for path in sorted(glob.glob(os.path.join(b.SNAP_DIR, "*.goal.json"))):
    cid = os.path.basename(path)[: -len(".goal.json")]
    try:
        with open(path, encoding="utf-8") as fh:
            row = json.load(fh)
    except Exception as e:                                             # noqa: BLE001
        print("%s памʼять не читається: %s" % (cid[:8], str(e)[:50]))
        continue''',
    '''for path in sorted(glob.glob(os.path.join(b.SNAP_DIR, "*.goal.json"))):
    cid = os.path.basename(path)[: -len(".goal.json")]
    gone_room = False
    try:
        with open(path, encoding="utf-8") as fh:
            row = json.load(fh)
    except Exception as e:                                             # noqa: BLE001
        print("%s памʼять не читається: %s" % (cid[:8], str(e)[:50]))
        continue''',
))

# 8. commit before the empty-branch test.
W.append((
    '''        # branch_load приймає (project, branch); виклик із (cid, row) завжди відповідав
        # «невідомо», тобто запобіжник не працював. Питання має власну функцію.
        if b.branch_is_empty(cid, row.get("projects"), row.get("branch")) is True:''',
    '''        # branch_load приймає (project, branch); виклик із (cid, row) завжди відповідав
        # «невідомо», тобто запобіжник не працював. Питання має власну функцію.
        # a-finished-room-commits-what-it-left: but the branch is empty exactly BECAUSE nobody
        # committed - the agent may not, and the commit below this test was never reached. So a
        # finished room's work in its tree is committed first, and only then is the branch asked.
        if status == "finished" and not gone_room:
            commit_left_work(cid, row, "план закритий або його немає")
        if b.branch_is_empty(cid, row.get("projects"), row.get("branch")) is True:''',
))

# 10a. the head is the branch ref.
W.append((
    '''                head = ""
                try:
                    # Голову читаємо в дереві задачі. З канонічної теки це була б голова master, тож
                    # питання «чи гілка зрушила з часу рев'ю» отримувало відповідь про чужий код.
                    out = b.oh_post("/bash/execute_bash_command",
                                    {"command": "git -C %s rev-parse --short HEAD"
                                                % b.task_root(cid, (row.get("projects")
                                                                    or ["."])[0]),
                                     "timeout": 60}) or {}
                    head = str(out.get("stdout") or "").strip().split()[-1:] or [""]
                    head = head[0]
                except Exception as e:                             # noqa: BLE001
                    print("   голову гілки не прочитав: %s" % str(e)[:60])''',
    '''                head = ""
                try:
                    # a-finished-room-commits-what-it-left: the branch's own ref (`branch_head`), the
                    # same value the bridge now writes into `review_head` when it takes a verdict.
                    # The HEAD of whatever directory task_root resolved to was master's head for a
                    # room with no `worktree` in its record - "has the branch moved" answered about
                    # somebody else's code, and never matched a recorded head.
                    head = str(b.branch_head(cid, (b.row_projects(row) or [None])[0]) or "")
                except Exception as e:                             # noqa: BLE001
                    print("   голову гілки не прочитав: %s" % str(e)[:60])''',
))

# 10b. at most REVIEWS_PER_PASS new reviewers per pass.
W.append((
    '''                    rcid = b.start_reviewer(cid, row.get("projects"), branch,
                                            row.get("title") or title)
                    if rcid:
                        row["review_cid"] = str(rcid)''',
    '''                    if _reviews_started[0] >= REVIEWS_PER_PASS:
                        # a-finished-room-commits-what-it-left: several rooms reach the ending in
                        # one pass after a salvage; each reviewer is a canvas run, and the canvas
                        # runs two at a time for everyone.
                        print("   рев'ювера поставлю наступним проходом (межа %d на прохід)"
                              % REVIEWS_PER_PASS)
                        continue
                    rcid = b.start_reviewer(cid, row.get("projects"), branch,
                                            row.get("title") or title)
                    if rcid:
                        _reviews_started[0] += 1
                        row["review_cid"] = str(rcid)''',
))

# 8b. salvage on the two paths that give up on a room.
W.append((
    '''    fatal = b.fatal_stop(b.fetch_events(cid, limit=40))
    if fatal:
        print("%s безнадійна: %s" % (cid[:8], fatal[:70]))
        continue''',
    '''    if gone_room:
        continue
    fatal = b.fatal_stop(b.fetch_events(cid, limit=40))
    if fatal:
        print("%s безнадійна: %s" % (cid[:8], fatal[:70]))
        # a-finished-room-commits-what-it-left: nobody will come back to this tree.
        if status == "finished":
            commit_left_work(cid, row, "зупинилась безнадійно")
        continue''',
))
W.append((
    '''    if used >= b.GOAL_REDRIVES:
        print("%s %d цілей без змін — далі дивиться людина" % (cid[:8], used))
        continue''',
    '''    if used >= b.GOAL_REDRIVES:
        print("%s %d цілей без змін — далі дивиться людина" % (cid[:8], used))
        # a-finished-room-commits-what-it-left: "a person looks next" needs something to look at.
        if status == "finished":
            commit_left_work(cid, row, "вичерпала спроби")
        continue''',
))


def patch(path, pairs, label):
    text = path.read_text(encoding="utf-8")
    if MARK in text:
        print("%s: already patched - nothing changed" % label)
        return False
    for old, new in pairs:
        count = text.count(old)
        if count != 1:
            print("%s: anchor found %d times (want 1):\n%s" % (label, count, old[:200]))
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
    print("%s: patched (%d replacements), backup %s" % (label, len(pairs), bak.name))
    return True


def check(path, needles, label):
    text = path.read_text(encoding="utf-8")
    ast.parse(text)
    for needle in needles:
        if needle not in text:
            print("%s: post-install check failed, missing: %s" % (label, needle))
            sys.exit(3)


patch(BRIDGE, B, "bridge.py")
patch(WATCH, W, "goal-watch.py")
check(BRIDGE, ["def tree_dirty(cid, projects):", "return tree_checkout(home, project)",
               'prow["review_head"] = judged', "git -C %s reset -q -- %s",
               'row["worktree"] = workdir.rsplit("/", 1)[0]', "mine = [\"%s: у проході"], "bridge.py")
check(WATCH, ["def adopt_panel_rooms():", "def commit_left_work(cid, row, why):",
              'commit_left_work(cid, row, "план закритий або його немає")',
              "b.branch_head(cid, (b.row_projects(row) or [None])[0])",
              "_reviews_started[0] >= REVIEWS_PER_PASS", "gone_room = True"], "goal-watch.py")
print("ok")
