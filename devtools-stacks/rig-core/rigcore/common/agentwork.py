"""Durable room results and explicitly owned temporary projects. No prefix-based deletion.

Archives live outside the project being removed. A failed capture or a live room keeps the
project. Files and git history are saved before removal; result downloads never extract a tar.
"""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import time
from contextlib import contextmanager

from rigcore.common import filestore as fs

ID = re.compile(r"^[a-zA-Z0-9-]{8,64}$")
PROJECT = re.compile(r"^agent-[a-z0-9-]{1,40}$")


def projects_of(row):
    from rigcore.common.places import room_projects
    return room_projects(row.get("project"), row.get("projects"))


def store_dir():
    from rigcore.common import config
    return config.rig_setting("AGENT_WORK_DIR", os.path.join(config.SNAP_DIR, "agent-work"))


@contextmanager
def project_execution(projects):
    """Serialize every temporary room create/resume with project removal, then recheck ownership."""
    names = [str(p) for p in projects or [] if p]
    folder = store_dir()
    entries = fs.read_json(os.path.join(folder, "projects.json"), {}, dict)
    tracked = fs.read_json(os.path.join(folder, "rooms.json"), {}, dict)
    tracked_projects = {r.get("project") for r in tracked.values()}
    if not any(p in entries or p in tracked_projects for p in names):
        yield
        return
    with fs.path_lock(os.path.join(folder, "execution.lock")):
        current = fs.read_json(os.path.join(folder, "projects.json"), {}, dict)
        if any(current.get(p, {}).get("removed_at") or current.get(p, {}).get("deleting_at") for p in names):
            raise OSError("temporary project was cleaned up; start a new task")
        yield


def register(store, project, path, now=None):
    if not PROJECT.fullmatch(project) or os.path.islink(path):
        raise ValueError("not an owned temporary project")
    with fs.path_lock(os.path.join(store, "projects.json")):
        rows = fs.read_json(os.path.join(store, "projects.json"), {}, dict)
        stat = os.stat(path)
        rows[project] = dict(project=project, path=os.path.realpath(path), device=stat.st_dev, inode=stat.st_ino, created_at=now or time.time())
        fs.write_json(os.path.join(store, "projects.json"), rows)


def observe_active(store, names):
    path = os.path.join(store, "projects.json")
    with fs.path_lock(path):
        projects = fs.read_json(path, {}, dict)
        for name in names:
            if name in projects:
                projects[name].pop("ended_at", None)
        fs.write_json(path, projects)


def _git(tree, *args):
    got = subprocess.run(["git", "-c", "safe.directory=" + tree, "-C", tree, *args], capture_output=True, timeout=120)
    if got.returncode:
        raise OSError(got.stderr.decode("utf-8", "replace")[:300])
    return got.stdout


def capture(store, cid, row, goal, messages, trees, base=None, max_bytes=256 * 1024 * 1024):
    """Snapshot actual files, uncommitted work and repository refs, returning a durable manifest."""
    if not ID.fullmatch(cid):
        raise ValueError("invalid room id")
    dest = os.path.join(store, "results", cid)
    os.makedirs(dest, mode=0o700, exist_ok=True)
    os.chmod(dest, 0o700)
    changes, commits = [], []
    archive = io.BytesIO()
    excluded = {".git", "node_modules", "vendor", ".venv", "__pycache__"}
    total = 0
    for tree in dict.fromkeys(trees):
        for here, dirs, files in os.walk(tree, followlinks=False):
            dirs[:] = [d for d in dirs if d not in excluded]
            for name in files:
                if name not in excluded:
                    total += os.lstat(os.path.join(here, name)).st_size
                    if total > max_bytes:
                        raise OSError("result exceeds configured size limit; project retained for direct retrieval")
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        for index, tree in enumerate(dict.fromkeys(trees)):
            if not os.path.isdir(tree):
                raise OSError("result tree disappeared: " + tree)
            commits.append(_git(tree, "rev-parse", "HEAD").decode().strip())
            ref = _git(tree, "merge-base", "HEAD", base).decode().strip() if base else "HEAD"
            changes.append(dict(tree=index, status=_git(tree, "status", "--porcelain=v1").decode("utf-8", "replace"),
                                head=commits[-1], base=ref,
                                changed_files=_git(tree, "diff", ref, "--name-status").decode("utf-8", "replace").splitlines(),
                                diff=_git(tree, "diff", ref, "--binary").decode("utf-8", "replace")))
            # Bundle is built in the result folder, never in the project that will be removed.
            bundle = os.path.join(dest, "repo-%d.bundle" % index)
            if os.path.exists(bundle):
                os.unlink(bundle)
            _git(tree, "bundle", "create", bundle, "--all")
            total += os.path.getsize(bundle)
            if total > max_bytes:
                raise OSError("git history exceeds configured result size limit; project retained")
            tar.add(bundle, arcname="git/repo-%d.bundle" % index)
            def keep(info):
                parts = info.name.split("/")
                return None if any(p in excluded for p in parts) else info
            tar.add(tree, arcname="trees/%d" % index, filter=keep)
        metadata = json.dumps(dict(room=row, goal=goal, messages=messages, changes=changes), ensure_ascii=False).encode()
        member = tarfile.TarInfo("room.json")
        member.size = len(metadata)
        member.mode = 0o600
        tar.addfile(member, io.BytesIO(metadata))
    payload = archive.getvalue()
    if not trees:
        raise OSError("no result tree available")
    digest = hashlib.sha256(payload).hexdigest()
    artifact = os.path.join(dest, "files-%s.tar.gz" % digest)
    fs.atomic_write(artifact, payload, mode=0o600)
    agent_messages = [m for m in messages if m.get("source") == "agent"]
    manifest = dict(version=1, cid=cid, captured_at=time.time(), room=row, outcome=goal.get("outcome"),
                    outcome_note=goal.get("outcome_note"), branch=goal.get("branch") or row.get("branch"),
                    messages=messages, last_message=agent_messages[-1] if agent_messages else None,
                    changes=changes, commits=commits, artifact_bytes=len(payload),
                    artifact_sha256=hashlib.sha256(payload).hexdigest())
    fs.write_json(os.path.join(dest, "result.json"), manifest, mode=0o600)
    return manifest


