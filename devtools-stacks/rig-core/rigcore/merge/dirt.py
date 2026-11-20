"""Who wrote an uncommitted change in a project's canonical tree, and what the merge does about it.

rig-bridge-2026-10-08-uncommitted-changes-say-who-made-them. The merge gate used to read every
uncommitted file in the main tree as "you changed this and did not commit it" and wait for a person.
Measured 2026-10-08 in vicus: rooms 46776e81 and 7d08653d were refused for `Index.vue` and
`tariff-change.spec.ts`; the owner never touched that project. The two files were staged in the main
tree with exactly the blobs of room 46776e81's own branch (written 2026-10-06 16:02 UTC by its reviewer room
e6d996a3's `git checkout <that branch>` in the main tree; the guard refused only the HEAD move) - a room, not a
person. Nobody could decide anything
there, so the card waited for nobody.

The ledger (`rigcore.common.dirtledger`: location, row shape, the write side) is fed by the canvas hook `record-dirt.py`
(rooms), by rig tools, and by `rig-dirt mine` (a person). This module is the only one that turns it into a decision.

This module is the one owner of that question:

  * `attribute_dirt` names a writer for each path - a room (cid, task), a rig tool, a person, or
    unknown. Evidence, strongest first: an explicit ledger entry (`record_write`, which a hook or a
    tool calls); the file's bytes equal to a room's branch blob or to the file in that room's own
    worktree. A file whose mtime merely falls inside a room's run is NOT attributed (the owner edits
    while rooms run too): it stays "unknown", with the room named as a candidate. Unknown is never
    worded as "you"; only the ledger can say "person".
  * `say_dirt` words the gate's sentence for each writer.
  * `free_agent_leftovers` resolves what a machine left behind, never by discarding: the change is
    first saved as a named patch kept with the room's record (verified by checksum after it was
    written), only then removed from the main tree. A change whose bytes equal what the merge brings
    is removed whoever wrote it (nothing is lost: the branch has it and so does the patch). A change
    by a person, or by nobody we can name, that differs from the branch waits, with the file and the
    reason on the card.
"""
import base64
import hashlib
import os
import re
import shlex
import time
from datetime import datetime, timezone

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.dirtledger as _ledger
import rigcore.common.filestore as _fs
from rigcore import git as _git
from rigcore import mechtrail as _mech
from rigcore import records as _records
import rigcore.common.taskfile as _taskfile

KIND_ROOM, KIND_TOOL, KIND_PERSON = _ledger.KIND_ROOM, _ledger.KIND_TOOL, _ledger.KIND_PERSON
KIND_UNKNOWN = "unknown"
record_write, record_writes = _ledger.record_write, _ledger.record_writes        # what a caller of this module says "I wrote it" with

PERSON_PREFIX = "злиття торкається файлів, які ти змінив і не закомітив"
UNKNOWN_DAYS = 3                     # an unattributed change this old is reported to the owner, with its patch saved
MAX_REPORT = 20                      # files one sweep reports for one project
REPORTED_NAME = "unknown-reported.json"
SLACK_S = 600.0                     # a room's clock and a file's are not the same clock
MAX_PATCH_BYTES = 2000000            # a bigger change is a person's to look at, not a thing to carry in a reply
MAX_ROOMS = 40                       # rooms of this project whose branches are compared, newest first
TRACKED_MODIFIED = ("M ", " M", "MM")
_SAFE_WORD = re.compile(r"[^A-Za-z0-9._-]+")


