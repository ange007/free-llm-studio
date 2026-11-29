"""projautopause (rig-projects autopause): the sync guard's host trigger (design 2026-11-27, "Pause only the
affected project", workstream 2's host half). What each group catches if it regresses:

  * the guard's scope at the boundary (`plan`): the endpoint delegates the isolation word to the EXISTING guard -
    a shared or nested pair, an ambiguous pair, a missing pair, a rig-owned or foreign unit is refused with the
    guard's own code, and a single isolated rclone or megacmd unit is the only one that is pausable;
  * the panel-led enforcement endpoint (`enforce`, the door's `autopause enforce` verb): shape and age, the
    SINGLE-USE per project+unit id (a byte-identical retry replays the recorded answer - one pause, never two; a
    reuse for a different unit/revision/issuance is `id-reuse`; a different id whose revision the host already
    passed is `stale-revision`), the exact root, the ref mismatch, the DURABLE pending authorization its fence and
    its branch-change CAS carry (a late, duplicate or crashed delivery AFTER the checkout moved is `branch-moved`,
    never re-paused; two units of one project keep independent records), then the guard's own pause - the one
    mutation door;
  * the source invariants: no resume wiring anywhere, no private write of its own, no new "when" clock;
  * the door: `autopause` is CLI-only - the forced command's handle refuses it, and the `autopause enforce` verb
    is deliberately UNWIRED until the panel's producer side is built and re-reviewed.

  DESCOPED (2026-11-28, the removed host-trigger prototype): the panel is now the sole authority and `enforce`
  revalidates in-process, so the host kept no rollout policy of its own. The pure decision (`decide`), the
  mutation boundary (`boundary`), the pause dispatch (`pause_one`), the bounded host pass (`tick`), the rollout
  policy accessors (`set_policy`/`read_policy`/`status`) and the CLI `autopause tick`/`status` verbs were a
  second authority and are removed. Their tests are kept below and SKIP with this reason - nothing is deleted or
  weakened - while the door still refuses the verb outright (`test_the_door_refuses_the_autopause_verb`).

In process on a scratch tree with the real host files (conftest's host_lib + projguard + the trigger); the
subprocess group runs the real script. Nothing touches a host, a backend or a disk outside the scratch tree.
"""
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import pytest

import conftest

APP = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
SCRIPT = os.path.join(APP, "rig-projects")
ROOT = "/root/projects"             # a stand-in spelling of the projects root, never this rig's path
HEX40 = "0" * 40

FILES = ("projlib.py", "projectsource.py", "rigconf.py", "secretmask.py", "filestore.py", "envfile.py",
         "projaccess.py", "projbackup.py", "projstore.py", "projjobs.py", "projwebdav.py", "projbranch.py",
         "projguard.py", "projautopause.py")
NAMES = ("projlib", "projectsource", "rigconf", "secretmask", "filestore", "envfile", "projaccess",
         "projbackup", "projstore", "projjobs", "projwebdav", "projbranch", "projguard", "projautopause")

MEGA_UNIT = {"kind": "megacmd", "path": "/cloud/app", "mode": "bisync", "rig_owned": False,
             "inherit": False, "ignore_add": [], "ignore_remove": []}
RCLONE_UNIT = {"kind": "rclone", "remote": "drive", "path": "work/app", "mode": "pull", "every": "manual",
               "inherit": False, "ignore_add": [], "ignore_remove": []}
REG = {"units": {"app": MEGA_UNIT}, "projects": {"app": {"unit": "app", "source": {"kind": "git"}}}}


@pytest.fixture
def hostlib(tmp_path, monkeypatch):
    """The app host's library stand-in (conftest's host_lib, which does not ship projguard or the trigger yet)
    plus the modules under test, imported fresh in-process: every bare-name collaborator is the real file."""
    lib = conftest.host_lib(tmp_path)
    for name in FILES:
        if not os.path.exists(os.path.join(lib, name)):
            shutil.copyfile(os.path.join(APP, name), os.path.join(lib, name))
    monkeypatch.syspath_prepend(lib)
    for name in NAMES:
        monkeypatch.delitem(sys.modules, name, raising=False)
    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    monkeypatch.setenv("RIG_PROJECTS_STATE", str(state))
    monkeypatch.setenv("APP_HOST_PROJECTS_ROOT", ROOT)
    monkeypatch.setenv("RIG_SYNC_COPY", str(tmp_path / "copy.json"))
    monkeypatch.setenv("RIG_SYNC_DATA", str(tmp_path / "data"))
    monkeypatch.delenv("RIG_MEGA_SYNC", raising=False)
    return {"mod": importlib.import_module("projautopause"), "lib": lib, "state": str(state),
            "copy": str(tmp_path / "copy.json"), "data": str(tmp_path / "data")}


def regd(units, projects=None):
    return {"units": units, "projects": projects or {}}


def pair(pid, key, run_state="Running", status="Synced", local=None):
    return {"id": pid, "local": local or os.path.join(ROOT, key), "remote": "/cloud/%s" % key,
            "run_state": run_state, "status": status, "error": ""}


def obs(project, reason, branch, revision, at, **extra):
    row = {"project": project, "reason": reason, "head_branch": branch, "revision": revision, "at": at}
    row.update(extra)
    return row


def snapshot(folder):
    """The bytes of every file under `folder`, by relative path: what "the pass wrote nothing" checks against."""
    out = []
    if os.path.isdir(folder):
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames.sort()
            for name in sorted(filenames):
                path = os.path.join(dirpath, name)
                with open(path, "rb") as fh:
                    out.append((os.path.relpath(path, folder), fh.read()))
    return out


def write_state(state, name, value):
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, name), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(value, indent=1, sort_keys=True) + "\n")


# ---- the pure decision: the one reading that may propose, and the allowlist rung -------------------------

