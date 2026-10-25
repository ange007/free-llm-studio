"""rig/rig-layout: the root-rename window as a script (design 2026-10-25 project sources and sync, 8.3-8.5, B1, B2; owner: one name).

Each host's part runs here on a scratch tree (`--prefix`) with every command answered from a file (`--run`): the move refuses an unquiesced
rig, a dry run changes nothing, `move --apply` then `rollback --apply` gives back the exact tree and configuration (renames and restored files:
`mv -T`, the alias mount point removed with `rmdir`), and an unquiesce closes the journal. The old mount unit stays masked after a move.
"""
import json
import os

import pytest

import conftest
import rigconf

LAYOUT = os.path.join(conftest.REPO_ROOT, "rig", "rig-layout")
OLD = rigconf.APP_HOST_PROJECTS_ROOT_DEFAULT
VIEW = rigconf.PROJECTS_ROOT_DEFAULT
NEW = "/opt/data/projects"
HV_OK = json.dumps({"quiesced": True, "timers_unmasked": [], "mount_masked": True, "guest": "stopped"})


def _layout():
    return conftest._load_module_from_path(LAYOUT, "rig_layout", {})


def _write(root, rel, text):
    path = os.path.join(str(root), rel.lstrip("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _snapshot(root, skip="/var/lib/rig-layout"):
    """Every directory and file under the scratch root, with contents and modes (the journal's own folder left out)."""
    out = {}
    base = str(root)
    for here, dirs, files in os.walk(base):
        rel = here[len(base):] or "/"
        if rel.startswith(skip):
            continue
        out[rel + "/"] = oct(os.stat(here).st_mode & 0o7777)
        for name in files:
            with open(os.path.join(here, name), "rb") as fh:
                out[os.path.join(rel, name)] = fh.read()
    return out


@pytest.fixture
def host(tmp_path, monkeypatch):
    root = tmp_path / "host"
    os.makedirs(os.path.join(str(root), "var", "lib"))                        # a host has them; the journal goes below
    monkeypatch.setattr(rigconf, "CONF", str(root / "etc" / "rig.conf"))
    for name in ("APP_HOST_PROJECTS_ROOT", "SK_CANON", "CANON_ROOT", "PROJECTS_ROOT", "PROJECTS_MOUNT"):
        monkeypatch.delenv(name, raising=False)
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"systemctl is-enabled mega-cmd.service": [0, "masked"],
                                   "pct config 109": [0, "arch: amd64\nmp0: /mnt/pve/mega-domains,mp=%s\n" % VIEW]}))
    return root, str(answers)


def _run(mod, root, answers, role, verb, *flags):
    return mod.host_main([role, verb, "--prefix", str(root), "--run", answers] + list(flags))


def _app_tree(root):
    _write(root, OLD + "/kontrl/.git/HEAD", "ref: refs/heads/master\n")
    _write(root, OLD + "/kontrl/.git/worktrees/kontrl2/gitdir", OLD + "/.worktrees/abc/kontrl/.git\n")
    _write(root, OLD + "/kontrl/.git/worktrees/kontrl3/gitdir", VIEW + "/.worktrees/def/kontrl/.git\n")
    _write(root, OLD + "/kontrl/.git/worktrees/kontrl4/gitdir", "/var/lib/rig-slots/x/kontrl/.git\n")      # a slot: not the tree's
    _write(root, OLD + "/.worktrees/abc/kontrl/.git", "gitdir: %s/kontrl/.git/worktrees/kontrl2\n" % OLD)
    _write(root, OLD + "/kontrl/app.php", "<?php\n")
    os.makedirs(os.path.join(str(root), NEW.lstrip("/")))
    _write(root, "/etc/exports", "%s 192.0.2.1(rw,no_subtree_check,no_root_squash)\n" % OLD)
    _write(root, "/etc/rig.conf", "SLOT_IDLE_HOURS=24\n")
    _write(root, "/etc/rig-backup/config.toml", 'synced_roots = ["%s"]\noffsite = "%s/.rig-backup-offsite"\n' % (os.path.dirname(OLD), OLD))
    _write(root, "/root/.gitconfig", "[safe]\n\tdirectory = %s/*\n" % OLD)
    _write(root, "/opt/stacks/kontrl/docker-compose.yml", "    source: ${SRC:-%s/kontrl}\n    source: %s/libs\n" % (OLD, OLD))


