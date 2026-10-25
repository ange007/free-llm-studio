"""rig-host-2026-09-22-the-canvas-can-start-bound-to-an-empty-directory.

The incident: after a 109 boot the canvas was bound to `/dev/mapper/pve-root ext4` (the empty directory under the mount) while
the host's /mnt/mega was the NFS on top. The healthcheck made that visible and nothing acted. canvas-workspace-guard compares
the filesystem each bind of the project root is on against the host's, and recreates the container when they differ; the two
"wait for the tree" drop-ins keep the race from happening in the first place.
"""
import os
import re
import subprocess
import types

import conftest

GUARD = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/canvas-workspace-guard"
SD = conftest.REPO_ROOT + "/devtools-stacks/systemd/"
NFS = ("192.168.1.247:/opt/data/cloud/mega/Domains", "nfs4")
LOCAL = ("/dev/mapper/pve-root", "ext4")

# /proc/mounts as the 2026-09-21 incident left the host: the local directory first, the NFS stacked on top of it.
HOST_STACKED = ("/dev/mapper/pve-root / ext4 rw 0 0\n"
                "/dev/mapper/pve-root /mnt/mega ext4 rw 0 0\n"
                "192.168.1.247:/opt/data/cloud/mega/Domains /mnt/mega nfs4 rw,soft 0 0\n")
BAD_CONTAINER = ("overlay / overlay rw 0 0\n"
                 "/dev/mapper/pve-root /workspace ext4 rw 0 0\n"
                 "/dev/mapper/pve-root /projects ext4 rw 0 0\n")
GOOD_CONTAINER = ("overlay / overlay rw 0 0\n"
                  "192.168.1.247:/opt/data/cloud/mega/Domains /workspace nfs4 rw 0 0\n"
                  "192.168.1.247:/opt/data/cloud/mega/Domains /projects nfs4 rw 0 0\n"
                  "/dev/mapper/pve-vm--109--disk--0 /workspace/.git ext4 ro 0 0\n")


def _load(tmp_path):
    return conftest._load_module_from_path(GUARD, "canvas_workspace_guard", {"CANVAS_GUARD_STATE": str(tmp_path / "s.json")})


def test_the_top_of_stacked_mounts_is_the_host_identity_and_the_incident_container_differs(tmp_path):
    mod = _load(tmp_path)
    assert mod.mount_identity(HOST_STACKED, "/mnt/mega") == NFS                       # the LAST line wins, not the first
    assert mod.mount_identity(BAD_CONTAINER, "/workspace") == LOCAL
    assert mod.mount_identity(GOOD_CONTAINER, "/workspace") == NFS                    # not the nested /workspace/.git mount
    assert mod.mount_identity(GOOD_CONTAINER, "/workspace/x/y") == NFS                # a path inside takes its mount
    assert mod.mount_identity("", "/mnt/mega") is None


def test_the_bad_bind_is_confirmed_once_then_recreated(tmp_path):
    mod = _load(tmp_path)
    bad = {"/workspace": LOCAL, "/projects": LOCAL}
    assert mod.decide(NFS, True, bad, 0, 0.0, 1000.0)[0] == "confirm"        # first sighting: wait one more pass
    action, reason = mod.decide(NFS, True, bad, 1, 0.0, 1000.0)
    assert action == "recreate"
    assert "/projects, /workspace" in reason and "ext4" in reason


def test_a_good_bind_and_unknowns_never_recreate(tmp_path):
    mod = _load(tmp_path)
    good = {"/workspace": NFS, "/projects": NFS}
    assert mod.decide(NFS, True, good, 5, 0.0, 1000.0)[0] == "ok"
    assert mod.decide(NFS, True, {"/workspace": None}, 5, 0.0, 1000.0)[0] == "ok"        # unreadable /proc/mounts is not a mismatch
    assert mod.decide(None, True, {"/workspace": LOCAL}, 5, 0.0, 1000.0)[0] == "wait"    # the host side is unknown
    assert mod.decide(NFS, True, {"/workspace": LOCAL}, 5, 0.0, 1000.0, running=False)[0] == "idle"


