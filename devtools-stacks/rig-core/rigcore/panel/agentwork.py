"""Authenticated room result delivery and automatic cleanup of explicitly temporary projects."""
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import json
from contextlib import contextmanager

from rigcore import _legacy_panel as panel, canvas, records
import rigcore.common.agentwork as work
import rigcore.common.config as config
import rigcore.common.filestore as fs
import rigcore.common.holds as holds
import rigcore.common.places as places
import rigcore.common.settings as settings
import rigcore.panel.stores as stores


def store():
    return config.rig_setting("AGENT_WORK_DIR", os.path.join(panel.SNAP_DIR, "agent-work"))


def agentwork_rows():
    """Fresh lifecycle facts only: the dashboard also queries usage, keys and per-room events."""
    conversations = panel.canvas_rooms(timeout=10)
    if not isinstance(conversations, list):
        raise OSError("Canvas room census is unreadable")
    found = []
    for room in conversations:
        if not isinstance(room, dict):
            raise OSError("Canvas room census contains an invalid room")
        cid, status = room.get("id"), room.get("execution_status")
        tags, workspace = room.get("tags") or {}, room.get("workspace") or {}
        if (not isinstance(cid, str) or not work.ID.fullmatch(cid) or
                not isinstance(status, str) or not status.strip() or
                not isinstance(tags, dict) or not isinstance(workspace, dict)):
            raise OSError("Canvas room identity/status is unreadable")
        if any(value is not None and not isinstance(value, str) for value in
               [tags.get(key) for key in ("project", "projects", "workdir", "branch", "task", "reviewof", "inheritof")] +
               [workspace.get("working_dir")]):
            raise OSError("Canvas lifecycle tags are unreadable")
        status = status.strip().lower()
        row = dict(cid=cid, status=status, project=tags.get("project") or "", projects=tags.get("projects") or "",
                   workdir=workspace.get("working_dir") or tags.get("workdir") or "", branch=tags.get("branch") or "",
                   task=tags.get("task") or "", updated=room.get("updated_at") or room.get("created_at") or "",
                   live=status in places.LIVE_ON_PANEL, review_of=tags.get("reviewof") or "",
                   parent=room.get("parent_conversation_id") or tags.get("inheritof") or "")
        projects = work.projects_of(row)
        if not row.get("project") and len(projects) == 1:
            row["project"] = projects[0]
        found.append(row)
    return found


def track(cid, project, workdir=""):
    """Retain results for MCP-dispatched rooms in existing projects as well as temporary ones."""
    path = os.path.join(store(), "rooms.json")
    tree = config.canvas_to_host(records.worktree_here(workdir), panel.PROJECTS_ROOT)
    canonical = os.path.join(panel.PROJECTS_ROOT, project)
    base = work.git_head(canonical)
    if base and tree and os.path.isdir(tree):
        base = work._agentwork_git(tree, "merge-base", "HEAD", base).decode().strip()
    with fs.path_lock(path):
        saved = fs.read_json(path, {}, dict)
        saved.setdefault(cid, dict(project=project, base=base))
        fs.write_json(path, saved)


