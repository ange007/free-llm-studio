"""Toolchain packs (docs/design/2026-10-25-toolchain-packs.md): what a pack is, which packs a project resolves to, and what may be installed.

ONE reader of the manifest (`rigcore.common.packspec`) for the app host's rigpacks.py and the rig side; the image table's six toolchains are
six built-in packs whose images and tags are what the table made (step s1); a declarative pack is checked by lint before it may run.
"""
import os
import shutil

import conftest
import pytest
import rigcore.common.packspec as packspec

PACKS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "toolchains")
INSTALL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "install")


@pytest.fixture(autouse=True)
def _packs(monkeypatch):
    monkeypatch.setenv("RIG_TOOLCHAINS", PACKS)


def _pack(tmp_path, name="demo", toml="", dockerfile=None):
    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pack.toml").write_text(toml)
    for fixture in ("fixture", "fixture-red"):
        (folder / fixture).mkdir(exist_ok=True)
    if dockerfile is not None:
        (folder / "Dockerfile").write_text(dockerfile)
    return packspec.read_pack(str(folder))


DECLARATIVE = """schema = 1
[pack]
name = "demo"
family = "demo"
version = "1"
default = true
budget_mb = 100
[detect]
files = ["demo.txt"]
[image]
base = "debian:bookworm-slim"
dockerfile = "Dockerfile"
args = { V = "1" }
[run]
network = "none"
limits = { memory = "2g", swap = "2g", cpus = 2, pids = 512 }
params = { target = { pattern = '^(a|b)$', default = "a" } }
[suite.deps]
cmd = "fetch"
network = "bridge"
writes = true
[suite.unit]
cmd = "run-tests @target@ @spec@"
arg = { name = "spec", pattern = '^t/[a-z_]+$' }
after = ["deps"]
gate = true
check = [ { form = "demo test", arg = "spec" } ]
[validate]
".demo" = { suite = "unit", files = true }
[fixture]
red_fails = "demo red"
"""
GOOD_DOCKERFILE = "FROM debian:bookworm-slim@sha256:" + "a" * 64 + "\nRUN curl -fsSL https://x/y.tgz -o /y.tgz && echo 'abc  /y.tgz' | sha256sum -c -\n"


def test_every_pack_of_the_repository_lints_clean_and_one_default_per_family():
    packs = packspec.installed()
    assert set(packs) >= {"node22", "php83", "flutter344"} and not set(packs) & {"node20", "node24", "php82", "php84"}, "dropped (owner, s6/s7)"
    for name, pack in packs.items():
        assert packspec.lint(pack) == [], name
    defaults = {}
    for name, pack in packs.items():
        if pack["default"]:
            assert pack["family"] not in defaults, "two defaults of %s" % pack["family"]
            defaults[pack["family"]] = name
    assert defaults["node"] == "node22" and defaults["php"] == "php83"
    assert packspec.pack_named("_templates") is None and packspec.pack_named("../x") is None


def test_the_tag_is_the_dockerfile_md5_alone_without_args_and_context_else_everything_built_from(tmp_path):
    pack = _pack(tmp_path, toml=DECLARATIVE, dockerfile=GOOD_DOCKERFILE)
    first = packspec.tag(pack)
    assert first.startswith("rig-demo:") and len(first.split(":")[1]) == 12
    (tmp_path / "demo" / "context").mkdir()
    (tmp_path / "demo" / "context" / "x.sh").write_text("echo\n")
    assert packspec.tag(packspec.read_pack(str(tmp_path / "demo"))) != first, "a context file is part of what the image is built from"
    (tmp_path / "demo" / "pack.toml").write_text(DECLARATIVE.replace('V = "1"', 'V = "2"'))
    assert packspec.tag(packspec.read_pack(str(tmp_path / "demo"))) not in (first,)
    assert packspec.tag(packspec.pack_named("node22")) == "rig-node22:52b90476ef42" and packspec.tag(packspec.pack_named("php83")) == "rig-php83:4057690fe32e"   # s7: composer pinned (P1), the tag moved once


