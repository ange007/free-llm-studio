"""`rigcore.common.taskstore` - the one WRITER of the task store: the git reference `refs/rig/tasks` of a project's repository.

Design: docs/research/2026-10-23-rig-bookkeeping-off-project-branches-design.md (C1, C2). The store holds `docs/TASKS/**` (the queue,
`proposed/`, `done/`, `rejected/`, `evidence/`, `plans/`, `notes/`, `outside/`) and the rig's `rig/shamap/**`. It is a reference, not a
branch, so a clone, `push --all` and `git branch` never see it. This module is inert until a project is cut over (step 9): nothing writes
it but this module's own callers (the `rig-taskstore` CLI and the tests); readers keep asking the base branch (`taskfile.place_rev`).

A commit touches no work tree, no HEAD and no index of the project: a private `GIT_INDEX_FILE`, `read-tree <tip>`, `hash-object -w`,
`update-index --index-info`, `write-tree`, `commit-tree -p <tip>`, and ONE compare-and-swap `update-ref refs/rig/tasks <new> <tip>` (the
plumbing `host-scripts/overseer_drafts.py` already uses). There is no scratch worktree: one costs 8-22 s per task move today.

    commit(root, changes, message, author=None, rig=False) -> (sha, why)
        changes = {rel: (expected, text)}; `expected` is the blob the writer SAW at that path (40 hex), `NEW` (the path must not exist) or
        `ANY` (only for appends that cannot lose text: evidence, set-aside copies); `text` None removes the path. A path whose tip blob is
        not the expected one is refused: "<rel> changed meanwhile". The compare-and-swap on the tip protects only the tip, so it is not
        what protects content: when the tip moved for ANOTHER path the commit is simply made again on the new tip.
    update(root, fn, message, ...) -> (sha, why)        `fn(view)` reads the store and returns {rel: text}; re-read and recomputed when a
        path it read changed meanwhile (3 tries). The blob each path was read at becomes its expected blob.
    store_read / paths / tip / blobs_at, sync (the on-disk copy), seed_blob / merge_text / close_task (the three-way merge-back of step 6)

Two forms, as in `common.taskdone`: the Python form above (a process that sees the tree) and the SCRIPT form (`commit_steps` and
`parse_said`) for the bridge, which reaches projects only through the canvas shell. In the script form the contents go in FILES, never in
arguments: each file is appended in chunks whose base64 text is at most 64 KB (`printf %s <b64> | base64 -d >> .git/rig-tasks-in/<token>/<n>`),
then `hash-object -w <file>`. A single shell argument is capped at 128 KB.

The lock is `<git dir>/rig-tasks.lock` (git itself owns `refs/rig/tasks.lock` while it updates the ref, so the design's name cannot be
used). It is held for milliseconds. The checkout is shared over NFS by three hosts, so no process list can prove a holder dead: its AGE can,
and one older than `LOCK_STALE_S` is a dead writer's and is removed.

Standard library only, plus `taskfile` (what the store holds). Never raises on a git failure: a failure is `("", why)`.
"""
import base64
import contextlib
import hashlib
import os
import re
import shlex
import shutil
import socket
import subprocess
import tempfile
import time

import rigcore.common.filestore as _fs
import rigcore.common.taskfile as _taskfile

REF = _taskfile.TASKS_REF
ZERO = "0" * 40
NEW, ANY = "NEW", "ANY"                  # `expected` words besides a blob id
LOCK_STALE_S = 120                       # a lock older than this is a dead writer's
LOCK_WAIT_S = 20                         # how long a writer waits for a live lock
TRIES = 3                                # `update`: recomputations after a path changed meanwhile
CAS_TRIES = 5                            # `commit`: re-made on the new tip when the tip moved for another path
CHUNK = 48000                            # raw bytes per script chunk: 64000 base64 characters, under the 64 KB the design allows
IDENT = ("rig", "rig@localhost")
SHAMAP_PREFIX = "rig/shamap/"            # held by the store, never put on disk
OUTSIDE = "docs/TASKS/outside/"          # set-aside outside edits: held by the store, never put on disk
VIEW_STAMP = "rig-tasks-view.json"       # beside the git dir's own files: the tip and the blob laid down per path
_SAFE_REL = re.compile(r"^[A-Za-z0-9._@+=,-][A-Za-z0-9._@+=, /-]*$")
_BLOB_ID = re.compile(r"^[0-9a-f]{40}$")


# ------------------------------------------------------------------------------------------------------ git


def git(root, *args, data=None, env=None, timeout=60):
    """`(exit code, stdout bytes, stderr text)` of one git call in `root`; a call that cannot run is code 127."""
    environ = dict(os.environ)
    environ.update(env or {})
    try:
        done = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(root)] + list(args), input=data, capture_output=True,
                              timeout=timeout, env=environ)
    except (OSError, subprocess.SubprocessError) as error:
        return 127, b"", "%s: %s" % (type(error).__name__, str(error)[:120])
    return done.returncode, done.stdout, done.stderr.decode("utf-8", "replace")


def _stdout_text(out):
    return out.decode("utf-8", "replace").strip()


