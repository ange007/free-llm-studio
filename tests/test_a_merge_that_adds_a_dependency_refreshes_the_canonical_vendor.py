"""rig-merge-2026-10-13-a-merge-that-adds-a-dependency-leaves-the-canonical-vendor-stale.

php-foundation 2026-10-13: pf-04 merged, `sk-run phpunit php-foundation` on the canonical tree failed with `Class ... not found`
because that tree's ignored lock and vendor/ predated the new dependency. The chosen route: after a merge that changes a library's
root manifest the bridge asks the app host to `refresh-deps` - the same resolver and image `install` uses for a slot, written
into the canonical checkout - and a failed refresh is one notice. (The other route, measuring the base in a resolved slot, is not
built.) After review: PHP only, the owner's composer.lock is put back as it was, a tree with edits to composer.json or off its
base branch is refused, node gets a notice and no install, and nothing after a landed merge may lose its record. sk-run's helpers and `refresh_canonical_deps` are cut out of the real file and run in bash, docker stubbed.
"""
import json
import os
import subprocess

import conftest
import pytest
import skrun_src

import rigcore.merge.finish as finish
from test_check_measurable_before_dispatch import _src, _write

LIB = {"name": "acme/lib", "type": "library", "require": {"php": "^8.2"}}

STUBS = r'''
deny() { echo "DENIED: $1" >&2; exit 2; }
log() { :; }
heavy_guard() { :; }
app=lib
PROJECTS="$TP/projects"
docker() {
  echo "$@" >> "$DOCKER_LOG"
  [ "${DOCKER_RC:-0}" = 0 ] || return "$DOCKER_RC"
  mkdir -p "$TREE/vendor"; touch "$TREE/vendor/autoload.php"
  printf '%s' '{"packages":[],"packages-dev":[],"resolved-by":"composer"}' > "$TREE/composer.lock"
  return 0
}
timeout() { shift; "$@"; }
'''


def _parts():
    sk, deps = skrun_src.lib("tools"), skrun_src.lib("deps")
    helpers = sk[sk.index("lock_sha() {"):sk.index("# One container for one call. The whole components directory")]
    refresh = "refresh_canonical_deps() {" + deps.split("refresh_canonical_deps() {", 1)[1]
    return helpers, refresh


def _tree(tmp_path, manifest=LIB):
    tree = tmp_path / "libs" / "lib"
    _write(tree, "composer.json", json.dumps(manifest))
    _write(tree, ".gitignore", "/composer.lock\n/vendor\n")
    _write(tree, "vendor/autoload.php", "")                # installed before the merge
    subprocess.run(["git", "-C", str(tree), "init", "-q", "-b", "master"], check=True, capture_output=True)
    _commit(tree)
    return tree


def _commit(tree):
    for args in (["add", "composer.json", ".gitignore"], ["commit", "-q", "-m", "manifest"]):
        subprocess.run(["git", "-C", str(tree), "-c", "user.name=t", "-c", "user.email=t@x"] + args, check=True, capture_output=True)


def _refresh(tmp_path, tree, rc=0):
    helpers, refresh = _parts()
    script = tmp_path / "run.sh"
    script.write_text(STUBS + skrun_src.lib("base") + helpers + refresh + '\nrefresh_canonical_deps "%s" php83 php:8.3-cli /work\n' % tree)
    env = dict(os.environ, TP=str(tmp_path), TREE=str(tree), DOCKER_LOG=str(tmp_path / "docker.log"), DOCKER_RC=str(rc))
    return subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)


def _calls(tmp_path):
    log = tmp_path / "docker.log"
    return log.read_text().splitlines() if log.exists() else []


def test_a_changed_manifest_is_resolved_into_the_canonical_tree_with_the_slot_resolver(tmp_path):
    tree = _tree(tmp_path)
    got = _refresh(tmp_path, tree)
    assert got.returncode == 0, got.stderr
    [call] = _calls(tmp_path)
    assert " update --prefer-stable --no-interaction" in call and "--no-scripts" in call and "--no-plugins" in call
    assert "%s:/work" % tree in call and "%s:/work:ro" % tree not in call, "the canonical tree is written, not borrowed"
    assert "---EXIT:0---" in got.stdout
    assert (tree / "vendor" / ".sk-manifest").read_text().strip(), "the manifest it resolved from is stamped"


