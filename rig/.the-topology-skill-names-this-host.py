#!/usr/bin/env python3
"""Give `self-infrastructure/SKILL.md` a block the host fills in with its own address.

The finding this closes is the oldest one in `rig-host-29-a-fresh-rig-inherits-this-rigs-addresses.md`
and the one it ranks worst, because the file is prompt text: *"the model has no way to notice the values
are stale, and will act on them."* Two passes have already made the table honest - `e94ed90` labelled it
"One example rig's id/address" and told the agent to read `/etc/rig.conf` first, `2d8505a` caught a
heading four rows below that still said `## Your own config (all on LXC 109)`. Both were measured on a
real fresh host and both were real improvements.

Neither answers the question. The acceptance asks that the deployed file **name the fresh host's own
address**, and after those two passes it names no address of the agent's own at all - it says "go and
look it up", which spends the first tool calls of every conversation on a fact the host already knows,
and which an agent under instruction to be brief may simply not do.

Three edits, and only the first is new machinery
-------------------------------------------------
1. A `<!-- rig-topology:begin -->` / `<!-- rig-topology:end -->` pair above the example table, shipped
   with an unrendered note between them. `oh-topology-skill` (new, installed to `/usr/local/bin` by
   `oh-provision`'s existing `host-scripts/*` loop - no change needed there) regenerates everything
   between the markers from `/etc/rig.conf` and this host's own default route, and `oh-apply-config`
   calls it at step 4b1b, right after `oh-workspace-skill` renders the *other* generated skill from a
   template and right before 4b2 snapshots the tree into the saved settings, so the rendered text is
   what a GUI conversation actually reads.

   Markers rather than a `.tmpl` beside the file: `oh-provision` step 4 refills the skills tree from the
   mirror on every run, so a template left on the host goes stale without saying so, while a marker pair
   survives the overwrite and is simply re-rendered afterwards.

2. `## Model routing (LXC 104)` - the same defect `2d8505a` fixed one heading earlier, missed because it
   names the id of a machine that is not the agent's own. On a single-host rig there is no LXC 104 and
   the gateway is the agent's own host.

3. The sentence under the table that sends the reader to the middle column now sends them to the
   rendered block first.

Applied to both copies (`openhands-canvas/skills/` and `openhands/skills/`), which are byte-identical
and checked to still be afterwards. Idempotent: an edit already present is skipped. Each changed file
gets a `.bak-topology-block`; `oh-apply-config` is checked with `bash -n` and both SKILL.md copies are
checked for the marker pair and for front matter that still parses, before `os.replace` after `fsync`.

    python3 rig/.the-topology-skill-names-this-host.py [repo-root]
"""
import io
import os
import subprocess
import sys

SLUG = "topology-block"
ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else
                       os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
DS = os.path.join(ROOT, "devtools-stacks")

SKILLS = [os.path.join(DS, "openhands-canvas", "skills", "self-infrastructure", "SKILL.md"),
          os.path.join(DS, "openhands", "skills", "self-infrastructure", "SKILL.md")]

BEGIN = "<!-- rig-topology:begin -->"
END = "<!-- rig-topology:end -->"

ANCHOR = """are one rig's answer, not yours until you have checked.

| Role (generic, true on every rig) | One example rig's id/address | rig.conf variable, if any |"""

BLOCK_NEW = """are one rig's answer, not yours until you have checked.

%s

*Nothing has filled this in. Everything between these two markers is regenerated on the host by
`oh-topology-skill` (`oh-apply-config` step 4b1b) from `/etc/rig.conf` and the host's own default route.
Reading this sentence inside a conversation means the renderer has never run here: run `hostname -I` and
`cat /etc/rig.conf` yourself, use those answers, and say that the skill was not rendered.*

%s

| Role (generic, true on every rig) | One example rig's id/address | rig.conf variable, if any |""" % (
    BEGIN, END)

TAIL_OLD = """Run commands via `execute_container_command` with the **id you actually found** for each role, not the
examples in the middle column. A VM role needs `execute_vm_command` instead."""
TAIL_NEW = """Run commands via `execute_container_command` with the **id you actually found** for each role, not the
examples in the middle column - the rendered block above is this host's own answer and the middle column
is somebody else's. A VM role needs `execute_vm_command` instead."""