def undo_failed_advance(root, head, files):
    """The paths of `files` ({rel path: text or bytes; None removes it}) that a refused `merge --ff-only` of a commit made from them left written into the
    checkout `root`, put back to `head` - `[path]` of what was put back (`split.commit_files`). Measured 2026-11-20: the improvement filer's advance
    wrote the tree and the index, then failed on a lock the bridge's merge held ("remove the file manually to continue"); HEAD stayed, the new task file stayed
    STAGED, and the dispatcher held all 100 open tasks of that project (`canon_dirty`) for hours. Only while HEAD is still `head` (another writer's advance is never
    undone), and only a path whose content is what the commit wrote (or is gone, for a removal): the writer found each of them clean before."""
    code, out, _err = git(root, "rev-parse", "HEAD")
    if code != 0 or _stdout_text(out) != head:
        return []
    undone = []
    for rel, body in files.items():
        code, out, _err = git(root, "status", "--porcelain", "--", rel)
        if code != 0 or not _stdout_text(out):
            continue
        path = os.path.join(root, *rel.split("/"))
        there = _fs.read_bytes(path, None)
        if there != (None if body is None else body if isinstance(body, bytes) else str(body).encode("utf-8")):
            continue                                         # not what the commit wrote: somebody's edit, left as it is
        in_head = git(root, "cat-file", "-e", "%s:%s" % (head, rel))[0] == 0
        git(root, "reset", "-q", head, "--", rel)            # the index entry back to HEAD's (or none)
        if in_head:
            git(root, "checkout", "-q", head, "--", rel)
        elif there is not None:
            _fs.discard(path)
        undone.append(rel)
    return undone


def git_dir(root):
    """The absolute common git directory of the repository at `root` ("" when it is none): the same for a project's own tree and any worktree of it."""
    code, out, _err = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return _stdout_text(out) if code == 0 else ""


def blob_id(data):
    """The id git gives these bytes as a blob."""
    data = data if isinstance(data, bytes) else str(data).encode("utf-8")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def tip(root, ref=REF):
    """The commit `ref` names, "" when it does not exist."""
    code, out, _err = git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    return _stdout_text(out) if code == 0 else ""


def paths(root, prefix="", rev=None):
    """`{path: blob id}` of every file the store holds under `prefix` at `rev` (the tip by default); {} when there is no store."""
    rev = rev or tip(root)
    if not rev:
        return {}
    args = ["ls-tree", "-r", "-z", "--full-tree", rev] + (["--", prefix] if prefix else [])
    code, out, _err = git(root, *args)
    found = {}
    if code != 0:
        return found
    for row in out.decode("utf-8", "replace").split("\0"):
        meta, _tab, path = row.partition("\t")
        parts = meta.split()
        if len(parts) == 3 and parts[1] == "blob":
            found[path] = parts[2]
    return found


def blobs_at(root, rev, rels):
    """`{rel: blob id}` for the files among `rels` that exist at `rev`."""
    if not rev or not rels:
        return {}
    code, out, _err = git(root, "ls-tree", "-r", "-z", "--full-tree", rev, "--", *sorted(rels))
    found = {}
    if code == 0:
        for row in out.decode("utf-8", "replace").split("\0"):
            meta, _tab, path = row.partition("\t")
            parts = meta.split()
            if len(parts) == 3 and parts[1] == "blob" and path in rels:
                found[path] = parts[2]
    return found


def _cat(root, blob):
    code, out, _err = git(root, "cat-file", "blob", blob)
    return out if code == 0 else None


def store_read(root, rel, rev=None):
    """`(blob id, text)` of `rel` in the store, `("", None)` when the store or the path is missing. Writers read THIS, never the on-disk copy."""
    rev = rev or tip(root)
    blob = blobs_at(root, rev, {rel}).get(rel, "")
    data = _cat(root, blob) if blob else None
    return (blob, data.decode("utf-8", "replace")) if data is not None else ("", None)


def valid_rel(rel):
    """Whether `rel` may be a path of the store: relative, under a store path (or the shamap), no `..`, no `.git`, no glob or control characters."""
    rel = str(rel or "")
    if not _SAFE_REL.match(rel) or rel.endswith("/") or "//" in rel:
        return False
    parts = rel.split("/")
    if any(part in ("", ".", "..", ".git") for part in parts):
        return False
    return _taskfile.in_store(rel) or rel.startswith(SHAMAP_PREFIX)


# ------------------------------------------------------------------------------------------------------ the lock


@contextlib.contextmanager
def _store_locked(common, wait=None):
    path = os.path.join(common, "rig-tasks.lock")
    deadline = time.time() + (LOCK_WAIT_S if wait is None else wait)
    while True:
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            try:
                age = time.time() - os.stat(path).st_mtime
            except OSError:
                continue                                   # it was released between the two calls
            if age > LOCK_STALE_S:
                try:
                    os.remove(path)                        # two removers may both succeed: the compare-and-swap, not this lock, protects the content
                except OSError:
                    pass
                continue
            if time.time() > deadline:
                raise TimeoutError("the task store is locked by another writer")
            time.sleep(0.05)
            continue
        try:
            os.write(handle, ("%d %s %d\n" % (os.getpid(), socket.gethostname(), time.time())).encode("utf-8"))
        finally:
            os.close(handle)
        break
    try:
        yield
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def lock_age(root):
    """Seconds since the lock was taken, None when it is not held."""
    common = git_dir(root)
    try:
        return time.time() - os.stat(os.path.join(common, "rig-tasks.lock")).st_mtime
    except OSError:
        return None