def _when(value):
    """An ISO text or an epoch number as epoch seconds (a naive time is the bridge's own: UTC), or 0."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().replace("Z", "+00:00")
    if not text:
        return 0.0
    if re.fullmatch(r"\d+(\.\d+)?", text):                          # `stat -c %Y` prints epoch seconds as text
        return float(text)
    try:
        got = datetime.fromisoformat(text)
    except ValueError:
        return 0.0
    if got.tzinfo is None:
        got = got.replace(tzinfo=timezone.utc)
    return got.timestamp()


def _row_span(row):
    """(start, end) of a room's life from the times its record carries, end padded by the clock slack."""
    stamps = [_when(v) for k, v in (row or {}).items() if k == "created" or k == "updated" or k.endswith("_at")]
    stamps = [s for s in stamps if s > 0]
    if not stamps:
        return 0.0, 0.0
    return min(stamps), max(stamps) + SLACK_S


def _rooms_of(project, skip_cid):
    """[(cid, row)] of rooms that worked on `project` with a branch of their own, newest first."""
    found = []
    for cid, row in _records.iter_goals():
        if str(cid) == str(skip_cid) or not isinstance(row, dict):
            continue
        if project in (_records.row_projects(row) or []) and row.get("branch"):
            found.append((str(cid), row))
    found.sort(key=lambda item: _when(item[1].get("created")), reverse=True)
    return found[:MAX_ROOMS]


def room_of_branch(branch):
    """The cid whose record names `branch`, or "" - for a caller that was handed a branch and not the room."""
    for cid, row in _records.iter_goals():
        if isinstance(row, dict) and branch and row.get("branch") == branch:
            return str(cid)
    return ""


def _task_of(row):
    return str((row or {}).get("task") or (row or {}).get("title") or "")[:80]


def _q(text):
    return shlex.quote(str(text))


def _evidence(root, project, paths, branch, rooms):
    """One shell round trip: per path its mtime, its content hash, the merging branch's blob and each other
    room's branch blob and own-worktree file hash. {index: {"mtime", "hash", "branch", "rooms": {cid: hash}}}"""
    lines = ["export LC_ALL=C", "cd %s" % _q(root)]
    for i, p in enumerate(paths):
        lines.append('echo "M:%d:$(stat -c %%Y -- %s 2>/dev/null)"' % (i, _q(p)))
        lines.append('echo "H:%d:$(git hash-object -- %s 2>/dev/null)"' % (i, _q(p)))
        if branch:
            lines.append('echo "T:%d:$(git rev-parse -q --verify %s 2>/dev/null)"' % (i, _q("%s:%s" % (branch, p))))
        for cid, row in rooms:
            lines.append('echo "O:%d:%s:$(git rev-parse -q --verify %s 2>/dev/null)"'
                         % (i, cid, _q("%s:%s" % (row.get("branch"), p))))
            if row.get("worktree"):
                tree = _records.tree_checkout(row.get("worktree"), project)
                lines.append('echo "W:%d:%s:$(git hash-object -- %s 2>/dev/null)"'
                             % (i, cid, _q("%s/%s" % (tree, p))))
    out = _canvas.oh_post("/bash/execute_bash_command", {"command": _common.NL.join(lines), "timeout": 90}) or {}
    seen = {i: {"mtime": 0.0, "hash": "", "branch": "", "rooms": {}} for i in range(len(paths))}
    for line in str(out.get("stdout") or "").splitlines():
        parts = line.strip().split(":", 3 if line.startswith(("O:", "W:")) else 2)
        if len(parts) < 3 or not parts[1].isdigit() or int(parts[1]) not in seen:
            continue
        slot = seen[int(parts[1])]
        if parts[0] == "M":
            slot["mtime"] = _when(parts[2])
        elif parts[0] == "H":
            slot["hash"] = parts[2].strip()
        elif parts[0] == "T":
            slot["branch"] = parts[2].strip()
        elif parts[0] in ("O", "W") and len(parts) == 4 and parts[3].strip():
            slot["rooms"].setdefault(parts[2], set()).add(parts[3].strip())
    return seen


def _writer(kind, cid="", task="", why="", candidate=""):
    return {"kind": kind, "cid": cid, "task": task, "why": why, "candidate": candidate}


