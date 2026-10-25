"""Every project can test from a room tree, stages A and B (docs/research/2026-10-11-every-project-can-test-from-a-room-tree.md).

A: dependencies a room tree borrows (the canonical PHP vendor/, the shared node volume) are only right when they were
installed from the lock the tree names; a test verb refuses otherwise and names install_deps, never installs itself.
B: `install --in=<key>` for PHP is composer install from the tree's own composer.lock into a keyed cache (lock hash +
toolchain NAME), under a cap and a free-space floor, first writer wins, verified on a hit.

The cache is exercised through slotenv itself; sk-run's bash helpers are cut out of the real file and run in bash.
"""
import os
import re
import subprocess
import sys
import time

import pytest

import conftest
import skrun_src
from test_check_measurable_before_dispatch import _src, _write
from test_slotenv import SlotenvTestCase, slotenv

SK = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-run")
SLOTENV_PY = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "slotenv.py")


def _lock(tmp, name, text):
    path = os.path.join(str(tmp), name)
    with open(path, "w") as fh:
        fh.write(text)
    return path


class TestKeyedCache(SlotenvTestCase):
    def _entry(self, lock, toolchain, marker="x"):
        tmp = slotenv.dep_cache_begin("composer", lock, toolchain)
        with open(os.path.join(tmp, "autoload.php"), "w") as fh:
            fh.write("<?php // %s\n" % marker)
        return slotenv.dep_cache_commit("composer", lock, toolchain, tmp)

    def test_a_composer_entry_is_keyed_by_lock_and_toolchain_name(self):
        lock = _lock(self.tmp, "a.lock", '{"a":1}')
        self.assertIsNone(slotenv.dep_cache_get("composer", lock, "php83"))
        entry = self._entry(lock, "php83")
        self.assertEqual(slotenv.dep_cache_get("composer", lock, "php83"), entry)
        self.assertIsNone(slotenv.dep_cache_get("composer", lock, "kontrl-app"), "another toolchain is another entry")
        self.assertIsNone(slotenv.dep_cache_get("composer", _lock(self.tmp, "b.lock", '{"a":2}'), "php83"))
        with self.assertRaises(ValueError):
            slotenv.dep_cache_get("composer", lock)             # a composer entry with no toolchain would be ambiguous

    def test_first_writer_wins_and_nothing_is_left_behind(self):
        lock = _lock(self.tmp, "a.lock", '{"a":1}')
        first = self._entry(lock, "php83", "first")
        second = self._entry(lock, "php83", "second")
        self.assertEqual(first, second)
        with open(os.path.join(first, "autoload.php")) as fh:
            self.assertIn("first", fh.read())
        self.assertEqual([n for n in os.listdir(os.path.dirname(first)) if ".tmp-" in n], [])

    def test_a_hit_is_verified_against_the_lock_in_the_marker(self):
        lock = _lock(self.tmp, "a.lock", '{"a":1}')
        entry = self._entry(lock, "php83")
        marker = os.path.join(entry, ".complete")
        with open(marker, "w") as fh:
            fh.write("%s\n1\n1\n" % ("0" * 64))                  # an entry recorded for another lock
        self.assertIsNone(slotenv.dep_cache_get("composer", lock, "php83"))
        os.remove(marker)                                        # a half-written one
        self.assertIsNone(slotenv.dep_cache_get("composer", lock, "php83"))

    def test_the_node_entries_written_before_the_marker_carried_the_hash_still_hit(self):
        lock = _lock(self.tmp, "p.lock", '{"n":1}')
        sha = slotenv._lockfile_hash(lock)
        d = os.path.join(self.cache, "node_modules", sha)
        os.makedirs(os.path.join(d, "x"))
        with open(os.path.join(d, ".complete"), "w") as fh:
            fh.write("1790000000\n")
        self.assertEqual(slotenv.nm_cache_get(lock), d)

    def test_least_recently_used_goes_first_past_the_cap_and_a_recent_one_stays(self):
        locks = [_lock(self.tmp, "%d.lock" % i, '{"i":%d}' % i) for i in range(3)]
        entries = [self._entry(lock, "php83") for lock in locks]
        for i, entry in enumerate(entries):                      # each is 100 bytes by the marker; used 1h, 2h, 3h ago
            marker = os.path.join(entry, ".complete")
            sha = slotenv._lockfile_hash(locks[i])
            with open(marker, "w") as fh:
                fh.write("%s\n%d\n1\n" % (sha, 100))
            os.utime(marker, (time.time() - 3600 * (3 - i), time.time() - 3600 * (3 - i)))
        removed = slotenv.dep_cache_gc(max_gb=150 / 1e9)         # 300 bytes against a 150-byte cap
        self.assertEqual([r[0].split("/")[0] for r in removed], ["composer", "composer"])
        self.assertFalse(os.path.exists(entries[0]) or os.path.exists(entries[1]))
        self.assertTrue(os.path.exists(entries[2]))
        fresh = self._entry(_lock(self.tmp, "n.lock", '{"n":1}'), "php83")
        slotenv.dep_cache_gc(max_gb=0)
        self.assertFalse(os.path.exists(entries[2]), "an hour idle is past the busy window")
        self.assertTrue(os.path.exists(fresh), "an entry read just now may be mounted into a running container")

    def test_gc_covers_the_dependency_cache_and_a_dry_run_removes_nothing(self):
        lock = _lock(self.tmp, "a.lock", '{"a":1}')
        entry = self._entry(lock, "php83")
        old = time.time() - 4 * 3600
        os.utime(os.path.join(entry, ".complete"), (old, old))
        os.environ["SLOTENV_DEP_CACHE_GB"] = "0"
        try:
            self.assertEqual([n for n, _w in slotenv.gc(ttl_hours=2, max_gb=100, dry_run=True)], ["composer/" + os.path.basename(entry)])
            self.assertTrue(os.path.exists(entry))
            self.assertEqual([n for n, _w in slotenv.gc(ttl_hours=2, max_gb=100)], ["composer/" + os.path.basename(entry)])
            self.assertFalse(os.path.exists(entry))
        finally:
            del os.environ["SLOTENV_DEP_CACHE_GB"]

    def test_a_put_is_refused_when_the_disk_is_short_and_nothing_is_started(self):
        lock = _lock(self.tmp, "a.lock", '{"a":1}')
        os.environ["SLOTENV_DEP_MIN_FREE_GB"] = "99999999"
        try:
            with self.assertRaises(RuntimeError) as why:
                slotenv.dep_cache_begin("composer", lock, "php83")
            self.assertIn("free", str(why.exception))
            self.assertFalse(os.path.exists(os.path.join(self.cache, "composer")))
        finally:
            os.environ["SLOTENV_DEP_MIN_FREE_GB"] = "0"

    def test_the_command_line_does_what_sk_run_needs(self):
        lock = _lock(self.tmp, "a.lock", '{"a":1}')
        env = dict(os.environ, PYTHONPATH=conftest.GATEWAY_LIB)      # slotenv imports rigconf, which reads with core/lib's envfile

        def cli(*args):
            return subprocess.run([sys.executable, SLOTENV_PY, "deps", *args], env=env, capture_output=True, text=True)

        assert cli("get", "composer", lock, "php83").stdout == ""
        tmp = cli("begin", "composer", lock, "php83").stdout.strip()
        assert os.path.isdir(tmp)
        with open(os.path.join(tmp, "autoload.php"), "w") as fh:
            fh.write("<?php")
        done = cli("commit", "composer", lock, "php83", tmp).stdout.strip()
        assert cli("get", "composer", lock, "php83").stdout.strip() == done
        gone = cli("begin", "composer", lock, "other").stdout.strip()
        assert cli("abort", gone).returncode == 0 and not os.path.exists(gone)
        assert cli("abort", done).returncode == 3, "abort only ever removes a temp directory"
        assert os.path.isdir(done)


