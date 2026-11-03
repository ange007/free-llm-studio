"""The nightly vzdump job runs after boot when its slot fell in an outage: the hypervisor installer sets `--repeat-missed 1` on rig-nightly.

serv1 was down across the 03:30 run on 2026-11-02 and no archive was made: Proxmox starts a missed job at boot only with repeat-missed 1.
The job predates the installer, so the installer changes it with `pvesh set` (its own step, with undo); the live job is changed by running it.
"""
import json

import conftest


def load():
    return conftest._load_module_from_path(conftest.REPO_ROOT + "/rig/state-backup-hypervisor.py", "sb_hv_repeat", {})


def recorded_nightly():
    jobs = json.load(open(conftest.REPO_ROOT + "/tests/fixtures/pvesh-cluster-backup-jobs.json", encoding="utf-8"))
    return [j for j in jobs if j["id"] == "rig-nightly"][0]


class Ctx:
    def __init__(self, jobs):
        self.jobs = jobs
        self.calls = []

    def run(self, argv, **kw):
        self.calls.append(argv)
        out = json.dumps(list(self.jobs.values())) if argv[:3] == ["pvesh", "get", "/cluster/backup"] else ""
        return type("D", (), {"returncode": 0, "stdout": out})()


def step(mod):
    return [s for s in mod.STEPS if s["do"] is mod.repeat_do][0]


def test_the_nightly_job_is_set_to_run_after_boot_when_its_slot_was_missed():
    mod = load()
    nightly = recorded_nightly()
    assert nightly["repeat-missed"] == 0                      # the recorded live job: the thing to change
    ctx = Ctx({"rig-nightly": nightly})
    assert not step(mod)["done"](ctx)
    step(mod)["do"](ctx)
    argv = ctx.calls[-1]
    assert argv == ["pvesh", "set", "/cluster/backup/rig-nightly", "--repeat-missed", "1"]
    assert not [c for c in ctx.calls if "delete" in c or "create" in c]


def test_the_step_is_done_once_set_or_when_there_is_no_nightly_job():
    mod = load()
    assert step(mod)["done"](Ctx({"rig-nightly": dict(recorded_nightly(), **{"repeat-missed": 1})}))
    assert step(mod)["done"](Ctx({}))


def test_the_step_undoes_to_the_old_value_and_only_touches_rig_nightly():
    mod = load()
    ctx = Ctx({"rig-nightly": recorded_nightly()})
    step(mod)["undo"](ctx)
    assert ctx.calls == [["pvesh", "set", "/cluster/backup/rig-nightly", "--repeat-missed", "0"]]


def test_repeat_missed_is_an_option_the_recorded_pvesh_usage_accepts():
    import re
    text = open(conftest.REPO_ROOT + "/tests/fixtures/pvesh-cluster-backup-usage.txt", encoding="utf-8").read()
    assert "repeat-missed" in set(re.findall(r"(?m)^  --([a-z][a-z-]*)\b", text))
