"""Four facts of `rig-overseer`'s digest, stated the way they are. Installed to `/usr/local/lib/free-llm/overseer_facts.py`
beside the script.

rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults. Ten of the twenty drafts
triaged on 2026-10-18 were a person's verification spent on a digest line that read as a contradiction while being true.
Each function here prints one of those facts so it cannot be misread, and none of them reads a clock or a network: the
caller hands in what the files said.

1. `split_lane_rows` - a spend-log row keyed by a lane alias (`reasoning`, `code`, ...) is a call that never routed, so it
   exists only as a failure; it is not a deployment and must not be ranked as one.
2. `fault_line` - `client_faults.day` is the rolling `windows.slow_hours`; `.window` is the widest fast step, whose width
   health.json states as `client_faults.window_minutes` (an older file does not, and the line then says so).
3. `task_commits` - what happened to task files, counted from git over every repo that has `docs/TASKS`, not from mtimes
   (a checkout or a MEGA sync rewrites every mtime it touches, and a room's file lives in its own project's tree).
4. `lane_tail` - lanes whose head and params are identical are probed once; say "probed once for ..." instead of printing
   the guard's "not re-probed" as if a probe were missing.
"""
import os
import re
import subprocess
import time

try:                                                   # beside rigcore on a host; a bare copy of this file still counts from HEAD
    import rigcore.common.taskfile as _taskfile
except ImportError:                                    # pragma: no cover
    _taskfile = None


def _is_task_project(path):
    """`taskfile.is_task_project`: a `docs/TASKS` folder, or the task store's ref while the copy is missing."""
    return _taskfile.is_task_project(path) if _taskfile else os.path.isdir(os.path.join(path, "docs", "TASKS"))


def _history_rev(path):
    """`taskfile.history_rev`: HEAD until the project's history is read from the task store."""
    return _taskfile.history_rev(path, "HEAD") if _taskfile else "HEAD"


def lane_names(guard):
    """Every name a lane goes by in guard.json: its verdict rows, its floors, the lanes it calls usable or recommended."""
    names = set((guard.get("lanes") or {}).keys()) | set((guard.get("floors") or {}).keys())
    names |= set(guard.get("usable_lanes") or [])
    if guard.get("recommended_lane"):
        names.add(guard["recommended_lane"])
    return {str(name) for name in names}


def split_lane_rows(models, lanes):
    """(deployments, aliases): `models` ({name: row}) split by whether the name is a lane alias."""
    deployments = {name: row for name, row in models.items() if name not in lanes}
    return deployments, {name: row for name, row in models.items() if name in lanes}


def alias_failure_line(aliases):
    """One line for the calls that failed before any deployment answered, or "" when there are none."""
    failed = sum(int((row or {}).get("failed") or 0) for row in aliases.values())
    requests = sum(int((row or {}).get("requests") or 0) for row in aliases.values())
    if not aliases or not requests:
        return ""
    names = ", ".join("%s %d" % (name, int((aliases[name] or {}).get("requests") or 0))
                      for name in sorted(aliases, key=lambda n: -int((aliases[n] or {}).get("requests") or 0)))
    return "failed before a deployment answered: %d (%d req filed under a lane alias: %s)" % (failed, requests, names)


def fault_line(faults, windows):
    """The proxy's own client-fault counts with the windows they really cover."""
    day_h = (windows or {}).get("slow_hours")
    minutes = (faults or {}).get("window_minutes")
    if minutes:
        window = "in the last %s min" % minutes
    else:
        window = "in the fast window (its width is not in this health.json)"
    return ("FAULTS THAT NEVER LEFT THE PROXY: %s in the last %s h, %s %s - two different windows, the shorter one is "
            "inside the longer"
            % ((faults or {}).get("day"), day_h if day_h else "24", (faults or {}).get("window"), window))


def probe_groups(lanes):
    """{probing lane: [lanes it answered for]} from the `answered_by` marks model-guard writes."""
    groups = {}
    for name, row in (lanes or {}).items():
        source = (row or {}).get("answered_by")
        if source and source != name:
            groups.setdefault(str(source), []).append(name)
    return {source: sorted(names) for source, names in groups.items()}