def snapshot(cid, force=False):
    if not work.ID.fullmatch(cid):
        raise ValueError("invalid room id")
    current = agentwork_rows()
    row = next((r for r in current if r["cid"] == cid), None)
    saved = work.result(store(), cid)
    if not row:
        if saved:
            return saved
        raise ValueError("room and saved result are absent")
    if not force and saved and row.get("updated") and saved["room"].get("updated") == row.get("updated") and row.get("status") in {"finished", "stopped", "error"}:
        return saved
    events, page, seen = [], "", set()
    while True:
        query = "limit=100&sort_order=TIMESTAMP_DESC" + ("&page_id=" + urllib.parse.quote(page, safe="") if page else "")
        got = panel.canvas("/api/conversations/%s/events/search?%s" % (cid, query), timeout=30)
        events.extend(got.get("items") or [])
        page = got.get("next_page_id") or ""
        if not page:
            break
        if page in seen:
            raise OSError("Canvas repeated an events cursor")
        seen.add(page)
    messages = [dict(timestamp=e.get("timestamp"), source=e.get("source"), text=canvas.message_text(e))
                for e in sorted(events, key=lambda e: e.get("timestamp") or "")
                if e.get("kind") == "MessageEvent" and canvas.message_text(e)]
    goal = stores.goal(cid)
    project = row.get("project") or ""
    if not project or os.path.isabs(project) or ".." in project.split("/"):
        raise ValueError("room has no unambiguous project")
    canonical = os.path.join(panel.PROJECTS_ROOT, project)
    top = os.path.realpath(panel.PROJECTS_ROOT)
    if os.path.commonpath([top, os.path.realpath(canonical)]) != top or os.path.realpath(canonical) == top:
        raise ValueError("project is outside the projects root")
    root = config.canvas_to_host(records.worktree_here(row.get("workdir") or goal.get("worktree") or ""), panel.PROJECTS_ROOT)
    if root and os.path.isdir(os.path.join(root, project)):
        root = os.path.join(root, project)
    owners = [cid]
    subject = str(row.get("review_of") or goal.get("review_of") or "")
    owners.extend(r["cid"] for r in current if subject and r["cid"].startswith(subject) and project in work.projects_of(r))
    natives = [os.path.realpath(os.path.join(panel.PROJECTS_ROOT, ".worktrees", owner)) + os.sep for owner in owners]
    if root and os.path.realpath(root) != os.path.realpath(canonical) and not any(os.path.realpath(root).startswith(native) for native in natives):
        raise ValueError("room workdir is outside its project/worktree")
    trees = [root] if root and os.path.isdir(root) else []
    owned = fs.read_json(os.path.join(store(), "projects.json"), {}, dict)
    if project in owned and os.path.isdir(canonical):
        trees.append(canonical)
    tracked = fs.read_json(os.path.join(store(), "rooms.json"), {}, dict).get(cid, {})
    base = tracked.get("base") or (work.git_head(canonical) if os.path.isdir(canonical) else None)
    return work.capture(store(), cid, row, goal, messages, trees, base=base,
                        max_bytes=settings.get("rooms.agent_result_max_mb") * 1024 * 1024)


def _dispose(target, cids):
    # The panel owns room deletion, key revocation and native worktree teardown.
    for cid in cids:
        current = next((r for r in agentwork_rows() if r["cid"] == cid), None)
        if current is None:
            continue
        if current.get("status") not in {"finished", "stopped", "error"}:
            raise OSError("room resumed before cleanup")
        token = fs.read_text(panel.PANEL_TOKEN_FILE).strip()
        req = urllib.request.Request("http://127.0.0.1:%s/api/dash/room" % panel.PORT,
                                     data=json.dumps(dict(action="delete", cid=cid, why="agent-work archived result", agent_result_sha256=work.result(store(), cid)["artifact_sha256"])).encode(),
                                     headers={"Content-Type": "application/json", "X-Panel-Token": token}, method="POST")
        with urllib.request.urlopen(req, timeout=180) as response:
            if not json.loads(response.read()).get("ok"):
                raise OSError("panel refused room cleanup")
    # Refuse foreign git worktrees; remove only the captured room trees, never arbitrary paths.
    listing = work._agentwork_git(target, "worktree", "list", "--porcelain").decode()
    for line in listing.splitlines():
        if not line.startswith("worktree "):
            continue
        recorded = line[len("worktree "):]
        here = config.canvas_to_host(records.worktree_here(recorded), panel.PROJECTS_ROOT)
        if os.path.realpath(here) == os.path.realpath(target):
            continue
        allowed = [os.path.realpath(os.path.join(panel.PROJECTS_ROOT, ".worktrees", cid)) + os.sep for cid in cids]
        if not any(os.path.realpath(here).startswith(prefix) for prefix in allowed):
            raise OSError("project has a worktree outside its archived rooms")
        work._agentwork_git(target, "worktree", "remove", "--force", recorded)
        if os.path.isdir(here):
            # Git may only deregister a foreign-host spelling; remove its validated local view too.
            shutil.rmtree(here)
    shutil.rmtree(target)