@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): decide was the host mirror of the panel's decision; the panel is now the sole authority and enforce revalidates in-process")
def test_no_pin_and_no_usable_pin_are_never_proposed(hostlib):
    g = hostlib["mod"]
    for pin, why in ((None, "unreadable-pin"), ({}, "unpinned"),
                     ({"branch": "", "revision": 3}, "malformed-pin"),
                     ({"branch": "main", "revision": "7"}, "malformed-pin"),
                     ({"branch": "main"}, "malformed-pin")):
        out = g.decide("app", obs("app", "mismatch", "hotfix", 3, 1000.0), pin, REG, mode="enforce", pilot=True, now=1000.0)
        assert out["confirmed_mismatch"] is False and out["proposes_pause"] is False, (pin, out)
        assert out["why"] == why, (pin, out)


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): decide was the host mirror of the panel's decision; the panel is now the sole authority and enforce revalidates in-process")
def test_a_missing_or_stale_or_malformed_observation_proposes_nothing(hostlib):
    g = hostlib["mod"]
    pin = {"branch": "main", "revision": 7}
    for value, why in ((None, "missing-observation"),
                       (obs("app", "mismatch", "hotfix", 7, 100.0), "stale-observation"),
                       (obs("other", "mismatch", "hotfix", 7, 900.0), "project-mismatch"),
                       (obs("app", "weird", "hotfix", 7, 900.0), "malformed-observation"),
                       (obs("app", "mismatch", None, 7, 900.0), "malformed-observation"),
                       (obs("app", "mismatch", "hotfix", None, 900.0), "malformed-observation"),
                       (obs("app", "mismatch", "hotfix", 7, 1301.0), "malformed-observation")):
        out = g.decide("app", value, pin, REG, mode="enforce", pilot=True, now=1000.0)
        assert out["confirmed_mismatch"] is False and out["proposes_pause"] is False, (value, out)
        assert out["why"] == why, (value, out)


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): decide was the host mirror of the panel's decision; the panel is now the sole authority and enforce revalidates in-process")
def test_a_fresh_confirmed_mismatch_is_would_pause_in_monitor_and_only_paused_in_enforce(hostlib):
    g = hostlib["mod"]
    pin = {"branch": "main", "revision": 7}
    row = obs("app", "mismatch", "hotfix", 7, 900.0)
    mon = g.decide("app", row, pin, REG, mode="monitor", now=1000.0)
    assert mon["confirmed_mismatch"] is True and mon["word"] == "would_pause" and mon["proposes_pause"] is False
    assert mon["backends"] == [{"unit": "app", "kind": "megacmd", "state": "would_pause", "reason": None}]
    # the exact `enforce`, but the project is not on the pilot allowlist: the host's own rung, still no pause
    off = g.decide("app", row, pin, REG, mode="enforce", pilot=False, now=1000.0)
    assert off["word"] == "would_pause" and off["proposes_pause"] is False
    on = g.decide("app", row, pin, REG, mode="enforce", pilot=True, now=1000.0)
    assert on["word"] == "pause_requested" and on["proposes_pause"] is True and on["why"] == "confirmed-mismatch"


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): decide was the host mirror of the panel's decision; the panel is now the sole authority and enforce revalidates in-process")
def test_the_ladder_refuses_a_not_mismatch_and_a_moved_revision(hostlib):
    g = hostlib["mod"]
    pin = {"branch": "main", "revision": 7}
    out = g.decide("app", obs("app", "match", "main", 7, 900.0), pin, REG, mode="enforce", pilot=True, now=1000.0)
    assert out["why"] == "not-mismatch" and out["proposes_pause"] is False
    out = g.decide("app", obs("app", "stale", "main", 7, 900.0), pin, REG, mode="enforce", pilot=True, now=1000.0)
    assert out["why"] == "not-mismatch"
    # a mismatch against the OLD revision (the pin moved after the observation): not against THIS policy
    out = g.decide("app", obs("app", "mismatch", "hotfix", 6, 900.0), pin, REG, mode="enforce", pilot=True, now=1000.0)
    assert out["why"] == "revision-mismatch" and out["proposes_pause"] is False
    # a mismatch that names the pin's own branch is no DIFFERENT named branch
    out = g.decide("app", obs("app", "mismatch", "main", 7, 900.0), pin, REG, mode="enforce", pilot=True, now=1000.0)
    assert out["why"] == "not-mismatch"


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): decide was the host mirror of the panel's decision; the panel is now the sole authority and enforce revalidates in-process")
def test_the_registry_rungs_refuse_shared_nested_rig_owned_and_foreign_backends(hostlib):
    g = hostlib["mod"]
    pin = {"branch": "main", "revision": 7}
    row = obs("app", "mismatch", "hotfix", 7, 900.0)
    # two projects on one unit: a shared pair, never touched in isolation
    r = regd({"app": MEGA_UNIT}, {"app": {"unit": "app"}, "other": {"unit": "app"}})
    out = g.decide("app", row, pin, r, mode="enforce", pilot=True, now=1000.0)
    assert out["proposes_pause"] is False and out["backends"] == [{"unit": "app", "kind": "megacmd",
                                                                  "state": "unsupported", "reason": "shared-pair"}]
    # a rig-owned unit, a foreign backend, an unknown unit: the guard's own codes
    r = regd({"app": dict(MEGA_UNIT, rig_owned=True)}, {"app": {"unit": "app"}})
    out = g.decide("app", row, pin, r, mode="enforce", pilot=True, now=1000.0)
    assert out["backends"][0]["reason"] == "rig-owned" and out["proposes_pause"] is False
    r = regd({"app": dict(MEGA_UNIT, kind="ftp")}, {"app": {"unit": "app"}})
    out = g.decide("app", row, pin, r, mode="enforce", pilot=True, now=1000.0)
    assert out["backends"][0]["reason"] == "unknown-backend" and out["proposes_pause"] is False
    r = regd({"app": MEGA_UNIT}, {"app": {"unit": "ghost"}})
    out = g.decide("app", row, pin, r, mode="enforce", pilot=True, now=1000.0)
    assert out["backends"] == [] and out["proposes_pause"] is False
    # a project nested in a container unit shares it with its siblings: shared-pair, not a global pause
    r = regd({"libs": dict(MEGA_UNIT, path="/cloud/libs")}, {"libs/app": {"unit": "libs"}, "libs/b": {"unit": "libs"}})
    out = g.decide("libs/app", row, pin, r, mode="enforce", pilot=True, now=1000.0)
    assert out["proposes_pause"] is False and all(b["reason"] == "shared-pair" for b in out["backends"])


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): decide was the host mirror of the panel's decision; the panel is now the sole authority and enforce revalidates in-process")
def test_a_rclone_project_names_its_rclone_backend(hostlib):
    g = hostlib["mod"]
    pin = {"branch": "main", "revision": 7}
    r = regd({"app": RCLONE_UNIT}, {"app": {"unit": "app"}})
    out = g.decide("app", obs("app", "mismatch", "hotfix", 7, 900.0), pin, r, mode="enforce", pilot=True, now=1000.0)
    assert out["proposes_pause"] is True and out["backends"] == [{"unit": "app", "kind": "rclone",
                                                                 "state": "pause_requested", "reason": None}]


# ---- the guard's scope at the boundary: the guards' own word, delegated ----------------------------------

def test_the_guard_scope_refuses_shared_ambiguous_missing_and_rig_owned(hostlib):
    g = hostlib["mod"]
    # an isolated megacmd unit: its one pair, pausable, with the guard's own word
    out = g.plan(REG, "app", rows=[pair("id1", "app")], view_roots=(ROOT,))
    assert out == [{"unit": "app", "backend": "megacmd", "state": "pausable", "reason": None,
                    "pair": pair("id1", "app"), "projects": ["app"]}]
    # two projects on one unit: the guard's own shared-pair word
    shared = regd({"app": MEGA_UNIT}, {"app": {"unit": "app"}, "other": {"unit": "app"}})
    out = g.plan(shared, "app", rows=[pair("id1", "app")], view_roots=(ROOT,))
    assert out[0]["state"] == "unsupported" and out[0]["reason"] == "shared-pair"
    # two pairs on the unit's local: an ambiguous mapping, never a choice
    amb = g.plan(REG, "app", rows=[pair("a", "app"), pair("b", "app")], view_roots=(ROOT,))
    assert amb[0]["state"] == "unsupported" and amb[0]["reason"] == "ambiguous-pair"
    # no pair row at all: missing, never guessed
    assert g.plan(REG, "app", rows=[], view_roots=(ROOT,))[0]["reason"] == "missing-pair"
    # no pair observation to hand over: unavailable, never guessed
    assert g.plan(REG, "app", rows=None, view_roots=(ROOT,))[0]["reason"] == "pairs-unavailable"
    # a unit the registry does not hold is no candidate at all: nothing is planned, nothing guessed
    assert g.plan(regd({"other": MEGA_UNIT}, {"app": {"unit": "ghost"}}), "app",
                  rows=[], view_roots=(ROOT,)) == []
    # a rig-owned unit: the guard's own code
    assert g.plan(regd({"app": dict(MEGA_UNIT, rig_owned=True)}, {"app": {"unit": "app"}}), "app",
                  rows=[pair("id1", "app")], view_roots=(ROOT,))[0]["reason"] == "rig-owned"
    # an isolated rclone unit: pausable, its pair is none (the guard's word)
    r = g.plan(regd({"app": RCLONE_UNIT}, {"app": {"unit": "app"}}), "app", rows=None, view_roots=(ROOT,))
    assert r == [{"unit": "app", "backend": "rclone", "state": "pausable", "reason": None,
                  "pair": None, "projects": ["app"]}]


# ---- the mutation boundary: the fresh trusted checkout + the same policy revision ------------------------

def _reader(pin):
    def read(project):
        return pin
    return read


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): boundary's revalidation now lives inside the enforce endpoint - a fresh probe of the verified checkout against the same policy revision, under the per-project+unit lock")
def test_the_boundary_refuses_without_an_authoritative_pin_reader(hostlib):
    g = hostlib["mod"]
    out = g.boundary("app", obs("app", "mismatch", "hotfix", 7, 900.0))
    assert out["ok"] is False and out["reason"] == "no-authoritative-pin"
    assert out["branch"] is None and out["pin_revision"] is None


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): boundary's revalidation now lives inside the enforce endpoint - a fresh probe of the verified checkout against the same policy revision, under the per-project+unit lock")
def test_the_boundary_refuses_a_moved_or_unpinned_or_malformed_pin(hostlib):
    g = hostlib["mod"]
    row = obs("app", "mismatch", "hotfix", 7, 900.0)
    assert g.boundary("app", row, pin_reader=_reader(None))["reason"] == "pin-unavailable"
    assert g.boundary("app", row, pin_reader=_reader({}))["reason"] == "pin-unavailable"
    assert g.boundary("app", row, pin_reader=_reader({"branch": "main", "revision": "7"}))["reason"] == "pin-malformed"
    # the observation names a revision the authoritative pin no longer carries: the policy moved
    assert g.boundary("app", row, pin_reader=_reader({"branch": "main", "revision": 8}),
                      probe=lambda tree, root, pin, runner=None: {"reason": "mismatch", "head_branch": "hotfix"})["reason"] == "revision-changed"


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): boundary's revalidation now lives inside the enforce endpoint - a fresh probe of the verified checkout against the same policy revision, under the per-project+unit lock")
def test_the_boundary_reverifies_the_checkout_and_refuses_a_checkout_that_is_not_the_mismatch(hostlib):
    g = hostlib["mod"]
    row = obs("app", "mismatch", "hotfix", 7, 900.0)
    pin = {"branch": "main", "revision": 7}
    calls = []
    def probe(tree, root, pin_, runner=None):
        calls.append(tree)
        return {"reason": "match", "head_branch": "main"}
    out = g.boundary("app", row, pin_reader=_reader(pin), root=ROOT, probe=probe)
    out2 = g.boundary("app", row, pin_reader=_reader(pin), root=ROOT,
                      probe=lambda tree, root, pin_, runner=None: None)
    assert calls == [os.path.join(ROOT, "app")], "the re-verification is on this host's own path, under the root"
    assert out["ok"] is False and out["reason"] == "no-longer-mismatch"
    assert out2["ok"] is False and out2["reason"] == "checkout-unverified"


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): boundary's revalidation now lives inside the enforce endpoint - a fresh probe of the verified checkout against the same policy revision, under the per-project+unit lock")
def test_the_boundary_holds_only_for_a_fresh_mismatch_against_the_same_revision(hostlib):
    g = hostlib["mod"]
    row = obs("app", "mismatch", "hotfix", 7, 900.0)
    pin = {"branch": "main", "revision": 7}
    out = g.boundary("app", row, pin_reader=_reader(pin), root=ROOT,
                     probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"})
    assert out["ok"] is True and out["reason"] == "ok" and out["branch"] == "hotfix"
    assert out["pin_revision"] == 7 and out["observation_revision"] == 7


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): boundary's revalidation now lives inside the enforce endpoint - a fresh probe of the verified checkout against the same policy revision, under the per-project+unit lock")
def test_the_default_probe_keeps_its_own_runner_when_the_caller_names_none(hostlib, monkeypatch):
    g = hostlib["mod"]
    sentinel = object()
    calls = {}

    def fake_probe(tree, root, pin, runner=sentinel):
        calls["runner"] = runner
        return {"reason": "mismatch", "head_branch": "hotfix"}
    monkeypatch.setattr(g.projbranch, "probe", fake_probe)
    row = obs("app", "mismatch", "hotfix", 7, 900.0)
    out = g.boundary("app", row, pin_reader=_reader({"branch": "main", "revision": 7}), root=ROOT)
    assert out["ok"] is True
    assert calls["runner"] is sentinel, "a None of the caller's would replace the probe's own runner (its git)"


