"""`rigcore.common.branchapply`: the guarded server-side confirm and apply of an existing project's base-branch
selection (design 2026-11-27, project base branch and sync health).

A selection lands as exactly ONE write - the project's pin, through the one compare-and-set of
`rigcore.common.basepinstore` - after one atomic read under the project's policy lock: the preview rebuilt from a
fresh read of the store, the digest compared to the one the owner carried (the ABA receipt), the room census read
(an unavailable or unsafe census is a refusal, never an empty one), and the compare-and-set against the revision the
fresh read returned. No ref is switched, nothing is fetched, no sync unit is touched. A room whose old-policy work
can still land - running, or finished with a merge or a conflict apply still open - refuses the move (its work was
made against the policy that stands now); a lease, a hold and a room's last-seen are never read for their expiry,
and the landing verdict is the census's own explicit attestation per room, never guessed from a live flag - a live
writer's lock is refused, not broken, and the refusal is taken as a refusal.

Every test points the registry at its own file under tmp_path (conftest's autouse fixture); none touches the
host's store. The two race tests use fork barriers - explicit synchronization, no sleep decides an outcome.
"""
import ast
import json
import multiprocessing
import os
import time

import pytest

import conftest


@pytest.fixture
def reg():
    return conftest.registry()


@pytest.fixture(autouse=True)
def _the_policy_lease_root(tmp_path, monkeypatch):
    """`apply_selection` holds the project's policy lock, whose lease lives under the projects root
    (`rigcore.common.policylock`): that root is this test's tmp, never the host's default."""
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))


@pytest.fixture
def bs(reg):
    import rigcore.common.basepinstore as module
    return module


@pytest.fixture
def bp(reg):
    import rigcore.common.branchpreview as module
    return module


@pytest.fixture
def ba(reg):
    import rigcore.common.branchapply as module
    return module


MAIN_SHA = "c3" * 20
NEXT_SHA = "d4" * 20
MOVED_SHA = "e5" * 20


def _heads():
    return {"main": MAIN_SHA, "next": NEXT_SHA}


def _answer(project="proj", heads=None, source=None, source_heads=None,
            top_level="/srv/projects/proj", common_dir="/srv/projects/proj/.git",
            ok=True, refused=None, problems=None):
    if ok:
        return {"ok": True, "project": project, "source": source if source is not None else {"kind": "local"},
                "top_level": top_level, "common_dir": common_dir,
                "heads": heads if heads is not None else _heads(), "source_heads": source_heads}
    return {"ok": False, "refused": refused, "problems": problems or []}


def _mirror_answer(heads=None, source=None, **rest):
    identity = source if source is not None else {"kind": "git", "from": "mirror", "branch": "main",
                                                  "id": "proj-mirror-0000000000000001"}
    return _answer(heads=heads, source=identity,
                   source_heads=({"main": MAIN_SHA} if heads is None else None), **rest)


def _preview(reg, bp, project="proj", ref="main", answer=None):
    reg.write({"theme": "dark"}, "bootstrap")
    got = bp.preview(project, ref, answer if answer is not None else _mirror_answer())
    assert got["ok"], got
    return got["preview"]


def _unpinned_at_zero(bs, project="proj"):
    assert bs.read_pin(project) == ("unpinned", {"project": project, "revision": 0}), \
        "a refusal writes nothing: the store is still confirmed unpinned at revision 0"


# --------------------------------------------------------------------------- the write: one CAS, nothing else

def test_a_selection_is_applied_as_the_projects_pin_and_nothing_else(reg, bp, bs, ba):
    pv = _preview(reg, bp)
    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda: [])
    assert got == {"ok": True, "project": "proj", "branch": "main", "revision": 1, "digest": pv["digest"]}, got
    state, value = bs.read_pin("proj")
    assert state == bs.PINNED and value == {"project": "proj", "branch": "main", "revision": 1}


def test_lost_ssh_does_not_release_the_durable_pin_fence(reg, bp, bs, ba, tmp_path):
    pv = _preview(reg, bp)
    path = tmp_path / "projects" / ".rig-leases" / "autopause" / "proj.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"id": "req-lost-ssh", "project": "proj", "issued": 1}), encoding="utf-8")
    writes = []
    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda: [],
                             pin=lambda *args: (writes.append(args), 1))
    assert got.get("refused") == "lock_busy", got
    assert not writes
    _unpinned_at_zero(bs)