def test_a_move_refuses_an_unquiesced_rig_and_a_dry_run_changes_nothing(host):
    root, answers = host
    _app_tree(root)
    mod = _layout()
    before = _snapshot(root)
    with pytest.raises(SystemExit, match="not quiesced"):
        _run(mod, root, answers, "app", "move", "--apply", "--hv", HV_OK)
    assert _run(mod, root, answers, "app", "move") == 0                     # a dry run: says, writes nothing
    assert _snapshot(root) == before
    _run(mod, root, answers, "app", "quiesce", "--apply")
    with pytest.raises(SystemExit, match="hypervisor is not quiesced"):
        _run(mod, root, answers, "app", "move", "--apply", "--hv", json.dumps({"quiesced": True, "mount_masked": False}))


def test_the_app_host_move_then_rollback_gives_the_same_tree_back(host, capsys):
    root, answers = host
    _app_tree(root)
    mod = _layout()
    before = _snapshot(root)
    assert _run(mod, root, answers, "app", "quiesce", "--apply") == 0
    assert _run(mod, root, answers, "app", "move", "--apply", "--hv", HV_OK) == 0
    p = lambda path: os.path.join(str(root), path.lstrip("/"))         # noqa: E731
    assert os.path.isfile(p(NEW + "/kontrl/app.php")) and os.listdir(p(OLD)) == []      # renamed; the old name is the empty alias mount point
    assert open(p(NEW + "/kontrl/.git/worktrees/kontrl2/gitdir")).read() == NEW + "/.worktrees/abc/kontrl/.git\n"
    assert open(p(NEW + "/kontrl/.git/worktrees/kontrl3/gitdir")).read() == NEW + "/.worktrees/def/kontrl/.git\n"
    assert open(p(NEW + "/kontrl/.git/worktrees/kontrl4/gitdir")).read() == "/var/lib/rig-slots/x/kontrl/.git\n"
    assert open(p(NEW + "/.worktrees/abc/kontrl/.git")).read() == "gitdir: %s/kontrl/.git/worktrees/kontrl2\n" % NEW
    assert open(p("/etc/exports")).read().startswith(NEW + " ")
    assert "APP_HOST_PROJECTS_ROOT=%s" % NEW in open(p("/etc/rig.conf")).read()
    assert '"%s", "%s"]' % (os.path.dirname(OLD), NEW) in open(p("/etc/rig-backup/config.toml")).read()
    assert "directory = %s/*" % NEW in open(p("/root/.gitconfig")).read() and "directory = %s/*" % OLD in open(p("/root/.gitconfig")).read()
    assert OLD not in open(p("/opt/stacks/kontrl/docker-compose.yml")).read()
    unit = rigconf.mount_unit(OLD)
    assert "What=%s\nWhere=%s" % (NEW, OLD) in open(p("/etc/systemd/system/" + unit)).read()
    assert "RequiresMountsFor=%s" % OLD in open(p("/etc/systemd/system/mega-cmd.service.d/10-rig-root.conf")).read()
    assert _run(mod, root, answers, "app", "rollback", "--apply") == 0
    assert _snapshot(root) == before, "a rollback is renames and restored files: the same tree and configuration"
    assert _run(mod, root, answers, "app", "unquiesce", "--apply") == 0
    assert json.load(open(p("/var/lib/rig-layout/journal.json")))["segments"] == {}


