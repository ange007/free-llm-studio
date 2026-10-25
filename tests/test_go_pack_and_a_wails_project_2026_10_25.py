"""Toolchain packs s8 (docs/design/2026-10-25-toolchain-packs.md, 2.5-2.6): the go127 pack, made from the go template, and a Wails v2 app as
a project - devilboxLauncher (the owner's PC, D:\\Develop\\Go\\devilboxLauncher), taken in through the panel's MEGA-folder flow. Its side is
two files, `.freellm/toolchain` (go127 and node22@frontend) and `.freellm/suites` (target_os windows, the Wails build tags, and the ordering
parameter `prepare_from: node22@frontend:build`): tests/fixtures/devilboxlauncher is that example. No docker here: what runs is recorded.
"""
import os
import shutil
import subprocess
import sys

import conftest
import pytest
import rigcore.common.packspec as packspec
import rigcore.common.packtemplate as packtemplate

APP_HOST = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
PACKS = os.path.join(APP_HOST, "toolchains")
EXAMPLE = os.path.join(conftest.REPO_ROOT, "tests", "fixtures", "devilboxlauncher")
sys.path.insert(0, APP_HOST)
import packrun  # noqa: E402
import rigpacks  # noqa: E402


@pytest.fixture(autouse=True)
def _host(monkeypatch, tmp_path):
    monkeypatch.setenv("RIG_TOOLCHAINS", PACKS)
    monkeypatch.setattr(packrun, "STATE", str(tmp_path / "state"))
    monkeypatch.setattr(packrun, "_docker", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))


def _parsers():
    conftest._reassert_rigcore_path_priority()
    import rigcore.actions.parsers as parsers
    return set(parsers.names())


def test_go127_is_the_go_templates_render_at_1_27_3_and_lints_clean(tmp_path):
    installed = packspec.pack_named("go127")
    assert packspec.lint(installed, parsers=_parsers()) == []
    assert installed["image"]["base"] == "golang:1.27.3-alpine" and not installed["default"], "a new version is never a family's default"
    spec = packtemplate.templates(PACKS)["go"]
    values, _ = packtemplate.check_values(spec, {"version": "1.27.3"})
    pins = {"BASE": "sha256:b8c9b82affbbb82a020bbcf998dad2ba9516944ac7e883524642a481a9505e9c"}
    got, problems = packtemplate.resolve_pins(spec, values, given=pins, fetcher=lambda want: pytest.fail("no lookup when pins are given"))
    assert problems == []
    made = packspec.read_pack(packtemplate.write_pack(packtemplate.render_pack(spec, values, got), str(tmp_path / "go127")))
    for key in ("suite", "deps", "detect", "validate", "fixture", "run", "image", "budget_mb", "version", "summary"):
        assert made[key] == installed[key], key
    for rel in ("Dockerfile", "pack.toml"):
        with open(os.path.join(made["dir"], rel), "rb") as a, open(os.path.join(installed["dir"], rel), "rb") as b:
            assert a.read() == b.read(), rel
    assert set(installed["run"]["params"]) == {"target_os", "build_tags", "unit_tags", "prepare_from"}


def test_the_wails_example_resolves_to_go127_and_its_frontend_and_says_its_parameters():
    resolved, refused = packspec.resolve_project(EXAMPLE)
    assert resolved == [("go127", ""), ("node22", "frontend")] and refused == []
    values, problems = packspec.parse_suites(packspec.declaration(EXAMPLE, "suites"), packspec.pack_named("go127"))
    assert problems == [] and values == {"target_os": "windows", "build_tags": "desktop,production", "unit_tags": "",
                                         "prepare_from": "node22@frontend:build"}
    assert packspec.runner_pack(EXAMPLE) == "", "no root line names a node or php pack: sk-run's node/php verbs are not its"
    lines = rigpacks.suite_lines(EXAMPLE, EXAMPLE, builtin=True)
    assert [line.split()[:2] for line in lines] == [["go127", "analyze"], ["go127", "build"], ["go127", "deps"], ["go127", "unit"]], lines
    assert "go127 analyze arg=packages gate=true advisory=no parser=go-vet" in lines


def _project(tmp_path):
    root = tmp_path / "devilboxLauncher"
    shutil.copytree(EXAMPLE, str(root))
    return root


def _recording(monkeypatch, ran):
    monkeypatch.setattr(packrun, "validated", lambda pack: {"ok": True})
    monkeypatch.setattr(packrun.rigpacks, "ensure", lambda name, **k: "rig-%s:abc" % name)
    monkeypatch.setattr(packrun, "_memory_mb", lambda: 8000)

    def one(pack, suite, root, leaf, image, owner, cmd, overlay_key, subdir):
        ran.append((pack["name"], suite, subdir, image, cmd))
        if suite == "prepare":
            for made in ("node_modules", "dist"):
                os.makedirs(os.path.join(root, subdir, made), exist_ok=True)
                open(os.path.join(root, subdir, made, "x"), "w").close()
        return 0, "%s ok\n" % suite
    monkeypatch.setattr(packrun, "_one", one)


