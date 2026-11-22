# -*- coding: utf-8 -*-
"""rig-host-2026-10-19-agent-test-runs-starve-devtools: the memory cap on CT 109's pct-exec cgroup survives a CT restart.

Three halves, none of which touches a host: the hypervisor script's logic (rig-test-cap, against a fake cgroup directory and
a stubbed `pct`), the rows rig-ship ships it with, and the in-container wait of rig/pt.py, plus the installer's retire step.
"""
import importlib.machinery
import importlib.util
import os
import subprocess

import pytest

import conftest

ROOT = conftest.REPO_ROOT
SCRIPT = os.path.join(ROOT, "devtools-stacks", "host-scripts", "rig-test-cap")
GIB = 1 << 30
WANT = {"memory.high": 4608 << 20, "memory.swap.max": 512 << 20, "memory.max": 5 * GIB}


def _load():
    return conftest._load_module_from_path(SCRIPT, "rig_test_cap", {})


@pytest.fixture
def cap(tmp_path, monkeypatch):
    """The script with its cgroup in tmp_path, rig.conf in tmp_path, and `pct` / the notifier recorded instead of run."""
    for key in ("RIG_TEST_CAP", "RIG_TEST_CAP_HIGH", "RIG_TEST_CAP_MAX", "RIG_TEST_CAP_SWAP", "RIG_DEVTOOLS_CT", "RIG_GATEWAY_CT"):
        monkeypatch.delenv(key, raising=False)
    conf = tmp_path / "rig.conf"
    conf.write_text("# an empty rig\n", encoding="utf-8")
    monkeypatch.setenv("RIG_CONF", str(conf))
    mod = _load()
    mod.CGROUP_TEMPLATE = str(tmp_path / "lxc" / "{ct}" / "ns" / ".lxc")
    mod.cgdir = tmp_path / "lxc" / "109" / "ns" / ".lxc"
    mod.conf_file = conf
    mod.calls, mod.notices = [], []
    mod.state = {"running": True}

    def fake_run(cmd, timeout=30):
        mod.calls.append(list(cmd))
        if cmd[:2] == ["pct", "status"]:
            return 0, "status: running\n" if mod.state["running"] else "status: stopped\n", ""
        if cmd[:2] == ["pct", "exec"] and cmd[-1] == "true":        # the first `pct exec` after a start makes the cgroup
            _make(type(mod.cgdir)(mod.CGROUP_TEMPLATE.format(ct=cmd[2])))
            return 0, "", ""
        raise AssertionError("unexpected command: %r" % (cmd,))

    mod.run = fake_run
    mod.notify = lambda text, severity="warning", kind="test-cap-reapplied": mod.notices.append(text) or 0
    return mod


def _make(path, high="max", swap="max", top="max", current="435277824"):
    path.mkdir(parents=True, exist_ok=True)
    for name, value in (("memory.high", high), ("memory.swap.max", swap), ("memory.max", top), ("memory.current", current)):
        (path / name).write_text(str(value) + "\n", encoding="utf-8")


def _values(path):
    return {n: (path / n).read_text().strip() for n in ("memory.high", "memory.swap.max", "memory.max")}


IN_PLACE = {"high": str(WANT["memory.high"]), "swap": str(WANT["memory.swap.max"]), "top": str(WANT["memory.max"])}


# ---- sizes and the configuration ----

@pytest.mark.parametrize("text,value", [("4608M", 4831838208), ("5G", 5368709120), ("5368709120", 5368709120), ("512m", 536870912),
                                        (" 1 G ", GIB), ("max", "max"), ("MAX", "max"), ("2GiB", 2 * GIB), ("1024K", 1 << 20)])
def test_a_size_is_bytes_or_a_number_with_a_binary_unit_or_max(cap, text, value):
    assert cap.parse_size(text) == value


@pytest.mark.parametrize("text", ["", "5 gigs", "-1G", "4.5G", "G", "off", "5GB5"])
def test_a_value_that_is_not_a_size_is_refused_not_read_as_no_cap(cap, text):
    with pytest.raises(cap.ConfigError):
        cap.parse_size(text)


def test_without_rig_conf_keys_the_values_set_by_hand_on_2026_10_19_are_wanted(cap):
    assert cap.wanted() == WANT


def test_the_values_come_from_rig_conf_not_from_the_script(cap):
    cap.conf_file.write_text("RIG_TEST_CAP_HIGH=3G\nexport RIG_TEST_CAP_MAX=4G  # a smaller host\nRIG_TEST_CAP_SWAP=0\n", encoding="utf-8")
    assert cap.wanted() == {"memory.high": 3 * GIB, "memory.swap.max": 0, "memory.max": 4 * GIB}


