"""`rigcore.common.basepinstore`: the server-owned pin of a project's base branch, one narrow compare-and-set per project.

Design 2026-11-27, project base branch and sync health (the storage part): a pin is a branch name plus a per-project
revision - never a commit - in the reserved member of the one settings store, which no sync unit carries. The reader is
tri-state and fail-closed: `pinned` (a dict the strict probe of `rigcore.common.basepin` takes drop-in), `unpinned`
(confirmed: the store reads clean, the project holds no branch - no record at all, or the unpinned tombstone; the
receipt carries the project's current revision) or `unreadable` (the store missing, corrupt or unreadable, the member
or the record malformed - never guessed as unpinned, never as a pin). The revision is monotonic per project: 0 only
while a project has never had policy, an unpin writes the tombstone at the next revision and never resets it, so a
stale preview or guard can never ride an unpin and a re-pin back onto the revision it saw (the ABA). The
compare-and-set refuses a stale revision, never writes over a store it could not read, leaves a refusal exactly as
found, and - as a whole-store read-modify-write under the store's writer lock - survives concurrent writes of
unrelated settings.

Every test points the registry at its own file under tmp_path (conftest's autouse fixture); none touches the host's
store.
"""
import json
import multiprocessing
import os
import re

import pytest

import conftest


@pytest.fixture(autouse=True)
def _the_policy_lease_root(tmp_path, monkeypatch):
    """`pin`/`unpin` hold the project's policy lock, whose lease lives under the projects root
    (`rigcore.common.policylock`): that root is this test's tmp, never the host's default."""
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))


@pytest.fixture
def reg():
    return conftest.registry()


@pytest.fixture
def bp(reg):
    """`rigcore.common.basepinstore`, sharing the registry `reg` has pointed at this test's own store."""
    import rigcore.common.basepinstore as module
    return module


def _store_path():
    return conftest.registry_store()


def _raw():
    with open(_store_path(), encoding="utf-8") as handle:
        return json.load(handle)


def _set_raw(document):
    os.makedirs(os.path.dirname(_store_path()), exist_ok=True)
    with open(_store_path(), "w", encoding="utf-8") as handle:
        json.dump(document, handle)


def _bootstrap(reg):
    """The store the way the rig makes it: an ordinary settings write, nothing to do with pins."""
    reg.write({"theme": "dark"}, "bootstrap")


# --------------------------------------------------------------------------- the reader's three states

def test_the_three_states_are_named_and_closed(bp):
    assert bp.STATES == (bp.PINNED, bp.UNPINNED, bp.UNREADABLE) == ("pinned", "unpinned", "unreadable")


def test_a_store_without_a_record_is_confirmed_unpinned_at_revision_zero(reg, bp):
    _bootstrap(reg)
    assert bp.read_pin("proj") == (bp.UNPINNED, {"project": "proj", "revision": 0})
    assert bp.pin("proj", "main", 0) == ("", 1)
    assert bp.read_pin("other") == (bp.UNPINNED, {"project": "other", "revision": 0}), \
        "a project without a record is unpinned even when its neighbour is pinned"


def test_the_pin_dict_is_drop_in_for_the_strict_probe(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "develop/one", 0) == ("", 1)
    state, pin = bp.read_pin("proj")
    assert state == bp.PINNED
    # the probe's own contract: None or {} means confirmed unpinned; a pin is a mapping whose branch passes its rule
    assert isinstance(pin, dict) and pin, "not None and not the empty record"
    assert set(pin) == {"project", "branch", "revision"}
    assert (pin["project"], pin["branch"], pin["revision"]) == ("proj", "develop/one", 1)
    assert "expected_commit" not in pin, "the tip an operation planned against is added by the operation, never stored"
    assert bp.valid_branch(pin["branch"])


def test_unpinned_carries_its_revision_and_holds_no_branch(reg, bp):
    _bootstrap(reg)
    state, value = bp.read_pin("nobody")
    assert (state, value) == (bp.UNPINNED, {"project": "nobody", "revision": 0})
    assert "branch" not in value, "an unpinned project holds no branch; the probe takes None for it"


# ------------------------------------------------------------------------ fail-closed, never guessed

def test_a_missing_store_is_unreadable_and_never_unpinned(reg, bp):
    assert not os.path.exists(_store_path()), "the fixture's store does not exist yet"
    assert bp.read_pin("proj") == (bp.UNREADABLE, None)
    assert bp.pin("proj", "main", 0) == ("the settings store is missing", None)
    assert bp.unpin("proj", 0) == ("the settings store is missing", None)
    assert not os.path.exists(_store_path()), "a refusal on a missing store leaves no file behind"


