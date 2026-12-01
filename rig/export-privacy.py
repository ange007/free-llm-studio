#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Scrub a built export's own project names, then refuse the export if one survived.

`rig/publish-audit.py` refuses a tree over *shapes*: a provider's key format, this network's addresses,
a container id, a room uuid. Those are patterns, and a pattern can be written once for any rig. This tool
is the other half of the same gate and it refuses over *words*: the installation's own project names,
which no generic pattern has any business guessing and a stranger must never be told to guess.

Two commands, one private inventory, and one rule for both: the words live in data, never in this file.
The owner-names ratchet's own rule (`tests/test_no_owner_project_names_in_rig_code_2026_11_20.py`) is
that a deny list is data, so the list this tool reads is `docs/rig/export-private.json` - the private
side of the export seam, beside the manifest, never copied into the built tree. A rig that has no
project of its own carries an empty list, and then both commands say so rather than pretending the
question was asked.

  scrub  OUT --inventory PATH   deterministic exact-string -> neutral alias rewrite (make-rig step 3)
  check  OUT --inventory PATH   the fail-closed half of step 4: refuse if any inventory word survived

The measurement that chose the mechanism (owner, 2026-11-30): the export carried this installation's own
project names 707 times across 200 files, and the 2026-11-20 ratchet had been *counting* them without
blocking. A count nobody reads is not a gate. So the names are now rewritten to a stable neutral example
and a survivor is a refusal - a build that mostly redacted is worse than no build, because it looks
finished.

What it prints is an aggregate. A private name written into a log line is the same leak on a different
wall, and a count is all the gate needs to say: the owner fixing it already has the private inventory
open, and a stranger is owed neither the word nor the path that carried it.
"""
import argparse
import io
import json
import os
import sys

# The same list `make-rig.sh` step 3 uses for its address rules: a file that is one of these and decodes
# as UTF-8 is text this rewrite may touch. Anything else stays as the build put it there. The 2026-12-01
# build measured the gap this list once had: two JavaScript files by their module extensions (`.cjs`,
# `.mjs`) carried this installation's own names and the rewrite skipped them, and only the check's
# refusal showed it - so the module extensions sit beside the classic one.
TEXT = {'.md', '.sh', '.py', '.yaml', '.yml', '.json', '.conf', '.example', '.tmpl', '.txt', '.html',
        '.css', '.js', '.cjs', '.mjs', '.ps1', '.psm1', '.cmd', '.bat',
        '.service', '.timer', '.path', '.socket', '.ini', '.cfg', '.toml', '.env', ''}

# What `publish-audit.py` skips, and why the check skips it too: a byte sequence inside a picture is not
# a name in a published example. A file the scrub *could* rewrite but the check skipped would be a hole,
# and this list is the smaller of the two risks: the check reads every other file with errors="replace",
# including the ones the scrub cannot decode - those are exactly the ones that have to refuse.
BINARY = ('.png', '.jpg', '.jpeg', '.gif', '.ico', '.pdf', '.zip', '.gz', '.tar', '.woff',
          '.woff2', '.ttf', '.mp4', '.webm', '.so', '.pyc')

SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.venv', 'dist', 'build', '.pytest_cache'}


def load_inventory(path):
    """`{name: neutral}` read from the private inventory, validated, and nothing else.

    Three collisions make the map non-idempotent and are refused here rather than discovered in a built
    tree: an alias that contains its own name (one entry is enough for that one - a single-entry map
    would otherwise pass the cross-check below and only the later check would refuse the build), an
    alias that contains another entry's name, and a name that contains an alias. Either one means a
    rewritten file changes again on a second build, and a mapping whose second application differs from
    its first is not deterministic - it is a build that answers differently on different days.
    """
    try:
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise SystemExit("no export inventory at %s: a build with nothing to check for publishes "
                         "everything (%s)" % (path, exc))
    except ValueError as exc:
        raise SystemExit("the export inventory is not JSON: %s (%s)" % (path, exc))
    mapping = {}
    for row in data.get("names") or []:
        name = (row.get("name") or "").strip()
        neutral = (row.get("neutral") or "").strip()
        if not name or not neutral:
            raise SystemExit("the export inventory has a row without a name or without its neutral "
                             "alias: %r" % (row,))
        if name in mapping and mapping[name] != neutral:
            raise SystemExit("the export inventory maps one name twice: two aliases for one private "
                             "word, and the rewrite would not be deterministic")
        mapping[name] = neutral
    for name, neutral in sorted(mapping.items()):
        if name in neutral:
            raise SystemExit("an alias contains its own name: the second build would rewrite its own "
                             "output, so the map is refused")
        for other in sorted(mapping):
            if other == name:
                continue
            if other in neutral:
                raise SystemExit("an alias contains another entry's name: a rewritten file would change "
                                 "again on the next build, so the map is refused")
            if neutral and neutral in other:
                raise SystemExit("a name contains another entry's alias: the map would rewrite its own "
                                 "output, so it is refused")
    return mapping


def ordered(mapping):
    """Longest first, then alphabetical: a shorter word never eats part of a longer one, and two
    inventories that differ only in row order produce byte-identical trees."""
    return sorted(mapping.items(), key=lambda pair: (-len(pair[0]), pair[0]))


def walk(root):
    """Every regular file under the built tree, as `(path, rel)`, in a stable order."""
    for here, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        base = os.path.relpath(here, root)
        base = "" if base == "." else base.replace(os.sep, "/") + "/"
        for name in sorted(names):
            yield os.path.join(here, name), base + name


def skipped_directories(root):
    """Every skip-list directory in the tree that is not empty, as `(rel, entry count)`, in a stable
    order. `walk` prunes them by design, so a directory like it in the built tree is one the copy
    brought in: whatever it holds is unread to the rewrite and to the check alike."""
    debris = []
    for here, dirs, _names in os.walk(root):
        for name in sorted(dirs):
            if name not in SKIP_DIRS:
                continue
            path = os.path.join(here, name)
            with os.scandir(path) as entries:
                count = sum(1 for _entry in entries)
            if count:
                debris.append((os.path.relpath(path, root).replace(os.sep, "/"), count))
    return debris


def read_text(path, replace):
    """The file's text, or `None` when it cannot be read. `replace` keeps the bytes the check owes."""
    try:
        with io.open(path, encoding="utf-8", errors="replace" if replace else "strict") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError):
        return None


