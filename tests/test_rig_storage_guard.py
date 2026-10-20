"""rig-host-2026-09-30-backups-failed-for-two-days-and-nobody-saw, item (2): a daily check that warns
before the thin pool, serv1's own disk, the backup storage or a guest's root filesystem actually fills.

Measured live on serv1, 2026-09-30: thin pool `pve/data` at 76% (lvcreate had already warned that the
sum of thin volume sizes, 515 GiB, exceeds the 338 GiB pool), backup storage `/mnt/backup` at 60%, serv1
root 20%, CT 109 root 53% - all under this guard's own limits, which this suite pins down directly
rather than re-measuring live every run.

devtools-stacks/host-scripts/rig-storage-guard has no test coverage before this (a brand-new script);
every `run()` call (lvs/df/pct/qm) is stubbed by monkeypatching the module's own `run()` wrapper, so
each unit here drives the real parsing and threshold logic unmodified.
"""
import conftest

MODULE_PATH = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-storage-guard"


def _load():
    return conftest._load_module_from_path(MODULE_PATH, "rig_storage_guard", {})


LVS_OK = "  data             76.49  3.12  \n  backup           57.60        \n"
LVS_DATA_OVER = "  data             81.20  3.12  \n"
LVS_META_OVER = "  data             76.49  65.00  \n"
DF_OK = "Filesystem     1024-blocks     Used Available Capacity Mounted on\n/dev/sda1  1  1  1  20% /\n"
DF_OVER = "Filesystem     1024-blocks     Used Available Capacity Mounted on\n/dev/sda1  1  1  1  90% /\n"


def test_thin_pool_percent_parses_lvs_output():
    mod = _load()
    mod.run = lambda cmd, timeout=30: (0, LVS_OK, "")
    data, meta, err = mod.thin_pool_percent("pve/data")
    assert (data, meta, err) == (76.49, 3.12, "")


def test_thin_pool_percent_reports_a_missing_lv():
    mod = _load()
    mod.run = lambda cmd, timeout=30: (0, "  backup 57.60\n", "")
    data, meta, err = mod.thin_pool_percent("pve/data")
    assert data is None and meta is None
    assert "not found" in err


def test_df_percent_parses_real_df_dash_p_output():
    mod = _load()
    mod.run = lambda cmd, timeout=30: (0, DF_OK, "")
    pct, err = mod.df_percent("/")
    assert (pct, err) == (20.0, "")


def test_guest_root_percent_skips_a_stopped_guest():
    mod = _load()

    def fake_run(cmd, timeout=30):
        if cmd[:2] == ["pct", "status"]:
            return 0, "status: stopped", ""
        raise AssertionError("should not shell out further for a stopped guest: %r" % (cmd,))

    mod.run = fake_run
    pct, err = mod.guest_root_percent("103")
    assert pct is None
    assert "not running" in err


def test_guest_root_percent_reads_a_running_container():
    mod = _load()

    def fake_run(cmd, timeout=30):
        if cmd[:2] == ["pct", "status"]:
            return 0, "status: running", ""
        if cmd[:3] == ["pct", "exec", "109"]:
            return 0, DF_OVER, ""
        raise AssertionError("unexpected command: %r" % (cmd,))

    mod.run = fake_run
    pct, err = mod.guest_root_percent("109")
    assert (pct, err) == (90.0, "")


def test_guest_root_percent_reads_a_running_vm_via_guest_agent_json():
    mod = _load()
    import json

    def fake_run(cmd, timeout=30):
        if cmd[:2] == ["pct", "status"]:
            return 1, "", "not a container"
        if cmd[:2] == ["qm", "status"]:
            return 0, "status: running", ""
        if cmd[:3] == ["qm", "guest", "exec"]:
            return 0, json.dumps({"exitcode": 0, "out-data": DF_OVER}), ""
        raise AssertionError("unexpected command: %r" % (cmd,))

    mod.run = fake_run
    pct, err = mod.guest_root_percent("105")
    assert (pct, err) == (90.0, "")


def test_collect_is_clean_when_every_number_is_measured_and_under_limit():
    mod = _load()

    def fake_run(cmd, timeout=30):
        if cmd[0] == "lvs":
            return 0, LVS_OK, ""
        return 0, DF_OK, ""            # both df / and df /mnt/backup read 20%, under every limit

    mod.run = fake_run
    problems = mod.collect([], "pve/data", "/mnt/backup")
    assert problems == []


def test_collect_flags_thin_pool_data_over_80_percent():
    mod = _load()

    def fake_run(cmd, timeout=30):
        if cmd[0] == "lvs":
            return 0, LVS_DATA_OVER, ""
        return 0, DF_OK, ""

    mod.run = fake_run
    problems = mod.collect([], "pve/data", "/mnt/backup")
    assert len(problems) == 1
    assert "data 81.2%" in problems[0][0]


def test_collect_flags_thin_pool_metadata_over_60_percent():
    mod = _load()

    def fake_run(cmd, timeout=30):
        if cmd[0] == "lvs":
            return 0, LVS_META_OVER, ""
        return 0, DF_OK, ""

    mod.run = fake_run
    problems = mod.collect([], "pve/data", "/mnt/backup")
    assert len(problems) == 1
    assert "metadata 65.0%" in problems[0][0]


