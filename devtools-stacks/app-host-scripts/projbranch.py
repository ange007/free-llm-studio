"""projbranch - the app host's read-only observer of the branch each registered project's tree has checked out
(design 2026-11-27, project base branch and sync health: the OBSERVED server checkout of the panel's sync page,
the `branch` member of the host's `status`).

The page's observation is never a guess - and a GET of the page is no probe. The panel's host `status` call
(behind GET /api/sync) therefore carries no per-project git at all: a bounded sampler (`rig-projects branchobs
tick`, rig-branchobs.timer, every five minutes) walks the registry's projects, verifies each checkout and keeps
its readings in the state folder (`branchobs.json`); the host's `status` (the door and the CLI alike) reads that
file only.

A VERIFIED EXACT CHECKOUT is the only reading the sampler records for a project: its path under the app
host's projects root stays under that root once every component is resolved (a symlinked component - this one
or an ancestor - that points outside is no project of this host), the directory is a real directory (not a
symlink) holding a `.git` of its own; the top level of its git is exactly that directory (a parent's git is no
capture of the project); its HEAD is attached to a named branch whose ref exists - a detached HEAD, an unborn
or a deleted ref is no observation; a sound linked worktree is one, a broken pointer is not. What the sampler
cannot verify stays ABSENT: nothing is guessed, and a reading is never carried with a fresh time (the cache
holds what THIS pass verified, at the time it verified it; the panel's own stale rule dates the rest). A
missing or broken state file is an empty mapping, not an error: the host's `status` stays ok.

A TYPED READING, when the copy holds a pin. The panel keeps the pinned base branches it has configured as a
member of the door (`base_pins`), and the door keeps that member with the rest of the panel's members
(`projectsource.COPY`): a versioned read-only copy, keyed by project identity, outside every sync root. When
the copy holds a usable record for a project (the store's exact shape: a non-empty branch this host's own rule
takes, an integer revision 1 or more), the sampler probes the verified checkout against it - the pinned
branch's ref resolved fresh, then the checkout's own HEAD commit - and keeps the reading typed, in the strict
probe's own words (`rigcore.common.basepin`): `missing` of a pinned ref that is absent (never read as a
mismatch), `mismatch` of a DIFFERENT named branch checked out in this exact repository, `stale` of a checkout
behind the pinned branch's tip, `match` at the tip. The row carries the reading's project of its own, the word,
the branch the checkout is on, the policy revision it was taken against, and the commits it resolved. Without a
usable record the row stays the legacy shape ({branch, at}): a fact the host verified, and no claim against a
policy the host does not hold. A missing, damaged or unusable copy is no projection: it is read as no pins at
all - never as an absent pin (the page's own store is the word for the policy, and this host claims nothing
about it), and a pin never captures a checkout the sampler could not verify.

Git runs with the host's DEFAULT TRUST and no override of it: each call is `git -C <that exact directory>`
with no safe.directory at all (not even the exact one) - a repository the runtime identity does not trust (a
dubious-ownership refusal) is absent until that identity is explicitly configured to trust it, and this
module never adds trust itself. Every GIT_* variable of this process is out of the call's environment (no
GIT_DIR, GIT_WORK_TREE or co. can redirect it), and only read-only plumbing is run - no fetch, no checkout,
no hook, no write. Bounded: ten seconds per call, a two-minute budget for the whole pass measured on the
monotonic clock (a wall-clock jump can neither shorten it nor freeze it), checked before every project, so a
pass overruns the bound by at most the in-flight project's calls - five at most (5 x GIT_TIMEOUT_S); a
registry too large for the budget observes its head in sorted order and leaves its tail absent each pass
(stable, and absent is the safe state - the panel says unavailable, never wrong). The registry's projects
only - no path the panel did not register is ever opened.

Standard library only. State through projlib, the registry through projectsource, the root through rigconf.
"""
import os
import re
import time

import projlib
import projectsource
import rigconf

STATE_NAME = "branchobs.json"                 # projlib.STATE/branchobs.json: {"at": the pass's time, "branch": {project: the reading}}
GIT_TIMEOUT_S = 10                            # one read-only git call of one project
PASS_BUDGET_S = 120                           # the whole pass: what is left unobserved stays absent until the next one
KEY = re.compile(r"^\.?[A-Za-z0-9_@][A-Za-z0-9._@-]*(/[A-Za-z0-9_@][A-Za-z0-9._@-]*)?$")   # rig-projects' NAME: a registry key this host will open
HEX = re.compile(r"^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})$")   # an exact object id (SHA-1 or SHA-256): the only `commit` the status relays


def git_prefix(tree):
    """The one shape every call of this module takes: git with the host's default trust, working from exactly
    that directory - no safe.directory override here (not even the exact one): a repo git does not trust is
    absent until the runtime identity is configured to trust it."""
    return ["git", "-C", tree]


