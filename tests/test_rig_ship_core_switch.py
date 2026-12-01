# -*- coding: utf-8 -*-
"""Step 1c of docs/research/2026-10-18-core-as-a-dependency-design.md: adding `core/` byte-equal to the rig copies writes nothing.

The switch is one commit that adds the pinned core (`core/` and `core.pin`). rig-ship must read every file of it as `already live`:
each core path has the live targets of the rig copy it equals, the stdlib helpers of `core/lib/` keep the rig copies' four places, the
planner goes through its installer, a core file this rig never installs is a skip with a reason, and an installer that would only
re-lay the same bytes is not run. The files are the real ones of this checkout (`rig/core-bound.txt`); only git and the hosts are fake.
"""
import os

import pytest

import conftest
from test_rig_ship import BASE_SHA, CORE_COMMIT, CORE_TREE, DS, NEW_SHA, PIN_TEXT, FakeGit, _plan_of, rs, run_main

BOUND_LIST = os.path.join(conftest.REPO_ROOT, "rig", "core-bound.txt")
# Where the free-llm repo holds each kind of file (the layout of its port branch): the stdlib helpers and the shared modules in
# lib/, the gateway modules, tools and their own units in litellm/, the other units in systemd/, the example policy in policy/.
CORE_LIB_NAMES = tuple(sorted(n for n in os.listdir(os.path.join(conftest.REPO_ROOT, "core", "lib")) if n.endswith(".py")))   # the pinned core's own lib/
CORE_ONLY = ("core/README.md", "core/install.sh", "core/install/manifest.tsv", "core/install/hooks.env.example", "core/tests/x.py",
             "core/litellm/ollama-watchdog", "core/systemd/ollama-watchdog.timer", "core/litellm/model-audit")


def bound_core_paths():
    """The gateway files of the pinned core, as rig/core-bound.txt lists them (core/ paths: the old copies are gone, step 2)."""
    with open(BOUND_LIST, encoding="utf-8") as fh:
        return [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]


def bound_old_paths():
    """The devtools-stacks/ path each of them had before the pin, through rig-ship's own table."""
    return [rs.core_to_old(path) for path in bound_core_paths()]


def core_placement(old):
    """devtools-stacks/<p> of a core-bound file -> the core/ path the core repo holds it at."""
    rel, name = old[len(DS):], old.rsplit("/", 1)[-1]
    if name in CORE_LIB_NAMES and not rel.startswith("litellm/modelplan/"):
        return "core/lib/" + name
    if name == "providers.example.yaml":
        return "core/policy/" + name
    if rel == "rig-update/pins/litellm.lock":           # the core's lock lands where the studio's interim copy did (rig-ship's row)
        return "core/litellm/litellm.lock"
    return "core/" + rel


def switch(delete_old=False, pin=False):
    """(changes, blobs, trees) of 'add core/ byte-equal to the rig copies', the bytes read from this checkout."""
    changes, blobs, trees = [], {}, {}
    for core in bound_core_paths():
        with open(os.path.join(conftest.REPO_ROOT, *core.split("/")), "rb") as fh:
            data = fh.read()
        old = rs.core_to_old(core)
        blobs[(BASE_SHA, old)] = data
        blobs[(NEW_SHA, core)] = data
        changes.append(("A", core))
        if delete_old:
            changes.append(("D", old))
        else:
            blobs[(NEW_SHA, old)] = data
    for path in CORE_ONLY:
        changes.append(("A", path))
        blobs[(NEW_SHA, path)] = b"core only\n"
    if pin:
        blobs[(NEW_SHA, "core.pin")] = PIN_TEXT
        trees[(NEW_SHA, "core")] = CORE_TREE
    return changes, blobs, trees


def live_of_base(blobs):
    """What the hosts hold: the rig copy at the base commit, whichever of its targets is asked."""
    def live(tr, items, tolerant=False):
        return {(i.host, i.live): rs.md5_of(blobs[(BASE_SHA, rs.core_to_old(i.path) or i.path)]) for i in items}
    return live


def test_every_core_bound_file_has_one_core_path_that_maps_back_onto_it():
    cores = bound_core_paths()
    assert len(cores) >= 150
    for old in bound_old_paths():
        core = core_placement(old)              # derived from the old path alone: a second opinion on rig-ship's table
        assert core in cores, (old, core)
        assert rs.core_to_old(core) == old, (core, rs.core_to_old(core), old)
        assert core in rs.old_to_core(old) and rs.counterparts(core) == [old]