def test_a_good_declarative_pack_lints_clean_and_every_rule_catches_its_own_fault(tmp_path):
    assert packspec.lint(_pack(tmp_path, toml=DECLARATIVE, dockerfile=GOOD_DOCKERFILE), parsers={"flutter-test"}) == []
    cases = {
        "names no digest": (DECLARATIVE, "FROM debian:bookworm-slim\n"),
        "is not the pack's base": (DECLARATIVE, "FROM alpine:3@sha256:" + "a" * 64 + "\n"),
        "checks no sha256": (DECLARATIVE, GOOD_DOCKERFILE.replace(" && echo 'abc  /y.tgz' | sha256sum -c -", "")),
        "checks no commit": (DECLARATIVE, GOOD_DOCKERFILE + "RUN git clone https://x/y.git /y\n"),
        "COPY --from=composer:2 names no digest": (DECLARATIVE, GOOD_DOCKERFILE + "COPY --from=composer:2 /a /b\n"),
        "only deps may reach the network": (DECLARATIVE.replace('cmd = "run-tests', 'network = "bridge"\ncmd = "run-tests'), GOOD_DOCKERFILE),
        "memory must be a size up to 4g": (DECLARATIVE.replace('memory = "2g", swap = "2g"', 'memory = "8g", swap = "8g"'), GOOD_DOCKERFILE),
        "swap must equal memory": (DECLARATIVE.replace('swap = "2g"', 'swap = "4g"'), GOOD_DOCKERFILE),
        "@nope@ is neither a param": (DECLARATIVE.replace("@target@", "@nope@"), GOOD_DOCKERFILE),
        "after build is not a suite": (DECLARATIVE.replace('after = ["deps"]', 'after = ["build"]'), GOOD_DOCKERFILE),
        "is not in the registry": (DECLARATIVE.replace("gate = true", 'gate = true\nparser = "nope"'), GOOD_DOCKERFILE),
        "names an arg the suite does not take": (DECLARATIVE.replace('arg = "spec" }', 'arg = "run" }'), GOOD_DOCKERFILE),
        "budget_mb must be set": (DECLARATIVE.replace("budget_mb = 100\n", ""), GOOD_DOCKERFILE),
        "not one a package manager needs": (DECLARATIVE.replace('network = "none"\n', 'network = "none"\ncap_add = ["SYS_ADMIN"]\n'), GOOD_DOCKERFILE),
        "timeout_s must be 1..1800": (DECLARATIVE.replace("gate = true", "gate = true\ntimeout_s = 7200"), GOOD_DOCKERFILE),
        "validate..demo must name a suite": (DECLARATIVE.replace('suite = "unit", files', 'suite = "lint", files'), GOOD_DOCKERFILE),
        "does not parse": ("schema = [", GOOD_DOCKERFILE),
        "the allowlist is (family, version)": (DECLARATIVE.replace('version = "1"\n', ""), GOOD_DOCKERFILE),
        "and the test it must fail (red_fails)": (DECLARATIVE.replace('red_fails = "demo red"', ""), GOOD_DOCKERFILE),
    }
    for want, (toml, dockerfile) in cases.items():
        problems = packspec.lint(_pack(tmp_path, toml=toml, dockerfile=dockerfile), parsers={"flutter-test"})
        assert any(want in p for p in problems), (want, problems)
    renamed = _pack(tmp_path, name="other", toml=DECLARATIVE, dockerfile=GOOD_DOCKERFILE)
    assert any("the folder's own name" in p for p in packspec.lint(renamed))
    php = packspec.pack_named("php83")
    assert packspec.lint(php) == [] and not hasattr(packspec, "UNPINNED_OK"), "P1 pinned composer in s7: no image may be named without a digest"


