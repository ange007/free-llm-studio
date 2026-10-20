"""The gateway's unit files must work on a host that is not this rig: the proxy's executable is a variable with a documented
default, the memory limit ships as a drop-in the host can override, and the watcher finds the proxy's cgroup through systemd."""
import os
import re

import conftest

STACKS = os.path.join(conftest.REPO_ROOT, "devtools-stacks")      # the rig's own files (the gateway's units, tools and drop-in sources are in core/, below)
CORE = os.path.join(conftest.REPO_ROOT, "core")
UNIT = os.path.join(CORE, "systemd", "litellm.service")
DROPIN = os.path.join(CORE, "systemd", "litellm.service.d", "10-memory-max.conf")
WATCH = os.path.join(CORE, "litellm", "litellm-memory-watch")


def _lines(path):
    with open(path, encoding="utf-8") as handle:
        return [line.rstrip("\n") for line in handle]


def test_the_executable_is_a_variable_with_a_default_and_an_optional_override_file():
    lines = _lines(UNIT)
    start = [line for line in lines if line.startswith("ExecStart=")]
    assert start == ["ExecStart=/usr/bin/env ${LITELLM_BIN} --config /etc/litellm/config.running.yaml --port 4000 --host 0.0.0.0"], (
        "systemd does not expand a variable in the program position, so `env` is the program and the variable an argument")
    assert "Environment=LITELLM_BIN=/root/.local/bin/litellm" in lines, "the documented default"
    assert "EnvironmentFile=-/etc/default/litellm" in lines, "a missing file is not an error; the host's value wins when there is one"
    assert lines.index("Environment=LITELLM_BIN=/root/.local/bin/litellm") < lines.index("EnvironmentFile=-/etc/default/litellm"), (
        "EnvironmentFile= overrides Environment=, so the default is set first")
    assert not [line for line in lines if re.match(r"^\s*Exec\w+=/root/", line)], "no program of the unit sits under /root"


def test_the_core_ships_a_default_memory_bound_that_a_host_drop_in_overrides():
    lines = _lines(DROPIN)
    assert "[Service]" in lines and "MemoryMax=3G" in lines and "MemorySwapMax=0" in lines
    name = os.path.basename(DROPIN)
    # drop-ins apply in file-name order and the last one wins: this rig's own bound (litellm/92-memory-max.conf) sorts after it
    assert name < "90-memory-max.conf" and name < "92-memory-max.conf"
    assert os.path.isfile(os.path.join(STACKS, "litellm", "92-memory-max.conf")), "the rig keeps its own limit"


def test_the_watcher_asks_systemd_for_the_cgroup_and_falls_back_to_the_default_place(monkeypatch):
    module = conftest._load_module_from_path(WATCH, "litellm_memory_watch_cgroup", {})
    module.CGROUP = ""
    asked = []

    class Done(object):
        stdout = "/system.slice/litellm.service\n"

    def run(command, **kwargs):
        asked.append(command)
        return Done()

    monkeypatch.setattr(module.subprocess, "run", run)
    assert module.cgroup_dir() == "/sys/fs/cgroup/system.slice/litellm.service"
    assert asked == [["systemctl", "show", "litellm.service", "-p", "ControlGroup", "--value"]]
    Done.stdout = "/machine.slice/litellm-gateway.service\n"
    assert module.cgroup_dir() == "/sys/fs/cgroup/machine.slice/litellm-gateway.service", "wherever systemd put the unit"
    Done.stdout = "\n"
    assert module.cgroup_dir() == module.CGROUP_FALLBACK, "the unit is not loaded"

    def broken(command, **kwargs):
        raise OSError("no systemctl")

    monkeypatch.setattr(module.subprocess, "run", broken)
    assert module.cgroup_dir() == module.CGROUP_FALLBACK
    module.CGROUP = "/somewhere/else"
    assert module.cgroup_dir() == "/somewhere/else", "an explicit directory wins"
