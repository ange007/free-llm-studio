"""Drive every conversation that has a remembered goal, bound to a chat topic or not.

The watchdog inside the poller only sees conversations with a binding, because that is what the poller iterates. The ddev task lost
its binding at some point and sat finished for three hours with three plan items open - nothing was broken, nobody was looking.

Goal memory is the better index: a file per conversation, written when the goal was set. This runs from a timer, reads those files and
re-issues the goal while the named plans still have open items. The same guards apply as in the bridge: a busy goal loop is left
alone, a non-retryable error is not retried, and only fruitless attempts count against the budget.
"""
import importlib.machinery
import importlib.util
import glob
import json
import os
import sys
import time

loader = importlib.machinery.SourceFileLoader("bridge", "/app/bridge.py")
b = importlib.util.module_from_spec(importlib.util.spec_from_loader("bridge", loader))
loader.exec_module(b)
from rigcore.gate import tree as _tree  # noqa: E402  - bridge.py has put rigcore on sys.path
from rigcore.review import start as _revstart  # noqa: E402
import rigcore.common.filestore as _fs  # noqa: E402
import rigcore.common.due as _due  # noqa: E402
import rigcore.common.mergetruth as _mergetruth  # noqa: E402
import rigcore.common.places as _places  # noqa: E402
import rigcore.common.waits as _waits  # noqa: E402
import rigcore.common.i18n as _i18n  # noqa: E402
import rigcore.supervise.nofinish as _nofinish  # noqa: E402  - a turn that ended without finishing: resumed once before it counts
import rigcore.merge.seen as _mergeseen  # noqa: E402
from rigcore import canvas as _canvas  # noqa: E402
from rigcore import records as _records  # noqa: E402
from rigcore import admission as _admission  # noqa: E402
from rigcore import dispatch as _dispatch  # noqa: E402
import rigcore.common.hooks as _hooks  # noqa: E402

# The bridge's container has no projects tree: a task file is read through the canvas shell (`parked.cut_state`), as in the bridge itself.
_hooks.set_task_file_reader(_admission.task_file_remote)
_hooks.set_task_sig_reader(_admission.task_sig_remote)

# Timer-driven: an unreachable or 5xx canvas (restart, "No space left on device") skips this pass with one line
# instead of failing the unit - 15 failed runs in 7 days on 109 were exactly that; the next pass retries.
_canvas.skip_pass_on_outage()

COOLDOWN = int(os.environ.get("GOAL_WATCH_COOLDOWN", "600"))

def put(cid, row, *keys, drop=()):
    """Записати в памʼять цілі лише названі поля - свіжий запис читається під замком, правиться, пишеться атомарно.

    rig-bridge-2026-10-03: раніше тут був прямий запис файлу (open у режимі w + json.dump) зі своєї, давно прочитаної копії - і
    вона затирала те, що за цей час зберегли помічники (результат validate, голову гігієни, кола правок). Тепер
    пишемо тільки те, що цей прохід сам змінив, поверх свіжого запису (`rigcore.records.update_goal`), а локальну
    копію оновлюємо тим, що справді на диску. Повертає записане або None, якщо запис не вдався.
    """
    mine = {k: row[k] for k in keys if k in row}

    def apply(fresh):
        fresh.update(mine)
        for k in drop:
            fresh.pop(k, None)
        return fresh
    out = b.update_goal(cid, apply)
    if isinstance(out, dict):
        row.clear()
        row.update(out)
    else:
        print("   памʼять не збереглась: %s" % cid[:8])
    return out


QUEUE_TTL_SECONDS = int(os.environ.get("GOAL_WATCH_QUEUE_TTL_SECONDS", "86400"))
QUEUE_RETRY_SECONDS = _waits.KEY_MINT_RETRY_S      # a queued start that did not start (no key could be minted for it, a hold) is tried again after this long
SETTLE_SECONDS = int(os.environ.get("GOAL_WATCH_SETTLE_SECONDS", "21600"))
_SETTLE_FIELDS = ("review_ok", "review_overruled", "merge_asked", "merge_asked_key", "review_rounds",
                  "review_cid", "merge_ok", "hygiene_overruled", "test_green", "test_head",
                  "check_green", "check_head", "validate_ok", "validate_head", "review_stop")


def _signature(row):
    return json.dumps([row.get(k) for k in _SETTLE_FIELDS], sort_keys=True, default=str)


def is_settled(row, head):
    """True when this room's ending was already carried as far as it goes at this very head and nothing in
    the record that could change the answer has moved since (owner overrule, a new ask key, a reviewer...)."""
    return (str(row.get("settled_head") or "") == (head or "-")
            and row.get("settled_sig") == _signature(row)
            and time.time() - float(row.get("settled_at") or 0) < SETTLE_SECONDS)


def is_recently_settled(row, now=None):
    """Whether the last settled answer still describes this record inside its safety recheck window.

    `--list` runs in a fresh process every few seconds. Do not start a room job merely to read its branch head
    when its record still matches the settled signature; a wake mark or the six-hour safety expiry brings it
    back. A branch changed by an active room emits a webhook, while an out-of-band change is found by expiry.
    """
    if not row.get("settled_head") or row.get("settled_sig") != _signature(row):
        return False
    try:
        age = (time.time() if now is None else now) - float(row.get("settled_at") or 0)
    except (TypeError, ValueError):
        return False
    return 0 <= age < SETTLE_SECONDS


def settle(cid, row, head):
    """Record that nothing more can happen to this room until its branch moves."""
    if is_settled(row, head):
        return
    row["settled_head"] = head or "-"
    row["settled_at"] = time.time()
    row["settled_sig"] = _signature(row)
    put(cid, row, "settled_head", "settled_at", "settled_sig")


def reload_row(cid, row):
    """Узяти з диска те, що за час проходу зберегли помічники, замість свого старого знімка."""
    fresh = b.recall_goal(cid)
    if isinstance(fresh, dict) and fresh:
        row.clear()
        row.update(fresh)
    return row

def start_next_queued(freed=None):
    """Взяти з черги задачу, для якої є і місце, і вільні проекти.

    Місце перевіряємо тут: інакше черга тихо обходила б межу одночасності, для якої й існує. І дивимось не
    лише на щойно звільнені проекти - задача, відкладена через зайнятість стенда, інакше лежала б вічно.
    """
    import glob
    folder = os.path.join(b.SNAP_DIR, "queue")
    if not os.path.isdir(folder):
        return
    for name in sorted(glob.glob(os.path.join(folder, "*.json"))):
        try:
            with open(name, encoding="utf-8") as fh:
                task = json.load(fh)
        except Exception:                                          # noqa: BLE001
            continue
        # An entry nobody started in QUEUE_TTL_SECONDS is stale: the work moved on (a room of its own, a merge) while it waited.
        if time.time() - float(task.get("queued") or 0) > QUEUE_TTL_SECONDS:
            print("   %s: queue entry expired, dropped" % task.get("title"))
            os.remove(name)
            continue
        if float(task.get("retry_after") or 0) > time.time():
            continue                                               # its start was refused a moment ago (`retry_why`): not tried again yet
        wanted = set(task.get("projects") or [])
        if not wanted:
            continue
        taken = [p for p in wanted if (b.claim_of(p)[0] or "") and not b.claim_stale(b.claim_of(p)[0])]
        if taken and not wanted.issubset(set(freed or [])):
            print("   %s чекає: зайнято %s" % (task.get("title"), ", ".join(taken)))
            continue
        # the one gate: lanes and the project's places - and, with the task named, `on_it` when a room already works that task
        ok, why = b.may_start(task.get("projects"), str(task.get("task") or ""), lane=str(task.get("tier") or ""))      # the tier the room starts on: a paid one is a paid move for the run budget
        if not ok:
            print("   %s чекає: %s" % (task.get("title"), why))
            continue
        try:
            # force: the gate was just asked above, and asking again would read the same state twice.
            _dispatch.NO_PLACE[0] = ""
            conv = b.start_conversation(task.get("text"), title=task.get("title"),
                                        projects=task.get("projects"), tier=task.get("tier"),
                                        task=str(task.get("task") or ""), force=True)
            cid = conv.get("id") if isinstance(conv, dict) else conv
            if not cid and not (_dispatch.KEY_REFUSED[0] or _dispatch.NO_PLACE[0]):
                # A refusal by rule is final (the task done, held, parked, quiesced): the entry goes, as it always did.
                os.remove(name)
                print("   %s: not started from the queue (refused by rule) - the entry is dropped" % task.get("title"))
                continue
            if not cid:
                # Nothing started for a passing reason (no key could be minted for it, no place now): the entry stays - `queue_task` saw it on
                # disk and wrote no copy - and waits `QUEUE_RETRY_SECONDS`; the next entry is tried now, this one does not hold the queue's head.
                why = str(_dispatch.KEY_REFUSED[0] or _dispatch.NO_PLACE[0])
                task["retry_after"] = time.time() + QUEUE_RETRY_SECONDS
                task["retry_why"] = why[:200]
                try:
                    _fs.write_json(name, task, ensure_ascii=False)
                except Exception as e:                             # noqa: BLE001 - the entry stays as it was: tried again on the next pass
                    print("   %s: the queue entry was not written: %s" % (task.get("title"), str(e)[:80]))
                print("   %s: not started from the queue (%s) - the entry stays" % (task.get("title"), why[:100]))
                continue
            os.remove(name)
            print("   з черги запущено %s (%s)" % (task.get("title"), str(cid)[:8]))
            try:
                for chat in list(b.allowed_chats())[:1]:
                    b.say(int(chat), "Проект звільнився — беру з черги: %s" % task.get("title"))
            except Exception:                                      # noqa: BLE001
                pass
            return
        except Exception as e:                                     # noqa: BLE001
            print("   з черги не запустилось:", str(e)[:100])
            return

