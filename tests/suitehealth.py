"""Suite health for the pytest run: what each test module leaves behind in its worker, the worker's peak, and the order the modules run in.

  --mem-report=FILE         one line per test module, appended by whichever worker ran it
      --mem-gc              collect garbage before every reading, so `delta` is what the module keeps reachable
      --mem-trace           tracemalloc too (about 3x slower): the allocation sites still alive after each module follow its line
      --mem-orphans         count the modules still alive after `sys.modules` dropped them (a leak of whole module graphs shows here)
  --worker-rss-limit-mb=N   the run fails when a worker's peak RSS passed N MB; the peaks are always printed at the end
  --module-order=reverse    run the test MODULES in another order (`shuffle:<seed>` too), the same on every xdist worker: a test that
                            passes in one order and fails in another leans on state an earlier module left behind

A report line is `worker  module  rss_before_mb  rss_after_mb  delta_mb  peak_mb  sys_modules  loaded_copies`; a line that starts with `#`
is a note about the module above it. The readings come from /proc (Linux); elsewhere they are zero and no limit is checked.
"""
import gc
import os
import re
import sys

import pytest

_PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
_COPY = re.compile(r".+_test_\d+$")      # the fresh names conftest gives every exec-loaded script (`bridge_test_17`)


def rss_mb():
    try:
        with open("/proc/self/statm") as handle:
            return int(handle.read().split()[1]) * _PAGE / 1048576.0
    except (OSError, ValueError, IndexError):
        return 0.0


def peak_mb():
    try:
        with open("/proc/self/status") as handle:
            for line in handle:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024.0
    except (OSError, ValueError):
        pass
    return 0.0


def pytest_addoption(parser):
    group = parser.getgroup("suitehealth")
    group.addoption("--mem-report", default="", help="append one line per test module (RSS after it) to this file")
    group.addoption("--mem-gc", action="store_true", help="collect garbage before every reading")
    group.addoption("--mem-trace", action="store_true", help="run tracemalloc and report the sites each module keeps alive")
    group.addoption("--mem-orphans", action="store_true", help="count the modules still alive after sys.modules dropped them")
    group.addoption("--worker-rss-limit-mb", type=int, default=0, help="fail the run when a worker's peak RSS passes this")
    group.addoption("--module-order", default="", help="reverse or shuffle:<seed>: run the test modules in another order")


def pytest_collection_modifyitems(config, items):
    order = config.getoption("--module-order")
    if not order:
        return
    import random
    groups = {}
    for item in items:
        groups.setdefault(item.nodeid.split("::", 1)[0], []).append(item)
    names = sorted(groups)
    if order == "reverse":
        names.reverse()
    elif order.startswith("shuffle:"):
        random.Random(order.split(":", 1)[1]).shuffle(names)
    else:
        raise pytest.UsageError("--module-order is 'reverse' or 'shuffle:<seed>'")
    items[:] = [item for name in names for item in groups[name]]


def orphans():
    """Module objects still alive that `sys.modules` no longer holds (an exec-loaded script of an earlier test, a dropped `rigcore`): {key: module}."""
    import types
    found = {}
    for obj in gc.get_objects():
        if isinstance(obj, types.ModuleType):
            name = getattr(obj, "__name__", "")
            if (_COPY.match(name) or name.split(".")[0] in ("rigcore", "modelplan")) and sys.modules.get(name) is not obj:
                found[name + "@%x" % id(obj)] = obj
    return found


def _stem(name):
    return name.split("@")[0].rsplit("_test_", 1)[0]


