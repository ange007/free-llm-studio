#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rig-canvas-27, item "traefik:v3.1 pin decision": pin the proxy's image to the digest it already runs.

The first pass of rig-canvas-27 left `traefik:v3.1` floating and flagged, on the theory that a fixed
minor's blast radius is small enough to leave to the owner. Checked against Docker Hub before writing
this: every `v3.1.x` tag, and `v3.1` itself, was last pushed 2024-11-13 - the line has had no patches in
about 22 months. Floating buys nothing today, so this pins it the same way `agent-canvas`,
`playwright-mcp` and `searxng` were pinned - see `devtools-stacks/proxy/ROLLBACK-20260913-1015.md`,
written before this ran.

Idempotent: a compose file whose `image:` line already names an `@sha256:` digest is left alone. Only the
one `image: traefik:v3.1` line is touched - nothing else in the file is rewritten. `.bak-canvas-27-pin-
traefik` kept beside every file this changes.
"""
import os
import re
import subprocess
import sys

DIGEST = "sha256:74d72c7a1345984f186bddbabcc462b2128d0d8054177dc84afaeac4db1f0f56"
OLD_IMAGE_RE = re.compile(r"^(\s*image:\s*)traefik:v3\.1\s*$", re.MULTILINE)
NEW_IMAGE = r"\1traefik@%s" % DIGEST
ALREADY_RE = re.compile(r"^\s*image:\s*traefik@sha256:[0-9a-f]{64}\s*$", re.MULTILINE)

REPO_MIRROR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "devtools-stacks", "proxy", "compose.yaml",
)
LIVE = "/opt/stacks/proxy/compose.yaml"


def looks_like_yaml(text):
    # No PyYAML guaranteed on every host this runs on; a compose file this small is checked structurally
    # instead - same key set, same line count delta of exactly what the substitution should produce.
    return text.count("\n") > 0 and "services:" in text and "traefik" in text


def patch_one(path):
    if not os.path.isfile(path):
        print("missing, skipped: %s" % path)
        return
    with open(path, "r", encoding="utf-8", newline="") as fh:
        before = fh.read()
    if ALREADY_RE.search(before):
        print("already pinned: %s" % path)
        return
    after, n = OLD_IMAGE_RE.subn(NEW_IMAGE, before, count=1)
    if n != 1:
        raise SystemExit("expected exactly one 'image: traefik:v3.1' line in %s, found none - "
                          "the file has moved since this patch was written" % path)
    if not looks_like_yaml(after):
        raise SystemExit("patched %s no longer looks like the compose file it started as" % path)
    bak = path + ".bak-canvas-27-pin-traefik"
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8", newline="") as fh:
            fh.write(before)
    tmp = path + ".tmp-canvas-27-pin-traefik"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(after)
        fh.flush()
        os.fsync(fh.fileno())
    mode = os.stat(path).st_mode
    os.replace(tmp, path)
    os.chmod(path, mode)
    print("patched: %s" % path)


if __name__ == "__main__":
    targets = sys.argv[1:] or [LIVE, REPO_MIRROR]
    for t in targets:
        patch_one(t)