# rig-canvas-66 (2): the busy set the dispatch uses to decide a project is "held" (`rigcore.common.places`, the one table of room statuses).
OVERLAP_ACTIVE_STATES = _places.BUSY_FOR_DISPATCH


_FILES_MEMO = {}       # project -> {branch: (base sha, head sha, files)}: a branch's file list over the base is a function of those two commits


def branches_files(project, branches):
    """{branch: the files it has touched over the project's own default branch, None = unknown} for all `branches` of
    one project in ONE canvas call (a call costs 3-4 s on a busy canvas: one per branch made the pass's overlap check
    ~23 s of its ~29 s, measured 2026-10-17 on 109). The script reads the base head and every branch head with one
    `for-each-ref` and diffs only the branches whose (base, head) pair is not the one the last pass saw (2026-11-10: 24
    pie-js diffs per pass, each in D state over NFS, for answers that had not changed)."""
    branches = sorted(branches)
    root = "%s/%s" % (b.CANVAS_PROJECT_ROOT, project)
    memo = _FILES_MEMO.get(project) or {}
    lines = ['BH=$(git -C %s rev-parse --verify -q "refs/heads/$BASE" 2>/dev/null); ' % root,
             'HEADS=$(git -C %s for-each-ref --format="@@H %%(refname:short) %%(objectname)" refs/heads/ 2>/dev/null); ' % root,
             'echo "@@BASE $BH"; echo "$HEADS"\n']
    for n, branch in enumerate(branches):
        diff = 'git -C %s diff --name-only %s 2>/dev/null || echo NEMAE' % (root, b.diff_range(branch))
        known = memo.get(branch)
        if known:
            lines.append('echo "@@%d"; if [ "$BH" = "%s" ] && case "$HEADS" in *"@@H %s %s"*) true;; *) false;; esac; then echo "@@SAME"; else %s; fi\n'
                         % (n, known[0], branch, known[1], diff))
        else:
            lines.append('echo "@@%d"; %s\n' % (n, diff))
    probe = b.base_branch_cmd(root) + "".join(lines)
    try:
        out = b.oh_post("/bash/execute_bash_command", {"command": probe, "timeout": 60 + 10 * len(branches)}) or {}
    except Exception:                                              # noqa: BLE001
        return {branch: None for branch in branches}
    found, cur, base_sha, heads, same = {}, None, "", {}, set()
    for line in str(out.get("stdout") or out.get("output") or "").splitlines():
        line = line.strip()
        if line.startswith("@@BASE"):
            base_sha = line[6:].strip()
        elif line.startswith("@@H "):
            parts = line.split()
            if len(parts) == 3:
                heads[parts[1]] = parts[2]
        elif line.startswith("@@") and line[2:].isdigit() and int(line[2:]) < len(branches):
            cur = branches[int(line[2:])]
            found[cur] = set()
        elif line == "@@SAME" and cur is not None:
            same.add(cur)
        elif line == "NEMAE" and cur is not None:
            found[cur] = None                                      # the diff failed: unknown, whatever came before
        elif line and cur is not None and found[cur] is not None:
            found[cur].add(line)
    kept = {}
    for branch in branches:
        if branch in same and memo.get(branch):
            found[branch] = set(memo[branch][2])
        if found.get(branch) is not None and base_sha and heads.get(branch):
            kept[branch] = (base_sha, heads[branch], sorted(found[branch]))
    _FILES_MEMO[project] = kept
    return {branch: found.get(branch) for branch in branches}


def active_rooms_by_project():
    """{project: [(cid, branch, path, row), ...]} for goal-tracked rooms currently holding a project,
    by the same definition review-server's dispatch_task uses for "busy"."""
    groups = {}
    for cid, row in b.iter_goals():
        path = b.goal_path(cid)
        if row.get("review_of") or _mergetruth.is_merged(row):
            continue
        branch = row.get("branch")
        if not branch:
            continue
        try:
            status = (b.oh_get("/conversations/" + cid) or {}).get("execution_status")
        except Exception:                                          # noqa: BLE001
            continue
        if status not in OVERLAP_ACTIVE_STATES:
            continue
        for project in b.row_projects(row):
            groups.setdefault(project, []).append((cid, branch, path, row))
    return groups


def check_overlaps():
    """Tell both rooms sharing a project the moment their branches already touch the same file(s).

    Report only - never pauses, blocks or picks a side. That is a materially bigger decision the task
    deliberately leaves to a person (and, at merge time, to rig-bridge-62's own conflict resolver).
    """
    pairs = []
    for project, rooms in active_rooms_by_project().items():
        for i in range(len(rooms)):
            for j in range(i + 1, len(rooms)):
                a, c = rooms[i], rooms[j]
                if a[1] == c[1]:
                    continue
                # Two rooms of one task (attempts, heirs) are meant to touch the same files: nothing to tell.
                if a[3].get("task") and a[3].get("task") == c[3].get("task"):
                    continue
                pairs.append((project, a, c))
    files = {}                                                    # a project's branches are read in one call, once per pass
    for project in sorted({p for p, _a, _c in pairs}):
        files[project] = branches_files(project, {r[1] for p, a, c in pairs if p == project for r in (a, c)})
    for project, (cid_a, branch_a, _path_a, row_a), (cid_b, branch_b, _path_b, row_b) in pairs:
        files_a, files_b = files[project][branch_a], files[project][branch_b]
        if files_a is None or files_b is None:
            continue
        overlap = sorted(files_a & files_b)
        if not overlap:
            continue
        shown = ", ".join(overlap[:8]) + (" …" if len(overlap) > 8 else "")
        _tell_overlap(project, cid_a, row_a, branch_a, cid_b, branch_b, overlap, shown)
        _tell_overlap(project, cid_b, row_b, branch_b, cid_a, branch_a, overlap, shown)


