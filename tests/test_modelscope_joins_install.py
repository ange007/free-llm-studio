"""The install script of the provider-in-no-lane report (rig/.modelscope-joins-the-lanes.py), tier 1.

Real copies of the files as they were at origin/main 11a27f3 (`git show`) under a temporary `--root`, and a providers.yaml with the block
the live policy holds. It must: write nothing without `--apply`; reach each file's declared md5; remove exactly the modelscope line of
provider_request_cap (cohere, sambanova and the groq comment stay); keep a backup of everything it changes; patch by context; stop on a
file whose context is gone before writing anything; refuse while model-plan's lock is held; say "already installed" the second time;
roll back.
"""
import fcntl
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

BASE = "11a27f3"
SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".modelscope-joins-the-lanes.py")
POLICY = """enabled: [nim, modelscope]
provider_request_cap:
  # provider-limits: Groq refuses one request larger than the model's minute budget.
  groq: 7000
  llm7: 30000
  cohere: 100   # via the panel 2026-09-16
  cloudflare: 6000   # via the panel 2026-09-30
  modelscope: 1500   # via the panel 2026-10-01
  sambanova: 800   # via the panel 2026-10-02
capacity:
  modelscope: 2000
"""


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("t_modelscope_joins_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tree(tmp_path, script, host):
    for repo, (live, _md5s) in script.HOSTS[host].items():
        shown = subprocess.run(["git", "show", "%s:%s" % (BASE, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
        if shown.returncode != 0:
            pytest.skip("commit %s is not in this checkout" % BASE)
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(shown.stdout)
        target.chmod(0o755)
    if host == "gateway":
        policy = tmp_path / script.POLICY.lstrip("/")
        policy.write_text(POLICY, encoding="utf-8")
        policy.chmod(0o600)
    return tmp_path


def _run(script, root, host, *flags, capsys):
    old = sys.argv
    sys.argv = ["x", "--host", host, "--root", str(root)] + list(flags)
    try:
        code = script.main()
    finally:
        sys.argv = old
    return code, capsys.readouterr().out


def _md5(path):
    return hashlib.md5(path.read_bytes()).hexdigest()


def _state(root, script, host):
    paths = [live for live, _m in script.HOSTS[host].values()] + ([script.POLICY] if host == "gateway" else [])
    return {live: _md5(root / live.lstrip("/")) for live in paths}


@pytest.mark.parametrize("host", ["gateway", "devtools"])
def test_the_declared_base_is_what_base_holds_and_the_patch_reaches_the_declared_md5(script, tmp_path, capsys, host):
    root = _tree(tmp_path, script, host)
    for _repo, (live, md5s) in script.HOSTS[host].items():
        assert _md5(root / live.lstrip("/")) == md5s.split(":")[0]
    code, out = _run(script, root, host, "--apply", capsys=capsys)
    assert code == 0 and "already installed" not in out
    for _repo, (live, md5s) in script.HOSTS[host].items():
        assert _md5(root / live.lstrip("/")) == md5s.split(":")[1]


def test_the_policy_loses_exactly_the_modelscope_line_and_keeps_its_mode(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    _run(script, root, "gateway", "--apply", capsys=capsys)
    policy = root / script.POLICY.lstrip("/")
    assert policy.read_text(encoding="utf-8") == POLICY.replace("  modelscope: 1500   # via the panel 2026-10-01\n", "")
    assert "capacity:\n  modelscope: 2000" in policy.read_text(encoding="utf-8"), "the capacity entry of the same provider stays"
    assert oct(policy.stat().st_mode & 0o7777) == "0o600"
    assert (root / (script.POLICY.lstrip("/") + ".bak-" + script.SLUG)).read_text(encoding="utf-8") == POLICY


def test_a_cap_somebody_set_to_another_number_is_left_alone(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    policy = root / script.POLICY.lstrip("/")
    mine = POLICY.replace("modelscope: 1500", "modelscope: 90000")
    policy.write_text(mine, encoding="utf-8")
    code, out = _run(script, root, "gateway", "--apply", capsys=capsys)
    assert code == 0 and policy.read_text(encoding="utf-8") == mine and "no modelscope cap line" in out


def test_without_apply_nothing_is_written(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    before = _state(root, script, "gateway")
    code, out = _run(script, root, "gateway", capsys=capsys)
    assert code == 0 and "would be patched" in out and "report only" in out
    assert _state(root, script, "gateway") == before and not list(root.rglob("*.bak-*")) and not (root / "run").exists()


def test_a_second_run_says_already_installed_and_writes_nothing(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    _run(script, root, "gateway", "--apply", capsys=capsys)
    after = _state(root, script, "gateway")
    code, out = _run(script, root, "gateway", "--apply", capsys=capsys)
    assert code == 0 and "already installed: nothing to do" in out and _state(root, script, "gateway") == after


def test_an_install_stops_while_model_plans_lock_is_held(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    before = _state(root, script, "gateway")
    (root / "run").mkdir()
    with open(root / "run" / "model-plan.lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(SystemExit) as stop:
            _run(script, root, "gateway", "--apply", capsys=capsys)
    assert "model-plan is running" in str(stop.value) and _state(root, script, "gateway") == before


def test_a_file_changed_elsewhere_is_patched_by_context_and_a_missing_context_stops_everything(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    plan = root / "usr/local/bin/model-plan"
    anchor = 'CATALOG = "/etc/litellm/model-catalog.json"\n'
    plan.write_text(plan.read_text(encoding="utf-8").replace(anchor, anchor + "SOMEONE_ELSES_SETTING = 1\n"), encoding="utf-8")
    code, out = _run(script, root, "gateway", "--apply", capsys=capsys)
    assert code == 0 and "DIFFERS from origin/main" in out and "def absent_providers(" in plan.read_text(encoding="utf-8")
    (tmp_path / "other").mkdir()
    other = _tree(tmp_path / "other", script, "gateway")
    limits = other / "etc/litellm/plan_limits.py"
    limits.write_text(limits.read_text(encoding="utf-8").replace("row = _find(store, key, model)\n    if row is None or row.get(\"tools\")",
                                                                  "row = _find( store, key, model)\n    if row is None or row.get(\"tools\")"),
                      encoding="utf-8")
    before = _state(other, script, "gateway")
    with pytest.raises(SystemExit) as stop:
        _run(script, other, "gateway", "--apply", capsys=capsys)
    assert "drifted" in str(stop.value) and _state(other, script, "gateway") == before and not list(other.rglob("*.bak-*"))


@pytest.mark.parametrize("host", ["gateway", "devtools"])
def test_rollback_puts_the_backups_back_and_writes_only_with_apply(script, tmp_path, capsys, host):
    root = _tree(tmp_path, script, host)
    before = _state(root, script, host)
    _run(script, root, host, "--apply", capsys=capsys)
    installed = _state(root, script, host)
    assert installed != before
    code, out = _run(script, root, host, "--rollback", capsys=capsys)
    assert code == 0 and "report only" in out and _state(root, script, host) == installed
    code, out = _run(script, root, host, "--rollback", "--apply", capsys=capsys)
    assert code == 0 and "rolled back" in out and _state(root, script, host) == before
    code, out = _run(script, root, host, "--apply", capsys=capsys)
    assert code == 0 and _state(root, script, host) == installed
