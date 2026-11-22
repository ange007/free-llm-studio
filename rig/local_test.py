#!/usr/bin/env python3
"""rig/local_test.py - the Python half of rig/local-test: runs INSIDE the capped systemd scope, in the snapshot worktree.

  local_test.py <slot> <sha> <worktree> <log> <args...>

It reuses rig/pt.py (the CT 109 half of rig/slot-test) as a library, so a local run selects, runs and reports like a server run:
parse_args, run_affected (testmon baseline), run_pytest, report (failures not in the baseline). What it changes is the caps: fewer
workers, a pytest-timeout per test, one overall deadline that every pytest process shares, no seats (rig/local-test holds one lock).
"""
import importlib.util
import os
import re
import sys
import time

HOME = os.path.expanduser("~")
CACHE = os.environ.get("RIG_LOCAL_CACHE", os.path.join(HOME, ".cache", "rig-local-test"))
PER_TEST = 300
# mode -> (workers, overall seconds, traceback style)
LIMITS = {"narrow": (1, 900, "--tb=short"), "affected": (2, 1800, "--tb=short"), "full": (2, 2700, "--tb=no")}


def load_pt(worktree):
    """rig/pt.py of the tested tree, paths pointed at the laptop (it reads them from the environment at import)."""
    os.environ.setdefault("RIG_TEST_PY", os.path.join(CACHE, "venv", "bin", "python"))
    os.environ.setdefault("RIG_TEST_BASES", os.path.join(CACHE, "bases"))
    os.environ.setdefault("RIG_TEST_TMPROOT", os.path.join(CACHE, "tmp"))
    os.environ.setdefault("RIG_TEST_RAC", os.path.join(CACHE, "no-such-rac.out"))
    os.environ["RIG_TEST_REPO"] = os.popen("git -C %s rev-parse --path-format=absolute --git-common-dir" % worktree).read().strip()
    spec = importlib.util.spec_from_file_location("rig_pt", os.path.join(worktree, "rig", "pt.py"))
    pt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pt)
    return pt


def workers_of(pargs, default):
    """The tool owns -n: `--workers N` (at most 2) or the mode's default; a pytest -n / --numprocesses / -p xdist in the args is dropped."""
    out, n, skip = [], default, False
    for i, a in enumerate(pargs):
        if skip:
            skip = False
        elif a == "--workers" and i + 1 < len(pargs):
            n, skip = min(2, max(1, int(pargs[i + 1]))), True
        elif a in ("-n", "--numprocesses", "--dist"):
            skip = True
        elif re.fullmatch(r"-n\d+|-n=\S+|--numprocesses=\S+|--dist=\S+", a):
            pass
        else:
            out.append(a)
    return out, n


def cgroup_peak_mb():
    try:
        rel = [l[3:].strip() for l in open("/proc/self/cgroup") if l.startswith("0::")][0]
        return int(open("/sys/fs/cgroup%s/memory.peak" % rel).read()) // 1048576
    except (OSError, IndexError, ValueError):
        return None


# what CT 109 has and this laptop has not: a failure whose traceback names one of these is the host's, not the change's
SERVER_ONLY = (("/mnt/mega", "needs the MEGA mount (/mnt/mega)"), ("/var/lib/litellm-reload", "needs /var/lib/litellm-reload (host state)"),
               ("merge-tree', '--write-tree", "needs git >= 2.38 (CT 109 has 2.47; `git merge-tree --write-tree`)"),
               ("merge-tree: usage", "needs git >= 2.38 (CT 109 has 2.47; `git merge-tree --write-tree`)"), ("unknown rev --write-tree", "needs git >= 2.38 (CT 109 has 2.47; `git merge-tree --write-tree`)"),
               ("docker", "needs docker"), ("systemctl", "needs the host's systemd units"))


def server_only_note(log):
    """After the report: the failed tests whose traceback names something only CT 109 has, as `skipped: needs ...` (not skipped by pytest: they
    ran and failed here). Confirm any red test on CT 109 (rig/slot-test) before acting on it."""
    try:
        text = open(log, encoding="utf-8", errors="replace").read()
    except OSError:
        return
    m = re.search(r"= FAILURES =(.*?)(?=short test summary|\Z)", text, re.S)
    if not m:
        return
    hits = {}
    parts = re.split(r"\n_{3,} (.+?) _{3,}\n", "\n" + m.group(1))
    for name, body in zip(parts[1::2], parts[2::2]):
        for needle, why in SERVER_ONLY:
            if needle in body:
                hits.setdefault(why, []).append(name)
                break
    if hits:
        print("--- skipped: needs the server (failed here for something only CT 109 has; re-run these with rig/slot-test):")
        for why, names in hits.items():
            print("    %s: %d (%s%s)" % (why, len(names), ", ".join(names[:4]), ", ..." if len(names) > 4 else ""))


def main(argv):
    slot, sha, d, log = argv[:4]
    args = argv[4:]
    pt = load_pt(d)
    try:
        mode, pargs = pt.parse_args(args)
    except ValueError as e:
        print("usage: rig/local-test <slot> " + str(e))
        return 2
    if mode not in LIMITS:
        print("rig/local-test: %s is server only (rig/slot-test)" % mode)
        return 2
    pargs, n = workers_of(pargs, LIMITS[mode][0])
    n_workers, overall, tb = LIMITS[mode]
    pt.SEATS[mode] = ([], n, overall, tb)
    deadline = time.time() + overall
    orig_cmd, orig_pytest = pt.run_cmd, pt.run_pytest

    def run_cmd(cmd, d_, mode_, log_, timeout=None, env_extra=None):
        left = deadline - time.time()
        if left <= 1:
            return 124
        return orig_cmd(cmd, d_, mode_, log_, min(timeout or left, left), env_extra)

    def run_pytest(d_, mode_, pytest_args, log_, **kw):
        return orig_pytest(d_, mode_, list(pytest_args) + ["--timeout=%d" % PER_TEST], log_, **kw)

    pt.run_cmd, pt.run_pytest = run_cmd, run_pytest
    print("local run [%s]: %s, -n %d, %ds overall, %ds per test" % (slot, mode, n, overall, PER_TEST), flush=True)
    t0 = time.time()
    if os.path.exists(log):
        os.unlink(log)
    if mode == "affected":
        rc = pt.run_affected(d, sha, pargs, log)
    elif mode == "full":
        rc = pt.run_full(d, mode, pargs, log, testmon=False)
    else:
        rc = pt.run_pytest(d, mode, pargs, log)
    pt.report(mode, d, log, rc, t0)
    server_only_note(log)
    peak = cgroup_peak_mb()
    if peak is not None:   # the scope's own high-water mark (it includes file cache), for a run too short for the watchdog's samples
        print("cgroup memory.peak: %d MB (with file cache)" % peak, flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