# ----- sk-run's helpers, cut out of the real file and run in bash --------------------------------------------------

def _helpers():
    sk = skrun_src.lib("tools")
    return sk[sk.index("lock_sha() {"):sk.index("# One container for one call. The whole components directory")]


def _bash(tmp_path, body, cache):
    script = tmp_path / "run.sh"
    script.write_text("deny() { echo \"DENIED: $1\" >&2; exit 2; }\n"
                      "docker() { echo \"$@\" >> \"$DOCKER_LOG\"; echo \"$VOLUME\"; }\n"
                      + _helpers() + body)
    env = dict(os.environ, PYTHONPATH=conftest.GATEWAY_LIB, SLOTENV=SLOTENV_PY, SLOTENV_CACHE=str(cache), SLOTENV_DEP_MIN_FREE_GB="0",
               DOCKER_LOG=str(tmp_path / "docker.log"), VOLUME=str(tmp_path / "vol"))
    return subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)


def _php_trees(tmp_path, tree_lock, canon_lock="CANON"):
    canon, tree = tmp_path / "canon", tmp_path / "tree"
    _write(canon, "composer.lock", canon_lock)
    _write(canon, "vendor/autoload.php", "<?php")
    _write(tree, "composer.lock", tree_lock)
    return canon, tree


