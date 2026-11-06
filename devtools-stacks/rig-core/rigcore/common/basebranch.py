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
