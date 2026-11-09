"""`rigcore.common.mergetruth` - what git says about merges, and the one record every merge leaves.

Two questions, both answered from git and a small ledger, never from a flag one process wrote about itself:

* **Is this task merged?** `merged_in_git` - the room's branch tip or a head its record measured is reachable from the
  project's base branch, or the base carries the task-close commit (`file: <task> merged, task moved to done/`). A merge a
  person, an operator integration branch or a later stage made sets no `merged` flag (2 of 9 whole tasks by flag, 5 of 9 by git:
  docs/research/2026-10-13-independent-improvement-audit.md), so the stored flag is a cache of this: `is_merged`. A cherry-pick, a
  rebase merge and a squash leave no head in the base; they are found by patch id (`same`). `merged_cached` keeps the answer per
  head. `rigcore.merge.seen` writes it onto the record (`merged_git`), `rigcore.git.room_merged_check` asks for a caller with no
  record to write (the canvas shell or a local bash). The merge step's own `merged` stays the fast path (it also covers a fast-forward).
* **What did this merge pass?** `merge_row`/`record` - `git_finish_branch` and `apply_conflict_patch` write one line to the ledger
  (`merges.jsonl` beside the bridge's state, readable on the host) with the gate state at merge time, and the same line into the
  goal record. `unrecorded` is the nightly cross-check: a merge commit on a base branch that no line names.

Stdlib only, host-safe: the bridge runs the probe through the canvas shell, a host script through a local bash (`run`).
"""
import calendar
import re
import shlex
import time

import rigcore.common.filestore as _fs
import rigcore.common.taskdone as _taskdone
import rigcore.common.taskfile as _taskfile

# The heads a goal record measured, newest evidence first: a room's branch is deleted once merged, its recorded heads stay.
HEAD_KEYS = ("merged_head", "review_head", "test_head", "validate_head", "check_head")
_SHA = re.compile(r"^[0-9a-f]{7,40}$")
SLACK_S = 120          # a head's commit may be stamped a little before the record's `created`


def row_heads(row):
    """The distinct commit ids the record measured, `HEAD_KEYS` order."""
    out = []
    for key in HEAD_KEYS:
        value = str((row or {}).get(key) or "").strip()
        if _SHA.match(value) and value not in out:
            out.append(value)
    return out


def row_merge_commits(row):
    """The commits the rig's own merge of this room put on the base: `merged_commit`, and `merged_commits` (by project). Short or full ids."""
    row = row or {}
    found = [row.get("merged_commit")]
    if isinstance(row.get("merged_commits"), dict):
        found += list(row["merged_commits"].values())
    out = []
    for value in found:
        value = str(value or "").strip()
        if _SHA.match(value) and value not in out:
            out.append(value)
    return out