def attribute_dirt(project, root, paths, cid, branch):
    """{path: writer} for each of `paths`, uncommitted in `root` (the canonical tree of `project`).

    A writer is {"kind", "cid", "task", "why", "candidate"}; `why` says on what evidence, `candidate` names a
    room that was running when an unattributed file was written (a hint, never a verdict)."""
    paths = list(paths or [])
    if not paths:
        return {}
    rooms = _rooms_of(project, cid)
    try:
        seen = _evidence(root, project, paths, branch, rooms)
    except Exception as e:                                           # noqa: BLE001 - an unread tree is unknown, not safe
        _common.log("dirt:", "%s: не прочитав докази: %s" % (project, str(e)[:100]))
        seen = {i: {"mtime": 0.0, "hash": "", "branch": "", "rooms": {}} for i in range(len(paths))}
    ledger = _ledger.rows(str(project))
    mine = _records.peek_goal(cid) or {}
    out = {}
    for i, path in enumerate(paths):
        slot = seen[i]
        entry = ledger.get(path)
        same_as_merge = bool(slot["hash"]) and slot["hash"] == slot["branch"]
        if entry and (not slot["mtime"] or entry.get("at", 0) + SLACK_S >= slot["mtime"]):
            kind = entry.get("kind") if entry.get("kind") in (KIND_ROOM, KIND_TOOL, KIND_PERSON) else KIND_UNKNOWN
            row = _records.peek_goal(entry.get("cid")) if entry.get("cid") else None
            out[path] = _writer(kind, entry.get("cid", ""), entry.get("task") or _task_of(row),
                                "записано під час запису: %s" % (entry.get("note") or kind))
            # the writer stays named, but bytes the merge itself brings lose nothing when cleared
            out[path]["same_as_merge"] = same_as_merge
            continue
        if same_as_merge:
            out[path] = _writer(KIND_ROOM, str(cid), _task_of(mine), "вміст дорівнює гілці цієї кімнати (%s)" % branch)
            continue
        same = [c for c, hashes in slot["rooms"].items() if slot["hash"] and slot["hash"] in hashes]
        if same:
            row = dict(rooms).get(same[0]) or {}
            out[path] = _writer(KIND_ROOM, same[0], _task_of(row), "вміст дорівнює гілці чи дереву кімнати")
            continue
        running = [c for c, row in rooms if _row_span(row)[0] <= slot["mtime"] <= _row_span(row)[1] > 0]
        out[path] = _writer(KIND_UNKNOWN, why="автора не встановлено", candidate=running[0] if running else "")
        out[path]["mtime"] = slot["mtime"]
    return out


def _group(writers, paths):
    groups = {}
    for p in paths:
        w = writers.get(p) or _writer(KIND_UNKNOWN)
        key = (w["kind"], w.get("cid", ""), w.get("task", ""), w.get("candidate", ""))
        groups.setdefault(key, []).append(p)
    return groups


def say_dirt(project, writers, paths):
    """The gate's sentence: who changed these files and did not commit them. Unknown is never "you"."""
    parts = []
    for (kind, cid, task, cand), files in _group(writers, paths).items():
        listed = ", ".join(files[:8])
        if kind == KIND_PERSON:
            parts.append("%s: %s: %s" % (PERSON_PREFIX, project, listed))
        elif kind == KIND_ROOM:
            parts.append("%s: змінено кімнатою %s%s і не закомічено: %s"
                         % (project, cid[:8], " (завдання %s)" % task if task else "", listed))
        elif kind == KIND_TOOL:
            parts.append("%s: змінено інструментом рига і не закомічено: %s" % (project, listed))
        else:
            hint = "; у цей час працювала кімната %s" % cand[:8] if cand else ""
            parts.append("злиття торкається файлів з незакоміченою зміною (автора не встановлено, "
                         "не обов'язково твоя%s): %s: %s" % (hint, project, listed))
    return "; ".join(parts)


