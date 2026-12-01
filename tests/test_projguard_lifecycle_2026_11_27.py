"""The sync guard's pause lifecycle for the exact dedicated MEGA pair (design 2026-11-27 "Pause only the affected
project", workstream 2, slice 2): the host-side half of projguard, on top of the pure scope/ack checks.

Over an injected context the lifecycle persists its intent under the store's lock BEFORE it runs the existing
`mega-sync --pause/--enable <pair id>` command, re-observes the pair, and accepts a pause only on an explicit
paused observation of the same pair that the guard's own successful `--pause` produced: the backend's paused
state is an observation, not an ownership proof - the fake table behaves like the real MEGAcmd (measured
2026-11-27 from the app host's live read-only `mega-sync --help`: `--pause` "pauses (disables)"), so a pause
shows up as RUN_STATE Disabled, and a pair can be disabled before the guard ever touched it (a manual
`rig-projects megacmd pause` shares no lock or intent with the guard: a pre-existing or manually disabled pair
is an external pause, preserved and never lifted, and lifting it stays unwired until manual commands share
ownership arbitration). An interruption keeps the request standing: while the pair is still observed running,
a re-issue is convergent and re-establishes the proof; while the pair is already observed paused, a re-issue is
REFUSED - a `--pause` on a disabled pair answers rc 0 idempotently and an idempotent rc 0 is not proof of who
disabled it (a re-issue would launder a manual disable into guard ownership), so the unproven record stands as
it is, resume refused, until the owner abandons it. A command whose result is unknown stays "ambiguous" (a
Disabled on top of an ambiguous or missing result never authorizes a resume), a recreated pair is "changed" and
the old record moves nothing, and nothing auto-resumes - a resume is issued only by an explicit request_resume
and only for a pause the guard proved it owns with a clean `--pause` of exactly the observed pair id, and every
owned claim also requires the authoritative pair id on both the row and the record: a path alone is not
ownership, and a row that carries no id fails closed. The monitor path runs no command and writes no intent.

All backend I/O is injected (a fake pair table, a logged command runner); the intent store is the real filestore
on a tmp state folder - offline by construction: no live commands, no changes outside the tmp state.
"""
import importlib
import json
import os
import shutil
import sys

import pytest

import conftest

APP = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
ROOT = "/root/projects"          # a stand-in spelling of the projects root, never this rig's path

MEGA_UNIT = {"kind": "megacmd", "path": "/cloud/app", "mode": "bisync", "rig_owned": False, "inherit": False,
             "ignore_add": [], "ignore_remove": []}