# ---- the pause dispatch: existing controls only, the boundary at the boundary -----------------------------

@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): pause_one's dispatch now lives inside the enforce endpoint's one mutation door (_guard_call: projguard.request_pause / projjobs.pause)")
def test_a_megacmd_pause_is_the_guard_pause_with_the_observation_revision(hostlib, monkeypatch):
    g = hostlib["mod"]
    seen = {}

    def request_pause(ctx, reg, key, view_roots=None, revision=None, now=None):
        seen.update(ctx=ctx, reg=reg, key=key, view_roots=view_roots, revision=revision)
        return {"ok": True, "state": "paused", "reason": None, "pair": pair("id1", "app"),
                "intent": {}, "command": ["mega-sync", "--pause", "id1"], "rc": 0}
    monkeypatch.setattr(g.projguard, "request_pause", request_pause)
    pin = {"branch": "main", "revision": 7}
    row = obs("app", "mismatch", "hotfix", 7, 900.0)
    probe = lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"}  # noqa: E731
    out = g.pause_one("app", REG, "app", "megacmd", row, pin_reader=_reader(pin),
                      read_pairs=lambda: [pair("id1", "app")], probe=probe)
    assert out["ok"] is True and out["state"] == "paused" and out["mutated"] is True
    assert seen["key"] == "app" and seen["revision"] == 7 and seen["reg"] is REG
    assert seen["ctx"].bin == "mega-sync" and seen["ctx"].state == g.projlib.STATE
    assert seen["view_roots"] == g._view_roots(), "the default roots are this host's, not a guess"


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): pause_one's dispatch now lives inside the enforce endpoint's one mutation door (_guard_call: projguard.request_pause / projjobs.pause)")
def test_a_refused_boundary_runs_no_command_at_all(hostlib, monkeypatch):
    g = hostlib["mod"]
    called = {"pause": False, "jobs": False}
    monkeypatch.setattr(g.projguard, "request_pause", lambda *a, **k: called.update(pause=True) or {})
    monkeypatch.setattr(g.projjobs, "pause", lambda *a, **k: called.update(jobs=True) or {})
    row = obs("app", "mismatch", "hotfix", 7, 900.0)
    out = g.pause_one("app", REG, "app", "megacmd", row)                # no reader: the blocker
    assert out["ok"] is False and out["state"] == "would_pause" and out["reason"] == "no-authoritative-pin"
    assert out["mutated"] is False and called == {"pause": False, "jobs": False}


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): pause_one's dispatch now lives inside the enforce endpoint's one mutation door (_guard_call: projguard.request_pause / projjobs.pause)")
def test_an_rclone_pause_is_the_jobs_pause_by_the_auto_holder_and_reg(hostlib, monkeypatch):
    g = hostlib["mod"]
    seen = {}

    def pause(key, holder, runner=None, now=None, **kwargs):
        seen.update(key=key, holder=holder, runner=runner, reg=kwargs.get("reg"))
        return {"ok": True, "problems": [], "paused": {"by": holder}, "confirmed": True, "stopped": True}
    monkeypatch.setattr(g.projjobs, "pause", pause)
    pin = {"branch": "main", "revision": 7}
    row = obs("app", "mismatch", "hotfix", 7, 900.0)
    out = g.pause_one("app", REG, "app", "rclone", row, pin_reader=_reader(pin),
                      probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"})
    assert out["ok"] is True and out["state"] == "paused" and out["mutated"] is True
    assert seen["key"] == "app" and seen["reg"] is REG
    assert seen["holder"] == g._holder("app") and seen["holder"].startswith("guard-") and len(seen["holder"]) <= 80


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): pause_one's dispatch now lives inside the enforce endpoint's one mutation door (_guard_call: projguard.request_pause / projjobs.pause)")
def test_a_hold_owned_by_another_holder_is_refused_and_never_lifted(hostlib, monkeypatch):
    g = hostlib["mod"]
    monkeypatch.setattr(g.projjobs, "pause", lambda key, holder, **kw: {
        "ok": False, "problems": ["%s is paused by %s: only that holder lifts it" % (key, "someone-else")],
        "paused": {"by": "someone-else"}, "confirmed": False, "stopped": False})
    pin = {"branch": "main", "revision": 7}
    row = obs("app", "mismatch", "hotfix", 7, 900.0)
    out = g.pause_one("app", REG, "app", "rclone", row, pin_reader=_reader(pin),
                      probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"})
    assert out["ok"] is False and out["state"] == "unknown" and out["mutated"] is False
    assert "someone-else" in out["reason"]


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): pause_one's dispatch now lives inside the enforce endpoint's one mutation door (_guard_call: projguard.request_pause / projjobs.pause)")
def test_an_unknown_backend_refuses_without_any_guard_call(hostlib, monkeypatch):
    g = hostlib["mod"]
    called = {"pause": False, "jobs": False}
    monkeypatch.setattr(g.projguard, "request_pause", lambda *a, **k: called.update(pause=True) or {})
    monkeypatch.setattr(g.projjobs, "pause", lambda *a, **k: called.update(jobs=True) or {})
    pin = {"branch": "main", "revision": 7}
    out = g.pause_one("app", REG, "app", "ftp", obs("app", "mismatch", "hotfix", 7, 900.0), pin_reader=_reader(pin),
                      probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"})
    assert out["ok"] is False and out["state"] == "unsupported" and out["reason"] == "unknown-backend"
    assert out["mutated"] is False and called == {"pause": False, "jobs": False}


# ---- the bounded pass: monitor is zero, enforce is the pilot through the guard ---------------------------

def _seed(hostlib, mode, pilot, row=None, revision=7):
    write_state(hostlib["state"], "autopause.json", {"mode": mode, "pilot": pilot, "at": 10})
    branch = {}
    if row is not None:
        branch["app"] = dict(row, at=1000.0, head_commit=HEX40, commit=HEX40)
    write_state(hostlib["state"], "branchobs.json", {"at": 1000, "branch": branch})


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): tick was the host's own bounded pass; the host runs no pass of its own now - the panel drives the enforce endpoint")
def test_a_monitor_pass_runs_no_backend_and_writes_nothing(hostlib):
    g = hostlib["mod"]
    _seed(hostlib, "monitor", [], row=obs("app", "mismatch", "hotfix", 7, 1000.0))
    copy = json.dumps({"listed": ["app"], "base_pins": {"app": {"branch": "main", "revision": 7}}})
    with open(hostlib["copy"], "w", encoding="utf-8") as fh:
        fh.write(copy)
    before = snapshot(hostlib["state"])
    backend_asked = {"read": False}

    def read_pairs():
        backend_asked["read"] = True
        return [pair("id1", "app")]
    lines, report = g.tick(reg=REG, pins={"app": {"branch": "main", "revision": 7}},
                           observations={"app": obs("app", "mismatch", "hotfix", 7, 1000.0)},
                           read_pairs=read_pairs, now=1000.0)
    assert backend_asked["read"] is False, "monitor reads no backend at all"
    assert any(l.startswith("would   app") and "app=would_pause" in l for l in lines), lines
    assert report["mode"] == "monitor" and report["projects"]["app"]["proposes_pause"] is False
    assert snapshot(hostlib["state"]) == before, "a monitor pass has changed no byte on this host"


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): tick was the host's own bounded pass; the host runs no pass of its own now - the panel drives the enforce endpoint")
def test_monitor_is_the_default_with_no_policy_and_a_damaged_policy_is_monitor(hostlib):
    g = hostlib["mod"]
    lines, report = g.tick(reg=REG, pins={}, observations={}, now=1000.0)
    # the pass reports every project it walked, with its why: nothing is proposed, nothing is written
    assert report["mode"] == "monitor" and report["pilot"] == [] and lines == []
    entry = report["projects"]["app"]
    assert entry["proposes_pause"] is False and entry["confirmed_mismatch"] is False and entry["why"] == "unreadable-pin"
    with open(os.path.join(hostlib["state"], "autopause.json"), "w", encoding="utf-8") as fh:
        fh.write("{ not json")
    lines, report = g.tick(reg=REG, pins={}, observations={}, now=1000.0)
    assert report["mode"] == "monitor" and report["pilot"] == []
    with open(os.path.join(hostlib["state"], "autopause.json"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"mode": "ENFORCE", "pilot": ["app"]}) + "\n")
    lines, report = g.tick(reg=REG, pins={}, observations={}, now=1000.0)
    assert report["mode"] == "monitor" and report["pilot"] == [], "every token but the exact `enforce` is the default"


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): tick was the host's own bounded pass; the host runs no pass of its own now - the panel drives the enforce endpoint")
def test_enforce_off_the_pilot_proposes_but_never_pauses(hostlib, monkeypatch):
    g = hostlib["mod"]
    _seed(hostlib, "enforce", ["other"], row=obs("app", "mismatch", "hotfix", 7, 1000.0))
    called = {"pause": False}
    monkeypatch.setattr(g.projguard, "request_pause", lambda *a, **k: called.update(pause=True) or {})
    monkeypatch.setattr(g.projjobs, "pause", lambda *a, **k: called.update(pause=True) or {})
    before = snapshot(hostlib["state"])
    lines, report = g.tick(reg=REG, pins={"app": {"branch": "main", "revision": 7}},
                           observations={"app": obs("app", "mismatch", "hotfix", 7, 1000.0)},
                           read_pairs=lambda: [pair("id1", "app")], now=1000.0)
    assert called == {"pause": False} and snapshot(hostlib["state"]) == before
    assert report["projects"]["app"]["proposes_pause"] is False
    assert any(l.startswith("would   app") for l in lines), lines


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): tick was the host's own bounded pass; the host runs no pass of its own now - the panel drives the enforce endpoint")
def test_enforce_on_the_pilot_reports_the_blocker_without_mutating(hostlib, monkeypatch):
    g = hostlib["mod"]
    _seed(hostlib, "enforce", ["app"], row=obs("app", "mismatch", "hotfix", 7, 1000.0))
    called = {"pause": False}
    monkeypatch.setattr(g.projguard, "request_pause", lambda *a, **k: called.update(pause=True) or {})
    monkeypatch.setattr(g.projjobs, "pause", lambda *a, **k: called.update(pause=True) or {})
    before = snapshot(hostlib["state"])
    lines, report = g.tick(reg=REG, pins={"app": {"branch": "main", "revision": 7}},
                           observations={"app": obs("app", "mismatch", "hotfix", 7, 1000.0)},
                           read_pairs=lambda: [pair("id1", "app")], now=1000.0)
    assert called == {"pause": False} and snapshot(hostlib["state"]) == before
    assert any(l.startswith("blocked app") and "no-authoritative-pin" in l for l in lines), lines
    entry = report["projects"]["app"]["backends"][0]
    assert entry["state"] == "would_pause" and entry["guard"]["reason"] == "no-authoritative-pin"


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): tick was the host's own bounded pass; the host runs no pass of its own now - the panel drives the enforce endpoint")
def test_enforce_on_the_pilot_pauses_an_isolated_megacmd_unit_through_the_guard(hostlib, monkeypatch):
    g = hostlib["mod"]
    _seed(hostlib, "enforce", ["app"], row=obs("app", "mismatch", "hotfix", 7, 1000.0))
    seen = {}
    monkeypatch.setattr(g.projguard, "request_pause",
                        lambda ctx, reg, key, view_roots=None, revision=None, now=None: seen.update(key=key)
                        or {"ok": True, "state": "paused", "reason": None, "pair": pair("id1", "app"), "intent": {}})
    pin_reader_calls = []
    lines, report = g.tick(reg=REG, pins={"app": {"branch": "main", "revision": 7}},
                           observations={"app": obs("app", "mismatch", "hotfix", 7, 1000.0)},
                           read_pairs=lambda: [pair("id1", "app")],
                           pin_reader=lambda project: pin_reader_calls.append(project)
                           or {"branch": "main", "revision": 7},
                           probe=lambda tree, root, pin, runner=None: {"reason": "mismatch", "head_branch": "hotfix"},
                           now=1000.0)
    assert seen == {"key": "app"} and pin_reader_calls == ["app"]
    assert any(l == "paused  app app (megacmd)" for l in lines), lines
    assert report["projects"]["app"]["proposes_pause"] is True


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): tick was the host's own bounded pass; the host runs no pass of its own now - the panel drives the enforce endpoint")
def test_enforce_refuses_a_unit_the_guard_will_not_hand_over(hostlib, monkeypatch):
    g = hostlib["mod"]
    _seed(hostlib, "enforce", ["app"], row=obs("app", "mismatch", "hotfix", 7, 1000.0))
    called = {"pause": False}
    monkeypatch.setattr(g.projguard, "request_pause", lambda *a, **k: called.update(pause=True) or {})
    # the registry says the unit is isolated; the FRESH pair observation says there is no pair at all:
    # the guard's own missing-pair refusal stands, and no pause is issued
    lines, report = g.tick(reg=REG, pins={"app": {"branch": "main", "revision": 7}},
                           observations={"app": obs("app", "mismatch", "hotfix", 7, 1000.0)},
                           read_pairs=lambda: [], now=1000.0)
    assert called == {"pause": False}
    assert any(l.startswith("refused app app: missing-pair") for l in lines), lines
    entry = report["projects"]["app"]
    assert entry["proposes_pause"] is True, "the decision stands; the guard's word is in the backends"
    assert entry["backends"][0] == {"unit": "app", "kind": "megacmd", "state": "unsupported",
                                    "reason": "missing-pair", "detail": None,
                                    "guard": {"state": "unsupported", "reason": "missing-pair"}}


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): tick was the host's own bounded pass; the host runs no pass of its own now - the panel drives the enforce endpoint")
def test_a_spent_budget_leaves_the_tail_absent_until_the_next_pass(hostlib, monkeypatch):
    g = hostlib["mod"]
    _seed(hostlib, "monitor", [], row=obs("app", "mismatch", "hotfix", 7, 1000.0))
    r = regd({"app": MEGA_UNIT, "zz": dict(MEGA_UNIT, path="/cloud/zz")},
             {"app": {"unit": "app"}, "zz": {"unit": "zz"}})
    times = iter([0.0, 50.0, 500.0])   # the pass starts at 0, the first check costs 50, the next 500

    def clock():
        return next(times)
    lines, report = g.tick(reg=r, pins={}, observations={}, clock=clock, wall=lambda: 1000.0, now=1000.0)
    assert "app" in report["projects"]
    assert "zz" not in report["projects"], "absent is the safe state: the panel says unavailable, never wrong"
    assert any(l.startswith("skip   zz") for l in lines), lines


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): the host keeps no rollout policy of its own - autopause.json and set_policy/read_policy/status are gone; the panel is the sole authority")
def test_the_policy_accessor_and_the_read_only_status(hostlib):
    g = hostlib["mod"]
    ok, problems = g.set_policy("enforce", pilot=["app", "  ", 7], by="owner", now=42)
    assert ok is True and problems == []
    assert g.read_policy() == ("enforce", ["app"], None)
    assert g.status() == {"ok": True, "mode": "enforce", "pilot": ["app"], "policy_error": None}
    ok, problems = g.set_policy("blast", [])
    assert ok is False and problems == ["mode must be monitor or enforce"]
    assert g.read_policy() == ("enforce", ["app"], None)     # a refused write changes nothing