def _tell_overlap(project, cid, row, branch, other_cid, other_branch, overlap, shown):
    """Tell `cid` once per (other room, file set). The memory is one entry PER other room: a single string
    was overwritten by each next pair, so a room with several neighbours was told again every pass - the
    "same file" message every minute in Telegram for the nine rooms of one task (2026-10-08)."""
    told = row.get("overlap_told")
    if not isinstance(told, dict):          # the old single-string form: "cid8:files"
        told = dict([str(told).split(":", 1)]) if told and ":" in str(told) else {}
    files = ",".join(overlap)
    if told.get(other_cid[:8]) == files:
        return
    told[other_cid[:8]] = files
    row["overlap_told"] = told
    put(cid, row, "overlap_told")
    b.say_conv(cid, "Проект %s: твоя гілка `%s` і гілка кімнати %s (`%s`) уже "
                    "чіпають той самий файл(и): %s. Це лише повідомлення - обидві "
                    "кімнати працюють далі, і конфлікт (якщо він є) розбереться на "
                    "злитті." % (project, branch, other_cid[:8], other_branch, shown))
    print("   перетин %s: %s і %s на %s" % (project, cid[:8], other_cid[:8], shown))

# a-finished-room-commits-what-it-left -------------------------------------------------------------
# A panel-dispatched room writes no goal record, and this pass walks records only: pie-js-15/17/18 finished
# and nothing here ever looked at them. A finished one with a branch gets a record now (from its tags, with
# its tree), so its ending runs like any other room's.
REVIEWS_PER_PASS = int(os.environ.get("GOAL_WATCH_REVIEWS_PER_PASS", "1"))
_reviews_started = [0]

# One room per process. goal-watch-run (the host) starts `goal-watch-job@<cid>.service`, which runs this file with
# GOAL_WATCH_ONLY=<cid> (or "pass" for the work that belongs to no room): the room's whole ending - its gates, the
# tests among them - then runs beside the other rooms, bounded by goal-watch-run's job count and by the runners' own
# seats (sk-run's heavy semaphore, E2E_SEATS), and not one after another inside a single pass.
# Run bare (no GOAL_WATCH_ONLY, no `--list`) it still serves every room in this one process (a hand run, the tests), but
# through the same locks as the jobs: a room's lock `<LOCK_DIR>/goal-watch-<cid>.lock` is taken without waiting and a room
# whose job holds it is skipped; the work no room owns (adopting panel rooms, overlaps, the queue) is under ONE shared
# lock, `goal-watch-shared.lock`, which the `pass` job and a bare run both take. So two runs never serve one room, or
# start one queued task, at once - whoever started them. The bridge's wake-ups (`wake_watcher`, `kick_watchdog`) start
# nothing: they mark the room due (`rigcore.common.due`), `--list` shows the mark and goal-watch-run serves that room first.
ONLY = os.environ.get("GOAL_WATCH_ONLY", "")
LOCK_DIR = os.environ.get("GOAL_WATCH_LOCK_DIR", "/tmp")
SHARED_LOCK = os.path.join(LOCK_DIR, "goal-watch-shared.lock")
# The reviewer limit is a count of reviewers started within the last REVIEW_WINDOW_S seconds, in one file every run
# shares. It was "per pass" when a pass was one run in about twenty minutes; with rooms served by separate jobs every
# few minutes the window keeps that rate: 1200 s, one reviewer (GOAL_WATCH_REVIEWS_PER_PASS) per window.
REVIEW_WINDOW_S = int(os.environ.get("GOAL_WATCH_REVIEW_WINDOW", "1200"))
REVIEWS_FILE = os.environ.get("GOAL_WATCH_REVIEWS_FILE", "/data/goal-watch-reviews.json")


def _review_stamps():
    rows = _fs.read_json(REVIEWS_FILE, default=[], want=list)
    return [t for t in rows if isinstance(t, (int, float)) and time.time() - t < REVIEW_WINDOW_S]


def reviews_started():
    """How many reviewers were started (or are reserved) within the window."""
    try:
        return len(_review_stamps())
    except Exception:                                              # noqa: BLE001 - an unreadable file counts the memory
        return _reviews_started[0]


def reserve_review():
    """A reviewer's slot, taken BEFORE the reviewer is started, under the file's lock: the check and the count are one
    step, so two jobs cannot both see the last free slot. Returns the stamp to `release_review` if no reviewer
    starts, or None when the window is full (or the file cannot be locked: then the safe side is no reviewer now)."""
    try:
        with _fs.path_lock(REVIEWS_FILE, wait=30):
            stamps = _review_stamps()
            if len(stamps) >= REVIEWS_PER_PASS:
                return None
            stamp = time.time()
            _fs.write_json(REVIEWS_FILE, stamps + [stamp])
            return stamp
    except (OSError, TimeoutError):
        if _reviews_started[0] >= REVIEWS_PER_PASS:
            return None
        _reviews_started[0] += 1
        return time.time()


def release_review(stamp):
    """Give the slot back: the reviewer was not started."""
    try:
        with _fs.path_lock(REVIEWS_FILE, wait=30):
            _fs.write_json(REVIEWS_FILE, [t for t in _review_stamps() if t != stamp])
    except (OSError, TimeoutError):
        _reviews_started[0] = max(0, _reviews_started[0] - 1)


def adopt_panel_rooms():
    try:
        found = _places.every_room(lambda params: b.oh_get("/conversations/search", **params))     # every room, not the newest page
    except Exception as e:                                         # noqa: BLE001
        print("кімнати панелі не прочитались: %s" % str(e)[:80])
        return
    for item in (found or []):
        cid = str(item.get("id") or "")
        tags = item.get("tags") or {}
        if not cid or not isinstance(tags, dict):
            continue
        if tags.get("source") != "panel-dispatch" or not tags.get("branch"):
            continue
        path = b.goal_path(cid)
        if os.path.exists(path):
            row, status = _fs.read_status(path, None, dict)
            if status != "ok":
                continue
            if row.get("worktree") and row.get("title"):
                continue
            got = b.tags_recall(cid) or {}
            added = [k for k in ("worktree", "title") if got.get(k) and not row.get(k)]
            if added:
                for k in added:
                    row[k] = got[k]
                put(cid, row, *added)
                print("%s запис доповнено з теґів: %s" % (cid[:8], ", ".join(added)))
            continue
        if item.get("execution_status") != "finished":
            continue
        got = b.tags_recall(cid) or {}
        if not got.get("branch"):
            continue
        put(cid, got, *got.keys())
        print("%s кімната панелі без запису - взяв під нагляд (%s)" % (cid[:8], got.get("branch")))


def commit_left_work(cid, row, why):
    """Commit what a finished room left uncommitted in its own tree. Returns the new heads.

    The agent cannot commit (deny-git-writes) and must not; the bridge does, through its one path
    (`git_commit_task`: key-shape scan, junk unstaged, refused unless the tree stands on the room's
    branch). Local only - nothing is pushed.
    """
    # left-work-is-committed-only-for-a-task-branch: no task branch in the record (a pilot, a bare
    # record rebuilt from one tag) - not a room whose work this rig may commit.
    if not str(row.get("branch") or "").startswith("task/"):
        return []
    projects = b.row_projects(row)
    dirty = b.tree_dirty(cid, projects)
    # a-finished-room-with-uncommitted-work: the look at the tree is RECORDED (`left_work_state`), because the
    # audit and the failure recorder must not call a finished room empty, or delete it, before it exists.
    if dirty is None:
        _left_work_record(cid, row, "unread")
        return []
    if not any(dirty.values()):
        _left_work_record(cid, row, "clean")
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
            put(cid, row, "leak_told")
            b.say_conv(cid, "Лишену роботу в %s НЕ закомітив: у диффі щось схоже на ключ (%s). "
                            "Потрібні руки." % (project, ", ".join(x[:6] + "…" for x in leak[:3])))
    _left_work_record(cid, row, "committed" if heads and not leaked else "refused", heads)
    return heads


