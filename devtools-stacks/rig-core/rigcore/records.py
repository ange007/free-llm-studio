"""`rigcore.records` - the goal record, tags mirror, stages, plans, bindings and the card store
(design section 3.1, docs/research/2026-09-29-rig-core-module-design.md, step 08). The `bindings`
STATE key is reached only through this module from here on (design 3.3)."""
import contextlib
import copy
import functools
import json
import os
import re
import threading
import time
from datetime import datetime

import requests

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.basepinstore as _basepinstore
import rigcore.common.cardkey as _cardkey
import rigcore.common.config as _config
import rigcore.common.diskcache as _diskcache
import rigcore.common.filestore as _fs
import rigcore.common.waits as _waits
import rigcore.common.mailbox as _mailbox
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.common.projectkind as _projectkind
import rigcore.common.settings as _settings
import rigcore.common.state as _state
import rigcore.common.text as _text
from rigcore import topics as _topics


def _bindings_of(key):
    """The map a key lives in: STATE["rooms"] for `room:<cid>`, STATE["bindings"] for a chat or topic."""
    return _state.STATE.get("rooms") if _canvas.is_room_key(key) else _state.STATE.get("bindings")


def binding_tools(key):
    b = (_bindings_of(key) or {}).get(key) or {}
    # No explicit choice: let the caller decide from the project shape rather than defaulting to everything.
    return b.get("tools") or ""


def set_binding_tools(key, name):
    with _state.LOCK:
        b = (_bindings_of(key) or {}).get(key)
        if b is not None:
            b["tools"] = name
            _state.save_state(_state.STATE)


def _forget_tally(row):
    row.pop("gone_404", None)
    row.pop("gone_404_at", None)


def retire_gone_record(cid, error):
    """Count a 404 against one goal record, and set the record aside once the canvas has said so thrice.

    Measured 2026-09-21: four records left behind by the container recreation of 2026-09-16 18:00 were
    still being polled five days later - 3,696 requests each, 14,784 together, ~30% of every line in
    the canvas log. `active_tasks()` swallowed each 404 and kept the record, so nothing ever stopped
    asking, and `reap` could not tell the resulting empty room list from a canvas that did not answer.

    rig-bridge-2026-09-21 (second look, with the poller finally identified): the tally used to live in
    `_GONE_404`, a module global, and that is why this never fired. The process that actually walks
    these records is not the bridge - it is `goal-watch.py`, and `goal-watch.service` is
    `docker exec studio-bridge python3 -u /data/tools/goal-watch.py`, a *new process every five
    minutes* that exits when it is done. Its tally was therefore always 1, GONE_404_LIMIT was
    unreachable by construction, and a restart of `studio-bridge` looked like a cure only because the
    observation window was shorter than the timer's interval. A counter for an event that happens
    once per process belongs in the record, beside what it counts - and, unlike a module global, it
    is still there after a restart.
    """
    path = goal_path(cid)
    row = recall_goal(cid)
    if row is None:
        return False                    # no record - nothing to retire
    # a-gone-room-keeps-its-record-until-asked: a deleted room whose branch carries work is being led
    # through its ending by goal-watch (`ending_open`); the record is that ending's only memory and
    # the merge card's only way back to the branch. Kept until the owner has been asked, or merged.
    if row.get("ending_open") and not row.get("merge_asked") and not _mergetruth.is_merged(row):
        return False
    now = time.time()
    if "404" not in str(error):
        # some other failure says something about the canvas, not the record
        if row.get("gone_404") is not None:
            update_goal(cid, _forget_tally, light=True)
        return False
    last = float(row.get("gone_404_at") or 0)
    if last and now - last < _config.GONE_404_SPACING:
        return False                    # the same refusal seen twice in a minute is one refusal
    count = int(row.get("gone_404") or 0) + 1
    row["gone_404"] = count
    row["gone_404_at"] = now
    update_goal(cid, lambda r: r.update(gone_404=count, gone_404_at=now), light=True)
    if count < _config.GONE_404_LIMIT:
        _common.log("goal", str(cid)[:8],
            "канва не знає цю розмову (%d з %d) - перевірю ще" % (count, _config.GONE_404_LIMIT))
        return False
    try:
        with goal_lock(cid):
            _fs.move(path, os.path.dirname(path), os.path.basename(path) + ".gone")
    except (OSError, TimeoutError):
        return False
    _common.log("goal", str(cid)[:8],
        "канва не знає цю розмову %d рази поспіль - запис відставлено (гілка %s ціла)"
        % (_config.GONE_404_LIMIT, row.get("branch") or "?"))
    return True


def clear_gone_tally(cid):
    """The canvas answered about this room, so whatever refusals were counted against it are void.

    *Consecutive* is the whole point of the tally, and only a reset makes it mean that. Measured
    2026-09-21 on the live canvas: `ec726fc7` collected 12 stray 404s in 3.5 h among 193 answers -
    a server busy with something else, not a room that is gone. Without this, three of those spread
    far enough apart would retire the record of a room that is working.
    """
    row = recall_goal(cid)
    if not row or row.get("gone_404") is None:
        return False
    update_goal(cid, _forget_tally, light=True)
    return True


def sweep_gone_records():
    """Drop the records of rooms the canvas no longer knows, without waiting for a restart.

    What was actually happening, measured 2026-09-21 on 109 and then isolated by experiment:

      * `agent-canvas` answered 404 to `GET /api/conversations/<id>` for four conversations that no
        longer exist - `5ff61f5c`, `6f21908a`, `93547f2e`, `e69814ca` - for five days, about 30% of
        every line in its log; 141 refusals each in the 3.5 h still in the log on 2026-09-21, against
        zero 200s, while every live room in the same window answered 200.
      * The asker was never a list in this process's memory. It is `goal-watch.py`, started by
        `goal-watch.timer` every five minutes as `docker exec studio-bridge ...` - which is why the
        requests come from the bridge's container address and why a restart of `studio-bridge` looked
        like a cure: the observation window was three minutes and the timer's interval is five.
        Proven by stopping that timer for 12 min 50 s on 2026-09-21 20:41-20:54 UTC: requests for
        those four ids in the window - **zero**, against the ~13 the same window normally holds; and
        770 one-second samples of `ps` inside the container found no `goal-watch` process at all.
      * It never let them go because a record with a `branch` that is not `merged` is deliberately
        exempt from its cleanup ("тримає гілку - не чіпаю"), and all four hold one. That exemption is
        right about the branch and wrong about the polling: a branch is a git ref, it does not need
        anyone to keep asking the canvas about a conversation that no longer exists.

    So the record is set aside - renamed, not deleted, so the branch it names stays readable - and
    every walker of `*.goal.json` (this file's own `active_tasks`, `follow_reviewers`,
    `collect_reviewer_verdicts`, and `goal-watch.py`) stops seeing it in the same instant.

    Two guards, because retiring a record of live work would cost more than the polling does:
      * three refusals at least `GONE_404_SPACING` apart, counted in the record itself, so no single
        canvas restart can supply them all;
      * nothing is retired in a sweep where the canvas recognised *no* record at all - that describes
        the canvas, not the records. The same rule `claim_stale()` and `room_silence()` keep.
    """
    now = time.time()
    if now < _SWEEP_DUE[0]:
        return 0
    _SWEEP_DUE[0] = now + _config.RECORD_SWEEP_SECONDS
    names = list(goal_ids())
    if not names:
        return 0
    answered, refused = 0, []
    for cid in names:
        try:
            _canvas.oh_get("/conversations/" + cid)
        except Exception as error:                               # noqa: BLE001
            if "404" in str(error):
                refused.append((cid, error))
            else:
                _common.log("записи:", "%s: %s" % (cid[:8], str(error)[:90]))
            continue
        answered += 1
        clear_gone_tally(cid)
    if refused and not answered:
        _common.log("записи:", "канва не впізнала жодного з %d записів - це про неї, нічого не відставляю"
            % len(refused))
        return 0
    retired = 0
    for cid, error in refused:
        try:
            if retire_gone_record(cid, error):
                retired += 1
        except Exception as e:                                   # noqa: BLE001
            _common.log("записи:", "%s відставити не вийшло: %s" % (cid[:8], str(e)[:90]))
    if refused:
        _common.log("записи:", "%d із %d розмов канва не знає, відставлено %d"
            % (len(refused), len(names), retired))
    return retired


def worktree_here(path):
    """The path to a tree in the form in which both canvas and the sandbox will open it."""
    text = str(path or "")
    for was in WORKTREE_ROOT_WAS:
        if text == was or text.startswith(was + "/"):
            return _config.WORKTREE_ROOT + text[len(was):]
    return text


# rig-bridge-45: the counterpart of worktree_here, for the other direction. A linked tree is bound to
# its repository by two absolute paths and git matches them as strings, so anything that addresses a
# registration - `git worktree remove`, and the repository behind its `-C` - must spell both in the
# same terms the registration was written in: CANON_ROOT, which is the one name the application host,
# devtools and the canvas all know the directory by. `/workspace` is a mount rather than a symlink,
# so realpath does not reconcile the two spellings and every such call used to fail.
def worktree_on_host(path):
    """A tree in the spelling git recorded it under: CANON_ROOT, never WORKTREE_ROOT."""
    text = worktree_here(path)
    if text.startswith(_config.WORKTREE_ROOT):
        return _config.CANON_ROOT + "/.worktrees" + text[len(_config.WORKTREE_ROOT):]
    return text


def project_on_host(project):
    """A project's repository by that same name - the half that `git -C` has to match.

    Measured 2026-09-13 in the canvas container, with the target path already correct:
    `git -C /workspace/vicus worktree remove --force <CANON_ROOT>/.worktrees/<...>/vicus` answers
    "does not point back to '.git/worktrees/vicus'", because the tree's back-pointer resolves to the
    CANON_ROOT repository and git compares that string with the one it was handed.
    """
    return "%s/%s" % (_config.CANON_ROOT, str(project or "").strip("/"))


# rig-bridge-43: a room's checkout of a project sits at `<tree root>/<the project's LAST path
# segment>` - that one directory name is what `git worktree add` was handed. Several places built it
# as `<tree root>/<project>` instead, which for any project whose name holds a slash (`components/*`,
# `libs/*`) invents a segment and names a directory that was never created. The rule lives here now,
# so that the next place that needs it does not have to restate it.
def tree_leaf(project):
    """The one directory name a room's checkout of `project` occupies inside its own tree."""
    return str(project or "").strip("/").rsplit("/", 1)[-1]


def tree_checkout(root, project):
    """A room's checkout of `project` under its tree root: `<root>/<leaf>`, never `<root>/<project>`."""
    base = str(root or "").rstrip("/")
    leaf = tree_leaf(project)
    if not base or not leaf:
        return base
    return "%s/%s" % (base, leaf)


# rig-canvas-25: worktree_make/worktree_settle/project_has_git and the WORKTREE_TASKS
# rollout flag they were gated behind are gone - see this file's own patch docstring
# (rig/.scratch or the commit message) for why removing them was already safe in production.
# WORKTREE_ROOT, WORKTREE_ROOT_WAS and worktree_here (just above) stay: worktree_rebase_to_local
# below still needs WORKTREE_ROOT for the native tree's own host-path translation, and
# worktree_brief/task_home/drop_empty_branch/is_project_root still read or reference them for
# reasons unrelated to the fallback this removes.
def parent_working_dir(parent):
    """The working directory of the parent conversation, or None."""
    if not parent:
        return None
    try:
        info = _canvas.oh_get("/conversations/" + str(parent)) or {}
        return ((info.get("workspace") or {}).get("working_dir")) or None
    except Exception:                                            # noqa: BLE001
        return None