def test_the_environment_overrides_rig_conf(cap, monkeypatch):
    cap.conf_file.write_text("RIG_TEST_CAP_MAX=4G\n", encoding="utf-8")
    monkeypatch.setenv("RIG_TEST_CAP_MAX", "6G")
    assert cap.wanted()["memory.max"] == 6 * GIB


def test_a_high_above_max_is_a_bad_configuration(cap):
    cap.conf_file.write_text("RIG_TEST_CAP_HIGH=6G\nRIG_TEST_CAP_MAX=5G\n", encoding="utf-8")
    with pytest.raises(cap.ConfigError, match="above RIG_TEST_CAP_MAX"):
        cap.wanted()
    assert cap.check() == 2 and cap.calls == [] and cap.notices == []


def test_a_typo_in_a_value_names_its_key(cap):
    cap.conf_file.write_text("RIG_TEST_CAP_SWAP=lots\n", encoding="utf-8")
    with pytest.raises(cap.ConfigError, match="RIG_TEST_CAP_SWAP"):
        cap.wanted()


# ---- the check ----

def test_a_cap_in_place_changes_nothing_says_nothing_and_asks_no_one(cap, capsys):
    _make(cap.cgdir, **IN_PLACE)
    assert cap.check() == 0
    assert cap.calls == [] and cap.notices == []        # not even `pct status`: the cgroup is there and right
    assert "cap in place" in capsys.readouterr().out


def test_after_a_ct_restart_the_missing_cgroup_is_made_capped_and_told_once(cap):
    assert not cap.cgdir.exists()
    assert cap.check() == 0
    assert cap.calls == [["pct", "status", "109"], ["pct", "exec", "109", "--", "true"]]
    assert _values(cap.cgdir) == {"memory.high": str(WANT["memory.high"]), "memory.swap.max": str(WANT["memory.swap.max"]),
                                  "memory.max": str(WANT["memory.max"])}
    assert len(cap.notices) == 1
    assert "had no memory cap" in cap.notices[0] and "CT was restarted" in cap.notices[0]
    assert "memory.high 4.5G" in cap.notices[0] and "memory.max 5G" in cap.notices[0] and "memory.swap.max 512M" in cap.notices[0]
    assert cap.check() == 0 and len(cap.notices) == 1    # the next minute is quiet


def test_a_cgroup_that_exists_but_has_no_cap_is_capped_too(cap):
    _make(cap.cgdir)
    assert cap.check() == 0
    assert _values(cap.cgdir)["memory.max"] == str(WANT["memory.max"])
    assert len(cap.notices) == 1 and "had no memory cap" in cap.notices[0]


def test_a_changed_value_is_put_back_and_the_old_one_is_named(cap):
    _make(cap.cgdir, **dict(IN_PLACE, top=str(8 * GIB)))
    assert cap.check() == 0
    assert _values(cap.cgdir)["memory.max"] == str(WANT["memory.max"])
    assert len(cap.notices) == 1 and "had changed" in cap.notices[0] and "memory.max was 8G" in cap.notices[0]
    assert "memory.high" not in cap.notices[0]           # only what differed


def test_a_new_value_in_rig_conf_is_applied_to_a_cgroup_that_has_the_old_one(cap):
    _make(cap.cgdir, **IN_PLACE)
    cap.conf_file.write_text("RIG_TEST_CAP_HIGH=3G\nRIG_TEST_CAP_MAX=4G\n", encoding="utf-8")
    assert cap.check() == 0
    assert _values(cap.cgdir) == {"memory.high": str(3 * GIB), "memory.swap.max": str(WANT["memory.swap.max"]), "memory.max": str(4 * GIB)}


def test_a_stopped_container_is_nothing_to_cap_and_is_never_started(cap):
    cap.state["running"] = False
    assert cap.check() == 0
    assert cap.calls == [["pct", "status", "109"]] and cap.notices == [] and not cap.cgdir.exists()


def test_nothing_the_script_runs_can_start_stop_or_restart_a_guest(cap):
    for setup in (lambda: None, lambda: _make(cap.cgdir, **dict(IN_PLACE, top="max"))):
        setup()
        cap.check()
    verbs = {c[1] for c in cap.calls}
    assert verbs <= {"status", "exec"}, cap.calls
    assert all(c[-1] == "true" for c in cap.calls if c[1] == "exec")


def test_the_container_is_the_devtools_guest_of_rig_conf(cap):
    cap.conf_file.write_text("RIG_DEVTOOLS_CT=211\n", encoding="utf-8")
    cap.CGROUP_TEMPLATE = str(cap.cgdir.parents[2] / "{ct}" / "ns" / ".lxc")
    assert cap.check() == 0
    assert cap.calls[0] == ["pct", "status", "211"] and (cap.cgdir.parents[2] / "211" / "ns" / ".lxc" / "memory.max").exists()


