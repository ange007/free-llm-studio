"""`rigcore.panel.roomguard` - the guard a dispatched room is created with: the hook commands, whether a stored room still carries them,
the room dropped when it was built without them, and the checks on the branch and the project a dispatch starts from.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). Review-server's own globals are
reached lazily through `_legacy_panel`, inside a function body."""

import os
import re
import urllib.error
import urllib.parse
import urllib.request

import rigcore.common.editsig as _editsig
import rigcore.common.endfacts as _endfacts
import rigcore.common.filestore as _fs
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.roomburn as _roomburn
import rigcore.panel.worktrees as _worktrees
from rigcore import _legacy_panel
import rigcore.panel.roomstops as _roomstops
import rigcore.panel.roomadmission as _roomadmission


# rig-panel-2026-09-24-an-unguarded-panel-room-does-not-run: where a room's guard is stored, and what happens to a room without one.
#
# `GET /api/conversations/<id>` answers `hook_config` from the room's live `ConversationState`, which the
# SDK fills only on the first message (`LocalConversation._ensure_plugins_loaded`). The dispatcher creates
# rooms idle, so reading that field right after the create said "no guard" for every room, guarded or not
# (4806e583 at 19:34 had 35 hook refusals and was reported unguarded). What the canvas stored is the room's
# `meta.json`, which is what the event service passes to `LocalConversation(hook_config=...)`.
CANVAS_CONVERSATIONS = os.environ.get("CANVAS_CONVERSATIONS",
                                      "/root/.openhands-canvas/agent-canvas/conversations")


def hook_commands(cfg):
    """The pre_tool_use commands in a hook config, as a set of strings."""
    out = set()
    for matcher in ((cfg or {}).get("pre_tool_use") or []) if isinstance(cfg, dict) else []:
        for hook in ((matcher or {}).get("hooks") or []) if isinstance(matcher, dict) else []:
            if isinstance(hook, dict) and hook.get("command"):
                out.add(str(hook["command"]))
    return out


def room_guard_missing(sent, kept, where):
    """"" when every pre_tool_use command in `sent` is in `kept`, else a sentence saying what is missing."""
    want, have = hook_commands(sent), hook_commands(kept)
    if not want:
        return "nothing was sent to compare with"
    missing = sorted(want - have)
    if missing:
        return "%s has %s of the %d pre_tool_use command(s) sent - missing %s" % (
            where, len(want) - len(missing), len(want), ", ".join(missing)[:120])
    return ""


def room_guard_stored(cid, sent):
    """"" when the canvas stored the guard this room was created with, else why not. Reads meta.json."""
    path = os.path.join(CANVAS_CONVERSATIONS, str(cid).replace("-", ""), "meta.json")
    meta, status = _fs.read_status(path, {}, dict)
    if status != "ok":
        return "its meta.json cannot be read (%s)" % status
    kept = meta.get("hook_config")
    return room_guard_missing(sent, kept, "the stored conversation (meta.json)")


def room_guard_wired(cid, sent):
    """"" when the room's live state carries the guard, else why not. Valid after the first message."""
    try:
        kept = (_legacy_panel.canvas("/api/conversations/" + str(cid), timeout=45) or {}).get("hook_config")
    except Exception as error:                                     # noqa: BLE001
        return "the canvas would not say (%s)" % str(error)[:100]
    return room_guard_missing(sent, kept, "the room's live state")


