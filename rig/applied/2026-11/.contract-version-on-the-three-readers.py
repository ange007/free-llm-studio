# -*- coding: utf-8 -*-
"""The acceptance clause `rig-repo-05` has never been able to tick, for the three tools it names.

`docs/contract.md` in the core opens with the rule:

    Everything below is versioned by `version` in each file. A consumer must check it and refuse
    rather than guess: a missing field is a bug, a bumped version is a decision.

and `rig-repo-05`'s acceptance turns that into "each rig tool that reads a core file names the
contract version it expects". One tool does it - `model-watch-notify`, `CONTRACT_VERSION = 1`, with
the comment *"The contract says: refuse rather than guess"*. The three that read `guard.json` and
`usage.json` never mention a version at all, and the file has carried that as an open clause since
2026-09-10.

Checked before writing, because "the producer honours the contract" was worth confirming rather
than assuming: `guard.json` carries `"version": 1` (written by `model-guard`), `usage.json` carries
`"version": 1`, `health.json` carries `"version": 2`. So the producers are correct and only the
consumers are silent.

The three are not the same kind of reader, and they do not get the same treatment.

* **`canvas-lane-follow`** and **`room-outcome-audit`** *act* on the content - the first rewrites
  the canvas's four agent profiles from `lanes[].verdict`, the second resumes and re-lanes live
  rooms from `usable_lanes`. A shape they do not know is exactly the case where guessing points
  every room somewhere wrong, so both refuse, both say the two version numbers, and both name
  `docs/contract.md`. This is `model-watch-notify`'s pattern, copied deliberately.

* **`litellm-usage-push`** is a *transport*. It parses nothing: it pulls `/etc/litellm/usage.json`
  off the gateway and pushes the bytes to the panel's host. Making it refuse would be the wrong
  reading of the same rule - the panel would go on serving a snapshot that had silently stopped
  updating, which is the failure mode this rig keeps finding (`oh-provision`'s `KNOWN` regex, the
  `APPHOST` literal, `canvas-llm-profiles`' gateway: a value degrading to a stale one without
  saying so). So it names the version it expects, says loudly when the file is not that, and
  carries it anyway - the refusal belongs where the shape is actually read.

`room-outcome-audit` gets one extra distinction its `load()` helper forces: an absent file returns
`{}`, and that is already handled downstream by `usable_lanes` being empty. Only a *present* file
with an unknown version refuses, or a fresh rig with no guard snapshot yet would fail every pass.
"""
import argparse
import ast
import os
import subprocess
import sys
import tempfile

PY_GUARD = "CONTRACT_VERSION"


LANE_CONST_OLD = '''GUARD = "/mnt/mega/free-llm/devtools-stacks/litellm/guard.json"
BASE = "http://localhost:8000/api"'''
LANE_CONST_NEW = '''GUARD = "/mnt/mega/free-llm/devtools-stacks/litellm/guard.json"
CONTRACT_VERSION = 1                         # docs/contract.md, guard.json
BASE = "http://localhost:8000/api"'''

LANE_CHECK_OLD = '''        say("no guard snapshot to follow (%s)" % str(error)[:60])
        return 0

    age = (time.time() - int(guard.get("written") or 0)) / 60.0'''
LANE_CHECK_NEW = '''        say("no guard snapshot to follow (%s)" % str(error)[:60])
        return 0

    # docs/contract.md: "A consumer must check it and refuse rather than guess: a missing field is
    # a bug, a bumped version is a decision." This tool rewrites all four of the canvas's agent
    # profiles from `lanes[].verdict`, so a shape it does not know is exactly the case where
    # guessing points every room at whatever the new field happens to deserialise to.
    if int(guard.get("version") or 0) != CONTRACT_VERSION:
        say("guard.json is version %s and this reads version %d - refusing rather than guessing "
            "(docs/contract.md)" % (guard.get("version"), CONTRACT_VERSION))
        return 1

    age = (time.time() - int(guard.get("written") or 0)) / 60.0'''


AUDIT_CONST_OLD = '''GUARD = "/mnt/mega/free-llm/devtools-stacks/litellm/guard.json"
PROJECTS = "/mnt/mega"'''
AUDIT_CONST_NEW = '''GUARD = "/mnt/mega/free-llm/devtools-stacks/litellm/guard.json"
CONTRACT_VERSION = 1                         # docs/contract.md, guard.json
PROJECTS = "/mnt/mega"'''

AUDIT_CHECK_OLD = '''def main():
    guard = load(GUARD, {})
    usable = guard.get("usable_lanes") or []'''