def test_a_built_in_pack_is_an_image_and_detection_only():
    toml = open(os.path.join(PACKS, "node22", "pack.toml"), encoding="utf-8").read()
    pack = packspec.pack_named("node22")
    assert pack["runner"] == "builtin:node" and pack["suite"] == {} and "e2e-desktop" in pack["suites"]
    assert "[suite." not in toml


def test_the_toolchain_file_is_parsed_and_a_bad_line_is_refused():
    assert packspec.parse_toolchain("node22\n") == [("node22", "")]
    assert packspec.parse_toolchain("# a Wails app\nnode22@frontend   # its vue\ngo127\n") == [("node22", "frontend"), ("go127", "")]
    for bad in ("node22@../x", "node22@/abs", "Node22", "node22 php83", "node22@a/b/c/d"):
        with pytest.raises(ValueError):
            packspec.parse_toolchain(bad)


def test_a_project_resolves_by_detection_or_by_its_declaration_read_from_the_base(tmp_path):
    tree, base = tmp_path / "tree", tmp_path / "base"
    tree.mkdir()
    base.mkdir()
    for root in (tree, base):
        (root / "package.json").write_text("{}")
        (root / "composer.json").write_text("{}")
    assert packspec.resolve_project(str(tree)) == ([("node22", ""), ("php83", "")], []), "kontrl: php83 and node22, both defaults"
    (tree / "pubspec.yaml").write_text("dependencies:\n  flutter:\n    sdk: flutter\n")
    assert packspec.resolve_project(str(tree), decl_root=str(base))[0] == [("node22", ""), ("php83", "")], "the base's files detect, not the room's"
    os.remove(str(tree / "pubspec.yaml"))
    (tree / ".freellm").mkdir()
    (tree / ".freellm" / "toolchain").write_text("php84\n")
    assert packspec.resolve_project(str(tree), decl_root=str(base))[0] == [("node22", ""), ("php83", "")], "a tree's own declaration is not read"
    (base / ".freellm").mkdir()
    (base / ".freellm" / "toolchain").write_text("node22@frontend\nnope99\nnode24@missing\n")
    (tree / "frontend").mkdir()
    resolved, refused = packspec.resolve_project(str(tree), decl_root=str(base))
    assert resolved == [("node22", "frontend")] and [n for n, _w in refused] == ["nope99", "node24"]
    os.rmdir(str(tree / "frontend"))
    os.symlink(str(tmp_path), str(tree / "frontend"))
    assert packspec.resolve_project(str(tree), decl_root=str(base))[0] == [], "a link out of the tree is never a pack's directory"


def test_a_versioned_detection_refuses_a_project_whose_own_constraint_excludes_the_pack(tmp_path):
    pack = _pack(tmp_path, toml=DECLARATIVE.replace('files = ["demo.txt"]', 'files = ["pubspec.yaml"]\ncontains = { "pubspec.yaml" = \'sdk:\\s*flutter\' }\n'
                 'version = { file = "pubspec.yaml", regex = \'(?m)^[ \\t]+flutter:[ \\t]*"?([<>=^0-9][^"\\n#]*)\', must_allow = "3.44.6" }'),
                 dockerfile=GOOD_DOCKERFILE)
    project = tmp_path / "app"
    project.mkdir()
    kontrl_mobile = 'environment:\n  sdk: ">=3.6.0 <4.0.0"\n  flutter: ">=3.27.0"   # Color.withValues\ndependencies:\n  flutter:\n    sdk: flutter\n'
    (project / "pubspec.yaml").write_text(kontrl_mobile)
    assert packspec.detect(pack, str(project)) == ""
    (project / "pubspec.yaml").write_text(kontrl_mobile.replace('">=3.27.0"', '">=3.27.0 <3.40.0"'))
    assert "excludes 3.44.6" in packspec.detect(pack, str(project))
    (project / "pubspec.yaml").write_text("name: x\ndependencies:\n  path: any\n")
    assert "does not say" in packspec.detect(pack, str(project)), "a Dart package that is not a Flutter app"
    for constraint, version, ok in ((">=3.27.0", "3.44.6", True), ("^3.5.0", "3.44.6", True), ("^3.5.0", "4.0.0", False), ("3.44.6", "3.44.6", True),
                                    ("3.44.5", "3.44.6", False), (">=3.6.0 <4.0.0", "3.12.2", True), ("any", "1.0.0", True), ("<1.20", "1.27", False)):
        assert packspec.allows(constraint, version) is ok, (constraint, version)


