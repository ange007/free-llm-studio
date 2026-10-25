"""rig-host-2026-10-11-the-app-host-root-disk-is-full: VM 105's root disk reached 100%. These pin the bound that keeps it
from filling again, and the guard that has to say so without sitting in `systemctl --failed` for it.

 - rig-apphost-gc (hourly, on 105): idle test slots go (slotenv.gc, whose selection - idle / in use / cap order - is
   pinned in test_slotenv), docker's build cache is cut to a cap and dangling images go; no volume, no image a
   container uses.
 - the slot limits are rig.conf settings on a host that has no settings registry (105 has none).
 - rig-storage-guard: over a limit is a delivered notice, exit 0; exit 1 only when nobody could be told.
 - rig-backup-notify --check-stale looks where the backups really are.
"""
import sys

import conftest

REPO = conftest.REPO_ROOT
GC = REPO + "/devtools-stacks/app-host-scripts/rig-apphost-gc"
GUARD = REPO + "/devtools-stacks/host-scripts/rig-storage-guard"
NOTIFY = REPO + "/devtools-stacks/host-scripts/rig-backup-notify"
sys.path.insert(0, REPO + "/devtools-stacks/app-host-scripts")
sys.path.insert(0, REPO + "/devtools-stacks/host-scripts")
import rigconf  # noqa: E402
sys.path.insert(0, REPO + "/devtools-stacks/host-scripts")
import rigconf  # noqa: E402


def _gc():
    return conftest._load_module_from_path(GC, "rig_apphost_gc", {})


def _conf(monkeypatch, tmp_path, text=None):
    """Point rigconf, the one reader of /etc/rig.conf, at a file of this test (or at none)."""
    path = tmp_path / "rig.conf"
    if text is not None:
        path.write_text(text)
    monkeypatch.setattr(rigconf, "CONF", str(path))


def _no_registry(monkeypatch, tmp_path):
    monkeypatch.setenv("SLOTENV_RIGCORE", str(tmp_path / "no-rigcore"))
    for name in ("rigcore", "rigcore.common", "rigcore.common.settings"):
        monkeypatch.setitem(sys.modules, name, None)


# --- the settings -------------------------------------------------------------------------------------------------

def test_slot_limits_come_from_rig_conf_when_there_is_no_registry(tmp_path, monkeypatch):
    import slotenv
    _conf(monkeypatch, tmp_path, "SLOT_IDLE_HOURS=24\nSLOTS_MAX_GB=12\n")
    _no_registry(monkeypatch, tmp_path)
    assert slotenv.slot_limits() == (24, 12)


def test_slot_limits_fall_back_to_the_constants_without_rig_conf(tmp_path, monkeypatch):
    import slotenv
    _conf(monkeypatch, tmp_path)
    _no_registry(monkeypatch, tmp_path)
    assert slotenv.slot_limits() == (slotenv.SLOT_TTL_HOURS, slotenv.SLOTS_MAX_GB)


# --- rig-apphost-gc -----------------------------------------------------------------------------------------------

def test_the_docker_prunes_are_bounded_and_never_touch_volumes_or_used_images(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path, "DOCKER_BUILD_CACHE_GB=3\n")
    mod = _gc()
    cmds = mod.docker_commands()
    assert ["docker", "builder", "prune", "-f", "--keep-storage", "3GB"] in cmds
    assert ["docker", "image", "prune", "-f"] in cmds
    flat = [word for cmd in cmds for word in cmd]
    assert "volume" not in flat and "system" not in flat and "-a" not in flat and "--all" not in flat


def test_the_build_cache_cap_is_a_setting(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path, "DOCKER_BUILD_CACHE_GB=5\n")
    mod = _gc()
    assert ["docker", "builder", "prune", "-f", "--keep-storage", "5GB"] in mod.docker_commands()


def test_a_nonsense_cap_is_the_default_not_zero(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path, "DOCKER_BUILD_CACHE_GB=0\n")
    mod = _gc()
    assert ["docker", "builder", "prune", "-f", "--keep-storage", "1GB"] in mod.docker_commands()


def test_main_runs_the_slot_gc_and_every_docker_step_even_when_one_fails(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path, "")
    mod = _gc()
    ran = []
    monkeypatch.setattr(mod, "gc_slots", lambda: ran.append("slots") or [("pie-js__a", "idle 30h")])
    monkeypatch.setattr(mod, "gc_pack_volumes", lambda dry_run=False: False)
    monkeypatch.setattr(mod, "deep_reason", lambda *a, **k: "")                   # the deep run has its own tests (test_apphost_disk_gc.py)
    monkeypatch.setattr(mod, "free_gb", lambda path="/": 50.0)
    monkeypatch.setattr(mod.shutil, "which", lambda name: "/usr/bin/docker")
    monkeypatch.setattr(mod, "run", lambda cmd: ran.append(cmd[:3]) or (1 if cmd[1] == "builder" else 0))
    assert mod.main([]) == 1
    assert ran[0] == "slots"
    assert ["docker", "image", "prune"] in ran