def drop_unguarded_room(cid, project, workdir, branches, keyed):
    """Delete a room that must not run: the conversation, its key, its worktree and its branches.

    The canvas's DELETE removes the conversation directory only ("workspace is preserved"), so the tree
    and `openhands/<cid>` are removed through the canvas's own shell - the path is registered there under
    the container's name, and that shell is not the agent's tmux, so layer 3 lets the branch go.
    Returns a sentence saying what went and what did not.
    """
    cid = str(cid)
    _roomstops.stop_room_before_removal(cid, who="drop-unguarded-room")       # stop-before-remove: never a running room over a deleted tree
    said = []
    if not workdir:
        try:
            workdir = str(((_legacy_panel.canvas("/api/conversations/" + cid, timeout=45) or {}).get("workspace")
                           or {}).get("working_dir") or "")
        except Exception:                                          # noqa: BLE001
            workdir = ""
    try:
        request = urllib.request.Request(_legacy_panel.CANVAS + "/api/conversations/" + cid, method="DELETE")
        with urllib.request.urlopen(request, timeout=60) as response:
            response.read()
        said.append("room deleted")
    except Exception as error:                                     # noqa: BLE001
        said.append("room NOT deleted (%s)" % str(error)[:80])
    if keyed and _legacy_panel.room_keys is not None:
        try:
            gone = _legacy_panel.room_keys.revoke(cid)
            said.append("key revoked" + (" (%s)" % gone if gone else ""))
        except Exception as error:                                 # noqa: BLE001
            said.append("key NOT revoked (%s)" % str(error)[:80])
    protected = _parked.carried_branches(_parked.load_rows(_legacy_panel.SNAP_DIR), project, _legacy_panel.PROJECTS_ROOT) if project else set()
    names = [n for n in ["openhands/" + cid] + [b for b in (branches or []) if b] if n not in protected]   # an approved stage-0 branch is carried
    repo = "/workspace/" + str(project or "")
    safe_path = re.compile(r"^/workspace/[A-Za-z0-9._/@-]+$")
    safe_branch = re.compile(r"^[A-Za-z0-9._/@-]+$")
    if _worktrees.own_checkout(workdir, project) and safe_path.match(workdir) and safe_path.match(repo):
        # rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: NEVER a bare
        # `git worktree prune` in this remote script - `worktree remove --force <workdir>` already
        # deregisters this one room's own entry on its own (proven live to clear an admin entry
        # cleanly even when the directory it names is already gone); a trailing bare prune would
        # additionally sweep every OTHER registration in `repo`, including a live room's own worktree
        # recorded under a different host's path view than the one the canvas container reads it under.
        script = "git -C %s worktree remove --force %s 2>&1 | tail -1; " % (repo, workdir)
        for name in dict.fromkeys(names):
            if safe_branch.match(name):
                script += "git -C %s branch -D %s >/dev/null 2>&1 && echo DROPPED:%s; " % (repo, name, name)
        script += 'test -e %s && echo "TREE:left" || echo "TREE:gone"; ' % workdir
        script += "rmdir %s 2>/dev/null; true" % workdir.rsplit("/", 1)[0]
        try:
            out = _legacy_panel.post_json(_legacy_panel.CANVAS + "/api/bash/execute_bash_command",
                            {"command": script, "timeout": 120}, timeout=150) or {}
            text = str(out.get("stdout") or "") + str(out.get("stderr") or "")
            dropped = [line.split(":", 1)[1] for line in text.splitlines() if line.startswith("DROPPED:")]
            said.append("worktree %s" % ("gone" if "TREE:gone" in text else "LEFT at " + workdir))
            said.append("branches dropped: %s" % (", ".join(dropped) or "none"))
        except Exception as error:                                 # noqa: BLE001
            said.append("worktree NOT removed (%s)" % str(error)[:80])
    elif workdir:
        said.append("tree %s is not the room's own - left alone" % workdir)
    return "; ".join(said)


def worktree_branch_why(project, workdir):
    """(branch, "") from the repository's worktree listing, or ("", what the listing said instead)."""
    branch = _worktrees.worktree_branch(project, workdir)
    if branch:
        return branch, ""
    listing = _legacy_panel.git_in(os.path.join(_legacy_panel.PROJECTS_ROOT, project), "worktree", "list", "--porcelain", timeout=30)
    if not listing:
        return "", "the repository's `git worktree list` answered nothing"
    paths = [line[len("worktree "):].strip() for line in listing.splitlines() if line.startswith("worktree ")]
    if workdir in paths:
        return "", "the listing names %s but with no branch (detached HEAD?)" % workdir
    leaf = "/" + str(workdir).rstrip("/").rsplit("/", 2)[-2] + "/"
    near = [path for path in paths if leaf in path]
    if near:
        return "", "the listing names this room's tree as %s" % near[0][:160]
    return "", "the listing does not name %s at all" % workdir


