"""The deploy-parity map (rig/mcp/hosts.toml) says where the planner lives once it is a package (design 2.2 of
docs/research/2026-10-12-model-plan-split-design.md): `rig-ops deploy_parity` then reports the launcher, the entry, the installer and the package
tree against the commit. Three things must stay true of the rows, and nothing else reads them until a host is wrong, so this does:

  * the launcher, not the repo's `model-plan`, is what `/usr/local/bin/model-plan` is compared to (the stub replaced the monolith there);
  * the repo's `model-plan` is compared to the `_entry.py` of the installed release, and that file is the one thing in the live package
    directory that is not in the repo's, so the tree row ignores exactly it;
  * every repo path the rows name exists.
"""
import os
import sys

import pytest

import conftest

HOSTS = os.path.join(conftest.REPO_ROOT, "rig", "mcp", "hosts.toml")

try:
    import tomllib
except ImportError:                                   # Python before 3.11
    tomllib = None


def _rows():
    if tomllib is None:
        pytest.skip("tomllib needs Python 3.11")
    with open(HOSTS, "rb") as fh:
        return tomllib.load(fh)


def test_the_launcher_the_entry_the_installer_and_the_package_each_have_a_row():
    cfg = _rows()
    files = {row["repo_path"]: (row["host"], row["live_path"]) for row in cfg["deploy_parity"] if "live_path" in row}
    gateway = "gateway"
    assert files["core/litellm/model-plan-launcher"] == (gateway, "/usr/local/bin/model-plan")
    assert files["core/litellm/model-plan"] == (gateway, "/usr/local/lib/free-llm/modelplan/_entry.py")
    assert files["core/litellm/modelplan-install"] == (gateway, "/usr/local/bin/modelplan-install")
    assert files["core/lib/pkginstall.py"] == (gateway, "/usr/local/lib/free-llm/pkginstall.py")
    live_paths = [row["live_path"] for row in cfg["deploy_parity"] if "live_path" in row]
    assert live_paths.count("/usr/local/bin/model-plan") == 1, "one thing is at /usr/local/bin/model-plan: the launcher"
    trees = {row["repo_dir"]: row for row in cfg["deploy_parity_tree"]}
    tree = trees["core/litellm/modelplan"]
    assert tree["host"] == gateway and tree["live_dir"] == "/usr/local/lib/free-llm/modelplan"


def test_the_tree_row_ignores_exactly_the_entry_file_the_installer_adds():
    import importlib.machinery
    import importlib.util
    path = os.path.join(conftest.REPO_ROOT, "core", "litellm", "modelplan-install")
    loader = importlib.machinery.SourceFileLoader("modelplan_install_rows", path)
    installer = importlib.util.module_from_spec(importlib.util.spec_from_loader("modelplan_install_rows", loader))
    loader.exec_module(installer)
    tree = {row["repo_dir"]: row for row in _rows()["deploy_parity_tree"]}["core/litellm/modelplan"]
    assert tree["ignore"] == [installer.ENTRY_NAME]
    ops = open(os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py"), encoding="utf-8").read()
    assert 'entry.get("ignore")' in ops, "rig-ops has to read the `ignore` key, or the entry file shows as missing_in_repo for ever"


def test_every_repo_path_a_row_names_exists():
    cfg = _rows()
    ours = [row for row in cfg["deploy_parity"] if "modelplan" in row["repo_path"] or "model-plan" in row["repo_path"] or "pkginstall" in row["repo_path"]]
    missing = [row["repo_path"] for row in ours if not os.path.isfile(os.path.join(conftest.REPO_ROOT, row["repo_path"]))]
    missing += [row["repo_dir"] for row in cfg["deploy_parity_tree"] if "modelplan" in row["repo_dir"] and not os.path.isdir(os.path.join(conftest.REPO_ROOT, row["repo_dir"]))]
    assert not missing, missing
    assert sys.version_info >= (3,)


def test_the_gateway_rows_read_the_pinned_core_and_its_pin():
    """The gateway's files are in core/ (design 2026-10-18, step 2), so a row that compares one names its core path and it exists; the CORE_PIN
    row compares /etc/litellm/CORE_PIN with the `commit` line of core.pin, and rig-ops knows how to read that."""
    cfg = _rows()
    gateway = [row for row in cfg["deploy_parity"] if row["host"] == "gateway"]
    old = [row["repo_path"] for row in gateway if row["repo_path"].startswith(("devtools-stacks/litellm/", "devtools-stacks/rig-core/pkginstall.py",
                                                                              "devtools-stacks/host-scripts/envfile.py"))]
    assert not old, "a row still names a copy that the pin replaced: %s" % old
    gone = [row["repo_path"] for row in gateway if row["repo_path"].startswith("core") and not os.path.isfile(os.path.join(conftest.REPO_ROOT, row["repo_path"]))]
    assert not gone, gone
    pin = [row for row in gateway if row["repo_path"] == "core.pin"]
    assert len(pin) == 1 and pin[0]["repo_line"] == "commit" and pin[0]["live_path"] == "/etc/litellm/CORE_PIN"
    ops = open(os.path.join(conftest.REPO_ROOT, "rig", "mcp", "rig_ops.py"), encoding="utf-8").read()
    assert 'entry.get("repo_line")' in ops
    assert '"%s has no %s line"' in ops, "a core.pin with no commit line is said so, not hashed as an empty string"