# ------------------------------------------------------------------------------------------------------ writing


def _ident(author, committer=None):
    """The git identity variables: `author` is `(name, email)` or `(name, email, date)`; `committer` (the replay's: the original commit's own
    committer, so `%ct` of a store commit is the base commit's) defaults to the author."""
    author = tuple(author) if author else IDENT
    committer = tuple(committer) if committer else author
    env = {"GIT_AUTHOR_NAME": author[0], "GIT_AUTHOR_EMAIL": author[1], "GIT_COMMITTER_NAME": committer[0], "GIT_COMMITTER_EMAIL": committer[1]}
    if len(author) > 2 and author[2]:
        env["GIT_AUTHOR_DATE"] = str(author[2])
    if len(committer) > 2 and committer[2]:
        env["GIT_COMMITTER_DATE"] = str(committer[2])
    return env


def make_commit(root, tree, parents, message, author=None, committer=None):
    """`(commit id, why)` of a commit object of `tree` (`taskreplay` builds the history of the store with it)."""
    args = ["commit-tree", tree]
    for parent in parents:
        args += ["-p", parent]
    code, out, err = git(root, *args + ["-F", "-"], data=str(message).encode("utf-8"), env=_ident(author, committer))
    return (_stdout_text(out), "") if code == 0 else ("", "commit-tree: " + err.strip()[:120])


def _check_expected(changes, have):
    """The refusal sentence for the first path whose tip blob is not the one its writer expected, else ""."""
    for rel in sorted(changes):
        expected = changes[rel][0]
        blob = have.get(rel, "")
        if expected == ANY:
            continue
        if expected == NEW:
            if blob:
                return "%s changed meanwhile (it exists now)" % rel
        elif blob != expected:
            return "%s changed meanwhile" % rel
    return ""


def _normalise(changes):
    """`({rel: (expected, bytes|None)}, why)`: every path valid, every `expected` a word this knows."""
    out = {}
    for rel, pair in (changes or {}).items():
        try:
            expected, text = pair
        except (TypeError, ValueError):
            return {}, "%s: a change is (expected, text)" % rel
        if not valid_rel(rel):
            return {}, "%s is not a path the task store holds" % rel
        if expected not in (NEW, ANY) and not _BLOB_ID.match(str(expected or "")):
            return {}, "%s: expected must be a blob id, NEW or ANY" % rel
        if text is None and expected == NEW:
            return {}, "%s: NEW cannot remove a path" % rel
        out[rel] = (expected, None if text is None else (text if isinstance(text, bytes) else str(text).encode("utf-8")))
    return out, ("" if out else "nothing to write")


def _note_rig_edits(root, changes, have, project=""):
    """`editsig.note_rig_write` for each task file a rig write changes (the brief hash it produces is not an owner edit). Best effort."""
    try:
        import rigcore.common.config as _config
        import rigcore.common.dirtledger as _ledger
        import rigcore.common.editsig as _editsig
    except Exception:                                                        # noqa: BLE001
        return
    name = project or _ledger.project_of(root)
    for rel, (_expected, data) in changes.items():
        found = re.fullmatch(r"docs/TASKS/([^/]+)[.]md", rel)
        if not found or data is None:
            continue
        before = _cat(root, have[rel]) if have.get(rel) else b""
        try:
            _editsig.note_rig_write(_config.SNAP_DIR, name, found.group(1), (before or b"").decode("utf-8", "replace"), data.decode("utf-8", "replace"))
        except Exception:                                                    # noqa: BLE001 - an unregistered hash reads as an owner edit, which the caps bound
            pass


