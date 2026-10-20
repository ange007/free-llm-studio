"""rig-host-2026-09-30-backups-failed-for-two-days-and-nobody-saw, item (1): the acceptance names the
guest AND the error - the pre-fix notice ("guest 109 FAILED (mode snapshot) on serv1") named the guest
but never why (2026-09-28's actual failure: tar hitting a ~95%-full /var/lib/vz/dump; 2026-09-29's:
"CT is locked (snapshot-delete)" - neither ever reached the text rig-notify carried). Also covers the
second half of (1): a guest with no successful backup in 26h (not the old default of 36h) now raises
the notice.
"""
import json
import os

import conftest

MODULE_PATH = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-backup-notify"


def _load(env=None):
    return conftest._load_module_from_path(MODULE_PATH, "rig_backup_notify", env or {})


def _exec_source(source, tag):
    import importlib.machinery
    import importlib.util
    import sys
    import tempfile
    path = os.path.join(tempfile.mkdtemp(), "rig_backup_notify_%s.py" % tag)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(source)
    name = "rig_backup_notify_%s_mod" % tag
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_guest_log_tail_prefers_the_last_error_line(tmp_path, monkeypatch):
    mod = _load()
    log_dir = tmp_path / "vzdump"
    log_dir.mkdir()
    (log_dir / "lxc-109.log").write_text(
        "2026-09-28 04:31:32 INFO: starting backup\n"
        "2026-09-28 04:33:02 ERROR: Backup of VM 109 failed - CT is locked (snapshot-delete)\n"
        "2026-09-28 04:33:02 INFO: cleanup\n"
    )
    monkeypatch.setattr(mod, "VZDUMP_LOG_DIR", str(log_dir))
    assert mod.guest_log_tail("109") == (
        "2026-09-28 04:33:02 ERROR: Backup of VM 109 failed - CT is locked (snapshot-delete)")


def test_guest_log_tail_falls_back_to_the_last_line_when_no_error_line(tmp_path, monkeypatch):
    mod = _load()
    log_dir = tmp_path / "vzdump"
    log_dir.mkdir()
    (log_dir / "qemu-105.log").write_text(
        "2026-09-29 00:31:00 INFO: starting backup\n"
        "2026-09-29 00:41:00 INFO: vma_queue_write: write error - Broken pipe\n"
    )
    monkeypatch.setattr(mod, "VZDUMP_LOG_DIR", str(log_dir))
    assert "Broken pipe" in mod.guest_log_tail("105")


def test_guest_log_tail_is_empty_string_when_no_log_exists(tmp_path, monkeypatch):
    mod = _load()
    monkeypatch.setattr(mod, "VZDUMP_LOG_DIR", str(tmp_path / "does-not-exist"))
    assert mod.guest_log_tail("999") == ""


def test_backup_abort_hook_names_the_guest_and_the_error(tmp_path, monkeypatch):
    mod = _load()
    log_dir = tmp_path / "vzdump"
    log_dir.mkdir()
    (log_dir / "lxc-109.log").write_text(
        "2026-09-28 04:33:02 ERROR: Backup of VM 109 failed - CT is locked (snapshot-delete)\n")
    monkeypatch.setattr(mod, "VZDUMP_LOG_DIR", str(log_dir))
    sent = []
    monkeypatch.setattr(mod, "notify", lambda text, kind="": sent.append(text) or 0)
    rc = mod.hook(["backup-abort", "snapshot", "109"])
    assert rc == 0
    assert len(sent) == 1
    assert "guest 109 FAILED" in sent[0]
    assert "CT is locked (snapshot-delete)" in sent[0]


def test_check_stale_default_is_26_hours_not_36(tmp_path, monkeypatch):
    """A 30 h old archive is stale by default now (it was fine under the old 36 h limit); a 20 h one is not."""
    import time
    mod = _load()
    old = tmp_path / "vzdump-lxc-104-2026_09_28-03_30_00.tar.zst"
    fresh = tmp_path / "vzdump-lxc-109-2026_09_29-03_30_00.tar.zst"
    old.write_text("x")
    fresh.write_text("x")
    now = time.time()
    os.utime(old, (now - 30 * 3600, now - 30 * 3600))
    os.utime(fresh, (now - 20 * 3600, now - 20 * 3600))
    sent = []
    monkeypatch.setattr(mod, "notify", lambda text, kind="": sent.append(text) or 0)
    rc = mod.check_stale(["--vmids", "104,109", "--dump-dir", str(tmp_path), "--quiet"])
    assert rc == 1
    assert len(sent) == 1
    assert "104:" in sent[0] and "109:" not in sent[0]


def test_pre_fix_hook_named_the_guest_but_never_the_error(tmp_path):
    """Regression proof: the pre-fix (HEAD) hook() had no guest_log_tail() at all - its own text was
    always just "guest N FAILED (mode M) on HOST", regardless of what actually failed."""
    source = conftest.git_show("1ee06ca:devtools-stacks/host-scripts/rig-backup-notify")
    mod = _exec_source(source, "prefix")
    sent = []
    mod.notify = lambda text, kind="": sent.append(text) or 0
    rc = mod.hook(["backup-abort", "snapshot", "109"])
    assert rc == 0
    assert sent == ["nightly rig backup: guest 109 FAILED (mode snapshot) on %s" % mod.socket.gethostname()]
    assert not hasattr(mod, "guest_log_tail")