def _capture_tracked(current, tracked):
    """Capture the result of every tracked room that ended. A capture that failed `rooms.result_capture_tries` times for a room at one status and
    updated time is given up with one note and not tried again until either changes (a room with no result tree cannot gain one by retrying).
    The failures are kept in `capture-failures.json` next to rooms.json, `{cid: {n, status, updated, given_up}}`; a success or a room that is no
    longer tracked drops its entry. The cleanup that waits on the capture is not changed: it asks for its own forced capture."""
    path = os.path.join(store(), "capture-failures.json")
    marks = fs.read_json(path, {}, dict)
    kept = {cid: mark for cid, mark in marks.items() if cid in tracked and isinstance(mark, dict)}
    limit = settings.get("rooms.result_capture_tries")
    for row in current:
        cid = row["cid"]
        if cid not in tracked or row.get("status") not in {"finished", "stopped", "error"}:
            continue
        mark = kept.get(cid) or {}
        if mark and (mark.get("status"), mark.get("updated")) != (row.get("status"), row.get("updated")):
            mark = {}
            kept.pop(cid, None)                       # the room changed: it is tried again from the first failure
        if mark.get("given_up"):
            continue
        try:
            snapshot(cid)
        except Exception as error:
            tries = int(mark.get("n") or 0) + 1
            panel.note_action("room result capture failed", cid, str(error)[:200])
            mark = dict(n=tries, status=row.get("status"), updated=row.get("updated"), given_up=tries >= limit)
            kept[cid] = mark
            if mark["given_up"]:
                panel.note_action("room result capture given up", cid,
                                  "%d failed tries; not tried again until the room's status or updated time changes: %s" % (tries, str(error)[:120]))
        else:
            kept.pop(cid, None)
    if kept != marks:
        fs.write_json(path, kept)


def _sweep_agentwork():
    owned = fs.read_json(os.path.join(store(), "projects.json"), {}, dict)
    tracked = fs.read_json(os.path.join(store(), "rooms.json"), {}, dict)
    if (not any(not entry.get("removed_at") for entry in owned.values()) and not tracked and
            not fs.names(os.path.join(store(), "results"))):
        return []  # No work or retained artifacts need a dashboard census.
    held = []
    current = agentwork_rows()
    work.prune_results(store(), {r["cid"] for r in current}, settings.get("rooms.backup_keep_days"))
    tracked = fs.read_json(os.path.join(store(), "rooms.json"), {}, dict)
    _capture_tracked(current, tracked)
    work.observe_active(store(), {p for r in current if r.get("status") not in {"finished", "stopped", "error"} or r.get("live") for p in work.projects_of(r)})
    try:
        for name, entry in owned.items():
            if entry.get("removed_at"):
                continue
            mine = [r for r in current if name in work.projects_of(r)]
            if not mine and not entry.get("ended_at"):
                continue
            if any(r.get("status") not in {"finished", "stopped", "error"} for r in mine):
                continue
            got, why = holds.hold(panel.SNAP_DIR, name, holds.PROJECT, "agent-work-gc", "temporary result capture and cleanup", hours=1)
            if got:
                held.append(name)
        if not held:
            return []
        return work.sweep_projects(store(), panel.PROJECTS_ROOT, agentwork_rows(), lambda cid: snapshot(cid, force=True),
                          cleanup_minutes=settings.get("rooms.agent_project_cleanup_minutes"), allowed=held, dispose=_dispose)
    finally:
        for name in held:
            holds.give_back(panel.SNAP_DIR, name, holds.PROJECT)


def sweep():
    with fs.path_lock(os.path.join(store(), "execution.lock")):
        return _sweep_agentwork()


@contextmanager
def deletion_guard(cid, archived_sha=None):
    saved = work.result(store(), cid)
    owned = fs.read_json(os.path.join(store(), "projects.json"), {}, dict)
    entry = owned.get((saved.get("room") or {}).get("project"), {})
    # Own GC has already persisted deleting_at under this same lock. Starts/resumes
    # now refuse the project, allowing its recursive HTTP delete without deadlock.
    if archived_sha and entry.get("deleting_at") and saved.get("artifact_sha256") == archived_sha:
        yield
    else:
        with fs.path_lock(os.path.join(store(), "execution.lock")):
            yield


def _branch_tip(project, branch):
    """The sha `branch` points at in `project` on this host, "" when it cannot be read (no branch, no repository): the
    `final_head` of the terminal record is best-effort, exactly as the panel's own git runner answered it before - a room
    whose branch is gone records no head, it does not refuse the delete. On the host through the one non-legacy projects
    root (`config.projects_root`): the terminal record must not grow a fresh dependency on the review-server shim."""
    folder = os.path.join(config.projects_root(), project)
    try:
        out = subprocess.run(["git", "-c", "safe.directory=" + folder, "-C", folder,
                               "rev-parse", "--verify", "refs/heads/" + branch],
                              capture_output=True, text=True, timeout=60)
        return out.stdout or ""
    except Exception:                                          # noqa: BLE001
        return ""