# ---- the source invariants -----------------------------------------------------------------------------

def test_the_module_carries_no_resume_wiring_and_no_private_write_and_no_new_wait_clock():
    with open(os.path.join(APP, "projautopause.py"), encoding="utf-8") as fh:
        text = fh.read()
    import ast
    tree = ast.parse(text)
    # the module docstring may name what is forbidden (to say it is not there); the code may not
    skip = set()
    if (tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant)
            and isinstance(tree.body[0].value.value, str)):
        skip.update((tree.body[0], tree.body[0].value))
    # no resume: no request_resume, no projjobs.resume, no --enable anywhere in the module
    for node in ast.walk(tree):
        if node in skip:
            continue
        if isinstance(node, ast.Attribute):
            assert node.attr not in ("request_resume", "resume"), "the trigger never resumes: %s" % node.attr
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert "request_resume" not in node.value and "projjobs.resume" not in node.value \
                and "--enable" not in node.value, "the trigger never resumes: %s" % node.value[:80]
    # no private write of its own: the persisted-writes ratchet's rule, over this one file
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            assert name not in ("open", "write_text", "write_bytes", "replace", "rename",
                                "mkstemp", "flock", "dump"), "a store write goes through its one door: %s" % name
    # no new "when" clock of its own: the waits-registry ratchet scans for module `*_S` assignments
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assert not re.match(r"^[A-Z][A-Z0-9_]*_S$", target.id), \
                        "a new wait clock needs a waits-registry row: %s" % target.id