def map_notes_state(projects):
    """Hashes of the hand-written map sections for these projects, as published on the host."""
    try:
        with open(_config.NOTES_FILE, encoding="utf-8") as fh:
            published = json.load(fh) or {}
    except (OSError, ValueError):
        return ""
    parts = []
    for name in projects or []:
        info = published.get(name) or {}
        if info.get("hash"):
            parts.append("%s:%s" % (name, info["hash"]))
    return ",".join(sorted(parts))


def remember_map_notes(key, projects):
    """Record the state at the start, so «did anything get written» has an answer later."""
    if _stage(key).get("notes_at_start"):
        return
    _set_stage(key, notes_at_start=map_notes_state(projects) or "-")


def published_facts(name):
    """What the host publishes about a project: note hash, build freshness."""
    try:
        with open(_config.NOTES_FILE, encoding="utf-8") as fh:
            return (json.load(fh) or {}).get(name) or {}
    except (OSError, ValueError):
        return {}


def save_trajectory(cid, path=None):
    """Dump a conversation's whole trajectory as one file — for analysis, not for reading in the chat."""
    target = path or ("/data/trajectories/%s.json" % cid[:8])
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        r = _canvas.request("get", "/file/download-trajectory/%s" % _canvas.events_target(cid), timeout=120)
        if r.status_code >= 400:
            _common.log("траєкторія:", "%s %s" % (r.status_code, r.text[:120]))
            return None
        _fs.atomic_write(target, r.content)
        return target
    except Exception as e:                                        # noqa: BLE001
        _common.log("траєкторія:", str(e)[:140])
        return None


def _stage_cid(key):
    """The conversation this binding is watching, if any — the ledger belongs to it, not to the topic."""
    return ((_bindings_of(key) or {}).get(key) or {}).get("conversation_id")


def _stage(key):
    """What has already been said to this conversation.

    Keyed by conversation rather than by binding: a topic deleted and recreated (or a binding pruned as stale) used to
    reset this record, and every nudge then repeated itself into the chat. The advice is about the conversation.
    """
    cid = _stage_cid(key)
    if cid:
        return ((_state.STATE.get("stage_by_conv") or {}).get(str(cid)) or {})
    return ((_bindings_of(key) or {}).get(key) or {}).get("stage") or {}


def _set_stage(key, **kw):
    cid = _stage_cid(key)
    with _state.LOCK:
        if cid:
            store = _state.STATE.setdefault("stage_by_conv", {})
            st = dict(store.get(str(cid)) or {})
            st.update(kw)
            store[str(cid)] = st
            _state.save_state(_state.STATE)
            return
        b = (_bindings_of(key) or {}).get(key)
        if b is not None:
            st = dict(b.get("stage") or {})
            st.update(kw)
            b["stage"] = st
            _state.save_state(_state.STATE)


def clear_stage(key):
    """A new task starts the ladder over — otherwise it only ever helps with the first one."""
    cid = _stage_cid(key)
    with _state.LOCK:
        if cid:
            # A new task starts the ladder from zero — so does the conversation's log.
            (_state.STATE.setdefault("stage_by_conv", {})).pop(str(cid), None)
            _state.save_state(_state.STATE)

        b = (_bindings_of(key) or {}).get(key)
        if b is not None and b.pop("stage", None) is not None:
            _state.save_state(_state.STATE)


def looks_like_plan(text):
    """Did the agent actually produce a plan, or was this just conversation?

    Guards the first rung: a question answered on the `plan` tier should not be nagged to write a
    PLAN.md. Wants either real structure (several list or heading lines) or the vocabulary of planning.
    """
    text = text or ""
    if len(text) < 300:
        return False
    listed = [ln for ln in text.splitlines()
              if re.match(r"\s*(?:\d+[).]|[-*•]|#{1,4}\s)", ln)]
    if len(listed) >= 3:
        return True
    return bool(re.search(r"(?i)(план|plan|phase|фаза|крок |step |етап)", text))


def saved_plan_items(cid, key):
    """How many concrete items the plan already has: tracker first, then `- [ ]` in a plan file."""
    try:
        items = tasks_of_last_tracker(cid)
    except Exception:
        items = []
    if items:
        return len(items)
    try:
        for path in plan_paths(cid, key)[:8]:
            text, _ = read_file(cid, path)
            if text:
                boxes = checkbox_lines(text)
                if boxes:
                    return len(boxes)
    except Exception as e:
        _common.log("plan items:", str(e)[:120])
    return 0


def tasks_of_last_tracker(cid, with_stamp=False):
    """Cached for 45 s: the list of tasks does not change between two ticks of the poller."""
    return _common.cached("tracker:%s:%s" % (cid, with_stamp), 45,
                  lambda: _tasks_of_last_tracker_uncached(cid, with_stamp))


def _tasks_of_last_tracker_uncached(cid, with_stamp=False):
    """(mark, title) pairs from the newest task_tracker action, optionally with when it happened.

    The timestamp matters: the tracker outlives individual requests, so «has open items» is not the same as
    «the thing just asked for is unfinished». Only a list touched after the user's last instruction can say
    anything about that instruction.
    """
    items, stamp = [], ""
    # A fresh list is almost always among the last actions; the wide scan stays as a fallback.
    for e in _canvas.fetch_events(cid, kinds=["ActionEvent"], limit=120):
        found = _canvas.tasks_of_event(e)
        if found:
            items, stamp = found, str(e.get("timestamp") or "")
    return (items, stamp) if with_stamp else items


def binding_projects(key):
    b = (_bindings_of(key) or {}).get(key) or {}
    return b.get("projects") or []


def set_binding_projects(key, projects):
    with _state.LOCK:
        b = (_bindings_of(key) or {}).get(key)
        if b is not None:
            b["projects"] = projects
            _state.save_state(_state.STATE)


def binding_tier(key):
    b = (_bindings_of(key) or {}).get(key) or {}
    return b.get("tier")


def set_binding_tier(key, name):
    with _state.LOCK:
        b = (_bindings_of(key) or {}).get(key)
        if b is not None:
            b["tier"] = name
            _state.save_state(_state.STATE)
    # a pin overrides whatever the loop ladder was going to restore
    (_state.STATE.get("escalations") or {}).pop(key, None)


def decision_result(cid, payload, state, text, results=None):
    """The outcome for the panel: reviews/<cid>.decision.result - not *.json, which take_reviews reads. `card_key` is the card's state the
    outcome was given in (`common.cardkey`): the panel shows a refusal on the card until the card's state moves on (`panel.decisions`)."""
    try:
        card_key = _cardkey.of(recall_goal(cid))
    except Exception:                                            # noqa: BLE001 - an unread record shows the refusal for its fresh hours
        card_key = None
    body = {"cid": cid, "id": str((payload or {}).get("id") or ""), "action": (payload or {}).get("action"),
            "state": state, "text": text, "at": datetime.utcnow().isoformat() + "Z", "card_key": card_key,
            "results": [[str(p), str(s), str(d)[:300]] for p, s, d in (results or [])]}
    try:
        _fs.write_json(os.path.join(_config.REVIEW_DIR, "%s.decision.result" % cid), body, keep=False,
                       ensure_ascii=False)
    except Exception as e:                                       # noqa: BLE001
        _common.log("рішення:", "%s: результат для панелі не записався - %s" % (str(cid)[:8], str(e)[:100]))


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


def set_goal(cid, objective, iterations=None):
    """Give a conversation a goal with a reserve of steps.

    Returns True, "busy" if the goal loop is already running, or False on any other refusal. The difference
    matters: a 409 means the work is in progress and must not be pushed — `finished` is a state of a turn, not of a task.
    """
    try:
        _canvas.oh_post("/conversations/%s/goal" % cid,
                {"objective": objective, "max_iterations": int(iterations or _config.GOAL_ITERATIONS)})
        return True
    except Exception as e:                                        # noqa: BLE001
        text = str(e)
        if "already running" in text or "409" in text:
            return "busy"
        _common.log("ціль:", text[:140])
        return False


GOAL_LOCK_WAIT = 60.0          # seconds a writer waits for another writer of the same record


def goal_path(cid, snap_dir=None):
    return os.path.join(snap_dir if snap_dir is not None else _config.SNAP_DIR, str(cid) + ".goal.json")


def goal_lock(cid, wait=None):
    """The one per-record lock every writer of `<cid>.goal.json` takes (`filestore.path_lock`, flock on
    `<cid>.goal.json.lock`; re-entrant per thread, shared by the bridge and goal-watch through the file).

    rig-bridge-2026-10-03: goal-watch read a record, called helpers that saved it, then wrote its own stale
    copy back over theirs. A read-modify-write is only safe when the read and the write sit under the same
    lock, so `update_goal` and `save_goal` hold this across both. A lock that cannot be had in `wait` seconds
    raises TimeoutError rather than writing unlocked.
    """
    return _fs.path_lock(goal_path(cid), GOAL_LOCK_WAIT if wait is None else wait)


_GOAL_SEEN = {}                # (cid, thread) -> the record as this thread last read or wrote it
_GONE = object()


def _seen_put(cid, row):
    if len(_GOAL_SEEN) > 2000:
        _GOAL_SEEN.clear()
    _GOAL_SEEN[(str(cid), threading.get_ident())] = copy.deepcopy(row)


def _goal_file(cid, remember=True):
    """(row, status) of the record file itself, with no tags fallback. A damaged file is kept aside by the read."""
    row, status = _fs.read_status(goal_path(cid), None, dict)
    if status == "ok" and remember:
        _seen_put(cid, row)
    return row, status


def _put_goal(cid, row):
    with goal_lock(cid):
        _fs.write_json(goal_path(cid), row, ensure_ascii=False)
    _seen_put(cid, row)


def _merge_goal(cid, mine, disk):
    """`mine` (a copy the caller read earlier and changed) over `disk` (what is there now): a field the caller did
    not touch since its read keeps the disk's value, so another writer's change in between is not undone."""
    base = _GOAL_SEEN.get((str(cid), threading.get_ident()))
    if base is None or not disk:
        return mine
    out = dict(disk)
    for key in set(mine) | set(base):
        if mine.get(key, _GONE) != base.get(key, _GONE):
            if key in mine:
                out[key] = mine[key]
            else:
                out.pop(key, None)
    return out


def peek_goal(cid, snap_dir=None):
    """The record file of one room as a dict, or None: a read-only look for a host script. No tags fallback (that is
    `recall_goal`'s, and it calls the canvas), and nothing is written."""
    path = goal_path(cid, snap_dir)
    row, status = _fs.read_status(path, None, dict)
    return row if status == "ok" else None


def discard_unstarted_goal(cid):
    """Remove the record of a room that was dropped before its first model call (`dispatch.drop_unstarted_room`: no key could be minted for it). Its
    lineage was written before the create; a room that never ran is no room of any run, and a record left behind would read as a keyless room. Called only
    once the canvas confirmed the room's delete; under the record's lock (`goal_lock`), so no writer puts it back half-way."""
    with goal_lock(cid):
        _fs.discard(goal_path(cid))