def test_the_hypervisor_and_the_devtools_moves_roll_back_too_and_the_old_mount_stays_masked(host):
    root, answers = host
    mod = _layout()
    _write(root, "/etc/fstab", "proc /proc proc defaults 0 0\n192.0.2.7:%s %s nfs vers=3,soft,_netdev 0 0\n" % (OLD, rigconf.PROJECTS_MOUNT_DEFAULT))
    _write(root, "/etc/rig.conf", "APPHOST=192.0.2.7\n")
    os.makedirs(os.path.join(str(root), "mnt", "pve"))
    before = _snapshot(root)
    assert _run(mod, root, answers, "hv", "quiesce", "--apply") == 0
    assert _run(mod, root, answers, "hv", "move", "--apply", "--hv", HV_OK) == 0
    fstab = open(os.path.join(str(root), "etc/fstab")).read()
    assert "192.0.2.7:%s /mnt/pve/projects nfs" % NEW in fstab
    conf = open(os.path.join(str(root), "etc/rig.conf")).read()
    assert "PROJECTS_MOUNT=/mnt/pve/projects" in conf and "PROJECTS_ROOT=%s" % NEW in conf
    assert _run(mod, root, answers, "hv", "rollback", "--apply") == 0
    assert _snapshot(root) == before
    # dev: the binds of the one name, rig.conf, the canvas env
    dev_root = root.parent / "dev"
    os.makedirs(os.path.join(str(dev_root), "var", "lib"))
    _write(dev_root, "/etc/fstab", "%s %s none bind 0 0\n" % (VIEW, OLD))
    _write(dev_root, "/etc/rig.conf", "PROJECTS_ROOT=%s\nWORKSPACE_ROOT=%s\nAPP_HOST_PROJECTS_ROOT=%s\n" % (VIEW, VIEW, OLD))
    _write(dev_root, "/opt/stacks/agent-canvas/.env", "PROJECTS_ROOT=%s\nWORKSPACE_ROOT=%s\n" % (OLD, VIEW))
    before = _snapshot(dev_root)
    assert _run(mod, dev_root, answers, "dev", "quiesce", "--apply") == 0
    assert _run(mod, dev_root, answers, "dev", "move", "--apply") == 0
    assert open(os.path.join(str(dev_root), "etc/fstab")).read() == "%s %s none bind 0 0\n%s %s none bind 0 0\n" % (NEW, VIEW, NEW, OLD)
    assert open(os.path.join(str(dev_root), "opt/stacks/agent-canvas/.env")).read() == "PROJECTS_ROOT=%s\nWORKSPACE_ROOT=%s\n" % (NEW, NEW)
    assert _run(mod, dev_root, answers, "dev", "rollback", "--apply") == 0
    assert _run(mod, dev_root, answers, "dev", "unquiesce", "--apply") == 0        # lifts the rig-wide hold quiesce wrote (/var/lib/rig/quiesce-hold.json)
    assert _snapshot(dev_root) == before


def test_after_a_move_the_unquiesce_keeps_the_old_mount_unit_masked(host, capsys):
    root, answers = host
    mod = _layout()
    _write(root, "/etc/fstab", "192.0.2.7:%s %s nfs vers=3 0 0\n" % (OLD, rigconf.PROJECTS_MOUNT_DEFAULT))
    os.makedirs(os.path.join(str(root), "mnt", "pve"))
    _run(mod, root, answers, "hv", "quiesce", "--apply")
    _run(mod, root, answers, "hv", "move", "--apply", "--hv", HV_OK)
    capsys.readouterr()
    _run(mod, root, answers, "hv", "unquiesce", "--apply")
    out = capsys.readouterr().out
    assert "keep  stop+mask %s" % rigconf.mount_unit(rigconf.PROJECTS_MOUNT_DEFAULT) in out
    assert "undo  pct shutdown 109" in out or "pct shutdown" not in out


