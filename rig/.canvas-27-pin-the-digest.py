# -*- coding: utf-8 -*-
"""Stop `stack-update.timer` from replacing the images that rooms actually depend on.

Measured (`rig-canvas-27`): the canvas upgraded itself three times in sixteen days - 1.15.0 -> 1.16.0
(2026-08-28) -> 1.17.0 (2026-09-10) -> 1.18.0 (2026-09-12 04:28) - because `/opt/stacks/agent-canvas/
compose.yaml` names `:latest` and `stack-update.sh` runs `docker compose pull && up -d` over every stack
at 04:10 every morning. Nobody reviewed any of the three. The same script ends with `docker image prune
-f`, so each previous image was deleted on the way out.

The fix is a digest, not a version tag: the registry publishes no semver tags at all (only `latest`,
`main`, `sha-<commit>`, `pr-<n>`), so `@sha256:...` is the only pin that exists. `docker compose pull`
against a digest is a no-op, which is the point - `stack-update.sh` keeps working for every other stack
and simply loses the ability to move these.

Which stacks, and why only these: see `STACKS` below. Pinning everything reflexively would be wrong -
ntfy and homarr are better off current, and the four build-only stacks cannot be moved by a `pull` at all.

The digest written is the one the container is running **right now**, read from `RepoDigests` (the
registry manifest digest, the string `docker pull` accepts) rather than from `.Id`. So this changes the
name the compose file uses and nothing about which bits run.

Idempotent: a line already carrying `@sha256:` is left exactly as it is.
"""
import io
import os
import re
import subprocess
import sys

import yaml

SLUG = "canvas-27-pin-the-digest"

# Only what a room breaks without. The reason is recorded per stack because "why is this one pinned and
# that one not" is the question anybody reading this next will have.
STACKS = {
    "agent-canvas":
        "runs every room; three unreviewed version jumps in 16 days (rig-canvas-27)",
    "playwright-mcp":
        "the browser every room drives; its compose line passes --port/--host/--headless/--isolated/"
        "--allowed-hosts, and upstream renaming one of those flags would fail the container at start",
    "searxng":
        "the only web search rooms have, through websearch-mcp; settings.yml is version-checked by the "
        "image and a bump that outruns the mounted file stops the container dead",
}

IMAGE = re.compile(r"^(?P<lead>\s*image:\s*)(?P<ref>\S+)\s*$")

# A bare digest in a compose file reads like an accident, and the obvious "tidy-up" is to put `:latest`
# back. Say why it is there, in the file itself, next to the thing it explains.
NOTE = ("# Pinned to a digest, not a tag: `stack-update.timer` pulls every night and this image had "
        "replaced\n"
        "# itself three times unreviewed (rig-canvas-27). The registry publishes no semver tags, so a "
        "digest\n"
        "# is the only pin there is. Moving it is a deliberate act - read "
        "devtools-stacks/agent-canvas/\n"
        "# ROLLBACK-20260912-2200.md first, then change this line and `docker compose up -d`.\n"
        "# {reason}")
MARK = "# Pinned to a digest, not a tag"


def running_digest(ref):
    """The registry manifest digest of the image this reference currently resolves to, locally.

    `RepoDigests`, not `.Id`: only the first is a name the registry will answer to. On a host using the
    containerd image store the two happen to print the same string, which is exactly the sort of
    coincidence that makes a wrong pin look right until the day it has to be pulled.
    """
    out = subprocess.run(["docker", "image", "inspect", "--format",
                          "{{if .RepoDigests}}{{index .RepoDigests 0}}{{end}}", ref],
                         capture_output=True, text=True)
    if out.returncode != 0:
        return ""
    return out.stdout.strip()


def check(path, text):
    """Refuse to install anything that is not still a compose file. Two readers, both cheap."""
    try:
        yaml.safe_load(text)
    except yaml.YAMLError as error:
        return "not yaml any more: %s" % str(error)[:200]
    tmp = path + ".check-%s" % SLUG
    try:
        io.open(tmp, "w", encoding="utf-8", newline="\n").write(text)
        out = subprocess.run(["docker", "compose", "-f", tmp, "config", "-q"],
                             capture_output=True, text=True, cwd=os.path.dirname(path))
        if out.returncode != 0:
            return "docker compose refuses it: %s" % (out.stderr.strip()[:200] or "no reason given")
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return ""


def install(path, text):
    tmp = path + ".tmp-%s" % SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def pin(stack):
    path = "/opt/stacks/%s/compose.yaml" % stack
    if not os.path.exists(path):
        print("  %-16s absent, skipped" % stack)
        return False
    before = io.open(path, encoding="utf-8").read()

    lines, changed, saw = before.split("\n"), [], False
    for line in lines:
        found = IMAGE.match(line)
        if not found:
            changed.append(line)
            continue
        saw = True
        ref = found.group("ref")
        indent = line[:len(line) - len(line.lstrip())]
        if "@sha256:" in ref:
            print("  %-16s already pinned: %s" % (stack, ref.split("@")[1][:19] + "..."))
        else:
            digest = running_digest(ref)
            if not digest:
                print("  %-16s [!!] no RepoDigest for %s - not pinning a name that cannot be pulled"
                      % (stack, ref))
                changed.append(line)
                continue
            print("  %-16s %s\n%18s-> %s" % (stack, ref, "", digest))
            ref, line = digest, indent + "image: " + digest
        # The note goes in only once, and only above a line that really is pinned.
        if not any(MARK in seen for seen in changed[-6:]):
            for note in NOTE.format(reason=STACKS[stack]).split("\n"):
                changed.append(indent + note)
        changed.append(line)
    if not saw:
        print("  %-16s no image: line (built here, `pull` cannot move it)" % stack)
        return False

    after = "\n".join(changed)
    if after == before:
        return False

    problem = check(path, after)
    if problem:
        print("  %-16s [!!] refused: %s" % (stack, problem))
        return False

    backup = path + ".bak-%s" % SLUG
    if not os.path.exists(backup):
        io.open(backup, "w", encoding="utf-8", newline="\n").write(before)
        print("  %-16s previous file kept at %s" % (stack, os.path.basename(backup)))
    install(path, after)
    return True


moved = [name for name in sorted(STACKS) if pin(name)]
print("\npinned %d stack(s): %s" % (len(moved), ", ".join(moved) or "none - nothing left to do"))
if moved:
    print("`docker compose up -d` in each is still needed; agent-canvas recreates the container, so "
          "check for running rooms first.")
sys.exit(0)
