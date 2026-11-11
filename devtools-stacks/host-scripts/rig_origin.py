"""Make git's own state agree with what the vendored worktree resolver will pick, before it ever runs.

`rig-canvas-71`: `_get_worktree_start_point()` (agent-canvas's vendored `openhands.agent_server
.conversation_service`, not this rig's code) resolves a fresh native worktree's start point by policy:
`origin/<default>` unconditionally whenever `refs/remotes/origin/HEAD` resolves as a symbolic ref - local
`main`/`master` are consulted only when that symref lookup fails. That is the right default for a project
whose `origin` really is authoritative. It is the wrong one here: this rig's own convention is that GitHub
`origin` remotes are deliberately unused fossils, `/srv/git/*.git` mirrors are what's real, and every commit
that matters lands on local `main`/`master` and never reaches `origin` at all. Confirmed live 2026-09-14:
kontrl's `origin/master` is frozen at a 2023 commit 403 commits behind local `master`, `origin/HEAD` is a
working symlink for it (unlike every other project checked - see `check_all()`), and the vendored resolver
picked it, giving a freshly dispatched room a worktree 3 years out of date with no warning at all.

The fix is not "always trust local" - that just inverts the same blind assumption (and this rig has already
been bitten by the opposite shape: `components/pie-js`'s `main` sitting stale behind `future`, fixed by
merging content between the lines, not by hardcoding a winner). It is a real comparison, run fresh every
time: whichever of `origin/<default>` and the project's local base has the newer commit is the one dispatch
should actually start from. The local base is the rig's one rule (`rigcore.common.basebranch.working_base`:
`.freellm/branch`, the checked-out working branch, `master`, `main`), never an order of its own, and git's own state - not a downstream patch - is what is made to agree with it.

Two actions, never both, never a third one invented:

  * local is newer (the expected case in this rig, by design): `git remote set-head origin --delete`.
    This only ever touches this checkout's own `refs/remotes/origin/HEAD` symref - confirmed with
    `GIT_TRACE=1`/`GIT_TRACE_CURL=1` against a scratch repo: zero network activity, the actual remote on
    GitHub is never contacted. With the symref gone, the vendored resolver's own `main -> master -> HEAD`
    fallback takes over - nothing here duplicates or races that logic.
  * `origin/<default>` is genuinely newer: fast-forward local to it. Never force, never rewrite history.
    If local has diverged (its tip is not an ancestor of `origin/<default>`), refuse loudly and change
    nothing - that is a decision for a person, not something this tool resolves on its own.

No `origin` remote, or `origin/HEAD` not a working symbolic ref: skip cleanly. That is the correct,
already-safe state most projects in this rig are in - not a failure to report.

Run directly for the standalone check (`python3 rig_origin.py <path> [<path> ...]`, `--dry-run` to report
without changing anything) or imported (`check_and_fix(path)`) by whatever is about to ask the canvas for a
native worktree - see `rig-origin-check` in `review-server`'s `dispatch_task()` for the live call site.
"""
import json
import os
import subprocess
import sys

import rigcore.common.basebranch as _basebranch

GIT_TIMEOUT = 30
FETCH_TIMEOUT = 15


def _git(args, cwd, timeout=GIT_TIMEOUT):
    try:
        return subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        class _Fake:
            returncode = 1
            stdout = ""
            stderr = str(error)
        return _Fake()


def _origin_default_ref(path):
    """The branch `refs/remotes/origin/HEAD` names, or None when there is no working symref."""
    r = _git(["symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"], path)
    if r.returncode != 0:
        return None
    ref = r.stdout.strip()
    prefix = "refs/remotes/origin/"
    if not ref.startswith(prefix):
        return None
    return ref[len(prefix):]


def _local_default_branch(path):
    """The project's base (`basebranch.working_base`, the one rule) when it is a local branch, else None."""
    base = _basebranch.working_base(_basebranch.subprocess_runner(path))
    if base and _git(["rev-parse", "--verify", "--quiet", "refs/heads/" + base], path).returncode == 0:
        return base
    return None


def _commit_time(path, ref):
    r = _git(["log", "-1", "--format=%ct", ref], path)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    try:
        return int(r.stdout.strip())
    except ValueError:
        return None


