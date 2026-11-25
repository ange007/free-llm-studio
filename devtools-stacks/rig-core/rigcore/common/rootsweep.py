"""`rigcore.common.rootsweep` - what has piled up in the projects root that is not a project (audit 2026-11-25, rule 5). Host-safe: standard library, git through `treekeep`.

The projects root (`/opt/data/projects`) held `.agent-trees/` (six stale shot directories), `.salvage/` and `test_setup/`. `sweep_root(root, min_age_days)` lists, with age:

- the entries of `.agent-trees/` and `.salvage/` (the rig's own scratch and backup places) whose newest change is older than `min_age_days`;
- unknown root items: a plain file, or a directory that is not a git repository, not a container (`projectlist.CONTAINERS`) and not the sandbox's `project`
  (a dot-name is the rig's, never unknown).

Report only. `remove_stale` deletes, and only entries of `.agent-trees/` and `.salvage/` (never an unknown root item: a person looks at those), only when the
registry setting `projects.litter_delete` is on (default off), and never a tree that holds work (`treekeep.holds_work`: a change or an untracked file that
is not generated). Names and ages are printed, never file content.

    python3 -m rigcore.common.rootsweep [--root DIR] [--min-age-days N] [--apply]       (--apply deletes only when the setting is on)
"""
import os
import shutil
import sys
import time

import rigcore.common.projectlist as _projectlist
import rigcore.common.treekeep as _treekeep

SCRATCH_PLACES = (".agent-trees", ".salvage")     # the rig's scratch / backup places in the projects root: their entries age out
SKIP_NAMES = ("project",)                         # the sandbox image's per-conversation space (`git.PROJECT_SKIP`)
WALK_CAP = 20000                                  # entries read to find an entry's newest change; past it the entry's own mtime stands (never a long walk)


def newest_change(path, now=None):
    """Epoch seconds of the newest change inside `path` (a file: its own), links not followed; the directory's own mtime when the walk hits `WALK_CAP`."""
    try:
        newest = os.lstat(path).st_mtime
    except OSError:
        return float(now or time.time())
    if not os.path.isdir(path) or os.path.islink(path):
        return newest
    seen = 0
    for here, dirs, files in os.walk(path):
        for name in dirs + files:
            seen += 1
            if seen > WALK_CAP:
                return newest
            try:
                newest = max(newest, os.lstat(os.path.join(here, name)).st_mtime)
            except OSError:
                continue
    return newest


def stale_entry_row(root, kind, relative, now):
    path = os.path.join(root, relative)
    changed = newest_change(path, now)
    return {"kind": kind, "path": relative, "age_days": round(max(0.0, now - changed) / 86400.0, 1), "dir": os.path.isdir(path) and not os.path.islink(path)}


def _is_unknown(root, name):
    """A root item that is not a project: not a dot-name, not a container, not the sandbox's space, and a file or a directory with no `.git`."""
    if _projectlist.is_project_name(name) is False or name in _projectlist.CONTAINERS or name in SKIP_NAMES:
        return False
    path = os.path.join(root, name)
    return os.path.islink(path) or not os.path.isdir(path) or not os.path.exists(os.path.join(path, ".git"))


def sweep_root(root, min_age_days, now=None):
    """The stale entries of the projects `root`, oldest first: dicts `{kind: scratch|unknown, path, age_days, dir}`. Scratch entries younger than `min_age_days`
    are left out; unknown root items are listed at any age (they are not meant to be there). Reads names and times only."""
    now = float(now if now is not None else time.time())
    out = []
    for place in SCRATCH_PLACES:
        try:
            names = sorted(os.listdir(os.path.join(root, place)))
        except OSError:
            continue
        for name in names:
            item = stale_entry_row(root, "scratch", "%s/%s" % (place, name), now)
            if item["age_days"] >= float(min_age_days):
                out.append(item)
    try:
        top = sorted(os.listdir(root))
    except OSError:
        top = []
    for name in top:
        if _is_unknown(root, name):
            out.append(stale_entry_row(root, "unknown", name, now))
    return sorted(out, key=lambda item: -item["age_days"])


def remove_stale(root, entries, enabled):
    """(removed, kept): the `scratch` entries of `entries` deleted when `enabled` (the setting `projects.litter_delete`), else nothing. `kept` is `(path, why)`:
    an unknown root item, a tree that holds work, a disabled setting. A symlink is unlinked, never followed."""
    removed, kept = [], []
    for item in entries:
        path = os.path.join(root, item["path"])
        if item["kind"] != "scratch":
            kept.append((item["path"], "unknown item: a person decides"))
        elif not enabled:
            kept.append((item["path"], "projects.litter_delete is off"))
        elif not os.path.isdir(path) or os.path.islink(path):
            kept.append((item["path"], "a file or link (a saved archive or patch is work): a person decides"))
        elif os.path.exists(os.path.join(path, ".git")):
            kept.append((item["path"], "a git tree (unpushed commits are not read): a person decides"))
        elif _treekeep.holds_work(path):
            kept.append((item["path"], "holds work"))
        else:
            try:
                shutil.rmtree(path)
                removed.append(item["path"])
            except OSError as exc:
                kept.append((item["path"], "could not remove: %s" % exc.__class__.__name__))
    return removed, kept


def rootsweep_main(argv=None):
    """The command line: lists, and with `--apply` deletes when the setting says so. Exit 0."""
    import argparse
    import rigcore.common.config as _config
    import rigcore.common.settings as _settings
    parser = argparse.ArgumentParser(prog="rootsweep", description="List (and, when projects.litter_delete is on, remove) stale entries of the projects root")
    parser.add_argument("--root", default=_config.CANVAS_PROJECT_ROOT)
    parser.add_argument("--min-age-days", type=float, default=None, help="default: the setting projects.litter_min_age_days")
    parser.add_argument("--apply", action="store_true", help="delete the stale scratch entries - only when projects.litter_delete is on")
    args = parser.parse_args(argv)
    days = args.min_age_days if args.min_age_days is not None else _settings.get("projects.litter_min_age_days")
    entries = sweep_root(args.root, days)
    print("projects root %s: %d stale or unknown entr%s (scratch older than %s days)" % (args.root, len(entries), "y" if len(entries) == 1 else "ies", days))
    for item in entries:
        print("  %-8s %6.1f d  %s%s" % (item["kind"], item["age_days"], item["path"], "/" if item["dir"] else ""))
    if args.apply:
        removed, kept = remove_stale(args.root, entries, bool(_settings.get("projects.litter_delete")))
        for path in removed:
            print("  removed  %s" % path)
        for path, why in kept:
            print("  kept     %s (%s)" % (path, why))
    return 0


if __name__ == "__main__":
    sys.exit(rootsweep_main())