def test_the_helpers_of_core_lib_have_the_targets_of_the_rig_copies_and_never_run_the_rigcore_installer():
    for core, old in (("core/lib/envfile.py", DS + "host-scripts/envfile.py"),
                      ("core/lib/filestore.py", DS + "rig-core/rigcore/common/filestore.py"),
                      ("core/lib/pkginstall.py", DS + "rig-core/pkginstall.py")):
        assert rs.core_to_old(core) == old and rs.resolve(core).kind == "files"
        assert rs.resolve(core).targets == rs.resolve(old).targets and rs.resolve(core).installers == ()
    assert rs.resolve(DS + "rig-core/pkginstall.py").installers == ("rigcore",)             # the rig's own copy still does
    assert [(t.host, t.live) for t in rs.resolve("core/lib/pkginstall.py").targets] == [("104", "/usr/local/lib/free-llm/pkginstall.py")]
    assert [(t.host, t.live) for t in rs.resolve("core/lib/filestore.py").targets] == [
        ("104", "/etc/litellm/filestore.py"), ("104", "/usr/local/lib/free-llm/filestore.py"),
        ("105", "/usr/local/lib/filestore.py"), ("109", "/root/.openhands-canvas/hooks/filestore.py"), ("109", "/usr/local/lib/filestore.py"),
        ("serv1", "/usr/local/lib/filestore.py")]
    assert len(rs.resolve("core/lib/envfile.py").targets) == 5          # serv1 has it beside rigconf since s2 (design 2026-10-25)


def test_the_rest_of_core_lib_lands_where_the_gateway_modules_import_it_from():
    for name in ("env.py", "notify.py"):
        assert [(t.host, t.live, t.role) for t in rs.resolve("core/lib/" + name).targets] == [
            ("104", "/usr/local/lib/free-llm/" + name, "write")], name


def test_the_four_modules_that_moved_from_core_lib_to_core_litellm_install_beside_the_tools_and_their_old_path_is_a_skip():
    # core 2026-11-21: budget_gate, prune_guard, rating_match, tool_probe sit in core/litellm (installed in /etc/litellm), day_calendar is new there.
    # The old live copies in /usr/local/lib/free-llm are retired by the ship from the core's install/retired.tsv (tests/test_rig_ship_core_retired_2026_11_21.py).
    for name in ("budget_gate.py", "prune_guard.py", "rating_match.py", "tool_probe.py", "day_calendar.py"):
        assert [(t.host, t.live, t.role) for t in rs.resolve("core/litellm/" + name).targets] == [("104", "/etc/litellm/" + name, "write")], name
    for name in ("budget_gate.py", "prune_guard.py", "rating_match.py", "tool_probe.py"):
        blobs = {("sha", "core/litellm/" + name): b"x"}
        class G:
            def blob(self, rev, path):
                return blobs.get((rev, path))
        assert rs.moved_twin(G(), "sha", "core/lib/" + name) == "core/litellm/" + name
        assert rs.moved_twin(G(), "sha", "core/lib/other.py") is None
        plan = rs.build_plan([("D", "core/lib/" + name)], moved_to=lambda p: rs.moved_twin(G(), "sha", p))
        assert plan.refusals == [] and plan.skips == [("core/lib/" + name, "moved to core/litellm/" + name)]


def test_the_planner_resolves_through_core_litellm_to_the_planner_installer():
    entry, chain = rs.resolve("core/litellm/model-plan"), rs.resolve("core/litellm/modelplan/chain.py")
    assert entry.installers == ("modelplan",) and [(t.live, t.role) for t in entry.targets] == [
        ("/usr/local/lib/free-llm/modelplan/_entry.py", "check")]
    assert chain.installers == ("modelplan",) and chain.targets == []
    assert rs.resolve("core/litellm/modelplan/moves.json").installers == ("modelplan",)
    assert [(t.live, t.role) for t in rs.resolve("core/litellm/model-plan-launcher").targets] == [("/usr/local/bin/model-plan", "write")]
    assert [(t.live, t.role) for t in rs.resolve("core/litellm/modelplan-install").targets] == [("/usr/local/bin/modelplan-install", "write")]