def test_the_keep_set_holds_every_packs_tag_base_aliases_and_stages():
    keep = packspec.keep_refs()
    assert {"rig-node22:52b90476ef42", "node:22-slim", "rig-php83:4057690fe32e", "php:8.3-cli", "rig-php-demo:8.3", "composer:2",
            "composer:2@sha256:b6dcd72ca98fa19d0e5b8476de179859704891fad06dd9e0b96833d4c430a5fc"} <= keep, "a pinned build stage keeps its tag too"


def test_the_rigcore_installer_lays_the_manifests_in_the_release_as_package_data(tmp_path):
    install = conftest._load_module_from_path(INSTALL, "rigcore_install_packs", {})
    src = tmp_path / "devtools-stacks"
    shutil.copytree(PACKS, str(src / "app-host-scripts" / "toolchains"))
    (src / "app-host-scripts" / "toolchains" / "_templates" / "blank").mkdir(parents=True)
    (src / "app-host-scripts" / "toolchains" / "_templates" / "blank" / "pack.toml").write_text("schema = 1\n")
    rigcore_dir = tmp_path / "rigcore"
    (rigcore_dir / "common").mkdir(parents=True)
    laid = install.add_pack_manifests(str(tmp_path), str(rigcore_dir))
    assert "node22" in laid and "_templates" not in laid
    assert (rigcore_dir / "packs" / "php83" / "pack.toml").read_bytes() == open(os.path.join(PACKS, "php83", "pack.toml"), "rb").read()
    assert not (rigcore_dir / "packs" / "node22" / "Dockerfile").exists(), "manifests only: the images are the app host's"
    assert install.add_pack_manifests(str(tmp_path / "nothing"), str(rigcore_dir / "x")) == []
    assert os.path.normpath(packspec.packs_dir()) == os.path.normpath(PACKS)


def test_the_allowlist_is_family_and_version_one_pack_each():
    """Design section 13 (2026-10-25): several versions of one tool may later share an image or an SDK store; what may run is already
    said as (family, version), not as an image."""
    allow = packspec.allowlist()
    assert allow[("node", "22")] == "node22" and allow[("php", "8.3")] == "php83" and allow[("flutter", "3.44.6")] == "flutter344"
    assert len(allow) == len(packspec.installed()), "two packs claim one (family, version)"
    for name, pack in packspec.installed().items():
        assert pack["version"] and name.startswith(pack["family"]), name


def test_suites_params_are_parsed_never_sourced():
    pack = packspec.read_pack(os.path.join(PACKS, "flutter344"))
    assert packspec.parse_suites("", pack) == ({}, [])
    _values, problems = packspec.parse_suites("flutter344.spec: x\ngo127.target_os: windows\n$(id)\n", pack)
    assert problems == ["flutter344.spec is not a param of the pack", "bad line '$(id)': <pack>.<key>: <value>"]


# --- built-in packs on the rig's own runners (design 2.2, s6/s7): one table both hosts read ----------------------------------------------

def test_a_built_in_packs_suites_are_its_runners_table_and_lint_holds_them_equal(tmp_path):
    for name in ("node22", "php83"):
        pack = packspec.pack_named(name)
        assert set(pack["suites"]) == set(packspec.BUILTIN_SUITES[pack["runner"]]), name
    toml = open(os.path.join(PACKS, "node22", "pack.toml"), encoding="utf-8").read().replace('"e2e-mobile"]', '"e2e-mobile", "deploy"]')
    folder = tmp_path / "node22"
    folder.mkdir()
    (folder / "pack.toml").write_text(toml)
    shutil.copy(os.path.join(PACKS, "node22", "Dockerfile"), str(folder / "Dockerfile"))
    assert any("'deploy' is not one the builtin:node runner has" in p for p in packspec.lint(packspec.read_pack(str(folder))))


