"""The three scripts that lived only on hosts (sk-backup-copies and app-stacks-backup on the app host, model-audit-report on serv1) are in the
repository, listed in rig-ship's table with their units, and name the kit through rigconf, never by a literal (task
rig-host-2026-10-25-three-host-only-scripts-name-the-kit-and-live-in-no-repository)."""
import os
import re

import conftest
import test_rig_ship as base

rs = base.rs
targets = base.targets
STACKS = os.path.join(conftest.REPO_ROOT, "devtools-stacks")

# (repo dir, host, name, live path)
SHIPPED = [
    ("app-host-scripts", "105", "sk-backup-copies", "/usr/local/bin/sk-backup-copies"),
    ("app-host-scripts", "105", "sk-backup-copies.service", "/etc/systemd/system/sk-backup-copies.service"),
    ("app-host-scripts", "105", "sk-backup-copies.timer", "/etc/systemd/system/sk-backup-copies.timer"),
    ("app-host-scripts", "105", "app-stacks-backup", "/usr/local/bin/app-stacks-backup"),
    ("app-host-scripts", "105", "app-stacks-backup.service", "/etc/systemd/system/app-stacks-backup.service"),
    ("app-host-scripts", "105", "app-stacks-backup.timer", "/etc/systemd/system/app-stacks-backup.timer"),
    ("host-scripts", "serv1", "model-audit-report", "/usr/local/bin/model-audit-report"),
    ("host-scripts", "serv1", "model-audit.service", "/etc/systemd/system/model-audit.service"),
    ("host-scripts", "serv1", "model-audit.timer", "/etc/systemd/system/model-audit.timer"),
]
SCRIPTS = [row for row in SHIPPED if not row[2].endswith((".service", ".timer"))]
UNITS = [row for row in SHIPPED if row[2].endswith(".service")]


def _text(repo_dir, name):
    with open(os.path.join(STACKS, repo_dir, name), encoding="utf-8") as fh:
        return fh.read()


def _code(repo_dir, name):
    """The file's text without its comment lines (a comment may explain the old name; code may not spell it)."""
    return "\n".join(l for l in _text(repo_dir, name).splitlines() if not l.lstrip().startswith("#"))


def test_each_script_and_unit_is_a_repository_file_in_the_ship_list_of_its_host():
    for repo_dir, host, name, live in SHIPPED:
        assert os.path.isfile(os.path.join(STACKS, repo_dir, name)), name
        assert name in rs.TARGET_LISTS[repo_dir][host].split(), "%s is not in rig-ship's %s list for %s" % (name, repo_dir, host)
        assert (host, live, "write") in targets("%s/%s" % (repo_dir, name)), name


def test_the_scripts_are_shell_scripts_and_each_service_runs_a_shipped_script():
    for repo_dir, _host, name, _live in SCRIPTS:
        assert _text(repo_dir, name).startswith("#!/bin/bash\n"), name + " has no shebang"
    scripts = {live for _d, _h, _n, live in SCRIPTS}
    for repo_dir, _host, name, _live in UNITS:
        started = re.search(r"^ExecStart=(\S+)$", _text(repo_dir, name), re.M)
        assert started and started.group(1) in scripts, name


def test_no_script_spells_the_kit_or_a_projects_root_as_a_literal():
    # built from parts so the test itself carries no host-path literal (tests/test_private_refs_ratchet_2026_11_25.py)
    root_literal = re.compile("|".join(["/mnt/" + "mega", "/opt/data/cloud/" + "mega", "/opt/data/" + "projects", "/mnt/pve/" + "projects"]) + r"|(?<![-\w])free-llm(?![-\w])")
    for repo_dir, _host, name, _live in SCRIPTS:
        assert not root_literal.search(_code(repo_dir, name)), "%s spells a root or the old kit name in code" % name


def test_each_script_reads_the_kits_path_through_rigconf():
    for repo_dir, _host, name, _live in SCRIPTS:
        code = _code(repo_dir, name)
        assert "rigconf.py" in code and re.search(r"(?<![\w-])(kit|app-root)(?![\w-])", code), "%s does not ask rigconf for the kit" % name


def test_the_app_host_copy_script_does_not_make_a_new_directory_in_the_projects_root():
    text = _text("app-host-scripts", "sk-backup-copies")
    assert text.index('[ -d "$KIT/devtools-stacks" ]') < text.index("mkdir -p")   # the kit must be a real checkout, not "/" from a missing rigconf answer