def close_unstarted_goal(cid, why):
    """Mark closed the record of a room that was refused before its first model call and that the canvas did not confirm deleted
    (`dispatch.drop_unstarted_room`): it may still exist there, idle - nothing resumes a closed room (`places.ended_reason`), and its record stays for the
    ledger to see. Under `goal_lock` (`update_goal`). Never makes a canvas call (`light`)."""
    now = time.time()
    return update_goal(cid, lambda row: row.update({"closed": "true", "closed_at": now, "unstarted": str(why or "")[:200]}) or row, light=True)


def move_unstarted_goal(old, new):
    """The record written under `old` before a create (the lineage, `dispatch.start_conversation`) moved to `new`, the id the canvas created the room under (a
    native-tree create retried under a fresh id, `dispatch._create_room`): merged into `new` (a field already written there wins), then `old` discarded - under
    both records' locks. The row as written under `new`, None when there was nothing to move or the write failed. Never makes a canvas call."""
    if not old or not new or str(old) == str(new):
        return None
    try:
        return _move_unstarted_goal(old, new)
    except TimeoutError as error:                                  # the old record's lock was not had: it is the lineage this same call just wrote, no other writer holds it
        _common.log("goal:", "%s: the record lock was not had (%s), moving without it" % (str(old)[:8], str(error)[:80]))
    except Exception as error:                                     # noqa: BLE001 - a move that failed never aborts the start that called it
        _common.log("goal:", "%s: the record was not moved: %s" % (str(old)[:8], str(error)[:120]))
        return None
    try:
        return _move_unstarted_goal(old, new, locked=False)
    except Exception as error:                                     # noqa: BLE001
        _common.log("goal:", "%s: the record was not moved: %s" % (str(old)[:8], str(error)[:120]))
        return None


def _move_unstarted_goal(old, new, locked=True):
    with (goal_lock(old) if locked else contextlib.nullcontext()):
        row, status = _goal_file(old, remember=False)
        if status != "ok" or not row:
            return None
        moved = update_goal(new, lambda fresh: dict(row, **fresh), light=True)
        if moved is not None:
            _fs.discard(goal_path(old))
    return moved


def peek_retired(cid, snap_dir=None):
    """The record of a room the canvas no longer knows (`<cid>.goal.json.gone`, set aside by `retire_gone_record`), or None: a read-only
    look. A room that ended is retired while its heirs and its merge still ask what it was judged to be."""
    row, status = _fs.read_status(goal_path(cid, snap_dir) + ".gone", None, dict)
    return row if status == "ok" else None


def goal_ids(snap_dir=None, prefix=""):
    """The ids of the goal records that exist (names only, nothing is read), in name order; with `prefix`, only those
    starting with it. For the walker that needs the ids and not the rows; `iter_goals` is the one that reads."""
    try:
        names = sorted(os.listdir(snap_dir if snap_dir is not None else _config.SNAP_DIR))
    except OSError:
        return
    for name in names:
        if name.endswith(".goal.json") and name.startswith(prefix):
            yield name[: -len(".goal.json")]


def iter_goals(snap_dir=None):
    """`(cid, row)` for every goal record in `snap_dir` (default: the bridge's), in name order: the one directory
    walk. A record that cannot be read is skipped (the read keeps a copy aside); nothing is written."""
    for cid, row in _fs.iter_json(snap_dir if snap_dir is not None else _config.SNAP_DIR, ".goal.json"):
        _seen_put(cid, row)                 # so a save of this row later keeps what another writer adds meanwhile
        yield cid, row


def goal_records(snap_dir=None):
    """`{cid: [row, ...]}` - the goal records of `snap_dir` and their retired twins, in name order, one entry per file, so a cid
    holding both keeps both. The strict walk for a reader that must not miss a room (`panel.basecensus`' census): unlike
    `goal_ids` and `iter_goals`, an unlistable directory and a record that is unreadable or corrupt each raise an OSError; a
    file that vanished between the list and the read is simply not there."""
    try:
        names = sorted(os.listdir(snap_dir if snap_dir is not None else _config.SNAP_DIR))
    except OSError as error:
        raise OSError("cannot list the goal records (%s)" % (str(error)[:80],)) from None
    out = {}
    for name in names:
        retired = name.endswith(".goal.json.gone")
        if not retired and not name.endswith(".goal.json"):
            continue                                    # a lock, a claim, a copy kept aside: not a record
        cid = name[: -len(".goal.json.gone" if retired else ".goal.json")]
        if not cid:
            continue
        row, status = _fs.read_status(goal_path(cid, snap_dir) + (".gone" if retired else ""), None, dict)
        if status == "missing":
            continue
        if status != "ok" or not isinstance(row, dict):
            raise OSError("cannot read the goal record of %s" % (cid[:24],))
        out.setdefault(cid, []).append(row)
    return out


def update_goal(cid, fn, light=False):
    """Read the record fresh, apply `fn(row)`, write it atomically - all under `goal_lock`.

    `fn` mutates the dict it is given (or returns a replacement). Returns the row as written, or None when the
    write failed (logged, never swallowed silently). A record that is there but unreadable is left as it is
    (the read keeps a copy aside): nothing is written over it. `light` means no tags in (a missing record starts
    empty) and no tags out: for counters that must not make a canvas call.
    """
    try:
        with goal_lock(cid):
            row, status = _goal_file(cid, remember=False)
            if status in ("corrupt", "unreadable"):
                raise ValueError("запис %s, лишив як є" % status)
            row = row or ({} if light else (recall_goal(cid) or {}))
            out = fn(row)
            if out is None:
                out = row
            if not light and not out.get("created"):
                out["created"] = datetime.utcnow().isoformat() + "Z"
            _put_goal(cid, out)
    except Exception as e:                                        # noqa: BLE001
        _common.log("ціль:", "%s: запис не змінено: %s" % (str(cid)[:8], str(e)[:120]))
        return None
    if not light:
        try:
            tags_mirror(cid, out)
        except Exception:                                         # noqa: BLE001
            pass
    return out


def mark_step(cid, kind, ttl_s=None):
    """Stamp the room's goal record with a rig step now running on its branch: `rig_step[kind] = {"at", "until"}`. One key per kind,
    so a measurement ending does not erase a merge still running. `until` is the step's own bound (`ttl_s`: its timeout plus a
    margin; `places.STEP_FLIGHT_S` when not given): a stamp past it is a step that died with its process.
    `places.step_in_flight` reads it: such a room keeps its project's place.

    Only a room that has a record is stamped (one is rebuilt from the room's tags when the file is gone, as every reader does):
    a record this call invented would hold only the stamp, and a file that exists keeps `recall_goal` from reading the tags."""
    if not cid:
        return
    if _goal_file(cid, remember=False)[1] == "missing" and not recall_goal(cid):
        return
    now = time.time()
    until = now + float(ttl_s if ttl_s else _places.STEP_FLIGHT_S)

    def put(row):
        steps = row.get("rig_step")
        steps = dict(steps) if isinstance(steps, dict) else {}
        steps[kind] = {"at": now, "until": until}
        row["rig_step"] = steps
    update_goal(cid, put, light=True)


def end_step(cid, kind):
    """Clear one kind of rig step from the room's goal record, leaving the other kinds. Writes nothing when there is no stamp."""
    if not cid or _goal_file(cid, remember=False)[1] != "ok":
        return

    def clear(row):
        steps = row.get("rig_step")
        if isinstance(steps, dict) and kind in steps:
            steps = {k: v for k, v in steps.items() if k != kind}
            if steps:
                row["rig_step"] = steps
            else:
                row.pop("rig_step", None)
    update_goal(cid, clear, light=True)


@contextlib.contextmanager
def stepping(cid, kind, ttl_s=None):
    """`with stepping(cid, "measurement", ttl_s): ...` - the room carries the `kind` stamp while the block runs, and loses it however
    the block ends. A stamp that cannot be written never stops the step."""
    try:
        mark_step(cid, kind, ttl_s)
    except Exception:                                             # noqa: BLE001
        pass
    try:
        yield
    finally:
        try:
            end_step(cid, kind)
        except Exception:                                         # noqa: BLE001
            pass


def rig_step(kind, ttl_s=None):
    """Decorator for a rig step whose first argument is the room's cid: `stepping` around the call."""
    def wrap(fn):
        @functools.wraps(fn)
        def run(cid, *args, **kwargs):
            with stepping(cid, kind, ttl_s):
                return fn(cid, *args, **kwargs)
        return run
    return wrap


def tag_fit(value):
    """A tag value the canvas will accept, marked when it had to be cut.

    Cut rather than dropped, the same trade `review-server`'s `tag_fit()` makes: the untruncated text
    is still in the room's own event log, and a shortened note beside a surviving enum is worth more
    than a 422 that throws the whole tag map away.
    """
    raw = str(value)
    return raw if len(raw) <= TAG_VALUE_MAX else raw[:TAG_VALUE_MAX - 1] + "…"


def tags_mirror(cid, row):
    """Duplicate the essentials into the conversation's tags. Returns whether anything was really written."""
    want = {}
    for field, key in TAG_FIELDS:
        val = (row or {}).get(field)
        if val in (None, "", [], {}):
            continue
        want[key] = tag_fit(val)
    apps = row_projects(row)
    if apps:
        want["projects"] = ",".join(apps)
    if (row or {}).get("worktree"):
        want["worktreekey"] = str(cid)[:8]
    if not want:
        return False
    try:
        # The tags are set as a whole map, so we read the existing ones first: otherwise every mirroring wipes
        # what was written once at creation and is never refreshed by anybody.
        now = ((_canvas.oh_get("/conversations/" + str(cid)) or {}).get("tags") or {})
        merged = dict(now)
        merged.update(want)
        if merged == now or _TAGS_SEEN.get(str(cid)) == merged:
            _TAGS_SEEN[str(cid)] = merged
            return False
        _canvas.oh_patch("/conversations/" + str(cid), {"tags": merged})
        _TAGS_SEEN[str(cid)] = merged
        return True
    except Exception as e:                                        # noqa: BLE001
        _common.log("теґи:", "%s не записались: %s" % (str(cid)[:8], str(e)[:90]))
        return False


def tags_recall(cid):
    """The essentials about a task in the server's words. Empty means it does not know."""
    try:
        info = _canvas.oh_get("/conversations/" + str(cid)) or {}
    except Exception:                                             # noqa: BLE001
        return {}
    tags = info.get("tags") or {}
    if not isinstance(tags, dict) or not tags:
        return {}
    row = {}
    for field, key in TAG_FIELDS:
        if key not in tags:
            continue
        val = tags[key]
        if field in ("review_ok", "test_green", "merged", "merged_git", "merge_ok", "carried_ok"):
            row[field] = str(val).lower() in ("true", "1", "yes")
        elif field in ("review_rounds", "auto_fix_rounds"):
            row[field] = int(val) if str(val).isdigit() else 0
        else:
            row[field] = val
    said = tags.get("projects")
    if said:
        row["projects"] = [p for p in str(said).split(",") if p]
    # a-finished-room-commits-what-it-left: a panel room names its directory as `workdir`
    # (`<tree>/<leaf>`); the record keeps the tree's root, as save_goal does for the bridge's own rooms.
    workdir = str(tags.get("workdir") or "").rstrip("/")
    if not row.get("worktree") and workdir.startswith(_config.WORKTREE_ROOT.rstrip("/") + "/"):
        row["worktree"] = workdir.rsplit("/", 1)[0]
    if not row.get("title") and tags.get("task"):
        row["title"] = str(tags.get("task"))
    return row