# ---- the door: CLI only, and a real CLI pass is zero-mutation ---------------------------------------------

FAKE_MEGA_SYNC = """#!/bin/sh
case "$1" in
  --pause|--enable) echo "MUTATION $*" >> "%(log)s"; exit 0;;
esac
echo "ID|LOCALPATH|REMOTEPATH|RUN_STATE|STATUS|ERROR"
echo "pair1|%(root)s/app|/cloud/app|Running|Synced|"
exit 0
"""


def _cli(tmp_path, state, env, argv):
    done = subprocess.run([sys.executable, SCRIPT] + argv, env=env, capture_output=True, text=True, timeout=180)
    return done.returncode, done.stdout, done.stderr


def _cli_env(tmp_path, state, root, log, data, copy):
    lib = conftest.host_lib(tmp_path)
    for name in ("projguard.py", "projautopause.py"):
        shutil.copyfile(os.path.join(APP, name), os.path.join(lib, name))
    (tmp_path / "mega").write_text(FAKE_MEGA_SYNC % {"log": log, "root": root}, encoding="utf-8")
    (tmp_path / "mega").chmod(0o755)
    return dict(os.environ, SLOTENV_LIB=lib, RIG_SYNC_DATA=str(data), RIG_SYNC_COPY=str(copy),
                APP_HOST_PROJECTS_ROOT=str(root), RIG_PROJECTS_STATE=str(state), RIG_MEGA_SYNC=str(tmp_path / "mega"))


def _seed_cli(tmp_path, state, data, copy, root, mode, pilot, fresh_at=None):
    if fresh_at is None:
        fresh_at = time.time()    # the pass reads the wall clock: a seeded reading is fresh against it
    (data).mkdir(exist_ok=True)
    (data / "units.json").write_text(json.dumps(
        {"schema": 1, "units": {"app": MEGA_UNIT}, "projects": {"app": {"unit": "app",
                                                                        "source": {"kind": "git"}}}}), encoding="utf-8")
    (copy).parent.mkdir(parents=True, exist_ok=True)
    (copy).write_text(json.dumps({"listed": ["app"],
                                  "base_pins": {"app": {"branch": "main", "revision": 7}}}), encoding="utf-8")
    (state).mkdir(exist_ok=True)
    (state / "autopause.json").write_text(json.dumps({"mode": mode, "pilot": pilot, "at": 1}), encoding="utf-8")
    (state / "branchobs.json").write_text(json.dumps({"at": int(fresh_at), "branch": {"app": {
        "branch": "hotfix", "at": int(fresh_at), "project": "app", "reason": "mismatch",
        "head_branch": "hotfix", "revision": 7, "head_commit": HEX40, "commit": HEX40}}}), encoding="utf-8")
    return root / "app"


@pytest.mark.parametrize("verb", ["autopause tick", "autopause enforce", "job start app invalid"])
def test_the_door_refuses_the_autopause_verb(tmp_path, verb):
    state, data, copy, root, log = tmp_path / "st", tmp_path / "d", tmp_path / "c.json", tmp_path / "p", tmp_path / "log"
    tree = _seed_cli(tmp_path, state, data, copy, root, "enforce", ["app"])
    env = _cli_env(tmp_path, state, root, log, data, copy)
    env["SSH_ORIGINAL_COMMAND"] = verb
    before = copy.read_bytes(), snapshot(state)
    done = subprocess.run([sys.executable, SCRIPT, "serve"], env=env,
                          input=json.dumps({"sync_units": {"other": RCLONE_UNIT}}),
                          capture_output=True, text=True, timeout=180)
    lines = [l for l in done.stdout.splitlines() if l.startswith("{")]
    answer = json.loads(lines[-1])
    assert done.returncode == 0 and answer.get("refused") is True
    assert (copy.read_bytes(), snapshot(state)) == before
    assert not os.path.exists(log), "the door's path must never reach the trigger or the backend"


def test_the_manual_megacmd_ssh_verb_still_copies_members_and_pauses(tmp_path):
    state, data, copy, root, log = tmp_path / "st", tmp_path / "d", tmp_path / "c.json", tmp_path / "p", tmp_path / "log"
    _seed_cli(tmp_path, state, data, copy, root, "monitor", [])
    env = _cli_env(tmp_path, state, root, log, data, copy)
    env["SSH_ORIGINAL_COMMAND"] = "megacmd pause app"
    members = {"sync_units": {"app": MEGA_UNIT}, "listed": ["app"]}
    done = subprocess.run([sys.executable, SCRIPT, "serve"], env=env, input=json.dumps(members),
                          capture_output=True, text=True, timeout=180)
    assert done.returncode == 0 and json.loads(done.stdout)["ok"], done
    assert json.loads(copy.read_text()) == members
    assert log.read_text().splitlines() == ["MUTATION --pause pair1"]


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): the CLI `autopause tick` verb was the removed host pass; the door now refuses the `autopause` verb outright (test_the_door_refuses_the_autopause_verb) and `autopause enforce` is deliberately unwired")
def test_a_cli_monitor_pass_is_offline_and_leaves_the_state_folder_byte_for_byte(tmp_path):
    state, data, copy, root, log = tmp_path / "st", tmp_path / "d", tmp_path / "c.json", tmp_path / "p", tmp_path / "log"
    _seed_cli(tmp_path, state, data, copy, root, "monitor", [])
    env = _cli_env(tmp_path, state, root, log, data, copy)
    before = snapshot(state)
    rc, out, err = _cli(tmp_path, state, env, ["autopause", "tick"])
    assert rc == 0 and "app=would_pause" in out, (out, err)
    assert not os.path.exists(log), "monitor asked the backend for nothing, even the listing"
    assert snapshot(state) == before, "a monitor pass wrote no byte of its own"


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): the CLI `autopause tick` verb was the removed host pass; the door now refuses the `autopause` verb outright (test_the_door_refuses_the_autopause_verb) and `autopause enforce` is deliberately unwired")
def test_a_cli_enforce_pass_reports_the_blocker_without_a_single_pause(tmp_path):
    state, data, copy, root, log = tmp_path / "st", tmp_path / "d", tmp_path / "c.json", tmp_path / "p", tmp_path / "log"
    _seed_cli(tmp_path, state, data, copy, root, "enforce", ["app"])
    env = _cli_env(tmp_path, state, root, log, data, copy)
    before = snapshot(state)
    rc, out, err = _cli(tmp_path, state, env, ["autopause", "tick"])
    assert rc == 0 and "no-authoritative-pin" in out, (out, err)
    assert not os.path.exists(log), "enforce without a binding runs no command: not even a --pause"
    assert not os.path.isdir(os.path.join(str(state), "guard")), "no intent of the guard's was written"
    assert not os.path.isdir(os.path.join(str(state), "jobs")), "no hold of the jobs' was written"
    after = snapshot(state)
    assert [name for name, _bytes in before] == [name for name, _bytes in after], "the pass reported, it did not mutate"


@pytest.mark.skip(reason="removed host-trigger API (2026-11-28): the CLI `autopause status` verb and the host rollout policy it read are removed; the door now refuses the `autopause` verb outright (test_the_door_refuses_the_autopause_verb)")
def test_the_cli_status_verb_reads_the_policy_only(tmp_path):
    state, data, copy, root, log = tmp_path / "st", tmp_path / "d", tmp_path / "c.json", tmp_path / "p", tmp_path / "log"
    _seed_cli(tmp_path, state, data, copy, root, "enforce", ["app"])
    env = _cli_env(tmp_path, state, root, log, data, copy)
    rc, out, err = _cli(tmp_path, state, env, ["autopause", "status"])
    assert rc == 0
    held = json.loads(out)
    assert held == {"ok": True, "mode": "enforce", "pilot": ["app"], "policy_error": None}
    assert not os.path.exists(log)