def scrub(root, pairs):
    """Rewrite every inventory word to its neutral alias in the tree's text files. Not a gate: what it
    cannot rewrite it leaves for `check`, which refuses. Returns nothing; prints the aggregate."""
    changed = 0
    substitutions = 0
    unreadable = []
    for path, rel in walk(root):
        if os.path.splitext(path)[1] not in TEXT:
            continue
        body = read_text(path, replace=False)
        if body is None:
            # Strictly undecodable: the bytes carry no readable position this rewrite may touch. If a
            # private word still sits inside it, the check reads it with `replace` and refuses the
            # build - this tool's one job is to make that refusal rare, not to paper over it.
            try:
                with io.open(path, "rb") as handle:
                    raw = handle.read()
            except OSError:
                continue
            if any(name.encode("utf-8") in raw for name, _alias in pairs):
                unreadable.append(rel)
            continue
        fresh = body
        hit = 0
        for name, neutral in pairs:
            count = fresh.count(name)
            if count:
                hit += count
                fresh = fresh.replace(name, neutral)
        if hit:
            with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(fresh)
            changed += 1
            substitutions += hit
    print("   private names neutralised: %d file(s), %d occurrence(s)" % (changed, substitutions))
    if unreadable:
        print("   files carrying a private name that this tool cannot rewrite: %d "
              "(the check refuses them)" % len(unreadable))
    return 0


def check(root, pairs):
    """Fail closed: every file the audit would read, and every path in the tree's shape.

    Exit 1 if an inventory word survives - as file text, or as a file name, because a tree that carries
    its author's private word in a directory name publishes it just as loudly. Reads with
    `errors="replace"` on purpose: a byte the scrub could not decode is not a licence to skip the file,
    it is the file most likely to need a refuse. Exit 1 also for a skip-list directory the tree carries
    with a file in it: the copy step must never bring one in, and if it does, whatever it holds is
    unread to both the rewrite and this check.
    """
    names = [name for name, _alias in pairs]
    files_checked = 0
    files_hit = 0
    hits = 0
    path_hits = 0
    for path, rel in walk(root):
        if os.path.splitext(path)[1] in BINARY:
            continue
        for part in rel.split("/"):
            if any(name in part for name in names):
                path_hits += 1
                break
        files_checked += 1
        text = read_text(path, replace=True)
        if text is None:
            hits += 1                       # unreadable where the audit would have read one: refuse
            files_hit += 1
            continue
        found = sum(text.count(name) for name in names)
        if found:
            hits += found
            files_hit += 1
    print("   private names checked for: %d, files read: %d" % (len(names), files_checked))
    if path_hits or hits or files_hit:
        print("   PRIVATE NAME IN THE BUILT TREE (blocking): %d path(s), %d file(s), %d occurrence(s)"
              % (path_hits, files_hit, hits))
    debris = skipped_directories(root)
    for rel, count in debris[:10]:
        print("   BUILD DEBRIS THIS CHECK DOES NOT READ (blocking): %s, %d entr%s"
              % (rel, count, "y" if count == 1 else "ies"))
    if path_hits or hits or files_hit or debris:
        if debris:
            print("   a directory the copy brought in and the rewrite skips is a room this build cannot "
                  "check: the copy step must skip it (make-rig.sh's SKIP_DIRS)")
        return 1
    print("   private names: nothing survived")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("scrub", "check"))
    parser.add_argument("root", help="the built export tree")
    parser.add_argument("--inventory", required=True,
                        help="the private inventory (docs/rig/export-private.json), never in the export")
    args = parser.parse_args()
    mapping = load_inventory(args.inventory)
    pairs = ordered(mapping)
    if not pairs:
        print("   export inventory: no project of this installation's own; nothing to neutralise and "
              "nothing to look for")
        return 0
    root = os.path.abspath(args.root)
    if args.command == "scrub":
        return scrub(root, pairs)
    return check(root, pairs)


if __name__ == "__main__":
    sys.exit(main())