def save_goal(cid, row):
    """Write the memory of a goal. An impoverished record does not wipe a full one.

    Every place of writing does `recall_goal(cid) or {}`, so one failed read turns into an empty dictionary that is
    then honestly saved over the real one. Hence: if the new record holds almost nothing and the disk holds a lot,
    we merge rather than replace. A deliberate removal of a field works just as well: a real record has a dozen
    fields, so it does not look impoverished.

    The read happens under the same lock as the write, and a full row is merged over what is on disk: a field the
    caller did not change since it read the record keeps the value another writer put there meanwhile (the caller's
    own dict is brought up to date in place). A record that is there but unreadable is never replaced by an
    impoverished row.
    """
    try:
        fresh = dict(row or {})
        with goal_lock(cid):
            disk, status = _goal_file(cid, remember=False)
            if status in ("corrupt", "unreadable") and len(fresh) < 3:
                raise ValueError("запис %s (копія поряд), а нових полів лише %d - не заміняю" % (status, len(fresh)))
            if status == "missing" and (len(fresh) < 3 or not fresh.get("created")):
                disk = recall_goal(cid)                 # the essentials from the room's tags
            disk = disk or {}
            if len(fresh) < 3 and len(disk) > len(fresh):
                merged = dict(disk)
                merged.update(fresh)
                _common.log("ціль:", "%s: запис із %d полів поверх %d - злив, не замінив"
                    % (str(cid)[:8], len(fresh), len(disk)))
                fresh = merged
            else:
                fresh = _merge_goal(cid, fresh, disk)
            # rig-panel-2026-09-29-the-tasks-page-names-an-older-attempt-as-the-latest: `created` is
            # stamped once, here, and never moves again on any later save of this same cid - unlike the
            # file's own ctime/mtime, which a write to an *older*, superseded attempt (a notice, a
            # supersede mark) can bump past a genuinely newer room's own timestamps. `latest_attempt()`
            # below is this field's one reader that matters for ordering attempts of the same task.
            if not fresh.get("created"):
                fresh["created"] = disk.get("created") or (datetime.utcnow().isoformat() + "Z")
            _put_goal(cid, fresh)
        if isinstance(row, dict) and row is not fresh:
            row.clear()
            row.update(fresh)
    except Exception as e:                                        # noqa: BLE001
        _common.log("ціль:", str(e)[:120])
        return
    try:
        tags_mirror(cid, fresh)
    except Exception:                                             # noqa: BLE001
        pass


def latest_attempt(task, snap_dir=None):
    """Among every still-open goal record for `task` (not merged, not parked, not a review room, not
    marked `superseded_by` another) the one to treat as the task's current attempt: the record with
    the latest `created`. Falls back to the record file's own ctime when `created` is missing (a
    record saved before this field existed) - worse only in the same way every caller's own answer
    already was before this function existed, never worse than that.

    `snap_dir` lets a host process (the panel, not HOST_SAFE-clean enough to trust `_config.SNAP_DIR`'s
    own `RUN_SNAP_DIR` env var, which review-server does not set) pass its own goal-records directory
    explicitly; defaults to `_config.SNAP_DIR` for every in-container caller.

    rig-panel-2026-09-29-the-tasks-page-names-an-older-attempt-as-the-latest: `gate`'s own
    `sweep_stale_runs`, `automerge`'s own siblings and the panel's own `_reidentify_to_latest_
    attempt`/`_latest_open_attempt_cid` each answered "which attempt is latest" separately -
    `foundation-i18n-15` (the panel named the older `15b65f2a` over `dff94626`, both ranked by file
    mtime) and `kontrl-tariff-34` (`sweep_stale_runs` re-gated the older `16e641ba`, whose worktree
    had already lost the branch, instead of the escalation room `aa43442d` that actually held it).
    This is a *different* question from `pick_recommended_attempt()`'s own mergeable-then-reviewed-
    then-healthy-tree rule (review-server) - "which attempt should new work continue" legitimately
    weighs health over recency; "which attempt is the task's current one" does not, and answering it
    with the wrong rule is exactly what both measured bugs were. Returns "" when there is no open
    record for this task.
    """
    task = str(task or "")
    if not task:
        return ""
    return open_attempt_of_each_task(snap_dir, wanted=(task,)).get(task, "")


def open_attempt_of_each_task(snap_dir=None, wanted=None):
    """`{task: cid}`: `latest_attempt`'s answer for every task (or only those in `wanted`) in ONE walk of the goal records - a caller asking
    for many tasks (the panel's task list) must not walk the directory once per task."""
    root = snap_dir if snap_dir is not None else _config.SNAP_DIR
    best = {}
    for cid, row in iter_goals(root):
        task = str(row.get("task") or "")
        if not task or (wanted is not None and task not in wanted):
            continue
        if _mergetruth.is_merged(row) or row.get("parked") or row.get("review_of") or _places.superseded_why(row):
            continue
        created = row.get("created")
        if created:
            key = (1, str(created))
        else:
            try:
                key = (0, os.stat(goal_path(cid, root)).st_ctime)
            except OSError:
                key = (0, 0.0)
        if task not in best or key > best[task][0]:
            best[task] = (key, cid)
    return {task: cid for task, (_key, cid) in best.items()}


def _edit_existing_goal(cid, fn, snap_dir=None):
    """Apply `fn(row)` to the record file of `cid` if there is one, under its lock, and write it. True when it did. Never makes a
    record, never calls the canvas (no tags): a host script can use it with its own `snap_dir`."""
    path = goal_path(cid, snap_dir)
    try:
        with _fs.path_lock(path, GOAL_LOCK_WAIT):
            row, status = _fs.read_status(path, None, dict)
            if status != "ok" or not isinstance(row, dict):
                return False
            fn(row)
            _fs.write_json(path, row, ensure_ascii=False)
    except Exception as e:                                        # noqa: BLE001
        _common.log("goal:", "%s: the mark was not written: %s" % (str(cid)[:8], str(e)[:120]))
        return False
    return True


def mark_operator_stop(cid, why="stop", snap_dir=None):
    """The operator stopped `cid` (or left it as it was): every automatic wake-up leaves it alone until `clear_operator_stop`."""
    return _edit_existing_goal(cid, lambda row: row.__setitem__(_places.OPERATOR_STOP, {"at": time.time(), "why": str(why)}), snap_dir)


def mark_pause(cid, by, why, snap_dir=None):
    """The rig paused `cid` (`by` names the caller, `why` the reason): the record says so (`places.PAUSE_RECORD`, read by `places.pause_why` for the
    card and for the sweep that tells an explained pause from an unexplained one) and the journal has one line. A pause the rig makes without
    this is one nobody can account for (rig-bridge-2026-09-30). True when the record was written; a room with no record only gets the line."""
    _common.log("pause:", "%s paused by %s: %s" % (str(cid)[:8], by, str(why)[:160]))
    return _edit_existing_goal(cid, lambda row: row.__setitem__(
        _places.PAUSE_RECORD, {"at": time.time(), "by": str(by)[:60], "why": str(why)[:200]}), snap_dir)


def note_pause(cid, by, why):
    """Record that the rig paused `cid` (`mark_pause`: the goal record and one journal line). Never raises: the pause itself matters more."""
    try:
        mark_pause(str(cid), by, why)
    except Exception as e:                                        # noqa: BLE001
        _common.log("pause:", "%s: not recorded - %s" % (str(cid)[:8], str(e)[:100]))


def pause_and_note(cid, by, why):
    """The rig pauses a conversation through the conversation API (`/goal/stop`, then `/pause`), and says who and why first (`note_pause`):
    a pause with no record is one nobody can account for (rig-bridge-2026-09-30). Failures are swallowed, the room may already be gone.
    It lives here, not in `canvas` (level 1): the record is a level-2 store and canvas may not import it."""
    note_pause(cid, by, why)
    for path in ("/conversations/%s/goal/stop", "/conversations/%s/pause"):
        try:
            _canvas.oh_post(path % cid, {})
        except Exception:                                         # noqa: BLE001
            pass


PAUSE_SWEEP = "pause_sweep"   # the goal-record key of the unexplained-pause sweep: `{"resumed": [epoch, ...], "warned": epoch}`


def mark_pause_sweep(cid, what, now=None, snap_dir=None):
    """The sweep acted on an unexplained pause of `cid`: `what` is "resumed" (kept as a short list of stamps) or "warned" (one stamp). True
    when the record took it."""
    now = time.time() if now is None else float(now)

    def mark(row):
        note = row.setdefault(PAUSE_SWEEP, {})
        if what == "resumed":
            note["resumed"] = (list(note.get("resumed") or []) + [now])[-5:]
        else:
            note["warned"] = now
    return _edit_existing_goal(cid, mark, snap_dir)


def mark_abandoned(cid, snap_dir=None, review_dir=None):
    """The operator abandoned `cid`: its record says so (`abandoned`, read by `places.subject_over_why`, so no reviewer is started for
    it), and what was queued for a review of it goes - the reviewer request the panel left in `review_dir` (default: the rig's) and
    the record's own `review_cid` / `review_no_place`. True when the record was marked."""
    _mailbox.drop_review_requests(review_dir if review_dir is not None else _config.REVIEW_DIR, cid)

    def mark(row):
        row["abandoned"] = {"at": time.time()}
        row.pop("review_cid", None)
        row.pop("review_no_place", None)
    return _edit_existing_goal(cid, mark, snap_dir)


def clear_operator_stop(cid, snap_dir=None):
    """The operator resumed `cid` themselves: automatic wake-ups may reach it again. True when a mark was there and is gone."""
    done = []
    _edit_existing_goal(cid, lambda row: done.append(row.pop(_places.OPERATOR_STOP, None)), snap_dir)
    return bool(done and done[0])


def card_is_open(cid, snap_dir=None):
    """True while the room's own card (`cards/<cid>.json`, `card.state`) is unanswered: a merge, a decision or an out-of-steps card the owner
    has not resolved (`cards.card_resolved` sets any other state). THE reading of "this room still waits for a decision"."""
    root = snap_dir if snap_dir is not None else _config.SNAP_DIR
    store, status = _fs.read_status(os.path.join(root, "cards", "%s.json" % cid), {}, dict)
    card = store.get("card") if status == "ok" else None
    return isinstance(card, dict) and card.get("state") == "open"


def park_siblings(cid, is_live=None, snap_dir=None, same_task=True, keeps=None):
    """The OWNER abandoned `cid`: the task's other rooms that are not working - an older, finished attempt on the same task, and
    the reviewers of `cid` itself - are marked `operator_stopped`, so the queued fix round of the old room and the nudge of the
    old reviewer cannot restart them the moment `cid`'s place and lane are free (2026-10-13: 357e08fd, finished, was resumed
    that way within a minute of its sibling c574456b being abandoned). `is_live(other)` says that a room is working or waiting
    for a person and is left alone (default: none is). Merged rooms and reviewers of other rooms are never touched.

    A mark of this kind releases the room's place (`places.task_moved_on`) and nothing automatic wakes it, so the room that HOLDS the
    task is never parked: one with a card still open (`card_is_open`), a rig step in flight (`places.step_in_flight`), or one `keeps(other)`
    names (the panel hands over its recommended attempt). Only a person's own abandon parks the task's other attempts: a caller that is
    not one (a sweep, `requeue`, a timer) passes `same_task=False` and ends its own room and that room's reviewers only (2026-10-22: a
    sweep ending a stale paused room parked an older approved attempt that waited for its merge). Returns the short ids marked."""
    root = snap_dir if snap_dir is not None else _config.SNAP_DIR
    mine = _goal_peek(cid, root) or {}
    task = str(mine.get("task") or "")
    marked = []
    for other, row in list(iter_goals(root)):
        if other == cid or _mergetruth.is_merged(row) or row.get(_places.OPERATOR_STOP):
            continue
        reviews_mine = str(row.get("review_of") or "") == str(cid)
        sibling = same_task and bool(task) and str(row.get("task") or "") == task and not row.get("review_of")
        if not (reviews_mine or sibling):
            continue
        if sibling and (_places.step_in_flight(row) or card_is_open(other, root) or (keeps is not None and keeps(other))):
            continue
        if is_live is not None and is_live(other):
            continue
        if mark_operator_stop(other, "abandoned %s" % str(cid)[:8], root):
            marked.append(str(other)[:8])
    return marked