def test_a_corrupt_store_is_unreadable_and_the_last_good_cache_does_not_answer(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    assert bp.read_pin("proj")[0] == bp.PINNED
    with open(_store_path(), "w", encoding="utf-8") as handle:
        handle.write('{"base_pins')          # a half-written file: the torn shape read_store survives with the last good one
    assert bp.read_pin("proj") == (bp.UNREADABLE, None), "the reader must not serve the last good read over a damaged store"
    assert bp.pin("proj", "develop", 1) == ("the settings store is corrupt", None), "a pin never writes over a store it could not read"
    with open(_store_path(), encoding="utf-8") as handle:
        assert handle.read() == '{"base_pins', "the damaged file is left for the owner to see, not reset"


def test_an_unreadable_store_is_unreadable_and_never_unpinned(reg, bp):
    _bootstrap(reg)
    path = _store_path()
    os.remove(path)
    os.mkdir(path)                            # open() on a directory: an OS error, not "nothing there"
    try:
        assert bp.read_pin("proj") == (bp.UNREADABLE, None)
        assert bp.pin("proj", "main", 0) == ("the settings store is unreadable", None)
    finally:
        os.rmdir(path)


def test_a_malformed_member_is_unreadable_and_refuses_a_pin(reg, bp):
    _bootstrap(reg)
    _set_raw({"theme": "dark", "base_pins": "main"})
    assert bp.read_pin("proj") == (bp.UNREADABLE, None)
    assert bp.pin("proj", "main", 0) == ("base_pins is malformed", None)
    assert _raw()["base_pins"] == "main", "a refusal never rewrites what it does not own"


@pytest.mark.parametrize("record", [
    "main",                                                               # a bare branch name, not a record
    {"branch": "main"},                                                   # no revision
    {"branch": "main", "revision": 0},                                    # 0 is the no-record state, not a stored one
    {"branch": "", "revision": 0},                                        # a tombstone never sits at revision 0
    {"branch": 7, "revision": 1},                                         # not a name
    {"branch": "main", "revision": True},                                 # a bool is not a revision
    {"branch": "main", "revision": 1, "expected_commit": "a" * 40},       # a commit is never part of a record
])
def test_a_malformed_record_is_unreadable_and_refuses_a_pin(reg, bp, record):
    _bootstrap(reg)
    _set_raw({"base_pins": {"proj": record}})
    assert bp.read_pin("proj") == (bp.UNREADABLE, None)
    assert bp.pin("proj", "main", 0) == ("the pin for proj is malformed", None)
    assert _raw()["base_pins"]["proj"] == record, "a refusal leaves the damaged record as found"


def test_a_malformed_neighbour_does_not_shadow_a_clean_record(reg, bp):
    _bootstrap(reg)
    _set_raw({"base_pins": {"other": "junk", "proj": {"branch": "main", "revision": 2}}})
    assert bp.read_pin("proj") == (bp.PINNED, {"project": "proj", "branch": "main", "revision": 2})
    assert bp.read_pin("other") == (bp.UNREADABLE, None)
    assert bp.pin("proj", "develop", 2) == ("", 3)
    assert _raw()["base_pins"]["other"] == "junk"


def test_the_reader_answers_a_fresh_read_not_the_cached_one(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    _set_raw({"theme": "dark"})                   # an external writer lifts the pin
    assert bp.read_pin("proj") == (bp.UNPINNED, {"project": "proj", "revision": 0}), "not the last good read"


# --------------------------------------------------------------------------- the compare-and-set

def test_a_pin_lands_and_bumps_the_projects_revision(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    assert _raw()["base_pins"] == {"proj": {"branch": "main", "revision": 1}}
    assert bp.pin("proj", "develop", 1) == ("", 2)
    assert _raw()["base_pins"]["proj"] == {"branch": "develop", "revision": 2}


def test_a_stale_expected_revision_is_refused_and_writes_nothing(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    kept = _raw()
    for revision in (0, 2, 99):
        assert bp.pin("proj", "develop", revision) == ("stale", None)
        assert bp.unpin("proj", revision) == ("stale", None)
    assert _raw() == kept
    assert bp.read_pin("proj") == (bp.PINNED, {"project": "proj", "branch": "main", "revision": 1})


def test_repinning_the_same_branch_at_the_same_revision_is_a_no_op(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    kept = _raw()
    assert bp.pin("proj", "main", 1) == ("", 1)
    assert _raw() == kept, "the same branch at the same revision: nothing written, no history line"


def test_an_unpin_writes_the_tombstone_and_reads_unpinned_at_the_new_revision(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    assert bp.unpin("proj", 1) == ("", 2), "the unpin bumps the revision; it never resets"
    assert _raw()["base_pins"] == {"proj": {"branch": "", "revision": 2}}, "the tombstone is persisted, the record is not deleted"
    assert bp.read_pin("proj") == (bp.UNPINNED, {"project": "proj", "revision": 2})
    kept = _raw()
    assert bp.unpin("proj", 2) == ("", 2), "already unpinned at its tombstone: a no-op, nothing written"
    assert _raw() == kept
    assert bp.unpin("proj", 1) == ("stale", None), "the lifted revision is no longer held"
    assert bp.pin("proj", "main", 2) == ("", 3), "a re-pin continues from the tombstone's revision"
    assert bp.read_pin("proj") == (bp.PINNED, {"project": "proj", "branch": "main", "revision": 3})


def test_a_stale_preview_cannot_ride_an_unpin_and_repin_back_onto_its_revision(reg, bp):
    """The ABA the reset revision used to allow: pin A at 1, unpin, re-pin at 1 - a preview or a guard that
    remembered revision 1 must stay stale through the lift and the re-pin, and the unpinned receipt must expose
    the move in the meantime."""
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    saw = bp.read_pin("proj")[1]                        # the preview remembers branch main at revision 1
    assert (bp.read_pin("proj")[0], saw["branch"], saw["revision"]) == (bp.PINNED, "main", 1)
    assert bp.unpin("proj", 1) == ("", 2)               # the policy lifts
    state, receipt = bp.read_pin("proj")                # and while unpinned, the receipt says 2, not 0
    assert (state, receipt) == (bp.UNPINNED, {"project": "proj", "revision": 2})
    assert receipt["revision"] != saw["revision"], "a stale caller can see the move even while the project is unpinned"
    assert bp.pin("proj", "main", saw["revision"]) == ("stale", None), "the re-pin is refused while unpinned"
    assert bp.unpin("proj", saw["revision"]) == ("stale", None)
    assert bp.pin("proj", "develop", 2) == ("", 3)      # a current caller re-pins
    assert bp.pin("proj", "main", saw["revision"]) == ("stale", None), "and still refused against the re-pin - revision 1 is never held again"
    assert bp.unpin("proj", saw["revision"]) == ("stale", None)
    assert bp.read_pin("proj") == (bp.PINNED, {"project": "proj", "branch": "develop", "revision": 3})


# --------------------------------------------------------------------------- under a live writer

def _child_write(key, value, barrier):
    import rigcore.common.settings as settings
    barrier.wait()
    changed, refused = settings.write({key: value}, "child")
    assert not refused and key in changed, (refused, changed)


def test_a_concurrent_write_of_unrelated_settings_survives_the_pin_cas(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    writes = {"quiet_hours": True, "rooms.max_running": 3, "dispatch.mode": "off"}
    ctx = multiprocessing.get_context("fork")
    barrier = ctx.Barrier(len(writes) + 1)
    procs = [ctx.Process(target=_child_write, args=(key, value, barrier)) for key, value in writes.items()]
    for proc in procs:
        proc.start()
    barrier.wait()
    assert bp.pin("proj", "develop", 1) == ("", 2), "the pin lands while the others write"
    for proc in procs:
        proc.join(timeout=60)
        assert proc.exitcode == 0
    stored = _raw()
    assert stored["quiet_hours"] is True and stored["rooms.max_running"] == 3 and stored["dispatch.mode"] == "off"
    assert stored["base_pins"] == {"proj": {"branch": "develop", "revision": 2}}
    row_keys = {row["key"] for row in stored["history"]}
    assert {"base_pins", "quiet_hours", "rooms.max_running", "dispatch.mode"} <= row_keys


def test_unrelated_settings_written_after_the_pin_are_still_there(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    changed, refused = reg.write({"rooms.max_running": 3, "quiet_from": "22:00"}, "test")
    assert not refused
    stored = _raw()
    assert stored["base_pins"] == {"proj": {"branch": "main", "revision": 1}}
    assert stored["rooms.max_running"] == 3 and stored["quiet_from"] == "22:00"
    assert "proj" not in stored.get("projects", {}), "a pin is not a project entry"


# --------------------------------------------------------------------------- history

def test_the_history_rows_carry_the_branch_names_never_a_commit(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    assert bp.pin("proj", "develop", 1) == ("", 2)
    assert bp.unpin("proj", 2) == ("", 3)
    rows = reg.history()[:3]
    assert [(row["key"], row["project"], row["was"], row["now"]) for row in rows] == [
        ("base_pins", "proj", "develop", ""),
        ("base_pins", "proj", "main", "develop"),
        ("base_pins", "proj", "", "main"),
    ]
    assert all(row["who"] == "basepinstore" and row["at"].endswith("Z") and len(row["at"]) == 20 for row in rows)
    assert not any(re.fullmatch(r"[0-9a-fA-F]{40}", str(row["was"] or row["now"])) for row in rows), "a branch name, never a tip"


def test_pin_history_shares_the_store_cap(reg, bp):
    _bootstrap(reg)
    revision = 0
    for number in range(60):
        if number % 2 == 0:
            why, revision = bp.pin("proj", "main", revision)
        else:
            why, revision = bp.unpin("proj", revision)
        assert why == ""
    assert len(_raw()["history"]) == 50


# --------------------------------------------------------------------------- the branch rule

@pytest.mark.parametrize("name", ["main", "develop/one", "v1.2.3", "feature-1", "release_2026.11", "1",
                                  "a.b/c-d", "0" * 39, "0" * 41])
def test_the_branch_rule_takes_the_names_it_should(bp, name):
    assert bp.valid_branch(name)


@pytest.mark.parametrize("name", ["", "   ", "-main", "a..b", "a b", "a\tb", "a\nb", "a\rb", "main/", "main.lock",
                                  "a//b", "0" * 40, "a" * 64, "0123456789abcdef" * 4])
def test_the_branch_rule_refuses_the_names_it_should(bp, name):
    assert not bp.valid_branch(name), "a commit id under the name of a branch would freeze a tip into the policy"


def test_a_refused_branch_leaves_the_store_alone(reg, bp):
    _bootstrap(reg)
    kept = _raw()
    for branch in ("-main", "a..b", "main/", "0" * 40, None):
        why, revision = bp.pin("proj", branch, 0)
        assert why.startswith("not a branch name") and revision is None
    assert _raw() == kept


# --------------------------------------------------------------------------- the doors that must not open

def test_the_generic_settings_doors_cannot_touch_the_pins(reg, bp):
    _bootstrap(reg)
    changed, refused = reg.write({"base_pins": {"proj": {"branch": "main", "revision": 1}}}, "test")
    assert changed == {} and refused["base_pins"] == "no such setting"
    assert "base_pins" not in reg.BY_KEY and "base_pins" in reg.RESERVED
    assert "base_pins" not in reg.values()
    assert reg.put_members({"base_pins": {}}, "test") == "no such member: base_pins"


def test_undo_cannot_take_back_a_pin(reg, bp):
    _bootstrap(reg)
    assert bp.pin("proj", "main", 0) == ("", 1)
    assert reg.undo("base_pins", "test", "proj") == ({}, {"base_pins": "no such setting"})
    assert bp.read_pin("proj") == (bp.PINNED, {"project": "proj", "branch": "main", "revision": 1})


@pytest.mark.parametrize("project", ["", None, 7, "a b", "a\x00b"])
def test_a_project_that_cannot_key_a_record_raises(reg, bp, project):
    with pytest.raises(ValueError):
        bp.read_pin(project)
    with pytest.raises(ValueError):
        bp.pin(project, "main", 0)
    with pytest.raises(ValueError):
        bp.unpin(project, 0)


# --------------------------------------------------------------------------- the keying rule: one rule, at the writer's door and the reader

@pytest.mark.parametrize("project", ["", None, 7, "a b", "a\tb", "a\nb", "a\rb", "a\x00b"])
def test_the_writer_door_refuses_a_name_that_cannot_key_a_record_and_writes_nothing(reg, bp, project):
    """The narrow CAS door applies the same keying rule the reader does, so a name the store cannot hold can be
    neither written nor misread as an unpinned project: the refusal is a store refusal, the store left exactly
    as found (no record, no member, no history line)."""
    _bootstrap(reg)
    kept = _raw()
    assert reg.base_pin_cas(project, "main", 0, "test") == ("no such project", None), project
    assert reg.base_pin_cas(project, None, 0, "test") == ("no such project", None), project
    assert _raw() == kept


def test_the_writer_and_the_reader_apply_the_one_key_rule(reg, bp):
    """`settings.valid_project_key` is the ONE keying rule of the store: the writer's door (`base_pin_cas`)
    applies it to what it is asked to write, the reader (`read_pin`) to what it is asked to read - the two
    cannot drift apart, and a name the store cannot hold stays unkeyable for both."""
    _bootstrap(reg)
    kept = _raw()
    for name in ["proj", "a/b", "0", "a-b_c.d"]:
        assert reg.valid_project_key(name) is True, name
        assert bp.read_pin(name) == (bp.UNPINNED, {"project": name, "revision": 0}), name
        assert reg.base_pin_cas(name, None, 0, "test") == ("", 0), name    # an unpin of a never-pinned project is a no-op
    for name in ["", "a b", "a\tb", "a\nb", "a\rb", "a\x00b", None, 7]:
        assert reg.valid_project_key(name) is False, name
        with pytest.raises(ValueError):
            bp.read_pin(name)
        assert reg.base_pin_cas(name, "main", 0, "test") == ("no such project", None), name
        assert reg.base_pin_cas(name, None, 0, "test") == ("no such project", None), name
    assert _raw() == kept