def test_the_window_tool_names_no_old_root_and_reads_the_root_through_rigconf():
    text = open(LAYOUT, encoding="utf-8").read()
    for old in (OLD, VIEW, rigconf.PROJECTS_MOUNT_DEFAULT):
        assert old not in text, old
    assert NEW in rigconf.ROOT_ALIASES and "rigconf.app_host_projects_root()" in text


def test_a_check_after_a_finished_move_reports_no_change_on_the_hypervisor_and_the_devtools_host(tmp_path, monkeypatch, capsys):
    """The window's three last steps (hv: daemon-reload + start the mount + pct start; dev: umount the old bind, mount -a) are due only
    while something is not in place: after a move a check reports 0, and an alias bind that is not mounted is the one change left."""
    mod = _layout()
    for name in ("APP_HOST_PROJECTS_ROOT", "SK_CANON", "CANON_ROOT", "PROJECTS_ROOT", "PROJECTS_MOUNT", "ROOM_AUDIT_PROJECTS"):
        monkeypatch.delenv(name, raising=False)
    hv = tmp_path / "hv"
    _write(hv, "/etc/fstab", "192.0.2.7:%s /mnt/pve/projects nfs vers=3,soft,_netdev 0 0\n" % NEW)
    _write(hv, "/etc/rig.conf", "PROJECTS_MOUNT=/mnt/pve/projects\nPROJECTS_ROOT=%s\nAPP_HOST_PROJECTS_ROOT=%s\n" % (NEW, NEW))
    os.makedirs(os.path.join(str(hv), "mnt", "pve", "projects"))
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"pct config 109": [0, "mp0: /mnt/pve/projects,mp=%s\n" % NEW], "pct status 109": [0, "status: running"]}))
    monkeypatch.setattr(rigconf, "CONF", str(hv / "etc" / "rig.conf"))
    assert _run(mod, hv, str(answers), "hv", "check") == 0, capsys.readouterr().out
    stopped = tmp_path / "stopped.json"
    stopped.write_text(json.dumps({"pct config 109": [0, "mp0: /mnt/pve/projects,mp=%s\n" % NEW], "pct status 109": [0, "status: stopped"]}))
    assert _run(mod, hv, str(stopped), "hv", "check") == 1                   # the guest is down: starting it is the change due
    dev = tmp_path / "dev"
    _write(dev, "/etc/fstab", "%s %s none bind 0 0\n%s %s none bind 0 0\n" % (NEW, VIEW, NEW, OLD))
    _write(dev, "/etc/rig.conf", "PROJECTS_ROOT=%s\nWORKSPACE_ROOT=%s\nAPP_HOST_PROJECTS_ROOT=%s\n" % (NEW, NEW, NEW))
    monkeypatch.setattr(rigconf, "CONF", str(dev / "etc" / "rig.conf"))
    capsys.readouterr()
    assert _run(mod, dev, str(answers), "dev", "check") == 0, capsys.readouterr().out
    loose = tmp_path / "loose.json"
    loose.write_text(json.dumps({"findmnt -n --mountpoint %s" % VIEW: [1, ""]}))
    capsys.readouterr()
    assert _run(mod, dev, str(loose), "dev", "check") == 1
    out = capsys.readouterr().out
    assert "mount -a (the alias binds: %s not mounted)" % VIEW in out and "umount" not in out