def _try_commit(root, common, changes, message, author, rig, project, create):
    """One attempt: `(sha, why, lost)`; `lost` is True when the tip moved under the update (make it again)."""
    head = tip(root)
    if not head and not create:
        return "", "there is no task store here (rig-taskstore init)", False
    have = blobs_at(root, head, set(changes))
    why = _check_expected(changes, have)
    if why:
        return "", why, False
    if rig:
        _note_rig_edits(root, changes, have, project)
    scratch = tempfile.mkdtemp(prefix="rig-tasks-", dir=common)
    env = {"GIT_INDEX_FILE": os.path.join(scratch, "index")}
    try:
        code, _out, err = git(root, "read-tree", head, env=env) if head else git(root, "read-tree", "--empty", env=env)
        if code != 0:
            return "", "read-tree: " + err.strip()[:120], False
        rows, touched = [], 0
        for rel, (_expected, data) in sorted(changes.items()):
            if data is None:
                if rel in have:
                    rows.append("0 %s\t%s\n" % (ZERO, rel))
                    touched += 1
                continue
            if have.get(rel) == blob_id(data):
                continue                                      # the same bytes: nothing to write
            code, out, err = git(root, "hash-object", "-w", "--stdin", data=data)
            if code != 0:
                return "", "hash-object: " + err.strip()[:120], False
            rows.append("100644 %s\t%s\n" % (_stdout_text(out), rel))
            touched += 1
        if not touched:
            return "", "", False
        code, _out, err = git(root, "update-index", "--add", "--index-info", data="".join(rows).encode("utf-8"), env=env)
        if code != 0:
            return "", "update-index: " + err.strip()[:120], False
        code, out, err = git(root, "write-tree", env=env)
        if code != 0:
            return "", "write-tree: " + err.strip()[:120], False
        tree = _stdout_text(out)
        if head and tree == _stdout_text(git(root, "rev-parse", head + "^{tree}")[1]):
            return "", "", False
        sha, why = make_commit(root, tree, [head] if head else [], message, author)
        if not sha:
            return "", why, False
        code, _out, err = git(root, "update-ref", "-m", "task store: " + str(message).splitlines()[0][:80], REF, sha, head or ZERO)
        if code != 0:
            return "", "update-ref: " + err.strip()[:120], True
        return sha, "", False
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def commit(root, changes, message, author=None, rig=False, project="", create=False):
    """Write `changes` as ONE commit on the store: `(sha, "")`, `("", "")` when nothing changed, `("", why)` when refused. See the module text.
    `author` is `(name, email)` or `(name, email, date)`. `rig` registers the brief hashes (`editsig.note_rig_write`) like `split.commit_files`;
    the owner's panel edit never passes it. `create` allows the first commit of a store that does not exist (`init` and `replay` only)."""
    changes, why = _normalise(changes)
    if why:
        return "", why
    common = git_dir(root)
    if not common:
        return "", "not a git repository"
    try:
        with _store_locked(common):
            why = "the tip moved meanwhile"
            for _attempt in range(CAS_TRIES):
                sha, why, lost = _try_commit(root, common, changes, message, author, rig, project, create)
                if not lost:
                    return sha, why
            return "", why
    except TimeoutError as error:
        return "", str(error)
    except OSError as error:
        return "", "%s: %s" % (type(error).__name__, str(error)[:120])


def commit_copy(root, changes, message, author=None, rig=False, project=""):
    """`commit`, and when it wrote anything `sync(root)`: the copy on disk the pages, the listings and `where`'s
    state read is level with the store a door just changed. `commit` alone never touches the disk - the copy is
    `sync`'s and `rig-state`'s, and a writer that leaves it behind shows the owner a stale listing until the next
    state build (`test_sync_lays_down_what_the_store_moved_on_to_without_calling_it_outside` is the contract:
    a commit lays nothing down). A door writes through this; the rig's own gates and the reader's helpers write
    through `commit` and let the next state build lay the copy down."""
    sha, why = commit(root, changes, message, author=author, rig=rig, project=project)
    if sha:
        sync(root)
    return sha, why


class View:
    """What `update`'s function reads through: the store at one tip. It remembers the blob of every path it read, which becomes that path's
    expected blob (a path it never read must not exist: `NEW`)."""

    def __init__(self, root):
        self.root = root
        self.rev = tip(root)
        self.seen = {}

    def __call__(self, rel):
        """The text of `rel`, None when the store has no such file."""
        blob, text = store_read(self.root, rel, self.rev)
        self.seen[rel] = blob or NEW
        return text

    def paths(self, prefix=""):
        """`{path: blob id}` under `prefix` (names only: each file is read, and so protected, by calling the view)."""
        return paths(self.root, prefix, self.rev)


def update(root, fn, message, author=None, rig=False, project="", tries=TRIES):
    """`fn(view)` returns `{rel: text or None}` (None removes); the commit expects each path at the blob `view` read it at. A path that changed
    meanwhile re-reads and recomputes, `tries` times. Returns `(sha, why)`; `fn` returning nothing is `("", "")`."""
    why = "the store changed meanwhile"
    for _attempt in range(max(1, tries)):
        view = View(root)
        wanted = fn(view)
        if not wanted:
            return "", ""
        sha, why = commit(root, {rel: (view.seen.get(rel, NEW), text) for rel, text in wanted.items()}, message, author, rig, project)
        if sha or not why or "changed meanwhile" not in why or why.startswith("the tip"):
            return sha, why
    return "", why


def init(root, author=None):
    """Make the store when the project has none: an empty root commit. `(sha, "")`; an existing store is `(its tip, "")`."""
    head = tip(root)
    if head:
        return head, ""
    common = git_dir(root)
    if not common:
        return "", "not a git repository"
    code, out, err = git(root, "mktree", data=b"")
    if code != 0:
        return "", "mktree: " + err.strip()[:120]
    sha, why = make_commit(root, _stdout_text(out), [], "task store", author)
    if not sha:
        return "", why
    code, _out, err = git(root, "update-ref", "-m", "task store: init", REF, sha, ZERO)
    return (sha, "") if code == 0 else ("", "update-ref: " + err.strip()[:120])