def test_the_canonical_vendor_stands_in_only_for_the_lock_it_was_installed_from(tmp_path):
    canon, tree = _php_trees(tmp_path, "CANON")
    got = _bash(tmp_path, 'vendor_provider "%s" "%s" php83' % (tree, canon), tmp_path / "cache")
    assert got.stdout.strip() == "%s/vendor" % canon
    assert not os.path.exists(tmp_path / "docker.log"), "an unchanged lock costs a hash and nothing else"


def test_a_lock_the_canonical_vendor_was_not_made_from_gets_nothing_until_it_is_installed(tmp_path):
    canon, tree = _php_trees(tmp_path, "BRANCH CHANGED THE LOCK")
    cache = tmp_path / "cache"
    assert _bash(tmp_path, 'vendor_provider "%s" "%s" php83' % (tree, canon), cache).stdout.strip() == ""
    # install --in publishes an entry for the tree's own lock and toolchain: now that one is the provider
    entry = _bash(tmp_path, 'T="$(python3 "$SLOTENV" deps begin composer "%s/composer.lock" php83)" && touch "$T/autoload.php" && '
                            'python3 "$SLOTENV" deps commit composer "%s/composer.lock" php83 "$T"' % (tree, tree), cache).stdout.strip()
    assert entry and os.path.isfile(os.path.join(entry, "autoload.php"))
    assert _bash(tmp_path, 'vendor_provider "%s" "%s" php83' % (tree, canon), cache).stdout.strip() == entry
    assert _bash(tmp_path, 'vendor_provider "%s" "%s" php82' % (tree, canon), cache).stdout.strip() == "", "another toolchain, another key"


def test_the_message_names_install_deps_and_the_node_guard_denies_a_changed_lock_but_never_an_install(tmp_path):
    canon, tree = tmp_path / "canon", tmp_path / "tree"
    _write(canon, "package-lock.json", "CANON")
    _write(tree, "package-lock.json", "BRANCH")
    call = 'verb=%s; target=pie-js; nm_fallback_guard "%s" nodedeps_pie-js "%s"; echo reached'
    denied = _bash(tmp_path, call % ("unit", tree, canon), tmp_path / "c")
    assert denied.returncode == 2 and "install_deps" in denied.stderr and "reached" not in denied.stdout
    assert _bash(tmp_path, call % ("install", tree, canon), tmp_path / "c").stdout.strip().endswith("reached")
    _write(tree, "package-lock.json", "CANON")
    assert _bash(tmp_path, call % ("unit", tree, canon), tmp_path / "c").stdout.strip().endswith("reached")
    # a tree with no lock of its own has nothing to compare, and the volume's own stamp wins over the canonical lock
    (tree / "package-lock.json").unlink()
    assert _bash(tmp_path, call % ("unit", tree, canon), tmp_path / "c").stdout.strip().endswith("reached")
    _write(tree, "package-lock.json", "BRANCH")
    vol = tmp_path / "vol"
    vol.mkdir()
    import hashlib
    (vol / ".sk-lock-sha").write_text(hashlib.sha256(b"BRANCH").hexdigest() + "\n")
    assert _bash(tmp_path, call % ("unit", tree, canon), tmp_path / "c").stdout.strip().endswith("reached")


