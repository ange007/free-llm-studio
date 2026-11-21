"""`rigcore.common.basebranch` - the one rule for "which branch is this project's base" (audit 2026-10-22, F6).

A room is cut from the base, measured against it and merged into it; a task is "done" when it is on it. Eight readers once held their own copy of the
rule, in different orders (`main` before `master`, no `.freellm/branch`, no current branch, a different last fallback), and each bug was fixed by
adding another copy. The rule, in this order:

  1. `.freellm/branch` in the project's MAIN tree (first line, blanks removed), when it names a local branch: the project's own declaration;
  2. the branch the main tree has checked out, unless it is a room's own (`task/`, `openhands/`, `review/`);
  3. `master`, else `main`;
  4. what the tree has checked out, so a project with neither name still gets an answer.

The main tree is found through the common git dir, so the answer is the same asked from a room's own worktree.

It lives in two forms of ONE rule. `RULE_SH` is the shell text (`git.BASE_RULE_SH`, run in the canvas shell; `app-host-scripts/base-branch.sh` on the
app host holds it verbatim as `freellm_base_branch`, so the shell scripts there source one source). `working_base(root, run)` is its Python twin for
the readers that are Python (`working_base(subprocess_runner(root))`, or its own runner). `tests/test_one_base_branch_2026_10_22.py` runs both, and
the shell function, against the same repositories.
"""
import os
import re
import subprocess

ROOM_BRANCH_PREFIXES = ("task/", "openhands/", "review/")      # a room's own branch is never a project's working branch, even when a tree stands on it

RULE_SH = (
    # @R@ is always double-quoted once substituted in - see the note beside @ROOT@ in
    # `hygiene_scan_project`'s template: unquoted, a Windows-style root mangles under bash's own
    # backslash stripping outside quotes, and every `-C` below silently opens nothing.
    'C=$(git -C "@R@" rev-parse --path-format=absolute --git-common-dir 2>/dev/null); '
    'M=$(dirname "$C" 2>/dev/null); BASE=; '
    'if [ -n "$C" ] && [ -r "$M/.freellm/branch" ]; then '
    'BASE=$(head -n1 "$M/.freellm/branch" | tr -d \' \\t\\r\'); fi; '
    'if [ -n "$BASE" ] && ! git -C "@R@" rev-parse --verify --quiet "refs/heads/$BASE" >/dev/null 2>&1; '
    'then BASE=; fi; '
    'if [ -z "$BASE" ] && [ -n "$C" ]; then '
    'BASE=$(git --git-dir="$C" symbolic-ref --quiet --short HEAD 2>/dev/null); '
    'case "$BASE" in task/*|openhands/*|review/*) BASE=;; esac; fi; '
    'if [ -z "$BASE" ]; then BASE=master; '
    'git -C "@R@" rev-parse --verify --quiet refs/heads/master >/dev/null 2>&1 || BASE=main; '
    'git -C "@R@" rev-parse --verify --quiet "refs/heads/$BASE" >/dev/null 2>&1 || '
    'BASE=$(git -C "@R@" rev-parse --abbrev-ref HEAD 2>/dev/null); fi; '
)


def subprocess_runner(root, timeout=30):
    """`run(args) -> (exit code, stdout)` for git in `root`: the runner `working_base` asks through, for a reader that has none of its own."""
    def run(args):
        try:
            done = subprocess.run(["git", "-c", "safe.directory=*", "-C", root] + list(args), capture_output=True, text=True, timeout=timeout)
        except Exception:                                          # noqa: BLE001 - an unreadable repository answers nothing, not a guess
            return None, ""
        return done.returncode, done.stdout or ""
    return run


def declared_branch(main_tree):
    """The first line of `<main_tree>/.freellm/branch` with blanks, tabs and carriage returns taken out; "" when there is none."""
    try:
        with open(os.path.join(main_tree, ".freellm", "branch"), encoding="utf-8", errors="replace") as handle:
            return re.sub(r"[ \t\r]", "", handle.readline().rstrip("\n"))
    except OSError:
        return ""