def test_an_unchanged_manifest_is_a_no_op_and_a_new_dependency_runs_again(tmp_path):
    tree = _tree(tmp_path)
    _refresh(tmp_path, tree)
    again = _refresh(tmp_path, tree)
    assert len(_calls(tmp_path)) == 1 and "nothing to refresh" in again.stdout
    _write(tree, "composer.json", json.dumps(dict(LIB, require={"php": "^8.2", "laravel/socialite": "^5"})))
    _commit(tree)
    _refresh(tmp_path, tree)
    assert len(_calls(tmp_path)) == 2, "a merge that adds a dependency is refreshed with no person"


def test_a_failed_resolve_is_not_stamped_and_says_so(tmp_path):
    tree = _tree(tmp_path)
    got = _refresh(tmp_path, tree, rc=1)
    assert "---EXIT:1---" in got.stdout and not (tree / "vendor" / ".sk-manifest").exists()


def test_a_library_whose_lock_is_committed_is_not_this_verbs(tmp_path):
    tree = _tree(tmp_path)
    _write(tree, ".gitignore", "/vendor\n")
    got = _refresh(tmp_path, tree)
    assert got.returncode == 2 and "nothing for refresh-deps to do" in got.stderr and not _calls(tmp_path)


OWNER_LOCK = '{"packages":[{"name":"acme/old","version":"1.0.0"}],"packages-dev":[],"owner":"hand-pinned"}'


@pytest.mark.parametrize("rc", [0, 1])
def test_the_owners_lock_is_put_back_as_it_was_and_only_vendor_changes(tmp_path, rc):
    tree = _tree(tmp_path)
    _write(tree, "composer.lock", OWNER_LOCK)
    before = (tree / "composer.lock").stat()
    got = _refresh(tmp_path, tree, rc=rc)
    assert "---EXIT:%d---" % rc in got.stdout
    assert len(_calls(tmp_path)) == 1, "composer did run (and, in this stub, rewrote the lock)"
    assert (tree / "composer.lock").read_text() == OWNER_LOCK
    assert (tree / "composer.lock").stat().st_mode == before.st_mode


def test_a_library_that_had_no_lock_has_none_afterwards(tmp_path):
    tree = _tree(tmp_path)
    got = _refresh(tmp_path, tree)
    assert "---EXIT:0---" in got.stdout and _calls(tmp_path) and not (tree / "composer.lock").exists()


def test_uncommitted_edits_to_the_manifest_are_refused(tmp_path):
    tree = _tree(tmp_path)
    _write(tree, "composer.json", json.dumps(dict(LIB, require={"php": "^8.2", "acme/half-written": "*"})))   # not committed
    got = _refresh(tmp_path, tree)
    assert got.returncode == 2 and "uncommitted edits to composer.json" in got.stderr and not _calls(tmp_path)


def test_a_checkout_that_is_not_on_its_base_branch_is_refused(tmp_path):
    tree = _tree(tmp_path)
    subprocess.run(["git", "-C", str(tree), "checkout", "-q", "-b", "task/x-1234"], check=True, capture_output=True)
    got = _refresh(tmp_path, tree)
    assert got.returncode == 2 and "not on its base branch" in got.stderr and not _calls(tmp_path)


def test_a_node_library_is_not_installed_by_this_verb(tmp_path):
    tree = _tree(tmp_path)
    (tree / "composer.json").unlink()
    _write(tree, "package.json", "{}")
    _write(tree, ".gitignore", "/package-lock.json\n/node_modules\n")
    _write(tree, "node_modules/x", "")
    got = _refresh(tmp_path, tree)
    assert got.returncode == 2 and "nothing for refresh-deps to do" in got.stderr and not _calls(tmp_path)
    body = skrun_src.lib("deps").split("refresh_canonical_deps() {", 1)[1].split("\n}\n", 1)[0]
    assert "npm install" not in body and "package-lock.json" not in body


def test_the_verb_is_allowed_for_components_and_the_gate_knows_it():
    sk = skrun_src.script()
    assert "npm|install|refresh-deps|unit|" in sk and "  refresh-deps)" in sk
    from rigcore.common import measure
    assert "refresh-deps" in measure.KIND_VERBS["component"]
    server = _src("devtools-stacks", "serverkit-mcp", "server.py")
    assert "def refresh_deps(" not in server, "not an MCP tool: the default serverkit entry lists every tool and a call by name reaches any"
    assert '"/refresh-deps", methods=["POST"]' in server


# ---- the bridge side
def _ready(monkeypatch, answer):
    seen = {"calls": [], "notices": []}
    monkeypatch.setattr(finish, "REFRESH_DELAY_S", 0)
    monkeypatch.setattr(finish._serverkit, "sk_post", lambda path, form, timeout=0: seen["calls"].append((path, form)) or answer)
    monkeypatch.setattr(finish._notify, "say_all", lambda text: seen["notices"].append(text))
    return seen


