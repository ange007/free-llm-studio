"""The frozen pair of the s4 gate, resolved strictly - one implementation for both release-only suites.

`rig/releasecut.py` runs `tests/two-version` (the writer -> reader proof) and `tests/mutation` (what the
other version's reader says when a producer stops doing its job) in the cut's own slot, handing both the
same two IMMUTABLE commit SHAs. A pair rule that lived twice would let one suite test a pair the other
would refuse, so both suites resolve it here, and both fail (never skip) when it cannot be resolved.

A ref that can move is not something the other side of the pair can re-read: the reader must load the bytes
that actually shipped, so the pair is two 40-hex commit SHAs, and a first tag - no previous tag - is a
one-version bootstrap and is labelled as one everywhere it is reported.
"""
import os
import re
import subprocess

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ACTOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "s4_actor.py")
_SHA = re.compile(r"^[0-9a-f]{40}$")


def _commit(repo, rev):
    out = subprocess.run(["git", "rev-parse", "--verify", "%s^{commit}" % rev], cwd=repo,
                         capture_output=True, text=True, timeout=60)
    return out.stdout.strip() if out.returncode == 0 else ""


def _has_code(repo, sha, tree=("devtools-stacks/rig-core", "core")):
    present = subprocess.run(["git", "cat-file", "-e", "%s^{commit}" % sha], cwd=repo,
                             capture_output=True, timeout=60)
    if present.returncode != 0:
        return False
    return all(subprocess.run(["git", "cat-file", "-e", "%s:%s" % (sha, t)], cwd=repo,
                              capture_output=True).returncode == 0 for t in tree)


def resolve_pair(prev, cand, bootstrap, repo=REPO_ROOT):
    """(prev_sha, cand_sha, mode) or a raised error a caller must treat as a refusal. `mode` is
    "two-version" or "bootstrap" (prev is `installed`'s SHA and there was no previous tag). Every
    failure path raises so the gate FAILS rather than skips."""
    cand = (cand or "").strip()
    prev = (prev or "").strip()
    if not cand:
        raise ValueError("no candidate commit SHA was passed (--two-version-cand, or --mutation-cand in the "
                         "mutation slot): a gate needs the exact commit, not a ref that can move")
    if not _SHA.match(cand):
        raise ValueError("candidate %r is not an immutable 40-hex commit SHA" % cand)
    cand_sha = _commit(repo, cand)
    if not cand_sha:
        raise ValueError("candidate %s is not a commit in this repository" % cand)
    if not prev:
        if not bootstrap:
            raise ValueError("no previous commit SHA was passed (--two-version-prev, or --mutation-prev in the "
                             "mutation slot) and --two-version-bootstrap is unset: name the pair or declare the first tag")
        prev_sha = _commit(repo, "installed")
        if not prev_sha:
            raise ValueError("bootstrap fallback: `installed` does not resolve in this repository")
        return prev_sha, cand_sha, "bootstrap"
    if not _SHA.match(prev):
        raise ValueError("previous %r is not an immutable 40-hex commit SHA" % prev)
    prev_sha = _commit(repo, prev)
    if not prev_sha:
        raise ValueError("previous %s is not a commit in this repository" % prev)
    for label, sha in (("candidate", cand_sha), ("previous", prev_sha)):
        if not _has_code(repo, sha):
            raise ValueError("the %s commit %s carries no rigcore/core code: the gate cannot load a reader at it" % (label, sha))
    mode = "bootstrap" if (bootstrap or prev_sha == cand_sha) else "two-version"
    return prev_sha, cand_sha, mode


def verify_pair(prev_sha, cand_sha, mode, repo=REPO_ROOT):
    """The frozen pair the release run actually uses, checked against the repository it names: the
    candidate IS this repository's HEAD (the run's candidate, not a ref that has moved on), and the
    previous release is an ancestor of it (a release is a step forward, so a pair that is not one compares
    two versions that never ran in that order). A same-SHA pair is a bootstrap and is labelled as one.
    Every failure raises, so the gate FAILS rather than skips."""
    head = _commit(repo, "HEAD")
    if not head:
        raise ValueError("HEAD does not resolve in this repository: the gate cannot tell which commit it is cutting")
    if cand_sha != head:
        raise ValueError("candidate %s is not this repository's HEAD (%s): the cut tests the commit it is "
                         "cutting, not a ref that has moved on" % (cand_sha, head))
    if not _is_ancestor(repo, prev_sha, cand_sha):
        raise ValueError("previous %s is not an ancestor of candidate %s: a two-version pair compares a "
                         "release against the one before it, and these two never ran in that order"
                         % (prev_sha, cand_sha))
    if prev_sha == cand_sha and mode != "bootstrap":
        raise ValueError("previous and candidate are the same commit %s and --two-version-bootstrap is unset: "
                         "a one-version run is a bootstrap, and it is declared as one" % prev_sha)
    return prev_sha, cand_sha, mode


def _is_ancestor(repo, maybe_ancestor, descendant):
    out = subprocess.run(["git", "merge-base", "--is-ancestor", maybe_ancestor, descendant],
                         cwd=repo, capture_output=True, timeout=60)
    return out.returncode == 0