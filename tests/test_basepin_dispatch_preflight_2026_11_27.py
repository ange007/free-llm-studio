"""`rigcore.panel.dispatching`'s base pin preflight (design 2026-11-27, project base branch and sync health): the base a
project starts on is resolved before the first destructive step of a dispatch - a finished room deleted by the hygiene,
a branch reset by "from a clean base", a room created - and, on a host that opted in, FRESH on every call:
`rigcore.common.basepinstore` re-reads the settings store (a damaged store is not answered by the last good file) and a
pinned project's canonical checkout is probed by `rigcore.common.basepin.probe` with its own `git -C` in the server
process, under `PROJECTS_ROOT`: the server's own execution context, not a client's path, not the panel's cached view.

Enforcement is an explicit, host-owned opt-in (`BASE_PIN_ENFORCE`, read at call time through
`rigcore.common.config.base_pin_enforce`, from operator config only - the environment, then `/etc/rig.conf`): OFF by
default. Off, a fresh rig and every host that leaves the key unset dispatch on the legacy base resolution exactly as
before - even with a missing or corrupt settings store - with no store read, no probe and no action line, and the
answer is never inferred from the settings store: a store that is missing or corrupt can switch the gate neither on
nor off.

With the gate on, fail-closed: a missing, corrupt or unreadable store is a refusal, never an unpinned project, and a
name that cannot key a pin record (the store's one keying rule, `settings.valid_project_key`, which its writer applies
too) is a refusal as well - a key error is never read as an unpinned project. The legacy base resolution is reached
only when the store confirms the project holds no pin (no record, or the unpinned tombstone), and the probe is never
asked for a confirmed-unpinned project. A pinned project starts only when the fresh probe says `match`; every other
probe answer is a refusal carrying the probe's own reason, and the gate has no override. `rigcore.panel.rungates`
asks the same read-only question before the click (`GET /api/dash/run-options`) and writes nothing, so the preview
and the dispatch cannot disagree about the gate in either state.
"""
import os
import subprocess

import pytest

import conftest

PROJ = "proj"


@pytest.fixture
def D(review_server):
    """`rigcore.panel.dispatching` - the same module the loaded `review_server` star-imported its names from."""
    import rigcore.panel.dispatching as module
    return module


@pytest.fixture
def enforce(D, monkeypatch):
    """The opt-in ON, through the one reader (`BASE_PIN_ENFORCE` in the environment; conftest points `RIG_CONF` at a
    file that does not exist, so the environment is the whole answer here). Off is the default on a test host."""
    monkeypatch.setenv(D._dispatch_config.BASE_PIN_ENFORCE_NAME, "1")
    assert D._dispatch_config.base_pin_enforce() is True
    return D._dispatch_config


@pytest.fixture(autouse=True)
def _the_policy_lease_root(tmp_path, monkeypatch):
    """`pin`/`unpin` hold the project's policy lock, whose lease lives under the projects root
    (`rigcore.common.policylock`): that root is this test's tmp, never the host's default."""
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))


def _reg():
    """`rigcore.common.settings` pointed at this test's own store (conftest's autouse fixture sets the env var)."""
    return conftest.registry()


def _store_path():
    return conftest.registry_store()


def _good_store():
    """A clean, ordinary settings store: an ordinary settings write, no pin records at all."""
    _reg().write({"theme": "dark"}, "bootstrap")


def _bp():
    import rigcore.common.basepinstore as module
    return module


def _probe_result(reason, branch="base", commit="a" * 40, words="the probe's words"):
    """The canonical result shape `basepin.probe` returns; the gate reads `reason`, `words` and, on a match, `commit`."""
    return {"project": PROJ, "branch": branch, "commit": commit, "expected_commit": None,
            "reason": reason, "ok": reason == "match", "top_level": "", "common_dir": "",
            "head_branch": "", "head_commit": "", "words": words}


def _git(root, *args):
    done = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, "git %s failed: %s" % (" ".join(args), done.stderr[:400])
    return done.stdout


