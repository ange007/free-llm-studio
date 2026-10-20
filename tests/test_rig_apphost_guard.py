"""docs/research/2026-10-13-vm105-recovery.md: the decisions of rig-apphost-guard, driven with plain dicts - no qm, no clock.

decide() is pure; the observation layer (qm, agent, http, locks) is stubbed where a test reaches it.
"""
import json

import conftest

HOST = conftest.REPO_ROOT + "/devtools-stacks/host-scripts"


def _load(env=None):
    return conftest._load_module_from_path(HOST + "/rig-apphost-guard", "rig_apphost_guard", env or {})


def _cfg(mod, **over):
    cfg = mod.settings()
    cfg.update(over)
    return cfg


def _obs(**kw):
    base = {"status": "running", "agent": True, "http": True, "maint": False, "maint_age_h": 0.0, "locked": ""}
    base.update(kw)
    return base


def _step(mod, state, obs, now, cfg):
    return mod.decide(obs, state, now, cfg)


def test_healthy_does_nothing_and_clears_counters():
    mod = _load()
    cfg, state = _cfg(mod), mod.new_state()
    state["dead_seen"], state["stopped_seen"] = 3, 1
    action, reason, notices = _step(mod, state, _obs(), 1000, cfg)
    assert (action, notices) == (None, [])
    assert state["dead_seen"] == 0 and state["stopped_seen"] == 0


def test_stopped_is_started_after_confirmation_only():
    mod = _load()
    cfg, state = _cfg(mod, stopped_confirm=2), mod.new_state()
    stopped = _obs(status="stopped", agent=False, http=False)
    assert _step(mod, state, stopped, 1000, cfg)[0] is None            # a reboot passes through stopped
    action, _reason, notices = _step(mod, state, stopped, 1060, cfg)
    assert action == "start"
    assert len(notices) == 1 and notices[0][0].startswith("apphost-guard-")


def test_dead_needs_n_silent_probes_then_resets_once():
    mod = _load()
    cfg, state = _cfg(mod, dead_probes=3), mod.new_state()
    dead = _obs(agent=False, http=False)
    assert _step(mod, state, dead, 1000, cfg)[0] is None
    assert _step(mod, state, dead, 1060, cfg)[0] is None
    action, _r, notices = _step(mod, state, dead, 1120, cfg)
    assert action == "reset" and len(notices) == 1


def test_one_probe_answering_is_degraded_not_dead():
    mod = _load()
    cfg, state = _cfg(mod, dead_probes=2), mod.new_state()
    for i, obs in enumerate((_obs(agent=False), _obs(http=False), _obs(agent=False), _obs(http=False))):
        assert _step(mod, state, obs, 1000 + 60 * i, cfg)[0] is None
    assert state["dead_seen"] == 0


def test_an_answer_between_silences_restarts_the_count():
    mod = _load()
    cfg, state = _cfg(mod, dead_probes=3), mod.new_state()
    dead = _obs(agent=False, http=False)
    _step(mod, state, dead, 1000, cfg)
    _step(mod, state, dead, 1060, cfg)
    _step(mod, state, _obs(), 1120, cfg)
    assert _step(mod, state, dead, 1180, cfg)[0] is None


def test_unknown_status_is_never_dead():
    mod = _load()
    cfg, state = _cfg(mod, dead_probes=1, stopped_confirm=1), mod.new_state()
    assert _step(mod, state, _obs(status="unknown", agent=False, http=False), 1000, cfg)[0] is None


def test_maintenance_lock_blocks_everything_and_counts_nothing():
    mod = _load()
    cfg, state = _cfg(mod, stopped_confirm=1), mod.new_state()
    action, reason, _n = _step(mod, state, _obs(status="stopped", agent=False, http=False, maint=True), 1000, cfg)
    assert action is None and "maintenance" in reason
    assert state["stopped_seen"] == 0 and state["actions"] == []


def test_a_stale_maintenance_lock_is_reported_once_and_still_blocks():
    mod = _load()
    cfg, state = _cfg(mod), mod.new_state()
    old = _obs(status="stopped", maint=True, maint_age_h=30.0)
    action, _r, notices = _step(mod, state, old, 1000, cfg)
    assert action is None and len(notices) == 1
    assert _step(mod, state, old, 1060, cfg)[2] == []


def test_backup_or_install_lock_blocks_the_action_but_keeps_counting():
    mod = _load()
    cfg, state = _cfg(mod, stopped_confirm=1), mod.new_state()
    held = _obs(status="stopped", agent=False, http=False, locked="a vzdump is running")
    action, reason, notices = _step(mod, state, held, 1000, cfg)
    assert action is None and "vzdump" in reason and notices == []
    free = _obs(status="stopped", agent=False, http=False)
    assert _step(mod, state, free, 1060, cfg)[0] == "start"             # the moment the lock goes


def test_boot_grace_and_backoff_space_the_attempts():
    mod = _load()
    cfg, state = _cfg(mod, dead_probes=1, boot_grace_s=300, backoff_base_s=600), mod.new_state()
    dead = _obs(agent=False, http=False)
    assert _step(mod, state, dead, 1000, cfg)[0] == "reset"
    assert "grace" in _step(mod, state, dead, 1100, cfg)[1]
    assert "backoff" in _step(mod, state, dead, 1400, cfg)[1]            # grace over, 600 s not yet
    assert _step(mod, state, dead, 1600, cfg)[0] == "stop"               # the second attempt is the harder one
    assert "backoff" in _step(mod, state, dead, 2400, cfg)[1]            # now 1200 s


