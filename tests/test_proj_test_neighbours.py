"""rig-apphost-2026-10-23-proj-test-runs-an-app-whose-tree-has-a-package-json, and the node runner of a slot since it is a toolchain pack's
(builtin:node, packnode.py; design 2026-10-25 s6).

kontrl (Laravel + Vue) has a composer.json AND a package.json: proj-test took it for a node project and refused its PHP suite, and its node
suites ran in a container with the slot alone at /work - no `../libs`, no `../components` - so typecheck gave false errors and the unit
suite (`npm test --prefix ../components/vue-block-builder`) could not start. These pin the rules, on a scratch Domains tree: which pack's
runner runs a suite (php83's goes to sk-run, node22's to packnode), every node container gets the canonical neighbours, and the slot sits
at the project's own path (D6: /components/<name>, /libs/<name>, /app), so `..` names the same folders as in sk-run's containers.
"""
import importlib.machinery
import importlib.util
import os
import sys

import pytest

import conftest

APP_HOST = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
PATH = os.path.join(APP_HOST, "proj-test")
PACKS = os.path.join(APP_HOST, "toolchains")


@pytest.fixture
def pt(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_TOOLCHAINS", PACKS)
    loader = importlib.machinery.SourceFileLoader("proj_test_neighbours", PATH)
    spec = importlib.util.spec_from_loader("proj_test_neighbours", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    root = tmp_path / "Domains"
    for rel in ("kontrl", "vicus", "components/vue-block-builder", "components/vue-edit-form-inputs", "components/.debris",
                "components/pie-js", "libs/@foundation", "libs/php-foundation", "plainphp"):
        (root / rel).mkdir(parents=True)
    (root / "components" / "a-file").write_text("x")
    for rel in ("kontrl", "vicus"):
        (root / rel / "composer.json").write_text("{}")
        (root / rel / "package.json").write_text("{}")
    (root / "plainphp" / "composer.json").write_text("{}")
    (root / "libs" / "php-foundation" / "composer.json").write_text("{}")
    (root / "components" / "vue-block-builder" / "package.json").write_text("{}")
    (root / "components" / "pie-js" / "package.json").write_text('{"scripts": {"test": "vitest run", "type-check": "tsc"}}')
    monkeypatch.setattr(mod, "PROJECTS", str(root))
    import packnode
    monkeypatch.setattr(packnode, "_docker_volumes", lambda: {})          # this host's own docker volumes are not the test's business
    mod.packnode = packnode
    mod.root = str(root)
    return mod


def _mounts(args):
    return [args[i + 1] for i, a in enumerate(args) if a == "-v"]


def test_a_node_container_gets_the_two_groups_the_live_containers_mount_and_no_sibling_of_its_own(pt):
    for project in ("kontrl", "components/vue-block-builder", "libs/php-foundation"):
        got = _mounts(pt.packnode.neighbour_mounts(pt.root, os.path.join(pt.root, project)))
        assert got == ["%s/components:/components" % pt.root, "%s/libs:/libs" % pt.root], project


def test_the_slot_sits_at_the_projects_own_path_so_its_neighbours_resolve_as_in_sk_run(pt):
    """D6: sk-run mounts a library at /components/<name> (tool_workdir) and an application's stack mounts it at /app; a node_modules one
    runner installed carries links the other resolves. `../vue-edit-form-inputs` of vue-block-builder is then the /components mount."""
    wd = pt.packnode.workdir
    assert wd(pt.root, os.path.join(pt.root, "components", "vue-block-builder")) == "/components/vue-block-builder"
    assert wd(pt.root, os.path.join(pt.root, "libs", "@foundation")) == "/libs/@foundation"
    assert wd(pt.root, os.path.join(pt.root, "kontrl")) == "/app"


def test_no_group_folder_means_no_mount(pt):
    for rel in ("@foundation", "php-foundation"):
        for leaf in os.listdir(os.path.join(pt.root, "libs", rel)):
            os.remove(os.path.join(pt.root, "libs", rel, leaf))
        os.rmdir(os.path.join(pt.root, "libs", rel))
    os.rmdir(os.path.join(pt.root, "libs"))
    assert _mounts(pt.packnode.neighbour_mounts(pt.root, None)) == ["%s/components:/components" % pt.root]


def test_a_neighbours_dependency_volume_is_mounted_read_only_over_its_node_modules(pt, monkeypatch):
    """vue-block-builder's pretest builds ../vue-edit-form-inputs, whose folder holds no node_modules - sk-run keeps it in a volume."""
    (open(os.path.join(pt.root, "components", "vue-edit-form-inputs", "package.json"), "w")).write("{}")
    open(os.path.join(pt.root, "libs", "@foundation", "package.json"), "w").write("{}")
    mp = os.path.join(pt.root, "vol-mountpoint")
    os.makedirs(os.path.join(mp, ".vite"))
    monkeypatch.setattr(pt.packnode, "_docker_volumes", lambda: {"nodedeps_vue-edit-form-inputs": mp,
                                                                 "nodedeps__at_foundation": os.path.join(pt.root, "none"),
                                                                 "nodedeps_vue-block-builder": mp, "nodedeps_unrelated": mp})
    monkeypatch.setattr(pt.packnode.nodedeps, "ensure", lambda *a, **kw: ("fresh", ""))
    got = pt.packnode.neighbour_mounts(pt.root, os.path.join(pt.root, "kontrl"), "node:test")
    mounts = _mounts(got)
    assert "nodedeps_vue-edit-form-inputs:/components/vue-edit-form-inputs/node_modules:ro" in mounts
    assert "nodedeps__at_foundation:/libs/@foundation/node_modules:ro" in mounts
    assert "nodedeps_vue-block-builder:/components/vue-block-builder/node_modules:ro" in mounts
    assert not [m for m in mounts if "unrelated" in m]
    assert got.count("--tmpfs") == 2 and "/components/vue-edit-form-inputs/node_modules/.vite" in got       # the volume that has a .vite
    # the project under test keeps its own node_modules: no volume over it
    own = _mounts(pt.packnode.neighbour_mounts(pt.root, os.path.join(pt.root, "components", "vue-block-builder"), "node:test"))
    assert not [m for m in own if m.startswith("nodedeps_vue-block-builder:")]


def test_an_app_with_both_manifests_sends_its_php_suites_to_sk_run_and_keeps_its_node_suites(pt):
    for app in ("kontrl", "vicus"):
        for suite in ("tests", "phpunit"):
            assert pt.pick(app, suite)[1:3] == ("php83", "builtin:php"), (app, suite)
        for suite in ("unit", "typecheck", "build", "e2e-desktop", "e2e-mobile", "lint"):
            assert pt.pick(app, suite)[1:3] == ("node22", "builtin:node"), (app, suite)
    assert pt.pick("pie-js", "node22:unit")[0] == os.path.join(pt.root, "components", "pie-js")


def test_a_php_only_project_has_only_php_suites_and_a_suite_no_pack_has_is_refused(pt):
    assert pt.pick("plainphp", "tests")[1] == "php83" and pt.pick("php-foundation", "phpunit")[1] == "php83"
    for project, suite in (("plainphp", "unit"), ("pie-js", "tests"), ("nothing", "unit"), ("pie-js", "php83:phpunit")):
        with pytest.raises(SystemExit) as done:
            pt.pick(project, suite)
        assert done.value.code == 2, (project, suite)


def test_main_delegates_kontrl_tests_to_sk_run_and_runs_typecheck_in_a_slot_through_packnode(pt, monkeypatch):
    seen = []
    monkeypatch.setattr(pt, "run_skrun_delegate", lambda project, verb, key, arg="": seen.append(("skrun", project, verb, arg)) or 0)
    monkeypatch.setattr(pt, "in_slot", lambda project, pdir, key, branch, inwt, js, pack, suite, body: seen.append(("slot", project, pack, suite)) or 0)
    for argv in (["kontrl", "tests", "--slot", "k1"], ["kontrl", "phpunit", "--slot", "k1", "--arg", "UserTest"], ["kontrl", "typecheck", "--slot", "k1"]):
        with pytest.raises(SystemExit):
            pt.main(argv)
    assert seen == [("skrun", "kontrl", "tests", ""), ("skrun", "kontrl", "phpunit", "UserTest"), ("slot", "kontrl", "node22", "typecheck")]


def test_a_node_suite_is_its_npm_script_from_the_one_table_and_the_header_names_its_parser(pt, monkeypatch, tmp_path):
    """D2: `npm run <script>` without --if-present (a project without it says npm's Missing script: no suite). typecheck is the project's
    own spelling. Every container carries node's heap cap and CI (D1), the neighbours, and the slot at the project's own path."""
    pack = pt.packnode.rigpacks.pack_of("node22")
    slot = os.path.join(pt.root, "components", "pie-js")
    assert pt.packnode.suite_command(pack, "unit", slot) == ("npm run test", "s")
    assert pt.packnode.suite_command(pack, "typecheck", slot) == ("npm run type-check", "s")
    assert pt.packnode.suite_command(pack, "build", slot) == ("npm run build", "x")
    for bad, arg in (("mobile", ""), ("e2e:mobile", ""), ("tests", ""), ("script", "rm"), ("unit", "x")):
        with pytest.raises(pt.packnode.Refused):
            pt.packnode.suite_command(pack, bad, slot, arg)
    monkeypatch.setattr(pt.packnode, "node_image", lambda name: "node:test")
    run = pt.packnode.Run(pt.root, slot, "/slots/pie-js__k1", "node22")
    argv = run.argv("npm run test", "rigsuite-node22-unit-1")
    assert argv[:5] == ["docker", "run", "--rm", "--name", "rigsuite-node22-unit-1"]
    assert "/slots/pie-js__k1:/components/pie-js" in argv and argv[argv.index("-w") + 1] == "/components/pie-js"
    assert "NODE_OPTIONS=--max-old-space-size=1024" in argv and "CI=1" in argv
    assert "%s/libs:/libs" % pt.root in argv and argv.index("node:test") > argv.index("%s/libs:/libs" % pt.root)
    head = pt.packnode.rigpacks.header("node22", "unit", "auto", slot)
    assert head.startswith("---SUITE pack=node22@%s suite=unit parser=vitest tree=" % pack["md5"])


def test_the_e2e_suites_run_the_projects_own_script_with_sk_runs_caps_and_choose_projects_by_pwselect(pt, tmp_path):
    """D3, D7: the project's `test:e2e` (pie-js: build, prepare, playwright) with the desktop projects, or the mobile ones for e2e-mobile;
    two workers; no host network, no file name of one project here."""
    tree = tmp_path / "pie"
    (tree / "packages" / "element").mkdir(parents=True)
    (tree / "package.json").write_text('{"scripts": {"test:e2e": "npm run build && node packages/element/e2e/prepare.mjs && playwright test '
                                       '--config packages/element/playwright.config.ts"}}')
    (tree / "packages" / "element" / "playwright.config.ts").write_text(
        "export default { projects: [ { name: 'desktop', use: {} }, { name: 'mobile', use: { ...devices['Pixel 5'] } }, "
        "{ name: 'wrappers', use: {} } ] };")
    desk = pt.packnode.e2e_command(str(tree), "e2e-desktop", {"spec": ["e2e/a.spec.ts"], "grep": "draws a line"})
    assert desk == ("npx --no-install playwright install chromium && npm run test:e2e -- --project=desktop --project=wrappers --workers=2 "
                    "e2e/a.spec.ts --grep 'draws a line'")
    assert "--project=mobile --workers=2" in pt.packnode.e2e_command(str(tree), "e2e-mobile")
    assert "--memory" in pt.packnode.E2E_CAPS and "3g" in pt.packnode.E2E_CAPS and "--network" not in " ".join(pt.packnode.E2E_CAPS)
    src = open(os.path.join(APP_HOST, "packnode.py"), encoding="utf-8").read()
    assert "packages/element" not in src and "prepare.mjs" not in src and "PIE_E2E_PORT" not in src and '"host"' not in src
    (tree / "packages" / "element" / "playwright.config.ts").write_text("export default { projects: [ { name: 'desktop', use: {} } ] };")
    with pytest.raises(pt.packnode.Refused):
        pt.packnode.e2e_command(str(tree), "e2e-mobile")


def test_a_node_suite_of_a_project_without_package_json_or_on_another_runner_is_refused(pt, tmp_path):
    with pytest.raises(pt.packnode.Refused):
        pt.packnode.run_suite(pt.root, os.path.join(pt.root, "plainphp"), str(tmp_path), "unit", "k1")
    with pytest.raises(pt.packnode.Refused):
        pt.packnode.run_suite(pt.root, os.path.join(pt.root, "components", "pie-js"), str(tmp_path), "unit", "k1", narrow={"grep": "x"})
    assert "packnode" in sys.modules


def test_with_no_slot_named_every_suite_of_a_branch_shares_one_slot(pt):
    # 2026-11-08: an agent named a new slot per suite (uid6c, uid6u, uid6e, uid6sf) and each built the whole project again.
    mod = pt
    assert mod.default_slot("fix/ui-columns-1108", None) == "b-fix-ui-columns-1108"
    assert mod.default_slot(None, None) == "b-base"
    assert mod.default_slot(None, "/opt/data/projects/.agent-trees/pie-js-ui6/") == "b-pie-js-ui6"
    assert len(mod.default_slot("x" * 80, None)) <= 40
