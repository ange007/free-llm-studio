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
import secrets
import shutil
import subprocess
import tarfile
import time
from contextlib import contextmanager

import rigcore.common.filestore as fs

ID = re.compile(r"^[a-zA-Z0-9-]{8,64}$")
PROJECT = re.compile(r"^agent-[a-z0-9-]{1,40}$")


def projects_of(row):
    import rigcore.common.places as _places
    return _places.room_projects(row.get("project"), row.get("projects"))


def store_dir():
    import rigcore.common.config as config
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


def _agentwork_git(tree, *args, input=None, index=None):
    env = dict(os.environ, GIT_INDEX_FILE=index) if index else None
    got = subprocess.run(["git", "-c", "safe.directory=" + tree, "-C", tree, *args], input=input, env=env,
                         capture_output=True, timeout=120)
    if got.returncode:
        raise OSError(got.stderr.decode("utf-8", "replace")[:300])
    return got.stdout


def git_head(tree):
    """An unborn git repository has no head; unreadable/corrupt repositories still fail."""
    try:
        return _agentwork_git(tree, "rev-parse", "--verify", "HEAD").decode().strip()
    except OSError:
        if _agentwork_git(tree, "rev-list", "--all").strip():
            raise
        _agentwork_git(tree, "symbolic-ref", "HEAD")
        return None


