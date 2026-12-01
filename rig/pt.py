#!/usr/bin/env python3
"""/root/pt.py (called through /root/pt.sh) - the CT 109 half of rig/slot-test: one test run for an agent, no copies.

  pt.sh --known <sha>                       prints HAVE|MISSING for <sha>, then the commits the repo already holds (bundle bases)
  pt.sh <slot> <sha> <bundle|nobundle> <args...>
        bundle: a git bundle of <sha> is on stdin, fetched into the shared repo first.
        args:   --affected [pytest args]   testmon selection against the installed baseline (+ the static rule for blind files)
                --full [pytest args]       the whole suite (the single full seat)
                --full --coverage          the same, measured (coverage 7.x of the venv, subprocesses too); prints total, per area, the delta
                                           against the newest <sha>.coverage.json in the baselines directory and the files that dropped, then stores its own
                --baseline                 operator: full suite WITH testmon on <sha>; keeps the testmon database for --affected
                --tier3 [files]            the panel's browser tests (tests/tier3, headless Chromium), one worker, one browser
                --panel-smoke              this tree's rig/panel-smoke against the LIVE panel (read-only), run from this host
                anything else              a narrow run: the pytest args as given
  pt.sh --gc [hours]                       remove slots idle for N hours (default 24), old baselines, unreferenced objects

One shared bare repository (/srv/rig-test.git); a slot is `git worktree add --detach` of it (shared objects, reused by name);
one virtualenv (/root/rig-test-venv). Seats and timeouts as before: full/baseline one seat, narrow/affected two seats, -n 2.
"""
import fcntl
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time

REPO = os.environ.get("RIG_TEST_REPO", "/srv/rig-test.git")
SLOTS = os.environ.get("RIG_TEST_SLOTS", "/var/lib/rig-slots")
BASES = os.environ.get("RIG_TEST_BASES", "/var/lib/rig-test-base")
TMPROOT = os.environ.get("RIG_TEST_TMPROOT", "/var/lib/rig-test-tmp")
PY = os.environ.get("RIG_TEST_PY", "/root/rig-test-venv/bin/python")
RAC = os.environ.get("RIG_TEST_RAC", "/root/suite-rac.out")
CHECKOUT = os.environ.get("RIG_TEST_CHECKOUT", "/mnt/mega/free-llm-studio")
RUN = os.environ.get("RIG_TEST_RUN", "/run")
KEEP_BASES = 3
CAP_WAIT = 90         # seconds a run waits for the memory cap of its cgroup (see await_cap)
CHUNK_MODULES = 100   # test modules per pytest process when a baseline is built (-n 2, coverage on)
CHUNK_FULL = 150      # and when a --full run has to fall back to chunks (-n 3)
WHOLE_SHARE = 0.6     # of the time a full run has, what the whole-suite process may take before the chunks take over
SKIP_WHOLE_LOAD = 1.5  # 1-minute load per usable CPU from which a full run does not try the whole-suite process: it would be cut at WHOLE_SHARE and the chunks start late
PANEL_URL = os.environ.get("RIG_PANEL_URL", "https://127.0.0.1:8100")   # the live panel's TLS listener, as seen from this host
TIER3_NOTE = ("tier 3 (the panel's browser tests, tests/tier3): NOT RUN by this mode - a whole tier 3 is ~260 browser tests, ~10 min on one "
              "worker, nearly twice this run. A change to the panel's pages (review-panel/, rigcore/panel/) is proven with "
              "`rig/slot-test <slot> --tier3 [files]`, and after the ship with `rig/slot-test <slot> --panel-smoke`.")
WORKER_RSS_LIMIT_MB = 1000   # a worker of a whole-suite run peaks at ~400 MB; past this the run says so (tests/suitehealth.py)

# mode -> (seat lock names, xdist workers, timeout seconds, traceback style)
SEATS = {
    # 2026-11-22: 1500/1800 s did not finish at load ~25 (four full runs: the whole process cut at ~899 s, chunk 3 at the cap, chunks 4-7 never ran)
    "full": (["suite-seat-1"], 3, 3000, "--tb=no"),   # one whole-suite process (60% of it) and, if that dies, the chunks in the rest; under load the chunks only
    "baseline": (["suite-seat-1"], 2, 3600, "--tb=no"),   # testmon workers are ~1.4 GB each: three do not fit the 4.8 GB test cap
    "narrow": (["pt-seat-1", "pt-seat-2"], 2, 600, "--tb=short"),
    "affected": (["pt-seat-1", "pt-seat-2"], 2, 600, "--tb=short"),
    # browser tests: ONE worker = one pytest process = one Chromium, inside the same test cap
    "tier3": (["pt-seat-1", "pt-seat-2"], 1, 1500, "--tb=short"),
    "smoke": (["pt-seat-1", "pt-seat-2"], 1, 300, "--tb=short"),   # no pytest here: only the seat and the timeout are used
}
# basenames too common to mean "this file" when a test mentions them
# A test module that reads every source file of the tree (a names-once check, a ratchet over all writes) depends on files testmon never
# links to it, so `--affected` runs it whole whenever a source file changed. 2026-11-02: two such failures reached a ship unseen.
SCANS_MARK = "# slot-test: reads every source file"
GENERIC_NAMES = {"README.md", "__init__.py", "log.md", "AGENTS.md", "CLAUDE.md", "conftest.py", "models.md", "providers.md", "setup.md"}
# Suites a normal run never discovers: they are run by name, with the arguments only their caller knows
# (the two-version gate's immutable pair of commit SHAs), and a discovery run - full, baseline, affected -
# that collected them would fail for a missing argument rather than for the change it was asked about.
# See tests/two-version/conftest.py, and its own refusal when it is named without the pair.
RELEASE_ONLY_DIRS = ("tests/two-version", "tests/mutation")


