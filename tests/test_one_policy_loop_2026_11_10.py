"""The policy writers are stages of the core's one loop (rig-model-2026-10-05-one-policy-loop-on-the-routers-own-features, s1-s2).

The proof of the loop is the core's own plain script, `core/tests/policy-loop.py`: the deciders' changes in one write, one planner run with its
real exit code for every decider that asked, a measurer's two runs, a failing stage failing alone, a stage's own arguments and environment, and
nothing changed outside the loop. Here: that script and the core's timer check pass on this checkout's core, the ten timers the loop replaced are
gone from the core and are skips for rig-ship (which never removes a live file), and rig/policy-loop-cutover takes its list from rig-ship's.
Run it on CT 109 (`rig/slot-test`).
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, "core")


def _ship():
    loader = importlib.machinery.SourceFileLoader("rig_ship_policy_loop", os.path.join(ROOT, "rig", "rig-ship"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def _core_script(name):
    done = subprocess.run([sys.executable, os.path.join(CORE, "tests", name)], capture_output=True, text=True, timeout=300, cwd=CORE)
    return done.returncode, done.stdout + done.stderr


def test_the_pinned_core_runs_the_policy_writers_as_one_loop():
    code, out = _core_script("policy-loop.py")
    assert code == 0 and "all ok" in out, out[-4000:]


def test_the_pinned_cores_timers_still_count_from_their_own_start():
    code, out = _core_script("timers-count-from-their-own-start.py")
    assert code == 0, out[-3000:]


def test_the_retired_timers_are_gone_from_the_core_and_are_skips_for_rig_ship():
    ship = _ship()
    retired = ship._names(ship.POLICY_LOOP_RETIRED)
    assert len(retired) == 10
    manifest = open(os.path.join(CORE, "install", "manifest.tsv"), encoding="utf-8").read()
    for rel in retired:
        assert not os.path.exists(os.path.join(CORE, rel)), rel
        assert "\n" + rel + "\t" not in manifest, rel
        for path in ("core/" + rel, "devtools-stacks/" + rel):
            res = ship.resolve(path)
            assert res.kind == "skip" and "policy-loop-cutover" in res.reason, (path, res)
        # its service stays, shipped and hooked like every other: a run by hand
        service = rel.rsplit("/", 1)[-1][:-len(".timer")] + ".service"
        assert ship.resolve("core/" + rel[:-len(".timer")] + ".service").kind == "files", service
    loop = {p: [(t.host, t.live) for t in ship.resolve(p).targets] for p in
            ("core/litellm/model-policy", "core/systemd/model-policy.service", "core/systemd/model-policy.timer")}
    assert loop == {"core/litellm/model-policy": [("104", "/usr/local/bin/model-policy")],
                    "core/systemd/model-policy.service": [("104", "/etc/systemd/system/model-policy.service")],
                    "core/systemd/model-policy.timer": [("104", "/etc/systemd/system/model-policy.timer")]}
    hooks = {(t.host, t.live) for t in ship.resolve(ship.ONFAILURE_SHARED).targets}
    assert ("104", "/etc/systemd/system/model-policy.service.d/10-rig-onfailure.conf") in hooks


def test_the_cutover_reads_rig_ships_list_and_runs_only_committed():
    text = open(os.path.join(ROOT, "rig", "policy-loop-cutover"), encoding="utf-8").read()
    assert 'bash "$here/guard-committed" "$0"' in text and "module.POLICY_LOOP_RETIRED" in text
    assert "enable --now model-policy.timer" in text and "/var/backups/rig-retired/" in text and "--rollback" in text
    done = subprocess.run(["bash", "-n", os.path.join(ROOT, "rig", "policy-loop-cutover")], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