def test_after_our_own_stop_the_start_is_not_delayed():
    mod = _load()
    cfg, state = _cfg(mod, dead_probes=1, stopped_confirm=1, backoff_base_s=600), mod.new_state()
    dead = _obs(agent=False, http=False)
    _step(mod, state, dead, 1000, cfg)
    assert _step(mod, state, dead, 1700, cfg)[0] == "stop"
    assert _step(mod, state, _obs(status="stopped", agent=False, http=False), 1730, cfg)[0] == "start"


def test_one_notice_per_incident_and_a_new_incident_gets_its_own():
    mod = _load()
    cfg, state = _cfg(mod, dead_probes=1, boot_grace_s=1, backoff_base_s=1, max_per_day=10), mod.new_state()
    dead = _obs(agent=False, http=False)
    sent = []
    for t in (1000, 2000, 3000):
        sent += _step(mod, state, dead, t, cfg)[2]
    assert len(sent) == 1
    _step(mod, state, _obs(), 4000, cfg)                                  # recovered
    again = _step(mod, state, dead, 5000, cfg)[2]
    assert len(again) == 1 and again[0][0] != sent[0][0]


def test_daily_cap_stops_actions_and_says_so_once():
    mod = _load()
    cfg, state = _cfg(mod, dead_probes=1, boot_grace_s=1, backoff_base_s=1, max_per_day=2), mod.new_state()
    dead = _obs(agent=False, http=False)
    actions, caps = [], []
    for t in range(1000, 1000 + 20 * 100, 100):
        action, reason, notices = _step(mod, state, dead, t, cfg)
        actions.append(action)
        caps += [n for n in notices if "cap" in n[0]]
    assert [a for a in actions if a] == ["reset", "stop"]
    assert len(caps) == 1
    later = _step(mod, state, dead, 1000 + 86400 + 5000, cfg)[0]          # the window rolled over
    assert later is not None


def test_actions_older_than_a_day_do_not_count():
    mod = _load()
    cfg, state = _cfg(mod, stopped_confirm=1, max_per_day=1, backoff_base_s=1, boot_grace_s=1), mod.new_state()
    stopped = _obs(status="stopped", agent=False, http=False)
    assert _step(mod, state, stopped, 1000, cfg)[0] == "start"
    assert _step(mod, state, _obs(), 1100, cfg)[0] is None
    assert _step(mod, state, stopped, 1000 + 86401, cfg)[0] == "start"


def test_limits_ignore_a_typo(tmp_path, monkeypatch):
    conf = tmp_path / "rig.conf"
    conf.write_text("APPHOST_GUARD_MAX_PER_DAY=lots\nAPPHOST_GUARD_DEAD_PROBES=0\nAPPHOST_GUARD_MODE=ON\n")
    monkeypatch.setenv("RIG_CONF", str(conf))
    mod = _load()
    cfg = mod.settings()
    assert cfg["max_per_day"] == 4 and cfg["dead_probes"] == 5 and cfg["mode"] == "on"


def test_the_guard_reads_the_guest_id_from_config(tmp_path, monkeypatch):
    conf = tmp_path / "rig.conf"
    conf.write_text("RIG_APPHOST_VM=204\n")
    monkeypatch.setenv("RIG_CONF", str(conf))
    mod = _load()
    seen = []
    mod.run = lambda cmd, timeout=30: (seen.append(cmd) or (0, "status: stopped\n", ""))
    assert mod.vm_status(mod.rigguests.guest("apphost")) == "stopped"
    assert seen[0] == ["qm", "status", "204"]


def test_flock_held_tells_a_held_lock_from_a_leftover_file(tmp_path):
    import fcntl
    mod = _load()
    path = tmp_path / "x.lock"
    assert mod.flock_held(str(path)) is False                              # no file
    path.write_text("")
    assert mod.flock_held(str(path)) is False                              # a leftover nobody holds
    with open(path) as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        assert mod.flock_held(str(path)) is True


def test_config_lock_and_url_come_from_qm_config():
    mod = _load()
    cfg = "agent: enabled=1\nipconfig0: ip=192.168.1.247/24,gw=192.168.1.1\nlock: backup\n"
    assert mod.config_lock(cfg) == "backup" and mod.config_lock("name: docker\n") == ""
    assert mod.vm_url(cfg, "") == "http://192.168.1.247:8000/"
    assert mod.vm_url(cfg, "http://x/") == "http://x/"


def test_main_in_dry_mode_runs_no_action_but_records_state(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_CONF", str(tmp_path / "none"))
    mod = _load()
    calls = []
    mod.observe = lambda vmid, cfg: _obs(status="stopped", agent=False, http=False)
    mod.act = lambda action, vmid: calls.append(action) or True
    mod.notify = lambda kind, text, dry: calls.append(("notify", dry))
    state = tmp_path / "s.json"
    for _ in range(2):
        assert mod.main(["--state", str(state)]) == 0
    assert calls == [("notify", True)]                                     # dry: told, never acted
    assert json.loads(state.read_text())["attempts"] == 1


def test_main_on_mode_acts_and_a_failed_command_fails_the_unit(tmp_path, monkeypatch):
    conf = tmp_path / "rig.conf"
    conf.write_text("APPHOST_GUARD_MODE=on\nAPPHOST_GUARD_STOPPED_CONFIRM=1\n")
    monkeypatch.setenv("RIG_CONF", str(conf))
    mod = _load()
    calls = []
    mod.observe = lambda vmid, cfg: _obs(status="stopped", agent=False, http=False)
    mod.act = lambda action, vmid: calls.append((action, vmid)) or False
    mod.notify = lambda *a: None
    assert mod.main(["--state", str(tmp_path / "s.json")]) == 1
    assert calls == [("start", "105")]