def back_to_base(main_tree, run=None):
    """Check the declared base (`.freellm/branch`) out again in a project's main tree that stands on another branch: the owner's
    "return the base" from the panel (the dispatcher's `canon_off_base` hold lifts by itself after it). `(ok, words)`. Never loses work:
    a tree with uncommitted changes to tracked files is refused and named, nothing is stashed or reset, and the other branch stays as it
    is (its commits are untouched; open it in its own worktree). Untracked files stay where they are; git itself refuses the switch when
    one would be overwritten."""
    if run is None:
        def run(args):                                             # git's own words on a refusal are on stderr: they are the answer
            try:
                done = subprocess.run(["git", "-c", "safe.directory=*", "-C", main_tree] + list(args), capture_output=True, text=True, timeout=120)
            except Exception:                                      # noqa: BLE001
                return None, ""
            return done.returncode, (done.stdout or "") if done.returncode == 0 else (done.stdout or "") + (done.stderr or "")
    base = declared_branch(main_tree)
    if not base:
        return False, "the project declares no base (.freellm/branch)"
    code, out = run(["branch", "--show-current"])
    if code != 0:
        return False, "git did not answer in %s" % main_tree
    here = out.strip()
    if here == base:
        return True, "already on %s" % base
    code, out = run(["status", "--porcelain", "--untracked-files=no"])
    if code != 0:
        return False, "git status did not answer in %s" % main_tree
    changed = [line[3:] for line in out.splitlines() if line.strip()]
    if changed:
        return False, "%s has uncommitted changes to %d file(s) (%s): commit them on %s first; nothing was switched" % (
            here or "the tree", len(changed), ", ".join(changed[:5]) + (" ..." if len(changed) > 5 else ""), here or "its branch")
    code, out = run(["checkout", "--quiet", base])
    if code != 0:
        return False, "git refused to check %s out: %s" % (base, (out or "").strip()[:300] or "no answer")
    return True, "switched from %s to %s; %s is kept as it was" % (here or "a detached head", base, here or "its commit")


_ZERO = "0" * 40
_OPERATION_MARKS = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer")
SAFE_GIT = ["-c", "core.fsmonitor=false", "-c", "submodule.recurse=false"]       # no stale monitor answering for the tree; never into submodules


def _catch_up_runner(main_tree, timeout):
    """`run(args) -> (code, text)`: git in `main_tree` with `SAFE_GIT`; on a failure the text is stdout and stderr (git's reason)."""
    def run(args):
        try:
            done = subprocess.run(["git", "-c", "safe.directory=*"] + SAFE_GIT + ["-C", main_tree] + list(args),
                                  capture_output=True, text=True, timeout=timeout)
        except Exception as error:                                 # noqa: BLE001 - an unanswered git refuses the catch-up
            return None, str(error)[:200]
        return done.returncode, (done.stdout or "") if done.returncode == 0 else (done.stdout or "") + (done.stderr or "")
    return run


def _nul_records(text):
    """`git ... -z` output split into its NUL-separated records ([] for none); the callers refuse a record that does not parse."""
    return [part for part in str(text or "").split("\0") if part]


