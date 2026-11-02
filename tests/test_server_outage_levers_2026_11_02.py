# -*- coding: utf-8 -*-
"""host-outage-levers-2026-11-02: Home Assistant's SSH key may also stop and start the rig's autodispatch (through the panel) and CT 110,
and nothing else.

No host: server-outage-levers runs for real against shell shims on PATH (pct, curl, logger); server-quiet-mode-ssh runs as a copy whose
/usr/local/bin is a temp dir of recording shims. rig-ship is loaded by path and only its table is read."""
import importlib.machinery
import importlib.util
import os
import stat
import subprocess

import pytest

import conftest

ROOT = conftest.REPO_ROOT
HS = os.path.join(ROOT, "devtools-stacks", "host-scripts")
LEVERS = os.path.join(HS, "server-outage-levers")
SSH = os.path.join(HS, "server-quiet-mode-ssh")
TOKEN = "s3cret-token-value"

PCT = r"""#!/bin/sh
echo "pct $*" >> "$SHIM_LOG"
case "$1" in
    exec) shift 3; exec "$@" ;;
    status) echo "status: $(cat "$SHIM_DIR/llm-state")" ;;
    shutdown) [ -f "$SHIM_DIR/shutdown-fails" ] && exit 1; echo stopped > "$SHIM_DIR/llm-state" ;;
    stop) echo stopped > "$SHIM_DIR/llm-state" ;;
    start) echo running > "$SHIM_DIR/llm-state" ;;
esac
"""
CURL = r"""#!/bin/sh
echo "curl $*" >> "$SHIM_LOG"
case " $* " in *" -H @- "*) cat > "$SHIM_DIR/curl-stdin" ;; esac
[ -f "$SHIM_DIR/panel-down" ] && exit 7
case " $* " in
    *" -d "*) cat "$SHIM_DIR/post-answer" ;;
    *) cat "$SHIM_DIR/get-answer" ;;
esac
"""
LOGGER = r"""#!/bin/sh
echo "logger $*" >> "$SHIM_LOG"
"""


def _shim(directory, name, body):
    path = directory / name
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def box(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in (("pct", PCT), ("curl", CURL), ("logger", LOGGER)):
        _shim(bindir, name, body)
    (tmp_path / "token").write_text(TOKEN + "\n")
    (tmp_path / "llm-state").write_text("running\n")
    (tmp_path / "get-answer").write_text('{"values": {"dispatch.mode": "on"}}')
    (tmp_path / "post-answer").write_text('{"ok": true, "changed": {}, "refused": {}}')
    (tmp_path / "log").write_text("")
    env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"], SHIM_DIR=str(tmp_path), SHIM_LOG=str(tmp_path / "log"),
               PANEL_TOKEN_FILE=str(tmp_path / "token"))

    class Box:
        dir = tmp_path

        def run(self, *args):
            done = subprocess.run(["bash", LEVERS, *args], env=env, capture_output=True, text=True, timeout=60)
            return done.returncode, done.stdout, done.stderr

        def log(self):
            return (tmp_path / "log").read_text()

        def clear_log(self):
            (tmp_path / "log").write_text("")

    return Box()


def test_dispatch_off_posts_through_the_panel_and_reads_the_value_back(box):
    (box.dir / "post-answer").write_text('{"ok": true, "changed": {"dispatch.mode": "off"}, "refused": {}}')
    (box.dir / "get-answer").write_text('{"values": {"dispatch.mode": "off"}}')
    rc, out, err = box.run("dispatch", "off")
    assert (rc, out.strip()) == (0, "dispatch: off"), err
    log = box.log()
    assert '"dispatch.mode":"off"' in log and '"who":"hass"' in log and "pct exec 109 -- sh -c" in log
    assert "logger -t server-outage-levers dispatch off" in log
    assert TOKEN not in log                                           # the token is in no argument list...
    assert TOKEN in (box.dir / "curl-stdin").read_text()              # ...it goes to curl on stdin, inside the container's shell
    assert TOKEN not in out + err


def test_dispatch_on_and_status(box):
    rc, out, _ = box.run("dispatch", "on")
    assert (rc, out.strip()) == (0, "dispatch: on")
    assert '"dispatch.mode":"on"' in box.log()
    box.clear_log()
    (box.dir / "get-answer").write_text('{"values": {"dispatch.mode": "dry"}}')
    rc, out, _ = box.run("dispatch", "status")
    assert (rc, out.strip()) == (0, "dispatch: dry")
    log = box.log()
    assert "curl -s -m 10 http" in log and not [l for l in log.splitlines() if l.startswith("curl") and "-d" in l.split()]
    assert not [l for l in log.splitlines() if l.startswith("logger")]            # status posts nothing and logs nothing


def test_dispatch_refused_and_down_exit_nonzero_with_a_short_message(box):
    (box.dir / "post-answer").write_text('{"ok": false, "refused": {"dispatch.mode": "no"}}')
    rc, out, err = box.run("dispatch", "off")
    assert rc == 4 and out == "" and "refused" in err
    (box.dir / "panel-down").write_text("")
    rc, out, err = box.run("dispatch", "off")
    assert rc == 3 and "not answering" in err
    rc, out, err = box.run("dispatch", "status")
    assert rc == 3 and out == ""
    (box.dir / "token").write_text("")
    (box.dir / "panel-down").unlink()
    rc, _, err = box.run("dispatch", "off")
    assert rc == 3 and "token" in err and TOKEN not in err