def test_the_same_selection_applied_twice_lands_once_and_the_second_is_stale(reg, bp, bs, ba):
    # Without the digest check the second apply would ride its own first pin back onto the store (a no-op the owner
    # never confirmed): the carried digest is the revision's receipt, and it must refuse.
    pv = _preview(reg, bp)
    first = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda: [])
    assert first["ok"] is True and first["revision"] == 1, first
    asked = []
    second = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"],
                                census=lambda: asked.append(True) or [])
    assert second["ok"] is False and second["refused"] == "stale", second
    assert asked == [], "a stale preview is refused before the census is read"
    state, value = bs.read_pin("proj")
    assert state == bs.PINNED and value == {"project": "proj", "branch": "main", "revision": 1}, \
        "the first pin stands at revision 1; the second wrote nothing"


def test_a_head_that_moved_makes_the_carried_digest_stale(reg, bp, bs, ba):
    # The branch's tip moved after the preview: the carried answer is a head set that no longer stands, and a
    # selection made against it is refused, not applied to the new tip.
    pv = _preview(reg, bp)
    got = ba.apply_selection("proj", "main", _mirror_answer(heads={"main": MOVED_SHA, "next": NEXT_SHA}),
                             pv["digest"], census=lambda: [])
    assert got["ok"] is False and got["refused"] == "stale", got
    _unpinned_at_zero(bs)


def test_a_source_identity_that_moved_makes_the_carried_digest_stale(reg, bp, bs, ba):
    pv = _preview(reg, bp)
    got = ba.apply_selection("proj", "main",
                             _mirror_answer(source={"kind": "git", "from": "mirror", "branch": "main",
                                                    "id": "proj-mirror-0000000000000002"}),
                             pv["digest"], census=lambda: [])
    assert got["ok"] is False and got["refused"] == "stale", got
    _unpinned_at_zero(bs)


def test_a_fresh_host_answer_replaces_the_carried_one(reg, bp, bs, ba):
    # The host's fresh answer is the one the apply reads: the same tree reads as the same preview, and a tree that
    # moved reads as stale even when the carried answer still does not.
    pv = _preview(reg, bp)
    same = _mirror_answer()
    got = ba.apply_selection("proj", "main", same, pv["digest"], census=lambda: [], host_answer=lambda p: same)
    assert got["ok"] is True and got["branch"] == "main", got
    state, value = bs.read_pin("proj")
    assert state == bs.PINNED and value["branch"] == "main"

    pv2 = _preview(reg, bp, ref="next")
    carried = _mirror_answer()
    moved = _mirror_answer(heads={"main": MAIN_SHA, "next": MOVED_SHA})
    got2 = ba.apply_selection("proj", "next", carried, pv2["digest"], census=lambda: [], host_answer=lambda p: moved)
    assert got2["ok"] is False and got2["refused"] == "stale", got2
    state, value = bs.read_pin("proj")
    assert state == bs.PINNED and value == {"project": "proj", "branch": "main", "revision": 1}, \
        "the stale apply wrote nothing: the earlier pin stands"


def test_a_host_that_does_not_answer_is_a_doors_refusal_and_writes_nothing(reg, bp, bs, ba):
    pv = _preview(reg, bp)

    def no_host(project):
        raise OSError("the app host did not answer")

    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda: [], host_answer=no_host)
    assert got["ok"] is False and got["refused"] == "no_door", got
    _unpinned_at_zero(bs)


# --------------------------------------------------------------------------- the room census: unavailable, unattested or unsafe is a refusal

def test_a_census_that_cannot_be_read_refuses_and_writes_nothing(reg, bp, bs, ba):
    pv = _preview(reg, bp)

    def no_census():
        raise OSError("Canvas room census is unreadable")

    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=no_census)
    assert got["ok"] is False and got["refused"] == "no_census", got
    _unpinned_at_zero(bs)


def test_a_census_that_is_not_a_safe_list_of_rooms_refuses_and_writes_nothing(reg, bp, bs, ba):
    pv = _preview(reg, bp)
    for bad in (None, "a room",
                [{"cid": "room-1", "project": "proj", "can_land": True}, "not a room"]):
        got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda bad=bad: bad)
        assert got["ok"] is False and got["refused"] == "no_census", (bad, got)
    _unpinned_at_zero(bs)


