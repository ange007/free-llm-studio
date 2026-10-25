"""The executor of a declarative pack's suite and the validation that allows a pack (toolchain packs design 2026-10-25, steps s3/s4).

No docker here: the container calls are recorded. What is pinned: which suites run first and when they are skipped (stamps), the
`docker run` a suite gets (owner, read-only tree, writable generated directories, caches, limits, no capabilities, its network, a name),
that a container is removed on a timeout, and what validation requires before a pack may run.
"""
import os
import subprocess
import sys

import conftest
import pytest

APP_HOST = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
PACKS = os.path.join(APP_HOST, "toolchains")
sys.path.insert(0, APP_HOST)
import packrun  # noqa: E402
import rigpacks  # noqa: E402

ME = (os.getuid(), os.getgid())


@pytest.fixture(autouse=True)
def _host(monkeypatch, tmp_path):
    monkeypatch.setenv("RIG_TOOLCHAINS", PACKS)
    monkeypatch.setattr(packrun, "STATE", str(tmp_path / "state"))
    monkeypatch.setattr(packrun, "_docker", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))


def flutter():
    return packrun.packspec.pack_named("flutter344")


def project(tmp_path, name="kontrl-mobile"):
    root = tmp_path / name
    (root / "lib").mkdir(parents=True)
    (root / "pubspec.yaml").write_text('environment:\n  flutter: ">=3.27.0"\ndependencies:\n  flutter:\n    sdk: flutter\n')
    (root / "pubspec.lock").write_text("packages: {}\n")
    (root / "lib" / "main.dart").write_text("void main() {}\n")
    return root


def test_the_suites_before_a_suite_and_its_filled_command():
    pack = flutter()
    assert packrun.suite_order(pack, "unit") == ["deps", "prepare", "unit"]
    assert packrun.suite_order(pack, "analyze") == ["deps", "prepare", "analyze"] and packrun.suite_order(pack, "lint") == ["lint"]
    with pytest.raises(packrun.Refused):
        packrun.suite_order(pack, "e2e")
    assert packrun.fill(pack, "unit") == "flutter test --no-pub --reporter expanded --concurrency=2 "
    assert packrun.fill(pack, "unit", "test/core_test.dart").endswith("--concurrency=2 test/core_test.dart")
    for bad in ("test/x_test.dart; id", "lib/main.dart", "test/../../etc/x_test.dart", "test/$(id)_test.dart"):
        with pytest.raises(packrun.Refused):
            packrun.fill(pack, "unit", bad)
    with pytest.raises(packrun.Refused):
        packrun.fill(pack, "analyze", "lib")


def test_a_suite_runs_as_the_trees_owner_read_only_with_its_generated_dirs_writable_and_no_capabilities(tmp_path):
    pack, root = flutter(), project(tmp_path)
    argv = packrun.docker_argv(pack, "unit", str(root), "kontrl-mobile", "rig-flutter344:abc", ME, "flutter test", "rigsuite-flutter344-unit-1")
    text = " ".join(argv)
    assert argv[:5] == ["docker", "run", "--rm", "--name", "rigsuite-flutter344-unit-1"]
    assert "--network none" in text and "--security-opt no-new-privileges" in text and "--cap-drop ALL" in text and "--cap-add" not in text
    assert "--user %d:%d" % ME in text and "--memory 3072m --memory-swap 3072m" in text and "--cpus 2" in text and "--pids-limit 2048" in text
    assert "-v %s:/src/kontrl-mobile:ro" % root in text
    for folder in (".dart_tool", "build"):
        assert "-v %s:/src/kontrl-mobile/%s " % (root / folder, folder) in text and (root / folder).is_dir()
    cache = "rigcache_flutter344_pub" + ("" if ME[0] == 0 else "_u%d" % ME[0])
    assert "-v %s:/rigcache/pub" % cache in text and "-e PUB_CACHE=/rigcache/pub" in text and "-e HOME=/tmp" in text
    assert argv[-6:] == ["-w", "/src/kontrl-mobile", "rig-flutter344:abc", "sh", "-c", "flutter test"]
    deps = " ".join(packrun.docker_argv(pack, "deps", str(root), "kontrl-mobile", "img", ME, "x", "c"))
    assert "--network bridge" in deps and "-v %s:/src/kontrl-mobile " % root in deps, "deps writes the tree and reaches pub.dev"


def test_a_room_trees_generated_dirs_are_volumes_of_its_key(tmp_path):
    pack, root = flutter(), project(tmp_path)
    text = " ".join(packrun.docker_argv(pack, "unit", str(root), "kontrl-mobile", "img", (10001, 10001), "x", "c", overlay_key="9be65e1d"))
    assert "-v rigtree_9be65e1d_dart_tool:/src/kontrl-mobile/.dart_tool" in text and "-v rigtree_9be65e1d_build:/src/kontrl-mobile/build" in text
    assert "rigcache_flutter344_pub_u10001:/rigcache/pub" in text and not (root / ".dart_tool").exists()


