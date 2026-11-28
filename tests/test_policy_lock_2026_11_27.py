"""`rigcore.common.policylock` (design 2026-11-27, project base branch and sync health): the ONE per-project lock that a
move of a project's base pin policy (`rigcore.common.basepinstore.pin`/`unpin`, the read-modify-write of the settings
store) and the base advance of a merge (`rigcore.merge.finish.advance_base` for a CONFIRMED pin: the `basepingate.recheck`
read fresh, then the ref it writes) both hold. The measured failure it closes: a re-pin landing BETWEEN the advance's
recheck and its ref write would let the merge move the base under a policy it no longer confirmed (and the mirror: a pin
change landing between the advance's re-read and its write, read by the compare-and-swap as "the store no longer pins
this branch"). The recheck refuses the move that ran BEFORE the write; this lock closes the one that lands in between.

The lease is a file per PROJECT under the projects root, `<root>/.rig-leases/policy-<name>.json` - the unit leases' own
directory, the ONE place shared between the two projects roots that coexist on a host (a policy lock in a
container-private directory would be two locks, and the guarantee would be silently half) - made with the unit leases'
own O_EXCL link (`projectsource.lease_take`): one mechanism to trust. A holder whose process died is waited for only
while its lease lives, then broken once; a waiter that gives up refuses with a `PolicyBusy` naming the holder, and every
side of this lock fails closed on it: the CAS writes nothing, the advance writes no ref and loses no room (the next
merge pass gates and advances again).

The order it keeps with the other locks: the tree lease first, this one second, the settings store's writer lock last
(the CAS takes it inside this one, and nothing inside the store lock asks for this one) - one order on every path, no
cycle to deadlock on. The advance takes it INSIDE the merge's tree lease (the merge holds that for its whole run); the
CAS never takes a tree lease at all (a settings write is not a tree write).
"""
import json
import os
import subprocess
import sys
import threading
import time

import pytest

import conftest

PROJ = "proj"
BRANCH = "base"
PIN = "task/proj-x-1"
LEASE_KEY = "policy-" + PROJ


@pytest.fixture
def projects(tmp_path, monkeypatch):
    """The projects root through the ONE reader (`config.projects_root`, the environment here: conftest points `RIG_CONF`
    at a file that does not exist, so the environment is the whole answer)."""
    root = tmp_path / "projects"
    root.mkdir()
    monkeypatch.setenv("PROJECTS_ROOT", str(root))
    return root


def _pl():
    import rigcore.common.policylock as module
    return module


def _ps():
    import rigcore.common.projectsource as module
    return module


def _bp():
    import rigcore.common.basepinstore as module
    return module


def _store_path():
    return conftest.registry_store()


def _good_store():
    conftest.registry().write({"theme": "dark"}, "bootstrap")


def _raw():
    with open(_store_path(), encoding="utf-8") as handle:
        return json.load(handle)


def _lease():
    import rigcore.common.projectsource as ps
    import rigcore.common.config as config
    return ps.lease_read(config.projects_root(), LEASE_KEY)


# ---------------------------------------------------------------------------------------------------- the lease itself

def test_one_lock_file_per_project_in_the_leases_own_directory(projects):
    pl, ps = _pl(), _ps()
    with pl.policy_held(PROJ):
        path = os.path.join(str(projects), ps.LEASES, LEASE_KEY + ".json")
        assert os.path.isfile(path), "the lease sits in the unit leases' own directory, under a distinct key"
        lease = _lease()
        assert lease["holder"] == pl.HOLDER and lease["run"], lease
    assert _lease() == {}, "the lease went with the hold"


def test_two_spellings_of_one_name_are_one_lock_file(projects):
    pl, ps = _pl(), _ps()
    assert pl._lease_key("a/b") == "policy-a__b"
    with pl.policy_held("a/b"):
        assert os.path.isfile(os.path.join(str(projects), ps.LEASES, "policy-a__b.json")), \
            "the file is keyed by the unit leases' own spelling of the name"