def test_a_dry_run_changes_nothing_and_tells_nobody(cap, capsys):
    _make(cap.cgdir)
    assert cap.check(dry=True) == 0
    assert _values(cap.cgdir) == {"memory.high": "max", "memory.swap.max": "max", "memory.max": "max"}
    assert cap.notices == [] and "would apply" in capsys.readouterr().out


def test_a_value_that_does_not_read_back_fails_the_unit_so_on_failure_tells_and_the_notice_is_not_claimed(cap, capsys):
    _make(cap.cgdir)
    cap.apply_limits = lambda cgdir, diff: ["memory.max: Device or resource busy"]
    assert cap.check() == 1
    assert cap.notices == [] and "not in place" in capsys.readouterr().out


def test_a_cgroup_that_does_not_appear_after_pct_exec_fails_the_unit(cap):
    cap.run = lambda cmd, timeout=30: (0, "status: running\n", "")
    assert cap.check() == 1 and cap.notices == []


def test_rig_test_cap_off_touches_nothing(cap):
    cap.conf_file.write_text("RIG_TEST_CAP=off\n", encoding="utf-8")
    assert cap.check() == 0 and cap.calls == [] and not cap.cgdir.exists()


def test_writes_go_high_then_swap_then_max_and_a_cgroup_over_the_new_max_is_said_so(cap):
    order = []
    real = cap.io.open

    def spy(path, mode="r", *a, **kw):
        if "w" in mode:
            order.append(os.path.basename(str(path)))
        return real(path, mode, *a, **kw)

    cap.io = type("io", (), {"open": staticmethod(spy)})
    _make(cap.cgdir, current=str(9 * GIB))
    assert cap.check() == 0
    assert order == ["memory.high", "memory.swap.max", "memory.max"]
    assert "above the new max" in cap.notices[0]


def test_status_reads_wanted_against_actual_and_exits_one_when_they_differ(cap, capsys):
    assert cap.status() == 1 and "no cap" in capsys.readouterr().out         # no cgroup yet
    _make(cap.cgdir, **IN_PLACE)
    assert cap.status() == 0
    _make(cap.cgdir, **dict(IN_PLACE, top="max"))
    assert cap.status() == 1 and "DIFFERS" in capsys.readouterr().out


# ---- rig-ship ships it ----