def test_collect_names_a_guest_over_the_limit():
    mod = _load()

    def fake_run(cmd, timeout=30):
        if cmd[0] == "lvs":
            return 0, LVS_OK, ""
        if cmd[:2] == ["df", "/"] or (cmd[0] == "df" and cmd[1] != "/mnt/backup"):
            return 0, DF_OK, ""
        if cmd[:2] == ["df", "/mnt/backup"]:
            return 0, DF_OK, ""
        if cmd[:2] == ["pct", "status"]:
            return 0, "status: running", ""
        if cmd[:3] == ["pct", "exec", "109"]:
            return 0, DF_OVER, ""
        raise AssertionError(cmd)

    mod.run = fake_run
    problems = mod.collect(["109"], "pve/data", "/mnt/backup")
    assert len(problems) == 1
    assert "guest 109 root filesystem 90%" in problems[0][0]


def test_main_sends_exactly_one_notify_call_naming_every_problem(monkeypatch):
    mod = _load()
    sent = []
    monkeypatch.setattr(mod, "notify", lambda text, severity="warning", kind="": sent.append(text) or 0)
    monkeypatch.setattr(mod, "thin_pool_percent", lambda pool: (81.2, 3.0, ""))
    monkeypatch.setattr(mod, "collect", lambda guests, pool, backup: [
        ("thin pool pve/data data 81.2% (limit 80%)", ""), ("guest 109 root filesystem 90% (limit 85%)", "")])
    rc = mod.main(["--quiet"])
    assert rc == 0
    assert len(sent) == 1
    assert "thin pool pve/data data 81.2%" in sent[0]
    assert "guest 109 root filesystem 90%" in sent[0]


def test_main_sends_nothing_when_every_threshold_is_ok(monkeypatch):
    mod = _load()
    sent = []
    monkeypatch.setattr(mod, "notify", lambda text, severity="warning", kind="": sent.append(text) or 0)
    monkeypatch.setattr(mod, "thin_pool_percent", lambda pool: (81.2, 3.0, ""))
    monkeypatch.setattr(mod, "collect", lambda guests, pool, backup: [])
    rc = mod.main(["--quiet"])
    assert rc == 0
    assert sent == []


def test_main_sends_each_critical_alone_and_the_warnings_together(monkeypatch):
    mod = _load()
    sent = []
    monkeypatch.setattr(mod, "notify", lambda text, severity="warning", kind="storage-threshold": sent.append((severity, kind)) or 0)
    monkeypatch.setattr(mod, "collect", lambda guests, pool, backup: [
        ("thin pool pve/data data 93.0% (critical from 90%)", "pool"),
        ("guest 109 root filesystem 100% (critical from 95%)", "guest-109"),
        ("backup storage /mnt/backup 88% (limit 85%)", "")])
    assert mod.main(["--quiet"]) == 0
    assert sent == [("critical", "storage-critical:pool"), ("critical", "storage-critical:guest-109"),
                    ("warning", "storage-threshold")]


def _collect_with(mod, pool_line, root_pct, guest_pct=None):
    def fake_run(cmd, timeout=30):
        if cmd[0] == "lvs":
            return 0, pool_line, ""
        if cmd[:2] == ["pct", "status"]:
            return 0, "status: running", ""
        if cmd[:3] == ["pct", "exec", "109"]:
            return 0, (DF_OK.replace("20%", "%d%%" % guest_pct) if guest_pct is not None else ""), ""
        if cmd[-1] == "/mnt/backup":
            return 0, DF_OK, ""
        return 0, DF_OK.replace("20%", "%d%%" % root_pct), ""
    mod.run = fake_run
    return mod.collect(["109"] if guest_pct is not None else [], "pve/data", "/mnt/backup")


def test_the_thresholds_of_critical_are_ninety_for_the_pool_and_ninety_five_for_a_root():
    mod = _load()
    assert [k for _t, k in _collect_with(mod, "  data  89.9  3.0\n", 94)] == ["", ""]
    assert [k for _t, k in _collect_with(mod, "  data  90.0  3.0\n", 95, 95)] == ["pool", "serv1-root", "guest-109"]


def test_a_critical_sentence_names_where_it_turns_critical():
    mod = _load()
    (text, key), = _collect_with(mod, "  data  76.0  3.0\n", 96)
    assert key == "serv1-root" and text == "serv1 root filesystem 96% (critical from 95%)"


def _slots(mod, used_gb, cap_gb=8, rc=0):
    mod.run = lambda cmd, timeout=30: (rc, '{"used_bytes": %d, "cap_bytes": %d, "slots": 5}' % (used_gb * 1e9, cap_gb * 1e9), "")


def test_the_slot_line_appears_only_above_half_the_cap():
    mod = _load()
    _slots(mod, 4)
    assert mod.slot_usage() == ""
    _slots(mod, 5)
    assert mod.slot_usage() == "test slots on 109 take 5.0 GB of their 8 GB cap (5 slots)"


def test_the_slot_line_is_silent_when_109_cannot_answer():
    mod = _load()
    mod.run = lambda cmd, timeout=30: (1, "", "guest is not running")
    assert mod.slot_usage() == ""
    _slots(mod, 7, rc=1)
    assert mod.slot_usage() == ""
