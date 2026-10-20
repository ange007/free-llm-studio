#!/usr/bin/env python3
"""`rig-autodispatch` reads `cleared_on:` from the task file, because the panel never sends it.

The clearing mechanism shipped earlier on 2026-09-21 is correct and was inert. It reads
`row.get("cleared_on")`, and `row` comes from the panel's `GET /api/dash/tasks`, which returns exactly
seven fields per task - measured live:

    age, boxes, id, room, severity, todo, words

There is no `cleared_on` among them, so the lookup was always the empty string, `parse_cleared_on`
always returned None, and every marked task stayed excluded however it was annotated.

Measured before this fix, on the live scheduler at 20:51:44 UTC: `pool: 35 open task(s) ... 16 eligible,
3 held, 11 excluded by an uncleared room-outcome-audit mark, 5 excluded for other reasons` - with
`foundation-test-11-inverted-coverage`, `foundation-i18n-15-locales-in-the-boot-bundle` and
`pie-js-15-a-placed-object-is-a-dead-end` all still refused, each of them carrying a dated `cleared_on:`
line in its own front matter. Parsing was never the problem: reading that same file by hand,
`yaml.safe_load` returns the field and `parse_cleared_on` returns a valid timestamp.

The fix keeps the design and closes the gap at the cheapest end: the scheduler already knows the project
and the task id, already builds `<PROJECTS_ROOT>/<project>/docs/TASKS/<task>.md` in two other places, and
already has `front_matter()`. It now reads the field from there, falling back to the row in case the panel
ever does start sending it. The panel is not touched.

Idempotent: a no-op once the marker is present.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/rig-autodispatch"
REMOTE = "/usr/local/bin/rig-autodispatch"
BAK = REMOTE + ".bak-clearing-never-reached"
MARKER = "def cleared_on_of("

HELPER = '''
def cleared_on_of(project, task, row):
    """The task file's own `cleared_on:`, because the panel does not pass it through.

    Measured 2026-09-21: `GET /api/dash/tasks` returns `age, boxes, id, room, severity, todo, words` and
    nothing else, so the `row.get("cleared_on")` this used to rely on was always empty and no annotation
    could ever re-admit a task. The file is the record a person actually edits; read it there.

    The row is still consulted first, so nothing breaks if the panel ever does start sending the field.
    """
    said = str(row.get("cleared_on") or "").strip()
    if said:
        return said
    try:
        fields, _text = front_matter(os.path.join(PROJECTS_ROOT, project, "docs", "TASKS", task + ".md"))
    except Exception:                                              # noqa: BLE001 - an unreadable file
        return ""                                                  # is not a clearing signal
    return str((fields or {}).get("cleared_on") or "").strip()

'''

OLD = '''        cleared_at = parse_cleared_on(row.get("cleared_on") or "")'''
NEW = '''        said_cleared = cleared_on_of(project, task, row)
        cleared_at = parse_cleared_on(said_cleared)'''

OLD_NOTE = '''        row["_readmitted"] = "cleared_on: %s, over a mark from %s" % (
            (row.get("cleared_on") or "").strip(),'''
NEW_NOTE = '''        row["_readmitted"] = "cleared_on: %s, over a mark from %s" % (
            said_cleared,'''


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if MARKER in src:
        print("local source already patched")
    else:
        for name, chunk in (("clearing read", OLD), ("re-admit note", OLD_NOTE)):
            if src.count(chunk) != 1:
                print("the %s is not where it was expected (%d matches) - aborting"
                      % (name, src.count(chunk)), file=sys.stderr)
                return 1
        anchor = "\ndef front_matter(path):"
        if anchor not in src:
            print("front_matter anchor missing - aborting", file=sys.stderr)
            return 1
        src = src.replace(OLD, NEW, 1)
        src = src.replace(OLD_NOTE, NEW_NOTE, 1)
        # after front_matter, since it calls it
        marker_line = "\ndef parse_cleared_on(text):"
        if marker_line not in src:
            print("parse_cleared_on anchor missing - aborting", file=sys.stderr)
            return 1
        src = src.replace(marker_line, "\n" + HELPER + marker_line, 1)
        ast.parse(src)
        open(LOCAL, "w", encoding="utf-8").write(src)
        print("local source patched")

    ast.parse(open(LOCAL, encoding="utf-8").read())

    def ssh(cmd):
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=120)

    live = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if live.isdigit() and int(live) > 0:
        print("already installed live, nothing to do")
        return 0

    mode = ssh("stat -c %a " + REMOTE)
    if mode.returncode != 0:
        print("could not read the live file: " + mode.stderr, file=sys.stderr)
        return 1
    mode = mode.stdout.strip()

    if ssh("cp -p %s %s" % (REMOTE, BAK)).returncode != 0:
        print("backup failed", file=sys.stderr)
        return 1

    tmp = "/tmp/rig-autodispatch.clearing-never-reached"
    up = subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                         LOCAL, "%s:%s" % (HOST, tmp)], capture_output=True, text=True, timeout=120)
    if up.returncode != 0:
        print("scp failed: " + up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
    install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, REMOTE))
    if install.returncode != 0:
        print("install failed: " + install.stderr, file=sys.stderr)
        return 1

    after = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if not after.isdigit() or int(after) < 1:
        print("post-install verify failed", file=sys.stderr)
        return 1
    in_bak = ssh("grep -c '%s' %s || true" % (MARKER, BAK)).stdout.strip()
    if not in_bak.isdigit() or int(in_bak) != 0:
        print("the backup already carries the change - refusing", file=sys.stderr)
        return 1

    print("installed and verified (timer-driven oneshot - nothing to restart)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
