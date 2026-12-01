"""The sync guard's offline foundation (design 2026-11-27 "Pause only the affected project", workstream 2): the app host's pure scope and
acknowledgment checks.

`projguard` answers two questions over real shapes (the sync-unit registry of projectsource, the pair rows of rig-projects' mega_rows)
without touching a host, a backend or a disk:

  * may this unit be paused in isolation for one project? - it refuses a shared or nested pair, a rig-owned unit, an unknown or
    unconfigured backend, and an ambiguous or missing pair (every reason is a fixed code);
  * did the backend acknowledge a pause of THIS pair? - only an explicit paused confirmation identifying the same pair counts:
    Pending, loading, a missing pair, an unreadable status, or a confirmation of another pair never do.

The panel half is not here (no new public verbs); the module and its tests run fully in process on data fixtures - offline by construction.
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
ROOT2 = "/opt/backup/projects"   # a second spelling (an alias)


@pytest.fixture
def hostlib(tmp_path, monkeypatch):
    """The app host's library stand-in plus the module under test (conftest's host_lib does not ship projguard yet)."""
    lib = conftest.host_lib(tmp_path)
    shutil.copyfile(os.path.join(APP, "projguard.py"), os.path.join(lib, "projguard.py"))
    monkeypatch.syspath_prepend(lib)
    for name in ("projlib", "projectsource", "rigconf", "secretmask", "projguard"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    mod = importlib.import_module("projguard")
    monkeypatch.setattr(mod, "rigconf", None, raising=False)      # the tests pass view_roots in; no host config read
    return mod


def reg(units, projects=None):
    return {"units": units, "projects": projects or {}}


def pair(pid, key, run_state="Running", status="Synced", error="", local=None):
    return {"id": pid, "local": local or os.path.join(ROOT, key), "remote": "/cloud/%s" % key,
            "run_state": run_state, "status": status, "error": error}


MEGA_UNIT = {"kind": "megacmd", "path": "/cloud/app", "mode": "bisync", "rig_owned": False, "inherit": False,
             "ignore_add": [], "ignore_remove": []}
RCLONE_UNIT = {"kind": "rclone", "remote": "backup", "path": "/projects/app", "mode": "pull",
               "every": "manual", "max_delete_pct": 10, "timeout_min": 30, "rig_owned": False, "inherit": False,
               "ignore_add": [], "ignore_remove": []}


# ---------------------------------------------------------------------------------------------------- capability and scope

def test_an_unknown_or_not_configured_or_rig_owned_or_foreign_unit_is_never_guarded(hostlib):
    g = hostlib
    r = reg({"app": MEGA_UNIT,
             "bare": dict(MEGA_UNIT, kind="none"),
             "foreign": dict(MEGA_UNIT, kind="ftp"),
             "rig": dict(MEGA_UNIT, rig_owned=True)})
    assert g.guarded_scope(r, "nothing", rows=[pair("id0", "app")], view_roots=(ROOT,)) == {"ok": False, "reason": "unknown-unit"}
    assert g.guarded_scope(r, "bare", rows=[pair("id0", "app")], view_roots=(ROOT,))["reason"] == "not-configured"
    assert g.guarded_scope(r, "foreign", rows=[pair("id0", "app")], view_roots=(ROOT,))["reason"] == "unknown-backend"
    assert g.guarded_scope(r, "rig", rows=[pair("id0", "app")], view_roots=(ROOT,))["reason"] == "rig-owned"


def test_a_megacmd_unit_with_a_single_pair_gets_a_guarded_scope(hostlib):
    g = hostlib
    r = reg({"app": MEGA_UNIT}, {"app-project": {"unit": "app", "source": {"kind": "git"}}})
    scope = g.guarded_scope(r, "app", rows=[pair("id0", "app")], view_roots=(ROOT, ROOT2))
    assert scope["ok"] is True and scope["backend"] == "megacmd" and scope["unit"] == "app"
    assert scope["pair"]["id"] == "id0" and scope["local"] == os.path.join(ROOT, "app") and scope["projects"] == ["app-project"]


def test_a_pair_is_resolved_under_any_spelling_of_the_projects_root(hostlib):
    g = hostlib
    r = reg({"app": MEGA_UNIT})
    row = pair("id0", "app", local=os.path.join(ROOT2, "app"))
    scope = g.guarded_scope(r, "app", rows=[row], view_roots=(ROOT, ROOT2))
    assert scope["ok"] is True and scope["pair"] is row and scope["local"] == os.path.join(ROOT2, "app")


def test_two_pairs_of_one_unit_are_an_ambiguous_mapping_not_a_choice(hostlib):
    g = hostlib
    r = reg({"app": MEGA_UNIT})
    rows = [pair("id0", "app"), pair("id1", "app")]          # the same local under two roots, or two pairs at all
    scope = g.guarded_scope(r, "app", rows=rows, view_roots=(ROOT, ROOT2))
    assert scope == {"ok": False, "reason": "ambiguous-pair", "matches": ["id0", "id1"]}


def test_a_pair_that_covers_another_unit_or_project_is_shared(hostlib):
    g = hostlib
    r = reg({"app": MEGA_UNIT, "web": dict(MEGA_UNIT, path="/cloud/web")})
    rows = [pair("id0", "app"), pair("id0", "web", local=os.path.join(ROOT, "app"))]   # one pair local, two units -> ambiguous
    scope = g.guarded_scope(r, "app", rows=rows, view_roots=(ROOT,))
    assert scope["ok"] is False and scope["reason"] == "ambiguous-pair"
    # two projects sharing one unit share its pair
    r2 = reg({"app": MEGA_UNIT}, {"p-one": {"unit": "app"}, "p-two": {"unit": "app"}})
    scope2 = g.guarded_scope(r2, "app", rows=[pair("id0", "app")], view_roots=(ROOT,))
    assert scope2["ok"] is False and scope2["reason"] == "shared-pair"


def test_a_pair_nested_under_another_units_pair_is_refused(hostlib):
    g = hostlib
    r = reg({"app": MEGA_UNIT, "app/sub": dict(MEGA_UNIT, path="/cloud/app-sub")})
    rows = [pair("id0", "app"), pair("id1", "app/sub")]
    scope = g.guarded_scope(r, "app", rows=rows, view_roots=(ROOT,))
    assert scope["ok"] is False and scope["reason"] == "nested-pair"          # the parent pair carries the child's transfers
    scope_child = g.guarded_scope(r, "app/sub", rows=rows, view_roots=(ROOT,))
    assert scope_child["ok"] is False and scope_child["reason"] == "nested-pair"


def test_a_megacmd_unit_with_no_pair_or_a_down_backend_is_not_paused(hostlib):
    g = hostlib
    r = reg({"app": MEGA_UNIT})
    assert g.guarded_scope(r, "app", rows=[], view_roots=(ROOT,))["reason"] == "missing-pair"
    assert g.guarded_scope(r, "app", rows=None, view_roots=(ROOT,))["reason"] == "pairs-unavailable"


def test_an_rclone_unit_is_guarded_by_its_remote_binding(hostlib):
    g = hostlib
    r = reg({"app": RCLONE_UNIT})
    scope = g.guarded_scope(r, "app")
    assert scope["ok"] is True and scope["backend"] == "rclone" and scope["far"] == "backup:/projects/app" and scope["projects"] == []
    # the same remote and far folder is one binding: shared
    r2 = reg({"app": RCLONE_UNIT, "app2": dict(RCLONE_UNIT, path="/projects/app")})
    assert g.guarded_scope(r2, "app")["reason"] == "shared-pair"
    # a nested key or a nested far path cannot be isolated
    r3 = reg({"app": RCLONE_UNIT, "app/sub": dict(RCLONE_UNIT, path="/projects/app/sub")})
    assert g.guarded_scope(r3, "app")["reason"] == "nested-pair"
    r4 = reg({"other": dict(RCLONE_UNIT, path="/other/x")})
    scope4 = g.guarded_scope(r4, "other")
    assert scope4["ok"] is True


def test_rclone_overlap_is_refused_across_different_remotes(hostlib):
    g = hostlib
    # two remotes may address one storage: the far folder is the binding, not the remote's name. A unit
    # whose far folder another unit also writes - the same folder, or one containing it - is not isolated
    # for this project's pause, whatever remote names it: pausing this unit cannot stop that write.
    same_folder = reg({"app": dict(RCLONE_UNIT, remote="drive", path="/projects/app"),
                       "app-mirror": dict(RCLONE_UNIT, remote="other", path="/projects/app")})
    assert g.guarded_scope(same_folder, "app")["reason"] == "shared-pair"
    nested_folder = reg({"app": dict(RCLONE_UNIT, remote="drive", path="/projects/app"),
                         "app-archive": dict(RCLONE_UNIT, remote="other", path="/projects/app/old")})
    assert g.guarded_scope(nested_folder, "app")["reason"] == "nested-pair"
    # a disjoint far folder behind another remote is no overlap: the pause stays available
    apart = reg({"app": dict(RCLONE_UNIT, remote="drive", path="/projects/app"),
                 "other": dict(RCLONE_UNIT, remote="other", path="/elsewhere")})
    assert g.guarded_scope(apart, "app")["ok"] is True


# ---------------------------------------------------------------------------------------------------- acknowledgment

def test_only_an_explicit_paused_confirmation_of_the_same_pair_counts(hostlib):
    g = hostlib
    p = pair("id0", "app", run_state="Paused", status="Paused")
    assert g.acknowledged(p, {"pair_id": "id0", "paused": True}) is True
    assert g.acknowledged(p, {"id": "id0", "run_state": "Paused"}) is True
    assert g.acknowledged(p, {"local": p["local"], "status": "paused"}) is True
    # an ack that only says "acknowledged" (a generic success) never counts
    assert g.acknowledged(p, {"pair": {"id": "id0"}, "acknowledged": True}) is False
    assert g.acknowledged(p, {"pair_id": "id0", "confirmed": True}) is False
    # not explicit
    assert g.acknowledged(p, None) is False
    assert g.acknowledged(p, {}) is False
    assert g.acknowledged(p, {"pair_id": "id0"}) is False                      # an identifier without a paused statement
    assert g.acknowledged(p, {"paused": True}) is False                        # paused, but of no named pair
    # not the same pair
    assert g.acknowledged(p, {"pair_id": "id1", "paused": True}) is False
    assert g.acknowledged(p, {"local": os.path.join(ROOT, "other"), "paused": True}) is False
    # not paused
    assert g.acknowledged(p, {"pair_id": "id0", "status": "Running"}) is False
    # authoritative identifiers that conflict: a matching path does not save a different id
    assert g.acknowledged(p, {"pair_id": "id1", "local": p["local"], "paused": True}) is False
    assert g.acknowledged(p, {"id": "id9", "run_state": "Paused", "local": p["local"]}) is False
    # and a generic success flag is not a paused observation
    assert g.ack_confirms_paused({"pair_id": "id0", "confirmed": True}) is False
    assert g.ack_confirms_paused({"pair_id": "id0", "acknowledged": True}) is False
    assert g.ack_confirms_paused({"pair_id": "id0", "ok": True, "problems": []}) is False
    # explicit paused observations, on the pair's own id
    assert g.ack_confirms_paused({"pair_id": "id0", "paused": True}) is True
    assert g.ack_confirms_paused({"pair_id": "id0", "run_state": "Paused"}) is True
    assert g.ack_confirms_paused({"id": "id0", "status": "stopped"}) is True
    assert g.ack_confirms_paused({"pair_id": "id0", "status": "disabled"}) is False


def test_pending_loading_missing_and_unreadable_observations_are_not_acknowledgments(hostlib):
    g = hostlib
    for row in (pair("id0", "app", run_state="Pending", status="Pending"),
                pair("id0", "app", run_state="Running", status="loading"),
                pair("id0", "app", error="mega-sync: cannot connect"),
                {}, None):
        assert g.pair_unreadable(row) is True, row
        assert g.classify_pause(row, ack={"pair_id": "id0", "paused": True}) == "unknown", row
    assert g.classify_pause(None, ack={"pair_id": "id0", "paused": True}) == "unknown"
    assert g.acknowledged(pair("id0", "app", run_state="Pending", status="Pending"),
                          {"pair_id": "id0", "paused": True}) is False


def test_a_running_pair_is_running_not_paused_and_a_requested_pause_waits_for_its_ack(hostlib):
    g = hostlib
    running = pair("id0", "app", run_state="Running", status="Synced")
    assert g.classify_pause(running) == "running"
    assert g.classify_pause(running, requested=True) == "running"
    stopped = pair("id0", "app", run_state="Stopped", status="Stopped")
    assert g.classify_pause(stopped) == "unknown"                      # paused externally: not the guard's pause
    assert g.classify_pause(stopped, requested=True) == "pause_requested"
    assert g.classify_pause(stopped, requested=True, ack={"pair_id": "id0", "paused": True}) == "paused"


def test_the_pause_status_reports_detection_and_pause_separately(hostlib):
    g = hostlib
    r = reg({"app": MEGA_UNIT})
    refused = g.pause_status(r, "app", rows=None, view_roots=(ROOT,))
    assert refused == {"ok": False, "reason": "pairs-unavailable", "state": "unsupported",
                       "acked": False, "scope": {"ok": False, "reason": "pairs-unavailable"}}
    stopped = pair("id0", "app", run_state="Stopped", status="Stopped")
    mid = g.pause_status(r, "app", rows=[stopped], requested=True, view_roots=(ROOT,))
    assert mid["ok"] is True and mid["state"] == "pause_requested" and mid["acked"] is False
    done = g.pause_status(r, "app", rows=[stopped], requested=True, view_roots=(ROOT,),
                          ack={"pair_id": "id0", "paused": True})
    assert done["state"] == "paused" and done["acked"] is True and done["reason"] is None
    assert g.is_paused(r, "app", rows=[stopped], view_roots=(ROOT,), ack={"pair_id": "id0", "paused": True}) is True
    assert g.is_paused(r, "app", rows=[pair("id0", "app")], view_roots=(ROOT,), ack={"pair_id": "id0", "paused": True}) is False


# ---------------------------------------------------------------------------------------------------- the real registry shapes

def test_the_reported_states_are_the_designs_own_ui_words(hostlib):
    g = hostlib
    # "show health in Studio" / "pause only the affected project": would pause, pause requested, paused
    # (acknowledged per backend), partial or failed, unsupported, and unknown - the UI's tokens, not the module's own
    assert set(g.STATES) >= {"would_pause", "pause_requested", "paused", "partial", "failed", "unsupported", "unknown"}
    assert "pause-requested" not in g.STATES and "would-pause" not in g.STATES
    # a scope refusal reports as the design's "unsupported", never as a silent success
    unsupported = g.pause_status(reg({"app": MEGA_UNIT}), "app", view_roots=(ROOT,))
    assert unsupported["ok"] is False and unsupported["state"] == "unsupported" and unsupported["acked"] is False

def test_the_seeded_registry_units_resolve_against_the_same_rules(hostlib):
    g = hostlib
    seed = json.loads(open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "sync", "units.json"), encoding="utf-8-sig").read())
    r = reg(seed["units"], seed["projects"])
    # every rig-owned unit with a real backend is refused, what its kind says
    rig_owned = [k for k, u in r["units"].items() if u.get("rig_owned")]
    assert rig_owned, "the seed has rig-owned units"
    for key in rig_owned:
        scope = g.guarded_scope(r, key, rows=[], view_roots=(ROOT,))
        assert scope["ok"] is False, (key, scope)
        if str(r["units"][key].get("kind") or "") in ("megacmd", "rclone"):
            assert scope["reason"] == "rig-owned", key
    # a not-configured unit (kind none) is refused
    bare = [k for k, u in r["units"].items() if str(u.get("kind") or "") in ("", "none")]
    assert bare, "the seed has a kind:none unit"
    assert g.guarded_scope(r, bare[0], rows=[], view_roots=(ROOT,))["reason"] == "not-configured"
    # one megacmd unit with a single matching pair and no coverage overlap is guarded
    owned = {proj.get("unit") for proj in r["projects"].values() if isinstance(proj, dict)}
    megas = [k for k, u in r["units"].items()
             if str(u.get("kind") or "") == "megacmd" and not u.get("rig_owned")]
    guarded = [k for k in megas if not any(o.startswith(k + "/") or k.startswith(o + "/") for o in r["units"] if o != k)]
    assert guarded, "the seed has a pausable megacmd unit"
    key = sorted(owned | set(guarded))[0] if owned & set(guarded) else sorted(guarded)[0]
    scope = g.guarded_scope(r, key, rows=[pair("seed0", key)], view_roots=(ROOT,))
    assert scope["ok"] is True and scope["pair"]["id"] == "seed0", scope