def _catch_up_unchanged(run, main_tree, tree):
    """True when every file the switch to HEAD rewrites or removes (`git diff <index tree> HEAD`) holds, read afresh, exactly its index blob: each one
    is opened and hashed (`git hash-object`), not judged by its cached `stat` - over NFS a stat can be a minute old, and an edit made on the app host
    in that minute would be overwritten. A link, a missing file or any answer that does not parse is no proof: False."""
    code, out = run(["diff", "--name-only", "-z", "--no-renames", tree, "HEAD"])
    code_ls, listed = run(["ls-files", "-s", "-z"])
    if code != 0 or code_ls != 0:
        return False
    blobs = {}
    for record in _nul_records(listed):
        meta, tab, path = record.partition("\t")
        parts = meta.split()
        if not tab or len(parts) != 3:
            return False
        blobs[path] = (parts[0], parts[1])
    mine = [path for path in _nul_records(out) if path in blobs]
    if any(blobs[path][0] == "120000" for path in mine):
        return False
    for start in range(0, len(mine), 200):
        chunk = mine[start:start + 200]
        if any(not os.path.isfile(os.path.join(main_tree, *path.split("/"))) for path in chunk):
            return False
        code, out = run(["hash-object", "--"] + chunk)
        hashes = out.split() if code == 0 else []
        if len(hashes) != len(chunk) or any(found != blobs[path][1] for found, path in zip(hashes, chunk)):
            return False
    return True


def _catch_up_match(run, tree, head, history):
    """The older first-parent commit of HEAD the index tree `tree` stands for, "" for none. An exact tree first (one `git log`); else a commit the index
    equals but for a FEW files already as HEAD has them (mode and content), and only when the index differs from HEAD in many more files: the
    2026-11-08 shape (~200 staged, 1 such file). A person's revert of one file, or a `git rm`, is the opposite shape and is never matched."""
    code, out = run(["log", "--first-parent", "-n", str(history), "--format=%H %T", head + "^"])
    if code != 0:
        return ""
    commits = [line.split() for line in out.splitlines() if len(line.split()) == 2]
    for commit, commit_tree in commits:
        if commit_tree == tree:
            return commit
    code, out = run(["diff", "--cached", "--name-only", "-z", "--no-renames", "HEAD"])
    staged = len(_nul_records(out) or []) if code == 0 else 0
    code, listed = run(["ls-tree", "-r", "-z", "--full-tree", "HEAD"])
    if code != 0:
        return ""
    at_head = {}
    for record in _nul_records(listed):
        meta, tab, path = record.partition("\t")
        parts = meta.split()
        if not tab or len(parts) != 3:
            return ""                                              # a line that does not parse: refuse, never read it as "no difference"
        at_head[path] = (parts[0], parts[2])
    for commit, _tree in commits:
        code, raw = run(["diff-tree", "-r", "-z", "--no-renames", commit, tree])
        if code != 0:
            continue
        fields = _nul_records(raw)
        differs = []
        while fields:                                              # -z: ":<old mode> <new mode> <old sha> <new sha> <status>" NUL path NUL
            meta = fields.pop(0).split()
            if len(meta) < 5 or not fields:
                return ""
            differs.append((fields.pop(0), (meta[1], meta[3])))
        if not differs or len(differs) > 3 or staged < 10 * len(differs):
            continue
        if all(at_head.get(path) == (None if sha == _ZERO else (mode, sha)) for path, (mode, sha) in differs):
            return commit
    return ""


def _catch_up_blocked(run, main_tree):
    """The paths HEAD has and the index lacks that something untracked (a file, a link, a directory, or a non-directory where HEAD needs one) already
    occupies in the working tree: writing HEAD there would destroy what git does not hold."""
    code, out = run(["diff", "--cached", "--name-only", "-z", "--no-renames", "--diff-filter=D", "HEAD"])
    if code != 0:
        return ["?"]
    blocked = []
    for path in _nul_records(out):
        parts = path.split("/")
        here = os.path.join(main_tree, *parts)
        parents = [os.path.join(main_tree, *parts[:n]) for n in range(1, len(parts))]
        if os.path.lexists(here) or any(os.path.lexists(p) and (os.path.islink(p) or not os.path.isdir(p)) for p in parents):
            blocked.append(path)
    return blocked


