"""Step 9 of the one-entry-one-exit task: the app host's shared files are written one caller at a time.

Measured before: `sk-traefik-route.py` edited Traefik's route file with no lock while a sweep ran every minute;
`sk-run` picked a demo port and only recorded it after a build of up to 1500 s, so two `new-app` calls could pick
the same one; `obs_trim.save_raw` took `max+1` and then wrote, so two runs shared a log name and nothing was pruned.
"""
import importlib.machinery
import importlib.util
import os
import re
import shutil
import stat
import subprocess
import sys

import pytest
import yaml

import conftest
import skrun_src

APP = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
CANVAS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace")


def _load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


# --- the demo port is reserved at the moment it is picked ------------------------------------------------------------

def _port_block(lock_path):
    text = skrun_src.lib("newapp")
    found = re.search(r"^  \{\n    flock -w 60 6 .*?^  \} 6>/var/lock/sk-port\.lock$", text, re.S | re.M)
    assert found, "the port pick in sk-run is no longer one locked block"
    return found.group(0).replace("/var/lock/sk-port.lock", lock_path)


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("flock") is None, reason="needs bash and flock")
def test_a_picked_port_is_recorded_before_anything_else_happens(tmp_path):
    stacks = tmp_path / "stacks"
    block = _port_block(str(tmp_path / "port.lock"))

    def new_app(name):
        (stacks / name).mkdir(parents=True, exist_ok=True)
        script = 'STACKS=%s; name=%s; demo_port=""; deny() { echo "DENIED: $1" >&2; exit 2; }\n%s\necho "$demo_port"' % (
            stacks, name, block)
        out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, out.stderr
        return int(out.stdout.strip())

    first = new_app("one")
    assert (stacks / "one" / ".sk-port").read_text().strip() == str(first)    # on disk when the pick returns
    second = new_app("two")                                                   # `one` has not built or routed anything yet
    assert second != first and 8400 <= first <= 8449 and 8400 <= second <= 8449


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("flock") is None, reason="needs bash and flock")
def test_parallel_new_apps_never_share_a_port(tmp_path):
    stacks = tmp_path / "stacks"
    block = _port_block(str(tmp_path / "port.lock"))
    procs = []
    for n in range(6):
        (stacks / ("app%d" % n)).mkdir(parents=True)
        script = 'STACKS=%s; name=app%d; demo_port=""; deny() { echo "DENIED: $1" >&2; exit 2; }\n%s\necho "$demo_port"' % (
            stacks, n, block)
        procs.append(subprocess.Popen(["bash", "-c", script], stdout=subprocess.PIPE, text=True))
    ports = [int(p.communicate(timeout=60)[0].strip()) for p in procs]
    assert len(set(ports)) == 6


# --- Traefik's route file: one writer at a time, in place, never empty -----------------------------------------------

def test_a_route_is_added_and_removed_under_a_lock_without_replacing_the_file(tmp_path, monkeypatch):
    route = _load("sk_traefik_route_t", os.path.join(APP, "sk-traefik-route.py"))
    conf = tmp_path / "dynamic.yml"
    conf.write_text(yaml.safe_dump({"http": {"routers": {}, "services": {}}}))
    monkeypatch.setattr(route, "CONF", str(conf))
    inode = os.stat(conf).st_ino                                   # a single-file bind mount follows the inode
    monkeypatch.setattr(sys, "argv", ["sk-traefik-route.py", "add", "demo-one", "8080"])
    assert route.main() == 0
    assert "demo_one_now" in yaml.safe_load(conf.read_text())["http"]["routers"]
    assert os.stat(conf).st_ino == inode
    assert os.path.exists(str(conf) + ".lock")                     # the lock the sweep and new-app share
    monkeypatch.setattr(sys, "argv", ["sk-traefik-route.py", "remove", "demo-one"])
    assert route.main() == 0
    assert yaml.safe_load(conf.read_text())["http"]["routers"] == {}
    assert os.stat(conf).st_ino == inode


def test_a_shorter_route_file_leaves_no_tail_of_the_old_one(tmp_path, monkeypatch):
    route = _load("sk_traefik_route_t2", os.path.join(APP, "sk-traefik-route.py"))
    conf = tmp_path / "dynamic.yml"
    conf.write_text(yaml.safe_dump({"http": {"routers": {"x" * 50: {"rule": "y" * 400}}, "services": {}}}))
    monkeypatch.setattr(route, "CONF", str(conf))
    route.save({"http": {"routers": {}, "services": {}}})
    assert yaml.safe_load(conf.read_text()) == {"http": {"routers": {}, "services": {}}}


# --- saved full logs: a name is claimed, not guessed, and old ones go ------------------------------------------------

def test_two_runs_that_saw_the_same_highest_number_get_different_log_names(tmp_path, monkeypatch):
    trim = _load("obs_trim_t_excl", os.path.join(CANVAS, "obs_trim.py"))
    raw = tmp_path / "sk-raw"
    raw.mkdir()
    (raw / "1.txt").write_text("another room's log")
    monkeypatch.setattr(trim, "_next_index", lambda _dir: 1)       # the other run took 1 between our look and our write
    path, error = trim.save_raw("mine", str(raw))
    assert error == "" and os.path.basename(path) == "2.txt"
    assert (raw / "1.txt").read_text() == "another room's log"
    assert stat.S_IMODE(os.stat(path).st_mode) & 0o600


def test_only_the_newest_logs_are_kept(tmp_path, monkeypatch):
    trim = _load("obs_trim_t_prune", os.path.join(CANVAS, "obs_trim.py"))
    monkeypatch.setattr(trim, "KEEP_RAW", 3)
    raw = tmp_path / "sk-raw"
    for _ in range(8):
        path, error = trim.save_raw("log", str(raw))
        assert error == ""
    assert sorted(int(n[:-4]) for n in os.listdir(raw)) == [6, 7, 8]    # the newest three, the one just written among them
