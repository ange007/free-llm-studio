"""The install script of the Copilot last-hope change (rig/.github-copilot-last-hope.py), tier 1.

Run against real copies of the gateway's files as they were at origin/main c784a38 (`git show`), `--root` pointing
at a temporary tree; nothing here touches a host. It must: report and write nothing without `--apply`; turn every
file into the version it carries (md5 against its own declared md5); edit providers.yaml by line and leave what a
timer wrote in it; keep a backup of every file it replaces; stop on a drifted file before writing anything; refuse
to overwrite a different file where its new one goes; and say "already installed" the second time.
"""
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest
import yaml

import conftest

BASE = "c784a38"
SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".github-copilot-last-hope.py")


def _show(ref, repo):
    shown = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    return shown.stdout if shown.returncode == 0 else None


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("t_copilot_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tree(tmp_path, script, host="gateway"):
    """The pre-change host: every file the script patches, as it was at BASE; the new one absent."""
    for repo, (live, _mode, base_md5, _new) in script.HOSTS[host].items():
        data = _show(BASE, repo)
        if data is None and base_md5 is not None:
            pytest.skip("commit %s is not in this checkout" % BASE)
        if data is None:
            continue
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return tmp_path


def _drift_the_policy(tmp_path, script):
    """What the timers did to the live providers.yaml since BASE: lines added around the two Copilot figures."""
    path = tmp_path / "etc/litellm/providers.yaml"
    text = path.read_text(encoding="utf-8")
    stamp = "rig/.github-copilot-quota-is-monthly-not-daily.py, 2026-09-16"
    assert text.count(stamp) == 2
    text = text.replace("  github_copilot: 3   # " + stamp + "\n",
                        "  github_copilot: 3   # " + stamp + "\n  sambanova: 20   # via the panel 2026-10-02\n")
    text = text.replace("  github_copilot: 6   # " + stamp + "\n",
                        "  github_copilot: 6   # " + stamp + "\n  modelscope: 1500   # via the panel 2026-10-01\n")
    path.write_text(text, encoding="utf-8")
    return path


def _run(tmp_path, *args, host="gateway"):
    return subprocess.run([sys.executable, SCRIPT, "--host", host, "--root", str(tmp_path)] + list(args),
                          capture_output=True, text=True)


def _md5(path):
    return hashlib.md5(path.read_bytes()).hexdigest()


def _files(tmp_path, script, host="gateway"):
    return {repo: tmp_path / live.lstrip("/") for repo, (live, *_rest) in script.HOSTS[host].items()}


def test_the_declared_base_md5_is_what_origin_main_had(script):
    for host in script.HOSTS.values():
        for repo, (_live, _mode, base_md5, _new) in host.items():
            if base_md5 is None:
                continue
            data = _show(BASE, repo)
            if data is None:
                pytest.skip("commit %s is not in this checkout" % BASE)
            assert hashlib.md5(data).hexdigest() == base_md5, repo


def test_without_apply_it_reports_and_writes_nothing(tmp_path, script):
    _tree(tmp_path, script)
    before = {repo: _md5(p) for repo, p in _files(tmp_path, script).items() if p.exists()}
    done = _run(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "would be patched" in done.stdout and "would be created" in done.stdout
    assert "report only: nothing was written" in done.stdout and "already installed" not in done.stdout
    assert {repo: _md5(p) for repo, p in _files(tmp_path, script).items() if p.exists()} == before
    assert not list(tmp_path.rglob("*.bak-*")) and not (tmp_path / "etc/litellm/copilot_quota.py").exists()
    # the parity report: every file named with its md5, and "no drift" where it is origin/main's
    assert done.stdout.count("= origin/main at %s (no drift)" % BASE) == 6


def test_apply_installs_every_file_at_its_declared_md5_with_backups_and_the_steps(tmp_path, script):
    _tree(tmp_path, script)
    policy = _drift_the_policy(tmp_path, script)
    done = _run(tmp_path, "--apply")
    assert done.returncode == 0, done.stdout + done.stderr
    for repo, (live, mode, base_md5, new_md5) in script.HOSTS["gateway"].items():
        path = tmp_path / live.lstrip("/")
        if repo == script.POLICY_REPO:
            continue
        assert _md5(path) == new_md5, repo
        if base_md5:
            assert (tmp_path / (live.lstrip("/") + ".bak-github-copilot-last-hope")).exists(), repo
    assert not (tmp_path / "etc/litellm/copilot_quota.py.bak-github-copilot-last-hope").exists(), "a new file"
    assert oct(os.stat(tmp_path / "etc/litellm/copilot_quota.py").st_mode & 0o777) == oct(0o644)
    # the policy: the two hard-coded figures are gone, the timers' lines stay, the mark and the reserve are in
    text = policy.read_text(encoding="utf-8")
    assert "github_copilot: 3" not in text and "github_copilot: 6" not in text
    assert "sambanova: 20" in text and "modelscope: 1500" in text
    data = yaml.safe_load(text)
    assert data["last_hope"] == ["github_copilot"] and data["copilot_owner_reserve"] == 0.3
    assert "github_copilot" not in data["capacity"] and "github_copilot" not in data["provider_rpm"]
    import re
    assert re.search(r"^last_hope:", text, re.M).start() < re.search(r"^free_providers:", text, re.M).start()
    assert "provider-discover github_copilot" in done.stdout and "model-plan --apply --write" in done.stdout
    assert "lead-fb" in done.stdout and "rig-core/install --ref" in done.stdout


def test_a_second_run_says_already_installed_and_changes_nothing(tmp_path, script):
    _tree(tmp_path, script)
    _drift_the_policy(tmp_path, script)
    assert _run(tmp_path, "--apply").returncode == 0
    files = _files(tmp_path, script)
    before = {repo: (_md5(p), p.stat().st_mtime_ns) for repo, p in files.items()}
    baks = sorted(str(p) for p in tmp_path.rglob("*.bak-*"))
    done = _run(tmp_path, "--apply")
    assert done.returncode == 0 and "already installed: nothing to do" in done.stdout, done.stdout + done.stderr
    assert {repo: (_md5(p), p.stat().st_mtime_ns) for repo, p in files.items()} == before
    assert sorted(str(p) for p in tmp_path.rglob("*.bak-*")) == baks
    again = _run(tmp_path)
    assert "already installed: nothing to do" in again.stdout


def test_a_drifted_file_stops_the_install_before_anything_is_written(tmp_path, script):
    _tree(tmp_path, script)
    policy = _drift_the_policy(tmp_path, script)
    plan = tmp_path / "usr/local/bin/model-plan"
    text = plan.read_text(encoding="utf-8")
    line = '            m["capacity"] = cap_for(prov, m["id"])'            # the context of the capacity hunk
    assert text.count(line) == 1
    plan.write_text(text.replace(line, line + " or 0"), encoding="utf-8")
    before = {repo: _md5(p) for repo, p in _files(tmp_path, script).items() if p.exists()}
    done = _run(tmp_path, "--apply")
    assert done.returncode != 0 and "drifted" in (done.stdout + done.stderr)
    assert {repo: _md5(p) for repo, p in _files(tmp_path, script).items() if p.exists()} == before
    assert not list(tmp_path.rglob("*.bak-*")) and "last_hope" not in policy.read_text(encoding="utf-8")
    assert "DIFFERS from origin/main" in done.stdout, "the drift is reported against the declared md5"


def test_it_refuses_to_overwrite_a_different_file_where_its_new_one_goes(tmp_path, script):
    _tree(tmp_path, script)
    mine = tmp_path / "etc/litellm/copilot_quota.py"
    mine.write_text("# somebody's own file\n", encoding="utf-8")
    done = _run(tmp_path, "--apply")
    assert done.returncode != 0 and "refusing to overwrite" in (done.stdout + done.stderr)
    assert mine.read_text(encoding="utf-8") == "# somebody's own file\n"
    assert not list(tmp_path.rglob("*.bak-*"))


def test_the_policy_edit_is_by_line_and_only_adds_what_is_missing(script):
    base = _show(BASE, script.POLICY_REPO)
    if base is None:
        pytest.skip("commit %s is not in this checkout" % BASE)
    text = base.decode("utf-8")
    once, state = script.patch_policy(text)
    assert state == "applied" and script.patch_policy(once) == (once, "done")
    # an owner who already set the reserve and widened the mark keeps both
    mine = once.replace("copilot_owner_reserve: 0.3", "copilot_owner_reserve: 0.5").replace(
        "last_hope:\n- github_copilot\n", "last_hope:\n- github_copilot\n- other\n")
    assert script.patch_policy(mine) == (mine, "done")
    # stamps with another value are somebody's decision and are left alone
    custom = text.replace("  github_copilot: 6   # " + script.STAMP, "  github_copilot: 9   # by hand")
    assert "github_copilot: 9   # by hand" in script.patch_policy(custom)[0]
    with pytest.raises(SystemExit):
        script.patch_policy("enabled:\n- google\n")


def test_the_panel_page_half_patches_providers_html_and_is_idempotent(tmp_path, script):
    _tree(tmp_path, script, host="devtools")
    page = tmp_path / "usr/local/share/review-panel/pages/providers.html"
    done = _run(tmp_path, "--apply", host="devtools")
    assert done.returncode == 0, done.stdout + done.stderr
    assert _md5(page) == script.HOSTS["devtools"]["devtools-stacks/review-panel/pages/providers.html"][3]
    assert "planLine" in page.read_text(encoding="utf-8") and (page.parent / "providers.html.bak-github-copilot-last-hope").exists()
    assert "already installed: nothing to do" in _run(tmp_path, "--apply", host="devtools").stdout
