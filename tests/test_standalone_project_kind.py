"""A top-level project with no stack whose files resolve to a declarative pack is a STANDALONE project (toolchain packs design 2026-10-25,
section 1, step s4): kontrl-mobile (pubspec.yaml -> flutter344). proj-test runs its packs' suites in a slot through the one executor;
sk-run admits it, says its kind in `apps`, and never runs a compose verb or a Laravel prep for it.
"""
import importlib.machinery
import importlib.util
import os

import conftest
import pytest
from test_sk_run_gate import host, sk  # noqa: F401 - the rewritten sk-run on a fake host

PROJ_TEST = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "proj-test")
PACKS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "toolchains")
PUBSPEC = 'name: kontrl_mobile\nenvironment:\n  flutter: ">=3.27.0"\ndependencies:\n  flutter:\n    sdk: flutter\n'


@pytest.fixture
def pt(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_TOOLCHAINS", PACKS)
    loader = importlib.machinery.SourceFileLoader("proj_test_standalone", PROJ_TEST)
    spec = importlib.util.spec_from_loader("proj_test_standalone", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    root = tmp_path / "Domains"
    (root / "kontrl-mobile" / "lib").mkdir(parents=True)
    (root / "kontrl-mobile" / "pubspec.yaml").write_text(PUBSPEC)
    (root / "components" / "pie-js").mkdir(parents=True)
    (root / "components" / "pie-js" / "package.json").write_text("{}")
    monkeypatch.setattr(mod, "PROJECTS", str(root))
    mod.root = str(root)
    return mod


def test_proj_test_finds_a_pack_suite_of_a_top_level_project_and_leaves_node_to_its_runner(pt):
    pdir = os.path.join(pt.root, "kontrl-mobile")
    assert pt.pack_suite("kontrl-mobile", "unit") == (pdir, "flutter344", "unit", "")
    assert pt.pack_suite("kontrl-mobile", "flutter344:analyze") == (pdir, "flutter344", "analyze", "")
    assert pt.pack_suite("kontrl-mobile", "node22:unit") is None and pt.pack_suite("kontrl-mobile", "e2e-desktop") is None
    assert pt.pack_suite("pie-js", "unit") is None, "a node package keeps proj-test's node suites"
    assert pt.project_dir("kontrl-mobile") is None, "and the node path never takes a project without package.json"


def test_proj_test_runs_the_suite_in_a_slot_with_the_output_contract(pt, monkeypatch, capsys, tmp_path):
    import packrun
    calls = {}
    monkeypatch.setattr(pt.slotenv, "working_branch", lambda tree: "main")
    monkeypatch.setattr(pt.slotenv, "create_from_branch", lambda project, key, pdir, branch: str(tmp_path / "slot"))
    monkeypatch.setattr(pt.slotenv, "sync_branch_slot", lambda project, key, branch: "9373e28")

    class Lock:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(pt.slotenv, "slot_lock", lambda project, key, why="": Lock())
    monkeypatch.setattr(packrun, "STATE", str(tmp_path / "state"))

    def run_suite(root, pack, suite, arg="", decl_root=None, subdir=""):
        calls.update(root=root, pack=pack, suite=suite, arg=arg, decl=decl_root)
        return 1, "---SUITE pack=flutter344@1a2b3c4d suite=unit parser=flutter-test tree=9373e28---\n00:02 +1 -1: Some tests failed.\n"
    monkeypatch.setattr(packrun, "run_suite", run_suite)
    with pytest.raises(SystemExit) as done:
        pt.main(["kontrl-mobile", "unit", "--slot", "t1", "--arg", "test/core_test.dart"])
    out = capsys.readouterr().out
    assert done.value.code == 1 and calls == {"root": os.path.realpath(str(tmp_path / "slot")), "pack": "flutter344", "suite": "unit",
                                              "arg": "test/core_test.dart", "decl": os.path.join(pt.root, "kontrl-mobile")}
    assert out.startswith("testing sha: 9373e28") and "--- kontrl-mobile unit: FAIL in" in out and "Some tests failed" in out
    assert os.path.isfile(os.path.join(str(tmp_path / "state"), "logs", "kontrl-mobile__t1.log")) or os.listdir(str(tmp_path / "state" / "logs"))


def test_an_arg_for_a_node_suite_is_refused(pt):
    with pytest.raises(SystemExit) as done:
        pt.main(["pie-js", "unit", "--slot", "t1", "--arg", "x"])
    assert done.value.code == 2


def _standalone(host):  # noqa: F811
    (host / "projects" / "kontrl-mobile").mkdir()
    (host / "projects" / "kontrl-mobile" / "pubspec.yaml").write_text(PUBSPEC)
    (host / "projects" / "notes").mkdir()                     # a top-level folder no pack claims: still nothing


def test_sk_run_says_a_standalone_project_and_admits_only_its_suites(host):  # noqa: F811
    _standalone(host)
    rc, out, _ = sk(host, "apps")
    assert rc == 0 and "app=kontrl-mobile kind=standalone source=kontrl-mobile managed=no expires=- demo=-" in out.splitlines()
    assert "refused=notes where=notes why=no-stack" in out.splitlines()
    rc, _out, err = sk(host, "unit kontrl-mobile")
    assert rc == 2 and "standalone project" in err and "sk-run suite kontrl-mobile" in err
    rc, _out, err = sk(host, "tests notes")
    assert rc == 2 and "unknown app 'notes'" in err