def _goal_peek(cid, root):
    row, status = _fs.read_status(goal_path(cid, root), None, dict)
    return row if status == "ok" else None


def remember_goal(cid, objective, projects):
    """Remember the goal, so that there is something to reissue when the conversation stops with an open plan."""
    # Over the existing record, not instead of it: a conversation may be recalled a second time, and the
    # branch, the run and the review state already mean something by then.
    update_goal(cid, lambda keep: keep.update({"objective": objective, "projects": list(projects or []),
                                               "redrives": keep.get("redrives") or 0}), light=True)


def recall_goal(cid):
    """Our record about a task; if the file is gone — the essentials from the conversation's own tags.

    One file, one copy, and every read here turns into `or {}` on the asking side. So the loss of the file meant an
    invisible branch and dead buttons. The tags do not replace the record (they hold neither the goal nor the
    history of runs), but they are enough not to take decisions blind.

    rig-bridge-65: the fallback used to live in memory only, for one try per process (`_TAGS_TRIED`) - fine
    for a room this bridge dispatched (its file is written before anything else touches the record), not
    fine for a panel-dispatched room, which has no file by design and depends on this fallback every single
    time. Measured live: an earlier, unrelated caller (the orphan sweep) spent the one try and threw the
    result away, so `capture_outcome()` a moment later got nothing back and wrote the room's outcome onto an
    empty row - `branch` gone, because a file now existed and no reader after that looked at tags again.
    Persisting the recovery the moment it succeeds means the very next reader finds a real file instead.
    """
    row, status = _goal_file(cid)
    if status == "ok":
        return row
    # A record that is there but cannot be read is kept aside by the read and left alone: the tags below give the
    # caller something to go on, and are written to disk only where no record exists.
    if time.time() - float(_TAGS_TRIED.get(str(cid)) or 0.0) < _config.TAGS_RETRY:
        return None
    _TAGS_TRIED[str(cid)] = time.time()
    got = tags_recall(cid)
    if got:
        _common.log("ціль:", "%s: запису немає, істотне взяв із теґів розмови (%d полів)"
            % (str(cid)[:8], len(got)))
        if status == "missing":
            try:
                with goal_lock(cid):
                    if _goal_file(cid, remember=False)[1] == "missing":           # nobody wrote one while we asked the canvas
                        _put_goal(cid, got)
            except Exception as e:                                # noqa: BLE001
                _common.log("ціль:", "%s: відновлене з теґів не збереглось: %s" % (str(cid)[:8], str(e)[:80]))
        return got
    return None


def bump_goal(cid, row):
    row["redrives"] = int(row.get("redrives") or 0) + 1
    row["last_try"] = time.time()
    update_goal(cid, lambda r: r.update(redrives=row["redrives"], last_try=row["last_try"]), light=True)


# The headers fix rounds used to append to `objective` (both languages): text after a `---` line that carries one
# is review boilerplate, not the task. rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes.
FIX_BLOCK_MARKS = ("The review has looked at this branch", "Рев'ю подивилось цю гілку", "REVIEW_FIX_ROUND")


def strip_fix_blocks(text):
    """`text` up to the first appended fix block; "" when it holds nothing but such blocks. A fix-round goal of
    the current shape (`TASK: <text>` + `Round n ...`) gives back its own `<text>`."""
    text = str(text or "")
    parts = re.split(r"(?m)^---\s*$", text)
    if len(parts) >= 2 and any(mark in "".join(parts[1:]) for mark in FIX_BLOCK_MARKS):
        text = parts[0]
    text = re.split(r"\n\s*\n(?:Round \d+[^\n]*|Fix these, nothing else:)", text)[0].strip()
    return text[len("TASK: "):].strip() if text.startswith("TASK: ") else text


def task_objective(row):
    """The task's own text for a message that continues it: the task block a fix round recorded, else the task
    text the room started with, else the objective with every stacked fix block cut off."""
    row = row or {}
    for key in ("task_block", "task_text"):
        if str(row.get(key) or "").strip():
            return str(row[key]).strip()
    return strip_fix_blocks(row.get("objective"))


def plan_names(text):
    """The names of the plan files mentioned in the goal: those are what measure whether the work is finished."""
    found = []
    for token in re.findall(r"[A-Za-z0-9._-]*PLAN[A-Za-z0-9._-]*\.md", str(text or "")):
        if token not in found:
            found.append(token)
    return found


PLAN_COUNT_TTL_S = 60        # a plan's open-item count is read at most this often, by any process (goal-watch is a fresh process every few seconds)
PLAN_PATH_TTL_S = 3600       # where `find` put a plan is kept this long in the state folder; read again at once when the file is not there any more


def open_plan_items(projects, names):
    """How many `- [ ]` are left in the named plans. None if the count could not be made."""
    if not names:
        return None
    total = 0
    counted = False
    for project in (projects or []):
        for name in names:
            value = _diskcache.disk_cached("plan-left:%s/%s" % (project, name), PLAN_COUNT_TTL_S, lambda p=project, n=name: _plan_left(p, n), keep_none=True)
            if value is None:
                continue
            counted = True
            total += value
    return total if counted else None


def _find_plan(project, name):
    """The path `find` resolves for a plan of a project, or None. The name, not the path: closed plans move from the root into
    `prompts.PLAN_DIR` (`docs/TASKS/plans/` since the bookkeeping design's C1), and a hard path would turn this into a silent "cannot count"."""
    found = _canvas.oh_post("/bash/execute_bash_command",
                            {"command": ("find %s/%s -name %s -not -path '*/vendor/*' "
                                         "-not -path '*/node_modules/*' -not -path '*/dist/*' "
                                         "-not -path '*/.git/*' | head -1")
                             % (_config.CANVAS_PROJECT_ROOT, project, name), "timeout": 60}) or {}
    lines = str(found.get("stdout") or "").strip().splitlines()
    return lines[0] if lines else None


def _plan_left(project, name):
    """The open `- [ ]` in one plan of one project: an int, or None when there is no plan file or it could not be read."""
    for attempt in (0, 1):
        asked = []
        path = _diskcache.disk_cached("plan-path:%s/%s" % (project, name), PLAN_PATH_TTL_S,
                                 lambda: asked.append(1) or _find_plan(project, name), fresh=bool(attempt)) \
            or "%s/%s/%s" % (_config.CANVAS_PROJECT_ROOT, project, name)
        value = _count_plan_items(path)
        if value == "skip" and attempt == 0 and not asked:
            continue                                              # the plan moved since its path was kept: resolve it again, once
        return int(value) if value.isdigit() else None
    return None


def _count_plan_items(path):
    """The grep's last output line for one plan file: a digit string, `skip` (no such file) or `` (could not read)."""
    try:
        # grep -c exits with code 1 when it found zero lines, so `||` turned a closed plan into "did not
        # read". We distinguish: no file — skip, no items — zero.
        # We do not count what was deliberately deferred: a decision written into the plan is not a task.
        # Otherwise the watchdog drives a run in circles over items we ourselves decided not to do.
        command = ("if [ -f %s ]; then grep '^- \\[ \\]' %s | grep -civ -e відкладено -e deferred -e '(людина)' -e 'чекає людину' -e 'user:' || echo 0; else echo skip; fi"
                   % (path, path))
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": command, "timeout": 40}) or {}
        text = str(out.get("stdout") or out.get("output") or "").strip().splitlines()
        return (text or ["skip"])[-1].strip()
    except Exception as e:                                        # noqa: BLE001
        _common.log("план:", str(e)[:100])
        return ""


def task_root(cid, project):
    """The directory in which this task's work on this project lives.

    With trees, the canonical directory stands on master, so a commit into it is a commit into master. That is
    exactly how two commits carrying a task's name and somebody else's content appeared in kontrl's master: they
    were written where the task does not work. So every git write for a task goes through this function.
    """
    try:
        home = (recall_goal(cid) or {}).get("worktree") if cid else None
    except Exception:                                            # noqa: BLE001
        home = None
    home = worktree_here(home) if home else home
    if not home:
        # a-finished-room-commits-what-it-left: a panel-dispatched room's record is rebuilt from its
        # tags and carried no `worktree`, so this answered "the canonical checkout" for a room that
        # works in its own tree - and every git write for it was refused there or, worse, aimed at the
        # shared tree. The conversation's own working_dir is the fact; it is used only when it is a
        # room tree and its last segment is this project's.
        seen = _WORKDIR_SEEN.get(str(cid)) if cid else ""
        if seen is None and cid:
            try:
                info = _canvas.oh_get("/conversations/" + str(cid)) or {}
                seen = str(((info.get("workspace") or {}).get("working_dir")) or "")
            except Exception:                                    # noqa: BLE001
                seen = ""
            _WORKDIR_SEEN[str(cid)] = seen
        seen = worktree_here(seen or "").rstrip("/")
        if (seen.startswith(_config.WORKTREE_ROOT.rstrip("/") + "/")
                and seen.rsplit("/", 1)[-1] == tree_leaf(project)):
            return seen
        return "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    # A record is an intention, and a conversation's working directory is a fact. A conversation created before
    # trees is not moved by a line in a record: the agent would edit /workspace while the commit looked for changes in the tree.
    seen = _WORKDIR_SEEN.get(str(cid))
    if seen is None:
        try:
            info = _canvas.oh_get("/conversations/" + str(cid)) or {}
            seen = str(((info.get("workspace") or {}).get("working_dir")) or "")
        except Exception:                                        # noqa: BLE001
            seen = ""
        _WORKDIR_SEEN[str(cid)] = seen
    # Both sides through the same translation: a conversation could have been created when the root of the trees
    # was named differently, and then comparing strings sent the task back into the canonical directory.
    seen = worktree_here(seen)
    if seen and not seen.startswith(str(home).rstrip(chr(47))):
        return "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    # rig-bridge-43's rule, which this function still broke: `<tree>/<leaf>`, never `<tree>/<project>`
    # (`.../<id>/components/pie-js` does not exist; `.../<id>/pie-js` does).
    return tree_checkout(home, project)


LEFT_WORK_SECURED = ("clean", "committed")
LEFT_WORK_GRACE = _waits.LOOK_GRACE_S


