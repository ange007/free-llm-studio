"""A PHP library that by convention does not commit composer.lock can be installed and tested through sk-run.

The rule (lib_unlocked): composer.json is a library ("type": "library", or no type and no application marker) AND
`git check-ignore composer.lock` says the lock is ignored. Then `install` resolves from the manifest (composer update),
keys the vendor cache by composer.json + toolchain + an age bucket, and prints the resolved top-level versions. An
application without a lock stays DENIED; a library with a committed lock takes the old composer install path.

sk-run's helpers and install_php are cut out of the real file and run in bash, docker stubbed.
"""
import json
import os
import subprocess

import conftest
import skrun_src
from test_check_measurable_before_dispatch import _src, _write

SLOTENV_PY = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "slotenv.py")

DAY = 86400


def _sk_parts():
    sk, deps = skrun_src.lib("tools"), skrun_src.lib("deps")
    helpers = sk[sk.index("lock_sha() {"):sk.index("# One container for one call. The whole components directory")]
    install = "install_php() {" + deps.split("install_php() {", 1)[1]
    return helpers, install


def _git(tree, *args):
    subprocess.run(["git", "-C", str(tree), *args], check=True, capture_output=True)


def _tree(tmp_path, manifest, ignore_lock=True, committed_lock=None, extra=()):
    tree = tmp_path / "tree"
    _write(tree, "composer.json", json.dumps(manifest))
    for rel in extra:
        _write(tree, rel, "")
    _git(tree, "init", "-q")
    if ignore_lock:
        _write(tree, ".gitignore", "/composer.lock\n/vendor\n")
    if committed_lock is not None:
        _write(tree, "composer.lock", committed_lock)
    return tree


LIB = {"name": "acme/lib", "type": "library", "require": {"php": "^8.2", "ext-json": "*", "psr/log": "^3"}}
LOCK = json.dumps({"packages": [{"name": "psr/log", "version": "3.0.2"}], "packages-dev": []})

STUBS = r'''
deny() { echo "DENIED: $1" >&2; exit 2; }
log() { :; }
heavy_guard() { :; }
app=lib
PROJECTS="$TP/projects"
# docker stub: a `composer update` writes the resolved lock into the tree and a vendor/autoload.php
docker() {
  echo "$@" >> "$DOCKER_LOG"
  vend=""; tree=""
  for a in "$@"; do
    case "$a" in *:/work/vendor) vend="${a%%:/work/vendor}" ;; *:/work) tree="${a%%:/work}" ;; esac
  done
  [ -z "$vend" ] || touch "$vend/autoload.php"
  case " $* " in *" update "*) printf '%s' "$RESOLVED_LOCK" > "$tree/composer.lock" ;; esac
  return 0
}
timeout() { shift; "$@"; }
date() { if [ "$1" = +%s ]; then echo "$FAKE_NOW"; else command date "$@"; fi; }
'''


def _run(tmp_path, body, now=100 * DAY, extra_env=None):
    helpers, install = _sk_parts()
    script = tmp_path / "run.sh"
    script.write_text(STUBS + helpers + install + "\n" + body)
    env = dict(os.environ, PYTHONPATH=conftest.GATEWAY_LIB, TP=str(tmp_path), SLOTENV=SLOTENV_PY, SLOTENV_CACHE=str(tmp_path / "cache"),
               SLOTENV_DEP_MIN_FREE_GB="0", DOCKER_LOG=str(tmp_path / "docker.log"), RESOLVED_LOCK=LOCK,
               FAKE_NOW=str(now))
    env.update(extra_env or {})
    return subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)


def _docker_calls(tmp_path):
    p = tmp_path / "docker.log"
    return p.read_text().splitlines() if p.exists() else []


def _install(tmp_path, tree, **kw):
    return _run(tmp_path, 'install_php "%s" php83 php:8.3-cli /work' % tree, **kw)


def test_a_library_with_an_ignored_lock_is_resolved_from_its_manifest(tmp_path):
    tree = _tree(tmp_path, LIB)
    got = _install(tmp_path, tree)
    assert got.returncode == 0, got.stderr
    calls = _docker_calls(tmp_path)
    assert len(calls) == 1 and " update --prefer-stable --no-interaction" in calls[0] and "--prefer-stable" in calls[0]
    assert "--no-scripts" in calls[0] and "--no-plugins" in calls[0]
    assert "cached as" in got.stdout and "---EXIT:0---" in got.stdout
    assert "resolved require psr/log 3.0.2" in got.stdout
    assert "ext-json" not in got.stdout and " php " not in got.stdout, "top-level requires only, no platform entries"
    assert (tree / "composer.lock").read_text() == LOCK, "the resolved lock lands in the slot's own tree"


