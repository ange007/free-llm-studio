"""`rigcore.common.policylock` - the ONE lock of a project's base pin POLICY (design 2026-11-27, project base
branch and sync health): the lock that a move of the policy and the base advance of a merge both hold, so that
one cannot slip between the other's read and its write.

What it serializes. The policy CAS (`rigcore.common.basepinstore.pin`/`unpin` - a read-modify-write of the
settings store under its own writer lock) is one side; the advance of a base (`rigcore.merge.finish.advance_base`
for a RECEIPT - the confirmed pin's facts, or the confirmed UNPINNED receipt the gate carries with enforcement
on: the `basepingate.recheck` read fresh, then the ref it writes) is the other. Without a shared
lock a re-pin can land BETWEEN the advance's recheck and its ref write: the merge would then move the base under
a policy it no longer confirmed. The recheck REFUSES the case that ran before the write; this lock closes the case
that lands in between. Both sides take it:

    with policy_held(project):
        ... the policy's CAS, or the recheck and the ref write ...

One lease file per PROJECT, `<projects root>/.rig-leases/policy-<name>.json` (a `/` in the name is written `__`,
the unit leases' own spelling), made with the same O_EXCL link as the unit leases (`projectsource.lease_take`):
no second mechanism to trust, and a holder whose process died is waited for only until its lease is seen
expired, then broken once. It sits in the unit leases' own directory - not a fresh one - on purpose: that
directory is the ONE place shared between the two projects roots that coexist on a host (the review server's
and the bridge container's, bind-mounted together, as the unit leases' design says), and the two sides of this
lock live in different roots - the pin's CAS in the review server's (a person's write today; a route that
writes a pin, when it comes, lands there, not in the bridge) and the merge's advance in the bridge. A policy
lock in a container-private directory would be two locks, and the guarantee would be silently half. The `policy-` key prefix keeps the file apart from the unit leases'
own keys (a sync unit named exactly `policy-<project>` would be a visible false-busy for its lease duration at
most, the holder string says who holds what); nothing in the rig lists the directory, it only asks for its own
key.

It is deliberately NOT the tree lease (`rigcore.common.treelease`): the policy CAS is a settings write, not a
tree write, and takes no tree lease (a
sync's lease would refuse a pin change for want of a tree the policy does not touch), and the tree lease is keyed
by the sync UNIT, coarser than the project. The merge's advance DOES hold the tree lease - the merge takes it for
its whole run - and takes this lock INSIDE it, so every path takes the locks in one order: the tree lease first,
this one second, the settings store's writer lock last (the CAS takes it inside this one, and nothing inside the
store lock asks for this one) - no cycle to deadlock on. The conflict-patch door's advance takes no tree lease at
all (its pre-existing way) and so is serialized against the merge's advance by THIS lock.

The lease lives `HOLD_FOR` minutes if its holder's process dies (the CAS's work is seconds); the advance, whose
critical section runs through the ff-only merge and its overlap dance (canvas calls of up to 180 s each, ~16 min
in the absolute every-call-times-out case), holds it for `ADVANCE_HOLD_FOR` minutes instead - passed by its own
caller, not defaulted here. The wait is `WAIT` seconds, shorter than either lease, so a waiter gives up (and the
caller refuses) before a LIVE holder's lease could ever be seen expired: a live holder's lease is never broken
out from under it. A refusal is a `PolicyBusy` - never a guess: the CAS writes nothing, the advance writes no ref.

    with policy_held(project):         # hold the project's policy lock (WAIT seconds for another holder)
        ...
    PolicyBusy                         raised when it is not free within the wait

Re-entrant in a thread (a nested ask from the same thread takes nothing, as the tree lease is; the re-entrancy
key is the lease file's name, so the two spellings of one name - `a/b` and `a__b` - read as one lock); another
thread of the same process is another writer and waits. A name the settings store cannot key as a project
(`settings.valid_project_key`, the one rule its reader and writer apply) raises ValueError before one file is
made: no pin can exist for it, so its policy has no lock either.
"""
import contextlib
import os
import threading
import time
import uuid

