"""The unit's lock on its contracts that a router through the library almost lost (2026-11-30, after the review of
`task/studio-release-guards-20261130`): a failure that is not a lock is this function's failure, with its own error,
immediately - at the open (the file that cannot be opened) or at the flock (the lock the kernel refuses) - while the
lock FILE stays 0644 & umask and the lock itself (the kernel flock on `jobs/<slug>.lock`) stays through filestore's
`try_lock`, the one door. Measured failure: when the creation moved inside
`try_lock`, its `open(path, "a")` created the file 0666 & umask and answered None for ANY OSError, so an EACCES or an
ENOSPC at the open became a LOCK_WAIT wait and then a UnitLockBusy - the caller recorded "idle" and exited clean where
the original code failed at once with its own error. The kernel refusing the lock it was asked for (ENOLCK and any other
flock error that is not contention) answered the same silent None: a fourth proof of the same contract.

The two proofs that must never regress while those are repaired are the lock file's mode and the exclusion itself: the
exclusion is the real kernel flock, across two threads of one process, bounded, and released. Nothing touches a host:
the scratch app host is the pause test's fixture, shared with it on purpose (the same lock, seen from the pause side and
from the seam).
"""
import errno
import fcntl
import itertools
import os
import stat
import threading

import pytest

from test_project_sync_v1_2026_10_25 import hostlib                   # noqa: F401 - the fixture is shared with v1, through the pause test's `pjobs`
from test_rclone_unit_pause_2026_11_27 import UnitSystem, pjobs       # noqa: F401 - the fixture and the fake runner are shared


def _lock_path(mod, key, suffix=".lock"):
    return mod.projlib.state_path(os.path.join("jobs", mod.slug(key) + suffix))


def test_an_error_opening_the_lock_file_is_the_original_error_not_a_wait(pjobs, monkeypatch):
    """A full disk (ENOSPC) or an unopenable lock file (EACCES) at the open fails here and now: the original OSError, no poll,
    no sleep - and nothing the lock guards is touched (no job state written, no runner called)."""
    mod, _root = pjobs
    boom = OSError(errno.ENOSPC, "No space left on device")
    name = mod.slug("shop") + ".lock"
    real_os_open, real_open = os.open, open                        # the door's two shapes, so the proof holds either way

    def no_space(path, flags, mode=0o777, **kw):
        if str(path).endswith(name):                                 # the lock file, whichever door opens it
            raise boom
        return real_os_open(path, flags, mode, **kw)

    def fs_no_space(path, *a, **kw):
        if str(path).endswith(name):
            raise boom
        return real_open(path, *a, **kw)

    monkeypatch.setattr(os, "open", no_space)
    monkeypatch.setattr(mod.fs, "open", fs_no_space, raising=False)   # the door's own open, inside try_lock
    ticks = itertools.count(0, 1)                                     # a clock that moves: the wait is bounded even here
    sleeps, entered = [], []
    with pytest.raises(OSError) as raised:                            # not a UnitLockBusy: a refused operation is not a busy one
        with mod.unit_lock("shop", wait=5, sleep=sleeps.append, clock=lambda: float(next(ticks))):
            entered.append(True)                                      # the caller's commit never runs
    assert raised.value is boom and raised.value.errno == errno.ENOSPC
    assert entered == [] and sleeps == []                             # no wait at all: no poll, no sleep
    system = UnitSystem(mod.unit_name("shop"), "inactive")            # and the caller level: a start commits nothing
    with pytest.raises(OSError):
        mod.start("shop", "run", runner=system)
    assert not [a for a in system.ran if a[0] in ("systemd-run", "systemctl")]
    assert not os.path.exists(os.path.join(mod.projlib.STATE, "jobs", mod.slug("shop") + ".json"))


def test_the_lock_file_is_created_owner_only_writable_under_the_umask(pjobs):
    """0644 & umask, the same shape the module always made: under a umask that spares the group's write bit the lock file is
    still not group-writable, and under a restrictive one the umask still bites (it is never chmod'ed to a fixed mode)."""
    mod, _root = pjobs
    for key, umask, want in (("shop", 0o002, 0o644), ("pulled", 0o077, 0o600)):
        before = os.umask(umask)
        try:
            with mod.unit_lock(key, wait=0):
                assert stat.S_IMODE(os.stat(_lock_path(mod, key)).st_mode) == want, key
        finally:
            os.umask(before)


def test_a_flock_the_kernel_cannot_grant_is_its_own_error_not_a_wait(pjobs, monkeypatch):
    """ENOLCK at the flock - the kernel refusing to grant any lock at all - is this function's failure, with its own
    errno: not a wait, not a UnitLockBusy, nothing the lock guards touched. It was the residual the first fix left: the
    door answered None for every flock error alike, so only the open's errors travelled to the caller."""
    mod, _root = pjobs
    boom = OSError(errno.ENOLCK, "No locks available")

    def no_locks(fd, operation, *a, **kw):
        raise boom

    monkeypatch.setattr(fcntl, "flock", no_locks)
    ticks = itertools.count(0, 1)
    sleeps, entered = [], []
    with pytest.raises(OSError) as raised:
        with mod.unit_lock("shop", wait=5, sleep=sleeps.append, clock=lambda: float(next(ticks))):
            entered.append(True)
    assert raised.value is boom and raised.value.errno == errno.ENOLCK
    assert entered == [] and sleeps == []
    system = UnitSystem(mod.unit_name("shop"), "inactive")
    with pytest.raises(OSError):
        mod.start("shop", "run", runner=system)
    assert not [a for a in system.ran if a[0] in ("systemd-run", "systemctl")]
    assert not os.path.exists(os.path.join(mod.projlib.STATE, "jobs", mod.slug("shop") + ".json"))


def test_the_lock_is_the_real_kernel_flock_across_threads_and_the_release_frees_it(pjobs):
    """The lock the start's commit and the pause's hold serialize on is the kernel flock on `jobs/<slug>.lock`: another
    thread of this process waits it out and is refused at its bound, the holder's release frees the same file for the next
    caller, and the lock file is where the module always put it. (The pause test proves the same lock end to end; this is
    the seam alone, with nothing else in the way.)"""
    mod, _root = pjobs
    held, refused, released, inside = threading.Event(), threading.Event(), threading.Event(), threading.Event()

    def hold_it():
        with mod.unit_lock("shop"):
            held.set()
            assert refused.wait(10)
        released.set()

    holder = threading.Thread(target=hold_it)
    holder.start()
    assert held.wait(10)
    with pytest.raises(mod.UnitLockBusy):                            # held: another caller waits out its bound and is refused
        with mod.unit_lock("shop", wait=0.3):
            pass
    refused.set()
    holder.join(15)
    assert released.wait(10)                                         # ... and the holder's release
    with mod.unit_lock("shop", wait=0.3):                            # frees the very same lock file for the next caller
        inside.set()
    assert inside.is_set()
    assert os.path.exists(_lock_path(mod, "shop"))