def catch_up(main_tree, run=None, history=None, seen=None, now=None, settle_s=None):
    """Bring a canonical checkout its base moved away from back to HEAD: `(caught, words)`. 2026-11-07/08, a component project: an agent advanced
    `future` by ref while the canonical tree stood on it; the tree kept the files of an older commit, `git status` read as ~200 staged changes undoing
    the batch, and the dispatcher held the project (`canon_dirty`) for ~21 h. Caught up only when nothing git does not hold can be lost - all of:

      the tree stands on its declared base (`.freellm/branch`) with no merge, revert, cherry-pick or rebase in progress, no sparse checkout and no
      entry marked assume-unchanged or skip-worktree; the working tree equals the index (no submodule ignored, no file-system monitor trusted); the
      index differs from HEAD and stands for an older first-parent commit of it (`_catch_up_match`, the last `history`, default `budgets.CATCH_UP_HISTORY`);
      the same (HEAD, index) was seen on every pass for at least `settle_s` (default `waits.CATCH_UP_SETTLE_S`; a gap between passes longer than that
      starts the clock again) - `seen` is the caller's kept dict for this tree, which this function updates (and which remembers a "no match" so the
      history is not searched again each pass); no untracked or ignored path stands where HEAD writes (`_catch_up_blocked`: the one guard for an
      ignored file - git treats those as expendable); and every file the switch rewrites holds its index blob when opened and hashed afresh
      (`_catch_up_unchanged`: a cached stat over NFS can hide an edit of the last minute).

    Then `git read-tree -m -u <index tree> HEAD` (git's two-tree switch; it refuses an untracked file in its way as well) after the index and the
    working tree are read once more. Anything else is left as it is with the reason: the caller keeps its hold."""
    import time as _time

    import rigcore.common.budgets as _budgets
    import rigcore.common.waits as _waits
    given = run
    run = run or _catch_up_runner(main_tree, 120)
    history = int(history or _budgets.CATCH_UP_HISTORY)
    settle_s = float(_waits.CATCH_UP_SETTLE_S if settle_s is None else settle_s)
    now = _time.time() if now is None else float(now)
    seen = seen if seen is not None else {}
    base = declared_branch(main_tree)
    if not base:
        return False, "no declared base"
    code, out = run(["branch", "--show-current"])
    if code != 0 or out.strip() != base:
        return False, "the tree is not on its base %s" % base
    code, git_dir = run(["rev-parse", "--absolute-git-dir"])
    if code != 0 or not git_dir.strip():
        return False, "git did not answer"
    busy = [mark for mark in _OPERATION_MARKS if os.path.exists(os.path.join(git_dir.strip(), mark))]
    if busy:
        return False, "an operation is in progress (%s)" % ", ".join(busy)
    if run(["config", "--bool", "core.sparseCheckout"])[1].strip() == "true":
        return False, "a sparse checkout"
    code, out = run(["ls-files", "-v", "-z"])
    if code != 0 or any(item[:1].islower() or item[:1] == "S" for item in _nul_records(out)):
        return False, "an entry is marked assume-unchanged or skip-worktree" if code == 0 else "git did not list the index"

    def clean():
        return run(["diff", "--quiet", "--ignore-submodules=none"])[0] == 0

    if not clean():
        return False, "the working tree has unstaged changes"
    code, tree = run(["write-tree"])
    tree = tree.strip() if code == 0 else ""
    code, out = run(["rev-parse", "HEAD", "HEAD^{tree}"])
    head, head_tree = (out.split() + ["", ""])[:2] if code == 0 else ("", "")
    if not tree or not head:
        return False, "git did not answer"
    if tree == head_tree:
        return False, "nothing to catch up"
    if seen.get("head") != head or seen.get("tree") != tree:
        seen.clear()
        seen.update({"head": head, "tree": tree, "at": now, "match": _catch_up_match(run, tree, head, history) or "none"})
    if seen.get("last") is not None and now - float(seen["last"]) > settle_s:
        seen["at"] = now                                           # not looked at for a while: what happened meanwhile is unknown, the clock starts again
    seen["last"] = now
    if seen["match"] == "none":
        return False, "the staged difference is no older commit of %s (a person's work?): left as it is" % base
    if now - float(seen.get("at") or now) < settle_s:
        return False, "the checkout holds %s, an older commit of %s: caught up once it has stood %d min unchanged" % (
            seen["match"][:12], base, int(settle_s // 60))
    blocked = _catch_up_blocked(run, main_tree)
    if blocked:
        return False, "untracked files stand where HEAD writes (%s): left as it is" % ", ".join(blocked[:5])
    code, again = run(["write-tree"])
    if code != 0 or again.strip() != tree or not clean() or not _catch_up_unchanged(run, main_tree, tree):
        seen.clear()
        return False, "the tree changed while it was read (a file no longer holds its index blob, or the index moved)"
    matched = seen["match"]
    switch = given or _catch_up_runner(main_tree, 1800)             # never cut short: a killed switch leaves index.lock and half a tree
    code, said = switch(["read-tree", "-m", "-u", tree, "HEAD"])
    if code != 0:
        return False, "git refused the switch: %s" % (said or "").strip()[:200]
    seen.clear()
    return True, "the checkout held %s, an older commit of %s: caught up to HEAD %s" % (matched[:12], base, head[:12])


def working_base(run):
    """The project's base branch by name ("" when the tree is no repository), by the rule in the module's docstring.

    `run(args)` is `git -C <the project's main tree, or any worktree of it> <args>` as `(exit code, stdout)` (`subprocess_runner(root)`, or the
    caller's own: a stub in a test, the state model's `env.git`). It asks the same questions `RULE_SH` does, in the same order."""
    def ok(ref):
        return run(["rev-parse", "--verify", "--quiet", ref])[0] == 0

    code, out = run(["rev-parse", "--path-format=absolute", "--git-common-dir"])
    common = out.strip() if code == 0 else ""
    base = declared_branch(os.path.dirname(common)) if common else ""
    if base and not ok("refs/heads/" + base):
        base = ""
    if not base and common:
        code, out = run(["--git-dir=" + common, "symbolic-ref", "--quiet", "--short", "HEAD"])
        base = out.strip() if code == 0 else ""
        if base.startswith(ROOM_BRANCH_PREFIXES):
            base = ""
    if not base:
        base = "master" if ok("refs/heads/master") else "main"
        if not ok("refs/heads/" + base):
            code, out = run(["rev-parse", "--abbrev-ref", "HEAD"])
            base = out.strip() if code == 0 else ""
    return base


def branch_work(run, files_max=8, subjects_max=5, head="HEAD"):
    """What the branch checked out in the tree `run` asks about (or the branch `head` names) holds beyond the working base: `{"base", "ahead",
    "subjects", "files", "more"}` (`ahead` commits, the newest `subjects_max` of them as a short sha and a subject, at most `files_max` of the files
    they change and how many more there are), or None when the base or the count cannot be read. A branch on the base itself holds nothing:
    `ahead` 0. The brief of a room that continues a branch with work on it says this first (`handover_note.branch_holds`); the stages cut from a
    task whose rooms burned say it of those rooms' branch (`handover_note.burned_sections`)."""
    base = working_base(run)
    if not base or str(head).startswith("-"):
        return None
    code, out = run(["rev-list", "--count", "%s..%s" % (base, head)])
    try:
        ahead = int(out.strip()) if code == 0 else None
    except ValueError:
        ahead = None
    if ahead is None:
        return None
    work = {"base": base, "ahead": ahead, "subjects": [], "files": [], "more": 0}
    if ahead:
        code, out = run(["log", "--format=%h %s", "-n", str(subjects_max), "%s..%s" % (base, head)])
        work["subjects"] = [line.strip() for line in out.splitlines() if line.strip()] if code == 0 else []
        code, out = run(["diff", "--name-only", "%s...%s" % (base, head)])
        names = [line.strip() for line in out.splitlines() if line.strip()] if code == 0 else []
        work["files"], work["more"] = names[:files_max], max(len(names) - files_max, 0)
    return work