def dispatch_project_guard(project, task, recommended_cid="", owner=False):
    """None when nothing here blocks a new room on `task`/`project`, else the refusal dict
    `dispatch_task()` returns as its body (paired with an HTTP 409 by the caller). `owner`: the owner's explicit start, which
    passes the fix rounds waiting for a lane (code `fix_first`) and nothing else.

    `recommended_cid` (rig-autodispatch-2026-09-27-a-merged-or-superseded-room-still-reads-as-holding-
    it): `dash_tasks()`'s own `pick_recommended_attempt()` result for this task, when `dispatch_task()`
    already read one off the same `dash_tasks()` call it uses to find the task row in the first place -
    "" when none is known, which changes nothing (every active same-task room still counts, exactly as
    before). When one *is* known, a same-task room that is not it is superseded and holds nothing:
    pie-js-15's 0c6429f5 is the legacy, broken-tree attempt; 902c23b8 is recommended, and a hold on the
    wrong one is a hold on nothing real.

    Replaces two guards that were each wrong in their own way:

    * rig-dispatch-2026-09-27-the-guard-blocks-on-a-finished-room: the old "room already on it" check
      treated ANY room ever tagged with this task as ownership, so a `finished` room - whatever a person
      did with it afterwards (parked, merged, left alone) - blocked a re-dispatch that meant to continue
      its own branch, and a `paused` predecessor that had handed its work over to an heir held the
      project for hours. Fixed by `dispatch_room_holds()`: only a room a person or another process could
      still be waiting on (running, idle, waiting_for_confirmation, stuck, or paused-and-not-stale)
      counts as "on it" here.
    * rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel: the old one-room-per-project loop
      never allowed a second room in a project at all. Now it is a count against that project's own
      limit (1-3, default 1, set on /tasks) - a second or third room is allowed only when the project is
      also marked parallel-safe and the candidate task's own evidence paths do not intersect the files
      the rooms already working there change (`git diff --name-only <base>..<branch>`); a task naming no
      evidence path counts as an overlap, and every hold names the overlapping files or rooms.

    Reads the canvas fresh (the caller already invalidated `dash_tasks()`'s cache for the same reason:
    a room that changed state a second ago must be seen as it is now).
    """
    try:
        items = _legacy_panel.canvas("/api/conversations/search?limit=100", timeout=45).get("items") or []
    except Exception:                                              # noqa: BLE001 - cannot see: refuse nothing
        return None                                                # here; the task-row hygiene check still ran
    holding = []
    for room in items:
        tags = room.get("tags") or {}
        if str(tags.get("project") or "") != project:
            continue
        status = str(room.get("execution_status") or "")
        cid = str(room.get("id") or "")
        merged = _mergetruth.tags_merged(tags)
        if not _roomadmission.dispatch_room_holds(status, cid, str(room.get("created_at") or ""), merged) or _legacy_panel.room_holds_nothing_why(cid, room):
            continue
        if tags.get("reviewof"):
            continue                        # a reviewer never writes: it holds no place and its files are no overlap (`places.admit`)
        entry = {"cid": cid, "cid8": cid[:8], "status": status, "branch": str(tags.get("branch") or ""),
                 "workdir": str(tags.get("workdir") or ""), "task": str(tags.get("task") or "")}
        if entry["task"] == task and recommended_cid and cid[:8] != recommended_cid:
            continue                        # superseded: not this task's recommended attempt
        holding.append(entry)

    # The lanes and the project's places are rigcore.common.places.admit - the one rule every start and resume obeys.
    refusal = _roomadmission.admit_room([project], task, recommended_cid=recommended_cid, items=items)
    if refusal and owner and refusal.get("code") == "fix_first":
        # The owner's own start goes ahead of the fix rounds waiting for a lane (`places.admit` `owner`) and lifts nothing else: `owner` also lets a
        # second room onto a task that already holds a place, which is asked again here and refused.
        refusal = _roomadmission.admit_room([project], task, recommended_cid=recommended_cid, items=items, owner=True)
        mine = next((entry for entry in holding if entry["task"] == task), None)
        if refusal is None and mine:
            refusal = {"code": "on_it", "project": project, "limit": 0, "rooms": [{"cid": mine["cid"], "status": mine["status"]}],
                       "error": "room %s is already on it (%s)" % (mine["cid8"], mine["status"])}
    if refusal:
        first = refusal["rooms"][0]
        return {"ok": False, "error": refusal["error"], "code": refusal["code"],
                "blocked_by": {"project": project, "task": task, "cid": str(first["cid"])[:8],
                               "status": first["status"]}}
    if not holding:
        return None
    named = ", ".join(entry["cid8"] for entry in holding)
    task_paths = _roomadmission.task_evidence_paths(project, task)
    if not task_paths:
        return {"ok": False, "error": ("%s names no evidence file path - an unknown overlap counts as "
                                       "one while %s already work%s in %s"
                                       % (task, named, "" if len(holding) == 1 else "s", project))}
    for entry in holding:
        changed = _roomadmission.branch_changed_files(project, entry["branch"], entry.get("workdir") or "")
        if changed is None:
            return {"ok": False, "error": ("room %s's changed files could not be read - an unknown "
                                           "overlap counts as one" % entry["cid8"])}
        hit = sorted({f for f in changed for p in task_paths if _roomadmission._path_overlaps(p, f)})
        if hit:
            return {"ok": False, "error": "room %s already changes %s" % (entry["cid8"], ", ".join(hit[:6]))}
    return None