def _wire_preflight(rs, monkeypatch, D, room=None):
    """Everything around the base pin gate of `_preflight`, stubbed the way the dispatch tests do: nothing holds,
    nothing refuses, one open task row (with the finished room `room`, when given)."""
    rs.lane_pause = lambda: None
    rs._onbase = None
    rs.rig_origin = None
    row = {"id": "t1", "boxes": 0, "todo": 0}
    if room:
        row["room"] = room
    rs.dash_tasks = lambda: {PROJ: {"open": [row]}}
    rs.canvas_rooms = lambda timeout=60: []
    monkeypatch.setattr(D._worktrees, "carried_base", lambda project, task: None)
    monkeypatch.setattr(D._roomguard, "dispatch_project_guard", lambda *a, **k: None)
    monkeypatch.setattr(D._worktrees, "room_preflight", lambda project: ([], []))
    monkeypatch.setattr(D._roomsweeps, "refresh_shapes", lambda why: (True, "ok"))
    monkeypatch.setattr(D._pageactions, "task_dispatch_hold_detail", lambda project, task: ("", ""))


def _wire_gates(rs, monkeypatch, D):
    """Everything `rungates.gates` asks beside the base pin: nothing holds, nothing refuses."""
    rs.lane_pause = lambda: None
    rs._onbase = None
    rs.dash_tasks = lambda: {PROJ: {"open": [{"id": "t1", "boxes": 0, "todo": 0}]}}
    monkeypatch.setattr(D._pageactions, "task_dispatch_hold_detail", lambda project, task: ("", ""))
    monkeypatch.setattr(D._roomguard, "dispatch_project_guard", lambda *a, **k: None)
    monkeypatch.setattr(D._worktrees, "room_preflight", lambda project: ([], []))


# ---------------------------------------------------------------- the default: off - the legacy resolution, the store never read

@pytest.mark.parametrize("value, expected", [("off", False), ("", False), ("0", False), ("no", False),
                                             ("maybe", False), ("1", True), ("on", True), ("yes", True),
                                             ("true", True), ("TRUE", True)])
def test_the_opt_in_comes_from_operator_config_and_only(review_server, D, monkeypatch, value, expected):
    """The value is operator config (the environment here, conftest's absent `RIG_CONF` answers nothing), read at
    call time, with one off default: unset, empty and every value that is not 1/on/yes/true."""
    monkeypatch.setenv("BASE_PIN_ENFORCE", value)
    assert D._dispatch_config.base_pin_enforce() is expected


def test_off_a_missing_store_is_neither_read_nor_a_refusal(review_server, D, monkeypatch):
    """The default host: no opt-in, a store that does not exist. The legacy base resolution runs - the store is
    not read at all (not even to find that it is missing), the probe is not asked, no action line, no refusal,
    and the store is not created by the gate."""
    import rigcore.common.config as C
    assert C.base_pin_enforce() is False, "no BASE_PIN_ENFORCE in the test environment: the default is off"
    assert not os.path.exists(_store_path())
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    probe_calls = []
    monkeypatch.setattr(D._basepin, "probe",
                        lambda root, pin, run=None: probe_calls.append((root, pin)) or _probe_result("mismatch"))
    reads = []
    monkeypatch.setattr(D._basepinstore, "read_pin",
                        lambda project: reads.append(project) or (D._basepinstore.UNPINNED, {"project": project, "revision": 0}))
    assert D._base_pin_preflight(PROJ) is None, "off: the dispatch runs the legacy base resolution"
    assert D._base_pin_check(PROJ) == {"ok": True, "why": "", "note": "", "pin": ""}
    assert reads == [], "off: the store is not read at all"
    assert probe_calls == []
    assert notes == []
    assert not os.path.exists(_store_path()), "off: the gate does not create the store"


def test_off_even_a_corrupt_store_keeps_the_legacy_resolution(review_server, D, monkeypatch):
    import rigcore.common.config as C
    assert C.base_pin_enforce() is False
    _good_store()
    with open(_store_path(), "w", encoding="utf-8") as handle:
        handle.write('{"base_pins')
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    probe_calls = []
    monkeypatch.setattr(D._basepin, "probe",
                        lambda root, pin, run=None: probe_calls.append((root, pin)) or _probe_result("mismatch"))
    assert D._base_pin_preflight(PROJ) is None
    assert probe_calls == [] and notes == []
    with open(_store_path(), encoding="utf-8") as handle:
        assert handle.read() == '{"base_pins', "off: the gate leaves the store exactly as found"