def test_the_frontend_build_runs_before_any_go_suite_and_again_only_when_its_inputs_change(monkeypatch, tmp_path):
    root, ran = _project(tmp_path), []
    _recording(monkeypatch, ran)
    rc, text = packrun.run_suite(str(root), "go127", "analyze")
    assert rc == 0 and [(p, s, d) for p, s, d, _i, _c in ran] == [("node22", "prepare", "frontend"), ("go127", "deps", ""), ("go127", "analyze", "")]
    prep, deps, vet = ran
    assert prep[3] == "rig-node22:abc" and prep[4].endswith("&& npm run build") and "npm ci" in prep[4], "node22's build, from the one table"
    assert vet[4] == "GOOS=windows go vet -tags=desktop,production ./...", "the project's target and tags, shell-quoted values only"
    assert "rig: node22@frontend:build ran first (exit 0)" in text and text.splitlines()[0].startswith("---SUITE pack=go127@")
    ran.clear()
    packrun.run_suite(str(root), "go127", "unit")
    assert [(p, s) for p, s, _d, _i, _c in ran] == [("go127", "unit")], "nothing the frontend or go.mod has changed"
    assert ran[0][4].startswith('p=$(go list -tags= -f'), "unit stays native, without the GUI's tags"
    (root / "frontend" / "src" / "main.ts").write_text("export const changed = 1;\n")
    ran.clear()
    packrun.run_suite(str(root), "go127", "build")
    assert [(p, s) for p, s, _d, _i, _c in ran] == [("node22", "prepare"), ("go127", "build")]
    assert ran[-1][4] == "mkdir -p /tmp/rig-out && GOOS=windows GOARCH=amd64 go build -tags=desktop,production -o /tmp/rig-out/ ./..."


def test_a_failed_frontend_build_stops_the_go_suite_and_says_so(monkeypatch, tmp_path):
    root, ran = _project(tmp_path), []
    _recording(monkeypatch, ran)
    monkeypatch.setattr(packrun, "_one", lambda pack, suite, *a: ran.append(suite) or (2, "vite: Could not resolve ./App.vue\n"))
    rc, text = packrun.run_suite(str(root), "go127", "analyze")
    assert rc == 2 and ran == ["prepare"] and "analyze needs node22@frontend:build, which failed" in text and "App.vue" in text


def test_a_room_trees_frontend_is_volumes_of_its_key_and_the_go_suites_read_its_dist(tmp_path):
    root = _project(tmp_path)
    node = packspec.pack_named("node22")
    view = packrun.prepare_view(node, "build")
    text = " ".join(packrun.docker_argv(view, "prepare", str(root), "devilboxLauncher", "rig-node22:abc", (10001, 10001), "x", "c",
                                        overlay_key="4d7c2a10", subdir="frontend"))
    assert "-v %s:/src/devilboxLauncher " % root in text and "--network bridge" in text, "the folder's packages come from the registry"
    assert "rigtree_4d7c2a10_frontend-node_modules:/src/devilboxLauncher/frontend/node_modules" in text
    assert "rigtree_4d7c2a10_frontend-dist:/src/devilboxLauncher/frontend/dist" in text and "NODE_OPTIONS=--max-old-space-size=1024" in text
    assert "-w /src/devilboxLauncher/frontend" in text and not (root / "frontend" / "node_modules").exists()
    go = dict(packspec.pack_named("go127"))
    go["deps"] = dict(go["deps"], read_only=["frontend/dist"])
    vet = " ".join(packrun.docker_argv(go, "analyze", str(root), "devilboxLauncher", "rig-go127:abc", (10001, 10001), "x", "c",
                                       overlay_key="4d7c2a10"))
    assert "-v rigtree_4d7c2a10_frontend-dist:/src/devilboxLauncher/frontend/dist:ro" in vet and "--network none" in vet
    assert "-v %s:/src/devilboxLauncher:ro" % root in vet


def test_prepare_from_takes_only_a_built_in_node_packs_build_in_a_real_folder(monkeypatch, tmp_path):
    root, ran = _project(tmp_path), []
    _recording(monkeypatch, ran)
    for bad in ("go127@frontend:build", "node22@nowhere:build", "nope99@frontend:build"):
        with pytest.raises(packrun.Refused):
            packrun.prepare(bad, str(root), "devilboxLauncher", (0, 0))
    values, problems = packspec.parse_suites("go127.prepare_from: node22@../x:build\ngo127.prepare_from: node22@frontend:test\n",
                                             packspec.pack_named("go127"))
    assert len(problems) == 2 and values["prepare_from"] == "", "the param's own pattern refuses both before the executor sees them"
    assert ran == []


def test_a_go_check_line_is_a_run_suite_step_whose_package_set_is_no_file():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    import importlib
    plan = importlib.import_module("rigcore.common.checkplan").plan_check
    measure = importlib.import_module("rigcore.common.measure")
    assert plan("go test ./...")[0][0]["args"] == {"suite": "go127:unit", "arg": "./..."}
    assert plan("go vet ./internal/...")[0][0]["args"] == {"suite": "go127:analyze", "arg": "./internal/..."}
    assert plan("go build ./cmd/app")[0][0]["args"] == {"suite": "go127:build", "arg": "./cmd/app"}
    assert not plan("go test ../x/...")[0] and not plan("go test -run TestA ./...")[0]
    assert measure.base_class("go test ./...", [], lambda path: False) == measure.CLASS_REGRESSION, "a package set, not a test file"
    facts = measure.runner_facts(EXAMPLE)
    assert facts["packs"] == ["go127", "node22"]
    assert measure._absent({"tool": "run_suite", "args": {"suite": "go127:unit", "arg": "./..."}}, facts) == ""