def upload(store, projects_root, project, files, rooms, max_bytes=16 * 1024 * 1024):
    """Install a validated input batch in an unused owned project and commit exactly its bytes.

    A private index avoids filters/hooks and keeps the real index unchanged until the final
    install. A failed install restores the prior files/index; unreachable git objects are harmless.
    """
    if not isinstance(project, str) or not PROJECT.fullmatch(project):
        raise ValueError("upload requires an explicitly temporary project")
    if not isinstance(files, list) or not 1 <= len(files) <= 100:
        raise ValueError("upload requires 1-100 files")
    with fs.path_lock(os.path.join(store, "execution.lock")):
        entries = fs.read_json(os.path.join(store, "projects.json"), {}, dict)
        entry = entries.get(project)
        target = os.path.join(projects_root, project)
        if not entry or entry.get("removed_at") or entry.get("deleting_at"):
            raise ValueError("temporary project is absent or being cleaned up")
        if (os.path.islink(target) or os.path.realpath(target) != entry.get("path") or
                os.path.dirname(os.path.realpath(target)) != os.path.realpath(projects_root)):
            raise ValueError("temporary project ownership/path changed")
        stat = os.stat(target)
        if (stat.st_dev, stat.st_ino) != (entry.get("device"), entry.get("inode")):
            raise ValueError("temporary project directory was replaced")
        current = rooms()
        if not isinstance(current, list) or any(not isinstance(row, dict) for row in current):
            raise OSError("room state is unreadable")
        tracked = fs.read_json(os.path.join(store, "rooms.json"), {}, dict)
        if (entry.get("room_ids") or entry.get("ended_at") or
                any(project in projects_of(row) for row in current) or
                any(row.get("project") == project for row in tracked.values())):
            raise ValueError("upload must precede every associated room launch")
        if os.path.islink(os.path.join(target, ".git")) or not os.path.isdir(os.path.join(target, ".git")):
            raise ValueError("temporary project must be its canonical git checkout")
        if _agentwork_git(target, "rev-parse", "--show-toplevel").decode().strip() != os.path.realpath(target):
            raise ValueError("temporary project is not the repository root")
        if _agentwork_git(target, "--no-optional-locks", "status", "--porcelain=v1", "--untracked-files=all").strip():
            raise ValueError("temporary project must have a clean git working tree and index")
        validated, names, total = [], set(), 0
        for item in files:
            if not isinstance(item, dict):
                raise ValueError("invalid upload file")
            name, encoded, digest = item.get("path"), item.get("data"), item.get("sha256")
            if (not isinstance(name, str) or not name or name.startswith("/") or "\\" in name or ":" in name or
                    any(ord(c) < 32 or ord(c) == 127 for c in name)):
                raise ValueError("file path must be a relative POSIX path")
            parts = name.split("/")
            lowered = [part.casefold() for part in parts]
            if (any(part in {"", ".", ".."} or part.casefold() in {".git", ".agent", ".freellm", ".rig"} for part in parts) or
                    lowered[:2] == ["docs", "tasks"]):
                raise ValueError("file path contains a reserved or unsafe component")
            if name in names:
                raise ValueError("duplicate upload path")
            names.add(name)
            if (not isinstance(encoded, str) or len(encoded) > ((max_bytes + 2) // 3) * 4 or
                    not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
                raise ValueError("invalid upload encoding, checksum or size")
            try:
                payload = base64.b64decode(encoded, validate=True)
            except ValueError as error:
                raise ValueError("invalid base64 upload") from error
            total += len(payload)
            if total > max_bytes:
                raise ValueError("upload exceeds configured size limit")
            if hashlib.sha256(payload).hexdigest() != digest:
                raise ValueError("upload checksum mismatch")
            here = target
            for part in parts:
                here = os.path.join(here, part)
                if os.path.islink(here):
                    raise ValueError("upload path traverses a symlink")
                if os.path.lexists(here) and (here == os.path.join(target, name) or not os.path.isdir(here)):
                    raise ValueError("upload never overwrites an existing path")
            validated.append((name, payload, digest))
        if any("/".join(name.split("/")[:n]) in names for name in names for n in range(1, len(name.split("/")))):
            raise ValueError("upload paths conflict")
        head = _agentwork_git(target, "rev-parse", "HEAD").decode().strip()
        index_path = os.path.join(target, ".git", "index")
        if os.path.islink(index_path):
            raise ValueError("git index must not be a symlink")
        old_index = fs.read_bytes(index_path)
        if old_index is None:
            raise OSError("git index could not be read")
        private_index = os.path.join(store, "upload-index-" + secrets.token_hex(12))
        created, directories, index_installed, ref_attempted = [], [], False, False
        try:
            fs.atomic_write(private_index, old_index, mode=0o600)
            for name, payload, digest in validated:
                blob = _agentwork_git(target, "hash-object", "-w", "--stdin", input=payload).decode().strip()
                _agentwork_git(target, "update-index", "--add", "--cacheinfo", "100644", blob, name, index=private_index)
            tree = _agentwork_git(target, "write-tree", index=private_index).decode().strip()
            commit = _agentwork_git(target, "-c", "user.name=free-llm upload", "-c", "user.email=upload@localhost",
                          "-c", "commit.gpgsign=false", "commit-tree", tree, "-p", head,
                          "-m", "Add task input files").decode().strip()
            answer = dict(project=project, commit=commit, files=[dict(path=n, size=len(p), sha256=d) for n, p, d in validated])
            for name, payload, digest in validated:
                destination = os.path.join(target, name)
                parent = os.path.dirname(destination)
                missing = []
                while not os.path.exists(parent):
                    missing.append(parent)
                    parent = os.path.dirname(parent)
                for folder in reversed(missing):
                    os.mkdir(folder)
                    directories.append(folder)
                created.append(destination)
                fs.atomic_write(destination, payload, mode=0o644)
            index_installed = True
            fs.atomic_write(index_path, fs.read_bytes(private_index), mode=0o644)
            ref_attempted = True
            _agentwork_git(target, "-c", "core.hooksPath=/dev/null", "update-ref", "HEAD", commit, head)
            return answer
        except Exception as error:
            # A command can time out after the atomic ref update succeeded.
            if ref_attempted and _agentwork_git(target, "rev-parse", "HEAD").decode().strip() == commit:
                return answer
            if index_installed:
                fs.atomic_write(index_path, old_index, mode=0o644)
            for path in reversed(created):
                if os.path.lexists(path):
                    os.unlink(path)
            for folder in reversed(directories):
                os.rmdir(folder)
            if isinstance(error, subprocess.TimeoutExpired):
                raise OSError("upload git operation timed out") from error
            raise
        finally:
            if os.path.exists(private_index):
                os.unlink(private_index)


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
            head = git_head(tree)
            commits.append(head)
            ref = (_agentwork_git(tree, "merge-base", "HEAD", base).decode().strip() if base else "HEAD") if head else None
            diff_args = (ref,) if ref else ()
            staged = _agentwork_git(tree, "diff", "--cached", "--binary").decode("utf-8", "replace") if not head else ""
            changed = _agentwork_git(tree, "diff", *diff_args, "--name-status").decode("utf-8", "replace")
            if not head:
                changed += _agentwork_git(tree, "diff", "--cached", "--name-status").decode("utf-8", "replace")
            changes.append(dict(tree=index, status=_agentwork_git(tree, "status", "--porcelain=v1").decode("utf-8", "replace"),
                                head=commits[-1], base=ref,
                                changed_files=changed.splitlines(),
                                diff=staged + _agentwork_git(tree, "diff", *diff_args, "--binary").decode("utf-8", "replace")))
            # Bundle is built in the result folder, never in the project that will be removed.
            bundle = os.path.join(dest, "repo-%d.bundle" % index)
            if os.path.exists(bundle):
                os.unlink(bundle)
            if head:
                _agentwork_git(tree, "bundle", "create", bundle, "--all")
                total += os.path.getsize(bundle)
                if total > max_bytes:
                    raise OSError("git history exceeds configured result size limit; project retained")
                tar.add(bundle, arcname="git/repo-%d.bundle" % index)
            else:
                metadata = json.dumps(dict(head=_agentwork_git(tree, "symbolic-ref", "HEAD").decode().strip(),
                                           staged_diff=staged, status=changes[-1]["status"])).encode()
                member = tarfile.TarInfo("git/repo-%d-unborn.json" % index)
                member.size = len(metadata)
                member.mode = 0o600
                tar.addfile(member, io.BytesIO(metadata))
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


def _terminal_path(store, cid):
    if not ID.fullmatch(cid):
        raise ValueError("invalid room id")
    return os.path.join(store, "results", cid, "terminal.json")


def terminal_result(store, cid):
    return fs.read_json(_terminal_path(store, cid), {}, dict)


def save_terminal(store, cid, record):
    """The compact pre-delete record shares the result directory and its retention."""
    prior = terminal_result(store, cid)
    manifest = dict(record, version=1, cid=cid)
    if prior and {key: value for key, value in prior.items() if key != "captured_at"} == manifest:
        return
    fs.write_json(_terminal_path(store, cid), dict(manifest, captured_at=time.time()), mode=0o600)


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


def prune_results(store, present, keep_days, now=None):
    """Expire saved results only after their room is gone and the backup retention has passed."""
    now = time.time() if now is None else now
    folder = os.path.join(store, "results")
    removed = []
    for cid in fs.names(folder):
        target = os.path.join(folder, cid)
        if not ID.fullmatch(cid) or cid in present or os.path.islink(target) or not os.path.isdir(target):
            continue
        terminal = terminal_result(store, cid)
        captures = [float(info.get("captured_at", now)) for info in (result(store, cid), terminal) if info]
        if captures and now - max(captures) > keep_days * 24 * 60 * 60:
            shutil.rmtree(target)
            removed.append(cid)
    if removed:
        path = os.path.join(store, "rooms.json")
        with fs.path_lock(path):
            tracked = fs.read_json(path, {}, dict)
            fs.write_json(path, {cid: entry for cid, entry in tracked.items() if cid not in removed})
    return removed


def sweep_projects(store, projects_root, rows, snapshot, cleanup_minutes=60, now=None, allowed=None, dispose=None):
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