def resolvable(writer, code):
    """Whether a machine's leftover in this state is one the rig may take out of the tree itself: a tracked
    modified file or an untracked one, written by a room or a tool. A person's change, and one nobody can name,
    never - unless its bytes are exactly what the merge brings (`same_as_merge`): then the branch holds it and the
    saved patch holds it too, so clearing it loses nothing whoever wrote it."""
    if code != "??" and code not in TRACKED_MODIFIED:
        return False
    return writer["kind"] in (KIND_ROOM, KIND_TOOL) or bool(writer.get("same_as_merge"))


def own_task_file(cid):
    """`docs/TASKS/<slug>.md` of the room's own task, or "" (a chat task, a slug that is not a plain word)."""
    slug = str((_records.peek_goal(cid) or {}).get("task") or "") if cid else ""
    return "docs/TASKS/%s.md" % slug if re.fullmatch(r"[A-Za-z0-9._-]+", slug) else ""


def _front_matter_read(root, path, cid, code):
    """`(digest, head)` for `path` when it is the room's OWN task file, modified in the tree (not untracked) and the modification touches only its
    front matter: `digest` is the working copy's blob hash (what a later commit must still find), `head` the branch the checkout stands on. `("", "")`
    otherwise. The text is compared EXACTLY: the front matter fence is cut off the committed and the working copy (`taskfile.fence`) and what follows it
    must be byte for byte the same - a blank line at the end, or a CRLF switch of the whole file, is a body change."""
    if code not in TRACKED_MODIFIED or not path or path != own_task_file(cid):
        return "", ""
    marks = ("@@@RIG-WORKING@@@", "@@@RIG-DIGEST@@@", "@@@RIG-HEAD@@@")
    # both copies travel as base64: the shell's reply is text, and a plain `cat` would lose the difference between CRLF and LF on the way
    script = _common.NL.join(["export LC_ALL=C", "cd %s" % _q(root), "git show %s 2>/dev/null | base64 -w0" % _q("HEAD:%s" % path), "echo",
                              "echo %s" % marks[0], "base64 -w0 -- %s" % _q(path), "echo", "echo %s" % marks[1], "git hash-object -- %s" % _q(path),
                              "echo %s" % marks[2], "git symbolic-ref -q --short HEAD"])
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 60}) or {}
    except Exception:                                                # noqa: BLE001 - not read is not "only front matter"
        return "", ""
    text = str(out.get("stdout") or "")
    committed, found, rest = text.partition("\n%s\n" % marks[0])
    working, found2, rest = rest.partition("\n%s\n" % marks[1])
    digest, found3, head = rest.partition("%s\n" % marks[2])
    if not (found and found2 and found3):
        return "", ""
    try:
        committed = base64.b64decode(committed.strip()).decode("utf-8")
        working = base64.b64decode(working.strip()).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return "", ""
    head_fm, head_body = _taskfile.fence(committed)
    work_fm, work_body = _taskfile.fence(working)
    if not (head_fm and work_fm and head_body == work_body):
        return "", ""
    return digest.strip(), head.strip()


def front_matter_only_edit(root, path, cid, code):
    """True when `path` is the room's OWN task file, modified in the tree, and the modification touches only its front matter - a `cleared_on:` the owner
    wrote, say (kontrl-e2e-61 s3). Every other uncommitted change keeps blocking the merge."""
    return bool(_front_matter_read(root, path, cid, code)[0])


def settles_by_commit(project, root, cid, path, code, writer=None):
    """Whether the rig settles this uncommitted file by COMMITTING it (never by clearing it): `front_matter_only_edit`, written by the owner or by nobody we
    can name (an edit the ledger attributes to a room or a tool is that machine's leftover: saved and cleared as always), in a checkout that stands on the
    project's base branch (else the merge is not applied to it and the commit would land on somebody's other branch). The one answer the pre-merge check and
    the merge itself both read."""
    if (writer or {}).get("kind") in (KIND_ROOM, KIND_TOOL):
        return False
    digest, head = _front_matter_read(root, path, cid, code)
    return bool(digest) and bool(head) and head == _git.base_branch_name(project)