def put(root, folder, message, author=None):
    """File every file under `folder` as a NEW path of the store: a top-level `*.md` goes to `docs/TASKS/proposed/`, a file in a sub-folder keeps
    its path under `docs/TASKS/`. One commit; a path that exists is refused (an operator's batch never overwrites). `(sha, why)`."""
    changes = {}
    for base, _dirs, names in os.walk(folder):
        for name in sorted(names):
            full = os.path.join(base, name)
            sub = os.path.relpath(full, folder).replace(os.sep, "/")
            rel = "docs/TASKS/proposed/" + sub if "/" not in sub and sub.endswith(".md") else "docs/TASKS/" + sub
            try:
                with open(full, "rb") as handle:
                    changes[rel] = (NEW, handle.read())
            except OSError as error:
                return "", "%s: %s" % (sub, error)
    return commit(root, changes, message, author)


def merge_text(ours, base, theirs):
    """`(text, clean)`: the three-way merge of two edits of one file from their common `base` (`git merge-file`), run in a temporary directory.
    On a conflict `text` carries markers and the caller keeps `ours` and files `theirs` as evidence (design C5)."""
    scratch = tempfile.mkdtemp(prefix="rig-merge-")
    try:
        names = []
        for label, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            path = os.path.join(scratch, label)
            _fs.atomic_write(path, str(text or "").encode("utf-8"))
            names.append(path)
        done = subprocess.run(["git", "merge-file", "-p"] + names, capture_output=True, timeout=30)
        return done.stdout.decode("utf-8", "replace"), done.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return "", False
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def seed_blob(root, branch, base, rel):
    """The blob a room's branch started from at `rel` - the BASE of the three-way merge-back: the blob of the rig's seed commit on the branch
    (`task: <id> seeded (<tip12>)`), or, for a branch cut before the cut-over, the path's blob at `merge-base(branch, base)`. "" when neither."""
    code, out, _err = git(root, "log", "--reverse", "--format=%H", "--fixed-strings", "--grep=seeded (", "%s..%s" % (base, branch), "--", rel)
    for sha in (_stdout_text(out).split() if code == 0 else []):
        blob = blobs_at(root, sha, {rel}).get(rel, "")
        if blob:
            return blob
    code, out, _err = git(root, "merge-base", base, branch)
    return blobs_at(root, _stdout_text(out), {rel}).get(rel, "") if code == 0 and _stdout_text(out) else ""


# ------------------------------------------------------------------------------------------------------ the script form


def _sh_put(chunks_of, target):
    out = []
    for number, raw in enumerate(chunks_of):
        out.append("printf %%s %s | base64 -d %s %s" % (shlex.quote(base64.b64encode(raw).decode("ascii")), ">>" if number else ">", target))
    return out or [": > %s" % target]


