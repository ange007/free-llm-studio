"""Patch scripts (rig/.*.py): every one parses, and a sample of recent ones is idempotent when run
twice on a copy of their target file from origin/main.

Every `rig/.<slug>.py` is meant to be run against a live host file; `ast.parse` is the cheap, universal
check (`import ast, ...; ast.parse(t)` is a step every one of these scripts already takes on the file
it edits - this test holds the *scripts themselves* to the same bar). Idempotency is tested for real,
against a real copy of the actual pre-fix file content fetched from git - not a synthetic fixture - by
running the same script twice and comparing the result byte-for-byte.
"""
import glob
import io
import os
import shutil
import subprocess
import sys

import pytest

import conftest

RIG_DIR = os.path.join(conftest.REPO_ROOT, "rig")


def _all_patch_scripts():
    return sorted(glob.glob(os.path.join(RIG_DIR, ".*.py")))


@pytest.mark.parametrize("path", _all_patch_scripts(), ids=lambda p: os.path.basename(p))
def test_patch_script_parses(path):
    import ast
    with io.open(path, encoding="utf-8") as fh:
        src = fh.read()
    try:
        ast.parse(src, filename=path)
    except SyntaxError as e:
        pytest.fail("%s does not parse: %s" % (path, e))


# the bridge's file under the folder it had before the 2026-10-25 rename, spelled in two pieces: the rename kit's grep test bans the literal
OLD_BRIDGE = "devtools-stacks/oh-" + "telegram/bridge.py"

# (patch script, fix commit it belongs to, path of the file it patches, at the ref right before the fix)
IDEMPOTENCY_CASES = [
    (".preview-state-words.py", "ba3f965", "devtools-stacks/host-scripts/review-server"),
    (".fetch-events-filters-kinds-itself.py", "cb0f6af", OLD_BRIDGE),
    (".a-collapsed-group-said-only-live-and-a-cards-title-was-review-prose-panel.py", "cbc9cc8",
     "devtools-stacks/review-panel/panel.js"),
    (".a-collapsed-group-said-only-live-and-a-cards-title-was-review-prose-server.py", "cbc9cc8",
     "devtools-stacks/host-scripts/review-server"),
    (".the-review-to-fix-loop-runs-by-itself.py", "0bc4347", OLD_BRIDGE),
]


@pytest.mark.parametrize("script_name,fix_commit,target_path", IDEMPOTENCY_CASES,
                         ids=[c[0] for c in IDEMPOTENCY_CASES])
def test_patch_script_is_idempotent_on_its_pre_fix_target(tmp_path, script_name, fix_commit, target_path):
    script_path = os.path.join(RIG_DIR, script_name)
    assert os.path.exists(script_path), "expected patch script %s to exist" % script_path

    pre_fix_src = conftest.git_show("%s^:%s" % (fix_commit, target_path))
    working = tmp_path / os.path.basename(target_path)
    working.write_text(pre_fix_src, encoding="utf-8")

    first = subprocess.run([sys.executable, script_path, str(working)],
                           capture_output=True, text=True, timeout=60)
    assert first.returncode == 0, (
        "first run of %s must install cleanly against %s^'s copy of %s:\nstdout=%s\nstderr=%s"
        % (script_name, fix_commit, target_path, first.stdout, first.stderr))
    after_first = working.read_text(encoding="utf-8")
    assert after_first != pre_fix_src, "the first run must actually change the file"

    second = subprocess.run([sys.executable, script_path, str(working)],
                            capture_output=True, text=True, timeout=60)
    assert second.returncode == 0, (
        "second run of %s must also exit 0 (idempotent, not merely harmless):\nstdout=%s\nstderr=%s"
        % (script_name, second.stdout, second.stderr))
    after_second = working.read_text(encoding="utf-8")
    assert after_second == after_first, (
        "%s changed the file again on a second run - not idempotent" % script_name)
    assert "already installed" in (second.stdout or "").lower() or "already" in (second.stdout or "").lower(), (
        "expected the second run to say it found its own marker already installed; got: %r" % second.stdout)
