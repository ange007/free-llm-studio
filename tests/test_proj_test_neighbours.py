"""rig-apphost-2026-10-23-proj-test-runs-an-app-whose-tree-has-a-package-json.

kontrl (Laravel + Vue) has a composer.json AND a package.json: proj-test took it for a node project and refused its PHP suite, and its node
suites ran in a container with the slot alone at /work - no `../libs`, no `../components` - so typecheck gave false errors and the unit
suite (`npm test --prefix ../components/vue-block-builder`) could not start. These pin the two rules, on a scratch Domains tree:
the PHP suite of such an app goes to sk-run while its node suites stay here, and every node container gets the canonical neighbours.
"""
import importlib.machinery
import importlib.util
import os

import pytest

import conftest

PATH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "proj-test")


@pytest.fixture
def pt(tmp_path, monkeypatch):
    loader = importlib.machinery.SourceFileLoader("proj_test_neighbours", PATH)
    spec = importlib.util.spec_from_loader("proj_test_neighbours", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    root = tmp_path / "Domains"
    for rel in ("kontrl", "vicus", "components/vue-block-builder", "components/vue-edit-form-inputs", "components/.debris",
                "components/pie-js", "libs/@foundation", "libs/php-foundation", "plainphp"):
        (root / rel).mkdir(parents=True)
    (root / "components" / "a-file").write_text("x")
    (root / "kontrl" / "composer.json").write_text("{}")
    (root / "kontrl" / "package.json").write_text("{}")
    (root / "vicus" / "composer.json").write_text("{}")
    (root / "vicus" / "package.json").write_text("{}")
    (root / "plainphp" / "composer.json").write_text("{}")
    (root / "components" / "vue-block-builder" / "package.json").write_text("{}")
    monkeypatch.setattr(mod, "PROJECTS", str(root))
    monkeypatch.setattr(mod, "_docker_volumes", lambda: {})          # this host's own docker volumes are not the test's business
    mod.root = str(root)
    return mod


def _mounts(args):
    return [args[i + 1] for i, a in enumerate(args) if a == "-v"]


def test_an_app_gets_the_two_groups_the_live_containers_mount(pt):
    got = _mounts(pt.neighbour_mounts(os.path.join(pt.root, "kontrl")))
    assert got == ["%s/components:/components" % pt.root, "%s/libs:/libs" % pt.root]


def test_a_component_also_gets_its_sibling_folders_but_not_itself_hidden_dirs_or_files(pt):
    got = _mounts(pt.neighbour_mounts(os.path.join(pt.root, "components", "vue-block-builder")))
    assert "%s/components/vue-edit-form-inputs:/vue-edit-form-inputs" % pt.root in got      # `npm --prefix ../vue-edit-form-inputs`
    assert "%s/components/pie-js:/pie-js" % pt.root in got
    assert not [m for m in got if m.endswith(":/vue-block-builder") or ".debris" in m or "a-file" in m]
    assert got[:2] == ["%s/components:/components" % pt.root, "%s/libs:/libs" % pt.root]


def test_a_lib_gets_its_siblings_with_a_scope_name_kept(pt):
    got = _mounts(pt.neighbour_mounts(os.path.join(pt.root, "libs", "php-foundation")))
    assert "%s/libs/@foundation:/@foundation" % pt.root in got and not [m for m in got if m.endswith(":/php-foundation")]


def test_no_canonical_dir_means_the_groups_only_and_a_missing_group_is_skipped(pt):
    os.rmdir(os.path.join(pt.root, "libs", "@foundation"))
    os.rmdir(os.path.join(pt.root, "libs", "php-foundation"))
    os.rmdir(os.path.join(pt.root, "libs"))
    assert _mounts(pt.neighbour_mounts(None)) == ["%s/components:/components" % pt.root]


def test_a_neighbours_dependency_volume_is_mounted_read_only_over_its_node_modules(pt, monkeypatch):
    """vue-block-builder's pretest builds ../vue-edit-form-inputs, whose folder holds no node_modules - sk-run keeps it in a volume."""
    (open(os.path.join(pt.root, "components", "vue-edit-form-inputs", "package.json"), "w")).write("{}")
    os.makedirs(os.path.join(pt.root, "libs", "@foundation"), exist_ok=True)
    open(os.path.join(pt.root, "libs", "@foundation", "package.json"), "w").write("{}")
    mp = os.path.join(pt.root, "vol-mountpoint")
    os.makedirs(os.path.join(mp, ".vite"))
    monkeypatch.setattr(pt, "_docker_volumes", lambda: {"nodedeps_vue-edit-form-inputs": mp, "nodedeps__at_foundation": os.path.join(pt.root, "none"),
                                                         "nodedeps_vue-block-builder": mp, "nodedeps_unrelated": mp})
    got = pt.neighbour_mounts(os.path.join(pt.root, "kontrl"))
    mounts = _mounts(got)
    assert "nodedeps_vue-edit-form-inputs:/components/vue-edit-form-inputs/node_modules:ro" in mounts
    assert "nodedeps__at_foundation:/libs/@foundation/node_modules:ro" in mounts
    assert "nodedeps_vue-block-builder:/components/vue-block-builder/node_modules:ro" in mounts
    assert not [m for m in mounts if "unrelated" in m]
    assert got.count("--tmpfs") == 2 and "/components/vue-edit-form-inputs/node_modules/.vite" in got       # the volume that has a .vite
    # the project under test keeps its own node_modules: no volume over it
    own = _mounts(pt.neighbour_mounts(os.path.join(pt.root, "components", "vue-block-builder")))
    assert not [m for m in own if m.startswith("nodedeps_vue-block-builder:")]


def test_an_app_with_both_manifests_sends_only_its_non_node_suites_to_sk_run(pt):
    for app in ("kontrl", "vicus"):
        assert pt.is_php_app(app, "tests") and pt.is_php_app(app, "phpunit")
        for node_suite in ("unit", "typecheck", "build", "e2e-desktop", "e2e-mobile", "mobile"):
            assert not pt.is_php_app(app, node_suite), (app, node_suite)


def test_a_php_only_app_still_delegates_every_suite_and_a_node_project_none(pt):
    assert pt.is_php_app("plainphp", "unit") and pt.is_php_app("plainphp", "tests")
    assert not pt.is_php_app("components/vue-block-builder", "tests") and not pt.is_php_app("nothing", "tests")


def test_main_delegates_kontrl_tests_to_sk_run_and_keeps_typecheck_here(pt, monkeypatch):
    seen = []
    monkeypatch.setattr(pt, "run_skrun_delegate", lambda project, suite, key, extra: seen.append(("skrun", project, suite)) or 0)
    monkeypatch.setattr(pt, "run_node_suite", lambda project, suite, *a, **k: seen.append(("node", project, suite)) or 0)
    for suite in ("tests", "typecheck"):
        with pytest.raises(SystemExit):
            pt.main(["kontrl", suite, "--slot", "k1"])
    assert seen == [("skrun", "kontrl", "tests"), ("node", "kontrl", "typecheck")]


def test_every_node_container_is_started_with_the_neighbours(pt, monkeypatch):
    calls = []

    class Done:
        returncode, stdout = 0, ""
    monkeypatch.setattr(pt.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or Done())
    monkeypatch.setattr(pt, "_node_image", lambda: "node:test")
    pt._docker_npm_run("/slot/kontrl", "typecheck", os.path.join(pt.root, "kontrl"))
    pt._docker_run("/slot/kontrl", "npm ci", canonical_dir=os.path.join(pt.root, "kontrl"))
    for cmd in calls:
        assert "%s/libs:/libs" % pt.root in cmd and "%s/components:/components" % pt.root in cmd and "/slot/kontrl:/work" in cmd, cmd
        assert cmd.index("node:test") > cmd.index("%s/libs:/libs" % pt.root)         # options before the image