def test_no_census_at_all_is_a_refusal(reg, bp, ba):
    pv = _preview(reg, bp)
    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"])
    assert got["ok"] is False and got["refused"] == "no_census", got


def test_a_room_that_attests_its_work_can_still_land_refuses_the_apply(reg, bp, bs, ba):
    pv = _preview(reg, bp)
    rows = [{"cid": "room-1", "project": "proj", "can_land": True},
            {"cid": "room-2", "project": "other", "can_land": True}]
    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda: rows)
    assert got["ok"] is False and got["refused"] == "rooms_open", got
    assert "room-1" in got["problems"][0] and "room-2" not in got["problems"][0], \
        "a neighbour's room is not this project's work"
    _unpinned_at_zero(bs)


def test_a_finished_room_whose_merge_can_still_land_refuses_the_apply(reg, bp, bs, ba):
    # The case the live flag missed: the room's run is over, but its merge - or a conflict apply - has not landed,
    # so its work, made against the policy that stands now, can still land against it. Only the census's explicit
    # attestation says that; the room is not live.
    pv = _preview(reg, bp)
    rows = [{"cid": "room-1", "project": "proj", "can_land": True}]
    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda: rows)
    assert got["ok"] is False and got["refused"] == "rooms_open", got
    assert "room-1" in got["problems"][0]
    _unpinned_at_zero(bs)


def test_another_projects_open_room_does_not_hold_the_apply(reg, bp, bs, ba):
    pv = _preview(reg, bp)
    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"],
                             census=lambda: [{"cid": "room-2", "project": "other", "can_land": True}])
    assert got["ok"] is True and got["branch"] == "main", got


def test_a_room_that_attests_its_work_has_landed_does_not_hold_the_apply(reg, bp, bs, ba):
    # The verdict is the census's own explicit attestation per room: a room that says its work has landed (merged,
    # dropped or superseded) does not hold the way, and nothing in this module guesses otherwise.
    pv = _preview(reg, bp)
    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"],
                             census=lambda: [{"cid": "room-1", "project": "proj", "can_land": False}])
    assert got["ok"] is True and got["branch"] == "main", got


def test_a_row_without_the_explicit_verdict_is_not_guessed(reg, bp, bs, ba):
    # A row that carries a live flag (or nothing) but no explicit verdict is not read as either answer: guessing
    # "not live, therefore landed" is the hole this contract closes.
    pv = _preview(reg, bp)
    for row in ({"cid": "room-1", "project": "proj", "live": True},
                {"cid": "room-1", "project": "proj", "live": False},
                {"cid": "room-1", "project": "proj"}):
        got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda row=row: [row])
        assert got["ok"] is False and got["refused"] == "no_census", (row, got)
    _unpinned_at_zero(bs)


def test_a_row_with_a_non_boolean_verdict_is_not_guessed(reg, bp, bs, ba):
    pv = _preview(reg, bp)
    for verdict in ("true", "yes", 1, 0, None):
        row = {"cid": "room-1", "project": "proj", "can_land": verdict}
        got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda row=row: [row])
        assert got["ok"] is False and got["refused"] == "no_census", (verdict, got)
    _unpinned_at_zero(bs)


def test_a_row_with_a_malformed_room_or_project_name_refuses_the_census(reg, bp, bs, ba):
    pv = _preview(reg, bp)
    for row in ({"project": "proj", "can_land": True},
                {"cid": "", "project": "proj", "can_land": True},
                {"cid": "room-1", "can_land": True},
                {"cid": "room-1", "project": "", "can_land": True},
                {"cid": "room-1", "project": 7, "can_land": True}):
        got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda row=row: [row])
        assert got["ok"] is False and got["refused"] == "no_census", (row, got)
    _unpinned_at_zero(bs)


def test_a_census_exception_is_refused_with_a_static_sentence(reg, bp, bs, ba):
    # What failed to read is said as a fact, never with the reader's own error text: the sentence is the same for
    # every failure, and it carries none of the failure's.
    pv = _preview(reg, bp)
    marker = "the-marker-must-not-appear-0001"

    def no_census():
        raise OSError(marker)

    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=no_census)
    assert got["ok"] is False and got["refused"] == "no_census", got
    assert got["problems"] == ["the room census cannot be read"], got
    assert marker not in got["problems"][0]
    _unpinned_at_zero(bs)


# --------------------------------------------------------------------------- the door's own refusals, passed through