def test_llm_stop_is_graceful_then_forced_and_idempotent(box):
    rc, out, _ = box.run("llm", "stop")
    assert (rc, out.strip()) == (0, "llm: stopped")
    log = box.log()
    assert "pct shutdown 110 --timeout 30" in log and "pct stop" not in log and "logger -t server-outage-levers llm stop" in log
    box.clear_log()
    rc, out, _ = box.run("llm", "stop")                                # already stopped: nothing to do
    assert (rc, out.strip()) == (0, "llm: stopped") and "shutdown" not in box.log() and "logger" not in box.log()
    (box.dir / "llm-state").write_text("running\n")
    (box.dir / "shutdown-fails").write_text("")
    rc, out, _ = box.run("llm", "stop")
    assert (rc, out.strip()) == (0, "llm: stopped") and "pct stop 110" in box.log()


def test_llm_start_and_status(box):
    rc, out, _ = box.run("llm", "start")                              # running already: no `pct start`
    assert (rc, out.strip()) == (0, "llm: running") and "pct start" not in box.log()
    (box.dir / "llm-state").write_text("stopped\n")
    rc, out, _ = box.run("llm", "status")
    assert (rc, out.strip()) == (0, "llm: stopped") and "pct start" not in box.log()
    rc, out, _ = box.run("llm", "start")
    assert (rc, out.strip()) == (0, "llm: running") and "pct start 110" in box.log()


def test_the_levers_take_no_other_words_and_no_guest_id(box):
    for args in (("llm", "reboot"), ("llm",), ("dispatch", "dry"), ("dispatch",), ("pct",), ()):
        rc, out, err = box.run(*args)
        assert rc == 2 and out == "" and "usage" in err, args
    box.clear_log()
    box.run("llm", "stop", "109")                                      # an extra word is ignored: the guest is CT 110 and nothing else
    assert "pct shutdown 110 " in box.log() and "109" not in box.log()


@pytest.fixture
def ssh(tmp_path):
    """server-quiet-mode-ssh with its /usr/local/bin pointed at a temp dir whose tools only record how they were called."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    calls = tmp_path / "calls"
    for name in ("server-quiet-mode", "server-outage-levers", "logger"):
        _shim(bindir, name, '#!/bin/sh\necho "%s $*" >> "%s"\n' % (name, calls))
    with open(SSH, encoding="utf-8") as fh:
        text = fh.read()
    assert "/usr/local/bin/" in text
    script = tmp_path / "server-quiet-mode-ssh"
    script.write_text(text.replace("/usr/local/bin/", str(bindir) + "/"))

    def call(word):
        env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"])
        env.pop("SSH_ORIGINAL_COMMAND", None)
        if word is not None:
            env["SSH_ORIGINAL_COMMAND"] = word
        done = subprocess.run(["sh", str(script)], env=env, capture_output=True, text=True, timeout=30)
        said = calls.read_text().strip() if calls.exists() else ""
        calls.unlink(missing_ok=True)
        return done.returncode, done.stderr, said
    return call


@pytest.mark.parametrize("word,called", [
    ("max", "server-quiet-mode max"), ("auto", "server-quiet-mode auto"), ("balanced", "server-quiet-mode balanced"),
    ("quiet", "server-quiet-mode quiet"), ("on", "server-quiet-mode on"), ("off", "server-quiet-mode off"),
    ("status", "server-quiet-mode status"),
    ("dispatch-off", "server-outage-levers dispatch off"), ("dispatch-on", "server-outage-levers dispatch on"),
    ("dispatch-status", "server-outage-levers dispatch status"),
    ("llm-stop", "server-outage-levers llm stop"), ("llm-start", "server-outage-levers llm start"),
    ("llm-status", "server-outage-levers llm status"),
])
def test_the_forced_command_maps_each_word(ssh, word, called):
    rc, err, said = ssh(word)
    assert (rc, said) == (0, called) and err == ""


@pytest.mark.parametrize("word", [
    None, "", "dispatch", "dispatch-dry", "dispatch-off; id", "llm-reboot", "llm-stop 109", "llm", "boot", "reboot",
    "dispatch off", "$(id)", "status; id", "pct stop 110",
])
def test_the_forced_command_refuses_anything_else_and_logs_it(ssh, word):
    rc, err, said = ssh(word)
    assert rc == 2 and "refused" in err and "dispatch-off|on|status" in err
    assert said == "logger -t server-quiet-mode refused over ssh: %s" % (word or "<none>")


def test_the_levers_ship_to_serv1_next_to_server_quiet_mode():
    loader = importlib.machinery.SourceFileLoader("rig_ship_under_test", os.path.join(ROOT, "rig", "rig-ship"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    names = mod.TARGET_LISTS["host-scripts"]["serv1"].split()
    assert "server-outage-levers" in names and "server-quiet-mode-ssh" in names


def test_the_levers_are_executable_like_the_forced_command_that_execs_them():
    # server-quiet-mode-ssh execs it by path: a 0644 file there is a Permission denied for every outage word.
    for path in (LEVERS, os.path.join(HS, "server-quiet-mode-ssh")):
        assert os.stat(path).st_mode & stat.S_IXUSR, path