@pytest.fixture
def hostlib(tmp_path, monkeypatch):
    """The app host's library stand-in plus the module under test (conftest's host_lib does not ship projguard yet)."""
    lib = conftest.host_lib(tmp_path)
    shutil.copyfile(os.path.join(APP, "projguard.py"), os.path.join(lib, "projguard.py"))
    monkeypatch.syspath_prepend(lib)
    for name in ("projlib", "projectsource", "rigconf", "secretmask", "projguard", "projjobs", "projstore"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    mod = importlib.import_module("projguard")
    monkeypatch.setattr(mod, "rigconf", None, raising=False)      # the tests pass view_roots in; no host config read
    return mod


def reg(units, projects=None):
    return {"units": units, "projects": projects or {}}


def pair(pid, key, run_state="Running", status="Synced", error="", local=None):
    return {"id": pid, "local": local or os.path.join(ROOT, key), "remote": "/cloud/%s" % key,
            "run_state": run_state, "status": status, "error": error}


def set_state(rows, pid, run_state, status=None):
    for row in rows:
        if row.get("id") == pid:
            row["run_state"] = run_state
            row["status"] = status if status is not None else run_state
            return row
    raise AssertionError("no row with id %r" % pid)


def snapshot(folder):
    """The bytes of every file under `folder`, by relative path: what "the monitor wrote nothing" checks against."""
    out = []
    if os.path.isdir(folder):
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames.sort()
            for name in sorted(filenames):
                path = os.path.join(dirpath, name)
                with open(path, "rb") as fh:
                    out.append((os.path.relpath(path, folder), fh.read()))
    return out


class FakeMega:
    """MEGAcmd as a function: a mutable pair table the reader sees, a logged command list, and per-verb results the
    tests set (a verb with no result set takes effect on the table). `die` is an exception raised when a verb runs
    (a crash between the persist and the command); `seen` is what the intent file held at the moment each command
    ran; `rows_provider` answers the reader instead of the table (MEGAcmd cannot say)."""

    def __init__(self, state, rows=None, intent_path=None, rows_provider=None):
        self.state = state
        self.rows = rows if rows is not None else [pair("id0", "app")]
        self.intent_path = intent_path
        self._provider = rows_provider
        self.log = []
        self.results = {}
        self.die = None
        self.seen = []

    def read_pairs(self):
        if self._provider is not None:
            return self._provider()
        return list(self.rows)

    def run(self, argv, timeout=None):
        self.log.append(list(argv))
        verb = argv[1]
        if verb in ("--pause", "--enable"):
            if self.intent_path and os.path.exists(self.intent_path):
                with open(self.intent_path, encoding="utf-8") as fh:
                    self.seen.append(json.load(fh))
            if self.die is not None:
                raise self.die
            if verb in self.results:
                return self.results[verb]
            for row in self.rows:
                if row.get("id") == argv[2]:
                    if verb == "--pause":
                        row["run_state"], row["status"] = "Disabled", "Disabled"   # as the real backend: --pause "pauses (disables)"
                    else:
                        row["run_state"], row["status"] = "Running", "Synced"
            return (0, "", "")
        return (2, "", "fake mega-sync: unknown verb %s" % verb)

    def ctx(self, g):
        return g.GuardCtx(self.read_pairs, self.run, self.state)


# ---------------------------------------------------------------------------------------------------- the monitor: read-only

def test_the_monitor_reports_the_pair_and_the_record_separately_and_changes_nothing(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    regd = reg({"app": MEGA_UNIT}, {"app-project": {"unit": "app"}})
    ctx = fake.ctx(g)
    before = snapshot(state)
    out = g.monitor(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is True and out["state"] == "would_pause" and out["reason"] is None
    assert out["pair"]["id"] == "id0" and out["pair"]["run_state"] == "Running"
    assert out["intent"] is None and out["command"] is None and out["rc"] is None
    assert fake.log == [] and snapshot(state) == before          # no command, no file, no byte changed
    # an externally disabled pair (a pre-existing disable, e.g. a manual --pause): reported as
    # external, still no command, still nothing written
    set_state(fake.rows, "id0", "Disabled")
    out = g.monitor(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "paused_external" and out["ok"] is True and fake.log == []
    assert snapshot(state) == before
    # a token outside the backend vocabulary is neither running nor paused: unknown, the raw token reported
    set_state(fake.rows, "id0", "Suspended")
    out = g.monitor(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "unknown" and out["ok"] is False
    assert out["pair"]["run_state"] == "Suspended" and fake.log == [] and snapshot(state) == before


def test_the_monitor_never_reissues_an_in_flight_resume(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    regd = reg({"app": MEGA_UNIT})
    ctx = fake.ctx(g)
    g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    fake.results["--enable"] = (124, "", "timed out")
    g.request_resume(ctx, regd, "app", view_roots=(ROOT,))       # in flight, ambiguous, pair still paused
    before_log = len(fake.log)
    before = snapshot(state)
    out = g.monitor(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "ambiguous" and out["intent"]["phase"] == "resume_requested"
    assert len(fake.log) == before_log and snapshot(state) == before   # the monitor re-observes, never re-runs


# ---------------------------------------------------------------------------------------------------- the pause: persist before command, recover

def test_the_intent_is_persisted_before_the_command_and_a_restart_keeps_the_pause(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state, intent_path=os.path.join(state, "guard", g.slug("app") + ".json"))
    fake.results["--pause"] = (0, "", "")                        # the command goes well, the row does not catch up
    regd = reg({"app": MEGA_UNIT})
    ctx = fake.ctx(g)
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert fake.log == [["mega-sync", "--pause", "id0"]]          # the existing command, nothing else
    assert out["state"] == "pause_requested" and out["ok"] is False and out["rc"] == 0
    assert fake.seen, "the command ran before the intent was persisted"
    assert fake.seen[0]["phase"] == "pause_requested" and fake.seen[0]["pair_id"] == "id0"
    # a restart: a new process (a new context) over the same state - the pause ownership is still there
    fake2 = FakeMega(state, rows=fake.rows)
    out2 = g.monitor(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out2["state"] == "pause_requested" and out2["intent"]["pair_id"] == "id0"
    # the row catches up: the explicit disabled observation of the same pair, on top of the
    # guard's own clean pause, is the acknowledgment
    set_state(fake.rows, "id0", "Disabled")
    out3 = g.monitor(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out3["state"] == "paused" and out3["ok"] is True
    # an explicit re-request of an acknowledged pause does not re-issue the command
    out4 = g.request_pause(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out4["state"] == "paused" and out4["ok"] is True and fake2.log == []


def test_a_crash_between_the_persist_and_the_command_is_recovered_by_a_reissue(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state, intent_path=os.path.join(state, "guard", g.slug("app") + ".json"))
    fake.die = KeyboardInterrupt                                 # the process dies inside the command
    regd = reg({"app": MEGA_UNIT})
    with pytest.raises(KeyboardInterrupt):
        g.request_pause(fake.ctx(g), regd, "app", view_roots=(ROOT,))
    path = os.path.join(state, "guard", g.slug("app") + ".json")
    with open(path, encoding="utf-8") as fh:
        intent = json.load(fh)
    assert intent["phase"] == "pause_requested" and intent["pair_id"] == "id0" and "last" not in intent
    # after the restart the request stands (the command may never have run): not "failed", not "ambiguous"
    fake2 = FakeMega(state, rows=fake.rows)
    out = g.monitor(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["state"] == "pause_requested"
    # the explicit request re-issues (a pause is convergent) and the explicit observation closes the cycle
    done = g.request_pause(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert fake2.log == [["mega-sync", "--pause", "id0"]]
    assert done["state"] == "paused" and done["ok"] is True
    assert done["intent"]["phase"] == "paused" and "acknowledged_at" in done["intent"]


def test_an_ambiguous_command_result_is_not_settled_by_the_disabled_state(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    fake.results["--pause"] = (124, "", "timed out after 90 s")
    regd = reg({"app": MEGA_UNIT})
    ctx = fake.ctx(g)
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "ambiguous" and out["ok"] is False and out["rc"] == 124
    # the pair still running: unknown stays unknown - not "failed", not "pause_requested"
    assert g.monitor(ctx, regd, "app", view_roots=(ROOT,))["state"] == "ambiguous"
    # the pair shows up disabled: the timeout's effect is unknown, and the disable may predate
    # the guard - the observation does NOT settle it: not "paused", not "failed"
    set_state(fake.rows, "id0", "Disabled")
    assert g.monitor(ctx, regd, "app", view_roots=(ROOT,))["state"] == "ambiguous"
    # the owner's explicit re-pause while the pair is already disabled is REFUSED: the runner
    # would answer rc 0 if called (a --pause on a disabled pair is idempotent), and an
    # idempotent rc 0 is not proof of who disabled it - no command goes out, no laundering
    del fake.results["--pause"]
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "unproven" and out["state"] == "ambiguous"
    assert fake.log == [["mega-sync", "--pause", "id0"]]
    # the record is preserved as it is: still the unproven request, and the resume is forbidden
    assert out["intent"]["phase"] == "pause_requested" and out["intent"]["last"]["ambiguous"]
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "unproven" and fake.log == [["mega-sync", "--pause", "id0"]]
    # the only way out: the owner abandons the record; the backend is not touched, and the
    # disabled pair stands as an external pause, preserved and never lifted
    out = g.abandon(ctx, regd, "app", note="unproven after timeout", view_roots=(ROOT,))
    assert out["ok"] is True and out["intent"]["phase"] == "abandoned"
    assert fake.rows[0]["run_state"] == "Disabled"
    assert g.monitor(ctx, regd, "app", view_roots=(ROOT,))["state"] == "paused_external"
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "external-pause" and fake.log == [["mega-sync", "--pause", "id0"]]
    # a definite failure is "failed", not "ambiguous" - and a disabled pair on top of a failed
    # command is still not the guard's pause
    fake2 = FakeMega(str(tmp_path / "state2"))
    fake2.results["--pause"] = (2, "", "mega-sync: unknown pair")
    out = g.request_pause(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["state"] == "failed" and out["rc"] == 2 and out["ok"] is False
    set_state(fake2.rows, "id0", "Disabled")
    assert g.monitor(fake2.ctx(g), regd, "app", view_roots=(ROOT,))["state"] == "failed"


def test_a_crash_followed_by_a_disabled_pair_never_authorizes_a_resume(hostlib, tmp_path):
    g = hostlib
    regd = reg({"app": MEGA_UNIT})
    # a crash between the persist and the command leaves a request and no result
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    fake.die = KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        g.request_pause(fake.ctx(g), regd, "app", view_roots=(ROOT,))
    # the pair is observed disabled: the dead command may have taken effect, or the disable
    # predates the guard (a manual --pause) - the guard cannot tell which, and the disabled
    # state is not proof of the guard's pause
    set_state(fake.rows, "id0", "Disabled")
    fake2 = FakeMega(state, rows=fake.rows)
    out = g.monitor(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["state"] == "ambiguous" and out["intent"]["phase"] == "pause_requested"
    assert g.pause_ownership(out["intent"], out["pair"]) == "unproven"
    # the explicit resume is refused: no --enable goes out for a pause the guard did not prove
    out = g.request_resume(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "unproven" and fake2.log == []
    assert "not proven" in out["note"]
    # the owner's explicit re-pause is refused the same way: the pair is already disabled, and
    # an idempotent rc 0 from a --pause on a disabled pair is not proof of who disabled it -
    # the runner would answer 0 if called, but no command goes out and the record stands
    out = g.request_pause(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "unproven" and out["state"] == "ambiguous"
    assert fake2.log == [] and out["intent"]["phase"] == "pause_requested"
    assert "not proven" in out["note"]
    # the owner abandons: the record is dropped, the backend is not touched, the disable stands
    out = g.abandon(fake2.ctx(g), regd, "app", note="unproven after crash", view_roots=(ROOT,))
    assert out["ok"] is True and out["intent"]["phase"] == "abandoned" and fake2.log == []
    assert fake2.rows[0]["run_state"] == "Disabled"
    # the disabled pair now stands as an external pause: preserved, never lifted by this guard
    assert g.monitor(fake2.ctx(g), regd, "app", view_roots=(ROOT,))["state"] == "paused_external"
    out = g.request_resume(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "external-pause" and fake2.log == []


def test_a_row_without_its_authoritative_id_fails_closed_for_ownership(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    regd = reg({"app": MEGA_UNIT})
    done = g.request_pause(fake.ctx(g), regd, "app", view_roots=(ROOT,))
    assert done["state"] == "paused" and done["ok"] is True
    # the row loses its id (the backend cannot say): the local path still matches and the own
    # pause is clean on file, but a path alone is not ownership - no owned claim, no resume
    row = dict(fake.rows[0])
    row.pop("id")
    fake2 = FakeMega(state, rows=[row])
    out = g.monitor(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["state"] == "ambiguous"                                    # not "paused"
    assert g.pause_ownership(out["intent"], out["pair"]) == "unproven"
    out = g.request_resume(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "no-pair-id" and out["state"] == "unknown"
    assert fake2.log == []                                                # no --enable for an unidentified pair
    # the id comes back: the same clean pause is acknowledged again, still no command involved
    row["id"] = "id0"
    fake3 = FakeMega(state, rows=[row])
    out = g.monitor(fake3.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["state"] == "paused" and out["ok"] is True and fake3.log == []


# ---------------------------------------------------------------------------------------------------- external pauses are preserved

def test_a_preexisting_or_manual_disabled_pair_is_external_preserved_and_never_touched(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    # disabled before the guard ever touched it: a pre-existing disable, or what a manual
    # `rig-projects megacmd pause` leaves behind (the manual command shares no lock or intent
    # with the guard, so the guard can never know better)
    fake = FakeMega(state, rows=[pair("id0", "app", run_state="Disabled", status="Disabled")])
    regd = reg({"app": MEGA_UNIT})
    ctx = fake.ctx(g)
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "external-pause" and out["state"] == "paused_external"
    assert fake.log == [] and not os.path.exists(os.path.join(state, "guard", g.slug("app") + ".json"))   # no command, no record made
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "external-pause"
    assert fake.log == [] and fake.rows[0]["run_state"] == "Disabled"         # an external pause is never lifted
    assert g.monitor(ctx, regd, "app", view_roots=(ROOT,))["state"] == "paused_external"


def test_a_pause_that_appears_after_a_completed_resume_is_someone_elses(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    regd = reg({"app": MEGA_UNIT})
    ctx = fake.ctx(g)
    assert g.request_pause(ctx, regd, "app", view_roots=(ROOT,))["state"] == "paused"
    assert g.request_resume(ctx, regd, "app", view_roots=(ROOT,))["state"] == "resumed"
    assert fake.rows[0]["run_state"] == "Running"
    # somebody disables the pair again by hand: after the completed resume it is not the
    # guard's any more
    set_state(fake.rows, "id0", "Disabled")
    before = len(fake.log)
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "external-pause" and len(fake.log) == before
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "external-pause" and len(fake.log) == before
    assert g.monitor(ctx, regd, "app", view_roots=(ROOT,))["state"] == "paused_external"


# ---------------------------------------------------------------------------------------------------- the guarded resume

def test_a_pause_the_guard_owns_is_resumed_only_on_the_ownership_proof(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    regd = reg({"app": MEGA_UNIT})
    ctx = fake.ctx(g)
    # nothing to resume before there is a pause of our own: refused, no command
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "no-ownership" and out["state"] == "would_pause"
    assert fake.log == []
    # the full cycle: pause, acknowledged, then the explicit resume
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "paused" and out["ok"] is True
    assert fake.log == [["mega-sync", "--pause", "id0"]]
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "resumed" and out["ok"] is True and out["rc"] == 0
    assert fake.log[-1] == ["mega-sync", "--enable", "id0"] and fake.rows[0]["run_state"] == "Running"
    assert out["intent"]["phase"] == "resumed" and "resumed_at" in out["intent"]
    # the cycle is over: a further resume has no ownership, and no command goes out
    before = len(fake.log)
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "no-ownership" and len(fake.log) == before
    # the monitor never resumes: a fresh owned pause stays paused under monitoring
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "paused"
    assert g.monitor(ctx, regd, "app", view_roots=(ROOT,))["state"] == "paused"
    assert len(fake.log) == before + 1                                # the new pause only, no resume


def test_a_failed_resume_keeps_the_pause_and_can_be_asked_again(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    regd = reg({"app": MEGA_UNIT})
    ctx = fake.ctx(g)
    g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    fake.results["--enable"] = (2, "", "mega-sync: pair is busy")
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "failed" and out["ok"] is False and out["rc"] == 2
    # the disable is still in effect and still ours: the monitor says so, and nothing auto-resumes
    assert fake.rows[0]["run_state"] == "Disabled"
    assert g.monitor(ctx, regd, "app", view_roots=(ROOT,))["state"] == "failed"
    # the owner asks again (a definite failure is re-issued): this time it goes well
    del fake.results["--enable"]
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "resumed" and out["ok"] is True and fake.rows[0]["run_state"] == "Running"


def test_a_released_pause_is_not_auto_resumed_and_a_new_cycle_can_start(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    regd = reg({"app": MEGA_UNIT})
    ctx = fake.ctx(g)
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "paused"
    # the owner lifts the pause by hand: the guard sees "released" and does nothing about it
    set_state(fake.rows, "id0", "Running")
    before = len(fake.log)
    out = g.monitor(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "released" and len(fake.log) == before
    # an explicit resume of a released pause needs no command: the pair is already observed running
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "resumed" and out["ok"] is True and len(fake.log) == before
    assert out["command"] is None and "already running" in out["note"]
    # a new mismatch pauses again: a fresh cycle on the same pair
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "paused" and out["ok"] is True
    assert fake.log[-1] == ["mega-sync", "--pause", "id0"]


# ---------------------------------------------------------------------------------------------------- a changed pair is moved by nothing

def test_a_recreated_pair_is_changed_and_the_old_record_moves_nothing(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    regd = reg({"app": MEGA_UNIT})
    ctx = fake.ctx(g)
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "paused"
    # the pair is recreated under the unit: a new id at the same path
    fake.rows[0]["id"] = "id1"
    fake.rows[0]["run_state"], fake.rows[0]["status"] = "Running", "Synced"
    assert g.monitor(ctx, regd, "app", view_roots=(ROOT,))["state"] == "changed"
    # the old record neither lifts nor pauses the new pair
    before = len(fake.log)
    out = g.request_resume(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "changed-pair" and out["state"] == "changed"
    assert len(fake.log) == before
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "changed-pair" and out["state"] == "changed"
    assert len(fake.log) == before
    # the owner's explicit call drops the record (the backend is not touched); the new pair starts fresh
    out = g.abandon(ctx, regd, "app", note="pair recreated", view_roots=(ROOT,))
    assert out["ok"] is True and len(fake.log) == before
    assert out["intent"]["phase"] == "abandoned" and out["intent"]["abandon_note"] == "pair recreated"
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["ok"] is True and out["state"] == "paused"
    assert fake.log[-1] == ["mega-sync", "--pause", "id1"]
    assert out["intent"]["pair_id"] == "id1"
    # abandoning with no record is a quiet no-op
    fake2 = FakeMega(str(tmp_path / "state2"))
    out = g.abandon(fake2.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["ok"] is True and out["intent"] is None and "no guard record" in out["note"]
    assert fake2.log == [] and not os.path.exists(os.path.join(str(tmp_path / "state2"), "guard", g.slug("app") + ".json"))


# ---------------------------------------------------------------------------------------------------- the mutation boundary

def test_the_scope_is_rechecked_at_the_mutation_boundary(hostlib, tmp_path):
    g = hostlib
    regd = reg({"app": MEGA_UNIT}, {"p-one": {"unit": "app"}, "p-two": {"unit": "app"}})
    fake = FakeMega(str(tmp_path / "state"))
    out = g.request_pause(fake.ctx(g), regd, "app", view_roots=(ROOT,))
    assert out["ok"] is False and out["reason"] == "shared-pair" and out["state"] == "unsupported"
    assert fake.log == [] and not os.path.exists(os.path.join(str(tmp_path / "state"), "guard", g.slug("app") + ".json"))
    fake2 = FakeMega(str(tmp_path / "state2"), rows_provider=lambda: None)   # MEGAcmd cannot say
    out = g.request_pause(fake2.ctx(g), reg({"app": MEGA_UNIT}), "app", view_roots=(ROOT,))
    assert out["reason"] == "pairs-unavailable" and fake2.log == []
    fake3 = FakeMega(str(tmp_path / "state3"))
    out = g.request_pause(fake3.ctx(g), reg({"app": MEGA_UNIT}), "nothing", view_roots=(ROOT,))
    assert out["reason"] == "unknown-unit" and fake3.log == []


def test_one_operation_at_a_time_per_scope(hostlib, tmp_path):
    g = hostlib
    state = str(tmp_path / "state")
    fake = FakeMega(state)
    regd = reg({"app": MEGA_UNIT})
    ctx = fake.ctx(g)
    import filestore
    os.makedirs(os.path.join(state, "guard"), exist_ok=True)      # the lock file's folder, as the lifecycle's own lock makes it
    lock = filestore.try_lock(ctx.run_lock_path("app"))
    assert lock is not None
    try:
        out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
        assert out["ok"] is False and out["reason"] == "busy" and out["state"] == "unknown"
        assert g.request_resume(ctx, regd, "app", view_roots=(ROOT,))["reason"] == "busy"
        assert g.abandon(ctx, regd, "app", view_roots=(ROOT,))["reason"] == "busy"
        assert fake.log == []
    finally:
        lock.close()
    out = g.request_pause(ctx, regd, "app", view_roots=(ROOT,))
    assert out["state"] == "paused" and fake.log == [["mega-sync", "--pause", "id0"]]


# ---------------------------------------------------------------------------------------------------- the conventions the module leans on

def test_the_slug_follows_the_jobs_file_naming_convention(hostlib):
    g = hostlib
    import projjobs
    for key in ("app", "app/sub", "a.b_c-d", "x" * 60):
        assert g.slug(key) == projjobs.slug(key), key
        assert g.slug(key).count("-") >= 1 and len(g.slug(key)) <= 48


def test_the_lifecycle_vocabulary_is_the_designs_own_words(hostlib):
    g = hostlib
    # "show health in Studio" / "pause only the affected project": would pause, pause requested, paused
    # (acknowledged per backend), failed, unsupported, unknown - the design's report words, underscored
    assert {"would_pause", "pause_requested", "paused", "failed", "unsupported", "unknown"} <= set(g.LIFECYCLE_STATES)
    assert "pause-requested" not in g.LIFECYCLE_STATES and "would-pause" not in g.LIFECYCLE_STATES
    assert g.PHASES == ("pause_requested", "paused", "resume_requested", "resumed", "abandoned")
    assert all(isinstance(reason, str) and reason for reason in g.LIFECYCLE_REASONS)
    # the pure fold, directly: the paused observation of the same id plus the guard's own clean
    # --pause is the only "paused"; the observation alone (Disabled) proves nothing
    disabled = pair("id0", "app", run_state="Disabled", status="Disabled")
    running = pair("id0", "app")
    intent = {"pair_id": "id0", "local": running["local"], "phase": "pause_requested"}
    clean = dict(intent, last={"argv": ["mega-sync", "--pause", "id0"], "rc": 0, "ambiguous": False})
    assert g.classify_lifecycle(clean, disabled) == "paused"
    assert g.classify_lifecycle(intent, disabled) == "ambiguous"          # no clean own pause: not owned
    assert g.classify_lifecycle(intent, running) == "pause_requested"
    assert g.classify_lifecycle(None, disabled) == "paused_external"      # a pre-existing disable is external
    assert g.classify_lifecycle(None, running) == "would_pause"
    assert g.classify_lifecycle(intent, pair("id1", "app")) == "changed"
    assert g.classify_lifecycle(None, pair("id0", "app", run_state="Suspended")) == "unknown"
    assert g.pair_is_paused(disabled) is True and g.pair_is_running(disabled) is False
    assert g.pause_ownership(clean, disabled) == "owned"
    assert g.pause_ownership(intent, disabled) == "unproven"              # a live intent, no clean result
    assert g.pause_ownership(None, disabled) == "external"
    assert g.pause_ownership(intent, pair("id1", "app", run_state="Disabled")) == "changed"
    assert g.resume_gate(clean, disabled) == (True, "")                   # the clean own pause is the proof
    assert g.resume_gate(intent, disabled) == (False, "unproven")         # Disabled alone never authorizes a resume
    assert g.resume_gate(intent, running) == (True, "already_running")
    assert g.resume_gate(None, disabled)[0] is False
    assert "unproven" in g.LIFECYCLE_REASONS
    # the authoritative id: a path alone is not ownership - a row that carries no id (the
    # backend cannot say), or one that conflicts with the record, does not name the pair the
    # record named, however clean the own pause
    disabled_noid = dict(disabled)
    disabled_noid.pop("id")
    running_noid = dict(running)
    running_noid.pop("id")
    assert g._authoritative_id(clean, disabled) == "id0"
    assert g._authoritative_id(clean, disabled_noid) is None              # the row carries no id
    assert g._authoritative_id(clean, pair("id9", "app")) is None         # conflicting ids
    assert g.pause_ownership(clean, disabled_noid) == "unproven"          # not "owned" on a path alone
    assert g.resume_gate(clean, disabled_noid) == (False, "no-pair-id")
    assert g.resume_gate(clean, running_noid) == (False, "no-pair-id")
    assert g.classify_lifecycle(clean, disabled_noid) == "ambiguous"      # not "paused"
    assert g.classify_lifecycle(dict(intent, phase="paused"), running_noid) == "unknown"   # not "released"
    assert g.classify_lifecycle(dict(intent, phase="paused"), running) == "released"
    assert g.classify_lifecycle(dict(intent, phase="resumed"), running_noid) == "unknown"   # not "resumed"
    assert g.classify_lifecycle(dict(intent, phase="resumed"), running) == "resumed"