def test_a_host_refusal_is_the_applys_refusal_and_nothing_is_written(reg, bp, bs, ba):
    # The door's "unattested" (a no-origin tree the registry does not describe, a remote that points elsewhere) is
    # the apply's refusal, unchanged: the selection is never applied to a source the door will not attest.
    reg.write({"theme": "dark"}, "bootstrap")
    got = ba.apply_selection("proj", "main", _answer(ok=False, refused="unattested",
                                                     problems=["the source did not answer"]),
                             "not-a-digest", census=lambda: [])
    assert got["ok"] is False and got["refused"] == "unattested", got
    _unpinned_at_zero(bs)


def test_no_selection_is_refused_before_the_census_is_read(reg, bp, bs, ba):
    pv = _preview(reg, bp, ref="")
    assert pv["chosen"] is None, "an empty selection has no branch"
    asked = []
    got = ba.apply_selection("proj", "", _mirror_answer(), pv["digest"],
                             census=lambda: asked.append(True) or [])
    assert got["ok"] is False and got["refused"] == "no_chosen", got
    assert asked == [], "the census is never read for a selection with no branch"
    _unpinned_at_zero(bs)


def test_a_project_name_the_store_cannot_key_is_refused(reg, bp, bs, ba):
    reg.write({"theme": "dark"}, "bootstrap")
    got = ba.apply_selection("bad name", "main", _answer(project="bad name"), "not-a-digest", census=lambda: [])
    assert got["ok"] is False and got["refused"] == "no_project", got
    _unpinned_at_zero(bs)


def test_a_store_that_refuses_the_compare_and_set_passes_the_refusal_on(reg, bp, bs, ba):
    pv = _preview(reg, bp)

    def refuse(project, branch, expected_revision):
        return "stale", None

    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda: [], pin=refuse)
    assert got["ok"] is False and got["refused"] == "cas_refused", got
    _unpinned_at_zero(bs)


# --------------------------------------------------------------------------- confirm: the read-only half

def test_confirm_reads_only_and_refuses_a_preview_the_store_moved_under(reg, bp, bs, ba):
    pv = _preview(reg, bp)
    got = ba.confirm("proj", "main", _mirror_answer(), pv["digest"])
    assert got["ok"] is True and got["preview"]["digest"] == pv["digest"], got
    # confirm takes no lock, reads no census and writes nothing: the store still reads exactly as before.
    _unpinned_at_zero(bs)

    bs.pin("proj", "next", 0)
    stale = ba.confirm("proj", "main", _mirror_answer(), pv["digest"])
    assert stale["ok"] is False and stale["refused"] == "stale", stale


# --------------------------------------------------------------------------- the lock: its order, and a live writer

def test_the_lock_order_is_policy_lock_then_census_then_the_store_write(reg, bp, bs, ba):
    pv = _preview(reg, bp)
    log = []

    def spy_lock(project):
        class _held:
            def __enter__(self):
                log.append("lock")
                return self

            def __exit__(self, *exc):
                log.append("release")
                return False
        return _held()

    def spy_pin(project, branch, expected_revision):
        log.append("pin:%s:%s:%s" % (project, branch, expected_revision))
        return "", 1

    def census():
        log.append("census")
        return []

    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"],
                             census=census, pin=spy_pin, policy_held=spy_lock)
    assert got["ok"] is True, got
    # The census and the write are INSIDE the project's policy lock, the store's own writer lock (inside the pin)
    # last - the one order every path keeps, so a base advance cannot be between the read and the write.
    assert log == ["lock", "census", "pin:proj:main:0", "release"], log

    def open_census():
        log.append("census")
        return [{"cid": "room-1", "project": "proj", "can_land": True}]

    log.clear()
    got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"],
                             census=open_census, pin=spy_pin, policy_held=spy_lock)
    assert got["ok"] is False and got["refused"] == "rooms_open", got
    assert log == ["lock", "census", "release"], "a refusal leaves the lock and never writes: %s" % log


def _lease_base():
    import rigcore.common.config as _config
    return _config.projects_root()


def _wait_for(path, timeout=15):
    deadline = time.time() + timeout
    while not os.path.exists(path):
        if time.time() > deadline:
            raise AssertionError("timed out waiting for %s" % path)
        time.sleep(0.02)