import rigcore.common.config as _config
import rigcore.common.projectsource as _source
import rigcore.common.settings as _settings

HOLDER = "rig-policy"
HOLD_FOR = 5           # minutes a holder's lease lives if its process dies (the CAS's work is seconds)
ADVANCE_HOLD_FOR = 30  # minutes the ADVANCE's lease lives: its critical section is the ff-only merge and its
                       # overlap dance, canvas calls of up to 180 s each (~16 min if every one times out)
WAIT = 120             # seconds a waiter waits for another policy holder; shorter than either lease, so a live
                       # holder's lease is never broken out from under it
POLL = 1.0
_KEY_PREFIX = "policy-"   # the key's own spelling inside the unit leases' directory (the module's docstring says why)

_LOCAL = threading.local()


class PolicyBusy(Exception):
    """The project's base pin policy lock was not free within the wait. Callers fail closed: a CAS is refused
    (nothing written), a base advance is refused (no ref written, no room lost)."""

    def __init__(self, project, holder):
        self.project, self.holder = str(project), str(holder)
        super().__init__("the base pin policy of %s is locked by %s" % (self.project[:120], self.holder[:120]))


def _lease_key(project):
    """The lease key for `project`: the `policy-` prefix plus the unit leases' own spelling of the name, so the
    re-entrancy below asks about the FILE (two spellings of one name are one file), and the file sits apart from
    the unit leases' own keys."""
    return _KEY_PREFIX + str(project).replace("/", "__")


def _check_autopause_fence(base, project):
    # Acquiring the policy lease orders this read with issuance. SSH disconnects and lease expiry
    # cannot clear the separate authorization; all managed pin and base writes honor it.
    try:
        pending = _source.autopause_fence(base, project)
    except (OSError, ValueError) as error:
        raise PolicyBusy(project, "the autopause fence could not be verified") from error
    if pending is not None:
        raise PolicyBusy(project, "pending autopause authorization")


@contextlib.contextmanager
def policy_held(project, wait=None, minutes=None):
    """Hold `project`'s base pin policy lock (the module's docstring says what it serializes and the order it
    keeps with the tree lease). `wait` seconds to wait for another holder (the module WAIT when omitted),
    `minutes` the lease lives if this process dies (HOLD_FOR when omitted; the advance passes
    ADVANCE_HOLD_FOR) - both read at call time, so a test turns them down. Re-entrant in a thread; PolicyBusy
    when not free in the wait; ValueError for a name the store cannot key."""
    if not _settings.valid_project_key(project):
        raise ValueError("no such project: %r" % (project,))
    wait = WAIT if wait is None else wait
    minutes = HOLD_FOR if minutes is None else minutes
    base = _config.projects_root()
    key = _lease_key(project)
    mine = getattr(_LOCAL, "held", None)
    if mine is None:
        mine = _LOCAL.held = {}
    if mine.get(key):
        _check_autopause_fence(base, project)
        mine[key] += 1
        try:
            yield
        finally:
            mine[key] -= 1
        return
    run = "%d-%s" % (os.getpid(), uuid.uuid4().hex[:10])
    deadline = time.time() + wait
    while True:
        try:
            other = _source.lease_take(base, key, HOLDER, run, minutes)
        except OSError as error:
            # A lock that cannot be made is a lock that cannot be shown free: fail closed (the caller refuses
            # nothing it would have written).
            raise PolicyBusy(project, "the policy lock could not be made (%s)" % str(error)[:80]) from error
        if not other:
            break
        if "until" not in other:
            # lease_take gave up making the file (an expired lease it could not remove): fail closed, no waiting
            raise PolicyBusy(project, other[:120])
        if time.time() > deadline:
            raise PolicyBusy(project, other.split(" ", 1)[0])
        time.sleep(POLL)
    mine[key] = 1
    try:
        _check_autopause_fence(base, project)
        yield
    finally:
        mine.pop(key, None)
        _source.lease_drop(base, key, run)


__all__ = ["HOLDER", "HOLD_FOR", "ADVANCE_HOLD_FOR", "WAIT", "POLL", "PolicyBusy", "policy_held"]