# ---- the panel-led enforcement endpoint: the door's `autopause enforce` verb ---------------------------

def _req(rid="req-0001", project="app", unit="app", branch="main", revision=7, issued=1000.0, ref=None,
         observed="hotfix"):
    if ref is None:
        ref = {"project": project, "branch": branch, "revision": revision}
    return {"id": rid, "project": project, "unit": unit, "ref": ref, "issued": issued, "observed": observed}


@pytest.fixture
def arm(hostlib, tmp_path, monkeypatch):
    g = hostlib["mod"]
    root = str(tmp_path / "projects")
    monkeypatch.setenv("APP_HOST_PROJECTS_ROOT", root)
    # Keep the fake MEGAcmd listings' mount spelling as an additional root view.
    monkeypatch.setattr(g, "_view_roots", lambda: (root, ROOT))

    def write(request=None):
        req = request if request is not None else _req()
        path = g.projectsource.autopause_fence_path(root, req["project"])
        write_state(os.path.dirname(path), os.path.basename(path), req)
        return req

    return write


def test_the_endpoint_refuses_a_request_out_of_its_fixed_shape_before_any_state(hostlib):
    g = hostlib["mod"]
    state_before = snapshot(hostlib["state"])
    cases = [
        (_req(rid="x"), "id must be 8-120"),
        (_req(project=""), "project must be a registry key"),
        (_req(unit=""), "unit must be a registry key"),
        ({"id": _req()["id"], "project": "app", "unit": "app", "ref": {"branch": "main", "revision": 7},
          "issued": 1000.0}, "ref must carry exactly project, branch and revision"),
        (_req(branch="", issued=1000.0), "ref.branch must be"),
        (_req(revision="7", issued=1000.0), "ref.revision must be an integer"),
        (_req(issued="soon"), "issued must be a number"),
        (_req(observed=None), "observed must name"),
        (_req(observed="main"), "observed must name"),
        (_req(ref={"project": "other", "branch": "main", "revision": 7}, issued=1000.0), "ref.project must name"),
        ({"id": _req(rid="req-0009")["id"]}, "ref must carry exactly"),
    ]
    for req, hint in cases:
        out = g.enforce(req, reg=REG, now=1000.0, wall=lambda: 1000.0)
        assert out["ok"] is False and out["state"] == "refused" and out["reason"] == "shape-malformed", (req, out)
        assert out["refused"] is True
        if hint is not None:
            assert any(hint in p for p in out["problems"]), (hint, out)
    assert snapshot(hostlib["state"]) == state_before, "no state, no guard, no command"


def test_the_endpoint_age_window_refuses_stale_and_unplaceable_issued(hostlib, arm):
    g = hostlib["mod"]
    # unplaceable: more than ref_skew (300 s) ahead of this host's clock
    out = g.enforce(_req(issued=1301.0), reg=REG, now=1000.0, wall=lambda: 1000.0)
    assert out["reason"] == "unplaceable-issued", out
    # stale: older than ref_max_age + ref_skew (1000 - 50 - 300 = 650 > 600)
    out = g.enforce(_req(issued=50.0), reg=REG, now=1000.0, wall=lambda: 1000.0)
    assert out["reason"] == "stale-issued", out
    # exactly inside the window: past every age rung to the checkout check, never refused on age
    out = g.enforce(arm(_req(issued=900.0)), reg=REG, now=1000.0, wall=lambda: 1000.0,
                    probe=lambda tree, root, pin_, runner=None: {"reason": "match", "head_branch": "main"})
    assert out["reason"] == "no-longer-mismatch", out


def test_the_endpoint_refuses_a_request_whose_revision_is_behind_the_last_processed(hostlib, arm):
    g = hostlib["mod"]
    # a first request (revision 7) is processed to a FINAL answer - here a clean refusal - and records
    # that revision on this host; the host now holds revision 7 for this project
    out = g.enforce(arm(), reg=REG, now=1000.0,
                    probe=lambda tree, root, pin_, runner=None: {"reason": "match", "head_branch": "main"},
                    wall=lambda: 1000.0)
    assert out["ok"] is False and out["reason"] == "no-longer-mismatch", out
    held = g.projlib.read_state(g.LEDGER)["req-0001"]
    assert held["authorization"] == _req()
    # a later request carrying an OLDER revision is stale before any rung that could move anything
    out = g.enforce(_req(rid="req-0002", revision=6, issued=1000.0), reg=REG, now=1000.0,
                    probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"},
                    wall=lambda: 1000.0)
    assert out["ok"] is False and out["reason"] == "stale-revision" and out["mutated"] is False, out


def test_the_exact_root_and_unit_come_from_this_hosts_own_registry(hostlib):
    g = hostlib["mod"]
    before = snapshot(hostlib["state"])
    # a project this host's registry does not hold
    out = g.enforce(_req(project="ghost", unit="app", issued=1000.0), reg=REG, now=1000.0, wall=lambda: 1000.0)
    assert out["ok"] is False and out["reason"] == "unknown-project", out
    # a unit that is not one of the project's units
    reg = {"units": {"app": MEGA_UNIT, "other": MEGA_UNIT}, "projects": {"app": {"unit": "app"}}}
    out = g.enforce(_req(unit="other", issued=1000.0), reg=reg, now=1000.0, wall=lambda: 1000.0)
    assert out["ok"] is False and out["reason"] == "unit-not-of-project", out
    assert snapshot(hostlib["state"]) == before


def test_the_checkout_must_be_a_fresh_verified_mismatch_against_the_panel_pin(hostlib, arm):
    g = hostlib["mod"]
    seen = {}

    def probe(tree, root, pin_, runner=None):
        seen["tree"] = tree
        seen["root"] = root
        seen["pin"] = dict(pin_)
        return {"reason": "match", "head_branch": "main"}

    out = g.enforce(arm(), reg=REG, now=1000.0,
                    read_pairs=lambda: [pair("id1", "app")], probe=probe, wall=lambda: 1000.0)
    assert out["ok"] is False and out["reason"] == "no-longer-mismatch", out
    assert seen["root"] == g.rigconf.app_host_projects_root()
    assert seen["tree"] == os.path.join(seen["root"], "app")
    assert seen["pin"] == {"branch": "main", "revision": 7}, "the panel's ref is what the probe checks against"

    out = g.enforce(arm(_req(rid="req-0002")), reg=REG, now=1000.0,
                    read_pairs=lambda: [pair("id1", "app")],
                    probe=lambda tree, root, pin_, runner=None: None, wall=lambda: 1000.0)
    assert out["ok"] is False and out["reason"] == "checkout-unverified", out