def _hold_lease_then_release(ready, release):
    """A live writer: it takes the project's policy lease and holds it - not an expired one, a live one - until told."""
    import rigcore.common.policylock as _policylock
    import rigcore.common.projectsource as _source
    run = "held-by-the-test"
    other = _source.lease_take(_lease_base(), "policy-proj", _policylock.HOLDER, run, _policylock.HOLD_FOR)
    assert not other, other
    with open(ready, "w") as fh:
        fh.write("held")
    while not os.path.exists(release):
        time.sleep(0.02)
    _source.lease_drop(_lease_base(), "policy-proj", run)


def test_a_live_policy_writer_refuses_the_apply_and_its_lease_is_untouched(tmp_path, reg, bp, bs, ba):
    # A live holder's lock is refused, never broken: the apply does not read the lease's expiry, does not decide the
    # writer stopped, and writes nothing.
    import rigcore.common.policylock as policylock
    import rigcore.common.projectsource as source
    pv = _preview(reg, bp)
    ctx = multiprocessing.get_context("fork")
    ready, release = str(tmp_path / "ready"), str(tmp_path / "release")
    child = ctx.Process(target=_hold_lease_then_release, args=(ready, release))
    child.start()
    try:
        _wait_for(ready)
        got = ba.apply_selection("proj", "main", _mirror_answer(), pv["digest"], census=lambda: [],
                                 policy_held=lambda p: policylock.policy_held(p, wait=0))
        assert got["ok"] is False and got["refused"] == "lock_busy", got
        assert source.lease_read(_lease_base(), "policy-proj").get("run") == "held-by-the-test", \
            "the live writer's lease was not broken out from under it"
        _unpinned_at_zero(bs)
    finally:
        if not os.path.exists(release):
            with open(release, "w") as fh:
                fh.write("")
        child.join(timeout=30)
        assert child.exitcode == 0


def _child_apply(barrier, project, ref, answer, digest, out):
    barrier.wait()
    import rigcore.common.branchapply as _ba
    import rigcore.common.policylock as _policylock
    got = _ba.apply_selection(project, ref, answer, digest, census=lambda: [],
                              policy_held=lambda p: _policylock.policy_held(p, wait=0))
    with open(out, "w") as fh:
        json.dump(got, fh)


def test_two_applies_at_once_land_one_and_refuse_the_other(tmp_path, reg, bp, bs):
    # Two owners pressing the same button: the policy lock and the revision CAS leave exactly one winner. Which
    # child wins is the race's own; that one pin lands at revision 1 and the other is refused is the outcome.
    pv = _preview(reg, bp)
    ctx = multiprocessing.get_context("fork")
    barrier = ctx.Barrier(2)
    outs = [str(tmp_path / "one.json"), str(tmp_path / "two.json")]
    procs = [ctx.Process(target=_child_apply, args=(barrier, "proj", "main", _mirror_answer(), pv["digest"], out))
             for out in outs]
    for proc in procs:
        proc.start()
    for proc in procs:
        proc.join(timeout=60)
        assert proc.exitcode == 0, proc.exitcode
    results = [json.loads(open(out, encoding="utf-8").read()) for out in outs]
    assert sum(1 for got in results if got["ok"] is True) == 1, results
    for got in results:
        if got["ok"] is False:
            assert got["refused"] in ("lock_busy", "stale"), got
    state, value = bs.read_pin("proj")
    assert state == bs.PINNED and value == {"project": "proj", "branch": "main", "revision": 1}, results


# --------------------------------------------------------------------------- what the service may not do

def test_the_service_reads_no_lease_and_no_expiry_and_touches_no_tree_or_network():
    # The refusal is taken as a refusal: no lease, hold or last-seen is read for its expiry; and the service reads a
    # tree, a network or a canvas only through the caller's injected answer and census - no import may add a second
    # way in.
    import rigcore.common.branchapply as module
    tree = ast.parse(open(module.__file__, encoding="utf-8").read())
    names, imported = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    assert not (names & {"lease_take", "lease_read", "lease_drop", "expires", "until", "last_seen"}), \
        "the service must never read a lease, a hold or a room's last-seen for its expiry"
    guessed = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get" and node.args
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value in ("live", "status", "last_seen", "started_at", "ended_at", "updated_at")
    ]
    assert not guessed, \
        "the landing verdict is the census's explicit attestation - no flag, status word or time stands in for it"
    assert imported == {"rigcore.common.basepinstore", "rigcore.common.branchpreview",
                        "rigcore.common.policylock"}, \
        "a tree, a network or a canvas must not be a second way into this service"
