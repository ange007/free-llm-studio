"""`rigcore.common.basepinstore` - the one owner of a project's pinned base branch: read it, set it, lift it.

A *pin* is a branch name plus a per-project revision - how many times the policy has changed for that project.
It is never a commit: the branch's tip is resolved fresh by the reader (`rigcore.common.basepin.probe`) on every
call, and the revision only moves when a pin lands, so a compare-and-set against a revision the store no longer
holds refuses instead of overwriting a change it did not see.

The revision is MONOTONIC per project: 0 only while the project has never had policy, and from the first pin on
it only grows - a pin and an unpin each bump it by one. An unpin does not delete the record: it writes the
unpinned tombstone (branch ""), so a stale preview or guard that saw the pin at revision 1 can never ride an
unpin and a re-pin back onto a record at revision 1 again (the ABA) - the tombstone already holds revision 2.

The record lives in the one settings store (`rigcore.common.settings`, reserved member `BASE_PINS`:
`{project: {"branch": name or "", "revision": n}}`), which no sync unit carries - server-owned. Every write here
is the store's own narrow compare-and-set (`settings.base_pin_cas`), a whole-store read-modify-write under the
store's writer lock, so a concurrent write of any other setting survives it. A project's name may key a record
only by the store's own rule (`settings.valid_project_key`): writer and reader apply the one rule, so a name the
store cannot hold cannot be written and cannot be misread as an unpinned project either.

The CAS also runs under the project's base pin POLICY lock (`rigcore.common.policylock`): the same per-project
lock the merge's advance of a base holds around its own re-read of the store and the ref it writes, so a policy
move and a base advance cannot slip between each other's read and its write. A lock not free within its wait is
a refusal, nothing written - the caller may try again (the one live caller today is a person; no route writes a
pin by itself).

Three states, fail-closed. The reader asks a FRESH read of the store (the settings last-good cache is not asked:
it serves the previous good file over a damaged one, and a damaged store must not read as unpinned):

    PINNED     - the store reads clean and the project holds a branch: ("pinned", {"project", "branch", "revision"})
    UNPINNED   - the store reads clean and the project holds no branch - no record at all, or the unpinned
                 tombstone: ("unpinned", {"project", "revision"}) - the receipt carries the project's current
                 revision, 0 while it has never had policy, 1 or more after an unpin; the receipt is NOT a pin
    UNREADABLE - the store is missing, corrupt or unreadable, or its pin member or the record is malformed:
                 ("unreadable", None) - no state is claimed; the caller fails closed, never guesses a base

The `pin` dict of `PINNED` is what `basepin.probe(root, pin)` takes; for an `UNPINNED` project the probe takes
None (its own test for a confirmed unpinned project), so the two are a drop-in pair. The receipt of `UNPINNED`
is for the caller: a preview or a guard compares its remembered revision against it and knows it is stale the
moment the store moves - pinned or unpinned.

    state, value = read_pin(project)         # (PINNED, dict) | (UNPINNED, {"project", "revision"}) | (UNREADABLE, None)
    why, revision = pin(project, branch, expected_revision)    # ("", new revision) or (why, None)
    why, revision = unpin(project, expected_revision)          # ("", new revision) or (why, None); writes the tombstone
"""
import re

import rigcore.common.filestore as _filestore
import rigcore.common.policylock as _policylock
import rigcore.common.settings as _settings

PINNED = "pinned"
UNPINNED = "unpinned"
UNREADABLE = "unreadable"
STATES = (PINNED, UNPINNED, UNREADABLE)

# The branch-name rule this owner applies, self-contained (the probe of `rigcore.common.basepin` applies the same
# rule to what it is handed): one word starting with a letter or a digit; no leading `-`, no `..`, no whitespace,
# no trailing `/` or `.lock`, no `//`. An exact hex object id (SHA-1 or SHA-256) is a commit - never a branch -
# and is refused here, so a commit can never be frozen into the policy under the name of a branch.
_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/\-]*$")
_HEX_RE = re.compile(r"^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})$")


def valid_branch(name):
    """True when `name` may be stored as a pinned base branch (see the rule above)."""
    name = str(name or "")
    if not name or name.startswith("-") or ".." in name:
        return False
    if any(char in name for char in " \t\n\r"):
        return False
    if not _BRANCH_RE.match(name):
        return False
    if name.endswith(".lock") or name.endswith("/") or "//" in name:
        return False
    return not _HEX_RE.match(name)