def commit_task_file_edit(project, root, cid, path):
    """Commit the front-matter edit of the room's own task file on the project's base branch, only that path (`git commit -- <path>` leaves every other
    staged or dirty file alone), so the merge's own move of the task file to `done/` no longer meets an uncommitted change. Nothing is discarded: the edit
    becomes history. It is committed only if the file is still exactly what was checked (its blob hash), so a body edit made in between is never
    committed under this message. Author `agent`, hooks not run: the same as every other rig commit (`merge.squash`, `commit-tree`). False when git refused."""
    digest, head = _front_matter_read(root, path, cid, " M")
    if not digest or head != _git.base_branch_name(project):
        return False
    script = _common.NL.join([
        "export LC_ALL=C", "cd %s" % _q(root),
        'test "$(git hash-object -- %s)" = %s || { echo CHANGED; exit 0; }' % (_q(path), _q(digest)),
        "git -c user.name=agent -c user.email=agent@local commit -q --no-verify -m %s -- %s >/dev/null 2>&1"
        % (_q("task file front matter: an uncommitted edit of %s, committed by the rig before its merge" % path), _q(path)),
        "git status --porcelain -- %s" % _q(path), "echo COMMIT-DONE"])
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 60}) or {}
    except Exception as e:                                           # noqa: BLE001
        _common.log("dirt:", "%s: could not commit the front matter edit of %s: %s" % (project, path, str(e)[:80]))
        return False
    text = str(out.get("stdout") or "")
    ok = "COMMIT-DONE" in text and "CHANGED" not in text and not text.replace("COMMIT-DONE", "").strip()
    if ok:
        _common.log("dirt:", "%s: %s - the uncommitted front matter edit committed on %s before the merge" % (project, path, head))
        _mech.fire(_mech.FRONT_MATTER_COMMIT, cid, "%s: %s committed on %s before the merge" % (project, path, head))
    return ok


def dirt_codes(dirty_lines):
    """{path: two-letter status} out of `git status --porcelain` lines."""
    codes = {}
    for raw in dirty_lines or []:
        line = str(raw).rstrip("\r\n")
        if len(line) > 3:
            codes[line[3:].strip()] = line[:2]
    return codes


def blocked_files(text):
    """The paths git's "would be overwritten" refusal lists (it ends the list at the advice line or `Aborting`)."""
    files, capture = [], False
    for line in str(text or "").splitlines():
        if "would be overwritten" in line:
            capture = True
        elif capture:
            word = line.strip()
            if not word or word.startswith(("Please commit", "Please move", "Aborting")):
                capture = False
            else:
                files.append(word)
    return files


def status_lines(root, paths):
    """`git status --porcelain` lines of `paths` in `root`, read through the canvas shell the merge itself uses."""
    script = "export LC_ALL=C; cd %s && git status --porcelain -- %s" % (_q(root), " ".join(_q(p) for p in paths))
    out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 60}) or {}
    return [ln for ln in str(out.get("stdout") or "").splitlines() if ln.strip()]


def clear_blocked(project, root, cid, branch, blocked):
    """A merge advance was refused over uncommitted files (`blocked`: a list, or git's own refusal text). Save and clear
    what a room or a rig tool left among them (`free_agent_leftovers`); a person's change, or one nobody can name, stays.
    True when at least one file was freed, so the caller tries the advance again."""
    files = blocked_files(blocked) if isinstance(blocked, str) else list(blocked or [])
    if not files:
        return False
    writers = attribute_dirt(project, root, files, cid, branch)
    freed, _kept = free_agent_leftovers(project, root, cid, branch, files, writers, dirt_codes(status_lines(root, files)),
                                        commit_front_matter=False)      # the squash is already built on this base head: a new commit would move it
    return bool(freed)