def test_core_files_this_rig_never_installs_are_skips_with_a_reason_and_an_unknown_one_is_refused():
    for path in ("core/litellm/ollama-watchdog", "core/systemd/ollama-watchdog.service", "core/systemd/ollama-watchdog.timer",
                 "core/litellm/model-audit", "core/install/manifest.tsv", "core/install/hooks.env.example", "core/CHANGELOG.md"):
        res = rs.resolve(path)
        assert res.kind == "skip" and res.reason, path
    # The pin d456f3775 -> 2972ae94 landed the core's release library and its own release tool, and its local-probes/ (print-only
    # measurements for a live gateway host, run by hand - core/local-probes/README.md). Each is a path of this checkout's core/, so
    # a file that leaves the core fails here instead of leaving a skip row no changed tree can reach.
    for path in ("core/lib/release.py", "core/tools/release", "core/tools/releasecut.py", "core/local-probes/README.md",
                 "core/local-probes/task-analysis-bench.py", "core/local-probes/task-analysis-bench-lanes.py",
                 "core/local-probes/local-task-analysis-real.py"):
        assert os.path.isfile(os.path.join(conftest.REPO_ROOT, *path.split("/"))), path
        res = rs.resolve(path)
        assert res.kind == "skip" and res.reason, (path, res)
    assert rs.resolve("core/lib/filestore.py").kind == "files", "a deployable core file is a write, not a skip"
    assert rs.resolve("core/litellm/a-new-core-tool").kind == "refuse" and rs.resolve("core/systemd/a-new.timer").kind == "refuse"
    assert rs.resolve("core/unknown/thing").kind == "refuse"


def test_the_planner_installer_is_staged_from_core_litellm_when_the_commit_has_core():
    paths, core = rs.modelplan_sources(True)
    assert core == ("core", "litellm", DS) and DS + "litellm" not in paths and DS + "rig-core" in paths
    paths, core = rs.modelplan_sources(False)
    assert core is None and paths == [DS + "litellm", DS + "rig-core"]


def test_an_archive_of_a_subtree_under_a_prefix_lays_core_litellm_where_the_installer_reads_it(monkeypatch):
    seen = []
    monkeypatch.setattr(rs.subprocess, "Popen", lambda argv, **kw: seen.append(argv))
    rs.Git("/r").archive_stream("abc", ["litellm"], prefix=DS, subtree="core")
    rs.Git("/r").archive_stream("abc", ["x", "y"])
    assert seen[0] == ["git", "-C", "/r", "archive", "--format=tar", "--prefix=" + DS, "abc:core", "--", "litellm"]
    assert seen[1] == ["git", "-C", "/r", "archive", "--format=tar", "abc", "--", "x", "y"]


def test_an_installer_that_only_has_moved_equal_files_to_lay_is_dropped():
    plan = rs.build_plan([("A", "core/litellm/modelplan/chain.py"), ("A", "core/litellm/modelplan/cli.py"), ("A", "core/litellm/model-guard")])
    assert plan.installers == ["modelplan"]
    assert plan.inst_paths == {"modelplan": ["core/litellm/modelplan/chain.py", "core/litellm/modelplan/cli.py"]}
    assert rs.drop_idle_installers(plan, lambda p: True).installers == []
    assert rs.drop_idle_installers(plan, lambda p: p.endswith("cli.py")).installers == ["modelplan"]      # one real change keeps it
    assert rs.drop_idle_installers(rs.Plan([], ["rigcore"], [], []), lambda p: True).installers == ["rigcore"]   # no record: untouched


def test_adding_core_byte_equal_reads_already_for_every_file_and_writes_nothing(monkeypatch, capsys):
    changes, blobs, trees = switch()
    rc = run_main(monkeypatch, FakeGit(changes, blobs, trees=trees), ["NEW", "--dry-run"], live=live_of_base(blobs))
    out = capsys.readouterr().out
    plan = _plan_of(out)
    expected = {(t.host, t.live) for _st, p in changes for t in rs.resolve(p).targets}
    assert rc == 0 and "DRIFT" not in out and "REFUSED" not in out and "installer:" not in out
    assert len(expected) >= 120 and set(plan) == expected                    # every target of every file, each once
    assert set(plan.values()) == {"already"}, sorted(k for k, v in plan.items() if v != "already")
    for skipped in ("core/litellm/ollama-watchdog", "core/litellm/model-audit", "core/install/manifest.tsv"):
        assert "skip %s (" % skipped in out


def test_adding_core_and_deleting_the_old_copies_is_the_same_thing(monkeypatch, capsys):
    changes, blobs, trees = switch(delete_old=True)
    rc = run_main(monkeypatch, FakeGit(changes, blobs, trees=trees), ["NEW", "--dry-run"], live=live_of_base(blobs))
    out = capsys.readouterr().out
    assert rc == 0 and "REFUSED" not in out and "installer:" not in out and set(_plan_of(out).values()) == {"already"}
    assert out.count("(moved to core/") == len(bound_old_paths())