AUDIT_CHECK_NEW = '''def main():
    guard = load(GUARD, {})
    # docs/contract.md: refuse rather than guess. `load` answers `{}` for a file that is not there,
    # and that case is already handled below by `usable_lanes` being empty - a fresh rig with no
    # guard snapshot yet must not fail every pass. Only a file that *is* there and carries a
    # version this tool does not know refuses, because from here on the rooms it resumes and
    # re-lanes are chosen from fields whose meaning would have changed.
    if guard and int(guard.get("version") or 0) != CONTRACT_VERSION:
        say("guard.json is version %s and this reads version %d - refusing rather than guessing "
            "(docs/contract.md)" % (guard.get("version"), CONTRACT_VERSION))
        return 1
    usable = guard.get("usable_lanes") or []'''


PUSH_GUARD = "CONTRACT_VERSION"

# Found while diffing the repository copy against the one that actually runs on the hypervisor, in
# order to test this change against the real thing. They are not the same file: the live copy ends
# its refresh loop with `guard.json` and the committed one does not. That one word is the *only*
# reason `guard.json` is in the mirror at all - which is where `canvas-lane-follow` and
# `room-outcome-audit`, the two tools being given a contract check above, read it from. So a commit
# of this file that did not carry it would regress the mirror the moment anybody deployed it. Same
# shape as `canvas-watch`: a change that exists on one machine and in no repository.
PUSH_GUARDJSON_OLD = '''for f in config.yaml providers.yaml; do'''
PUSH_GUARDJSON_NEW = '''for f in config.yaml providers.yaml guard.json; do'''

PUSH_OLD = '''echo "  usage snapshot copied: $(wc -c < "$TMP") bytes -> $DST_CT:$DEST"'''
PUSH_NEW = '''# docs/contract.md: a consumer must check `version` and refuse rather than guess. This tool is a
# *transport* rather than a consumer - it parses nothing and moves bytes - so it does the first half
# and deliberately not the second. Refusing to carry would leave the panel serving a snapshot that
# had silently stopped updating, which is this rig's own characteristic failure; a file whose shape
# the panel does not know is refused at the panel, where the shape is actually read.
CONTRACT_VERSION=1
if command -v jq >/dev/null 2>&1; then
  ver=$(jq -r '.version // "absent"' "$TMP" 2>/dev/null || echo unreadable)
else
  ver=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("version","absent"))' \\
        "$TMP" 2>/dev/null || echo unreadable)
fi
if [ "$ver" != "$CONTRACT_VERSION" ]; then
  echo "  [!!] usage.json says version $ver; this carries version $CONTRACT_VERSION (docs/contract.md)"
  echo "       carried anyway - a transport that refuses only makes the snapshot stale in silence"
fi
echo "  usage snapshot copied: $(wc -c < "$TMP") bytes, version $ver -> $DST_CT:$DEST"'''


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def check_python(text):
    ast.parse(text)


def check_bash(text):
    handle = tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, encoding="utf-8",
                                         newline="\n")
    try:
        handle.write(text)
        handle.close()
        done = subprocess.run(["bash", "-n", handle.name], capture_output=True, text=True,
                              check=False)
        if done.returncode != 0:
            raise SystemExit("  [!!] bash -n refused the result:\n%s" % done.stderr.strip())
    finally:
        os.unlink(handle.name)


def patch(path, guard, edits, validate, slug):
    if not os.path.isfile(path):
        print("  [!!] %s: not here" % path)
        return 0
    text = read(path)
    if guard in text:
        print("  %s: already names a contract version - skipped" % os.path.basename(path))
        return 0
    for old, new in edits:
        if old not in text:
            raise SystemExit("  [!!] %s: anchor not found, refusing to guess:\n%s"
                             % (path, old.strip().splitlines()[0]))
        text = text.replace(old, new, 1)
    validate(text)
    with open(path + slug, "w", encoding="utf-8", newline="") as backup:
        backup.write(read(path))
    tmp = path + ".tmp-contract-version"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    print("  %s: names contract version 1 (backup at %s)"
          % (os.path.basename(path), os.path.basename(path) + slug))
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lane-follow", action="append", default=[])
    parser.add_argument("--outcome-audit", action="append", default=[])
    parser.add_argument("--usage-push", action="append", default=[])
    args = parser.parse_args()
    slug = ".bak-contract-version"
    changed = 0
    for path in args.lane_follow:
        changed += patch(path, PY_GUARD,
                         [(LANE_CONST_OLD, LANE_CONST_NEW), (LANE_CHECK_OLD, LANE_CHECK_NEW)],
                         check_python, slug)
    for path in args.outcome_audit:
        changed += patch(path, PY_GUARD,
                         [(AUDIT_CONST_OLD, AUDIT_CONST_NEW), (AUDIT_CHECK_OLD, AUDIT_CHECK_NEW)],
                         check_python, slug)
    for path in args.usage_push:
        changed += patch(path, PUSH_GUARD,
                         [(PUSH_GUARDJSON_OLD, PUSH_GUARDJSON_NEW), (PUSH_OLD, PUSH_NEW)],
                         check_bash, slug)
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