def test_an_unpopulated_root_waits_because_a_recreate_would_bind_the_same_emptiness(tmp_path):
    mod = _load(tmp_path)
    assert mod.decide(LOCAL, False, {"/workspace": NFS}, 5, 0.0, 1000.0)[0] == "wait"


def test_a_recreate_is_not_repeated_inside_the_cooldown(tmp_path):
    mod = _load(tmp_path)
    bad = {"/workspace": LOCAL}
    assert mod.decide(NFS, True, bad, 3, 900.0, 1000.0)[0] == "held"
    assert mod.decide(NFS, True, bad, 3, 900.0, 900.0 + mod.COOLDOWN_S + 1)[0] == "recreate"


def test_only_binds_of_the_project_root_are_compared(tmp_path):
    mod = _load(tmp_path)
    info = {"Mounts": [{"Type": "bind", "Source": mod.ROOT, "Destination": "/workspace"},
                       {"Type": "bind", "Source": mod.ROOT + "/", "Destination": "/projects"},
                       {"Type": "bind", "Source": "/root/x", "Destination": "/x"},
                       {"Type": "volume", "Source": mod.ROOT, "Destination": "/vol"}]}
    assert mod.root_destinations(info) == ["/projects", "/workspace"]


def _drive(mod, monkeypatch, container_mounts, state, recreate_fixes=True, argv=()):
    """One main() pass with every host call stubbed; returns (exit code, the commands it ran)."""
    ran = []
    info = {"State": {"Running": True}, "Mounts": [{"Type": "bind", "Source": mod.ROOT, "Destination": "/workspace"}],
            "Config": {"Labels": {"com.docker.compose.project.working_dir": "/opt/stacks/agent-canvas",
                                  "com.docker.compose.service": "agent-canvas",
                                  "com.docker.compose.project.config_files": "/opt/stacks/agent-canvas/compose.yaml"}}}
    monkeypatch.setattr(mod, "inspect", lambda name: info)
    monkeypatch.setattr(mod, "host_mounts", lambda: HOST_STACKED.replace("/mnt/mega", mod.ROOT))
    monkeypatch.setattr(mod, "root_populated", lambda: True)
    monkeypatch.setattr(mod, "container_ids", lambda dests: {d: mod.mount_identity(container_mounts[0], d) for d in dests})
    monkeypatch.setattr(mod, "notify", lambda severity, text: ran.append(("notify", severity)))
    monkeypatch.setattr(mod, "_run", lambda cmd, timeout, cwd=None: ran.append(tuple(cmd)) or (0, ""))
    monkeypatch.setattr(mod, "time", types.SimpleNamespace(time=lambda: 10_000.0, sleep=lambda s: None))

    def fake_recreate(info_):
        ran.append(("recreate",))
        if recreate_fixes:
            container_mounts[0] = GOOD_CONTAINER             # what the real recreate does: the bind is resolved afresh
        return 0, "Recreated"
    monkeypatch.setattr(mod, "recreate", fake_recreate)
    mod.save_state(state)
    return mod.main(list(argv)), ran


def test_two_bad_passes_recreate_once_verify_and_resume_the_rooms(tmp_path, monkeypatch):
    mod = _load(tmp_path)
    mounts = [BAD_CONTAINER]
    rc, ran = _drive(mod, monkeypatch, mounts, {})
    assert rc == 0 and ("recreate",) not in ran                      # pass 1: only confirms
    assert mod.load_state()["streak"] == 1
    rc, ran = _drive(mod, monkeypatch, mounts, mod.load_state())
    assert rc == 0 and ("recreate",) in ran
    assert ("notify", "warning") in ran and ("notify", "critical") not in ran
    assert ("systemctl", "start", "--no-block", mod.RESUME_UNIT) in ran
    assert mod.load_state()["last_fix"] == 10_000.0 and mod.load_state()["streak"] == 0