def test_reentrant_in_a_thread_and_another_thread_waits(projects):
    pl = _pl()
    order = []

    def second():
        with pl.policy_held(PROJ, wait=20):
            order.append("second")

    with pl.policy_held(PROJ):
        with pl.policy_held(PROJ):                              # re-entrant in its own thread: no second lease, no self-wait
            order.append("nested")
        worker = threading.Thread(target=second)
        worker.start()
        time.sleep(0.3)
        assert order == ["nested"] and worker.is_alive(), "the other thread of the same process is another writer and waits"
        assert _lease()["holder"] == pl.HOLDER
    worker.join(15)
    assert order == ["nested", "second"]
    assert _lease() == {}


def test_a_live_holder_refuses_a_waiter_and_names_itself(projects, monkeypatch):
    pl = _pl()
    monkeypatch.setattr(pl, "POLL", 0.2)
    held, release = threading.Event(), threading.Event()

    def holder():
        with pl.policy_held(PROJ, minutes=1):
            held.set()
            release.wait(15)

    worker = threading.Thread(target=holder)
    worker.start()
    assert held.wait(15)
    try:
        started = time.time()
        with pytest.raises(pl.PolicyBusy) as busy:
            with pl.policy_held(PROJ, wait=1.0):
                raise AssertionError("the lock was held the whole time")
        assert busy.value.holder == pl.HOLDER and busy.value.project == PROJ
        assert pl.HOLDER in str(busy.value) and time.time() - started < 10
        assert _lease()["run"] != "", "the waiter's refusal left the holder's lease untouched"
    finally:
        release.set()
        worker.join(15)
    with pl.policy_held(PROJ):                                  # free again: the refusal lost nothing
        pass


# ---------------------------------------------------------------- a real second process (the two sides of the lock live in different processes)

_CHILD = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
import rigcore.common.policylock as pl
with pl.policy_held("proj", minutes=5):
    with open(sys.argv[2], "w") as handle:
        handle.write("held")
    deadline = time.time() + 30
    while not os.path.exists(sys.argv[3]) and time.time() < deadline:
        time.sleep(0.1)
    with open(sys.argv[2], "a") as handle:
        handle.write("released")