def test_the_guards_own_scope_is_the_last_word(hostlib, arm):
    g = hostlib["mod"]
    # a megacmd unit whose fresh pair observation says there is no pair at all: missing-pair, no pause
    out = g.enforce(arm(), reg=REG, now=1000.0,
                    read_pairs=lambda: [], wall=lambda: 1000.0,
                    probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"})
    assert out["ok"] is False and out["reason"] == "scope-missing-pair", out
    # a foreign (non-pausable) backend: the guard's own registry rung, still the last word.
    # a new request id: this host already holds a final answer for req-0001 (the refusal above), and
    # a retry of that id replays the recorded answer instead of reaching the scope check again
    reg = {"units": {"app": dict(MEGA_UNIT, kind="ftp")}, "projects": {"app": {"unit": "app"}}}
    out = g.enforce(arm(_req(rid="req-0002")), reg=reg, now=1000.0, wall=lambda: 1000.0,
                    probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"})
    assert out["ok"] is False and out["reason"] == "scope-unknown-backend", out


def test_a_megacmd_enforce_reaches_the_guard_pause_with_the_pin_revision(hostlib, arm, monkeypatch):
    g = hostlib["mod"]
    seen = {}

    def request_pause(ctx, reg, key, view_roots=None, revision=None, now=None, authorize=None):
        seen.update(key=key, revision=revision, view_roots=view_roots, bin=ctx.bin)
        return {"ok": True, "state": "paused", "reason": None, "pair": pair("id1", "app"),
                "intent": {}, "command": ["mega-sync", "--pause", "id1"], "rc": 0}

    monkeypatch.setattr(g.projguard, "request_pause", request_pause)
    out = g.enforce(arm(), reg=REG, now=1000.0,
                    read_pairs=lambda: [pair("id1", "app")],
                    probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"},
                    wall=lambda: 1000.0)
    assert out["ok"] is True and out["state"] == "paused" and out["mutated"] is True, out
    assert seen["key"] == "app" and seen["revision"] == 7 and seen["bin"] == "mega-sync"
    # the marker was written with the final answer, and the answer is not deferred
    held = g.projlib.read_state(g.LEDGER)["req-0001"]
    assert held["terminal"]["state"] == "paused"


def test_an_rclone_unit_holds_under_the_auto_holder(hostlib, arm, monkeypatch):
    g = hostlib["mod"]
    seen = {}

    def pause(key, holder, runner=None, now=None, **kwargs):
        seen.update(key=key, holder=holder, reg=kwargs.get("reg"))
        return {"ok": True, "problems": [], "paused": {"by": holder}, "confirmed": True, "stopped": True}

    monkeypatch.setattr(g.projjobs, "pause", pause)
    reg = regd({"app": RCLONE_UNIT}, {"app": {"unit": "app"}})
    out = g.enforce(arm(), reg=reg, now=1000.0,
                    probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"},
                    wall=lambda: 1000.0)
    assert out["ok"] is True and out["state"] == "paused" and out["mutated"] is True, out
    assert seen["key"] == "app" and seen["holder"] == g._holder("app")


def test_an_external_or_unproven_pause_passes_through_without_claiming_ownership(hostlib, arm, monkeypatch):
    g = hostlib["mod"]

    def request_pause(ctx, reg, key, view_roots=None, revision=None, now=None, authorize=None):
        return {"ok": False, "state": "paused_external", "reason": "external-pause",
                "pair": pair("id1", "app"), "intent": {}, "command": None, "rc": None}

    monkeypatch.setattr(g.projguard, "request_pause", request_pause)
    out = g.enforce(arm(), reg=REG, now=1000.0,
                    read_pairs=lambda: [pair("id1", "app")],
                    probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"},
                    wall=lambda: 1000.0)
    assert out["ok"] is False and out["state"] == "paused_external" and out["mutated"] is False, out


def test_a_same_id_retry_converges_to_the_recorded_answer(hostlib, arm, monkeypatch):
    g = hostlib["mod"]
    calls = {"n": 0}

    def request_pause(ctx, reg, key, view_roots=None, revision=None, now=None, authorize=None):
        calls["n"] += 1
        return {"ok": True, "state": "paused", "reason": None, "pair": pair("id1", "app"),
                "intent": {}, "command": ["mega-sync", "--pause", "id1"], "rc": 0}

    monkeypatch.setattr(g.projguard, "request_pause", request_pause)
    out1 = g.enforce(arm(), reg=REG, now=1000.0,
                     read_pairs=lambda: [pair("id1", "app")],
                     probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"},
                     wall=lambda: 1000.0)
    assert out1["ok"] is True and calls["n"] == 1
    # the same id, a transport timeout later: the panel retries and gets the recorded answer
    out2 = g.enforce(_req(rid="req-0001", issued=1000.0), reg=REG, now=1001.0,
                     read_pairs=lambda: [pair("id1", "app")],
                     probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"},
                     wall=lambda: 1001.0)
    assert out2.get("replayed") is True and out2["ok"] is True and out2["state"] == "paused"
    assert calls["n"] == 1, "the retry converged to the recorded answer, no second command"


def test_a_different_id_during_an_in_flight_enforce_defers_with_a_bound(hostlib, monkeypatch):
    g = hostlib["mod"]
    import filestore as fs
    lock_path = os.path.join(hostlib["state"], g.LOCK)
    held_lock = fs.try_lock(lock_path)
    assert held_lock is not None
    try:
        before = snapshot(hostlib["state"])
        out = g.enforce(_req(rid="req-0001", issued=1000.0), reg=REG, now=1000.0, wall=lambda: 1000.0)
        assert out["ok"] is False and out["state"] == "deferred", out
        assert out["retry_after"] == 1180
        assert snapshot(hostlib["state"]) == before
    finally:
        held_lock.close()
        os.remove(lock_path) if os.path.exists(lock_path) else None
    # the same id while in flight defers too
    held_lock = fs.try_lock(lock_path)
    assert held_lock is not None
    try:
        out = g.enforce(_req(rid="other-id", issued=1000.0), reg=REG, now=1000.0, wall=lambda: 1000.0)
        assert out["ok"] is False and out["state"] == "deferred", out
    finally:
        held_lock.close()
        os.remove(lock_path) if os.path.exists(lock_path) else None


def test_a_crashed_attempt_re_runs_and_the_guard_converges(hostlib, arm, monkeypatch):
    g = hostlib["mod"]
    calls = {"n": 0}

    def request_pause(ctx, reg, key, view_roots=None, revision=None, now=None, authorize=None):
        calls["n"] += 1
        return {"ok": True, "state": "paused", "reason": None, "pair": pair("id1", "app"),
                "intent": {}, "command": ["mega-sync", "--pause", "id1"], "rc": 0}

    monkeypatch.setattr(g.projguard, "request_pause", request_pause)
    # a crashed attempt left the marker with a null answer and no lock held
    req = arm()
    g.projlib.write_state(g.LEDGER, {req["id"]: {"authorization": req, "attempted": True}})
    out = g.enforce(req, reg=REG, now=1000.0,
                    read_pairs=lambda: [pair("id1", "app")],
                    probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"},
                    wall=lambda: 1000.0)
    assert calls["n"] == 1, "the crashed attempt re-ran instead of replaying a stale null"
    assert out["ok"] is True and out["state"] == "paused", out


def test_the_endpoint_never_consults_the_hosts_rollout_policy(hostlib, arm, monkeypatch):
    g = hostlib["mod"]

    def request_pause(ctx, reg, key, view_roots=None, revision=None, now=None, authorize=None):
        return {"ok": True, "state": "paused", "reason": None, "pair": pair("id1", "app"),
                "intent": {}, "command": ["mega-sync", "--pause", "id1"], "rc": 0}

    monkeypatch.setattr(g.projguard, "request_pause", request_pause)
    # no autopause.json at all: the CLI prototype would be monitor, but the door enforces anyway
    assert not os.path.exists(os.path.join(hostlib["state"], "autopause.json"))
    out = g.enforce(arm(), reg=REG, now=1000.0,
                    read_pairs=lambda: [pair("id1", "app")],
                    probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"},
                    wall=lambda: 1000.0)
    assert out["ok"] is True and out["state"] == "paused", out


def test_a_budget_spent_before_the_checkout_check_defers_with_a_bound(hostlib, arm):
    g = hostlib["mod"]
    # the wall clock jumps past the budget before the probe
    calls = {"n": 0}

    def wall():
        calls["n"] += 1
        return 1000.0 if calls["n"] <= 1 else 1200.0

    out = g.enforce(arm(), reg=REG, now=1000.0, budget=180.0,
                    read_pairs=lambda: [pair("id1", "app")],
                    probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "hotfix"},
                    wall=wall)
    assert out["ok"] is False and out["state"] == "deferred" and out["reason"] == "budget-spent", out
    # a deferred result is never final: the same id re-runs
    row = g.projlib.read_state(g.LEDGER)["req-0001"]
    assert row["authorization"] == _req() and "terminal" not in row
    assert g.enforce(_req(), reg=REG, now=1000, wall=lambda: 1000,
                     probe=lambda *a: {"reason": "mismatch", "head_branch": "release"})["reason"] == "branch-moved"


def test_a_legacy_pending_receipt_cannot_rearm_an_incomplete_authorization(hostlib, monkeypatch):
    g = hostlib["mod"]
    # a prior attempt of THIS id armed the pending authorization on `hotfix` and was interrupted (a dropped
    # connection leaves no final answer); the checkout has since moved to `release`
    name = "autopause-enf-%s--%s.json" % (g.projguard.slug("app"), g.projguard.slug("app"))
    g.projlib.write_state(name, {"id": "req-0001", "unit": "app", "revision": 7, "issued": 1000.0,
                                "observed": "hotfix", "at": 999, "deadline": 1005.0, "answer": None})
    called = {"pause": False}
    monkeypatch.setattr(g.projguard, "request_pause",
                        lambda *a, **k: called.update(pause=True) or {"ok": True, "state": "paused"})
    out = g.enforce(_req(rid="req-0001", revision=7, issued=1000.0), reg=REG, now=1000.0,
                    read_pairs=lambda: [pair("id1", "app")],
                    probe=lambda tree, root, pin_, runner=None: {"reason": "mismatch", "head_branch": "release"},
                    wall=lambda: 1000.0)
    # the stale authorization may not pause a branch it never covered: refused, nothing mutated, no command
    assert out["ok"] is False and out["reason"] == "legacy-receipt", out
    assert out["mutated"] is False and called["pause"] is False, "authorization stale after SSH drop re-paused"


def test_a_sibling_unit_cannot_reuse_the_other_units_authorization(hostlib, arm):
    g = hostlib["mod"]
    reg = regd({"libs/app": RCLONE_UNIT, "libs": MEGA_UNIT}, {"libs/app": {"unit": "libs/app"}})
    commands = []

    def runner(argv, **kwargs):
        commands.append(argv)
        return 3, "inactive", ""

    def enforce(unit):
        return g.enforce(_req(project="libs/app", unit=unit), reg=reg, now=1000,
                         wall=lambda: 1000, read_pairs=lambda: [pair("p1", "libs")], runner=runner,
                         probe=lambda *a, **kw: {"reason": "mismatch", "head_branch": "hotfix"})

    arm(_req(project="libs/app", unit="libs/app"))
    assert enforce("libs/app")["ok"]
    before = list(commands), snapshot(hostlib["state"])
    assert enforce("libs")["reason"] == "id-reuse"
    assert (commands, snapshot(hostlib["state"])) == before


def test_a_delayed_first_delivery_cannot_pause_the_new_branch(hostlib, arm):
    g = hostlib["mod"]
    out = g.enforce(arm(), reg=REG, now=1000, wall=lambda: 1000,
                    probe=lambda *a: {"reason": "mismatch", "head_branch": "release"})
    assert out["reason"] == "branch-moved", out
    assert not any(name.startswith(("guard/", "jobs/")) for name, _ in snapshot(hostlib["state"]))


def test_an_unfenced_request_cannot_consume_a_receipt_or_inspect_the_backend(hostlib):
    g = hostlib["mod"]

    def unexpected(*args, **kwargs):
        pytest.fail("an unfenced request reached a probe or adapter")

    out = g.enforce(_req(), reg=REG, now=1000, wall=lambda: 1000,
                    probe=unexpected, read_pairs=unexpected, runner=unexpected)
    assert out["reason"] == "authorization-unfenced" and not out["terminal"]
    assert [name for name, _ in snapshot(hostlib["state"])] == [g.LOCK]


def test_reordered_receipts_do_not_reenter_the_backend(hostlib, arm):
    g = hostlib["mod"]
    reg = regd({"app": RCLONE_UNIT}, {"app": {"unit": "app"}})
    commands = []

    def runner(argv, **kwargs):
        commands.append(argv)
        return 3, "inactive", ""

    def enforce(req, now=1000):
        return g.enforce(req, reg=reg, now=now, wall=lambda: now, runner=runner,
                         probe=lambda *a, **kw: {"reason": "mismatch", "head_branch": "hotfix"})

    a, b = _req(), _req(rid="req-0002")
    assert enforce(arm(a))["ok"]
    assert enforce(arm(b))["ok"]
    before = list(commands), snapshot(os.path.join(hostlib["state"], "jobs"))
    assert enforce(a)["replayed"]
    assert enforce(_req(branch="other"))["reason"] == "id-reuse"
    assert enforce(_req(observed="other"))["reason"] == "id-reuse"
    assert enforce(_req(issued=999))["reason"] == "id-reuse"
    assert enforce(a, now=1901)["reason"] == "stale-issued"
    assert (commands, snapshot(os.path.join(hostlib["state"], "jobs"))) == before


@pytest.mark.parametrize("backend", ["megacmd", "rclone"])
def test_the_outer_unit_cannot_pause_file_sync_for_a_nested_sibling(hostlib, arm, backend):
    g = hostlib["mod"]
    if backend == "megacmd":
        with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "sync", "units.json"), encoding="utf-8") as fh:
            units = {"libs": json.load(fh)["units"]["libs"]}
        projects = {"libs/app": {"unit": ""}, "libs/sibling": {"unit": ""}}
    else:
        units = {"libs": RCLONE_UNIT, "libs/sibling": dict(RCLONE_UNIT, remote="other")}
        projects = {"libs": {"unit": "libs"}, "libs/sibling": {"unit": "libs/sibling"}}
    target = "libs/app" if backend == "megacmd" else "libs"
    commands = []

    def runner(argv, **kw):
        commands.append(argv)
        return 3, "inactive", ""

    write_state(hostlib["data"], "units.json", regd(units, projects))
    out = g.enforce(arm(_req(project=target, unit="libs")), now=1000,
                    wall=lambda: 1000, read_pairs=lambda: [pair("p1", "libs")], runner=runner,
                    probe=lambda *a, **kw: {"reason": "mismatch", "head_branch": "hotfix"})
    # The exact reason is the point: the scope refuses the outer unit as *shared* - it owns the nested
    # sibling project too, so pausing it cannot isolate this one (projguard counts the nested projects on
    # the parent unit). A "scope-" prefix would also pass when the scope is silent and the endpoint's own
    # coverage check (scope-project-coverage) refuses instead: a different rule, the same prefix.
    assert out["reason"] == "scope-shared-pair", out
    assert commands == []
    assert not any(name.startswith(("guard/", "jobs/")) for name, _ in snapshot(hostlib["state"]))