def test_off_a_full_dispatch_runs_past_the_gate_with_the_store_missing(review_server, D, monkeypatch):
    """The real `dispatch_task` on the default host, with a store that does not exist: the gate is off, so the
    dispatch proceeds to the room phase on the legacy base resolution - no base pin refusal, no base pin action
    line, no probe, and the store still does not exist afterwards."""
    import rigcore.common.config as C
    assert C.base_pin_enforce() is False
    assert not os.path.exists(_store_path())
    _wire_preflight(review_server, monkeypatch, D)
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    probe_calls = []
    monkeypatch.setattr(D._basepin, "probe",
                        lambda root, pin, run=None: probe_calls.append((root, pin)) or _probe_result("mismatch"))
    opened = []
    monkeypatch.setattr(D, "_open_room", lambda d: opened.append(1) or "cid")
    tagged = []
    monkeypatch.setattr(D, "_tag_and_brief", lambda d, cid: tagged.append(cid) or ({"ok": True, "cid": cid}, 200))
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 200 and answer == {"ok": True, "cid": "cid"}, answer
    assert opened == [1] and tagged == ["cid"], "the dispatch reached the room phase past the gate"
    assert probe_calls == []
    assert not [n for n in notes if str(n[0]).startswith("base pin")], "off: no base pin action line"
    assert not os.path.exists(_store_path()), "off: the dispatch did not create the store"


def test_off_a_project_that_cannot_key_a_record_runs_the_legacy_way(review_server, D, monkeypatch):
    """Off, the keying rule is never asked: a name the store cannot hold runs the legacy resolution, with the
    store not read at all."""
    import rigcore.common.config as C
    assert C.base_pin_enforce() is False
    reads = []
    monkeypatch.setattr(D._basepinstore, "read_pin",
                        lambda project: reads.append(project) or (D._basepinstore.UNPINNED, {"project": project, "revision": 0}))
    for name in ("", "with space"):
        assert D._base_pin_check(name) == {"ok": True, "why": "", "note": "", "pin": ""}
        assert D._base_pin_preflight(name) is None
    assert reads == []


def test_off_the_preview_and_the_preflight_both_show_a_disabled_gate(review_server, D, monkeypatch):
    import rigcore.panel.rungates as G
    import rigcore.common.config as C
    assert C.base_pin_enforce() is False
    assert not os.path.exists(_store_path())
    _wire_gates(review_server, monkeypatch, D)
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    out = G.gates(PROJ, "t1")
    assert [g["gate"] for g in out] == list(G.GATES)
    base = [g for g in out if g["gate"] == "basepin"][0]
    assert base["ok"] is True and base["why"] == "" and base["override"] == "", base
    assert D._base_pin_preflight(PROJ) is None, "preview and preflight ask the one question and agree: the gate is off"
    assert notes == []
    assert not os.path.exists(_store_path()), "off: the preview reads nothing and creates nothing"


# ---------------------------------------------------------- the gate on: fail-closed, an unreadable store is never an unpinned project

def test_a_missing_store_is_a_refusal_and_never_an_unpinned_project(review_server, D, monkeypatch, enforce):
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    probe_calls = []
    monkeypatch.setattr(D._basepin, "probe",
                        lambda root, pin, run=None: probe_calls.append((root, pin)) or _probe_result("match"))
    assert not os.path.exists(_store_path()), "this test's store does not exist yet (the autouse fixture never creates it)"
    answer, status = D._base_pin_preflight(PROJ)
    assert status == 409 and answer["gate"] == "basepin"
    assert "cannot be read" in answer["error"] and "guessed base" in answer["error"], answer
    assert probe_calls == [], "an unreadable store is not probed as a pin and not resolved as an unpinned project"
    assert len(notes) == 1 and notes[0][:2] == ("base pin REFUSED", PROJ), notes


def test_a_corrupt_store_is_a_refusal_even_though_a_last_good_read_existed(review_server, D, enforce):
    _good_store()
    with open(_store_path(), "w", encoding="utf-8") as handle:
        handle.write('{"base_pins')          # a torn write: the last good file must not answer the gate
    answer, status = D._base_pin_preflight(PROJ)
    assert status == 409 and answer["gate"] == "basepin" and "cannot be read" in answer["error"]


# ---------------------------------------------------------- a confirmed unpinned project keeps the legacy resolution

def test_a_confirmed_unpinned_project_runs_the_legacy_resolution_and_never_probes(review_server, D, monkeypatch, enforce):
    _good_store()
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    probe_calls = []
    monkeypatch.setattr(D._basepin, "probe",
                        lambda root, pin, run=None: probe_calls.append((root, pin)) or _probe_result("match"))
    assert D._base_pin_preflight(PROJ) is None
    assert probe_calls == [], "a confirmed-unpinned project is never probed: the legacy base resolution runs unchanged"
    assert len(notes) == 1 and "unpinned (revision 0)" in notes[0][2], notes