def test_the_second_run_in_the_same_bucket_is_a_cache_hit(tmp_path):
    tree = _tree(tmp_path, LIB)
    _install(tmp_path, tree, now=100 * DAY)
    again = _install(tmp_path, tree, now=103 * DAY)
    assert len(_docker_calls(tmp_path)) == 1, "no second composer run within LIB_RESOLVE_MAX_AGE_DAYS"
    assert "composer install skipped" in again.stdout and "resolved require psr/log 3.0.2" in again.stdout


def test_the_key_changes_with_the_age_bucket_the_manifest_and_the_toolchain(tmp_path):
    tree = _tree(tmp_path, LIB)
    _install(tmp_path, tree, now=100 * DAY)           # bucket 14
    _install(tmp_path, tree, now=105 * DAY)           # bucket 15
    assert len(_docker_calls(tmp_path)) == 2
    _install(tmp_path, tree, now=105 * DAY, extra_env={"LIB_RESOLVE_MAX_AGE_DAYS": "30"})   # 3 -> another key
    assert len(_docker_calls(tmp_path)) == 3
    _write(tree, "composer.json", json.dumps(dict(LIB, require={"php": "^8.2", "psr/log": "^2"})))
    _install(tmp_path, tree, now=105 * DAY)
    assert len(_docker_calls(tmp_path)) == 4, "a changed composer.json is another entry"
    other = _run(tmp_path, 'install_php "%s" php82 php:8.2-cli /work' % tree, now=105 * DAY)
    assert len(_docker_calls(tmp_path)) == 5 and other.returncode == 0, "another toolchain is another entry"


def test_the_same_manifest_in_another_tree_shares_the_entry(tmp_path):
    first = _tree(tmp_path, LIB)
    _install(tmp_path, first)
    second = tmp_path / "other"
    _write(second, "composer.json", json.dumps(LIB))
    _git(second, "init", "-q")
    _write(second, ".gitignore", "/composer.lock\n")
    again = _install(tmp_path, second)
    assert len(_docker_calls(tmp_path)) == 1 and "composer install skipped" in again.stdout


def test_an_application_without_a_lock_stays_denied(tmp_path):
    cases = (({"name": "a/app", "type": "project", "require": {}}, ()),
             ({"name": "a/app", "require": {"laravel/framework": "^11"}}, ("artisan",)),
             ({"name": "a/app", "require": {}}, ("bootstrap/app.php",)))
    for n, (manifest, extra) in enumerate(cases):
        sub = tmp_path / ("app%d" % n)
        sub.mkdir(parents=True)
        tree = _tree(sub, manifest, extra=extra)
        got = _install(sub, tree)
        assert got.returncode == 2 and "has no composer.lock" in got.stderr, (manifest, got.stderr)
        assert not _docker_calls(sub)


def test_a_library_whose_lock_is_not_ignored_is_denied_without_one_and_uses_it_with_one(tmp_path):
    tree = _tree(tmp_path, LIB, ignore_lock=False)
    got = _install(tmp_path, tree)
    assert got.returncode == 2 and "has no composer.lock" in got.stderr, "the convention is the ignore, not the type alone"
    locked = tmp_path / "locked"
    locked.mkdir()
    tree = _tree(locked, LIB, ignore_lock=False, committed_lock=LOCK)
    got = _install(locked, tree)
    calls = _docker_calls(locked)
    assert got.returncode == 0 and len(calls) == 1 and " install --no-interaction" in calls[0] and " update " not in calls[0]
    assert "resolved require" not in got.stdout, "the old path prints what it always printed"


def test_a_library_with_no_type_and_no_application_marker_counts(tmp_path):
    tree = _tree(tmp_path, {"name": "acme/lib", "require": {"psr/log": "^3"}})
    got = _install(tmp_path, tree)
    assert got.returncode == 0 and " update " in _docker_calls(tmp_path)[0]


def test_a_replaced_package_is_named_by_what_replaces_it(tmp_path):
    lock = json.dumps({"packages": [{"name": "laravel/framework", "version": "v12.1.0",
                                     "replace": {"illuminate/support": "self.version"}}], "packages-dev": []})
    tree = _tree(tmp_path, dict(LIB, require={"php": "^8.2", "illuminate/support": "^12"}), committed_lock=lock)
    got = _run(tmp_path, 'lib_resolved_versions "%s"' % tree)
    assert "resolved require illuminate/support v12.1.0 (replaced by laravel/framework)" in got.stdout


def test_the_test_verbs_find_the_vendor_the_install_published(tmp_path):
    tree = _tree(tmp_path, LIB)
    canon = tmp_path / "canon"
    canon.mkdir()
    provider = 'vendor_provider "%s" "%s" php83' % (tree, canon)
    assert _run(tmp_path, provider).stdout.strip() == "", "nothing installed yet: nothing to lay over the tree"
    entry = _install(tmp_path, tree).stdout
    assert "cached as" in entry
    got = _run(tmp_path, provider).stdout.strip()
    assert got and os.path.isfile(os.path.join(got, "autoload.php"))
    assert _run(tmp_path, provider, now=120 * DAY).stdout.strip() == "", "a rolled bucket asks for a new install"