# ----- what the file says ------------------------------------------------------------------------------------------

def test_the_replaced_paths_are_gone_and_the_install_is_deliberate():
    sk = skrun_src.text()
    assert "a PHP package; its vendor/ is the canonical checkout vendor" not in sk, "the PHP package no longer answers a bare exit 0"
    assert '[ -x "$SLOTENV" ]' not in sk, "slotenv.py is installed 0644 on the app host: a -x test never runs the cache"
    assert "$(app_source \"$target\")/vendor:$wt_at/vendor:ro" not in sk, "no canonical vendor overlay line outside vendor_provider"
    body = skrun_src.lib("deps").split("install_php() {", 1)[1].split("\n}\n", 1)[0]
    assert "--no-scripts --no-plugins" in body and "--entrypoint composer" in body
    assert '-v "$PROJECTS/libs:/libs:ro"' in body, "a path repository is a symlink out of vendor/ that only resolves with /libs"
    # a miss looks again after the heavy queue, then makes room, installs aside, publishes with one rename
    first, queue, again = body.index("deps get composer"), body.index("heavy_guard -x"), body.rindex("deps get composer")
    assert first < queue < again < body.index("deps begin composer") < body.index("docker run") < body.index("deps commit composer")
    assert body.count("deps get composer") == 2
    assert 'echo "---EXIT:$ip_rc---"' in body, "an install failure is a marker the gate reads as UNMEASURED"
    # test verbs deny, they do not install
    tool_mounts = sk.split("tool_mounts() {", 1)[1].split("\n}\n", 1)[0]
    assert "install_php" not in tool_mounts and "composer install" not in tool_mounts
    assert "vendor_missing" in tool_mounts and "nm_fallback_guard" in tool_mounts


def test_the_overlays_take_the_vendor_from_sk_run_and_name_no_canonical_one():
    for app in ("kontrl", "vicus"):
        overlay = _src("devtools-stacks", "app-stacks", app, "docker-compose.worktree.yml")
        mounts = [ln.strip() for ln in overlay.splitlines() if ln.strip().startswith("- ")]
        assert any(m.startswith("- ${SK_VENDOR:?") and m.endswith(":/app/vendor:ro") for m in mounts)
        assert not any(m.endswith("/%s/vendor:/app/vendor:ro" % app) for m in mounts)
    sk = skrun_src.text()
    assert "export SK_VENDOR" in sk and sk.count("app_deps_guard") >= 6
    script = skrun_src.script()
    for verb in ("tests)", "phpunit)"):
        assert "app_deps_guard" in script.split("\n  %s\n" % verb)[1].split("\n    ;;\n")[0], verb
    for fn, part in (("verb_npm", "verbs"), ("verb_unit", "verbs"), ("verb_e2e", "e2e")):
        assert "app_deps_guard" in skrun_src.lib(part).split("%s() {" % fn)[1].split("\n}\n")[0], fn


def test_the_php83_toolchain_has_composer_and_its_cache_key_is_not_its_tag():
    dockerfile = _src("devtools-stacks", "app-host-scripts", "toolchains", "php83", "Dockerfile")
    assert dockerfile.startswith("#") and "FROM php:8.3-cli@sha256:" in dockerfile
    assert "COPY --from=composer:" in dockerfile and "pdo_pgsql" in dockerfile and "zip" in dockerfile
    sk = skrun_src.text()
    assert 'install_php "$src" "$name" "$image"' in sk, "the key is the toolchain's name (php83), not the image tag"
    assert 'install_php "$WT_DIR" "$app-app" "$app-app" /app' in sk


def test_node_has_one_key_for_sk_run_and_proj_test():
    pt = _src("devtools-stacks", "app-host-scripts", "packnode.py")          # the node runner of a slot (proj-test, builtin:node)
    sk = skrun_src.text()
    assert "slotenv.nm_cache_get(lockfile)" in pt and "slotenv.nm_cache_put(nm, lockfile)" in pt
    assert 'cache nm-get "$src/package-lock.json"' in sk and 'cache nm-put "$NM_CACHE_PUBLISH_SRC/node_modules"' in sk