def test_a_merge_that_changes_a_library_manifest_asks_the_app_host_to_refresh(monkeypatch):
    seen = _ready(monkeypatch, {"exit_code": 0, "denied": False, "output": "resolved"})
    finish.refresh_deps_after_merge("libs/php-foundation", ["src/A.php", "composer.json"]).join()
    assert seen["calls"] == [("/refresh-deps", {"app": "php-foundation"})] and not seen["notices"]


def test_a_merge_without_a_manifest_or_into_an_application_asks_nothing(monkeypatch):
    seen = _ready(monkeypatch, {"exit_code": 0})
    assert finish.refresh_deps_after_merge("libs/php-foundation", ["src/A.php", "docs/composer.json"]) is None
    assert finish.refresh_deps_after_merge("kontrl", ["composer.json"]) is None
    assert not seen["calls"]


def test_a_failed_refresh_is_one_notice(monkeypatch):
    seen = _ready(monkeypatch, {"exit_code": 1, "denied": False, "output": "composer: could not resolve"})
    finish.refresh_deps_after_merge("libs/php-foundation", ["composer.json"]).join()
    [notice] = seen["notices"]
    assert "php-foundation" in notice and "could not resolve" in notice
    seen = _ready(monkeypatch, None)
    finish.refresh_deps_after_merge("libs/php-foundation", ["composer.json"]).join()
    assert len(seen["notices"]) == 1 and "did not answer" in seen["notices"][0]


def test_a_node_manifest_change_is_a_notice_and_nothing_is_run(monkeypatch):
    seen = _ready(monkeypatch, {"exit_code": 0})
    assert finish.refresh_deps_after_merge("components/pie-js", ["package.json", "src/a.js"]) is None
    [notice] = seen["notices"]
    assert "package.json" in notice and "by hand" in notice and "pie-js" in notice
    assert not seen["calls"], "an npm install would re-resolve the node_modules every room links to and rewrite the owner's lock"


def test_a_committed_lock_library_is_refused_there_and_that_is_not_a_failure():
    text = "DENIED: 'x' has no PHP library manifest whose lock git ignores: nothing for refresh-deps to do"
    assert finish.refresh_failure({"exit_code": None, "denied": True, "output": text}) == ""
    assert finish.refresh_failure({"exit_code": 2, "output": "ssh: " + text}) == "", "recognised by its text, not by a `denied` flag"
    assert finish.refresh_failure({"exit_code": None, "error": text}) == ""
    assert finish.refresh_failure({"exit_code": 2, "denied": True, "output": "DENIED: a link"}) != ""
    assert finish.refresh_failure({"exit_code": 1, "output": "composer broke"}) != ""
    assert finish.refresh_failure({"exit_code": 0, "output": "ok"}) == ""


# ---- nothing after a landed merge may lose it
def test_an_exception_in_the_refresh_never_loses_the_merged_record(monkeypatch):
    order = []

    def boom(project, files):
        order.append("refresh")
        raise RuntimeError("boom")
    monkeypatch.setattr(finish, "refresh_deps_after_merge", boom)
    finish.after_merge_landed("libs/php-foundation", ["composer.json"], lambda: order.append("saved"))
    assert order == ["saved", "refresh"], "the record is saved first, and a raising refresh is swallowed"


def test_an_exception_while_saving_does_not_stop_the_refresh_or_escape(monkeypatch):
    order = []
    monkeypatch.setattr(finish, "refresh_deps_after_merge", lambda project, files: order.append("refresh"))

    def broken():
        raise OSError("disk")
    finish.after_merge_landed("libs/php-foundation", ["composer.json"], broken)
    assert order == ["refresh"]


def test_both_doors_use_it_after_the_merge_landed():
    import inspect

    import rigcore.merge.conflicts as conflicts
    # each door is scanned as a family: its entry function plus every phase it calls in its module (git_finish_branch only takes the tree lease;
    # the merge of one project is cut out of the locked merge into phases), stopping at the one sink that may hold the refresh
    for module, entry in ((finish, "git_finish_branch"), (conflicts, "apply_conflict_patch")):
        src, names = conftest.function_family_source(inspect.getsourcefile(module), entry, stop=("after_merge_landed",))
        assert "after_merge_landed(" in src and "refresh_deps_after_merge(" not in src, (entry, names)
    names = conftest.function_family_source(inspect.getsourcefile(finish), "git_finish_branch", stop=("after_merge_landed",))[1]
    assert "_record_and_remove" in names, names
    body = inspect.getsource(finish._record_and_remove)
    assert body.index("_save_merged") < body.index("after_merge_landed(project")
