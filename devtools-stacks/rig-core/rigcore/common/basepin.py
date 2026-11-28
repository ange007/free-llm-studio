"""`rigcore.common.basepin` - the read-only strict probe for a project's pinned base branch (Git policy foundation, design 2026-11-27).

A *pin* is the persisted policy's declaration of a project's base: a **branch name** only (plus the project identity and policy revision).
The branch's commit is never frozen into the policy; the probe resolves the branch's current tip afresh on every call. An *operation*
(dispatch, review, landing, ...) may additionally pass an `expected_commit` - the tip it planned against - and the probe reports
`stale` when the branch has moved since then.

The probe answers one question, fail-closed, from a fresh read of the repository at `root`:

    is this checkout, in this exact repository, on the pinned branch, at a tip the caller can use?

It returns a dict carrying the project identity, the branch, the freshly resolved base commit and a reason code. The code is one of:

    match        - the checkout is the pinned base at its current tip (top level, HEAD and branch ref all agree)
    mismatch     - evidence confirms a different named branch is checked out in this exact repository
    detached     - HEAD names no branch
    missing      - the pinned branch or a required commit is absent (deleted / unborn / not present)
    stale        - the branch moved since the operation's expected commit, or the checkout sits behind the branch's tip after a move
    unavailable  - git cannot be read, or the pin cannot be checked (no repository, broken worktree pointer, malformed pin,
                   an expected commit that is not an exact hex object id, or a root that is not itself the repository top level)
    unpinned     - `None` or an explicitly empty record was supplied: a confirmed unpinned project, for which the caller keeps the
                   legacy resolution

Only `mismatch` describes a confirmed disagreement of the exact repository - a different named branch checked out there. A root that is not
the repository top level (parent capture) is `unavailable`, and a checkout merely behind the branch tip is `stale`, so neither can ever trigger
a sync pause. The probe never falls back, never mutates the repository, never freezes a SHA into the policy, and never touches `basebranch`
(legacy resolution stays unchanged). An injectable tuple runner `run(args) -> (code, stdout)` makes every git call substitutable in tests; a
runner-free call uses plain `git -C root`, so Git's own trust rules decide and an untrusted directory answers `unavailable`.

For the gates of an operation that never asks the checkout where HEAD sits (`gate_probe`, the review's and the merge's base gate, design
2026-11-27): a weaker question, the same fail-closed rules - does this exact top-level repository hold the pinned branch as a ref?
"""
import os
import re
import subprocess

MATCH = "match"
MISMATCH = "mismatch"
DETACHED = "detached"
MISSING = "missing"
STALE = "stale"
UNAVAILABLE = "unavailable"
UNPINNED = "unpinned"

REASONS = (MATCH, MISMATCH, DETACHED, MISSING, STALE, UNAVAILABLE, UNPINNED)

_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/\-]*$")
_HEX_RE = re.compile(r"^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})$")


def _is_hex_object_id(value):
    """True for an exact hex object id (SHA-1 or SHA-256). A symbolic ref, an abbreviation or anything else is not one."""
    return isinstance(value, str) and bool(_HEX_RE.match(value))


def _is_valid_branch(name):
    name = str(name or "")
    if not name or name.startswith("-") or ".." in name:
        return False
    if " " in name or "\t" in name or "\n" in name or "\r" in name:
        return False
    if not _BRANCH_RE.match(name):
        return False
    if name.endswith(".lock") or name.endswith("/") or "//" in name:
        return False
    return True


def probe_runner(root, timeout=30):
    """`run(args) -> (exit code, stdout)` for git in `root`: the runner `probe` and `gate_probe` ask through when none is supplied.

    Git's own trust rules apply (no `safe.directory` override): an untrusted directory fails the call, which the probe reports as
    `unavailable` - fail closed."""
    root = str(root)

    def run(args):
        try:
            done = subprocess.run(["git", "-C", root] + list(args),
                                  capture_output=True, text=True, timeout=timeout)
        except Exception:  # noqa: BLE001 - an unreadable repository answers nothing, not a guess
            return None, ""
        return done.returncode, (done.stdout or "")

    return run