print("released")
"""


def test_two_processes_cannot_hold_one_projects_policy_lock(projects, tmp_path):
    """The pin's CAS and the merge's advance run in different processes (the review server's and the bridge's): the
    mutual exclusion must hold across a process boundary, not only across threads of one."""
    pl = _pl()
    marker, release = tmp_path / "marker", tmp_path / "release"
    proc = subprocess.Popen([sys.executable, "-c", _CHILD, conftest.RIGCORE_PKG_ROOT, str(marker), str(release)])
    try:
        deadline = time.time() + 30
        while not marker.exists() and time.time() < deadline:
            time.sleep(0.1)
        assert marker.exists(), "the child must hold the lock before the parent asks"
        with pytest.raises(pl.PolicyBusy) as busy:
            with pl.policy_held(PROJ, wait=2):
                raise AssertionError("the child process holds it")
        assert busy.value.holder == pl.HOLDER, busy.value
        assert _lease()["run"] != "", "the parent's refusal left the child's lease untouched"
        release.touch()
        assert proc.wait(timeout=30) == 0
        with pl.policy_held(PROJ):
            pass
    finally:
        if proc.poll() is None:
            proc.kill()
    assert _lease() == {} and marker.read_text().endswith("released")


# ---------------------------------------------------------------- a dead holder, a broken lock

def test_an_expired_lease_of_a_dead_holder_is_broken_once(projects):
    pl, ps = _pl(), _ps()
    past = time.time() - 3600
    assert ps.lease_take(str(projects), LEASE_KEY, pl.HOLDER, "dead-run", 5, now=past) == ""
    assert _lease()["run"] == "dead-run"
    with pl.policy_held(PROJ, wait=2):                          # the holder is gone and its lease is expired: broken once, taken
        assert _lease()["run"] != "dead-run"
    assert _lease() == {}


def test_a_lock_that_cannot_be_made_fails_closed_without_waiting(projects):
    pl, ps = _pl(), _ps()
    path = os.path.join(str(projects), ps.LEASES, LEASE_KEY + ".json")
    os.makedirs(path)                                           # a directory where the lease file must be: the link cannot make it
    started = time.time()
    try:
        with pytest.raises(pl.PolicyBusy) as busy:
            with pl.policy_held(PROJ, wait=60):
                raise AssertionError("a lock that cannot be made is a lock that cannot be shown free")
    finally:
        os.rmdir(path)
    assert time.time() - started < 5, "a lock that cannot be made is not waited for"
    assert "could not be made" in str(busy.value)


def test_a_name_the_store_cannot_key_gets_no_lock(projects):
    pl = _pl()
    with pytest.raises(ValueError):
        with pl.policy_held("bad name"):
            pass
    assert not os.path.exists(str(projects / ".rig-leases")), \
        "the keying rule is asked before one file is made: no pin can exist for it, so its policy has no lock either"


# ---------------------------------------------------------------- the policy's own side: the CAS

def test_a_pin_under_a_held_lock_is_refused_and_writes_nothing(projects, monkeypatch):
    pl, bp = _pl(), _bp()
    monkeypatch.setattr(pl, "WAIT", 1.5)
    monkeypatch.setattr(pl, "POLL", 0.2)
    _good_store()
    held, release = threading.Event(), threading.Event()

    def holder():
        with pl.policy_held(PROJ):
            held.set()
            release.wait(15)

    worker = threading.Thread(target=holder)
    worker.start()
    assert held.wait(15)
    try:
        got = bp.pin(PROJ, BRANCH, 0)
        assert got[1] is None and "locked" in got[0], got
        got = bp.unpin(PROJ, 0)
        assert got[1] is None and "locked" in got[0], got
        assert "base_pins" not in _raw(), "a refusal writes nothing"
    finally:
        release.set()
        worker.join(15)
    assert bp.pin(PROJ, BRANCH, 0) == ("", 1), "the lock free again: the pin lands"


# ---------------------------------------------------------------- the advance's side

def _wire_canvas(F, monkeypatch, calls):
    monkeypatch.setattr(F._canvas, "oh_post", lambda path, body: calls.append(1) or {"stdout": "RC:0\n"})


def test_the_advance_under_a_held_lock_is_refused_and_writes_no_ref(projects, monkeypatch):
    """`NOT_MERGED` with the holder's name - not `PIN_REFUSED`: a lock that is not free is not a policy move, and the
    next merge pass gates and advances again (a `PIN_REFUSED` would hold the room on a transient state)."""
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    pl = _pl()
    monkeypatch.setattr(pl, "WAIT", 1.5)
    monkeypatch.setattr(pl, "POLL", 0.2)
    _good_store()
    err, rev = _bp().pin(PROJ, BRANCH, 0)
    assert err == "", (err, rev)
    pin = {"branch": BRANCH, "base_commit": "", "revision": rev}
    calls = []
    _wire_canvas(F, monkeypatch, calls)
    held, release = threading.Event(), threading.Event()

    def holder():
        with pl.policy_held(PROJ, minutes=1):
            held.set()
            release.wait(15)

    worker = threading.Thread(target=holder)
    worker.start()
    assert held.wait(15)
    try:
        code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin=pin)
        assert code == F._code.NOT_MERGED and "locked" in said, (code, said)
        assert calls == [], "no ref is written while the lock is held"
    finally:
        release.set()
        worker.join(15)
    calls.clear()
    code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin=pin)
    assert code == F._code.MERGED and len(calls) == 1, (code, said)   # free again: the advance lands


def test_an_empty_pin_is_the_legacy_advance_and_never_takes_the_lock(projects, monkeypatch):
    """OFF carries an empty pin - explicit off stays the legacy advance: no policy to hold, the lock not even
    asked, the store not even read (a confirmed UNPINNED project, by contrast, carries its receipt - the test
    below)."""
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    calls = []
    _wire_canvas(F, monkeypatch, calls)
    code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin="")
    assert code == F._code.MERGED and len(calls) == 1, (code, said)
    assert _lease() == {} and not os.path.exists(os.path.join(str(projects), ".rig-leases"))


def test_an_advance_with_the_unpinned_receipt_rechecks_the_revision_before_it_writes(projects, monkeypatch):
    """The gate ON, the store confirmed unpinned: the RECEIPT (branch "", the revision) carries to the advance,
    which holds the policy lock and rechecks the revision before it writes - a pin that lands between the gate
    and the write is a PIN_REFUSED, nothing written (the off answer carries no receipt and never takes the lock;
    this one always does)."""
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    bp = _bp()
    _good_store()
    receipt = {"branch": "", "revision": 0}
    calls = []
    _wire_canvas(F, monkeypatch, calls)
    code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin=receipt)
    assert code == F._code.MERGED and len(calls) == 1, (code, said)   # the store still reads unpinned at the receipt's revision: the advance lands
    assert _lease() == {}, "the lease went with the hold"
    assert bp.pin(PROJ, BRANCH, 0) == ("", 1)                         # the pin that lands AFTER the receipt was cut
    calls.clear()
    code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin=receipt)
    assert code == F._code.PIN_REFUSED and "was set" in said, (code, said)
    assert calls == [], "the recheck refused before the ref was written"


def test_an_advance_with_the_unpinned_receipt_waits_a_live_holder_and_refuses_named(projects, monkeypatch):
    """The receipt's advance takes the SAME lock the CAS holds: a live holder is waited for the wait, then the
    advance is refused with the holder's name - NOT_MERGED (a transient state, the next merge pass gates and
    advances again), no ref written."""
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    pl = _pl()
    monkeypatch.setattr(pl, "WAIT", 1.5)
    monkeypatch.setattr(pl, "POLL", 0.2)
    _good_store()
    receipt = {"branch": "", "revision": 0}
    calls = []
    _wire_canvas(F, monkeypatch, calls)
    held, release = threading.Event(), threading.Event()

    def holder():
        with pl.policy_held(PROJ, minutes=1):
            held.set()
            release.wait(15)

    worker = threading.Thread(target=holder)
    worker.start()
    assert held.wait(15)
    try:
        code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin=receipt)
        assert code == F._code.NOT_MERGED and "locked" in said, (code, said)
        assert calls == [], "no ref is written while the lock is held"
    finally:
        release.set()
        worker.join(15)
    calls.clear()
    code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin=receipt)
    assert code == F._code.MERGED and len(calls) == 1, (code, said)   # free again: the advance lands


# ---------------------------------------------------------------- one order, no cycle

def test_every_path_takes_the_locks_in_one_order_and_neither_deadlocks(projects, monkeypatch):
    """The merge's path holds the tree lease for its whole run and takes the policy lock INSIDE it; the CAS takes the
    policy lock and then the store's writer lock, and never a tree lease. One order on every path - so the two run
    concurrently to a finish: a merge in flight is refused at most until it lets go, and a pin lands on its own turn."""
    conftest.fresh_rigcore()
    import rigcore.common.treelease as tl
    pl, bp = _pl(), _bp()
    monkeypatch.setattr(tl._source, "registry", lambda store=None: {"units": {}, "projects": {}})
    monkeypatch.setattr(pl, "POLL", 0.2)
    _good_store()
    (projects / PROJ / ".git").mkdir(parents=True)
    done, starting = [], threading.Event()

    def merge_side():
        with tl.held(str(projects / PROJ)):                     # the merge's tree lease, held for its whole run
            with pl.policy_held(PROJ, minutes=1):               # the advance's policy lock, INSIDE it
                starting.set()
                time.sleep(0.5)
        done.append("merge")

    def pin_side():
        starting.wait(15)                                        # start while the merge holds BOTH
        got = bp.pin(PROJ, BRANCH, 0)                            # the CAS: the policy lock, then the store - never the tree
        done.append("pin:%s" % ("landed" if got[1] == 1 else "refused"))

    threads = [threading.Thread(target=merge_side), threading.Thread(target=pin_side)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not [t for t in threads if t.is_alive()], "a deadlock: the order must stay tree lease, policy lock, store lock"
    assert sorted(done) == ["merge", "pin:landed"], done
    assert bp.read_pin(PROJ)[1]["revision"] == 1


def test_a_pin_lands_while_a_sync_holds_the_tree_lease(projects, monkeypatch):
    """The CAS is a settings write, not a tree write: a sync running through the project's tree must not refuse a pin
    change (and a pin must not wait the sync out)."""
    conftest.fresh_rigcore()
    import rigcore.common.projectsource as ps
    pl, bp = _pl(), _bp()
    (projects / PROJ / ".git").mkdir(parents=True)
    assert ps.lease_take(str(projects), PROJ, "rig-projsync", "sync-1", 10) == ""
    _good_store()
    assert bp.pin(PROJ, BRANCH, 0) == ("", 1), "the sync's lease is a tree lease; the policy lock is its own"
    assert ps.lease_read(str(projects), PROJ)["run"] == "sync-1", "and the pin never touched the sync's lease"


# ---------------------------------------------------------------- the namespace against the sync units' own keys

def test_a_sync_unit_named_after_the_policy_key_is_a_named_false_busy_not_a_break(projects, monkeypatch):
    """The policy's key is `policy-<project>` in the unit leases' OWN directory; the unit leases are the registry's unit
    ids (host data, no code in the rig names one with that prefix, and `lease_take` takes any key it is given). If a
    host DID name a sync unit `policy-proj`, the two sides would ask for one file - and this is what that collision
    IS: a visible, named, finite false-busy in BOTH directions (the policy side refuses after its wait, the sync
    side goes idle after its own poll), and never a false-free: the same O_EXCL link both sides take means two
    holders cannot hold it, and a LIVE lease is never broken by either side."""
    conftest.fresh_rigcore()
    pl, ps = _pl(), _ps()
    monkeypatch.setattr(pl, "POLL", 0.2)
    # the sync's side holds the file: the policy side refuses after its wait, NAMING the sync - never breaking the live lease
    assert ps.lease_take(str(projects), "policy-" + PROJ, "rig-projsync", "sync-1", 10) == ""
    started = time.time()
    with pytest.raises(pl.PolicyBusy) as busy:
        with pl.policy_held(PROJ, wait=1.0):
            raise AssertionError("a sync unit named after the policy key holds the same file")
    assert busy.value.holder == "rig-projsync" and "rig-projsync" in str(busy.value), busy.value
    assert time.time() - started < 10, "a named false-busy is finite: the policy side waits its wait, then refuses"
    assert ps.lease_read(str(projects), "policy-" + PROJ)["run"] == "sync-1", "the policy side's refusal left the sync's live lease untouched"
    ps.lease_drop(str(projects), "policy-" + PROJ, "sync-1")
    # the policy's side holds the file: the sync's own take sees the policy's NAMED lease (the sync polls, then goes
    # idle - it never breaks a live lease), and the file stays the policy's
    held, release = threading.Event(), threading.Event()

    def holder():
        with pl.policy_held(PROJ, minutes=1):
            held.set()
            release.wait(15)

    worker = threading.Thread(target=holder)
    worker.start()
    assert held.wait(15)
    try:
        other = ps.lease_take(str(projects), "policy-" + PROJ, "rig-projsync", "sync-2", 10)
        assert other.startswith("rig-policy ") and "until" in other, other
        assert ps.lease_read(str(projects), "policy-" + PROJ)["holder"] == pl.HOLDER, "a live policy lease is never broken by a sync's take"
    finally:
        release.set()
        worker.join(15)
    assert ps.lease_read(str(projects), "policy-" + PROJ) == {}, "the lease went with the policy hold"