def commit_steps(root, changes, message, author=None, token=None):
    """The script form of `commit`, for a shell that reaches the repository through a command string: a LIST of scripts, run in order, the last
    one printing `TASKSTORE:ok <sha>`, `TASKSTORE:same`, `TASKSTORE:refused <why>` or `TASKSTORE:lost` (`parse_said`). Every script but the last
    appends one chunk of one file (at most 64000 characters of base64), so no command carries a payload past 64 KB; the last checks the same
    expected blobs as `commit` and makes the commit with the same plumbing, up to 3 times (no lock: the compare-and-swap is the guard).
    `([], why)` when a path or an `expected` is not valid."""
    changes, why = _normalise(changes)
    if why:
        return [], why
    token = re.sub(r"[^0-9a-f]", "", str(token or os.urandom(6).hex()))[:24] or os.urandom(6).hex()
    head = "R=%s; D=$(git -C \"$R\" rev-parse --path-format=absolute --git-common-dir); I=\"$D/rig-tasks-in/%s\"; " % (shlex.quote(str(root)), token)
    steps, plan = ["%smkdir -p \"$I\"" % head], []
    for number, rel in enumerate(sorted(changes)):
        expected, data = changes[rel]
        if data is None:
            plan.append("-\t%s\t%s" % (expected, rel))
            continue
        plan.append("%d\t%s\t%s" % (number, expected, rel))
        pieces = [data[i:i + CHUNK] for i in range(0, len(data), CHUNK)]
        steps += [head + line for line in _sh_put(pieces, '"$I/%d"' % number)]
    for name, text in (("plan", "\n".join(plan) + "\n"), ("msg", str(message).rstrip("\n") + "\n")):
        steps += [head + line for line in _sh_put([text.encode("utf-8")], '"$I/%s"' % name)]
    ident = _ident(author)
    who = " ".join("%s=%s" % (key, shlex.quote(value)) for key, value in sorted(ident.items()))
    idx = 'GIT_INDEX_FILE="$I/index"'
    steps.append(head + "REF=%s; RES=lost; WHY=; NEWC=; TAB=$(printf '\\t'); for TRY in 1 2 3; do\n" % REF
                 + '  if [ "$RES" = lost ]; then\n'
                 + '    TIP=$(git -C "$R" rev-parse --verify --quiet "$REF^{commit}" 2>/dev/null); WHY=; : > "$I/idx.info"\n'
                 + '    if [ -z "$TIP" ]; then WHY="there is no task store here"; fi\n'
                 + '    while IFS="$TAB" read -r N EXP REL; do\n'
                 + '      HAVE=; [ -n "$TIP" ] && HAVE=$(git -C "$R" rev-parse --verify --quiet "$TIP:$REL" 2>/dev/null)\n'
                 + '      case "$EXP" in NEW) [ -z "$HAVE" ] || WHY="$REL changed meanwhile (it exists now)";; ANY) ;;\n'
                 + '        *) [ "$HAVE" = "$EXP" ] || WHY="$REL changed meanwhile";; esac\n'
                 + '      if [ -z "$WHY" ]; then\n'
                 + '        if [ "$N" = "-" ]; then [ -z "$HAVE" ] || printf \'0 %s\\t%s\\n\' ' + ZERO + ' "$REL" >> "$I/idx.info"\n'
                 + '        else B=$(git -C "$R" hash-object -w "$I/$N"); printf \'100644 %s\\t%s\\n\' "$B" "$REL" >> "$I/idx.info"; fi\n'
                 + '      fi\n'
                 + '    done < "$I/plan"\n'
                 + '    if [ -n "$WHY" ]; then RES=refused\n'
                 + '    else\n'
                 + '      ' + idx + ' git -C "$R" read-tree "$TIP" && ' + idx + ' git -C "$R" update-index --add --index-info < "$I/idx.info"\n'
                 + '      TREE=$(' + idx + ' git -C "$R" write-tree)\n'
                 + '      if [ "$TREE" = "$(git -C "$R" rev-parse "$TIP^{tree}")" ]; then RES=same\n'
                 + '      else\n'
                 + '        NEWC=$(' + who + ' git -C "$R" commit-tree "$TREE" -p "$TIP" -F "$I/msg")\n'
                 + '        if [ -n "$NEWC" ] && git -C "$R" update-ref -m "task store: script" "$REF" "$NEWC" "$TIP" 2>/dev/null; then RES=ok; fi\n'
                 + '      fi\n'
                 + '    fi\n'
                 + '  fi\n'
                 + 'done\n'
                 + 'case "$RES" in ok) echo "TASKSTORE:ok $NEWC";; same) echo TASKSTORE:same;; refused) echo "TASKSTORE:refused $WHY";; *) echo TASKSTORE:lost;; esac\n'
                 + 'rm -rf "$I"')
    return steps, ""


def parse_said(out):
    """`(sha, why)` from the last script's output: `(sha, "")` made, `("", "")` nothing changed, `("", why)` refused or no answer."""
    said = str(out or "")
    hit = re.search(r"TASKSTORE:ok ([0-9a-f]{40})", said)
    if hit:
        return hit.group(1), ""
    if "TASKSTORE:same" in said:
        return "", ""
    refused = re.search(r"TASKSTORE:refused (.+)", said)
    if refused:
        return "", refused.group(1).strip()
    return "", ("the task store moved meanwhile" if "TASKSTORE:lost" in said else "the task store gave no answer")


# ------------------------------------------------------------------------------------------------------ the disk copy


def _disk_path(root, rel):
    return os.path.join(str(root), *rel.split("/"))


def on_disk(rel):
    """Whether the store's `rel` has a place in the project's `docs/TASKS/` copy (the shamap and the set-aside texts stay in the store)."""
    return _taskfile.in_store(rel) and not rel.startswith(OUTSIDE)


def _stamp_path(root):
    return os.path.join(git_dir(root) or str(root), VIEW_STAMP)


def read_stamp(root):
    """`{"tip": sha, "blobs": {path: blob}}` of what the copy was last laid down from, `{}` when it never was."""
    found = _fs.read_json(_stamp_path(root), {}, dict)
    return found if isinstance(found.get("blobs"), dict) else {}


def _disk_blob(root, rel):
    try:
        with open(_disk_path(root, rel), "rb") as handle:
            return blob_id(handle.read())
    except OSError:
        return ""