def work_pending(row, branch=None, ended_at=None, grace=LEFT_WORK_GRACE, now=None):
    """Whether a finished room's work may still sit uncommitted in its tree, i.e. the bridge has not yet recorded
    the look it takes at the tree (`goal-watch.commit_left_work` writes `left_work_state`/`left_work_at`).

    The agent cannot commit, so "the branch holds nothing" says nothing about a finished room until that look has
    been recorded: the audit read it as `no-commits` / `gave-up-early` and deleted the room (b30238ab, 15dc6fc6)
    while 29 changed lines sat in its tree. Only a room with a `task/` branch is one this rig may commit for;
    any other has nothing pending. `clean` and `committed` secure the work, `unread` and `refused` (a tree that
    could not be read, a diff that looked like a key) never do. With no record yet, the work is pending only
    until `grace` seconds after `ended_at` (None grace = until it is recorded); a record older than the room's
    last activity belongs to an earlier ending and does not count.
    """
    row = row or {}
    if not str(branch or row.get("branch") or "").startswith("task/") or row.get("review_of"):
        return False
    state = row.get("left_work_state")
    if state in LEFT_WORK_SECURED:
        return bool(ended_at) and float(row.get("left_work_at") or 0) < float(ended_at) - 60
    if state:
        return True
    if grace is None or not ended_at:
        return grace is None
    return (now or time.time()) - float(ended_at) < grace


def row_projects(row):
    """A record's projects as a list — even if they were written as a string."""
    got = (row or {}).get("projects") or []
    if isinstance(got, str):
        for ch in (chr(91), chr(93), chr(39), chr(44)):
            got = got.replace(ch, chr(32))
        got = got.split()
    return [str(x) for x in got if x]


def card_path(cid):
    return os.path.join(CARD_DIR, "%s.json" % cid)


def card_load(cid):
    """The room's card record: {"card": {...}, "preview": {...}, "checks": {...}, "notes": [...]}."""
    return _fs.read_status(card_path(cid), {}, dict)[0]


def card_update(cid, change):
    """Read, change, write back - under one directory lock: the bridge and goal-watch are two processes.
    Cards are written 0644 (a panel in another container reads them)."""
    def apply(store):
        change(store)
    return _fs.update_json(card_path(cid), apply, default={}, mode=0o644, keep=False,
                           lock_on=os.path.join(CARD_DIR, "_cards"), ensure_ascii=False)


# The goal-record keys that name the conversation this one serves. A reviewer, a hand-over heir, a fix-round
# child, a conflict resolver and anything told to speak for another room (`task_of`, written the moment the
# room is made) all resolve to the root conversation, and so to the root's task and its one topic.
LINEAGE_KEYS = ("review_of", "inherit_of", "conflict_of", "task_of")

LINEAGE_LIMIT = 24                 # rooms looked at in one walk: a lineage is a handful, a cycle or a runaway chain is not read on


def room_lineage(cid, row=None):
    """`(room id, record)` for `cid` and then every room it continues, nearest first (`LINEAGE_KEYS`): breadth-first, cycle-safe, at most `LINEAGE_LIMIT`
    rooms. Reads records only. The room's own is read as `recall_goal` always did (a missing file is restored from the canvas tags); an ancestor's is only
    looked at (`peek_goal`, else the record set aside once the canvas forgot the room, `peek_retired`: no canvas call, nothing written). A room with no
    record on the way is walked past with an empty one. `row` is `cid`'s record when the caller already holds it. (`roomtask.lineage` is this walk.)"""
    seen, queue = set(), [(str(cid or ""), row)]
    while queue and len(seen) < LINEAGE_LIMIT:
        here, held = queue.pop(0)
        if not here or here in seen:
            continue
        seen.add(here)
        own = here == str(cid or "")
        record = held if isinstance(held, dict) and held else ((recall_goal(here) if own else (peek_goal(here) or peek_retired(here))) or {})
        yield here, record
        queue.extend((str(record[key]), None) for key in LINEAGE_KEYS if record.get(key))


def lineage_task(cid, row=None):
    """The task slug of `cid`: its own record's `task`, else the nearest room it continues (`room_lineage`) whose record has one. "" when no record on the way
    names a task. (`roomtask.of_room` is this.)"""
    for _here, record in room_lineage(cid, row):
        got = str(record.get("task") or "").strip()
        if got:
            return got
    return ""


def task_key(cid):
    """(root cid, task key) for a conversation: a reviewer, heir or resolver resolves to the conversation it serves.

    The key is the record's `task`; a record with an objective or title but no `task` is its own task
    (`room:<root>`). No record at all means a side conversation (a probe, a reviewer whose goal was lost):
    the key is None and it gets no topic of its own.
    """
    seen = set()
    cid = str(cid or "")
    row = (recall_goal(cid) or {}) if cid else {}
    while True:
        parent = next((row.get(k) for k in LINEAGE_KEYS if row.get(k)), None)
        if not parent or str(parent) in seen:
            break
        seen.add(str(parent))
        above = recall_goal(str(parent)) or {}
        if not above:
            # A parent whose record is gone ends the walk at the last record there is: stepping onto the empty row
            # lost the child's own `task`, and 9 rooms of two tasks with live topics spoke into General (2026-10-08).
            break
        cid, row = str(parent), above
    task = str(row.get("task") or "").strip()
    if task:
        return cid, task
    if row.get("objective") or row.get("title"):
        return cid, "room:" + cid
    return cid, None


def card_topic(cid):
    kept = card_load(cid).get("topic") or {}
    if kept.get("chat") and kept.get("thread"):
        return {"chat": int(kept["chat"]), "thread": int(kept["thread"]), "name": kept.get("name") or ""}
    return None


def topic_candidates(root, key):
    """Topics the task's conversations already have, from their cards and their bindings: the cold path of
    `topics.topic_for`, asked only when the registry has no topic for the task yet. The task's conversations
    are the root, every record with the same task, and everything whose lineage leads to the root."""
    family = {str(root)}
    for sib in goal_ids():
        if sib in family:
            continue
        try:
            same = task_key(sib)
        except Exception:                                          # noqa: BLE001
            continue
        if same[0] == str(root) or (not str(key).startswith("room:") and same[1] == key):
            family.add(sib)
    found = []
    for cid in sorted(family):
        card = card_topic(cid)
        if card:
            found.append(dict(card, src="card", cid=cid))
        for bkey_, _b in bindings_matching(cid):
            chat, _, thread = str(bkey_).partition(":")
            if thread.lstrip("-").isdigit():
                found.append({"chat": int(chat), "thread": int(thread), "name": (_b or {}).get("topic_name") or "",
                              "src": "binding", "cid": cid})
    return found


def topic_forget(chat, thread):
    """A topic is gone: drop it from the registry (the oldest alias takes over) and from every card that points
    at it. Returns how many records changed."""
    n = _topics.topic_dead(chat, thread)
    chat, thread = str(chat), str(thread)
    with _topics.registry_lock():
        try:
            names = os.listdir(os.path.dirname(card_path("x")))
        except OSError:
            names = []
        for name in names:
            if name.startswith(".") or not name.endswith(".json"):
                continue
            cid = name[: -len(".json")]
            kept = card_load(cid).get("topic") or {}
            if str(kept.get("chat")) == chat and str(kept.get("thread")) == thread:
                card_update(cid, lambda st: st.pop("topic", None))
                n += 1
    return n


def project_leaf(project):
    """`components/pie-js` -> `pie-js`: the only form of a package's name sk-run accepts."""
    return str(project or "").rstrip("/").split("/")[-1]


def is_library_project(project):
    """components/* and libs/*: packages with no compose stack of their own (`projectkind.in_library_tree`, the one rule)."""
    return _projectkind.in_library_tree(project)


def room_tree_id(row):
    """The canvas's directory name of the room's tree - what sk-run `preview` and `--in=` are given."""
    return os.path.basename(str((row or {}).get("worktree") or "").rstrip("/"))


def project_policy_all():
    """Every project's own entry (a level, or a dict) as the registry's store holds it - re-read only when it changed."""
    return _settings.projects()


def project_policy(projects):
    """A room's own level: the strictest (most cautious) of its projects', "auto-review" where none is set.

    A room touching two projects is only as automatic as the more cautious one names it - "off" on
    either project means no loop and no automatic merge for the room, not a majority vote between them.
    Seeding the running minimum with the default itself (rather than with the first project's own
    level) meant a lone project explicitly turned up to "auto-merge" could never beat the "auto-review"
    it started at - "auto-merge" sorts *after* "auto-review", so the comparison never fired and every
    room read back "auto-review" regardless of what the panel actually stored. Measured live
    (rig-panel-2026-09-26 proof): `project_policy_all()` correctly held `{"...": "auto-merge"}` while
    `project_policy()` on that same project still answered "auto-review".
    """
    all_levels = project_policy_all()
    levels = _settings.BY_KEY["project.level"]
    order = {name: i for i, name in enumerate(levels.allowed())}
    level = None
    for project in (projects or []):
        entry = all_levels.get(project)
        got = entry.get("level") if isinstance(entry, dict) else entry
        got = got if got in order else levels.default
        if level is None or order[got] < order[level]:
            level = got
    return level if level is not None else levels.default


def goal_row_by_short(short):
    """The goal memory by the start of an id: a button carries only eight characters."""
    for cid in goal_ids(prefix=short):
        row, status = _fs.read_status(goal_path(cid), None, dict)
        if status == "ok":
            return cid, row
        _common.log("памʼять цілі:", "%s: запис %s" % (cid[:8], status))
    return None, None


def binding_key_for(cid):
    """The `_PENDING`/`STATE` key currently pointing at this conversation, or None - a chat/topic
    binding, or (rig-panel-confirm) a `room:<cid>` supervision entry with no topic of its own.

    `topic_for_conversation()` already does this search but needs the chat_id first, which a panel
    action does not have - the panel names only the room. Both tables are searched instead, the
    same shape `binding_key_for_cid` would be if the codebase already needed one elsewhere. Checked
    in this order because a room can be adopted into `STATE["rooms"]` before a topic claims it and
    the two tables are not merged anywhere else that reads a single answer.
    """
    cid = str(cid or "")
    for key, b in (_state.STATE.get("bindings") or {}).items():
        if str((b or {}).get("conversation_id") or "") == cid:
            return key
    for key, b in (_state.STATE.get("rooms") or {}).items():
        if str((b or {}).get("conversation_id") or "") == cid:
            return key
    return None


# rig-core-2026-09-29-step-09: `notify.other_bindings()` used to read `STATE["bindings"]` directly -
# fine while it lived in bridge.py, not once it moved here into `rigcore` (design 3.3 / step 08: "the
# bindings STATE key is reached only through records from here on", enforced by
# test_only_records_reaches_state_bindings_directly against every rigcore module). This is the one
# accessor that rule was missing - not a move (the filter it wraps was always exactly this), just the
# read pulled behind the same seam every other `STATE["bindings"]` reader already goes through.
def bindings_matching(cid):
    """Every `STATE["bindings"]` entry whose own `conversation_id` matches `cid` - `(key, binding)`
    pairs, in whatever order `STATE["bindings"]` itself iterates."""
    cid = str(cid or "")
    return [(k, b) for k, b in (_state.STATE.get("bindings") or {}).items()
            if str((b or {}).get("conversation_id") or "") == cid]


def chat_binding_exists(key):
    """Whether `STATE["bindings"]` (a chat or topic - never `STATE["rooms"]`) holds a truthy entry for
    `key`. Step 11's `dispatch._profile_for` used to read the dict directly; only records may."""
    return bool((_state.STATE.get("bindings") or {}).get(key))


