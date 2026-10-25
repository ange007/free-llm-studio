#!/usr/bin/env python3
"""Tests for `devtools-stacks/app-host-scripts/slotenv.py`, the shared library behind `proj-test` (VM
105) and `rig-test-env` (LXC 109) - docs/research/2026-09-30-test-slots.md.

Every test points slotenv at a throwaway `SLOTENV_ROOT`/`SLOTENV_CACHE` (env vars always win over
`/etc/slotenv.conf`, the same rule `/etc/rig.conf` already uses) so nothing here touches a real host.
Concurrency is exercised with real OS-level `flock` across threads: each caller opens its own file
descriptor, and `flock` locks are per open-file-description on Linux, so two threads holding two
different fds on the same path contend exactly as two separate processes would - no subprocess needed
to prove the semaphore and the per-slot lock actually serialise callers.

`fcntl` is POSIX-only: like the rest of this rig's tests, run this from Linux (WSL, or `pct exec 109`),
not a Windows Python (see the rig-change skill, "Where tests count").

Run directly: `python3 -m pytest tests/test_slotenv.py -q`, or via `rig/run-tests`.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                 "devtools-stacks", "app-host-scripts"))
import slotenv  # noqa: E402

_REAL_SETTING = slotenv.setting


class SlotenvTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="slotenv-test-")
        self.root = os.path.join(self.tmp, "slots")
        self.cache = os.path.join(self.tmp, "cache")
        os.makedirs(self.root)
        os.makedirs(self.cache)
        self._env_patch = {
            "SLOTENV_ROOT": self.root,
            "SLOTENV_CACHE": self.cache,
            "SLOTENV_HEAVY_JOBS": "2",
            "SLOTENV_SKRUN_HEAVY_LOCK": os.path.join(self.tmp, "sk-heavy.lock"),
            "SLOTENV_PORT_LOW": "27500",
            "SLOTENV_PORT_HIGH": "27599",
            "SLOTENV_LOCK_TIMEOUT": "3",
            "SLOTENV_QUEUE_TIMEOUT": "3",
            "SLOTENV_DEP_MIN_FREE_GB": "0",      # the dependency caches refuse a nearly full disk; this one is not the test
        }
        # the limits are the constants, never whatever registry or store this machine happens to have
        self._registry = mock.patch.object(slotenv, "setting", lambda key, fallback: fallback)
        self._registry.start()
        self._old_env = {k: os.environ.get(k) for k in self._env_patch}
        os.environ.update(self._env_patch)

    def tearDown(self):
        self._registry.stop()
        for k, v in self._old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestSlotNaming(SlotenvTestCase):
    def test_sanitizes_and_is_deterministic(self):
        name1 = slotenv.slot_name("pie-js", "room/../etc")
        name2 = slotenv.slot_name("pie-js", "room/../etc")
        self.assertEqual(name1, name2)
        self.assertNotIn("/", name1)
        # The real property a hostile key must not get: escaping slots_root(). A stray ".." *inside* a
        # single sanitized path component (no "/" survives) is not a traversal - only a whole component
        # equal to ".." is (already refused in _sanitize), so this proves the escape is closed, rather
        # than banning the substring outright.
        resolved = os.path.realpath(os.path.join(self.root, name1))
        self.assertTrue(resolved.startswith(os.path.realpath(self.root) + os.sep))

    def test_dotdot_alone_is_rejected_as_a_key(self):
        with self.assertRaises(ValueError):
            slotenv.slot_name("pie-js", "..")

    def test_different_keys_are_different_slots(self):
        self.assertNotEqual(slotenv.slot_name("pie-js", "future"), slotenv.slot_name("pie-js", "task-42"))

    def test_different_projects_same_key_are_different_slots(self):
        self.assertNotEqual(slotenv.slot_name("pie-js", "k"), slotenv.slot_name("kontrl", "k"))

    def test_empty_key_is_rejected(self):
        with self.assertRaises(ValueError):
            slotenv.slot_name("pie-js", "...")


class TestSlotLock(SlotenvTestCase):
    def test_second_caller_for_the_same_slot_waits_then_runs(self):
        order = []

        def holder():
            with slotenv.slot_lock("pie-js", "future"):
                order.append("A-in")
                time.sleep(0.4)
                order.append("A-out")

        def waiter():
            time.sleep(0.1)
            with slotenv.slot_lock("pie-js", "future"):
                order.append("B-in")

        t1 = threading.Thread(target=holder)
        t2 = threading.Thread(target=waiter)
        t1.start(); t2.start()
        t1.join(); t2.join()
        self.assertEqual(order, ["A-in", "A-out", "B-in"])

    def test_different_slots_do_not_block_each_other(self):
        started = threading.Event()
        results = []

        def holder():
            with slotenv.slot_lock("pie-js", "future"):
                started.set()
                time.sleep(0.3)

        def other():
            started.wait(2)
            t0 = time.time()
            with slotenv.slot_lock("pie-js", "some-other-key"):
                results.append(time.time() - t0)

        t1 = threading.Thread(target=holder)
        t2 = threading.Thread(target=other)
        t1.start(); t2.start()
        t1.join(); t2.join()
        self.assertLess(results[0], 0.2, "a different slot's lock must not wait on this one")

    def test_timeout_raises_with_a_clear_message(self):
        with slotenv.slot_lock("pie-js", "busy-slot"):
            with self.assertRaises(TimeoutError) as ctx:
                with slotenv.slot_lock("pie-js", "busy-slot", timeout=1):
                    pass
        self.assertIn("busy, waiting for slot", str(ctx.exception))


class TestHeavySemaphore(SlotenvTestCase):
    def test_two_concurrent_jobs_run_a_third_queues(self):
        """SLOTENV_HEAVY_JOBS=2: two jobs get a ticket immediately, a third has to wait for one to free."""
        running = []
        lock = threading.Lock()

        def job(label, hold_seconds):
            ticket = slotenv.heavy_acquire(label, mode="s", timeout=5)
            with lock:
                running.append(label)
                peak = len(running)
            time.sleep(hold_seconds)
            with lock:
                running.remove(label)
            slotenv.heavy_release(ticket)
            return peak

        peaks = {}

        def run_and_record(label, hold_seconds):
            peaks[label] = job(label, hold_seconds)

        t1 = threading.Thread(target=run_and_record, args=("job-a", 0.5))
        t2 = threading.Thread(target=run_and_record, args=("job-b", 0.5))
        t1.start(); t2.start()
        time.sleep(0.1)
        # A third job started while both tickets are held must not get one immediately.
        t0 = time.time()
        ticket = slotenv.heavy_acquire("job-c", mode="s", timeout=5)
        waited = time.time() - t0
        slotenv.heavy_release(ticket)
        t1.join(); t2.join()
        self.assertGreaterEqual(waited, 0.2, "the third job should have queued behind the first two")
        self.assertLessEqual(max(peaks.values()), 2, "never more than SLOTENV_HEAVY_JOBS concurrently")

    def test_queue_timeout_is_bounded_and_message_names_it(self):
        t1 = slotenv.heavy_acquire("hold-1", mode="x", timeout=5)
        t2 = slotenv.heavy_acquire("hold-2", mode="x", timeout=5)
        try:
            with self.assertRaises(TimeoutError) as ctx:
                slotenv.heavy_acquire("overflow", mode="x", timeout=1)
            self.assertIn("busy, waiting for a heavy-job slot", str(ctx.exception))
        finally:
            slotenv.heavy_release(t1)
            slotenv.heavy_release(t2)

    def test_busy_count_reflects_held_tickets(self):
        self.assertEqual(slotenv.heavy_busy_count(), 0)
        t1 = slotenv.heavy_acquire("a", mode="s", timeout=5)
        self.assertEqual(slotenv.heavy_busy_count(), 1)
        slotenv.heavy_release(t1)
        self.assertEqual(slotenv.heavy_busy_count(), 0)


class TestNodeModulesCache(SlotenvTestCase):
    def _make_lockfile(self, content):
        path = os.path.join(self.tmp, "package-lock-%s.json" % abs(hash(content)))
        with open(path, "w") as fh:
            fh.write(content)
        return path

    def _make_node_modules(self, marker):
        d = os.path.join(self.tmp, "nm-%s" % marker)
        os.makedirs(os.path.join(d, "some-pkg"))
        with open(os.path.join(d, "some-pkg", "index.js"), "w") as fh:
            fh.write("marker=%s\n" % marker)
        return d

    def test_miss_when_nothing_published_yet(self):
        lock = self._make_lockfile('{"a":1}')
        self.assertIsNone(slotenv.nm_cache_get(lock))

    def test_same_lockfile_hits_after_publish(self):
        lock = self._make_lockfile('{"a":1}')
        nm = self._make_node_modules("v1")
        slotenv.nm_cache_put(nm, lock)
        cached = slotenv.nm_cache_get(lock)
        self.assertIsNotNone(cached)
        with open(os.path.join(cached, "some-pkg", "index.js")) as fh:
            self.assertIn("marker=v1", fh.read())

    def test_different_lockfile_content_is_a_different_cache_entry(self):
        lock_a = self._make_lockfile('{"a":1}')
        lock_b = self._make_lockfile('{"a":2}')
        slotenv.nm_cache_put(self._make_node_modules("va"), lock_a)
        self.assertIsNone(slotenv.nm_cache_get(lock_b), "a different lock must not see the other's cache")
        slotenv.nm_cache_put(self._make_node_modules("vb"), lock_b)
        self.assertIsNotNone(slotenv.nm_cache_get(lock_b))
        self.assertIsNotNone(slotenv.nm_cache_get(lock_a))

    def test_copy_in_is_independent_of_the_cache_entry(self):
        """A slot's copy must be a real copy, never a hardlink: writing into it must not touch the
        shared cache entry another slot with the same lockfile would read next."""
        lock = self._make_lockfile('{"a":1}')
        nm_src = self._make_node_modules("v1")
        slotenv.nm_cache_put(nm_src, lock)
        cached = slotenv.nm_cache_get(lock)

        dest = os.path.join(self.tmp, "slot-node-modules")
        slotenv.nm_cache_copy_in(cached, dest)
        with open(os.path.join(dest, "some-pkg", "index.js"), "w") as fh:
            fh.write("marker=mutated-by-a-test\n")

        with open(os.path.join(cached, "some-pkg", "index.js")) as fh:
            self.assertIn("marker=v1", fh.read(), "the cache entry must be unaffected by the slot's own writes")

    def _link(self, nm, rel, target):
        os.makedirs(os.path.dirname(os.path.join(nm, rel)), exist_ok=True)
        os.symlink(target, os.path.join(nm, rel))

    def test_a_node_modules_with_an_absolute_link_is_not_published(self):
        """2026-10-24: a postinstall in a proj-test slot (at /work) linked pinia3's vue to /work/node_modules/vue3; the
        entry was then copied into room trees mounted elsewhere, where the link dangles and 65 of 66 test files failed."""
        lock = self._make_lockfile('{"a":1}')
        nm = self._make_node_modules("abs")
        self._link(nm, "pinia3/node_modules/vue", "/work/node_modules/vue3")
        with self.assertRaises(RuntimeError) as got:
            slotenv.nm_cache_put(nm, lock)
        self.assertIn("pinia3/node_modules/vue -> /work/node_modules/vue3", str(got.exception))
        self.assertIsNone(slotenv.nm_cache_get(lock))
        self.assertEqual(os.listdir(os.path.join(slotenv.cache_root(), "node_modules")), [], "no entry, no temp directory")

    def test_relative_links_are_published(self):
        lock = self._make_lockfile('{"a":1}')
        nm = self._make_node_modules("rel")
        self._link(nm, ".bin/tool", "../some-pkg/index.js")
        self._link(nm, "sibling", "../../sibling")                  # a link out of the tree is relative too: it follows the tree
        self.assertIsNotNone(slotenv.nm_cache_put(nm, lock))
        self.assertIsNotNone(slotenv.nm_cache_get(lock))

    def test_an_entry_from_before_the_check_with_an_absolute_link_is_a_miss_and_is_removed(self):
        lock_bad, lock_good = self._make_lockfile('{"a":1}'), self._make_lockfile('{"a":2}')
        entries = {}
        for lock, target in ((lock_bad, "/work/node_modules/vue3"), (lock_good, "../vue3")):
            sha, key = slotenv.dep_key("node_modules", lock)
            d = slotenv._dep_dir("node_modules", key)
            shutil.copytree(self._make_node_modules(key[:6]), d)
            self._link(d, "pinia3/node_modules/vue", target)
            with open(os.path.join(d, ".complete"), "w") as fh:
                fh.write("%s\n100\n1700000000\n" % sha)                 # the marker as it was written before: no 4th line
            entries[lock] = d
        self.assertIsNone(slotenv.nm_cache_get(lock_bad))
        self.assertFalse(os.path.exists(entries[lock_bad]), "a bad entry must not be served to the next install either")
        self.assertEqual(slotenv.nm_cache_get(lock_good), entries[lock_good])

    def test_a_composer_vendor_is_mounted_where_it_was_installed_and_is_not_checked(self):
        lock = self._make_lockfile('{"c":1}')
        tmp = slotenv.dep_cache_begin("composer", lock, "php83")
        self._link(tmp, "acme/lib", "/app/libs/lib")
        self.assertTrue(slotenv.dep_cache_commit("composer", lock, "php83", tmp))
        self.assertIsNotNone(slotenv.dep_cache_get("composer", lock, "php83"))

    def test_publish_does_not_overwrite_an_existing_entry(self):
        lock = self._make_lockfile('{"a":1}')
        slotenv.nm_cache_put(self._make_node_modules("first"), lock)
        slotenv.nm_cache_put(self._make_node_modules("second"), lock)
        cached = slotenv.nm_cache_get(lock)
        with open(os.path.join(cached, "some-pkg", "index.js")) as fh:
            self.assertIn("marker=first", fh.read())


class TestPortAllocation(SlotenvTestCase):
    def test_two_slots_get_distinct_ports(self):
        p1 = slotenv.port_alloc("pie-js", "future")
        p2 = slotenv.port_alloc("pie-js", "task-42")
        self.assertNotEqual(p1, p2)
        self.assertTrue(27500 <= p1 <= 27599)
        self.assertTrue(27500 <= p2 <= 27599)

    def test_same_slot_is_idempotent(self):
        p1 = slotenv.port_alloc("pie-js", "future")
        p2 = slotenv.port_alloc("pie-js", "future")
        self.assertEqual(p1, p2)

    def test_release_frees_the_port_for_reuse(self):
        p1 = slotenv.port_alloc("pie-js", "future")
        slotenv.port_release("pie-js", "future")
        p2 = slotenv.port_alloc("pie-js", "other-key")
        # Not asserting p1 == p2 (allocation order may pick any free port), only that release actually
        # removed the record so the range does not silently exhaust.
        recorded = os.listdir(slotenv._port_dir())
        self.assertNotIn(slotenv.slot_name("pie-js", "future"), recorded)
        self.assertIn(slotenv.slot_name("pie-js", "other-key"), recorded)


class TestResetLifecycle(SlotenvTestCase):
    def _git(self, *args, cwd):
        got = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True)
        self.assertEqual(got.returncode, 0, got.stderr)
        return got.stdout

    def _make_git_slot(self, project="pie-js", key="future"):
        d = slotenv.slot_dir(project, key)
        os.makedirs(d)
        self._git("init", "-q", cwd=d)
        self._git("config", "user.email", "t@example.com", cwd=d)
        self._git("config", "user.name", "t", cwd=d)
        with open(os.path.join(d, "tracked.txt"), "w") as fh:
            fh.write("clean head\n")
        os.makedirs(os.path.join(d, "node_modules", "pkg"))
        with open(os.path.join(d, "node_modules", "pkg", "index.js"), "w") as fh:
            fh.write("installed\n")
        self._git("add", "tracked.txt", cwd=d)
        self._git("commit", "-q", "-m", "clean head", cwd=d)
        return d

    def test_reset_restores_tracked_files_removes_untracked_keeps_node_modules(self):
        d = self._make_git_slot()
        with open(os.path.join(d, "tracked.txt"), "w") as fh:
            fh.write("dirtied by a room\n")
        with open(os.path.join(d, "junk.txt"), "w") as fh:
            fh.write("leftover\n")

        slotenv.reset_slot("pie-js", "future")

        with open(os.path.join(d, "tracked.txt")) as fh:
            self.assertEqual(fh.read(), "clean head\n")
        self.assertFalse(os.path.exists(os.path.join(d, "junk.txt")))
        self.assertTrue(os.path.exists(os.path.join(d, "node_modules", "pkg", "index.js")),
                        "reset (not --full) must keep node_modules - that is the whole point of the cache")

    def test_reset_full_wipes_the_slot_entirely(self):
        d = self._make_git_slot()
        self.assertTrue(os.path.isdir(d))
        slotenv.reset_slot("pie-js", "future", full=True)
        self.assertFalse(os.path.exists(d))


class TestGc(SlotenvTestCase):
    """The sweep every rig-test-env run (and the hourly unit) starts with: TTL, then the least recently used past
    the cap, never a slot a run holds, never a path outside the slots root. Temp dirs only."""

    def _age_slot(self, project, key, hours_old, size=0):
        d = slotenv.slot_dir(project, key)
        os.makedirs(d, exist_ok=True)
        slotenv.write_meta(project, key, kind="test")
        if size:
            with open(os.path.join(d, "blob"), "wb") as fh:
                fh.write(b"x" * size)
        meta_path = slotenv.slot_meta_path(project, key)
        with open(meta_path) as fh:
            meta = json.load(fh)
        meta["last_used"] = slotenv._now() - int(hours_old * 3600)
        with open(meta_path, "w") as fh:
            json.dump(meta, fh)
        return d

    def _names(self, removed):
        return sorted(name for name, _why in removed)

    def test_ttl_removes_only_slots_idle_past_it(self):
        self._age_slot("pie-js", "stale", hours_old=3)
        self._age_slot("pie-js", "fresh", hours_old=1)
        removed = slotenv.gc(ttl_hours=2, max_gb=100)
        self.assertEqual(self._names(removed), [slotenv.slot_name("pie-js", "stale")])
        self.assertFalse(os.path.exists(slotenv.slot_dir("pie-js", "stale")))
        self.assertTrue(os.path.exists(slotenv.slot_dir("pie-js", "fresh")))

    def test_dry_run_reports_without_removing(self):
        self._age_slot("pie-js", "stale", hours_old=30)
        removed = slotenv.gc(ttl_hours=2, max_gb=100, dry_run=True)
        self.assertEqual(self._names(removed), [slotenv.slot_name("pie-js", "stale")])
        self.assertTrue(os.path.exists(slotenv.slot_dir("pie-js", "stale")), "dry-run must not remove anything")

    def test_over_the_cap_the_least_recently_used_go_first_and_only_as_many_as_needed(self):
        for key, hours in (("oldest", 1.5), ("middle", 1.0), ("newest", 0.1)):
            self._age_slot("pie-js", key, hours_old=hours, size=1000)
        removed = slotenv.gc(ttl_hours=2, max_gb=2500 / 1e9)       # 3000 bytes against a 2500-byte cap
        self.assertEqual([name for name, _ in removed], [slotenv.slot_name("pie-js", "oldest")])
        self.assertTrue(os.path.exists(slotenv.slot_dir("pie-js", "middle")))
        self.assertTrue(os.path.exists(slotenv.slot_dir("pie-js", "newest")))
        removed = slotenv.gc(ttl_hours=2, max_gb=1500 / 1e9)
        self.assertEqual([name for name, _ in removed], [slotenv.slot_name("pie-js", "middle")])

    def test_a_slot_a_run_holds_survives_its_age_and_the_cap(self):
        self._age_slot("pie-js", "busy", hours_old=50, size=5000)
        self._age_slot("pie-js", "idle", hours_old=50, size=5000)
        with slotenv.slot_lock("pie-js", "busy"):
            removed = slotenv.gc(ttl_hours=2, max_gb=1 / 1e9)
        self.assertEqual(self._names(removed), [slotenv.slot_name("pie-js", "idle")])
        self.assertTrue(os.path.exists(slotenv.slot_dir("pie-js", "busy")))
        # the run ended: the next sweep may take it
        self.assertEqual(self._names(slotenv.gc(ttl_hours=2, max_gb=100)), [slotenv.slot_name("pie-js", "busy")])

    def test_remove_refuses_a_busy_slot_and_deletes_nothing(self):
        d = self._age_slot("pie-js", "busy", hours_old=0)
        with slotenv.slot_lock("pie-js", "busy"):
            with self.assertRaises(slotenv.SlotBusy):
                slotenv.remove_slot(slotenv.slot_name("pie-js", "busy"))
        self.assertTrue(os.path.isdir(d))

    def test_remove_deletes_the_directory_the_port_and_the_lock_file(self):
        d = self._age_slot("pie-js", "gone", hours_old=0, size=10)
        name = slotenv.slot_name("pie-js", "gone")
        slotenv.port_alloc("pie-js", "gone")
        with slotenv.slot_lock("pie-js", "gone"):
            pass
        slotenv.remove_slot(name)
        self.assertFalse(os.path.exists(d))
        self.assertFalse(os.path.exists(os.path.join(self.root, ".ports", name)))
        self.assertFalse(os.path.exists(os.path.join(self.root, ".locks", name + ".lock")))

    def test_remove_retires_a_git_worktree_slot_and_its_branch(self):
        canonical = os.path.join(self.tmp, "canonical")
        os.makedirs(canonical)
        for args in (("init", "-q", "-b", "main"), ("config", "user.email", "t@t"), ("config", "user.name", "t")):
            subprocess.run(["git", "-C", canonical] + list(args), check=True)
        with open(os.path.join(canonical, "f"), "w") as fh:
            fh.write("x")
        subprocess.run(["git", "-C", canonical, "add", "f"], check=True)
        subprocess.run(["git", "-C", canonical, "commit", "-q", "-m", "c"], check=True)
        d = slotenv.create_from_branch("pie-js", "wt", canonical, "main")
        slotenv.remove_slot(slotenv.slot_name("pie-js", "wt"))
        self.assertFalse(os.path.exists(d))
        out = subprocess.run(["git", "-C", canonical, "worktree", "list"], capture_output=True, text=True).stdout
        self.assertNotIn("pie-js__wt", out)
        branches = subprocess.run(["git", "-C", canonical, "branch", "--list", "slot/*"], capture_output=True,
                                  text=True).stdout
        self.assertEqual(branches.strip(), "")

    def test_a_link_slot_loses_the_link_and_never_the_tree_it_points_at(self):
        tree = os.path.join(self.tmp, "somebodys-tree")
        os.makedirs(tree)
        with open(os.path.join(tree, "keep"), "w") as fh:
            fh.write("x")
        slotenv.create_from_worktree("pie-js", "link", tree)
        slotenv.remove_slot(slotenv.slot_name("pie-js", "link"))
        self.assertFalse(os.path.lexists(slotenv.slot_dir("pie-js", "link")))
        self.assertTrue(os.path.exists(os.path.join(tree, "keep")))

    def test_paths_outside_the_slots_root_are_refused_and_nothing_is_deleted(self):
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        for bad in ("../outside", outside, "..", ".", "", ".locks", "a/b", ".ports"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                slotenv.remove_slot(bad)
        self.assertTrue(os.path.isdir(outside))
        self.assertTrue(os.path.isdir(self.root))

    def test_a_cut_off_bundle_is_swept_but_a_fresh_one_is_not(self):
        old, fresh = os.path.join(self.root, ".tmp-old.bundle"), os.path.join(self.root, ".tmp-fresh.bundle")
        for p in (old, fresh):
            open(p, "w").close()
        os.utime(old, (time.time() - 7200, time.time() - 7200))
        slotenv.gc(ttl_hours=2, max_gb=100)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(fresh))

    def test_the_limits_are_the_registrys_when_it_answers_and_the_constants_when_it_does_not(self):
        self.assertEqual(slotenv.slot_limits(), (slotenv.SLOT_TTL_HOURS, slotenv.SLOTS_MAX_GB))
        self.assertEqual((slotenv.SLOT_TTL_HOURS, slotenv.SLOTS_MAX_GB, slotenv.MIN_FREE_GB), (2, 8, 10))
        with mock.patch.object(slotenv, "setting", lambda key, fallback: {"tests.slot_ttl_hours": 5,
                                                                          "tests.slots_max_gb": 3}[key]):
            self.assertEqual(slotenv.slot_limits(), (5, 3))

    def test_a_missing_registry_falls_back_to_the_constant(self):
        os.environ["SLOTENV_RIGCORE"] = os.path.join(self.tmp, "no-rigcore")
        with mock.patch.dict(sys.modules, {"rigcore": None, "rigcore.common": None, "rigcore.common.settings": None}):
            self.assertEqual(_REAL_SETTING("tests.slots_max_gb", 8), 8)

    def test_usage_counts_bytes_slots_and_the_cap(self):
        self._age_slot("pie-js", "a", hours_old=0, size=1000)
        self._age_slot("pie-js", "b", hours_old=0, size=500)
        used, cap, count = slotenv.usage()
        self.assertTrue(1500 <= used < 2500, used)       # the meta file is a few hundred bytes
        self.assertEqual((cap, count), (slotenv.SLOTS_MAX_GB * 1e9, 2))


class TestFreeSpaceGuard(SlotenvTestCase):
    def test_a_start_is_refused_with_a_clear_message_when_the_disk_has_too_little_free(self):
        usage = types.SimpleNamespace(free=5 * 10**9)
        with mock.patch.object(shutil, "disk_usage", return_value=usage):
            with self.assertRaises(RuntimeError) as ctx:
                slotenv.ensure_free_space()
        self.assertIn("only 5.0 GB free", str(ctx.exception))
        self.assertIn("need 10 GB", str(ctx.exception))

    def test_a_start_goes_ahead_with_enough_free_space(self):
        usage = types.SimpleNamespace(free=20 * 10**9)
        with mock.patch.object(shutil, "disk_usage", return_value=usage):
            slotenv.ensure_free_space()

    def test_the_run_gc_comes_before_the_refusal_and_a_refused_run_creates_no_slot(self):
        import importlib.machinery
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks",
                            "app-host-scripts", "rig-test-env")
        loader = importlib.machinery.SourceFileLoader("rig_test_env_under_test", path)
        spec = importlib.util.spec_from_loader("rig_test_env_under_test", loader)
        rte = importlib.util.module_from_spec(spec)
        loader.exec_module(rte)
        order = []
        def refuse():
            order.append("space")
            raise RuntimeError("only 1.0 GB free")

        with mock.patch.object(slotenv, "gc", lambda: order.append("gc") or []), \
                mock.patch.object(slotenv, "ensure_free_space", refuse):
            with self.assertRaises(RuntimeError):
                rte.run("1", "refused", None, False, False)
        self.assertEqual(order, ["gc", "space"])
        self.assertFalse(os.path.exists(slotenv.slot_dir(rte.PROJECT, "refused")))


class TestLifecycleVerbs(SlotenvTestCase):
    """The verbs both front-ends (`proj-test`, `rig-test-env`) expose, shared in slotenv.lifecycle_main."""

    def _slot(self, project, key):
        d = slotenv.slot_dir(project, key)
        os.makedirs(d)
        slotenv.write_meta(project, key, kind="test")
        return d

    def _run(self, *argv, **kw):
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = slotenv.lifecycle_main(["fe"] + list(argv), **kw)
        return rc, buf.getvalue()

    def test_status_lists_only_the_front_ends_project_and_the_caches(self):
        self._slot("free-llm-rig", "a")
        self._slot("pie-js", "b")
        rc, out = self._run("status", "--json", default_project="free-llm-rig")
        data = json.loads(out)
        self.assertEqual([s["key"] for s in data["slots"]], ["a"])
        self.assertIn("caches", data)

    def test_status_table_prints(self):
        self._slot("pie-js", "b")
        rc, out = self._run("status")
        self.assertEqual(rc, 0)
        self.assertIn("pie-js__b", out)
        self.assertIn("caches:", out)

    def test_reset_uses_default_project_and_needs_a_slot(self):
        d = self._slot("free-llm-rig", "a")
        rc, _ = self._run("reset", default_project="free-llm-rig")
        self.assertEqual(rc, 2)
        rc, out = self._run("reset", "--slot", "a", "--full", default_project="free-llm-rig")
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(d))

    def test_reset_all_needs_yes_then_wipes_slots_and_caches(self):
        d = self._slot("pie-js", "b")
        os.makedirs(os.path.join(self.cache, "node_modules", "x"))
        rc, _ = self._run("reset", "--all")
        self.assertEqual(rc, 2)
        self.assertTrue(os.path.exists(d))
        rc, _ = self._run("reset", "--all", "--yes")
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(d))
        self.assertEqual(os.listdir(self.cache), [])

    def test_remove_verb_deletes_the_slot_and_is_refused_while_a_run_holds_it(self):
        d = self._slot("free-llm-rig", "a")
        with slotenv.slot_lock("free-llm-rig", "a"):
            rc, out = self._run("remove", "--slot", "a", default_project="free-llm-rig")
            self.assertEqual(rc, 3)
            self.assertIn("in use", out)
            self.assertTrue(os.path.isdir(d))
        rc, out = self._run("remove", "--slot", "a", default_project="free-llm-rig")
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(d))
        rc, _ = self._run("remove", default_project="free-llm-rig")
        self.assertEqual(rc, 2)

    def test_usage_verb_prints_json_the_storage_guard_reads(self):
        self._slot("pie-js", "b")
        rc, out = self._run("usage", "--json")
        data = json.loads(out)
        self.assertEqual((rc, data["slots"], data["cap_bytes"]), (0, 1, slotenv.SLOTS_MAX_GB * 10**9))
        self.assertGreater(data["used_bytes"], 0)

    def test_gc_verb_dry_run(self):
        self._slot("pie-js", "old")
        meta = slotenv.slot_meta_path("pie-js", "old")
        with open(meta) as fh:
            m = json.load(fh)
        m["last_used"] = slotenv._now() - 40 * 86400
        with open(meta, "w") as fh:
            json.dump(m, fh)
        rc, out = self._run("gc", "--days", "14", "--dry-run")
        self.assertIn("would remove pie-js__old", out)


def _load_proj_test():
    import importlib.machinery
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks",
                        "app-host-scripts", "proj-test")
    loader = importlib.machinery.SourceFileLoader("proj_test_under_test", path)
    spec = importlib.util.spec_from_loader("proj_test_under_test", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class TestProjectSlug(SlotenvTestCase):
    def test_slashed_project_and_its_alias_share_one_slug_with_no_slash(self):
        pt = _load_proj_test()
        pt.PROJECTS = os.path.join(self.tmp, "Domains")
        pdir = os.path.join(pt.PROJECTS, "components", "pie-js")
        self.assertEqual(pt.project_slug("components/pie-js", pdir), "pie-js")
        self.assertEqual(pt.project_slug("pie-js", pdir), "pie-js")
        self.assertEqual(pt.project_slug("x/y", os.path.join(pt.PROJECTS, "x", "y")), "x__y")

    def test_heavy_ticket_label_with_a_slash_does_not_break_the_ticket_path(self):
        ticket = slotenv.heavy_acquire("proj-test:components/pie-js:unit", mode="s")
        try:
            self.assertIn("components__pie-js", ticket.id)
            self.assertNotIn("/", ticket.id)
        finally:
            slotenv.heavy_release(ticket)


class TestE2eSeats(SlotenvTestCase):
    def _holder(self, hold_s):
        code = ("import sys,time; sys.path.insert(0,%r); import slotenv; s=slotenv.e2e_seat_acquire(seats=2); "
                "print(s.index, flush=True); time.sleep(%s)" % (os.path.dirname(slotenv.__file__), hold_s))
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=dict(os.environ))
        p.stdout.readline()
        return p

    def test_n_holders_proceed_and_the_next_waits_until_one_releases(self):
        a = slotenv.e2e_seat_acquire(seats=2)
        b = slotenv.e2e_seat_acquire(seats=2)
        self.assertEqual({a.index, b.index}, {0, 1})
        told = []
        got = []
        t = threading.Thread(target=lambda: got.append(
            slotenv.e2e_seat_acquire(on_wait=told.append, poll=0.05, seats=2)))
        t.start()
        time.sleep(0.4)
        self.assertEqual((got, told), ([], [2]))   # waiting, told exactly once
        a.release()
        t.join(5)
        self.assertEqual(got[0].index, a.index)
        for s in (b, got[0]):
            s.release()

    def test_a_killed_holder_frees_its_seat(self):
        p1, p2 = self._holder(60), self._holder(60)
        try:
            with self.assertRaises(Exception):
                self._try_third()
            p1.kill()
            p1.wait()
            seat = slotenv.e2e_seat_acquire(poll=0.05, seats=2)
            seat.release()
        finally:
            p1.kill()
            p2.kill()

    def _try_third(self):
        told = []

        def stop(n):
            told.append(n)
            raise RuntimeError("would wait")
        slotenv.e2e_seat_acquire(on_wait=stop, poll=0.05, seats=2)

    def test_the_setting_sets_the_seat_count_and_default_is_two(self):
        self.assertEqual(slotenv.e2e_seats(), 2)
        with mock.patch.object(slotenv, "setting", lambda key, fb: 1 if key == "tests.e2e_seats" else fb):
            self.assertEqual(slotenv.e2e_seats(), 1)
            s = slotenv.e2e_seat_acquire()
            with self.assertRaises(RuntimeError):
                self._try_third_default()
            s.release()

    def _try_third_default(self):
        def stop(n):
            raise RuntimeError(n)
        slotenv.e2e_seat_acquire(on_wait=stop, poll=0.05)

    def test_only_e2e_suites_take_a_seat(self):
        """The node runner of a slot (packnode.py, builtin:node since toolchain packs s6) takes a seat for its e2e suites only."""
        import packnode
        with open(os.path.join(os.path.dirname(slotenv.__file__), "packnode.py")) as fh:
            self.assertIn('if suite.startswith("e2e"):', fh.read())
        self.assertTrue(all(n.startswith("e2e") for n in packnode.E2E_PROJECTS))
        self.assertEqual([n for n in packnode.SUITES if n.startswith("e2e")], sorted(packnode.E2E_PROJECTS))


class TestMobileSuiteIsCapped(SlotenvTestCase):
    def test_both_e2e_suites_run_under_sk_runs_hard_memory_cap(self):
        """Design D3 (s6): e2e-desktop and e2e-mobile run under the caps sk-run's component e2e has - 3 GB = swap, no swap escape."""
        import packnode
        self.assertIn("e2e-mobile", packnode.SUITES)
        self.assertEqual(packnode.E2E_PROJECTS["e2e-mobile"], "skip")          # pwselect's mobile projects: the ones a room never runs
        self.assertEqual(packnode.E2E_PROJECTS["e2e-desktop"], "project")
        caps = list(packnode.E2E_CAPS)
        self.assertEqual(caps[caps.index("--memory") + 1], caps[caps.index("--memory-swap") + 1])
        self.assertEqual(packnode.SUITES["e2e-mobile"]["heavy"], "x")
        self.assertEqual(packnode.SUITES["e2e-mobile"]["verb"], "", "a room never runs the mobile suite")

    def test_other_spellings_of_the_mobile_suite_are_refused(self):
        pt = _load_proj_test()
        for name in ("mobile", "e2e:mobile", "test:e2e:mobile"):
            with self.assertRaises(SystemExit):
                pt.main(["pie-js", name, "--slot", "k"])


