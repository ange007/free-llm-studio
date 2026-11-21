#!/usr/bin/env python3
"""The overseer reads what it already proposed, and raises severity on a fault that keeps coming back.

Measured 2026-09-21: `rig-overseer` filed 12 drafts between 09-17 and 09-20 - one batch per nightly pass,
during a stretch when the rig dispatched nothing at all - and those 12 describe about 4 distinct faults.
The panel/task-file split got four files; the dead-lane problem got four more; fault counters two; the
long-tail failure cluster two.

It is not that dedupe was missing. `write_drafts` already refuses a repeat - but on
`key = slug(finding["title"])`, and the title is free text the model writes fresh each night. "revive all
four agent lanes", "restore reasoning lane connectivity", "resolve lane pause announcement vs actual lane
state" and "revive or replace the dead plan lane" are one fault under four slugs, so the guard never
matched. The pile then grows at the rate of the problem's *age*, which is exactly why nobody reads it.

Two changes:
  1. the prompt now carries every draft already sitting in `docs/TASKS/proposed/`, id first, and asks for
     `"same_as": "<id>"` when the fault is one of them - matching on the fault, not on the wording;
  2. `write_drafts` treats `same_as` as a recurrence: it appends a dated line to the existing file instead
     of writing a second one, and once a fault has come back `ESCALATE_AFTER` times a `minor` becomes
     `major` - a problem that survives four nights is not minor, whatever the first pass thought.

Idempotent: a no-op once the marker is present.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/rig-overseer"
REMOTE = "/usr/local/bin/rig-overseer"
BAK = REMOTE + ".bak-reads-what-it-already-filed"
MARKER = "def already_filed("

OLD_SCHEMA = '''  {"title": "short imperative title",
   "severity": "minor" | "major",'''

NEW_SCHEMA = '''  {"title": "short imperative title",
   "same_as": "id from ALREADY FILED above, or \\"\\" when this fault is new",
   "severity": "minor" | "major",'''

OLD_TAIL = '''An empty array [] is the right answer when nothing is concrete enough. Do not invent findings to fill it. \\
Never propose anything that requires guessing a number the digest does not contain.

=== DIGEST ==='''

NEW_TAIL = '''An empty array [] is the right answer when nothing is concrete enough. Do not invent findings to fill it. \\
Never propose anything that requires guessing a number the digest does not contain.

=== ALREADY FILED ===
%s
=== END ALREADY FILED ===
Check that list before you name anything. If the fault you are about to report is already described there \\
- the same underlying fault, however differently you would word it - set `same_as` to that id rather than \\
inventing a new title. A recurrence is more useful than a duplicate: the run will add a dated line to the \\
existing file and raise its severity once the fault has survived enough passes. Judge by the fault, not by \\
the wording: "the plan lane is dead", "restore reasoning lane connectivity" and "lane pause disagrees with \\
lane state" are one fault, not three.

=== DIGEST ==='''

OLD_CALL = '''        "messages": [{"role": "user", "content": ASK % (MAX_DRAFTS, digest)}],'''
NEW_CALL = '''        "messages": [{"role": "user", "content": ASK % (MAX_DRAFTS, filed_block(), digest)}],'''

OLD_PARSE = '''            out.append({"title": title, "why": why, "acceptance": acceptance, "evidence": evidence,
                        "severity": ("major" if str(item.get("severity") or "").lower() == "major"
                                     else "minor")})'''

NEW_PARSE = '''            out.append({"title": title, "why": why, "acceptance": acceptance, "evidence": evidence,
                        # The id of a draft this fault was already filed under, if the pass recognised one.
                        # Kept as written: `write_drafts` checks it against the directory before trusting it.
                        "same_as": str(item.get("same_as") or "").strip(),
                        "severity": ("major" if str(item.get("severity") or "").lower() == "major"
                                     else "minor")})'''

HELPER = '''
# How many times a fault has to come back before a `minor` draft is raised to `major`. A problem that has
# survived this many nightly passes is not minor, whatever the pass that first saw it decided.
ESCALATE_AFTER = int(os.environ.get("OVERSEER_ESCALATE_AFTER", "3"))


def already_filed():
    """Every draft sitting in `proposed/`, as (id, title) pairs, newest first.

    Read from the directory rather than from `state`, because the directory is the thing a person actually
    prunes: a draft they dealt with is gone from here, and the fault is then allowed to come back as a new
    file - which is the existing, deliberate behaviour of the id-based guard.
    """
    out = []
    try:
        names = sorted(os.listdir(PROPOSED), reverse=True)
    except OSError:
        return out
    for name in names:
        if not name.endswith(".md") or name == "README.md":
            continue
        ident, title = name[:-3], ""
        try:
            with open(os.path.join(PROPOSED, name), encoding="utf-8") as fh:
                for line in fh:
                    line = line.rstrip("\\n")
                    if line.startswith("id: "):
                        ident = line[4:].strip() or ident
                    elif line.startswith("# ") and not title:
                        title = line[2:].strip()
                        break
        except OSError:
            continue
        out.append((ident, title or ident))
    return out


def filed_block():
    """The already-filed list as the prompt sees it. Bounded, because the digest is the expensive part."""
    rows = already_filed()
    if not rows:
        return "(nothing filed yet)"
    return "\\n".join("%s | %s" % (ident, title[:90]) for ident, title in rows[:60])


def note_recurrence(ident, day, state):
    """Record that an already-filed fault was seen again. Returns (how many times, whether raised).

    Writing it into the file rather than only into `state`: the file is what a person reads, and "this has
    come back on four separate passes" is the single most useful thing the overseer can tell them about a
    draft nobody has picked up.
    """
    path = os.path.join(PROPOSED, ident + ".md")
    if not os.path.isfile(path):
        return 0, False
    counts = state.setdefault("recurred", {})
    seen_days = counts.setdefault(ident, [])
    if day in seen_days:
        return len(seen_days), False                  # one pass, one line - a rerun adds nothing
    seen_days.append(day)
    times = len(seen_days)
    raised = False
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if times >= ESCALATE_AFTER and "\\nseverity: minor\\n" in text:
            text = text.replace("\\nseverity: minor\\n", "\\nseverity: major\\n", 1)
            raised = True
        text = text.rstrip("\\n") + (
            "\\n\\n> Seen again on %s - this is pass %d that has reported the same fault%s.\\n"
            % (day, times, " (severity raised to major)" if raised else ""))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    except OSError:
        return times, False
    return times, raised


'''

OLD_WRITE = '''        key = slug(finding["title"])
        if key in seen:
            say("  already proposed on %s, not repeating: %s" % (seen[key], key))
            continue'''

NEW_WRITE = '''        # A fault the pass itself recognised as already filed: it becomes a dated line on that file and,
        # once it has come back often enough, raises its severity. Twelve drafts describing four faults
        # (measured 09-17..09-20) is what happens without this - the title is free text, so the slug guard
        # below never matched a restatement.
        same = finding.get("same_as") or ""
        if same:
            times, raised = note_recurrence(same, day, state)
            if times:
                say("  already filed as %s - recorded recurrence %d%s"
                    % (same, times, ", raised to major" if raised else ""))
                continue
            say("  the pass named same_as %r and no such draft exists - filing it as new" % same[:60])
        key = slug(finding["title"])
        if key in seen:
            say("  already proposed on %s, not repeating: %s" % (seen[key], key))
            continue'''


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if MARKER in src:
        print("local source already patched")
    else:
        for name, chunk in (("schema", OLD_SCHEMA), ("prompt tail", OLD_TAIL), ("ask call", OLD_CALL),
                            ("parser", OLD_PARSE), ("write guard", OLD_WRITE)):
            if src.count(chunk) != 1:
                print("the %s block is not where it was expected (%d matches) - aborting"
                      % (name, src.count(chunk)), file=sys.stderr)
                return 1
        anchor = "\ndef slug(text):"
        if anchor not in src:
            print("slug anchor missing - aborting", file=sys.stderr)
            return 1
        src = src.replace(OLD_SCHEMA, NEW_SCHEMA, 1)
        src = src.replace(OLD_TAIL, NEW_TAIL, 1)
        src = src.replace(OLD_CALL, NEW_CALL, 1)
        src = src.replace(OLD_PARSE, NEW_PARSE, 1)
        src = src.replace(anchor, "\n" + HELPER + "def slug(text):", 1)
        src = src.replace(OLD_WRITE, NEW_WRITE, 1)
        ast.parse(src)
        open(LOCAL, "w", encoding="utf-8").write(src)
        print("local source patched")

    ast.parse(open(LOCAL, encoding="utf-8").read())

    def ssh(cmd):
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=120)

    if ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip() != "0":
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

    tmp = "/tmp/rig-overseer.reads-what-it-filed"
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

    if ssh("grep -c '%s' %s" % (MARKER, REMOTE)).stdout.strip() == "0":
        print("post-install verify failed", file=sys.stderr)
        return 1
    if ssh("grep -c '%s' %s || true" % (MARKER, BAK)).stdout.strip() != "0":
        print("the backup already carries the change - refusing", file=sys.stderr)
        return 1

    print("installed and verified (oneshot timer - nothing to restart)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
