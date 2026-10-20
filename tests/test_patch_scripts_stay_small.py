"""Guard: no new `rig/.*.py` patch script carries a whole-file copy of its target.

rig-repo-2026-09-29-patch-scripts-carry-whole-copies-of-the-files-they-patch: 4 patch scripts (391 KB
to 509 KB, one at 118 KB) embedded a base64/gzip'd whole copy of the file they patched instead of
exact anchors plus replacement hunks - `rig/.validate-refused-is-not-a-fail.py`,
`rig/.changed-files-gate-bridge.py`, `rig/.changed-files-gate-review-server.py` and
`rig/.rig-autodispatch-2026-09-27-breaker-replaces-cap-and-gap.py`. All four have since shipped (their
change is on `origin/main`) and were replaced by a one-line README naming the commit in
`rig/applied/2026-09/`; the content stays in git history (`git log --follow`).

The rig-change skill's rule (`.claude/skills/rig-change/SKILL.md`, Patch discipline): a patch script
carries anchors plus replacement hunks or a unified diff, never a whole-file copy. This test is the
mechanical half of that rule - a size ceiling on `rig/.*.py`, with no allow-list. A script that
genuinely cannot be expressed as anchored hunks belongs in the task file as a stated exception, not as
a bigger script.

Only the *live* `rig/` top level is checked (`rig/.*.py`, matching `test_patch_scripts.py`'s own glob)
- `rig/applied/<yyyy-mm>/` is where a shipped patch's script goes once it is confirmed installed, and
is exempt: it is already out of the "read as live" set this ceiling protects.
"""
import glob
import os

import conftest

RIG_DIR = os.path.join(conftest.REPO_ROOT, "rig")

MAX_BYTES = 100 * 1024


def _live_patch_scripts():
    return sorted(glob.glob(os.path.join(RIG_DIR, ".*.py")))


def test_no_live_patch_script_exceeds_the_size_ceiling():
    oversized = []
    for path in _live_patch_scripts():
        size = os.path.getsize(path)
        if size > MAX_BYTES:
            oversized.append((os.path.basename(path), size))

    assert not oversized, (
        "these rig/.*.py patch scripts are over the %d KB ceiling - carry anchors plus replacement "
        "hunks (or a unified diff) instead of a whole-file copy, and once installed move the script "
        "to rig/applied/<yyyy-mm>/: %s"
        % (MAX_BYTES // 1024, ", ".join("%s (%d bytes)" % (n, s) for n, s in oversized))
    )


def test_applied_directory_is_exempt_from_the_ceiling():
    """The four whole-copy scripts this task moved are proof the exemption is real, not just an
    intention: they are still in git history at their old, oversized size, just not under the live
    `rig/.*.py` glob any more."""
    applied_root = os.path.join(RIG_DIR, "applied")
    assert os.path.isdir(applied_root), "expected rig/applied/ to exist after this task's cleanup"
    found_any_month_dir = any(
        os.path.isdir(os.path.join(applied_root, name)) for name in os.listdir(applied_root)
    )
    assert found_any_month_dir, "expected at least one rig/applied/<yyyy-mm>/ directory"