def drop_room_entries(cid):
    """Stop supervising `cid`: remove every `STATE["rooms"]` entry that watches it (marked, so another process's older memory does not
    bring it back). The canvas said 404 for it; `adopt_rooms` lists only the newest 100 and never lets go of the rest, so the bridge asked
    for ~280 ids every 75 s, deleted rooms included (measured 2026-11-02). Returns how many were dropped."""
    cid = str(cid or "")
    keys = [k for k, v in list((_state.STATE.get("rooms") or {}).items()) if str((v or {}).get("conversation_id") or "") == cid]
    for key in keys:                      # no LOCK here: `conversation_gone` (the caller) edits the state without it, and a read may be under it
        _state.forget_key(_state.STATE, "rooms", key)
    if keys:
        _state.save_state(_state.STATE)
    return len(keys)


def drop_binding(key):
    """Remove one entry from `STATE["bindings"]` outright, saving state only if it was actually
    there - the plain pop-and-save `notify.say_plain()`'s own dead-topic handling already did before
    this rule existed (design 3.3, step 08): no tombstone (`common.state.forget_key` marks one; this
    call never did and still must not - a different behaviour this is not the place to introduce)."""
    with _state.LOCK:
        got = (_state.STATE.get("bindings") or {}).pop(key, None)
        if got:
            _state.save_state(_state.STATE)
        return got


def binding_rows():
    """`[(key, binding)]` for every `STATE["bindings"]` entry, a snapshot: a caller may change the table while it walks the rows
    (bridge slim 2: the Telegram topic code reads the table through here, never `STATE["bindings"]` itself)."""
    return list((_state.STATE.get("bindings") or {}).items())


def binding_entry(key):
    """The `STATE["bindings"]` entry of `key` (a chat or topic, never a room), or None. A caller that changes what it gets holds `LOCK`
    and saves (bridge slim 3: the events loop reads its bindings through here, never `STATE["bindings"]` itself)."""
    return (_state.STATE.get("bindings") or {}).get(key)


def binding_for_update(key):
    """The `STATE["bindings"]` entry of `key`, an empty one made when there is none. The caller holds `LOCK` and saves."""
    return _state.STATE.setdefault("bindings", {}).setdefault(key, {})


def put_binding(key, entry):
    """Set one `STATE["bindings"]` entry. The caller holds `LOCK` and saves."""
    _state.STATE.setdefault("bindings", {})[key] = entry


def discard_binding(key):
    """Pop one entry, no save and no tombstone: `bind()`'s removal of its own duplicate, where two writers agree about the same
    conversation (a tombstone is for a person's deliberate removal; `drop_binding` saves). The entry, or None."""
    return (_state.STATE.get("bindings") or {}).pop(key, None)


def move_binding(old_key, new_key, cid):
    """Put the binding of topic `old_key` on topic `new_key` for conversation `cid`: what a hand-over does when
    its predecessor spoke in a topic that is not the task's own. The topic the binding leaves keeps existing in
    the chat (this never touches it); the binding does not come back from the file because the key is buried.
    The new key keeps what the topic already had (name, preferences) and takes the old entry's settings for
    anything it lacks. True when a binding moved."""
    with _state.LOCK:
        rows = (_state.STATE.get("bindings") or {})
        old = rows.get(old_key)
        if not old or old_key == new_key:
            return False
        entry = dict(old)
        entry["conversation_id"] = cid
        entry["last_ts"] = ""
        for field, value in (rows.get(new_key) or {}).items():
            if field not in ("conversation_id", "last_ts"):
                entry[field] = value
        rows[new_key] = entry
        _state.forget_key(_state.STATE, "bindings", old_key)
        _state.save_state(_state.STATE)
    return True


def binding(chat_id, thread=None):
    """The topic's binding — and, as a side effect, the backend every later call should use.

    Doing it here rather than in each handler is deliberate: this accessor is the one thing every
    command already goes through, so a topic can never be read from one backend and written to another.
    """
    b = (_bindings_of(_text.bkey(chat_id, thread)) or {}).get(_text.bkey(chat_id, thread))
    _backend.use_backend((b or {}).get("backend") or _config.DEFAULT_BACKEND)
    return b


def read_file(cid, path):
    """A file by absolute path, as the server sees it.

    Returns (text, error). (None, None) means the path simply is not there — a candidate that misses
    is normal here, so it must be distinguishable from a broken request.
    """
    if _backend.is_canvas():
        endpoint, params = "/file/download", {"path": path}
    else:
        endpoint, params = "/app-conversations/%s/file" % cid, {"path": path}
    try:
        r = _canvas.request("get", endpoint, params=params, timeout=40)
    except Exception as e:
        return None, str(e)[:120]
    if r.status_code in (404, 422):
        return None, None
    if r.status_code >= 400:
        return None, "HTTP %s %s" % (r.status_code, r.text[:80])
    text = r.text
    if text.startswith("{") and '"content"' in text[:300]:
        try:
            text = (r.json() or {}).get("content") or text
        except ValueError:
            pass
    return text, None


def conv_working_dir(cid):
    """The conversation's own working directory, per the server. Often a scratch path."""
    path = "/conversations/%s" % cid
    d = _canvas.oh_get(path) or {}
    ws = d.get("workspace") or {}
    return ws.get("working_dir") or d.get("working_dir") or ""


def written_docs(cid, limit=300):
    """Markdown and text files the agent wrote in this conversation, newest first.

    A plan is whatever the agent decided to call it, so the event stream is a better source than a
    list of names we hope it used.
    """
    found = []
    for e in _canvas.fetch_events(cid, kinds=["ActionEvent"], limit=limit):
        if "file_editor" not in (e.get("tool_name") or "").lower():
            continue
        a = e.get("action") or {}
        if str(a.get("command") or "").lower() in ("view", "undo_edit"):
            continue
        p = a.get("path") or a.get("file_path") or ""
        if p.endswith((".md", ".txt", ".rst")):
            found.append(p)
    out = []
    for p in reversed(found):                 # newest first, one entry per file
        if p not in out:
            out.append(p)
    return out


def plan_roots(cid, key):
    """Directories worth searching for a plan, most specific first."""
    roots = []
    wd = conv_working_dir(cid)
    if wd:
        roots.append(wd.rstrip("/"))
    for proj in binding_projects(key) or []:
        roots.append(_config.canvas_project_path(proj))
    roots.append(_config.CANVAS_PROJECT_ROOT)
    seen, out = set(), []
    for r in roots:
        if r and r not in seen:
            seen.add(r)
            out.append(r)
    return out


def plan_paths(cid, key, wanted=""):
    """Absolute paths to try, in order. With an argument, that argument wins."""
    if wanted.startswith("/"):
        return [wanted]
    if wanted:
        return [r + "/" + wanted.lstrip("/") for r in plan_roots(cid, key)]
    out = list(written_docs(cid))
    for root in plan_roots(cid, key):
        for name in PLAN_CANDIDATES:
            candidate = root + "/" + name
            if candidate not in out:
                out.append(candidate)
    return out


def checkbox_lines(text):
    """`- [ ]` / `- [x]` lines of a plan file, as a task list."""
    out = []
    for line in (text or "").split(_common.NL):
        m = re.match(r"\s*[-*]\s*\[([ xX])\]\s*(.+)", line)
        if m:
            out.append(("✅ " if m.group(1).lower() == "x" else "◻️ ") + m.group(2).strip())
    return out


def task_list(cid):
    """The newest task-tracker state in this conversation, rendered as lines."""
    evs = _canvas.fetch_events(cid, kinds=["ActionEvent", "ObservationEvent"], limit=100)
    latest = None
    for e in evs:
        tool = (e.get("tool_name") or (e.get("action") or {}).get("kind") or "").lower()
        if "task" not in tool:
            continue
        blob = e.get("action") or e.get("observation") or {}
        latest = blob or latest
    if not latest:
        return []
    out = []
    tasks = latest.get("task_list") or latest.get("tasks") or []
    if isinstance(tasks, str):
        return [tasks]
    for t in tasks:
        if isinstance(t, str):
            out.append("• " + t)
            continue
        mark = {"done": "✅", "completed": "✅", "in_progress": "⏳", "todo": "◻️",
                "pending": "◻️"}.get(str(t.get("status") or "").lower(), "•")
        out.append("%s %s" % (mark, t.get("title") or t.get("name") or t.get("task") or ""))
    if not out:
        text = json.dumps(latest, ensure_ascii=False)[:1500]
        out.append(text)
    return out


# -- tables and state this module reads, moved here from bridge.py
_SWEEP_DUE = [0.0]
# The worktree root under every spelling a record may hold (the app host's path, each alias of the projects root): read as the canvas's.
WORKTREE_ROOT_WAS = tuple(dict.fromkeys(root + "/.worktrees" for root in (_config.CANON_ROOT,) + _config.ROOT_ALIASES))
PLAN_CANDIDATES = ("PLAN.md", "plan.md", "TODO.md", "todo.md", "docs/PLAN.md",
                   "docs/OPEN_WORK.md", "NOTES.md")







# The fields that must survive the loss of our file. The keys are lowercase letters and digits only: that is the
# server's requirement, and that is why `test_green` becomes `testgreen` rather than `test_green`.
# The canvas refuses a tag value longer than this, and it refuses the **whole** PATCH when one is:
# measured on 109, 2026-09-13, through this file's own client shape -
#   256 -> 200, the value stored whole
#   257 -> 422 {"detail":[{"type":"value_error","loc":["body","tags"], ...}]}, and the map not written
# `tags_mirror` below sends every TAG_FIELDS key in one map, so a single over-long value does not
# lose itself - it loses `branch`, `merged`, `testgreen` and `outcome` with it, and the room then
# reads back as one that never reported and never worked. This was `str(val)[:400]` until
# rig-bridge-37: four hundred, against a ceiling of two hundred and fifty-six. The short fields
# (`branch`, `merged`) never reached it, which is why it sat here unnoticed; `outcome_note` carries
# up to 600 characters of a room's own sentences and reaches it easily.
TAG_VALUE_MAX = 256