class TestSyncBranchSlot(SlotenvTestCase):
    def _git(self, *args, cwd):
        got = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True)
        self.assertEqual(got.returncode, 0, got.stderr)
        return got.stdout.strip()

    def _commit(self, repo, name, text):
        with open(os.path.join(repo, name), "w") as fh:
            fh.write(text)
        self._git("add", name, cwd=repo)
        self._git("commit", "-q", "-m", text, cwd=repo)
        return self._git("rev-parse", "HEAD", cwd=repo)

    def setUp(self):
        super().setUp()
        self.origin = os.path.join(self.tmp, "origin")
        self.canon = os.path.join(self.tmp, "canon")
        os.makedirs(self.origin)
        self._git("init", "-q", "-b", "future", cwd=self.origin)
        for c in (self.origin,):
            self._git("config", "user.email", "t@example.com", cwd=c)
            self._git("config", "user.name", "t", cwd=c)
        self.future1 = self._commit(self.origin, "a.txt", "future one\n")
        self._git("checkout", "-q", "-b", "task/x", cwd=self.origin)
        self.task1 = self._commit(self.origin, "a.txt", "task one\n")
        self._git("checkout", "-q", "future", cwd=self.origin)
        self._git("config", "receive.denyCurrentBranch", "ignore", cwd=self.origin)
        self._git("clone", "-q", self.origin, self.canon, cwd=self.tmp)
        self._git("config", "user.email", "t@example.com", cwd=self.canon)
        self._git("config", "user.name", "t", cwd=self.canon)
        self._git("checkout", "-q", "--detach", cwd=self.canon)  # `future` must be free for the slot

    def _sha(self):
        return self._git("rev-parse", "HEAD", cwd=slotenv.slot_dir("pie-js", "k"))

    def test_existing_slot_follows_a_new_branch(self):
        slotenv.create_from_branch("pie-js", "k", self.canon, "future")
        self.assertEqual(slotenv.sync_branch_slot("pie-js", "k", "future"), self.future1)
        self.assertEqual(slotenv.sync_branch_slot("pie-js", "k", "task/x"), self.task1)
        self.assertEqual(self._sha(), self.task1)
        self.assertEqual(slotenv.sync_branch_slot("pie-js", "k", "future"), self.future1)
        self.assertEqual(self._sha(), self.future1)

    def test_existing_slot_follows_the_same_branch_moving_forward(self):
        slotenv.create_from_branch("pie-js", "k", self.canon, "future")
        slotenv.sync_branch_slot("pie-js", "k", "future")
        future2 = self._commit(self.origin, "a.txt", "future two\n")
        self.assertEqual(slotenv.sync_branch_slot("pie-js", "k", "future"), future2)
        self.assertEqual(self._sha(), future2)

    def test_unknown_branch_is_refused(self):
        slotenv.create_from_branch("pie-js", "k", self.canon, "future")
        with self.assertRaises(RuntimeError):
            slotenv.sync_branch_slot("pie-js", "k", "no/such")

    def _mirror(self):
        """A second remote the canonical repo knows, like pie-js's /srv/git mirror beside a GitHub origin."""
        mirror = os.path.join(self.tmp, "mirror")
        self._git("clone", "-q", "--bare", self.origin, mirror, cwd=self.tmp)
        self._git("remote", "add", "mirror", mirror, cwd=self.canon)
        work = os.path.join(self.tmp, "work")
        self._git("clone", "-q", "-b", "task/x", mirror, work, cwd=self.tmp)
        self._git("config", "user.email", "t@example.com", cwd=work)
        self._git("config", "user.name", "t", cwd=work)
        return work

    def test_a_branch_pushed_only_to_another_remote_is_tested_at_its_tip_not_a_stale_local_copy(self):
        work = self._mirror()
        self._git("fetch", "-q", "origin", "task/x:task/x", cwd=self.canon)       # a stale local copy, as an agent left it
        task2 = self._commit(work, "a.txt", "task two\n")
        self._git("push", "-q", "origin", "task/x", cwd=work)                      # `origin` of the work clone is the mirror
        slotenv.create_from_branch("pie-js", "k", self.canon, "future")
        self.assertEqual(slotenv.sync_branch_slot("pie-js", "k", "task/x"), task2)
        self.assertEqual(self._sha(), task2)

    def test_a_slot_can_be_created_for_a_branch_only_another_remote_has(self):
        work = self._mirror()
        task2 = self._commit(work, "a.txt", "task two\n")
        self._git("checkout", "-q", "-b", "op/only-on-mirror", cwd=work)
        only = self._commit(work, "a.txt", "mirror only\n")
        self._git("push", "-q", "origin", "op/only-on-mirror", cwd=work)
        slotenv.create_from_branch("pie-js", "k", self.canon, "op/only-on-mirror")
        self.assertEqual(slotenv.sync_branch_slot("pie-js", "k", "op/only-on-mirror"), only)
        self.assertNotEqual(only, task2)

    def test_remotes_whose_copies_of_a_branch_diverged_are_refused(self):
        work = self._mirror()
        self._commit(work, "a.txt", "mirror side\n")
        self._git("push", "-q", "origin", "task/x", cwd=work)
        self._git("checkout", "-q", "task/x", cwd=self.origin)
        self._commit(self.origin, "a.txt", "origin side\n")
        self._git("checkout", "-q", "future", cwd=self.origin)
        slotenv.create_from_branch("pie-js", "k", self.canon, "future")
        with self.assertRaises(RuntimeError) as said:
            slotenv.sync_branch_slot("pie-js", "k", "task/x")
        self.assertIn("differs between remotes", str(said.exception))


if __name__ == "__main__":
    unittest.main()