def test_an_unpinned_tombstone_is_not_a_pin_and_never_probes(review_server, D, monkeypatch, enforce):
    _good_store()
    bp = _bp()
    assert bp.pin(PROJ, "base", 0) == ("", 1)
    assert bp.unpin(PROJ, 1) == ("", 2)
    state, receipt = bp.read_pin(PROJ)
    assert state == bp.UNPINNED and receipt["revision"] == 2
    probe_calls = []
    monkeypatch.setattr(D._basepin, "probe",
                        lambda root, pin, run=None: probe_calls.append((root, pin)) or _probe_result("match"))
    assert D._base_pin_preflight(PROJ) is None, "the tombstone confirms the unpin; it is not a pin"
    assert probe_calls == []


def test_a_project_that_cannot_key_a_record_is_a_refusal_not_an_unpinned_project(review_server, D, monkeypatch, enforce):
    """The store's one keying rule (`settings.valid_project_key`, which its writer applies too): a name it refuses
    cannot hold a pin and cannot be written one either. With the gate on the state cannot be claimed, so the
    answer is a refusal - a key error is never read as an unpinned project, and the probe is never asked."""
    _good_store()
    probe_calls = []
    monkeypatch.setattr(D._basepin, "probe",
                        lambda root, pin, run=None: probe_calls.append((root, pin)) or _probe_result("match"))
    for name in ("", "with space"):
        state = D._base_pin_check(name)
        assert not state["ok"] and "cannot key" in state["why"], (name, state)
        answer, status = D._base_pin_preflight(name)
        assert status == 409 and answer["gate"] == "basepin" and "cannot key" in answer["error"], (name, answer)
    assert probe_calls == []


# ------------------------------------------------------------------ a pinned project: the fresh probe decides

def test_a_pinned_project_starts_only_when_the_fresh_probe_matches_and_takes_the_record_drop_in(review_server, D, monkeypatch, enforce):
    _good_store()
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    review_server.note_action = lambda *a: None
    calls = []
    monkeypatch.setattr(D._basepin, "probe",
                        lambda root, pin, run=None: calls.append((root, pin)) or _probe_result("match", commit="b" * 40))
    assert D._base_pin_preflight(PROJ) is None
    assert len(calls) == 1, "one fresh probe per dispatch, asked through the store's own record"
    root, pin = calls[0]
    assert root == os.path.join(review_server.PROJECTS_ROOT, PROJ), "the server's own tree, not a client's path"
    assert pin == {"project": PROJ, "branch": "base", "revision": 1}, "the store's record, drop-in, with no expected commit"


@pytest.mark.parametrize("reason", ["mismatch", "detached", "missing", "stale", "unavailable"])
def test_a_pinned_project_the_probe_does_not_confirm_is_refused_with_its_reason(review_server, D, monkeypatch, reason, enforce):
    _good_store()
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    words = "the %s words" % reason
    monkeypatch.setattr(D._basepin, "probe", lambda root, pin, run=None: _probe_result(reason, words=words))
    answer, status = D._base_pin_preflight(PROJ)
    assert status == 409 and answer["gate"] == "basepin", (reason, answer)
    assert reason in answer["error"] and words in answer["error"] and "back on base" in answer["error"], answer


def test_dispatch_task_returns_the_base_pin_refusal_unchanged(review_server, D, monkeypatch, enforce):
    _wire_preflight(review_server, monkeypatch, D)
    # the store is never created: the gate's real, fresh read answers UNREADABLE
    answer, status = D.dispatch_task("t1", PROJ)
    assert status == 409 and answer["gate"] == "basepin" and "cannot be read" in answer["error"], answer