class MemWatch:
    def __init__(self, config):
        self.path = config.getoption("--mem-report")
        self.collect = config.getoption("--mem-gc")
        self.trace = config.getoption("--mem-trace")
        self.orphans = config.getoption("--mem-orphans")
        self.limit = config.getoption("--worker-rss-limit-mb")
        self.worker = os.environ.get("PYTEST_XDIST_WORKER", "main")
        self.module = None
        self.before = None
        self.snapshot = None
        self.copies = -1
        self.peaks = {}                      # on the controller: worker id -> its peak RSS
        if self.trace:
            import tracemalloc
            tracemalloc.start(8)

    def _read(self):
        if self.collect:
            gc.collect()
        return rss_mb()

    def _notes(self, copies):
        """The `#` lines of the module that just ended; `copies` are the exec-loaded modules still in `sys.modules`."""
        text = ""
        if len(copies) != self.copies:
            self.copies = len(copies)
            kinds = {}
            for name in copies:
                kinds[_stem(name)] = kinds.get(_stem(name), 0) + 1
            text += "#\t%s\tcopies kept\t%s\n" % (self.module, ", ".join("%s x%d" % kv for kv in sorted(kinds.items())))
        if self.orphans:
            kinds = {}
            for key in orphans():
                kinds[_stem(key)] = kinds.get(_stem(key), 0) + 1
            top = sorted(kinds.items(), key=lambda kv: -kv[1])[:6]
            text += "#\t%s\torphans %d\t%s\n" % (self.module, sum(kinds.values()), ", ".join("%s x%d" % kv for kv in top))
        if self.trace:
            import tracemalloc
            text += "#\t%s\ttraced %.0f MB\n" % (self.module, tracemalloc.get_traced_memory()[0] / 1048576.0)
            now = tracemalloc.take_snapshot()
            if self.snapshot is not None:
                for stat in now.compare_to(self.snapshot, "lineno")[:6]:
                    if stat.size_diff > 256 * 1024:
                        text += "#\t%s\t%+.1f MB\t%s\n" % (self.module, stat.size_diff / 1048576.0, stat.traceback[0])
            self.snapshot = now
        return text

    def _close(self):
        """The module that just ended: write its line."""
        if self.module is None or not self.path:
            return
        after = self._read()
        copies = [name for name in list(sys.modules) if _COPY.match(name)]
        text = "%s\t%s\t%.0f\t%.0f\t%+.0f\t%.0f\t%d\t%d\n" % (
            self.worker, self.module, self.before, after, after - self.before, peak_mb(), len(sys.modules), len(copies))
        with open(self.path, "a") as handle:
            handle.write(text + self._notes(copies))
        self.before = after

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_logstart(self, nodeid, location):
        module = nodeid.split("::", 1)[0]
        if module != self.module:
            self._close()
            self.module = module
            if self.before is None:
                self.before = self._read()

    def pytest_collection_finish(self, session):
        """What collecting alone costs a worker: every worker imports every test module before it runs one."""
        if self.path:
            with open(self.path, "a") as handle:
                handle.write("%s\t<collection of %d tests>\t0\t%.0f\t+0\t%.0f\t%d\t0\n" % (
                    self.worker, len(session.items), self._read(), peak_mb(), len(sys.modules)))
            self.before = None

    def pytest_sessionfinish(self, session, exitstatus):
        self._close()
        self.module = None
        workeroutput = getattr(session.config, "workeroutput", None)
        if workeroutput is not None:                   # an xdist worker: tell the controller
            workeroutput["rss_peak_mb"] = peak_mb()
        elif not hasattr(session.config, "workerinput") and not self.peaks:
            self.peaks[self.worker] = peak_mb()        # no xdist (-n 0): this process is the worker
        if self.limit and any(peak > self.limit for peak in self.peaks.values()):
            session.exitstatus = 1

    @pytest.hookimpl(optionalhook=True)               # an xdist hook: without xdist there is nobody to call it, and that is not an error
    def pytest_testnodedown(self, node, error):
        peak = (getattr(node, "workeroutput", None) or {}).get("rss_peak_mb")
        if peak is not None:
            self.peaks[node.gateway.id] = peak

    def pytest_terminal_summary(self, terminalreporter):
        if not any(self.peaks.values()):
            return
        line = "worker peak RSS: " + ", ".join("%s %.0f MB" % kv for kv in sorted(self.peaks.items()))
        over = [name for name, peak in self.peaks.items() if self.limit and peak > self.limit]
        terminalreporter.write_line(line + ("  - OVER the limit of %d MB: %s" % (self.limit, ", ".join(sorted(over))) if over else ""),
                                    red=bool(over))


def pytest_configure(config):
    """Registered on the controller and on every worker, and only when an option asks for it: an ordinary run pays nothing."""
    if config.getoption("--mem-report") or config.getoption("--worker-rss-limit-mb") or config.getoption("--mem-trace") \
            or config.getoption("--mem-orphans"):
        config.pluginmanager.register(MemWatch(config), "suitehealth-instance")
