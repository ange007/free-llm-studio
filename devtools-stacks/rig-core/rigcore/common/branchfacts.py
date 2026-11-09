"""`rigcore.common.branchfacts` - what a branch holds against its base, asked of git once per (base tip, branch tip) and kept.

Commits-ahead, commits-behind, "is the branch inside the base" and the per-file line counts are functions of two commit ids and nothing else,
so they are cached by those ids and never expire; a changed tip is a new key. The tips of a repository's branches are read together, one
`git for-each-ref` per repository per `TIPS_TTL`, instead of one `rev-parse` per branch. A caller asks `repo_branch_tips`/`tip_of` for the ids and `pair_facts`
for the facts; one process shares the answers between every reader (the panel's cards, the changed-files list).
"""
import subprocess
import threading
import time

TIPS_TTL = 10                    # seconds a repository's branch tips are trusted; a moved tip is seen within this
MAX_FACTS = 6000                 # pair answers kept; the oldest half goes when the table is full

_LOCK = threading.Lock()
_TIPS = {}                       # root -> (read at, {"refs/heads/x": sha})
_ROOT_LOCKS = {}                 # root -> Lock, so a burst of readers of one repository asks git once
_LOOSE = {}                      # (root, name) -> (read at, sha): a name that is not a local branch (a tag, a remote ref, a sha)
_FACTS = {}                      # (base sha, branch sha) -> {"ahead", "behind", "files"}
_PAIR_LOCKS = {}


def _branch_git(root, args, timeout=60):
    """`(exit code, stdout)` of `git -C root <args>`; `(None, "")` when git cannot be run."""
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root] + list(args), capture_output=True, text=True, timeout=timeout)
    except Exception:                                                  # noqa: BLE001 - an unreadable repository answers nothing
        return None, ""
    return done.returncode, done.stdout or ""


def repo_branch_tips(root, ttl=TIPS_TTL):
    """`{"refs/heads/<branch>": sha}` for every local branch of the repository at `root`; one git call per `ttl` however many ask."""
    with _LOCK:
        gate = _ROOT_LOCKS.setdefault(root, threading.Lock())
    with gate:
        with _LOCK:
            hit = _TIPS.get(root)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        code, out = _branch_git(root, ["for-each-ref", "--format=%(objectname) %(refname)", "refs/heads"])
        if code != 0:
            return hit[1] if hit else {}                               # keep the last good read rather than call every branch gone
        found = {}
        for line in out.splitlines():
            sha, _space, name = line.partition(" ")
            if sha and name:
                found[name.strip()] = sha
        with _LOCK:
            _TIPS[root] = (time.time(), found)
        return found


def tip_of(root, name, ttl=TIPS_TTL):
    """The commit id `name` (a local branch, else any ref or id git can name) points at, or ""."""
    name = str(name or "")
    if not name:
        return ""
    heads = repo_branch_tips(root, ttl)
    full = name if name.startswith("refs/heads/") else "refs/heads/" + name
    if full in heads:
        return heads[full]
    now = time.time()
    with _LOCK:
        hit = _LOOSE.get((root, name))
    if hit and now - hit[0] < ttl:
        return hit[1]
    code, out = _branch_git(root, ["rev-parse", "--verify", "--quiet", name + "^{commit}"])
    sha = out.strip() if code == 0 else ""
    with _LOCK:
        _LOOSE[(root, name)] = (now, sha)
    return sha


def pair_facts(root, base_sha, branch_sha):
    """`{"ahead", "behind", "files": [(added, removed, path, added as git printed it, removed as git printed it)]}` of `branch_sha` against `base_sha` (`base...branch`), or None when git cannot say.

    `ahead == 0` is also "the branch is contained in its base". The per-file counts are read only for a branch that is ahead: a contained one
    has an empty diff by definition. Cached by the two ids for good.
    """
    key = (base_sha, branch_sha)
    with _LOCK:
        hit = _FACTS.get(key)
        gate = _PAIR_LOCKS.setdefault(key, threading.Lock())
    if hit is not None:
        return hit
    with gate:
        with _LOCK:
            hit = _FACTS.get(key)
        if hit is not None:
            return hit
        code, out = _branch_git(root, ["rev-list", "--left-right", "--count", "%s...%s" % (base_sha, branch_sha)])
        counts = out.split()
        if code != 0 or len(counts) != 2 or not counts[0].isdigit() or not counts[1].isdigit():
            with _LOCK:
                _PAIR_LOCKS.pop(key, None)
            return None
        answer = {"behind": int(counts[0]), "ahead": int(counts[1]), "files": []}
        if answer["ahead"]:
            code, out = _branch_git(root, ["diff", "--numstat", "%s...%s" % (base_sha, branch_sha)])
            if code != 0:
                with _LOCK:
                    _PAIR_LOCKS.pop(key, None)
                return None
            for line in out.splitlines():
                parts = line.split(None, 2)
                if len(parts) == 3:
                    answer["files"].append((int(parts[0]) if parts[0].isdigit() else 0, int(parts[1]) if parts[1].isdigit() else 0, parts[2].strip(), parts[0], parts[1]))
        with _LOCK:
            if len(_FACTS) >= MAX_FACTS:
                for old in list(_FACTS)[:MAX_FACTS // 2]:
                    del _FACTS[old]
            _FACTS[key] = answer
            _PAIR_LOCKS.pop(key, None)
        return answer


def facts_of_branch(root, base, branch):
    """`(branch tip sha, base tip sha, pair facts)` for the names `branch` and `base`; the tip is "" when the branch does not exist, the facts None
    when there is no base or git cannot say."""
    tip = tip_of(root, branch)
    if not tip:
        return "", "", None
    base_tip = tip_of(root, base) if base else ""
    return tip, base_tip, (pair_facts(root, base_tip, tip) if base_tip else None)
