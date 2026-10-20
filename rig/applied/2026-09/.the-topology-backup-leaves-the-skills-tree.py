#!/usr/bin/env python3
"""Move `oh-topology-skill`'s backup out of the directory the agent reads its skills from.

Measured on the throwaway LXC 128 (`free-rig-fresh128`, 192.168.1.170) while running rig-host-29's
acceptance grep against it. The renderer worked - the deployed SKILL.md names 192.168.1.170 - but it
had left this beside it:

    /root/.openhands-canvas/skills/self-infrastructure/SKILL.md.bak-topology:51
      | Your own host: ... | LXC **109** `devtools` (192.168.1.232) | ...

That file is a copy of the *unrendered* skill: the example table with none of the rendered block above
it, in the tree `agent-canvas` mounts at `~/.openhands/skills`. It is four more lines in the acceptance
grep, and worse than that, it is a second unlabelled copy of exactly the table this task exists to stop
an agent believing. `oh-workspace-skill` writes `.bak-wsgen` into that tree the same way, which is where
the shape came from - but its subject is a project list, not another rig's addresses.

Nothing reads it: `oh-skills-lint` and `oh-skills-snapshot-patch.py` both walk `<name>/SKILL.md` by
name. Nothing *has* to read it for it to be wrong - a skills directory is a place an agent looks.

So the backup goes to /var/backups/oh-topology-skill/, which is outside every mirror and every mount,
and a stale one already in the skills tree is swept on the next run.

Idempotent: skipped when the tool already names the new directory.

    python3 rig/.the-topology-backup-leaves-the-skills-tree.py [repo-root]
"""
import ast
import io
import os
import sys

SLUG = "backup-out-of-tree"
ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else
                       os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
TOOL = os.path.join(ROOT, "devtools-stacks", "host-scripts", "oh-topology-skill")

OLD = '''def write(path, text):
    old = io.open(path, encoding="utf-8").read()
    io.open(path + ".bak-" + SLUG, "w", encoding="utf-8", newline="").write(old)
    tmp = path + ".tmp-" + SLUG'''

NEW = '''# Not beside the file. The skills tree is mounted into the agent's container, and a `.bak` of an
# *unrendered* SKILL.md is a second, unlabelled copy of the example table - one rig's addresses
# sitting in the directory the agent reads, which is the whole of rig-host-29. Nothing walks this
# directory by anything but `<name>/SKILL.md`, and that is not a reason to leave it there.
BACKUPS = os.environ.get("TOPOLOGY_BACKUPS", "/var/backups/oh-topology-skill")


def write(path, text):
    old = io.open(path, encoding="utf-8").read()
    try:
        os.makedirs(BACKUPS, exist_ok=True)
        io.open(os.path.join(BACKUPS, os.path.basename(path) + ".bak-" + SLUG),
                "w", encoding="utf-8", newline="").write(old)
    except OSError as error:
        # A backup that cannot be written is not a reason to refuse the render: the text being
        # replaced is the mirror's, and the mirror still has it.
        print("  [note] no backup kept (%s)" % str(error)[:80])
    # Sweep the copy an earlier version of this tool left in the skills tree.
    stale = path + ".bak-" + SLUG
    if os.path.exists(stale):
        try:
            os.remove(stale)
            print("  [->] removed %s (it belonged outside the skills tree)" % stale)
        except OSError:
            pass
    tmp = path + ".tmp-" + SLUG'''


def main():
    if not os.path.exists(TOOL):
        print("  [!!] %s is not here" % TOOL)
        return 1
    text = io.open(TOOL, encoding="utf-8").read()
    if "TOPOLOGY_BACKUPS" in text:
        print("  [ok] oh-topology-skill: already keeps its backup out of the skills tree")
        return 0
    if text.count(OLD) != 1:
        print("  [!!] oh-topology-skill: write() is not in the shape this script knows -- left alone")
        return 1
    text = text.replace(OLD, NEW, 1)
    try:
        ast.parse(text, filename=TOOL)
    except SyntaxError as error:
        print("  [!!] the result does not parse (%s) -- nothing written" % error)
        return 1
    io.open(TOOL + ".bak-" + SLUG, "w", encoding="utf-8", newline="").write(
        io.open(TOOL, encoding="utf-8").read())
    tmp = TOOL + ".tmp-" + SLUG
    mode = os.stat(TOOL).st_mode & 0o777
    with io.open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, TOOL)
    print("  [->] oh-topology-skill: backup now goes to /var/backups/oh-topology-skill/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
