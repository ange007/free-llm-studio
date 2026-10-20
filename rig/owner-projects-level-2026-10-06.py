#!/usr/bin/env python3
"""Record `auto-review` for the owner's two library projects BEFORE rig-autodispatch starts treating an unlisted project as `off`.

The owner works only on vicus, kontrl, libs/@foundation, libs/php-foundation and components/pie-js. Until now a project nobody
listed was started by rig-autodispatch like any other, which gave components/poster-gen 8 rooms nobody asked for (measured 2026-10-06).
rig-autodispatch now opens no room in a project that is not LISTED in the store (`settings.dispatch_level`); a room someone starts by
hand anywhere behaves as before. The live store /var/lib/rig/settings.json already lists components/pie-js, kontrl, vicus (auto-merge)
and components/poster-gen (off), but libs/@foundation and libs/php-foundation have no entry. `settings.write` skips a value equal to the
default (`auto-review`), so a panel click cannot list them: this writes the two
entries directly, in the store's own shape (a bare level string).

    python3 owner-projects-level-2026-10-06.py            dry run: says what it would write, writes nothing
    python3 owner-projects-level-2026-10-06.py --apply    write (atomic replace, a .bak-owner-projects-level-2026-10-06 beside it)
    --store FILE                                          another store (tests)

Idempotent: a project that already has an entry (any level, any shape) is left exactly as it is; a second run says so and writes
nothing. ORDER: run it BEFORE the new rig-autodispatch is copied to the host,
otherwise the two libraries are `off` for the minutes in between. Rollback: copy the .bak back, or delete the two entries (they
then stop being dispatched to).
"""
import argparse
import json
import os
import shutil
import sys

sys.path.append("/usr/local/lib/free-llm")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks", "rig-core"))
import rigcore.common.settings as settings  # noqa: E402

STORE = "/var/lib/rig/settings.json"
BAK = ".bak-owner-projects-level-2026-10-06"
KEEP = ("libs/@foundation", "libs/php-foundation")             # no entry today: they ran on the default
LEVEL = "auto-review"
OWNER = ("components/pie-js", "kontrl", "vicus")               # already listed: only reported


def plan(store):
    """`(writes, notes)`: the projects to add as `{project: level}`, and one line per project for the person reading."""
    projects = store.get("projects") if isinstance(store.get("projects"), dict) else {}
    writes, notes = {}, []
    for project in KEEP:
        if project in projects:
            notes.append("%s: already listed (%s) - left as it is" % (project, json.dumps(projects[project], ensure_ascii=False)))
        else:
            writes[project] = LEVEL
            notes.append("%s: no entry - will record %s" % (project, LEVEL))
    for project in OWNER:
        notes.append("%s: %s" % (project, ("listed (%s)" % json.dumps(projects[project], ensure_ascii=False)) if project in projects
                                 else "NOT LISTED - it will not be dispatched to; add it on the projects page"))
    return writes, notes


def main(argv=None):
    ask = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ask.add_argument("--apply", action="store_true")
    ask.add_argument("--store", default=STORE)
    args = ask.parse_args(argv)
    try:
        with open(args.store, encoding="utf-8") as handle:
            store = json.load(handle)
    except FileNotFoundError:
        store = {}
    except (OSError, ValueError) as error:
        print("cannot read %s: %s - nothing written" % (args.store, error))
        return 1
    if not isinstance(store, dict):
        print("%s is not a settings object - nothing written" % args.store)
        return 1
    writes, notes = plan(store)
    print("\n".join(notes))
    if not writes:
        print("already installed")
        return 0
    if not args.apply:
        print("dry run: would write %s (use --apply)" % ", ".join(sorted(writes)))
        return 0
    if os.path.exists(args.store) and not os.path.exists(args.store + BAK):
        shutil.copy2(args.store, args.store + BAK)
    settings.STORE = args.store                                # the settings API is the one writer of the store
    done = [project for project, level in sorted(writes.items()) if settings.list_project(project, level, "owner-install")]
    print("written: %s" % ", ".join(done))
    return 0


if __name__ == "__main__":
    sys.exit(main())