def test_the_refusal_comes_before_the_hygiene_the_reset_and_the_room(review_server, D, monkeypatch, enforce):
    """The gate is asked before a room is cleaned, reset or created: with a pinned project the probe cannot confirm,
    even a finished room that left nothing is not deleted, a "from a clean base" reset does not run, no room is opened."""
    _good_store()
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    monkeypatch.setattr(D._basepin, "probe", lambda root, pin, run=None: _probe_result("mismatch"))
    _wire_preflight(review_server, monkeypatch, D, room={"status": "finished", "cid": "00000000-0000-0000-0000-000000000000"})
    deleted = []
    monkeypatch.setattr(D._canvas, "request", lambda *a, **k: deleted.append(a) or {})
    monkeypatch.setattr(D._worktrees, "room_left_nothing", lambda *a: True)   # the hygiene's own condition is met
    resets = []
    monkeypatch.setattr(D._worktrees, "reset_task_branch", lambda project, task: resets.append(task) or (True, "reset"))
    opened = []
    monkeypatch.setattr(D, "_open_room", lambda d: opened.append(1) or ("cid",))
    answer, status = D.dispatch_task("t1", PROJ, from_scratch=True)
    assert status == 409 and answer["gate"] == "basepin", answer
    assert deleted == [], "the finished room is not deleted past a base pin refusal"
    assert resets == [], "no from-a-clean-base reset past a base pin refusal"
    assert opened == [], "no room past a base pin refusal"


# ------------------------------------------------- the run-options preview: the same read-only question, before the click, no writes

def test_the_run_options_preview_shows_the_base_pin_gate_in_order_and_writes_nothing(review_server, D, monkeypatch, enforce):
    import rigcore.panel.rungates as G
    _wire_gates(review_server, monkeypatch, D)
    notes = []
    review_server.note_action = lambda *a: notes.append(a)
    _good_store()
    out = G.gates(PROJ, "t1")
    assert [g["gate"] for g in out] == list(G.GATES) == \
        ["paused", "task", "basepin", "hold", "ticked", "check", "room", "preflight"]
    assert [g for g in out if g["gate"] == "basepin"][0]["ok"] is True
    with open(_store_path(), "w", encoding="utf-8") as handle:
        handle.write('{"base_pins')
    out = G.gates(PROJ, "t1")
    base = [g for g in out if g["gate"] == "basepin"][0]
    assert base["ok"] is False and "cannot be read" in base["why"], base
    assert notes == [], "the preview notes nothing: it asks the read-only half, the dispatch writes the action line"
    with open(_store_path(), encoding="utf-8") as handle:
        assert handle.read() == '{"base_pins', "the preview writes nothing to the store"


def test_the_preview_refuses_a_missing_store_without_creating_one_and_offers_no_override(review_server, D, monkeypatch, enforce):
    import rigcore.panel.rungates as G
    _wire_gates(review_server, monkeypatch, D)
    assert not os.path.exists(_store_path())
    out = G.gates(PROJ, "t1")
    base = [g for g in out if g["gate"] == "basepin"][0]
    assert base["ok"] is False and "cannot be read" in base["why"], base
    assert not os.path.exists(_store_path()), "reading a missing store must not create one"
    assert G.override_of(base) == "", "no start-anyway past a base the policy cannot confirm"
    answer, status = D._base_pin_preflight(PROJ)
    assert status == 409 and G.override_of(answer) == ""


# ------------------------------------------------- the one test where the probe is real: the server's own `git -C`, in its own tree

def test_the_probe_reads_git_in_the_servers_own_process_on_the_projects_own_tree(review_server, D, enforce):
    """No probe stub: the gate's default runner is `git -C <PROJECTS_ROOT>/<project>` in this process - the server's
    execution context, the one a panel client does not have. The answer follows the checkout on every call."""
    _good_store()
    root = os.path.join(review_server.PROJECTS_ROOT, PROJ)
    os.makedirs(root)
    _git(root, "init", "-b", "base")
    with open(os.path.join(root, "file.txt"), "w", encoding="utf-8") as handle:
        handle.write("base\n")
    for args in (("-c", "user.name=basepin-test", "-c", "user.email=basepin@invalid", "add", "-A"),
                 ("-c", "user.name=basepin-test", "-c", "user.email=basepin@invalid", "commit", "-m", "the base")):
        _git(root, *args)
    assert _bp().pin(PROJ, "base", 0) == ("", 1)
    assert D._base_pin_preflight(PROJ) is None, "the checkout is the pinned base at its tip"
    _git(root, "checkout", "-q", "-b", "other")
    answer, status = D._base_pin_preflight(PROJ)
    assert status == 409 and answer["gate"] == "basepin" and "mismatch" in answer["error"], answer
    _git(root, "checkout", "-q", "base")
    assert D._base_pin_preflight(PROJ) is None, "a fresh read follows the checkout back; nothing is cached"