def _ship():
    loader = importlib.machinery.SourceFileLoader("rig_ship_for_test_cap", os.path.join(ROOT, "rig", "rig-ship"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _targets(rs, path):
    res = rs.resolve("devtools-stacks/" + path)
    assert res.kind == "files", res
    return sorted((t.host, t.live, t.role) for t in res.targets)


def test_rig_ship_puts_the_script_and_its_units_on_serv1_and_nowhere_else():
    rs = _ship()
    assert _targets(rs, "host-scripts/rig-test-cap") == [("serv1", "/usr/local/bin/rig-test-cap", "write")]
    for unit in ("rig-test-cap.service", "rig-test-cap.timer"):
        assert _targets(rs, "systemd/" + unit) == [("serv1", "/etc/systemd/system/" + unit, "write")]


def test_the_service_carries_the_shared_failed_units_hook_and_the_timer_does_not():
    rs = _ship()
    hooks = [t for t in rs.onfailure_targets() if "rig-test-cap" in t.live]
    assert [(t.host, t.live) for t in hooks] == [("serv1", "/etc/systemd/system/rig-test-cap.service.d/10-rig-onfailure.conf")]
    assert rs.resolve("devtools-stacks/systemd/rig-dropins/rig-onfailure.conf").kind == "files"
    assert "OnFailure=rig-notify@%n.service" in open(os.path.join(ROOT, "devtools-stacks/systemd/rig-dropins/rig-onfailure.conf")).read()


def test_the_script_finds_its_guest_ids_beside_itself_on_serv1():
    rs = _ship()
    assert _targets(rs, "host-scripts/rigguests.py") == [("serv1", "/usr/local/bin/rigguests.py", "write")]


def test_the_units_run_the_script_every_minute_and_the_timer_is_installable():
    unit = open(os.path.join(ROOT, "devtools-stacks/systemd/rig-test-cap.service"), encoding="utf-8").read()
    timer = open(os.path.join(ROOT, "devtools-stacks/systemd/rig-test-cap.timer"), encoding="utf-8").read()
    assert "ExecStart=/usr/local/bin/rig-test-cap check" in unit and "Type=oneshot" in unit
    assert "OnUnitActiveSec=1min" in timer and "OnBootSec=" in timer and "WantedBy=timers.target" in timer


def test_the_keys_are_documented_in_rig_conf_example():
    text = open(os.path.join(ROOT, "devtools-stacks/host-scripts/rig.conf.example"), encoding="utf-8").read()
    for key in ("RIG_TEST_CAP_HIGH", "RIG_TEST_CAP_MAX", "RIG_TEST_CAP_SWAP", "RIG_TEST_CAP"):
        assert "#" + key + "=" in text


# ---- pt.py: a run waits for the cap and says when it is not there ----

def _pt():
    spec = importlib.util.spec_from_file_location("pt_for_test_cap", os.path.join(ROOT, "rig", "pt.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_only_the_pct_exec_cgroup_is_expected_to_have_the_cap():
    pt = _pt()
    assert pt.cap_file("0::/.lxc\n", "/sys/fs/cgroup") == "/sys/fs/cgroup/.lxc/memory.max"
    assert pt.cap_file("0::/ns/.lxc/\n", "/c") == "/c/ns/.lxc/memory.max"
    assert pt.cap_file("0::/system.slice/cron.service\n") is None        # a service or a cron job: nothing expected
    assert pt.cap_file("") is None


def test_a_run_starts_at_once_when_the_cap_is_on_and_waits_when_it_is_not(tmp_path):
    pt = _pt()
    f = tmp_path / "memory.max"
    f.write_text("5368709120\n")
    slept = []
    assert pt.await_cap(str(f), wait=90, sleep=slept.append) is True and slept == []
    f.write_text("max\n")

    def sleep(seconds):
        slept.append(seconds)
        if len(slept) == 3:                     # the host's timer put the cap on during the wait
            f.write_text("5368709120\n")

    assert pt.await_cap(str(f), wait=90, sleep=sleep) is True and slept == [5, 5, 5]


def test_without_a_cap_after_the_wait_the_run_goes_on_but_warns_loudly(tmp_path, capsys):
    pt = _pt()
    f = tmp_path / "memory.max"
    f.write_text("max\n")
    assert pt.await_cap(str(f), wait=10, sleep=lambda s: None) is False
    out = capsys.readouterr().out
    assert "waiting up to 10s" in out and "WARNING: no memory cap" in out and "rig-test-cap" in out


def test_a_missing_file_is_not_this_checks_business(tmp_path):
    assert _pt().await_cap(str(tmp_path / "nope"), wait=0, sleep=lambda s: None) is True


# ---- the installer retires every other way to run pytest on CT 109 ----

def _retire_block():
    text = open(os.path.join(ROOT, "rig", "pt-install.sh"), encoding="utf-8").read()
    start = text.index("# retire the other ways")
    return text[start:text.index("printf '17 * * * *", start)]


def test_the_installer_moves_unseated_runners_aside_and_stubs_the_two_named_ones(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "rcfix.sh").write_text("/root/.local/bin/uv run --with pytest python -m pytest -q tests/x.py\n")
    (root / "keep.sh").write_text("echo not a test runner\n")
    (root / "pt.sh").write_text("exec python3 /root/pt.py\n -m pytest\n")
    (root / "suite.sh").write_text("timeout 900 uv run --with pytest python -m pytest -n 3\n")
    (root / "pt-legacy.sh").write_text("uv run python -m pytest\n")
    script = "d=20261019\n" + _retire_block().replace("/root/", str(root) + "/")
    for _ in range(2):                                      # idempotent: the second run changes nothing
        done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr
    kept = root / "retired-test-scripts-20261019"
    assert not (root / "rcfix.sh").exists() and (kept / "rcfix.sh").exists()
    assert (root / "keep.sh").exists() and "-m pytest" in (root / "pt.sh").read_text()      # pt.sh is the wrapper's own door
    for name in ("suite.sh", "pt-legacy.sh"):
        stub = (root / name).read_text()
        assert "RETIRED" in stub and "-m pytest" not in stub and "exit 2" in stub
        assert "-m pytest" in (kept / name).read_text()                                      # the original is backed up, once
    assert subprocess.run(["bash", str(root / "suite.sh")], capture_output=True, text=True).returncode == 2


def test_the_installer_finds_the_hypervisor_from_its_own_location_not_from_the_callers_directory(tmp_path):
    """`rig/pt-install.sh` cd's into rig/ and read rig/mcp/hosts.toml by a path relative to the caller: 'no hypervisor address' unless RIG_HOST was set."""
    stub = tmp_path / "stub"
    stub.write_text('#!/bin/bash\necho "$*" >> "$STUB_LOG"\nexit 0\n')
    stub.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "RIG_HOST"}
    env.update(RIG_SHIP_SSH=str(stub), RIG_SHIP_SCP=str(stub), STUB_LOG=str(tmp_path / "log"))
    for where, call in ((ROOT, "rig/pt-install.sh"), (os.path.join(ROOT, "rig"), "./pt-install.sh"), (str(tmp_path), os.path.join(ROOT, "rig", "pt-install.sh"))):
        done = subprocess.run(["bash", call], cwd=where, env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        assert done.returncode == 0 and "REFUSED" not in done.stdout, (where, call, done.stdout, done.stderr)
    assert (tmp_path / "log").read_text().count("root@") >= 3