ROUTING_OLD = "## Model routing (LXC 104)"
ROUTING_NEW = """## Model routing (on whichever host `LITELLM_URL` names - its own, on a single-host rig)"""

APPLY = os.path.join(DS, "host-scripts", "oh-apply-config")

STEP_OLD = """echo
echo "-- 4b2. the skills snapshot in the saved settings (GUI conversations take it, not the disk) --\""""
STEP_NEW = """echo
echo "-- 4b1b. this host's own addresses into the self-infrastructure skill --"
# Prompt text, which is why it is generated rather than carried: the table in that skill used to name
# LXC 109/192.168.1.232 as "your own host" on every rig it was copied to, and a model cannot notice that
# a value in its own context is stale (rig-host-29). Before 4b2 on purpose - the snapshot below is what
# a GUI conversation actually reads, so the rendering has to have happened first.
/usr/local/bin/oh-topology-skill || true

echo
echo "-- 4b2. the skills snapshot in the saved settings (GUI conversations take it, not the disk) --\""""


def check_skill(path, text):
    """Front matter still closes, and the markers are there exactly once each."""
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        raise ValueError("front matter no longer parses")
    for mark in (BEGIN, END):
        if text.count(mark) != 1:
            raise ValueError("%s appears %d times" % (mark, text.count(mark)))
    if text.find(BEGIN) > text.find(END):
        raise ValueError("the markers are the wrong way round")


def check_bash(path, text):
    done = subprocess.run(["bash", "-n"], input=text.encode(), stderr=subprocess.PIPE)
    if done.returncode:
        raise ValueError(done.stderr.decode()[:200])


def write(path, text, check):
    check(path, text)
    old = io.open(path, encoding="utf-8").read()
    io.open(path + ".bak-" + SLUG, "w", encoding="utf-8", newline="").write(old)
    tmp = path + ".tmp-" + SLUG
    mode = os.stat(path).st_mode & 0o777
    with io.open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def patch(path, pairs, check):
    if not os.path.exists(path):
        print("  [!!] %s: not here" % path)
        return 1
    text = io.open(path, encoding="utf-8").read()
    before = text
    rc = 0
    done, already = [], []
    for old, new in pairs:
        head = old.strip().splitlines()[0][:56]
        if new in text:
            already.append(head)
            continue
        if text.count(old) != 1:
            print("  [!!] %s: %s found %d times, need exactly 1 -- left alone"
                  % (os.path.relpath(path, ROOT), head, text.count(old)))
            rc = 1
            continue
        text = text.replace(old, new, 1)
        done.append(head)
    name = os.path.relpath(path, ROOT)
    for head in already:
        print("  [ok] %s: already patched -- %s" % (name, head))
    if text == before:
        return rc
    try:
        write(path, text, check)
    except ValueError as error:
        print("  [!!] %s: the result does not validate (%s) -- nothing written" % (name, error))
        return 1
    for head in done:
        print("  [->] %s: %s" % (name, head))
    return rc


def main():
    rc = 0
    for path in SKILLS:
        rc |= patch(path, [(ANCHOR, BLOCK_NEW), (TAIL_OLD, TAIL_NEW), (ROUTING_OLD, ROUTING_NEW)],
                    check_skill)
    rc |= patch(APPLY, [(STEP_OLD, STEP_NEW)], check_bash)

    # The two copies are deployed into one tree and must not drift apart.
    bodies = [io.open(p, encoding="utf-8").read() for p in SKILLS if os.path.exists(p)]
    if len(bodies) == 2 and bodies[0] != bodies[1]:
        print("  [!!] the two SKILL.md copies are no longer byte-identical")
        rc = 1
    elif len(bodies) == 2:
        print("  [ok] both SKILL.md copies are byte-identical")

    tool = os.path.join(DS, "host-scripts", "oh-topology-skill")
    if not os.path.exists(tool):
        print("  [!!] devtools-stacks/host-scripts/oh-topology-skill is missing - the markers would")
        print("       never be filled in on any host")
        rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