def test_a_container_is_removed_when_its_time_is_up(monkeypatch):
    removed = []
    monkeypatch.setattr(packrun, "_docker", lambda *a, **k: removed.append(a) or subprocess.CompletedProcess(a, 0, "", ""))

    def slow(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"], output=b"00:01 +3: still going\n")
    monkeypatch.setattr(packrun.subprocess, "run", slow)
    rc, out = packrun.run_container(["docker", "run"], "rigsuite-x-unit-7", 5)
    assert rc == 124 and "ran past its 5 s" in out and "still going" in out
    assert removed == [("rm", "-f", "rigsuite-x-unit-7")]


def _fake_run(monkeypatch, ran, fail=()):
    monkeypatch.setattr(packrun, "validated", lambda pack: {"ok": True})
    monkeypatch.setattr(packrun.rigpacks, "ensure", lambda name, **k: "rig-%s:abc" % name)
    monkeypatch.setattr(packrun, "_memory_mb", lambda: 8000)

    def one(pack, suite, root, leaf, image, owner, cmd, overlay_key, subdir):
        ran.append(suite)
        if suite == "deps":
            os.makedirs(os.path.join(root, ".dart_tool"), exist_ok=True)
            open(os.path.join(root, ".dart_tool", "package_config.json"), "w").close()
        return (1, "pub get failed: no network\n") if suite in fail else (0, "%s ok\n" % suite)
    monkeypatch.setattr(packrun, "_one", one)


def test_the_suites_before_run_only_when_their_inputs_changed(monkeypatch, tmp_path):
    root, ran = project(tmp_path), []
    _fake_run(monkeypatch, ran)
    rc, text = packrun.run_suite(str(root), "flutter344", "unit")
    assert rc == 0 and ran == ["deps", "prepare", "unit"]
    assert text.splitlines()[0].startswith("---SUITE pack=flutter344@") and " suite=unit parser=flutter-test tree=-" in text.splitlines()[0]
    assert "rig: deps ran first (exit 0" in text and text.rstrip().endswith("unit ok")
    ran.clear()
    packrun.run_suite(str(root), "flutter344", "unit")
    assert ran == ["unit"], "nothing they read changed"
    (root / "pubspec.lock").write_text("packages: {x: 1}\n")
    ran.clear()
    packrun.run_suite(str(root), "flutter344", "analyze")
    assert ran == ["deps", "prepare", "analyze"]
    for path in (root / ".dart_tool").iterdir():
        path.unlink()
    ran.clear()
    packrun.run_suite(str(root), "flutter344", "unit")
    assert ran[0] == "deps", "an emptied .dart_tool is not a fresh deps, whatever the stamp says"


def test_a_failed_suite_before_stops_the_run_and_says_which(monkeypatch, tmp_path):
    root, ran = project(tmp_path), []
    _fake_run(monkeypatch, ran, fail=("deps",))
    rc, text = packrun.run_suite(str(root), "flutter344", "unit")
    assert rc == 1 and ran == ["deps"] and "unit needs deps, which failed" in text and "no network" in text
    assert text.splitlines()[0].startswith("---SUITE"), "the header names the suite asked for, first"


def test_a_projects_suites_file_and_an_unvalidated_pack_refuse(monkeypatch, tmp_path):
    root, ran = project(tmp_path), []
    _fake_run(monkeypatch, ran)
    (root / ".freellm").mkdir()
    (root / ".freellm" / "suites").write_text("flutter344.cmd: rm -rf /\n")
    with pytest.raises(packrun.Refused, match="not a param"):
        packrun.run_suite(str(root), "flutter344", "unit")
    assert packrun.run_suite(str(root), "flutter344", "unit", decl_root=str(tmp_path / "base"))[0] == 0, "the base's declaration, not the tree's"
    monkeypatch.setattr(packrun, "validated", lambda pack: None)
    monkeypatch.setattr(packrun, "validate", lambda name: (False, "the image is 3100 MB, over its budget"))
    with pytest.raises(packrun.Refused, match="not validated: the image is 3100 MB"):
        packrun.run_suite(str(root), "flutter344", "unit", decl_root=str(tmp_path / "base"))
    with pytest.raises(packrun.Refused):
        packrun.run_suite(str(root), "node22", "unit")
    assert packrun.main(["run", str(root), "flutter344", "unit", "--arg", "x;id"]) == 2


def test_the_fixture_runs_every_suite_as_root_and_as_a_room_and_the_red_one_must_name_its_test(monkeypatch, tmp_path):
    pack = flutter()
    monkeypatch.setattr(os, "chown", lambda *a: None)
    seen = []

    def run(root, suite, red_green=False):
        seen.append((os.path.basename(os.path.dirname(root)), suite))
        if "fixture-red" in root:
            return (0, "00:02 +2: All tests passed!\n") if red_green else (1, "00:01 +0 -1: fixture red: adds wrongly [E]\n")
        return 0, "ok\n"
    rows = packrun.fixture_runs(pack, str(tmp_path / "work"), run=run)
    assert all(ok for *_x, ok, _why in rows)
    assert {(u, s) for u, s, *_r in rows} >= {(0, "unit"), (10001, "unit"), (0, "build"), (10001, "analyze"), (10001, "unit (fixture-red)")}
    assert ("fixture-0", "deps") in seen and ("fixture-10001", "deps") in seen and ("fixture-red-10001", "unit") in seen
    rows = packrun.fixture_runs(pack, str(tmp_path / "work2"), run=lambda root, suite: run(root, suite, red_green=True))
    assert [why for *_x, ok, why in rows if not ok] == ["the red fixture was green"]


def test_validation_records_a_pass_for_this_manifest_and_refuses_an_image_over_budget(monkeypatch, tmp_path):
    notices, rmi = [], []
    monkeypatch.setattr(packrun, "notify", lambda text, name: notices.append(text))
    monkeypatch.setattr(packrun, "space_ok", lambda pack: (True, 40.0))
    monkeypatch.setattr(packrun.rigpacks, "ensure", lambda name, **k: "rig-flutter344:abc")
    monkeypatch.setattr(packrun, "fixture_runs", lambda pack, work: [(0, "unit", 0, True, ""), (10001, "unit (fixture-red)", 1, True, "")])
    monkeypatch.setattr(packrun, "_image_mb", lambda image: 1850)
    monkeypatch.setattr(packrun.packspec, "tag", lambda pack: "rig-flutter344:abc")
    assert packrun.validate("flutter344") == (True, "")
    record = packrun.validated(flutter())
    assert record["size_mb"] == 1850 and record["md5"] == flutter()["md5"] and notices == []
    monkeypatch.setattr(packrun, "_image_mb", lambda image: 2600)
    monkeypatch.setattr(packrun, "_docker", lambda *a, **k: rmi.append(a) or subprocess.CompletedProcess(a, 0, "", ""))
    ok, why = packrun.validate("flutter344")
    assert not ok and "over its budget of 2500 MB" in why and ("rmi", "rig-flutter344:abc") in rmi
    assert packrun.validated(flutter()) is None and len(notices) == 1


def test_validation_makes_room_with_the_rigs_own_gc_before_it_refuses(monkeypatch):
    calls = []
    answers = iter([(False, 16.0), (False, 16.5)])
    space_ok = packrun.space_ok
    assert space_ok(flutter(), free_gb=18.0, floor=15) == (False, 18.0), "3.03 GB of image and caches would leave 14.97"
    assert space_ok(flutter(), free_gb=18.1, floor=15) == (True, 18.1)
    monkeypatch.setattr(packrun, "space_ok", lambda pack: next(answers))
    monkeypatch.setattr(packrun.subprocess, "run", lambda argv, **k: calls.append(argv) or subprocess.CompletedProcess(argv, 0))
    monkeypatch.setattr(packrun, "notify", lambda text, name: None)
    ok, why = packrun.validate("flutter344")
    assert not ok and "16.5 GB free" in why and calls == [[packrun.APPHOST_GC, "--deep"]]
    assert packrun.space_need_gb(flutter()) == pytest.approx((2500 + 600) / 1024.0)


def test_the_flutter_pack_is_what_the_owner_chose_and_its_fixture_is_a_flutter_project():
    pack = flutter()
    assert pack["version"] == "3.44.6" and pack["image"]["args"]["FLUTTER_COMMIT"] == "ee80f08bbf97172ec030b8751ceab557177a34a6"
    assert {s for s, v in pack["suite"].items() if v["gate"] is True} == {"analyze", "unit"} and pack["suite"]["build"]["gate"] == "fallback"
    docker = open(os.path.join(PACKS, "flutter344", "Dockerfile"), encoding="utf-8").read()
    assert "FROM debian:bookworm-slim@sha256:" in docker and 'test "$(git -C /opt/flutter rev-parse HEAD)" = "$FLUTTER_COMMIT"' in docker
    assert "--no-android" in docker and "android" not in pack["summary"].replace("no Android", "").lower()
    assert packrun.packspec.detect(pack, os.path.join(PACKS, "flutter344", "fixture")) == ""
    assert packrun.packspec.lint(pack) == []
    assert rigpacks.main(["validated", "flutter344"]) == 1, "nothing validated in a checkout"


def test_a_changed_pack_is_validated_after_the_ship_detached():
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("rig_ship_for_packrun", os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"))
    spec = importlib.util.spec_from_loader("rig_ship_for_packrun", loader)
    ship = importlib.util.module_from_spec(spec)
    loader.exec_module(ship)
    changed = [("105", "/usr/local/lib/sk-toolchains/flutter344/pack.toml", False),
               ("105", "/usr/local/lib/sk-toolchains/flutter344/fixture/test/add_test.dart", True)]
    assert ship.post_runs(changed) == [("105", "rigpack-validate-flutter344", "/usr/bin/python3 /usr/local/lib/rigpacks.py validate flutter344")]
    assert "packrun.py" in ship.TARGET_LISTS["app-host-scripts"]["105"]