def _malformed_record(record):
    """True when a stored record is not exactly this owner's shape: {"branch": str ("" is the unpinned
    tombstone), "revision": int >= 1} - a revision of 0 is the no-record state and is never stored."""
    return (not isinstance(record, dict) or set(record) != {"branch", "revision"}
            or not isinstance(record.get("branch"), str)
            or isinstance(record.get("revision"), bool) or not isinstance(record.get("revision"), int)
            or record["revision"] < 1)


def _fresh_store():
    """(store, status) from a FRESH read of the settings store - never the last-good cache, which serves the
    previous good file over a damaged one."""
    return _filestore.read_status(_settings._path(), {}, dict)


def read_pin(project):
    """`(state, value)` for one project, from a FRESH read:

    PINNED     - (PINNED, {"project", "branch", "revision"}), the dict the strict probe of
                 `rigcore.common.basepin` takes;
    UNPINNED   - (UNPINNED, {"project", "revision"}), the receipt: revision 0 while the project has never
                 had policy, the tombstone's revision after an unpin. The receipt is NOT a pin - the probe
                 takes None for the project - it is what a preview or a guard compares its remembered
                 revision against, so a store that moved reads as moved even while unpinned;
    UNREADABLE - (UNREADABLE, None): the store or the record cannot be trusted, the caller fails closed.

    A project that cannot key a record (the store's own `settings.valid_project_key` rule, the one its writer
    applies too) raises ValueError."""
    if not _settings.valid_project_key(project):
        raise ValueError("no such project: %r" % (project,))
    store, status = _fresh_store()
    if status != "ok":
        return UNREADABLE, None
    held = store.get(_settings.BASE_PINS)
    if held is not None and not isinstance(held, dict):
        return UNREADABLE, None
    record = held.get(project) if held else None
    if record is None:
        return UNPINNED, {"project": project, "revision": 0}
    if _malformed_record(record):
        return UNREADABLE, None
    if not record["branch"]:
        return UNPINNED, {"project": project, "revision": record["revision"]}
    return PINNED, {"project": project, "branch": record["branch"], "revision": record["revision"]}


def pin(project, branch, expected_revision, who="basepinstore"):
    """Set `project`'s pin to `branch` against the `expected_revision` the caller last read:
    ("", the new revision) when it lands - the same branch at the same revision is a no-op at that revision,
    nothing written - else (why, None): the branch rule's refusal for a name it does not take, "stale" for a
    revision the store no longer holds, the store's own refusals when it cannot be read or is malformed, and a
    policy-lock refusal when the project's policy lock (the base advance's, `rigcore.common.policylock`) is not
    free within its wait. A refusal writes nothing. A project that cannot key a record (the store's own
    `settings.valid_project_key` rule) raises ValueError."""
    if not _settings.valid_project_key(project):
        raise ValueError("no such project: %r" % (project,))
    if not valid_branch(branch):
        return "not a branch name: %s" % str(branch)[:60], None
    # Under the project's policy lock (design 2026-11-27): a base advance that is mid-flight holds the same
    # lock around its re-read and its ref write, so it cannot land between this read-modify-write's steps,
    # and this write cannot land between its recheck and its ref write. A lock not free in the wait is a
    # refusal - nothing written, the caller may try again.
    try:
        with _policylock.policy_held(project):
            return _settings.base_pin_cas(project, branch, expected_revision, who)
    except _policylock.PolicyBusy as error:
        return "the base pin policy of %s is locked (%s), try again" % (project, error.holder[:40]), None


def unpin(project, expected_revision, who="basepinstore"):
    """Lift `project`'s pin - the record becomes the unpinned tombstone (branch "") and the revision bumps by
    one, never resets, so a stale caller can never ride the lift and a re-pin back onto the revision it saw:
    ("", the new revision) when it lands (already unpinned - no record, or the tombstone - is a no-op at the
    current revision, nothing written), else (why, None) as in `pin` (including its policy-lock refusal). A
    refusal writes nothing. A project that cannot key a record raises ValueError."""
    if not _settings.valid_project_key(project):
        raise ValueError("no such project: %r" % (project,))
    # The project's policy lock, as in `pin` (its docstring says why): the same advance cannot land between
    # this lift's read-modify-write steps.
    try:
        with _policylock.policy_held(project):
            return _settings.base_pin_cas(project, None, expected_revision, who)
    except _policylock.PolicyBusy as error:
        return "the base pin policy of %s is locked (%s), try again" % (project, error.holder[:40]), None


__all__ = ["PINNED", "UNPINNED", "UNREADABLE", "STATES", "valid_branch", "read_pin", "pin", "unpin"]