# ---------------------------------------------------------------- pure parts (tests/test_slot_test.py)

def parse_args(args):
    """args after <slot> <sha> <bundle> -> (mode, pytest args). No args is an error: the full suite is asked for by name."""
    args = list(args)
    if not args:
        raise ValueError("give test files, --affected or --full")
    for flag, mode in (("--affected", "affected"), ("--full", "full"), ("--baseline", "baseline"), ("--tier3", "tier3"),
                       ("--panel-smoke", "smoke")):
        if flag in args:
            args.remove(flag)
            return mode, args
    return "narrow", args


def tier3_args(pargs):
    """The pytest args of a tier 3 run: the files given, or the directory tests/tier3 when none is named (a bare `-k x` selects inside
    it). Tier 3 has a conftest of its own that must not meet another tier's in one process (see by_dir)."""
    return list(pargs) if any(a.startswith("tests/") for a in pargs) else list(pargs) + ["tests/tier3"]


def seat_for(mode):
    """(lock names, workers, timeout, traceback flag) of a mode."""
    return SEATS[mode]


def pick_baseline(counts):
    """{sha: (changed files between it and the run's commit, commit time)} -> the sha to start from: fewest changes, then newest."""
    if not counts:
        return None
    return min(counts, key=lambda s: (counts[s][0], -counts[s][1]))


def static_modules(changed, tests):
    """Test modules that name a changed source file: {test path: [changed path it names]}.
    `changed` is {repo path: text-or-None-unneeded}; `tests` is {test path: its text}. A changed test module selects itself.
    A name counts as the full repo path, or the basename unless that is generic ('README.md')."""
    out = {}
    for path in changed:
        if path in tests:
            out.setdefault(path, []).append(path)
            continue
        needles = [path]
        base = path.rsplit("/", 1)[-1]
        if base not in GENERIC_NAMES and len(base) >= 6:
            needles.append(base)
        for tpath, text in tests.items():
            if any(n in text for n in needles):
                out.setdefault(tpath, []).append(path)
    return out


def scan_modules(changed, tests):
    """{test path: ["(reads every source file)"]} for the modules that carry SCANS_MARK, when a changed path is a source (not docs)."""
    if not any(not p.startswith("docs/") for p in changed):
        return {}
    return {t: ["(reads every source file)"] for t, text in tests.items() if SCANS_MARK in text}


def blind_files(changed, known):
    """Changed paths no test recorded as a dependency in the testmon database: testmon cannot see them (a script a test runs as
    a subprocess, a data file, a file the database has never met), so the static rule covers them. `known` is the set of paths
    the database lists."""
    return sorted(p for p in changed if p not in known)


def summary_of(text):
    """The pytest summary lines of a log (one per process: a baseline or an --affected run has several) added up:
    '377 passed, 2 skipped, 3 deselected'. 'no tests ran' when there is none."""
    total = {}
    for line in text.splitlines():
        if re.search(r"\d+ \w+.* in [\d.]+s", line):
            for n, word in re.findall(r"(\d+) (passed|failed|skipped|deselected|errors?|xfailed|xpassed)", line):
                word = "error" if word == "errors" else word
                total[word] = total.get(word, 0) + int(n)
    if not total:
        return "no tests ran"
    return ", ".join("%d %s" % (total[w], w) for w in ("passed", "failed", "error", "skipped", "deselected", "xfailed", "xpassed") if w in total)


def failures_not_in(failed, baseline):
    """Sorted failures (FAILED/ERROR lines already cut to the test id) that the baseline does not hold."""
    return sorted(set(failed) - set(baseline))


# ---------------------------------------------------------------- coverage (--full --coverage)

# the area of a repo path: first matching prefix wins; the rest is "other"
AREAS = (("rigcore", "devtools-stacks/rig-core/"), ("host-scripts", "devtools-stacks/host-scripts/"),
         ("app-host-scripts", "devtools-stacks/app-host-scripts/"), ("canvas-workspace", "devtools-stacks/canvas-workspace/"),
         ("studio-bridge", "devtools-stacks/studio-bridge/"), ("litellm", "devtools-stacks/litellm/"),
         ("rig/ tools", "rig/"), ("core/", "core/"))
# never measured: the tests themselves, hidden one-shot patch scripts, applied scripts, retired code, docs
COV_OMIT = ("*/tests/*", "*/core/tests/*", "*/test_*.py", "*/conftest.py", "*/rig/.*.py", "*/rig/applied/*", "*/attic/*", "*/docs/*",
            "*/node_modules/*", "*/__pycache__/*")
COV_KEEP = 5          # coverage records kept next to the testmon baselines
COV_DROP_PTS = 0.5    # a file "dropped" when its coverage fell by at least this many points
COV_DROP_LIST = 15


def split_coverage(args):
    """(--coverage asked, args without it). The flag goes with --full: a partial selection measures only what it ran."""
    args = list(args)
    if "--coverage" in args:
        args.remove("--coverage")
        return True, args
    return False, args


def area_of(path):
    for name, prefix in AREAS:
        if path.startswith(prefix):
            return name
    return "other"


def pct(covered, lines):
    return 100.0 * covered / lines if lines else 0.0


def cov_table(data, root):
    """`coverage json` output -> {"total": [lines, covered], "areas": {name: [lines, covered]}, "files": {repo path: [lines, covered]}}.
    Files with no statements are left out."""
    root = root.rstrip("/") + "/"
    files, areas = {}, {}
    for p, f in data.get("files", {}).items():
        s = f.get("summary", {})
        n, c = int(s.get("num_statements", 0)), int(s.get("covered_lines", 0))
        if not n:
            continue
        rel = p[len(root):] if p.startswith(root) else p
        files[rel] = [n, c]
        a = areas.setdefault(area_of(rel), [0, 0])
        a[0] += n
        a[1] += c
    return {"total": [sum(v[0] for v in files.values()), sum(v[1] for v in files.values())], "areas": areas, "files": files}