def test_with_the_pin_the_switch_ship_writes_core_pin_and_nothing_else(monkeypatch, capsys):
    changes, blobs, trees = switch(pin=True)
    live = live_of_base(blobs)
    ran, recorded = [], []

    class Tr:
        def run(self, host, script, stdin=None, timeout=0):
            ran.append((host, script))
            if script == "date +%s":
                return 0, "1700000000\n"
            if "mktemp" in script:
                return 0, "WROTE /etc/litellm/CORE_PIN\n"
            if "NOW-HTTP" in script:
                return 0, "TB-oh-telegram 0\nTB-review-server 0\nNOW-HTTP 200\nRIGCORE x\n"
            return 0, "GATEWAY-HTTP 200\nMODELPLAN x\nCORE_PIN %s\n" % CORE_COMMIT

        def pipe(self, *a, **k):
            raise AssertionError("something was staged")

    monkeypatch.setattr(rs, "Transport", Tr)
    git = FakeGit(changes, blobs, trees=trees)
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], live=live, pin_live=lambda tr, tolerant=False: None) == 0
    plan = _plan_of(capsys.readouterr().out)
    assert plan.pop(("104", rs.CORE_PIN_LIVE)) == "write" and set(plan.values()) == {"already"}
    rc = run_main(monkeypatch, git, ["NEW", "--yes"], live=live, pin_live=lambda tr, tolerant=False: None,
                  record=lambda *a, **k: recorded.append(a[1]))
    out = capsys.readouterr().out
    assert rc == 0 and recorded == [NEW_SHA], out
    writes = [s for h, s in ran if "mktemp" in s]
    assert len(writes) == 1 and "f=/etc/litellm/CORE_PIN" in writes[0]
    assert not [s for h, s in ran if "bak-$D" in s or "modelplan-install" in s or "rig-core/install" in s or "systemctl" in s]
    assert "CORE_PIN on 104: %s OK" % CORE_COMMIT[:12] in out and "MISMATCH" not in out


def test_a_core_file_that_really_changed_is_a_write_and_the_planner_installer_runs_only_for_a_planner_change(monkeypatch, capsys):
    changes, blobs, trees = switch()
    blobs[(NEW_SHA, "core/litellm/model-guard")] += b"# changed\n"
    run_main(monkeypatch, FakeGit(changes, blobs, trees=trees), ["NEW", "--dry-run"], live=live_of_base(blobs))
    out = capsys.readouterr().out
    plan = _plan_of(out)
    assert plan[("104", "/usr/local/bin/model-guard")] == "write" and list(plan.values()).count("write") == 1 and "installer:" not in out
    blobs[(NEW_SHA, "core/litellm/modelplan/chain.py")] += b"# changed\n"
    run_main(monkeypatch, FakeGit(changes, blobs, trees=trees), ["NEW", "--dry-run"], live=live_of_base(blobs))
    assert "installer: LXC 104: modelplan-install" in capsys.readouterr().out
    blobs[(NEW_SHA, "core/lib/filestore.py")] += b"# changed\n"
    run_main(monkeypatch, FakeGit(changes, blobs, trees=trees), ["NEW", "--dry-run"], live=live_of_base(blobs))
    out = capsys.readouterr().out
    assert "rig-core/install" not in out and "CT 109: quiesce" not in out and list(_plan_of(out).values()).count("write") == 7   # + the hooks' copy


def test_step_2_deleting_the_old_copies_beside_a_pinned_core_is_all_skips_and_writes_nothing(monkeypatch, capsys):
    """The commit that removes the rig's copies of the gateway files (design step 2): the base holds both places, the commit only core/. Every
    deleted copy is a skip because its twin is at the commit - never a delete on a host and never a refusal - and the two helpers rigcore keeps
    are not in the commit at all. No file to write, no installer, nothing on any host asked."""
    kept = ("devtools-stacks/rig-core/rigcore/common/filestore.py", "devtools-stacks/rig-core/pkginstall.py")
    changes, blobs, trees = [], {}, {}
    for core in bound_core_paths():
        old = rs.core_to_old(core)
        with open(os.path.join(conftest.REPO_ROOT, *core.split("/")), "rb") as fh:
            data = fh.read()
        blobs[(BASE_SHA, old)] = blobs[(BASE_SHA, core)] = blobs[(NEW_SHA, core)] = data
        if old in kept:
            blobs[(NEW_SHA, old)] = data
        else:
            changes.append(("D", old))
    blobs[(NEW_SHA, "core.pin")] = PIN_TEXT
    trees[(NEW_SHA, "core")] = CORE_TREE
    rc = run_main(monkeypatch, FakeGit(changes, blobs, trees=trees), ["NEW", "--dry-run"], live=lambda *a, **k: pytest.fail("a host was asked"))
    out = capsys.readouterr().out
    assert len(changes) == len(bound_core_paths()) - 2 and len(changes) >= 150
    assert rc == 0 and "REFUSED" not in out and "DRIFT" not in out and "installer:" not in out
    assert not [ln for ln in out.splitlines() if " -> " in ln and not ln.startswith("RECORD")]      # no row for any host
    assert out.count("(moved to core/") == len(changes)
    assert "nothing to put on a host (every changed file is a skip)" in out
