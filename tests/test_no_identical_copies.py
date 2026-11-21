"""Tracked files that are byte-identical copies of one another (measured 2026-11-21: 87 groups, 38 of them the legacy
`devtools-stacks/openhands/skills` tree beside `openhands-canvas/skills`).

A copy has to be kept equal by hand and drifts (`oh-model-bench` already did: two diverged files under one name). One source
per file; a consumer reads that source. This test counts the surplus copies (a group of n identical files adds n-1) outside
the exclusions and the allowlist below, and fails when the count rises above `tests/identical-copies-ratchet.json` ("max"; lower
it when a copy goes, never raise it). Every allowlist row carries its reason; a row that no longer matches a file fails too, so
the list cannot go stale.
"""
import fnmatch
import json
import os
import subprocess
from collections import defaultdict

import conftest

ROOT = conftest.REPO_ROOT
BASELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "identical-copies-ratchet.json")

# Not counted at all: recordings and fixtures, not something a consumer reads.
EXCLUDED = (
    "tests/*",                       # fixtures and golden files are copies of live files on purpose
    "docs/TASKS/evidence/*",         # screenshots a task card keeps beside its text
    "docs/research/*",               # analyses and their screenshots
    "attic/*", "rig/applied/*",      # retired material
)

# (pattern, reason). A file that matches is left out of the grouping.
ALLOWED = (
    ("core/*", "the pinned copy of the core repo (core.pin): its parity with the rig's own files is held by test_core_copy_parity"),
    ("devtools-stacks/app-host-scripts/toolchains/*", "a toolchain pack's fixture is a copy of its template by design: the pack's self-test builds it in a sandbox"),
    ("devtools-stacks/systemd/rig-dropins/*", "one drop-in per unit, the same text by design (rigcore.gate's onfailure_targets lists the units)"),
    ("devtools-stacks/litellm/requests/*", "recorded provider request results, not code"),
    ("devtools-stacks/app-stacks/vicus/*", "each application stack carries its own build files; the two stacks are separate deployments"),
    ("devtools-stacks/openhands-canvas/skills/01-workspace.md",
     "a record of what oh-workspace-skill renders from oh-skills/01-workspace.md.tmpl (the template is the source); stacks-backup writes it back from the live skills tree"),
    ("devtools-stacks/canvas-workspace/AGENTS.md",
     "the projects-root rules: stacks-backup writes the live /root/canvas-workspace/AGENTS.md back here, and rig/AGENTS.md is the symlink target of the projects root"),
    ("devtools-stacks/litellm/rig-notify@.service",
     "the notifier template for the gateway host; systemd/rig-notify@.service serves the other hosts and test_rig_failed_units holds the two equal"),
)


def _tracked():
    done = subprocess.run(["git", "ls-files", "-s", "-z"], cwd=ROOT, capture_output=True, check=True)
    for row in done.stdout.decode("utf-8").split("\0"):
        if not row:
            continue
        meta, path = row.split("\t", 1)
        mode, blob, _stage = meta.split()
        if mode == "120000" or blob == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391":     # a symlink, an empty file
            continue
        yield blob, path


def _matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, pat) for pat in patterns)


def groups(allowed=True):
    by_blob = defaultdict(list)
    for blob, path in _tracked():
        if _matches(path, EXCLUDED) or (allowed and _matches(path, [pat for pat, _why in ALLOWED])):
            continue
        by_blob[blob].append(path)
    return sorted(sorted(paths) for paths in by_blob.values() if len(paths) > 1)


def test_surplus_copies_do_not_rise():
    found = groups()
    surplus = sum(len(g) - 1 for g in found)
    ceiling = json.load(open(BASELINE, encoding="utf-8"))["max"]
    shown = "\n".join("  " + "  ==  ".join(g) for g in found[:20])
    assert surplus <= ceiling, ("%d surplus byte-identical copies, ceiling %d. Keep one source and make its consumer read it "
                                "(rig-ship's table, the mount, the installer):\n%s" % (surplus, ceiling, shown))


def test_the_ceiling_is_the_count():
    """When a copy goes the ceiling goes down with it: a ceiling above the count is a place for a new copy to hide."""
    surplus = sum(len(g) - 1 for g in groups())
    assert json.load(open(BASELINE, encoding="utf-8"))["max"] == surplus


def test_every_allowlist_row_still_matches_a_copy():
    """A row is there for a file that has a twin. When the twin is gone (or the file) the row goes too."""
    every = groups(allowed=False)
    in_a_group = {path for g in every for path in g}
    stale = [pat for pat, _why in ALLOWED if not any(fnmatch.fnmatchcase(path, pat) for path in in_a_group)]
    assert not stale, "allowlist rows with no identical copy left (delete them): %s" % stale


def test_every_allowlist_row_has_a_reason():
    assert all(len(why) > 20 for _pat, why in ALLOWED)