def test_a_recreate_that_does_not_fix_the_bind_is_critical_and_does_not_resume_rooms(tmp_path, monkeypatch):
    mod = _load(tmp_path)
    rc, ran = _drive(mod, monkeypatch, [BAD_CONTAINER], {"streak": 1}, recreate_fixes=False)
    assert rc == 1 and ("recreate",) in ran and ("notify", "critical") in ran
    assert not any(cmd[:2] == ("systemctl", "start") for cmd in ran if len(cmd) > 2)


def test_check_mode_changes_nothing(tmp_path, monkeypatch):
    mod = _load(tmp_path)
    rc, ran = _drive(mod, monkeypatch, [BAD_CONTAINER], {"streak": 1}, argv=["--check"])
    assert rc == 0 and ran == []
    assert mod.load_state() == {"streak": 1}


# ---- the drop-ins and the table -----------------------------------------------------------------------

def test_the_host_and_the_docker_drop_ins_wait_a_bounded_time_and_never_require():
    for path in ("pve-container@109.service.d/10-wait-for-mega.conf", "docker.service.d/10-wait-for-mega.conf"):
        text = open(SD + path, encoding="utf-8").read()
        live = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
        assert "Requires=" not in live, path                # Requires= would keep the guest down while VM 105 is down
        pre = re.search(r"ExecStartPre=(.*)", live).group(1)
        assert "seq 60" in pre.replace("$$", "$") and "sleep 5" in pre and pre.rstrip("'").endswith("exit 0")


def test_the_docker_drop_in_waits_for_the_marker_then_starts_anyway(tmp_path):
    text = open(SD + "docker.service.d/10-wait-for-mega.conf", encoding="utf-8").read()
    pre = re.search(r"ExecStartPre=/bin/sh -c '(.*)'$", text, re.M).group(1).replace("$$", "$")
    rigconf_py = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rigconf.py")      # the root is read through the one reader
    pre = pre.replace("/usr/local/lib/rigconf.py", rigconf_py).replace("seq 60", "seq 2").replace("sleep 5", "sleep 0")
    (tmp_path / "rig.conf").write_text("PROJECTS_ROOT=%s\n" % (tmp_path / "tree"))
    (tmp_path / "tree").mkdir()
    env = {k: v for k, v in os.environ.items() if k != "PROJECTS_ROOT"}
    env["RIG_CONF"] = str(tmp_path / "rig.conf")
    gone = subprocess.run(["sh", "-c", pre], capture_output=True, text=True, env=env)
    assert gone.returncode == 0 and "starting docker anyway" in gone.stderr            # no marker: waits out, then starts
    (tmp_path / "tree" / ".keepme").write_text("")
    there = subprocess.run(["sh", "-c", pre], capture_output=True, text=True, env=env)
    assert there.returncode == 0 and there.stderr == ""                                # the real tree: straight through


def test_rig_ship_knows_the_guard_its_units_and_both_drop_ins():
    rs = conftest._load_module_from_path(conftest.REPO_ROOT + "/rig/rig-ship", "rig_ship_guard_rows", {})
    def hit(path):
        res = rs.resolve("devtools-stacks/" + path)
        assert res.kind == "files", (path, res)
        return sorted((t.host, t.live) for t in res.targets)
    assert hit("host-scripts/canvas-workspace-guard") == [("109", "/usr/local/bin/canvas-workspace-guard")]
    assert hit("systemd/canvas-workspace-guard.timer") == [("109", "/etc/systemd/system/canvas-workspace-guard.timer")]
    assert ("109", "/etc/systemd/system/canvas-workspace-guard.service.d/10-rig-onfailure.conf") in hit("systemd/rig-dropins/rig-onfailure.conf")
    assert hit("systemd/pve-container@109.service.d/10-wait-for-mega.conf") == [
        ("serv1", "/etc/systemd/system/pve-container@109.service.d/10-wait-for-mega.conf")]
    assert hit("systemd/docker.service.d/10-wait-for-mega.conf") == [
        ("109", "/etc/systemd/system/docker.service.d/10-wait-for-mega.conf")]
    assert rs.is_unit_dropin("/etc/systemd/system/docker.service.d/10-wait-for-mega.conf")


def test_the_guard_script_is_python():
    compile(open(GUARD, encoding="utf-8").read(), GUARD, "exec")
