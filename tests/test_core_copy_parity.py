"""The rig carries no copy of a file of the core: `core/` is the one place a gateway file lives here.

Design 2026-10-18, step 2. Step 1 pinned the core at `core/` byte-equal to the rig's own gateway files and left the old copies under
devtools-stacks/ in place; step 2 deleted them and repointed every reader (the test suite, hosts.toml, oh-provision, the install scripts) at
`core/`. A gateway file is now changed in the core repository and arrives by `rig/core-pin`; an edit of `core/` by hand is stopped by
tests/test_core_pin.py and the merge gate. This test keeps the other half from drifting back:

  * no file of `rig/core-bound.txt` stands again at the place it had before the pin (rig-ship's one mapping table, CORE_TO_OLD, says where
    that was). A second copy is what the pin removed: it would be read by whoever finds it first, and edited, and never reach the core;
  * the one exception is a helper that the rigcore package and its installer import BY NAME, so the rig has to hold it beside them
    (KEPT_COPIES): it is a checked copy and must equal its core file byte for byte;
  * every gateway file of the core is on that list (or is one this rig never installs), so the ratchets that read the list
    (tests/test_core_greps.py, tests/test_core_bound_files_are_english.py) cover a file a re-pin brings in.
"""
import os
import subprocess

import conftest
from test_rig_ship import rs

CORE = os.path.join(conftest.REPO_ROOT, "core")
BOUND = os.path.join(conftest.REPO_ROOT, "rig", "core-bound.txt")
GATEWAY_DIRS = ("core/litellm", "core/lib", "core/systemd", "core/policy")
# core path -> the rig's checked copy of it. The rigcore release imports `rigcore.common.filestore` all over its package, and its installer
# (rig-core/install) imports `pkginstall` from beside itself; both are laid by a git archive of devtools-stacks/rig-core, which has no core/.
KEPT_COPIES = {
    "core/lib/filestore.py": "devtools-stacks/rig-core/rigcore/common/filestore.py",
    "core/lib/pkginstall.py": "devtools-stacks/rig-core/pkginstall.py",
}


def _bound():
    with open(BOUND, encoding="utf-8") as fh:
        return [ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")]


def _read(rel):
    with open(os.path.join(conftest.REPO_ROOT, *rel.split("/")), "rb") as fh:
        return fh.read()


def _exists(rel):
    return os.path.exists(os.path.join(conftest.REPO_ROOT, *rel.split("/")))


def test_the_old_copy_of_a_core_file_is_gone():
    back = []
    for path in _bound():
        old = rs.core_to_old(path)
        assert old, "%s is in no row of rig-ship's CORE_TO_OLD" % path
        if path in KEPT_COPIES:
            assert old == KEPT_COPIES[path], "%s: rig-ship's table puts the old copy at %s, this test at %s" % (path, old, KEPT_COPIES[path])
            continue
        if _exists(old):
            back.append("%s (the core's %s)" % (old, path))
    assert not back, ("a core file has a second copy in the rig again; core/ is the only one - change the file in the core repository and re-pin, "
                      "and delete the copy: %s" % ", ".join(back))


def test_the_checked_copies_the_rigcore_package_keeps_equal_their_core_file():
    differ, missing = [], []
    for core_path, rig_path in KEPT_COPIES.items():
        if not _exists(rig_path):
            missing.append(rig_path)
        elif _read(core_path) != _read(rig_path):
            differ.append("%s != %s" % (rig_path, core_path))
    assert not missing, "rigcore imports these by name and they are gone: %s" % ", ".join(missing)
    assert not differ, ("a checked copy differs from its core file. core/ is read-only here: put the change in the core repository, re-pin, and "
                        "copy the new bytes to the checked copy in the same commit: %s" % ", ".join(differ))


def test_every_gateway_file_of_the_core_is_listed_for_the_ratchets_or_never_installed_here():
    listed = set(_bound())
    done = subprocess.run(["git", "ls-files", "-z", "--"] + list(GATEWAY_DIRS), cwd=conftest.REPO_ROOT, capture_output=True)
    tracked = [p for p in done.stdout.decode("utf-8", "replace").split("\0") if p]
    if not tracked:                                  # a tar-loaded slot has no .git: walk the tree instead
        tracked = [os.path.relpath(os.path.join(here, n), conftest.REPO_ROOT).replace(os.sep, "/")
                   for d in GATEWAY_DIRS for here, dirs, names in os.walk(os.path.join(conftest.REPO_ROOT, *d.split("/")))
                   if "__pycache__" not in here for n in names if not n.endswith(".pyc")]
    unlisted = sorted(p for p in tracked if p not in listed and p[len("core/"):] not in rs.CORE_NOT_SHIPPED)
    assert not unlisted, ("a gateway file of the core is not in rig/core-bound.txt, so no ratchet reads it: add it there in the commit that "
                          "re-pins it: %s" % ", ".join(unlisted))


def test_the_guards_that_scan_the_gateway_skip_only_core_files_rig_ship_never_installs():
    """`conftest.gateway_tree()` is "the gateway as this rig runs it": it leaves out the core's stand-in for oh-model-audit and its copy of the
    local-model watchdog. Both must be files rig-ship says it never installs, or the list is hiding a file the rig does run."""
    skipped = {"litellm/" + name for name in conftest._CORE_NOT_INSTALLED}
    assert skipped <= set(rs.CORE_NOT_SHIPPED), sorted(skipped - set(rs.CORE_NOT_SHIPPED))
    names = [rel for rel, _path in conftest.gateway_tree()]
    assert "model-audit" not in names and "model-plan" in names and "lib/env.py" in names and "budget_gate.py" in names