TAG_FIELDS = (
    # rig-bridge-2026-09-27: `project` (singular) is the tag `review-server`'s panel-dispatch writes
    # at creation and the tag `rig-autodispatch`'s project lock and `review-server`'s own
    # `own_checkout()` both read - neither ever reads our own `projects` (plural) below. Nothing but
    # `maybe_auto_handover` writes `row["project"]` today, and only for a continuation whose
    # predecessor already carried the tag - so this is additive: a room with no such field is
    # unaffected. `predecessor`/`task` are the same shape, for the same reason (lineage, and a name
    # a panel can show without opening the room).
    ("project", "project"),
    ("inherit_of", "inheritof"),
    ("task", "task"),
    ("keyed", "keyed"),
    ("branch", "branch"),
    ("native_branch", "nativebranch"),
    ("worktree", "worktree"),
    ("review_of", "reviewof"),
    ("review_ok", "reviewok"),
    ("review_rounds", "reviewrounds"),
    ("test_green", "testgreen"),
    ("test_head", "testhead"),
    ("test_by", "testby"),
    # rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes: the task's own `check:` and its last result, for the card.
    ("check_state", "checkstate"),
    ("check_line", "checkline"),
    ("merged", "merged"),
    # rig-records-2026-10-13: git's own answer ("the work is in the base"), written by `merge.seen.note_git_merge` for a merge the
    # merge step did not make; `mergetruth.is_merged` / `tags_merged` read it beside `merged`
    ("merged_git", "mergedgit"),
    ("merged_via", "mergedvia"),
    # rig-review-2026-10-12: the git proof behind `merged` - review-server closes a task file only when one of
    # these (or the live branch) is contained in the base branch; a `merged` tag alone closes nothing.
    ("merged_head", "mergedhead"),
    ("merged_commit", "mergedcommit"),
    # rig-canvas-28: the room's own word about its own task. `outcome` is the enum a machine reads;
    # `outcomenote` is the sentence a person reads.
    ("outcome", "outcome"),
    ("outcome_note", "outcomenote"),
    # rig-panel-34 (c): `merge_allowed`'s own answer, published where a process that cannot import this
    # file can read it. `review-server` moves a task file into `done/` on this plus the room's own
    # `outcome` - never on either alone, and never by the room writing to the file it is judged by.
    ("merge_ok", "mergeok"),
    # a stage-0 room approved to be carried to the last stage (`merge.policy.merge_verdict`): never merge_ok, so no path merges it alone
    ("carried_ok", "carriedok"),
    # the head the review approved: what the last stage merges for a stage-0 room, and what closes the room once the base holds it
    ("review_ok_head", "reviewokhead"),
    ("merge_why", "mergewhy"),
    # what `merge_why` is about, as a code (`common.mergecode`: needs_review, red, no_run ...): the panel and the buttons read this, never the sentence
    ("merge_code", "mergecode"),
    # a branch the rig could not see when a merge was pressed and nothing proved merged (`merge.finish.gone_branch_result`): the name; the owner may
    # say it was merged (`decide.card_mark_merged`)
    ("merge_missing", "mergemissing"),
    # rig-panel-2026-09-27-each-task-says-who-acts-next: the review-to-fix loop's own bookkeeping
    # (`auto_fix_round`, `collect_reviewer_verdicts` below) never reached the panel before - it read
    # `review_rounds`/`review_ok` and had no way to tell "the loop already sent this back" from "a
    # changes verdict nobody has acted on". `review-server`'s `taskStatus()` classifier reads these.
    ("auto_fix_rounds", "autofixrounds"),
    ("review_cid", "reviewcid"),
    ("review_verdict", "reviewverdict"),
    # rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: `review-server`'s own
    # `close_task_on_verdict()` names a reviewer model in the `## Outcome` section it writes onto a
    # closed task file - `land_review_round()` already keeps this on the row (`prow["review_verdict_model"]`),
    # it was simply never mirrored where a process outside this file could read it.
    ("review_verdict_model", "reviewmodel"),
)
_TAGS_SEEN = {}
_TAGS_TRIED = {}
_WORKDIR_SEEN = {}
CARD_DIR = os.path.join(_config.SNAP_DIR, "cards")


def migrate_chat(old_id, new_id):
    """Rewrite stored ids after a group becomes a supergroup."""
    old_id, new_id = str(old_id), str(new_id)
    with _state.LOCK:
        paired = _state.STATE.get("paired") or []
        if old_id in paired:
            _state.STATE["paired"] = [new_id if c == old_id else c for c in paired]
        moved = 0
        for key in list((_state.STATE.get("bindings") or {}).keys()):
            chat, thread = _text.split_bkey(key)
            if chat != old_id:
                continue
            _state.STATE["bindings"][_text.bkey(new_id, thread)] = _state.STATE["bindings"].pop(key)
            moved += 1
        _state.save_state(_state.STATE)
    _common.log("chat", old_id, "-> supergroup", new_id, "| привʼязок перенесено:", moved)


BASE_PIN_RESERVATION = "base_pin_reservation"   # the in-flight mark on a goal record: {project: pin facts | None}
BASE_PIN_RESERVATION_WHY = "base pin cannot be read"


def base_pin_reservation_facts(project, read_pin=None):
    """`{"branch", "revision"}` for one project - the pin's branch for a pinned project, `""` (the receipt) for
    a confirmed unpinned one - or None when the store cannot be read, so the caller fails closed. `read_pin`
    defaults to `rigcore.common.basepinstore.read_pin`; `ValueError` for an unkeyable name is a refusal too."""
    read_pin = _basepinstore.read_pin if read_pin is None else read_pin
    state, value = read_pin(project)
    if state == _basepinstore.UNREADABLE:
        return None
    return {"branch": str(value.get("branch") or ""), "revision": int(value.get("revision") or 0)}


def base_pin_reserve_start(projects, cid, enforce=None, policy_held=None, read_pin=None):
    """`{project: facts}` for EVERY involved project, or None: the answer a dispatch writes on `cid`'s record
    before it asks the canvas to make a room.

    With the policy gate on (`_config.base_pin_enforce()`; `enforce=` to hold it for a caller that already
    asked), the facts are read and the mark is WRITTEN under EVERY involved project's policy lock at once, in
    sorted project order - held THROUGH the durable write, not released before it: a base pin's move (the
    same project's policy lock) that lands between the read and the write is exactly the gap this closes. A
    project whose pin could not be read, or a mark the record would not take, makes the answer None (the start
    is refused); so does a lock that does not come free (the policy lock's own exception), and a store the
    caller cannot key (`ValueError`). The record's own lock is taken INSIDE the policy locks, never before.

    With the gate off (the default) the store is not read at all and every project's facts are None: the
    reservation says only that a room is in flight, which is true either way, and a host that never opted in
    sees no new refusal - the mark goes on the record through `base_pin_reserve_room` under its own lock with
    no policy read at all, and a mark it would not take leaves `{}`: no pin of this host can move under a
    room the gate off does not protect. Nothing here asks for `policy_held` inside the record writer."""
    names = sorted({str(p) for p in (projects or []) if p})
    if not names or not cid:
        return {}
    facts = {}
    if _config.base_pin_enforce() if enforce is None else enforce:
        if policy_held is None:
            import rigcore.common.policylock as _policylock
            policy_held = _policylock.policy_held
        with contextlib.ExitStack() as stack:
            for lock in [policy_held(name) for name in names]:
                stack.enter_context(lock)
            for name in names:
                facts[name] = base_pin_reservation_facts(name, read_pin)
            if any(held is None for held in facts.values()):
                return None                            # a store that cannot be read: the caller refuses
            if not base_pin_reserve_room(cid, facts):
                return None                            # the mark is not durable: fail closed under enforcement
        return facts
    facts = {name: None for name in names}
    return facts if base_pin_reserve_room(cid, facts) else {}


def base_pin_reserve_room(cid, facts):
    """Write the in-flight mark of `base_pin_reserve_start` on `cid`'s record, under the record's own lock,
    `light` (no canvas call, no tags out). True when it was written, False when not; never raises - the
    fail-closed policy on a False is the caller's (enforcement on), not this writer's."""
    def put(row):
        row[BASE_PIN_RESERVATION] = dict(facts or {})
    try:
        return update_goal(cid, put, light=True) is not None
    except Exception as error:                          # noqa: BLE001 - the writer answers False, its caller decides
        _common.log("goal:", "the in-flight mark of %s is not set: %s" % (str(cid)[:8], str(error)[:120]))
        return False


def base_pin_clear_reservation(cid):
    """Take the in-flight mark off `cid`'s record: the room is running now, and the canvas leg covers it
    (a merged room would otherwise read `can_land` for as long as a mark from its first moment stood).
    The row as written, or None when there was nothing to clear or the write failed. Never raises."""
    if not cid or _goal_file(cid, remember=False)[1] != "ok":
        return None

    def drop(row):
        row.pop(BASE_PIN_RESERVATION, None)
    try:
        return update_goal(cid, drop, light=True)
    except Exception as error:                          # noqa: BLE001
        _common.log("goal:", "the in-flight mark of %s is not cleared: %s" % (str(cid)[:8], str(error)[:120]))
        return None


def base_pin_release_reservation(cid, why="", gone=False):
    """A room that will never run gives its record back: discarded when the canvas confirmed the room's
    delete (`discard_unstarted_goal`), else closed (`close_unstarted_goal` - nothing resumes a closed room,
    and the census sees one that cannot land). Never raises: a record that could not be moved stays as it
    is, with its in-flight mark still holding the project."""
    if not cid:
        return None
    try:
        if gone:
            return discard_unstarted_goal(cid)
        return close_unstarted_goal(cid, str(why or BASE_PIN_RESERVATION_WHY)[:200])
    except Exception as error:                          # noqa: BLE001
        _common.log("goal:", "the record of an unstarted room was not moved: %s" % (str(cid)[:8], str(error)[:100]))
        return None


def base_pin_reservation_of(row):
    """`(project, facts | None)` for every project the in-flight mark of `row` names - what the panel's
    `basecensus.census_rows` reads for a room that is being made right now."""
    mark = row.get(BASE_PIN_RESERVATION) if isinstance(row, dict) else None
    if not isinstance(mark, dict):
        return []
    out = []
    for project in sorted(str(p) for p in mark if p):
        facts = mark.get(project)
        out.append((project, facts if isinstance(facts, dict) else None))
    return out


__all__ = ['PAUSE_SWEEP', 'BASE_PIN_RESERVATION', 'BASE_PIN_RESERVATION_WHY', 'base_pin_clear_reservation', 'base_pin_release_reservation', 'base_pin_reservation_facts', 'base_pin_reservation_of', 'base_pin_reserve_room', 'base_pin_reserve_start', 'mark_pause', 'note_pause', 'pause_and_note', 'mark_pause_sweep', 'CARD_DIR', 'FIX_BLOCK_MARKS', 'LEFT_WORK_GRACE', 'LEFT_WORK_SECURED', 'LINEAGE_KEYS', 'LINEAGE_LIMIT', 'PLAN_CANDIDATES', 'TAG_FIELDS', 'TAG_VALUE_MAX', 'WORKTREE_ROOT_WAS', '_SWEEP_DUE', '_TAGS_SEEN', '_TAGS_TRIED', '_WORKDIR_SEEN', '_bindings_of', '_set_stage', '_stage', '_stage_cid', '_tasks_of_last_tracker_uncached', 'binding', 'binding_key_for', 'binding_projects', 'binding_tier', 'binding_tools', 'bindings_matching', 'bump_goal', 'card_is_open', 'card_load', 'card_path', 'card_record_outcome', 'card_teardown_record', 'card_topic', 'card_update', 'checkbox_lines', 'clear_gone_tally', 'clear_operator_stop', 'clear_stage', 'close_unstarted_goal', 'conv_working_dir', 'decision_result', 'discard_unstarted_goal', 'drop_binding', 'drop_room_entries', 'goal_ids', 'goal_lock', 'goal_path', 'goal_records', 'goal_row_by_short', 'is_library_project', 'iter_goals', 'latest_attempt', 'lineage_task', 'looks_like_plan', 'map_notes_state', 'mark_abandoned', 'mark_operator_stop', 'migrate_chat', 'move_binding', 'move_unstarted_goal', 'open_attempt_of_each_task', 'open_plan_items', 'parent_working_dir', 'park_siblings', 'peek_goal', 'peek_retired', 'plan_names', 'plan_paths', 'plan_roots', 'project_leaf', 'project_on_host', 'project_policy', 'project_policy_all', 'published_facts', 'read_file', 'recall_goal', 'remember_goal', 'remember_map_notes', 'retire_gone_record', 'room_lineage', 'room_tree_id', 'row_projects', 'save_goal', 'save_trajectory', 'saved_plan_items', 'set_binding_projects', 'set_binding_tier', 'set_binding_tools', 'set_goal', 'strip_fix_blocks', 'sweep_gone_records', 'tag_fit', 'tags_mirror', 'tags_recall', 'task_key', 'task_list', 'task_objective', 'task_root', 'tasks_of_last_tracker', 'topic_candidates', 'topic_forget', 'tree_checkout', 'tree_leaf', 'update_goal', 'work_pending', 'worktree_here', 'worktree_on_host', 'written_docs']