def test_main_is_zero_when_docker_is_absent(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path, "")
    mod = _gc()
    monkeypatch.setattr(mod, "gc_slots", lambda: [])
    monkeypatch.setattr(mod.shutil, "which", lambda name: None)
    assert mod.main([]) == 0


# --- rig-storage-guard --------------------------------------------------------------------------------------------

def _guard():
    return conftest._load_module_from_path(GUARD, "rig_storage_guard_bound", {})


def test_an_over_limit_notice_that_was_delivered_is_not_a_failed_unit(monkeypatch):
    mod = _guard()
    monkeypatch.setattr(mod, "notify", lambda text, severity="warning", kind="": 0)
    monkeypatch.setattr(mod, "collect", lambda g, p, b: [("guest 105 root filesystem 97% (critical from 95%)", "guest-105"),
                                                          ("backup storage /mnt/backup 88% (limit 85%)", "")])
    assert mod.main(["--quiet"]) == 0


def test_a_recorded_notice_whose_telegram_leg_failed_is_still_delivered(monkeypatch):
    mod = _guard()
    monkeypatch.setattr(mod, "notify", lambda text, severity="warning", kind="": 3)
    monkeypatch.setattr(mod, "collect", lambda g, p, b: [("guest 105 root filesystem 88% (limit 85%)", "")])
    assert mod.main(["--quiet"]) == 0


def test_a_notice_nobody_received_is_the_failure(monkeypatch):
    mod = _guard()
    monkeypatch.setattr(mod, "notify", lambda text, severity="warning", kind="": 127)
    monkeypatch.setattr(mod, "collect", lambda g, p, b: [("guest 105 root filesystem 97% (critical from 95%)", "guest-105")])
    assert mod.main(["--quiet"]) == 1


def test_the_guard_covers_the_app_host_by_default():
    assert '"--guests", default=rigguests.guests("gateway", "apphost", "devtools", "local-model")' in open(GUARD).read()