def sync(root, set_aside=True, now=None):
    """Bring the on-disk copy (`docs/TASKS/` of the tree, which git ignores) level with the store's tip. Returns
    `{"tip", "written", "restored", "outside", "extra"}` (lists of paths):
      written   the store moved on and the copy still held the version this module laid down, or the file was new
      restored  the copy was deleted, emptied or edited from outside: the store's version is put back
      outside    where the text of an edited copy was set aside in the store (`docs/TASKS/outside/<utc>/<rel>`, an `ANY` write)
      extra     files of the copy the store does not hold (left alone: the guarded import is a later step)
    A file whose bytes ARE the tip's blob is in sync whatever the stamp says."""
    head = tip(root)
    report = {"tip": head, "written": [], "restored": [], "outside": [], "extra": []}
    if not head:
        return report
    want = {rel: blob for rel, blob in paths(root, "docs/TASKS/", head).items() if on_disk(rel)}
    stamped = (read_stamp(root).get("blobs") or {})
    aside = {}
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now if now is not None else time.time()))
    for rel, blob in sorted(want.items()):
        disk = _disk_blob(root, rel)
        if disk == blob:
            continue
        text = None
        if disk and disk != stamped.get(rel) and set_aside:
            try:
                with open(_disk_path(root, rel), "rb") as handle:
                    text = handle.read()
            except OSError:
                text = None
        if disk and disk == stamped.get(rel):
            report["written"].append(rel)
        elif not disk and rel not in stamped:
            report["written"].append(rel)
        else:
            report["restored"].append(rel)
            if text:
                aside[OUTSIDE + "%s/%s" % (stamp, rel[len("docs/TASKS/"):])] = (ANY, text)
        data = _cat(root, blob)
        if data is not None:
            _fs.atomic_write(_disk_path(root, rel), data)
    for rel, blob in sorted(stamped.items()):
        if rel not in want and _disk_blob(root, rel) == blob:
            try:
                os.remove(_disk_path(root, rel))
            except OSError:
                pass
    if aside:
        sha, why = commit(root, aside, "task: outside edits set aside (%d)" % len(aside))
        report["outside"] = sorted(aside) if sha else []
        head = tip(root) or head
        report["tip"] = head
        if not sha and why:
            report["why"] = why
    folder = os.path.join(str(root), "docs", "TASKS")
    for base, _dirs, names in os.walk(folder):
        for name in names:
            rel = os.path.relpath(os.path.join(base, name), str(root)).replace(os.sep, "/")
            if rel not in want and rel not in _taskfile.DERIVED and not name.startswith("."):
                report["extra"].append(rel)
    _fs.write_json(_stamp_path(root), {"tip": head, "blobs": want}, mode=0o644, keep=False)
    report["extra"].sort()
    return report


def _store_tasks(root, rev):
    """`[(rel, fields, text)]` of the store's TOP-LEVEL `docs/TASKS/*.md` at `rev`: a sub-folder is never a task file (`_fs.names` lists the top
    level only), so `done/`, `proposed/`, `evidence/`, `plans/` and `notes/` are not task files here."""
    out = []
    for rel in sorted(paths(root, "docs/TASKS/", rev)):
        parts = rel.split("/")
        if len(parts) != 3 or not parts[2].endswith(".md"):
            continue
        found = store_read(root, rel, rev)
        if found[1] is None:
            continue
        out.append((rel, _taskfile.parse(found[1])[0] or {}, found[1]))
    return out


def _open_of(rows, parent):
    """The ids of `rows`' open top-level tasks whose `parent:` is `parent`."""
    out = []
    for rel, fields, _text in rows:
        name = rel.split("/")[-1][:-3]
        if name != parent and _taskfile.flat(fields).get("parent") == parent and not _taskfile.closing_status(fields.get("status")):
            out.append(name)
    return out


def _appended(text, section):
    """`text` with `section` appended unless that section's mark is already there (one Outcome section per file, ever)."""
    text = str(text or "")
    if not section or section.split("(")[0] in text:
        return text
    sep = "" if text.endswith("\n") else "\n"
    return text + sep + section