_INHERITED = re.compile(r"^same head\+params as \S+ - not re-probed(?: this lap)?: ?")


def lane_tail(name, row, groups):
    """What a LANES row says after the verdict, seconds and served model."""
    detail = str((row or {}).get("detail") or "")
    source = (row or {}).get("answered_by")
    if source and source != name:
        return "answered by %s's probe (same request, asked once)" % source
    if name in groups:
        return "probed once for %s (same request)%s" % (", ".join([name] + groups[name]), (": " + detail) if detail else "")
    return _INHERITED.sub("", detail)


def task_repos(rig_root, projects_root):
    """[(name, path)]: the rig repo and every project checkout with a `docs/TASKS` (one level, or two for a grouping directory)."""
    found, seen = [], set()

    def add(path, name):
        real = os.path.realpath(path)
        if real in seen or not os.path.isdir(os.path.join(path, ".git")) or not _is_task_project(path):
            return False
        seen.add(real)
        found.append((name, path))
        return True

    add(rig_root, os.path.basename(os.path.normpath(rig_root)))
    try:
        top = sorted(os.listdir(projects_root))
    except OSError:
        top = []
    for name in top:
        if name.startswith("."):
            continue
        path = os.path.join(projects_root, name)
        if not os.path.isdir(path) or add(path, name):
            continue
        if os.path.isdir(os.path.join(path, ".git")):
            continue
        try:
            inner = sorted(os.listdir(path))
        except OSError:
            continue
        for sub in inner:
            if not sub.startswith("."):
                add(os.path.join(path, sub), "%s/%s" % (name, sub))
    return found


def task_commits(repos, since):
    """{name: {"commits", "drafted", "queued", "closed", "rejected"}} for the repos with any commit to docs/TASKS since the
    epoch second `since`. Counted from the HEAD of each checkout - or from the task store (`refs/rig/tasks`) once the project's history is read
    from it (`taskfile.history_rev`); a file is counted once however often it was touched."""
    stamp = time.strftime("%Y-%m-%d %H:%M:%S +0000", time.gmtime(since))
    out = {}
    for name, path in repos:
        rev = _history_rev(path)
        try:
            done = subprocess.run(["git", "-c", "safe.directory=" + path, "-C", path, "log", "--since=" + stamp,
                                   "--name-status", "--format=@%H", rev, "--", "docs/TASKS"],
                                  capture_output=True, text=True, timeout=60)
        except Exception:                                           # noqa: BLE001 - a repo that will not answer is a gap, not a crash
            continue
        if done.returncode != 0:
            continue
        row = {"commits": 0, "drafted": 0, "queued": 0, "closed": 0, "rejected": 0}
        seen = set()
        for line in done.stdout.splitlines():
            if line.startswith("@"):
                row["commits"] += 1
                continue
            cells = line.split("\t")
            if len(cells) < 2 or cells[0][:1] not in ("A", "R", "C"):
                continue
            target = cells[-1]
            if not target.endswith(".md") or target in seen or "/BACKLOG" in target or target.endswith("README.md"):
                continue
            rel = target[len("docs/TASKS/"):] if target.startswith("docs/TASKS/") else ""
            if not rel:
                continue
            seen.add(target)
            if rel.startswith("proposed/"):
                row["drafted"] += 1
            elif rel.startswith("done/"):
                row["closed"] += 1
            elif rel.startswith("rejected/"):
                row["rejected"] += 1
            elif "/" not in rel:
                row["queued"] += 1
        if row["commits"]:
            out[name] = row
    return out


def task_commit_lines(counts, repos_read, window_hours):
    lines = ["TASK FILE COMMITS IN THE LAST %d h (git log over docs/TASKS at the HEAD of %d repo(s); a room's task file "
             "lives in its own project's tree, so this is not the rig repo alone)" % (window_hours, repos_read)]
    for name in sorted(counts):
        row = counts[name]
        lines.append("  %-28s %2d commit(s): %d drafted, %d queued, %d closed, %d rejected"
                     % (name[:28], row["commits"], row["drafted"], row["queued"], row["closed"], row["rejected"]))
    if not counts:
        lines.append("  none")
    return lines