def _patch_of(root, path):
    """(text, sha256) of `git diff HEAD --binary` for `path`, or ("", "") when it did not arrive whole."""
    script = _common.NL.join([
        "export LC_ALL=C", "cd %s" % _q(root), "RIGD=$(mktemp)",
        "git diff HEAD --binary -- %s > \"$RIGD\"" % _q(path),
        'echo "SUM:$(sha256sum < "$RIGD" | cut -d" " -f1)"', 'echo "LEN:$(wc -c < "$RIGD" | tr -d " ")"',
        'echo "PATCH-START"', 'cat "$RIGD"', 'echo', 'echo "PATCH-END"', 'rm -f "$RIGD"'])
    raw = str((_canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 90}) or {}).get("stdout") or "")
    if "PATCH-START\n" not in raw or "\nPATCH-END" not in raw:
        return "", ""
    head, _, rest = raw.partition("PATCH-START\n")
    body = rest[: rest.rindex("\nPATCH-END")]
    sums = re.search(r"SUM:([0-9a-f]{64})", head)
    size = re.search(r"LEN:(\d+)", head)
    data = body.encode("utf-8")
    if not sums or not size or int(size.group(1)) != len(data) or not data or len(data) > MAX_PATCH_BYTES:
        return "", ""
    if hashlib.sha256(data).hexdigest() != sums.group(1):
        return "", ""
    return body, sums.group(1)


def _keep_patch(cid, project, path, text, digest):
    """Write the patch under the room's record and read it back; the path, or "" when it did not stick."""
    folder = os.path.join(_config.REVIEW_DIR, "%s.leftovers" % cid)
    name = "%s-%s-%s.patch" % (time.strftime("%Y%m%dT%H%M%S", time.gmtime()), _SAFE_WORD.sub("_", project),
                               _SAFE_WORD.sub("_", path)[-60:])
    target = os.path.join(folder, name)
    _fs.atomic_write(target, text)
    back = _fs.read_bytes(target, b"")
    return target if hashlib.sha256(back).hexdigest() == digest else ""


def _note_patch(cid, entry):
    if not _records.peek_goal(cid):
        return

    def put(row):
        row["leftover_patches"] = (list(row.get("leftover_patches") or []) + [entry])[-20:]
    _records.update_goal(cid, put, light=True)