def _call(run, args):
    """Call `run` (a tuple runner) and return `(code, stdout)`."""
    try:
        code, out = run(list(args))
    except Exception:  # noqa: BLE001
        return None, ""
    if out is None:
        out = ""
    if isinstance(out, (bytes, bytearray)):
        out = out.decode("utf-8", "replace")
    elif not isinstance(out, str):
        out = str(out)
    return code, out


def _norm_root(path):
    if not path:
        return ""
    return os.path.normpath(os.path.abspath(str(path)))


def _result(project, branch, commit, reason, words, *, expected_commit=None, top_level="", common_dir="",
            head_branch="", head_commit=""):
    return {
        "project": project,
        "branch": branch,
        "commit": commit,
        "expected_commit": expected_commit,
        "reason": reason,
        "ok": reason == MATCH,
        "top_level": top_level,
        "common_dir": common_dir,
        "head_branch": head_branch,
        "head_commit": head_commit,
        "words": words,
    }


def probe(root, pin, run=None):
    """Read-only strict probe of `root` against the explicit `pin`.

    `pin` is a mapping with `branch` (required), an optional `expected_commit` (an exact hex object id - the tip the operation planned
    against, never a symbolic ref or abbreviation), and an optional `project` identity; `None` or an explicitly empty record means a
    confirmed unpinned project. `run` is an injectable tuple runner `run(args) -> (code, stdout)`; when omitted one is built for `root`.
    """
    root = "" if root is None else str(root)

    # confirmed unpinned: no pin supplied at all, or an explicitly empty record
    if pin is None or pin == {}:
        return _result(None, None, None, UNPINNED, "no pin supplied: confirmed unpinned")

    # a pin must be a mapping; anything else is malformed and must not fall back
    if not isinstance(pin, dict):
        return _result(None, None, None, UNAVAILABLE, "the pin is malformed (not a mapping)")

    project = pin.get("project")
    branch = pin.get("branch")
    expected_commit = pin.get("expected_commit")

    # the pin must name a branch to be checkable
    if not branch:
        return _result(project, branch, None, UNAVAILABLE, "the pin is not usable (missing branch)")

    branch = str(branch)
    if not _is_valid_branch(branch):
        return _result(project, branch, None, UNAVAILABLE, "the pin names an invalid branch %r" % branch)

    # an expected commit, when supplied, must be an exact hex object id: no symbolic ref, no abbreviation
    if expected_commit is not None and not _is_hex_object_id(expected_commit):
        return _result(project, branch, None, UNAVAILABLE,
                       "the pin's expected_commit %r is not an exact hex object id" % (expected_commit,))

    if run is None:
        run = probe_runner(root)

    # 1. exact repository top level (no parent capture). A root that is not the top level is `unavailable`,
    #    never `mismatch`, so it can never trigger a sync pause.
    code, out = _call(run, ["rev-parse", "--show-toplevel"])
    toplevel = out.strip() if code == 0 else ""
    if code is None or code != 0 or not toplevel:
        return _result(project, branch, None, UNAVAILABLE,
                       "git did not name a repository top-level for %s" % root)
    if _norm_root(toplevel) != _norm_root(root):
        return _result(project, branch, None, UNAVAILABLE,
                       "the supplied root %s is not the repository top-level %s (parent capture or wrong tree)" % (root, toplevel),
                       top_level=toplevel)

    # 2. common directory (a linked worktree resolves to the shared one)
    code, out = _call(run, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    common = out.strip() if code == 0 else ""
    if code is None or code != 0 or not common:
        code2, out2 = _call(run, ["rev-parse", "--git-common-dir"])
        common = out2.strip() if code2 == 0 else ""
        if code2 is None or code2 != 0 or not common:
            return _result(project, branch, None, UNAVAILABLE,
                           "git did not name the common directory", top_level=toplevel)
        if not os.path.isabs(common):
            common = os.path.join(toplevel, common)

    # 3. resolve the pinned branch's current tip afresh
    code, out = _call(run, ["rev-parse", "--verify", "--quiet", "--end-of-options", "refs/heads/" + branch + "^{commit}"])
    fresh = out.strip() if code == 0 else ""
    if code is None or code != 0 or not fresh:
        return _result(project, branch, None, MISSING,
                       "the pinned branch ref refs/heads/%s is missing" % branch,
                       top_level=toplevel, common_dir=common)

    # 4. resolve the operation's expected commit, if supplied
    resolved_expected = None
    if expected_commit is not None:
        code, out = _call(run, ["rev-parse", "--verify", "--quiet", "--end-of-options", expected_commit + "^{commit}"])
        resolved_expected = out.strip() if code == 0 else ""
        if code is None or code != 0 or not resolved_expected:
            return _result(project, branch, fresh, MISSING,
                           "the expected commit %s is not present in the repository" % expected_commit,
                           expected_commit=expected_commit, top_level=toplevel, common_dir=common)

    # 5. stale: the branch moved since the operation's expected commit
    if resolved_expected is not None and fresh != resolved_expected:
        return _result(project, branch, fresh, STALE,
                       "the pinned branch %s moved from %s to %s" % (branch, resolved_expected[:12], fresh[:12]),
                       expected_commit=expected_commit, top_level=toplevel, common_dir=common)

    # 6. named HEAD
    code, out = _call(run, ["symbolic-ref", "--quiet", "--short", "HEAD"])
    head_branch = out.strip() if code == 0 else ""
    symbolic_ok = (code == 0)
    if code is None:
        return _result(project, branch, fresh, UNAVAILABLE,
                       "git did not answer HEAD", top_level=toplevel, common_dir=common,
                       expected_commit=expected_commit)

    codeh, outh = _call(run, ["rev-parse", "--verify", "--quiet", "--end-of-options", "HEAD^{commit}"])
    head_commit = outh.strip() if codeh == 0 else ""

    # detached HEAD
    if not symbolic_ok and head_commit:
        return _result(project, branch, fresh, DETACHED,
                       "HEAD is detached at %s, not on %s" % (head_commit[:12], branch),
                       expected_commit=expected_commit, top_level=toplevel, common_dir=common,
                       head_branch=head_branch, head_commit=head_commit)

    # unborn HEAD
    if not head_commit:
        return _result(project, branch, fresh, MISSING,
                       "HEAD has no commit (unborn repository)", expected_commit=expected_commit,
                       top_level=toplevel, common_dir=common, head_branch=head_branch)

    # 7. mismatch: a different named branch is checked out in this exact repository
    if head_branch != branch:
        return _result(project, branch, fresh, MISMATCH,
                       "HEAD names %r, not the pinned branch %r" % (head_branch or "(detached)", branch),
                       expected_commit=expected_commit, top_level=toplevel, common_dir=common,
                       head_branch=head_branch, head_commit=head_commit)

    # 8. HEAD is on the pinned branch but not at its tip: the branch moved across reads (an ordinary fast-forward),
    #    which is a stale checkout, not a disagreement - it must never pause the sync
    if head_commit != fresh:
        return _result(project, branch, fresh, STALE,
                       "HEAD is at %s, the base tip is %s (the branch moved across reads: a stale checkout, not a mismatch)"
                       % (head_commit[:12], fresh[:12]),
                       expected_commit=expected_commit, top_level=toplevel, common_dir=common,
                       head_branch=head_branch, head_commit=head_commit)

    return _result(project, branch, fresh, MATCH,
                   "the checkout matches the pin: %s at %s" % (branch, fresh[:12]),
                   expected_commit=expected_commit, top_level=toplevel, common_dir=common,
                   head_branch=head_branch, head_commit=head_commit)


def gate_probe(root, pin, run=None):
    """The read-only gate check for an operation that never asks the checkout where HEAD sits (a review reads the
    task's branch; a merge builds on a scratch index and moves the base by ref, so the checkout's state is
    irrelevant to it): does this repository, at this exact top level, hold the pinned branch as a ref?

    Fail-closed, from a fresh read of the repository at `root`; the reason is one of:

        match       - the exact top-level repository resolves the pinned branch's ref to a commit
        missing     - the pinned branch's ref does not resolve to a commit (deleted / unborn / not present)
        unavailable - git cannot be read, or the pin cannot be checked (no repository, a malformed pin, or a root
                      that is not itself the repository top level)
        unpinned    - `None` or an explicitly empty record was supplied: a confirmed unpinned project, for which
                      the caller keeps the legacy resolution

    There is no `mismatch`, `detached` or `stale`: HEAD is not asked, so none of those can occur here. `pin` is as
    in `probe` (`expected_commit` is not taken: nothing is planned against a tip - the operation's own reads are);
    `run` is the injectable tuple runner `run(args) -> (code, stdout)`, built for `root` when omitted.
    """
    root = "" if root is None else str(root)

    # confirmed unpinned: no pin supplied at all, or an explicitly empty record
    if pin is None or pin == {}:
        return _result(None, None, None, UNPINNED, "no pin supplied: confirmed unpinned")

    # a pin must be a mapping; anything else is malformed and must not fall back
    if not isinstance(pin, dict):
        return _result(None, None, None, UNAVAILABLE, "the pin is malformed (not a mapping)")

    project = pin.get("project")
    branch = pin.get("branch")

    # the pin must name a branch to be checkable
    if not branch:
        return _result(project, branch, None, UNAVAILABLE, "the pin is not usable (missing branch)")

    branch = str(branch)
    if not _is_valid_branch(branch):
        return _result(project, branch, None, UNAVAILABLE, "the pin names an invalid branch %r" % branch)

    if run is None:
        run = probe_runner(root)

    # 1. exact repository top level (no parent capture): a root that is not the top level is `unavailable`,
    #    never a match, so a wrong tree can never confirm a pin
    code, out = _call(run, ["rev-parse", "--show-toplevel"])
    toplevel = out.strip() if code == 0 else ""
    if code is None or code != 0 or not toplevel:
        return _result(project, branch, None, UNAVAILABLE,
                       "git did not name a repository top-level for %s" % root)
    if _norm_root(toplevel) != _norm_root(root):
        return _result(project, branch, None, UNAVAILABLE,
                       "the supplied root %s is not the repository top-level %s (parent capture or wrong tree)" % (root, toplevel),
                       top_level=toplevel)

    # 2. the pinned branch's ref, resolved fresh
    code, out = _call(run, ["rev-parse", "--verify", "--quiet", "--end-of-options", "refs/heads/" + branch + "^{commit}"])
    fresh = out.strip() if code == 0 else ""
    if code is None or code != 0 or not fresh:
        return _result(project, branch, None, MISSING,
                       "the pinned branch ref refs/heads/%s is missing" % branch, top_level=toplevel)

    return _result(project, branch, fresh, MATCH,
                   "the repository at %s holds the pinned base %s at %s" % (root, branch, fresh[:12]),
                   top_level=toplevel)


def is_unpinned(pin):
    """True only for a confirmed unpinned project: `None` or an explicitly empty record. Anything else is not a pin - a malformed
    record is `unavailable`, never unpinned."""
    return pin is None or pin == {}


__all__ = ["MATCH", "MISMATCH", "DETACHED", "MISSING", "STALE", "UNAVAILABLE", "UNPINNED",
           "REASONS", "probe", "gate_probe", "probe_runner", "is_unpinned"]