def test_unconfirmed_rclone_stop_stays_retryable_until_verified(hostlib, arm, monkeypatch):
    g = hostlib["mod"]
    jobs = g.projjobs
    reg = regd({"app": RCLONE_UNIT}, {"app": {"unit": "app"}})
    commands = []
    states = iter(["active", "deactivating", "inactive"])

    def runner(argv, **kwargs):
        commands.append(argv)
        if argv[1] == "stop":
            return 124, "", "timeout"
        state = next(states)
        return (3 if state == "inactive" else 0), state, ""

    # Bound the fake systemd poll loop without replacing the pause adapter or its locks.
    pause = jobs.pause
    monkeypatch.setattr(jobs, "pause", lambda *a, **kw: pause(*a, wait=1, poll=1, sleep=lambda _: None, **kw))

    def enforce():
        return g.enforce(_req(), reg=reg, now=1000, wall=lambda: 1000, runner=runner,
                         probe=lambda *a, **kw: {"reason": "mismatch", "head_branch": "hotfix"})

    arm()
    first = enforce()
    assert first["state"] == "deferred" and not first["ok"] and not first["terminal"], first
    assert jobs.hold("app")["by"] == g._holder("app") and "confirmed_at" not in jobs.hold("app")
    assert not jobs.resume("app", g._holder("app"), runner=runner, reg=reg)["ok"]
    second = enforce()
    assert second["ok"] and second["terminal"] and second["guard"]["confirmed"], second
    assert "confirmed_at" in jobs.hold("app")
    before = list(commands)
    assert enforce()["replayed"] and commands == before
    assert [cmd[1] for cmd in commands] == ["is-active", "stop", "is-active", "is-active"]


def test_managed_policy_write_is_fenced_while_rclone_waits_on_the_job_lock(hostlib, arm, monkeypatch):
    from rigcore.common import policylock

    g = hostlib["mod"]
    request = arm()
    monkeypatch.setenv("PROJECTS_ROOT", g.rigconf.app_host_projects_root())
    real_unit_lock = g.projjobs.unit_lock
    waiting, finished = threading.Event(), threading.Event()
    commands, answers = [], []

    def unit_lock(key, **kwargs):
        if not kwargs.get("pause_operation"):
            waiting.set()
        return real_unit_lock(key, **kwargs)

    monkeypatch.setattr(g.projjobs, "unit_lock", unit_lock)

    def enforce():
        try:
            answers.append(g.enforce(
                request, reg=regd({"app": RCLONE_UNIT}, {"app": {"unit": "app"}}),
                now=1000, wall=lambda: 1000,
                runner=lambda argv, **kw: commands.append(argv) or (3, "inactive", ""),
                probe=lambda *a, **kw: {"reason": "mismatch", "head_branch": "hotfix"}))
        finally:
            finished.set()

    worker = threading.Thread(target=enforce, daemon=True)
    with real_unit_lock("app"):
        worker.start()
        assert waiting.wait(3)
        assert not g.projjobs.hold("app") and commands == []
        with pytest.raises(policylock.PolicyBusy, match="pending autopause authorization"):
            with policylock.policy_held("app", wait=0):
                pytest.fail("managed branch/pin mutation passed the fence")
    assert finished.wait(3)
    worker.join()
    assert len(answers) == 1 and answers[0]["terminal"] and answers[0]["ok"]
    # The host's verified terminal result alone is enough to release the
    # managed fence, even if the SSH reply never reaches the caller.
    with policylock.policy_held("app", wait=0):
        assert g.projectsource.autopause_fence(g.rigconf.app_host_projects_root(), "app") is None


def test_branch_change_during_megacmd_scope_read_under_adapter_lock_is_refused(hostlib, arm):
    g = hostlib["mod"]
    branch, reads = "hotfix", 0
    commands = []

    def read_pairs():
        nonlocal branch, reads
        reads += 1
        if reads == 2:
            branch = "release"  # The adapter is already under its lock, but has not written intent.
        return [pair("p1", "app")]

    out = g.enforce(arm(), reg=REG, now=1000, wall=lambda: 1000, read_pairs=read_pairs,
                    runner=lambda argv, **kw: commands.append(argv) or (0, "", ""),
                    probe=lambda *a, **kw: {"reason": "mismatch", "head_branch": branch})
    assert out["reason"] == "branch-moved", out
    assert commands == []
    assert not any(name.startswith("guard/") and name.endswith(".json")
                   for name, _ in snapshot(hostlib["state"]))