def _created_epoch(stamp):
    """The epoch of a record's `created`, or None when it is missing or unreadable: unknown is not 0 (0 would make every commit
    "newer than the room")."""
    if not str(stamp or "").strip():
        return None
    try:
        return calendar.timegm(time.strptime(str(stamp).split(".")[0].rstrip("Z"), "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return None


_OK_FN = (
    # ok REF: REF is a commit that reached the base through a merge the room's own work made, not one the base already had.
    #   - it is in the base, and
    #   - it was committed after the room was created (a room that never committed measures the base's own old tip), and
    #   - it is NOT on the base's first-parent chain: a branch tip that IS a base commit (cut from the base, never committed)
    #     is not a merge. A fast-forward merge leaves no such head and is not seen here (the cached flag, which git_finish_branch
    #     sets, covers the rig's own); a squash or a cherry-pick/rebase leaves a head that is not in the base at all: `same()`.
    'ok() { H=$(git -C "$R" rev-parse --verify --quiet "$1^{commit}" 2>/dev/null) || return 1; '
    'git -C "$R" merge-base --is-ancestor "$H" "$BASE" 2>/dev/null || return 1; '
    '[ "$(git -C "$R" log -1 --format=%ct "$H" 2>/dev/null || echo 0)" -ge @CREATED@ ] || return 1; '
    '! git -C "$R" rev-list --first-parent "$BASE" 2>/dev/null | grep -qx "$H"; }')
_SAME_FN = (
    # same REF: REF is a commit the base does NOT contain, committed after the room was created, whose work the base carries under
    # other commit ids -
    #   - a cherry-pick or rebase merge: `git cherry` finds commits on REF and every one has a patch-identical commit in the base, or
    #   - a squash of any number of commits: merging REF into the base changes nothing but task files (`merge-tree --write-tree`, no
    #     checkout) while REF does change something - every change of the branch is in the base, also when the base moved around it.
    #     A merge-tree that merges clean has answered, yes or no (a cherry-pick or rebase merge too: its commits are already in the base, so the
    #     merge is empty), and nothing else is asked. Only a conflict (the base changed the branch's own lines after the work landed) or a
    #     branch that changes only task files goes on to
    #   - a cherry-pick or rebase merge: `git cherry` finds commits on REF and every one has a patch-identical commit in the base, or
    #   - a squash by patch id: that diff has the patch id of one non-merge base commit made since the room began (the newest 300 that touch
    #     the branch's first 100 files), all asked in ONE `git log -p | git patch-id` pass, not one `git show` per commit.
    # A commit already asked in this probe (the branch tip is often a recorded head) is not asked twice.
    'same() { H=$(git -C "$R" rev-parse --verify --quiet "$1^{commit}" 2>/dev/null) || return 1; '
    'case " $SEEN " in *" $H "*) return 1;; esac; SEEN="$SEEN $H"; '
    '[ "$(git -C "$R" log -1 --format=%ct "$H" 2>/dev/null || echo 0)" -ge @CREATED@ ] || return 1; '
    '! git -C "$R" merge-base --is-ancestor "$H" "$BASE" 2>/dev/null || return 1; '
    'M=$(git -C "$R" merge-base "$BASE" "$H" 2>/dev/null) || return 1; '
    'if ! git -C "$R" diff --quiet "$M" "$H" -- . ":(exclude)docs/TASKS" 2>/dev/null; then '
    'O=$(git -C "$R" merge-tree --write-tree "$BASE" "$H" 2>/dev/null); '
    'if [ $? -eq 0 ]; then T=$(printf "%s\n" "$O" | head -n1); [ -n "$T" ] || return 1; '
    'git -C "$R" diff --quiet "$BASE" "$T" -- . ":(exclude)docs/TASKS" 2>/dev/null; return $?; fi; fi; '
    'C=$(git -C "$R" cherry "$BASE" "$H" 2>/dev/null); '
    'if [ -n "$C" ] && ! printf "%s\n" "$C" | grep -q "^+"; then return 0; fi; '
    'W=$(git -C "$R" diff "$M" "$H" 2>/dev/null | git patch-id --stable | cut -d" " -f1); [ -n "$W" ] || return 1; '
    'L=$(git -C "$R" diff --name-only -z "$M" "$H" 2>/dev/null | head -z -n 100 | xargs -0 git -C "$R" --literal-pathspecs log "$BASE" '
    '--no-merges --format=%H --since=@CREATED@ -n 300 -- 2>/dev/null); [ -n "$L" ] || return 1; '
    'printf "%s\n" "$L" | git -C "$R" log --no-walk=unsorted --stdin -p 2>/dev/null | git patch-id --stable | cut -d" " -f1 | grep -qx "$W"; }')
_LANDED_FN = (
    # landed REF: REF is a commit of this repository that the base contains. Asked of a commit the rig's own merge of the room made
    # (`row_merge_commits`): it needs no date and no first-parent test, a merge commit the rig wrote IS the room's work in the base.
    'landed() { H=$(git -C "$R" rev-parse --verify --quiet "$1^{commit}" 2>/dev/null) || return 1; '
    'git -C "$R" merge-base --is-ancestor "$H" "$BASE" 2>/dev/null; }')
_INBASE_FN = (
    # inbase REF: REF is in the base and was committed after the room was created - with NO first-parent test. Asked only about a room whose
    # branch is gone (`probe_script(gone=True)`): a hand fast-forward merge puts the room's own head on the base's first-parent chain, and
    # `ok()` rejects that exactly as it rejects a branch that never committed. For a gone branch the `created` test does the second job: a
    # head the base held before the room began is older than the room, a head the room made is newer.
    'inbase() { H=$(git -C "$R" rev-parse --verify --quiet "$1^{commit}" 2>/dev/null) || return 1; '
    'git -C "$R" merge-base --is-ancestor "$H" "$BASE" 2>/dev/null || return 1; '
    '[ "$(git -C "$R" log -1 --format=%ct "$H" 2>/dev/null || echo 0)" -ge @CREATED@ ]; }')
_CLOSE_FN = (
    # closed ID8 TEXT: the history of the task files (`$HREV`, `taskfile.history_rev`: the base until the project's history is read from the task
    # store) carries a commit whose subject has TEXT (`file: <slug> merged`), made after the room was created,
    # whose task-file diff names this room in its `rooms:` line. The slug alone is not a room: a task is worked by several rooms
    # over days, and an earlier room's close commit says nothing about this one.
    'closed() { for C in $(git -C "$R" log "$HREV" --format=%H --fixed-strings --grep="$2" 2>/dev/null); do '
    '[ "$(git -C "$R" log -1 --format=%ct "$C" 2>/dev/null || echo 0)" -ge @CREATED@ ] || continue; '
    'git -C "$R" show --format= "$C" 2>/dev/null | grep -E "^[+].*rooms:.*$1" >/dev/null && return 0; done; return 1; }')


def _commit_only_script(base_cmd, root, commits):
    """The probe of a record with no usable `created`: only the rig's own merge commit can be asked, `landed()` needs no date. A "yes" is a
    proof; anything else is `unknown` - without a start nothing else can be dated, so nothing is said to be not merged."""
    return "\n".join([base_cmd, "R=%s" % shlex.quote(str(root)), _LANDED_FN, 'if [ -z "$BASE" ]; then echo MERGED:unknown',
                      "elif %s; then echo MERGED:commit" % " || ".join("landed %s" % shlex.quote(c) for c in commits),
                      "else echo MERGED:unknown; fi"]) + "\n"


def probe_script(base_cmd, root, row, slug="", cid="", gone=False):
    """The shell script that prints one `MERGED:<how>` line: `branch` (the room's branch tip reached the base through a merge),
    `head` (a head its record measured did), `commit` (a merge commit the rig's own merge of the room recorded is in the base: what proves
    a room whose branch is gone), `ff` (only with `gone`: a recorded head is in the base and newer than the room, with or without a merge
    commit - a hand fast-forward merge, then the branch deleted), `same` (the branch or a head is not in the base, but the base carries its work under
    other commit ids: a cherry-pick, a rebase merge, a squash), `task` (the base carries a task-close commit made after the room
    began that names this room), `no`, or `unknown` (no base branch found). A row with no usable `created` can be asked only for the rig's own
    merge commit (`commit`); anything else cannot be dated, so `merged_in_git` answers unknown."""
    created = _created_epoch((row or {}).get("created"))
    if created is None:
        commits = row_merge_commits(row)
        return _commit_only_script(base_cmd, root, commits) if commits else ""
    created = max(0, created - SLACK_S)
    branch = str((row or {}).get("branch") or "")
    has_branch = bool(branch and re.match(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,200}$", branch))
    heads = row_heads(row)
    commits = row_merge_commits(row)
    lines = [base_cmd, "R=%s; SEEN=" % shlex.quote(str(root)), _OK_FN.replace("@CREATED@", str(created)),
             _SAME_FN.replace("@CREATED@", str(created))]
    if commits:
        lines.append(_LANDED_FN)
    if gone and heads:
        lines.append(_INBASE_FN.replace("@CREATED@", str(created)))
    lines.append('if [ -z "$BASE" ]; then echo MERGED:unknown')
    if has_branch:
        lines.append('elif ok %s; then echo MERGED:branch' % shlex.quote(branch))
    if heads:
        lines.append("elif %s; then echo MERGED:head" % " || ".join("ok %s" % shlex.quote(h) for h in heads))
    if gone and heads:
        lines.append("elif %s; then echo MERGED:ff" % " || ".join("inbase %s" % shlex.quote(h) for h in heads))
    if commits:
        lines.append("elif %s; then echo MERGED:commit" % " || ".join("landed %s" % shlex.quote(c) for c in commits))
    if has_branch or heads:
        lines.append("elif %s; then echo MERGED:same" % " || ".join("same %s" % shlex.quote(r) for r in ([branch] if has_branch else []) + heads))
    short = str(cid or "")[:8].lower()
    if _taskdone.is_task_slug(slug) and re.match(r"^[0-9a-f]{8}$", short):
        lines.insert(4, _taskfile.rev_sh(root, "HREV", "history") + _CLOSE_FN.replace("@CREATED@", str(created)))
        lines.append('elif [ -n "$HREV_OK" ] && closed %s %s; then echo MERGED:task' % (short, shlex.quote("file: %s merged" % slug)))
        # a history that does not resolve (the store the project's history is read from is missing) cannot say "no": that is UNKNOWN
        lines.append('elif [ -z "$HREV_OK" ]; then echo MERGED:unknown')
    lines.append("else echo MERGED:no; fi")
    return "\n".join(lines) + "\n"


def verdict(out):
    """`(merged, how)` from a probe's output: `(True, how)`, `(False, "no")`, or `(None, "unknown")` - never a guess."""
    said = str(out or "")
    for how in ("branch", "head", "commit", "ff", "same", "task"):
        if "MERGED:%s" % how in said:
            return True, how
    return (False, "no") if "MERGED:no" in said else (None, "unknown")


def merged_in_git(row, root, run, base_cmd, slug="", cid="", gone=False):
    """`(merged, how)` for the room `row` (goal id `cid`; `slug` the task file it works) in the repository at `root`. `run(script)`
    returns the script's stdout, or None when it could not run; a probe that fails, or a row with no `created` (and no merge commit of its
    own to ask for), is `(None, "unknown")`, which no caller treats as "not merged". `gone`: the room's branch is not visible (`probe_script`)."""
    if not root:
        return None, "unknown"
    try:
        script = probe_script(base_cmd, root, row, slug, cid, gone)
        return verdict(run(script)) if script else (None, "unknown")
    except Exception:                                            # noqa: BLE001 - an unread repository is not an answer
        return None, "unknown"


def _anc(sha, of):
    return 'git -C "$R" merge-base --is-ancestor %s %s 2>/dev/null' % (sha, of)


def no_check_script(base_cmd, root, branch, heads, commits, slug="", memo=None):
    """The script behind `no_check`: prints `STATE:<base sha>:<branch tip sha>` and, when `memo` (`{"base","tip","at"}`, what the last "no" saw)
    still proves that "no", the lists `P:` (the branch's files) and `X:` (what the base changed since, `git diff --name-status`) then `ENDED`."""
    q = shlex.quote
    lines = [base_cmd, "R=%s" % q(str(root)), 'B=$(git -C "$R" rev-parse --verify --quiet "$BASE^{commit}" 2>/dev/null)',
             'T=$(git -C "$R" rev-parse --verify --quiet %s 2>/dev/null)' % q("refs/heads/%s^{commit}" % branch),
             'echo "STATE:$B:$T"', '[ -n "$B" ] && [ -n "$T" ] || exit 0']
    if not memo or not memo.get("base") or not memo.get("tip"):
        return "\n".join(lines) + "\n"
    mb, mt = q(str(memo["base"])), q(str(memo["tip"]))
    lines += ['[ "$T" = %s ] || exit 0' % mt, _anc(mb, '"$B"') + " || exit 0", _anc('"$T"', '"$B"') + " && exit 0"]
    lines += [_anc(q(c), '"$B"') + " && exit 0" for c in heads + commits]
    lines += [_anc(q(h), '"$T"') + " || exit 0" for h in heads]
    if _taskdone.is_task_slug(slug):
        since = int(float(memo.get("at") or 0)) - SLACK_S
        lines += [_taskfile.rev_sh(root, "HREV", "history") + '[ -n "$HREV_OK" ] || exit 0',
                  'git -C "$R" log "$HREV" --since=@%d --format=%%s --fixed-strings --grep=%s 2>/dev/null | grep -q . && exit 0'
                  % (since, q("file: %s merged" % slug))]
    lines += ['for A in %s "$B"; do M=$(git -C "$R" merge-base "$A" "$T" 2>/dev/null) || exit 0; '
              'git -C "$R" diff --name-only "$M" "$T" 2>/dev/null | sed "s/^/P:/"; done' % mb,
              'git -C "$R" diff --name-status --no-renames %s "$B" 2>/dev/null | sed "s/^/X:/"' % mb, "echo ENDED"]
    return "\n".join(lines) + "\n"


def no_check(row, root, run, base_cmd, memo=None, slug=""):
    """`(state, holds)`: `state` is `{"base","tip"}` of the room's branch now (None: no such local branch or it could not be read), `holds` is
    True only when `memo` (what the last "no" saw: base sha, branch tip sha, time) PROVES that "no" still stands without asking again:
    the branch tip is the same; the base only grew; neither the tip, a recorded head, nor a commit of the rig's own merge is in the base; every
    recorded head is in the tip's history; no task-close commit for the room came since; and what the base changed since touches none of the
    branch's files (`merge-tree` and `cherry` for a path decide from the base's, the branch's and the merge-base's versions of that path
    alone, so they cannot flip while the base's version is untouched) nor deletes a directory that holds one (a directory rename can move a
    file). A branch with no file outside docs/TASKS never holds. Anything unreadable is "does not hold": the room is asked."""
    branch = str((row or {}).get("branch") or "")
    if not root or not re.match(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,200}$", branch):
        return None, False
    try:
        out = str(run(no_check_script(base_cmd, root, branch, row_heads(row), row_merge_commits(row), str((row or {}).get("task") or ""), memo)) or "")
    except Exception:                                            # noqa: BLE001 - an unread repository is not an answer
        return None, False
    got = next((ln[6:].split(":") for ln in out.splitlines() if ln.startswith("STATE:")), None)
    if not got or len(got) != 2 or not all(got):
        return None, False
    state = {"base": got[0], "tip": got[1]}
    if "ENDED" not in out.splitlines():
        return state, bool(memo) and state == {"base": memo.get("base"), "tip": memo.get("tip")}
    mine = {ln[2:] for ln in out.splitlines() if ln.startswith("P:") and not ln[2:].startswith("docs/TASKS/")}
    if not mine:
        return state, False
    for ln in out.splitlines():
        if ln.startswith("X:"):
            status, _, path = ln[2:].partition("\t")
            folder = path.rsplit("/", 1)[0] + "/" if "/" in path else None
            if path in mine or (status.startswith("D") and folder and any(m.startswith(folder) for m in mine)):
                return state, False
    return state, True


_TRUE = ("true", "1", "yes")
NO_TTL_S = 120          # a "no" is asked again after this long (a merge may land); a "yes" is kept: the base only grows
_SEEN = {}


def _true(value):
    return value is True or str(value or "").strip().lower() in _TRUE


def merged_cached(row, root, run, base_cmd, slug="", cid="", now=None):
    """`merged_in_git`, remembered per room head: the key is the project, the branch, every head the record measured, the room's start
    and its task. A "yes" stays for the life of the process; a "no" for `NO_TTL_S`; an "unknown" is never kept. A room that measured a
    new head is a new key. Callers that sweep many rooms every tick (panel, dispatcher, a nightly model count) pay for each head once."""
    row = row or {}
    key = (str(root), str(row.get("branch") or ""), tuple(row_heads(row)), tuple(row_merge_commits(row)), str(row.get("created") or ""),
           str(slug), str(cid)[:8])
    now = time.time() if now is None else now
    seen = _SEEN.get(key)
    if seen and (seen[0] or now - seen[2] < NO_TTL_S):
        return seen[0], seen[1]
    merged, how = merged_in_git(row, root, run, base_cmd, slug, cid)
    if merged is not None:
        if len(_SEEN) > 4000:
            _SEEN.clear()
        _SEEN[key] = (merged, how, now)
    return merged, how


def is_merged(row, git=None):
    """The one reading of "merged", for a goal record (or any mapping with its fields). Three sources, a "yes" from any of them wins:
    the merge step's own flag (`merged`, the fast path: it also covers a fast-forward, which a probe of git does not see), the
    flag written from git's answer (`merged_git`, set by `rigcore.merge.seen.settle`), and `git`, an answer the caller just asked
    (`merged_cached`). A "no" from git alone never un-merges what the merge step recorded."""
    row = row or {}
    return _true(row.get("merged")) or _true(row.get("merged_git")) or bool(git)


def tags_merged(tags):
    """`is_merged` for a conversation's tags (`records.TAG_FIELDS` names them `merged` and `mergedgit`)."""
    tags = tags or {}
    return _true(tags.get("merged")) or _true(tags.get("mergedgit"))


# ------------------------------------------------------------------------------------------------ the merge record
GATE_KEYS = ("test_green", "test_line", "test_head", "test_scope", "review_ok", "review_verdict", "review_overruled", "review_strength",
             "validate_ok", "validate_line", "check_green", "check_line", "hygiene_overruled")


def gate_state(row, why=""):
    """The gate as the record stood at merge time: the run line, the head, the review verdict, the check."""
    row = row or {}
    state = {key: row[key] for key in GATE_KEYS if key in row and row[key] not in (None, "")}
    state["why"] = " ".join(str(why or "").split())[:200]
    return state


def merge_row(cid, project, path, shas, row, why="", reason="", base_before="", task=""):
    """One ledger line. `path` names which door the merge came through (panel, auto, telegram, conflict-patch, operator ...);
    `shas` are the commits it put on the base (the merge commit and the task-close commit on top of it); `base_before` is the base's
    head the merge was made on (the auto-merge breaker reads the base's failures at that head to tell new ones from old).
    `task` is the task file's slug as the lineage names it (`roomtask.of_room`); the room's title stands in only when none is named."""
    row = row or {}
    line = {"v": 1, "at": round(time.time(), 3), "cid": str(cid)[:8], "project": project, "path": path or "unknown",
            "task": str(task or row.get("title") or "")[:110], "branch": str(row.get("branch") or ""),
            "head": (row_heads(row) or [""])[0], "shas": [s for s in shas if s], "gate": gate_state(row, why),
            "overruled": bool(row.get("review_overruled")), "reason": str(reason or row.get("review_overruled_by") or "")[:200]}
    if _SHA.match(str(base_before or "")):
        line["base_before"] = str(base_before)
    return line


def write_line(ledger, cid, project, path, shas, row, why="", reason="", base_before="", task=""):
    """Append the merge's line to `ledger` and return it; the caller puts it into the goal record (`merge_records`). A ledger that
    cannot be written is logged by the caller and never blocks a merge that already landed."""
    line = merge_row(cid, project, path, shas, row, why, reason, base_before, task)
    _fs.append_jsonl(ledger, line)
    return line


# ------------------------------------------------------------------------------------------------ the cross-check
def recorded_shas(lines):
    """Every commit id a ledger line names, as a set of full ids."""
    return {s for line in lines or [] for s in line.get("shas") or []}


def unrecorded(commits, lines, since=0):
    """The merge commits no ledger line names. `commits` are `(sha, parents, at, author, subject)` of a base branch's first-parent
    history; only a commit with two or more parents is a merge. `since` is an epoch floor (a ledger can only know merges made
    after it existed). A commit counts as recorded when a line names its full id or an id it is a prefix of."""
    known = recorded_shas(lines)
    out = []
    for sha, parents, at, author, subject in commits:
        if len(str(parents).split()) < 2 or at < since:
            continue
        if sha in known or any(k.startswith(sha) or sha.startswith(k) for k in known if len(k) >= 7):
            continue
        out.append((sha, at, author, subject))
    return out


ACK_PATH = "operator"      # `merge-crosscheck --acknowledge` writes its line with this path


def _names_a_commit(known, sha):
    return any(k.startswith(sha) or sha.startswith(k) for k in known if len(k) >= 7 and len(sha) >= 7)


def closed_gates(lines, since=0):
    """The ledger lines whose own gate state says the merge was not allowed (a validate FAIL, or a red run that was not overruled),
    made at or after the epoch `since` and not acknowledged: an acknowledgement line (`path` operator) naming one of its commits
    closes it, the way it closes an unrecorded merge. Without both, one such line would warn every night for ever."""
    lines = list(lines or [])
    acked = {sha for line in lines if line.get("path") == ACK_PATH for sha in line.get("shas") or []}
    out = []
    for line in lines:
        gate = line.get("gate") or {}
        if line.get("path") == ACK_PATH or (line.get("at") or 0) < since:
            continue
        if any(_names_a_commit(acked, sha) for sha in line.get("shas") or []):
            continue
        if gate.get("validate_ok") is False or (gate.get("test_green") is False and not line.get("overruled")):
            out.append(line)
    return out


__all__ = ["HEAD_KEYS", "probe_script", "verdict", "merged_in_git", "no_check", "no_check_script", "merged_cached", "is_merged", "tags_merged", "gate_state", "merge_row", "write_line", "recorded_shas",
           "unrecorded", "closed_gates", "row_heads", "row_merge_commits", "ACK_PATH"]