def close_task(root, project, task, branch="", merge_sha="", cid="", outcome=None, base="$BASE", author=None):
    """C5's ONE store commit that closes a merged task: the room's own task file and plan merged back three-way, then the task moved to
    `done/` with its `## Outcome`, its open stages and the parents it completes. `(sha, "")`; `("", why)` when refused and nothing changed.

    *ours* is the store tip, *theirs* the branch head, *base* the room's seed commit (`seed_blob`). A clean merge is the new text; on a
    conflict the STORE's text is kept and the room's whole text lands in evidence
    (`docs/TASKS/evidence/<task>/room-<cid8>-task.md`, or `-plan.md`, or `-map.md`), never lost. The commit is `rig=True`, so the brief hash
    a merge produced is registered as the rig's own (`editsig`) and never read as an owner's edit.
    """
    head = tip(root)
    if not head:
        return "", "there is no task store here (rig-taskstore init)"
    have = paths(root, "", head)
    rows = _store_tasks(root, head)
    source_rel = ""
    for folder in ("", "proposed"):
        rel = "docs/TASKS/%s%s.md" % (folder + "/" if folder else "", task)
        if rel in have:
            source_rel = rel
            break
    if not source_rel:
        return "", "%s is not in the task store" % task
    done_rel = "docs/TASKS/done/%s.md" % task
    if done_rel in have:
        return "", "already in done/"
    kinds = [(source_rel, "task")]
    for rel in sorted(paths(root, "docs/TASKS/plans/", head)):
        if rel.split("/")[-1].startswith("PLAN-%s" % task):
            kinds.append((rel, "plan"))
    if have.get("docs/TASKS/notes/map.md"):
        kinds.append(("docs/TASKS/notes/map.md", "map"))
    theirs_at = blobs_at(root, branch, [rel for rel, _kind in kinds]) if branch else {}
    changes, conflicted = {}, []
    for rel, kind in kinds:
        ours = store_read(root, rel, head)
        if ours[0] is None:
            continue                                          # the store has no such path: nothing to merge back
        theirs = theirs_at.get(rel) or ""
        if not theirs:
            changes[rel] = (ours[0], ours[1])                  # the room did not touch it: unchanged, and still expected
            continue
        base_blob = seed_blob(root, branch, base, rel) if branch else ""
        base_text = _cat(root, base_blob).decode("utf-8", "replace") if base_blob else ""
        theirs_text = (_cat(root, theirs) or b"").decode("utf-8", "replace")
        merged, clean = merge_text(ours[1], base_text, theirs_text)
        if clean:
            changes[rel] = (ours[0], merged)
            continue
        changes[rel] = (ours[0], ours[1])                      # the store's text wins
        changes["docs/TASKS/evidence/%s/room-%s-%s.md" % (task, str(cid)[:8] or "merge", kind)] = (ANY, theirs_text)
        conflicted.append(kind)
    ours_text = changes.get(source_rel, (None, store_read(root, source_rel, head)[1]))[1]
    changes[source_rel] = (have[source_rel], None)             # out of the queue or proposed, into done/
    changes[done_rel] = (NEW, _appended(ours_text, _outcome_section(outcome, merge_sha, cid, task, conflicted)))
    # the task's own open stages, and the parents this close completes, go with it
    own_stages = _open_of(rows, task)
    for stage in own_stages:
        stage_rel = "docs/TASKS/%s.md" % stage
        text = store_read(root, stage_rel, head)[1]
        if text is None:
            continue
        changes[stage_rel] = (store_read(root, stage_rel, head)[0], None)
        changes["docs/TASKS/done/%s.md" % stage] = (NEW, _taskfile.with_closed_note(text, task))
    for rel, fields, _text in rows:
        name = rel.split("/")[-1][:-3]
        if name == task or name in own_stages or _taskfile.closing_status(fields.get("status")):
            continue
        waiting = _open_of(rows, name)
        if waiting and all(stage in [task] + own_stages for stage in waiting):
            text = store_read(root, rel, head)[1]
            if text is None:
                continue
            changes[rel] = (store_read(root, rel, head)[0], None)
            changes["docs/TASKS/done/%s.md" % name] = (NEW, _stages_note(text, waiting))
    message = "file: %s merged (%s), task moved to done/" % (task, str(merge_sha)[:12])
    sha, why = commit(root, changes, message, author=author or IDENT, rig=True, project=project)
    if sha:
        sync(root)                                  # the close is the rig's own door: the pages that list `done/` read the copy
    return sha, why


def _outcome_section(outcome, merge_sha, cid, task="", conflicted=()):
    """The `## Outcome (rig, ...)` section of a closed task, from the fields the merge carries, with the sentence that says where a
    conflicting room's notes went (C5). None when the caller has none: the room's own section, when it wrote one, is kept (`_appended`)."""
    if not outcome:
        return ""
    try:
        from rigcore import outcome as _outcome
        fields = dict(outcome)
        fields.setdefault("rooms", [str(cid)[:8]] if cid else [])
        if merge_sha:
            fields.setdefault("merged_sha", str(merge_sha))
        section = _outcome.render_outcome_section(fields)
        if conflicted:
            section += ("\nThe room's notes are in evidence: they conflicted with an edit made while it worked (%s).\n"
                        % ", ".join("docs/TASKS/evidence/%s/room-%s-%s.md" % (task, str(cid)[:8] or "merge", kind) for kind in conflicted))
        return section
    except Exception:                                            # noqa: BLE001 - a section that cannot be built is no section
        return ""


def _stages_note(text, stage_ids):
    try:
        import rigcore.common.stageclose as _stageclose
        return _stageclose.with_stages_note(text, stage_ids)
    except Exception:                                            # noqa: BLE001 - the note is a courtesy
        return text


def status(root):
    """A small dict for `rig-taskstore status`: tip, files, commits, the lock's age and the tip the copy was laid down from."""
    head = tip(root)
    code, out, _err = git(root, "rev-list", "--count", head) if head else (1, b"", "")
    return {"tip": head, "files": len([p for p in paths(root, "docs/TASKS/", head) if on_disk(p)]) if head else 0,
            "commits": int(_stdout_text(out)) if code == 0 and _stdout_text(out).isdigit() else 0, "lock_age_s": lock_age(root),
            "copy_tip": read_stamp(root).get("tip", "")}


def store_log(root, limit=20):
    """The newest `limit` store commits as `<sha12> <date> <subject>` lines."""
    head = tip(root)
    if not head:
        return []
    code, out, _err = git(root, "log", "-n", str(int(limit)), "--format=%h %cs %s", head)
    return _stdout_text(out).splitlines() if code == 0 else []


__all__ = ["ANY", "CHUNK", "LOCK_STALE_S", "NEW", "REF", "View", "blob_id", "blobs_at", "close_task", "commit", "commit_steps", "git", "git_dir", "init",
           "lock_age", "make_commit", "merge_text", "on_disk", "parse_said", "paths", "put", "read_stamp", "seed_blob", "status", "store_log",
           "store_read", "sync", "tip", "update", "valid_rel"]