def test_a_check_asks_megacmd_only_while_the_units_own_server_runs(host, capsys):
    """A mega-* client that finds no server starts one outside systemd, and the unit then crash-loops beside it (VM 105, 2026-10-25,
    578 restarts): the app check lists the pairs only when the unit is active and no other server runs."""
    root, answers = host
    _app_tree(root)
    mod = _layout()
    base = json.loads(open(answers).read())
    listing = "mega-sync --path-display-size=1000 --col-separator=| --output-cols=LOCALPATH,REMOTEPATH,RUN_STATE,STATUS"
    cases = {"stopped": {},
             "stray 41": {"systemctl is-active mega-cmd.service": [0, "active"], "systemctl show -p MainPID --value mega-cmd.service": [0, "40"],
                          "pgrep -x mega-cmd-server": [0, "40\n41\n"]},
             "active": {"systemctl is-active mega-cmd.service": [0, "active"], "systemctl show -p MainPID --value mega-cmd.service": [0, "40"],
                        "pgrep -x mega-cmd-server": [0, "40\n"], listing: [0, "%s/kontrl|/Domains/kontrl|Running|Synced\n" % OLD]}}
    for state, said in cases.items():
        with open(answers, "w") as fh:
            json.dump(dict(base, **said), fh)
        capsys.readouterr()
        _run(mod, root, answers, "app", "check")
        out = capsys.readouterr().out
        if state == "active":
            assert "megacmd  1 pairs; under the old root: 1" in out, out
        else:
            assert "megacmd  not asked: the server is %s" % state in out, out


# ---- rig-host-2026-10-25-a-timer-restarted-mid-uptime-never-fires-again: unquiesce leaves every timer with a next run ----------------------

STALLED = {"is-active": "active", "SubState": "elapsed", "NextElapseUSecRealtime": "", "NextElapseUSecMonotonic": "infinity",
           "TimersMonotonic": "{ OnBootUSec=5min ; next_elapse=0 } { OnUnitActiveUSec=30min ; next_elapse=0 }"}


def _timer_answers(answers, timers):
    """Record `timers` ({name: {fact: value}}) as the rig's timers on the host: each runs a program under /usr/local and each fact is one
    answer (is-active, SubState, NextElapseUSec*, TimersMonotonic); a fact not given is a healthy timer's."""
    healthy = {"is-active": "active", "SubState": "waiting", "NextElapseUSecRealtime": "", "NextElapseUSecMonotonic": "4min 10s",
               "TimersMonotonic": "{ OnBootUSec=5min ; next_elapse=0 } { OnUnitActiveUSec=30min ; next_elapse=4min }"}
    said = json.loads(open(answers).read())
    said["systemctl list-unit-files --type=timer --no-legend --plain"] = [0, "".join("%s.timer enabled\n" % n for n in timers)]
    for name, facts in timers.items():
        unit, service = name + ".timer", name + ".service"
        facts = dict(healthy, **facts)
        said["systemctl is-enabled " + unit] = [0, "enabled"]
        said["systemctl show -p Unit --value " + unit] = [0, service]
        said["systemctl show -p ExecStart --value " + service] = [0, "{ path=/usr/local/bin/%s ; argv[]=/usr/local/bin/%s }" % (name, name)]
        said["systemctl is-active " + unit] = [0, facts["is-active"]]
        for prop in ("SubState", "NextElapseUSecRealtime", "NextElapseUSecMonotonic", "TimersMonotonic"):
            said["systemctl show -p %s --value %s" % (prop, unit)] = [0, facts[prop]]
    with open(answers, "w") as fh:
        json.dump(said, fh)


def _quiesced(host, timers):
    root, answers = host
    _timer_answers(answers, timers)
    mod = _layout()
    assert _run(mod, root, answers, "dev", "quiesce", "--apply") == 0
    return mod, root, answers


def _journal(root):
    return json.load(open(os.path.join(str(root), "var/lib/rig-layout/journal.json")))


def test_unquiesce_starts_the_service_of_a_timer_that_has_no_next_elapse_and_journals_it(host, capsys):
    mod, root, answers = _quiesced(host, {"rig-autodispatch": {}, "rig-hv-pull": STALLED, "mega-revert-watch": {}})
    capsys.readouterr()
    assert _run(mod, root, answers, "dev", "unquiesce", "--apply") == 0
    out = capsys.readouterr().out
    assert "do  start rig-hv-pull.service once (rig-hv-pull.timer has no next elapse)" in out
    assert out.count("once (") == 1, out                                  # the two healthy timers are left alone
    data = _journal(root)
    assert [s["say"] for s in data["segments"]["unquiesce"]] == ["start rig-hv-pull.service once (rig-hv-pull.timer has no next elapse)"]
    assert data["segments"]["unquiesce"][0]["do"] == ["run", ["systemctl", "start", "--no-block", "rig-hv-pull.service"]]
    assert "quiesced" not in data and "quiesce" not in data["segments"]    # the window itself is closed as before