def dropped_files(now, prev, min_pts=COV_DROP_PTS, limit=COV_DROP_LIST):
    """Files in both records whose coverage fell by >= min_pts: [(path, was %, now %, missed lines more)], worst first."""
    out = []
    for p, (n, c) in now["files"].items():
        old = prev["files"].get(p)
        if not old:
            continue
        was, is_ = pct(old[1], old[0]), pct(c, n)
        if was - is_ >= min_pts:
            out.append((p, was, is_, (n - c) - (old[0] - old[1])))
    out.sort(key=lambda r: (r[1] - r[2]), reverse=True)
    return out[:limit]


def cov_summary(now, prev=None, prev_sha=None):
    """The short report of a coverage run, as lines: total, per area, and against the previous record when there is one."""
    def delta(cur, old):
        return "" if old is None else " (%+.2f)" % (pct(cur[1], cur[0]) - pct(old[1], old[0]))
    tot = now["total"]
    old_tot = prev["total"] if prev else None
    lines = ["coverage: %.2f%% of %d lines in %d files%s%s" % (
        pct(tot[1], tot[0]), tot[0], len(now["files"]), delta(tot, old_tot),
        " against %s" % prev_sha[:8] if prev else " (no earlier record: nothing to compare)")]
    for name in sorted(now["areas"], key=lambda k: -now["areas"][k][0]):
        a = now["areas"][name]
        old = prev["areas"].get(name) if prev else None
        lines.append("  %-18s %6.1f%%  %7d lines%s" % (name, pct(a[1], a[0]), a[0], delta(a, old) if old else (" (new)" if prev else "")))
    if prev:
        drops = dropped_files(now, prev)
        lines.append("files that dropped (>= %.1f points): %s" % (COV_DROP_PTS, "none" if not drops else len(drops)))
        for p, was, is_, more in drops:
            lines.append("  %-60s %5.1f%% -> %5.1f%%  (%+d missed lines)" % (p, was, is_, more))
    return lines


def cov_record(sha, now, tests, stamp):
    """What is kept per commit: /var/lib/rig-test-base/<sha>.coverage.json."""
    return {"version": 1, "sha": sha, "time": stamp, "tests": tests, "total": now["total"], "areas": now["areas"], "files": now["files"]}


# ---------------------------------------------------------------- host work

def say(*a):
    print(*a, flush=True)