def note_room_opened(cid, project, task):
    """A room was opened for the task: one line in the rooms ledger (`roomburn`, the per-day cap's source) and one more for this version of the
    task file (`editsig`, the per-version cap's), after the file's own brief hash was looked at (`editsig.observe`: an edit nobody registered is the
    owner's). Bookkeeping: it never fails a dispatch."""
    try:
        _editsig.observe(_legacy_panel.SNAP_DIR, project, task, _editsig.file_sig(_legacy_panel.PROJECTS_ROOT, project, task))
        _roomburn.note(_legacy_panel.SNAP_DIR, "opened", cid, "", project, task)
        _editsig.note_room(_legacy_panel.SNAP_DIR, project, task)
    except Exception as error:                                     # noqa: BLE001
        _legacy_panel.note_action("room NOT counted", cid[:8], str(error)[:120])


def stamp_start_head(cid, project, workdir, branch):
    """Record on the room's goal record the commit its branch stood at when the room was made (`start_head`), after the branch was
    settled (continued, cut fresh or reset). A room counts as having done work only through commits after it (`rigcore.common.cause`).
    Best effort: a room without one is classified conservatively."""
    if _legacy_panel._rigcore_records is None:
        return
    try:
        tree = workdir.replace("/workspace", _legacy_panel.PROJECTS_ROOT.rstrip("/"), 1) if workdir else ""
        sha = _endfacts.resolve_commit(tree, "HEAD") if tree and os.path.isdir(tree) else ""
        sha = sha or _endfacts.head_of(os.path.join(_legacy_panel.PROJECTS_ROOT, project), branch)
        if sha:
            _legacy_panel._rigcore_records.update_goal(cid, lambda row: row.update({"start_head": sha}) or row, light=True)
        else:
            _legacy_panel.note_action("room start head NOT recorded", cid[:8], "the branch tip could not be read")
    except Exception as error:                                     # noqa: BLE001 - the room runs either way
        _legacy_panel.note_action("room start head NOT recorded", cid[:8], str(error)[:120])


__all__ = ['CANVAS_CONVERSATIONS', 'dispatch_project_guard', 'drop_unguarded_room', 'hook_commands', 'note_room_opened', 'room_guard_missing', 'room_guard_stored', 'room_guard_wired', 'stamp_start_head', 'worktree_branch_why']