def test_unquiesce_says_loudly_when_the_start_did_not_give_the_timer_a_next_elapse(host, capsys):
    """The fixture's answers do not change, so the timer is still without one after the start: said, and never a failing exit (the driver
    would stop before the next host's unquiesce)."""
    mod, root, answers = _quiesced(host, {"rig-hv-pull": STALLED})
    capsys.readouterr()
    assert _run(mod, root, answers, "dev", "unquiesce", "--apply") == 0
    assert "[!!] still no next elapse after the start: rig-hv-pull.timer" in capsys.readouterr().out


def test_unquiesce_leaves_alone_a_timer_that_is_running_finished_or_was_not_started(host, capsys):
    mod, root, answers = _quiesced(host, {
        "rig-autodispatch": {},
        "goal-watch": dict(STALLED, SubState="running"),                                       # its service runs: the next point is set when it ends
        "boot-once": dict(STALLED, TimersMonotonic="{ OnBootUSec=5min ; next_elapse=0 }"),      # a one-shot that has run
        "stays-off": dict(STALLED, **{"is-active": "inactive"}),                                # unquiesce did not start it
        "dated": dict(STALLED, NextElapseUSecRealtime="Mon 2026-10-26 04:00:00 EET")})          # a calendar point is ahead
    capsys.readouterr()
    assert _run(mod, root, answers, "dev", "unquiesce", "--apply") == 0
    out = capsys.readouterr().out
    assert "once (" not in out and "[!!]" not in out and "unquiesce" not in _journal(root)["segments"]


def test_a_dry_run_of_unquiesce_starts_nothing_and_says_what_it_would_check(host, capsys):
    mod, root, answers = _quiesced(host, {"rig-hv-pull": STALLED})
    capsys.readouterr()
    assert _run(mod, root, answers, "dev", "unquiesce") == 0
    out = capsys.readouterr().out
    assert "would check that each of the 2 timers started again has a next elapse" in out      # rig-autodispatch (always) and rig-hv-pull
    assert "start rig-hv-pull.service" not in out
    assert "unquiesce" not in _journal(root)["segments"] and _journal(root).get("quiesced")


def test_unquiesce_on_a_host_with_no_rig_timers_checks_nothing(host, capsys):
    root, answers = host
    mod = _layout()
    assert _run(mod, root, answers, "app", "quiesce", "--apply") == 0
    capsys.readouterr()
    assert _run(mod, root, answers, "app", "unquiesce", "--apply") == 0
    assert "once (" not in capsys.readouterr().out and _journal(root)["segments"] == {}


def test_a_rewritten_file_keeps_its_owner_and_mode(tmp_path):
    """2026-10-26: the kit's rewrite of the canvas's settings.json (0600, owner 10001) left it owned by root - the canvas could not read
    its own settings and no room could be built. A write keeps the mode and the owner of the file it replaces."""
    if os.getuid() != 0:
        pytest.skip("needs root to give the file another owner")
    mod = _layout()
    path = tmp_path / "root" / "settings.json"
    _write(tmp_path, "/root/settings.json", "{}\n")
    os.chmod(str(path), 0o600)
    os.chown(str(path), 10001, 10001)
    host = mod.Host(prefix=str(tmp_path), apply=True)
    mod.act(host, ["write", "/root/settings.json", '{"a": 1}\n'])
    st = os.stat(str(path))
    assert (st.st_uid, st.st_gid, st.st_mode & 0o7777) == (10001, 10001, 0o600)
    assert path.read_text() == '{"a": 1}\n'