def git(*args, cwd=None, check=True, inp=None):
    p = subprocess.run(["git"] + list(args), cwd=cwd, input=inp, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and p.returncode:
        raise SystemExit("git %s: %s" % (" ".join(args[:3]), p.stderr.decode("utf-8", "replace").strip()))
    return p


def repo_git(*args, check=True):
    return git("--git-dir", REPO, *args, check=check)


def have(sha):
    return repo_git("cat-file", "-e", sha + "^{commit}", check=False).returncode == 0


def sync_installed():
    """Follow the CT 109 checkout's `installed` into the shared repo (rig-ship moves it there). Cheap; a failure is not fatal."""
    if os.path.isdir(CHECKOUT):
        try:   # a host under memory pressure answers slowly: the caller can do without it
            subprocess.run(["git", "--git-dir", REPO, "fetch", "-q", CHECKOUT, "+refs/heads/installed:refs/heads/installed"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=25)
        except subprocess.TimeoutExpired:
            pass


def known(sha):
    say("HAVE" if have(sha) else "MISSING")
    sync_installed()
    refs = repo_git("for-each-ref", "--format=%(objectname)", "refs/heads/installed", "refs/slots/", check=False).stdout.decode()
    for line in refs.split():
        say(line)


class Lock:
    def __init__(self, path):
        self.fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)

    def try_(self):
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def wait(self):
        fcntl.flock(self.fd, fcntl.LOCK_EX)

    def release(self):
        fcntl.flock(self.fd, fcntl.LOCK_UN)
        os.close(self.fd)


def receive(slot, sha):
    """The bundle on stdin -> refs/slots/<slot> in the shared repo."""
    tmp = "/tmp/slot-%s.bundle" % slot
    with open(tmp, "wb") as f:
        shutil.copyfileobj(sys.stdin.buffer, f)
    lock = Lock(os.path.join(RUN, "rig-test-repo.lock"))
    lock.wait()
    try:
        p = repo_git("fetch", "-q", tmp, "+refs/rig-test/%s:refs/slots/%s" % (slot, slot), check=False)
        if p.returncode:
            raise SystemExit("fetch of the bundle failed: " + p.stderr.decode("utf-8", "replace").strip())
    finally:
        lock.release()
        os.unlink(tmp)
    if not have(sha):
        raise SystemExit("the shipped bundle does not hold %s" % sha)


def prepare_slot(slot, sha):
    """The worktree /var/lib/rig-slots/<slot> at sha: created once, then moved with a checkout (only changed files are written)."""
    d = os.path.join(SLOTS, slot)
    lock = Lock(os.path.join(RUN, "rig-test-repo.lock"))
    lock.wait()
    try:
        if not os.path.exists(os.path.join(d, ".git")):
            shutil.rmtree(d, ignore_errors=True)
            repo_git("worktree", "prune")
            os.makedirs(SLOTS, exist_ok=True)
            repo_git("worktree", "add", "-q", "--detach", "-f", d, sha)
        else:
            git("checkout", "-q", "--detach", "-f", sha, cwd=d)
            git("clean", "-fdq", cwd=d)
    finally:
        lock.release()
    open(os.path.join(d, ".slot-used"), "w").close()
    return d


def cap_file(cgroup_text, root="/sys/fs/cgroup"):
    """The memory.max of the cgroup this process runs in, when that is the `pct exec` cgroup (`.lxc`): the one the hypervisor's
    rig-test-cap caps. None for any other cgroup (a service, a cron job): nothing is expected of it. Pure."""
    for line in cgroup_text.splitlines():
        if line.startswith("0::"):
            rel = line[3:].strip().rstrip("/")
            if os.path.basename(rel) == ".lxc":
                return os.path.join(root, rel.lstrip("/"), "memory.max")
    return None


def await_cap(path=None, wait=CAP_WAIT, sleep=time.sleep):
    """A run starts under the memory cap or says it does not. After a CT restart the cap is back within the minute rig-test-cap.timer
    (serv1) needs, so wait for it up to `wait` s. -> True when capped (or not an `.lxc` cgroup); False after the wait: the run goes on,
    warned, because refusing every test run for a unit nobody installed yet would stop the work the cap exists to protect."""
    if path is None:
        try:
            path = cap_file(open("/proc/self/cgroup", encoding="utf-8").read())
        except OSError:
            path = None
    if not path:
        return True
    waited = 0
    while True:
        try:
            if open(path, encoding="utf-8").read().strip() != "max":
                return True
        except OSError:
            return True   # no such file: another cgroup layout, not this check's business
        if waited >= wait:
            say("WARNING: no memory cap on this run's cgroup (%s is max): serv1's rig-test-cap.timer has not applied it; this run is "
                "limited by the whole container only. Tell the operator (docs/OPERATOR.md: Test memory cap)." % path)
            return False
        if not waited:
            say("waiting up to %ds for the memory cap (rig-test-cap on serv1 applies it after a CT restart)" % wait)
        sleep(5)
        waited += 5


def allowed_seats(most):
    """How many of the `most` seats a run may take now: the `tests.seats` setting as the load governor leaves it (`rigcore.common.loadgov.seat_count`,
    never under 1). A host whose rigcore cannot be read keeps every seat and says so."""
    try:
        if "/usr/local/lib/free-llm" not in sys.path:
            sys.path.append("/usr/local/lib/free-llm")
        import rigcore.common.loadgov as loadgov
        return max(1, min(most, int(loadgov.seat_count())))
    except Exception as error:                                     # noqa: BLE001
        say("the seat count could not be read (%s): all %d seats" % (str(error)[:80], most))
        return most


def seat_names(mode, allowed=None):
    """The seat locks a run of `mode` may take: a whole-suite seat as it is, the narrow seats cut to `allowed` (None: `allowed_seats`)."""
    names = seat_for(mode)[0]
    if mode in ("full", "baseline"):
        return names
    return names[:allowed if allowed is not None else allowed_seats(len(names))]


def take_seat(mode):
    waited = 0
    while True:
        locks = [Lock(os.path.join(RUN, n + ".lock")) for n in seat_names(mode)]      # asked again each round: the governor may give a seat back
        for lk in locks:
            if lk.try_():
                for other in locks:
                    if other is not lk:
                        os.close(other.fd)
                held = [lk]
                if mode in ("full", "baseline"):
                    # a full suite runs alone (owner decision 2026-10-19: narrow runs beside it pushed the test cap into
                    # throttling): it holds both narrow seats too, so it waits for the running narrow runs to end
                    for n in SEATS["narrow"][0]:
                        extra = Lock(os.path.join(RUN, n + ".lock"))
                        extra.wait()
                        held.append(extra)
                if waited:
                    say("waited %ds for a %s seat" % (waited, mode))
                return held
        for lk in locks:
            os.close(lk.fd)
        time.sleep(5)
        waited += 5


def run_pytest(d, mode, pytest_args, log, testmon=False, noselect=False, timeout=None, env_extra=None):
    """One pytest process in its own process group, killed with its children on the timeout. -> exit code (124 on timeout)."""
    _, n, tmo, tb = seat_for(mode)
    # testmon needs the cache plugin (it reads its `lf` option) and a patch for files without an extension (rig/rig_testmon_compat.py)
    cmd = [PY, "-m", "pytest", "-q", tb, "-n", str(n)] + (["-p", "rig_testmon_compat"] if testmon else ["-p", "no:cacheprovider"])
    if testmon:
        cmd.append("--testmon" if not noselect else "--testmon-noselect")
    cmd += pytest_args
    return run_cmd(cmd, d, mode, log, timeout, env_extra)


def run_cmd(cmd, d, mode, log, timeout=None, env_extra=None):
    """One command in the slot, in its own process group (a browser's children die with it), killed on the timeout. -> exit code (124)."""
    tmo = seat_for(mode)[2]
    env = dict(os.environ)
    env.update(env_extra or {})
    # temp files on the slot's disk, not in tmpfs /tmp: tmpfs pages are charged to the test cap (800 MB of leftover pytest dirs once did)
    tmpdir = os.path.join(TMPROOT, os.path.basename(d))   # outside the worktree: git in a temp dir must not find the slot's repo above it
    os.makedirs(tmpdir, exist_ok=True)
    env["TMPDIR"] = tmpdir
    with open(log, "ab") as out:
        p = subprocess.Popen(cmd, cwd=d, stdout=out, stderr=subprocess.STDOUT, start_new_session=True, env=env)
        try:
            return p.wait(timeout=timeout or tmo)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(30)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            return 124


def base_db(sha):
    return os.path.join(BASES, sha + ".testmondata")


def baselines():
    out = []
    if os.path.isdir(BASES):
        for f in os.listdir(BASES):
            if f.endswith(".testmondata"):
                out.append(f[:-len(".testmondata")])
    return out


def choose_baseline(sha):
    counts = {}
    for b in baselines():
        if not have(b):
            continue
        n = len(repo_git("diff", "--no-renames", "--name-only", b, sha).stdout.decode().split())
        t = int(repo_git("log", "-1", "--format=%ct", b).stdout.decode().strip() or 0)
        counts[b] = (n, t)
    return pick_baseline(counts), counts


def db_files(path):
    """Paths the testmon database lists as dependencies of some test (relative to the rootdir)."""
    con = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    try:
        return {r[0] for r in con.execute("select distinct filename from file_fp")}
    finally:
        con.close()


def db_dependents(path, changed):
    """Test modules with at least one test that depends on one of the `changed` files (file level; testmon's own run narrows it to
    the tests whose blocks changed)."""
    con = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    mods = set()
    try:
        changed = sorted(changed)
        for i in range(0, len(changed), 500):
            part = changed[i:i + 500]
            q = ("select distinct te.test_name from test_execution te join test_execution_file_fp tf on tf.test_execution_id = te.id "
                 "join file_fp f on f.id = tf.fingerprint_id where f.filename in (%s)" % ",".join("?" * len(part)))
            mods.update(r[0].split("::", 1)[0] for r in con.execute(q, part))
    finally:
        con.close()
    return mods


def db_test_count(path):
    con = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    try:
        return con.execute("select count(*) from test_execution").fetchone()[0]
    finally:
        con.close()


def read_tests(d):
    out = {}
    for root, dirs, files in os.walk(os.path.join(d, "tests")):
        dirs[:] = [x for x in dirs if x not in ("tier3", "__pycache__", "fixtures", "golden", "node_modules")]
        # Release-only suites (RELEASE_ONLY_DIRS): they need the immutable pair of commit SHAs `cut` hands
        # them (tests/two-version/tv2_pair.py, shared with tests/mutation) and REFUSE without it, so a
        # discovery run that collected them would be red for a reason that has nothing to do with the
        # change under test. `cut` runs each of them in its own slot with the pair; a narrow run may
        # still name them by hand.
        if os.path.relpath(root, d).replace(os.sep, "/") in RELEASE_ONLY_DIRS:
            dirs[:] = []
            continue
        for f in files:
            if f.startswith("test_") and f.endswith(".py"):
                p = os.path.join(root, f)
                try:
                    out[os.path.relpath(p, d).replace(os.sep, "/")] = open(p, encoding="utf-8", errors="replace").read()
                except OSError:
                    pass
    return out


def newest_baseline_failures():
    """The tests that failed in the newest stored baseline run: failing on the installed commit already, not the change's doing.
    (/root/suite-rac.out is from 2026-10-18 and lists 93; the first baseline built here had 14 left.)"""
    names = [f for f in os.listdir(BASES) if f.endswith(".failed")] if os.path.isdir(BASES) else []
    if not names:
        return []
    newest = max(names, key=lambda f: os.path.getmtime(os.path.join(BASES, f)))
    return [l.strip() for l in open(os.path.join(BASES, newest), encoding="utf-8") if l.strip()]


def report(mode, d, log, rc, t0):
    say("%s run: %ds, exit %d" % (mode, time.time() - t0, rc))
    if rc == 124:
        say("TIMEOUT - a worker died (memory cap?) or the run hung: rerun, narrower")
    text = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
    say(summary_of(text))
    if mode in ("full", "baseline"):
        say(TIER3_NOTE)
    for l in text.splitlines():
        if l.startswith("worker peak RSS"):   # tests/suitehealth.py: one line per pytest process, OVER when a worker passed the limit
            say(l)
    failed = sorted({re.sub(r" - .*", "", l) for l in text.splitlines() if l.startswith(("FAILED", "ERROR "))})
    try:
        base = [re.sub(r" - .*", "", l.strip()) for l in open(RAC, encoding="utf-8", errors="replace") if l.startswith("FAILED")]
    except OSError:
        base = []
    base += newest_baseline_failures()
    new = failures_not_in(failed, base)
    say("failures: %d, not in the baseline: %d" % (len(failed), len(new)))
    for l in new[:40]:
        say(l)
    if mode in ("narrow", "affected", "tier3") and new:
        say("--- short tracebacks (first 120 lines) ---")
        m = re.search(r"= FAILURES =.*?(?=short test summary|\Z)", text, re.S)
        if m:
            say("\n".join(m.group(0).splitlines()[:120]))
    return failed


def cov_dir(slot):
    return os.path.join(TMPROOT, slot + "-cov")


def cov_setup(d, slot):
    """Everything a measured run needs, outside the slot tree (removed by cov_cleanup): a coverage config, and a sitecustomize that
    starts coverage in every Python process of the run (pytest, its xdist workers, the scripts the tests start). -> env for the run."""
    cd = cov_dir(slot)
    shutil.rmtree(cd, ignore_errors=True)
    os.makedirs(os.path.join(cd, "site"))
    os.makedirs(os.path.join(cd, "data"))
    rc = os.path.join(cd, "coveragerc")
    with open(rc, "w") as f:
        f.write("[run]\nparallel = True\nsigterm = True\nsource = %s\ndata_file = %s\nomit =\n%s\n" % (
            d, os.path.join(cd, "data", ".coverage"), "".join("    %s\n" % o for o in COV_OMIT)))
    with open(os.path.join(cd, "site", "sitecustomize.py"), "w") as f:
        f.write("try:\n    import coverage\n    coverage.process_startup()\nexcept Exception:\n    pass\n")
    pp = os.environ.get("PYTHONPATH")
    return {"COVERAGE_PROCESS_START": rc, "PYTHONPATH": os.path.join(cd, "site") + (os.pathsep + pp if pp else "")}


def cov_cleanup(slot, d):
    shutil.rmtree(cov_dir(slot), ignore_errors=True)
    for f in (os.listdir(d) if d and os.path.isdir(d) else []):   # a stray data file of a process that ignored the config
        if f.startswith(".coverage"):
            os.unlink(os.path.join(d, f))


def newest_cov_record():
    """(sha, record) of the newest stored coverage record, or (None, None)."""
    names = [f for f in os.listdir(BASES) if f.endswith(".coverage.json")] if os.path.isdir(BASES) else []
    for name in sorted(names, key=lambda f: os.path.getmtime(os.path.join(BASES, f)), reverse=True):
        try:
            with open(os.path.join(BASES, name), encoding="utf-8") as f:
                return name[:-len(".coverage.json")], json.load(f)
        except (OSError, ValueError):
            continue
    return None, None


def cov_finish(d, slot, sha, rc, log):
    """Combine the data files, print the summary against the previous record, store this one (a run that did not finish is not stored:
    its numbers are a part of the suite)."""
    cd = cov_dir(slot)
    rcfile = os.path.join(cd, "coveragerc")
    out = os.path.join(cd, "cov.json")
    for sub in (["combine", "--rcfile", rcfile, os.path.join(cd, "data")], ["json", "-q", "--ignore-errors", "--rcfile", rcfile, "-o", out]):
        p = subprocess.run([PY, "-m", "coverage"] + sub, cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
        if p.returncode:
            say("coverage: `coverage %s` failed: %s" % (sub[0], p.stdout.decode("utf-8", "replace").strip()[-400:]))
            return
    with open(out, encoding="utf-8") as f:
        now = cov_table(json.load(f), d)
    prev_sha, prev = newest_cov_record()
    for l in cov_summary(now, prev, prev_sha):
        say(l)
    text = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
    if rc not in (0, 1):
        say("coverage: the run did not finish (exit %d): not recorded" % rc)
        return
    os.makedirs(BASES, exist_ok=True)
    path = os.path.join(BASES, sha + ".coverage.json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cov_record(sha, now, summary_of(text), time.strftime("%Y-%m-%dT%H:%M:%S%z")), f, separators=(",", ":"))
    os.replace(path + ".tmp", path)
    say("coverage record: %s (%d KB)" % (path, os.path.getsize(path) // 1024))
    old = sorted((f for f in os.listdir(BASES) if f.endswith(".coverage.json")), key=lambda f: os.path.getmtime(os.path.join(BASES, f)))
    for f in old[:-COV_KEEP]:
        os.unlink(os.path.join(BASES, f))
    say("note: a test that passes alone and fails here may be a coverage artefact (PYTHONPATH carries the sitecustomize): rerun it narrow")


def run(slot, sha, args):
    cov, args = split_coverage(args)
    mode, pargs = parse_args(args)
    if cov and mode != "full":
        raise SystemExit("--coverage goes with --full (a partial selection would show the untouched code as uncovered)")
    if mode == "baseline":
        # the baseline is of the installed commit (or of the commit named after --baseline) whatever tree the caller stands in
        sync_installed()
        if pargs and re.fullmatch(r"[0-9a-f]{7,40}", pargs[0]):
            sha = repo_git("rev-parse", "--verify", pargs[0] + "^{commit}").stdout.decode().strip()
            pargs = pargs[1:]
        else:
            sha = repo_git("rev-parse", "refs/heads/installed").stdout.decode().strip()
        say("baseline of %s" % sha[:8])
    lock = take_seat(mode)
    d = None
    try:
        await_cap()
        d = prepare_slot(slot, sha)
        log = "/tmp/pt-%s.log" % slot
        if os.path.exists(log):
            os.unlink(log)
        t0 = time.time()
        if mode == "affected":
            rc = run_affected(d, sha, pargs, log)
        elif mode == "baseline":
            for f in (".testmondata", ".testmondata-shm", ".testmondata-wal"):
                if os.path.exists(os.path.join(d, f)):
                    os.unlink(os.path.join(d, f))
            rc = run_chunked(d, mode, pargs, log, testmon=True)
            db = os.path.join(d, ".testmondata")
            if os.path.exists(db) and rc in (0, 1):
                os.makedirs(BASES, exist_ok=True)
                shutil.copyfile(db, base_db(sha) + ".tmp")
                os.replace(base_db(sha) + ".tmp", base_db(sha))
                say("baseline stored for %s (%d MB)" % (sha[:8], os.path.getsize(base_db(sha)) // 1048576))
                for old in sorted(baselines(), key=lambda b: os.path.getmtime(base_db(b)))[:-KEEP_BASES]:
                    os.unlink(base_db(old))
        elif mode == "full":
            rc = run_full(d, mode, pargs, log, testmon=False, env_extra=cov_setup(d, slot) if cov else None)
        elif mode == "tier3":
            rc = run_pytest(d, mode, tier3_args(pargs), log)
        elif mode == "smoke":
            return run_smoke(d, pargs, log, t0)
        else:
            rc = run_pytest(d, mode, pargs, log)
        failed = report(mode, d, log, rc, t0)
        if cov:
            t1 = time.time()
            cov_finish(d, slot, sha, rc, log)
            say("coverage report: %ds" % (time.time() - t1))
        if mode == "baseline" and rc in (0, 1):
            with open(base_db(sha)[:-len(".testmondata")] + ".failed", "w") as f:
                f.write("".join(l + "\n" for l in failed))
        return rc
    finally:
        shutil.rmtree(os.path.join(TMPROOT, slot), ignore_errors=True)   # this run's temp files (see run_pytest)
        if cov:
            cov_cleanup(slot, d)
        for lk in lock:
            lk.release()


def run_smoke(d, pargs, log, t0):
    """rig/panel-smoke of this tree against the live panel: read-only (it navigates, toggles groups and filter chips, presses nothing
    that writes, and refuses any non-GET request itself). The address is the first argument or RIG_PANEL_URL. Its output is the report;
    the panel's token is never read here and the script prints findings with long token-like strings masked. -> its exit code."""
    url = pargs[0] if pargs else PANEL_URL
    rc = run_cmd([PY, "rig/panel-smoke", url], d, "smoke", log)
    text = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
    say(text.rstrip())
    say("panel-smoke run: %ds, exit %d%s" % (time.time() - t0, rc, " (TIMEOUT)" if rc == 124 else ""))
    return rc


def by_dir(paths):
    """Test module paths grouped by directory, the top one first: [[tests/test_a.py, ...], [tests/tier2/test_b.py, ...]].
    Each group is a pytest run of its own: every conftest.py is imported under the module name `conftest`, the last one loaded
    wins, and tests `import conftest`. Given as arguments, tests/tier2/ files make tier2's conftest the one the top-level tests
    bind (180 errors 'module conftest has no attribute load_bridge' in a first baseline); collected as the directory
    `tests` they do not."""
    groups = {}
    for p in sorted(paths):
        groups.setdefault(os.path.dirname(p), []).append(p)
    return [groups[k] for k in sorted(groups, key=lambda k: (k.count("/"), k))]


def chunks_of(items, per):
    """items cut into consecutive lists of at most `per`."""
    return [items[i:i + per] for i in range(0, len(items), per)]


def host_load():
    """(1-minute load average, CPUs this process may use): what `whole_run_is_hopeful` reads."""
    try:
        cpus = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        cpus = os.cpu_count() or 1
    return os.getloadavg()[0], max(1, cpus)


def whole_run_is_hopeful(load=None, cpus=None):
    """False when the host is so loaded that the whole-suite process would only burn WHOLE_SHARE of the budget and be killed (seen 2026-11-22:
    ~899 s wasted per run at load ~25). RIG_TEST_SKIP_WHOLE_LOAD (an absolute load) overrides the per-CPU ratio; 0, or a load that cannot be read: hopeful."""
    if load is None:
        try:
            load, cpus = host_load()
        except OSError:
            return True
    limit = os.environ.get("RIG_TEST_SKIP_WHOLE_LOAD")
    limit = float(limit) if limit else SKIP_WHOLE_LOAD * max(1, cpus or 1)
    return limit <= 0 or load < limit


def run_full(d, mode, pargs, log, testmon, env_extra=None):
    """The whole suite as one pytest process per directory (tier2 apart, see by_dir), every module of it in one run: a failure that
    needs modules far apart in one worker is seen. It fits the test cap since 2026-10-19 (workers were 1-2.2 GB, they are ~0.4 GB:
    the suite no longer keeps every rigcore it ever imported alive, see tests/conftest.py `_forget_atexit`), and tests/suitehealth.py
    stops the run being called green when a worker's peak passes WORKER_RSS_LIMIT_MB.
    A run that is killed or does not end within WHOLE_SHARE of the time is run again in chunks (`run_chunked`, the fallback), and so is
    every run with RIG_TEST_CHUNKED set. A testmon baseline stays chunked: its workers carry the coverage tracer, not re-measured here."""
    if testmon or os.environ.get("RIG_TEST_CHUNKED"):
        return run_chunked(d, mode, pargs, log, testmon, env_extra=env_extra)
    deadline = time.time() + SEATS[mode][2]
    worst = 0
    hopeful = whole_run_is_hopeful()
    if not hopeful:
        say("  the host is loaded (load %.1f, %d CPUs): no whole-suite attempt, straight to chunks of %d" % (host_load() + (CHUNK_FULL,)))
    for group in by_dir(sorted(read_tests(d))):
        t0 = time.time()
        if not hopeful:
            rc = run_chunked(d, mode, pargs, log, False, groups=[group], deadline=deadline, env_extra=env_extra)
            if rc not in (0, 1):
                return rc
            worst = max(worst, rc)
            continue
        rc = run_pytest(d, mode, group + pargs + ["--worker-rss-limit-mb=%d" % WORKER_RSS_LIMIT_MB], log, env_extra=env_extra,
                        timeout=max(1, (deadline - t0) * WHOLE_SHARE))
        say("  whole run of %d modules: %ds, exit %d" % (len(group), time.time() - t0, rc))
        if rc not in (0, 1):
            say("  it did not finish (exit %d): the same modules again, in chunks of %d" % (rc, CHUNK_FULL))
            rc = run_chunked(d, mode, pargs, log, False, groups=[group], deadline=deadline, env_extra=env_extra)
            if rc not in (0, 1):
                return rc
        worst = max(worst, rc)
    return worst


def run_chunked(d, mode, pargs, log, testmon, groups=None, deadline=None, env_extra=None):
    """The suite as a series of pytest processes over chunks of test modules (tier2 apart, see by_dir): the way a testmon baseline is
    built, and the fallback of `run_full`. One process over all 7.2k tests used to grow to 1.5-2.2 GB per worker, so `-n 3` did not
    fit the 4.8 GB test cap: it stalled at memory.high and timed out (measured 2026-10-19, three full runs in a row); a chunk of 100-150
    modules stays under 0.6 GB per worker. For a baseline testmon keeps the data of the tests a run did not touch, so the chunks add
    up to one database. Trade-off: a failure that needs two modules from different chunks to share a worker is not seen.
    `groups` are the module lists to cut (default: every test module of the tree), `deadline` when the run must be over."""
    groups = groups if groups is not None else by_dir(sorted(read_tests(d)))
    parts = [c for group in groups for c in chunks_of(group, CHUNK_MODULES if testmon else CHUNK_FULL)]
    deadline = deadline or time.time() + SEATS[mode][2]
    worst = 0
    for i, part in enumerate(parts, 1):
        left = deadline - time.time()
        if left <= 0:
            return 124
        t0 = time.time()
        rc = run_pytest(d, mode, part + pargs, log, testmon=testmon, noselect=testmon, timeout=left, env_extra=env_extra)
        say("  chunk %d/%d: %d modules, %ds, exit %d" % (i, len(parts), len(part), time.time() - t0, rc))
        if rc not in (0, 1):
            return rc
        worst = max(worst, rc)
    return worst


def run_affected(d, sha, pargs, log):
    """Tests the change can reach: the test modules with a test that depends on a changed file (read off the baseline's testmon
    database, no collection of the other 500 modules: collecting the whole tree costs ~2 GB per worker), narrowed inside each module
    by testmon's own block-level check; plus the modules the static rule names for files the database never saw."""
    base, counts = choose_baseline(sha)
    if not base:
        say("no testmon baseline yet: the operator builds one with `rig/slot-test <slot> --baseline` on the installed commit")
        return 2
    changed = [p for p in repo_git("diff", "--no-renames", "--name-only", base, sha).stdout.decode().split() if p]
    db = os.path.join(d, ".testmondata")
    for f in (".testmondata", ".testmondata-shm", ".testmondata-wal"):
        if os.path.exists(os.path.join(d, f)):
            os.unlink(os.path.join(d, f))
    shutil.copyfile(base_db(base), db)
    tests = read_tests(d)
    known = db_files(db)
    blind = blind_files(changed, known)
    static = static_modules({p: None for p in blind}, tests)
    for t, why in scan_modules(changed, tests).items():
        static.setdefault(t, []).extend(why)
    dep = db_dependents(db, [p for p in changed if p in known]) & set(tests)
    dep_only = dep - set(static)
    say("baseline %s (%d tests): %d files differ, %d invisible to testmon%s" % (
        base[:8], db_test_count(db), len(changed), len(blind),
        (" (" + ", ".join(blind[:5]) + (", ..." if len(blind) > 5 else "") + ")") if blind else ""))
    say("selected: %d test modules by dependency, %d by the static rule, of %d" % (len(dep_only), len(static), len(tests)))
    rcs = []
    # the static modules run whole (testmon cannot tell what they depend on); the others only where testmon sees a change
    for noselect, mods, extra in ((True, static, []), (False, dep_only, pargs)):
        for group in by_dir(mods):
            for part in chunks_of(group, CHUNK_MODULES):
                rcs.append(run_pytest(d, "affected", part + extra, log, testmon=True, noselect=noselect))
    # pytest exit 5 is "nothing selected": not a failure
    rcs = [r for r in rcs if r != 5]
    return max(rcs) if rcs else 0


def gc(hours):
    now = time.time()
    removed = []
    if os.path.isdir(SLOTS):
        for slot in os.listdir(SLOTS):
            d = os.path.join(SLOTS, slot)
            stamp = os.path.join(d, ".slot-used")
            ts = os.path.getmtime(stamp) if os.path.exists(stamp) else os.path.getmtime(d)
            if now - ts > hours * 3600 and os.path.exists(os.path.join(d, ".git")):   # a worktree's .git is a file
                git("--git-dir", REPO, "worktree", "remove", "--force", d, check=False)
                shutil.rmtree(d, ignore_errors=True)
                repo_git("update-ref", "-d", "refs/slots/" + slot, check=False)
                removed.append(slot)
    repo_git("worktree", "prune", check=False)
    for ref in repo_git("for-each-ref", "--format=%(refname:short)", "refs/slots/", check=False).stdout.decode().split():
        if not os.path.exists(os.path.join(SLOTS, ref.split("/", 1)[-1], ".git")):   # a slot gone (removed by hand, or just now)
            repo_git("update-ref", "-d", "refs/" + ref if not ref.startswith("refs/") else ref, check=False)
    repo_git("gc", "-q", "--prune=7.days", check=False)
    # test residue in tmpfs /tmp is charged to the test cap while it stays: 1.3 GB of old pytest dirs sat there on 2026-10-19
    tmp = os.environ.get("RIG_TEST_TMP", "/tmp")
    stale = []
    for base, prefixes in ((os.path.join(tmp, "pytest-of-root"), ("pytest-",)), (tmp, ("rig-test-snapshots-", "rig-test-helper-lib-")),
                           (TMPROOT, ("",))):
        if os.path.isdir(base):
            for name in os.listdir(base):
                p = os.path.join(base, name)
                if name.startswith(prefixes) and not os.path.islink(p) and now - os.path.getmtime(p) > 2 * 3600:
                    shutil.rmtree(p, ignore_errors=True)
                    stale.append(name)
    say("gc: removed %d stale temp directories" % len(stale))
    say("gc: removed idle slots %s" % (", ".join(removed) or "(none)"))


def main(argv):
    if len(argv) >= 2 and argv[0] == "--known":
        return known(argv[1])
    if argv and argv[0] == "--gc":
        return gc(float(argv[1]) if len(argv) > 1 else 24)
    if len(argv) < 4:
        say(__doc__)
        return 2
    slot, sha, bundle, rest = argv[0], argv[1], argv[2], argv[3:]
    if not re.fullmatch(r"[a-z0-9-]+", slot) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        say("bad slot or sha")
        return 2
    try:
        cov, plain = split_coverage(rest)
        if cov and parse_args(plain)[0] != "full":
            say("usage: rig/slot-test <slot> --full --coverage   (coverage goes with the full suite only)")
            return 2
        parse_args(plain)
    except ValueError as e:
        say("usage: rig/slot-test <slot> " + str(e))
        return 2
    if bundle == "bundle":
        receive(slot, sha)
    elif not have(sha):
        say("the host does not hold %s: ship it (rig/slot-test does)" % sha)
        return 2
    else:
        repo_git("update-ref", "refs/slots/" + slot, sha)
    return run(slot, sha, rest)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