def check_and_fix(path, apply=True, fetch_timeout=FETCH_TIMEOUT):
    """Compare `origin/<default>` against the project's local base for the repo at `path` and, if `apply`,
    make git's own state agree with whichever is actually current. Returns a plain dict, never raises for
    an ordinary "nothing to do here" project - those are reported as `action: "skip"`, not as errors.
    """
    result = {"path": path, "action": "skip", "reason": "", "detail": {}}
    if not os.path.isdir(os.path.join(path, ".git")):
        result["reason"] = "not a git repository (no .git)"
        return result
    if _git(["remote", "get-url", "origin"], path).returncode != 0:
        result["reason"] = "no origin remote configured"
        return result
    # Best-effort, exactly as tolerant as the vendored resolver itself: origin here is routinely a fossil
    # this host has no credentials for (`fatal: could not read Username for 'https://github.com'`,
    # confirmed live for kontrl on both the app host and the devtools host) - a failed fetch means the
    # comparison runs on the last cached `origin/<default>`, not that the check refuses to run.
    _git(["fetch", "origin"], path, timeout=fetch_timeout)
    default_ref = _origin_default_ref(path)
    if not default_ref:
        result["reason"] = "origin/HEAD is not a working symbolic ref"
        return result
    origin_full = "origin/" + default_ref
    if _git(["rev-parse", "--verify", "--quiet", origin_full], path).returncode != 0:
        result["reason"] = "origin/HEAD names %s, which does not resolve" % origin_full
        return result
    local_branch = _local_default_branch(path)
    if not local_branch:
        result["reason"] = "no local base branch to compare against"
        return result
    t_origin = _commit_time(path, origin_full)
    t_local = _commit_time(path, "refs/heads/" + local_branch)
    result["detail"] = {
        "origin_ref": origin_full, "origin_time": t_origin,
        "local_branch": local_branch, "local_time": t_local,
    }
    if t_origin is None or t_local is None:
        result["reason"] = "could not read a commit timestamp for one side"
        return result

    if t_local >= t_origin:
        result["action"] = "neutralise_origin_head"
        result["reason"] = "local %s (%d) is at least as current as %s (%d)" % (
            local_branch, t_local, origin_full, t_origin)
        if apply:
            r = _git(["remote", "set-head", "origin", "--delete"], path)
            if r.returncode != 0:
                result["action"] = "error"
                result["reason"] = (r.stderr or r.stdout).strip()[:300]
        return result

    # origin/<default> is genuinely newer than local. Refuse to force anything: only act when local's
    # tip is an ancestor of origin's (a clean fast-forward), never when the two have actually diverged.
    merge_base = _git(["merge-base", "refs/heads/" + local_branch, origin_full], path).stdout.strip()
    local_head = _git(["rev-parse", "refs/heads/" + local_branch], path).stdout.strip()
    if not merge_base or merge_base != local_head:
        result["action"] = "refuse_diverged"
        result["reason"] = (
            "origin/%s (%d) is newer than local %s (%d) and local has diverged (merge-base %s != local "
            "HEAD %s) - a person has to resolve this, not this tool" % (
                default_ref, t_origin, local_branch, t_local,
                (merge_base or "?")[:10], (local_head or "?")[:10]))
        return result

    result["action"] = "fast_forward"
    result["reason"] = "%s (%d) is newer than local %s (%d) and is a clean fast-forward" % (
        origin_full, t_origin, local_branch, t_local)
    if apply:
        current = _git(["branch", "--show-current"], path).stdout.strip()
        if current == local_branch:
            r = _git(["merge", "--ff-only", origin_full], path)
        else:
            # Updates the ref directly without touching the working tree or requiring it to be checked
            # out - the safe idiom for fast-forwarding a branch that is not the one currently active.
            r = _git(["fetch", ".", "%s:refs/heads/%s" % (origin_full, local_branch)], path)
        if r.returncode != 0:
            result["action"] = "error"
            result["reason"] = (r.stderr or r.stdout).strip()[:300]
    return result


def check_all(paths, apply=True):
    return [check_and_fix(p, apply=apply) for p in paths]


if __name__ == "__main__":
    args = sys.argv[1:]
    dry = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    if not args:
        sys.exit("usage: rig_origin.py [--dry-run] <project-path> [<project-path> ...]")
    out = check_all(args, apply=not dry)
    print(json.dumps(out, indent=2))
    if any(r["action"] == "error" for r in out):
        sys.exit(1)