def test_warn_and_critical_are_rig_conf_settings_with_85_and_95_as_defaults(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    assert (_guard().FS_LIMIT, _guard().FS_CRIT) == (85.0, 95.0)
    _conf(monkeypatch, tmp_path, "GUEST_ROOT_WARN_PCT=80\nGUEST_ROOT_CRIT_PCT=92\n")
    mod = _guard()
    assert (mod.FS_LIMIT, mod.FS_CRIT) == (80.0, 92.0)


def test_a_typo_in_the_limits_cannot_silence_or_invert_the_guard(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path, "GUEST_ROOT_WARN_PCT=abc\nGUEST_ROOT_CRIT_PCT=70\n")
    mod = _guard()
    assert (mod.FS_LIMIT, mod.FS_CRIT) == (85.0, 95.0)


def test_a_guest_root_at_85_is_ok_above_it_warns_and_at_95_is_critical(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    mod = _guard()
    problems = []
    mod.over(problems, "guest 105 root filesystem %.0f%%", 85.0, mod.FS_LIMIT, mod.FS_CRIT, "guest-105")
    mod.over(problems, "guest 105 root filesystem %.0f%%", 86.0, mod.FS_LIMIT, mod.FS_CRIT, "guest-105")
    mod.over(problems, "guest 105 root filesystem %.0f%%", 95.0, mod.FS_LIMIT, mod.FS_CRIT, "guest-105")
    assert [key for _text, key in problems] == ["", "guest-105"]


# serv1's `lvs --units g` of 2026-10-23 (the task's evidence 1): 535 GB of thin volumes on a 337.86 GB pool.
LVS_SIZES = """  backup           150.00g data
  data             337.86g
  root              96.00g
  swap               8.00g
  vm-100-disk-0     32.00g data
  vm-101-disk-0     25.00g data
  vm-102-disk-0      8.00g data
  vm-103-disk-0      4.00g data
  vm-104-disk-1     80.00g data
  vm-105-cloudinit   0.00g data
  vm-105-disk-0     72.00g data
  vm-106-disk-0      4.00g data
  vm-107-disk-0     10.00g data
  vm-109-disk-0     70.00g data
  vm-110-disk-1     80.00g data
"""


def _pool_at(monkeypatch, mod, data_pct):
    def run(cmd, timeout=30):
        if cmd[0] == "lvs" and "lv_name,lv_size,pool_lv" in cmd:
            return 0, LVS_SIZES, ""
        if cmd[0] == "lvs":
            return 0, "  data   %.2f  3.03\n  root\n" % data_pct, ""
        return 0, "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/x 100 50 50 50% /\n", ""
    monkeypatch.setattr(mod, "run", run)
    monkeypatch.setattr(mod, "slot_usage", lambda: "")
    return [text for text, _key in mod.collect([], "pve/data", "/mnt/backup")]


def test_the_pool_limits_are_settings_and_the_overcommit_is_one_line(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    mod = _guard()
    assert (mod.DATA_LIMIT, mod.DATA_CRIT, mod.META_LIMIT, mod.OVERCOMMIT_LIMIT) == (80.0, 90.0, 60.0, 160.0)
    assert _pool_at(monkeypatch, mod, 72.63) == []                   # 72% with the default limits: no problem
    assert _pool_at(monkeypatch, mod, 91.0) == ["thin pool pve/data data 91.0% (critical from 90%); "
                                                "thin volumes promise 535 GB on a 338 GB pool (158%)"]
    _conf(monkeypatch, tmp_path, "POOL_DATA_WARN_PCT=70\nPOOL_DATA_CRIT_PCT=85\nPOOL_META_WARN_PCT=50\nPOOL_OVERCOMMIT_WARN_PCT=150\n")
    mod = _guard()
    assert (mod.DATA_LIMIT, mod.DATA_CRIT, mod.META_LIMIT, mod.OVERCOMMIT_LIMIT) == (70.0, 85.0, 50.0, 150.0)
    assert _pool_at(monkeypatch, mod, 72.63) == ["thin pool pve/data data 72.6% (limit 70%); thin volumes promise 535 GB on a 338 GB pool (158%)"]
    assert _pool_at(monkeypatch, mod, 69.0) == ["thin volumes promise 535 GB on a 338 GB pool (158%) (limit 150%)"]
    _conf(monkeypatch, tmp_path, "POOL_DATA_WARN_PCT=95\nPOOL_DATA_CRIT_PCT=90\n")   # an inverted pair is the defaults
    assert (_guard().DATA_LIMIT, _guard().DATA_CRIT) == (80.0, 90.0)


def test_an_unreadable_volume_list_costs_the_pool_sentence_nothing(tmp_path, monkeypatch):
    _conf(monkeypatch, tmp_path)
    mod = _guard()
    monkeypatch.setattr(mod, "run", lambda cmd, timeout=30: (5, "", "no lvs"))
    assert mod.pool_overcommit("pve/data") == (None, None)


# --- rig-backup-notify --check-stale ------------------------------------------------------------------------------

def test_check_stale_finds_a_fresh_archive_in_the_backup_storage_not_only_in_vz_dump(tmp_path, monkeypatch):
    mod = conftest._load_module_from_path(NOTIFY, "rig_backup_notify_dirs", {})
    backup, local = tmp_path / "backup" / "dump", tmp_path / "vz" / "dump"
    backup.mkdir(parents=True)
    local.mkdir(parents=True)
    (backup / "vzdump-qemu-105-2026_10_11-06_33_00.vma.zst").write_text("x")
    sent = []
    monkeypatch.setattr(mod, "notify", lambda text, kind="": sent.append(text) or 0)
    assert mod.check_stale(["--vmids", "105", "--dump-dir", "%s,%s" % (local, backup), "--quiet"]) == 0
    assert sent == []


def test_check_stale_still_reports_a_guest_with_no_backup_anywhere(tmp_path, monkeypatch):
    mod = conftest._load_module_from_path(NOTIFY, "rig_backup_notify_dirs2", {})
    sent = []
    monkeypatch.setattr(mod, "notify", lambda text, kind="": sent.append(text) or 0)
    assert mod.check_stale(["--vmids", "105", "--dump-dir", str(tmp_path), "--quiet"]) == 1
    assert "105: no backup found" in sent[0]


def test_the_default_dump_dirs_name_the_backup_storage():
    mod = conftest._load_module_from_path(NOTIFY, "rig_backup_notify_dirs3", {})
    assert "/mnt/backup/dump" in mod.DUMP_DIRS.split(",")


def test_the_units_exist():
    d = REPO + "/devtools-stacks/app-host-scripts/"
    assert "rig-apphost-gc" in open(d + "rig-apphost-gc.service").read()
    assert "OnCalendar" in open(d + "rig-apphost-gc.timer").read()