def _left_work_record(cid, row, state, heads=()):
    """Write the outcome of the look at a finished room's tree onto its record (read by `rigcore.records.work_pending`)."""
    row["left_work_state"] = state
    row["left_work_at"] = time.time()
    row["left_work_heads"] = list(heads or [])
    put(cid, row, "left_work_state", "left_work_at", "left_work_heads")


if sys.argv[1:] == ["--list"]:
    # What goal-watch-run starts a job for: the work no room owns, then every unsettled room not yet merged. A settled
    # room waits for a wake or its safety recheck window; a room the bridge marked due has " due" after its id.
    print("pass")
    marks = _due.due_names()
    for cid, row in b.iter_goals():
        if not _mergetruth.is_merged(row):
            due = any(_due.due_covers(n, cid) for n in marks)
            if due or not is_recently_settled(row):
                print(cid + (" due" if due else ""))
    raise SystemExit(0)

def _release_if_stale():
    """A job that loaded an older rigcore release than the one installed now stops before it acts: two releases
    must not mix in one room's ending (the installer re-points `rigcore` while jobs run). The next tick serves the
    room again, with the new code."""
    try:
        import rigcore as _rc
        if _rc._read_version() != _rc.__version__:
            print("rigcore %s замінено на %s - виходжу, наступний прохід піде на новому" % (_rc.__version__, _rc._read_version()))
            return True
    except Exception:                                              # noqa: BLE001 - no way to tell: carry on
        pass
    return False


if _release_if_stale():
    raise SystemExit(0)

if ONLY and ONLY != "pass":
    # A wake-up names the room by the first eight characters; the lock and the loop need the whole id.
    _hits = [c for c, _row in b.iter_goals() if c == ONLY or c.startswith(ONLY)]
    _hits = [c for c in _hits if c == ONLY] or _hits
    if len(_hits) != 1:
        print("%s: у проході про неї нічого (немає запису цілі?)" % ONLY)
        raise SystemExit(0)
    ONLY = _hits[0]

# Один прохід за раз - а в завданні кімнати: одне завдання на кімнату, одне спільне для роботи без кімнати. Сторожа
# запускають і таймер, і межа ходу, і вони вже бігли одночасно, тож на одну гілку стало двоє рев'юверів, а вижив
# запис того, хто зберігся останнім. Тепер замок має кімната (job і повний прохід беруть той самий, без очікування).
_lock = None
_held = [None]                                                     # a bare run: the lock of the room being served now
_shared = None                                                     # the shared lock, when this run holds it


def _take(path):
    """The open lock file, or None when another run holds it (`filestore.try_lock`: no waiting)."""
    return _fs.try_lock(path)


if ONLY:
    _lock = _take(SHARED_LOCK if ONLY == "pass" else os.path.join(LOCK_DIR, "goal-watch-%s.lock" % ONLY))
    if _lock is None:
        print("інший прохід уже йде - виходжу")
        raise SystemExit(0)
    if ONLY != "pass":
        _due.clear_due(ONLY)                                         # served now: an event during this run marks it again
else:
    _shared = _lock = _take(SHARED_LOCK)                         # `_lock`: the one handle a caller closes when it is done
    if _shared is None:
        print("спільну роботу (панель, перетини, черга) веде інший прохід - пропускаю")

acted = 0

if ONLY == "pass" or (not ONLY and _shared):
    try:
        adopt_panel_rooms()
    except Exception as e:                                         # noqa: BLE001
        print("кімнати панелі:", str(e)[:120])