def _save_terminal(cid, tags):
    goal = stores.goal(cid)
    tags = tags or {}
    if not goal and work.terminal_result(store(), cid):
        return  # a repeated delete may have only the Canvas tags left
    projects = records.row_projects(goal) or work.projects_of(tags)
    task = goal.get("task") or tags.get("task") or ""
    if not projects and not task:
        return
    branch = goal.get("branch") or tags.get("branch") or ""
    head = goal.get("merged_head") or ""
    if (not head and len(projects) == 1 and branch and not (places.superseded_why(goal) or places.ended_reason(goal, tags))
            and not os.path.isabs(projects[0]) and ".." not in projects[0].split("/")):
        tip = _branch_tip(projects[0], branch).strip()
        if re.fullmatch(r"[0-9a-f]{40}", tip):
            head = tip
    landing = goal.get("merged_commit") or ""
    if landing:
        for merge in reversed(goal.get("merge_records") or []):
            match = next((sha for sha in merge.get("shas", []) if sha.startswith(landing)), "")
            if match:
                landing = match
                break
    work.save_terminal(store(), cid, dict(
        projects=projects, task=task, branch=branch, final_head=head, landing_sha=landing,
        parent=goal.get("inherit_of") or goal.get("review_of") or tags.get("inheritof") or tags.get("reviewof") or "",
        outcome=goal.get("outcome") or "", review_verdict=goal.get("review_verdict") or "",
        review_head=goal.get("review_ok_head") or goal.get("review_head") or "",
        check_evidence=goal.get("check_evidence"),
        suite_gate={"branch_head": goal.get("test_head") or "", "green": goal.get("test_green"),
                    "unmeasured_branch_head": goal.get("test_unmeasured_head") or ""},
    ))


def before_delete(cid, archived_sha=None, tags=None):
    """Capture the terminal record and any tracked artifact before Canvas removes the room."""
    _save_terminal(cid, tags)
    path = os.path.join(store(), "projects.json")
    owned = fs.read_json(path, {}, dict)
    tracked = fs.read_json(os.path.join(store(), "rooms.json"), {}, dict)
    if not owned and cid not in tracked:
        return
    current = next((r for r in agentwork_rows() if r["cid"] == cid), None)
    if not current:
        return
    project = current.get("project")
    if project not in owned and cid not in tracked:
        return
    # Our own cleanup holds execution.lock across its HTTP delete; avoid re-entering from
    # the server thread only when it supplies the immutable artifact already captured.
    saved = work.result(store(), cid)
    if archived_sha and owned.get(project, {}).get("deleting_at") and saved.get("artifact_sha256") == archived_sha:
        work.chunk(store(), cid, 0, archived_sha)
        return
    with fs.path_lock(os.path.join(store(), "execution.lock")):
        snapshot(cid, force=True)
        if project not in owned:
            return
        with fs.path_lock(path):
            owned = fs.read_json(path, {}, dict)
            entry = owned[project]
            entry["room_ids"] = sorted(set(entry.get("room_ids", [])) | {cid})
            peers = [r for r in agentwork_rows() if project in work.projects_of(r) and r["cid"] != cid]
            if all(r.get("status") in {"finished", "stopped", "error"} for r in peers):
                entry.setdefault("ended_at", time.time())
            fs.write_json(path, owned)


def agentwork_answer(data):
    try:
        cid = str(data.get("cid") or "")
        action = data.get("action")
        if action == "upload":
            if data.get("overwrite"):
                raise ValueError("upload never overwrites existing files")
            uploaded = work.upload(store(), panel.PROJECTS_ROOT, data.get("project"), data.get("files"), agentwork_rows,
                                   max_bytes=settings.get("rooms.agent_upload_max_mb") * 1024 * 1024)
            return dict(ok=True, **uploaded), 200
        if action == "result":
            with fs.path_lock(os.path.join(store(), "execution.lock")):
                return dict(ok=True, result=snapshot(cid)), 200
        if action == "download":
            return dict(ok=True, **work.chunk(store(), cid, data.get("offset", 0), data.get("sha256"))), 200
        return dict(ok=False, error="action must be upload, result or download"), 400
    except (ValueError, OSError, KeyError) as error:
        return dict(ok=False, error=str(error)[:300]), 409


def start():
    def loop():
        while True:
            try:
                removed = sweep()
                if removed:
                    panel.note_action("temporary projects cleaned", ", ".join(removed), "results retained in agent-work store")
            except Exception as error:
                print("agent-work cleanup failed: %s" % str(error)[:300], flush=True)
            time.sleep(settings.get("rooms.agent_project_poll_seconds"))
    threading.Thread(target=loop, daemon=True, name="agent-work-cleanup").start()