def free_agent_leftovers(project, root, cid, branch, paths, writers, codes, commit_front_matter=True):
    """Take the machine-made leftovers among `paths` out of the main tree, saving each first.

    Returns (freed, why): `freed` the paths now clean, `why` {path: reason it stayed}. Never discards without a
    verified patch. A tracked change is saved as a patch and checked out to HEAD; an untracked file is moved
    into `.merge-salvage/<cid8>/` (the move is the save). The one exception to "a person's change waits": a
    front-matter-only edit of the room's own task file (`front_matter_only_edit`) is COMMITTED, not discarded."""
    freed, why = [], {}
    for path in paths:
        writer = writers.get(path) or _writer(KIND_UNKNOWN)
        code = codes.get(path, "")
        if commit_front_matter and settles_by_commit(project, root, cid, path, code, writer):
            if commit_task_file_edit(project, root, cid, path):
                freed.append(path)
            else:
                why[path] = "the front matter edit of the task file could not be committed"
            continue
        if not resolvable(writer, code):
            why[path] = ("зміна людини" if writer["kind"] == KIND_PERSON else
                         "автора не встановлено" if writer["kind"] == KIND_UNKNOWN else "стан %r не вирішую сам" % code)
            continue
        owner = writer.get("cid") or str(cid)
        if not _records.peek_goal(owner):
            owner = str(cid)
        try:
            if code == "??":
                salvage = "%s/.merge-salvage/%s" % (root, str(cid)[:8])
                dest = "%s/%s" % (salvage, path.replace("/", "__"))
                out = _canvas.oh_post("/bash/execute_bash_command", {"command": _common.NL.join([
                    "export LC_ALL=C", "mkdir -p %s" % _q(salvage),
                    "mv -- %s %s && echo MOVED" % (_q("%s/%s" % (root, path)), _q(dest))]), "timeout": 60}) or {}
                if "MOVED" not in str(out.get("stdout") or ""):
                    why[path] = "не зміг прибрати в salvage"
                    continue
                saved = dest
            else:
                text, digest = _patch_of(root, path)
                if not text:
                    why[path] = "патч не зберігся цілим - нічого не чіпаю"
                    continue
                saved = _keep_patch(owner, project, path, text, digest)
                if not saved:
                    why[path] = "патч не перечитався - нічого не чіпаю"
                    continue
                out = _canvas.oh_post("/bash/execute_bash_command", {"command": _common.NL.join([
                    "export LC_ALL=C", "cd %s" % _q(root), "git checkout HEAD -- %s" % _q(path),
                    "git status --porcelain -- %s" % _q(path)]), "timeout": 60}) or {}
                if str(out.get("stdout") or "").strip():
                    why[path] = "після відновлення дерево не чисте (патч збережено: %s)" % saved
                    continue
        except Exception as e:                                       # noqa: BLE001 - a failed step leaves the file where it was
            why[path] = "помилка: %s" % str(e)[:80]
            continue
        freed.append(path)
        _note_patch(owner, {"project": project, "path": path, "saved": saved, "writer": writer["kind"],
                            "evidence": writer["why"], "merge_cid": str(cid), "at": time.time()})
        _common.log("dirt:", "%s: %s - залишок кімнати %s прибрано з основного дерева, збережено %s"
                    % (project, path, str(owner)[:8], saved))
    return freed, why


def report_old_unknown(project, root, days=UNKNOWN_DAYS, now=None):
    """Uncommitted files of `project` that no ledger row and no branch explains and that have sat `days` or longer.

    A change nobody can name is never deleted and never blocks forever unseen: its patch is saved (a tracked change; an
    untracked file simply stays where it is) and it is returned once - [(path, patch path or "")] - for the owner to be
    told. The same file is reported again only if it changes (`unknown-reported.json` in the ledger folder remembers its
    mtime). The owner answers with `rig-dirt mine`, or commits it."""
    now = now if now is not None else time.time()
    codes = dirt_codes(status_lines(root, []))
    if not codes:
        return []
    writers = attribute_dirt(project, root, sorted(codes), "", "")
    old = {p: w["mtime"] for p, w in writers.items()
           if w["kind"] == KIND_UNKNOWN and w.get("mtime") and now - w["mtime"] >= days * 86400}
    marks_path = os.path.join(_ledger.ledger_dir(), REPORTED_NAME)
    marks = _fs.read_json(marks_path, {}, dict).get(project) or {}
    found = []
    for path, mtime in sorted(old.items())[:MAX_REPORT]:
        if marks.get(path) == mtime:
            continue
        saved = ""
        if codes.get(path) in TRACKED_MODIFIED:
            text, digest = _patch_of(root, path)
            saved = _keep_patch("unknown-%s" % _SAFE_WORD.sub("_", project), project, path, text, digest) if text else ""
        found.append((path, saved))
        marks[path] = mtime

    def put(value):
        value[project] = {p: m for p, m in marks.items() if p in old}
    if found:
        _fs.update_json(marks_path, put)
    return found


__all__ = ["own_task_file", "front_matter_only_edit", "settles_by_commit", "commit_task_file_edit", "room_of_branch", "attribute_dirt", "say_dirt", "free_agent_leftovers", "record_write", "record_writes", "resolvable",
           "dirt_codes", "blocked_files", "status_lines", "clear_blocked", "report_old_unknown", "PERSON_PREFIX"]