for cid, row in b.iter_goals():                                        # a record that cannot be read is skipped (a copy is kept aside)
    if ONLY and cid != ONLY:
        continue
    path = b.goal_path(cid)
    gone_room = False
    # Злите - зроблене. Далі йти нікуди: гілки немає, а цикл усе одно щоразу її шукав.
    # Also merged when something other than the merge step merged it (a person, an operator branch, a cherry-pick): `merge.seen` asks git.
    if not _mergetruth.is_merged(row):
        _mergeseen.note_git_merge(cid, row)
    if _mergetruth.is_merged(row):
        continue
    if _held[0] is not None:                                           # the previous room's lock goes first
        _held[0].close()
        _held[0] = None
    if not ONLY:
        _held[0] = _take(os.path.join(LOCK_DIR, "goal-watch-%s.lock" % cid))
        if _held[0] is None:
            print("%s її веде свій job - пропускаю" % cid[:8])
            continue
        if _release_if_stale():
            break
    # Рев'ювер задачі, якої вже немає, судить те, про що ніхто не спитає.
    owner = row.get("review_of")
    if owner and not os.path.exists(b.goal_path(owner)):
        try:
            _fs.discard(path)
            print("%s рев'ювер без задачі - запис прибрав" % cid[:8])
        except Exception:                                              # noqa: BLE001
            print("%s рев'ювер без задачі, запис не прибрався" % cid[:8])
        continue
    conv = {}
    try:
        conv = b.oh_get("/conversations/" + cid) or {}
        status = conv.get("execution_status")
    except Exception as e:                                             # noqa: BLE001
        # 404 - розмови немає. Запис про неї описує ніщо, тож іде геть - один раз, а не щопроходу.
        # Будь-яка інша помилка це «не дістався», а не «не існує»: запис лишається на місці.
        gone = "404" in str(e)
        # Одного 404 недосить. Служба, яка піднімається, теж віддає 404 - і саме на перезапуску цей
        # прибиральник зʼїв живу задачу разом із гілкою, прогоном і станом рев'ю. Тому: підтвердження
        # вдруге, не раніше ніж за десять хвилин, і ніколи - для запису з незлитою гілкою.
        holds_work = bool(row.get("branch")) and not _mergetruth.is_merged(row)
        if gone and not holds_work:
            first = float(row.get("gone_since") or 0)
            now = time.time()
            if not first:
                row["gone_since"] = now
                put(cid, row, "gone_since")
                print("%s не відповідає - перевірю ще раз пізніше" % cid[:8])
            elif now - first > 600:
                try:
                    _fs.discard(path)
                    print("%s розмови немає і вдруге - запис прибрав" % cid[:8])
                except Exception:                                      # noqa: BLE001
                    print("%s розмови немає, запис не прибрався" % cid[:8])
            else:
                print("%s не відповідає, чекаю підтвердження" % cid[:8])
        elif gone:
            # a-finished-room-commits-what-it-left: a conversation deleted with its work still
            # uncommitted in its tree (902c23b8) - salvage it onto its branch first, but only once the
            # 404 is confirmed (two answers, ten minutes apart): a canvas restart answers 404 too.
            confirmed = float(row.get("gone_since") or 0) and \
                time.time() - float(row.get("gone_since") or 0) > 600
            if confirmed and not row.get("review_of"):
                commit_left_work(cid, row, "розмови вже немає")
            # «Тримає гілку» мусить означати «тримає коміти». Порожня гілка - це назва, і запис
            # про неї інакше живе вічно: саме так моя перевірка нативного дерева лишилась у
            # списку назавжди, а сторож щопроходу писав про неї той самий рядок.
            empty = b.branch_is_empty(cid)
            if empty is True and float(row.get("gone_since") or 0) and \
                    time.time() - float(row.get("gone_since") or 0) > 600:
                print("%s розмови немає, гілка порожня: %s"
                      % (cid[:8], b.drop_empty_branch(cid)))
            else:
                if not float(row.get("gone_since") or 0):
                    row["gone_since"] = time.time()
                    put(cid, row, "gone_since")
                print("%s не відповідає, тримає гілку (%s) - не чіпаю"
                      % (cid[:8], "порожню, чекаю підтвердження" if empty is True
                         else ("коміти" if empty is False else "не порахував")))
            # a-finished-room-commits-what-it-left: a branch with work and no conversation still owes
            # its owner a review and a merge question - nobody else will ever ask.
            if empty is False and confirmed and not row.get("review_of"):
                gone_room = True
                status = "finished"
                # a-gone-room-keeps-its-record-until-asked: the bridge's 404 retirement leaves
                # this record alone until the merge question is out.
                if not row.get("ending_open"):
                    row["ending_open"] = True
                    put(cid, row, "ending_open")
                print("%s розмови немає, гілка несе роботу - веду до кінцівки" % cid[:8])
        else:
            print("%s не читається: %s" % (cid[:8], str(e)[:60]))
        if not gone_room:
            continue
    if not gone_room and row.pop("gone_since", None):
        put(cid, row, drop=("gone_since",))                        # відповіла - позначку знімаємо
    # Без «paused»: пауза означає, що ніхто не працює, а не що робота йде. Кроки нижче - про гілку
    # (рев'ю, питання про злиття), тож у паузі вони безпечні. «deleting» лишається: та розмова йде геть.
    # «running» означає «щось відбувається», не «є що робити». Дві перевірки - перед тим, як
    # обійти цю задачу як робочу.
    if status == "running" and _mergetruth.is_merged(row):
        print("%s злита, але досі йде - зупиняю" % cid[:8])
        b.stop_conversation(cid, "Гілку вже злито, і робити тут більше нічого - зупинив розмову. "
                                 "Якщо лишилось щось несказане, скажи, і почнемо з чистого.")
        continue
    # An attempt another one replaced is over: no gate, hygiene, autofix, reviewer or merge question, and a room still running is stopped; the
    # stale sweep ends it (`places.superseded_why`; 8597df74 went on for 32 review rounds after it was replaced). Its branch stays as it is.
    replaced = _places.superseded_why(row)
    if replaced:
        if status in ("running", "waiting_for_confirmation"):
            print("%s %s and still running - stopped" % (cid[:8], replaced))
            b.stop_conversation(cid, _i18n.t("goal_watch.superseded_stop", why=replaced))
        elif row.get("superseded_told") != row.get("superseded_by"):
            print("%s %s - not driven further" % (cid[:8], replaced))
            row["superseded_told"] = row.get("superseded_by")
            put(cid, row, "superseded_told")
        continue
    if status == "running" and row.get("worktree"):
        alive = b.home_exists(cid, row)
        if alive is False:
            print("%s працює в теці, якої немає - зупиняю" % cid[:8])
            b.stop_conversation(cid, "Твоя тека зникла (дерево прибрали разом із гілкою), тож усе, "
                                     "що ти зараз робиш, іде в порожнє: хуки й команди відповідають "
                                     "«No such file or directory». Зупинив розмову - це не твоя "
                                     "помилка.")
            continue

    # Запис, який передав справи, більше не веде гілку: нею займається наступниця. Інакше на ту саму
    # гілку йде другий рев'ювер, а прогін міряється в дереві, якого вже немає - і в чат летять два
    # різні числа про один і той самий код.
    if row.get("handed_over"):
        # Said once, not every pass: a room past its hand-off is finished business for this watcher.
        if row.get("handed_over_told") != row.get("handed_over"):
            print("%s передала справи %s - гілку веде вона" % (cid[:8], str(row.get("handed_over"))[:8]))
            row["handed_over_told"] = row.get("handed_over")
            put(cid, row, "handed_over_told")
        continue

    # rig-bridge-2026-10-03: a room our own message left paused (user message + InterruptEvent, nothing after) is
    # run again, once per interrupt, with a notice. `inject` does it seconds after the message; this catches the
    # older pauses and the ones that wait missed (dc8598cc, de9f914d, 0877cd56 sat 68 h).
    if status == "paused" and not row.get("review_of") and not gone_room:
        try:
            if b.sweep_interrupted_pause(cid):
                print("%s пауза від нашого повідомлення - запустив знову" % cid[:8])
                continue
        except Exception as exc:                                   # noqa: BLE001
            print("%s пауза: не перевірив - %s" % (cid[:8], str(exc)[:80]))

    if status in ("running", "waiting_for_confirmation", "deleting"):
        # rig-bridge-2026-10-03: the room cannot commit, so a working room's branch stays empty until its ending.
        # The bridge saves what it has changed as a `wip:` checkpoint (at most once per CHECKPOINT_SECONDS), so the
        # branch is not empty once a file changed and the round/hand-over machinery has commits to return to.
        if status == "running" and not row.get("review_of"):
            try:
                made = b.checkpoint_commit(cid)
                if made:
                    print("%s контрольна точка: %s" % (cid[:8], ", ".join(made)))
            except Exception as exc:                               # noqa: BLE001
                print("%s контрольна точка не вийшла: %s" % (cid[:8], str(exc)[:80]))
        print("%s %s — не чіпаю" % (cid[:8], status))
        continue
    unlooked = float(row.get("left_work_at") or 0) < float(_places.epoch(conv.get("updated_at")) or 1)     # no look at the tree since it last moved
    if not gone_room and not row.get("review_of") and unlooked:
        # rig-bridge-2026-10-31: a room the canvas calls stuck or errored is over for now - its work goes onto its branch (the one look,
        # `left_work_state`) before the card, the dispatcher's attempts or the audit read it as ended; fb221094's whole task sat uncommitted 3 days.
        if status in ("stuck", "error"):
            commit_left_work(cid, row, "stopped (%s)" % status)
        # A turn that ended without finishing (a message and no tool call, or idle after the brief) is resumed once on the next link of its
        # lane BEFORE its tree is looked at: until then the audit does not judge it, so no `empty` park and no attempt is counted for it.
        elif status in ("finished", "idle") and _nofinish.eligible(row):
            try:
                kind = _nofinish.stop_kind(b.fetch_events(cid, limit=_nofinish.WINDOW)[::-1], status)
            except Exception as e:                                     # noqa: BLE001 - unread is not a stop without finish
                kind = ""
                print("%s events not read for the no-finish check: %s" % (cid[:8], str(e)[:80]))
            if kind:
                print("%s %s" % (cid[:8], _nofinish.resume_once(cid, row, kind)))
                continue
    since = time.time() - float(row.get("last_try") or 0)
    if since < COOLDOWN:
        print("%s пауза ще %.0f с" % (cid[:8], COOLDOWN - since))
        continue
    # Розмова-рев'ювер не задача: у неї немає плану, і сторожити її нічого.
    if row.get("review_of"):
        continue
    names = b.plan_names(row.get("objective"))
    left = b.open_plan_items(row.get("projects"), names)
    if not left:
        # «Пунктів не лишилось» і «плану немає» - різні речі, а функція на обидві відповідає
        # однаково. Тому перед кінцівкою питаємо гілку: якщо вона нічого не несе, задача не
        # скінчилась - вона щойно почалась, і читати рев'ю нема чого.
        # branch_load приймає (project, branch); виклик із (cid, row) завжди відповідав
        # «невідомо», тобто запобіжник не працював. Питання має власну функцію.
        # a-finished-room-commits-what-it-left: but the branch is empty exactly BECAUSE nobody
        # committed - the agent may not, and the commit below this test was never reached. So a
        # finished room's work in its tree is committed first, and only then is the branch asked.
        # A commit made here moves the branch: its head and load are read fresh below, not from the ~30 s cache that still says
        # "empty" (2026-11-06, 36f2e4e2: its work committed as 7f26c693, then settled as an empty branch a second later).
        just_committed = False
        if status == "finished" and not gone_room:
            just_committed = bool(commit_left_work(cid, row, "план закритий або його немає"))
        # rig-bridge-2026-10-03: a room whose ending is complete at this head is not measured again. The
        # measurements are idempotent per head, but each pass still asked sk-run about the unmeasured ones
        # (~58 finished or dead rooms every ~40 min) and printed the same lines (2,975 journal lines in 6 h).
        # `settled_head` is written where the pass reaches "nothing more can happen until the branch moves";
        # it holds for SETTLE_SECONDS, then one full pass re-checks, and any new head ends it at once.
        head0 = ""
        try:
            head0 = str(b.branch_head(cid, (b.row_projects(row) or [None])[0], **({"fresh": True} if just_committed else {})) or "")
        except Exception:                                          # noqa: BLE001
            head0 = ""
        if is_settled(row, head0):
            # A settled room still waits on a refusal the rig can lift itself (no green run, junk it can clean, a
            # leftover dirt sentence): measured at most every 15 min, the answer re-published, then the record's
            # signature moves if the gate now says yes and the next pass carries the ending on.
            if row.get("merge_ok") is False and time.time() - float(row.get("regate_at") or 0) > 900:
                try:
                    if b.republish_remeasurable_refusal(cid):
                        row["regate_at"] = time.time()
                        put(cid, row, "regate_at")
                        print("%s: відмову воріт перемірено" % cid[:8])
                except Exception as exc:                          # noqa: BLE001
                    print("   ворота: не перепитав - %s" % str(exc)[:100])
            continue
        if b.branch_is_empty(cid, row.get("projects"), row.get("branch"), fresh=just_committed) is True:
            # rig-bridge-2026-10-04: an empty branch is "nothing yet" only when the room's tree holds nothing
            # either. A tree still dirty here is one the commit above refused (a key-shaped diff, a tree off the
            # branch) or that is still being worked: never settled for six hours as empty (4c985b71).
            left_in_tree = b.tree_dirty(cid, b.row_projects(row)) or {}
            if any(left_in_tree.values()):
                print("%s гілка порожня, але в дереві лишились зміни (%s) - не вважаю порожньою"
                      % (cid[:8], ", ".join("%s %d" % (p, n) for p, n in left_in_tree.items() if n)))
                continue
            if row.get("settled_head") != (head0 or "-"):
                print("%s гілка ще нічого не несе - кінцівки не роблю" % cid[:8])
            settle(cid, row, head0)
            continue
        retired = ""
        try:
            retired = b.room_tree_retired(cid, row)
        except Exception:                                          # noqa: BLE001
            retired = ""
        print("%s план закритий (%s)" % (cid[:8], names or "-"))
        # Закритий план означає завершену задачу, і саме тут доречно закомітити її локально: наступна
        # задача відкриє чистий `git status` і бачитиме лише свою роботу. Комітить місток, не агент;
        # нічого не надсилається.
        # Коміт робиться раз, а рев'ю й питання про злиття мусять відбутись і після нього. Раніше цей
        # прапорець обрубував усе: щойно коміт стався, задача застигала назавжди - обидві гілки так і
        # стояли, а сторож щодвадцять хвилин писав «план закритий» і не робив нічого.
        title = " ".join(str(row.get("objective") or "задача").split())[:110]
        branch = row.get("branch")
        if not branch:
            # rig-bridge-65: an absent `branch` is not proof there is none - a panel-dispatched
            # room's goal file can lack it by design (review-server's own record_outcome():
            # "the panel tags the conversation and writes no goal record") while the
            # conversation's own tags still carry the real one. The same duality
            # announce_orphans()/dash_rooms() already fall back to tags for, run the other way:
            # a record that never had the field looks, forever after, like a room with nothing
            # left to do - which for a finished, green room is the opposite of true.
            tag_branch = (b.tags_recall(cid) or {}).get("branch")
            if tag_branch:
                branch = tag_branch
                row["branch"] = branch
                put(cid, row, "branch")
                print("   гілка відновлена з теґів розмови: %s" % branch)
        if branch or not row.get("committed"):
            if branch:
                # Не зливаємо самі: закритий план означає, що агент вважає роботу зробленою, а це не те
                # саме, що робота добра — можна поставити всі галочки й лишити червоні тести. Тому коміт
                # у гілку і питання в чат із кнопками; злиття робить людина.
                # Комітимо щоразу, коли в дереві є зміни: `git_commit_task` на чистому дереві нічого
                # не робить, тож прапорець «уже комітили» не захищав нічого - він лише замикав цикл.
                # Рев'ю просило правок, задача їх зробила, коміт не стався, голова гілки не зрушила -
                # і повторне рев'ю, яке настає лише на новій голові, не наставало ніколи.
                if not retired:                                    # a skeleton tree stands on master: "не комітю" x500
                    b.git_commit_task(row.get("projects"), title, cid=cid,
                                      extra="План %s закритий." % (", ".join(names) or "задачі"))

                # Рев'ю - перед перевіркою «чи вже питали». `merge_asked` відповідає на «чи ми вже
                # смикали людину», рев'ю - на «чи є з чим смикати»; друге мусить бути першим. Інакше
                # гілка, про яку раз спитали, більше ніколи не переглядається: так вердикт «треба
                # правки» для vicus і провисів невідданим.
                # Спершу незалежне рев'ю, і лише потім питання людині. Закритий план і зелений прогін
                # кажуть, що код працює, а не що зміна доречна - різницю бачить лише той, хто читає
                # дифф і не писав його.
                # rig-bridge-2026-10-03: an approval belongs to one head; a branch that moved since is reviewed again.
                try:
                    if b.drop_stale_approval(cid):
                        reload_row(cid, row)
                except Exception as exc:                           # noqa: BLE001
                    print("   схвалення голови не звірив: %s" % str(exc)[:80])
                rcid = None if row.get("review_ok") else row.get("review_cid")
                # Записаний читач міг зникнути (списаний, видалений). Тоді це не «рев ю йде», а
                # застаріла нотатка, через яку задача стоїть вічно.
                if rcid:
                    try:
                        gone = not (b.oh_get(chr(47) + chr(99) + chr(111) + chr(110) + chr(118) + chr(101) + chr(114) + chr(115) + chr(97) + chr(116) + chr(105) + chr(111) + chr(110) + chr(115) + chr(47) + str(rcid)) or {})
                    except Exception:
                        gone = True
                    if gone:
                        print("   рев ювер %s зник - забуваю його" % str(rcid)[:8])
                        row["review_cid"] = ""
                        put(cid, row, "review_cid")
                        rcid = None
                if row.get("review_ok"):
                    print("   рев'ю вже схвалило цю гілку")
                # Рев'ю має сенс лише на змінену гілку. Інакше після «треба правки» кожен прогін ставив
                # нового читача на той самий дифф: три рев'ювери, один зміст, і правило «двічі не
                # схвалено» спрацьовувало на одній думці, повтореній двічі.
                head = ""
                try:
                    # a-finished-room-commits-what-it-left: the branch's own ref (`branch_head`), the
                    # same value the bridge now writes into `review_head` when it takes a verdict.
                    # The HEAD of whatever directory task_root resolved to was master's head for a
                    # room with no `worktree` in its record - "has the branch moved" answered about
                    # somebody else's code, and never matched a recorded head.
                    head = str(b.branch_head(cid, (b.row_projects(row) or [None])[0]) or "")
                except Exception as e:                             # noqa: BLE001
                    print("   голову гілки не прочитав: %s" % str(e)[:60])
                # Прогін міряємо самі, у дереві задачі й без фільтра. «Зелено», знайдене в чужому
                # виводі, залежало і від того, як агент надрукував результат, і від сторожі «ключ
                # дерева в команді» - а через інструмент ServerKit ключ іде аргументом, тож
                # жоден прогін не зараховувався й ворота не відкривались ніколи.
                try:
                    green, said = b.gate_run(cid)
                except Exception as exc:                        # noqa: BLE001
                    green, said = None, str(exc)[:120]
                reload_row(cid, row)           # прогін уже в записі - беремо його, не свій старий
                if str(said).startswith(b.ROOM_RETIRED_MARK):
                    retired = str(said)        # the tree went between the check above and the gate: same answer
                elif retired:
                    try:                       # the gate may have brought the tree back (restore_retired_tree)
                        retired = b.room_tree_retired(cid, row)
                    except Exception:          # noqa: BLE001
                        pass
                print("   прогін власним виміром: %s | %s" % (green, str(said)[:70]))
                # Кажемо раз на голову гілки: вимір idempotent, тож без цього те саме речення
                # їхало в чат щопроходу - раз на пʼять хвилин, поки код не змінився.
                head_now = str(row.get("test_head") or "")
                told = str(row.get("run_told") or "")
                if green is not True and told != head_now:
                    row["run_told"] = head_now
                    put(cid, row, "run_told")
                    if green is False:
                        b.say_conv(cid, "Зміряв повний набір у твоєму дереві сам: червоно. `%s` "
                                        "Ворота зачинені, поки прогін не стане зеленим."
                                        % str(said)[:200])
                    else:
                        b.say_conv(cid, "Не зміг зміряти прогін: %s. Невідоме не є зеленим - "
                                        "ворота лишаються зачиненими." % str(said)[:200])

                if not retired:
                    # rig-bridge-2026-09-30 s1: a fix round that came out worse than the best earlier one
                    # (more red tests, deleted tests, files outside the task) is reset to that round's commit.
                    try:
                        if b.round_regression_check(cid):
                            print("   коло гірше за краще - гілку повернуто, задача працює далі")
                            continue
                    except Exception as exc:                          # noqa: BLE001
                        print("   кола: не порівняв - %s" % str(exc)[:120])

                    # a-branch-carries-junk-and-nobody-checks (rig-bridge-2026-09-27): the same "every
                    # ending" moment as the gate above - no model call, cached per branch head the same
                    # way. A non-empty list becomes a merge condition on its own (`merge_allowed`) and is
                    # handed back to the room once per head, as one finding, through the same path the
                    # verdict card's "fix" button uses.
                    try:
                        hyg_findings, hyg_line = b.hygiene_check(cid)
                    except Exception as exc:                          # noqa: BLE001
                        hyg_findings, hyg_line = [], str(exc)[:120]
                        print("   гігієна: не зміряв - %s" % hyg_line)
                    if hyg_findings:
                        print("   гігієна гілки: %s" % hyg_line)
                        try:
                            fresh_row = b.recall_goal(cid) or row
                            b.hygiene_auto_fix(cid, fresh_row, hyg_findings)
                        except Exception as exc:                      # noqa: BLE001
                            print("   гігієна: правки не віддав - %s" % str(exc)[:120])

                    # rig-bridge-2026-09-29 (owner addendum): autofix, then validate/lint on the RESULT of
                    # it - all here, in the same ending pass as the test gate and hygiene above, only after
                    # the room's own plan is closed (never mid-turn), and BEFORE the reviewer (below) is
                    # ever started.
                    try:
                        autofix_line, _committed = b.autofix_gate_run(cid)
                        if autofix_line:
                            print("   autofix: %s" % str(autofix_line)[:140])
                    except Exception as exc:                          # noqa: BLE001
                        print("   autofix: не запустив - %s" % str(exc)[:120])
                    try:
                        val_ok, val_line = b.validate_gate_run(cid)
                        print("   validate: %s | %s" % (val_ok, str(val_line)[:100]))
                    except Exception as exc:                          # noqa: BLE001
                        print("   validate: не зміряв - %s" % str(exc)[:120])
                    try:
                        lint_line, _lint_findings = b.lint_gate_run(cid)
                        print("   lint: %s" % str(lint_line)[:100])
                    except Exception as exc:                          # noqa: BLE001
                        print("   lint: не зміряв - %s" % str(exc)[:120])
                    # rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes: a task that declares `check:` is
                    # measured by it on every new head; a red one goes back to the room once per head, with its own
                    # output. No `check:` -> (None, "") and nothing is printed or written.
                    try:
                        chk_green, chk_line = b.check_gate_run(cid)
                        if chk_line:
                            print("   перевірка задачі: %s | %s" % (chk_green, str(chk_line)[:100]))
                            fresh_chk = b.recall_goal(cid) or {}
                            if chk_green is False and fresh_chk.get("check_told") != head:
                                fresh_chk["check_told"] = head
                                put(cid, fresh_chk, "check_told")
                                b.say_conv(cid, b.check_fix_note(fresh_chk))
                            elif chk_green is None:
                                # a check that could not be measured: by the CAUSE the gate recorded (`check_cause`) - the test it names was not found
                                # (one note per head; a second head: the owner) or the rig could not run it (a notice, never a fix round)
                                print("   task check not measured: %s" % b.unmeasured_round(cid, fresh_chk, head, lambda text: b.say_conv(cid, text)))
                    except Exception as exc:                          # noqa: BLE001
                        print("   перевірка задачі: не зміряв - %s" % str(exc)[:120])
                # A refusal that was a failed measurement (the overlap read hit a connection error) or came from an older
                # record is asked again on every pass: the gate's own answer is published only once per ending otherwise.
                try:
                    b.republish_remeasurable_refusal(cid)
                except Exception as exc:                              # noqa: BLE001
                    print("   ворота: не перепитав - %s" % str(exc)[:100])
                # Усе, що зберегли помічники вище (validate, гігієна, кола правок), - у записі на диску, а `row`
                # - знімок до них. Далі читаємо свіже, інакше наступний запис знов затре їхній.
                reload_row(cid, row)

                if (not rcid and not row.get("review_ok") and head
                        and row.get("review_head") == head and int(row.get("review_rounds") or 0)):
                    print("   чекаю правок: гілка на тій самій голові %s" % head)
                    settle(cid, row, head)
                    continue
                stop_at = str(row.get("review_stop") or "")
                if stop_at and head and stop_at != head:
                    row["review_stop"] = ""
                    row["review_void"] = 0
                    put(cid, row, "review_stop", "review_void")
                    stop_at = ""
                if stop_at and not row.get("review_ok"):
                    print("   двічі без вердикту на цій голові - нового читача не ставлю")
                    settle(cid, row, head)
                    continue
                capped = "" if rcid else _revstart.rounds_capped(cid)          # the record's review rounds are spent: the owner's one card, no merge question
                if capped:
                    print("   %s" % capped)
                    settle(cid, row, head)
                    continue
                if not rcid and not row.get("review_ok"):
                    # Може вже читати той, кого поставив інший прохід: тоді другого не треба.
                    live = b.reviewer_alive(cid)
                    if live:
                        row["review_cid"] = str(live)
                        put(cid, row, "review_cid")
                        print("   рев'ювер %s уже читає - другого не ставлю" % str(live)[:8])
                        continue
                    if reviews_started() >= REVIEWS_PER_PASS:
                        # a-finished-room-commits-what-it-left: several rooms reach the ending in
                        # one pass after a salvage; each reviewer is a canvas run, and the canvas
                        # runs two at a time for everyone.
                        print("   рев'ювера поставлю наступним проходом (межа %d за %d с)"
                              % (REVIEWS_PER_PASS, REVIEW_WINDOW_S))
                        continue
                    # rig-bridge-2026-09-30 s2: a deleted/emptied test or an unlocked new dependency is
                    # found by the rig itself and goes to the worker; no reviewer round is spent on it.
                    try:
                        if b.pre_review_gate(cid):
                            print("   блокер у дифі знайдено без рев'ювера - віддано задачі")
                            continue
                    except Exception as exc:                      # noqa: BLE001
                        print("   перед рев'ю: не зміряв - %s" % str(exc)[:120])
                    # The task's own check, or the suite (`review.green_suite`), is red here: its output went to the room above
                    # (`check_fix_note`, the run note, the red-gate round), and review waits for green. `start_reviewer` refuses the same case; this `continue` keeps the
                    # pass from asking the merge question as if a reviewer had been tried.
                    red = b.red_at_head(b.recall_goal(cid) or row, head)
                    if red:
                        print("   %s" % red)
                        # A measured red gate cannot change until its input changes. We have already told the room;
                        # keep it out of the five-second scheduler until a webhook wakes it or the six-hour safety
                        # recheck finds an out-of-band head change. Otherwise the same test/validate/lint pipeline runs again
                        # after COOLDOWN on every unchanged red head.
                        settle(cid, row, head)
                        continue
                    over = _revstart.drop_review_if_subject_over(cid)      # abandoned / over: no reader, no merge question
                    if over:
                        print("   %s - no reviewer is started" % over)
                        settle(cid, row, head)
                        continue
                    slot = reserve_review()                           # taken now, under the lock, not after the start
                    if slot is None:
                        print("   рев'ювера поставлю наступним разом (межа %d за %d с)" % (REVIEWS_PER_PASS, REVIEW_WINDOW_S))
                        continue
                    rcid = None
                    try:
                        rcid = b.start_reviewer(cid, row.get("projects"), branch,
                                                row.get("title") or title)
                    finally:
                        if not rcid:
                            release_review(slot)
                    if rcid:
                        row["review_cid"] = str(rcid)
                        put(cid, row, "review_cid")
                        b.say_conv(cid, "Поставив незалежного рев'ювера на гілку `%s` - він читає "
                                        "дифф з нуля, без памʼяті про те, як його писали. Питання про "
                                        "злиття буде після нього." % branch)
                        print("   рев'ювер %s пішов читати" % str(rcid)[:8])
                    else:
                        reload_row(cid, row)
                        waiting = row.get("review_no_place") or {}
                        if time.time() - float(waiting.get("at") or 0) < 120:
                            # no place for a reader right now: the head is NOT reviewed - no merge question, no settling; the next pass retries
                            print("   рев'ювера поки нікуди ставити (%s) - голова лишається без рев'ю, повторю наступним проходом"
                                  % str(waiting.get("why") or "")[:80])
                            continue
                        print("   рев'ювера не створив, питаю без нього")
                    if rcid:
                        continue
                if rcid:
                    # rig-bridge-2026-10-03: one verdict consumer. Landing the round (verdict by rule, arbiter,
                    # review_rounds / review_models, the auto-fix loop and escalation, the card) is rigcore's
                    # `land_reviewer_verdict`, the same function the bridge's own loop calls; this pass only
                    # decides whether the reviewer has finished. It used to land verdicts itself with a
                    # hard-coded two-round hand-off, no arbiter and no review_models.
                    reading, _said = b.reviewer_verdict(rcid)
                    if reading is None:
                        # Завислий рев'ювер виглядає як робочий, тому питаємо рух, а не стан.
                        if b.reviewer_stuck(rcid):
                            print("   рев'ювер %s завис - прибираю, наступний прогін поставить нового" % str(rcid)[:8])
                            _records.pause_and_note(rcid, "goal-watch", "a hung reviewer was reaped; the next pass starts a new one")
                            row["review_cid"] = ""
                            put(cid, row, "review_cid")
                            continue
                        print("   рев'ю ще йде (%s)" % str(rcid)[:8])
                        continue
                    verdict = b.land_reviewer_verdict(rcid)
                    reload_row(cid, row)
                    if verdict is None:
                        print("   вердикт %s бере інший прохід або його ще просять інструментом" % str(rcid)[:8])
                        continue
                    if verdict != b.VERDICT_OK:
                        print("   рев'ю: %s (кола: %s)" % (verdict, row.get("review_rounds")))
                        continue
                    print("   рев'ю: приймаю (ok)")
                # Питаємо знову, якщо змінилось те, про що питали: інша голова гілки або ворота, які
                # були зачинені й відкрились. Інакше гілка, що стала придатною після відмови, лишається
                # без живого питання назавжди.
                ask_key = None
                try:
                    ask_key = b.merge_ask_key(cid, row.get("projects"), branch)
                except Exception as e:                             # noqa: BLE001
                    print("   ключ питання не порахувався:", str(e)[:70])
                if row.get("merge_asked") and (not ask_key or row.get("merge_asked_key") == ask_key):
                    print("   про злиття вже питали, чекаю відповіді")
                    settle(cid, row, head)
                    continue
                if b.ask_merge(cid, row.get("projects"), branch, row.get("title") or title):
                    row["merge_asked"] = True
                    row["merge_asked_key"] = ask_key
                    put(cid, row, "merge_asked", "merge_asked_key")
                    print("   спитала про злиття гілки %s" % branch)
                continue
            # (the dead, never-run auto-merge block that stood here is gone: goal-watch never merges, a person does)
            made = b.git_commit_task(row.get("projects"), title, cid=cid,
                                     extra="План %s закритий." % (", ".join(names) or "задачі"))
            heads = [h for _p, h, _l in made if h]
            leaked = [(p, l) for p, h, l in made if l]
            if heads or not made:
                row["committed"] = True
                put(cid, row, "committed")
            if heads:
                print("   закомічено: %s" % ", ".join(heads))
                try:
                    b.say_conv(cid, "Задача закрила план — закомітив локально: %s. Нічого не надіслано." % ", ".join(heads))
                except Exception:                                  # noqa: BLE001
                    pass
            for project, leak in leaked:
                print("   %s не закомічено: схоже на ключі %s" % (project, leak[:3]))
        continue
    if gone_room:
        continue
    fatal = b.fatal_stop(b.fetch_events(cid, limit=40))
    if fatal:
        print("%s безнадійна: %s" % (cid[:8], fatal[:70]))
        # a-finished-room-commits-what-it-left: nobody will come back to this tree.
        if status == "finished":
            commit_left_work(cid, row, "зупинилась безнадійно")
        continue
    used = int(row.get("redrives") or 0)
    seen_left = row.get("last_left")
    if seen_left is not None and left < int(seen_left):
        used = 0
        print("%s просувається: було %s, лишилось %d" % (cid[:8], seen_left, left))
    if used >= b.GOAL_REDRIVES:
        print("%s %d цілей без змін — далі дивиться людина" % (cid[:8], used))
        # a-finished-room-commits-what-it-left: "a person looks next" needs something to look at.
        if status == "finished":
            commit_left_work(cid, row, "вичерпала спроби")
        continue
    # rig-i18n-2026-09-22-a: this was a hardcoded Ukrainian literal with no DEFAULT_LANG gate - bridge.py
    # already has the identical text (word for word) behind tr("unclosed_items_note", ...) for its own
    # maybe_redrive_goal(); reuse that key through the loaded bridge module instead of duplicating it.
    note = b.tr("unclosed_items_note", b.task_objective(row) or "", chr(10) + chr(10), left)
    tree_ok, tree_why = _tree.room_tree_ready(cid, row)
    if not tree_ok:
        print("%s дерево кімнати зламане, ціль не шлю: %s" % (cid[:8], tree_why[:120]))
        continue
    # A redrive resumes a room: it continues itself, but a room that no longer holds a lane or its place needs a free
    # one (the same `may_resume` every start and resume obeys). Waiting costs no redrive.
    place_ok, place_why = b.may_resume(cid)
    if not place_ok:
        print("%s місця немає, ціль не шлю: %s" % (cid[:8], place_why[:140]))
        continue
    outcome = b.set_goal(cid, note)
    row["last_try"] = time.time()
    row["last_left"] = left
    if outcome is True:
        row["redrives"] = used + 1
        acted += 1
        print("%s ціль повернено, лишилось %d пунктів (спроба %d)" % (cid[:8], left, used + 1))
    elif outcome == "busy":
        print("%s цикл цілі вже йде" % cid[:8])
    else:
        print("%s ціль не прийнялась" % cid[:8])
    keys = ["last_try", "last_left"] + (["redrives"] if outcome is True else [])
    put(cid, row, *keys)

# rig-canvas-66 (2): overlap detector, alongside the per-room pass above - not a separate script,
# and not a lock. It only reports; it never pauses or blocks a room.
if _held[0] is not None:
    _held[0].close()
if ONLY == "pass" or (not ONLY and _shared):
    try:
        check_overlaps()
    except Exception as e:                                          # noqa: BLE001
        print("перетин:", str(e)[:120])

# Черга перебирається щопрогону: місце звільняється не лише злиттям, а й будь-яким завершенням задачі.
    try:
        start_next_queued()
    except Exception as e:                                         # noqa: BLE001
        print("черга:", str(e)[:120])

print("повернуто цілей:", acted)