def test_a_built_in_suite_is_its_runners_verb_and_back(tmp_path):
    node, php = packspec.pack_named("node22"), packspec.pack_named("php83")
    (tmp_path / "package.json").write_text('{"scripts": {"test": "vitest run", "type-check": "vue-tsc --noEmit"}}')
    assert packspec.builtin_suite(node, "unit", str(tmp_path)) == ("npm", "test")
    assert packspec.builtin_suite(node, "typecheck", str(tmp_path)) == ("npm", "type-check"), "the project's own spelling"
    assert packspec.builtin_suite(node, "typecheck") == ("npm", "typecheck")
    assert packspec.builtin_suite(node, "e2e-desktop", "", "e2e/a.spec.ts") == ("e2e", "e2e/a.spec.ts")
    assert packspec.builtin_suite(php, "tests", "", "UserTest") == ("tests", "UserTest") and packspec.builtin_suite(php, "deps") == ("install", "")
    for pack, suite, arg in ((node, "unit", "x"), (node, "tests", ""), (php, "unit", ""), (node, "nope", "")):
        with pytest.raises(ValueError):
            packspec.builtin_suite(pack, suite, str(tmp_path), arg)
    for verb, arg, suite in (("npm", "test", "unit"), ("npm", "type-check", "typecheck"), ("npm", "build", "build"), ("npm", "lint:fix", "script"),
                             ("e2e", "", "e2e-desktop"), ("install", "", "deps")):
        assert packspec.builtin_suite_of("builtin:node", verb, arg) == suite, (verb, arg)
    assert packspec.builtin_suite_of("builtin:php", "phpunit", "X") == "phpunit" and packspec.builtin_suite_of("builtin:node", "tests") == ""


def test_the_parser_of_a_built_in_suite_and_the_one_header_line(tmp_path):
    node = packspec.pack_named("node22")
    (tmp_path / "package.json").write_text('{"devDependencies": {"jest": "^29"}}')
    assert packspec.test_runner(str(tmp_path)) == "jest" and packspec.builtin_parser(node, "unit", str(tmp_path)) == "jest"
    (tmp_path / "vitest.config.mts").write_text("export default {}")
    assert packspec.test_runner(str(tmp_path)) == "vitest"
    assert packspec.builtin_parser(node, "e2e-desktop") == "playwright" and packspec.builtin_parser(node, "build") == ""
    assert packspec.builtin_parser(packspec.pack_named("php83"), "tests") == "phpunit"
    assert packspec.header_line(node, "build", "", "") == "---SUITE pack=node22@%s suite=build parser=- tree=----" % node["md5"]


def test_the_runner_pack_of_a_tree_is_its_declaration_or_the_detected_default(tmp_path):
    tree, base = tmp_path / "tree", tmp_path / "base"
    tree.mkdir()
    base.mkdir()
    assert packspec.runner_pack(str(tree), str(base)) == ""
    (tree / "composer.json").write_text("{}")
    assert packspec.runner_pack(str(tree), str(base)) == "php83"
    (tree / "package.json").write_text("{}")
    assert packspec.runner_pack(str(tree), str(base)) == "node22", "a package with both manifests is a node package"
    (base / ".freellm").mkdir()
    (base / ".freellm" / "toolchain").write_text("flutter344\nnode22@frontend\nphp83\n")
    assert packspec.runner_pack(str(tree), str(base)) == "php83"
    (base / ".freellm" / "toolchain").write_text("node20\n")
    assert packspec.runner_pack(str(tree), str(base)) == "node20", "a name no pack has is said, for the allowlist to refuse by name"