def result(store, cid):
    if not ID.fullmatch(cid):
        raise ValueError("invalid room id")
    return fs.read_json(os.path.join(store, "results", cid, "result.json"), {}, dict)


def chunk(store, cid, offset=0, sha256=None):
    info = result(store, cid)
    if not info or not isinstance(offset, int) or offset < 0:
        raise ValueError("result missing or invalid offset")
    digest = sha256 or info["artifact_sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid artifact digest")
    path = os.path.join(store, "results", cid, "files-%s.tar.gz" % digest)
    size = os.path.getsize(path)
    with open(path, "rb") as handle:
        handle.seek(offset)
        data = handle.read(512 * 1024)
    return dict(data=base64.b64encode(data).decode(), offset=offset, next_offset=offset + len(data),
                eof=offset + len(data) >= size, sha256=digest)


def prune(store, present, keep_days, now=None):
    """Expire saved results only after their room is gone and the backup retention has passed."""
    now = time.time() if now is None else now
    folder = os.path.join(store, "results")
    removed = []
    for cid in fs.names(folder):
        target = os.path.join(folder, cid)
        if not ID.fullmatch(cid) or cid in present or os.path.islink(target) or not os.path.isdir(target):
            continue
        info = result(store, cid)
        if info and now - float(info.get("captured_at", now)) > keep_days * 24 * 60 * 60:
            shutil.rmtree(target)
            removed.append(cid)
    if removed:
        path = os.path.join(store, "rooms.json")
        with fs.path_lock(path):
            tracked = fs.read_json(path, {}, dict)
            fs.write_json(path, {cid: entry for cid, entry in tracked.items() if cid not in removed})
    return removed


def sweep(store, projects_root, rows, snapshot, cleanup_minutes=60, now=None, allowed=None, dispose=None):
    """Observe an end once, snapshot all rooms, then remove only an owned direct-child project.

Any nonterminal room, unreadable state or failed snapshot prevents deletion. The caller must
hold the project lease against dispatch before invoking this function.
"""
    now = time.time() if now is None else now
    if not 30 <= cleanup_minutes <= 60:
        raise ValueError("cleanup_minutes must be 30..60")
    path = os.path.join(store, "projects.json")
    removed = []
    with fs.path_lock(path):
        projects = fs.read_json(path, {}, dict)
        for name, entry in projects.items():
            if entry.get("removed_at") or (allowed is not None and name not in allowed):
                continue
            rooms = [r for r in rows if name in projects_of(r)]
            if not rooms and entry.get("ended_at"):
                rooms = [dict(cid=cid, status="finished") for cid in entry.get("room_ids", []) if result(store, cid)]
            if not rooms or any(r.get("status") not in {"finished", "stopped", "error"} or r.get("live") for r in rooms):
                entry.pop("ended_at", None)
                continue
            entry.setdefault("ended_at", now)
            entry["room_ids"] = sorted(set(entry.get("room_ids", [])) | {r["cid"] for r in rooms})
            # Capture before the normal room GC has a chance to remove conversations/worktrees.
            try:
                for room in rooms:
                    saved = result(store, room["cid"])
                    if not saved or (saved.get("room") or {}).get("status") != room["status"] or now >= entry["ended_at"] + cleanup_minutes * 60:
                        snapshot(room["cid"])
                if now < entry["ended_at"] + cleanup_minutes * 60:
                    continue
                target = os.path.join(projects_root, name)
                if not PROJECT.fullmatch(name) or os.path.islink(target) or os.path.realpath(target) != entry["path"] or os.path.dirname(os.path.realpath(target)) != os.path.realpath(projects_root):
                    raise ValueError("temporary project ownership/path changed")
                stat = os.stat(target)
                if (stat.st_dev, stat.st_ino) != (entry.get("device"), entry.get("inode")):
                    raise ValueError("temporary project directory was replaced")
                entry.setdefault("deleting_at", now)
                fs.write_json(path, projects)   # Persist the refusal for stale creators before removing any tree.
                if dispose:
                    dispose(target, entry["room_ids"])
                else:
                    shutil.rmtree(target)
                entry["removed_at"] = now
                removed.append(name)
                entry.pop("error", None)
            except (OSError, ValueError, KeyError) as error:
                entry["error"] = str(error)[:300]
        fs.write_json(path, projects)
    return removed