def clean_env(base=None):
    """The sampler's environment for git: no GIT_* of this process (a GIT_DIR or GIT_WORK_TREE it did not choose
    is no observation), no terminal prompt."""
    env = {k: v for k, v in (base if base is not None else os.environ).items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _under(path, base):
    return path == base or path.startswith(base + os.sep)


def observe(tree, root, runner=projlib.run, env=None):
    """The branch of the VERIFIED EXACT CHECKOUT of `tree` under `root`, or None (a resolved path outside
    `root`, not a directory, a symlink, no git of its own, a top level elsewhere, a HEAD attached to no branch
    whose ref exists, a broken pointer, a repo git does not trust, a timeout). Read-only; never raises: an
    unreadable tree is absent, not an error."""
    env = clean_env(env)
    if not _under(os.path.realpath(tree), os.path.realpath(root)):
        return None                           # a symlinked component (this one or an ancestor) leaves the root: no project of this host
    if not os.path.isdir(tree) or os.path.islink(tree):
        return None
    git_dir = os.path.join(tree, ".git")
    if not ((os.path.isdir(git_dir) or os.path.isfile(git_dir)) and not os.path.islink(git_dir)):
        return None                           # no git of its own: a parent's git is no observation of this project
    rc, out, _err = runner(git_prefix(tree) + ["rev-parse", "--show-toplevel"], timeout=GIT_TIMEOUT_S, env=env)
    if rc != 0 or out.strip() != tree:
        return None                           # the top level is not exactly this directory: no parent capture, no tree elsewhere
    rc, out, _err = runner(git_prefix(tree) + ["symbolic-ref", "--quiet", "--short", "HEAD"], timeout=GIT_TIMEOUT_S, env=env)
    if rc != 0:
        return None                           # detached (or no HEAD at all): no branch is claimed
    branch = out.strip()
    if not branch or not projectsource.branch_ok(branch):
        return None                           # a name this host will not put on a ref
    rc, _out, _err = runner(git_prefix(tree) + ["rev-parse", "--verify", "-q", "--end-of-options", "refs/heads/" + branch],
                           timeout=GIT_TIMEOUT_S, env=env)
    return branch if rc == 0 else None        # the ref must exist: an unborn or a deleted branch is no checkout


def probe(tree, root, pin, runner=projlib.run, env=None):
    """The typed reading of the VERIFIED EXACT CHECKOUT of `tree` against `pin` (the copy's record, {"branch",
    "revision"}), or None (a tree `observe` cannot verify: a pin never captures what is not verified). Two
    read-only resolutions over the verified checkout - the pinned branch's ref, then the checkout's own HEAD
    commit - and the strict probe's own word for the result (the half of `rigcore.common.basepin`'s ladder a
    verified named-branch checkout can reach): `missing` when the pinned ref is absent (never read as a
    mismatch), `mismatch` when a DIFFERENT named branch is checked out in this exact repository, `stale` when
    the checkout sits behind the pinned branch's tip, `match` at the tip. What the reading names: the word, the
    branch the checkout is on, and the commits it resolved - the policy revision stays the caller's: the
    reading is what the pass saw, against the record it was handed."""
    env = clean_env(env)
    branch = observe(tree, root, runner=runner, env=env)
    if branch is None:
        return None
    pinned = str(pin.get("branch") or "")
    rc, out, _err = runner(git_prefix(tree) + ["rev-parse", "--verify", "-q", "--end-of-options", "refs/heads/" + pinned + "^{commit}"],
                           timeout=GIT_TIMEOUT_S, env=env)
    tip = out.strip() if rc == 0 else ""
    rc, out, _err = runner(git_prefix(tree) + ["rev-parse", "--verify", "-q", "--end-of-options", "HEAD^{commit}"],
                           timeout=GIT_TIMEOUT_S, env=env)
    head_commit = out.strip() if rc == 0 else ""
    # the strict probe's own ladder, in the strict probe's own order (basepin: the pinned ref, then the checkout's
    # position, then its name - a missing ref or a HEAD with no commit is `missing`, never a mismatch):
    if not tip:
        reason = "missing"                    # the pinned branch's ref is absent: the probe's own word, never a mismatch
    elif not head_commit:
        reason = "missing"                    # a HEAD with no commit: no reading of the checkout's position
    elif branch != pinned:
        reason = "mismatch"                   # a different named branch, checked out in this exact repository
    elif head_commit != tip:
        reason = "stale"                      # behind the pinned branch's tip: a stale checkout, not a disagreement
    else:
        reason = "match"
    out = {"reason": reason, "head_branch": branch}
    if head_commit:
        out["head_commit"] = head_commit
    if tip:
        out["commit"] = tip
    return out


def _key_ok(key):
    """A registry key this host will open: the shape rig-projects gives the door, and nothing that leaves the root."""
    return isinstance(key, str) and bool(KEY.match(key)) and ".." not in key.split("/")


def _pins_of_copy():
    """The pinned base branches this pass probes against: the panel's `base_pins` member of the copy the door
    keeps (`projectsource.COPY`), as the store holds it - a record usable only in the store's exact shape: a
    non-empty branch this host's own rule takes, an integer revision 1 or more. A missing, damaged or unusable
    copy holds no pins at all: it is read as no projection, never as an absent pin - the page's own store is
    the word for the policy, and a project the copy does not name is observed without one, as the legacy
    reading (a fact, and no claim)."""
    held = projlib.read_json(projectsource.COPY)
    pins = held.get("base_pins")
    if not isinstance(pins, dict):
        return {}
    out = {}
    for key, record in pins.items():
        if not isinstance(record, dict) or set(record) != {"branch", "revision"}:
            continue
        name, revision = record.get("branch"), record.get("revision")
        if (not isinstance(name, str) or not name or not projectsource.branch_ok(name)
                or isinstance(revision, bool) or not isinstance(revision, int) or revision < 1):
            continue
        out[str(key)] = {"branch": name, "revision": revision}
    return out


def tick(runner=projlib.run, now=None, reg=None, clock=None, wall=None):
    """One bounded pass of the sampler (rig-branchobs.timer): the registry's projects, one read-only
    observation each, and the readings of THIS pass written whole - a project this pass did not verify is
    absent, a reading is never carried on with a fresh time. A project the copy's `base_pins` names with a
    usable record is read typed against it (`probe`: the strict probe's word for the verified checkout, the
    reading's project of its own, and the policy revision it was taken against); every other project is read
    legacy ({branch, at}). The budget runs on `clock` (monotonic by default), checked before every project, so
    the pass overruns PASS_BUDGET_S by at most the in-flight project's calls; `at` is wall time (`wall`). An
    injected `reg` is used as given - an empty one is an empty pass, never a reason to reload the live
    registry. [line] for the unit's journal."""
    clock = clock or time.monotonic
    wall = wall or time.time
    started = clock() if now is None else now
    root = rigconf.app_host_projects_root()
    projects = ((reg if reg is not None else projectsource.registry()).get("projects") or {})
    env = clean_env()
    pins = _pins_of_copy()
    branch, lines = {}, []
    for key in sorted(projects):
        if not _key_ok(key):
            lines.append("skip   %s - not a name this host opens" % key)
            continue
        tree = os.path.normpath(os.path.join(root, key))
        if os.path.relpath(tree, root).startswith(".."):
            lines.append("skip   %s - not under the projects root" % key)
            continue
        if clock() - started >= PASS_BUDGET_S:
            lines.append("skip   %s - the pass budget is spent: absent until the next pass" % key)
            continue
        pin = pins.get(key)
        if pin is None:
            found = observe(tree, root, runner=runner, env=env)
            if found is None:
                lines.append("absent %s - no verified checkout" % key)
                continue
            branch[key] = {"branch": found, "at": int(wall())}
            lines.append("ok     %s is on %s" % (key, found))
        else:
            facts = probe(tree, root, pin, runner=runner, env=env)
            if facts is None:
                lines.append("absent %s - no verified checkout" % key)
                continue
            row = {"branch": facts["head_branch"], "at": int(wall()), "project": key, "reason": facts["reason"],
                   "head_branch": facts["head_branch"], "revision": pin["revision"]}
            for extra in ("head_commit", "commit"):
                if extra in facts:
                    row[extra] = facts[extra]
            branch[key] = row
            lines.append("ok     %s is on %s (%s against %s, revision %d)"
                         % (key, facts["head_branch"], facts["reason"], pin["branch"], pin["revision"]))
    projlib.write_state(STATE_NAME, {"at": int(wall()), "branch": branch})
    return lines


def status():
    """The host's `status` member (`branch`: {project: the reading}): what the sampler's last pass verified,
    a pure read of its state - the door runs no git for it. A row the sampler typed against a pin carries its
    typed fields through only while the whole row keeps its types (a project, a reason or a head branch that
    is not a non-empty string, a revision that is not an integer, a commit that is not an exact object id: the
    typed fields drop together, and the row stands legacy) - the panel's decision is the one that refuses what
    cannot be typed, and a half-typed row is no row. A missing or broken state is {} - what was never observed
    stays absent, and the host's `status` says ok."""
    held = projlib.read_state(STATE_NAME)
    branch = held.get("branch")
    if not isinstance(branch, dict):
        return {}
    out = {}
    for key, row in branch.items():
        if not isinstance(row, dict):
            continue
        name, at = row.get("branch"), row.get("at")
        if not isinstance(name, str) or not name or not isinstance(at, (int, float)) or isinstance(at, bool):
            continue
        line = {"branch": name, "at": at}
        project, reason, head, revision = row.get("project"), row.get("reason"), row.get("head_branch"), row.get("revision")
        if (isinstance(project, str) and project and isinstance(reason, str) and reason
                and isinstance(head, str) and head and isinstance(revision, int) and not isinstance(revision, bool)):
            line.update(project=project, reason=reason, head_branch=head, revision=revision)
            for extra in ("head_commit", "commit"):
                value = row.get(extra)
                if isinstance(value, str) and HEX.match(value):
                    line[extra] = value
        out[str(key)] = line
    return out
